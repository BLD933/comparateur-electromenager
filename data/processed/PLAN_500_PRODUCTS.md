# Plan to 500 human-confirmed multi-retailer products — SouMIQ brief subject 5

**Date of inspection:** 14 December 2026. **Deadline:** 18 December 2026 (4 working days: 14–17 Dec,
18 Dec reserved for submission freeze). **Snapshot of record:** run13
(`data/processed/catalog_expanded_run13.sqlite` + `data/processed/run13_catalog/`), as loaded by
`appliance_compare/app_data.py:load_catalog`. All counts below were computed for this plan by
re-running the gate logic itself (`exact_key`, `comparison` from `scripts/audit_matching.py`, and
`confirmed_counts` against the run13 eligible set) — they are not copied from README/AGENTS.
No code, data, annotation or threshold was changed to produce them.

## 0. Bottom line up front

**500 strictly confirmed products is arithmetically unreachable from the existing listings before
18 Dec.** The defensible ceiling on run13 is **195** confirmed groups with ≥2 usable (available +
priced) retailers, **329** confirmed groups under the gate alone regardless of current
availability, and **372** if every salvageable subgroup of a blocked group is also confirmed.
Even if all 596 quarantined run13 listings were legitimately reinstated, the ceiling rises only to
**273 strict / 488 loose** — still below 500, and that assumes a 100% human confirmation yield
with zero rejections. The realistic outcome of the sequenced plan in §4 is **≈180–220 strict
(≈330–420 loose)** confirmed groups, plus an honest pipeline claim for the rest (§7). This plan
therefore sequences the work so that every hour spent buys the highest-count, most-defensible
confirmations first, and defines in advance what will be reported if 500 is not reached.

## 1. Quantified funnel (own inspection, run13)

### 1.1 From listings to provisional groups

| Stage | Count | Source / definition |
|---|---:|---|
| Raw listings in run13 DB | 3,165 | `catalog_expanded_run13.sqlite` (13 retailer IDs) |
| In-scope eligible listings (`scope_status=in_scope`, retailer) | **2,292** | `run13_catalog/scoped_listings.csv`; 7 retailers (electromall 1,345; tangerois 392; switch_electro 237; electroplus 206; electro_bousfiha 98; electroplace 8; digitronics 6), 4 categories (refrigerator 855, washing_machine 675, oven 448, dishwasher 314) |
| Primary-parser accepted (= eligible here) | 2,292 | `run13_catalog/primary_offer_listings.csv` |
| Available + priced (`usable_available_offer=1`) | **1,480** | scoped/primary exports |
| Priced at all (positive cents) | 1,496 | primary export |
| Listings with a complete exact key (brand + category + reference all non-empty) | 2,074 | `exact_key()` = (normalized_brand, prepared_category, normalized reference) |
| Listings excluded from exact-key buckets (incomplete key) | **218** | 201 missing brand only; 16 missing reference only; 1 missing both. Of these, 142 are usable/priced |
| Complete-key buckets | 1,473 | |
| — single-retailer buckets (incl. same-retailer duplicates) | 1,067 buckets / 1,080 listings (655 usable, 669 priced) | by category: refrigerator 437, washing machine 351, oven 145, dishwasher 134 |
| — **provisional multi-retailer exact-key groups** | **406** (994 listings) | retailer count: 2 retailers ×267, 3 ×102, 4 ×34, 5 ×3; size: 2 listings ×264, 3 ×105, 4 ×34, 5 ×3. Categories: refrigerator 155, washing machine 116, oven 70, dishwasher 65 |
| Active confirmed products in the app today | **0** | `APPLIANCE_CONFIRMED_ANNOTATIONS` unset; `load_catalog(..., annotations=None)` |

Field completeness over the 2,292 eligible: missing `normalized_brand` 202, missing
`prepared_reference` 17 (missing `raw_model` 159), missing capacity 860, missing finish tokens
1,125; `reference_source` = raw_model 2,133 / title_inferred 142 / empty 17. Unknown metadata is
*allowed* by the gate (a human confirmation may cover it); only explicit contradictions block.

