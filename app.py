"""Local, read-only appliance comparison app. Run: streamlit run app.py."""

import csv
from datetime import date, timedelta
from html import escape
from io import StringIO
import json
import math
import os
import re

from pathlib import Path
import sqlite3

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from streamlit.components.v1 import html as browser_html

from appliance_compare.app_data import (
    PROVISIONAL_STATUS, catalog_snapshot_paths, declared_group_coverage, load_matching_advisor,
    MATCHING_ARTIFACT_RELATIVE, MATCHING_MANIFEST_RELATIVE, match_order,
    provisional_prices, capacity_label, catalog_cards, filter_offers, shopper_offers,
    external15_v5_display, external15_v5_score, format_price, listing_history, market_position, market_position_display,
    listing_price_stats, listing_price_stats_display, load_catalog, offer_table, promotion_depth_display,
    resolve_catalog_snapshot, search_results,
)
from appliance_compare.presentation import (
    CATEGORY_NAMES, add_prices, cents, draw, french_date, identity, observation, retailer_label,
)
from appliance_compare.branches import STORE_NOTICE, show_stores
from appliance_compare.laboratory import LAB_URL_PARAMS, reset_lab_state, show_replay
from appliance_compare.review_audit import discovery_score, show_review_audit
from appliance_compare.shopping_search import parse_search, suggest_search
from appliance_compare.shortlist import prepare_lists, show_actions, show_lists
from appliance_compare.thresholds import show_thresholds
from appliance_compare.storefront import illustration, vector

ROOT = Path(__file__).resolve().parent


def research_enabled():
    """Research tooling is opt-in, never part of the default storefront."""
    return os.environ.get("APPLIANCE_RESEARCH_UI") == "1"


SORTS = ("Plusieurs prix d’abord", "Prix croissant", "Prix décroissant", "Plus d’enseignes")
DEFAULTS = dict(query="", category="", brand="", capacity="", energy="", available_only=True,
                bounds=None, min_retailers=1, sort=SORTS[0])


def file_stamp(path):
    try:
        info = path.stat()
        return info.st_mtime_ns, info.st_size
    except FileNotFoundError:
        return None


@st.cache_data(show_spinner=False, max_entries=4)
def cached_catalog(root, annotations, stamps, snapshot, sorts):
    catalog = load_catalog(root, annotations, snapshot=snapshot)
    catalog["provisional_prices"] = provisional_prices(dict(catalog, matching_advisor=load_matching_advisor(str(root))))
    catalog["facets"] = facets(catalog, sorts)
    return catalog


def safe_fiche_parameter(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value) is not None


def current_catalog(annotations):
    snapshot = resolve_catalog_snapshot()
    paths = catalog_snapshot_paths(ROOT, snapshot)
    files = [paths["primary_offer_listings"], paths["scoped_listings"], paths["summary"], paths["db"]]
    files.extend([ROOT / MATCHING_ARTIFACT_RELATIVE, ROOT / MATCHING_MANIFEST_RELATIVE])
    if annotations:
        files.append(annotations)
    # Streamlit does not invalidate a cached function when a helper's UI options change.
    catalog = cached_catalog(ROOT, annotations, tuple(file_stamp(p) for p in files), snapshot, SORTS)
    catalog["matching_advisor"] = load_matching_advisor(str(ROOT))
    return catalog


def prepare_shopping(catalog):
    state = st.session_state
    state.setdefault("filters", DEFAULTS.copy())
    state.setdefault("manual_filters", state.filters.copy())
    state.setdefault("page", 0)
    prepare_lists(catalog)
    if "pending_search" in state:
        raw = state.pop("pending_search").strip()
        parsed = parse_search(raw, catalog["offers"])
        if set(parsed) == {"query"} and raw.isascii():
            parsed["query"] = raw
        state.filters = dict(state.manual_filters, **parsed)
        state.last_search = raw
    ids = {r["listing_id"] for r in catalog["offers"]}
    if state.get("detail_id") not in ids:
        state.detail_id = None
    state.recent_ids = [i for i in state.get("recent_ids", []) if i in ids][:3]
    for name, choices in catalog["facets"].items():
        if state.filters[name] not in choices:
            state.filters[name] = DEFAULTS[name]
            state.page = 0
            state.detail_id = None


def start_search(query="", category="", bounds=None):
    navigate("Produits")
    st.session_state.filters = dict(DEFAULTS, category=category, bounds=bounds)
    st.session_state.manual_filters = st.session_state.filters.copy()
    st.session_state.last_search = query
    if query:
        st.session_state.pending_search = query
    st.session_state.page = 0


def submit_home():
    start_search(st.session_state.home_query.strip())


def open_listing(identity, filters=None):
    state = st.session_state
    origin = state.get("store_origin")
    state.initial_possible = origin[1] if origin and origin[0] == identity else True
    state.pop("show_provisional_offers", None)
    state.offer_filters = filters
    navigate("Produits")
    state.detail_id = identity
    state.recent_ids = [identity] + [i for i in state.recent_ids if i != identity][:2]
    st.query_params["fiche"] = identity
    state.route_fiche = identity


def change_filter(name):
    state = st.session_state
    if name == "bounds":
        bounds = (state.min_dh, state.max_dh)
        state.filters[name] = None if bounds == (None, None) else bounds
        state.manual_filters[name] = state.filters[name]
    elif name == "query":
        state.pending_search = state.search_query
    else:
        state.filters[name] = state["search_" + name]
        state.manual_filters[name] = state.filters[name]
    state.page = 0
    state.detail_id = None


def facets(catalog, sorts=SORTS):
    rows = catalog["offers"]
    categories = {r["prepared_category"] for r in rows}
    maximum = max((c["retailer_count"] for c in catalog_cards(catalog, {})), default=1)
    return {
        "category": [""] + [c for c in CATEGORY_NAMES if c in categories],
        "brand": [""] + sorted({r["normalized_brand"] for r in rows} - {""}),
        "capacity": [""] + sorted({capacity_label(r) for r in rows} - {""}),
        "energy": [""] + sorted({r.get("raw_energy_class", "") for r in rows} - {""}),
        "sort": sorts if maximum > 1 else sorts[:-1], "min_retailers": list(range(1, maximum + 1)),
    }


