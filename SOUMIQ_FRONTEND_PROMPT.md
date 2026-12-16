# SoumIQ — Complete frontend redesign

You are a senior frontend engineer, product designer, UX researcher, and
creative director with experience building exceptional consumer-facing
web applications, e-commerce platforms, interactive data visualizations,
and geographic information systems.

I want you to completely redesign and implement the frontend of my
existing application, SoumIQ.

This is not a request for minor CSS improvements, a color change, or a
collection of suggestions. I want a substantial, professional redesign
of the entire user experience.

You have access to the existing repository. Explore it, understand its
architecture, inspect the actual running application, and implement the
redesign directly.

Do not stop at a design proposal, mockup, implementation plan, or static
prototype. Deliver a fully functional application connected to the
existing data and business logic.

## 1. PROJECT CONTEXT

Project name: SoumIQ

Full academic project title:
Comparateur intelligent des prix d’électroménager

SoumIQ is an intelligent appliance price comparison platform for the
Moroccan market.

It helps users:

- Search for household appliances.
- Find products across multiple Moroccan retailers.
- Compare offers for equivalent products.
- Explore historical price observations.
- Understand whether a price reduction is possible through the
  available analytical features.
- Compare technical specifications.
- Save favorite products.
- Locate nearby physical stores on an interactive map.
- Explore an interactive machine learning demonstration.
- Understand how the underlying data science methodology works.

The application is also a Data Science and GIS capstone project.

Therefore, it must satisfy two audiences:

1. Everyday consumers who simply want to find and compare appliances.
2. Academic evaluators who want to understand the machine learning,
   data collection, product matching, evaluation methodology, and GIS
   components.

The consumer experience should come first.

The technical and academic features should be accessible, beautifully
presented, and impressive without overwhelming ordinary users.

The application is primarily in French and targets Morocco.

Currency: Moroccan dirhams (DH / MAD).
Language: French.
Search: Preserve existing French and Arabic search capabilities.
Geographic context: Morocco.

Do not translate the entire application into English.

## 2. YOUR PRIMARY OBJECTIVE

Transform SoumIQ into a polished, trustworthy, memorable, modern price
comparison product that feels like a real startup application.

The result should be:

- Immediately understandable.
- Visually distinctive.
- Professional and credible.
- Modern without being overly trendy.
- Extremely easy to navigate.
- Responsive on desktop, tablet, and mobile.
- Comfortable to use for extended browsing.
- Beautiful enough to demonstrate during a university presentation.
- Functional enough that someone would genuinely want to use it.
- Consistent across every page, chart, form, and interaction.

I want a significant improvement in:

- Visual hierarchy.
- Information architecture.
- Typography.
- Spacing and alignment.
- Product presentation.
- Search usability.
- Filtering.
- Navigation.
- Product comparison.
- Data visualization.
- Map integration.
- Interaction design.
- Responsiveness.
- Accessibility.
- Overall brand identity.

Do not simply decorate the existing interface.

Rethink how the application should communicate information and guide
the user from discovery to comparison to a purchasing decision.

## 3. INSPECT THE EXISTING PROJECT FIRST

Before making changes, inspect the repository thoroughly.

Read the repository instructions and relevant documentation, including:

- AGENTS.md
- README.md
- requirements.txt
- app.py
- app.css
- appliance_compare/app_data.py
- appliance_compare/presentation.py
- appliance_compare/storefront.py
- appliance_compare/shopping_search.py
- appliance_compare/shortlist.py
- appliance_compare/branches.py
- appliance_compare/laboratory.py
- appliance_compare/review_audit.py
- appliance_compare/thresholds.py
- tests/test_app.py

Inspect other relevant modules as necessary.

Understand:

- How the catalog is loaded.
- How product matching works.
- How offers are grouped.
- How confirmed and provisional matches differ.
- How prices are formatted.
- How search queries are parsed.
- How filters and sorting operate.
- How session state works.
- How favorites and comparisons are stored.
- How product detail navigation works.
- How the interactive store map works.
- How the prediction demonstration works.
- How historical observations are displayed.
- How the methodology section is constructed.
- How application packaging works.

Run the existing application locally using the documented command:

```bash
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8511 --server.headless true --browser.gatherUsageStats false
```

Open the application in a real browser if your environment supports it.

Inspect every important screen and interaction, not just the source
code.

Take screenshots of the current interface for comparison.

Identify the biggest usability and visual design problems before
implementing the redesign.

Then create a concise design direction and proceed directly with
implementation. Do not wait for my approval unless a genuinely
destructive architectural change is necessary.

## 4. DESIGN INSPIRATION

Take inspiration from the strongest qualities of these products:

- Google Shopping:
  Search simplicity, product discovery, offer comparison.

- Idealo and PriceRunner:
  Price comparison, retailer information, price history, product
  specifications, and useful shopping information.

- Back Market:
  Strong consumer brand identity and approachable shopping experience.

