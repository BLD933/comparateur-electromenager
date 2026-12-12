# Presentation Draft — 15-Minute Talk Script

**Talk:** Appliance price comparison in Morocco — matching products across retailers, and an honest attempt at price-drop prediction
**Duration:** 15 minutes spoken (≈45–60 s/slide, 14 slides) + Q&A
**Deadline context:** 18 December 2026
**Sources for every number below:** `README.md` (Data phase status), `data/processed/PROBLEMS_REGISTER_20261212.md`, `data/processed/training_run11_fullsign_v82/`, `data/processed/fresh_test_eval2_20261212.json`, `data/processed/amazon_model_test_20261212.json`, `app.py`. No number is invented; where a result was invalidated, the slide says so.

> CRISP-DM mapping used through the talk: **1** Business Understanding (S2) · **2** Data Understanding (S3) · **3** Data Preparation (S4–S5) · **4** Modelling (S6–S8 matching, S9–S11 price) · **5** Evaluation (S7–S8, S10) · **6** Deployment (S12–S13).

---

## Slide 1 — Title (0:00–0:50)

**On slide:**
- Appliance comparison — Morocco: *same product, twelve shops, twelve prices*
- Two questions: (1) Which listings are the same product? (2) Will the price drop ≥10% soon?
- Honest headline: matching works with a disclosed shortcut; price prediction is *not yet trainable* on clean data

**Speaker notes (~50 s):** "A Moroccan shopper sees the same washing machine at very different prices — but only if the listings are actually the same product. We built a local comparison app over 3,165 listings from 12 retailers. Matching: we can do it, and I'll show you a perfect score that you should *not* trust at face value. Price drops: the honest answer is 'insufficient clean history' — and I'll show exactly why, including bugs we found in our own parsers."

**Transition:** "First, why this problem is hard."

---

## Slide 2 — Business Understanding: why matching is the whole problem (0:50–1:45) · CRISP-DM 1

**On slide:**
- Retailers title the same SKU differently (brand order, suffixes, capacity, finish, edition)
- Without a canonical product, "cheapest" is meaningless — you compare different variants
- Brief targets: 500–1,000 confirmed products; price task = ≥10% drop within 15 days
- Our stance: provisional ≠ confirmed; no prediction shown without clean labels

**Speaker notes (~55 s):** "The business question sounds simple — show the cheapest offer. But listings differ in capacity, finish, or edition under nearly identical titles, so naive title matching merges different products. The brief asks for 500–1,000 products and a 15-day, ≥10% drop prediction. We keep two counts separate all the way through: provisional exact-key groups are *candidates*; only signed, gate-checked pairs count as confirmed."

**Transition:** "What data did we actually collect?"

---

## Slide 3 — Data Understanding: 3,165 listings, 12 retailers, 4,723 observations (1:45–2:40) · CRISP-DM 2

**On slide:**
- Run11 snapshot: **3,165 listings, 12 retailers** (incl. marketplace Jumia), **4,723 observations**
- Categories in scope: refrigerators, washing machines, dishwashers, ovens/cookers
- **529 provisional** cross-retailer exact-key groups (1,465 exact pairs, 1,429 listings in groups)
- **440 signed confirmed** groups (1,033 positive pairs + 207 negatives = 1,240 rows)
- Electroplanet & Marjane: **not** in the panel (403 / CGU — Slide 4)

**Speaker notes (~55 s):** "Run11 has 3,165 listings across 12 retailers. Exact-key grouping — brand + category + full reference — gives 529 provisional groups, inside the brief's 500–1,000 range *as provisional candidates*. After strict signed intake and gate checks, 440 groups survive as confirmed. Those are different claims, and the app labels them differently. Two famous retailers are absent for legal/technical reasons I'll explain next."

**Transition:** "Collection was governed, not just scraped."

---

## Slide 4 — Collection & governance: identified bot, robots-checked, hosts that say no (2:40–3:35) · CRISP-DM 3a

**On slide:**
- Identified user-agent, ≥5 s between requests, host stops on HTTP 403/429, robots.txt checked
- New retailers added Dec 11–12 (staging DBs): Jumia 23 priced, Goldvision 20/20, Digitronics 33/33, Electroplace 35/35, Electroclub 40/40
- **Electroplanet + Marjane blocked:** Cloudflare 403 to identified bot (re-probed 2026-12-11); Marjane CGU requires prior written authorisation — no bypass attempted
- Raw HTML retained locally → enables parser backfill (Slide 10)

