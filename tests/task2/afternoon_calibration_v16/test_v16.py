import unittest
from types import SimpleNamespace
import numpy as np
import pandas as pd
from src.task2.afternoon_calibration_v16.model import evidence, fit_head, Fitted
from src.task2.afternoon_calibration_v16.training import select


class DummyImageModel:
    prep = SimpleNamespace(spec={'views':['am5']})
    evidence = {'train_prior_probability':.3}

    def predict(self, packs, data, indices):
        return packs['p'][indices]


class Tests(unittest.TestCase):
    def sample(self):
        days = pd.bdate_range('2022-01-01', periods=120)
        p = np.tile(np.linspace(.1,.8,60),2)
        rows = pd.DataFrame(dict(trade_date=days,inner_fold=[1]*60+[2]*60,
                        target_up=(p < .3).astype(int),m5_p=p,m5_prior=.3))
        settings = dict(thresholds=[.35,.5,.7,1.01],candidates=[
            dict(id='raw',members=['m5'],C=None),dict(id='head',members=['m5'],C=1.)])
        return rows,settings

    def test_orientation_is_learned_from_first_block(self):
        rows,s = self.sample();a,heads=select(rows,s)
        trace = next(t for t in a['traces'] if t['id']=='head')
        self.assertLess(trace['early_head']['coefficients'][0][0],0)
        b=rows.copy();b.loc[b.inner_fold.eq(2),'target_up']=1-b.loc[b.inner_fold.eq(2),'target_up']
        other,_=select(b,s)
        self.assertEqual(trace['early_head'],other['traces'][1]['early_head'])
        self.assertEqual(trace['selection_probabilities'],other['traces'][1]['selection_probabilities'])
        self.assertLess(max(trace['meta_train_dates']),min(trace['selection_dates']))

    def test_normalization_is_training_only_and_label_free_prediction_uses_input(self):
        rows,s = self.sample();first=rows.iloc[:60]
        x=evidence(first[['m5_p']],first[['m5_prior']]);h=fit_head(x,first.target_up,1.)
        np.testing.assert_allclose(h[0].mean_,x.mean(axis=0))
        model=Fitted({'m5':DummyImageModel()},['m5'],h)
        a=model.predict({'p':np.array([.1,.8])},pd.DataFrame(index=[0,1]),[0,1])
        self.assertGreater(a[0],a[1])
        np.testing.assert_array_equal(Fitted({'m5':DummyImageModel()},['m5'],None).predict(
            {'p':np.array([.1,.8])},None,[0,1]),[.1,.8])

    def test_chronology_and_single_class_fail_closed(self):
        rows,s=self.sample();rows.loc[60:,'trade_date']=pd.Timestamp('2020-01-01')
        with self.assertRaises(ValueError):select(rows,s)
        with self.assertRaises(ValueError):fit_head(np.ones((10,1)),np.zeros(10),1.)


if __name__=='__main__':unittest.main()
