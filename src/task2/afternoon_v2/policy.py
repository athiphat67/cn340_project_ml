"""Train-only policy fitting, chronological calibration and monthly replay."""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.dummy import DummyClassifier
from sklearn.linear_model import LogisticRegression

from src.task2.afternoon.contract import ContractError
from src.task2.afternoon.models import component_probability, fit_component, up_probability


def training_prefix(data, symbol, cutoff, policy, settings):
    rows = data.loc[data.trade_date < pd.Timestamp(cutoff)]
    if not policy["pooled"]:
        rows = rows.loc[rows.symbol == symbol]
    dates = np.sort(rows.trade_date.unique())
    gap = settings["evaluation"]["gap_sessions"]
    if gap:
        dates = dates[:-gap]
    if policy["history_sessions"]:
        dates = dates[-policy["history_sessions"]:]
    rows = rows.loc[rows.trade_date.isin(dates)].sort_values(["trade_date", "symbol"]).reset_index(drop=True)
    if len(dates) < settings["evaluation"]["minimum_training_sessions"]:
        raise ContractError("Policy has insufficient chronological training history")
    return rows


def probability_logit(probability):
    p = np.clip(np.asarray(probability, dtype=float), 1e-6, 1-1e-6)
    return np.log(p/(1-p)).reshape(-1, 1)


class NotUpPredictor:
    """Literal fallback, independent of model probability drift."""
    classes_ = np.array([0, 1])

    def predict_proba(self, values):
        return np.column_stack([np.ones(len(values)), np.zeros(len(values))])


@dataclass
class PolicyPredictor:
    component: dict
    columns: list
    calibrator: object = None

    @property
    def classes_(self):
        return np.array([0, 1])

    def predict_proba(self, values):
        frame = pd.DataFrame(np.asarray(values, dtype=float), columns=self.columns)
        probability = component_probability(self.component, frame)
        if self.calibrator is not None:
            probability = up_probability(self.calibrator, probability_logit(probability))
        return np.column_stack([1-probability, probability])


def fit_policy(data, symbol, cutoff, policy, groups, settings):
    rows = training_prefix(data, symbol, cutoff, policy, settings)
    columns = list(groups[policy["feature_set"]])
    if policy["pooled"]:
        columns += ["symbol_ADVANC", "symbol_KBANK"]
    fitting, calibration = rows, None
    if policy["calibration"]:
        dates = np.sort(rows.trade_date.unique())
        count, gap = settings["evaluation"]["calibration_sessions"], settings["evaluation"]["calibration_gap_sessions"]
        fit_dates, calibration_dates = dates[:-(count+gap)], dates[-count:]
        if len(fit_dates) < settings["evaluation"]["minimum_training_sessions"]:
            raise ContractError("Too few base-training dates before calibration")
        fitting = rows.loc[rows.trade_date.isin(fit_dates)]
        calibration = rows.loc[rows.trade_date.isin(calibration_dates)]
    definition = {"id": policy["id"], "features": "all", **policy["model"]}
    # The same training-only missing-value rule applies to every policy.
    component = fit_component(definition, fitting, fitting.target_up.to_numpy(dtype=int), columns,
                              {**settings, "context": {"impute_train_only": True}})
    calibrator = None
    if calibration is not None:
        p = component_probability(component, calibration)
        labels = calibration.target_up.to_numpy(dtype=int)
        calibrator = (LogisticRegression(C=settings["evaluation"]["calibration_C"], max_iter=2000)
                      if len(np.unique(labels)) > 1 else DummyClassifier(strategy="prior"))
        calibrator.fit(probability_logit(p), labels)
    predictor = PolicyPredictor(component, columns, calibrator)
    evidence = {"policy_id": policy["id"], "cutoff": str(pd.Timestamp(cutoff).date()),
                "training_max_date": str(rows.trade_date.max().date()),
                "base_training_max_date": str(fitting.trade_date.max().date()),
                "training_rows": len(rows), "training_dates": rows.trade_date.nunique(),
                "base_training_rows": len(fitting), "pooled": policy["pooled"],
                "calibration_start": None if calibration is None else str(calibration.trade_date.min().date()),
                "calibration_end": None if calibration is None else str(calibration.trade_date.max().date()),
                "fit_warnings": component["fit_warnings"]}
    return predictor, evidence


def replay_policy(data, symbol, evaluation_rows, policy, groups, settings, start):
    """Monthly policies refit only from dates preceding each new month.

    Future rows can be present in `data`, but training_prefix filters strictly
    before each cutoff and drops the registered gap. Full-period scoring never
    chooses the refit schedule from observed errors.
    """
    rows = evaluation_rows.sort_values("trade_date")
    groups_of_rows = (list(rows.groupby(rows.trade_date.dt.to_period("M"), sort=True))
                      if policy["monthly_refit"] else [(None, rows)])
    output = pd.Series(index=rows.index, dtype=float)
    evidence = []
    for index, (_, batch) in enumerate(groups_of_rows):
        cutoff = pd.Timestamp(start) if index == 0 else batch.trade_date.min()
        fitted, info = fit_policy(data, symbol, cutoff, policy, groups, settings)
        output.loc[batch.index] = fitted.predict_proba(batch[fitted.columns].to_numpy(dtype=float))[:, 1]
        info["prediction_start"] = str(batch.trade_date.min().date())
        info["prediction_end"] = str(batch.trade_date.max().date())
        evidence.append(info)
    if output.isna().any():
        raise ContractError("Replay must predict every eligible day")
    return output.loc[evaluation_rows.index].to_numpy(), evidence