**Speaker notes (~55 s):** "Every adapter uses an identified bot, respects robots, and stops a host on 403 or 429 — we never rotate proxies or fake a browser. Electroplanet returned Cloudflare 403 even to our identified agent, and Marjane's terms require prior written authorisation, so both stay excluded; Jumia covers the marketplace slot instead. Retaining raw HTML turned out to be essential: it let us re-parse history later instead of trusting broken prices."

**Transition:** "Preparation is where we found our worst bugs."

---

## Slide 5 — Preparation: normalisation, and the parser bug that poisoned price labels (3:35–4:35) · CRISP-DM 3b

**On slide:**
- Normalisation: brand dictionary, `prepared_reference` (raw_model vs title-inferred — not verified SKU), capacity/unit, finish tokens; unknown ≠ equal
- Bug shared by `electrokoban_v1` + `electromall_v1`: (a) lower-median over *all* `.woocommerce-Price-amount` elements incl. related products; (b) comma-decimal `"235,00"` → ×10,000
- Fix `*_v2`: JSON-LD `priceSpecification` first (skip ListPrice), summary-only fallback; verified on raw HTML (e.g. 198000¢ both days)
- Backfill: all 235 v1 observations re-parsed from raw HTML into run13 (**212 prices changed**)

**Speaker notes (~60 s):** "Preparation normalises brand, reference, capacity and finish — and treats unknown attributes as unknown, never as equal. But the WooCommerce adapters had two bugs: they took the median over every price element on the page, including related products, and mishandled comma decimals, inflating prices roughly ten-thousand-fold. We fixed both adapters to read JSON-LD first, verified against raw HTML, and backfilled 235 observations — 212 prices changed. That backfill is what revealed the true price-label count on Slide 10."

**Transition:** "Now the modelling: first, matching listings into products."

---

## Slide 6 — Modelling (matching): labels, and who actually labelled what (4:35–5:35) · CRISP-DM 4a

**On slide:**
- Maryam EL HAJJY independent gold (2026-12-05): **154 positive pairs kept** after excluding 16 pairs in 4 gate-conflicting groups (from 170 positives)
- 207 hard negatives: assistant-generated proposals, **signed by Mohammed Bouloud at his instruction after spot-check**, assistant semantic review disclosed in-row — *not* independent manual review of all 207
- Full-sign run11 intake: 1,295 reviewed pairs + Maryam gold + v1 negatives → **440 groups / 1,240 rows** (94 contradictory `DIFFERENT_VARIANT` pairs dropped, ~60 gate-incoherent groups excluded iteratively)
- Artifact: `training_run11_fullsign_v82/` matcher (Logistic selected)

**Speaker notes (~60 s):** "Label provenance matters, so we state it on the slide. Maryam's positives are independent human review. The 207 hard negatives were assistant proposals that Mohammed signed after a spot-check, with the assistant's semantic review disclosed row by row — we never call that independent gold. The full-sign v82 intake merges all reviewed run11 pairs, drops 94 contradictory variant pairs, and iteratively excludes gate-incoherent groups, leaving 440 confirmed groups. The strict training gate checks CSV coherence, not identity — declarations are not authentication."

**Transition:** "That dataset produces a suspiciously perfect score. Here's why."

---

## Slide 7 — Modelling (matching): F1 = 1.000 is a construction artefact (5:35–6:35) · CRISP-DM 4b/5a

**On slide:**
- LR / HistGB: CV and test **F1 1.000** — *do not quote as accuracy*
- Cause: positives share the full reference by construction; negatives differ in reference by construction → `reference_equal` separates the classes
- Permutation importance (v1): dropping `reference_equal` costs **0.285**; all other features ≈ 0
- Ablation: removing explicit ref features still gives CV F1 **0.991** — titles leak the reference
- Honest baselines: TF-IDF cosine test F1 **0.69** (v1 intake) / **0.936** (full-sign v82)

**Speaker notes (~60 s):** "Logistic regression and HistGradientBoosting both score F1 1.000. That is a dataset-construction artefact: we built positives to share a full reference and negatives to differ in reference, so `reference_equal` alone separates them — permutation importance shows a 0.285 drop for that one feature and roughly zero for everything else. Removing explicit reference features barely helps, CV F1 0.991, because the titles leak the reference. The TF-IDF cosine baseline — 0.69 on the early intake, 0.936 on full-sign — is the more meaningful signal."

**Transition:** "So we tested the hard cases the shortcut can't see."

---

## Slide 8 — Evaluation (matching): unseen listings and same-reference conflicts (6:35–7:35) · CRISP-DM 5b

