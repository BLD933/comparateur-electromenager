"""Unit checks for the external 15-day trainer (synthetic panels only)."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

from scripts.train_external15 import (
    build_labeled_rows,
    compute_metrics,
    drop_isolated_glitches,
    drop_label,
    purged_time_splits,
    train,
)


def make_daily(prices, skip=(), start="2026-01-01"):
    days = pd.date_range(start, periods=len(prices) + len(skip), freq="D")
    keep = [d for i, d in enumerate(days) if i not in skip]
    return pd.DataFrame({
        "country": "France", "product_id": "p1", "name": "Washer",
        "category": "laundry", "currency": "EUR",
        "day": keep[:len(prices)], "price_cents": list(prices),
    })


class LabelTests(unittest.TestCase):
    def test_exact_90pct_boundary_is_positive(self):
        self.assertEqual(drop_label(10000, 9000), 1)
        self.assertEqual(drop_label(10000, 8999), 1)

    def test_just_above_90pct_is_negative(self):
        self.assertEqual(drop_label(10000, 9001), 0)
        self.assertEqual(drop_label(10000, 10000), 0)


class WindowTests(unittest.TestCase):
    def test_incomplete_windows_are_unknown_not_negative(self):
        frame = build_labeled_rows(make_daily([10000] * 20))
        # Only days with a full 15-day future survive: offsets 0..4.
        self.assertEqual(len(frame), 5)
        self.assertEqual(frame["label"].tolist(), [0] * 5)

    def test_missing_future_day_excludes_crossing_windows(self):
        full = build_labeled_rows(make_daily([10000] * 60))
        gappy = build_labeled_rows(make_daily([10000] * 59, skip=(10,)))
        # 10 windows have the missing day in their future; the missing day itself has no row.
        self.assertEqual(len(gappy), len(full) - 11)

    def test_drop_at_exactly_t_plus_15_counts(self):
        prices = [10000] * 15 + [9000] + [10000] * 4
        frame = build_labeled_rows(make_daily(prices))
        day0 = frame[frame["day"] == pd.Timestamp("2026-01-01")].iloc[0]
        self.assertEqual(int(day0["min_future_cents"]), 9000)
        self.assertEqual(int(day0["label"]), 1)

    def test_drop_at_t_plus_16_does_not_count(self):
        prices = [10000] * 16 + [9000] + [10000] * 3
        frame = build_labeled_rows(make_daily(prices))
        day0 = frame[frame["day"] == pd.Timestamp("2026-01-01")].iloc[0]
        self.assertEqual(int(day0["label"]), 0)


class FeatureTests(unittest.TestCase):
    def test_features_use_only_data_as_of_t(self):
        prices = [10000] * 8 + [5000] * 20
        frame = build_labeled_rows(make_daily(prices))
        row = frame[frame["day"] == pd.Timestamp("2026-01-08")].iloc[0]
        self.assertAlmostEqual(float(row["price_vs_mean7"]), 1.0)
        self.assertAlmostEqual(float(row["price_vs_max7"]), 1.0)
        self.assertEqual(float(row["days_since_last_change"]), 7.0)

    def test_trailing_ratios_match_manual_window(self):
        prices = [10000, 10000, 10000, 10000, 10000, 10000, 5000] + [10000] * 20
        frame = build_labeled_rows(make_daily(prices))
        row = frame[frame["day"] == pd.Timestamp("2026-01-07")].iloc[0]
        expected_mean = (6 * 10000 + 5000) / 7
        self.assertAlmostEqual(float(row["price_vs_mean7"]), 5000 / expected_mean)
        self.assertAlmostEqual(float(row["price_vs_min7"]), 1.0)
        self.assertAlmostEqual(float(row["price_vs_max7"]), 0.5)


class SplitTests(unittest.TestCase):
    def test_purged_splits_respect_15_day_gap(self):
        dates = pd.Series(pd.date_range("2026-01-01", periods=90, freq="D"))
        splits = purged_time_splits(dates)
        self.assertTrue(len(splits) >= 2)
        for tr, va in splits:
            gap = (dates.iloc[va].min() - dates.iloc[tr].max()).days
            self.assertTrue(gap >= 16)

    def test_metrics_single_class_has_null_ranking_scores(self):
        m = compute_metrics([0, 0, 0], [0.1, 0.2, 0.3], 0.5)
        self.assertIsNone(m["roc_auc"])
        self.assertIsNone(m["average_precision"])
        self.assertEqual(m["confusion_matrix"], [[3, 0], [0, 0]])


class GlitchTests(unittest.TestCase):
    def test_isolated_extreme_day_dropped_normal_dip_kept(self):
        glitchy = make_daily([10000, 10000, 200, 10000, 10000])
        cleaned, n = drop_isolated_glitches(glitchy)
        self.assertEqual(n, 1)
        self.assertEqual(cleaned["price_cents"].tolist(), [10000, 10000, 10000, 10000])
        dip = make_daily([10000, 10000, 8000, 10000, 10000])
        _cleaned2, n2 = drop_isolated_glitches(dip)
        self.assertEqual(n2, 0)


class InsufficientDataTests(unittest.TestCase):
    def test_missing_panel_writes_report_without_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            args = SimpleNamespace(panel=str(tmp / "panel.csv"),
                                   report=str(tmp / "report.json"),
                                   replay=str(tmp / "replay.csv"),
                                   model=str(tmp / "model.joblib"))
            report = train(args)
            self.assertEqual(report["status"], "insufficient_data")
            self.assertEqual(report["reason"], "panel_missing")
            self.assertTrue((tmp / "report.json").exists())
            self.assertFalse((tmp / "model.joblib").exists())
            self.assertFalse((tmp / "replay.csv").exists())


if __name__ == "__main__":
    unittest.main()