### 1.2 How many of the 406 are priced, and confirmable in principle?

"Confirmable in principle" = replicating the final `confirmed_counts` per-group checks
(`scripts/audit_matching.py:272-297`): ≥2 distinct eligible retailers, one coherent complete
exact identity, connected positive edges, and **all** within-group pairs clean under
`comparison()` (no `*_conflict`, `*_ambiguous`, or `condition_or_bundle_risk` flag). Unknown
attributes do not block. Minimal positive edges needed per group = listings − 1 (spanning tree);
the gate itself checks every pair.

| Subset of the 406 provisional groups | Groups |
|---|---:|
| All 406 are multi-retailer by construction | 406 |
| ≥2 distinct retailers with a positive price (any availability) | **248** (246 with ≥2 usable + 2 priced-but-unavailable) |
| ≥2 distinct retailers usable (available + priced) | **246** |
| ≥1 usable retailer | 366 |
| No usable retailer at all | 40 |
| **All-pairs clean ⇒ confirmable in principle** | **329** (777 listings; 70 groups contain a title-inferred member, 197 a capacity-missing member — reviewable, not blocking) |
| Clean **and** ≥2 usable retailers (strict ceiling, run13) | **195** |
| Clean **and** ≥2 priced retailers | 197 |
| Clean and ≥1 usable | 302 |
| Blocked by ≥1 contradictory pair | **77** |
| Blocked but with a clean multi-retailer subgroup (drop ≥1 listing) | 43 (of which 23 have ≥2 usable retailers ⇒ strict salvage ceiling 195 + 23 = **218**, loose ceiling 329 + 43 = **372**) |

Blocked-group flag composition (a group can carry several): `capacity_conflict` 39 groups,
`finish_conflict` 37, `capacity_ambiguous` 10, `edition_conflict` 2, `spin_speed_conflict` 1.
These 77 groups / 217 listings are the salvage queue (§4, Batch C): a reviewer may confirm a
clean subgroup and exclude the conflicting listing(s) with a documented reason — the group still
counts **once**. Splitting one provisional group into two "products" is only legitimate if the
reviewer independently establishes two real variants (different capacity/finish *and* different
product code on the manufacturer page); splitting on a tokenizer artefact to inflate the count
would be fabrication.

For the training workload: the 329 clean groups need 448 spanning positive pairs minimum
(593 pairs if reviewed exhaustively). Review is per-**group**, not per-pair — the reviewer
inspects all member listings' titles/URLs/evidence once.

### 1.3 What already exists and passes the run13 gate today

Verified by running `confirmed_counts(path, run13_eligible)` (2,292 eligible) directly:

| File | Result on run13 |
|---|---|
| `paires_confirmees.csv` (Maryam, 170 positive pairs, 125 declared groups) | **REJECTED** — first failure `CAN-hpr5718enmx … finish_conflict` (§3) |
| `data/processed/matching_review_needed_20261211/confirmed_annotations_merged.csv` (154 pos. Maryam / 207 neg. Mohammed) | **PASSES: 121 groups, 120 with ≥2 usable retailers** — but not enabled in the app, and its negatives are assisted (§6) |
| `…/confirmed_annotations_merged_run11_fullsign.csv` (440 groups) | **REJECTED on run13** — "pair must contain two distinct eligible retailer listings" (its listings are largely quarantined/not-permitted in run13, §2) |
| `…/confirmed_annotations_merged_run14_v2.csv` (442 groups) | **REJECTED on run13**, same reason |

So the starting asset is **121 gate-passing groups (120 strict)**, all subsets of the 329 clean
groups. Everything in §4 is about adding to those 121 honestly, not about rescuing the
run11/run14 files onto the wrong snapshot.

## 2. The quarantine swing factor (why "529" and "442" do not count on run13)