**On slide:**
- Fresh unseen-endpoint test (`fresh_test_eval2_20261212.json`, v82 model, threshold 0.5): **494 pairs, 492 correct** (FP 2, FN 0)
- Set A — same exact key, ≥1 unseen listing: 200/200 correct
- Set B — near-ref different (Levenshtein ≤2): 200/200 correct
- Set C — *same* ref but spec conflict (capacity/finish/edition…): **92/94 correct** (2 FP at ~0.99)
- Earlier hard-case probe: hard negatives 168/170 caught; edition conflicts 1/3; missing-ref recall ≈ 0

**Speaker notes (~60 s):** "On listings never used as endpoints in training, the v82 model gets 492 of 494 right: perfect on same-key positives and near-reference negatives, and 92 of 94 on the genuinely hard set — same reference, conflicting specifications. But the earlier probe shows the limits: edition conflicts only 1 of 3 caught, and pairs with missing references are essentially never predicted same. So: strong on clean references, weak exactly where references are messy or variants conflict. That is the honest matching claim."

**Transition:** "Second task: predicting a ≥10% price drop."

---

## Slide 9 — Price task: the 15-day target, and why we deviated (7:35–8:35) · CRISP-DM 1/4c

**On slide:**
- Brief target: P(price falls ≥10% within `(t, t+15 days]`) — labels need all 15 valid future daily minima for a negative
- Reality: **0 supported 15-day outcomes** — observations Dec 1–4 and Dec 10–12, gap Dec 5–9; deadline Dec 18 makes a full fixed window still impossible
- Deviation (documented everywhere): exploratory **next-check** (≤3 days, same listing) — *not* the brief target, never relabelled as such
- `labels.py` / `price_features.py` are correct; history simply does not exist yet

**Speaker notes (~60 s):** "The brief's price target needs a verified 15-day future window per listing. Our history starts 1 December, has a gap on 5–9 December, and resumes 10–12 December — so zero listings have a supported 15-day outcome, and with submission on 18 December that cannot change retroactively. We therefore modelled a clearly-labelled exploratory substitute: will *this listing* drop at its next check, within about three days? The labelling code is correct; the history is what is missing. We never present the ≤3-day model as the 15-day target."

**Transition:** "And then we discovered most of those 'drops' never happened."

---

## Slide 10 — Evaluation (price): 33 of 34 apparent drops were parser artefacts (8:35–9:40) · CRISP-DM 5c

**On slide:**
- Original labels: 34 positives. Verified fakes: **16 electrokoban_v1** (Dec 2–3, −96%…−99%; raw JSON price identical Dec 3 vs 4) + **11 electromall_v1** (JSON-LD identical both days)
- After v2 backfill (Slide 5): **453 labeled pairs, exactly 1 verified positive** (switch_electro, −16.5%, JSON-LD confirmed) → 33/34 apparent positives did not survive verification
- Consequence: earlier price metrics (run11 test AUC 0.954 etc.) are **invalid** — trained partly on artefacts; artifacts renamed `.POLLUTED_*.bak`, app prediction disabled

**Speaker notes (~65 s):** "This is the most important slide in the talk. Of 34 apparent price-drop positives, 16 came from the electrokoban parser bug and 11 from the identical electromall bug — in both cases the raw HTML price never changed; only our parsed value did. After fixing the parsers and backfilling from raw HTML, 453 labeled pairs contain exactly one verified positive, a real −16.5% at Switch Electro. So 33 of the 34 apparent drops were artefacts, every earlier price metric is invalid, and we quarantined those artifacts and disabled prediction in the app rather than ship a model trained on fake drops."

**Transition:** "So what is the plan instead of a fake model?"

---

## Slide 11 — Price plan: daily panel now, prediction only when clean positives exist (9:40–10:40) · CRISP-DM 4d/6a

**On slide:**
- Daily cron panel targets run13 clean (`*_v2` / `primary_offer`) observations; host-stop on 403/429 already proven locally (7/8 hosts parsed; switch_electro 429 → host stopped, as designed)
- Gate before any retrain: both classes in every grouped fold, listing-grouped CV, one grouped holdout, chronological/purged windows for the 15-day label
- Until then the app shows **Unknown / Insufficient History** — no probability, no buy/wait advice
- Pre-quarantine numbers kept only as a cautionary record (e.g. run11 grouped test: precision 1.000, **recall 0.167 = 1/6**, F1 0.286) — explicitly invalid as evidence

