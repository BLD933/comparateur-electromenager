"""Acquire external retail price histories and build the 15-day panel.

Implements step 1 of PRICE_DROP_PLAN.md for the two Happy Endpoint datasets:
verify licences (fail closed), download the pinned public files into
``data/raw/external15/`` with checksums, audit them (identities, currencies,
duplicates, gaps, implausible changes, seller switches, availability terms
as reported by the provider), and emit the trainer contract panel at
``data/processed/external15/panel.csv`` plus ``audit.json`` beside it.

External data stays separate from Moroccan observations. The panel is a
faithful harmonization of provider rows: valid rows only (parseable positive
price, ISO day, shop, known product), never filled, never interpolated.
Implausible transitions are flagged in the audit, not dropped, so labelling
decisions remain visible to the trainer. No labels are built here.
"""
from __future__ import annotations

import argparse
import csv
import json
import tomllib
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path

PANEL_COLUMNS = ["country", "product_id", "name", "category", "currency", "day", "price_cents", "shop"]
USER_AGENT = "appliance-compare-capstone external15-acquisition (educational; CC BY 4.0 datasets)"
ONE_DAY = timedelta(days=1)


class AcquisitionError(RuntimeError):
    """Licence, checksum, or source-shape failure; acquisition stops."""


def load_config(path: Path) -> dict:
    with path.open("rb") as handle:
        config = tomllib.load(handle)
    if not config.get("datasets"):
        raise AcquisitionError(f"no datasets configured in {path}")
    for dataset in config["datasets"]:
        for field in ("dataset_id", "hf_slug", "revision", "license", "mapping"):
            if not dataset.get(field):
                raise AcquisitionError(f"dataset {dataset.get('dataset_id', '?')} missing {field}")
    return config


def resolve_url(dataset: dict, filename: str) -> str:
    return f"https://huggingface.co/datasets/{dataset['hf_slug']}/resolve/{dataset['revision']}/{filename}"


def fetch_bytes(url: str, timeout: float = 60.0) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def verify_card_license(dataset: dict) -> dict:
    """Fail closed unless the live HF card license matches the config."""
    url = f"https://huggingface.co/api/datasets/{dataset['hf_slug']}"
    try:
        card = json.loads(fetch_bytes(url).decode("utf-8"))
    except (urllib.error.URLError, ValueError) as exc:
        raise AcquisitionError(f"cannot verify license for {dataset['hf_slug']}: {exc}") from exc
    if card.get("private") or card.get("gated") or card.get("disabled"):
        raise AcquisitionError(f"dataset not public: {dataset['hf_slug']}")
    card_license = ((card.get("cardData") or {}).get("license") or "").strip().lower()
    if card_license != dataset["license"].strip().lower():
        raise AcquisitionError(
            f"license mismatch for {dataset['hf_slug']}: config {dataset['license']!r}, card {card_license!r}")
    if card.get("sha") != dataset["revision"]:
        raise AcquisitionError(
            f"revision moved for {dataset['hf_slug']}: config {dataset['revision']}, live {card.get('sha')}")
    return {"card_license": card_license, "card_sha": card.get("sha")}


