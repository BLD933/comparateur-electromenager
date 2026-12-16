"""Train the external 15-day price-drop classifier (plan steps 2-5).

Labels: within (country, product_id, currency), P(t) is the lowest advertised
price_cents on day t. A row exists only when every calendar day t+1..t+15 is
present; it is positive iff its 15-day minimum is at most 90% of P(t) (integer
arithmetic). Features use only data available at t.
Evaluation: purged chronological CV (15-day gap) for tuning inside training
data, a chronological calibration slice for calibration/threshold/model
selection, one chronological held-out test, and unseen-product assessments.
Outputs: report JSON, model joblib, replay.csv. Fail-closed: if coverage or
class support is insufficient, only the report is written (no model/replay).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from copy import deepcopy
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

HORIZON_DAYS = 15
DROP_NUM, DROP_DEN = 9, 10  # numerator/denominator of the 90% threshold
GAP_DAYS = HORIZON_DAYS
RANDOM_STATE = 42

PANEL_COLUMNS = ["country", "product_id", "name", "category", "currency",
                 "day", "price_cents", "shop"]
REPLAY_COLUMNS = ["country", "product_id", "name", "currency", "day",
                  "price_cents", "min_future_cents", "probability"]

NUMERIC_FEATURES = [
    "price_vs_mean7", "price_vs_min7", "price_vs_max7", "price_vs_mean14",
    "volatility7", "momentum_1d", "momentum_7d", "days_since_last_change",
    "prev_drop_depth_15", "change_freq_7", "n_obs_7",
    "weekday_sin", "weekday_cos", "month_sin", "month_cos",
]
CATEGORICAL_FEATURES = ["country", "category"]
FEATURES = NUMERIC_FEATURES + CATEGORICAL_FEATURES

DEFAULT_PANEL = Path("data/processed/external15/panel.csv")
DEFAULT_REPORT = Path("data/processed/external15/report.json")
DEFAULT_REPLAY = Path("data/processed/external15/replay.csv")
DEFAULT_MODEL = Path("models/external15_price_drop_v1.joblib")

NON_CLAIMS = [
    "External (non-Moroccan) data only; transfer to Moroccan appliances is unvalidated.",
    "Daily advertised minima are not necessarily in-stock prices over a fixed retailer set.",
    "No buy/wait recommendation is derived from these scores.",
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1_000_000), b""):
            h.update(chunk)
    return h.hexdigest()


# --------------------------------------------------------------------------- #
# Step 2: labels. Step 3: features as of t.
# --------------------------------------------------------------------------- #
def drop_label(price_cents: int, min_future_cents: int) -> int:
    """1 iff min_future is at most 90% of baseline (exact integer arithmetic)."""
    return 1 if DROP_NUM * price_cents >= min_future_cents * DROP_DEN else 0


def _valid_price(value: object) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        f = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f) or 0 >= f or f != int(f):
        return None
    return int(f)


def load_panel(path: Path) -> tuple[pd.DataFrame, dict]:
    raw = pd.read_csv(path, dtype=str, keep_default_na=False)
    missing = [c for c in PANEL_COLUMNS if c not in raw.columns]
    if missing:
        raise ValueError(f"panel missing columns: {missing}")
    audit: dict = {
        "rows": int(len(raw)),
        "duplicate_country_product_day_shop_rows": int(
            raw.duplicated(subset=["country", "product_id", "day", "shop"]).sum()),
    }
    df = raw.copy()
    for col in ["country", "product_id", "name", "category", "currency", "shop"]:
        df[col] = df[col].astype(str).str.strip()
    days = pd.to_datetime(df["day"], format="%Y-%m-%d", errors="coerce")
    audit["invalid_day_rows"] = int(days.isna().sum())
    prices = df["price_cents"].map(_valid_price)
    audit["invalid_price_rows"] = int(prices.isna().sum())
    df = df.assign(day=days, price_cents=prices)
    df = df.dropna(subset=["day", "price_cents"])
    df = df[(df["country"] != "") & (df["product_id"] != "") & (df["currency"] != "")]
    df["price_cents"] = df["price_cents"].astype(int)
    df["day"] = df["day"].dt.normalize()
    audit["valid_rows"] = int(len(df))
    audit["products"] = int(df.groupby(["country", "product_id"]).ngroups) if len(df) else 0
    audit["countries"] = sorted(df["country"].unique().tolist())
    audit["currencies"] = sorted(df["currency"].unique().tolist())
    if len(df):
        audit["date_min"] = str(df["day"].min().date())
        audit["date_max"] = str(df["day"].max().date())
        n_cur = df.groupby(["country", "product_id"])["currency"].nunique()
        audit["multi_currency_products"] = int((n_cur >= 2).sum())
        # Audit only: implausible day-over-day jumps in the daily minimum.
        daily = (df.groupby(["country", "product_id", "currency", "day"])["price_cents"]
                 .min().reset_index().sort_values(["country", "product_id", "currency", "day"]))
        prev = daily.groupby(["country", "product_id", "currency"])["price_cents"].shift()
        ratio = daily["price_cents"] / prev
        audit["implausible_daily_changes_over_50pct"] = int(
            ((ratio >= 1.5) | ((1 / 1.5) >= ratio)).sum())
    else:
        audit.update({"date_min": None, "date_max": None,
                      "multi_currency_products": 0, "implausible_daily_changes_over_50pct": 0})
    return df.reset_index(drop=True), audit


def build_daily_series(df: pd.DataFrame) -> pd.DataFrame:
    """P(t): lowest advertised price per (country, product, currency, day)."""
    if df.empty:
        return pd.DataFrame(columns=["country", "product_id", "name", "category",
                                     "currency", "day", "price_cents"])
    daily = (df.groupby(["country", "product_id", "currency", "day"], as_index=False)
             .agg(price_cents=("price_cents", "min"),
                  name=("name", lambda s: s.astype(str).iloc[0]),
                  category=("category", lambda s: s.astype(str).iloc[0]))
             .sort_values(["country", "product_id", "currency", "day"])
             .reset_index(drop=True))
    return daily


def build_asof_feature_rows(daily: pd.DataFrame) -> pd.DataFrame:
    """One feature row per daily-minimum observation, using data at t only.

    Shared by training labels and Moroccan transfer scoring so both compute
    features identically. No future window is required here; callers gate on
    history sufficiency themselves.
    """
    out: list[dict] = []
    keys = ["country", "product_id", "currency"]
    if daily.empty:
        cols = ["country", "product_id", "name", "category", "currency", "day",
                "price_cents"] + NUMERIC_FEATURES
        return pd.DataFrame(columns=cols)
    for key_vals, g in daily.groupby(keys, sort=True):
        country, product_id, currency = (str(v) for v in key_vals)
        g = g.sort_values("day")
        days = g["day"].to_numpy(dtype="datetime64[D]")
        ordinals = days.astype(int)
        prices = g["price_cents"].to_numpy(dtype=float)
        price_by_ord = dict(zip(ordinals.tolist(), prices.tolist()))
        name, category = str(g["name"].iloc[0]), str(g["category"].iloc[0])
        # Calendar-aware days since last change in the daily minimum.
        calendar_since = np.zeros(len(g), dtype=float)
        last_change_ord = int(ordinals[0])
        for i in range(1, len(g)):
            if prices[i] != prices[i - 1]:
                last_change_ord = int(ordinals[i])
            calendar_since[i] = float(ordinals[i] - last_change_ord)
        for i in range(len(g)):
            t = int(ordinals[i])
            lo7 = np.searchsorted(ordinals, t - 6, side="left")
            w7 = prices[lo7:i + 1]
            lo14 = np.searchsorted(ordinals, t - 13, side="left")
            w14 = prices[lo14:i + 1]
            lo15p = np.searchsorted(ordinals, t - HORIZON_DAYS, side="left")
            prior15 = prices[lo15p:i]
            mom1 = (prices[i] / prices[i - 1] - 1.0
                    if i >= 1 and ordinals[i] - ordinals[i - 1] == 1 else np.nan)
            p7 = price_by_ord.get(t - 7)
            mom7 = prices[i] / p7 - 1.0 if p7 else np.nan
            changes = int(np.sum(w7[1:] != w7[:-1])) if len(w7) >= 2 else 0
            ts = pd.Timestamp(days[i])
            out.append({
                "country": country, "product_id": product_id, "name": name,
                "category": category, "currency": currency,
                "day": ts, "price_cents": int(prices[i]),
                "price_vs_mean7": prices[i] / w7.mean(),
                "price_vs_min7": prices[i] / w7.min(),
                "price_vs_max7": prices[i] / w7.max(),
                "price_vs_mean14": prices[i] / w14.mean(),
                "volatility7": float(w7.std(ddof=0) / w7.mean()) if len(w7) >= 2 else 0.0,
                "momentum_1d": mom1, "momentum_7d": mom7,
                "days_since_last_change": float(calendar_since[i]),
                "prev_drop_depth_15": (1.0 - prior15.min() / prior15.max()
                                        if len(prior15) >= 2 else np.nan),
                "change_freq_7": changes / max(len(w7) - 1, 1) if len(w7) >= 2 else 0.0,
                "n_obs_7": float(len(w7)),
                "weekday_sin": math.sin(2 * math.pi * ts.weekday() / 7),
                "weekday_cos": math.cos(2 * math.pi * ts.weekday() / 7),
                "month_sin": math.sin(2 * math.pi * ts.month / 12),
                "month_cos": math.cos(2 * math.pi * ts.month / 12),
            })
    cols = ["country", "product_id", "name", "category", "currency", "day",
            "price_cents"] + NUMERIC_FEATURES
    frame = pd.DataFrame(out, columns=cols)
    if not frame.empty:
        frame = frame.sort_values(["day", "country", "product_id"]).reset_index(drop=True)
    return frame


def build_labeled_rows(daily: pd.DataFrame) -> pd.DataFrame:
    """One row per day with a complete 15-day future window; features at t only."""
    features = build_asof_feature_rows(daily)
    if features.empty:
        cols = ["country", "product_id", "name", "category", "currency", "day",
                "price_cents", "min_future_cents", "label"] + NUMERIC_FEATURES
        return pd.DataFrame(columns=cols)
    price_by_key: dict[tuple[str, str, str, int], float] = {}
    for _, row in features.iterrows():
        key = (str(row["country"]), str(row["product_id"]), str(row["currency"]),
               int(pd.Timestamp(row["day"]).value // 86_400_000_000_000))
        price_by_key[key] = float(row["price_cents"])
    keep: list[bool] = []
    min_futures: list[int] = []
    for _, row in features.iterrows():
        prefix = (str(row["country"]), str(row["product_id"]), str(row["currency"]))
        t = int(pd.Timestamp(row["day"]).value // 86_400_000_000_000)
        future = [price_by_key.get(prefix + (t + off,)) for off in range(1, HORIZON_DAYS + 1)]
        if any(v is None for v in future):
            keep.append(False)
            min_futures.append(0)
        else:
            keep.append(True)
            min_futures.append(int(min(future)))  # type: ignore[arg-type]
    frame = features.loc[keep].copy()
    frame["min_future_cents"] = [m for m, k in zip(min_futures, keep) if k]
    frame["label"] = [drop_label(int(p), int(m)) for p, m in
                      zip(frame["price_cents"], frame["min_future_cents"])]
    cols = ["country", "product_id", "name", "category", "currency", "day",
            "price_cents", "min_future_cents", "label"] + NUMERIC_FEATURES
    frame = frame[cols]
    if not frame.empty:
        frame = frame.sort_values(["day", "country", "product_id"]).reset_index(drop=True)
    return frame


def label_summary(frame: pd.DataFrame) -> dict:
    if frame.empty:
        return {"complete_windows": 0, "positives": 0, "negatives": 0,
                "prevalence": None, "positive_products": 0, "drop_episodes": 0,
                "positive_products_by_country": {}}
    # Episodes: maximal runs of consecutive-calendar-day positive rows per product.
    episodes = 0
    for _, g in frame.groupby(["country", "product_id", "currency"]):
        g = g.sort_values("day")
        pos = g["label"].to_numpy() == 1
        ords = g["day"].to_numpy(dtype="datetime64[D]").astype(int)
        for i in range(len(g)):
            if pos[i] and (i == 0 or not pos[i - 1] or ords[i] - ords[i - 1] != 1):
                episodes += 1
    pos = frame[frame["label"] == 1]
    return {
        "complete_windows": int(len(frame)),
        "positives": int(pos.shape[0]),
        "negatives": int((frame["label"] == 0).sum()),
        "prevalence": float(frame["label"].mean()),
        "positive_products": int(pos.groupby(["country", "product_id"]).ngroups) if len(pos) else 0,
        "drop_episodes": int(episodes),
        "positive_products_by_country": (
            {str(c): int(n) for c, n in
             pos.groupby("country")["product_id"].nunique().items()} if len(pos) else {}),
    }


# --------------------------------------------------------------------------- #
# Step 4: candidates, purged chronological CV, calibration, thresholds.
# --------------------------------------------------------------------------- #
def purged_time_splits(dates: pd.Series, n_splits: int = 3,
                       gap_days: int = GAP_DAYS) -> list[tuple[np.ndarray, np.ndarray]]:
    """Expanding-window splits over sorted unique dates with a purged gap."""
    dates = np.asarray(pd.to_datetime(dates))
    uniq = np.unique(dates)
    if not len(uniq) >= 4:
        return []
    blocks = np.array_split(uniq, n_splits + 1)
    splits = []
    for b in range(1, n_splits + 1):
        val_start = blocks[b][0]
        train_end = val_start - np.timedelta64(gap_days + 1, "D")
        tr = np.flatnonzero(train_end >= dates)
        va = np.flatnonzero((dates >= blocks[b][0]) & (blocks[b][-1] >= dates))
        if len(tr) and len(va):
            splits.append((tr, va))
    return splits


def make_preprocessor(scale_numeric: bool) -> ColumnTransformer:
    numeric_steps: list = [SimpleImputer(strategy="median")]
    if scale_numeric:
        numeric_steps.append(StandardScaler())
    return ColumnTransformer([
        ("num", Pipeline([(n, s) for n, s in zip(
            ["imputer", "scaler"][:len(numeric_steps)], numeric_steps)]),
         NUMERIC_FEATURES),
        ("cat", Pipeline([("imputer", SimpleImputer(strategy="most_frequent")),
                          ("onehot", OneHotEncoder(handle_unknown="ignore"))]),
         CATEGORICAL_FEATURES),
    ])


def make_candidates() -> dict[str, tuple[Pipeline, list[dict]]]:
    def pipe(model, scale: bool) -> Pipeline:
        return Pipeline([("prep", make_preprocessor(scale)), ("model", model)])
    return {
        "dummy": (pipe(DummyClassifier(strategy="prior"), False), [{}]),
        "logistic": (pipe(LogisticRegression(max_iter=1000, class_weight="balanced",
                                             random_state=RANDOM_STATE), True),
                     [{"model__C": c} for c in (0.1, 1.0)]),
        "random_forest": (pipe(RandomForestClassifier(n_estimators=200, n_jobs=-1,
                                                      random_state=RANDOM_STATE), False),
                          [{"model__max_depth": d, "model__min_samples_leaf": leaf,
                            "model__class_weight": "balanced_subsample"}
                           for d in (None, 8) for leaf in (5, 20)]),
        "hist_gradient_boosting": (pipe(HistGradientBoostingClassifier(
            random_state=RANDOM_STATE), False),
            [{"model__learning_rate": lr, "model__max_iter": it,
              "model__max_leaf_nodes": leaves, "model__class_weight": "balanced"}
             for lr in (0.1,) for it in (200, 400) for leaves in (15, 31)]),
    }


FAMILY_ORDER = ["dummy", "logistic", "hist_gradient_boosting", "random_forest"]


def proba_positive(model, X: pd.DataFrame) -> np.ndarray:
    proba = model.predict_proba(X)
    classes = list(model.classes_) if hasattr(model, "classes_") else [0, 1]
    # CalibratedClassifierCV exposes classes_; fall back to proba shape.
    if proba.shape[1] == 1:
        return np.full(len(X), float(classes[0] == 1))
    col = classes.index(1) if 1 in classes else 1
    return proba[:, col].astype(float)


def compute_metrics(y_true, y_prob, threshold: float) -> dict:
    y = np.asarray(y_true, dtype=int)
    p = np.clip(np.asarray(y_prob, dtype=float), 0.0, 1.0)
    pred = (p >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel().tolist()
    both = len(np.unique(y)) == 2
    prevalence = float(y.mean()) if len(y) else None
    ap = float(average_precision_score(y, p)) if both else None
    return {
        "n": int(len(y)), "positives": int(y.sum()), "negatives": int((y == 0).sum()),
        "prevalence": prevalence, "average_precision": ap,
        "ap_minus_prevalence": (ap - prevalence) if both else None,
        "precision": float(precision_score(y, pred, zero_division=0)),
        "recall": float(recall_score(y, pred, zero_division=0)),
        "f1": float(f1_score(y, pred, zero_division=0)),
        "roc_auc": float(roc_auc_score(y, p)) if both else None,
        "brier": float(brier_score_loss(y, p)) if len(y) else None,
        "threshold": float(threshold),
        "confusion_matrix": [[int(tn), int(fp)], [int(fn), int(tp)]],
    }


def best_threshold(y_true, y_prob) -> float:
    y = np.asarray(y_true, dtype=int)
    p = np.clip(np.asarray(y_prob, dtype=float), 0.0, 1.0)
    candidates = np.unique(np.quantile(p, np.linspace(0, 1, 201)))
    best_t, best_f1 = 0.5, -1.0
    for t in sorted(candidates.tolist()):
        f1 = f1_score(y, (p >= t).astype(int), zero_division=0)
        if f1 > best_f1:
            best_f1, best_t = float(f1), float(t)
    return best_t


def class_counts(frame: pd.DataFrame) -> dict:
    return {"n": int(len(frame)), "positives": int(frame["label"].sum()) if len(frame) else 0,
            "negatives": int((frame["label"] == 0).sum()) if len(frame) else 0}


def date_split(frame: pd.DataFrame, test_start: pd.Timestamp, gap_days: int = GAP_DAYS):
    """Train pool ends 15 days before test (labels cannot cross), test starts at test_start."""
    pool_end = test_start - pd.Timedelta(days=gap_days + 1)
    pool = frame[pool_end >= frame["day"]]
    test = frame[frame["day"] >= test_start]
    return pool.reset_index(drop=True), test.reset_index(drop=True)


def fit_cal_split(pool: pd.DataFrame, cal_frac_date_index: float = 0.7,
                  gap_days: int = GAP_DAYS):
    uniq = np.sort(pool["day"].unique())
    idx = int(len(uniq) * cal_frac_date_index)
    idx = min(max(idx, 1), len(uniq) - 1) if len(uniq) >= 2 else 0
    cal_start = pd.Timestamp(uniq[idx])
    fit_end = cal_start - pd.Timedelta(days=gap_days + 1)
    fit = pool[fit_end >= pool["day"]].reset_index(drop=True)
    cal = pool[pool["day"] >= cal_start].reset_index(drop=True)
    return fit, cal, cal_start


def tune_family(frame: pd.DataFrame, template: Pipeline, grid: list[dict]) -> dict:
    y = frame["label"].to_numpy(dtype=int)
    X = frame[FEATURES]
    splits = [(tr, va) for tr, va in purged_time_splits(frame["day"])
              if len(np.unique(y[va])) == 2 and len(np.unique(y[tr])) == 2]
    best: dict = {"status": "skipped", "reason": "no_purged_fold_with_both_classes",
                  "params": None, "cv_average_precision": None, "n_folds": 0}
    if not len(splits) >= 2:
        return best
    best_score = -1.0
    for params in grid:
        scores = []
        for tr, va in splits:
            model = deepcopy(template).set_params(**params)
            model.fit(X.iloc[tr], y[tr])
            scores.append(average_precision_score(y[va], proba_positive(model, X.iloc[va])))
        score = float(np.mean(scores))
        if score > best_score:
            best_score = score
            best = {"status": "tuned", "reason": None,
                    "params": {k: (None if v is None else v) for k, v in params.items()},
                    "cv_average_precision": score, "n_folds": int(len(scores)),
                    "fold_average_precision": [float(s) for s in scores]}
    return best


def calibration_method(frame: pd.DataFrame) -> str:
    pos = int(frame["label"].sum())
    neg = int((frame["label"] == 0).sum())
    return "isotonic" if pos >= 10 and neg >= 10 else "sigmoid"


def fit_calibrated(template: Pipeline, params: dict, fit_frame: pd.DataFrame,
                   cal_frame: pd.DataFrame):
    base = deepcopy(template).set_params(**params)
    base.fit(fit_frame[FEATURES], fit_frame["label"].to_numpy(dtype=int))
    cal_model = CalibratedClassifierCV(base, method=calibration_method(cal_frame), cv="prefit")
    cal_model.fit(cal_frame[FEATURES], cal_frame["label"].to_numpy(dtype=int))
    return cal_model


def product_key(country: object, product_id: object) -> str:
    return f"{country}|{product_id}"


def is_unseen_product(country: object, product_id: object) -> bool:
    digest = hashlib.md5(product_key(country, product_id).encode()).digest()
    return digest[0] % 5 == 0


def drop_isolated_glitches(daily: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Drop isolated single-day minima at least 5x away from both neighbours
    (neighbours agreeing within 25%). Endpoint days are always kept."""
    if daily.empty:
        return daily, 0
    keep = np.ones(len(daily), dtype=bool)
    for _key, idx in daily.groupby(["country", "product_id", "currency"]).groups.items():
        pos = np.asarray(sorted(idx))
        prices = daily["price_cents"].to_numpy(dtype=float)[pos]
        for j in range(1, len(pos) - 1):
            r_prev = prices[j] / prices[j - 1]
            r_next = prices[j] / prices[j + 1]
            neighbour_ratio = prices[j - 1] / prices[j + 1]
            extreme = (r_prev >= 5 and r_next >= 5) or (0.2 >= r_prev and 0.2 >= r_next)
            agreeing = neighbour_ratio >= 0.8 and 1.25 >= neighbour_ratio
            if extreme and agreeing:
                keep[pos[j]] = False
    return daily.loc[keep].reset_index(drop=True), int((~keep).sum())


