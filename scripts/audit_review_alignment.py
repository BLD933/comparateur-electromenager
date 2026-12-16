"""Diagnostic alignment audit of declared review files against the run13 catalog.

From the repository root (Python 3.12 / pinned .venv):

    .venv/bin/python scripts/audit_review_alignment.py --output-dir <new-directory>

This is a read-only diagnostic, not gold and not an activation path. It loads
the run13 catalog through ``load_catalog(root, annotations=None)`` so no
annotation file is enabled, then evaluates the two declaration files that
``appliance_compare.review_audit`` checks -- ``paires_confirmees.csv`` and
``data/processed/matching_review_needed_20261211/confirmed_annotations_merged.csv``
-- with the same ``confirmed_counts`` gate and the same per-group diagnostic
used by the methodology page.

Nothing is written unless ``--output-dir`` names a new directory; without it
the JSON report is printed to stdout only. Existing output directories are
never overwritten. Annotations, SQLite snapshots and raw evidence are only
read, never mutated, and no label is promoted: ``annotations_enabled`` and
``15_day_labels_supported`` are always reported as ``false``. Reviewer names
in a CSV declare provenance; they do not authenticate a person.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from appliance_compare.app_data import load_catalog

REPORT_FILENAME = "review_alignment.json"
REVIEWER_LIMITATION = ("Explicit CSV reviewer declarations are not authentication "
                       "of the human reviewer.")
EMPTY_STATS = {"active": 0, "multi_usable": 0, "categories": {}, "retailers": {}}


def evaluation_summary(result: dict, stats: dict | None = None) -> dict:
    """JSON-safe counts/provenance extracted from one ``_evaluate`` result."""
    stats = stats or EMPTY_STATS
    return {
        "path": result.get("path", ""),
        "exists": bool(result.get("exists")),
        "rows": result.get("rows", 0),
        "positive_pairs": result.get("positive_pairs", 0),
        "negative_pairs": result.get("negative_pairs", 0),
        "declared_groups": result.get("declared_groups", 0),
        "accepted_by_confirmed_counts": bool(result.get("accepted")),
        "accepted_groups": result.get("groups_count", 0) if result.get("accepted") else 0,
        "error": result.get("error"),
        "reviewers": dict(result.get("reviewers") or {}),
        "reviewer_labels": dict(result.get("reviewer_labels") or {}),
        "active_groups": stats.get("active", 0),
        "multi_usable_groups": stats.get("multi_usable", 0),
        "categories": dict(stats.get("categories") or {}),
        "retailers": dict(stats.get("retailers") or {}),
        "groups": list(result.get("groups") or []),
    }


def diagnosis_summary(diagnosis: dict) -> dict:
    """JSON-safe per-group rejection causes from one ``_diagnose`` result."""
    return {
        "declared_groups": diagnosis.get("declared", 0),
        "compatible_groups": len(diagnosis.get("compatible") or []),
        "rejected_groups": len(diagnosis.get("rejected") or []),
        "rejection_causes": dict(diagnosis.get("causes") or {}),
        "compatible_stats": dict(diagnosis.get("compatible_stats") or EMPTY_STATS),
        "rejected": list(diagnosis.get("rejected") or []),
        "compatible": list(diagnosis.get("compatible") or []),
    }


def catalog_quality_summary(quality: dict) -> dict:
    """Signal counts from ``catalog_quality`` without the per-offer index."""
    return {
        "total_offers": quality.get("total", 0),
        "usable_offers": quality.get("usable", 0),
        "missing_reference": quality.get("missing_reference", 0),
        "missing_brand": quality.get("missing_brand", 0),
        "missing_capacity": quality.get("missing_capacity", 0),
        "missing_energy": quality.get("missing_energy", 0),
        "price_outliers": len(quality.get("price_outliers") or []),
        "suspected_accessories": len(quality.get("accessories") or []),
        "duplicate_retailer_keys": len(quality.get("duplicate_retailer_keys") or []),
        "duplicate_urls": len(quality.get("duplicate_urls") or []),
        "duplicate_listing_ids": quality.get("duplicate_listing_ids", 0),
        "recommendations": list(quality.get("recommendations") or []),
        "by_category": list(quality.get("by_category") or []),
    }


def build_report(root: Path, catalog: dict) -> dict:
    """Assemble the diagnostic report; reads files, mutates nothing."""
    # Same gates as the methodology page; imported here so the pure summary
    # helpers above stay usable without the Streamlit dependency.
    from appliance_compare import review_audit

    eligible = catalog.get("eligible") or {}
    offers = {row["listing_id"]: row for row in catalog.get("offers") or []
              if row.get("listing_id")}
    files = {}
    for rel in (review_audit.CLAIM_PATH, review_audit.VERIFIED_PATH):
        result = review_audit._evaluate(root, rel, eligible)
        stats = (review_audit._stats(result.get("groups") or [], offers)
                 if result.get("accepted") else dict(EMPTY_STATS))
        entry = evaluation_summary(result, stats)
        try:
            entry["diagnosis"] = diagnosis_summary(
                review_audit._diagnose(root, rel, eligible, offers))
        except Exception as exc:  # diagnostic only; the gate verdict above stands
            entry["diagnosis"] = {"error": str(exc)}
        files[str(rel)] = entry
    claim = files[str(review_audit.CLAIM_PATH)]
    merged = files[str(review_audit.VERIFIED_PATH)]
    counts = dict(catalog.get("counts") or {})
    return {
        "artifact": "audit_review_alignment",
        "diagnostic_only": True,
        "is_gold_standard": False,
        "annotations_enabled": False,
        "annotations_source": None,
        "labels_promoted": False,
        "15_day_labels_supported": False,
        "fifteen_day_labels_supported": False,
        "catalog": {
            "source": "run13 via load_catalog(root, annotations=None)",
            "counts": counts,
            "confirmed_memberships_active": len(catalog.get("confirmed_memberships") or {}),
            "eligible_listings": len(eligible),
            "offers": len(offers),
        },
        "files": files,
        "claim_file": claim,
        "merged_file": merged,
        "rejection_causes": {
            path: entry.get("diagnosis", {}).get("rejection_causes", {}) if isinstance(
                entry.get("diagnosis"), dict) else {}
            for path, entry in files.items()},
        "reviewer_provenance": {
            path: {"reviewers": entry["reviewers"],
                   "reviewer_labels": entry["reviewer_labels"],
                   "limitation": REVIEWER_LIMITATION}
            for path, entry in files.items()},
        "catalog_quality": catalog_quality_summary(review_audit.catalog_quality(catalog)),
        "limitations": [
            "Diagnostic only: this report is not gold and activates no annotation file.",
            REVIEWER_LIMITATION,
            "Per-group diagnosis mirrors the final gate checks; it accepts nothing.",
            "Signed/assisted negative pairs are not independent gold validation.",
            "No supported Moroccan 15-day price-drop labels are established here.",
        ],
    }


def write_report(report: dict, output_dir: Path) -> Path:
    """Write ``review_alignment.json`` into a new directory; refuse overwrites."""
    if output_dir.exists():
        raise FileExistsError(f"choose a new output directory; refusing to overwrite {output_dir}")
    output_dir.mkdir(parents=True)
    path = output_dir / REPORT_FILENAME
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1],
                        help="repository root holding run13 and the declaration files")
    parser.add_argument("--output-dir", type=Path, default=None,
                        help="new directory for review_alignment.json; "
                             "omit to print JSON to stdout and write nothing")
    args = parser.parse_args(argv)
    if args.output_dir is not None and args.output_dir.exists():
        parser.error(f"choose a new output directory; refusing to overwrite {args.output_dir}")
    # annotations=None is the point: no declaration file is enabled by this audit.
    catalog = load_catalog(args.root, annotations=None)
    report = build_report(args.root, catalog)
    if args.output_dir is None:
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(write_report(report, args.output_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
