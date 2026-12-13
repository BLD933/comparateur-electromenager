"""Presentation safety checks; synthetic identities are not product confirmations."""

import csv
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest

from appliance_compare.app_data import (
    FUTURE_ABOVE_MARKET_FENCE_TEXT,
    comparable_offers, filter_offers, future_above_market_display, future_above_market_prediction,
    load_catalog, load_verified_stores, next_check_prediction, offer_table, promotion_depth_display,
)


def listing(identity, retailer, reference="MODEL900X", capacity="9", **extra):
    row = dict(listing_id=identity, retailer_id=retailer, product_url=f"https://{retailer}.example/{identity}",
               raw_title="Lave-linge modèle 9 kg", raw_model=reference, normalized_brand="example",
               prepared_category="washing_machine", prepared_reference=reference, reference_source="raw_model",
               prepared_capacity=capacity, capacity_unit="kg", finish_tokens="white", review_flags="",
               primary_offer_status="primary_parser_accepted", availability_status="available",
               price_mad_cents="123450", usable_available_offer="1", observed_at_utc="2026-12-04T12:00:00Z")
    row.update(extra)
    return row


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


class ComparisonTests(unittest.TestCase):
    def test_full_reference_suffixes_and_same_retailer_do_not_merge(self):
        a = listing("a", "one")
        rows = [a, listing("b", "two", reference="MODEL900XS"), listing("c", "one")]
        matches, conflicts = comparable_offers(a, {"offers": rows, "confirmed_memberships": {}})
        self.assertEqual([row["listing_id"] for row in matches], ["a"])
        self.assertFalse(conflicts)

    def test_known_variant_conflict_is_excluded_and_unknown_is_provisional(self):
        a = listing("a", "one")
        b = listing("b", "two", capacity="10")
        c = listing("c", "three", capacity="")
        matches, conflicts = comparable_offers(a, {"offers": [a, b, c], "confirmed_memberships": {}})
        self.assertEqual([row["listing_id"] for row in conflicts], ["b"])
        self.assertEqual(matches[1]["match_status"], "Provisional — not confirmed")
        self.assertIn("capacity_unknown_b", matches[1]["match_flags"])

    def test_missing_reference_is_not_equality(self):
        a = listing("a", "one", reference="")
        b = listing("b", "two", reference="")
        matches, _ = comparable_offers(a, {"offers": [a, b], "confirmed_memberships": {}})
        self.assertEqual([row["listing_id"] for row in matches], ["a"])

    def test_search_handles_accents_and_never_treats_unavailable_as_free(self):
        a = listing("a", "one", raw_title="Réfrigérateur modèle 900")
        b = listing("b", "two", availability_status="unavailable", price_mad_cents="", usable_available_offer="0")
        self.assertEqual(filter_offers([a, b], query="REFRIGERATEUR 900"), [a])
        self.assertEqual(filter_offers([a, b], available_only=True), [a])
        self.assertIsNone(offer_table([b])[0]["Price (MAD)"])
        self.assertEqual(offer_table([a])[0]["Price (MAD)"], 1234.5)


