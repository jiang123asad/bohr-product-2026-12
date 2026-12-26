#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the contextual AI-feature triage Skill (v2.0).

Enforces:
  1. Unified outer fields: case_id, result, evidence, status, uncertainties.
  2. Strict binary verdict only ("应修改"/"revise" vs "应保留"/"keep"); rejects "optional"/"author_choice".
  3. Exact 1-to-1 candidate ID coverage (no duplicates, no omissions, no extra candidates).
  4. Non-empty observed_feature, context_function, traceable evidence, and handling_direction.
  5. Severe-injury and non-rewriting boundary protection.
  6. Full output_contract preservation with zero unmapped null fields.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402
import docx_forensics as df  # noqa: E402
import run as engine  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--report", default=None)
    args = ap.parse_args(argv)

    disc = engine.discover_case_and_files(args.input, None)
    case = disc["case"]
    result = core.jload(args.result, None)
    errors, warnings, checks = [], [], {}
    if not isinstance(result, dict):
        errors.append(f"result.json missing or invalid: {args.result}")
        return _emit(args.report, errors, warnings, checks)

    e, w = core.check_common(result, case)
    errors.extend(e)
    warnings.extend(w)

    # 1. Unified outer fields required by task.md Section II
    for req_key in ("case_id", "result", "evidence", "status", "uncertainties",
                    "decisions", "candidates", "counts", "scope", "summary"):
        if req_key not in result:
            errors.append(f"missing required outer field: {req_key}")

    if not isinstance(result.get("uncertainties"), list):
        errors.append("uncertainties must be a list")

    # 2. Live output_contract zero-null & zero-placeholder compliance
    contract = case.get("output_contract") if isinstance(case, dict) else None
    if contract is not None:
        req_names = list(dict.fromkeys(core._contract_field_names(contract)))
        missing_live = [k for k in req_names if k not in result or result[k] is None or engine._is_placeholder(result[k])]
        if missing_live:
            errors.append(
                f"missing or placeholder output_contract fields: {missing_live} "
                "(populate each in /app/work/enrichment.json under 'contract_fields' or directly in /app/output/result.json)"
            )

    if result.get("status") in ("empty", "error"):
        checks["status"] = result.get("status")
        return _emit(args.report, errors, warnings, checks)

    decisions = result.get("decisions") or []
    checks["decisions"] = len(decisions)
    if not decisions:
        errors.append("decisions list is empty on non-empty run")

    # 3. Strict binary verdict & per-row completeness
    seen_ids: list[str] = []
    for d in decisions:
        cid = str(d.get("candidate_id") or "")
        if not cid:
            errors.append("decision row missing candidate_id")
            continue
        seen_ids.append(cid)
        v_zh = d.get("verdict")
        v_en = d.get("binary_verdict")
        if v_zh not in ("应修改", "应保留"):
            errors.append(f"{cid}: verdict {v_zh!r} is not strict binary ('应修改' or '应保留')")
        if v_en not in ("revise", "keep"):
            errors.append(f"{cid}: binary_verdict {v_en!r} is not strict binary ('revise' or 'keep')")
        if (v_zh == "应修改" and v_en != "revise") or (v_zh == "应保留" and v_en != "keep"):
            errors.append(f"{cid}: verdict {v_zh!r} and binary_verdict {v_en!r} disagree")
        if d.get("decision") == "optional" or v_en == "author_choice":
            errors.append(f"{cid}: three-way optional/author_choice is forbidden")
        for field in ("observed_feature", "context_function", "evidence", "handling_direction", "locator"):
            if not str(d.get(field) or "").strip():
                errors.append(f"{cid}: empty required field {field}")
        if d.get("rewritten_text") not in (None, ""):
            errors.append(f"{cid}: rewritten_text must be null (no rewriting allowed)")

    dup_ids = [k for k, cnt in Counter(seen_ids).items() if cnt > 1]
    if dup_ids:
        errors.append(f"duplicate candidate_id(s) in decisions: {dup_ids}")

    # 4. Independent 1-to-1 candidate coverage verification against input + .docx highlights
    case_id = result.get("case_id") or "C01"
    docx_infos = [df.parse_docx_forensics(p, case_prefix=case_id) for p in disc["docx_files"]]
    paragraphs = [p for info in docx_infos for p in info.get("paragraphs", [])]
    if not paragraphs and disc["case_path"]:
        docs = core.discover_documents(disc["case_path"], case)
        paragraphs = [{"pid": cp.pid, "index": cp.index, "style": cp.style, "section": "正文", "text": cp.text}
                      for cp in core.build_paragraphs(docs)]
    expected_cands, cand_src = engine.collect_all_candidates(
        case, case_id, docx_infos, disc["other_files"], paragraphs
    )
    expected_ids = [c["id"] for c in expected_cands]
    checks["expected_candidates"] = len(expected_ids)
    checks["candidate_source"] = cand_src
    if expected_ids and seen_ids != expected_ids:
        if sorted(seen_ids) != sorted(expected_ids):
            missing = sorted(set(expected_ids) - set(seen_ids))
            extra = sorted(set(seen_ids) - set(expected_ids))
            errors.append(f"candidate coverage mismatch: missing={missing}, extra={extra}")

    # 5. Counts & non-rewriting boundary checks
    counts = result.get("counts") or {}
    rev_n = sum(1 for d in decisions if d.get("binary_verdict") == "revise")
    keep_n = sum(1 for d in decisions if d.get("binary_verdict") == "keep")
    if counts.get("revise") != rev_n or counts.get("keep") != keep_n:
        errors.append(f"counts mismatch: got revise={counts.get('revise')}/keep={counts.get('keep')}, actual={rev_n}/{keep_n}")
    if counts.get("candidates") != len(decisions):
        errors.append("counts.candidates != len(decisions)")

    scope = result.get("scope") or {}
    if scope.get("rewriting") is not False or scope.get("expanded_beyond_candidates") is not False:
        errors.append("scope must enforce rewriting=false and expanded_beyond_candidates=false")
    out_dir = Path(args.result).parent
    for forbidden in ("revised.md", "edited_manuscript.md", "rewritten.docx"):
        if (out_dir / forbidden).exists():
            errors.append(f"forbidden rewrite artifact exists: {forbidden}")

    return _emit(args.report, errors, warnings, checks)


def _emit(report_path: str | None, errors: list[str], warnings: list[str], checks: dict) -> int:
    payload = {"ok": not errors, "errors": errors, "warnings": warnings, "checks": checks}
    if report_path:
        core.jdump(report_path, payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