def _both_classes(frame: pd.DataFrame) -> bool:
    return len(frame) >= 2 and frame["label"].nunique() == 2


def _write_report(report: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def train(args: argparse.Namespace) -> dict:
    panel_path, report_path = Path(args.panel), Path(args.report)
    replay_path, model_path = Path(args.replay), Path(args.model)
    report: dict = {
        "status": "insufficient_data", "reason": None,
        "target": "any_daily_minimum_at_most_90pct_of_baseline_within_15_days",
        "horizon_days": HORIZON_DAYS, "drop_fraction": 0.10,
        "features": FEATURES, "numeric_features": NUMERIC_FEATURES,
        "categorical_features": CATEGORICAL_FEATURES,
        "gap_days": GAP_DAYS, "non_claims": NON_CLAIMS,
        "artifacts": {"model": None, "replay": None, "report": str(report_path)},
    }
    def insufficient(reason: str) -> dict:
        report["status"], report["reason"] = "insufficient_data", reason
        _write_report(report, report_path)
        return report
    if not panel_path.exists():
        report["panel"] = {"path": str(panel_path), "sha256": None}
        return insufficient("panel_missing")
    try:
        panel, audit = load_panel(panel_path)
    except Exception as exc:
        report["panel"] = {"path": str(panel_path), "sha256": sha256_file(panel_path)}
        return insufficient(f"invalid_panel: {exc}")
    report["panel"] = {"path": str(panel_path), "sha256": sha256_file(panel_path), **audit}
    daily = build_daily_series(panel)
    daily, n_glitches = drop_isolated_glitches(daily)
    report["panel"]["isolated_glitch_days_dropped"] = int(n_glitches)
    report["panel"]["daily_minimum_rows"] = int(len(daily))
    labeled = build_labeled_rows(daily)
    report["labels"] = label_summary(labeled)
    if labeled.empty:
        return insufficient("no_complete_15day_windows")
    if labeled["label"].nunique() != 2:
        return insufficient("single_class_overall")
    uniq = np.sort(labeled["day"].unique())
    if not len(uniq) >= 10:
        return insufficient("too_few_distinct_dates_for_temporal_splits")
    test_idx = min(max(int(len(uniq) * 0.8), 1), len(uniq) - 1)
    test_start = pd.Timestamp(uniq[test_idx])
    pool, test = date_split(labeled, test_start)
    fit, cal, cal_start = fit_cal_split(pool) if len(pool) else (pool, pool, test_start)
    report["splits"] = {
        "test_start": str(test_start.date()), "calibration_start": str(cal_start.date()),
        "gap_excluded_rows": int(len(labeled) - len(pool) - len(test)),
        "train_pool": class_counts(pool), "fit": class_counts(fit),
        "calibration": class_counts(cal), "test": class_counts(test),
    }
    for name, part in (("train_pool", pool), ("fit", fit), ("calibration", cal), ("test", test)):
        if not _both_classes(part):
            return insufficient(f"split_without_both_classes:{name}")
    candidates = make_candidates()
    tuning: dict = {}
    for fam in FAMILY_ORDER:
        template, grid = candidates[fam]
        tuning[fam] = tune_family(fit, template, grid)
    report["tuning"] = tuning
    tuned = [f for f in FAMILY_ORDER if tuning[f]["status"] == "tuned"]
    if not tuned:
        return insufficient("no_family_tunable_on_training_data")
    calibrated: dict = {}
    for fam in tuned:
        template, _grid = candidates[fam]
        model = fit_calibrated(template, tuning[fam]["params"], fit, cal)
        probs = proba_positive(model, cal[FEATURES])
        thr = best_threshold(cal["label"].to_numpy(dtype=int), probs)
        calibrated[fam] = {"model": model, "threshold": thr,
                           "calibration_metrics": compute_metrics(cal["label"], probs, thr),
                           "method": calibration_method(cal)}
    selected, best_ap = None, -1.0
    for fam in FAMILY_ORDER:
        if fam in calibrated:
            ap = calibrated[fam]["calibration_metrics"]["average_precision"]
            if ap is not None and ap > best_ap:
                selected, best_ap = fam, ap
    if selected is None:
        return insufficient("no_calibrated_family_with_average_precision")
    template, _grid = candidates[selected]
    params = tuning[selected]["params"]
    y_pool = pool["label"].to_numpy(dtype=int)
    pool_splits = [(tr, va) for tr, va in purged_time_splits(pool["day"])
                   if len(np.unique(y_pool[va])) == 2 and len(np.unique(y_pool[tr])) == 2]
    if len(pool_splits) >= 2:
        final_model = CalibratedClassifierCV(
            deepcopy(template).set_params(**params),
            method=calibration_method(cal), cv=pool_splits)
        final_model.fit(pool[FEATURES], y_pool)
        final_kind = "cross_validated_calibration_on_train_pool"
    else:
        final_model = calibrated[selected]["model"]
        final_kind = "fit_calibration_slice_only"
    threshold = float(calibrated[selected]["threshold"])
    by_family = {}
    for fam in tuned:
        m = calibrated[fam]["model"]
        by_family[fam] = compute_metrics(test["label"], proba_positive(m, test[FEATURES]),
                                         calibrated[fam]["threshold"])
    test_probs = proba_positive(final_model, test[FEATURES])
    final_test_metrics = compute_metrics(test["label"], test_probs, threshold)
    report.update({
        "status": "trained", "reason": None, "selected_model": selected,
        "selected_params": params, "selected_threshold": threshold,
        "final_model_training": final_kind,
        "calibration": {f: {"method": calibrated[f]["method"],
                            "threshold": calibrated[f]["threshold"],
                            "metrics_on_calibration_slice": calibrated[f]["calibration_metrics"]}
                        for f in tuned},
        "evaluation": {"chronological_holdout": {
            "protocol": "fit/calibration-slice models evaluated once on held-out dates",
            "by_family": by_family, "selected_final_model": final_test_metrics}},
    })
    pool_keys = {product_key(c, p) for c, p in zip(pool["country"], pool["product_id"])}
    unseen_mask = np.array([is_unseen_product(c, p) for c, p in
                            zip(pool["country"], pool["product_id"])])
    unseen_pool = pool.loc[unseen_mask].reset_index(drop=True)
    seen_pool = pool.loc[~unseen_mask].reset_index(drop=True)
    unseen_section: dict = {"within_train_pool": None, "heldout_period_unseen_products": None}
    if _both_classes(unseen_pool) and _both_classes(seen_pool):
        s_fit, s_cal, _cs = fit_cal_split(seen_pool)
        if _both_classes(s_fit) and _both_classes(s_cal):
            um = fit_calibrated(template, params, s_fit, s_cal)
            unseen_section["within_train_pool"] = {
                "status": "evaluated",
                "seen_products": int(seen_pool.groupby(["country", "product_id"]).ngroups),
                "unseen_products": int(unseen_pool.groupby(["country", "product_id"]).ngroups),
                "metrics": compute_metrics(unseen_pool["label"],
                                           proba_positive(um, unseen_pool[FEATURES]), threshold)}
        else:
            unseen_section["within_train_pool"] = {"status": "skipped",
                "reason": "seen_product_fit_or_calibration_without_both_classes"}
    else:
        unseen_section["within_train_pool"] = {"status": "skipped",
            "reason": "seen_or_unseen_pool_without_both_classes",
            "seen": class_counts(seen_pool), "unseen": class_counts(unseen_pool)}
    test_unseen = test[[product_key(c, p) not in pool_keys for c, p in
                        zip(test["country"], test["product_id"])]].reset_index(drop=True)
    if _both_classes(test_unseen):
        unseen_section["heldout_period_unseen_products"] = {
            "status": "evaluated",
            "products": int(test_unseen.groupby(["country", "product_id"]).ngroups),
            "metrics": compute_metrics(test_unseen["label"],
                                       proba_positive(final_model, test_unseen[FEATURES]), threshold)}
    else:
        unseen_section["heldout_period_unseen_products"] = {
            "status": "skipped", "reason": "unseen_test_rows_without_both_classes",
            **class_counts(test_unseen)}
    report["evaluation"]["unseen_products"] = unseen_section
    if selected != "dummy" and _both_classes(test):
        imp = permutation_importance(final_model, test[FEATURES],
                                     test["label"].to_numpy(dtype=int),
                                     scoring="average_precision", n_repeats=5,
                                     random_state=RANDOM_STATE)
        report["evaluation"]["permutation_importance"] = sorted(
            [{"feature": f, "importance_mean": float(m), "importance_std": float(s)}
             for f, m, s in zip(FEATURES, imp.importances_mean, imp.importances_std)],
            key=lambda d: d["importance_mean"], reverse=True)
    else:
        report["evaluation"]["permutation_importance"] = []
    model_path.parent.mkdir(parents=True, exist_ok=True)
    replay_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(final_model, model_path)
    replay = pd.DataFrame({
        "country": test["country"].astype(str),
        "product_id": test["product_id"].astype(str),
        "name": test["name"].astype(str),
        "currency": test["currency"].astype(str),
        "day": test["day"].dt.strftime("%Y-%m-%d"),
        "price_cents": test["price_cents"].astype(int),
        "min_future_cents": test["min_future_cents"].astype(int),
        "probability": np.round(test_probs.astype(float), 6),
    })[REPLAY_COLUMNS].sort_values(["day", "country", "product_id"]).reset_index(drop=True)
    replay.to_csv(replay_path, index=False)
    report["artifacts"] = {"model": str(model_path), "model_sha256": sha256_file(model_path),
                           "replay": str(replay_path), "replay_sha256": sha256_file(replay_path),
                           "report": str(report_path)}
    _write_report(report, report_path)
    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--panel", default=str(DEFAULT_PANEL))
    p.add_argument("--report", default=str(DEFAULT_REPORT))
    p.add_argument("--replay", default=str(DEFAULT_REPLAY))
    p.add_argument("--model", default=str(DEFAULT_MODEL))
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    report = train(parse_args(argv))
    summary = {"status": report["status"], "reason": report.get("reason"),
               "labels": report.get("labels"),
               "selected_model": report.get("selected_model"),
               "test_final": (report.get("evaluation", {}).get("chronological_holdout", {})
                              .get("selected_final_model"))}
    print(json.dumps(summary, indent=2, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())