- Airbnb:
  Clean browsing, excellent spacing, filtering, product imagery, and
  integrated map/list exploration.

- Apple:
  Typography, visual hierarchy, product presentation, and restraint.

- Stripe:
  Professional polish, consistent components, and elegant data
  presentation.

- Linear:
  Precision, interaction quality, and visual consistency.

Do not copy any of these websites directly.

Combine their strongest design principles into an original visual
identity appropriate for SoumIQ and the Moroccan appliance market.

This is a shopping and decision-support platform, not an enterprise
administration dashboard.

The application should communicate:

- Trust.
- Financial intelligence.
- Simplicity.
- Transparency.
- Reliability.
- Accessibility.

## 5. VISUAL IDENTITY AND DESIGN SYSTEM

Develop a cohesive, reusable design system before redesigning
individual pages.

Suggested creative direction:
A bright, sophisticated digital appliance showroom combined with a
precise price comparison tool.

The interface should feel light, confident, spacious, useful, and
carefully designed.

### 5.1 COLOR PALETTE

Use a predominantly light interface.

Suggested starting palette:

- Primary blue:        #2457E6
- Deep navy:           #102348
- Primary text:        #17243B
- Secondary text:      #58677E
- Background:          #F7F9FC
- Surface:             #FFFFFF
- Subtle border:       #E2E8F0
- Positive green:      #087A55
- Caution amber:       #A95C08
- Error red:           #C73535

These are starting suggestions, not mandatory exact values.

You have creative freedom to refine the palette if you can deliver
a more distinctive and cohesive identity.

Use semantic colors consistently:

- Blue for primary actions and navigation.
- Green for genuinely supported positive pricing information.
- Amber for uncertain or provisional information.
- Red for errors or genuinely negative states.
- Neutral colors for unavailable and unknown information.

Do not use green to imply that a provisional price is the best price.

Do not overwhelm the interface with blue.

### 5.2 TYPOGRAPHY

Choose a high-quality, modern typeface or complementary font pairing.

Consider:

- Manrope.
- Plus Jakarta Sans.
- DM Sans.
- A similarly distinctive and highly readable typeface.

Ensure appropriate Arabic glyph support and fallback fonts for
Arabic search queries.

Use strong typography to establish hierarchy rather than relying on
large colored containers.

Create consistent typography tokens for:

- Hero headings.
- Page titles.
- Section titles.
- Product names.
- Prices.
- Body text.
- Supporting text.
- Form labels.
- Data visualization annotations.

Prices should be especially readable and visually prominent.
Use tabular numerals where appropriate for comparisons.

Avoid tiny gray text and excessive uppercase labels.

Prefer locally available or properly licensed self-hosted fonts where
practical. The interface must remain usable if a remote font fails.

### 5.3 SPACING AND LAYOUT

Use a consistent spacing system based on 4px or 8px increments.

Maintain:

- Generous but purposeful whitespace.
- A consistent maximum content width.
- Balanced horizontal margins.
- Clear section separation.
- Consistent internal component padding.
- Precise alignment between text, buttons, icons, and prices.

Use rounded corners selectively, generally in the 10–18px range.

Use subtle borders and restrained shadows.

Avoid placing every individual piece of information inside its own
floating card.

Use layout, alignment, and typography to group information naturally.

### 5.4 ICONOGRAPHY

Use one consistent icon family throughout the application.

Prefer clean modern SVG icons inspired by Lucide, Phosphor, or similar
high-quality icon systems.

Use appropriate icons for:

- Search.
- Filters.
- Favorites.
- Comparison.
- Location.
- Price history.
- Retailers.
- Navigation.
- Availability.
- Information.
- Warnings.
- Appliance categories.

Avoid using emojis as interface icons.

### 5.5 BRANDING

Refine the existing SoumIQ wordmark and price-tag/checkmark identity.

Create a memorable, professional logo treatment that works in:

- Desktop navigation.
- Mobile navigation.
- Small icon sizes.
- Browser favicon, where supported.
- Application presentation.

The brand should feel relevant to price comparison, intelligent
shopping, and trust.

Develop one distinctive visual motif that belongs specifically to
SoumIQ.

For example, an original set of carefully crafted appliance
illustrations combined with a subtle price-tag visual language.

Do not add decorative elements merely to fill empty space.

## 6. AVOID GENERIC AI-GENERATED DESIGN

I specifically do not want a generic AI-generated SaaS template.

Avoid:

- Excessive purple and blue gradients.
- Neon effects.
- Glassmorphism everywhere.
- Glowing borders.
- Random floating geometric shapes.
- Excessive decorative blobs.
- Giant marketing headlines with no functional purpose.
- Unnecessary statistics displayed on the homepage.
- Dashboard-style KPI cards everywhere.
- Excessive pills and badges.
- Excessive shadows.
- A different color for every section.
- A grid of identical cards for every type of content.
- Random emojis.
- Generic stock photography.
- Huge empty spaces.
- Overly animated page entrances.
- Fake testimonials.
- Fake ratings.
- Fake discounts.
- Fake retailer logos.
- Fake AI insights.
- Fake real-time indicators.
- Unnecessary English marketing slogans.
- Unnecessary technical jargon.

