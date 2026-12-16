#!/usr/bin/env python3
"""Offline, read-only audit of strict cross-retailer product coverage."""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
from datetime import datetime, timezone
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

from appliance_compare.preparation import valid_model_reference
from scripts.audit_matching import (
    ANNOTATION_FIELDS,
    CONFIRMATION_FIELDS,
    PAIR_FIELDS,
    compact,
    comparison,
    confirmed_counts,
    exact_key,
    file_hash,
    load_inputs,
    pair_row,
    raw_evidence,
    read_csv,
)
from scripts.export_overlap_coverage import (
    ALLOWED_CATEGORIES,
    REQUIRED_PRIMARY_FIELDS,
    group_id_for,
    groups_ge2_retailers,
    has_flag,
    latest_observations,
    pair_is_clean,
    parse_cents,
    validate_catalog_summary,
    validate_primary_rows,
    usable_flag,
)

BLOCKING_FLAGS = ("conflict", "ambiguous", "condition_or_bundle_risk")
EXTRA_REVIEW_FIELDS = (
    "parent_provisional_group_id",
    "proposed_subgroup_members_json",
    "excluded_members_json",
    "subgroup_selection_policy",
    "spanning_edge",
    "all_pairs_review_required",
    "parent_conflicting_pairs_json",
    "parent_blocking_flags_json",
    "current_primary_offer_a_json",
    "current_primary_offer_b_json",
)
REVIEW_FIELDS = tuple(dict.fromkeys(PAIR_FIELDS + EXTRA_REVIEW_FIELDS + ANNOTATION_FIELDS))


def validate_snapshot_hash(db_hash: str, catalog_hash: str) -> None:
    """Reject a catalog export whose recorded DB hash belongs to another snapshot."""
    if db_hash != catalog_hash:
        raise ValueError("incoherent snapshot: catalog summary input DB hash does not match database")


def require_fresh_output(path: Path) -> None:
    """Create a new output directory and refuse every pre-existing path."""
    path.mkdir(parents=True, exist_ok=False)


def _pair(a: str, b: str) -> tuple[str, str]:
    return tuple(sorted((a, b)))


def compatible_cliques(members, clean_pairs) -> list[tuple[str, ...]]:
    """Return deterministic maximal all-pairs-compatible member sets."""
    ordered = tuple(sorted(set(members)))
    adjacency = {member: set() for member in ordered}
    for a, b in clean_pairs:
        if a in adjacency and b in adjacency and a != b:
            adjacency[a].add(b)
            adjacency[b].add(a)
    result = []

    def visit(chosen, possible, excluded):
        if not possible and not excluded:
            result.append(tuple(sorted(chosen)))
            return
        for vertex in sorted(tuple(possible)):
            visit(chosen | {vertex}, possible & adjacency[vertex], excluded & adjacency[vertex])
            possible.remove(vertex)
            excluded.add(vertex)

    visit(set(), set(ordered), set())
    return sorted(set(result))


def _retailers_for(members, retailer_by_member, listing_set):
    return {retailer_by_member[m] for m in members if m in listing_set}


def select_review_subgroup(cliques, retailer_by_member, priced_members, usable_members):
    """Return historical tie selection and an offer-aware candidate for human review."""
    cliques = sorted(set(tuple(sorted(c)) for c in cliques), key=lambda c: (-len(c), c))
    if not cliques:
        return {
            "tie_selected_members": (), "recommended_members": (),
            "existence_identity": False, "existence_priced": False,
            "existence_strict": False, "tie_selected_identity": False,
            "tie_selected_priced": False, "tie_selected_strict": False,
        }

    def measure(members):
        retailers = {retailer_by_member[m] for m in members}
        priced = _retailers_for(members, retailer_by_member, priced_members)
        usable = _retailers_for(members, retailer_by_member, usable_members)
        return retailers, priced, usable

    qualifying = [c for c in cliques if len(measure(c)[2]) >= 2]
    tie_selected = min(cliques, key=lambda c: (-len(c), c))
    recommended = min(
        qualifying,
        key=lambda c: (
            -len(measure(c)[2]), -len(measure(c)[1]), -len(measure(c)[0]), -len(c), c
        ),
    ) if qualifying else ()
    tie_r, tie_p, tie_u = measure(tie_selected)
    return {
        "tie_selected_members": tie_selected,
        "recommended_members": recommended,
        "existence_identity": any(len(measure(c)[0]) >= 2 for c in cliques),
        "existence_priced": any(len(measure(c)[1]) >= 2 for c in cliques),
        "existence_strict": any(len(measure(c)[2]) >= 2 for c in cliques),
        "tie_selected_identity": len(tie_r) >= 2,
        "tie_selected_priced": len(tie_p) >= 2,
        "tie_selected_strict": len(tie_u) >= 2,
    }


def minimum_cross_retailer_spanning_edges(members, retailer_by_member, clean_pairs):
    """Choose deterministic positive-edge proposals connecting all subgroup members."""
    members = tuple(sorted(set(members)))
    if len({retailer_by_member[m] for m in members}) < 2:
        return []
    allowed = {_pair(a, b) for a, b in clean_pairs}
    seen = {members[0]}
    pending = [members[0]]
    edges = []
    while pending:
        current = pending.pop(0)
        for other in members:
            edge = _pair(current, other)
            if (
                other not in seen
                and other != current
                and retailer_by_member[current] != retailer_by_member[other]
                and edge in allowed
            ):
                seen.add(other)
                pending.append(other)
                edges.append(edge)
    if seen != set(members):
        raise ValueError("selected subgroup has no cross-retailer spanning tree")
    return sorted(edges)


def _blocking(flags):
    return sorted(flag for flag in flags if not pair_is_clean([flag]))


def _valid_primary(row):
    cents = parse_cents(row.get("price_mad_cents"))
    return cents is not None and cents > 0


def _member_offer(member, eligible, primary, quality=None):
    source = eligible[member]
    offer = primary.get(member, {})
    quality_row = (quality or {}).get(member, {})
    return {
        "listing_id": member,
        "retailer_id": source["retailer_id"],
        "product_url": source.get("product_url", ""),
        "original_model": source.get("raw_model", ""),
        "raw_title": source.get("raw_title", ""),
        "primary_offer_status": offer.get("primary_offer_status", "not_accepted"),
        "quarantine_reason": quality_row.get("quarantine_reason", ""),
        "price_mad_cents": parse_cents(offer.get("price_mad_cents")),
        "availability_status": offer.get("availability_status", ""),
        "usable_available_offer": usable_flag(offer.get("usable_available_offer")) if offer else None,
        "observation_id": offer.get("observation_id", ""),
        "observed_at_utc": offer.get("observed_at_utc", ""),
        "collected_at_utc": offer.get("collected_at_utc", ""),
        "source_url": offer.get("source_url", ""),
        "raw_path": offer.get("raw_path", ""),
        "parser_version": offer.get("parser_version", ""),
        "evidence_sha256": offer.get("evidence_sha256", ""),
    }


def _analyze_parent(key, members, eligible, primary):
    members = tuple(sorted(members))
    retailer_by = {m: eligible[m]["retailer_id"] for m in members}
    priced = {m for m in members if _valid_primary(primary.get(m, {}))}
    usable = {m for m in members if usable_flag(primary.get(m, {}).get("usable_available_offer"))}
    clean_pairs, conflict_pairs = [], []
    flags_by_pair = {}
    pair_flag_counts = Counter()
    for a, b in combinations(members, 2):
        _, flags = comparison(eligible[a], eligible[b])
        pair_flag_counts.update(flags)
        blocked = _blocking(flags)
        pair = {"listing_id_a": a, "listing_id_b": b, "blocking_flags": blocked}
        if pair_is_clean(flags):
            clean_pairs.append(_pair(a, b))
        else:
            conflict_pairs.append(pair)
        flags_by_pair[_pair(a, b)] = flags
    cliques = compatible_cliques(members, clean_pairs)
    selection = select_review_subgroup(cliques, retailer_by, priced, usable)
    clean = not conflict_pairs
    if clean:
        # Every member pair is compatible. The complete parent is the only
        # membership retained for current clean-coverage accounting.
        selection["tie_selected_members"] = members
        selection["recommended_members"] = members
        selection["tie_selected_identity"] = len(set(retailer_by.values())) >= 2
        selection["tie_selected_priced"] = len({retailer_by[m] for m in priced}) >= 2
        selection["tie_selected_strict"] = len({retailer_by[m] for m in usable}) >= 2
    return {
        "key": key,
        "provisional_group_id": group_id_for(key),
        "members": members,
        "retailer_by_member": retailer_by,
        "retailer_ids": sorted(set(retailer_by.values())),
        "priced_members": priced,
        "usable_members": usable,
        "priced_retailers": sorted({retailer_by[m] for m in priced}),
        "usable_retailers": sorted({retailer_by[m] for m in usable}),
        "clean": clean,
        "clean_pairs": clean_pairs,
        "conflict_pairs": conflict_pairs,
        "flags_by_pair": flags_by_pair,
        "pair_flag_counts": pair_flag_counts,
        "blocking_flags": sorted({f for p in conflict_pairs for f in p["blocking_flags"]}),
        "maximal_clean_subgroups": cliques,
        **selection,
    }


