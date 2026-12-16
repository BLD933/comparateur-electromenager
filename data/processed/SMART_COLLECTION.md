# Smart collection results — 2026-12-14

Goal: raise the number of cross-retailer products toward 500 by collecting
missing retailer listings for references sold by exactly one other retailer,
instead of collecting new random products.

## Method

1. `scripts/harvest_matched_seeds.py` — from the cumulative catalog, targets =
   (brand, reference) keys present in exactly one retailer (1,307 keys;
   Electromall alone 896). Fetches only category pages (+ `rel=next`
   pagination in v2) of gate-passing retailers, rate-limited per config,
   stopping each host on HTTP 403/429. Keeps product links whose slug
   contains the reference (v1: substring; v2: whole token).
2. `scripts/collect_seed_urls.py` — fetches seed product pages into staging
   databases (`catalog_smart15.sqlite`, then `catalog_smart16.sqlite` based
   on it). Original run14 database untouched; source databases read-only.

## Results

| Stage | Seeds harvested | New listings accepted | New multi-retailer keys |
|---|---:|---:|---:|
| v1 (substring, first category pages) | 257 | 39 | +4 |
| v2 (token-boundary, paginated) | 269 | 21 | +7 |
| **Total** | **526** | **60** | **+11** |

Multi-retailer keys (loose brand+reference normalization, cumulative catalog):
496 (run14) → **507** (smart16).

Most seeds were already known/listings in run14 or failed parsing/scope;
only 60 of 526 fetched pages became new listings, and 11 created a new
cross-retailer group (e.g. Bosch KSV36VL30U and Haier HDPR3618DNPK at
Electroclub pairing with Electromall).

## Interpretation

Diminishing returns are clear: the remaining ~1,300 singleton references are
mostly long-tail Electromall products the smaller retailers do not carry, or
sit beyond reachable category pagination. Smart collection raised the
provisional ceiling slightly but cannot reach 500 *human-confirmed* products
on its own — confirmation still requires reviewer batches (see
`PLAN_500_PRODUCTS.md`), and strict usable-price ceilings remain far below
500. Report 507 loose provisional keys / 406 run13 groups / ~121–218
confirmable strictly — do not claim 500 validated products.
