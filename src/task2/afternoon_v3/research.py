"""Causal V3 features and fitting; target columns never enter predictor input."""
from dataclasses import dataclass

import numpy as np
import pandas as pd
from catboost import CatBoostClassifier, CatBoostRegressor
from sklearn.dummy import DummyClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from src.task2.afternoon.contract import ContractError
from src.task2.afternoon.models import up_probability
from src.task2.afternoon_v2.policy import training_prefix


def registry(settings):
    result=[]
    for group in ['F0','F3']:
        for family in ['logistic','catboost']:
            result.append(dict(id=f'base_{group}_{family}',stage=1,group=group,kind='binary',family=family,weighted=False))
    for stage,kind in [(2,'regime'),(3,'hurdle'),(4,'auxiliary'),(5,'residual')]:
        for group in ['F0','F3']:
            result.append(dict(id=f'{kind}_{group}',stage=stage,group=group,kind=kind,family='catboost',weighted=stage>=2))
    assert len(result)==settings['candidate_budget']
    return result


def add_features(data, settings):
    data=data.sort_values(['symbol','trade_date']).copy()
    data['scheduled_pm_minutes']=np.where(data.trade_date>=pd.Timestamp(settings['schedule_change']),
        settings['scheduled_minutes_after'],settings['scheduled_minutes_before'])
    for _,g in data.groupby('symbol',sort=False):
        window=settings['residual_window']
        stock=g.morning_return
        market=g.ctx_set_return
        cov=stock.rolling(window).cov(market).shift(1)
        variance=market.rolling(window).var().shift(1)
        beta=cov/variance.replace(0,np.nan)
        intercept=stock.rolling(window).mean().shift(1)-beta*market.rolling(window).mean().shift(1)
        residual=stock-intercept-beta*market
        data.loc[g.index,'market_residual']=residual
        vol=g.morning_realized_volatility
        data.loc[g.index,'relative_morning_volatility']=vol/vol.rolling(window).median().shift(1).replace(0,np.nan)
        late=g.morning_last_30m_return
        data.loc[g.index,'late_return_z']=(late-late.rolling(window).mean().shift(1))/late.rolling(window).std().shift(1).replace(0,np.nan)
    # Auxiliary targets are consumed only after training_prefix has cut dates.
    last=data.first_observed_morning_open*(1+data.morning_return)
    data['aux_gap']=np.log(data.candidate_open/last)
    data['aux_close']=np.log(data.target_daily_close/last)
    data['aux_move']=(data.target_daily_close!=data.candidate_open).astype(int)
    return data.sort_values(['trade_date','symbol']).reset_index(drop=True)


def columns_for(policy,groups):
    columns=list(groups[policy['group']])
    if policy['stage']>=2: columns+=['scheduled_pm_minutes']
    if policy['kind']=='residual': columns+=['market_residual','relative_morning_volatility','late_return_z']
    if any(c.startswith('aux_') or c.startswith('target_') or c=='candidate_open' for c in columns):
        raise ContractError('Target leaked into predictor columns')
    return columns


def recency_weights(n,half_life):
    return 2.**((np.arange(n)-(n-1))/half_life)


@dataclass
class Predictor:
    columns: list
    kind: str
    first: list
    second: list
    head: object=None

    @property
    def classes_(self): return np.array([0,1])

    def predict_proba(self,values):
        x=np.asarray(values,dtype=float)
        if self.kind=='auxiliary':
            auxiliary=np.mean([m.predict(x) for m in self.first],axis=0)
            p=up_probability(self.head,auxiliary)
        else:
            p=np.mean([up_probability(m,x) for m in self.first],axis=0)
            if self.kind=='hurdle': p*=np.mean([up_probability(m,x) for m in self.second],axis=0)
        return np.column_stack([1-p,p])


def fit(data,symbol,cutoff,policy,groups,base,settings):
    prefix_policy={'pooled':False,'history_sessions':None if policy['group']=='F0' else 504}
    rows=training_prefix(data,symbol,cutoff,prefix_policy,base)
    cols=columns_for(policy,groups)
    seeds=settings['seeds'] if policy['family']=='catboost' else settings['seeds'][:1]
    params=base['models']['catboost'].copy(); params.pop('family')

    def train(frame,label,regression=False):
        fitted=[]
        for seed in seeds:
            if regression:
                model=CatBoostRegressor(loss_function='MultiRMSE',verbose=False,allow_writing_files=False,
                    thread_count=settings['threads'],random_seed=seed,**params)
            elif frame[label].nunique()<2: model=DummyClassifier(strategy='prior')
            elif policy['family']=='logistic':
                model=make_pipeline(StandardScaler(),LogisticRegression(C=.1,max_iter=2000))
            else:
                model=CatBoostClassifier(verbose=False,allow_writing_files=False,
                    thread_count=settings['threads'],random_seed=seed,**params)
            pipeline=make_pipeline(SimpleImputer(strategy='median',keep_empty_features=True),model)
            kwargs={}
            if policy['weighted'] and policy['family']=='catboost':
                # Weight age uses original session positions even for the moving subset.
                age=rows.index.get_indexer(frame.index)
                kwargs['sample_weight']=2.**((age-(len(rows)-1))/settings['recency_half_life_sessions'])
            pipeline.fit(frame[cols].to_numpy(dtype=float),frame[label].to_numpy(),
                         **{pipeline.steps[-1][0]+'__'+k:v for k,v in kwargs.items()})
            fitted.append(pipeline)
        return fitted

    second=[]; head=None; first=rows; held=None
    if policy['kind']=='auxiliary':
        n=settings['auxiliary_holdout_sessions']; gap=base['evaluation']['gap_sessions']
        first,held=rows.iloc[:-(n+gap)],rows.iloc[-n:]
        if len(first)<base['evaluation']['minimum_training_sessions']: raise ContractError('Auxiliary history too short')
        models=train(first,['aux_gap','aux_close'],True)
        predicted=np.mean([m.predict(held[cols].to_numpy(dtype=float)) for m in models],axis=0)
        head=make_pipeline(StandardScaler(),LogisticRegression(C=settings['auxiliary_head_C'],max_iter=2000)) if held.target_up.nunique()>1 else DummyClassifier(strategy='prior')
        head.fit(predicted,held.target_up)
    elif policy['kind']=='hurdle':
        models=train(rows,'aux_move')
        moving=rows.loc[rows.aux_move.eq(1)]
        if moving.empty: second=[DummyClassifier(strategy='constant',constant=0).fit(np.zeros((1,len(cols))),[0])]
        else: second=train(moving,'target_up')
    else: models=train(rows,'target_up')
    predictor=Predictor(cols,policy['kind'],models,second,head)
    evidence={'training_max_date':str(rows.trade_date.max().date()),'base_max_date':str(first.trade_date.max().date()),
              'head_start':None if held is None else str(held.trade_date.min().date()),'training_rows':len(rows)}
    return predictor,evidence
