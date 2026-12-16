"""Session-only shortlist: up to 3 distinct listings compared side by side, plus favorites.

Listings stay separate offers — being compared here never claims they are the
same or equivalent models. Nothing is persisted beyond the current session.
"""

from __future__ import annotations

import re

import pandas as pd
import streamlit as st

from appliance_compare.app_data import capacity_label, format_price
from appliance_compare.presentation import (
    CATEGORY_NAMES, cents, identity, observation, retailer_label,
)

__all__ = ["MAX_COMPARISON", "prepare_lists", "show_actions", "show_lists"]

MAX_COMPARISON = 3
_COMPARE_KEY = "shortlist_compare_ids"
_FAVORITES_KEY = "shortlist_favorite_ids"
_MISSING = "—"


def _prune(ids, valid, limit=None):
    kept = [i for i in dict.fromkeys(str(i) for i in ids if i) if i in valid]
    return kept if limit is None else kept[:limit]


def _ensure():
    state = st.session_state
    compare = state.get(_COMPARE_KEY)
    state[_COMPARE_KEY] = (
        list(dict.fromkeys(compare))[:MAX_COMPARISON] if isinstance(compare, list) else []
    )
    favorites = state.get(_FAVORITES_KEY)
    state[_FAVORITES_KEY] = list(dict.fromkeys(favorites)) if isinstance(favorites, list) else []


def prepare_lists(catalog):
    """Drop stale/duplicate ids against the catalog; return (compare_rows, favorite_rows)."""
    _ensure()
    offers = catalog.get("offers", []) if catalog else []
    valid = {row["listing_id"] for row in offers if row.get("listing_id")}
    state = st.session_state
    state[_COMPARE_KEY] = _prune(state[_COMPARE_KEY], valid, MAX_COMPARISON)
    state[_FAVORITES_KEY] = _prune(state[_FAVORITES_KEY], valid)
    by_id = {row["listing_id"]: row for row in offers if row.get("listing_id")}
    return (
        [by_id[i] for i in state[_COMPARE_KEY]],
        [by_id[i] for i in state[_FAVORITES_KEY]],
    )


def _toggle_compare(listing_id):
    ids = list(st.session_state.get(_COMPARE_KEY, []))
    if listing_id in ids:
        ids.remove(listing_id)
    elif len(ids) != MAX_COMPARISON:
        ids.append(listing_id)
    st.session_state[_COMPARE_KEY] = ids[:MAX_COMPARISON]


def _toggle_favorite(listing_id):
    ids = list(st.session_state.get(_FAVORITES_KEY, []))
    if listing_id in ids:
        ids.remove(listing_id)
    else:
        ids.append(listing_id)
    st.session_state[_FAVORITES_KEY] = ids


def _remove_compare(listing_id):
    ids = list(st.session_state.get(_COMPARE_KEY, []))
    st.session_state[_COMPARE_KEY] = [i for i in ids if i != listing_id]


def _clear_compare():
    st.session_state[_COMPARE_KEY] = []


def _remove_favorite(listing_id):
    ids = list(st.session_state.get(_FAVORITES_KEY, []))
    st.session_state[_FAVORITES_KEY] = [i for i in ids if i != listing_id]


def _clear_favorites():
    st.session_state[_FAVORITES_KEY] = []


def show_actions(row, section):
    """Two toggle buttons for a card or detail page; `section` keeps widget keys unique."""
    _ensure()
    listing_id = row["listing_id"]
    section = re.sub(r"[^0-9A-Za-z_-]+", "_", str(section))
    state = st.session_state
    in_compare = listing_id in state[_COMPARE_KEY]
    is_favorite = listing_id in state[_FAVORITES_KEY]
    full = not in_compare and len(state[_COMPARE_KEY]) >= MAX_COMPARISON
    compare_col, favorite_col = st.columns([2, 1], gap="small")
    compare_col.button(
        "Comparatif plein (3/3)" if full else ("Retirer du comparatif" if in_compare else "Comparer les modèles"),
        key=f"shortlist_compare_{section}_{listing_id}",
        on_click=_toggle_compare, args=(listing_id,),
        disabled=full, type="secondary",
        use_container_width=True,
        help=("Retirez une fiche pour en ajouter une autre." if full else
              "Comparez les caractéristiques de 2 ou 3 fiches. Les prix des enseignes s’affichent sans sélection."),
    )
    favorite_col.button(
        "En favoris" if is_favorite else "Favori",
        key=f"shortlist_favorite_{section}_{listing_id}",
        on_click=_toggle_favorite, args=(listing_id,),
        type="secondary",
        use_container_width=True,
        help="Retirer des favoris" if is_favorite else "Ajouter aux favoris",
    )