def parse_readme_license(text: str) -> str | None:
    """Read the YAML-frontmatter ``license:`` value from a dataset README."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    for line in lines[1:]:
        if line.strip() == "---":
            return None
        if line.startswith("license:"):
            return line.split(":", 1)[1].strip().strip("\"'") or None
    return None


def sha256_hex(data: bytes) -> str:
    return sha256(data).hexdigest()


def download_dataset(dataset: dict, raw_root: Path, *, online: bool) -> dict:
    """Fetch (or reuse when present and checksum-valid) one dataset's files."""
    out_dir = raw_root / dataset["dataset_id"]
    out_dir.mkdir(parents=True, exist_ok=True)
    expected = {
        "README.md": dataset.get("readme_sha256", ""),
        dataset["products_file"]: dataset.get("products_sha256", ""),
        dataset["daily_file"]: dataset.get("daily_sha256", ""),
    }
    files = []
    for filename, want_sha in expected.items():
        dest = out_dir / filename
        url = resolve_url(dataset, filename)
        want_sha = (want_sha or "").strip().lower()
        if dest.is_file() and dest.stat().st_size > 0 and (not want_sha or sha256_hex(dest.read_bytes()) == want_sha):
            data = dest.read_bytes()
        elif online:
            data = fetch_bytes(url)
            if want_sha and sha256_hex(data) != want_sha:
                raise AcquisitionError(f"sha256 mismatch for {url}: got {sha256_hex(data)}, want {want_sha}")
            tmp = dest.with_suffix(dest.suffix + ".part")
            tmp.write_bytes(data)
            tmp.replace(dest)
        else:
            raise AcquisitionError(f"missing raw file {dest} (offline build requires prior acquisition)")
        if want_sha and sha256_hex(data) != want_sha:
            raise AcquisitionError(f"sha256 mismatch for {dest}: got {sha256_hex(data)}, want {want_sha}")
        files.append({"file": filename, "url": url, "sha256": sha256_hex(data), "bytes": len(data)})
    readme_license = parse_readme_license((out_dir / "README.md").read_text(encoding="utf-8"))
    if (readme_license or "").lower() != dataset["license"].strip().lower():
        raise AcquisitionError(
            f"retained README license {readme_license!r} != config {dataset['license']!r} "
            f"for {dataset['dataset_id']}")
    return {"files": files, "readme_license": readme_license}