Every visual element should serve a clear purpose.

The result should look designed by a talented human product designer,
not generated from a generic frontend template.

## 7. GLOBAL NAVIGATION AND APPLICATION SHELL

Replace the default-looking Streamlit navigation with a polished,
consumer-facing application header.

The existing primary sections are:

- Accueil
- Comparer les prix
- Magasins
- Démo 15 jours
- Méthodologie

Preserve access to all of them.

Design a clean header with:

- SoumIQ logo on the left.
- Clear primary navigation.
- An obvious active-page state.
- Easy access to favorites and product comparison.
- A compact search experience on relevant internal pages.
- A responsive mobile navigation treatment.

Prioritize shopping-related navigation.

The machine learning demonstration and methodology should remain
discoverable but should not distract from the main shopping experience.

Use sticky navigation where it meaningfully improves usability and
does not introduce layout problems.

Remove unnecessary framework chrome and default spacing where
supported, without breaking application functionality or accessibility.

The application should not look like a default Streamlit notebook or
data dashboard.

Add a restrained footer with useful navigation and truthful
information about the project, data observations, and limitations.

Do not invent legal pages, contact details, or company information.

## 8. HOMEPAGE — ACCUEIL

The homepage should make an excellent first impression.

Within three seconds, a new visitor should understand:

- What SoumIQ does.
- What they can search for.
- How to begin comparing prices.

### 8.1 HERO SECTION

Create a memorable but functional hero section.

Suggested French headline:

"Comparez les prix de votre électroménager au Maroc."

Alternative:

"Trouvez le bon appareil au bon prix."

Supporting text could be:

"Recherchez un modèle, comparez les offres et consultez
l’évolution des prix."

You may improve this wording.

The main focus should be the actual search experience.

Consider an asymmetric hero layout with:

- A concise headline.
- Short supporting text.
- A large, beautifully designed search field.
- A strong primary search button.
- Useful example searches.
- An original, visually polished composition of household appliances.

The hero should feel specific to appliance shopping, not like a
generic technology landing page.

Do not make the hero so large that users must scroll extensively
before seeing useful content.

### 8.2 SEARCH EXPERIENCE

Make search the most important interactive component.

The search field should support existing behavior for:

- Product titles.
- Brands.
- Model references.
- Natural-language queries.
- Recognized French and Arabic terms.
- Capacity and price constraints.

Example searches:

- SMS46NI20V
- Machine à laver 9 kg moins de 4000 DH
- Réfrigérateur Samsung
- تلاجة سامسونج

Consider useful search suggestions based on existing catalog data.

Make suggested searches actionable where possible.

Include:

- Search icon.
- Clear input affordance.
- Keyboard submission.
- Accessible focus states.
- Helpful placeholder text.
- Graceful no-result handling.

Do not imply that the search uses a generative AI assistant unless
that capability actually exists.

### 8.3 CATEGORY DISCOVERY

Create a polished category browsing section.

Use the actual categories available in the catalog.

Examples may include:

- Réfrigérateurs.
- Lave-linge.
- Lave-vaisselle.
- Fours.

Use attractive, consistent appliance illustrations or verified
product imagery.

Each category should feel immediately recognizable and clickable.

Improve the existing SVG illustrations substantially if appropriate.

Do not represent generic category illustrations as photographs or
accurate depictions of a specific model.

### 8.4 PRODUCT DISCOVERY

Create useful discovery sections based on real available data.

Possible sections:

- Modèles à comparer.
- Plusieurs offres disponibles.
- Explorer par budget.
- Consultés récemment.
- Ma sélection.

Only display sections when relevant data exists.

Do not invent popularity, trending products, discounts, or sales
rankings.

Use the homepage to help users start shopping rather than explaining
the entire academic project.

## 9. PRODUCT SEARCH AND CATALOG PAGE

This should be one of the strongest pages in the application.

Design it like a professional shopping comparison platform.

### 9.1 RESULTS HEADER

Include:

- A compact search field.
- Clear search context.
- Accurate result count.
- Sorting controls.
- Active filters.
- A reset-filters action.
- Access to the user's selection.

Keep the header organized and avoid unnecessary vertical height.

### 9.2 FILTERS

Create a structured filter experience.

On desktop, consider a left-side filter panel.

On mobile, use an appropriate collapsible filter panel, drawer, or
other accessible mobile treatment supported by the framework.

Preserve all existing filters:

- Category.
- Brand.
- Minimum price.
- Maximum price.
- Capacity.
- Energy class.
- Availability.
- Minimum number of retailers.
- Other existing supported filters.