Run13 excludes **596** listings as `latest_primary_evidence_quarantined`
(`run13_catalog/primary_offer_quality.csv`): 566 for "raw metadata timestamp differs from latest
observation/collection timestamp" (`scripts/export_primary_offers.py:150-154`), 22 explicit
tax-exclusive (HT) offers, 7 identity disagreements, 1 failed latest check. The timestamp
quarantine is concentrated in the Dec-11/12 retailer adapters: digitronics 258, electroclub 193,
electromax 65, electroplace 62, goldvision 4. A further 152 listings (leprix 129, jumia 23) are
`retailer_not_permitted` and must stay out (leprix is a comparator aggregate, not a retailer offer).

Upper bound if those 596 were reinstated into eligibility (computed on the 2,888-row
pre-quarantine quality universe, same `exact_key`/`comparison` logic):

- Provisional groups: 406 → **528** (+122 new keys; 146 existing keys would also gain retailers,
  which does not increase the group count). This is exactly the historical run11 figure (529,
  run11 `matching_review_run11/scoped_listings.csv` in-scope 2,914 includes these listings;
  `exact_key_audit_run11/exact_key_groups.csv` = 529 groups). Run11 counted them because run11's
  scope did not yet apply the primary-evidence quarantine — that is a scope-definition artefact,
  not 529 validated products.
- All-pairs clean: **422** (not 329 + 110: adding quarantined members breaks 17 previously clean
  run13 groups; 312 of the 329 stay clean).
- Clean with ≥2 usable retailers: **235**; ≥2 priced: 279.
- Salvageable subgroups among the 106 blocked: 66 (38 with ≥2 usable).
- **Enlarged ceiling: 273 strict (235 + 38), 488 loose (422 + 66).** Still 
**below 500 loose, before any human rejection.** The only legitimate reinstatement path is fresh
evidence, never gate relaxation (§4, Step 5): diagnose the timestamp mismatch on a sample, fix the
collector if it is a collector bug, re-collect the targeted listings into a **new** snapshot, and
re-run `export_primary_offers.py` → `prepare_review.py` → `audit_matching.py --count-only` on it.
Note the app hardcodes run13 paths (`load_catalog` reads `run13_catalog/*` and
`catalog_expanded_run13.sqlite`), so an enlarged snapshot cannot be enabled in the UI without a
code change to `app_data.py` — out of scope for the 18 Dec freeze unless explicitly scheduled.
Recommendation: treat any enlarged-universe result as provisional pipeline evidence in the report,
and keep run13 as the snapshot of record.

## 3. Fixing the 4 finish-conflict groups (CAN-hpr5718enmx, CAN-wan2821xme, CAN-wgk264zxme, CAN-wlz2421sma)

Root cause (verified member-by-member): the tokenizer (`appliance_compare/preparation.py:46-51,114`)
maps `argent`/`silver` → `silver` and `inox` → `inox` as *different* tokens. Retailer titles that
say "Argent inox" yield the set `{inox|silver}`; titles that say only "inox" or only "silver"
yield singletons. `comparison()` joins the sorted set, so `{inox}` ≠ `{inox|silver}` ⇒
`finish_conflict`, and `confirmed_counts` rejects the whole group regardless of the reviewer's
declaration. This is a copywriting-synonym artefact, not evidence of different variants — but it
still cannot be waved through.

Legitimate resolutions, in order of preference:

1. **Subgroup confirmation (no code change, do this).** The reviewer confirms the maximal clean
   subgroup and excludes the redundant-synonym listing(s), with the reason recorded in
   `review_notes`. Each group still counts once; nothing is gained or lost vs the 125-group claim
   except gate compliance:
   - `CAN-wan2821xme` (Bosch 8 kg): drop tangerois (`{inox|silver}`, title "ARGENT INOX"); keep
     switch_electro (`{inox}`) + electroplus (no finish token) — 2 retailers, clean.
   - `CAN-wgk264zxme` (Bosch 11 kg): drop electroplus and tangerois (both `{inox|silver}`); keep
     electro_bousfiha (`{inox}`) + electromall + switch_electro (no finish) — 3 retailers, clean.
   - `CAN-wlz2421sma` (Bosch 8 kg Slimline): drop tangerois (`{inox|silver}`); keep electroplus +
     electromall (no finish) + switch_electro (`{silver}`) — 3 retailers, clean.
   - `CAN-hpr5718enmx` (Haier 464 L): electroplus `{inox}` vs electro_bousfiha `{grey}` is a real
     colour-word difference — do **not** merge `grey`/`inox` globally. Drop electro_bousfiha;
     keep electroplus + tangerois (no finish/capacity tokens; identity rests on `raw_model`
     HPR5718ENMX from the parsed offer — the reviewer must confirm that token on the retained
     evidence page, since the tangerois title shows an internal code "34005944"). If that check
     fails, this group is dropped entirely (−1, honestly).
   Expected gain: **+4 groups** over the merged 121 (→ 125) if both reviewers agree.