def _load_snapshot(name: str, db_path: Path, catalog_dir: Path, overlap_dir: Path):
    db_hash = file_hash(db_path)
    summary_path = catalog_dir / "summary.json"
    if not summary_path.is_file():
        raise FileNotFoundError(f"required catalog summary is missing: {summary_path}")
    catalog_summary = json.loads(summary_path.read_text(encoding="utf-8"))
    if not isinstance(catalog_summary, dict):
        raise ValueError(f"catalog summary is not a JSON object: {summary_path}")
    for field in ("input_db_sha256_before", "input_db_sha256_after"):
        if not catalog_summary.get(field):
            raise ValueError(f"catalog summary is missing required {field}: {summary_path}")
        validate_snapshot_hash(db_hash, catalog_summary[field])
    catalog_hash = validate_catalog_summary(catalog_dir, db_hash)
    if not catalog_hash:
        raise ValueError(f"catalog summary has no validated hash: {summary_path}")
    scoped, eligible, observations, _assignments = load_inputs(
        db_path, catalog_dir / "scoped_listings.csv"
    )
    primary_rows = read_csv(catalog_dir / "primary_offer_listings.csv", REQUIRED_PRIMARY_FIELDS)
    primary = {row["listing_id"]: row for row in primary_rows}
    if len(primary) != len(primary_rows):
        raise ValueError(f"duplicate primary listing ID in {catalog_dir}")
    validate_primary_rows(primary, eligible, latest_observations(observations))
    if file_hash(db_path) != db_hash:
        raise ValueError(f"database changed during read-only audit: {db_path}")

    quality_rows = read_csv(catalog_dir / "primary_offer_quality.csv", ("listing_id", "primary_offer_status", "quarantine_reason"))
    quality = {r["listing_id"]: r for r in quality_rows}
    if len(quality) != len(quality_rows):
        raise ValueError(f"duplicate primary quality listing ID in {catalog_dir}")
    primary_accepted_ids = {i for i, r in quality.items() if r["primary_offer_status"] == "primary_parser_accepted"}
    if primary_accepted_ids != set(primary):
        raise ValueError(f"primary quality accepted IDs differ from primary offer IDs in {catalog_dir}")
    complete_by_key = defaultdict(list)
    allowed_by_key = defaultdict(list)
    no_brand_by_key = defaultdict(list)
    retained_by_key = defaultdict(list)
    all_complete = category_members = brand_members = reference_members = 0
    for listing_id, row in eligible.items():
        key = exact_key(row)
        if not all(key):
            continue
        all_complete += 1
        complete_by_key[key].append(listing_id)
        if key[1] not in ALLOWED_CATEGORIES:
            continue
        category_members += 1
        allowed_by_key[key].append(listing_id)
        if has_flag(row, "brand_conflict"):
            continue
        brand_members += 1
        no_brand_by_key[key].append(listing_id)
        if not valid_model_reference(key[2]):
            continue
        reference_members += 1
        retained_by_key[key].append(listing_id)
    provisional_groups = groups_ge2_retailers(complete_by_key, eligible)
    category_groups = groups_ge2_retailers(allowed_by_key, eligible)
    brand_groups = groups_ge2_retailers(no_brand_by_key, eligible)
    groups = groups_ge2_retailers(retained_by_key, eligible)
    parents = {
        key: _analyze_parent(key, members, eligible, primary)
        for key, members in sorted(groups.items())
    }
    group_quality = Counter()
    for parent in parents.values():
        if parent["clean"]:
            group_quality["clean"] += 1
        else:
            group_quality["contradictory"] += 1
    usable_rows = {i for i, row in primary.items() if usable_flag(row["usable_available_offer"])}
    priced_rows = {i for i, row in primary.items() if _valid_primary(row)}
    singletons = []
    single_by_key = defaultdict(list)
    for key, members in retained_by_key.items():
        if len({eligible[m]["retailer_id"] for m in members}) == 1:
            single_by_key[key].extend(members)
    for key, members in sorted(single_by_key.items()):
        singletons.append({
            "provisional_group_id": group_id_for(key),
            "normalized_brand": key[0], "normalized_category": key[1], "full_normalized_reference": key[2],
            "listing_ids_json": compact(sorted(members)),
            "retailer_ids_json": compact(sorted({eligible[m]["retailer_id"] for m in members})),
            "usable_listing_ids_json": compact(sorted(m for m in members if m in usable_rows)),
            "usable_offer_count": sum(m in usable_rows for m in members),
            "all_members_evidence_json": compact([_member_offer(m, eligible, primary, quality) for m in sorted(members)]),
        })
    overlap_summary_path = overlap_dir / "summary.json"
    if not overlap_summary_path.is_file():
        raise FileNotFoundError(f"required overlap summary is missing: {overlap_summary_path}")
    overlap = json.loads(overlap_summary_path.read_text(encoding="utf-8"))
    provenance = overlap.get("provenance", {}).get("inputs", {})
    input_hashes = {
        "db": db_hash,
        "catalog_summary": file_hash(summary_path),
        "scoped_listings": file_hash(catalog_dir / "scoped_listings.csv"),
        "primary_offer_listings": file_hash(catalog_dir / "primary_offer_listings.csv"),
    }
    for label, expected in input_hashes.items():
        recorded = provenance.get(label, {}).get("sha256")
        if not recorded:
            raise ValueError(f"overlap summary is missing input hash for {label}: {overlap_summary_path}")
        if recorded != expected:
            raise ValueError(f"incoherent snapshot: overlap input hash differs for {label}")
    for field in ("sha256", "sha256_after"):
        recorded = provenance["db"].get(field)
        if not recorded:
            raise ValueError(f"overlap summary is missing database {field}: {overlap_summary_path}")
        validate_snapshot_hash(db_hash, recorded)
    funnel_expected = overlap.get("counts", {}).get("funnel_groups", {})
    expected_stages = {
        "provisional_exact_key_groups_ge2_retailers": len(provisional_groups),
        "after_allowed_category_groups_ge2_retailers": len(category_groups),
        "after_brand_conflict_exclusion_groups_ge2_retailers": len(brand_groups),
        "after_valid_model_reference_groups_ge2_retailers": len(groups),
    }
    if funnel_expected != expected_stages:
        raise ValueError(f"overlap funnel counts disagree with independently computed buckets: {funnel_expected!r} != {expected_stages!r}")

    return {
        "name": name, "db_path": str(db_path), "db_hash": db_hash,
        "catalog_dir": str(catalog_dir), "catalog_hash": catalog_hash,
        "overlap_dir": str(overlap_dir), "overlap_summary_hash": file_hash(overlap_dir / "summary.json"),
        "scoped": scoped, "eligible": eligible, "observations": observations,
        "primary": primary, "quality": quality, "parents": parents,
        "eligible_ids": set(eligible), "usable_ids": usable_rows, "priced_ids": priced_rows,
        "singletons": singletons, "overlap_summary": overlap,
        "funnel": {
            "scoped_listings": len(scoped),
            "eligible_listings": len(eligible),
            "complete_key_eligible_listings": all_complete,
            "allowed_category_complete_key_listings": category_members,
            "no_brand_conflict_complete_key_listings": brand_members,
            "valid_reference_complete_key_listings": reference_members,
            "complete_key_buckets_before_export_filters": len(complete_by_key),
            "provisional_multiretailer_groups": len(provisional_groups),
            "after_allowed_category_multiretailer_groups": len(category_groups),
            "after_brand_conflict_multiretailer_groups": len(brand_groups),
            "retained_multiretailer_groups": len(parents),
            "clean_multi_retailer_groups": group_quality["clean"],
            "contradictory_multi_retailer_groups": group_quality["contradictory"],
            "usable_priced_listing_count": len(usable_rows),
            "positive_price_listing_count": len(priced_rows),
            "retained_single_retailer_identity_count": len(singletons),
            "retained_single_retailer_usable_identity_count": sum(any(m in usable_rows for m in ms) for ms in single_by_key.values()),
            "retained_single_retailer_priced_identity_count": sum(any(m in priced_rows for m in ms) for ms in single_by_key.values()),
        },
        "snapshot_db_hash_before": db_hash,
        "snapshot_db_hash_after_initial_load": file_hash(db_path),
    }


