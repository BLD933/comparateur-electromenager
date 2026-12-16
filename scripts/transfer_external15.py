"""Offline Moroccan transfer of the external 15-day price-drop model (v1).

Experimental only: the model was trained on non-Moroccan daily minima and is
unvalidated in Morocco. Scores are never buy/wait recommendations.

Input scope is deliberately narrow ("confirmed fixed-scope local daily
market minima only"): the catalog SQLite's canonical (confirmed) products,
each with its fixed selected-listing set, aggregated by
``appliance_compare.labels.build_daily_minimum`` after the shared parser
quarantine. A day contributes only when coverage is complete. A product is
scored only when the 16 consecutive calendar days ending at the as-of date
(t-15..t) are all complete daily minima over an unchanged listing scope, so
every trailing feature (7d, 14d, prior-15d depth, 7d momentum) is computed
from real consecutive observations with no imputation. Otherwise the product
is reported as ``unknown`` with the gating reason. Fully offline: local
SQLite/CSV and the local joblib artifact only.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import unicodedata
from pathlib import Path

import joblib
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from appliance_compare.labels import build_daily_minimum  # noqa: E402
from scripts.train_external15 import (  # noqa: E402
    FEATURES,
    HORIZON_DAYS,
    NUMERIC_FEATURES,
    build_asof_feature_rows,
    proba_positive,
)
from scripts.train_next_check import quarantine_observations  # noqa: E402

DEFAULT_DB = ROOT / "data/processed/catalog_expanded_run14.sqlite"
DEFAULT_MODEL = ROOT / "models/external15_price_drop_v1.joblib"
COUNTRY = "Morocco"
CURRENCY = "MAD"
# 16 consecutive days t-15..t: covers the prior-15 window, the 14-day mean
# window and t-7 momentum without gaps or imputation.
REQUIRED_CONSECUTIVE_DAYS = HORIZON_DAYS + 1
FENCE = ("Experimental transfer of an externally trained model; unvalidated "
         "in Morocco. Not a buy/wait recommendation.")
UNKNOWN = "unknown"

CATEGORY_MAP = {
    "lave vaisselle": "dishwasher",
    "lave-vaisselle": "dishwasher",
    "four": "oven",
    "cuisiniere": "cooker",
    "refrigerateur": "refrigerator",
    "lave-linge": "washing machine",
    "machine a laver": "washing machine",
    "micro-ondes": "microwave",
    "climatiseur": "air conditioner",
}


def normalize_category(raw: object) -> str:
    text = unicodedata.normalize("NFKD", str(raw or ""))
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = " ".join(text.lower().split())
    return CATEGORY_MAP.get(text, text)


def _truthy(value: object) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"true", "1", "yes"}


def _valid_minimum(price: object) -> int | None:
    if isinstance(price, bool) or price is None:
        return None
    try:
        value = float(price)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if not value > 0 or value != value or value in (float("inf"), float("-inf")):
        return None
    if value != int(value):
        return None
    return int(value)


def load_local_daily_minimum(db_path: Path) -> pd.DataFrame:
    """Fixed-scope complete daily minima for confirmed canonical products."""
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        listings = pd.read_sql_query(
            "SELECT listing_id, canonical_product_id FROM listings "
            "WHERE canonical_product_id IS NOT NULL AND canonical_product_id != ''", con)
        canonical = pd.read_sql_query(
            "SELECT canonical_product_id, category FROM canonical_products", con)
        observations = quarantine_observations(pd.read_sql_query(
            "SELECT listing_id, observed_at_utc, price_mad_cents, "
            "availability_status, promotion_flag, parser_version "
            "FROM price_observations", con))
    finally:
        con.close()
    if listings.empty or observations.empty:
        return pd.DataFrame(columns=["canonical_product_id", "date_utc",
                                     "complete_coverage", "minimum_price_cents",
                                     "expected_store_count", "category"])
    selected = {str(pid): sorted(g["listing_id"].astype(str).tolist())
                for pid, g in listings.groupby("canonical_product_id")}
    days = pd.to_datetime(observations["observed_at_utc"], utc=True, errors="coerce")
    selected_ids = {lid for ids in selected.values() for lid in ids}
    keep = days.notna() & observations["listing_id"].astype(str).isin(selected_ids)
    observations = observations.loc[keep].copy()
    days = days.loc[keep]
    if observations.empty:
        return pd.DataFrame(columns=["canonical_product_id", "date_utc",
                                     "complete_coverage", "minimum_price_cents",
                                     "expected_store_count", "category"])
    start, end = days.min(), days.max()
    daily = build_daily_minimum(observations, selected,
                                start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d"))
    cats = {str(r.canonical_product_id): r.category for r in canonical.itertuples()}
    daily["category"] = daily["canonical_product_id"].map(cats)
    return daily


def load_daily_minimum_csv(path: Path) -> pd.DataFrame:
    cols = ["canonical_product_id", "date_utc", "complete_coverage",
            "minimum_price_cents"]
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    missing = [c for c in cols if c not in frame.columns]
    if missing:
        raise ValueError(f"daily-minimum CSV missing columns: {missing}")
    if "category" not in frame.columns:
        frame["category"] = ""
    if "expected_store_count" not in frame.columns:
        frame["expected_store_count"] = ""
    frame["complete_coverage"] = frame["complete_coverage"].map(_truthy)
    return frame


def _product_window(group: pd.DataFrame, as_of: pd.Timestamp):
    """Return (row_lookup, window_days) for the window ending at as_of."""
    lookup = {}
    for row in group.to_dict(orient="records"):
        day = pd.Timestamp(row["date_utc"]).normalize()
        lookup[day] = row
    window = [as_of - pd.Timedelta(int(d), unit="D")
              for d in range(REQUIRED_CONSECUTIVE_DAYS - 1, -1, -1)]
    return lookup, window


def assess_products(daily_minimum: pd.DataFrame, model,
                    as_of: str | None = None) -> list[dict]:
    """Score each product at its as-of day, or report unknown with a reason."""
    if daily_minimum.empty:
        return []
    frame = daily_minimum.copy()
    frame["_day"] = pd.to_datetime(frame["date_utc"], errors="coerce").dt.normalize()
    frame = frame.dropna(subset=["_day"])
    panel_rows: list[dict] = []
    meta: dict[str, dict] = {}
    for product_id, group in frame.groupby("canonical_product_id", sort=True):
        product_id = str(product_id)
        group = group.sort_values("_day")
        asof_day = pd.Timestamp(as_of).normalize() if as_of else group["_day"].max()
        lookup, window = _product_window(group, asof_day)
        category = ""
        for row in group.to_dict(orient="records"):
            if str(row.get("category") or "").strip():
                category = normalize_category(row["category"])
                break
        entry: dict = {
            "canonical_product_id": product_id,
            "category": category,
            "as_of_date": str(asof_day.date()),
            "status": UNKNOWN,
            "reason": "",
            "probability": None,
            "baseline_price_cents": None,
            "required_consecutive_days": REQUIRED_CONSECUTIVE_DAYS,
            "valid_days_in_window": 0,
            "fence": FENCE,
        }
        scopes = set()
        valid = 0
        baseline = None
        for day in window:
            row = lookup.get(day)
            if row is None:
                continue
            price = _valid_minimum(row.get("minimum_price_cents"))
            if _truthy(row.get("complete_coverage")) and price is not None:
                valid += 1
                if str(row.get("expected_store_count") or "") != "":
                    scopes.add(str(row["expected_store_count"]))
                if day == asof_day:
                    baseline = price
        entry["valid_days_in_window"] = valid
        meta[product_id] = entry
        if baseline is None:
            entry["reason"] = "no_complete_daily_minimum_at_as_of"
        elif REQUIRED_CONSECUTIVE_DAYS > valid:
            entry["reason"] = "insufficient_consecutive_complete_history"
        elif len(scopes) > 1:
            entry["reason"] = "fixed_scope_changed_in_window"
        else:
            for day in window:
                row = lookup[day]
                panel_rows.append({
                    "country": COUNTRY, "product_id": product_id,
                    "name": product_id, "category": category,
                    "currency": CURRENCY, "day": day,
                    "price_cents": _valid_minimum(row.get("minimum_price_cents")),
                })
            meta[product_id] = entry
    results = meta
    if panel_rows:
        daily = pd.DataFrame(panel_rows)
        feats = build_asof_feature_rows(daily)
        scored = {}
        for product_id, entry in results.items():
            asof_day = pd.Timestamp(entry["as_of_date"])
            row = feats[(feats["product_id"] == product_id)
                        & (feats["day"] == asof_day)]
            if row.empty or row.iloc[0][NUMERIC_FEATURES].isna().any():
                entry["reason"] = "incomplete_feature_history"
                continue
            prob = float(proba_positive(model, row[FEATURES])[0])
            entry.update({"status": "scored", "reason": "",
                          "probability": prob,
                          "baseline_price_cents": int(row.iloc[0]["price_cents"])})
            scored[product_id] = entry
        for pid, entry in results.items():
            if pid not in scored and not entry["reason"]:
                entry["reason"] = "incomplete_feature_history"
    ordered = []
    frame = daily_minimum.copy()
    frame["_day"] = pd.to_datetime(frame["date_utc"], errors="coerce").dt.normalize()
    for product_id in sorted(frame["canonical_product_id"].astype(str).unique()):
        if product_id in results:
            ordered.append(results[product_id])
    return ordered


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", type=Path, default=DEFAULT_DB,
                   help="Moroccan catalog SQLite (ignored with --daily-minimum).")
    p.add_argument("--daily-minimum", type=Path, default=None,
                   help="CSV from labels.build_daily_minimum instead of --db.")
    p.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    p.add_argument("--as-of", default=None,
                   help="Score as of this date (default: latest local date per product).")
    p.add_argument("--product-id", action="append", default=[],
                   help="Restrict to this canonical_product_id (repeatable).")
    p.add_argument("--format", choices=["table", "csv", "json"], default="table")
    p.add_argument("--output", type=Path, default=None)
    return p.parse_args(argv)


def render(results: list[dict], fmt: str) -> str:
    if fmt == "json":
        return json.dumps({"fence": FENCE, "results": results},
                          indent=2, ensure_ascii=False) + "\n"
    frame = pd.DataFrame(results, columns=[
        "canonical_product_id", "category", "as_of_date", "status", "reason",
        "probability", "baseline_price_cents", "valid_days_in_window",
        "required_consecutive_days"])
    if fmt == "csv":
        return frame.to_csv(index=False)
    return frame.to_string(index=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    print(FENCE, file=sys.stderr)
    daily = (load_daily_minimum_csv(args.daily_minimum) if args.daily_minimum
             else load_local_daily_minimum(args.db))
    if args.product_id:
        daily = daily[daily["canonical_product_id"].astype(str)
                      .isin(args.product_id)].copy()
    if daily.empty:
        print("no confirmed fixed-scope daily minima found", file=sys.stderr)
        return 1
    model = joblib.load(args.model)
    results = assess_products(daily, model, as_of=args.as_of)
    text = render(results, args.format)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    else:
        print(text, end="" if text.endswith("\n") else "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())