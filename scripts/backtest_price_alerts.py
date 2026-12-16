"""Read-only external experiment: python -m scripts.backtest_price_alerts.

Same historical replay, not a fresh holdout. The adaptive forest sees only
completed outcomes before each block. No model or source file is written.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier

from appliance_compare.app_data import load_replay
from scripts import train_external15 as base
from scripts.challenge_external15 import KEY, INDEX, trailing_features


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
    calibration, later = base.date_split(frame, pd.Timestamp('2026-01-01'))
    if calibration.label.nunique() != 2 or later.label.nunique() != 2:
        raise ValueError('Both outcomes required in each policy period')
    threshold = base.best_threshold(calibration.label, calibration.adaptive)
    return {
        'calibration_end': calibration.day.max().date().isoformat(),
        'start': later.day.min().date().isoformat(), 'end': later.day.max().date().isoformat(),
        'v1': base.compute_metrics(later.label, later.probability, frozen),
        'adaptive': base.compute_metrics(later.label, later.adaptive, threshold),
    }


def evaluate(root):
    replay, daily, report = load_replay(root)
    extra = trailing_features(daily).merge(recurrence(daily), on=INDEX, validate='one_to_one')
    features = base.NUMERIC_FEATURES + [c for c in extra if c not in INDEX]
    rows = base.build_labeled_rows(daily).merge(extra, on=INDEX, validate='one_to_one')
    test = replay[INDEX + ['price_cents', 'min_future_cents', 'probability']].merge(
        rows, on=INDEX + ['price_cents', 'min_future_cents'], validate='one_to_one')
    if len(test) != len(replay):
        raise ValueError('Replay does not match raw outcomes')
    pool, _ = base.date_split(rows, test.day.min())
    test['unseen'] = ~test.product_id.isin(pool.product_id)
    test['fixed'] = forest(pool, test, features)
    # Every 120 calendar days, refit with a full 15-day embargo. Products
    # initially unseen can become seen; report cold-start only for fixed fit.
    for _, block in test.groupby((test.day - test.day.min()).dt.days // 120):
        train, _ = base.date_split(rows, block.day.min())
        test.loc[block.index, 'adaptive'] = forest(train, block, features)

    def compare(frame, models):
        scores = {}
        for name in models:
            metrics = base.compute_metrics(frame.label, frame[name], 0.5)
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
