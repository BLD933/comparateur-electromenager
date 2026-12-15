"""Shortlist pruning and differences-only specs; fixtures are synthetic listings."""

import unittest

from appliance_compare.shortlist import _prune, _spec_rows


def listing(listing_id, retailer, price_cents, capacity="9", energy="A",
            observed="2026-12-04T12:00:00Z"):
    return dict(
        listing_id=listing_id, retailer_id=retailer, raw_title="Lave-linge modèle",
        normalized_brand="example", prepared_category="washing_machine",
        prepared_reference="MODEL900X", prepared_capacity=capacity,
        capacity_unit="kg", raw_energy_class=energy,
        availability_status="available", price_mad_cents=str(price_cents),
        usable_available_offer="1",
        observed_at_utc=observed,
    )


class PruneTests(unittest.TestCase):
    def test_drops_stale_and_duplicate_ids_and_caps_at_three(self):
        self.assertEqual(
            _prune(["a", "missing", "a", "b", "c", "d"], {"a", "b", "c", "d"}, 3),
            ["a", "b", "c"],
        )

    def test_favorites_are_not_capped(self):
        self.assertEqual(
            _prune(["a", "b", "c", "d"], {"a", "b", "c", "d"}),
            ["a", "b", "c", "d"],
        )


class SpecRowTests(unittest.TestCase):
    def rows(self):
        return [
            listing("a", "one", 123450),
            listing("b", "two", 99900, observed="2026-12-05T12:00:00Z"),
        ]

    def test_differences_only_hides_shared_characteristics(self):
        labels = [label for label, _ in _spec_rows(self.rows(), True)]
        self.assertEqual(labels, ["Enseigne", "Prix observé", "Disponibilité"])

    def test_all_specs_shown_by_default(self):
        labels = [label for label, _ in _spec_rows(self.rows())]
        self.assertEqual(
            labels,
            ["Catégorie", "Capacité", "Classe d’énergie", "Enseigne",
             "Prix observé", "Disponibilité"],
        )


if __name__ == "__main__":
    unittest.main()
