import unittest

import pandas as pd

from scripts.backtest_price_alerts import forest, recurrence, policy_comparison


class PriceHistoryTests(unittest.TestCase):
    def test_future_prices_do_not_change_target_recurrence(self):
        daily = pd.DataFrame(dict(country='France', product_id='x', currency='EUR',
                                  day=pd.to_datetime(['2025-01-01', '2025-02-01', '2025-02-03', '2025-02-04']),
                                  price_cents=[80, 90, 100, 50]))
        prefix = recurrence(daily.iloc[:3])
        pd.testing.assert_frame_equal(prefix, recurrence(daily).iloc[:3])
        today = prefix.iloc[-1]
        self.assertEqual(today.frequency_30, 1)
        self.assertEqual(today.coverage_30, 1/30)
        self.assertEqual(today.age_30, 2)
        self.assertEqual(today.coverage_180, 2/180)

    def test_label_ending_on_first_test_date_is_not_available(self):
        train = pd.DataFrame({'day': pd.to_datetime(['2025-01-01', '2025-01-02']), 'label': [0, 1]})
        test = pd.DataFrame({'day': pd.to_datetime(['2025-01-17'])})
        with self.assertRaisesRegex(ValueError, 'overlapping'):
            forest(train, test, [])

    def test_threshold_excludes_unresolved_december_and_later_outcomes(self):
        frame = pd.DataFrame({
            'day': pd.to_datetime(['2025-12-15', '2025-12-16', '2025-12-17', '2026-01-01', '2026-01-02']),
            'label': [0, 1, 1, 1, 0], 'probability': [0.1, 0.6, 0.1, 0.4, 0.1],
            'adaptive': [0.2, 0.8, 0.1, 0.2, 0.9],
        })
        result = policy_comparison(frame, 0.3)
        self.assertEqual(result['calibration_end'], '2025-12-16')
        self.assertEqual(result['v1']['confusion_matrix'], [[1, 0], [0, 1]])
        self.assertEqual(result['adaptive']['confusion_matrix'], [[0, 1], [1, 0]])
        frame.loc[2:, 'label'] = [0, 0, 1]
        self.assertEqual(policy_comparison(frame, 0.3)['adaptive']['threshold'],
                         result['adaptive']['threshold'])