def _category(row):
    code = row.get("prepared_category", "")
    return CATEGORY_NAMES.get(code, code) or _MISSING


def _capacity(row):
    return capacity_label(row) or _MISSING


def _energy(row):
    return str(row.get("raw_energy_class") or "").strip() or _MISSING


def _retailer(row):
    return retailer_label(row.get("retailer_id", "")) or _MISSING


def _availability(row):
    if row.get("availability_status") and row.get("observed_at_utc"):
        return observation(row)
    return _MISSING


_SPECS = [
    ("Catégorie", _category),
    ("Capacité", _capacity),
    ("Classe d’énergie", _energy),
    ("Enseigne", _retailer),
    ("Prix observé", lambda row: format_price(cents(row) if row.get("usable_available_offer") == "1" else None)),
    ("Disponibilité", _availability),
]


def _spec_rows(rows, differences_only=False):
    result = []
    for label, getter in _SPECS:
        values = [getter(row) for row in rows]
        if differences_only and len(set(values)) == 1:
            continue
        result.append((label, values))
    return result


def _unique_labels(rows):
    labels, seen = [], {}
    for row in rows:
        base = identity(row)
        retailer = retailer_label(row.get("retailer_id", ""))
        if retailer:
            base = f"{base} ({retailer})"
        count = seen.get(base, 0) + 1
        seen[base] = count
        labels.append(base if count == 1 else f"{base} ({count})")
    return labels


def _md(text):
    return re.sub(r"([\\`*_[\]()#])", r"\\\1", str(text))


def _show_card(row, prefix, remove, open_listing):
    listing_id = row["listing_id"]
    with st.container(key=f"shortlist_{prefix}_card_{listing_id}"):
        st.markdown("**" + _md(identity(row)) + "**")
        st.markdown("**" + format_price(cents(row) if row.get("usable_available_offer") == "1" else None) + "**")
        st.caption(f"{_retailer(row)} · {_availability(row)}")
        st.button("Voir les offres", key=f"shortlist_open_{prefix}_{listing_id}", type="primary",
                  on_click=open_listing, args=(listing_id,), use_container_width=True)
        st.button("Retirer", key=f"shortlist_remove_{prefix}_{listing_id}",
                  on_click=remove, args=(listing_id,), use_container_width=True)


def _section_header(container_key, title, clear_key, clear_callback):
    with st.container(key=container_key):
        title_col, clear_col = st.columns([3, 1], gap="small")
        title_col.subheader(title, anchor=False)
        clear_col.button("Tout effacer", key=clear_key, on_click=clear_callback,
                         use_container_width=True)


def show_lists(catalog, open_listing):
    """Render comparison and favorites at the top of Produits; silent when both are empty."""
    compare_rows, favorite_rows = prepare_lists(catalog)
    if not compare_rows and not favorite_rows:
        return
    title = f"Ma sélection · {len(compare_rows)}/3 à comparer · {len(favorite_rows)} favoris"
    with st.expander(title, expanded=st.session_state.get("nav") == "Favoris" or len(compare_rows) >= 2):
        if compare_rows:
            _section_header("shortlist_compare_header",
                            f"Comparer les modèles ({len(compare_rows)}/{MAX_COMPARISON})",
                            "shortlist_clear_compare", _clear_compare)
            st.caption("Comparez les caractéristiques de vos fiches. Pour les prix d’un même appareil, choisissez « Voir les offres ».")
            with st.container(key="shortlist_compare_grid"):
                for row in compare_rows:
                    _show_card(row, "compare", _remove_compare, open_listing)
            if len(compare_rows) > 1:
                differences_only = st.checkbox(
                    "Afficher uniquement les différences", key="shortlist_differences_only")
                specs = _spec_rows(compare_rows, differences_only)
                if specs:
                    frame = pd.DataFrame(
                        {column: [values[i] for _, values in specs]
                         for i, column in enumerate(_unique_labels(compare_rows))},
                        index=[label for label, _ in specs],
                    )
                    frame.index.name = "Caractéristique"
                    st.table(frame)
                else:
                    st.caption("Aucune différence sur les caractéristiques affichées.")
            else:
                st.caption("Ajoutez une deuxième fiche pour comparer leurs caractéristiques.")
        if favorite_rows:
            _section_header("shortlist_favorites_header", f"Favoris ({len(favorite_rows)})",
                            "shortlist_clear_favorites", _clear_favorites)
            with st.container(key="shortlist_favorites_grid"):
                for row in favorite_rows:
                    _show_card(row, "favorite", _remove_favorite, open_listing)