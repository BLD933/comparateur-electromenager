import importlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from appliance_compare.schema import initialize_database

# Adapters that write a raw sidecar and persist price observations.
RETAILERS = (
    "digitronics",
    "electroclub",
    "electroplace",
    "electromax",
    "goldvision",
    "daiko",
    "jumia",
    "oceanmaroc",
)
CAPTURED_AT_UTC = "2026-01-02T03:04:05Z"
PRODUCT_URL = "https://example.invalid/product"


class SaveRawTimestampTests(unittest.TestCase):
    def test_sidecar_uses_the_captured_timestamp(self):
        for retailer in RETAILERS:
            module = importlib.import_module(f"appliance_compare.sources.{retailer}")
            with self.subTest(retailer=retailer), tempfile.TemporaryDirectory() as tmp:
                raw_path = module._save_raw(
                    Path(tmp), retailer, PRODUCT_URL, b"<html>ok</html>",
                    collected_at_utc=CAPTURED_AT_UTC,
                )
                path = Path(raw_path)
                self.assertEqual(path.parent.name, "2026-01-02")
                self.assertTrue(path.name.startswith("030405"))
                metadata = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
                self.assertEqual(metadata["collected_at_utc"], CAPTURED_AT_UTC)


class ObservationTimestampTests(unittest.TestCase):
    def test_collected_at_utc_is_the_captured_timestamp_not_persist_time(self):
        for retailer in RETAILERS:
            module = importlib.import_module(f"appliance_compare.sources.{retailer}")
            with self.subTest(retailer=retailer), tempfile.TemporaryDirectory() as tmp:
                db_path = Path(tmp) / "catalog.sqlite"
                initialize_database(db_path)
                with sqlite3.connect(db_path) as db:
                    module._upsert_observation(db, "listing_1", {
                        "observed_at_utc": CAPTURED_AT_UTC,
                        "collected_at_utc": CAPTURED_AT_UTC,
                        "price_mad_cents": 100,
                        "availability_status": "available",
                        "source_url": PRODUCT_URL,
                        "raw_path": "raw.html",
                    })
                    row = db.execute(
                        "SELECT observed_at_utc, collected_at_utc FROM price_observations"
                    ).fetchone()
                self.assertEqual(row, (CAPTURED_AT_UTC, CAPTURED_AT_UTC))


if __name__ == "__main__":
    unittest.main()