def _accepted_groups(diagnostic, snapshot):
    count = diagnostic["gate_passing_groups"]
    gate = diagnostic["full_file_gate_detail"] if diagnostic["full_file_gate"] == "PASS" else {}
    by_key = defaultdict(list)
    strict_keys, priced_keys, loose_keys = set(), set(), set()
    for group in gate.get("groups", []):
        members = group["listing_ids"]
        key = exact_key(snapshot["eligible"][members[0]])
        usable_retailers = {snapshot["eligible"][m]["retailer_id"] for m in members if m in snapshot["usable_ids"]}
        priced_retailers = {snapshot["eligible"][m]["retailer_id"] for m in members if m in snapshot["priced_ids"]}
        status = "strict" if len(usable_retailers) >= 2 else "priced_not_strict" if len(priced_retailers) >= 2 else "loose_unpriced"
        if len(usable_retailers) >= 2:
            strict_keys.add(key)
        if len(priced_retailers) >= 2:
            priced_keys.add(key)
        loose_keys.add(key)
        by_key[key].append({
            "canonical_group_id": group["canonical_group_id"],
            "listing_ids": list(members), "retailer_ids": group["retailer_ids"],
            "usable_retailer_ids": sorted(usable_retailers),
            "priced_retailer_ids": sorted(priced_retailers), "coverage_status": status,
        })
    repeated = {key: groups for key, groups in by_key.items() if len(groups) > 1}
    if repeated:
        raise ValueError(f"multiple gate-passing confirmation groups share normalized identities: {sorted(repeated)}")
    return count, gate, by_key, {
        "full_file_gate": diagnostic["full_file_gate"],
        "full_file_error": diagnostic["full_file_error"],
        "gate_passing_groups": count,
        "strict": len(strict_keys), "priced": len(priced_keys), "loose": len(loose_keys),
        "priced_not_strict": len(priced_keys - strict_keys),
        "loose_unpriced": len(loose_keys - priced_keys),
        "strict_identity_keys": sorted(strict_keys),
        "priced_identity_keys": sorted(priced_keys),
        "loose_identity_keys": sorted(loose_keys),
    }


def _annotation_diagnostic(path: Path, snapshot):
    try:
        accepted, gate = confirmed_counts(path, snapshot["eligible"])
        full_gate, full_error = "PASS", ""
    except (ValueError, KeyError) as exc:
        accepted, gate = 0, {}
        full_gate, full_error = "FAIL", str(exc)

    rows = read_csv(path, CONFIRMATION_FIELDS)
    normalized = [{field: (row.get(field) or "").strip() for field in CONFIRMATION_FIELDS} for row in rows]
    positives = [row for row in normalized if row["label"] == "1"]
    negatives = [row for row in normalized if row["label"] == "0"]
    by_group, owners, pair_rows = defaultdict(list), defaultdict(set), defaultdict(list)
    reviewer_counts, file_reasons = Counter(), Counter()
    assisted_count = 0

    def assisted(name):
        value = (name or "").lower()
        return any(token in value for token in ("assistant", "automated", "bot", "chatgpt", "llm", "model", "proposal", "proposed"))

    def valid_utc(value):
        try:
            stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return "T" in value and stamp.tzinfo is not None and stamp.utcoffset() == timezone.utc.utcoffset(stamp)
        except ValueError:
            return False

    for row in normalized:
        a, b = row["listing_id_a"], row["listing_id_b"]
        reviewer = row["reviewer"] or "<blank>"
        reviewer_counts[reviewer] += 1
        assisted_count += bool(assisted(row["reviewer"]))
        if a and b:
            pair_rows[_pair(a, b)].append(row)
        if row["label"] not in {"0", "1"}:
            file_reasons["label_not_explicit_0_or_1"] += 1
        if row["variant_mismatch"] not in {"0", "1"}:
            file_reasons["variant_mismatch_not_explicit_0_or_1"] += 1
        if not row["reviewer"] or assisted(row["reviewer"]):
            file_reasons["named_human_reviewer_missing_or_assisted"] += 1
        if row["review_status"] != "confirmed":
            file_reasons["review_status_not_confirmed"] += 1
        if row["confirmation_basis"] != "independent_human_review":
            file_reasons["confirmation_basis_not_independent_human_review"] += 1
        if not valid_utc(row["reviewed_at_utc"]):
            file_reasons["reviewed_at_utc_invalid"] += 1
        if row["label"] == "1":
            group_id = row["canonical_group_id"]
            by_group[group_id].append(row)
            if a:
                owners[a].add(group_id)
            if b:
                owners[b].add(group_id)
        elif row["label"] == "0" and row["canonical_group_id"]:
            file_reasons["negative_pair_assigned_positive_group"] += 1

    diagnostics, surviving = [], []
    group_reasons = Counter()
    for group_id, items in sorted(by_group.items()):
        members = sorted({item[field] for item in items for field in ("listing_id_a", "listing_id_b") if item[field]})
        member_set, reasons, pair_details = set(members), set(), []
        if not group_id:
            reasons.add("missing_canonical_group_id")
        if len(members) < 2:
            reasons.add("fewer_than_two_distinct_members")
        if any(len(owners[member]) > 1 for member in members):
            reasons.add("overlapping_positive_group_membership")
        if any(not item["listing_id_a"] or not item["listing_id_b"] or item["listing_id_a"] == item["listing_id_b"] for item in items):
            reasons.add("pair_must_contain_two_distinct_listings")
        if any(len(pair_rows[_pair(item["listing_id_a"], item["listing_id_b"])]) > 1
               for item in items if item["listing_id_a"] and item["listing_id_b"]):
            reasons.add("duplicate_or_contradictory_pair")
        if any(item["variant_mismatch"] != "0" for item in items):
            reasons.add("positive_variant_mismatch_declaration_invalid")
        if any(not item["reviewer"] or assisted(item["reviewer"]) for item in items):
            reasons.add("named_human_reviewer_missing_or_assisted")
        if any(item["review_status"] != "confirmed" for item in items):
            reasons.add("review_status_not_confirmed")
        if any(item["confirmation_basis"] != "independent_human_review" for item in items):
            reasons.add("confirmation_basis_not_independent_human_review")
        if any(not valid_utc(item["reviewed_at_utc"]) for item in items):
            reasons.add("reviewed_at_utc_invalid")

        for item in items:
            a, b = item["listing_id_a"], item["listing_id_b"]
            pair_detail = {"listing_ids": [a, b]}
            ineligible = [member for member in (a, b) if member not in snapshot["eligible"]]
            if ineligible:
                reasons.add("ineligible_member")
                pair_detail["ineligible_members"] = []
                for member in ineligible:
                    scoped_row = snapshot["scoped"].get(member, {})
                    pair_detail["ineligible_members"].append({
                        "listing_id": member,
                        "scope_reason": scoped_row.get("scope_reason", "") or scoped_row.get("scope_status", "") or "listing_not_in_scoped_export",
                        "quarantine_reason": snapshot["quality"].get(member, {}).get("quarantine_reason", ""),
                    })
            if a in snapshot["eligible"] and b in snapshot["eligible"]:
                if snapshot["eligible"][a]["retailer_id"] == snapshot["eligible"][b]["retailer_id"]:
                    reasons.add("positive_edge_must_span_distinct_retailers")
            pair_details.append(pair_detail)

        internal_negative_pairs = [[item["listing_id_a"], item["listing_id_b"]] for item in negatives
                                   if item["listing_id_a"] in member_set and item["listing_id_b"] in member_set]
        if internal_negative_pairs:
            reasons.add("negative_edge_inside_positive_membership")

        keys, retailers, priced_retailers, usable_retailers = set(), set(), set(), set()
        all_eligible = bool(members) and all(member in snapshot["eligible"] for member in members)
        if not all_eligible:
            reasons.add("identity_and_offer_checks_incomplete_due_to_ineligible_member")
        elif members:
            keys = {exact_key(snapshot["eligible"][member]) for member in members}
            if len(keys) != 1 or not all(next(iter(keys))):
                reasons.add("incoherent_or_incomplete_exact_identity")
            retailers = {snapshot["eligible"][member]["retailer_id"] for member in members}
            if len(retailers) < 2:
                reasons.add("fewer_than_two_distinct_retailers")
            adjacency = defaultdict(set)
            for item in items:
                a, b = item["listing_id_a"], item["listing_id_b"]
                if a in member_set and b in member_set and a != b:
                    adjacency[a].add(b)
                    adjacency[b].add(a)
            reached, pending = set(), [members[0]]
            while pending:
                member = pending.pop()
                if member not in reached:
                    reached.add(member)
                    pending.extend(adjacency[member] - reached)
            if reached != member_set:
                reasons.add("disconnected_positive_edges")
            for a, b in combinations(members, 2):
                _, flags = comparison(snapshot["eligible"][a], snapshot["eligible"][b])
                blocked = _blocking(flags)
                pair_details.append({"within_group_pair": [a, b], "blocking_flags": blocked})
                if blocked:
                    reasons.add("within_group_variant_conflict")
            priced_retailers = {snapshot["eligible"][m]["retailer_id"] for m in members if m in snapshot["priced_ids"]}
            usable_retailers = {snapshot["eligible"][m]["retailer_id"] for m in members if m in snapshot["usable_ids"]}

        group_reasons.update(reasons)
        result = {
            "canonical_group_id": group_id,
            "listing_ids": members,
            "normalized_identity": list(next(iter(keys))) if len(keys) == 1 and all(next(iter(keys))) else None,
            "retailer_ids": sorted(retailers) if all_eligible else None,
            "priced_retailer_count": len(priced_retailers) if all_eligible else None,
            "usable_retailer_count": len(usable_retailers) if all_eligible else None,
            "reviewer_rows": sorted({item["reviewer"] or "<blank>" for item in items}),
            "assistant_or_automated_reviewer_rows": sum(bool(assisted(item["reviewer"])) for item in items),
            "internal_negative_pairs": internal_negative_pairs,
            "pair_diagnostics": pair_details,
            "rejection_reasons": sorted(reasons),
            "individually_structural_survivor": not reasons,
        }
        diagnostics.append(result)
        if not reasons:
            surviving.append(result)

    identity_sets = {"strict": set(), "priced": set(), "loose": set()}
    for group in surviving:
        key = tuple(group["normalized_identity"])
        identity_sets["loose"].add(key)
        if group["priced_retailer_count"] >= 2:
            identity_sets["priced"].add(key)
        if group["usable_retailer_count"] >= 2:
            identity_sets["strict"].add(key)
    surviving_groups = [{"canonical_group_id": g["canonical_group_id"], "listing_ids": g["listing_ids"]} for g in surviving]
    return {
        "path": str(path), "sha256": file_hash(path), "full_file_gate": full_gate,
        "full_file_error": full_error, "gate_passing_groups": accepted, "full_file_gate_detail": gate,
        "positive_rows": len(positives), "negative_rows": len(negatives),
        "positive_group_ids": len(by_group), "individually_structural_groups": len(surviving),
        "individually_structural_unique_identities": len(identity_sets["loose"]),
        "individually_structural_coverage": {name: len(keys) for name, keys in identity_sets.items()},
        "group_rejection_reason_counts": dict(sorted(group_reasons.items())),
        "file_row_rejection_reason_counts": dict(sorted(file_reasons.items())),
        "reviewer_row_counts": dict(sorted(reviewer_counts.items())),
        "assistant_or_automated_reviewer_row_count": assisted_count,
        "group_diagnostics": diagnostics,
        "diagnostic_agrees_with_full_gate_on_pass": full_gate != "PASS" or len(surviving_groups) == accepted,
    }


