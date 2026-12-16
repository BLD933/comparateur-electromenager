# Price-drop forecast: 15-day experiment plan

**Status: proposal, not a trained model.** Build a historical replay on external retail data first. Treat any transfer to Moroccan appliances as a separate experiment, not validation of the local forecast.

## Why use external history?

`data/processed/catalog_expanded_run14.sqlite` contains 3,165 listings and 5,486 observations. After excluding quarantined parsers, valid available prices cover eight dates. Only one of 742 consecutive checks spaced 1–3 days apart showed any decrease. Lowering the threshold would not add a positive example. `data/processed/training_run14_v2_14/report.json` reports zero supported 15-day outcomes.

## Candidate datasets

[Happy Endpoint](https://happyendpoint.com/free-datasets) reports the following coverage. These are provider counts, not audited training examples.

| Dataset | Products | Daily prices |
|---|---:|---:|
| [Europe, five countries](https://huggingface.co/datasets/happyendpoint/europe-retail-price-history-5-countries) | 50 | 39,124 |
| [United States](https://huggingface.co/datasets/happyendpoint/us-retail-price-history-8-categories) | 10 | 5,930 |

The 45,054 advertised observations span mixed retail categories. The European dataset card specifies CC BY 4.0. Verify both licenses, attribution, access and retention requirements before acquisition. Keep external data separate from Moroccan observations and preserve source, version, retrieval date and checksums.

## Implementation sequence

1. **Audit the CSVs.** Check product identities, appliance coverage, currencies, duplicate dates, gaps, implausible changes and seller switches. Record what the provider reports about availability, shipping, taxes and coupons. Daily advertised minima are not necessarily in-stock prices over a fixed retailer set.
2. **Build labels.** Within each country and product, let P(t) be the lowest advertised price on day t. Require a valid baseline and all 15 following calendar days. Label positive if any price on days 1–15 is at most 90% of P(t), otherwise negative. Leave incomplete windows unknown. Never fill missing dates. Count distinct drops and affected products, not just overlapping positive windows.
3. **Build features as of t.** Use price relative to trailing seven-day mean, minimum and maximum; volatility, momentum, time since last change, previous drop depth, change frequency, weekday, month and category. Exclude full-history product statistics. Relative prices reduce currency dependence but do not remove market differences.
4. **Compare classifiers.** Evaluate a prior-only dummy baseline, logistic regression, random forest and histogram gradient boosting. Use chronological cross-validation with a 15-day gap before evaluation and a separate unseen-product assessment. Require both classes in each evaluation split. Fit preprocessing, tune hyperparameters, handle imbalance, calibrate probabilities and select thresholds using training data only.
5. **Evaluate once on held-out dates.** Report class counts, average precision versus prevalence, precision, recall, F1, ROC-AUC, Brier score and confusion matrix. Interpret drivers with permutation importance or SHAP. Report poor performance or insufficient coverage rather than claiming success.
6. **Demonstrate in Streamlit.** Replay a held-out historical forecast, then reveal the actual subsequent minimum and outcome. Identify the market, baseline, target price, horizon and source. Use a model trained strictly before the replay date.

## Moroccan transfer and alternatives

Test transfer only where equivalent historical features can be computed. Label any experimental output as internationally trained and unvalidated in Morocco. Keep the local forecast **Unknown / Insufficient History** when coverage is inadequate. Do not issue buy/wait recommendations based on external scores.

Continue daily collection and pursue an authorized Moroccan historical export. The retained ChofPrix sample has 38 points across six products but no complete 15-day windows. Synthetic histories are for pipeline tests only. Current promotion depth and future above-market position remain separate tasks, not substitutes for a price drop.

## Suggested report wording

> Face à l’insuffisance des historiques marocains, nous proposons d’évaluer sur des données internationales un modèle de classification binaire prédisant une baisse d’au moins 10 % du prix minimal annoncé dans les quinze jours. Les variables explicatives reposent principalement sur des ratios de prix. Le transfert au marché marocain reste expérimental : sa validation nécessite des observations locales couvrant l’horizon complet et un périmètre d’enseignes comparable.