Make filters visually easy to understand.

Display applied filters as removable controls where appropriate.

Retain recognized natural-language search filters.

Provide clear feedback when a filter changes results.

Avoid unnecessarily resetting user selections during navigation.

### 9.3 SORTING

Preserve existing sorting options, including:

- Plusieurs prix d’abord.
- Prix croissant.
- Prix décroissant.
- Plus d’enseignes.

Use a compact and attractive sorting control.

### 9.4 PRODUCT RESULTS

Redesign product results from the ground up.

Each result should communicate, in order of importance:

1. What the product is.
2. Its brand and exact model reference.
3. Its observed price information.
4. How many relevant retailers or offers are available.
5. Which important specifications are known.
6. Whether the comparison is confirmed or provisional.
7. What the user can do next.

Consider a polished product grid, an information-rich horizontal list,
or a thoughtful combination of both.

Choose the layout that best fits the actual catalog data, especially
when multiple retailer prices must be understood quickly.

Each product presentation should support:

- Product illustration or verified image.
- Brand.
- Readable product title.
- Exact model/reference.
- Relevant specifications.
- Observed price information.
- Retailer information.
- Favorite action.
- Compare action.
- Primary "Voir les offres" action.
- Appropriate matching status.

Use clear, consistent price typography.

Preserve complete model references and important variant
distinctions.

Avoid stretching unavailable data into empty component placeholders.

Do not show a misleading "À partir de" price based on uncertain
matches.

Do not promote provisional matches as confirmed equivalent products.

### 9.5 EMPTY AND ERROR STATES

Design useful states for:

- No search results.
- Filters that exclude all products.
- Unrecognized search queries.
- Missing product information.
- Unavailable catalog data.
- Missing price observations.

Give users an obvious next action, such as clearing filters,
correcting a query, or browsing categories.

Do not leave empty white screens.

## 10. PRODUCT DETAILS AND RETAILER COMPARISON

This is the core decision-making experience.

It must be exceptionally clear, organized, and trustworthy.

### 10.1 PRODUCT OVERVIEW

Create a polished product detail header with:

- Back navigation.
- Product illustration or verified image.
- Brand.
- Product name.
- Exact model reference.
- Important specifications.
- Price context.
- Favorite and compare actions.
- Share functionality where already supported.

Do not imply that generic illustrations accurately represent a
particular product's color or physical appearance.

### 10.2 RETAILER OFFERS

Create an elegant comparison table or structured offer list.

Include relevant information such as:

- Retailer name.
- Observed price.
- Availability at the time of observation.
- Observation date.
- Product matching status.
- Retailer-specific historical information.
- External retailer link.
- Access to nearby stores when supported.

Align prices so that users can compare them instantly.

Clearly distinguish between:

- Confirmed compatible offers.
- Provisional matches marked "À confirmer".
- Conflicting product variants.
- Unavailable offers.
- Missing prices.

When the underlying business rules allow it, highlight:

- Meilleur prix observé.
- Écart entre les offres.

Only display these claims when the existing application logic
supports them using compatible, reviewer-declared offers from at
least two available retailers.

Never calculate your own misleading savings or best-price claims
from provisional matches.

Preserve existing controls for:

- Showing or hiding provisional offers.
- Viewing offers outside active filters.
- Switching retailer-specific price history.
- Returning to the original search context.
- Opening the store map.

Use concise French explanations or expandable disclosures to explain
uncertainty without overwhelming the user.

### 10.3 PRICE HISTORY — QUAND ACHETER ?

Transform the existing price history section into a beautiful,
easy-to-understand analytical experience.

Use polished Plotly visualizations consistent with the design system.

Include when supported:

- Historical price observations.
- Selected retailer.
- Relevant observation dates.
- Current observed price.
- Historical variation.
- The hypothetical price corresponding to a 10% reduction.
- Historical coverage information.

Make charts readable and sophisticated:

- Clear line weights.
- Subtle gridlines.
- Well-formatted DH values.
- French date formatting.
- Useful hover information.
- Restrained colors.
- Responsive chart sizing.
- Clear axis labels.
- Accessible contrast.

Do not interpolate missing price observations or fabricate history.

Handle single-observation and constant-price histories gracefully.

When history is insufficient, provide a useful explanation instead
of an empty chart.

The hypothetical 10% reduction amount must be explicitly described
as a reference threshold, not a prediction.

### 10.4 PRICE PREDICTION INFORMATION

The project's intended prediction task is:

Will the price decrease by at least 10% within the next 15 days?

The interface must preserve the current evidence-based behavior.

For the Moroccan catalog, when the necessary historical data is
insufficient, display:

"Historique insuffisant"

Use a well-designed informational state explaining why a prediction
cannot currently be established.

Do not display fake probabilities, unsupported purchase
recommendations, or fabricated AI predictions.

Never replace the lack of a valid prediction with invented values
for aesthetic purposes.

