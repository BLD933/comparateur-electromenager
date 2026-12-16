"""audit_review_alignment diagnostic: fixtures are not human review or gold."""
from contextlib import redirect_stdout
import csv
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.audit_review_alignment import (
    build_report, catalog_quality_summary, evaluation_summary, main, write_report,
)

ANNOTATION_FIELDS = ("listing_id_a", "listing_id_b", "label", "variant_mismatch",
                     "canonical_group_id", "reviewer", "review_status",
                     "confirmation_basis", "reviewed_at_utc", "review_notes")


def listing(listing_id, retailer, reference="WAN28", finish="inox", **changes):
    row = dict(
        listing_id=listing_id, retailer_id=retailer,
        product_url=f"https://{retailer}.test/{listing_id}",
        raw_title=f"Bosch lave-linge {reference}",
        raw_model=reference, normalized_brand="bosch",
        prepared_category="washing_machine", prepared_reference=reference,
        prepared_capacity="8", capacity_unit="kg", finish_tokens=finish,
        review_flags="", raw_energy_class="A", price_mad_cents="499900",
        usable_available_offer="1", availability_status="available",
        observed_at_utc="2026-12-10T00:00:00Z",
    )
    row.update(changes)
    return row


def annotation(a, b, group, reviewer="Test Reviewer", **changes):
    row = dict(listing_id_a=a, listing_id_b=b, label="1", variant_mismatch="0",
               canonical_group_id=group, reviewer=reviewer,
               review_status="confirmed", confirmation_basis="independent_human_review",
               reviewed_at_utc="2026-12-05T00:00:00+00:00", review_notes="")
    row.update(changes)
    return row


class AuditReviewAlignmentTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        # Compatible cross-retailer pair (claim file) + finish-conflicting pair (merged file).
        self.offers = [
            listing("a1", "r1"),
            listing("b1", "r2"),
            listing("c1", "r1", reference="WAX32", finish="silver"),
            listing("c2", "r2", reference="WAX32", finish="black"),
        ]
        self.catalog = {
            "offers": self.offers,
            "eligible": {row["listing_id"]: row for row in self.offers},
            "confirmed_memberships": {},
            "counts": {"in_scope_listings": 4, "primary_parser_accepted": 4,
                       "available_priced_offers": 4, "provisional_exact_groups": 2,
                       "confirmed_products": 0},
        }
        self.write_annotations(self.root / "paires_confirmees.csv",
                               [annotation("a1", "b1", "claim_group")])
        merged_dir = self.root / "data/processed/matching_review_needed_20261211"
        merged_dir.mkdir(parents=True)
        self.write_annotations(merged_dir / "confirmed_annotations_merged.csv",
                               [annotation("c1", "c2", "merged_group", reviewer="Other Reviewer")])

    @staticmethod
    def write_annotations(path, rows):
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=ANNOTATION_FIELDS)
            writer.writeheader()
            writer.writerows(rows)

    def write_run13_catalog(self):
        catalog_dir = self.root / "data/processed/run13_catalog"
        catalog_dir.mkdir(parents=True, exist_ok=True)
        scoped, primary = [], []
        for row in self.offers:
            scoped.append({**row, "scope_status": "in_scope", "source_type": "retailer",
                           "reference_source": "raw_model"})
            primary.append({**row, "primary_offer_status": "primary_parser_accepted"})
        for name, rows in (("scoped_listings.csv", scoped),
                           ("primary_offer_listings.csv", primary)):
            fields = sorted({key for row in rows for key in row})
            with (catalog_dir / name).open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=fields)
                writer.writeheader()
                writer.writerows(rows)

    # --- pure summary helpers -------------------------------------------------
    def test_evaluation_summary_defaults(self):
        summary = evaluation_summary({"path": "paires_confirmees.csv", "exists": True, "rows": 1})
        self.assertFalse(summary["accepted_by_confirmed_counts"])
        self.assertEqual(summary["active_groups"], 0)
        self.assertEqual(summary["multi_usable_groups"], 0)
        self.assertEqual(summary["reviewers"], {})

    def test_catalog_quality_summary_strips_offer_index(self):
        summary = catalog_quality_summary({
            "total": 2, "usable": 1, "missing_reference": 1, "missing_brand": 0,
            "missing_capacity": 0, "missing_energy": 0, "price_outliers": [{"listing_id": "x"}],
            "accessories": [], "duplicate_retailer_keys": [], "duplicate_urls": [["a", "b"]],
            "duplicate_listing_ids": 0, "recommendations": ["x"], "by_category": [],
            "offers_by_id": {"x": {"price_mad_cents": "1"}}})
        self.assertNotIn("offers_by_id", summary)
        self.assertEqual(summary["price_outliers"], 1)
        self.assertEqual(summary["duplicate_urls"], 1)

    # --- build_report over temporary fixtures --------------------------------
    def test_build_report_booleans_causes_and_provenance(self):
        report = build_report(self.root, self.catalog)
        json.dumps(report)  # report must be JSON-serializable
        self.assertIs(report["annotations_enabled"], False)
        self.assertIs(report["15_day_labels_supported"], False)
        self.assertTrue(report["diagnostic_only"])
        self.assertFalse(report["is_gold_standard"])
        self.assertFalse(report["labels_promoted"])
        self.assertEqual(report["catalog"]["confirmed_memberships_active"], 0)

        claim = report["claim_file"]
        self.assertTrue(claim["exists"])
        self.assertEqual(claim["positive_pairs"], 1)
        self.assertTrue(claim["accepted_by_confirmed_counts"])
        self.assertEqual(claim["reviewers"], {"Test Reviewer": 1})
        self.assertEqual(claim["active_groups"], 1)
        self.assertEqual(claim["multi_usable_groups"], 1)
        self.assertEqual(claim["diagnosis"]["compatible_groups"], 1)
        self.assertEqual(claim["diagnosis"]["rejection_causes"], {"compatible isolément": 1})

        merged = report["merged_file"]
        self.assertFalse(merged["accepted_by_confirmed_counts"])
        self.assertIn("contradictory", merged["error"])
        self.assertEqual(merged["reviewers"], {"Other Reviewer": 1})
        self.assertEqual(merged["diagnosis"]["rejected_groups"], 1)
        self.assertEqual(merged["diagnosis"]["rejection_causes"],
                         {"preuves contradictoires entre paires (variante)": 1})
        self.assertIn("finish_conflict", merged["diagnosis"]["rejected"][0]["flags"])

        quality = report["catalog_quality"]
        self.assertEqual(quality["total_offers"], 4)
        self.assertEqual(quality["usable_offers"], 4)
        self.assertTrue(any("diagnostic only" in text.lower() for text in report["limitations"]))

    def test_build_report_missing_files(self):
        report = build_report(self.root / "elsewhere", self.catalog)
        self.assertFalse(report["claim_file"]["exists"])
        self.assertFalse(report["merged_file"]["exists"])
        self.assertEqual(report["claim_file"]["rows"], 0)

    # --- CLI / file writing ----------------------------------------------------
    def test_write_report_refuses_existing_directory(self):
        out = self.root / "report_out"
        out.mkdir()
        with self.assertRaises(FileExistsError):
            write_report({}, out)
        self.assertEqual(list(out.iterdir()), [])

    def test_main_stdout_only_without_output_dir(self):
        self.write_run13_catalog()
        before = self.root / "paires_confirmees.csv"
        mtime = before.stat().st_mtime_ns
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            self.assertEqual(main(["--root", str(self.root)]), 0)
        report = json.loads(stdout.getvalue())
        self.assertIs(report["annotations_enabled"], False)
        self.assertIs(report["15_day_labels_supported"], False)
        self.assertEqual(before.stat().st_mtime_ns, mtime)
        self.assertFalse((self.root / "review_alignment.json").exists())

    def test_main_writes_json_only_to_new_output_dir(self):
        self.write_run13_catalog()
        out = self.root / "alignment_out"
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            self.assertEqual(main(["--root", str(self.root), "--output-dir", str(out)]), 0)
        written = out / "review_alignment.json"
        self.assertTrue(written.is_file())
        report = json.loads(written.read_text(encoding="utf-8"))
        self.assertIs(report["annotations_enabled"], False)
        self.assertEqual(report["merged_file"]["diagnosis"]["rejected_groups"], 1)
        # Second run into the same directory is refused, never overwritten.
        with redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            main(["--root", str(self.root), "--output-dir", str(out)])


if __name__ == "__main__":
    unittest.main()
