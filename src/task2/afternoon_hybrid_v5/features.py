"""Training-only spectral and signed fixed-clock sequence normalization."""
import numpy as np
from src.task2.afternoon_spectrogram_v4.features import Transform as SpectralTransform


def candidates(settings):
    return [dict(id=name, image=name != 'E_sequence_control',
                 sequence=name in ['C_hybrid', 'D_hybrid_weighted', 'E_sequence_control'],
                 weighted=name in ['B_spectral_weighted', 'D_hybrid_weighted'])
            for name in settings['candidate_ids']]


class Transform:
    def __init__(self, spec, settings):
        self.spec, self.settings = spec, settings
        self.columns = []

    def fit(self, packs, data, indices):
        self.fit_dates = data.trade_date.iloc[indices].dt.strftime('%Y-%m-%d').tolist()
        self.layouts = []
        if self.spec['image']:
            spectral = dict(views=['am'], scales=self.settings['scales'][:1], power_only=False, tabular=False)
            self.spectral = SpectralTransform(spectral, self.settings, []).fit(packs, data, indices)
            self.layouts = self.spectral.layouts
        if self.spec['sequence']:
            x, mask = packs['am']['values'][indices], packs['am']['mask'][indices]
            if not mask.any():
                raise ValueError('No sequence training support')
            observed = x.transpose(1, 0, 2)[:, mask].astype(float)
            self.mean = observed.mean(1)[None, :, None]
            self.std = np.maximum(observed.std(1), self.settings['std_floor'])[None, :, None]
        return self

    def transform(self, packs, data, indices):
        images = self.spectral.transform(packs, data, indices)[0] if self.spec['image'] else []
        n = len(indices)
        sequence = np.zeros((n, 3, packs['am']['values'].shape[-1]), dtype=np.float32)
        if self.spec['sequence']:
            mask = packs['am']['mask'][indices, None, :]
            values = np.where(mask, (packs['am']['values'][indices]-self.mean)/self.std, 0.)
            sequence = np.concatenate([values, mask.astype(float)], axis=1).astype(np.float32)
        if any(not np.isfinite(x).all() for x in [*images, sequence]):
            raise ValueError('Nonfinite model input')
        return images, sequence