def show_filters(catalog):
    filters = st.session_state.filters
    options = catalog["facets"]

    def widget(name):
        key = "search_" + name
        st.session_state[key] = st.session_state.get("last_search", filters[name]) if name == "query" else filters[name]
        return dict(key=key, on_change=change_filter, args=(name,))

    def choose(column, name, label):
        if len(options[name]) > 1:
            column.selectbox(label, options[name], format_func=lambda x: str(CATEGORY_NAMES.get(x, x)) if x else "Toutes",
                             **widget(name))

    with st.container(key="filters"):
        st.text_input("Recherche", placeholder="Marque, appareil ou référence…", **widget("query"),
                      label_visibility="collapsed")
        with st.expander("Filtres et tri"):
            left, right = st.columns(2)
            choose(left, "category", "Catégorie")
            choose(left, "sort", "Trier par")
            choose(right, "brand", "Marque")
            choose(left, "capacity", "Capacité")
            choose(right, "energy", "Classe énergétique")
            choose(left, "min_retailers", "Nombre minimum d’enseignes confirmées")
            right.checkbox("En stock avec un prix", **widget("available_only"))
            low, high = filters["bounds"] or (None, None)
            for col, key, label, value in ((left, "min_dh", "Prix minimum", low), (right, "max_dh", "Prix maximum", high)):
                st.session_state[key] = value
                col.number_input(label + " (DH)", min_value=0.0, step=1.0, format="%.2f",
                                 placeholder="Sans limite", key=key, on_change=change_filter, args=("bounds",))
        if filters != DEFAULTS:
            with st.container(key="chips"):
                for name, value in filters.items():
                    if name != "query" and value != DEFAULTS[name]:
                        st.button(filter_label(name, value) + " ×", key="remove_" + name,
                                  on_click=remove_filter, args=(name,))
                st.button("Réinitialiser", on_click=start_search, key="reset")
    if low is not None and high is not None and high < low:
        st.warning("Le prix minimum doit être inférieur ou égal au prix maximum.")
        st.button("Inverser les deux montants", on_click=swap_budget)
        return False
    return True


def swap_budget():
    state = st.session_state
    low, high = state.filters["bounds"]
    state.filters["bounds"] = state.manual_filters["bounds"] = (high, low)
    state.page = 0


def remove_filter(name):
    st.session_state.filters[name] = DEFAULTS[name]
    st.session_state.manual_filters[name] = DEFAULTS[name]
    st.session_state.page = 0


def filter_label(name, value):
    if name == "bounds":
        low, high = value
        return " · ".join(f"{prefix} {v:g} DH" for prefix, v in (("Min.", low), ("Max.", high)) if v is not None)
    if name == "min_retailers":
        return f"{value} enseignes ou plus"
    if name == "available_only":
        return "Indisponibles incluses"
    return str(CATEGORY_NAMES.get(value, value))


def recommended(catalog, selected=None, filters=None):
    scope = dict(filters or {}, available_only=True)
    if selected:
        scope["category"] = selected["prepared_category"]
    ranked = []
    for card in search_results(catalog, scope):
        row = card["selected"]
        score = discovery_score(row)
        if score < 65:
            continue
        if selected:
            if any(r["listing_id"] == selected["listing_id"] for r in card["members"]):
                continue
            if not row["prepared_reference"] or row["prepared_reference"] == selected["prepared_reference"]:
                continue
            if capacity_label(selected) and capacity_label(selected) == capacity_label(row):
                score += 25
            if cents(selected):
                score -= min(30, 30 * abs(cents(row) / cents(selected) - 1))
        priority = (card["retailer_count"] > 1, bool(card["possible"])) if not selected else ()
        ranked.append(((priority, score, row["observed_at_utc"]), card))
    seen = set()
    for _, card in sorted(ranked, key=lambda item: item[0], reverse=True):
        row = card["selected"]
        key = row["prepared_reference"] if selected else row["prepared_category"]
        if key not in seen:
            seen.add(key)
            yield card


@st.cache_data(show_spinner=False, max_entries=4)
def observed_drops(db, stamp):
    """Compare the last two usable daily observations of each individual listing."""
    from contextlib import closing
    from scripts.train_next_check import _daily_records, connect_read_only, load_observations, quarantine_observations

    try:
        with closing(connect_read_only(db)) as con:
            rows = load_observations(con)
        rows["parser_version"] = rows.parser_version.fillna("").str.strip()
        daily = _daily_records(quarantine_observations(rows[rows.parser_version != ""]))
        usable = daily[(daily.availability_status == "available") & (daily.price_mad_cents > 0)]
        pairs = usable.sort_values("_day").groupby("listing_id").tail(2)
        drops = []
        for key, group in pairs.groupby("listing_id"):
            if len(group) != 2:
                continue
            before, after = map(int, group.price_mad_cents)
            if after < before:
                start, end = group["_day"].dt.date
                drops.append(((before-after)/before, key, before, after, start, end))
        return sorted(drops, reverse=True)
    except (OSError, sqlite3.Error, pd.errors.DatabaseError, ValueError, KeyError):
        return []


def show_drops(catalog, by_id):
    db = catalog_snapshot_paths(ROOT, catalog.get("snapshot"))["db"]
    shown = 0
    for change, key, before, after, start, end in observed_drops(db, file_stamp(db)):
        row = by_id.get(key)
        if not row or row["usable_available_offer"] != "1" or cents(row) != after:
            continue
        if pd.to_datetime(row["observed_at_utc"], utc=True).date() != end:
            continue
        if not shown:
            st.header("Les plus fortes baisses observées", anchor=False)
            st.caption("Deux derniers prix disponibles chez la même enseigne, sans interpolation.")
        pct = f"−{change:.1%}".replace(".", ",")
        with st.container(key=f"drop_{shown}"):
            st.html(f'<strong class="good">{pct}</strong> &nbsp; {escape(identity(row))}'
                    f'<div class="meta">{escape(retailer_label(row["retailer_id"]))} · '
                    f'{format_price(before)} le {french_date(start)} → {format_price(after)} le {french_date(end)}</div>')
            st.button("Voir la fiche", key=f"drop_open_{key}", on_click=open_listing, args=(key,))
        shown += 1
        if shown == 3:
            break


def hero_preview(card):
    """Compact snapshot using real catalog prices, not a decorative mock-up."""
    row = card["selected"]
    category = row["prepared_category"]
    specs = [CATEGORY_NAMES.get(category, category), capacity_label(row)]
    prices = priced_rows(card["members"])[:2] or [row]
    offers = []
    for index, offer in enumerate(prices):
        amount = format_price(cents(offer)) if offer["usable_available_offer"] == "1" and cents(offer) else "Prix indisponible"
        best = index == 0 and len(prices) > 1
        badge = '<span class="hero-best">Meilleur prix</span>' if best else ""
        offers.append(
            f'<div class="hero-offer"><div><strong>{escape(retailer_label(offer["retailer_id"]))}</strong>'
            f'<span class="meta">{escape(observation(offer))}</span></div>'
            f'<div class="hero-offer-price"><strong class="{"good" if best else ""}">{amount}</strong>{badge}</div></div>'
        )
    return (
        '<div class="hero-preview">'
        '<div class="hero-card-top"><span>Aperçu du catalogue</span><span>Prix relevés en ligne</span></div>'
        f'<div class="model"><div class="picture {category}">{illustration(category)}</div>'
        f'<div><div class="hero-title">{escape(identity(row))}</div>'
        f'<div class="meta">{escape(" · ".join(filter(None, specs)))}</div></div></div>'
        f'<div class="hero-offers">{"".join(offers)}</div></div>'
    )


