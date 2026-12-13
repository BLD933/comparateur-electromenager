"""Read-only presentation contracts; unreviewed identities never become products."""

from __future__ import annotations
import csv
from functools import lru_cache
from hashlib import sha256
import math
import sqlite3
from pathlib import Path
import re
from urllib.parse import urlsplit
import warnings

import joblib
import pandas as pd

from appliance_compare.normalize import normalize_text
from scripts.audit_matching import comparison, confirmed_counts, exact_key, load_inputs

CATEGORIES = {"refrigerator", "washing_machine", "dishwasher", "oven", "cooker"}
UNKNOWN_PREDICTION = "Unknown / Insufficient History"
NEXT_CHECK_RULE_VERSION = "listing_next_check_10pct_3d_v1"
PROMOTION_DEPTH_RULE_VERSION = "promotion_depth_now_10pct_vs_struck_v1"
PROMOTION_DEPTH_ABSENT_TEXT = ("Aucun prix barré affiché sur cette fiche — profondeur de remise "
                               "non mesurable (ne signifie pas sans promotion).")
FUTURE_ABOVE_MARKET_RULE_VERSION = "future_above_market_10pct_next_check_v1"
FUTURE_ABOVE_MARKET_NOT_CALCULABLE = "Non calculable"
FUTURE_ABOVE_MARKET_FENCE_TEXT = ("Probabilité que cette fiche soit ≥ 10 % au-dessus du prix le plus bas du marché "
                                  "à son prochain contrôle (1–3 jours) — modèle exploratoire, pas une prédiction de "
                                  "baisse ; ne vaut que pour les fiches avec données concurrentes.")


def _positive_cents(value) -> int | None:
    if isinstance(value, bool) or value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return int(number) if number > 0 and number == int(number) else None


def promotion_depth_display(row: dict) -> dict:
    """Deterministic observed discount vs the retailer-displayed barred price.

    Describes the promotion displayed at observation time only; never a
    future-drop prediction and never an ML probability.
    """
    price = _positive_cents(row.get("price_mad_cents"))
    struck = _positive_cents(row.get("struck_price_mad_cents"))
    if price is None or struck is None or not (struck > price):
        return {"present": False, "badge": False, "discount_pct": None,
                "rule_version": PROMOTION_DEPTH_RULE_VERSION, "text": PROMOTION_DEPTH_ABSENT_TEXT}
    discount_pct = 100.0 * (1.0 - price / struck)
    date_text = str(row.get("observed_at_utc") or "")[:10]
    z_text = f"{discount_pct:.1f}".replace(".", ",")
    text = (f"Prix barré affiché par l'enseigne : {struck / 100:.2f} MAD — "
            f"prix actuel : {price / 100:.2f} MAD (−{z_text} % sous le prix barré, "
            f"relevé le {date_text}). Promotion affichée en cours ; "
            "ceci ne prédit pas une baisse future.")
    return {"present": True, "badge": bool(struck * 9 >= price * 10), "discount_pct": discount_pct,
            "rule_version": PROMOTION_DEPTH_RULE_VERSION, "text": text}


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def load_catalog(root: Path, annotations: Path | None = None) -> dict:
    """Validate clean offers against scoped identity and optional human declarations."""
    processed = root / "data/processed"
    scoped = read_rows(processed / "run13_catalog/scoped_listings.csv")
    eligible = {row["listing_id"]: row for row in scoped
                if row["scope_status"] == "in_scope" and row["source_type"] == "retailer"}
    offers = read_rows(processed / "run13_catalog/primary_offer_listings.csv")
    seen = set()
    for row in offers:
        listing_id = row["listing_id"]
        if listing_id in seen or listing_id not in eligible:
            raise ValueError(f"Duplicate or ineligible clean offer: {listing_id}")
        seen.add(listing_id)
        for field in ("retailer_id", "product_url", "raw_title", "raw_model",
                      "normalized_brand", "prepared_category", "prepared_reference"):
            if row[field] != eligible[listing_id][field]:
                raise ValueError(f"Offer identity disagrees with scope: {listing_id}.{field}")
        if row["primary_offer_status"] != "primary_parser_accepted" or row["prepared_category"] not in CATEGORIES:
            raise ValueError(f"Unaccepted offer in presentation export: {listing_id}")
        if row["availability_status"] not in {"available", "unavailable", "unknown", "collection_failed"}:
            raise ValueError(f"Invalid availability: {listing_id}")
        price = row["price_mad_cents"]
        if price and (not re.fullmatch(r"[0-9]+", price) or int(price) <= 0):
            raise ValueError(f"Invalid positive integer MAD cents: {listing_id}")
        expected = row["availability_status"] == "available" and bool(price)
        if row["usable_available_offer"] != str(int(expected)):
            raise ValueError(f"Contradictory usable-offer flag: {listing_id}")
        if urlsplit(row["product_url"]).scheme != "https":
            raise ValueError(f"Non-HTTPS product source: {listing_id}")
    confirmed = {}
    if annotations is not None:
        _, checked_eligible, _, _ = load_inputs(processed / "catalog_expanded_run13.sqlite",
                                               processed / "run13_catalog/scoped_listings.csv")
        _, audit = confirmed_counts(annotations, checked_eligible)
        confirmed = {listing_id: group["canonical_group_id"]
                     for group in audit["groups"] for listing_id in group["listing_ids"]}
    struck_by_listing = _latest_struck_by_listing(processed / "catalog_expanded_run13.sqlite")
    for row in offers:
        row.setdefault("struck_price_mad_cents", "")
        if not row["struck_price_mad_cents"]:
            row["struck_price_mad_cents"] = struck_by_listing.get(row["listing_id"], "")
    buckets = {}
    for listing_id, row in eligible.items():
        key = exact_key(row)
        if all(key):
            buckets.setdefault(key, set()).add(row["retailer_id"])
    return {"offers": offers, "eligible": eligible, "confirmed_memberships": confirmed,
            "counts": {"in_scope_listings": len(eligible), "primary_parser_accepted": len(offers),
                       "available_priced_offers": sum(row["usable_available_offer"] == "1" for row in offers),
                       "provisional_exact_groups": sum(len(retailers) >= 2 for retailers in buckets.values()),
                       "confirmed_products": len(set(confirmed.values()))}}