def _review_candidate(parent, accepted_for_key):
    if accepted_for_key:
        return None
    if parent["clean"]:
        members = parent["members"]
        if len({parent["retailer_by_member"][m] for m in members if m in parent["usable_members"]}) < 2:
            return None
        policy = "clean_parent_all_pairs_checked"
    else:
        if not parent["existence_strict"]:
            return None
        strict_cliques = [c for c in parent["maximal_clean_subgroups"]
                          if len({parent["retailer_by_member"][m] for m in c if m in parent["usable_members"]}) >= 2]
        if not strict_cliques:
            return None
        selected = select_review_subgroup(strict_cliques, parent["retailer_by_member"],
                                          parent["priced_members"], parent["usable_members"])
        members = selected["recommended_members"]
        policy = "human_review_required_existence_subgroup_candidate"
    return {"parent": parent, "members": tuple(members), "policy": policy}


def _spanning_for_candidate(candidate):
    parent = candidate["parent"]
    return minimum_cross_retailer_spanning_edges(
        candidate["members"], parent["retailer_by_member"], parent["clean_pairs"]
    )


def _build_snapshot_artifacts(snapshot, accepted_by_key, evidence):
    identity_rows, conflict_rows, candidates = [], [], []
    for key, parent in sorted(snapshot["parents"].items()):
        accepted = accepted_by_key.get(key, [])
        accepted_strict = [g for g in accepted if g["coverage_status"] == "strict"]
        accepted_priced = [g for g in accepted if g["coverage_status"] == "priced_not_strict"]
        if accepted:
            status = "already_gate_passing_strict" if accepted_strict else (
                "already_gate_passing_priced_but_not_strict" if accepted_priced else "already_gate_passing_identity_only"
            )
            subgroup = list(accepted[0]["listing_ids"])
            subgroup_policy = "existing_gate_passing_membership"
        else:
            subgroup = list(parent["recommended_members"])
            subgroup_policy = "candidate_only_human_selection_required"
            if parent["clean"] and parent["tie_selected_strict"]:
                status = "fresh_review_needed_clean_strict"
            elif not parent["clean"] and parent["existence_strict"]:
                status = "fresh_review_needed_salvage_strict_subgroup"
            elif parent["clean"] and parent["tie_selected_priced"]:
                status = "fresh_review_needed_priced_but_not_strict"
            elif parent["existence_identity"]:
                status = "identity_only_or_conflict_review_required"
            else:
                status = "blocked_no_clean_cross_retailer_subgroup"
        excluded = sorted(set(parent["members"]) - set(subgroup))
        offers_json = compact([_member_offer(m, snapshot["eligible"], snapshot["primary"], snapshot["quality"])
                               for m in parent["members"]])
        conflicts = parent["conflict_pairs"]
        identity_rows.append({
            "snapshot": snapshot["name"], "provisional_group_id": parent["provisional_group_id"],
            "normalized_brand": key[0], "normalized_category": key[1], "full_normalized_reference": key[2],
            "status": status, "gate_passing_canonical_group_ids_json": compact([g["canonical_group_id"] for g in accepted]),
            "parent_members_json": compact(parent["members"]), "subgroup_members_json": compact(subgroup),
            "excluded_members_json": compact(excluded), "subgroup_selection_policy": subgroup_policy,
            "tie_selected_members_json": compact(parent["tie_selected_members"]),
            "recommended_members_json": compact(parent["recommended_members"]),
            "maximal_clean_subgroups_json": compact(parent["maximal_clean_subgroups"]),
            "retailer_ids_json": compact(parent["retailer_ids"]),
            "priced_retailer_ids_json": compact(parent["priced_retailers"]),
            "usable_retailer_ids_json": compact(parent["usable_retailers"]),
            "clean_parent": parent["clean"], "existence_identity": parent["existence_identity"],
            "existence_priced": parent["existence_priced"], "existence_strict": parent["existence_strict"],
            "tie_selected_identity": parent["tie_selected_identity"], "tie_selected_priced": parent["tie_selected_priced"],
            "tie_selected_strict": parent["tie_selected_strict"],
            "blocking_flags_json": compact(parent["blocking_flags"]),
            "conflicting_pairs_json": compact(parent["conflict_pairs"]),
            "all_member_offer_evidence_json": offers_json,
            "interpretation": "Structural proposal only. Independent human review must inspect original evidence and justify exclusions. No canonical assignment was created.",
        })
        for pair in conflicts:
            a, b = pair["listing_id_a"], pair["listing_id_b"]
            row = pair_row(snapshot["eligible"][a], snapshot["eligible"][b], parent["provisional_group_id"],
                           "ceiling_audit_conflicting_parent", evidence)
            conflict_rows.append({"snapshot": snapshot["name"], **row,
                                  "blocking_flags": "|".join(pair["blocking_flags"]),
                                  "parent_members_json": compact(parent["members"]),
                                  "exclusion_required_for_clique": True})
        candidate = _review_candidate(parent, accepted)
        if candidate:
            candidate["snapshot"] = snapshot
            candidate["spanning_edges"] = _spanning_for_candidate(candidate)
            candidates.append(candidate)
    candidates.sort(key=lambda candidate: (not candidate["parent"]["clean"], candidate["parent"]["key"]))
    return identity_rows, conflict_rows, candidates


