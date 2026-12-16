import random
import unittest
from types import SimpleNamespace

import pandas as pd

from appliance_compare.laboratory import _event, _explanation, build_deck, clamp_reveal_days, deck_scores, future_slice


def row(price=10000, low=8000, probability=0.9):
    return SimpleNamespace(price_cents=price, min_future_cents=low, probability=probability, currency="EUR")


class DeckHelperTests(unittest.TestCase):
    def test_deck_has_five_distinct_products_and_valid_days(self):
        cases = pd.DataFrame([
            {"country": "France", "product_id": str(i), "currency": "EUR", "day": f"2025-01-0{d}"}
            for i in range(6) for d in (1, 2, 3)])
        deck = build_deck(cases, random.Random(0))
        self.assertEqual(len(deck), 5)
        self.assertEqual(len({key[:3] for key in deck}), 5)
        self.assertTrue(all(key[3] in {"2025-01-01", "2025-01-02", "2025-01-03"} for key in deck))

    def test_progressive_reveal_is_clamped_and_never_moves_forecast(self):
        self.assertEqual([clamp_reveal_days(d) for d in (-3, 0, 1, 14, 15, 99, None, "x")],
                         [0, 0, 1, 14, 14, 14, 0, 0])
        window = pd.Series(range(45), index=pd.date_range("2025-01-01", periods=45))
        self.assertEqual(future_slice(window, 0).index.tolist(), [window.index[29]])
        self.assertEqual(future_slice(window, 1).index[-1], window.index[30])
        self.assertEqual(future_slice(window, 99).index[-1], window.index[43])
        self.assertEqual(len(future_slice(window, 99)), 15)

    def test_event_threshold_is_inclusive(self):
        self.assertTrue(_event(row(price=10000, low=9000)))
        self.assertFalse(_event(row(price=10000, low=9001)))

    def test_scores_count_revealed_rounds_only(self):
        key_a = ("France", "1", "EUR", "2025-01-01")
        key_b = ("France", "2", "EUR", "2025-01-01")
        rows = {key_a: row(), key_b: row(price=10000, low=9900, probability=0.1)}
        scores = deck_scores([key_a, key_b], [True, True], [True, False], rows, cutoff=0.5)
        self.assertEqual(scores, (1, 1, 1))

    def test_explanation_is_context_not_contribution(self):
        window = pd.Series([10000] * 45, index=pd.date_range("2025-01-01", periods=45))
        window.iloc[35] = 8000
        text = _explanation(row(), window, cutoff=0.5, answer=False)
        self.assertIn("Minimum réel", text)
        self.assertIn("pas une contribution", text)
        self.assertIn("votre réponse", text)


if __name__ == "__main__":
    unittest.main()
