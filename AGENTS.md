# Repository Guidelines

## Project Overview

Build **Comparateur intelligent des prix d’électroménager**, a Data Science/GIS capstone by Mohammed Bouloud and Maryam EL HAJJY. Match equivalent appliances across retailers and predict price drops of **at least 10% within 15 days**. The brief expects 500–1,000 products with cross-retailer prices, not merely that many observations.

**Current state:** assignment documents only; no application, datasets, source modules, tests, scripts, or dependency manifests exist. Do not describe proposed components as implemented.

Follow all six CRISP-DM phases. Required outputs include a report, structured dataset, documented deployed web application with a geospatial map, and a 15-minute presentation. Compare at least three models with cross-validation, justified metrics, and interpretation. The brief does not clarify whether three models are required per task or overall; do not silently claim either interpretation is settled.

## Architecture & Data Flow

**Recommended boundaries, not existing modules:** automated collection → raw timestamped observations → normalization/validation → cross-retailer matching → canonical products and retailer-specific histories → historical features/15-day labels → training/evaluation → comparison application and store map.

- Keep canonical products, retailer listings, price observations, and physical stores separate. Price changes must not change product identity.
- Preserve source URLs, original references, retailer, observation timestamps, currency, and raw values for traceability.
- Historical prices are the team's intended solution for retrospective labels; no historical source or coverage is verified yet. A crossed-out price alone is not a dated price history.
- Define the target's reference price, retailer scope, shipping/coupon treatment, availability rules, and horizon boundaries before generating labels. Do not silently mix same-retailer drops with changes in the cheapest cross-retailer offer.
- Build features using only information available at prediction time. Separate training and evaluation chronologically and prevent overlapping label windows from leaking outcomes across the boundary.
- Do not present online offers as confirmed physical-store prices or stock without supporting data.

## Key Directories

The root is currently the only project directory; there are no established source/data/test directories. Inspect the actual tree before adding modules. Introduce directories only with their implementation, and update this guide when architecture is established.

## Development Commands

No install, build, run, test, lint, or deployment commands are defined. Do not invent commands such as `npm test` or `pytest` or report them as runnable. Once tooling is selected, document exact commands from its manifests and verify them.

## Code Conventions & Common Patterns

No language-specific formatting, naming, async, dependency-injection, or state-management conventions exist yet. For new implementation:

- Keep collection, normalization, matching, label construction, model evaluation, and presentation separate; avoid embedding training or scraping in UI rendering.
- Make normalization and labeling deterministic and independently testable. Pass storage/network dependencies explicitly where needed rather than hiding them in mutable global state.
- Treat missing values as unknown, not zero, non-match, or no-drop. Surface collection/parsing failures with source context; never convert failed collection into successful empty data.
- Preserve raw observations separately from derived datasets. Record preprocessing, split dates, model configuration, and data provenance for reproducibility.
- Keep credentials out of committed files. Establish one formatting/naming convention with the chosen stack, then reuse it rather than introducing competing patterns.

## Important Files

- `instructions.md`: submission **before December 12, 2026**; presentations and course assessment **December 14, 2026**.
- `Capstone Project Data-Science GIS-v2026.pdf`: authoritative assignment; general requirements on PDF page 1 and selected topic 5 on PDF page 2. Preserve the original.
- `AGENTS.md`: assistant-facing repository guidance; update when real entry points and configurations are introduced.

Electroplanet, Jumia, Marjane, and Biougnach are example retailers in the brief, not verified integrations. Deliverables belong on GitHub with the deployed application URL; the team leader submits the repository link through Teams as instructed in the PDF.

## Runtime/Tooling Preferences

No runtime, language, package manager, framework, database, map provider, or hosting platform is prescribed or configured. Do not infer Bun, Node, Python, or deployment requirements from the assistant's environment. When choosing tooling, record versions, dependencies, environment variables, and reproducible setup instructions in project configuration/documentation.

## Testing & QA

No test framework, CI, coverage target, or test command exists. Do not claim tests pass when none can run. Recommended checks once implementation exists:

- **Matching:** labeled positive/negative pairs, ambiguous references, capacity/variant differences, unit normalization, duplicates, and pair-order consistency. Group evaluation by canonical product to avoid duplicate leakage.
- **Price labels:** below/exactly/above 10% drops, the exact 15-day boundary, missing future observations, invalid prices, and unavailable products. Incomplete outcome windows are unknown, not negative labels; define adequate observation coverage explicitly.
- **Evaluation:** fit preprocessing on training folds only; justify metrics for each task and report both matching and price-drop results. Do not fabricate historical observations or outcomes.
- **Application:** verify comparison results and map behavior on the deployed interface; distinguish observed prices/availability from predictions.

Run the narrowest relevant checks after changes and report the exact commands and results. Add verified build/test/lint/run commands here when they become available.