def show_home(catalog: dict) -> None:
    available = filter_offers(catalog["offers"])
    picks = list(recommended(catalog))
    example = picks.pop(0) if picks else None
    shortcuts = (
        ("Prévisions", "Comparez l’évolution des prix", "Suivez les relevés et simulez votre budget.", "Explorer les prix",
         "#2563eb", '<path d="M3 19V5M3 19h18M6 15l4-4 3 2 6-7"/>'),
        ("Magasins", "Trouvez une enseigne près de vous", "Filtrez les magasins par ville, enseigne ou distance.", "Explorer la carte",
         "#047857", '<path d="M12 21s7-6.1 7-12a7 7 0 1 0-14 0c0 5.9 7 12 7 12Z"/><circle cx="12" cy="9" r="2.5"/>'),
    )
    with st.container(key="showcase"):
        hero = st.container(key="hero")
        preview = st.container(key="hero_preview") if example else None
    with hero:
        st.html('<h1>Le bon appareil.<br><span>Au meilleur prix.</span></h1>'
                '<p>Comparez les prix de l’électroménager au Maroc.</p>')
        with st.form("home_search", border=False):
            field, submit = st.columns([4, 1])
            field.text_input("Rechercher un appareil", key="home_query", label_visibility="collapsed",
                             placeholder="Marque ou modèle…")
            submit.form_submit_button("Rechercher", type="primary", on_click=submit_home,
                                      use_container_width=True)
        with st.container(key="suggestions"):
            st.caption("Essayez")
            for term in ("SMS46NI20V", "Four Bosch", "تلاجة"):
                st.button(term, key=f"quick_{term}", on_click=start_search, args=(term,))
    if preview is not None:
        with preview:
            st.html(hero_preview(example))
            st.button("Voir les offres", key="hero_example_open", type="primary", use_container_width=True,
                      on_click=open_listing, args=(example["selected"]["listing_id"],))
    with st.container(key="browse"):
        st.header("Explorer par catégorie", anchor=False)
        st.button("Tout le catalogue", key="all_products", on_click=start_search)
    with st.container(key="categories"):
        for category, name in CATEGORY_NAMES.items():
            count = sum(r["prepared_category"] == category for r in available)
            if not count:
                continue
            with st.container(key=f"tile_{category}"):
                st.html(illustration(category))
                st.button(name, key=f"category_{category}", use_container_width=True,
                          on_click=start_search, kwargs={"category": category})
                st.html(f'<div class="meta">{count} offre{"s" if count != 1 else ""}</div>')
    if not catalog["offers"]:
        st.info("Aucune offre disponible pour le moment.")
        return
    with st.container(key="destinations"):
        for page, title, text, action, color, artwork in shortcuts:
            with st.container(key=f"destination_{page}"):
                art = vector(
                    f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
                    f'stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{artwork}</svg>',
                    "symbol",
                )
                st.html(f'{art}<h3>{title}</h3><p>{text}</p>')
                st.button(action, on_click=navigate, args=(page,))
    by_id = {row["listing_id"]: row for row in catalog["offers"]}
    show_drops(catalog, by_id)
    if st.session_state.recent_ids:
        st.header("Consultés récemment", anchor=False)
        recent = [by_id[i] for i in st.session_state.recent_ids]
        show_cards([{"selected": r, "members": [r]} for r in recent], "recent", catalog)
    if picks:
        st.header("Notre sélection", anchor=False)
        show_cards(picks[:3], "discover", catalog)
    st.header("Par budget", anchor=False)
    with st.container(key="budgets"):
        for index, (label, bounds) in enumerate([("Moins de 2 000 DH", (None, 1999.99)),
                                                ("2 000 à 4 000 DH", (2000., 4000.)),
                                                ("4 000 à 7 000 DH", (4000.01, 7000.)),
                                                ("Plus de 7 000 DH", (7000.01, None))]):
            st.button(label, key=f"budget_{index}", on_click=start_search, kwargs={"bounds": bounds},
                      use_container_width=True)
    st.header("Enseignes comparées", anchor=False)
    st.write(" · ".join(sorted({retailer_label(r["retailer_id"]) for r in available})))


def priced_rows(rows):
    return sorted((r for r in rows if r["usable_available_offer"] == "1" and cents(r)),
                  key=lambda r: (cents(r), r["listing_id"]))


def price_line(row, *, best=False):
    amount = format_price(cents(row)) if row["usable_available_offer"] == "1" else "Prix indisponible"
    return (f'<div class="price-line"><strong>{escape(retailer_label(row["retailer_id"]))}</strong>'
            f'<strong class="amount{" good" if best else ""}">{amount}</strong>'
            f'<div class="meta">{observation(row)}</div></div>')


def price_gap(prices):
    spread = cents(prices[-1]) - cents(prices[0])
    return "Écart entre les offres : " + (format_price(spread) if spread else "prix identiques")


def show_price_card(card, section, catalog):
    row = card["selected"]
    listing_id = row["listing_id"]
    category = row["prepared_category"]
    specs = [CATEGORY_NAMES.get(category, category), capacity_label(row)]
    prices = priced_rows(card["members"])
    possible = card.get("possible", catalog["provisional_prices"].get(listing_id, [])[:1])
    heading = (f'<div class="model"><div class="picture {category}">{illustration(category)}</div>'
               f'<div><h3 class="name">{escape(identity(row))}</h3>'
               f'<div class="meta">{escape(" · ".join(filter(None, specs)))}</div></div></div>')
    if len(prices) > 1:
        lines = f'<strong class="good">Meilleur prix observé sur {len(prices)} enseignes</strong>'
        lines += "".join(price_line(r, best=cents(r) == cents(prices[0])) for r in prices)
        lines += f'<div class="meta">{price_gap(prices)}</div>'
    else:
        lines = price_line(row)
    if possible:
        lines += "".join(price_line(lead) for lead in possible)
    st.html(heading + lines)
    filters = None
    if section == "results":
        filters = st.session_state.filters
    elif section == "similar":
        filters = st.session_state.get("offer_filters")
    st.button("Voir les offres", key=f"open_{section}_{listing_id}", on_click=open_listing,
              args=(listing_id, filters), type="primary", use_container_width=True)
    if section in ("results", "similar", "discover", "recent"):
        show_actions(row, section)


def show_cards(cards: list[dict], section: str, catalog: dict) -> None:
    with st.container(key=f"grid_{section}"):
        for card in cards:
            with st.container(key=f'card_{section}_{card["selected"]["listing_id"]}'):
                show_price_card(card, section, catalog)


def turn_page(page):
    st.session_state.page = page
    st.session_state.results_focus = f"results-page-{page}"


