"""Read-only external experiment: python -m scripts.backtest_price_alerts.

Same historical replay, not a fresh holdout. The adaptive forest sees only
completed outcomes before each block. No model or source file is written.
Self-contained: the deployed v1 replay defines this experiment; v2-v5 live in
scripts/train_external15.py.
"""
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    average_precision_score, brier_score_loss, confusion_matrix, f1_score,
    precision_score, recall_score, roc_auc_score,
)

from appliance_compare.app_data import load_replay

KEY = ['country', 'product_id', 'currency']
INDEX = KEY + ['day']
HORIZON_DAYS = 15
GAP_DAYS = 15
NUMERIC_FEATURES = [
    "price_vs_mean7", "price_vs_min7", "price_vs_max7", "price_vs_mean14",
    "volatility7", "momentum_1d", "momentum_7d", "days_since_last_change",
    "prev_drop_depth_15", "change_freq_7", "n_obs_7",
    "weekday_sin", "weekday_cos", "month_sin", "month_cos",
]


def drop_label(price_cents: int, min_future_cents: int) -> int:
    return 1 if 9 * price_cents >= 10 * min_future_cents else 0


def date_split(frame, test_start, gap_days: int = GAP_DAYS):
    pool_end = test_start - pd.Timedelta(days=gap_days + 1)
    pool = frame[pool_end >= frame['day']]
    test = frame[frame['day'] >= test_start]
    return pool.reset_index(drop=True), test.reset_index(drop=True)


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
        score = f1_score(y, (p >= t).astype(int), zero_division=0)
        if score > best_f1:
            best_f1, best_t = float(score), float(t)
    return best_t


def trailing_features(daily):
    parts = []
    for _, group in daily.groupby(KEY):
        p = group.set_index('day').sort_index().price_cents
        x = pd.DataFrame(index=p.index)
        for days in (30, 90):
            window = p.rolling(f'{days}D')
            x[f'floor_{days}'] = p / window.min()
            x[f'median_{days}'] = p / window.median()
            x[f'rank_{days}'] = window.rank(pct=True)
            x[f'volatility_{days}'] = window.std(ddof=0) / window.mean()
            x[f'change_rate_{days}'] = p.diff().abs().gt(0).rolling(f'{days}D').mean()
        for key in KEY:
            x[key] = group[key].iloc[0]
        parts.append(x.reset_index())
    return pd.concat(parts, ignore_index=True)


