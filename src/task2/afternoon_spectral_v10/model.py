"""Spectrogram -> frozen convolutional encoder -> regularized logistic head."""
from dataclasses import dataclass
import numpy as np
import torch
from torch.nn import functional as F
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from src.task2.afternoon_spectrogram_v4.model import Network
from src.task2.afternoon_spectrogram_v4.training import tensors
from src.task2.afternoon_spectrogram_v9.training import fit as fit_backbone
from src.task2.afternoon_hybrid_v5.training import diagnostics


def candidates(settings):
    return [dict(id=name, family='control' if name.startswith('B_') else name.split('_')[0],
                 C=None if name.startswith('B_') else settings['readout_C'][int(name[-1])])
            for name in settings['candidate_ids']]


class RandomBank:
    def __init__(self, channels, count, shapes, seed):
        rng = np.random.default_rng(seed)
        self.groups = []
        for number, (length, dilation) in enumerate(shapes):
            n = count//len(shapes)+(number < count % len(shapes))
            weights = rng.normal(size=(n, channels, length)).astype('float32')
            weights -= weights.mean(axis=2, keepdims=True)
            weights /= np.sqrt(channels*length)
            bias = rng.uniform(-1, 1, n).astype('float32')
            self.groups.append((weights, bias, dilation))

    def transform(self, image):
        # Frequency bins are input channels; time stays on its original clock.
        x = image[:, :-1].flatten(1, 2)
        mask = image[:, -1:].amin(dim=2)
        x = x*mask
        features = []
        for weights, bias, dilation in self.groups:
            length = weights.shape[-1]; span = (length-1)*dilation+1
            z = F.conv1d(x, torch.as_tensor(weights), torch.as_tensor(bias), dilation=dilation)
            valid = mask.unfold(-1, span, 1).amin(-1)
            count = valid.sum(-1)
            ppv = ((z > 0)*valid).sum(-1)/count.clamp_min(1)
            maximum = z.masked_fill(valid == 0, -torch.inf).amax(-1)
            maximum = torch.where(count > 0, maximum, torch.zeros_like(maximum))
            features.extend([ppv, maximum, count/valid.shape[-1]])
        return torch.cat(features, dim=1).numpy()


def embedding(base, images, state):
    net = Network(base.prep.layouts, [x.shape[1] for x in images], 0)
    net.load_state_dict(state); net.eval()
    with torch.inference_mode(): return net.encoders[0](images[0]).numpy()


@dataclass
class Readout:
    base: object
    family: str
    heads: list
    banks: list
    evidence: dict

    @property
    def prep(self): return self.base.prep

    def predict(self, packs, data, indices):
        images, _ = tensors(self.prep.transform(packs, data, indices))
        members = []
        for i, head in enumerate(self.heads):
            x = embedding(self.base, images, self.base.states[i]) if self.family == 'head' else self.banks[i].transform(images[0])
            members.append(head.predict_proba(x)[:, 1])
        return np.mean(members, axis=0)


def fit_models(packs, data, indices, settings):
    spec = dict(id='B_m5', views=['am5'], criterion='bce', pretrain=False, interval='5m')
    base = fit_backbone(packs, data, indices, spec, settings)
    images, _ = tensors(base.prep.transform(packs, data, indices))
    banks = [RandomBank(images[0][:, :-1].shape[1]*images[0].shape[2],
                        settings['random_kernels'], settings['random_bank_shapes'], seed) for seed in settings['seeds']]
    features = dict(head=[embedding(base, images, state) for state in base.states],
                    random=[bank.transform(images[0]) for bank in banks])
    y = data.target_up.iloc[indices].to_numpy(int)
    models = {'B_m5_control': base}
    for spec in candidates(settings)[1:]:
        heads = []
        for seed, x in zip(settings['seeds'], features[spec['family']]):
            head = make_pipeline(StandardScaler(), LogisticRegression(C=spec['C'], solver='liblinear',
                                 intercept_scaling=100., max_iter=2000, random_state=seed))
            head.fit(x, y); heads.append(head)
        evidence = dict(base.evidence, family=spec['family'], C=spec['C'],
                        feature_count=features[spec['family']][0].shape[1],
                        head_fit_dates=base.prep.fit_dates, random_kernel_seed=settings['seeds'] if spec['family']=='random' else [])
        model = Readout(base, spec['family'], heads, banks if spec['family']=='random' else [], evidence)
        train_probability = np.mean([h.predict_proba(x)[:, 1] for h, x in zip(heads, features[spec['family']])], axis=0)
        evidence['train_resubstitution_NOT_FORECAST'] = diagnostics(y, train_probability)
        models[spec['id']] = model
    return models
