#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the coverage/omission result.

Re-reads the frozen reference set and raw retrieval log; recomputes denominators,
record IDs/metadata, duplicate merges and baseline/final matches; checks every
eligible omission, supplemental arithmetic, contract aliases/types and hashes.
The result's own record index is evidence to verify, never the source of truth.

Exit 0 = no errors (warnings allowed); 1 = at least one structural error.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run  # noqa: E402


def load(path: Path):
    return json.loads(run.read_text(path))


def file_sha256(path: Path) -> str:
    """Local hash implementation, independent of the engine's provenance helpers."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def reference_sha256(raw_refs) -> str:
    text = json.dumps(raw_refs, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Validate a coverage/omission result.")
    parser.add_argument("--input", default="/input/case.json")
    parser.add_argument("--result", default="/app/output/result.json")
    parser.add_argument("--report", default="")
    args = parser.parse_args(argv)

    case_path, result_path = Path(args.input), Path(args.result)
    errors, warnings = [], []
    if not result_path.exists():
        print(json.dumps({"ok": False, "errors": ["result.json missing"], "warnings": []}))
        return 1
    result = load(result_path)
    if not isinstance(result, dict):
        print(json.dumps({"ok": False, "errors": ["result.json must contain an object"], "warnings": []}))
        return 1
    case = load(case_path) if case_path.exists() else {}
    # 1.2.0 temporarily put unmatchable rows in the legacy missed fields.
    # Accept that explicitly versioned output without weakening current checks.
    transition_eligible_scope = result.get("skill_version") == "1.2.0"

    if result.get("status") not in ("ok", "partial", "empty", "error"):
        errors.append(f"invalid status: {result.get('status')}")
    case_id = "unknown-case"
    if isinstance(case, dict):
        case_id = run.norm_space(run.pick(case, ("case_id", "caseId", "id", "name"))[0]) or "unknown-case"
    if str(result.get("case_id")) != case_id:
        errors.append(f"case_id mismatch: result={result.get('case_id')} case={case_id}")

    raw_refs, _meta = run.extract_reference_source(case if isinstance(case, dict) else {})
    refs = [run.normalize_reference(raw, i) for i, raw in enumerate(raw_refs)]
    refs, duplicate_groups = run.dedup_references(refs) if refs else ([], [])
    unique_ids = [r["ref_id"] for r in refs]
    if len(unique_ids) != len(set(unique_ids)):
        errors.append("duplicate ref_id in the reference set")

    # Rebuild records and the match ladder from raw input, never from the
    # result-provided retrieval index. This rejects invented records/matches.
    units, raw_sources = run.extract_retrieval(case if isinstance(case, dict) else case)
    raw_records = run.build_retrieval_records(units)
    raw_by_id = {r["record_id"]: r for r in raw_records}
    main_units = [u for u in units if u["phase"] == "main"]
    has_supplemental = any(u["phase"] == "supplemental" for u in units)
    expected = {}
    for ref in refs:
        if not ref["included"]:
            baseline_status, baseline_info, baseline_best = "ineligible", {}, None
        elif not ref["matchable"]:
            baseline_status, baseline_info, baseline_best = "unmatchable", {}, None
        else:
            baseline_status, baseline_info, baseline_best = run.match_ref(
                ref, main_units, raw_by_id)
        final_status, final_info = baseline_status, baseline_info
        final_best = baseline_best
        if has_supplemental and baseline_status == "missed":
            final_status, final_info, final_best = run.match_ref(ref, units, raw_by_id)
        expected[ref["ref_id"]] = {
            "baseline_status": baseline_status,
            "baseline_info": baseline_info,
            "baseline_best": baseline_best,
            "status": final_status,
            "info": final_info,
            "best": final_best,
        }
    expected_baseline_hits = {rid for rid, row in expected.items()
                              if row["baseline_status"] == "hit"}
    expected_baseline_missed = {rid for rid, row in expected.items()
                                if row["baseline_status"] == "missed"}
    expected_baseline_eligible_missed = {rid for rid, row in expected.items()
                                         if row["baseline_status"] in ("missed", "unmatchable")}
    expected_hits = {rid for rid, row in expected.items() if row["status"] == "hit"}
    expected_missed = {ref["ref_id"] for ref in refs if ref["included"] and ref["matchable"]
                       and expected[ref["ref_id"]]["status"] == "missed"}
    expected_eligible_missed = {ref["ref_id"] for ref in refs if ref["included"]
                                and expected[ref["ref_id"]]["status"] in ("missed", "unmatchable")}
    expected_resolved = {rid for rid, row in expected.items()
                         if row["baseline_status"] == "missed" and row["status"] == "hit"}

    matchable = [r for r in refs if r["included"] and r["matchable"]]
    eligible = [r for r in refs if r["included"]]
    coverage = result.get("coverage")
    if not isinstance(coverage, dict):
        errors.append("coverage must be an object")
        coverage = {}
    if coverage.get("denominator_matchable") != len(matchable):
        errors.append(f"denominator_matchable={coverage.get('denominator_matchable')} but input has {len(matchable)}")
    if coverage.get("denominator_eligible") != len(eligible):
        errors.append(f"denominator_eligible={coverage.get('denominator_eligible')} but input has {len(eligible)}")
    if coverage.get("denominator_total") != len(refs):
        errors.append(f"denominator_total={coverage.get('denominator_total')} but input has {len(refs)} unique")
    if coverage.get("denominator_retrieval_dependent") is not False:
        errors.append("coverage denominator is marked retrieval-dependent")
    if "reference set" not in (coverage.get("denominator_origin") or "").lower():
        errors.append("coverage denominator origin does not name the frozen reference set")
    if coverage.get("reference_set_sha256") != reference_sha256(raw_refs):
        errors.append("reference_set sha256 does not match the input reference set")

    out_refs = result.get("references")
    if not isinstance(out_refs, list) or any(not isinstance(r, dict) for r in out_refs):
        errors.append("references must be an array of objects")
        out_refs = [r for r in out_refs if isinstance(r, dict)] if isinstance(out_refs, list) else []
    if any(not isinstance(r.get("ref_id"), str) or not r.get("ref_id") for r in out_refs):
        errors.append("references ref_id values must be non-empty strings")
    out_by_id = {r.get("ref_id"): r for r in out_refs if isinstance(r.get("ref_id"), str)}
    if len(out_refs) != len(out_by_id):
        errors.append("duplicate ref_id row in result references")
    if set(out_by_id) != set(unique_ids):
        errors.append(f"reference coverage mismatch: missing={sorted(set(unique_ids) - set(out_by_id))[:8]} extra={sorted(set(out_by_id) - set(unique_ids))[:8]}")

    metadata_fields = (
        "input_id", "title", "abstract", "authors", "first_author", "year", "doi",
        "pmid", "arxiv_id", "venue", "source_db", "ref_source", "included",
        "matchable", "source_ids", "duplicate_count", "source_dbs", "ref_sources",
        "metadata_merged_from", "metadata_variants", "is_retracted",
        "retracted_member_ids", "full_text_available", "publication_status",
        "ineligible_reason",
    )
    info_fields = ("matched_record_ids", "match_method", "match_confidence",
                   "needs_review", "matched_source", "matched_query_id", "metadata_conflicts")
    info_defaults = {"matched_record_ids": [], "match_method": "", "match_confidence": 0.0,
                     "needs_review": False, "matched_source": "", "matched_query_id": "",
                     "metadata_conflicts": []}
    for ref in refs:
        rid = ref["ref_id"]
        actual = out_by_id.get(rid)
        if not isinstance(actual, dict):
            continue
        for field in metadata_fields:
            if field not in actual and result.get("skill_version") != "1.2.1":
                continue  # later diagnostic fields are optional in historical outputs
            if actual.get(field) != ref.get(field):
                errors.append(f"{rid}: {field} differs from raw-input normalisation/dedup")
        expected_row = expected[rid]
        if actual.get("baseline_status") != expected_row["baseline_status"]:
            errors.append(f"{rid}: baseline_status does not match raw-input matching")
        if actual.get("status") != expected_row["status"]:
            errors.append(f"{rid}: status={actual.get('status')} but raw-input matching gives {expected_row['status']}")
        for field in info_fields:
            expected_value = expected_row["info"].get(field, info_defaults[field])
            if actual.get(field, info_defaults[field]) != expected_value:
                errors.append(f"{rid}: {field} does not match raw-input matching")
        if rid in expected_resolved and actual.get("via_supplemental") is not True:
            errors.append(f"{rid}: supplemental resolution is not marked")
        if rid not in expected_resolved and actual.get("via_supplemental") is True:
            errors.append(f"{rid}: incorrectly marked as resolved by supplemental")

    reference_set_out = result.get("reference_set")
    if not isinstance(reference_set_out, dict):
        errors.append("reference_set must be an object")
        reference_set_out = {}
    if result.get("skill_version") in ("1.2.0", "1.2.1"):
        duplicate_groups_match = reference_set_out.get("duplicate_groups") == duplicate_groups
    else:
        group_fields = ["ref_id", "member_ids", "reason"]
        if result.get("skill_version") != "1.0.0":
            group_fields += ["retracted", "retracted_member_ids", "member_flags"]
        actual_groups = reference_set_out.get("duplicate_groups")
        actual_groups = actual_groups if isinstance(actual_groups, list) else []
        duplicate_groups_match = (
            [{key: group.get(key) for key in group_fields} for group in actual_groups
             if isinstance(group, dict)] ==
            [{key: group.get(key) for key in group_fields} for group in duplicate_groups]
            and len(actual_groups) == len(duplicate_groups))
    if not duplicate_groups_match:
        errors.append("reference_set.duplicate_groups differs from raw-input dedup/metadata merge")
    for field, expected_value in (("total_raw", len(raw_refs)), ("unique", len(refs)),
                                  ("duplicates", len(raw_refs) - len(refs)),
                                  ("eligible", len(eligible)), ("matchable", len(matchable))):
        if reference_set_out.get(field) != expected_value:
            errors.append(f"reference_set.{field} differs from raw input")
    if reference_set_out.get("sha256") != reference_sha256(raw_refs):
        errors.append("reference_set.sha256 differs from the independently hashed raw reference list")
    expected_denominator = {
        "matchable": len(matchable), "eligible": len(eligible), "total": len(refs),
        "origin": "frozen reference set supplied in case.json", "retrieval_dependent": False,
    }
    if reference_set_out.get("denominator") != expected_denominator:
        errors.append("reference_set.denominator differs from the frozen raw-input accounting")
    expected_ineligible_rows = [{"ref_id": r["ref_id"], "reason": r["ineligible_reason"]}
                                for r in refs if not r["included"]]
    if reference_set_out.get("ineligible") != expected_ineligible_rows:
        errors.append("reference_set.ineligible differs from raw-input eligibility")

    def check_id_list(name, value, expected_ids):
        if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
            errors.append(f"{name} must be an array of reference id strings")
            return
        if len(value) != len(set(value)):
            errors.append(f"{name} contains duplicate reference ids")
        if set(value) != set(expected_ids):
            errors.append(f"{name} mismatch: missing={sorted(set(expected_ids) - set(value))[:8]} extra={sorted(set(value) - set(expected_ids))[:8]}")

    check_id_list("hits", result.get("hits"), expected_hits)
    check_id_list("missed", result.get("missed"),
                  expected_eligible_missed if transition_eligible_scope else expected_missed)
    if "eligible_missed" in result:
        check_id_list("eligible_missed", result.get("eligible_missed"), expected_eligible_missed)
    check_id_list("baseline_missed", result.get("baseline_missed"),
                  expected_baseline_eligible_missed if transition_eligible_scope else expected_baseline_missed)
    if "baseline_eligible_missed" in result:
        check_id_list("baseline_eligible_missed", result.get("baseline_eligible_missed"),
                      expected_baseline_eligible_missed)
    check_id_list("resolved_by_supplemental", result.get("resolved_by_supplemental"), expected_resolved)
    check_id_list("unmatchable", result.get("unmatchable"),
                  {r["ref_id"] for r in eligible if not r["matchable"]})
    check_id_list("reference_set.unmatchable", reference_set_out.get("unmatchable"),
                  {r["ref_id"] for r in eligible if not r["matchable"]})
    check_id_list("ineligible", result.get("ineligible"),
                  {r["ref_id"] for r in refs if not r["included"]})

    hit_rows = [r for r in out_refs if r.get("status") == "hit"]
    numerator = coverage.get("numerator")
    if numerator != len(hit_rows):
        errors.append(f"coverage numerator={numerator} but {len(hit_rows)} references are hit")
    if isinstance(numerator, bool) or not isinstance(numerator, (int, float)):
        errors.append("coverage numerator is not numeric")
        numerator = 0
    if numerator > len(matchable):
        errors.append("coverage numerator exceeds denominator")
    baseline_numerator = coverage.get("baseline_numerator", 0)
    if isinstance(baseline_numerator, bool) or not isinstance(baseline_numerator, (int, float)):
        errors.append("coverage baseline_numerator is not numeric")
        baseline_numerator = 0
    if baseline_numerator != len(expected_baseline_hits):
        errors.append(f"coverage baseline_numerator={baseline_numerator} but raw-input matching gives {len(expected_baseline_hits)}")

    def check_ratio(name, actual, expected):
        if expected is None:
            if actual is not None:
                errors.append(f"{name} must be null for an empty denominator")
            return
        expected = round(expected, 4)
        if (isinstance(actual, bool) or not isinstance(actual, (int, float))
                or not math.isfinite(actual)):
            errors.append(f"{name} is not a finite numeric ratio")
        elif abs(actual - expected) > 0.000051:
            errors.append(f"{name}={actual} but numerator/denominator gives {expected}")

    denom = len(matchable)
    check_ratio("coverage_matchable", coverage.get("coverage_matchable"),
                len(hit_rows) / denom if denom else None)
    check_ratio("baseline_coverage_matchable", coverage.get("baseline_coverage_matchable"),
                baseline_numerator / denom if denom else None)
    check_ratio("coverage_eligible", coverage.get("coverage_eligible"),
                len(hit_rows) / len(eligible) if eligible else None)
    check_ratio("coverage_all", coverage.get("coverage_all"),
                len(hit_rows) / len(refs) if refs else None)
    check_ratio("coverage.absolute_gain", coverage.get("absolute_gain"),
                (len(hit_rows) - baseline_numerator) / denom if denom else None)

    # The record index must be exactly the compact projection of raw records.
    retrieval_out = result.get("retrieval")
    if not isinstance(retrieval_out, dict):
        errors.append("retrieval must be an object")
        retrieval_out = {}
    record_fields = ("record_id", "title", "doi", "pmid", "arxiv_id", "year",
                     "source", "query_id", "phase")
    expected_index = [{field: record.get(field) for field in record_fields}
                      for record in raw_records]
    actual_index = retrieval_out.get("records_index")
    if not isinstance(actual_index, list) or any(not isinstance(r, dict) for r in actual_index):
        errors.append("retrieval.records_index must be an array of objects")
        actual_index = [r for r in actual_index if isinstance(r, dict)] if isinstance(actual_index, list) else []
    actual_record_ids = [r.get("record_id") for r in actual_index]
    if any(not isinstance(rid, str) or not rid for rid in actual_record_ids):
        errors.append("retrieval.records_index record_id values must be non-empty strings")
        actual_record_ids = [rid for rid in actual_record_ids if isinstance(rid, str)]
        actual_index = [r for r in actual_index if isinstance(r.get("record_id"), str)]
    if len(actual_record_ids) != len(set(actual_record_ids)):
        errors.append("retrieval.records_index contains duplicate record_id values")
    if set(actual_record_ids) != set(raw_by_id):
        errors.append(f"retrieval.records_index raw-input mismatch: missing={sorted(set(raw_by_id) - set(actual_record_ids))[:8]} extra={sorted(set(actual_record_ids) - set(raw_by_id))[:8]}")
    actual_by_id = {r.get("record_id"): r for r in actual_index}
    for expected_record in expected_index:
        rid = expected_record["record_id"]
        actual_record = actual_by_id.get(rid)
        if not isinstance(actual_record, dict):
            continue
        for field in record_fields:
            if actual_record.get(field) != expected_record.get(field):
                errors.append(f"record {rid}: {field} differs from raw input")
    if retrieval_out.get("records") != len(raw_records):
        errors.append("retrieval.records differs from raw-input record count")
    if retrieval_out.get("records_raw") != sum(len(u["records"]) for u in units):
        errors.append("retrieval.records_raw differs from raw-input payload count")

    # Hits point to real raw records, not merely IDs injected into the output.
    record_ids = set(raw_by_id)
    for ref in hit_rows:
        matched_ids = ref.get("matched_record_ids")
        if not isinstance(matched_ids, list) or not matched_ids:
            errors.append(f"{ref.get('ref_id')}: hit has empty or invalid matched_record_ids")
            matched_ids = []
        for rid in matched_ids:
            if rid not in record_ids:
                errors.append(f"{ref.get('ref_id')}: matched record {rid} not in raw retrieval records")
        if not ref.get("match_method"):
            errors.append(f"{ref.get('ref_id')}: hit without a match method")

    # Every baseline eligible non-hit, including unmatchable, has raw-input-backed analysis.
    miss_analysis = result.get("miss_analysis")
    if not isinstance(miss_analysis, list) or any(not isinstance(m, dict) for m in miss_analysis):
        errors.append("miss_analysis must be an array of objects")
        miss_analysis = [m for m in miss_analysis if isinstance(m, dict)] if isinstance(miss_analysis, list) else []
    baseline_missed = set(expected_baseline_eligible_missed)
    analysed_ids = [m.get("ref_id") for m in miss_analysis]
    if any(not isinstance(rid, str) for rid in analysed_ids):
        errors.append("miss_analysis ref_id values must be strings")
    analysed = {rid for rid in analysed_ids if isinstance(rid, str)}
    if len(analysed_ids) != len(analysed):
        errors.append("miss_analysis contains duplicate ref_id rows")
    if analysed != baseline_missed:
        errors.append(f"miss_analysis coverage mismatch: missing={sorted(baseline_missed - analysed)[:8]} extra={sorted(analysed - baseline_missed)[:8]}")

    raw_source_rows = run.source_status_rows(units, raw_sources)
    main_raw_sources = [s for s in raw_sources if s.get("phase", "main") == "main"]
    main_source_rows = run.source_status_rows(main_units, main_raw_sources)
    expected_units = [{
        "query_id": u["query_id"], "query": u["query"], "source": u["source"],
        "field": u["field"], "date_range": u["date_range"], "phase": u["phase"],
        "round": u["round"], "status": u["status"], "records": len(u["records"]),
        "error": u["error"],
    } for u in units]
    if result.get("skill_version") in ("1.2.0", "1.2.1"):
        if retrieval_out.get("units") != expected_units:
            errors.append("retrieval.units differs from raw-input query/failure status")
        if retrieval_out.get("source_status") != raw_source_rows:
            errors.append("retrieval.source_status differs from raw-input source failures")
    raw_ref_by_id = {r["ref_id"]: r for r in refs}
    for miss in miss_analysis:
        rid = miss.get("ref_id")
        if miss.get("category") not in run.MISS_CATEGORIES:
            errors.append(f"{rid}: invalid miss category {miss.get('category')}")
        if not miss.get("evidence"):
            errors.append(f"{rid}: miss without evidence")
        if not (miss.get("query_id") or miss.get("field") or miss.get("source") or miss.get("time_window")):
            errors.append(f"{rid}: miss is not tied to a query/field/source/window")
        if rid not in expected or expected[rid]["baseline_status"] not in ("missed", "unmatchable"):
            continue
        if expected[rid]["baseline_status"] == "unmatchable":
            expected_miss = run.unmatchable_miss(raw_ref_by_id[rid])
            if miss.get("category") != "unmatchable_reference" or miss.get("omission_scope") != "eligible_unmatchable":
                errors.append(f"{rid}: unmatchable eligible omission is not explicit")
        else:
            expected_miss = run.attribute_miss(raw_ref_by_id[rid], main_units, main_source_rows,
                                               expected[rid]["baseline_best"])
        if miss.get("category") != expected_miss.get("category"):
            errors.append(f"{rid}: miss category differs from raw-input attribution")
        if miss.get("query_id") != expected_miss.get("query_id"):
            errors.append(f"{rid}: miss query_id differs from raw-input attribution")
        if result.get("skill_version") == "1.2.1":
            for field in ("title", "year", "doi", "confidence", "query", "field", "source",
                          "time_window", "missing_terms", "title_coverage", "abstract_coverage",
                          "evidence", "suggested_fix", "best_candidate"):
                if miss.get(field) != expected_miss.get(field):
                    errors.append(f"{rid}: miss {field} differs from raw-input attribution")
        should_be_resolved = rid in expected_resolved
        if miss.get("resolved_by_supplemental") is not should_be_resolved:
            errors.append(f"{rid}: resolved_by_supplemental flag differs from raw-input matching")
        expected_query = expected[rid]["info"].get("matched_query_id", "") if should_be_resolved else ""
        if miss.get("resolved_by_query_id") != expected_query:
            errors.append(f"{rid}: resolved_by_query_id differs from raw-input matching")
    expected_baseline_count = (len(expected_baseline_eligible_missed) if transition_eligible_scope
                               else len(expected_baseline_missed))
    if coverage.get("baseline_missed_count") != expected_baseline_count:
        errors.append("baseline_missed_count mismatch")
    expected_final_count = len(expected_eligible_missed) if transition_eligible_scope else len(expected_missed)
    if coverage.get("missed_count") != expected_final_count:
        errors.append("coverage.missed_count differs from its versioned missed scope")
    if "eligible_missed_count" in coverage and coverage.get("eligible_missed_count") != len(expected_eligible_missed):
        errors.append("coverage.eligible_missed_count mismatch")
    if ("baseline_eligible_missed_count" in coverage
            and coverage.get("baseline_eligible_missed_count") != len(expected_baseline_eligible_missed)):
        errors.append("coverage.baseline_eligible_missed_count mismatch")
    if "matchable_missed_count" in coverage and coverage.get("matchable_missed_count") != len(expected_missed):
        errors.append("coverage.matchable_missed_count mismatch")
    if ("baseline_matchable_missed_count" in coverage
            and coverage.get("baseline_matchable_missed_count") != len(expected_baseline_missed)):
        errors.append("coverage.baseline_matchable_missed_count mismatch")
    if coverage.get("resolved_by_supplemental") != len(expected_resolved):
        errors.append("coverage.resolved_by_supplemental mismatch")
    expected_miss_categories = {category: 0 for category in run.MISS_CATEGORIES}
    for miss in miss_analysis:
        if miss.get("category") in expected_miss_categories:
            expected_miss_categories[miss["category"]] += 1
    expected_miss_categories = {k: v for k, v in expected_miss_categories.items() if v}
    if result.get("miss_categories") != expected_miss_categories:
        errors.append("miss_categories do not equal raw-input baseline omission counts")

    # Supplemental arithmetic must use the same denominator.
    sup = result.get("supplemental_search")
    if not isinstance(sup, dict):
        errors.append("supplemental_search must be an object")
        sup = {}
    if bool(sup.get("performed")) != has_supplemental:
        errors.append("supplemental_search.performed differs from raw-input supplemental units")
    expected_sup = run.evaluate_supplemental(
        refs, units, [r["ref_id"] for r in refs if r["ref_id"] in expected_baseline_hits], raw_by_id)
    if result.get("skill_version") == "1.2.1":
        for field, expected_value in expected_sup.items():
            if sup.get(field) != expected_value:
                errors.append(f"supplemental_search.{field} differs from raw-input sequential evaluation")
        if (sup.get("stop_rule") or {}).get("saturated") is True:
            errors.append("supplemental stopping rule overclaims exhaustive saturation")
    if sup.get("performed"):
        check_id_list("supplemental_search.new_hits", sup.get("new_hits"), expected_resolved)
        new_count = sup.get("new_hit_count", 0)
        if new_count != len(expected_resolved):
            errors.append("supplemental new_hit_count differs from raw-input resolved references")
        if new_count != len(sup.get("new_hits") or []):
            errors.append("supplemental new_hit_count != new_hits length")
        if new_count != sum(q.get("new_hit_count", 0) for q in sup.get("per_query") or []):
            errors.append("supplemental per-query new hits do not sum to the total")
        if new_count != len(result.get("resolved_by_supplemental") or []):
            errors.append("supplemental new hits do not match resolved references")
        before = sup.get("coverage_before")
        after = sup.get("coverage_after")
        denom = len(matchable)
        if denom:
            check_ratio("supplemental coverage_before", before, baseline_numerator / denom)
            check_ratio("supplemental coverage_after", after, len(hit_rows) / denom)
            if "coverage_at_stop" in sup:
                hits_at_stop = sup.get("hits_at_stop")
                if isinstance(hits_at_stop, bool) or not isinstance(hits_at_stop, (int, float)):
                    errors.append("supplemental hits_at_stop is not numeric")
                else:
                    check_ratio("supplemental coverage_at_stop", sup.get("coverage_at_stop"),
                                hits_at_stop / denom)
        else:
            for key in ("coverage_before", "coverage_after", "coverage_at_stop",
                        "absolute_gain", "relative_gain", "absolute_gain_at_stop",
                        "relative_gain_at_stop"):
                if sup.get(key) is not None:
                    errors.append(f"supplemental {key} must be null for an empty denominator")
        full_log = sup.get("full_log")
        if isinstance(full_log, dict):
            if full_log.get("coverage_after") != after:
                errors.append("supplemental full_log coverage_after differs from the top-level full-log value")
            if full_log.get("new_hit_count") != new_count:
                errors.append("supplemental full_log new_hit_count mismatch")
            if denom:
                check_ratio("supplemental full_log coverage_after", full_log.get("coverage_after"),
                            len(hit_rows) / denom)
            elif full_log.get("coverage_after") is not None:
                errors.append("supplemental full_log coverage_after must be null for an empty denominator")
        if sup.get("denominator") != denom:
            errors.append("supplemental denominator differs from the frozen reference denominator")
        if sup.get("denominator_fixed") is not True:
            errors.append("supplemental search does not declare a fixed denominator")
        stop_rule = sup.get("stop_rule")
        if not stop_rule:
            errors.append("supplemental search has no stop rule")
        elif stop_rule.get("decision") == "stop":
            target = next((r for r in sup.get("per_round") or []
                           if r.get("round") == stop_rule.get("at_round")), None)
            if target and target.get("stop_evaluable") is False:
                errors.append("supplemental stop rule treats a failed/partial round as saturation")
            if target and target.get("marginal_gain") is not None:
                gain = target["marginal_gain"]
                if stop_rule.get("reason") == "no_new_hits" and gain != 0:
                    errors.append("supplemental no_new_hits stop has non-zero marginal gain")
                if (stop_rule.get("reason") == "below_threshold"
                        and not 0 <= gain < stop_rule.get("min_gain", 0.01)):
                    errors.append("supplemental below_threshold stop is outside [0,min_gain)")
    else:
        if sup.get("marginal_gain") is not None:
            errors.append("marginal gain claimed without supplemental queries")

    counts = result.get("counts")
    if not isinstance(counts, dict):
        errors.append("counts must be an object")
        counts = {}
    if counts.get("reference_unique") not in (None, len(refs)):
        errors.append("counts.reference_unique mismatch")
    if counts.get("reference_matchable") not in (None, len(matchable)):
        errors.append("counts.reference_matchable mismatch")
    if counts.get("reference_hits") not in (None, len(hit_rows)):
        errors.append("counts.reference_hits mismatch")
    if counts.get("supplemental_new_hits") not in (None, sup.get("new_hit_count", 0)):
        errors.append("counts.supplemental_new_hits mismatch")
    raw_count_checks = {
        "reference_total_raw": len(raw_refs),
        "reference_duplicates": len(raw_refs) - len(refs),
        "reference_ineligible": len(refs) - len(eligible),
        "reference_eligible": len(eligible),
        "reference_unmatchable": sum(1 for r in eligible if not r["matchable"]),
        "reference_missed": expected_final_count,
        "reference_matchable_missed": len(expected_missed),
        "reference_eligible_missed": len(expected_eligible_missed),
        "reference_missed_baseline": expected_baseline_count,
        "reference_matchable_missed_baseline": len(expected_baseline_missed),
        "reference_eligible_missed_baseline": len(expected_baseline_eligible_missed),
        "reference_resolved_by_supplemental": len(expected_resolved),
        "retrieved_records": len(raw_records),
        "retrieval_units": len(units),
        "supplemental_queries": sum(1 for u in units if u["phase"] == "supplemental"),
    }
    for key, expected_count in raw_count_checks.items():
        if counts.get(key) not in (None, expected_count):
            errors.append(f"counts.{key} differs from raw input")

    # Contract: preserve the original, validate declared types, and verify the
    # explicit records/match aliases against raw records and canonical references.
    contract = case.get("output_contract") if isinstance(case, dict) else None
    if contract is not None and result.get("output_contract") != contract:
        errors.append("output_contract was not preserved verbatim")
    fields = run.contract_fields(contract)
    compliance = result.get("contract_compliance")
    if not isinstance(compliance, dict):
        errors.append("contract_compliance must be an object")
        compliance = {}
    unmapped = compliance.get("unmapped")
    filled = compliance.get("filled")
    if not isinstance(unmapped, list) or any(not isinstance(key, str) for key in unmapped):
        errors.append("contract_compliance.unmapped must be an array of strings")
        unmapped = []
    if not isinstance(filled, dict):
        errors.append("contract_compliance.filled must be an object")
        filled = {}
    expected_required_unmapped = [key for key in run.required_contract_fields(contract) if key in unmapped]
    if ("required_unmapped" in compliance
            and compliance.get("required_unmapped") != expected_required_unmapped):
        errors.append("contract_compliance.required_unmapped differs from the preserved contract")
    for key, spec in fields:
        if key not in result:
            errors.append(f"contract field missing: {key}")
            continue
        if key in unmapped:
            if result.get(key) is not None:
                errors.append(f"unmapped contract field {key} must remain null")
            continue
        if key not in filled:
            errors.append(f"contract field {key} has no explicit mapping")
        expected_type = run.contract_declared_type(spec)
        if expected_type and not run.contract_type_matches(result.get(key), expected_type):
            errors.append(f"contract field {key} must be {expected_type}")
    record_aliases = {"records", "retrievedrecords", "retrievalrecords", "recordsindex"}
    match_aliases = {"match", "matches", "matching", "matchresults", "referencematches",
                     "perreferencematches"}
    for key, spec in fields:
        normalised = re.sub(r"[^a-z0-9]+", "", key.lower())
        if normalised in run.CONTRACT_ALIASES and filled.get(key) != run.CONTRACT_ALIASES[normalised]:
            errors.append(f"contract field {key} has incorrect explicit target")
        if normalised not in record_aliases | match_aliases:
            continue
        expected_type = run.contract_declared_type(spec)
        source_value = expected_index if normalised in record_aliases else out_refs
        expected_alias, type_ok = run.coerce_contract_type(source_value, expected_type)
        label = "records" if normalised in record_aliases else "match"
        if not type_ok or result.get(key) != expected_alias:
            errors.append(f"contract {label} field {key} differs from its canonical raw-input-backed value")

    # Hashes
    for src in result.get("sources") or []:
        path = Path(src.get("path", ""))
        if path.exists():
            if src.get("sha256") and file_sha256(path) != src["sha256"]:
                errors.append(f"source hash mismatch: {path}")
        elif src.get("status") != "missing":
            warnings.append(f"source file unavailable at validation time: {path}")
    for art in result.get("artifacts") or []:
        path = Path(art.get("path", ""))
        if not path.exists():
            errors.append(f"artifact missing: {path}")
        elif file_sha256(path) != art.get("sha256"):
            errors.append(f"artifact hash mismatch: {path}")

    if not refs and result.get("status") == "ok":
        errors.append("status ok without a reference set")

    report = {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "checked": {
            "case_id": result.get("case_id"),
            "references_raw": len(raw_refs),
            "references_unique": len(refs),
            "matchable": len(matchable),
            "hits": len(hit_rows),
            "coverage": coverage.get("coverage_matchable"),
            "status": result.get("status"),
            "contract_present": contract is not None,
        },
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.report:
        run.dump_json(report, Path(args.report))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