## 11. FAVORITES AND PRODUCT COMPARISON

Improve the existing favorites and shortlist experience.

The application currently supports session-based favorites and
comparison of up to three listings.

Keep this behavior.

Create a polished interaction for:

- Adding a favorite.
- Removing a favorite.
- Selecting a product for comparison.
- Removing a selected product.
- Opening the product comparison.
- Clearing the selection.

Consider a compact comparison tray that appears when products are
selected.

It could show:

- Small product illustrations.
- Selected product names.
- Number selected, for example "2 sur 3".
- Remove controls.
- A clear "Comparer les modèles" action.

The comparison view should present products side by side on desktop.

Allow users to compare available information such as:

- Brand.
- Model.
- Category.
- Price.
- Capacity.
- Energy class.
- Retailer information.
- Other supported specifications.

Make important differences easy to identify.

Handle missing specifications honestly.

On mobile, create a usable comparison layout without making every
column unreadably narrow.

Do not introduce an account system, database writes, or persistent
user tracking just to support favorites.

Preserve the existing session-based behavior.

## 12. INTERACTIVE MAP — MAGASINS

The GIS component is an important part of the university project.

Make it feel like a fully integrated shopping feature rather than a
map embedded into a technical dashboard.

Take inspiration from the usability of Airbnb's map/list experience.

Consider a desktop layout with:

- A scrollable store list or information panel on the left.
- A large interactive map on the right.
- Clearly organized filters above or alongside the content.

On mobile, provide a usable map/list transition or stacked layout.

Preserve existing functionality, including:

- Store locations.
- City filters.
- Retailer filters.
- Product-related map context.
- Distance calculations.
- User-supplied position where supported.
- Radius filtering.
- Return to product offers.
- Viewing all stores.

Improve:

- Map markers.
- Marker legends.
- Store information cards.
- Popups.
- Filter organization.
- Map spacing and sizing.
- Location information.
- Store list readability.

Use meaningful visual differentiation for:

- Lowest confirmed online price, when eligible.
- Other observed online prices.
- Provisional matches.
- Unavailable prices.
- Published store locations.
- Approximate address geocodes.

Important:

An observed online price is not proof of an in-store price.

An online availability observation is not proof of physical store
stock.

Approximate coordinates are not verified exact store locations.

Preserve these distinctions through concise, readable interface
labels and explanations.

Do not fabricate store locations or retailer availability.

Preserve required map attribution and existing data provenance.

## 13. MACHINE LEARNING EXPERIENCE — DÉMO 15 JOURS

This section should be one of the most memorable parts of the
application, especially during an academic presentation.

Transform the existing machine learning replay into a polished,
engaging, interactive experience.

Suggested French headline:

"Le prix va-t-il baisser ?"

Explain the challenge simply:

"Observez l’évolution du prix et essayez de prévoir une baisse
d’au moins 10 % dans les 15 prochains jours."

Preserve the existing international historical replay and game logic.

Improve the presentation of:

- Historical price chart.
- Observation cutoff.
- Reference price.
- Target reduction threshold.
- User prediction.
- Model prediction.
- Locked choices.
- Next-day reveal.
- Full 15-day reveal.
- Actual outcome.
- User-versus-model comparison.
- Five-round challenge.
- Explorer mode.
- Progress and scoring.

Create a clean visual progression:

1. Observe historical prices.
2. Make a prediction.
3. Lock the prediction where required.
4. Reveal subsequent observations.
5. Compare the actual outcome with the model and user choices.
6. Continue to another example.

Make the chart the centerpiece of the experience.

Use meaningful chart annotations and restrained transitions to
distinguish historical observations from subsequently revealed
observations.

Do not reveal future prices, minima, outcomes, or prediction
information before the existing rules permit it.

Preserve separate user and model scores.

Maintain existing sharing behavior for supported Explorer cases.

Clearly label this experience as a retrospective demonstration
using international historical data.

Do not imply that its model performance has been validated on
Moroccan products.

Make this distinction visually clear without turning the experience
into a page dominated by warnings.

The result should be educational, interactive, and impressive without
misrepresenting the underlying science.

## 14. METHODOLOGY AND DATA SCIENCE PAGE

Redesign the methodology page as a well-structured, visually
compelling explanation of the intelligence behind SoumIQ.

This page is particularly important for academic evaluators.

It should feel like a professionally designed interactive research
report, not a raw notebook or a collection of dataframe outputs.

Organize the available content into logical sections such as:

- Vue d’ensemble.
- Collecte des données.
- Nettoyage et normalisation.
- Rapprochement des produits.
- Analyse des prix.
- Construction des variables.
- Modèles de machine learning.
- Évaluation des performances.
- Analyse géographique.
- Limites et perspectives.

Only include sections supported by the actual project.

Consider:

