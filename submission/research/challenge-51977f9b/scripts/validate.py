#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the systematic review package."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import skillkit as K  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="/input/case.json")
    parser.add_argument("--result", default="/app/output/result.json")
    parser.add_argument("--report", default="")
    args = parser.parse_args(argv)

    errors, warnings = [], []
    result_path = Path(args.result)
    if not result_path.exists():
        print(json.dumps({"ok": False, "errors": ["result.json missing"], "warnings": []}))
        return 1
    result = json.loads(result_path.read_text(encoding="utf-8"))
    case_path = Path(args.input)
    if not case_path.exists():
        errors.append("case.json missing")
        case = {}
    else:
        case, err = K.load_case(case_path)
        if err:
            errors.append(err)
            case = {}
    out_dir = result_path.parent

    if result.get("status") not in ("ok", "partial", "empty", "error"):
        errors.append(f"invalid status: {result.get('status')}")
    if str(result.get("case_id")) != str(K.get_case_id(case)):
        errors.append("case_id mismatch")
    if result.get("challenge_id") != "challenge-51977f9b":
        errors.append("challenge_id mismatch")
    if K.get_contract(case) is not None and result.get("output_contract") != K.get_contract(case):
        errors.append("output_contract not preserved verbatim")

    if result.get("snapshot_only") is not True:
        errors.append("snapshot_only must be true")
    if result.get("live_search") is not False:
        errors.append("live_search must be false")
    if result.get("dual_human_screening") is not False:
        errors.append("dual_human_screening must be false")

    records = K.as_records(case, ("records", "papers", "studies", "candidates",
                                  "articles", "items", "documents"))
    input_ids = []
    seen = {}
    for i, rec in enumerate(records):
        rid = str(K.first_value(rec, ("record_id", "id", "paper_id", "study_id", "doi")) or f"R{i + 1:03d}")
        if rid in seen:
            seen[rid] += 1
            rid = f"{rid}#{seen[rid]}"
        else:
            seen[rid] = 0
        input_ids.append(rid)
    screening = result.get("screening") or []
    out_ids = [str(r.get("record_id")) for r in screening]
    if sorted(input_ids) != sorted(out_ids):
        errors.append(f"screening coverage mismatch: missing={sorted(set(input_ids) - set(out_ids))[:8]} "
                      f"extra={sorted(set(out_ids) - set(input_ids))[:8]}")

    prisma = result.get("prisma") or {}
    reconciliation = prisma.get("reconciliation") or {}
    checks = {
        "identified": prisma.get("duplicates_removed", 0) + prisma.get("screened", 0),
        "screened": prisma.get("excluded_title_abstract", 0) + prisma.get("fulltext_assessed", 0),
        "fulltext_assessed": prisma.get("excluded_fulltext", 0) + prisma.get("included", 0),
    }
    for key, value in checks.items():
        if prisma.get(key) != value:
            errors.append(f"PRISMA {key}={prisma.get(key)} != {value}")
        if reconciliation.get(key) != value:
            errors.append(f"PRISMA reconciliation.{key} != {value}")
    if sum((prisma.get("excluded_title_abstract_by_reason") or {}).values()) != prisma.get("excluded_title_abstract"):
        errors.append("title/abstract reason counts do not sum")
    if sum((prisma.get("excluded_fulltext_by_reason") or {}).values()) != prisma.get("excluded_fulltext"):
        errors.append("full-text reason counts do not sum")
    included_rows = [r for r in screening if r.get("final_decision") == "include"]
    excluded_rows = [r for r in screening if r.get("final_decision") == "exclude"]
    if len(included_rows) != prisma.get("included"):
        errors.append("included row count does not match PRISMA")
    if len(excluded_rows) + len(included_rows) != len(screening):
        errors.append("every screening row must be include or exclude")

    by_id = {str(r.get("record_id")): r for r in records}
    criteria = case.get("criteria") or {}
    inc_criteria = criteria.get("include") if isinstance(criteria, dict) else []
    inc_criteria = inc_criteria or []
    intervention_terms, outcome_terms = [], []
    for crit in inc_criteria:
        if not isinstance(crit, dict):
            continue
        dim = str(crit.get("dimension", "")).lower()
        terms = [str(t).lower() for t in crit.get("terms") or []]
        if dim == "intervention":
            intervention_terms.extend(terms)
        if dim == "outcome":
            outcome_terms.extend(terms)
    for row in screening:
        rid = row.get("record_id")
        if row.get("stage") not in ("deduplication", "title_abstract", "full_text"):
            errors.append(f"{rid}: invalid stage")
        if row.get("final_decision") == "exclude" and not row.get("ta_reason_code"):
            errors.append(f"{rid}: exclusion without reason code")
        if row.get("final_decision") == "exclude" and not row.get("locator"):
            errors.append(f"{rid}: exclusion without locator")
        if row.get("ta_decision") == "duplicate":
            if row.get("stage") != "deduplication" or row.get("final_decision") != "exclude":
                errors.append(f"{rid}: duplicate row must be excluded at deduplication")
        if row.get("final_decision") == "include":
            rec = by_id.get(rid, {})
            text = (str(rec.get("title") or "") + " " + str(rec.get("abstract") or "")).lower()
            if intervention_terms and not any(t in text for t in intervention_terms):
                errors.append(f"{rid}: included but intervention criterion term absent")
            if outcome_terms and not any(t in text for t in outcome_terms):
                errors.append(f"{rid}: included but outcome criterion term absent")
            if rec.get("fulltext_available") is False:
                errors.append(f"{rid}: included without full text")
        if row.get("ft_reason_code") == "fulltext_not_available":
            rec = by_id.get(rid, {})
            if rec.get("fulltext_available") is not False and not rec.get("fulltext"):
                warnings.append(f"{rid}: fulltext_not_available but no explicit false flag")

    extraction = result.get("extraction") or []
    inc_ids = [r["record_id"] for r in included_rows]
    if sorted(str(e.get("record_id")) for e in extraction) != sorted(inc_ids):
        errors.append("extraction does not cover exactly the included studies")
    rob = result.get("risk_of_bias") or []
    if sorted(str(e.get("record_id")) for e in rob) != sorted(inc_ids):
        errors.append("risk_of_bias does not cover exactly the included studies")
    for item in rob:
        domains = item.get("domains") or {}
        for domain in ("selection", "performance", "detection", "attrition", "reporting", "other"):
            if domain not in domains:
                errors.append(f"{item.get('record_id')}: missing RoB domain {domain}")
            elif domains[domain].get("judgement") not in ("low", "some_concerns", "high", "unclear"):
                errors.append(f"{item.get('record_id')}: invalid RoB judgement")
            elif not domains[domain].get("locator"):
                errors.append(f"{item.get('record_id')}: RoB domain without locator")
        if item.get("overall") not in ("low", "some_concerns", "high", "unclear"):
            errors.append(f"{item.get('record_id')}: invalid overall RoB")

    for claim in result.get("claims") or []:
        for rid in claim.get("record_ids") or []:
            if rid not in inc_ids:
                errors.append(f"{claim.get('claim_id')}: cites non-included record {rid}")
        if claim.get("meta_analysis") is not False:
            errors.append(f"{claim.get('claim_id')}: must not claim meta-analysis")
        if claim.get("confidence") not in ("low", "moderate", "high"):
            errors.append(f"{claim.get('claim_id')}: invalid confidence")

    counts = result.get("counts") or {}
    expected = {
        "identified": len(screening),
        "included": len(included_rows),
        "excluded_title_abstract": prisma.get("excluded_title_abstract"),
        "excluded_fulltext": prisma.get("excluded_fulltext"),
        "extraction_rows": len(extraction),
        "risk_of_bias_rows": len(rob),
        "claims": len(result.get("claims") or []),
        "flow_reconciled": all(prisma.get(k) == v for k, v in checks.items()),
    }
    for key, value in expected.items():
        if counts.get(key) != value:
            errors.append(f"counts.{key}={counts.get(key)} != {value}")
    if result.get("status") == "ok" and not included_rows:
        errors.append("status ok but nothing included")

    report = {"ok": not errors, "errors": errors, "warnings": warnings,
              "checked": {"records": len(screening), "included": len(included_rows),
                          "excluded_ta": prisma.get("excluded_title_abstract"),
                          "excluded_ft": prisma.get("excluded_fulltext")}}
    if errors:
        result["validation"] = {"ok": False, "errors": errors}
        K.write_json(result_path, result)
    if args.report:
        K.write_json(Path(args.report), report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