**Speaker notes (~60 s):** "The fix is boring and correct: a daily collection panel on the cleaned parsers, accumulating *real* pairs from now on, and a hard gate — grouped folds must contain both classes before we train anything. Even the polluted run11 model, for the record, had recall 1 of 6 drops, so its threshold was already useless; and those metrics are invalid anyway. Until clean positives accumulate, the app says 'Unknown'. A disabled prediction is better than a confident fabrication."

**Transition:** "Let me show you the app itself."

---

## Slide 12 — Demo: search → comparison → prediction block → map (10:40–12:40) · CRISP-DM 6b

**On slide — live path (local app, `streamlit run app.py`):**
1. **Search:** type a full reference (e.g. a Samsung/Bosch model) → offers table with retailer link, price (MAD), source timestamp
2. **Comparison:** open a group → cross-retailer offers side by side; banner states *provisional vs confirmed* status; variant conflicts excluded, unavailable/quarantined offers never shown as usable
3. **Prediction block:** shows **Unknown / Insufficient History** (Slide 11) — point at this deliberately
4. **Store map tab:** verified locations only (currently **1 verified marker**: Electro Bousfiha, Al Oulfa); online offers uncoloured — no invented stock

**Speaker notes (~120 s incl. clicking):** "Live demo, local app — deployment is still pending, which I'll flag on the next slide. Step 1: search a full reference; offers arrive with retailer links and source timestamps. Step 2: open the group — note the banner distinguishing provisional exact-key matches from confirmed ones, and that conflicting variants are excluded rather than silently merged. Step 3: the prediction block says Unknown — that is the correct behaviour today, not a bug. Step 4: the map plots only verified store locations — currently one — because we have no verified physical stock data, and we won't colour pins with invented prices. If the demo fails, fall back to the pre-recorded screenshots."

**Transition:** "What remains unfinished, stated plainly."

---

## Slide 13 — Limitations & deployment status (12:40–13:40) · CRISP-DM 5d/6c

**On slide:**
- **Price target unmet:** 0 supported 15-day outcomes; clean trainable positives = **1** (Slide 10) — deviation + panel plan, not a claim
- **Matching claim bounded:** F1 1.000 = shortcut (Slide 7); edition conflicts 1/3, missing-ref recall ≈ 0 (Slide 8)
- **Labels:** 440-group intake mixes Maryam gold with Mohammed-signed assistant review (Slide 6) — wording separated in report
- **Deployment:** app runs **locally only**; no public Streamlit URL yet; raw HTML evidence (3.3 GB) is local-only/gitignored
- **Coverage:** Electroplanet/Marjane absent (403/CGU); Amazon: no legitimate live route (Slide 14/Q8)

**Speaker notes (~60 s):** "Four limitations, no varnish. The 15-day price target is unmet and currently untrainable on clean data. The perfect matching score is a shortcut, bounded by the hard-case results. Label provenance is mixed and we say so. And deployment: the app is local-only today — putting it on Streamlit Community Cloud from the GitHub repo is the remaining step, along with backing up the raw evidence that isn't in git."

**Transition:** "So what do we actually claim?"

---

## Slide 14 — Conclusions (13:40–14:40) · CRISP-DM recap

**On slide:**
- **Matching:** 3,165 listings / 12 retailers → 529 provisional groups, **440 confirmed groups**; v82 model strong on clean refs (492/494 unseen), weak on edition conflicts & missing refs
- **Price:** parsers fixed + backfilled; **1 verified positive in 453 pairs**; daily panel running; prediction honestly disabled
- **Method lesson:** retain raw evidence, verify labels against source HTML, and let the app say "Unknown"
- Next: accumulate panel to Dec 18+, independent re-review of signed negatives, deploy app, request Marjane authorisation

**Speaker notes (~60 s):** "To conclude: we collected 3,165 listings from 12 retailers, confirmed 440 product groups with disclosed label provenance, and shipped a matcher whose perfect headline score we openly attribute to a reference shortcut — its real strength is on clean references, its weakness on conflicting variants. On prices, our own parsers fabricated 33 apparent drops; after fixing and backfilling, one real drop remains, so the prediction is disabled while a daily panel accumulates clean history. The methodological lesson generalises: keep the raw evidence, check labels against it, and build systems that can say 'unknown'. Thank you — questions welcome."

---

# Q&A — 8 Hard Questions (honest answers, ≤5 lines each)