def price_to_cents(raw) -> int | None:
    """Decimal major units -> integer cents (half-up); None when not a price."""
    if raw is None or isinstance(raw, bool):
        return None
    try:
        value = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError):
        return None
    if not value.is_finite() or value.is_signed() or value == 0:
        return None
    cents = int((value * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return cents if cents > 0 else None


def decimal_places(raw) -> int:
    try:
        value = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError):
        return 0
    exponent = value.as_tuple().exponent
    return max(0, -exponent)


def parse_day(raw) -> date | None:
    text = str(raw or "").strip()
    if len(text) != 10 or text[4] != "-" or text[7] != "-":
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _field(row: dict, name: str, fixed: str = "") -> str:
    if name:
        value = str(row.get(name) or "").strip()
        if value:
            return value
    return (fixed or "").strip()


def read_csv_rows(path: Path):
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        rows = [{k: (v if v is not None else "") for k, v in row.items() if k} for row in reader]
        return list(reader.fieldnames or []), rows


def _product_info(row: dict, mapping: dict) -> dict:
    return {
        "country": _field(row, mapping.get("products_country", ""), mapping.get("products_country_fixed", "")),
        "product_id": _field(row, mapping.get("products_product_id", "")),
        "name": _field(row, mapping.get("products_name", "")),
        "category": _field(row, mapping.get("products_category", "")),
        "currency": _field(row, mapping.get("products_currency", ""), mapping.get("products_currency_fixed", "")),
    }


def build_dataset(dataset: dict, products_path: Path, daily_path: Path, audit_cfg: dict):
    mapping = dataset["mapping"]
    products_columns, product_rows_raw = read_csv_rows(products_path)
    daily_columns, daily_rows_raw = read_csv_rows(daily_path)
    products: dict = {}
    product_rows_by_key: dict = defaultdict(list)
    for raw in product_rows_raw:
        info = _product_info(raw, mapping)
        key = (info["country"], info["product_id"])
        product_rows_by_key[key].append((info, raw))
        if key not in products:
            products[key] = info
    duplicate_product_keys = []
    for key in sorted(product_rows_by_key):
        entries = product_rows_by_key[key]
        if len(entries) > 1:
            conflicts = [f for f in ("name", "category", "currency", "country")
                         if len({e[0][f] for e in entries}) > 1]
            duplicate_product_keys.append({"country": key[0], "product_id": key[1],
                                           "rows": len(entries), "conflicting_fields": conflicts})
    rejected = []
    by_shop_day: dict = {}
    exact_duplicate_rows = 0
    conflicting_shop_day_rows = 0
    product_day_counts: Counter = Counter()
    rows_price_over_2dp = 0
    for index, raw in enumerate(daily_rows_raw, start=1):
        pid = _field(raw, mapping.get("daily_product_id", ""))
        country = _field(raw, mapping.get("daily_country", ""), mapping.get("daily_country_fixed", ""))
        day_raw = _field(raw, mapping.get("daily_day", "day"))
        shop = _field(raw, mapping.get("daily_shop", "shop"))
        price_raw = raw.get(mapping.get("daily_price", ""), "")
        if decimal_places(price_raw) > 2:
            rows_price_over_2dp += 1
        base = {"dataset_id": dataset["dataset_id"], "daily_row": index, "country": country,
                "product_id": pid, "day": day_raw, "shop": shop, "price_raw": str(price_raw)}
        info = products.get((country, pid))
        day = parse_day(day_raw)
        cents = price_to_cents(price_raw)
        if not pid:
            rejected.append({**base, "reason": "missing_product_id"})
            continue
        if info is None:
            rejected.append({**base, "reason": "product_not_in_products"})
            continue
        if not (info["name"] and info["category"] and info["currency"] and info["country"]):
            rejected.append({**base, "reason": "missing_product_metadata"})
            continue
        if day is None:
            rejected.append({**base, "reason": "invalid_day"})
            continue
        if not shop:
            rejected.append({**base, "reason": "missing_shop"})
            continue
        if cents is None:
            rejected.append({**base, "reason": "invalid_price"})
            continue
        product_day_counts[(country, pid, day.isoformat())] += 1
        row = {"country": info["country"], "product_id": pid, "name": info["name"],
               "category": info["category"], "currency": info["currency"],
               "day": day.isoformat(), "price_cents": cents, "shop": shop}
        shop_key = (country, pid, day.isoformat(), shop)
        existing = by_shop_day.get(shop_key)
        if existing is None:
            by_shop_day[shop_key] = row
        elif existing["price_cents"] == cents:
            exact_duplicate_rows += 1
        else:
            conflicting_shop_day_rows += 1
            existing["price_cents"] = min(existing["price_cents"], cents)
    rows = sorted(by_shop_day.values(), key=lambda r: (r["country"], r["product_id"], r["day"], r["shop"]))
    drop_ratio = float(audit_cfg.get("extreme_drop_ratio", 0.5))
    rise_ratio = float(audit_cfg.get("extreme_rise_ratio", 2.0))
    by_product: dict = defaultdict(list)
    for row in rows:
        by_product[(row["country"], row["product_id"])].append(row)
    per_product = []
    extreme_transitions = []
    for key in sorted(by_product):
        info = products[key]
        prows = by_product[key]
        daily_min: dict = {}
        min_shop: dict = {}
        for row in prows:
            day = row["day"]
            if day not in daily_min or daily_min[day] > row["price_cents"]:
                daily_min[day] = row["price_cents"]
                min_shop[day] = row["shop"]
        days_sorted = sorted(daily_min)
        parsed = [date.fromisoformat(d) for d in days_sorted]
        switches = sum(1 for a, b in zip(days_sorted, days_sorted[1:]) if min_shop[a] != min_shop[b])
        gaps = [(b - a).days for a, b in zip(parsed, parsed[1:])]
        complete15 = sum(1 for d in parsed
                         if all((d + timedelta(days=i)).isoformat() in daily_min for i in range(1, 16)))
        span_days = (parsed[-1] - parsed[0]).days + 1 if parsed else 0
        per_product.append({
            "country": key[0], "product_id": key[1], "name": info["name"], "category": info["category"],
            "currency": info["currency"], "first_day": days_sorted[0] if days_sorted else None,
            "last_day": days_sorted[-1] if days_sorted else None, "days_observed": len(days_sorted),
            "panel_rows": len(prows), "distinct_shops": len({r["shop"] for r in prows}),
            "shop_switches": switches, "missing_days_in_span": span_days - len(days_sorted),
            "gaps_over_1_day": sum(1 for g in gaps if g > 1),
            "max_gap_days": max(gaps) if gaps else None,
            "min_price_cents": min(daily_min.values()) if daily_min else None,
            "max_price_cents": max(daily_min.values()) if daily_min else None,
            "complete_15day_windows": complete15,
        })
        for prev_day, cur_day in zip(days_sorted, days_sorted[1:]):
            if (date.fromisoformat(cur_day) - date.fromisoformat(prev_day)).days != 1:
                continue
            prev_cents, cur_cents = daily_min[prev_day], daily_min[cur_day]
            ratio = cur_cents / prev_cents
            flagged = (drop_ratio >= ratio) or (ratio >= rise_ratio)
            if flagged:
                extreme_transitions.append({
                    "country": key[0], "product_id": key[1], "day": cur_day,
                    "prev_day": prev_day, "prev_price_cents": prev_cents, "price_cents": cur_cents,
                    "ratio": round(ratio, 6), "shop": min_shop[cur_day],
                    "kind": "drop" if drop_ratio >= ratio else "rise"})
    panel_keys = set(by_product)
    orphan_keys = sorted({(r["country"], r["product_id"]) for r in rejected if r["reason"] == "product_not_in_products"})
    countries_by_pid: dict = defaultdict(set)
    for country, pid in products:
        if pid:
            countries_by_pid[pid].add(country)
    ids_in_multiple_countries = [{"product_id": pid, "countries": sorted(cs)}
                                 for pid, cs in sorted(countries_by_pid.items()) if len(cs) > 1]
    first_by_key = {p["country"] + "|" + p["product_id"]: p for p in per_product}
    reconciliation = {"history_starts_mismatches": [], "days_recorded_mismatches": [],
                      "first_last_recorded_mismatches": []}
    for key in sorted(product_rows_by_key):
        info, raw = product_rows_by_key[key][0]
        stat = first_by_key.get(key[0] + "|" + key[1])
        label = {"country": key[0], "product_id": key[1]}
        if raw.get("history_starts") and stat and str(raw["history_starts"]).strip() != stat["first_day"]:
            reconciliation["history_starts_mismatches"].append(label)
        if raw.get("days_recorded") and stat:
            try:
                recorded = int(str(raw["days_recorded"]).strip())
            except ValueError:
                recorded = -1
            if recorded != stat["days_observed"]:
                reconciliation["days_recorded_mismatches"].append({**label, "recorded": recorded, "observed": stat["days_observed"]})
        if raw.get("first_recorded") and raw.get("last_recorded") and stat:
            if (str(raw["first_recorded"])[:10], str(raw["last_recorded"])[:10]) != (stat["first_day"], stat["last_day"]):
                reconciliation["first_last_recorded_mismatches"].append(label)
    extreme_transitions.sort(key=lambda t: (t["country"], t["product_id"], t["day"]))
    ds_audit = {
        "dataset_id": dataset["dataset_id"], "hf_slug": dataset["hf_slug"], "revision": dataset["revision"],
        "products_columns": products_columns, "daily_columns": daily_columns,
        "products_metadata_rows": len(product_rows_raw), "daily_rows_read": len(daily_rows_raw),
        "panel_rows": len(rows), "products_in_panel": len(by_product),
        "countries": dict(sorted(Counter(c for c, _ in by_product).items())),
        "currencies_by_country": {c: sorted({p["currency"] for (cc, _), p in products.items() if cc == c})
                                  for c in sorted({c for c, _ in products})},
        "categories": dict(sorted(Counter(p["category"] for p in products.values()).items())),
        "date_range": [min((r["day"] for r in rows), default=None), max((r["day"] for r in rows), default=None)],
        "rejected_rows": len(rejected),
        "rejected_by_reason": dict(sorted(Counter(r["reason"] for r in rejected).items())),
        "rejected_examples": rejected[:50],
        "rows_with_more_than_2_decimal_places": rows_price_over_2dp,
        "duplicate_product_day_rows_beyond_first": sum(v - 1 for v in product_day_counts.values()),
        "product_days_with_multiple_shops": sum(1 for v in product_day_counts.values() if v > 1),
        "exact_duplicate_shop_day_rows": exact_duplicate_rows,
        "conflicting_shop_day_rows_min_kept": conflicting_shop_day_rows,
        "duplicate_product_metadata_keys": duplicate_product_keys,
        "daily_product_keys_not_in_products": [{"country": c, "product_id": p} for c, p in orphan_keys],
        "products_without_daily_rows": [{"country": c, "product_id": p} for c, p in sorted(set(products) - panel_keys)],
        "product_ids_in_multiple_countries": ids_in_multiple_countries,
        "metadata_reconciliation": reconciliation,
        "gaps_total_missing_days_in_spans": sum(p["missing_days_in_span"] for p in per_product),
        "products_with_gaps": sum(1 for p in per_product if p["gaps_over_1_day"] > 0),
        "max_gap_days": max((p["max_gap_days"] or 0) for p in per_product),
        "total_shop_switches": sum(p["shop_switches"] for p in per_product),
        "complete_15day_windows": sum(p["complete_15day_windows"] for p in per_product),
        "products_with_complete_15day_windows": sum(1 for p in per_product if p["complete_15day_windows"] > 0),
        "extreme_transition_thresholds": {"drop_ratio_at_or_below": drop_ratio, "rise_ratio_at_or_above": rise_ratio},
        "extreme_transitions_flagged_not_excluded": extreme_transitions,
        "per_product": per_product,
    }
    return rows, ds_audit


def build_all(config: dict, raw_root: Path, panel_path: Path, audit_path: Path,
              retrieved_at: str, sources_info: dict) -> dict:
    audit_cfg = config.get("audit", {})
    all_rows, ds_audits = [], []
    for dataset in config["datasets"]:
        base = raw_root / dataset["dataset_id"]
        rows, ds_audit = build_dataset(dataset, base / dataset["products_file"],
                                       base / dataset["daily_file"], audit_cfg)
        all_rows.extend(rows)
        ds_audits.append(ds_audit)
    all_rows.sort(key=lambda r: (r["country"], r["product_id"], r["day"], r["shop"]))
    panel_path.parent.mkdir(parents=True, exist_ok=True)
    with panel_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=PANEL_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(all_rows)
    panel_sha = sha256_hex(panel_path.read_bytes())
    product_keys = {(r["country"], r["product_id"]) for r in all_rows}
    project_categories = {}
    for wanted in audit_cfg.get("project_categories", []):
        hits = [p for ds in ds_audits for p in ds["per_product"] if p["category"].strip().lower() == wanted.lower()]
        project_categories[wanted] = {"products": len(hits),
                                     "product_keys": sorted(p["country"] + "|" + p["product_id"] for p in hits)}
    sources = []
    for dataset in config["datasets"]:
        info = sources_info.get(dataset["dataset_id"], {})
        sources.append({"dataset_id": dataset["dataset_id"], "hf_slug": dataset["hf_slug"],
                        "revision": dataset["revision"], "license": dataset["license"],
                        "attribution": dataset["attribution"], "source_url": dataset["source_url"],
                        "readme_license": info.get("readme_license"),
                        "online_card_verified": info.get("online_card_verified", False),
                        "card_license": info.get("card_license"), "files": info.get("files", [])})
    audit = {
        "generated_at": retrieved_at,
        "plan_step": "PRICE_DROP_PLAN.md step 1 (audit); panel only, no labels built here",
        "contract": {"columns": PANEL_COLUMNS, "product_key": "country + product_id",
                     "price_cents": "Decimal(price)*100 rounded ROUND_HALF_UP to integer cents",
                     "notes": ["US country/currency are fixed harmonizations (United States/USD); US category uses category_search.",
                               "One panel row per country+product+day+shop; conflicting shop-day duplicates keep the minimum price and are counted in the audit.",
                               "Missing dates are never filled; invalid/orphan rows are rejected and counted, never silently dropped.",
                               "Implausible transitions are flagged in extreme_transitions_flagged_not_excluded, not excluded from the panel."]},
        "sources": sources,
        "provider_reported_terms": {
            "price_definition": "Lowest advertised price that day across the shops tracked for that country/product (one daily row per product per day in both source files); shop is the shop offering that lowest price.",
            "availability": "not reported: source files have no availability/stock column; a daily minimum is not necessarily an in-stock price",
            "shipping": "not reported in either dataset card or CSV",
            "taxes": "not reported in either dataset card or CSV",
            "coupons": "not reported in either dataset card or CSV",
            "marketplace_sellers": "provider states lowest prices include marketplace sellers, so a low can occasionally be a marketplace offer"},
        "panel_summary": {
            "rows": len(all_rows), "products": len(product_keys),
            "countries": dict(sorted(Counter(r["country"] for r in all_rows).items())),
            "currencies": dict(sorted(Counter(r["currency"] for r in all_rows).items())),
            "categories": dict(sorted(Counter(r["category"] for r in all_rows).items())),
            "date_range": [min((r["day"] for r in all_rows), default=None), max((r["day"] for r in all_rows), default=None)],
            "complete_15day_windows": sum(ds["complete_15day_windows"] for ds in ds_audits),
            "products_with_complete_15day_windows": sum(ds["products_with_complete_15day_windows"] for ds in ds_audits)},
        "appliance_coverage": {"project_categories_exact_match": project_categories,
                               "categories_present": dict(sorted(Counter(r["category"] for r in all_rows).items()))},
        "datasets": ds_audits,
        "panel_sha256": panel_sha,
    }
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return audit


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("config/external15.toml"))
    parser.add_argument("--raw-dir", type=Path, default=None)
    parser.add_argument("--panel", type=Path, default=None)
    parser.add_argument("--audit", type=Path, default=None)
    parser.add_argument("--offline-build", action="store_true",
                        help="rebuild panel+audit from retained raw files; no network, live license check skipped (retained README still checked)")
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
        panel_cfg = config.get("panel", {})
        raw_root = args.raw_dir or Path(panel_cfg.get("raw_dir", "data/raw/external15"))
        panel_path = args.panel or Path(panel_cfg.get("path", "data/processed/external15/panel.csv"))
        audit_path = args.audit or Path(panel_cfg.get("audit_path", "data/processed/external15/audit.json"))
        retrieved_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        sources_info = {}
        if not args.offline_build:
            for dataset in config["datasets"]:
                card = verify_card_license(dataset)
                sources_info[dataset["dataset_id"]] = {"online_card_verified": True, "card_license": card["card_license"]}
        for dataset in config["datasets"]:
            got = download_dataset(dataset, raw_root, online=not args.offline_build)
            sources_info.setdefault(dataset["dataset_id"], {})
            sources_info[dataset["dataset_id"]].update(got)
        audit = build_all(config, raw_root, panel_path, audit_path, retrieved_at, sources_info)
        manifest = {"retrieved_at": retrieved_at, "datasets": [
            {"dataset_id": d["dataset_id"], "hf_slug": d["hf_slug"], "revision": d["revision"],
             "license": d["license"], "attribution": d["attribution"], "source_url": d["source_url"],
             "files": sources_info[d["dataset_id"]].get("files", [])} for d in config["datasets"]]}
        raw_root.mkdir(parents=True, exist_ok=True)
        (raw_root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except AcquisitionError as exc:
        print(f"error: {exc}")
        return 2
    print(json.dumps({"panel": str(panel_path), "audit": str(audit_path),
                      "panel_sha256": audit["panel_sha256"], "summary": audit["panel_summary"]},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())