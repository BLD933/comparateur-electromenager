"""Overlap discovery and primary listing contracts (no live requests)."""
import csv
import json
from hashlib import sha256
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from requests import Response

from appliance_compare.preparation import EXPANDED_CATEGORIES, prepare_listing, valid_model_reference
from appliance_compare.schema import initialize_database
from scripts.collect_seed_urls import collect_seeds
from scripts.harvest_matched_seeds import page_links, plan_seeds
from tests.test_seed_collection import page, source


def offer(rid, title="Four micro-ondes LG MH6535", model="MH6535"):
    return dict(retailer_id=rid, target_url=f"https://{rid}.example/products/{model}", title=title,
                model=model, provenance="retained catalogue")


class MatchedDiscoveryTests(unittest.TestCase):
    def test_generic_terms_and_specifications_cannot_join_retailers(self):
        for value in ("réfrigérateur", "60x60cm", "600 watts", "12000 BTU", "500L", "2en1", "4006381333932"):
            with self.subTest(value=value):
                self.assertFalse(valid_model_reference(value))
        self.assertTrue(valid_model_reference("4006381333931"))
        self.assertTrue(valid_model_reference("GR-B639NLCM"))

    def test_expansion_is_opt_in_and_keeps_mixed_titles_out(self):
        for category, title in (("microwave", "Four micro-ondes LG"), ("blender", "Blender Moulinex"),
                                ("air_fryer", "Friteuse sans huile Philips"), ("coffee_machine", "Cafetière De'Longhi"),
                                ("vacuum_cleaner", "Aspirateur Bosch"), ("iron", "Centrale vapeur Tefal"),
                                ("cooktop", "Table de cuisson Beko"), ("air_conditioner", "Climatiseur LG"),
                                ("freezer", "Congélateur Candy")):
            row = dict(source_type="retailer", raw_title=title)
            with self.subTest(category=category):
                self.assertNotEqual(prepare_listing(row)["scope_status"], "in_scope")
                parsed = prepare_listing(row, expanded=True)
                self.assertEqual((parsed["scope_status"], parsed["prepared_category"]), ("in_scope", category))
        for title in ("Four combiné et micro-ondes LG", "Filtre pour aspirateur Bosch", "Pack cafetière + mixeur"):
            self.assertNotEqual(prepare_listing(dict(source_type="retailer", raw_title=title), expanded=True)["scope_status"], "in_scope")

    def test_overlap_requires_distinct_hosts_and_complete_same_brand_codes(self):
        sources = {rid: source(rid) for rid in ("shop", "other")}
        a, b = offer("shop"), offer("other")
        for bad in (dict(b, title="Micro-ondes Candy MH6535"), dict(b, brand="Candy"),
                    offer("other", model="MH6535X"), dict(b, target_url=b["target_url"] + "?add-to-cart=1"),
                    dict(b, target_url="https://shop.example/products/MH6535"), a):
            self.assertEqual(plan_seeds([], [a, bad], sources)[0], [])
        rows, _ = plan_seeds([], [a, a, b], sources)
        self.assertEqual({(r["retailer_id"], r["matched_reference"]) for r in rows}, {("shop", "mh6535"), ("other", "mh6535")})
        self.assertEqual(len(rows), 2)
        body = b'<a href="/cart">Micro-ondes</a><a href="https://elsewhere.example/products/mh6535">LG</a>'
        self.assertEqual(page_links(body, "https://shop.example/", sources["shop"], "fixture"), ([], [], []))

    def test_timestamp_recheck_preserves_history_and_cannot_change_identity(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            base, staged = root / "base.sqlite", root / "stage.sqlite"
            initialize_database(base)
            url = "https://shop.example/products/washer"
            title = "Lave-linge LG F4V5VYP2T 9 kg blanc"
            stamp = "2025-01-01T00:00:00Z"
            with sqlite3.connect(base) as db:
                db.execute("INSERT INTO retailers VALUES ('shop','shop','https://shop.example/','retailer',NULL)")
                db.execute("INSERT INTO listings (listing_id,retailer_id,source_product_id,product_url,raw_title,raw_brand,raw_model,first_seen_at_utc,last_seen_at_utc) VALUES ('old','shop','old',?,?,'LG','F4V5VYP2T',?,?)", (url, title, stamp, stamp))
                db.execute("INSERT INTO price_observations (observation_id,listing_id,observed_at_utc,price_mad_cents,availability_status,source_url,collected_at_utc,parser_version) VALUES ('first','old',?,399900,'available',?,?,'fixture')", (stamp, url, stamp))
            digest = sha256(base.read_bytes()).hexdigest()
            (root / "summary.json").write_text(json.dumps(dict(input_db_sha256_after=digest)))
            quality = dict(listing_id="old", primary_offer_status="quarantined", quarantine_reason="metadata timestamp differs",
                           product_url=url, raw_title=title, raw_model="F4V5VYP2T", raw_brand="LG")
            with (root / "primary_offer_quality.csv").open("w", newline="") as file:
                writer = csv.DictWriter(file, fieldnames=list(quality))
                writer.writeheader()
                writer.writerow(quality)
            seed = dict(retailer_id="shop", target_url=url, refresh_listing_id="old", matched_brand="lg",
                        matched_reference="f4v5vyp2t", category="washing_machine", match_basis="second_offer")
            for i, code in enumerate(("F4V5VYP2TX", "F4V5VYP2T")):
                response = Response()
                response.status_code = 200
                response._content = page(sku=code)
                output = staged.with_name(f"{i}.sqlite")
                with patch("scripts.collect_seed_urls.requests.Session.get", return_value=response):
                    collect_seeds(base, output, [seed, seed], [source()], root / "raw", root / f"{i}.json",
                                  allowed_categories=EXPANDED_CATEGORIES, quarantine_catalog=root)
                with sqlite3.connect(output) as db:
                    rows = db.execute("SELECT listing_id,price_mad_cents,observed_at_utc,collected_at_utc,raw_path FROM price_observations ORDER BY observed_at_utc").fetchall()
                self.assertEqual(len(rows), i + 1)
                self.assertEqual(rows[0][:3], ("old", 399900, stamp))
            self.assertEqual(rows[1][:2], ("old", 499900))
            metadata = json.loads(Path(rows[1][4]).with_suffix(".json").read_text())
            self.assertEqual(rows[1][2:4], (metadata["collected_at_utc"],) * 2)
            self.assertEqual(sha256(base.read_bytes()).hexdigest(), digest)