def _review_rows(candidates, evidence_by_snapshot):
    rows, spanning = [], []
    for candidate in candidates:
        snapshot = candidate["snapshot"]
        parent = candidate["parent"]
        chosen = set(candidate["members"])
        excluded = sorted(set(parent["members"]) - chosen)
        spanning_pairs = set(candidate["spanning_edges"])
        conflict_json = compact(parent["conflict_pairs"])
        for a, b in combinations(sorted(chosen), 2):
            if parent["retailer_by_member"][a] == parent["retailer_by_member"][b]:
                continue
            row = pair_row(snapshot["eligible"][a], snapshot["eligible"][b],
                           parent["provisional_group_id"], "offline_ceiling_gap_audit_unconfirmed",
                           evidence_by_snapshot[snapshot["name"]])
            row.update({
                "parent_provisional_group_id": parent["provisional_group_id"],
                "proposed_subgroup_members_json": compact(candidate["members"]),
                "excluded_members_json": compact(excluded),
                "subgroup_selection_policy": candidate["policy"],
                "spanning_edge": _pair(a, b) in spanning_pairs,
                "all_pairs_review_required": True,
                "parent_conflicting_pairs_json": conflict_json,
                "parent_blocking_flags_json": compact(parent["blocking_flags"]),
                "current_primary_offer_a_json": compact(_member_offer(a, snapshot["eligible"], snapshot["primary"], snapshot["quality"])),
                "current_primary_offer_b_json": compact(_member_offer(b, snapshot["eligible"], snapshot["primary"], snapshot["quality"])),
            })
            if any(row.get(field, "") for field in ANNOTATION_FIELDS):
                raise ValueError("offline review rows must keep every annotation field blank")
            rows.append(row)
            if _pair(a, b) in spanning_pairs:
                spanning.append(row)
    return rows, spanning


def _proposal_audit(sheet_path, proposals_path, snapshots):
    sheet = read_csv(sheet_path, ("listing_id_a", "listing_id_b"))
    proposals = read_csv(proposals_path, ("listing_id_a", "listing_id_b", "label", "review_bucket"))
    sheet_pairs = {_pair(r["listing_id_a"], r["listing_id_b"]) for r in sheet}
    positive_exact = {_pair(r["listing_id_a"], r["listing_id_b"]) for r in proposals
                      if r["label"] == "positive" and r["review_bucket"] == "exact_reference"}
    rows, counts = [], {}
    for snapshot in snapshots:
        per, retained_keys, outside_retained_keys = Counter(), set(), set()
        for source in sheet:
            a, b = source["listing_id_a"], source["listing_id_b"]
            pair = _pair(a, b)
            member_dispositions = []
            for member in (a, b):
                if member in snapshot["eligible"]:
                    member_dispositions.append({"listing_id": member, "status": "eligible"})
                else:
                    scoped_row = snapshot["scoped"].get(member, {})
                    member_dispositions.append({
                        "listing_id": member,
                        "status": "ineligible_scoped_member" if member in snapshot["scoped"] else "not_in_scoped_export",
                        "scope_status": scoped_row.get("scope_status", ""),
                        "scope_reason": scoped_row.get("scope_reason", ""),
                        "quarantine_reason": snapshot["quality"].get(member, {}).get("quarantine_reason", ""),
                    })
            result, parent_id, key_json, flags = "member_not_eligible", "", "", []
            if a in snapshot["eligible"] and b in snapshot["eligible"]:
                ka, kb = exact_key(snapshot["eligible"][a]), exact_key(snapshot["eligible"][b])
                retailers_differ = snapshot["eligible"][a]["retailer_id"] != snapshot["eligible"][b]["retailer_id"]
                if ka == kb and all(ka):
                    parent = snapshot["parents"].get(ka)
                    key_json = compact(ka)
                    if parent:
                        retained_keys.add(ka)
                        parent_id = parent["provisional_group_id"]
                        _, flags = comparison(snapshot["eligible"][a], snapshot["eligible"][b])
                        if not retailers_differ:
                            result = "same_key_same_retailer_pair"
                        elif pair_is_clean(flags):
                            result = "eligible_same_retained_identity_compatible_pair"
                        else:
                            result = "eligible_same_retained_identity_conflicting_pair"
                    else:
                        outside_retained_keys.add(ka)
                        result = "eligible_same_complete_key_not_retained"
                else:
                    result = "eligible_different_or_incomplete_exact_identity"
            per[result] += 1
            rows.append({
                "listing_id_a": a, "listing_id_b": b, "snapshot": snapshot["name"],
                "result": result, "provisional_group_id": parent_id,
                "normalized_identity_json": key_json,
                "member_dispositions_json": compact(member_dispositions),
                "pair_blocking_flags_json": compact(_blocking(flags)),
                "assistant_positive_exact_reference_proposal": pair in positive_exact,
                "independent_confirmation": False,
            })
        counts[snapshot["name"]] = {
            **dict(per),
            "distinct_retained_same_key_identities": len(retained_keys),
            "distinct_same_key_identities_outside_retained_funnel": len(outside_retained_keys),
            "incremental_retained_identities": 0,
        }
    return rows, {
        "assistant_batch_pair_rows": len(proposals),
        "sheet_pairs": len(sheet_pairs),
        "assistant_positive_exact_reference_pairs": len(positive_exact),
        "pair_sets_equal": sheet_pairs == positive_exact,
        "sheet_pairs_missing_from_positive_exact_proposals": sorted(sheet_pairs - positive_exact),
        "positive_exact_proposals_missing_from_sheet": sorted(positive_exact - sheet_pairs),
        "run13": counts.get("run13", {}),
        "run14_recovered": counts.get("run14_recovered", {}),
        "incremental_identities": 0,
        "interpretation": "Assistant-generated review proposals only. Pair counts do not add confirmed products.",
    }


def _gap_queue_reconciliation(path, snapshot, accepted_by_key, review_candidates):
    product_path, review_path = path / "products.csv", path / "human_review.csv"
    products = read_csv(product_path, ("provisional_group_id", "normalized_brand", "normalized_category", "full_normalized_reference"))
    reviews = read_csv(review_path, ("provisional_group_id", "listing_id_a", "listing_id_b"))
    pair_members = defaultdict(set)
    for row in reviews:
        pair_members[row["provisional_group_id"]].update((row["listing_id_a"], row["listing_id_b"]))
    candidate_by_key = {item["parent"]["key"]: item for item in review_candidates}
    rows, composition = [], Counter()
    queue_keys = set()
    for product in products:
        key = (product["normalized_brand"], product["normalized_category"], product["full_normalized_reference"])
        queue_id = product["provisional_group_id"]
        if key in queue_keys:
            raise ValueError(f"duplicate normalized identity in existing gap queue: {key!r}")
        queue_keys.add(key)
        if queue_id != group_id_for(key):
            raise ValueError(f"gap queue provisional ID disagrees with normalized identity: {queue_id}")
        members = pair_members[queue_id]
        parent = snapshot["parents"].get(key)
        accepted = accepted_by_key.get(key, [])
        candidate = candidate_by_key.get(key)
        if accepted:
            status = "already_gate_passing_identity_expanded_membership"
            accepted_members = set(accepted[0]["listing_ids"])
            expanded = members != accepted_members
        elif candidate and candidate["parent"]["clean"]:
            status = "fresh_clean_strict_review_candidate"
            accepted_members, expanded = set(), False
        elif candidate:
            status = "fresh_salvage_strict_subgroup_review_candidate"
            accepted_members, expanded = set(), False
        else:
            status = "no_clean_strict_candidate_on_run13"
            accepted_members, expanded = set(), False
        composition[status] += 1
        parent_members = set(parent["members"]) if parent else set()
        rows.append({
            "queue_provisional_group_id": queue_id,
            "normalized_brand": key[0], "normalized_category": key[1],
            "full_normalized_reference": key[2], "status": status,
            "queue_member_ids_json": compact(sorted(members)),
            "retained_parent_member_ids_json": compact(sorted(parent_members)),
            "queue_member_set_matches_retained_parent": bool(parent) and members == parent_members,
            "gate_passing_canonical_group_ids_json": compact([g["canonical_group_id"] for g in accepted]),
            "accepted_membership_ids_json": compact(sorted(accepted_members)),
            "queue_membership_expands_accepted_group": expanded,
            "fresh_review_subgroup_ids_json": compact(candidate["members"] if candidate else []),
            "fresh_review_excluded_member_ids_json": compact(sorted(parent_members - set(candidate["members"])) if candidate else []),
            "parent_conflicting_pairs_json": compact(parent["conflict_pairs"] if parent else []),
        })
    return rows, {
        "queue_products": len(products),
        "queue_pairs": len(reviews),
        "composition": dict(composition),
        "distinct_normalized_identities": len(queue_keys),
    }


def _write_json(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, ensure_ascii=False, sort_keys=True)
        stream.write("\n")


def _write_csv(path, rows, fields):
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(fields), extrasaction="ignore", restval="")
        writer.writeheader()
        writer.writerows(rows)


def _annotation_paths(root):
    return [
        root / "paires_confirmees.csv",
        root / "data/processed/matching_review_needed_20261211/confirmed_annotations_merged.csv",
        root / "data/processed/matching_review_needed_20261211/confirmed_annotations_merged_run11_fullsign.csv",
        root / "data/processed/matching_review_needed_20261211/confirmed_annotations_merged_run14_v2.csv",
    ]