### Q1. "Your matching F1 is 1.000 — isn't that just a shortcut? Did you overfit / trivialise the task?"
Yes — disclosed on Slide 7: positives share the full reference and negatives differ in reference *by construction*, so `reference_equal` separates the classes (permutation drop 0.285; all else ≈0).
Removing ref features still gives CV F1 0.991 because titles leak the reference; TF-IDF cosine (0.69 v1 / 0.936 full-sign) is the honest baseline.
Hard cases bound the claim: edition conflicts 1/3 caught, missing-ref recall ≈0, unseen-endpoint test 492/494 (set C 92/94).

### Q2. "Why didn't you do the 15-day prediction the brief asks for?"
Zero supported 15-day outcomes exist: observations run Dec 1–4 and Dec 10–12 with a Dec 5–9 gap, and submission is Dec 18 — a full `(t, t+15d]` window never closes cleanly.
`labels.py` correctly requires all 15 valid future minima for a negative; the history simply isn't there.
We used a labelled exploratory ≤3-day next-check deviation instead, never presenting it as the 15-day target; the daily panel now accumulates toward real windows.

### Q3. "Parser artefacts — you claim 33 fake drops. Walk me through the evidence."
16 positives came from `electrokoban_v1` (Dec 2–3, −96%…−99%; raw JSON price identical Dec 3 vs 4 — one listing: DB 3,000,000¢ vs true 21,500¢).
11 more came from the identical `electromall_v1` bug (JSON-LD price identical both days, mechanism replicated 11/11).
After `*_v2` backfill of 235 observations (212 prices changed): 453 pairs, **1** verified positive (switch_electro −16.5%) — so 33/34 apparent positives didn't survive.

### Q4. "Electroplanet and Marjane are in the brief's examples — why are they missing? Did you just fail to scrape them?"
Both were probed with an identified bot and stopped by design: Cloudflare **HTTP 403** at homepage + robots for Electroplanet (re-probed 2026-12-11).
Marjane/Marjanemall CGU requires prior written authorisation and forbids systematic automated collection; no public API route was found.
We did not bypass either block (no fake UA, no proxy rotation); Jumia covers the marketplace slot, and authorisation requests are the documented fix path.

### Q5. "Overfitting? Data leakage? Your ablations…"
Yes, structurally: `reference_equal` alone carries the task (permutation drop 0.285, others ≈0), and no-ref ablation still hits CV F1 0.991 via title leakage — the 1.000 is a construction artefact, not generalisation.
Mitigations reported, not hidden: TF-IDF baselines (0.69 / 0.936), hard-negative probe (168/170 caught), and a fresh unseen-endpoint test (492/494; same-ref spec-conflict set 92/94, 2 FP).
Remaining weakness is exactly the leakage-free zone: edition conflicts 1/3, missing references ≈0 recall — stated as a limitation, not patched over.

### Q6. "Isn't your price model useless anyway — recall was terrible?"
On polluted data, yes: run11 grouped test caught **1/6** drops (precision 1.000, recall 0.167, F1 0.286, AP 0.648, AUC 0.954) — ranking signal, unusable threshold.
Worse, those metrics are **invalid**: training positives included the fabricated parser drops (Slides 9–10).
On clean data there is exactly 1 verified positive in 453 pairs, so no honest classifier exists yet — hence the app shows Unknown and the daily panel accumulates real pairs first.

### Q7. "Who labelled your 'human gold'? Mohammed signed assistant labels — is that gold?"
Split provenance, stated in-row and in the report: Maryam EL HAJJY's positives are independent human review (154 pairs kept, 4 conflict groups excluded).
The 207 hard negatives were assistant-generated and signed by Mohammed Bouloud at his instruction after spot-check, with assistant semantic review disclosed per row — not independent manual review of all 207.
Full-sign v82 (440 groups) mixes both; CSV declarations are coherence-checked, not authenticated. A row-by-row independent re-review is required before any 'human-validated' claim.

### Q8. "Did you test on Amazon as an unseen retailer?"
Live Amazon: no legitimate route — amazon.ma is NXDOMAIN, .eg/.fr/.es/.de returned HTTP 503 to our identified bot, and Amazon's Conditions of Use forbid collection without express written consent (PA-API deprecated, Creators API credential-gated).
Offline test instead: Amazon Reviews 2023 Appliances sample (47 products, licence unspecified, US ≤2023) — **0 exact-ref overlap** with the Moroccan catalog (109 pairs tested, all scored ≈0, correctly rejected as different products).
So: a valid negative control, not a same-product Amazon test; that would need credentials or an authorised European dataset (e.g. Bosch EU SKUs).