def filter_offers(offers: list[dict], query: str = "", category: str = "", brand: str = "",
                  available_only: bool = True) -> list[dict]:
    terms = (normalize_text(query) or "").split()
    return [row for row in offers
            if (not category or row["prepared_category"] == category)
            and (not brand or row["normalized_brand"] == brand)
            and (not available_only or row["usable_available_offer"] == "1")
            and all(term in (normalize_text(" ".join(row.get(field, "") for field in
                         ("raw_title", "normalized_brand", "prepared_reference"))) or "") for term in terms)]


def comparable_offers(selected: dict, catalog: dict) -> tuple[list[dict], list[dict]]:
    """Return exact-key candidates separately from explicit contradictory variants."""
    key = exact_key(selected)
    memberships = catalog["confirmed_memberships"]
    group = memberships.get(selected["listing_id"])
    compatible, conflicts = [], []
    for row in catalog["offers"]:
        if row["listing_id"] == selected["listing_id"]:
            compatible.append(dict(row, match_status="Selected listing", match_flags=""))
            continue
        is_confirmed = bool(group and memberships.get(row["listing_id"]) == group)
        if not is_confirmed and (not all(key) or exact_key(row) != key):
            continue
        if row["retailer_id"] == selected["retailer_id"]:
            continue
        _, flags = comparison(selected, row)
        conflict = any("conflict" in flag or "ambiguous" in flag or flag == "condition_or_bundle_risk" for flag in flags)
        status = ("Conflicting variant — do not compare" if conflict else
                  "Human-confirmed declaration" if is_confirmed else "Provisional — not confirmed")
        item = dict(row, match_status=status, match_flags="|".join(flags))
        (conflicts if conflict else compatible).append(item)
    return compatible, conflicts


def offer_table(rows: list[dict]) -> list[dict]:
    return [{"Retailer": row["retailer_id"], "Title": row["raw_title"],
             "Reference": row["prepared_reference"] or "Unknown",
             "Price (MAD)": int(row["price_mad_cents"]) / 100 if row["price_mad_cents"] else None,
             "Promotion vs prix barré": (f"−{promotion_depth_display(row)['discount_pct']:.1f} %" if promotion_depth_display(row)["present"] else "Non mesurable"),
             "Availability": row["availability_status"], "Observed (UTC)": row["observed_at_utc"],
             "Match status": row.get("match_status", "Unreviewed listing"),
             "Evidence flags": row.get("match_flags", row["review_flags"]), "Source": row["product_url"]}
            for row in rows]


def _latest_struck_by_listing(db_path: Path) -> dict[str, str]:
    """Latest barred price per listing from the app snapshot DB; {} if absent."""
    if not db_path.exists():
        return {}
    try:
        con = sqlite3.connect(f"file:{db_path.resolve().as_posix()}?mode=ro", uri=True)
        try:
            rows = con.execute(
                "SELECT listing_id, struck_price_mad_cents FROM price_observations "
                "WHERE struck_price_mad_cents IS NOT NULL "
                "ORDER BY listing_id, observed_at_utc DESC, observation_id DESC"
            ).fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return {}
    latest: dict[str, str] = {}
    for listing_id, struck in rows:
        latest.setdefault(str(listing_id), str(struck))
    return latest

# ponytail: process-lifetime caches; restart app to pick up a new snapshot or model.
@lru_cache(maxsize=1)
def _next_check_latest(root_text: str) -> dict[str, dict]:
    from scripts.train_next_check import build_dataset

    db = Path(root_text) / "data/processed/catalog_expanded_run13.sqlite"
    if not db.exists():
        return {}
    _, _, dataset = build_dataset(db)
    latest = {}
    for _, row in dataset.sort_values("baseline_date_utc", kind="mergesort").iterrows():
        latest[str(row["listing_id"])] = row.to_dict()
    return latest


