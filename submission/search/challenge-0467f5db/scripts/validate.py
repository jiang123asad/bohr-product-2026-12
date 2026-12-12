#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the coverage/omission result.

Re-reads the frozen reference set and checks that the denominator is derived
from it (not from retrieval), that every reference appears once, that hits point
to real retrieved records, that every baseline miss has a category, that the
supplemental marginal gain is internally consistent, and that hashes/contract
are intact.

Exit 0 = no errors (warnings allowed); 1 = at least one structural error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run  # noqa: E402


def load(path: Path):
    return json.loads(run.read_text(path))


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
    case = load(case_path) if case_path.exists() else {}

    if result.get("status") not in ("ok", "partial", "empty", "error"):
        errors.append(f"invalid status: {result.get('status')}")
    case_id = "unknown-case"
    if isinstance(case, dict):
        case_id = run.norm_space(run.pick(case, ("case_id", "caseId", "id", "name"))[0]) or "unknown-case"
    if str(result.get("case_id")) != case_id:
        errors.append(f"case_id mismatch: result={result.get('case_id')} case={case_id}")

    raw_refs, _meta = run.extract_reference_source(case if isinstance(case, dict) else {})
    refs = [run.normalize_reference(raw, i) for i, raw in enumerate(raw_refs)]
    refs, _dups = run.dedup_references(refs) if refs else ([], [])
    unique_ids = [r["ref_id"] for r in refs]
    if len(unique_ids) != len(set(unique_ids)):
        errors.append("duplicate ref_id in the reference set")

    matchable = [r for r in refs if r["status"] != "ineligible" and r["matchable"]]
    eligible = [r for r in refs if r["status"] != "ineligible"]
    coverage = result.get("coverage") or {}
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
    if coverage.get("reference_set_sha256") != run.sha256_text(run.canonical_json(raw_refs)):
        errors.append("reference_set sha256 does not match the input reference set")

    out_refs = result.get("references") or []
    out_by_id = {r.get("ref_id"): r for r in out_refs}
    if set(out_by_id) != set(unique_ids):
        errors.append(f"reference coverage mismatch: missing={sorted(set(unique_ids) - set(out_by_id))[:8]} extra={sorted(set(out_by_id) - set(unique_ids))[:8]}")
    hit_rows = [r for r in out_refs if r.get("status") == "hit"]
    if coverage.get("numerator") != len(hit_rows):
        errors.append(f"coverage numerator={coverage.get('numerator')} but {len(hit_rows)} references are hit")
    if coverage.get("numerator", 0) > coverage.get("denominator_matchable", 0):
        errors.append("coverage numerator exceeds denominator")

    # Hits point to records that exist in the retrieval index.
    record_ids = {r.get("record_id") for r in (result.get("retrieval") or {}).get("records_index", [])}
    for ref in hit_rows:
        for rid in ref.get("matched_record_ids") or []:
            if rid not in record_ids:
                errors.append(f"{ref.get('ref_id')}: matched record {rid} not in retrieval index")
        if not ref.get("match_method"):
            errors.append(f"{ref.get('ref_id')}: hit without a match method")

    # Every baseline miss has a category tied to a query/field/source/window.
    miss_analysis = result.get("miss_analysis") or []
    baseline_missed = set(result.get("baseline_missed") or [])
    analysed = {m.get("ref_id") for m in miss_analysis}
    if baseline_missed - analysed:
        errors.append(f"baseline misses without analysis: {sorted(baseline_missed - analysed)[:8]}")
    for miss in miss_analysis:
        if miss.get("category") not in run.MISS_CATEGORIES:
            errors.append(f"{miss.get('ref_id')}: invalid miss category {miss.get('category')}")
        if not miss.get("evidence"):
            errors.append(f"{miss.get('ref_id')}: miss without evidence")
        if not (miss.get("query_id") or miss.get("field") or miss.get("source") or miss.get("time_window")):
            errors.append(f"{miss.get('ref_id')}: miss is not tied to a query/field/source/window")
    if len(baseline_missed) != coverage.get("baseline_missed_count", len(baseline_missed)):
        errors.append("baseline_missed_count mismatch")
    if len(result.get("missed") or []) + len(result.get("resolved_by_supplemental") or []) != len(baseline_missed):
        errors.append("final missed + resolved does not equal baseline missed")

    # Supplemental arithmetic must use the same denominator.
    sup = result.get("supplemental_search") or {}
    if sup.get("performed"):
        new_count = sup.get("new_hit_count", 0)
        if new_count != len(sup.get("new_hits") or []):
            errors.append("supplemental new_hit_count != new_hits length")
        if new_count != sum(q.get("new_hit_count", 0) for q in sup.get("per_query") or []):
            errors.append("supplemental per-query new hits do not sum to the total")
        if new_count != len(result.get("resolved_by_supplemental") or []):
            errors.append("supplemental new hits do not match resolved references")
        before = sup.get("coverage_before")
        after = sup.get("coverage_after")
        denom = coverage.get("denominator_matchable") or 0
        if denom:
            if before is not None and abs(before - coverage.get("baseline_numerator", 0) / denom) > 0.001:
                errors.append("supplemental coverage_before does not use the fixed denominator")
            if after is not None and abs(after - coverage.get("numerator", 0) / denom) > 0.001:
                errors.append("supplemental coverage_after does not use the fixed denominator")
        if sup.get("denominator") != denom:
            errors.append("supplemental denominator differs from the frozen reference denominator")
        if sup.get("denominator_fixed") is not True:
            errors.append("supplemental search does not declare a fixed denominator")
        if not sup.get("stop_rule"):
            errors.append("supplemental search has no stop rule")
    else:
        if sup.get("marginal_gain") is not None:
            errors.append("marginal gain claimed without supplemental queries")

    counts = result.get("counts") or {}
    if counts.get("reference_unique") not in (None, len(refs)):
        errors.append("counts.reference_unique mismatch")
    if counts.get("reference_matchable") not in (None, len(matchable)):
        errors.append("counts.reference_matchable mismatch")
    if counts.get("reference_hits") not in (None, len(hit_rows)):
        errors.append("counts.reference_hits mismatch")
    if counts.get("supplemental_new_hits") not in (None, sup.get("new_hit_count", 0)):
        errors.append("counts.supplemental_new_hits mismatch")

    # Contract
    contract = case.get("output_contract") if isinstance(case, dict) else None
    if contract is not None and result.get("output_contract") != contract:
        errors.append("output_contract was not preserved verbatim")

    # Hashes
    for src in result.get("sources") or []:
        path = Path(src.get("path", ""))
        if path.exists():
            if src.get("sha256") and run.file_sha256(path) != src["sha256"]:
                errors.append(f"source hash mismatch: {path}")
        elif src.get("status") != "missing":
            warnings.append(f"source file unavailable at validation time: {path}")
    for art in result.get("artifacts") or []:
        path = Path(art.get("path", ""))
        if not path.exists():
            errors.append(f"artifact missing: {path}")
        elif run.file_sha256(path) != art.get("sha256"):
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
