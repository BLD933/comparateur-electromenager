import json
import tempfile
import unittest
import sqlite3
from pathlib import Path
from unittest.mock import Mock

from scripts.panel_run import _dedicated_today, collect_dedicated, evaluate_coverage, read_panel, split_panel


def source(rid, **over):
    base = {"retailer_id": rid, "source_url": f"https://{rid}.test/", "source_type": "retailer",
            "access_status": "verified_accessible", "retention_status": "user_reported_granted",
            "selected": True, "allowed_requests_per_minute": 12,
            "parser_module": f"appliance_compare.sources.{rid}"}
    return {**base, **over}


class SplitPanelTests(unittest.TestCase):
    def test_dedicated_and_deferred_are_excluded_and_counted(self):
        rows = ([{"listing_id": f"p{i}", "retailer_id": "primary"} for i in range(2)]
                + [{"listing_id": "g1", "retailer_id": "goldvision"}]
                + [{"listing_id": "e1", "retailer_id": "electroclub"}])
        primary, expected = split_panel(rows, dedicated=["goldvision"], deferred=["electroclub"])
        self.assertEqual([r["listing_id"] for r in primary], ["p0", "p1"])
        self.assertEqual(expected["retailers"]["goldvision"]["path"], "dedicated")
        self.assertEqual(expected["retailers"]["electroclub"]["path"], "deferred")
        self.assertEqual(expected["total_listings"], 4)

    def test_duplicate_and_empty_panel_rows_are_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "panel.csv"
            path.write_text("listing_id,retailer_id\na,x\na,x\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                read_panel(path)


class DedicatedGateTests(unittest.TestCase):
    def test_gated_retailers_never_invoke_adapter_but_get_blocked_reports(self):
        gated = source("goldvision", selected=False)
        slow = source("electroclub", allowed_requests_per_minute=6)
        loader = Mock()
        with tempfile.TemporaryDirectory() as td:
            reports, code = collect_dedicated(
                [gated, slow], ["goldvision", "electroclub"], Path(td) / "raw",
                Path(td) / "db.sqlite", Path(td) / "reports", loader=loader)
            loader.assert_not_called()
            self.assertEqual(code, 2)
            self.assertEqual([r["request_status"] for r in reports], ["blocked", "blocked"])
            self.assertIn("no request made", reports[0]["error"])
            self.assertIn("stricter", reports[1]["error"])
            self.assertTrue((Path(td) / "reports" / "goldvision.json").exists())

    def test_dedicated_today_counts_only_panel_listings(self):
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "catalog.sqlite"
            with sqlite3.connect(db) as con:
                con.execute("CREATE TABLE price_observations (listing_id TEXT, observed_at_utc TEXT, availability_status TEXT, parser_version TEXT)")
                con.executemany("INSERT INTO price_observations VALUES (?,?,?,?)", [
                    ("panel-1", "2026-12-14T01:00:00Z", "available", "goldvision_v1"),
                    ("panel-2", "2026-12-14T02:00:00Z", "collection_failed", "goldvision_v1"),
                    ("discovery-only", "2026-12-14T03:00:00Z", "available", "goldvision_v1"),
                    ("panel-1", "2026-12-13T03:00:00Z", "available", "goldvision_v1"),
                ])
            self.assertEqual(_dedicated_today(db, "goldvision", "2026-12-14T04:00:00Z", ["panel-1", "panel-2"]), 1)
            self.assertEqual(_dedicated_today(db, "goldvision", "2026-12-14T04:00:00Z"), 2)

    def test_adapter_exception_is_recorded_not_raised(self):
        def loader(_source):
            raise RuntimeError("boom")
        with tempfile.TemporaryDirectory() as td:
            reports, code = collect_dedicated(
                [source("goldvision")], ["goldvision"], Path(td) / "raw",
                Path(td) / "db.sqlite", Path(td) / "reports", loader=loader)
        self.assertEqual(code, 2)
        self.assertEqual(reports[0]["request_status"], "failed")


class CoverageTests(unittest.TestCase):
    def expected(self):
        return {"total_listings": 5, "retailers": {
            "primary": {"expected_listings": 3, "path": "primary", "reason": "refresh_known_selection"},
            "goldvision": {"expected_listings": 1, "path": "dedicated", "reason": "dedicated_adapter_not_primary_parser"},
            "electroclub": {"expected_listings": 1, "path": "deferred", "reason": "excluded_from_this_run_by_schedule_design"},
        }}

    def write(self, directory, rid, **kw):
        (Path(directory) / f"{rid}.json").write_text(json.dumps(kw), encoding="utf-8")

    def test_missing_and_zero_reports_fail_deferred_does_not(self):
        with tempfile.TemporaryDirectory() as td:
            self.write(td, "primary", request_status="failed", successful_parses=0,
                       successful_today_listings=0, attempted_listings=3, skipped_listings=0)
            result = evaluate_coverage(self.expected(), td)
        self.assertEqual(result["overall_status"], "failed")
        self.assertEqual(result["missing_or_zero_parse_retailers"], ["goldvision", "primary"])
        self.assertEqual(result["retailers"]["electroclub"]["status"], "deferred_not_run")

    def test_already_completed_today_counts_as_covered(self):
        with tempfile.TemporaryDirectory() as td:
            self.write(td, "primary", request_status="skipped", successful_parses=0,
                       successful_today_listings=3, preexisting_successful_today_listings=3,
                       attempted_listings=0, skipped_listings=3)
            self.write(td, "goldvision", request_status="partial", successful_parses=1,
                       successful_today_listings=1)
            result = evaluate_coverage(self.expected(), td)
        self.assertEqual(result["retailers"]["primary"]["status"], "covered_already_completed_today")
        self.assertEqual(result["missing_or_zero_parse_retailers"], [])
        self.assertEqual(result["overall_status"], "partial")  # electroclub deferred

    def test_dedicated_smaller_than_panel_is_partial_not_failed(self):
        exp = self.expected()
        exp["retailers"]["goldvision"]["expected_listings"] = 20
        with tempfile.TemporaryDirectory() as td:
            self.write(td, "primary", request_status="success", successful_parses=3,
                       successful_today_listings=3, attempted_listings=3)
            self.write(td, "goldvision", request_status="success", successful_parses=2,
                       successful_today_listings=2)
            result = evaluate_coverage(exp, td)
        self.assertEqual(result["missing_or_zero_parse_retailers"], [])
        self.assertTrue(any("dedicated discovery" in n for n in result["partial_notes"]))


if __name__ == "__main__":
    unittest.main()
