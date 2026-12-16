import tempfile
import unittest
from pathlib import Path

from scripts.audit_product_ceiling import (
    compatible_cliques,
    minimum_cross_retailer_spanning_edges,
    require_fresh_output,
    select_review_subgroup,
    validate_snapshot_hash,
)


class ProductCeilingRulesTests(unittest.TestCase):
    def test_conflicting_pair_prevents_connected_chain_from_becoming_one_group(self):
        members = ("a", "b", "c")
        clean_pairs = {("a", "b"), ("b", "c")}
        self.assertEqual(
            compatible_cliques(members, clean_pairs),
            [("a", "b"), ("b", "c")],
        )

    def test_same_retailer_conflict_blocks_that_pair_from_a_subgroup(self):
        members = ("a", "b", "c")
        retailers = {"a": "r1", "b": "r1", "c": "r2"}
        clean_pairs = {("a", "c"), ("b", "c")}  # a-b is contradictory
        cliques = compatible_cliques(members, clean_pairs)
        self.assertEqual(cliques, [("a", "c"), ("b", "c")])
        self.assertEqual(
            minimum_cross_retailer_spanning_edges(("a", "c"), retailers, clean_pairs),
            [("a", "c")],
        )

    def test_reviewer_selection_preserves_a_usable_equal_size_alternative(self):
        cliques = [("a", "b"), ("b", "c")]
        retailers = {"a": "r1", "b": "r2", "c": "r3"}
        priced = {"a", "b", "c"}
        usable = {"b", "c"}
        selected = select_review_subgroup(cliques, retailers, priced, usable)
        self.assertEqual(selected["tie_selected_members"], ("a", "b"))
        self.assertEqual(selected["recommended_members"], ("b", "c"))
        self.assertTrue(selected["existence_strict"])

    def test_availability_sets_keep_unknown_or_unavailable_out_of_strict_count(self):
        cliques = [("a", "b")]
        retailers = {"a": "r1", "b": "r2"}
        priced = {"a", "b"}
        usable = {"b"}
        result = select_review_subgroup(cliques, retailers, priced, usable)
        self.assertTrue(result["existence_priced"])
        self.assertFalse(result["existence_strict"])

    def test_output_directory_must_be_new(self):
        with tempfile.TemporaryDirectory() as temp:
            destination = Path(temp) / "audit"
            require_fresh_output(destination)
            self.assertTrue(destination.is_dir())
            with self.assertRaises(FileExistsError):
                require_fresh_output(destination)

    def test_snapshot_hash_guard_rejects_working_run14_with_recovered_export(self):
        with self.assertRaisesRegex(ValueError, "does not match"):
            validate_snapshot_hash(
                "dd70efe4fd93d5f25c2a5ac1d7123ec7bac840fef1ccd155a1a283ef79953a62",
                "edfc53a701e33bf6eeda1dbe64c78a9d7112946dfc24d536cfaff8725ac2bd16",
            )
        validate_snapshot_hash("same", "same")


if __name__ == "__main__":
    unittest.main()