2. **Uniform tokenizer fix (only with a decision gate, §4 Step 6).** Canonicalise `silver` and
   `inox` into one class in `_FINISHES` (e.g. both → `inox`), applied to *every* listing by
   re-running `scripts/prepare_review.py` into a new directory — never hand-editing these 4 rows.
   This resolves 3 of the 4 groups (not CAN-hpr5718enmx's grey/inox) but regenerates the whole
   scoped catalog, so the merged 121 must be re-validated against the regenerated eligibility
   before anything is enabled. Given the deadline, option 1 is preferred; option 2 is a
   post-freeze improvement unless time remains after Batch B.

Explicitly forbidden: editing finish tokens in a CSV, relaxing `comparison()`/`confirmed_counts`,
or signing the 125-group file as-is. The gate is the gate.

## 4. Sequenced plan (14–17 Dec), tied to existing scripts/files

Ordering principle: **strict-usable clean groups first** (highest defensibility per minute),
then loose clean, then salvage, then near-miss. Every batch is reviewed from blank annotation
fields; assistant proposals (`scripts/generate_assistant_proposals.py`,
`assistant_review_proposals.csv`, `assistant_semantic_review.csv`) are never shown to reviewers
during their pass and never promoted to labels.

### Step 0 — Freeze and build the run13 review queue (14 Dec, Mohammed, ~1.5 h)

- Confirm run13 counts: `.venv/bin/python scripts/audit_matching.py --db data/processed/catalog_expanded_run13.sqlite --scoped-listings data/processed/run13_catalog/scoped_listings.csv --review-candidates data/processed/run13_catalog/review_candidates.csv --count-only` (expect 406 provisional).
- Generate the audit + evidence queue into a **new** directory (the tool refuses overwrites):
  `scripts/audit_matching.py … --output-dir data/processed/exact_key_audit_run13_20261214 --seed 20261214 --sample-size 100`
  (writes `exact_key_groups.csv`, `exact_key_pairs.csv`, `listing_evidence.json`).
- Build the blank human sheet for the priced tier:
  `scripts/review_exact_sample.py --db data/processed/catalog_expanded_run13.sqlite --scoped-listings data/processed/run13_catalog/scoped_listings.csv --primary-listings data/processed/run13_catalog/primary_offer_listings.csv --audit-dir data/processed/exact_key_audit_run13_20261214 --priced-only --output-dir data/processed/exact_key_audit_run13_20261214/priced_evidence_review`
  (`human_review.csv` ships with all annotation fields blank — verify, do not pre-fill).
  Run a second, non-priced-only pass into a sibling directory for the loose tier (Batch B).
- Sort the queue by the §1.2 tiers (≥2 usable → ≥2 priced → ≥1 usable → none), then by group size
  ascending (2-listing groups are fastest). Assign Batch A/B/C slices to reviewers (§5).
- Diagnostic baseline (read-only, enables nothing):
  `.venv/bin/python scripts/audit_review_alignment.py --output-dir data/processed/review_alignment_20261214`
  (records the 125-claim rejection and the merged-121 pass; keep with the report annex).

### Step 1 — Batch A: strict tier (14–15 Dec) — target +75 new groups (195 strict total incl. merged re-check)

- **A0, merged-121 blind re-check (Mohammed, §5):** independently re-label the 121 groups of
  `confirmed_annotations_merged.csv` from evidence alone (Maryam's 5 Dec positives are the claim
  under test; her 154 positive pairs need a second pair of eyes before they are enabled).
- **A1, new strict groups:** the 195 − 120 = **75** clean groups with ≥2 usable retailers that are
  not in the merged file. Primary review by Maryam, sequential-blind verification by Mohammed
  (§5). Deliverable: agreed positives only, exported to the annotations schema
  (`listing_id_a/b, label, variant_mismatch, canonical_group_id, reviewer, review_status,
  confirmation_basis, reviewed_at_utc, review_notes` — exactly `CONFIRMATION_FIELDS`).
- Gate check after each sub-batch: `scripts/audit_matching.py --db data/processed/catalog_expanded_run13.sqlite --scoped-listings data/processed/run13_catalog/scoped_listings.csv --review-candidates data/processed/run13_catalog/review_candidates.csv --count-only --confirmed-annotations 
  


`annotations.csv>`; expect the agreed-group count and no rejection before proceeding.

### Step 2 — Batch B: loose clean tier (15–16 Dec) — target up to +134 groups (329 loose total)

- B1: clean groups with ≥1 usable retailer not yet done (302 − 195 = 107 groups).
- B2: remaining clean groups (329 − 302 = 27, no usable retailer at freeze time; they count only loose).
- Same protocol as Batch A. Stop rule: if Batch A slips, B2 is dropped first, then B1 is trimmed by group size.

### Step 3 — Batch C: salvage blocked groups (16 Dec) — target up to +43 loose / +23 strict subgroups

- The 77 blocked groups (§3 method): reviewer confirms a clean subgroup, excludes conflicting listings with a documented reason, and may label excluded pairs `variant_mismatch=1` only when the manufacturer evidence shows a genuinely different variant/capacity.
- Include the 4 finish groups of §3 here first (+4 expected).
- Capacity-conflict reviews must check the retailer page spec, not just the title: a title typo (e.g. 66 L vs 71 L) is a salvage; a real capacity difference is a different variant and the subgroup is one product only.

### Step 4 — Near-miss singletons (only if a uniform normalization fix lands by 15 Dec noon; else deferred)

Own inspection of the 1,298 singleton/incomplete listings (1,080 singleton-bucket + 218 incomplete-key; 797 usable):

- **Brand-prefixed references:** 32 listings whose prepared reference is the brand compacted onto the model code (e.g. `boschsms44di01t` vs `sms44di01t`); 13 pairs are singleton×singleton (new groups), 19 join an already-provisional group (no new count). Only 7 pairs have both sides usable.
- **Missing brand:** 201 listings (129 ovens) have an empty `normalized_brand` but a reference; only **7 unique cross-retailer exact-reference pairs** exist (Franke/Moulinex oven codes, brand visible in the title), i.e. at most +7 groups, and only after a uniform brand-dictionary fix in `appliance_compare/preparation.py`.
- **Other near misses are not confirmable under the gate:** same brand+category singleton pairs with Levenshtein ≤1 on the reference: 42 pairs (26 variant-clean), ≤2: 104 pairs (66 clean); prefix pairs: 28 (22 clean). Most differ by a meaningful digit (different model). Crucially, `confirmed_counts` requires one coherent *exact* identity, so any pair with different prepared references is rejected no matter what a human declares — near-miss yield toward the confirmed count is **zero** unless `prepare_listing` normalization is changed uniformly and the catalog regenerated (new `prepare_review.py` output directory, then re-audit). Reviewer time on near misses before that fix buys training hard-negatives only, not product count.
- Missing-reference listings (17) cannot be confirmed without a reference established from retained evidence; missing-brand listings (201) only via the 7 pairs above.

### Step 5 — Quarantine reinstatement (parallel track, Mohammed, 14–16 Dec; pipeline only unless it lands by 16 Dec morning)

- Diagnose offline first: sample 2 listings per affected retailer (digitronics, electroclub, electromax, electroplace) and diff the sidecar `collected_at_utc` against the observation timestamps in `primary_offer_quality.csv` (566 of 596 quarantines are this single reason, `export_primary_offers.py:150-154`).
- If it is a collector bug (different timestamp written to sidecar vs DB), fix the collector, then re-collect **only** the quarantined listings that sit in the 122 new provisional keys (§2: 136 listings), not all 596, via `scripts/collect_seed_urls.py --seeds 
targeted_seeds.csv --output-db data/processed/catalog_expanded_run15.sqlite` into a NEW staging DB (source gates in config/sources.toml apply; 20 req/min/host ceilings make 136 listings across 4 hosts a 1-2 h job if no host blocks).
- Then export and re-audit the new snapshot only: `scripts/export_primary_offers.py --db data/processed/catalog_expanded_run15.sqlite --output-dir data/processed/run15_catalog`, `scripts/prepare_review.py --db data/processed/catalog_expanded_run15.sqlite --output-dir data/processed/matching_review_run15`, and `scripts/audit_matching.py --count-only` on the run15 files. Never relax `validate_evidence` and never hand-edit timestamps: a listing whose retained evidence genuinely disagrees stays quarantined.
- Decision gate 16 Dec morning: only if run15 export passes and the new keys are clean does a Batch D (new keys, strict first) replace Batch B2. Otherwise run15 numbers are reported as provisional pipeline (§7) and run13 remains the snapshot of record (the app's `load_catalog` hardcodes run13 paths).

### Step 6 — Normalization fixes: explicit go/no-go at 15 Dec noon

Candidate uniform fixes in `appliance_compare/preparation.py`: (a) strip a redundant brand prefix from the prepared reference; (b) add missing brands (franke, moulinex) to `_BRANDS`; (c) canonicalise silver/inox in `_FINISHES` (§3 option 2). Each fix changes eligibility/identity fields, so after any fix the merged-121 file must be re-validated with `confirmed_counts` on the regenerated scoped listings before it can be enabled. Default decision: **no-go** unless Batch A is complete early; the subgroup method (§3) achieves the same count for the 4 named groups with zero catalog risk.

### Step 7 — Assembly, enablement, freeze (17 Dec)

- Assemble one annotations CSV from agreed rows only (schema in Step 1), with per-pair `reviewed_at_utc` = actual review date/time (not batch dates copied from a signing day), `review_status=confirmed`, `confirmation_basis=independent_human_review`, disagreements and salvage exclusions documented in `review_notes`.
- Validate: `scripts/audit_matching.py --count-only --confirmed-annotations `
file.csv` on run13 (expect the agreed count; any rejection is fixed by removing the offending group, never by editing the gate). Run the read-only alignment diagnostic into a new directory: `scripts/audit_review_alignment.py --output-dir data/processed/review_alignment_20261217`.
- Enable only then: point `APPLIANCE_CONFIRMED_ANNOTATIONS` (app config) at the validated file, verify the Methodology panel counts (`appliance_compare/review_audit.py`) against the gate output, and record the four distinct numbers in the report: eligible listings, provisional groups, gate-confirmed groups, strict multi-usable groups.
- Freeze 17 Dec evening. Anything not double-reviewed by then is excluded, however good it looks. 18 Dec is submission only.

## 5. Double-review independence protocol

Reviewer identity cannot be authenticated by tooling (`confirmed_counts` checks declarations, not people) — the protocol below is what makes the declarations defensible:

1. **Blind first pass.** Each reviewer works from a separate copy of the blank `human_review.csv` (Step 0), with evidence limited to listing titles, URLs, references, capacity/finish tokens and retained-evidence hashes. Assistant proposals and the other reviewer's labels are not visible. Working sheets stay out of the annotations file; uncertain rows are kept in the working sheet only (the gate schema accepts only explicit 0/1 labels).
2. **Sequential-blind verification.** For Batch A, Maryam is primary reviewer; Mohammed re-labels each group from evidence *before* seeing her label (labels compared only afterwards). For the merged-121 (A0), roles reverse: Mohammed labels blind against Maryam's 5 Dec claim. A group counts only when both labels agree positive with `variant_mismatch=0` and the same membership.
3. **Adjudication.** Disagreements are reviewed jointly once, against the retailer/manufacturer page. Outcomes: agree-positive (counts), agree-negative/variant (recorded as a hard negative only if both reviewers independently judged it — this is also the source of reference_equal=1 hard negatives, §8), or unresolved (excluded entirely). Assume a 5–15% disagreement rate; unresolved groups are dropped, not negotiated into positives.
4. **No self-confirmation.** Nobody verifies their own batch. The person who collected a listing may review it, but the verifier must not be its collector-primary.
5. **Provenance honesty.** Each exported row carries the actual reviewer name, actual review timestamp, and notes for salvage drops. Batch-signing hundreds of rows under one timestamp (as in the run11/run14 files, §8) is explicitly not repeated.

## 6. Reviewer throughput and hours (14–17 Dec)

Existing timestamps cannot calibrate throughput: every prior file uses a single batch date per
reviewer (Maryam: 170 pairs on 2026-12-05; Mohammed: 207 negatives on 2026-12-11; 900 run11 positives on 2026-12-12), so rates below are planning assumptions for evidence-sheet work on exact-key groups, to be replaced by measured rates after the first 20 groups on 14 Dec:

| Work unit | Assumed time | Basis |
|---|---:|---|
| Primary review, clean exact-key group (2–3 listings) | 5 min/group | Open evidence rows, check reference/capacity/finish/energy, assign group or uncertain |
| Sequential-blind verification, clean group | 3 min/group | Label from evidence before unblinding; mostly confirms reference + variant flags |
| Salvage/blocked group (Batch C) | 12 min/group | Identify conflicting listing, check retailer/manufacturer spec, document drop reason |
| Near-miss pair (only if Step 6 goes ahead) | 10 min/pair | Verify brand-prefix/capacity on source pages |
| Adjudication of a disagreement | 15 min each, assume 10% | Joint page check; unresolved = excluded |

Capacity: 14–17 Dec = 4 days × ~3 focused review hours/day/person (the rest is report, UI freeze and contingency) = **~12 h per reviewer, ~24 person-hours total**.

| Batch | Work | Person-hours |
|---|---|---:|
| Step 0 queue + diagnostics | Mohammed | ~1.5 h |
| A0 merged-121 blind re-check (121 × 3 min, Mohammed) | verification only | ~6 h |
| A1 75 new strict groups (75 × 5 min Maryam + 75 × 3 min Mohammed) | both passes | ~6.3 + 3.8 = ~10 h |
| B1 loose tier, first ~50 groups (fill remaining capacity) | both passes | ~6.7 h |
| C salvage strict-first subset (~15 groups incl. the 4 finish groups) | primary-led | ~3 h |
| Adjudication + assembly/gate/freeze (Step 7) | both | ~3 h |
| **Total planned** | | **~30 h vs ~24 h capacity** |

The plan is deliberately over-subscribed: the stop rule (§4) trims B2, then B1, then Batch C beyond the 4 finish groups. Expected yield at realistic 85–95% agreement on reviewed clean groups: **strict ≈ 180–215, loose ≈ 300–400** by 17 Dec. Any claim of 500 would require reviewing ≈500 groups twice — ≈85+ person-hours of review alone — which does not exist before the deadline.

## 7. What counts toward the 500 — strict vs loose readings, and the fallback claim

- **Strict reading (recommended for the report's headline):** a product counts iff it is a disjoint group in a validated annotations file (`confirmed_counts` pass, `independent_human_review` declarations, §5 protocol) **and** has ≥2 distinct retailers with `usable_available_offer=1` (available + priced) in the run13 export. Ceilings: 195 clean + 23 salvage = **218 on run13**; 273 in the enlarged universe. The merged-121 contributes 120 strict before any new review.
- **Medium reading:** same gate-confirmed groups with ≥2 priced retailers regardless of current availability: ceiling 197 clean on run13 (+ salvage priced subset). Use only if explicitly labelled as such.
- **Loose reading (gate only):** gate-confirmed multi-retailer groups regardless of today's price/availability (availability is a dated observation, identity is not): ceiling 329 + 43 = **372 on run13**, 488 enlarged. This is the correct reading for "confirmed products" as a matching claim, but it must not be sold as "products with prices across retailers" for groups with no usable price.
- **Never counts:** provisional exact-key groups (406 run13 / 528 enlarged), assistant proposals of any flavour, run11/run14 signed files evaluated on the wrong snapshot (both reject on run13, §1.3), listing counts, pair counts, or groups confirmed by only one untriangulated pass where §5 requires two.

**Fallback honest claim (use verbatim structure, fill in the frozen numbers):** "Le catalogue run13 contient 2 292 fiches éligibles de 7 enseignes (1 480 offres disponibles et tarifées). L'appariement exact produit 406 groupes provisoires multi-enseignes non validés ; après revue humaine indépendante en double passe aveugle et application du contrôle `confirmed_counts`, N groupes sont confirmés, dont M avec au moins deux enseignes offrant un prix disponible. L'objectif du sujet (500 à 1 000 produits validés multi-enseignes) n'est pas atteint : le plafond atteignable sur l'inventaire actuel est de 218 groupes stricts (372 au sens large), et de 273/488 si les 596 fiches mises en quarantaine pour incohérence de preuve sont re-collectées — ce qui reste sous 500. Nous rapportons donc un pipeline de 528 groupes provisoires (univers pré-quarantaine), 406 sur le périmètre validé run13, et la fraction confirmée ci-dessus, sans présenter aucun groupe provisoire ou assisté comme validé."
If Step 5 lands, replace the pipeline sentence with the run15 provisional count and its strict/loose ceilings; if it does not, keep run13 numbers and list quarantine reinstatement as future work.

## 8. Risks

- **reference_equal leakage (run14 perfect scores are an artefact).** In `training_run14_v2_14/report.json` (442 groups, 1,218 pairs: 1,018 positive / 200 negative) the positives were selected by exact reference and the negatives are reference-different by construction, so `reference_equal` alone separates the classes and the perfect CV/test scores measure dataset construction, not matching skill. Any model trained on the new annotations must either drop `reference_equal` (report the ablation) or add hard negatives with `reference_equal=1` (same reference, different variant — Batch C salvage drops are exactly this) and positives with `reference_equal=0` (brand-prefix near misses, Step 4). Never quote run14 perfect scores without this caveat.
- **Assisted-label bias.** The run11-fullsign file signs 900 Mohammed positives on a single day (2026-12-12) immediately after `assistant_semantic_review.csv`; run14_v2 repeats the pattern (898). The merged-121 file's 207 Mohammed negatives are likewise assistant-generated negatives signed after spot-check (disclosed in `negative_reviewer_sheet_SIGNED.csv` notes). None of these is independent gold: they may be used for training only with provenance disclosed, and they do not count toward §7 strict/loose totals. The §5 blind protocol exists specifically to break this circularity for the claimed counts.
- **Gate/snapshot mismatch.** Annotations are only meaningful against the eligible set they were reviewed on. Run11/run14 files reject on run13 (§1.3); conversely run13-confirmed groups must be re-validated before reuse on any regenerated catalog (Step 6). The app's review-audit panel (`appliance_compare/review_audit.py`) already encodes this lesson: each export must be controlled on its own listing perimeter.
- **Quarantine temptation.** The 566 timestamp quarantines look like a one-line exporter fix. Relaxing `validate_evidence` (`scripts/export_primary_offers.py:150-154`) to admit them would manufacture eligibility from inconsistent evidence and invalidate every downstream count. Step 5's fresh-evidence route is the only legitimate one; if it cannot finish by 16 Dec, the honest outcome is the §7 fallback, not a relaxed gate.
- **Reviewer evaporation.** Both reviewers also own report/presentation/UI freeze tasks. The stop rules in Steps 2–3 and the 17 Dec freeze are part of the plan, not pessimism: an unreviewed group excluded on 17 Dec is a correct outcome, and the report numbers must be taken from the frozen file, never from targets in this plan.

