"""External15 acquisition/panel edges; synthetic fixtures only, no network."""
import csv
import json
from datetime import date, timedelta
from pathlib import Path
import tempfile
import unittest

from scripts.acquire_external15 import (
    AcquisitionError, build_all, build_dataset, download_dataset, load_config,
    parse_day, parse_readme_license, price_to_cents,
)

EU_PRODUCTS = ["country", "product_id", "category", "name", "description", "shop_category",
               "currency", "lowest_price_on_record", "highest_price_on_record", "shops_on_record", "history_starts"]
EU_DAILY = ["country", "product_id", "day", "lowest_price", "shop"]
AUDIT_CFG = {"extreme_drop_ratio": 0.5, "extreme_rise_ratio": 2.0,
             "project_categories": ["dishwasher", "washing machine", "refrigerator", "oven"]}


def write_csv(path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=header)
        writer.writeheader()
        writer.writerows(rows)


def eu_dataset():
    return {"dataset_id": "eu_fixture", "hf_slug": "x/eu", "revision": "abc", "license": "cc-by-4.0", "attribution": "Fixture EU", "source_url": "https://example.invalid/eu",
            "products_file": "products.csv", "daily_file": "daily_prices.csv",
            "mapping": {"products_product_id": "product_id", "products_name": "name",
                        "products_category": "category", "products_currency": "currency",
                        "products_country": "country", "products_country_fixed": "",
                        "products_currency_fixed": "", "daily_product_id": "product_id",
                        "daily_country": "country", "daily_country_fixed": "",
                        "daily_price": "lowest_price", "daily_day": "day", "daily_shop": "shop"}}


def us_dataset():
    return {"dataset_id": "us_fixture", "hf_slug": "x/us", "revision": "def", "license": "cc-by-4.0", "attribution": "Fixture US", "source_url": "https://example.invalid/us",
            "products_file": "products.csv", "daily_file": "daily_prices.csv",
            "mapping": {"products_product_id": "productId", "products_name": "name",
                        "products_category": "category_search", "products_currency": "",
                        "products_country": "", "products_country_fixed": "United States",
                        "products_currency_fixed": "USD", "daily_product_id": "productId",
                        "daily_country": "", "daily_country_fixed": "United States",
                        "daily_price": "price_usd", "daily_day": "day", "daily_shop": "shop"}}


def eu_fixture(root):
    start = date(2026, 1, 1)
    products = [
        {"country": "France", "product_id": "1", "category": "dishwasher", "name": "Dish One",
         "description": "", "shop_category": "", "currency": "EUR", "lowest_price_on_record": "",
         "highest_price_on_record": "", "shops_on_record": "", "history_starts": "2026-01-01"},
        {"country": "France", "product_id": "1", "category": "dishwasher", "name": "Dish Uno",
         "description": "", "shop_category": "", "currency": "EUR", "lowest_price_on_record": "",
         "highest_price_on_record": "", "shops_on_record": "", "history_starts": "2026-01-01"},
        {"country": "Spain", "product_id": "2", "category": "refrigerator", "name": "Fridge",
         "description": "", "shop_category": "", "currency": "EUR", "lowest_price_on_record": "",
         "highest_price_on_record": "", "shops_on_record": "", "history_starts": "2026-01-01"},
    ]
    daily = []
    for offset in range(17):
        day = (start + timedelta(days=offset)).isoformat()
        price, shop = ("0.20", "Beta") if offset == 4 else ("100.00", "Alpha")
        daily.append({"country": "France", "product_id": "1", "day": day, "lowest_price": price, "shop": shop})
    daily[16]["lowest_price"] = "10.005"
    daily.append({"country": "France", "product_id": "1", "day": "2026-01-06", "lowest_price": "90.00", "shop": "Alpha"})
    daily.append({"country": "France", "product_id": "999", "day": "2026-01-01", "lowest_price": "5", "shop": "Alpha"})
    daily.append({"country": "France", "product_id": "1", "day": "2026-02-30", "lowest_price": "5", "shop": "Alpha"})
    daily.append({"country": "France", "product_id": "1", "day": "2026-01-20", "lowest_price": "abc", "shop": "Alpha"})
    daily.append({"country": "France", "product_id": "1", "day": "2026-01-21", "lowest_price": "-1", "shop": "Alpha"})
    daily.append({"country": "France", "product_id": "1", "day": "2026-01-22", "lowest_price": "5", "shop": ""})
    ppath, dpath = root / "products.csv", root / "daily_prices.csv"
    write_csv(ppath, EU_PRODUCTS, products)
    write_csv(dpath, EU_DAILY, daily)
    return ppath, dpath