- A clear visual explanation of the data pipeline.
- A section navigation system.
- Expandable technical details.
- Consistent charts.
- Well-formatted comparison tables.
- Carefully selected summary metrics.
- Clean confusion matrix visualization.
- Model comparison charts.
- Feature importance visualizations.
- Accessible explanatory text.

Preserve the existing technical features, including available
evaluation reports, review audits, study results, threshold
exploration, and downloadable review materials.

Clearly distinguish:

- Moroccan catalog results.
- International experimental results.
- Confirmed human annotations.
- Provisional automatic proposals.
- Training results.
- Held-out evaluation results.
- Unsupported or unavailable metrics.
- Research objectives that have not yet been achieved.

Never invent missing model metrics.

Do not present experimental results as production validation.

Use plain French explanations for technical concepts while retaining
the underlying technical details for evaluators.

Avoid presenting large amounts of raw JSON by default. Keep raw
evidence available through secondary expandable controls when
appropriate.

## 15. CHARTS AND DATA VISUALIZATION

Create a consistent visualization theme throughout the application.

All charts should feel native to SoumIQ rather than using default
Plotly appearance.

Use:

- Consistent font families.
- Consistent chart margins.
- Clear legends.
- Meaningful color encoding.
- French number formatting.
- French date formatting.
- Correct currency formatting.
- Useful hover states.
- Appropriate axis ranges.
- Subtle gridlines.
- Responsive dimensions.
- Accessible color contrast.

Choose the visualization type that best communicates the data.

Avoid unnecessary 3D charts, decorative gauges, meaningless donut
charts, or oversized metric cards.

Use horizontal bar charts for model comparisons when appropriate.

Use line charts for actual historical price observations.

Use well-labeled heatmaps or tables for confusion matrices.

Show missing data honestly.

Do not smooth or manipulate historical data in a way that changes
its apparent meaning.

## 16. INTERACTIONS AND MICRO-ANIMATIONS

Add subtle, purposeful interaction feedback where supported.

Examples:

- Button hover and pressed states.
- Accessible focus rings.
- Favorite selection feedback.
- Filter selection and removal.
- Comparison tray appearance.
- Expandable information transitions.
- Selected navigation state.
- Clear loading feedback during actual processing.
- Chart reveal transitions where supported.

Prefer short transitions around 150–250ms.

Avoid unnecessary animations that slow down browsing.

Respect reduced-motion preferences.

Do not simulate loading or introduce artificial delays to make the
application appear sophisticated.

Ensure interactions remain functional after Streamlit reruns.

## 17. RESPONSIVE DESIGN

The application must be intentionally designed for:

- Large desktop: 1440px and above.
- Standard laptop: 1280px.
- Smaller laptop: 1024px.
- Tablet: 768px.
- Mobile: 390px.
- Small mobile: 360px.

On mobile:

- Navigation must remain usable.
- Search must remain prominent.
- Filters must not consume the entire initial viewport.
- Product information must remain readable.
- Prices must remain easy to identify.
- Buttons must have comfortable touch targets.
- Product comparison must remain understandable.
- Charts must resize correctly.
- Maps must remain usable.
- Long model references must not break layouts.
- French text must wrap naturally.
- Arabic search queries must display correctly.

Avoid accidental horizontal page scrolling.

Avoid overflowing cards, overlapping buttons, clipped charts,
unreadable tables, and inconsistent margins.

Do not consider the mobile version finished merely because elements
stack vertically.

Design the mobile experience deliberately.

## 18. ACCESSIBILITY AND USABILITY

Aim for WCAG 2.2 AA accessibility where practical.

Include:

- Sufficient color contrast.
- Keyboard-accessible interactions.
- Visible focus indicators.
- Meaningful labels.
- Text alternatives for meaningful imagery.
- Accessible icon buttons.
- Clear validation messages.
- Appropriate heading hierarchy.
- Comfortable font sizes.
- Touch-friendly controls.
- Reduced-motion support.

Do not rely solely on color to communicate product matching,
availability, or prediction status.

Use concise status text alongside visual indicators.

Write clear, natural French interface copy.

Prioritize understandable consumer language over technical
implementation terminology.

## 19. TECHNICAL ARCHITECTURE

The existing project uses:

- Python 3.12.
- Streamlit.
- SQLite.
- pandas.
- Plotly.
- Folium or the existing map integration.
- scikit-learn and existing machine learning modules.
- Existing Python data and business logic.

The current application entry point is app.py.

The current stylesheet is app.css.

Preferred approach:

Perform a substantial redesign within the existing architecture using
clean Python presentation components, maintainable CSS, Streamlit's
supported customization capabilities, custom SVG assets, and
appropriate interactive components where necessary.

You may restructure UI-related code into reusable modules.

You may create new frontend-specific files and assets when justified.

For example:

- A centralized theme and design token system.
- Reusable navigation components.
- Product presentation components.
- Search and filter components.
- Offer comparison components.
- Reusable status indicators.
- Consistent chart configuration.
- Original SVG illustrations.
- Shared responsive layout utilities.

