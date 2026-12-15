"""Shared French labels and price charts for SoumIQ."""
from datetime import date

import pandas as pd
import streamlit as st

from appliance_compare.app_data import format_price

RETAILER_LABELS = {
    "electromall": "Electromall", "electro_bousfiha": "Electro Bousfiha", "electroplus": "Electroplus",
    "electrokoban": "ElectroKoban", "switch_electro": "SWITCH Electro", "tangerois": "Tangerois",
}


def retailer_label(retailer_id: str) -> str:
    return RETAILER_LABELS.get(retailer_id) or retailer_id.replace("_", " ").title()


CATEGORY_NAMES = {
    "refrigerator": "Réfrigérateurs", "washing_machine": "Lave-linge",
    "dishwasher": "Lave-vaisselle", "oven": "Fours", "cooker": "Cuisinières",
    "air_fryer": "Friteuses sans huile", "coffee_machine": "Machines à café",
    "vacuum_cleaner": "Aspirateurs", "microwave": "Micro-ondes", "blender": "Blenders",
    "iron": "Fers à repasser", "cooktop": "Tables de cuisson",
    "air_conditioner": "Climatiseurs", "freezer": "Congélateurs",
}
AVAILABILITY_LABELS = {
    "available": "Disponible au relevé", "unavailable": "Indisponible au relevé",
    "unknown": "Disponibilité inconnue", "collection_failed": "Échec du relevé",
}


def french_date(value):
    try:
        return date.fromisoformat(str(value)[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return "Date inconnue"


def cents(row):
    return int(row["price_mad_cents"]) if row["price_mad_cents"] else None


def identity(row):
    brand = row["normalized_brand"].upper() or row.get("raw_brand", "")
    return " ".join([brand, row["prepared_reference"].upper() or row["raw_title"]]).strip()


def observation(row):
    return f'{AVAILABILITY_LABELS[row["availability_status"]]} · {french_date(row["observed_at_utc"])} UTC'


def percent(value, digits=1, signed=False):
    return format(value, ("+" if signed else "") + f".{digits}%").replace(".", ",").replace("%", " %")


def draw(fig):
    fig.update_layout(template="plotly_white", font=dict(family="system-ui", color="#14213D", size=14),
                      margin=dict(l=10, r=18, t=20, b=12), height=340, separators=", ",
                      legend=dict(orientation="h", y=-0.22))
    st.plotly_chart(fig, use_container_width=True, theme=None, config={"displayModeBar": False})


def add_prices(fig, series, currency, name="Historique", color="#2457E6"):
    fig.add_scatter(x=series.index, y=series / 100, mode="lines+markers", name=name,
                    line=dict(color=color, width=3), marker=dict(size=6), connectgaps=False,
                    text=[format_price(int(p), currency) if pd.notna(p) else "" for p in series],
                    hovertemplate="%{x|%d/%m/%Y} : %{text}<extra></extra>")
    fig.update_xaxes(tickformat="%d/%m", nticks=6, showgrid=False)
    fig.update_yaxes(title=currency, gridcolor="#D9E1EE", automargin=True)