def build_asof_feature_rows(daily: pd.DataFrame) -> pd.DataFrame:
    out: list[dict] = []
    if daily.empty:
        return pd.DataFrame(columns=["country", "product_id", "name", "category", "currency",
                                     "day", "price_cents"] + NUMERIC_FEATURES)
    for key_vals, g in daily.groupby(KEY, sort=True):
        country, product_id, currency = (str(v) for v in key_vals)
        g = g.sort_values("day")
        days = g["day"].to_numpy(dtype="datetime64[D]")
        ordinals = days.astype(int)
        prices = g["price_cents"].to_numpy(dtype=float)
        price_by_ord = dict(zip(ordinals.tolist(), prices.tolist()))
        name, category = str(g["name"].iloc[0]), str(g["category"].iloc[0])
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
    features = build_asof_feature_rows(daily)
    cols = ["country", "product_id", "name", "category", "currency", "day",
            "price_cents", "min_future_cents", "label"] + NUMERIC_FEATURES
    if features.empty:
        return pd.DataFrame(columns=cols)
    price_by_key = {}
    for _, row in features.iterrows():
        key = (str(row["country"]), str(row["product_id"]), str(row["currency"]),
               int(pd.Timestamp(row["day"]).value // 86_400_000_000_000))
        price_by_key[key] = float(row["price_cents"])
    keep, min_futures = [], []
    for _, row in features.iterrows():
        prefix = (str(row["country"]), str(row["product_id"]), str(row["currency"]))
        t = int(pd.Timestamp(row["day"]).value // 86_400_000_000_000)
        future = [price_by_key.get(prefix + (t + off,)) for off in range(1, HORIZON_DAYS + 1)]
        if any(v is None for v in future):
            keep.append(False)
            min_futures.append(0)
        else:
            keep.append(True)
            min_futures.append(int(min(future)))
    frame = features.loc[keep].copy()
    frame["min_future_cents"] = [m for m, k in zip(min_futures, keep) if k]
    frame["label"] = [drop_label(int(p), int(m)) for p, m in
                      zip(frame["price_cents"], frame["min_future_cents"])]
    frame = frame[cols]
    if not frame.empty:
        frame = frame.sort_values(["day", "country", "product_id"]).reset_index(drop=True)
    return frame


def recurrence(daily):
    """How often was the current target reachable at past advertised prices?"""
    parts = []
    for _, group in daily.groupby(KEY):
        group = group.sort_values('day')
        days = group.day.to_numpy(dtype='datetime64[D]').astype(int)
        prices = group.price_cents.to_numpy(dtype=np.int64)
        # Calendar offsets, not observation counts. Missing days stay missing.
        result = group[INDEX].copy()
        for span in (30, 180):
            past = np.searchsorted(days, days - span)
            frequency, age, hits = [], [], []
            for i, start in enumerate(past):
                affordable = prices[start:i] * 10 <= prices[i] * 9
                dates = days[start:i][affordable]
                frequency.append(len(dates) / max(1, i - start))
                age.append(days[i] - dates[-1] if len(dates) else span + 1)
                hits.append(int(affordable[:1].sum() + (~affordable[:-1] & affordable[1:]).sum()))
            result[f'frequency_{span}'] = frequency
            result[f'age_{span}'] = age
            result[f'visits_{span}'] = hits
            result[f'coverage_{span}'] = (np.arange(len(days)) - past) / span
        parts.append(result)
    return pd.concat(parts, ignore_index=True)


def forest(train, test, features):
    if train.empty or test.empty or (test.day.min().date() - train.day.max().date()).days <= 15:
        raise ValueError('Incomplete or overlapping training window')
    if train.label.nunique() != 2:
        raise ValueError('Both outcomes required')
    model = RandomForestClassifier(n_estimators=120, min_samples_leaf=20,
                                   max_depth=10, max_features=0.5, random_state=42, n_jobs=2)
    model.fit(train[features], train.label)
    return model.predict_proba(test[features])[:, 1]


def policy_comparison(frame, frozen):
    """Freeze the adaptive decision rule before 2026, then measure both policies."""
    calibration, later = date_split(frame, pd.Timestamp('2026-01-01'))
    if calibration.label.nunique() != 2 or later.label.nunique() != 2:
        raise ValueError('Both outcomes required in each policy period')
    threshold = best_threshold(calibration.label, calibration.adaptive)
    return {
        'calibration_end': calibration.day.max().date().isoformat(),
        'start': later.day.min().date().isoformat(), 'end': later.day.max().date().isoformat(),
        'v1': compute_metrics(later.label, later.probability, frozen),
        'adaptive': compute_metrics(later.label, later.adaptive, threshold),
    }


def evaluate(root):
    replay, daily, report = load_replay(root)
    extra = trailing_features(daily).merge(recurrence(daily), on=INDEX, validate='one_to_one')
    features = NUMERIC_FEATURES + [c for c in extra if c not in INDEX]
    rows = build_labeled_rows(daily).merge(extra, on=INDEX, validate='one_to_one')
    test = replay[INDEX + ['price_cents', 'min_future_cents', 'probability']].merge(
        rows, on=INDEX + ['price_cents', 'min_future_cents'], validate='one_to_one')
    if len(test) != len(replay):
        raise ValueError('Replay does not match raw outcomes')
    pool, _ = date_split(rows, test.day.min())
    test['unseen'] = ~test.product_id.isin(pool.product_id)
    test['fixed'] = forest(pool, test, features)
    # Every 120 calendar days, refit with a full 15-day embargo. Products
    # initially unseen can become seen; report cold-start only for fixed fit.
    for _, block in test.groupby((test.day - test.day.min()).dt.days // 120):
        train, _ = date_split(rows, block.day.min())
        test.loc[block.index, 'adaptive'] = forest(train, block, features)

    def compare(frame, models):
        scores = {}
        for name in models:
            metrics = compute_metrics(frame.label, frame[name], 0.5)
            if not sum(row[1] for row in metrics['confusion_matrix']):
                metrics['precision'] = None
            scores[name] = metrics
        return scores

    return {'scope': 'International reused overlapping replay; not Morocco or independent validation',
            'sha256': report['artifacts']['replay_sha256'],
            'policy': policy_comparison(test, report['selected_threshold']),
            'start': str(test.day.min().date()), 'end': str(test.day.max().date()),
            'all': compare(test, ['probability', 'fixed', 'adaptive']),
            'unseen_product_ids': int(test.loc[test.unseen, 'product_id'].nunique()),
            'unseen': compare(test[test.unseen], ['probability', 'fixed']),
            'by_year': {str(year): compare(part, ['probability', 'fixed', 'adaptive'])
                        for year, part in test.groupby(test.day.dt.year)}}


if __name__ == '__main__':
    print(json.dumps(evaluate(Path.cwd()), allow_nan=False))
