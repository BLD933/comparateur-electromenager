"""Local, read-only appliance comparison app. Run: streamlit run app.py."""

from html import escape
import json
import os
from pathlib import Path

import folium
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from appliance_compare.app_data import (
    UNKNOWN_PREDICTION,
    comparable_offers,
    filter_offers,
    load_catalog,
    load_verified_stores,
    FUTURE_ABOVE_MARKET_FENCE_TEXT,
    FUTURE_ABOVE_MARKET_NOT_CALCULABLE,
    future_above_market_display,
    future_above_market_prediction,
    promotion_depth_display,
    offer_table,
)

ROOT = Path(__file__).resolve().parent
CATEGORY_NAMES = {"refrigerator": "Refrigerators", "washing_machine": "Washing machines",
                  "dishwasher": "Dishwashers", "oven": "Ovens", "cooker": "Cookers"}


def show_offers(rows: list[dict]) -> None:
    st.dataframe(pd.DataFrame(offer_table(rows)), hide_index=True, use_container_width=True,
                 column_config={
                     "Retailer": st.column_config.TextColumn("Retailer", width=110),
                     "Title": st.column_config.TextColumn("Title", width=240),
                     "Reference": st.column_config.TextColumn("Reference", width=110),
                     "Price (MAD)": st.column_config.NumberColumn("Price (MAD)", format="%.2f MAD", width=105),
                     "Promotion vs prix barré": st.column_config.TextColumn("Promotion vs prix barré", width=130),
                     "Availability": st.column_config.TextColumn("Availability", width=95),
                     "Observed (UTC)": st.column_config.TextColumn("Observed (UTC)", width=150),
                     "Match status": st.column_config.TextColumn("Match status", width=190),
                     "Evidence flags": st.column_config.TextColumn("Evidence flags", width=120),
                     "Source": st.column_config.LinkColumn("Retailer page", display_text="Open", width=110)})


def show_future_above_market(listing_id: str) -> None:
    with st.container(border=True, key="future_above_market"):
        st.subheader("Position marché à venir (exploratoire)")
        try:
            prediction = future_above_market_prediction(ROOT, listing_id)
        except Exception:
            prediction = None
        display = future_above_market_display(prediction)
        if display["available"]:
            st.caption(display["text"])
            st.caption(f"Baseline {prediction['baseline_date']} · rule {prediction['rule_version']}")
        else:
            st.caption(display["text"])
            st.caption(FUTURE_ABOVE_MARKET_FENCE_TEXT)

