"""Small free-slope heads fitted on historical out-of-sample predictions."""
from dataclasses import dataclass
from types import SimpleNamespace
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


def evidence(probabilities, priors):
    def logit(x):
        x = np.clip(np.asarray(x, float), 1e-6, 1-1e-6)
        return np.log(x)-np.log1p(-x)
    x = logit(probabilities)-logit(priors)
    if not np.isfinite(x).all():
        raise ValueError('Invalid historical evidence')
    return x


def fit_head(x, y, c):
    y = np.asarray(y, int)
    if len(np.unique(y)) != 2:
        raise ValueError('Both classes required in historical calibration')
    model = make_pipeline(StandardScaler(), LogisticRegression(
        C=c, solver='lbfgs', max_iter=2000, tol=1e-10, random_state=340))
    model.fit(x, y)
    if model[-1].n_iter_[0] >= 2000:
        raise ValueError('Calibration did not converge')
    return model


@dataclass
class Fitted:
    bases: dict
    members: list
    head: object

    @property
    def prep(self):
        views = list(dict.fromkeys(v for n in self.members for v in self.bases[n].prep.spec['views']))
        return SimpleNamespace(spec={'views': views}, columns=[])

    def predict(self, packs, data, indices):
        p = np.column_stack([self.bases[n].predict(packs, data, indices) for n in self.members])
        if self.head is None:
            return p[:, 0]
        prior = np.array([self.bases[n].evidence['train_prior_probability'] for n in self.members])
        return self.head.predict_proba(evidence(p, prior))[:, 1]
