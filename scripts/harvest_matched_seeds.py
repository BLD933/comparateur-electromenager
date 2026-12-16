"""Intersect permitted retailer inventories before fetching individual products.

Pass retained harvest_catalog_urls.py inventory CSVs with --inventory. Optional
--discover adds bounded, robots-checked category pages. Output is discovery
evidence for collect_seed_urls.py, never a price, annotation or confirmation.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
import csv
import importlib
import json
from pathlib import Path
import re
import sys
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

from bs4 import BeautifulSoup, SoupStrainer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from appliance_compare.collection import gate_error, load_sources, utc_now
from appliance_compare.normalize import normalize_reference, normalize_text
from appliance_compare.preparation import (
    EXPANDED_CATEGORIES, prepare_listing, valid_gtin, valid_model_reference,
)
from appliance_compare.refresh import HEADERS
from scripts.audit_matching import comparison, load_inputs
from scripts.collect_seed_urls import identity, require_allowed_url
from scripts.harvest_catalog_urls import RetailerHarvest, file_sha256, host, slug_text, write_csv


PRODUCT_PATH = re.compile(r"^/(?:fr/)?(?:products?|produits?)/[^/]+/?$|^/(?:[^/]+/)*\d+-[^/]+\.html$", re.I)
SEED_FIELDS = ("retailer_id", "target_url", "matched_brand", "category", "matched_reference",
               "match_basis", "matched_source_retailers", "refresh_listing_id", "provenance")


def category_urls(retailer_id):
    module = importlib.import_module(f"appliance_compare.sources.{retailer_id}")
    for pages in getattr(module, "CATEGORY_URLS", {}).values():
        yield from pages if isinstance(pages, (tuple, list)) else [pages]


def product_link(url, source):
    try:
        require_allowed_url(url, source)
    except ValueError:
        return False
    return bool(PRODUCT_PATH.fullmatch(urlsplit(url).path))


def page_links(body, base, source, raw):
    """Extract titles from product anchors; never interpret menu links as offers."""
    soup = BeautifulSoup(body, "html.parser", parse_only=SoupStrainer(["a", "link"]))
    products, categories, following = [], set(), set()
    for node in soup.select("a[href],link[rel~=next][href]"):
        try:
            url = urljoin(base, node["href"])
            require_allowed_url(url, source)
        except ValueError:
            continue
        title = node.get("title") or node.get_text(" ", strip=True)
        if PRODUCT_PATH.fullmatch(urlsplit(url).path):
            products.append(dict(retailer_id=source["retailer_id"], target_url=url, title=title, provenance=str(raw)))
        elif "next" in node.get("rel", []):
            following.add(url)
        elif title and len(title) < 80:
            category = prepare_listing(dict(raw_title=title, source_type="retailer"), expanded=True)
            if category["scope_status"] == "in_scope" and category["prepared_category"] in EXPANDED_CATEGORIES:
                categories.add(url)
    return products, sorted(categories), sorted(following)


def discover(source, raw_dir, limit):
    worker = RetailerHarvest(source, raw_dir, set())
    rows = []
    try:
        result = worker.fetch(source["robots_url"], "robots")
        if result:
            worker.robots = RobotFileParser()
            worker.robots.parse(result[0].decode("utf-8", errors="replace").splitlines())
            agent = HEADERS["User-Agent"]
            worker.delay = max(worker.delay, worker.robots.crawl_delay(agent) or 0)
            pages = deque([source["source_url"], *category_urls(source["retailer_id"])])
            seen = set()
            while pages and len(seen) < limit and not worker.stopped:
                page = pages.popleft()
                if page in seen:
                    continue
                seen.add(page)
                result = worker.fetch(page, "appliance_catalogue")
                if not result:
                    continue
                body, resolved, raw = result
                products, categories, following = page_links(body, resolved, source, raw)
                rows.extend(row for row in products if worker.validate(row["target_url"], raw))
                if page == source["source_url"]:
                    pages.extendleft(reversed(categories))
                pages.extend(following)
        return rows, dict(retailer_id=source["retailer_id"], requests=len(worker.requests),
                          errors=sum(bool(item["error"]) for item in worker.requests),
                          stopped_on_403_429=worker.stopped, robots_loaded=worker.robots is not None,
                          links=len(rows)), worker.robots
    finally:
        worker.session.close()


def inventory_rows(paths, caches, sources):
    for path in paths:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                if row.get("kind", "product") == "product":
                    yield dict(row, provenance=row.get("provenance") or str(path))
    for cache in caches:
        for path in sorted(cache.glob("*__*.html")):
            source = sources.get(path.name.split("__", 1)[0])
            if source:
                yield from page_links(path.read_bytes(), source["source_url"], source, path)[0]


def inventory_identity(row):
    """Only a unique complete model code, not a prefix or a generic noun."""
    slug = normalize_text(slug_text(row["target_url"])) or ""
    evidence = json.loads(row.get("evidences") or "[]")
    titles = {item[field] for item in [row, *evidence] for field in ("title", "product_type") if item.get(field)}
    title = " ".join(sorted(titles))
    prepared = prepare_listing(dict(raw_title=f"{title} {slug}", raw_brand=row.get("brand"),
                                    source_type="retailer"), expanded=True)
    brand, category = prepared["normalized_brand"], prepared["prepared_category"]
    if (not brand or category not in EXPANDED_CATEGORIES or prepared["scope_status"] != "in_scope"
            or "brand_conflict" in prepared["review_flags"]):
        return None
    model = row.get("mpn") or row.get("model") or row.get("sku")
    if not model and valid_gtin(row.get("gtin") or ""):
        model = row["gtin"]
    # Prefer a delimited printed reference over a lossy punctuation-split slug.
    if not model and title:
        model = prepare_listing(dict(raw_title=title, source_type="retailer"), expanded=True)["prepared_reference"]
    if not model:
        tokens = slug.split()
        codes = [token for token in tokens if valid_model_reference(token)]
        if len(codes) != 1:
            return None
        model = codes[0]
        tail = tokens[tokens.index(model) + 1:]
        if tail and (len(tail[0]) == 1 or tail[0].isdigit() and len(tail[0]) <= 2):
            return None  # possible detached variant suffix
    if not valid_model_reference(model):
        return None
    return brand, category, normalize_reference(model)


def plan_seeds(scoped, inventory, sources, limit=150):
    """Schedule whole intersections first; a capped host must not strand its partner."""
    known = {identity(row["product_url"]) for row in scoped}
    by_id = {row["listing_id"]: row for row in scoped}
    anchors, leads = defaultdict(dict), defaultdict(dict)
    counts = Counter()
    for row in scoped:
        rid = row["retailer_id"]
        if (rid not in sources or row["source_type"] != "retailer" or not product_link(row["product_url"], sources[rid])
                or not row["normalized_brand"] or "brand_conflict" in row["review_flags"]
                or not valid_model_reference(row["prepared_reference"])):
            continue
        key = row["normalized_brand"], row["prepared_category"], normalize_reference(row["prepared_reference"])
        if (row["primary_offer_status"] == "primary_parser_accepted" and row["scope_status"] == "in_scope"
                and str(row["usable_available_offer"]) == "1"):
            anchors[key][rid] = row
        elif (row["primary_offer_status"] == "quarantined" and "metadata timestamp differs" in row["quarantine_reason"]
              and row["availability_status"] == "available" and int(row["price_mad_cents"] or 0) > 0):
            leads[key][rid] = dict(retailer_id=rid, target_url=row["product_url"],
                                   refresh_listing_id=row["listing_id"], provenance=row["raw_path"])
            counts["timestamp_recheck_candidates"] += 1
    indexed = {}
    ambiguous = set()
    for row in inventory:
        counts["inventory_rows"] += 1
        rid, url = row["retailer_id"], row["target_url"]
        if rid not in sources or not product_link(url, sources[rid]) or identity(url) in known:
            counts["known_or_ineligible"] += 1
            continue
        key = inventory_identity(row)
        if not key:
            counts["unresolved_inventory_rows"] += 1
            continue
        uid = identity(url)
        if uid in indexed and indexed[uid][0] != key:
            ambiguous.add(uid)
        indexed[uid] = (key, row)
    for uid, (key, row) in sorted(indexed.items()):
        if uid not in ambiguous:
            rid = row["retailer_id"]
            leads[key].setdefault(rid, dict(retailer_id=rid, target_url=row["target_url"],
                                            refresh_listing_id="", provenance=row["provenance"]))
    counts["distinct_identified_new_urls"] = len(indexed) - len(ambiguous)
    counts["ambiguous_urls"] = len(ambiguous)
    jobs = []
    for key, choices in leads.items():
        have = set(anchors[key])
        available = set(choices) - have
        if len(have) >= 3 or len(have | available) < 2 or not available:
            continue
        for rid in list(available):
            if choices[rid]["refresh_listing_id"]:
                candidate = by_id[choices[rid]["refresh_listing_id"]]
                if any(any(f.endswith(("_conflict", "_ambiguous")) for f in comparison(candidate, anchor)[1])
                       for anchor in anchors[key].values()):
                    available.remove(rid)
        if len(have | available) >= 2 and available:
            priority = {1: 0, 0: 1, 2: 2}[len(have)]
            jobs.append((priority, -len(available), key, sorted(available)))
    positions, seeds = Counter(), []
    for priority, _, key, available in sorted(jobs):
        eligible = [rid for rid in available if positions[rid] < limit]
        needed = 2 if priority == 1 else 1
        if len(eligible) < needed:
            counts["groups_deferred_by_limit"] += 1
            continue
        selected = sorted(eligible, key=lambda rid: (not leads[key][rid]["refresh_listing_id"], positions[rid], rid))[:needed]
        basis = ("second_offer", "new_intersection", "third_offer")[priority]
        counts[basis + "_groups"] += 1
        for rid in selected:
            others = (set(anchors[key]) | set(selected)) - {rid}
            seeds.append(dict(leads[key][rid], matched_brand=key[0], category=key[1], matched_reference=key[2],
                              match_basis=basis, matched_source_retailers="|".join(sorted(others))))
            positions[rid] += 1
    return seeds, dict(counts, seeds=len(seeds), rechecks=sum(bool(s["refresh_listing_id"]) for s in seeds),
                       by_retailer=dict(positions), by_category=dict(Counter(s["category"] for s in seeds)))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--catalog-dir", type=Path, required=True, help="matching export_primary_offers directory")
    parser.add_argument("--config", type=Path, default=Path("config/sources.toml"))
    parser.add_argument("--inventory", type=Path, nargs="+", default=[])
    parser.add_argument("--category-cache", type=Path, nargs="+", default=[])
    parser.add_argument("--discover", action="store_true", help="also fetch permitted live category pages")
    parser.add_argument("--max-pages-per-retailer", type=int, default=12)
    parser.add_argument("--max-per-retailer", type=int, default=150)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    if min(args.max_pages_per_retailer, args.max_per_retailer) < 1:
        parser.error("request and seed limits must be positive")
    summary = json.loads((args.catalog_dir / "summary.json").read_text(encoding="utf-8"))
    if summary["input_db_sha256_after"] != file_sha256(args.db):
        parser.error("primary export does not correspond to input DB")
    scoped, _, _, _ = load_inputs(args.db, args.catalog_dir / "scoped_listings.csv")
    sources = {s["retailer_id"]: s for s in load_sources(args.config)
               if s["source_type"] == "retailer" and not gate_error(s)}
    if not sources or len({host(s["source_url"]) for s in sources.values()}) != len(sources):
        parser.error("need enabled retailers on distinct hosts")
    args.output_dir.mkdir(parents=True, exist_ok=False)
    rows = list(inventory_rows(args.inventory, args.category_cache, sources))
    live, robots = [], {}
    if args.discover:
        raw = Path("data/raw") / ("overlap_" + utc_now().replace(":", ""))
        with ThreadPoolExecutor(max_workers=len(sources)) as pool:
            for products, report, policy in pool.map(lambda s: discover(s, raw, args.max_pages_per_retailer), sources.values()):
                live.append(report)
                rows.extend(products)
                robots[report["retailer_id"]] = policy
        for report in live:
            if report["stopped_on_403_429"] or not report["robots_loaded"]:
                sources.pop(report["retailer_id"])
        def allowed(rid, url):
            return rid in sources and robots[rid].can_fetch(HEADERS["User-Agent"], url)
        rows = [row for row in rows if allowed(row["retailer_id"], row["target_url"])]
        scoped = {lid: row for lid, row in scoped.items() if allowed(row["retailer_id"], row["product_url"])}
    seeds, counts = plan_seeds(list(scoped.values()), rows, sources, args.max_per_retailer)
    write_csv(args.output_dir / "seeds.csv", seeds, SEED_FIELDS)
    report = dict(counts, db=str(args.db), input_sha256=summary["input_db_sha256_after"], discovery=live,
                  generated_at_utc=utc_now(), inventory=[str(path) for path in args.inventory],
                  category_cache=[str(path) for path in args.category_cache])
    (args.output_dir / "summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(counts, sort_keys=True))


if __name__ == "__main__":
    main()
