"""Moroccan transfer CLI gates; synthetic fixtures only, fully offline."""

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.train_external15 import FEATURES, build_asof_feature_rows, build_labeled_rows
from scripts.transfer_external15 import (
    REQUIRED_CONSECUTIVE_DAYS,
    assess_products,
    load_local_daily_minimum,
    main,
    normalize_category,
)


class StubModel:
    classes_ = np.array([0, 1])

    def predict_proba(self, X):
        assert list(X.columns) == FEATURES
        return np.tile([0.3, 0.7], (len(X), 1))


def make_daily(prices, category="lave vaisselle", scope=2, incomplete=(),
               start="2026-01-01", product_id="canon1"):
    days = pd.date_range(start, periods=len(prices), freq="D")
    return pd.DataFrame({
        "canonical_product_id": product_id,
        "date_utc": [str(d.date()) for d in days],
        "complete_coverage": [i not in incomplete for i in range(len(prices))],
        "minimum_price_cents": [None if i in incomplete else p
                                for i, p in enumerate(prices)],
        "expected_store_count": scope,
        "category": category,
    })


class GateTests(unittest.TestCase):
    def test_sixteen_consecutive_complete_days_score(self):
        daily = make_daily([10000 + 10 * i for i in range(REQUIRED_CONSECUTIVE_DAYS)])
        [row] = assess_products(daily, StubModel())
        self.assertEqual(row["status"], "scored")
        self.assertAlmostEqual(row["probability"], 0.7)
        self.assertEqual(row["category"], "dishwasher")
        self.assertEqual(row["valid_days_in_window"], REQUIRED_CONSECUTIVE_DAYS)

    def test_fewer_days_unknown(self):
        daily = make_daily([10000] * (REQUIRED_CONSECUTIVE_DAYS - 1))
        [row] = assess_products(daily, StubModel())
        self.assertEqual(row["status"], "unknown")
        self.assertEqual(row["reason"], "insufficient_consecutive_complete_history")
        self.assertIsNone(row["probability"])

    def test_incomplete_day_in_window_unknown(self):
        daily = make_daily([10000] * REQUIRED_CONSECUTIVE_DAYS, incomplete=(7,))
        [row] = assess_products(daily, StubModel())
        self.assertEqual(row["status"], "unknown")
        self.assertEqual(row["valid_days_in_window"],
                         REQUIRED_CONSECUTIVE_DAYS - 1)

    def test_incomplete_as_of_day_unknown(self):
        daily = make_daily([10000] * REQUIRED_CONSECUTIVE_DAYS,
                           incomplete=(REQUIRED_CONSECUTIVE_DAYS - 1,))
        [row] = assess_products(daily, StubModel())
        self.assertEqual(row["status"], "unknown")
        self.assertEqual(row["reason"], "no_complete_daily_minimum_at_as_of")

    def test_scope_change_in_window_unknown(self):
        daily = make_daily([10000] * REQUIRED_CONSECUTIVE_DAYS)
        daily.loc[5, "expected_store_count"] = 3
        [row] = assess_products(daily, StubModel())
        self.assertEqual(row["status"], "unknown")
        self.assertEqual(row["reason"], "fixed_scope_changed_in_window")

    def test_category_normalization(self):
        self.assertEqual(normalize_category("Lave-vaisselle"), "dishwasher")
        self.assertEqual(normalize_category("Four"), "oven")
        self.assertEqual(normalize_category("Réfrigérateur"), "refrigerator")


class SharedFeatureTests(unittest.TestCase):
    def test_asof_rows_match_labeled_rows(self):
        days = pd.date_range("2026-01-01", periods=40, freq="D")
        daily = pd.DataFrame({
            "country": "Morocco", "product_id": "canon1", "name": "x",
            "category": "dishwasher", "currency": "MAD", "day": days,
            "price_cents": [10000 - 100 * (i // 10) for i in range(40)],
        })
        feats = build_asof_feature_rows(daily)
        labeled = build_labeled_rows(daily)
        merged = labeled.merge(feats, on=["day"], suffixes=("_lab", "_asof"))
        self.assertTrue(len(merged) > 0)
        for col in FEATURES:
            lab = merged[f"{col}_lab"] if f"{col}_lab" in merged else merged[col]
            asof = merged[f"{col}_asof"] if f"{col}_asof" in merged else merged[col]
            pd.testing.assert_series_equal(lab.reset_index(drop=True),
                                           asof.reset_index(drop=True), check_names=False)


class DbLoaderTests(unittest.TestCase):
    def build_db(self, root, parsers):
        path = root / "catalog.sqlite"
        con = sqlite3.connect(path)
        con.executescript(
            "CREATE TABLE canonical_products (canonical_product_id TEXT, brand TEXT,"
            " model_reference TEXT, category TEXT, capacity TEXT, dimensions TEXT,"
            " energy_class TEXT);"
            "CREATE TABLE listings (listing_id TEXT, retailer_id TEXT, seller_id TEXT,"
            " source_product_id TEXT, canonical_product_id TEXT, product_url TEXT,"
            " raw_title TEXT);"
            "CREATE TABLE price_observations (observation_id TEXT, listing_id TEXT,"
            " observed_at_utc TEXT, price_mad_cents INTEGER, struck_price_mad_cents INTEGER,"
            " promotion_flag INTEGER, availability_status TEXT, source_url TEXT,"
            " raw_path TEXT, collected_at_utc TEXT, parser_version TEXT);"
        )
        con.execute("INSERT INTO canonical_products VALUES"
                    " ('canon1','bosch','m1','lave vaisselle',NULL,NULL,NULL)")
        con.execute("INSERT INTO listings VALUES ('l1','r','', '', 'canon1','', 'T')")
        days = pd.date_range("2026-01-01", periods=REQUIRED_CONSECUTIVE_DAYS, freq="D")
        for i, day in enumerate(days):
            con.execute("INSERT INTO price_observations VALUES"
                        " (?, 'l1', ?, 100000, NULL, NULL, 'available','', '', '', ?)",
                        (f"o{i}", f"{day.date()}T10:00:00Z", parsers[i]))
        con.commit()
        con.close()
        return path

    def test_quarantined_parser_day_breaks_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            parsers = ["ok_v1"] * REQUIRED_CONSECUTIVE_DAYS
            parsers[3] = "electromall_v1"
            path = self.build_db(root, parsers)
            daily = load_local_daily_minimum(path)
            self.assertEqual(len(daily), REQUIRED_CONSECUTIVE_DAYS)
            self.assertFalse(bool(daily.iloc[3]["complete_coverage"]))
            [row] = assess_products(daily, StubModel())
            self.assertEqual(row["status"], "unknown")

    def test_cli_json_output_on_synthetic_db(self):
        import joblib
        from sklearn.dummy import DummyClassifier
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = self.build_db(root, ["ok_v1"] * REQUIRED_CONSECUTIVE_DAYS)
            frame = pd.DataFrame({c: [0.0, 0.0] for c in FEATURES})
            frame["country"] = ["Morocco", "Morocco"]
            frame["category"] = ["dishwasher", "dishwasher"]
            model = DummyClassifier(strategy="prior").fit(frame, [0, 1])
            joblib.dump(model, root / "model.joblib")
            out = root / "out.json"
            rc = main(["--db", str(path), "--model", str(root / "model.joblib"),
                       "--format", "json", "--output", str(out)])
            self.assertEqual(rc, 0)
            payload = json.loads(out.read_text())
            self.assertEqual(payload["results"][0]["status"], "scored")


if __name__ == "__main__":
    unittest.main()