def show_products(catalog: dict) -> None:
    state = st.session_state
    if state.detail_id:
        selected = next(r for r in catalog["offers"] if r["listing_id"] == state.detail_id)
        show_detail(catalog, selected)
        return
    st.title("Catalogue", anchor=False)
    selected_count = len(state.get("shortlist_compare_ids", []))
    if not show_filters(catalog):
        return
    if selected_count:
        st.button(f"Voir mon comparatif ({selected_count}/3)", on_click=navigate, args=("Comparateur",))
    results = search_results(catalog, state.filters)
    last = max(0, (len(results) - 1) // 12)
    state.page = page = max(0, min(last, state.page))
    if not results:
        st.info("Aucun résultat. Essayez une autre référence ou retirez un filtre.")
        query = state.get("last_search") or state.filters["query"]
        if query and any(value != DEFAULTS[name] for name, value in state.manual_filters.items()):
            st.button("Rechercher sans mes filtres", on_click=start_search, args=(query,))
        for i, suggestion in enumerate(suggest_search(query, catalog["offers"])[:3]):
            st.button("Essayer : " + suggestion, key=f"suggest_{i}", on_click=start_search, args=(suggestion,))
        return
    total = f"{len(results):,}".replace(",", " ")
    st.header(f"{total} résultat{'s' if len(results) > 1 else ''}", anchor=f"results-page-{page}")
    show_cards(results[page * 12:(page + 1) * 12], "results", catalog)
    if not last:
        return
    with st.container(key="pages"):
        st.button("Précédent", disabled=page == 0, on_click=turn_page, args=(page - 1,))
        st.write(f"{page + 1} / {last + 1}")
        st.button("Suivant", disabled=page == last, on_click=turn_page, args=(page + 1,))


def show_detail(catalog: dict, selected: dict) -> None:
    st.button("Retour aux résultats", on_click=navigate, key="back")
    filters = st.session_state.get("offer_filters")
    compatible, conflicts, filtered = shopper_offers(selected, catalog, filters)
    primary = [r for r in compatible if r["match_status"] in ("Selected listing", "Human-confirmed declaration")]
    usable = priced_rows(primary)
    retailer_count = len({r["retailer_id"] for r in usable})
    best = usable[0] if usable else selected
    category = selected["prepared_category"]
    snapshot = catalog.get("snapshot")
    with st.container(key="product_intro"):
        specs = [CATEGORY_NAMES.get(category, category), capacity_label(selected)]
        if selected.get("raw_energy_class"):
            specs.append("Classe " + selected["raw_energy_class"])
        st.html(f'<div class="model"><div class="picture {category}">{illustration(category)}</div>'
                f'<div><h1>{escape(identity(selected))}</h1>'
                f'<div class="meta">{escape(" · ".join(filter(None, specs)))}</div>'
                '<a class="history-link" href="#historique-prix">Historique des prix</a></div></div>')
        st.button("Voir la carte des magasins", key="nearby", on_click=navigate,
                  args=("Magasins",), use_container_width=True)
    offers = st.container(key="decision")
    with offers:
        st.header("Où acheter ?", anchor=False)
        if retailer_count > 1:
            st.html(f'<div class="best-price"><div>Meilleur prix observé sur {retailer_count} enseignes'
                    f'<div class="price good">{format_price(cents(best))}</div>'
                    f'<strong>{escape(retailer_label(best["retailer_id"]))}</strong></div>'
                    f'<div>{price_gap(usable)}</div></div>')
        elif usable:
            st.caption("Une seule offre avec un prix disponible au relevé.")
        else:
            st.caption("Aucun prix disponible pour cette fiche au dernier relevé.")
        if filtered:
            st.button("Voir aussi les offres hors filtres", key="all_offers", on_click=open_listing,
                      args=(selected["listing_id"],))
        show_offer_rows(compatible)
        st.caption("Prix en ligne au relevé. Vérifiez les frais de livraison, les taxes et les coupons chez l’enseigne.")
    with offers:
        if conflicts:
            with st.expander(f"Variantes exclues ({len(conflicts)})"):
                show_offers(conflicts)
        with st.container(key="model_actions"):
            st.caption("Offre sélectionnée : " + retailer_label(selected["retailer_id"]))
            show_actions(selected, "detail")
    st.caption(STORE_NOTICE)
    st.header("Historique des prix", anchor="historique-prix")
    with st.expander("Prix relevés chez " + retailer_label(selected["retailer_id"])):
        show_history(selected, snapshot)
    st.button("Simuler une baisse de prix", on_click=analyse_listing, args=(selected["listing_id"],))
    if research_enabled() and st.checkbox("Indicateurs expérimentaux", key="show_experiments"):
        show_price_outlook(selected, snapshot)
        show_market_position(selected["listing_id"], snapshot)
        show_external15_v5(selected, snapshot)
    alternatives = list(recommended(catalog, selected))[:3]
    if alternatives:
        st.header("Autres modèles à comparer", anchor=False)
        st.caption("Même catégorie, avec priorité à la capacité et au prix proches. Ce ne sont pas des offres équivalentes.")
        show_cards(alternatives, "similar", catalog)


STATUS_LABELS = {"Selected listing": "Fiche sélectionnée", "Human-confirmed declaration": "Même modèle confirmé",
                 PROVISIONAL_STATUS: "Offre similaire", "Conflicting variant — do not compare": "Variante exclue"}


def show_offers(rows: list[dict]) -> None:
    values = [{"Enseigne": retailer_label(r["retailer_id"]), "Titre": r["raw_title"],
               "Référence": r["prepared_reference"],
               "Prix": format_price(cents(r) if r["usable_available_offer"] == "1" else None),
               "Remise sur prix barré": offer["Promotion vs prix barré"].replace(".", ","),
               "Relevé": observation(r), "Statut": STATUS_LABELS[r["match_status"]],
               "Indices": r["match_flags"], "Source": r["product_url"]}
              for r, offer in zip(rows, offer_table(rows))]
    st.dataframe(values, hide_index=True, use_container_width=True,
                 column_config={"Source": st.column_config.LinkColumn("Source", display_text="Voir l’offre")})


def show_offer_rows(rows: list[dict]) -> None:
    unavailable = []
    for provisional in (False, True):
        group = [r for r in rows if (r["match_status"] == PROVISIONAL_STATUS) == provisional]
        if provisional and group:
            if not st.checkbox(f"Inclure les offres similaires ({len(group)})",
                               value=st.session_state.get("initial_possible", True), key="show_provisional_offers",
                               help="Ces offres ont la même référence mais peuvent différer par leurs caractéristiques. Leurs prix sont exclus du calcul des écarts."):
                break
        ranked = priced_rows(group)
        if provisional:
            ranked.sort(key=match_order)
        for row in ranked:
            show_offer(row)
        unavailable.extend(r for r in group if r["usable_available_offer"] != "1")
    if unavailable:
        with st.expander(f"Offres sans prix disponible ({len(unavailable)})"):
            for row in unavailable:
                show_offer(row)


def show_offer(row):
    provisional = row["match_status"] == PROVISIONAL_STATUS
    available = row["usable_available_offer"] == "1"
    with st.container(key=f'offer_{row["listing_id"]}'):
        info, action = st.columns([4, 1])
        status = STATUS_LABELS[row["match_status"]]
        info.html(f'<div class="quote"><strong>{escape(retailer_label(row["retailer_id"]))}</strong>'
                  f'<strong class="amount">{format_price(cents(row)) if available else "Prix indisponible"}</strong></div>'
                  f'<div class="meta">{observation(row)}</div>'
                  f'<span class="{"caution" if provisional else "meta"}">{status}</span>')
        action.link_button("Voir l’offre", row["product_url"], use_container_width=True,
                           type="primary" if not provisional and available else "secondary")
        if row["match_status"] != "Selected listing":
            info.button("Voir l’historique chez " + retailer_label(row["retailer_id"]),
                        key="choose_" + row["listing_id"], on_click=open_listing,
                        args=(row["listing_id"], st.session_state.get("offer_filters")))
        # Unavailable rows already sit in a disclosure; Streamlit cannot nest expanders.
        details = st.expander("Détails de l’offre") if available else st.container()
        with details:
            st.html(f'<div>{escape(row["raw_title"])}</div>')
            flags = " | ".join(filter(None, [row["match_flags"], row["review_flags"]]))
            st.caption(f"Référence : {row['prepared_reference'].upper() or 'Inconnue'}")
            if research_enabled():
                st.caption(f"Horodatage UTC : {row['observed_at_utc']} · Indices : {flags or 'Aucun'}")
            advisory = row.get("matching_advisory")
            if advisory and research_enabled():
                value = f"{advisory['value'] * 100:.1f}".replace(".", ",")
                kind = "probabilité" if advisory["kind"] == "probability" else "similarité"
                st.caption(f"Signal expérimental du modèle d’appariement : {value} % ({kind}). "
                           "Il aide à trier les vérifications et ne confirme jamais l’équivalence.")
            depth = promotion_depth_display(row)
            if depth["present"]:
                discount = f"{depth['discount_pct']:.1f}".replace(".", ",")
                struck = format_price(int(float(row["struck_price_mad_cents"])))
                st.caption(f"Prix barré affiché : {struck}. Remise de {discount} % au relevé. "
                           "Cette remise ne prédit pas une baisse future.")
                if depth["badge"]:
                    st.write("Remise affichée d’au moins 10 % sur le prix barré")
            else:
                st.caption(depth["text"])


def show_price_outlook(selected: dict, snapshot: str | None = None) -> None:
    st.subheader("Évolution du prix relevé (descriptif)", anchor=False)
    st.caption("Statistiques descriptives des relevés. Le décompte à court terme (1 baisse sur 1 035 paires "
               "au 15/12) concerne le contrôle suivant sous trois jours, pas une cible à 15 jours. "
               "Aucun prédicteur marocain ni conseil d’achat.")
    try:
        display = listing_price_stats_display(listing_price_stats(ROOT, selected, snapshot=snapshot))
        if display["available"]:
            st.write(display["text"])
        else:
            st.caption(display["text"])
    except Exception:
        st.warning("Historique de prix indisponible.")


def show_external15_v5(selected: dict, snapshot: str | None = None) -> None:
    st.subheader("Modèle international 15 jours (hors Maroc)", anchor=False)
    st.caption("Modèle entraîné sur des enseignes étrangères, appliqué ici à titre exploratoire : "
               "non calibré et non validé pour le marché marocain. Aucune prévalence marocaine "
               "à 15 jours ne peut être estimée avec l’historique actuel.")
    try:
        display = external15_v5_display(external15_v5_score(ROOT, selected, snapshot=snapshot))
        if display["available"]:
            st.write(display["text"])
            balanced = display.get("balanced") or {}
            if balanced:
                st.caption(f"Mode équilibré (seuil {100 * balanced['threshold']:.0f} %) : précision holdout "
                           f"{100 * balanced['precision']:.1f} %, rappel {100 * balanced['recall']:.1f} % — "
                           "les seuils de précision ci-dessous sont plus exigeants et beaucoup plus rares.")
            modes = display.get("modes") or []
            if modes:
                with st.expander("Modes de précision (seuils choisis sur calibration, évalués sur holdout)", expanded=False):
                    st.dataframe([{
                        "Cible précision (calibration)": f"{100 * m['precision_target']:.0f} %",
                        "Seuil": f"{100 * m['threshold']:.1f} %",
                        "Précision calibration": f"{100 * m['calibration_precision']:.1f} %",
                        "Précision holdout": f"{100 * m['holdout_precision']:.1f} %",
                        "Rappel holdout": f"{100 * m['holdout_recall']:.1f} %",
                        "Alertes holdout (VP/FP)": f"{m['holdout_tp']} / {m['holdout_alerts'] - m['holdout_tp']}",
                    } for m in modes], hide_index=True, use_container_width=True)
                    st.caption("Évaluation chronologique tenue : 12 219 fenêtres, 2 147 baisses. "
                               "Un seuil plus haut augmente la précision mais réduit fortement le rappel.")
        else:
            st.caption(display["text"])
    except Exception:
        st.warning("Score international indisponible.")


def show_market_position(listing_id: str, snapshot: str | None = None) -> None:
    st.subheader("Position par rapport au marché", anchor=False)
    try:
        display = market_position_display(market_position(ROOT, listing_id, snapshot=snapshot))
        if display["available"]:
            st.write(display["text"])
        else:
            st.caption(display["text"])
    except Exception:
        st.warning("Information de marché indisponible.")


@st.cache_data(show_spinner=False, max_entries=128)
def cached_history(root, listing_id, observed, stamp, snapshot):
    return listing_history(root, {"listing_id": listing_id, "observed_at_utc": observed}, snapshot=snapshot)


def analyse_listing(listing_id):
    navigate("Prévisions")
    st.session_state.analysis_id = listing_id


def show_analysis(catalog):
    st.title("Prévisions", anchor=False)
    st.caption("Analysez les prix relevés au Maroc et testez le modèle sur des cas historiques.")
    rows = {r["listing_id"]: r for r in catalog["offers"]}
    with st.container(key="market_section"):
        st.header("Prix relevés au Maroc", anchor=False)
        if not rows:
            st.info("Aucune fiche à analyser.")
        else:
            recent = st.session_state.recent_ids
            default = st.session_state.pop("analysis_id", None)
            if not default and "analysis_choice" not in st.session_state and recent:
                default = recent[0]
            if default in rows:
                st.session_state.analysis_choice = default
            saved = st.session_state.get("shortlist_favorite_ids", [])
            favorites = set(saved)
            options = list(dict.fromkeys([*recent, *saved, *rows]))

            def label(key):
                row = rows[key]
                prefix = "Favori · " if key in favorites else "Vu récemment · " if key in recent else ""
                return f'{prefix}{identity(row)} · {retailer_label(row["retailer_id"])}'

            key = st.selectbox("Appareil et enseigne", options, format_func=label, key="analysis_choice")
            row = rows[key]
            category = row["prepared_category"]
            specs = [CATEGORY_NAMES.get(category, category), capacity_label(row)]
            st.html(f'<div class="model analysis-model"><div class="picture {category}">{illustration(category)}</div>'
                    f'<div><h2>{escape(identity(row))}</h2>'
                    f'<div class="meta">{escape(" · ".join(filter(None, specs)))} · {escape(retailer_label(row["retailer_id"]))}</div></div></div>')
            show_history(row, catalog.get("snapshot"), analysis=True)
            with st.container(key="analysis_actions"):
                st.button("Voir les offres", type="primary", on_click=open_listing, args=(key,))
    with st.container(key="historical_section"):
        st.header("Tester le modèle sur un cas historique", anchor=False)
        show_replay(ROOT, embedded=True, show_heading=False)


def price_scenario(points):
    from appliance_compare.presentation import percent

    day, latest = points[-1]
    with st.container(key="sim_panel"):
        st.caption("Dernier prix relevé")
        change = (f'Variation depuis le premier relevé : {percent((latest - points[0][1]) / points[0][1], signed=True)}'
                  if len(points) > 1 else "Premier relevé disponible")
        st.html(f'<div class="sim-price">{format_price(latest)}</div>'
                f'<div class="meta">{french_date(day)} · {escape(change)}</div>')
        values = [price for _, price in points]
        if min(values) != max(values):
            st.html('<div class="sim-stats">'
                    f'<span><small>Minimum</small><b>{format_price(min(values))}</b></span>'
                    f'<span><small>Moyenne</small><b>{format_price(round(sum(values) / len(values)))}</b></span>'
                    f'<span><small>Maximum</small><b>{format_price(max(values))}</b></span></div>')
        discount = st.slider("Simuler une baisse (%)", 1, 50, 10, format="%d %%", key="scenario_discount")
        target = latest * (100 - discount) // 100
        hits = [date for date, price in points if price <= target]
        left, right = st.columns(2, gap="small")
        left.metric("Prix cible", format_price(target))
        right.metric("Économie possible", format_price(latest - target))
        st.caption(f"Dernier relevé à ce prix ou moins : {french_date(hits[-1])}." if hits else
                   "Ce prix cible n’a pas été observé dans les relevés disponibles.")
    return target


def show_history(selected, snapshot: str | None = None, *, analysis=False):
    try:
        snapshot_name = resolve_catalog_snapshot(snapshot)
        stamp = file_stamp(catalog_snapshot_paths(ROOT, snapshot_name)["db"])
        points = cached_history(ROOT, selected["listing_id"], selected["observed_at_utc"], stamp, snapshot_name)
    except (OSError, ValueError):
        points = []
    if not points:
        st.caption("Aucun relevé historique utilisable pour cette fiche.")
        return
    days = {date.fromisoformat(day) for day, _ in points}
    missing = (max(days) - min(days)).days + 1 - len(days)
    complete = sum(all(day + timedelta(days=i) in days for i in range(1, 16)) for day in days)
    if analysis:
        left, right = st.columns([1.65, 1], gap="small")
        with right:
            target = price_scenario(points)
        with left:
            with st.container(key="chart_panel"):
                st.subheader("Évolution du prix", anchor=False)
                if len(points) >= 2:
                    series = pd.Series(dict(points))
                    series.index = pd.to_datetime(series.index)
                    fig = go.Figure()
                    add_prices(fig, series.asfreq("D"), "DH")
                    fig.add_hline(y=target / 100, line_dash="dash", line_color="#047857", line_width=1.5,
                                  annotation_text="Prix cible", annotation_position="top left",
                                  annotation_font=dict(size=11, color="#047857"))
                    daily = (series.asfreq("D") / 100).dropna()
                    low = min(float(daily.min()), target / 100)
                    high = max(float(daily.max()), target / 100)
                    pad = max((high - low) * 0.08, 1.0)
                    fig.update_yaxes(range=[low - pad, high + pad])
                    if (max(days) - min(days)).days < 6:
                        fig.update_xaxes(dtick=86400000)
                    draw(fig)
                    st.caption("Un point par jour de relevé. Les jours sans prix sont laissés vides.")
                else:
                    st.write("Un seul relevé est disponible pour ce produit.")
                    st.caption("Le graphique apparaîtra après le prochain relevé.")
                st.caption(f"Du {french_date(min(days))} au {french_date(max(days))} UTC · {len(days)} relevé{'s' if len(days) > 1 else ''} disponible{'s' if len(days) > 1 else ''}.")
                if research_enabled():
                    st.caption(f"Jours sans prix : {missing} · Périodes complètes de 15 jours : {complete}.")
                with st.expander("Consulter et télécharger les relevés"):
                    history = pd.DataFrame({"Date UTC": [day for day, _ in points],
                                            "Prix (DH)": [amount / 100 for _, amount in points]})
                    st.dataframe(history, hide_index=True, use_container_width=True)
                    st.download_button("Télécharger le CSV", history.to_csv(index=False, sep=";", decimal=","),
                                       file_name=f"prix-{selected['listing_id']}.csv", mime="text/csv")
        return
    if len(days) == 1:
        st.write(f"Un seul relevé : {format_price(points[0][1])} le {french_date(points[0][0])}.")
    elif len({value for _, value in points}) == 1:
        st.write(f"Même prix aux {len(days)} relevés : {format_price(points[0][1])}.")
    else:
        st.write(f"De {format_price(points[0][1])} à {format_price(points[-1][1])} entre le premier et le dernier relevé.")
    st.caption(f"Du {french_date(min(days))} au {french_date(max(days))} UTC · {len(days)} relevés disponibles.")
    if research_enabled():
        st.caption(f"Jours sans prix : {missing} · Périodes complètes de 15 jours : {complete}.")
    if len(points) >= 2 and len({value for _, value in points}) > 1:
        series = pd.Series(dict(points))
        series.index = pd.to_datetime(series.index)
        fig = go.Figure()
        add_prices(fig, series.asfreq("D"), "DH")
        if (max(days) - min(days)).days < 6:
            fig.update_xaxes(dtick=86400000)
        draw(fig)
        st.caption("Un point par jour de relevé. Les jours sans prix sont laissés vides.")


def show_matching_study(path):
    st.subheader("Étude d’appariement · run14 v2", anchor=False)
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
        study = report["matching_evaluation"]
        if study["status"] != "evaluated":
            raise ValueError
        rows = []
        for name, model in study["models"].items():
            folds = [r["metrics"]["f1"] for r in model["cv"]]
            held = model["test"]["metrics"]
            rows.append({"Méthode": name, "Plis": len(folds), "F1 moyen": score(sum(folds) / len(folds)),
                         "F1 test": score(held["f1"]), "Précision test": score(held["precision"]),
                         "Rappel test": score(held["recall"])})
        groups = len(report["confirmation_intake"]["groups"])
        pairs = study["counts"]["pairs"]
        labels = report["price"]["supported_15_day_labels"]
    except (OSError, ValueError, TypeError, AttributeError, KeyError, ZeroDivisionError):
        st.info("Étude non disponible.")
        return
    st.write(f"{pairs} paires · {groups} groupes déclarés · {labels} résultats de prix à 15 jours exploitables.")
    st.caption("Étude hors catalogue run13. Validation croisée par famille de produits, puis test sur des familles "
               "à part. Le F1 équilibre les faux rapprochements et les correspondances manquées.")
    st.table(rows)
    st.warning("Les déclarations incluent des revues assistées. Une référence identique peut suffire à séparer "
               "les classes de cet échantillon. Un F1 parfait ne garantit pas la détection des variantes en magasin.")


def show_methodology(catalog: dict | None) -> None:
    st.title("Méthodologie", anchor=False)
    st.header("Catalogue marocain", anchor=False)
    if catalog is not None:
        counts = catalog["counts"]
        stats = [("Fiches dans le périmètre", "in_scope_listings"),
                 ("Offres disponibles avec prix", "available_priced_offers"),
                 ("Groupes provisoires", "provisional_exact_groups"),
                 ("Produits déclarés par les réviseurs", "confirmed_products")]
        for col, (label, key) in zip(st.columns(4), stats):
            col.metric(label, counts[key])
        st.write(f"Catalogue actif : {catalog.get('snapshot_label') or catalog.get('snapshot') or 'run13'}.")
        annotation_env = os.environ.get("APPLIANCE_CONFIRMED_ANNOTATIONS")
        st.write(f"Déclarations actives : {Path(annotation_env).name}." if annotation_env
                 else "Aucune déclaration de groupe n’est active dans cette instance.")
        st.write(f"{counts['primary_parser_accepted']} fiches acceptées par l’analyseur principal. "
                 "Les anciens prix hors taxes ou ambigus restent en quarantaine.")
        coverage = declared_group_coverage(catalog)
        st.write(f"Ensembles déclarés multi-enseignes utilisables : {coverage['usable_multi_retailer_sets']} ; "
                 f"écart au seuil de 500 : {coverage['gap_to_500_multi_usable_products']}. "
                 "Un ensemble déclaratif n’est compté que s’il conserve au moins deux offres utilisables d’enseignes distinctes.")
    st.write("Les pages collectées sont contrôlées avant admission. Même marque, catégorie et référence complète "
             "ne forment qu’un groupe provisoire. Une déclaration humaine ne certifie pas l’identité du réviseur. "
             "Les propositions automatiques ne valident aucun produit.")
    st.write("Les relevés datés permettent de rechercher une baisse d’au moins 10 % dans les 15 jours suivants. "
             "Une fenêtre incomplète ne prouve pas l’absence de baisse. Historique marocain insuffisant : "
             "aucun résultat connu à 15 jours. Objectif non atteint : 500 à 1 000 produits multi-enseignes "
             "validés indépendamment.")
    st.caption("Disponibilité au moment du contrôle uniquement. Livraison, coupons et taxes à vérifier. "
               "Lecture seule ; droits de publication non établis.")
    st.subheader("Échantillon historique de chevauchement", anchor=False)
    processed = ROOT / "data/processed"
    try:
        report = json.loads((processed / "matching_evaluation_overlap/report.json").read_text(encoding="utf-8"))
        if not isinstance(report, dict) or not report.get("status") or not isinstance(report.get("counts"), dict):
            raise ValueError
        if report["status"] == "blocked":
            st.info("Évaluation bloquée : les annotations indépendantes et les familles disjointes sont insuffisantes.")
        with st.expander("Rapport de rapprochement"):
            st.json(report, expanded=False)
    except (OSError, ValueError):
        st.info("Rapport de rapprochement non disponible.")
    try:
        raw = (processed / "exact_key_audit_overlap/priced_evidence_review/human_review.csv").read_bytes()
        review = csv.DictReader(StringIO(raw.decode("utf-8-sig")), strict=True)
        if not {"pair_id", "listing_id_a", "listing_id_b", "label", "reviewer"}.issubset(review.fieldnames or []):
            raise ValueError
        records = list(review)
        if not records or any(None in r or None in r.values() for r in records):
            raise ValueError
        st.download_button("Télécharger la grille de révision", raw, file_name="human_review.csv", mime="text/csv")
    except (OSError, ValueError, csv.Error):
        st.info("Grille de révision non disponible.")
    st.caption("Un audit limité aux clés identiques ne mesure pas le rappel hors échantillon. "
               "Un même produit ne doit pas apparaître dans plusieurs partitions.")
    if catalog is not None:
        with st.expander("Audit des groupes et qualité des fiches"):
            show_review_audit(ROOT, catalog)
    show_matching_study(processed / "training_run14_v2_14/report.json")
    st.divider()
    st.header("Évaluation internationale", anchor=False)
    show_evaluation(processed / "external15/report.json")
    if st.checkbox("Comparer les alertes de 2026", key="compare_policies"):
        from appliance_compare.thresholds import show_policy_comparison
        show_policy_comparison(ROOT)
    if st.checkbox("Explorer l’effet du seuil sur les alertes", key="explore_thresholds"):
        show_thresholds(ROOT)


NA = "Non disponible"


def score(value):
    if type(value) not in (int, float) or not 0 <= value <= 1:
        return NA
    return f"{value:.4f}".replace(".", ",")


def show_evaluation(path):
    st.warning("Résultats internationaux uniquement. Ces performances ne sont pas validées au Maroc.")
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
        if report["status"] != "trained" or report["selected_model"] != "random_forest":
            raise ValueError
    except (OSError, ValueError, TypeError, KeyError):
        st.info(NA)
        return

    def section(obj, key):
        child = obj.get(key)
        return child if isinstance(child, dict) else {}

    panel, labels = section(report, "panel"), section(report, "labels")
    stats = [("Relevés", panel.get("rows")), ("Produits", panel.get("products")),
             ("Fenêtres complètes", labels.get("complete_windows")), ("Fenêtres positives", labels.get("positives"))]
    for col, (label, value) in zip(st.columns(4), stats):
        col.metric(label, value if type(value) is int and value >= 0 else NA)
    st.caption("Les fenêtres se chevauchent : plusieurs fenêtres positives peuvent correspondre à une même baisse.")
    evaluation = section(report, "evaluation")
    holdout = section(evaluation, "chronological_holdout")
    families = section(holdout, "by_family")
    st.subheader("Test chronologique par famille", anchor=False)
    st.table([{"Famille": key, "Précision moyenne": score(section(families, key).get("average_precision")),
               "ROC-AUC": score(section(families, key).get("roc_auc"))}
              for key in ("dummy", "logistic", "hist_gradient_boosting", "random_forest")])
    final = section(holdout, "selected_final_model")
    st.subheader("Random Forest v1 · modèle final", anchor=False)
    for col, (key, label) in zip(st.columns(4), [("precision", "Précision"), ("recall", "Rappel"),
                                                ("f1", "F1"), ("brier", "Score de Brier")]):
        col.metric(label, score(final.get(key)))
    matrix = final.get("confusion_matrix")
    st.write("Matrice de confusion : réalité en lignes, prévision en colonnes.")
    if (isinstance(matrix, list) and len(matrix) == 2 and all(isinstance(r, list) and len(r) == 2
            and all(type(v) is int and v >= 0 for v in r) for r in matrix)):
        names = ["Pas de baisse", "Baisse"]
        st.table(pd.DataFrame(matrix, index=names, columns=names))
        st.warning(f"{matrix[0][1]} fausses alertes : une alerte n’est pas une garantie de baisse.")
    else:
        st.info(NA)
    st.subheader("Importance par permutation", anchor=False)
    st.caption("Importance globale des cinq premières variables, sans interprétation causale.")
    try:
        values = [(r["importance_mean"], r["feature"]) for r in evaluation["permutation_importance"]]
        if len(values) < 5 or any(type(v) not in (float, int) or not math.isfinite(v) or not isinstance(k, str)
                                  or not k for v, k in values):
            raise ValueError
    except (KeyError, ValueError, TypeError, OverflowError):
        st.info(NA)
        return
    x, y = zip(*sorted(values)[-5:])
    fig = go.Figure(go.Bar(x=x, y=y, orientation="h", marker_color="#2457E6", texttemplate="%{x:.4f}"))
    fig.update_yaxes(automargin=True)
    draw(fig)


PAGES = ("Accueil", "Produits", "Comparateur", "Prévisions", "Magasins", "Favoris", "Prédictions", "Méthodologie")
PAGE_LABELS = {"Produits": "Catalogue", "Prédictions": "Démo 15 jours"}


def navigate(page=None):
    if page:
        st.session_state.nav = page
    state = st.session_state
    if state.get("nav") == "Magasins" and state.get("detail_id"):
        state.store_origin = (state.detail_id, state.get("show_provisional_offers", True))
    else:
        state.pop("store_origin", None)
    state.detail_id = None
    reset_lab_state()
    if st.query_params:
        st.query_params.clear()
    state.route_fiche = None


def sync_product_route():
    """Reconcile browser Back/Forward with product state before rendering widgets."""
    state = st.session_state
    fiche = st.query_params.get("fiche")
    fiche = fiche if safe_fiche_parameter(fiche) else None
    previous = state.get("route_fiche")
    if fiche != previous:
        state.nav = "Produits"
        state.detail_id = fiche
        state.pop("store_origin", None)
        state.pop("show_provisional_offers", None)
    state.route_fiche = fiche


def browser_accessibility():
    """Small same-origin bridge for document language and post-pagination focus."""
    target = json.dumps(st.session_state.pop("results_focus", None))
    with st.container(key="browser_support"):
        browser_html("""<script>
const doc = window.parent.document;
doc.documentElement.lang = 'fr';
for (const label of doc.querySelectorAll('button p')) {
    if (/[\u0600-\u06ff]/u.test(label.textContent)) {
        label.lang = 'ar';
        label.dir = 'auto';
    }
}
const target = """ + target + """;
if (target) {
    const focusResults = () => {
        const heading = doc.getElementById(target);
        if (!heading) return false;
        heading.tabIndex = -1;
        heading.focus({preventScroll: true});
        heading.scrollIntoView({block: 'start'});
        return true;
    };
    if (!focusResults()) {
        const observer = new MutationObserver(() => {
            if (focusResults()) observer.disconnect();
        });
        observer.observe(doc.body, {childList: true, subtree: true});
        window.addEventListener('pagehide', () => observer.disconnect(), {once: true});
    }
}
</script>""", height=0, scrolling=False)


def render_app() -> None:
    st.html(f"<style>{(ROOT / 'app.css').read_text(encoding='utf-8')}</style>")
    sync_product_route()
    if "nav" not in st.session_state:
        if research_enabled() and st.query_params.get("mode") == "explorer":
            st.session_state.nav = "Prédictions"
        elif st.query_params.get("mode") == "explorer" and all(st.query_params.get(k) for k in LAB_URL_PARAMS):
            st.session_state.nav = "Prévisions"
        elif safe_fiche_parameter(st.query_params.get("fiche")):
            st.session_state.nav = "Produits"
            st.session_state.detail_id = st.query_params["fiche"]
    pages = PAGES if research_enabled() else PAGES[:6]
    if st.session_state.get("nav") not in pages:
        st.session_state.nav = "Accueil"
    with st.container(key="masthead"):
        tag = vector('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40" width="40" height="40">'
                     '<path d="M2 7Q2 2 7 2H20L38 20Q40 22 37 25L25 37Q22 40 19 37L2 20Z" fill="#2563EB"/>'
                     '<circle cx="10" cy="10" r="3" fill="white"/>'
                     '<path d="m13 22 6 5 9-11" fill="none" stroke="white" stroke-width="3.5" '
                     'stroke-linejoin="round" stroke-linecap="round"/></svg>', "tag")
        st.html(f'<div class="logo">{tag}<span>Soum<b>IQ</b></span></div>')
        page = st.radio("Navigation", pages, horizontal=True, key="nav", label_visibility="collapsed",
                        format_func=lambda name: PAGE_LABELS.get(name, name), on_change=navigate)
    if page == "Prédictions":
        show_replay(ROOT)
        return
    origin = st.session_state.get("store_origin")
    if page == "Magasins" and not origin:
        show_stores(ROOT)
        return
    try:
        annotations = os.environ.get("APPLIANCE_CONFIRMED_ANNOTATIONS")
        catalog = current_catalog(Path(annotations) if annotations else None)
    except (ValueError, KeyError, OSError, TypeError, csv.Error, sqlite3.Error) as error:
        st.error("Catalogue indisponible : les données n’ont pas pu être vérifiées.")
        if page == "Méthodologie":
            st.text(str(error))
            show_methodology(None)
        return
    if page == "Magasins":
        listing_id, include_possible = origin
        selected = next((r for r in catalog["offers"] if r["listing_id"] == listing_id), None)
        filters = st.session_state.get("offer_filters")
        with st.container(key="map_nav"):
            st.button("Retour aux offres", key="map_back", on_click=open_listing, args=(listing_id, filters))
            st.button("Tous les magasins", key="clear_map", on_click=navigate, args=("Magasins",))
        if selected is None:
            st.info("Cette fiche n’est plus disponible dans le catalogue.")
            return
        compatible, _, _ = shopper_offers(selected, catalog, filters)
        show_stores(ROOT, offers=[r for r in compatible if include_possible or r["match_status"] != PROVISIONAL_STATUS])
    elif page == "Méthodologie":
        show_methodology(catalog)
    else:
        prepare_shopping(catalog)
        if page == "Produits" and "fiche" in st.query_params and not st.session_state.detail_id:
            st.query_params.clear()
            st.info("Cette fiche n’est plus disponible dans le catalogue.")
        if page == "Accueil":
            show_home(catalog)
        elif page == "Prévisions":
            show_analysis(catalog)
        elif page in ("Comparateur", "Favoris"):
            st.title(page, anchor=False)
            st.caption("Sélectionnez deux ou trois appareils de la même catégorie."
                       if page == "Comparateur" else "Retrouvez ici les appareils enregistrés pendant votre visite.")
            compare_rows, favorite_rows = prepare_lists(catalog)
            show_lists(catalog, open_listing)
            if page == "Favoris" and compare_rows:
                st.button("Voir mon comparatif", on_click=navigate, args=("Comparateur",))
            if not (compare_rows if page == "Comparateur" else favorite_rows):
                with st.container(key="empty_page_action"):
                    st.button("Explorer le catalogue", type="primary", on_click=start_search)
        else:
            show_products(catalog)


def main() -> None:
    st.set_page_config(page_title="SoumIQ – Comparateur d’électroménager", layout="wide")
    render_app()
    browser_accessibility()


if __name__ == "__main__":
    main()