def _build_report(summary):
    r13, r14 = summary["snapshots"]["run13"], summary["snapshots"]["run14_recovered"]
    c13, c14 = r13["coverage"], r14["coverage"]
    proposals = summary["proposal_reconciliation"]
    queue = summary["existing_gap_queue"]
    workload = summary["review_workload"]
    acquisition = summary["acquisition"]
    annotation_rows = []
    for snapshot_name, diagnostics in summary["annotation_summary"].items():
        for item in diagnostics:
            error = (item.get("full_file_error") or "").replace("|", "\\|").replace("\n", " ")
            reasons = ", ".join(item.get("group_rejection_reason_counts", {}).keys()) or "none recorded"
            annotation_rows.append(
                f"| {snapshot_name} | `{Path(item['path']).name}` | {item['full_file_gate']} | "
                f"{item['gate_passing_groups']} | {item['individually_structural_groups']} | "
                f"{item['individually_structural_coverage']['strict']} | {reasons} | {error} |"
            )
    queue_counts = queue["composition"]
    run13_gate = c13["accepted_gate_passing"]
    r13_pairs = proposals["run13"]
    r14_pairs = proposals["run14_recovered"]
    retained13_pairs = r13_pairs.get("eligible_same_retained_identity_compatible_pair", 0) + r13_pairs.get("eligible_same_retained_identity_conflicting_pair", 0)
    retained14_pairs = r14_pairs.get("eligible_same_retained_identity_compatible_pair", 0) + r14_pairs.get("eligible_same_retained_identity_conflicting_pair", 0)
    return f"""# Feasibility of 500 independently reviewed cross-retailer products

Generated on 2026-12-15 from retained offline evidence. No collection, canonical assignments, model changes, label promotion or application configuration changes were made.

## Decision

The headline run13 snapshot has {run13_gate['strict']} structurally gate-passing strict identity declarations. The historical gate checks explicit declarations and coherent pair memberships. It cannot authenticate reviewer independence. After preserving existing memberships, the strict structural opportunity is {c13['accepted_membership_preserving_ceiling_tie_selected']} under the historical deterministic subgroup tie-break and {c13['accepted_membership_preserving_ceiling_existence']} when any qualifying compatible subgroup is allowed. The fresh strict review queue contains {c13['fresh_strict_opportunities_tie_selected']} to {c13['fresh_strict_opportunities_existence']} identities.

Even universal independent acceptance of every qualifying current strict opportunity leaves a gap of {acquisition['additional_strict_identities_after_run13_ceiling']} distinct identities to reach 500. The current retained evidence cannot supply 500 strict independently reviewed products.

The shortest data route is a new positive-priced, available offer from a distinct permitted retailer for an existing usable single-retailer identity, followed by independent human review. Run13 has {acquisition['usable_single_retailer_identity_pool']} such identities. At perfect qualifying yield, {acquisition['minimum_new_qualifying_retailer_offers_at_100_percent_yield']} new offers are the lower bound for the strict gap. Wholly new identities require at least {acquisition['wholly_new_identity_minimum_offers']} offers. These are conditional lower bounds, not forecasts.

## Snapshot ceilings

Run13 remains the headline snapshot and application default. Recovered run14 is a separate historical comparison because its dated export matches the recovered SQLite bytes. The working run14 database is not paired with that export.

Strict requires at least two distinct retailers with positively priced, available offers. Priced requires two retailers with positive prices regardless of availability. Loose requires two retailers regardless of price or availability. Count at most one product per complete normalized brand, category and reference identity.

| Snapshot | Eligible listings | Retained groups | Clean | Contradictory | Clean strict | Raw strict tie–existence | Preserved strict tie–existence | Fresh strict tie–existence | Raw priced tie–existence | Loose ceiling |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Run13 headline | {r13['funnel']['eligible_listings']} | {r13['funnel']['retained_multiretailer_groups']} | {c13['clean_groups']} | {c13['contradictory_groups']} | {c13['clean_strict']} | {c13['strict_ceiling']['tie_selected']}–{c13['strict_ceiling']['existence']} | {c13['accepted_membership_preserving_ceiling_tie_selected']}–{c13['accepted_membership_preserving_ceiling_existence']} | {c13['fresh_strict_opportunities_tie_selected']}–{c13['fresh_strict_opportunities_existence']} | {c13['priced_ceiling']['tie_selected']}–{c13['priced_ceiling']['existence']} | {c13['loose_ceiling']['existence']} |
| Run14 recovered | {r14['funnel']['eligible_listings']} | {r14['funnel']['retained_multiretailer_groups']} | {c14['clean_groups']} | {c14['contradictory_groups']} | {c14['clean_strict']} | {c14['strict_ceiling']['tie_selected']}–{c14['strict_ceiling']['existence']} | {c14['accepted_membership_preserving_ceiling_tie_selected']}–{c14['accepted_membership_preserving_ceiling_existence']} | {c14['fresh_strict_opportunities_tie_selected']}–{c14['fresh_strict_opportunities_existence']} | {c14['priced_ceiling']['tie_selected']}–{c14['priced_ceiling']['existence']} | {c14['loose_ceiling']['existence']} |

The historical tie policy chooses the largest all-pairs-compatible subgroup, then the lexicographically smallest listing-ID tuple. The existence bound counts an identity if any compatible subgroup meets the coverage rule. Run13 has 23 versus 29 strict salvage parents, producing 218–224 raw strict candidates. Once accepted memberships are preserved, the total is 221–224. Three accepted strict salvage identities are among six tie-policy misses. Recovered run14 has 16–20 strict salvage parents and a raw ceiling of 179–183. Connectedness alone is insufficient. Same-retailer duplicate listings also undergo all-pairs checks.

Run13 has raw priced ceilings of 220–226 and a loose identity ceiling of 372. The clean strict count is 195. Recovered run14 has 163 clean strict identities, 32 fewer than run13, and 37 fewer retained multi-retailer groups. This comparison does not establish a cause for the decline.

## Historical annotation evidence

Full-file structural outcomes and individual-group diagnostics are separate. Individual survivors from a rejected file are not added to accepted coverage.

| Snapshot | File | Full-file gate | Passing groups | Individual survivors | Strict survivors | Rejection reasons | Full-file detail |
|---|---|---|---:|---:|---:|---|---|
{chr(10).join(annotation_rows)}

Maryam EL HAJJY's December 5 file contains 125 declared products and 170 positive pairs. Its run13 full-file gate fails on finish contradictions in four groups. The merged run13 file has 121 structurally passing identities, 120 strict and one priced but not strict. It contains 154 positive and 207 negative rows. The positives are Maryam's declarations. The 207 negatives are assistant-assisted and are not independent gold.

The accepted strict set includes 107 clean-parent identities and 13 compatible strict subgroups inside contradictory parents. Candy dishwasher `CAN-cf3e9l0b` is priced at two retailers but Electromall availability is unknown, so it counts as priced and loose, not strict. A gate pass validates submitted structure and declarations. It does not authenticate reviewer independence.

The larger run11 and run14 signed files fail their full-file gates on ineligible pair members. Their 228 and 227 individual survivors are diagnostics only. Earlier run11 arithmetic that adds 440 signed groups to 90 unrepresented buckets is invalid. Those buckets use a different historical scope, none is completely clean, and only 50 have a clean cross-retailer subgroup.

## Assistant proposals and prior gap queue

The assistant batch contains 23,519 pair proposals, including 652 positive exact-reference pairs. The unordered pair set was checked against the 652-row exact-reference sheet and equality is `{proposals['pair_sets_equal']}`. Run13 has {retained13_pairs} eligible same-key cross-retailer proposal pairs over {r13_pairs.get('distinct_retained_same_key_identities', 0)} identities already in the retained funnel. Recovered run14 has {retained14_pairs} such pairs over {r14_pairs.get('distinct_retained_same_key_identities', 0)} existing identities. The remaining 11 run13 and 124 run14 pairs have ineligible members. No IDs are absent from scoped listings. The proposals add zero retained identities and zero independent confirmations. Assistant labels are never treated as gold or as leakage-safe evaluation labels.

The prior run13 queue has {queue['queue_products']} identity rows and {queue['queue_pairs']} pairs.

| Queue disposition | Identities |
|---|---:|
| Already represented with expanded membership | {queue_counts.get('already_gate_passing_identity_expanded_membership', 0)} |
| Fresh clean strict review candidates | {queue_counts.get('fresh_clean_strict_review_candidate', 0)} |
| Fresh strict compatible salvage candidates | {queue_counts.get('fresh_salvage_strict_subgroup_review_candidate', 0)} |
| No clean strict candidate | {queue_counts.get('no_clean_strict_candidate_on_run13', 0)} |

The 186 queue rows do not represent 186 new products. The fresh candidate set contains 88 clean and 16 salvage identities. Salvage reviewers must inspect parent evidence and justify exclusions. Memberships and conflicts are preserved in the reconciliation and identity tables.

## Review workload and acquisition scenarios

The fresh identity map contains {workload['unresolved_strict_identities']} strict candidates, split into {workload['clean_unresolved_identities']} clean and {workload['salvage_unresolved_identities']} salvage. Exhaustive inspection has {workload['exhaustive_cross_retailer_pairs']} cross-retailer pair rows. The minimum connected positive-edge subset has {workload['minimum_spanning_positive_edges']} pairs. Reviewers still need to inspect all pairs for variant conflicts, price, availability and exclusion evidence. All eight annotation fields are blank in both review CSVs.

| Conditional qualifying yield | Offers for the {acquisition['additional_strict_identities_after_run13_ceiling']}-identity strict gap |
|---:|---:|
| 100% | {acquisition['yield_scenarios']['100']} |
| 80% | {acquisition['yield_scenarios']['80']} |
| 60% | {acquisition['yield_scenarios']['60']} |
| 50% | {acquisition['yield_scenarios']['50']} |

Each acquired offer must come from a distinct permitted retailer, have a current positive price and available status, preserve a complete coherent identity, pass quality and variant checks, and receive independent review. No current finding establishes any yield rate. Quarantined offers, assistant proposals, unchanged references and timestamp backfills contribute nothing.

## Integrity, scope and deadlines

The dated run14 export matches recovered SQLite SHA256 `{r14['db_hash']}` from Git commit `18c3afdb8057f2951633743ee960b7c2924962e4`. Working run14 SHA256 `dd70efe4fd93d5f25c2a5ac1d7123ec7bac840fef1ccd155a1a283ef79953a62` has 333 additional December 14 observations and 14 collection runs. Unchanged latest accepted fields do not resolve the byte-level snapshot mismatch.

Checkpoint 1 is preserved as an interim record. Its provisional fresh-salvage arithmetic and run14 presentation are superseded by identity-set intersections and the recovered run14 results here. The December 17 freeze and December 18 submission deadline remain in force. Moroccan 15-day price prediction remains blocked by zero supported outcomes. International replay is separate.

SQLite is read-only. The audit validates database, catalog, primary-offer and overlap hashes, and refuses an existing output directory. It creates no assignments, confirmations, evaluation folds or application defaults. The review tables are offline preparation only.

## Reproduction

From the project root, activate the existing Python 3.12 environment and pass the already recovered run14 database path.

```bash
source .venv/bin/activate
PYTHONPATH=. python -u scripts/audit_product_ceiling.py \\
  --run14-db /tmp/run14_recovered_18c3afd.sqlite \\
  --output-dir data/processed/feasibility_500_audit_20261215/final
```

The accompanying files contain machine-readable counts, all historical annotation diagnostics, the combined identity and conflict evidence, blank review queues, proposal reconciliation and usable single-retailer acquisition candidates.
"""