Avoid creating an unnecessarily complex abstraction layer.

Avoid relying extensively on fragile CSS selectors targeting generated
Streamlit class names.

Prefer stable keys, scoped containers, supported component APIs,
semantic HTML, and maintainable styling.

Do not use arbitrary JavaScript DOM manipulation as a substitute for
proper application architecture.

Avoid introducing a separate frontend framework merely because it is
fashionable.

If you conclude that Streamlit genuinely prevents the required level
of design quality, explain the concrete limitations and propose an
alternative architecture before replacing the application stack.

Do not perform a destructive framework migration without approval.

The existing Python business logic and data modules must remain the
source of truth.

The application must still be runnable locally using the project's
documented environment.

## 20. STRICT DATA AND FUNCTIONALITY REQUIREMENTS

This is a real data science project containing collected observations,
research artifacts, and important scientific constraints.

Do not compromise data correctness for visual appeal.

Do not:

- Modify raw data.
- Modify existing SQLite snapshots.
- Change manual annotations.
- Modify trained model artifacts.
- Retrain models as part of frontend rendering.
- Trigger new data collection.
- Scrape external retailers.
- Change matching thresholds.
- Change prediction definitions.
- Change historical label construction.
- Invent products.
- Invent retailer offers.
- Invent historical prices.
- Invent model predictions.
- Invent evaluation metrics.
- Invent product images or ratings.
- Invent physical store locations.
- Introduce unsupported data claims.
- Present provisional matches as confirmed.
- Present missing information as zero.
- Present online observations as in-store stock.
- Present international evaluation as Moroccan validation.
- Remove meaningful limitations or disclosures.
- Replace real data with mock data.
- Break existing functionality to simplify the design.

The application's intended prediction target remains:

A price decrease of at least 10% within the following 15 days.

Preserve the existing definition and evidence requirements.

Maintain the current read-only behavior.

Preserve existing application functionality, including:

- Navigation.
- Search.
- French and Arabic query handling.
- Filters.
- Sorting.
- Pagination.
- Catalog browsing.
- Offer grouping.
- Product details.
- Retailer links.
- Retailer-specific historical information.
- Provisional offer controls.
- Product comparison.
- Favorites.
- Recently viewed products.
- Shareable product URLs.
- Store map context.
- Distance filtering.
- Machine learning replay.
- Challenge progression.
- Explorer sharing.
- Technical methodology and evaluation features.

If your design changes how a feature is accessed, ensure the feature
remains clearly discoverable and fully functional.

## 21. PERFORMANCE AND ENGINEERING QUALITY

Maintain or improve application responsiveness.

Avoid:

- Repeated expensive catalog computations.
- Loading unnecessary assets.
- Excessively large images.
- Unnecessary network requests.
- Repeated model loading.
- Unnecessary Streamlit reruns.
- Duplicated CSS.
- Duplicated rendering logic.
- Hardcoded catalog statistics.
- Hardcoded retailer prices.
- Unnecessary dependencies.

Preserve existing caching behavior where correct.

Keep presentation separate from:

- Data collection.
- Data normalization.
- Product matching.
- Machine learning.
- Data validation.
- Price calculation.

Ensure any new required assets are included in the existing
application packaging process.

Keep code readable, modular, and maintainable.

Remove obsolete UI styles and redundant presentation code introduced
by the redesign.

Do not leave unfinished features, decorative nonfunctional buttons,
placeholder content, or dead interactions.

## 22. MANDATORY IMPLEMENTATION PROCESS

Work through the following phases.

### PHASE 1 — AUDIT

- Inspect the repository.
- Understand existing functionality.
- Inspect the running application.
- Identify visual and usability weaknesses.
- Establish the main shopping journey.

### PHASE 2 — CREATIVE DIRECTION

- Define a distinctive identity for SoumIQ.
- Establish colors, typography, spacing, and component styles.
- Plan the main page layouts.
- Review the direction critically.
- Remove anything that looks unnecessarily generic.

### PHASE 3 — IMPLEMENTATION

Implement the complete redesign of:

- Global application shell.
- Navigation.
- Homepage.
- Search experience.
- Product catalog.
- Filters and sorting.
- Product results.
- Product details.
- Retailer comparison.
- Price history.
- Favorites.
- Product comparison.
- Interactive map.
- Machine learning demonstration.
- Methodology.
- Empty states.
- Error states.
- Responsive layouts.

### PHASE 4 — VISUAL REVIEW

Inspect the redesigned application in a real browser.

Capture screenshots at desktop and mobile sizes.

Critically evaluate:

- Is the first impression strong?
- Does the application feel like a real consumer product?
- Is the purpose immediately understandable?
- Is the search experience obvious?
- Are prices easy to compare?
- Is the layout visually balanced?
- Are the fonts consistent?
- Are the controls aligned?
- Are there awkward empty spaces?
- Are there confusing labels?
- Are charts readable?
- Are provisional prices clearly distinguished?
- Is the map integrated naturally?
- Does the design still resemble default Streamlit?
- Does any section look like a generic AI-generated template?