@lru_cache(maxsize=1)
def _next_check_model(root_text: str):
    path = Path(root_text) / "models/next_check_clean.joblib"
    return joblib.load(path) if path.exists() else None


def next_check_prediction(root: Path, listing_id: str) -> dict | None:
    """Exploratory ≤3-day next-check drop probability at the listing's latest record.

    Returns None when the model, the listing, or a valid latest price is absent;
    callers must show UNKNOWN_PREDICTION, never an invented probability.
    """
    from scripts.train_next_check import FEATURES

    row = _next_check_latest(str(root)).get(listing_id)
    model = _next_check_model(str(root))
    if row is None or model is None or pd.isna(row.get("log_price")):
        return None
    features = pd.DataFrame([{name: row[name] for name in FEATURES}], columns=FEATURES)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        probabilities = model.predict_proba(features)[0]
    positive = list(model.classes_).index(1)
    return {"probability": float(probabilities[positive]),
            "baseline_date": str(row["baseline_date_utc"]),
            "rule_version": NEXT_CHECK_RULE_VERSION}

@lru_cache(maxsize=1)
def _future_above_market_model(root_text: str):
    """Lazily load the future above-market model; None on any failure (never breaks app)."""
    path = Path(root_text) / "models/future_above_market_v1.joblib"
    if not path.exists():
        return None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            return joblib.load(path)
    except Exception:
        return None


def future_above_market_prediction(root: Path, listing_id: str) -> dict | None:
    """Fenced exploratory P(future >=10% above market min at next check) at latest record.

    Returns None (caller shows "Non calculable") when the model/features are
    unavailable, the listing is absent, its latest price is invalid, or it has
    no competitor data at baseline (the fenced intake-restricted population).
    Never raises.
    """
    try:
        model = _future_above_market_model(str(root))
        if model is None:
            return None
        from scripts.train_future_above_market import FEATURES
        row = _next_check_latest(str(root)).get(listing_id)
        if row is None or pd.isna(row.get("log_price")):
            return None
        comp_count = row.get("competitor_count")
        comp_min = row.get("competitor_min_price_cents")
        if comp_count is None or comp_min is None or pd.isna(comp_count) or pd.isna(comp_min):
            return None
        if 1 > float(comp_count):
            return None
        features = pd.DataFrame([{name: row.get(name) for name in FEATURES}], columns=FEATURES)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            probabilities = model.predict_proba(features)[0]
        positive = list(model.classes_).index(1)
        return {"probability": float(probabilities[positive]),
                "baseline_date": str(row["baseline_date_utc"]),
                "rule_version": FUTURE_ABOVE_MARKET_RULE_VERSION,
                "fence_text": FUTURE_ABOVE_MARKET_FENCE_TEXT}
    except Exception:
        return None


def future_above_market_display(prediction: dict | None) -> dict:
    """Display contract: a probability is never emitted without the fence text."""
    if prediction is None or prediction.get("probability") is None:
        return {"available": False, "probability": None,
                "text": FUTURE_ABOVE_MARKET_NOT_CALCULABLE,
                "fence_text": FUTURE_ABOVE_MARKET_FENCE_TEXT}
    probability = float(prediction["probability"])
    return {"available": True, "probability": probability,
            "text": f"{probability:.1%} — {FUTURE_ABOVE_MARKET_FENCE_TEXT}",
            "fence_text": FUTURE_ABOVE_MARKET_FENCE_TEXT}


def load_verified_stores(root: Path) -> list[dict]:
    """Accept retained official branch markers, never map-centre/geocoder guesses."""
    path = root / "data/processed/verified_store_locations.csv"
    if not path.exists():
        return []
    accepted = []
    seen = set()
    for row in read_rows(path):
        if row["location_verified"] != "1":
            continue
        if row["store_id"] in seen:
            raise ValueError("Duplicate verified store identity")
        seen.add(row["store_id"])
        lat, lon = float(row["latitude"]), float(row["longitude"])
        marker = re.search(r"!3d(-?\d+(?:\.\d+)?)!4d(-?\d+(?:\.\d+)?)", row["source_map_url"])
        source, map_url = urlsplit(row["source_url"]), urlsplit(row["source_map_url"])
        evidence_path = (root / row["evidence_path"]).resolve()
        if (not evidence_path.is_relative_to(root.resolve() / "data/raw")
                or not evidence_path.is_file()
                or sha256(evidence_path.read_bytes()).hexdigest() != row["evidence_sha256"]):
            raise ValueError("Verified store evidence is missing, changed, or outside raw evidence")
        if (row["verification_basis"] != "official_branch_marker" or source.scheme != "https"
                or source.hostname != row["official_host"] or map_url.scheme != "https"
                or map_url.hostname != "www.google.com" or not marker
                or not all(math.isfinite(x) for x in (lat, lon))
                or not 20 <= lat <= 37 or not -18 <= lon <= 0
                or abs(float(marker[1]) - lat) > 1e-7 or abs(float(marker[2]) - lon) > 1e-7):
            raise ValueError("Invalid official branch-marker verification")
        accepted.append(dict(row, latitude=lat, longitude=lon))
    return accepted