class PriceAndDayTests(unittest.TestCase):
    def test_price_to_cents_half_up_and_rejects(self):
        self.assertEqual(price_to_cents("1.005"), 101)
        self.assertEqual(price_to_cents("0.20"), 20)
        self.assertEqual(price_to_cents("1299"), 129900)
        self.assertEqual(price_to_cents(103.99), 10399)
        for bad in ("", "abc", "NaN", "Infinity", "0", "0.00", "-3", None, True):
            self.assertIsNone(price_to_cents(bad), bad)

    def test_parse_day_strict_iso(self):
        self.assertEqual(parse_day("2026-01-05"), date(2026, 1, 5))
        for bad in ("2026-02-30", "2026-1-05", "01/05/2026", "", "20260105"):
            self.assertIsNone(parse_day(bad), bad)

    def test_readme_license_frontmatter(self):
        self.assertEqual(parse_readme_license("---\nlicense: cc-by-4.0\n---\nbody"), "cc-by-4.0")
        self.assertIsNone(parse_readme_license("no frontmatter"))
        self.assertIsNone(parse_readme_license("---\ntitle: x\n---\n"))


class EuBuildTests(unittest.TestCase):
    def test_harmonization_rejections_duplicates_and_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            ppath, dpath = eu_fixture(Path(tmp))
            rows, audit = build_dataset(eu_dataset(), ppath, dpath, AUDIT_CFG)
        self.assertEqual(len(rows), 17)
        self.assertEqual(rows[0]["day"], "2026-01-01")
        self.assertEqual(rows[0]["currency"], "EUR")
        self.assertEqual(rows[0]["name"], "Dish One")
        by_day = {r["day"]: r for r in rows}
        self.assertEqual(by_day["2026-01-06"]["price_cents"], 9000)
        self.assertEqual(by_day["2026-01-05"]["price_cents"], 20)
        self.assertEqual(by_day["2026-01-17"]["price_cents"], 1001)
        self.assertEqual(audit["rejected_by_reason"],
                         {"invalid_day": 1, "invalid_price": 2, "missing_shop": 1, "product_not_in_products": 1})
        self.assertEqual(audit["duplicate_product_metadata_keys"][0]["conflicting_fields"], ["name"])
        self.assertEqual(audit["products_without_daily_rows"], [{"country": "Spain", "product_id": "2"}])
        self.assertEqual(audit["rows_with_more_than_2_decimal_places"], 1)
        self.assertEqual(audit["conflicting_shop_day_rows_min_kept"], 1)
        kinds = {(t["day"], t["kind"]) for t in audit["extreme_transitions_flagged_not_excluded"]}
        self.assertIn(("2026-01-05", "drop"), kinds)
        self.assertIn(("2026-01-06", "rise"), kinds)
        stat = audit["per_product"][0]
        self.assertEqual(stat["days_observed"], 17)
        self.assertEqual(stat["missing_days_in_span"], 0)
        self.assertGreaterEqual(stat["complete_15day_windows"], 1)


