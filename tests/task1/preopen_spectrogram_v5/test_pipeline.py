import copy
import unittest

import numpy as np
import pandas as pd

from src.task1.preopen_cnn.features import SequenceData
from src.task1.preopen_spectrogram_v4.features import InputTransform
from src.task1.preopen_spectrogram_v5.experiment import candidates, load_config


class PipelineTest(unittest.TestCase):
    def setUp(self):
        self.config = load_config()
        self.spec = candidates(self.config)[-1]
        rng = np.random.default_rng(340)
        columns = self.spec['columns']
        frame = pd.DataFrame(rng.normal(size=(150, len(columns))), columns=columns)
        dates = pd.bdate_range('2023-01-02', periods=150)
        self.pack = SequenceData('ADVANC', frame, frame.to_numpy(), np.arange(59, 150),
                                 dates[59:], rng.integers(0, 2, 91), np.zeros(91), columns)

    def test_scaler_and_image_moments_train_only(self):
        train = np.arange(25)
        a = InputTransform(self.spec, self.config).fit(self.pack, train)
        changed = copy.deepcopy(self.pack)
        changed.observations[100:] += 1e6
        b = InputTransform(self.spec, self.config).fit(changed, train)
        np.testing.assert_array_equal(a.transform(self.pack, train), b.transform(self.pack, train))
        self.assertTrue(all(t.sequence.training_observation_positions.max() == 83 for t in a.transforms))

    def test_image_shape_and_label_free_transform(self):
        a = InputTransform(self.spec, self.config).fit(self.pack, np.arange(25))
        no_labels = copy.copy(self.pack); no_labels.y = None
        x = a.transform(no_labels, np.arange(25, 27))
        self.assertEqual(x.shape, (2, 36, 9, 39))
        self.assertTrue(np.isfinite(x).all())

    def test_feature_order_change_refused(self):
        a = InputTransform(self.spec, self.config).fit(self.pack, np.arange(25))
        changed = copy.copy(self.pack)
        changed.columns = list(reversed(changed.columns))
        with self.assertRaisesRegex(ValueError, 'order changed'):
            a.transform(changed, np.arange(25, 27))


if __name__ == '__main__':
    unittest.main()
