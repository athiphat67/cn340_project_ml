import copy
import unittest

import numpy as np
import pandas as pd

from src.task1.preopen_spectrogram_v8.verification.csv_roundtrip import check_evidence, check_roundtrip


class CSVEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.before = {'rows': 800, 'tolerance': 1e-15, 'max_absolute_difference': 5.551115123125783e-17, 'predictions_sha256': 'same_source'}
        self.after = {**self.before, 'max_absolute_difference': 0.}

    def test_harmless_ulp_difference_does_not_fail(self):
        self.assertTrue(check_evidence(self.before, self.after)['difference_is_below_original_tolerance'])

    def test_identity_and_tolerance_cannot_change(self):
        for key, value in [('rows', 799), ('predictions_sha256', 'other_source'), ('tolerance', 1e-10)]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_evidence(self.before, {**self.after, key: value})

    def test_excessive_or_nonfinite_error_is_rejected(self):
        for value in [2e-15, np.nan, np.inf, -1.]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                check_evidence(self.before, {**self.after, 'max_absolute_difference': value})

    def test_roundtrip_checks_all_predictions_and_class_decisions(self):
        frame = pd.DataFrame({'symbol': ['ADVANC'], 'fold': [0], 'target_date': ['2024-10-11'], 'target': [0], 'workflow': ['prior_m1'], 'probability_odd': [.4]})
        other = frame.copy(); other['probability_odd'] += 5e-17
        self.assertTrue(check_roundtrip(frame, other, .5)['class_decisions_identical'])
        other['probability_odd'] = .41
        with self.assertRaisesRegex(ValueError, 'difference'):
            check_roundtrip(frame, other, .5)

    def test_even_ulp_crossing_threshold_or_missing_row_is_rejected(self):
        frame = pd.DataFrame({'symbol': ['ADVANC'], 'fold': [0], 'target_date': ['2024-10-11'], 'target': [0], 'workflow': ['prior_m1'], 'probability_odd': [np.nextafter(.5, 0.)]})
        other = frame.copy(); other['probability_odd'] = .5
        with self.assertRaisesRegex(ValueError, 'decisions'):
            check_roundtrip(frame, other, .5)
        with self.assertRaisesRegex(ValueError, 'missing'):
            check_roundtrip(frame, other.iloc[:0], .5)


if __name__ == '__main__':
    unittest.main()