def main() -> None:
    st.set_page_config(page_title="Appliance comparison", layout="wide")
    st.title("Appliance comparison — Morocco")
    st.caption("Research preview · snapshot run13 (December 2026) · observed online offers, not live stock or verified in-store prices.")
    st.warning("Research preview: unconfirmed matches are explicitly provisional. Dataset publication rights are not established.")
    st.divider()
    try:
        annotation_env = os.environ.get("APPLIANCE_CONFIRMED_ANNOTATIONS")
        catalog = load_catalog(ROOT, Path(annotation_env) if annotation_env else None)
    except (ValueError, KeyError, OSError) as error:
        st.error(f"Input validation failed; comparison is disabled: {error}")
        st.stop()
    try:
        stores = load_verified_stores(ROOT)
    except (ValueError, KeyError, OSError) as error:
        stores = []
        st.caption(f"Store map unavailable in this deployment (raw evidence not bundled): {error}")
    counts = catalog["counts"]
    funnel = (("In-scope listings", "in_scope_listings", "Stage 1 of 4: every listing in scope"),
              ("Available priced offers", "available_priced_offers", "Stage 2 of 4: available with a positive price"),
              ("Provisional exact-key groups", "provisional_exact_groups",
               "Stage 3 of 4: automatic match, not human-confirmed"),
              ("Human-confirmed products", "confirmed_products",
               "Stage 4 of 4: human-confirmed identities"))
    columns = st.columns(4, gap="medium")
    for column, (label, key, helper) in zip(columns, funnel):
        with column:
            with st.container(border=True):
                st.metric(label, counts[key])
                st.caption("No confirmed-annotations file is bundled in this deployment, so this stays 0."
                           if key == "confirmed_products" and counts[key] == 0 else helper)
    st.caption("How to read these numbers: they are nested, not additive — listings → available priced offers → "
               "provisional exact-key groups → human-confirmed products, each a smaller subset of the previous. "
               "Provisional groups are automatic matches (same brand, category and full reference) that no human "
               "has confirmed — they are not confirmed identical products. Human-confirmed products shows 0 in "
               "this deployment because no confirmed-annotations file is bundled here; confirmed-product counts "
               "from the training work are reported in the report, not in this app. "
               "CSV reviewer declarations are not identity authentication.")
    comparison_tab, map_tab, evidence_tab = st.tabs(["Search & comparison", "Store map", "Evidence & evaluation"])
    with comparison_tab:
        with st.container(border=True):
            st.subheader("Search observed offers")
            query = st.text_input("Title, brand or full model reference", key="search_query",
                                  placeholder="e.g. SMS46NI20V")
            st.caption("Try a full model reference such as SMS46NI20V, a brand, or words from a title. "
                       "Leave the search empty to browse every listing that passes the filters below.")
            filters = st.columns(3, gap="medium")
            category = filters[0].selectbox("Category", [""] + sorted(CATEGORY_NAMES),
                                            format_func=lambda value: CATEGORY_NAMES.get(value, "All categories"))
            brands = sorted({row["normalized_brand"] for row in catalog["offers"] if row["normalized_brand"]})
            brand = filters[1].selectbox("Brand", [""] + brands, format_func=lambda value: value or "All brands")
            filters[2].write("")
            available_only = filters[2].checkbox("Available and positively priced only", value=True)
            results = filter_offers(catalog["offers"], query, category, brand, available_only)
            st.markdown(f"**{len(results)} matching retailer listings** · {counts['in_scope_listings']} listings in scope")
            if not results:
                active = []
                if query.strip():
                    active.append(f'search "{query.strip()}"')
                if category:
                    active.append(f"category {CATEGORY_NAMES.get(category, category)}")
                if brand:
                    active.append(f"brand {brand}")
                if available_only:
                    active.append("available and positively priced only")
                st.info("No listings match these filters. Missing prices and unavailable offers are never treated as zero. "
                        f"Active filters: {'; '.join(active) if active else 'none'}. "
                        "Try removing the brand or category filter, or unticking 'Available and positively priced only'.")
            else:
                by_id = {row["listing_id"]: row for row in results}

                def picker_label(value: str) -> str:
                    label = f"{by_id[value]['raw_title']} — {by_id[value]['retailer_id']}"
                    return label[:89] + "…" if len(label) > 90 else label

                selected_id = st.selectbox("Choose a retailer listing", list(by_id), format_func=picker_label)
                selected = by_id[selected_id]
        if results:
            compatible, conflicts = comparable_offers(selected, catalog)
            with st.container(border=True):
                st.subheader("Offer comparison")
                st.info("Exact-key groups shown here are provisional automatic matches (same brand, category and full reference), "
                        "not human-confirmed products. Candidates are not confirmed equivalent products. Unknown capacities, "
                        "finishes or other variant specifications remain unknown. No automatic best-buy recommendation is made.")
                show_candidates = st.checkbox("Show unconfirmed exact-key candidates", value=True)
                visible = compatible if show_candidates else [row for row in compatible if row["match_status"] != "Provisional — not confirmed"]
                show_offers(visible)
                st.caption("Prices in MAD. Shipping and coupons are not normalized; tax treatment is not independently established for silent sources. Source timestamps are retained. Primary-parser acceptance is not independent price validation.")
                depth = promotion_depth_display(selected)
                if depth["present"]:
                    st.info(depth["text"])
                    if depth["badge"]:
                        st.markdown("**Badge : promotion ≥ 10 % sous le prix barré affichée**")
                else:
                    st.caption(depth["text"])
                if conflicts:
                    with st.expander(f"{len(conflicts)} conflicting variant candidates — excluded from comparison"):
                        show_offers(conflicts)
                if len(compatible) == 1:
                    st.caption("No conflict-free cross-retailer candidate is established for this full identity.")
            st.divider()
            with st.container(border=True):
                st.subheader("Exploratory price-drop predictor — next recorded check")
                try:
                    prediction = next_check_prediction(ROOT, selected["listing_id"])
                except Exception as error:
                    prediction = None
                    st.caption(f"Next-check model unavailable: {error}")
                if prediction is None:
                    st.warning(UNKNOWN_PREDICTION)
                    st.caption("The model is intentionally disabled pending clean verified positives: after the parser "
                               "audit, only 1 verified price drop remains — far too few to train a model (at least 20 "
                               "verified drops would be needed). Unknown is not a prediction and not a buy/wait "
                               "recommendation; no probability is shown. (The exploratory task would only predict a drop "
                               "of at least 10% by the next recorded check, within 3 days — not the brief's original "
                               "15-day target.)")
                else:
                    st.metric("P(drop ≥10% by next check within 3 days) — exploratory, not validated",
                              f"{prediction['probability']:.1%}")
                    st.caption(f"Baseline {prediction['baseline_date']} · rule {prediction['rule_version']} · full grouped-CV protocol (clean labeled pairs after parser quarantine; see report). Exploratory only: no buy/wait recommendation. Not the original 15-day cross-retailer target.")
            show_future_above_market(selected["listing_id"])
    with map_tab:
        st.subheader("Verified store locations")
        st.warning("Verified locations do not guarantee in-store price or stock availability. All comparison offers are online observations.")
        st.caption("Verification means the named branch's official locator publishes this exact place-marker coordinate. It is not an on-site survey, a city-centre estimate or a map viewport centre.")
        if not stores:
            with st.container(border=True):
                st.markdown("**No verified markers are plotted in this deployment.**")
                st.info("In this cloud deployment the raw evidence is not bundled, so the coordinate-evidence gate fails "
                        "closed and no marker is plotted. Locally, 1 branch passes the gate (Electro Bousfiha, Al Oulfa — "
                        "see report §7). Unverified candidate addresses are never plotted, here or locally.")
        else:
            cities = sorted({row["city"] for row in stores})
            city = st.selectbox("Store city", [""] + cities, format_func=lambda value: value or "All verified cities")
            visible_stores = [row for row in stores if not city or row["city"] == city]
            location_map = folium.Map(location=[31.8, -7.1], zoom_start=5, tiles="OpenStreetMap")
            for store in visible_stores:
                popup = (f"<b>{escape(store['store_name'])}</b><br>{escape(store['address'])}<br>"
                         f"Official branch marker · checked {escape(store['checked_at_utc'])}<br>"
                         f"<a href='{escape(store['source_url'], quote=True)}' target='_blank' rel='noopener'>Official evidence</a><br>"
                         "Online prices and stock are not guaranteed in this store.")
                folium.CircleMarker([store["latitude"], store["longitude"]], radius=8, weight=2,
                                    fill=True, fill_opacity=0.9, tooltip=store["store_name"],
                                    popup=folium.Popup(popup, max_width=360)).add_to(location_map)
            if len(visible_stores) == 1:
                location_map.location = [visible_stores[0]["latitude"], visible_stores[0]["longitude"]]
                location_map.options["zoom"] = 13
            elif len(visible_stores) > 1:
                location_map.fit_bounds([[row["latitude"], row["longitude"]] for row in visible_stores])
            st_folium(location_map, height=500, use_container_width=True, returned_objects=[])
            st.write(f"{len(visible_stores)} verified branch marker(s); other candidate locations remain excluded.")
            st.dataframe(pd.DataFrame([{key: row[key] for key in
                         ("store_name", "city", "address", "latitude", "longitude", "checked_at_utc", "source_url")}
                         for row in visible_stores]), hide_index=True, use_container_width=True,
                         column_config={"source_url": st.column_config.LinkColumn("Official locator")})
    with evidence_tab:
        st.subheader("Data quality and provenance")
        st.write(f"{counts['primary_parser_accepted']} primary-parser-accepted listings; quarantined tax-exclusive or ambiguous legacy offers are not exposed as comparable clean offers.")
        st.write("500–1,000 independently validated multi-retailer products: target not achieved. Known 15-day outcomes: 0. No assistant-generated annotation is human gold.")
        st.caption("Catalogs, source observations, review annotations and canonical assignments are read-only in this app.")
        st.divider()
        st.subheader("Matching evaluation")
        report_path = ROOT / "data/processed/matching_evaluation_overlap/report.json"
        if report_path.exists():
            with report_path.open(encoding="utf-8") as stream:
                report = json.load(stream)
            st.json(report, expanded=False)
        else:
            st.info("Evaluation is blocked until independent human labels and endpoint-disjoint product groups are available; no measured scores are claimed.")
        review_template = ROOT / "data/processed/exact_key_audit_overlap/priced_evidence_review/human_review.csv"
        if review_template.exists():
            st.download_button("Download blank human review sheet", data=review_template.read_bytes(),
                               file_name="human_review.csv", mime="text/csv")
        st.caption("An exact-key-only audit can estimate precision only with completed independent labels; it cannot establish recall outside that bucket. Repeated products must not cross evaluation partitions.")


if __name__ == "__main__":
    main()