Correct any identified problems.

Do not consider the first implementation to be the final design.

### PHASE 5 — FUNCTIONAL VALIDATION

Run the relevant existing tests, including:

```bash
.venv/bin/python -m unittest tests.test_app -v
```

Run other focused tests covering directly affected functionality.

Verify important user journeys manually in the browser.

Use real catalog examples.

Required scenarios include:

1. Open the homepage.
2. Search for SMS46NI20V.
3. Open the matching product.
4. Verify the retailer offers.
5. Verify provisional matches are correctly labeled.
6. Hide provisional offers.
7. Switch retailer-specific price history.
8. Open the associated store map.
9. Return to the product without losing context.
10. Return to search results.
11. Search using "machine à laver 9kg moins de 4000 dh".
12. Search using "تلاجة سامسونج".
13. Apply and remove filters.
14. Perform a search with no results.
15. Reset search filters.
16. Add and remove favorites.
17. Compare two or three products.
18. Explore the interactive map and available filters.
19. Complete a prediction demonstration round.
20. Verify that future information remains hidden until allowed.
21. Open the methodology page.
22. Test important mobile layouts.

Verify that the redesign has not weakened existing scientific or
business-logic constraints.

Do not claim that tests or browser checks passed unless you actually
performed them.

## 23. DEFINITION OF DONE

The redesign is complete only when:

- The application looks like a professionally designed product.
- The homepage has a distinctive identity.
- The primary shopping journey is intuitive.
- The visual system is consistent across the entire application.
- Product browsing is enjoyable.
- Prices and retailer information are easy to compare.
- The application is responsive.
- The map feels like an integrated product feature.
- The machine learning demonstration is engaging and understandable.
- The methodology is academically credible and visually polished.
- Existing functional capabilities are preserved.
- The actual backend data is used.
- The project remains runnable.
- Relevant existing tests pass, or unrelated existing failures are
  clearly documented.
- No misleading data claims have been introduced.
- No important controls are nonfunctional.
- No unfinished placeholder interfaces remain.
- No unnecessary technical debt has been introduced.

## 24. FINAL DELIVERABLE

When you finish, provide:

1. A concise explanation of the creative direction.
2. A summary of the major UX improvements.
3. A list of files created or modified.
4. Any new dependencies and their justification.
5. Instructions for running the redesigned application.
6. The exact tests and verification steps performed.
7. Desktop and mobile screenshots where supported.
8. Any remaining genuine technical limitations.

Implement the actual changes directly in the repository.

Do not merely provide example code snippets.

Do not give me a plan and stop.

Do not ask me to manually assemble components.

Do not settle for the easiest design that technically works.

You have creative freedom over the visual identity, composition,
typography, illustrations, and interaction design, provided you
respect the existing functionality and data correctness.

Treat this as a flagship portfolio project.

I want the interface to be impressive enough for a live academic
defense, but practical enough that a Moroccan consumer could
genuinely use it to make a better purchasing decision.

The final result should feel like SoumIQ was designed intentionally
from the beginning as a professional price comparison platform,
rather than a Python data science application that received a layer
of styling afterward.

Start by inspecting the project, then design, implement, review,
refine, and verify the complete experience.

---

## Optional follow-up prompt — second design pass

I want you to perform a second, much more critical design pass.

The functionality is not the only success criterion. I want you to
evaluate this application as a demanding senior product designer and
creative director reviewing a frontend before a major product launch.

Open the actual application in a browser and inspect every screen.

Do not assume that because the code is correct, the design is good.

Identify the 10 most noticeable visual and usability weaknesses in
the current implementation.

Pay special attention to:

- Whether the application still looks like Streamlit.
- Whether it looks like a generic AI-generated website.
- Whether the homepage has a memorable visual identity.
- Whether the product illustrations are genuinely attractive.
- Whether typography feels professionally art-directed.
- Whether product results are easy to scan.
- Whether the most important action is visually obvious.
- Whether spacing is intentional rather than merely consistent.
- Whether the price comparison is immediately understandable.
- Whether charts feel integrated into the application.
- Whether the map is beautiful and useful.
- Whether the mobile layout feels deliberately designed.
- Whether any component feels unfinished or visually cheap.

Compare the design quality against excellent consumer applications
such as Airbnb, Apple, Idealo, Back Market, and Google Shopping.

Do not copy them. Use them as a quality benchmark.

Be ruthless with unnecessary visual elements.

Remove anything that contributes noise rather than clarity.

Improve the weakest parts directly in the code.

Preserve all existing data integrity constraints and functionality.

Take fresh screenshots after the improvements and evaluate the
result again.

I am looking for the difference between a competent implementation
and exceptional product design.

Do not stop at criticism. Implement the improvements.