class UsBuildTests(unittest.TestCase):
    def test_us_fixed_country_currency_and_search_category(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_csv(root / "products.csv",
                      ["productId", "category_search", "name", "description", "categoryName", "days_recorded", "first_recorded", "last_recorded"],
                      [{"productId": "7", "category_search": "laptop", "name": "Lap",
                        "description": "", "categoryName": "Laptops", "days_recorded": "99",
                        "first_recorded": "2026-01-01T00:00:00", "last_recorded": "2026-01-04T00:00:00"}])
            write_csv(root / "daily_prices.csv", ["productId", "day", "shop", "price_usd"],
                      [{"productId": "7", "day": "2026-01-01", "shop": "A", "price_usd": "10"},
                       {"productId": "7", "day": "2026-01-02", "shop": "A", "price_usd": "10"},
                       {"productId": "7", "day": "2026-01-04", "shop": "B", "price_usd": "9.99"}])
            rows, audit = build_dataset(us_dataset(), root / "products.csv", root / "daily_prices.csv", AUDIT_CFG)
        self.assertEqual(rows[0]["country"], "United States")
        self.assertEqual(rows[0]["currency"], "USD")
        self.assertEqual(rows[0]["category"], "laptop")
        self.assertEqual(rows[0]["price_cents"], 1000)
        stat = audit["per_product"][0]
        self.assertEqual(stat["missing_days_in_span"], 1)
        self.assertEqual(stat["max_gap_days"], 2)
        self.assertEqual(stat["shop_switches"], 1)
        self.assertEqual(audit["metadata_reconciliation"]["days_recorded_mismatches"],
                         [{"country": "United States", "product_id": "7", "recorded": 99, "observed": 3}])


class ConfigAndLicenseGateTests(unittest.TestCase):
    def test_repo_config_pins_both_cc_by_datasets(self):
        config = load_config(Path("config/external15.toml"))
        self.assertEqual([d["license"] for d in config["datasets"]], ["cc-by-4.0", "cc-by-4.0"])
        for dataset in config["datasets"]:
            self.assertEqual(len(dataset["revision"]), 40)
            self.assertGreater(len(dataset["daily_sha256"]), 0)

    def test_download_dataset_fails_closed_on_readme_license(self):
        dataset = eu_dataset()
        dataset.update({"products_sha256": "", "daily_sha256": "", "readme_sha256": ""})
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp)
            folder = raw / "eu_fixture"
            folder.mkdir(parents=True)
            (folder / "README.md").write_text("---\nlicense: mit\n---\n", encoding="utf-8")
            (folder / "products.csv").write_text("a\n1\n", encoding="utf-8")
            (folder / "daily_prices.csv").write_text("a\n1\n", encoding="utf-8")
            with self.assertRaises(AcquisitionError):
                download_dataset(dataset, raw, online=False)
            (folder / "README.md").write_text("---\nlicense: cc-by-4.0\n---\n", encoding="utf-8")
            got = download_dataset(dataset, raw, online=False)
        self.assertEqual(got["readme_license"], "cc-by-4.0")
        self.assertEqual(len(got["files"]), 3)


class EndToEndTests(unittest.TestCase):
    def test_build_all_writes_contract_panel_and_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            eu_raw = root / "raw" / "eu_fixture"
            eu_raw.mkdir(parents=True)
            eu_fixture(eu_raw)
            us_raw = root / "raw" / "us_fixture"
            write_csv(us_raw / "products.csv", ["productId", "category_search", "name"],
                      [{"productId": "7", "category_search": "laptop", "name": "Lap"}])
            write_csv(us_raw / "daily_prices.csv", ["productId", "day", "shop", "price_usd"],
                      [{"productId": "7", "day": "2026-01-01", "shop": "A", "price_usd": "10"}])
            config = {"audit": AUDIT_CFG, "datasets": [eu_dataset(), us_dataset()]}
            panel = root / "out" / "panel.csv"
            audit_path = root / "out" / "audit.json"
            audit = build_all(config, root / "raw", panel, audit_path, "2026-01-01T00:00:00Z", {})
            with panel.open(newline="", encoding="utf-8") as handle:
                reader = csv.DictReader(handle)
                rows = list(reader)
                header = reader.fieldnames
            saved = json.loads(audit_path.read_text(encoding="utf-8"))
        self.assertEqual(header, ["country", "product_id", "name", "category", "currency", "day", "price_cents", "shop"])
        self.assertEqual(len(rows), 18)
        self.assertTrue(all(r["price_cents"].isdigit() for r in rows))
        self.assertEqual(saved["panel_summary"]["rows"], 18)
        self.assertEqual(saved["panel_sha256"], audit["panel_sha256"])
        self.assertEqual(saved["appliance_coverage"]["project_categories_exact_match"]["dishwasher"]["products"], 1)
        self.assertEqual(saved["appliance_coverage"]["project_categories_exact_match"]["washing machine"]["products"], 0)


if __name__ == "__main__":
    unittest.main()
