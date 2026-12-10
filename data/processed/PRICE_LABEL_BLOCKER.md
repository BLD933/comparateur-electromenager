# Price-label blocker: insufficient 15-day history

## Status
Blocked — training/reporting must use `insufficient_data`; no price-drop model, probability, threshold, or buy/wait recommendation exists.

## Implemented and correct
- `appliance_compare/labels.py` (`build_daily_minimum`, `build_price_labels`): leakage-safe fixed selected-retailer daily market minima and 15-day price-drop labels (rule `market_minimum_10pct_15d_v1`, at least a 10% drop within (t, t+15 days]). A positive needs a valid baseline plus one qualifying future minimum (may complete early); a negative requires all 15 future daily minima valid with none qualifying; otherwise the label is unknown. No outcomes are imputed.
- `appliance_compare/price_features.py` (`build_price_features`): point-in-time features built from the daily minimum; no future observation enters a row; missing prices stay missing, never zero-filled.

Both modules are correctly implemented and verified against their contracts. They cannot produce real labels because there is no 15-day history to label.

## Why no real labels can be produced
`data/processed/history_audit.json` (audit version `history_feasibility_v1`, decision `insufficient_history`) records **0 supported 15-day outcomes**:

- `known_15_day_eligible_products: 0`
- `known_positive_outcomes: 0`
- `known_negative_outcomes: 0`
- `conditional_full_15_future_daily_minimum_windows: 0`
- `conditional_qualifying_positive_outcomes: 0`
- `conditional_complete_negative_outcomes: 0`
- `stored_price_label_rows: 0`
- `usable_retained_historical_exports: 0`

All four audited canonical products have baseline outcomes of `unknown` on every audited baseline date. The retained observation span covers four distinct dates only, which cannot establish a complete validated baseline + 15-day future window; no substitute outcomes were created (`no_substitute_outcomes_created: true`).

Derived exports confirm the same state: `data/processed/price_labels.csv` and `data/processed/model_predictions.csv` contain header rows only, zero data rows.

## Consequence per the plan
- Price model training must report `insufficient_data` and must not train, evaluate, or ship a price-drop model, probability, threshold, or recommendation.
- The comparison app shows `Unknown / Insufficient History` for the 15-day price-drop state and infers no positive, negative, or probability outcome.

## What is needed to unblock
- Dated merchant-level price history: per-observation seller/listing identity, original product URL, timezone-aware timestamp, current price in verified comparable MAD units/tax basis, explicit availability versus collection-failure distinction, and stock availability.
- Daily coverage for the fixed selected listings across a full baseline plus 15-day future window per product.
- Verified reuse permissions covering local retention, academic analysis, and redistribution/application use of the merchant data.
- Independent human-reviewed canonical product assignments (existing assignments are rule-based, not ground truth).
