# Maryam Hajjy — Project Tasks

**Project:** Comparateur intelligent des prix d’électroménager

**Lead areas:** product normalization/matching, application interface and map, and report/presentation assembly.

Task IDs follow the order of the 41 checkboxes in `TASKS.md`. Each task has one primary owner across this file and `Mohammed_Bouloud.md`; ownership means coordinating completion, not doing all shared work alone. The master checklist remains the scope reference.

## 1. Framing and Data Understanding

- [ ] **T01:** Assemble the note de cadrage: problem, users, objectives, scope, and success criteria; incorporate Mohammed's data-access findings.
- [ ] **T03:** Define both targets with Mohammed: same-product matching and a price decrease of at least 10% within 15 days.
- [ ] **T10:** Obtain store locations for the map, with provenance and stable store identifiers.
- [ ] **T11:** Explore missing values, duplicates, category balance, source coverage, and historical depth; share findings that affect collection with Mohammed.

**Early work:** start with Mohammed's representative sample rather than waiting for full collection. Agree categories, price rules, and the schema together.

## 2. Product Preparation and Matching

- [ ] **T12:** Normalize names, references, brands, units, currencies, and dates. Provide reusable rules/code to Mohammed for shared preparation.
- [ ] **T15:** Annotate same-product / different-product pairs; distinguish capacities, variants, and bundles. Have Mohammed independently review ambiguous pairs.
- [ ] **T18:** Coordinate leakage-resistant training/evaluation partitions: group matching data by canonical product and integrate Mohammed's temporal split and label-window safeguards for price prediction.
- [ ] **T19:** Implement the cross-retailer product matcher and produce canonical-product assignments without erasing retailer-specific listing histories.

**Handoff:** give Mohammed the normalization rules, annotated pairs, canonical assignments, and matching input/output format. Preserve source identifiers so he can join historical observations correctly.

## 3. Model Comparison and Evaluation

- [ ] **T21:** Assemble the comparison of at least three models required by the brief. Run matching experiments and incorporate Mohammed's price-model results; report the two tasks separately.
- [ ] **T23:** Clarify with the instructor whether three models means per task or overall. The brief does not explicitly resolve this; do not treat either interpretation as settled.
- [ ] **T25:** Justify metrics for matching and integrate Mohammed's justification for price prediction.
- [ ] **T26:** Compare matching against simple baselines and include Mohammed's price-prediction baselines.
- [ ] **T27:** Analyze incorrect matches and combine Mohammed's price-prediction error analysis into the evaluation outputs.

**Support Mohammed:** tune and save the matching model with preprocessing for T22; implement matching cross-validation for T24; supply matching interpretation for T28 and limitations for T29. Both teammates own their modeling results even where one person assembles the comparison.

## 4. Application Interface and Map

- [ ] **T30:** Enable appliance search/selection and comparison of correctly matched retailer offers.
- [ ] **T31:** Display Mohammed's price-drop predictions separately from observed prices, with timestamps and explicit unknown states when a prediction cannot be produced.
- [ ] **T32:** Include at least one geospatial map in the deployed application.
- [ ] **T33:** For the suggested store map, show nearby stores and selected-product prices/availability only where supported by verified data. Do not imply online prices establish physical-store inventory.

**Handoff:** integrate against the agreed schema/model contract; give Mohammed setup requirements and UI usage instructions for deployment. Verify real comparison and map behavior on the deployed application together.

## 5. Report and Presentation

- [ ] **T35:** Assemble the report, including the note de cadrage and all six CRISP-DM phases. Write matching, exploration, interface/map sections; integrate Mohammed's collection, price-model, evaluation, and deployment sections.
- [ ] **T39:** Assemble the 15-minute presentation, combining both teammates' contributions; rehearse a single end-to-end demonstration together.

**Shared completion:** help Mohammed verify the structured dataset, deployed application, and repository. Both teammates prepare for the presentation and course assessment on **December 14, 2026**. Deliver your report and slide contributions in time for submission **before December 12, 2026**; Mohammed coordinates submission by the actual team leader.

## Integration Agreement

Agree the schema before full implementation: stable product/listing/store IDs, timestamps/timezone, currency, missing-value semantics, label definition, and model input/output formats. Keep matching logic and model training outside UI rendering. No historical dataset or retailer integration has been verified yet; report missing data honestly rather than inventing outcomes or availability.
