"""Offline challenger: python -m scripts.challenge_external15. Never replaces v1."""
import json
import joblib
import pandas as pd
from sklearn.ensemble import RandomForestClassifier

from scripts import train_external15 as base

KEY = ['country', 'product_id', 'currency']
INDEX = KEY + ['day']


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


def main():
    panel, _ = base.load_panel(base.DEFAULT_PANEL)
    daily = base.build_daily_series(panel)
    # Use raw observations for predictors: no tomorrow-dependent glitch filtering.
    extra = trailing_features(daily)
    rows = base.build_labeled_rows(daily).merge(extra, on=INDEX, validate='one_to_one')
    train, _ = base.date_split(rows, pd.Timestamp('2025-02-07'))
    replay = pd.read_csv(base.DEFAULT_REPLAY, parse_dates=['day'], dtype={'product_id': str})
    test = replay.merge(rows, on=INDEX + ['price_cents', 'min_future_cents'], validate='one_to_one')
    if len(test) != len(replay) or train.day.max() + pd.Timedelta(days=15) >= test.day.min():
        raise ValueError('Replay mismatch or overlapping label windows')
    features = base.NUMERIC_FEATURES + [c for c in extra if c not in INDEX]
    model = RandomForestClassifier(n_estimators=200, min_samples_leaf=15, max_depth=10,
                                   random_state=42, n_jobs=2)
    model.fit(train[features], train.label)
    scores = model.predict_proba(test[features])[:, 1]
    report = {'scope': 'Retrospective comparison on reused external replay; not Moroccan validation',
              'train_end': str(train.day.max().date()), 'features': features,
              'v1': base.compute_metrics(test.label, test.probability, 0.5),
              'challenger': base.compute_metrics(test.label, scores, 0.5)}
    base.DEFAULT_REPORT.with_name('challenger.json').write_text(json.dumps(report, indent=2) + '\n')
    joblib.dump(model, base.DEFAULT_MODEL.with_name('external15_challenger.joblib'), compress=3)
    print(json.dumps(report))


if __name__ == '__main__':
    main()