class InputValidationTests(unittest.TestCase):
    def write_catalog(self, root, offer, scope_status="in_scope"):
        processed = root / "data/processed"
        scoped = dict(offer, scope_status=scope_status, source_type="retailer")
        write_csv(processed / "run13_catalog/scoped_listings.csv", [scoped])
        write_csv(processed / "run13_catalog/primary_offer_listings.csv", [offer])

    def test_tax_quarantine_and_scope_exclusions_cannot_enter_clean_offers(self):
        for changes, scope in [({"primary_offer_status": "quarantined"}, "in_scope"), ({}, "excluded")]:
            with self.subTest(changes=changes, scope=scope), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                self.write_catalog(root, listing("a", "one", **changes), scope)
                with self.assertRaises(ValueError):
                    load_catalog(root)

    def test_fractional_cents_and_contradictory_stock_flags_fail_closed(self):
        for changes in [{"price_mad_cents": "1234.5"}, {"availability_status": "unavailable"}]:
            with self.subTest(changes=changes), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                self.write_catalog(root, listing("a", "one", **changes))
                with self.assertRaises(ValueError):
                    load_catalog(root)

    def store_fixture(self, root):
        evidence = root / "data/raw/official/locator.html"
        evidence.parent.mkdir(parents=True)
        evidence.write_text("official branch marker evidence", encoding="utf-8")
        row = dict(store_id="branch", location_verified="1", latitude="33.5377206", longitude="-7.6808936",
                   verification_basis="official_branch_marker", official_host="retailer.example",
                   source_url="https://retailer.example/stores", source_map_url="https://www.google.com/maps/place/Branch/!3d33.5377206!4d-7.6808936",
                   evidence_path="data/raw/official/locator.html", evidence_sha256=sha256(evidence.read_bytes()).hexdigest())
        return evidence, row

    def test_map_viewport_and_changed_evidence_cannot_verify_location(self):
        for defect in ["viewport", "changed_bytes"]:
            with self.subTest(defect=defect), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                evidence, row = self.store_fixture(root)
                if defect == "viewport":
                    row["source_map_url"] = "https://www.google.com/maps/@33.5377206,-7.6808936,12z"
                else:
                    evidence.write_text("changed evidence", encoding="utf-8")
                write_csv(root / "data/processed/verified_store_locations.csv", [row])
                with self.assertRaises(ValueError):
                    load_verified_stores(root)

    def test_official_place_marker_round_trips_exactly(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _, row = self.store_fixture(root)
            write_csv(root / "data/processed/verified_store_locations.csv", [row])
            self.assertEqual(load_verified_stores(root)[0]["latitude"], 33.5377206)


class PromotionDepthTests(unittest.TestCase):
    def test_present_at_least_10pct_shows_badge_text_without_prediction_claim(self):
        row = listing("a", "one", price_mad_cents="90000", struck_price_mad_cents="100000")
        depth = promotion_depth_display(row)
        self.assertTrue(depth["present"])
        self.assertTrue(depth["badge"])  # exact boundary: 90000*10 == 100000*9
        self.assertAlmostEqual(depth["discount_pct"], 10.0)
        self.assertIn("Prix barré affiché par l'enseigne : 1000.00 MAD", depth["text"])
        self.assertIn("prix actuel : 900.00 MAD", depth["text"])
        self.assertIn("relevé le 2026-12-04", depth["text"])
        self.assertIn("ne prédit pas une baisse future", depth["text"])
        self.assertEqual(offer_table([row])[0]["Promotion vs prix barré"], "−10.0 %")

    def test_present_below_10pct_has_no_badge(self):
        row = listing("a", "one", price_mad_cents="95000", struck_price_mad_cents="100000")
        depth = promotion_depth_display(row)
        self.assertTrue(depth["present"])
        self.assertFalse(depth["badge"])

    def test_absent_or_invalid_struck_is_not_measurable_never_zero_discount(self):
        for changes in ({}, {"struck_price_mad_cents": ""}, {"struck_price_mad_cents": "1000"},
                        {"struck_price_mad_cents": "123450"}, {"price_mad_cents": ""}):
            with self.subTest(changes=changes):
                row = listing("a", "one", **changes)
                depth = promotion_depth_display(row)
                self.assertFalse(depth["present"])
                self.assertIsNone(depth["discount_pct"])
                self.assertIn("ne signifie pas sans promotion", depth["text"])
                self.assertEqual(offer_table([row])[0]["Promotion vs prix barré"], "Non mesurable")

class FutureAboveMarketDisplayTests(unittest.TestCase):
    def test_no_probability_without_fence_and_non_calculable_when_unavailable(self):
        for prediction in (None, {}, {"probability": None}):
            with self.subTest(prediction=prediction):
                display = future_above_market_display(prediction)
                self.assertFalse(display["available"])
                self.assertIsNone(display["probability"])
                self.assertEqual(display["text"], "Non calculable")
                self.assertEqual(display["fence_text"], FUTURE_ABOVE_MARKET_FENCE_TEXT)

    def test_probability_always_carries_verbatim_fence(self):
        display = future_above_market_display({"probability": 0.123, "baseline_date": "2026-12-12",
                                                 "rule_version": "future_above_market_10pct_next_check_v1"})
        self.assertTrue(display["available"])
        self.assertIn("12.3%", display["text"])
        self.assertIn(FUTURE_ABOVE_MARKET_FENCE_TEXT, display["text"])
        self.assertIn("pas une prédiction de baisse", display["text"])
        self.assertIn("données concurrentes", display["text"])

    def test_missing_model_is_non_calculable_not_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(future_above_market_prediction(Path(tmp), "no-such-listing"))


class AppSurfaceTests(unittest.TestCase):
    def test_search_and_exploratory_prediction_on_real_read_only_snapshot(self):
        root = Path(__file__).resolve().parents[1]
        # Clean model disabled 2026-12-12: shipped artifact was trained on
        # electromall_v1-polluted labels (11/12 positives fake, quarantined).
        # Prediction must stay None (Unknown) until a fully-clean retrain exists.
        self.assertIsNone(next_check_prediction(root, "seed_9905862fcbd72dba7ee2"))
        self.assertIsNone(next_check_prediction(root, "sw_992f819830c2"))  # latest record collection_failed
        self.assertIsNone(next_check_prediction(root, "no-such-listing-xyz"))
        from streamlit.testing.v1 import AppTest

        app = AppTest.from_file(str(root / "app.py"), default_timeout=30).run()
        self.assertFalse(app.exception)
        app.text_input(key="search_query").set_value("no-such-appliance-xyz-900").run()
        self.assertFalse(app.exception)
        self.assertTrue(any("No listings match" in message.value for message in app.info))
        app.text_input(key="search_query").set_value("SMS46NI20V").run()
        self.assertFalse(app.exception)
        self.assertTrue(any("BOSCH" in option.upper() for option in app.selectbox[2].options))
        surfaces = [getattr(el, "value", "") or "" for el in (*app.caption, *app.info, *app.markdown)]
        self.assertTrue(any("prix barré" in text for text in surfaces))


if __name__ == "__main__":
    unittest.main()
