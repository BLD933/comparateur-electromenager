"""Panel preparation, gated dedicated adapters, and honest coverage.

Used by the two scheduled panel workflows. Network access happens only
inside a dedicated adapter, invoked only after its config gates pass.
"""

from __future__ import annotations

import argparse
import csv
import importlib
import json
import sqlite3
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from appliance_compare.collection import gate_error, load_sources, utc_now

# Dedicated adapters sleep a fixed 5s after each request (12/min ceiling).
# That honours configured allowances >= 12/min; a stricter allowance
# (numerically < 12) cannot be honoured at that fixed pacing, so block.
MIN_DEDICATED_RPM = 12
DEFAULT_DEDICATED = ("goldvision", "electroclub")


def read_panel(path):
    with Path(path).open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    if not rows or not {"listing_id", "retailer_id"}.issubset(rows[0]):
        raise ValueError("panel CSV must contain listing_id and retailer_id columns")
    seen = set()
    for row in rows:
        lid, rid = row["listing_id"].strip(), row["retailer_id"].strip()
        if not lid or not rid:
            raise ValueError("panel CSV contains an empty listing_id or retailer_id")
        if lid in seen:
            raise ValueError(f"panel CSV contains duplicate listing_id {lid}")
        seen.add(lid)
        row["listing_id"], row["retailer_id"] = lid, rid
    return rows


def split_panel(rows, dedicated=(), deferred=()):
    dedicated, deferred = set(dedicated), set(deferred)
    both = dedicated & deferred
    if both:
        raise ValueError(f"retailers cannot be both dedicated and deferred: {sorted(both)}")
    counts = Counter(r["retailer_id"] for r in rows)
    primary = [r for r in rows if r["retailer_id"] not in dedicated | deferred]
    expected = {}
    for rid, n in sorted(counts.items()):
        if rid in dedicated:
            path, reason = "dedicated", "dedicated_adapter_not_primary_parser"
        elif rid in deferred:
            path, reason = "deferred", "excluded_from_this_run_by_schedule_design"
        else:
            path, reason = "primary", "refresh_known_selection"
        expected[rid] = {"expected_listings": n, "path": path, "reason": reason}
    return primary, {
        "total_listings": len(rows),
        "primary_listings": len(primary),
        "retailers": expected,
        "requested_absent": {
            "dedicated": sorted(dedicated - set(counts)),
            "deferred": sorted(deferred - set(counts)),
        },
    }


