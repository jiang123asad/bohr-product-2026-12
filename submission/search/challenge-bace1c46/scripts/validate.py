#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the research-quality appraisal result.

Re-reads every study's text, checks that quotes are verbatim, that low/high
judgments have evidence, that not_reported and high risk are disjoint, that
counts and confidence levels are valid, and that no numeric quality score or
impact factor was invented.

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
    parser = argparse.ArgumentParser(description="Validate a research-quality appraisal result.")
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

    raw_studies = run.extract_studies(case if isinstance(case, dict) else case)
    expected_ids = []
    texts = {}
    for i, raw in enumerate(raw_studies):
        sid = run.norm_space(run.pick(raw, run.ID_KEYS)[0]) or f"S{i + 1:03d}"
        expected_ids.append(sid)
        text, _sections, _full, _source, _warn, _abstract = run.build_text(raw, case_path.parent)
        texts[sid] = text

    studies = result.get("studies") or []
    out_ids = [s.get("study_id") for s in studies]
    if sorted(expected_ids) != sorted(out_ids):
        errors.append(f"study coverage mismatch: missing={sorted(set(expected_ids) - set(out_ids))[:8]} extra={sorted(set(out_ids) - set(expected_ids))[:8]}")
    if len(out_ids) != len(set(out_ids)):
        errors.append("duplicate study_id in output")

    domain_counts = {j: 0 for j in run.JUDGMENTS}
    for study in studies:
        sid = study.get("study_id")
        text = texts.get(sid, "")
        if study.get("design", {}).get("label") not in run.DESIGN_LABELS:
            errors.append(f"{sid}: invalid design label")
        if study.get("overall_confidence") not in run.CONFIDENCE:
            errors.append(f"{sid}: invalid overall confidence")
        if study.get("appraisal_mode") not in ("heuristic", "mixed", "agent"):
            errors.append(f"{sid}: invalid appraisal mode")

        nr_domains, high_domains = [], []
        for domain in study.get("domains") or []:
            judgment = domain.get("judgment")
            if judgment not in run.JUDGMENTS:
                errors.append(f"{sid}/{domain.get('domain')}: invalid judgment {judgment}")
                continue
            domain_counts[judgment] += 1
            if judgment == "not_reported":
                nr_domains.append(domain.get("domain"))
            if judgment == "high":
                high_domains.append(domain.get("domain"))
            if judgment in ("low", "high", "some_concerns") and not domain.get("evidence"):
                errors.append(f"{sid}/{domain.get('domain')}: {judgment} without evidence")
            for ev in domain.get("evidence") or []:
                quote = ev.get("quote", "")
                if not quote:
                    errors.append(f"{sid}/{domain.get('domain')}: empty evidence quote")
                elif not run.evidence_verbatim(text, quote, ev.get("offset")):
                    errors.append(f"{sid}/{domain.get('domain')}: quote not verbatim in study text")
        if nr_domains != study.get("not_reported_domains"):
            errors.append(f"{sid}: not_reported_domains does not match domain judgments")
        if high_domains != study.get("high_risk_domains"):
            errors.append(f"{sid}: high_risk_domains does not match domain judgments")
        if set(nr_domains) & set(high_domains):
            errors.append(f"{sid}: a domain is both not_reported and high risk")
        if not study.get("high_risk_domains") and study.get("high_risk"):
            errors.append(f"{sid}: high_risk list without high-risk domains")
        if study.get("high_risk_domains") and not study.get("high_risk"):
            errors.append(f"{sid}: high-risk domains missing from high_risk list")

        reporting = study.get("reporting") or {}
        items = reporting.get("items") or []
        applicable = len(items)
        reported = sum(1 for i in items if i.get("status") == "reported")
        if applicable != reporting.get("applicable_items"):
            errors.append(f"{sid}: reporting applicable_items mismatch")
        if reported != reporting.get("reported_items"):
            errors.append(f"{sid}: reporting reported_items mismatch")
        if applicable:
            expected = round(reported / applicable, 4)
            if reporting.get("reporting_completeness") is None or abs(reporting["reporting_completeness"] - expected) > 0.001:
                errors.append(f"{sid}: reporting_completeness mismatch")
            if not 0 <= reporting.get("reporting_completeness", 0) <= 1:
                errors.append(f"{sid}: reporting_completeness out of range")

    if domain_counts != result.get("counts", {}).get("domain_judgments"):
        errors.append(f"domain count mismatch: computed={domain_counts} output={result.get('counts', {}).get('domain_judgments')}")
    if len(studies) != result.get("counts", {}).get("studies"):
        errors.append("counts.studies mismatch")

    scoring = result.get("scoring") or {}
    if scoring.get("numeric_quality_score") is not None:
        errors.append("numeric_quality_score must be null (no invented score)")
    if scoring.get("impact_factor") is not None:
        errors.append("impact_factor must be null (not supplied)")
    for needle in ("impact factor", "impact_factor"):
        if needle in json.dumps(result.get("studies") or [], ensure_ascii=False).lower():
            warnings.append(f"the phrase '{needle}' occurs in a study record; check it is not an invented metric")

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

    if not studies and result.get("status") == "ok":
        errors.append("status ok with zero studies")

    report = {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "checked": {
            "case_id": result.get("case_id"),
            "studies": len(studies),
            "domain_counts": domain_counts,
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
