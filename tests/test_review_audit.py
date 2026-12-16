import unittest
from appliance_compare.review_audit import catalog_quality, discovery_score


def row(**kw):
    base = {"listing_id": "x1", "retailer_id": "r1", "product_url": "https://e/1",
        "raw_title": "Lave-linge Bosch WAN28", "normalized_brand": "bosch",
        "prepared_category": "washing_machine", "prepared_reference": "WAN28",
        "raw_model": "WAN28", "prepared_capacity": "8", "capacity_unit": "kg",
        "finish_tokens": "inox", "raw_energy_class": "A", "price_mad_cents": "499900",
        "usable_available_offer": "1", "observed_at_utc": "2026-12-10T00:00:00Z"}
    base.update(kw)
    return base


class DiscoveryScoreTests(unittest.TestCase):
    def test_invalid_cents_are_treated_as_missing(self):
        missing = discovery_score(row(price_mad_cents=""))
        for invalid in (True, '12.5', 'inf', 'nan', 10**400):
            self.assertEqual(discovery_score(row(price_mad_cents=invalid)), missing)

    def test_complete_usable_beats_missing_unavailable(self):
        self.assertGreater(discovery_score(row()), discovery_score(row(
            usable_available_offer="0", price_mad_cents="", prepared_reference="",
            raw_model="", normalized_brand="", prepared_capacity="")))

    def test_accessory_penalised(self):
        self.assertGreater(discovery_score(row()), discovery_score(row(raw_title="Filtre accessoire Bosch")))


class CatalogQualityTests(unittest.TestCase):
    def test_flags_and_missing(self):
        offers = [row(), row(listing_id="x2", raw_title="Accessoire filtre", price_mad_cents="1000"),
            row(listing_id="x3", prepared_reference="", raw_model="", price_mad_cents="99999900")]
        q = catalog_quality({"offers": offers})
        self.assertEqual(q["total"], 3)
        self.assertEqual(q["accessories"], ["x2"])
        self.assertEqual(q["missing_reference"], 1)
        self.assertTrue(q["price_outliers"])


if __name__ == "__main__":
    unittest.main()