def cmd_prepare(args):
    rows = read_panel(args.panel)
    primary, expected = split_panel(
        rows,
        dedicated=[x for x in args.dedicated.split(",") if x] if args.dedicated else [],
        deferred=[x for x in args.deferred.split(",") if x] if args.deferred else [],
    )
    out = Path(args.primary_out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["listing_id", "retailer_id"])
        w.writeheader()
        w.writerows(primary)
    exp_path = Path(args.expected_out)
    exp_path.parent.mkdir(parents=True, exist_ok=True)
    exp_path.write_text(json.dumps({"panel": str(args.panel), **expected}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"panel: {expected['total_listings']} listings; primary: {len(primary)}; "
          f"dedicated/deferred retailers excluded from primary: "
          f"{[r for r, v in expected['retailers'].items() if v['path'] != 'primary']}")
    return 0


def _dedicated_today(db_path, retailer_id, run_at, listing_ids=None):
    if listing_ids is not None and not listing_ids:
        return 0
    parser = f"{retailer_id}_v1"
    ids = sorted(set(listing_ids)) if listing_ids is not None else None
    try:
        with sqlite3.connect(db_path) as db:
            if ids is None:
                return db.execute(
                    "SELECT COUNT(DISTINCT listing_id) FROM price_observations "
                    "WHERE parser_version=? AND substr(observed_at_utc,1,10)=? "
                    "AND availability_status!='collection_failed'",
                    (parser, run_at[:10]),
                ).fetchone()[0]
            placeholders = ",".join("?" for _ in ids)
            return db.execute(
                f"SELECT COUNT(DISTINCT listing_id) FROM price_observations "
                f"WHERE parser_version=? AND substr(observed_at_utc,1,10)=? "
                f"AND availability_status!='collection_failed' AND listing_id IN ({placeholders})",
                (parser, run_at[:10], *ids),
            ).fetchone()[0]
    except sqlite3.Error:
        return 0


def collect_dedicated(sources, retailers, raw_dir, db_path, report_dir, max_per_category=10, run_at=None, loader=None, panel_listing_ids_by_retailer=None):
    """Run dedicated adapters sequentially; gated/blocked retailers get a report, never a fetch."""
    run_at = run_at or utc_now()
    report_dir = Path(report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    by_id = {s["retailer_id"]: s for s in sources}
    reports = []
    for rid in retailers:
        source = by_id.get(rid)
        detail = {"retailer_id": rid, "run_at_utc": run_at, "scope": "dedicated_discovery"}
        reason = None
        if source is None:
            reason = "retailer not present in config"
        else:
            reason = gate_error(source)
            if not reason and source["allowed_requests_per_minute"] < MIN_DEDICATED_RPM:
                reason = (f"configured rate {source['allowed_requests_per_minute']}/min is stricter than "
                          f"dedicated adapter fixed pacing (12/min ceiling)")
        if reason:
            detail.update(source_url=source["source_url"] if source else None,
                          request_status="blocked", successful_parses=0,
                          successful_today_listings=_dedicated_today(
                              db_path, rid, run_at,
                              (panel_listing_ids_by_retailer or {}).get(rid)),
                          error=f"{rid}: {reason}; no request made")
            print(f"{rid}: blocked ({reason}); no request made", flush=True)
        else:
            try:
                module = loader(source) if loader else importlib.import_module(source["parser_module"])
                report = module.collect(run_at, Path(raw_dir), Path(db_path), max_per_category=max_per_category)
                detail.update(source_url=report.source_url, request_status=report.request_status,
                              successful_parses=report.listing_count,
                              priced_observations=report.observation_count, error=report.error,
                              successful_today_listings=_dedicated_today(
                                  db_path, rid, run_at,
                                  (panel_listing_ids_by_retailer or {}).get(rid)))
            except Exception as exc:  # keep other retailers/report durable
                detail.update(source_url=source["source_url"], request_status="failed",
                              successful_parses=0,
                              successful_today_listings=_dedicated_today(
                                  db_path, rid, run_at,
                                  (panel_listing_ids_by_retailer or {}).get(rid)),
                              error=f"{rid}: adapter error: {type(exc).__name__}: {exc}")
            print(f"{rid}: {detail['request_status']}; {detail['successful_parses']} parsed", flush=True)
        (report_dir / f"{rid}.json").write_text(json.dumps(detail, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        reports.append(detail)
    ok = all(r["request_status"] in {"success", "partial"} and r["successful_parses"] > 0 for r in reports)
    return reports, (0 if ok else 2)


def cmd_dedicated(args):
    sources = load_sources(args.config)
    retailers = [x for x in args.retailers.split(",") if x] or list(DEFAULT_DEDICATED)
    panel_ids = None
    if args.panel:
        panel_ids = {}
        for row in read_panel(args.panel):
            panel_ids.setdefault(row["retailer_id"], []).append(row["listing_id"])
    _, code = collect_dedicated(sources, retailers, args.raw_dir, args.db, args.source_report_dir,
                                max_per_category=args.max_per_category,
                                panel_listing_ids_by_retailer=panel_ids)
    return code


def evaluate_coverage(expected, source_dir):
    """Pure coverage evaluation over an expected-panel dict and per-retailer report dir."""
    source_dir = Path(source_dir)
    retailers, failed, partial_notes = {}, [], []
    for rid, exp in sorted(expected["retailers"].items()):
        path_kind, n = exp["path"], exp["expected_listings"]
        entry = {"expected_listings": n, "path": path_kind, "reason": exp["reason"]}
        if path_kind == "deferred":
            entry.update(status="deferred_not_run", successful_today_listings=0)
            retailers[rid] = entry
            partial_notes.append(f"{rid}: {n} panel listings deferred by schedule design (not run here)")
            continue
        report_path = source_dir / f"{rid}.json"
        if not report_path.exists():
            entry.update(status="missing_report", successful_today_listings=0)
            failed.append(rid)
            retailers[rid] = entry
            continue
        rep = json.loads(report_path.read_text(encoding="utf-8"))
        today = rep.get("successful_today_listings")
        if today is None:  # legacy report shape
            today = rep.get("successful_parses", 0)
        entry.update(
            request_status=rep.get("request_status"),
            successful_this_run=rep.get("successful_parses", 0),
            attempted_this_run=rep.get("attempted_listings"),
            preexisting_successful_today_listings=rep.get("preexisting_successful_today_listings", 0),
            successful_today_listings=today,
            http_requests=rep.get("http_requests"),
        )
        skipped = rep.get("skipped_listings")
        if skipped is not None:
            entry["not_attempted_or_completed_before_run"] = skipped
        if rep.get("request_status") == "blocked" or today == 0:
            entry["status"] = "zero_successful_today"
            failed.append(rid)
        elif path_kind == "dedicated":
            entry["status"] = "covered_dedicated_discovery_today"
            if today < n:
                partial_notes.append(
                    f"{rid}: dedicated discovery parsed {today} listings today vs {n} panel listings; "
                    "dedicated path is discovery-scoped, not panel-targeted")
        elif rep.get("successful_parses", 0) == 0 and entry["preexisting_successful_today_listings"]:
            entry["status"] = "covered_already_completed_today"
        elif rep.get("request_status") == "partial":
            entry["status"] = "partial"
            partial_notes.append(f"{rid}: partial run ({today}/{n} listings with a successful parse today)")
        else:
            entry["status"] = "covered_today"
            if today < n:
                partial_notes.append(f"{rid}: {today}/{n} panel listings parsed today (rest failed or not attempted)")
        retailers[rid] = entry
    overall = "failed" if failed else "partial" if partial_notes else "complete"
    return {"total_listings": expected.get("total_listings"), "retailers": retailers,
            "missing_or_zero_parse_retailers": failed, "partial_notes": partial_notes,
            "overall_status": overall}


def cmd_coverage(args):
    expected = json.loads(Path(args.expected).read_text(encoding="utf-8"))
    result = evaluate_coverage(expected, args.source_report_dir)
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"overall_status": result["overall_status"],
                      "missing_or_zero_parse_retailers": result["missing_or_zero_parse_retailers"],
                      "partial_notes": result["partial_notes"]}, ensure_ascii=False, indent=2))
    if args.fail_on_zero and result["missing_or_zero_parse_retailers"]:
        return 1
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("prepare")
    a.add_argument("--panel", type=Path, required=True)
    a.add_argument("--primary-out", type=Path, required=True)
    a.add_argument("--expected-out", type=Path, required=True)
    a.add_argument("--dedicated", default="", help="comma-separated retailers via dedicated adapters")
    a.add_argument("--deferred", default="", help="comma-separated retailers excluded by schedule design")
    a.set_defaults(fn=cmd_prepare)
    b = sub.add_parser("dedicated")
    b.add_argument("--config", type=Path, default=Path("config/sources.toml"))
    b.add_argument("--db", type=Path, required=True)
    b.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    b.add_argument("--source-report-dir", type=Path, required=True)
    b.add_argument("--panel", type=Path, help="scheduled panel CSV; dedicated coverage is counted only for its listing IDs")
    b.add_argument("--retailers", default=",".join(DEFAULT_DEDICATED))
    b.add_argument("--max-per-category", type=int, default=10)
    b.set_defaults(fn=cmd_dedicated)
    c = sub.add_parser("coverage")
    c.add_argument("--expected", type=Path, required=True)
    c.add_argument("--source-report-dir", type=Path, required=True)
    c.add_argument("--output", type=Path, required=True)
    c.add_argument("--fail-on-zero", action="store_true")
    c.set_defaults(fn=cmd_coverage)
    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