def run_audit(args):
    root = Path(args.project_root).resolve()
    out = args.output_dir.resolve()
    if out.exists():
        raise FileExistsError(f"refusing to reuse existing output path: {out}")
    print("Loading and validating coherent read-only snapshots", flush=True)
    snapshots = [
        _load_snapshot("run13", (root / args.run13_db).resolve(),
                       (root / args.run13_catalog).resolve(), (root / args.run13_overlap).resolve()),
        _load_snapshot("run14_recovered", Path(args.run14_db).resolve(),
                       (root / args.run14_catalog).resolve(), (root / args.run14_overlap).resolve()),
    ]
    annotation_files = _annotation_paths(root)
    missing_annotations = [path for path in annotation_files if not path.is_file()]
    if missing_annotations:
        raise FileNotFoundError(f"required historical annotation files are missing: {missing_annotations}")
    annotations, gate_summaries = {}, {}
    for snapshot in snapshots:
        print(f"Running full-file annotation gates for {snapshot['name']}", flush=True)
        diagnostics = [_annotation_diagnostic(path, snapshot) for path in annotation_files]
        annotations[snapshot["name"]] = diagnostics
        count, gate, by_key, coverage = _accepted_groups(diagnostics[1], snapshot)
        snapshot["accepted_by_key"] = by_key
        snapshot["accepted_coverage"] = coverage
        gate_summaries[snapshot["name"]] = coverage
    evidence_by_snapshot = {}
    identities, conflicts, review_candidates = [], [], []
    snapshot_metrics = {}
    for snapshot in snapshots:
        evidence, _hash_status = raw_evidence(snapshot["observations"], snapshot["eligible"])
        evidence_by_snapshot[snapshot["name"]] = evidence
        identity_rows, conflict_rows, candidates = _build_snapshot_artifacts(
            snapshot, snapshot["accepted_by_key"], evidence
        )
        identities.extend(identity_rows); conflicts.extend(conflict_rows)
        if snapshot["name"] == "run13":
            review_candidates.extend(candidates)
        clean_parents = [p for p in snapshot["parents"].values() if p["clean"]]
        contradictory = [p for p in snapshot["parents"].values() if not p["clean"]]
        clean_strict = sum(p["tie_selected_strict"] for p in clean_parents)
        clean_priced = sum(p["tie_selected_priced"] for p in clean_parents)
        clean_loose = len(clean_parents)
        salvage = {
            "identity": sum(p["existence_identity"] for p in contradictory),
            "priced": sum(p["existence_priced"] for p in contradictory),
            "strict": sum(p["existence_strict"] for p in contradictory),
            "tie_identity": sum(p["tie_selected_identity"] for p in contradictory),
            "tie_priced": sum(p["tie_selected_priced"] for p in contradictory),
            "tie_strict": sum(p["tie_selected_strict"] for p in contradictory),
        }
        accepted = snapshot["accepted_coverage"]
        strict_accepted_keys = {k for k, groups_for_key in snapshot["accepted_by_key"].items()
                                if any(g["coverage_status"] == "strict" for g in groups_for_key)}
        priced_accepted_keys = {k for k, groups_for_key in snapshot["accepted_by_key"].items()
                                if any(g["coverage_status"] in {"strict", "priced_not_strict"} for g in groups_for_key)}
        loose_accepted_keys = set(snapshot["accepted_by_key"])
        clean_strict_keys = {k for k, p in snapshot["parents"].items() if p["clean"] and p["tie_selected_strict"]}
        clean_priced_keys = {k for k, p in snapshot["parents"].items() if p["clean"] and p["tie_selected_priced"]}
        clean_loose_keys = {k for k, p in snapshot["parents"].items() if p["clean"]}
        tie_salvage_strict_keys = {k for k, p in snapshot["parents"].items() if not p["clean"] and p["tie_selected_strict"]}
        exist_salvage_strict_keys = {k for k, p in snapshot["parents"].items() if not p["clean"] and p["existence_strict"]}
        tie_salvage_priced_keys = {k for k, p in snapshot["parents"].items() if not p["clean"] and p["tie_selected_priced"]}
        exist_salvage_priced_keys = {k for k, p in snapshot["parents"].items() if not p["clean"] and p["existence_priced"]}
        exist_salvage_loose_keys = {k for k, p in snapshot["parents"].items() if not p["clean"] and p["existence_identity"]}
        raw_tie_strict_keys = clean_strict_keys | tie_salvage_strict_keys
        raw_exist_strict_keys = clean_strict_keys | exist_salvage_strict_keys
        raw_tie_priced_keys = clean_priced_keys | tie_salvage_priced_keys
        raw_exist_priced_keys = clean_priced_keys | exist_salvage_priced_keys
        raw_exist_loose_keys = clean_loose_keys | exist_salvage_loose_keys
        fresh_clean = len(clean_strict_keys - strict_accepted_keys)
        fresh_salvage_tie = len(tie_salvage_strict_keys - strict_accepted_keys)
        fresh_salvage = len(exist_salvage_strict_keys - strict_accepted_keys)
        clean_accepted_strict = len(clean_strict_keys & strict_accepted_keys)
        salvage_accepted_strict = len(strict_accepted_keys & set(snapshot["parents"]) - clean_strict_keys)
        coverage = {
            "clean_groups": len(clean_parents), "contradictory_groups": len(contradictory),
            "clean_strict": len(clean_strict_keys), "clean_priced": len(clean_priced_keys), "clean_loose": len(clean_loose_keys),
            "salvage": salvage,
            "strict_ceiling": {"tie_selected": len(raw_tie_strict_keys), "existence": len(raw_exist_strict_keys)},
            "priced_ceiling": {"tie_selected": len(raw_tie_priced_keys), "existence": len(raw_exist_priced_keys)},
            "loose_ceiling": {"existence": len(raw_exist_loose_keys)},
            "accepted_gate_passing": accepted,
            "accepted_strict_clean_parent_identities": clean_accepted_strict,
            "accepted_strict_salvage_parent_identities": salvage_accepted_strict,
            "fresh_clean_strict_identities": fresh_clean,
            "fresh_salvage_strict_tie_selected_identities": fresh_salvage_tie,
            "fresh_salvage_strict_existence_identities": fresh_salvage,
            "fresh_strict_opportunities_tie_selected": len(raw_tie_strict_keys - strict_accepted_keys),
            "fresh_strict_opportunities_existence": len(raw_exist_strict_keys - strict_accepted_keys),
            "accepted_membership_preserving_ceiling_tie_selected": len(raw_tie_strict_keys | strict_accepted_keys),
            "accepted_membership_preserving_ceiling_existence": len(raw_exist_strict_keys | strict_accepted_keys),
            "accepted_membership_preserving_priced_tie_selected": len(raw_tie_priced_keys | priced_accepted_keys),
            "accepted_membership_preserving_priced_existence": len(raw_exist_priced_keys | priced_accepted_keys),
            "accepted_membership_preserving_loose_existence": len(raw_exist_loose_keys | loose_accepted_keys),
            "identity_set_counts": {
                "accepted_strict_with_tie_structural_membership": len(strict_accepted_keys & raw_tie_strict_keys),
                "accepted_strict_with_existence_membership": len(strict_accepted_keys & raw_exist_strict_keys),
                "fresh_clean_strict": len(clean_strict_keys - strict_accepted_keys),
                "fresh_salvage_strict_tie_selected": fresh_salvage_tie,
                "fresh_salvage_strict_existence": fresh_salvage,
            },
        }
        block_counts = Counter()
        for p in contradictory:
            block_counts.update(p["blocking_flags"])
        snapshot_metrics[snapshot["name"]] = {
            "db_hash": snapshot["db_hash"], "catalog_summary_hash": snapshot["catalog_hash"]["sha256"] if snapshot["catalog_hash"] else "",
            "overlap_summary_hash": snapshot["overlap_summary_hash"],
            "funnel": snapshot["funnel"],
            "coverage": coverage,
            "parent_blocking_flag_counts_distinct_groups": dict(sorted(block_counts.items())),
            "quality_quarantine_reasons": dict(sorted(Counter(r["quarantine_reason"] for r in snapshot["quality"].values() if r.get("quarantine_reason")).items())),
        }

    proposal_rows, proposal_summary = _proposal_audit(
        root / "data/processed/exact_reference_review_sheet.csv",
        root / "data/processed/assistant_proposals_batch2.csv", snapshots,
    )
    gap_rows, gap_summary = _gap_queue_reconciliation(
        root / "data/processed/overlap_gap_queue_run13_20261215",
        snapshots[0], snapshots[0]["accepted_by_key"], review_candidates,
    )
    review_rows, spanning_rows = _review_rows(review_candidates, evidence_by_snapshot)
    candidate_exhaustive_pairs = len(review_rows)
    min_edges = len(spanning_rows)
    usable_singletons = [row for row in snapshots[0]["singletons"] if row["usable_offer_count"] > 0]
    acquire_gap = max(0, 500 - snapshot_metrics["run13"]["coverage"]["accepted_membership_preserving_ceiling_existence"])
    acquisition = {
        "current_gate_passing_strict_identities": snapshot_metrics["run13"]["coverage"]["accepted_gate_passing"]["strict"],
        "additional_strict_identities_after_run13_ceiling": acquire_gap,
        "usable_single_retailer_identity_pool": len(usable_singletons),
        "minimum_new_qualifying_retailer_offers_at_100_percent_yield": acquire_gap,
        "wholly_new_identity_minimum_offers": 2 * acquire_gap,
        "yield_scenarios": {str(pct): math.ceil(acquire_gap / (pct / 100)) for pct in (100, 80, 60, 50)},
        "assumptions": ["One distinct permitted retailer offer per existing usable singleton can add at most one strict identity.",
                        "Each offer must be positive-priced, available, identity-coherent, within source policy, pass variant checks and receive independent review.",
                        "Yield percentages are conditional scenarios, not forecasts."],
    }
    clean_candidate_count = sum(candidate["parent"]["clean"] for candidate in review_candidates)
    salvage_candidate_count = len(review_candidates) - clean_candidate_count
    summary = {
        "report_type": "offline_structural_feasibility_audit",
        "generated_at": "2026-12-15",
        "interpretation": "No independent confirmations were manufactured. Structural candidates require independent review.",
        "snapshots": snapshot_metrics,
        "annotation_full_file_gate_counts": gate_summaries,
        "annotation_diagnostics": "annotation_diagnostics.json",
        "proposal_reconciliation": proposal_summary,
        "existing_gap_queue": gap_summary,
        "review_workload": {
            "unresolved_strict_identities": len(review_candidates),
            "exhaustive_cross_retailer_pairs": candidate_exhaustive_pairs,
            "minimum_spanning_positive_edges": min_edges,
            "minimum_edges_per_identity": "n-1 edges for n chosen members; all pairwise variants still require inspection",
            "review_rows_all_annotation_fields_blank": all(not any(r.get(f, "") for f in ANNOTATION_FIELDS) for r in review_rows),
            "candidate_status": "unconfirmed structural review opportunities",
        },
        "acquisition": acquisition,
        "provenance": {
            "run13_db": {"path": str(snapshots[0]["db_path"]), "sha256": snapshots[0]["db_hash"]},
            "run14_recovered_db": {"path": str(snapshots[1]["db_path"]), "sha256": snapshots[1]["db_hash"],
                                   "recovered_from_git_commit": "18c3afdb8057f2951633743ee960b7c2924962e4"},
            "assistant_proposal_csv_sha256": file_hash(root / "data/processed/assistant_proposals_batch2.csv"),
            "exact_reference_sheet_sha256": file_hash(root / "data/processed/exact_reference_review_sheet.csv"),
            "read_only_database": True,
        },
    }
    out = args.output_dir.resolve()
    require_fresh_output(out)
    _write_json(out / "summary.json", summary)
    _write_json(out / "annotation_diagnostics.json", annotations)
    identity_fields = tuple(identity_rows[0]) if identity_rows else ("snapshot", "provisional_group_id")
    _write_csv(out / "identity_mapping.csv", identity_rows, identity_fields)
    conflict_fields = tuple(conflicts[0]) if conflicts else ("snapshot", "provisional_group_id")
    _write_csv(out / "conflict_evidence.csv", conflicts, conflict_fields)
    _write_csv(out / "human_review.csv", review_rows, REVIEW_FIELDS)
    _write_csv(out / "human_review_spanning.csv", spanning_rows, REVIEW_FIELDS)
    _write_csv(out / "proposal_pair_audit.csv", proposal_rows, tuple(proposal_rows[0]) if proposal_rows else ("snapshot",))
    _write_csv(out / "acquisition_singletons.csv", snapshots[0]["singletons"], tuple(snapshots[0]["singletons"][0]) if snapshots[0]["singletons"] else ("provisional_group_id",))
    _write_csv(out / "existing_gap_queue_reconciliation.csv", gap_rows, tuple(gap_rows[0]) if gap_rows else ("queue_provisional_group_id",))
    (out / "REPORT.md").open("x", encoding="utf-8").write(_build_report(summary))
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    parser.add_argument("--run13-db", type=Path, default=Path("data/processed/catalog_expanded_run13.sqlite"))
    parser.add_argument("--run13-catalog", type=Path, default=Path("data/processed/run13_catalog"))
    parser.add_argument("--run13-overlap", type=Path, default=Path("data/processed/overlap_coverage_run13_v2_20261215"))
    parser.add_argument("--run14-db", type=Path, default=Path("/tmp/run14_recovered_18c3afd.sqlite"))
    parser.add_argument("--run14-catalog", type=Path, default=Path("data/processed/run14_primary_export_20261215"))
    parser.add_argument("--run14-overlap", type=Path, default=Path("data/processed/overlap_coverage_run14_recovered_v2_20261215"))
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    summary = run_audit(args)
    print(json.dumps({"output_dir": str(args.output_dir.resolve()),
                      "run13_strict_ceiling": summary["snapshots"]["run13"]["coverage"]["strict_ceiling"],
                      "run14_recovered_strict_ceiling": summary["snapshots"]["run14_recovered"]["coverage"]["strict_ceiling"],
                      "unresolved_review_identities": summary["review_workload"]["unresolved_strict_identities"],
                      "new_strict_identities_after_ceiling": summary["acquisition"]["additional_strict_identities_after_run13_ceiling"]},
                     indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
