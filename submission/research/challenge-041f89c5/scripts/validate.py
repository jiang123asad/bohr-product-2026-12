#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the topic/novelty package."""

from __future__ import annotations

import argparse
import json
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

    if result.get("status") not in ("ok", "partial", "empty", "error"):
        errors.append("invalid status")
    if str(result.get("case_id")) != str(K.get_case_id(case)):
        errors.append("case_id mismatch")
    if result.get("challenge_id") != "challenge-041f89c5":
        errors.append("challenge_id mismatch")
    if K.get_contract(case) is not None and result.get("output_contract") != K.get_contract(case):
        errors.append("output_contract not preserved verbatim")
    if result.get("global_novelty_claim") is not False:
        errors.append("global_novelty_claim must be false")
    if result.get("live_search") is not False:
        errors.append("live_search must be false")
    if "supplied prior-work corpus" not in str(result.get("scope", "")):
        errors.append("scope must name the supplied prior-work corpus")

    raw_prior = K.as_records(case, ("prior_work", "prior_works", "related_work",
                                    "related_works", "literature", "papers", "baselines"))
    prior_ids = [str(K.first_value(p, ("paper_id", "id", "doi", "work_id")) or f"W{i + 1:03d}")
                 for i, p in enumerate(raw_prior)]
    out_prior = result.get("prior_work") or []
    out_prior_ids = [str(p.get("paper_id")) for p in out_prior]
    if sorted(prior_ids) != sorted(out_prior_ids):
        errors.append(f"prior-work coverage mismatch: missing={sorted(set(prior_ids) - set(out_prior_ids))[:6]} "
                      f"extra={sorted(set(out_prior_ids) - set(prior_ids))[:6]}")
    input_dois = {str(K.first_value(p, ("doi", "DOI"))).lower()
                  for p in raw_prior if K.first_value(p, ("doi", "DOI"))}
    for work in out_prior:
        if work.get("doi") and str(work["doi"]).lower() not in input_dois:
            errors.append(f"{work.get('paper_id')}: DOI not present in input")

    proposal = case.get("proposal") or case.get("manuscript") or case.get("submission") or {}
    if isinstance(proposal, dict):
        raw_claims = proposal.get("claims") or proposal.get("contributions") or \
            proposal.get("findings") or proposal.get("key_claims") or []
        input_claim_ids = []
        for i, c in enumerate(raw_claims if isinstance(raw_claims, list) else []):
            if isinstance(c, dict):
                input_claim_ids.append(str(c.get("claim_id") or c.get("id") or f"C{i + 1}"))
            else:
                input_claim_ids.append(f"C{i + 1}")
    else:
        input_claim_ids = []
    assessments = result.get("assessments") or []
    out_claim_ids = [str(a.get("claim_id")) for a in assessments]
    if input_claim_ids and sorted(input_claim_ids) != sorted(out_claim_ids):
        errors.append(f"claim coverage mismatch: input={input_claim_ids} output={out_claim_ids}")
    if not assessments:
        errors.append("no claim assessments")

    verdicts = []
    for a in assessments:
        cid = a.get("claim_id")
        if a.get("verdict") not in ("novel", "incremental", "not_novel", "unclear"):
            errors.append(f"{cid}: invalid verdict")
            continue
        verdicts.append(a["verdict"])
        if not (0 <= float(a.get("confidence", -1)) <= 1):
            errors.append(f"{cid}: confidence out of range")
        if not a.get("confidence_basis"):
            errors.append(f"{cid}: missing confidence_basis")
        comps = a.get("comparisons") or []
        if prior_ids and len(comps) != len(prior_ids):
            errors.append(f"{cid}: {len(comps)} comparisons for {len(prior_ids)} prior works")
        comp_ids = [str(c.get("paper_id")) for c in comps]
        if sorted(comp_ids) != sorted(prior_ids):
            errors.append(f"{cid}: comparison prior ids do not match input")
        if comps:
            top = max(float(c.get("coverage", 0)) for c in comps)
            if abs(float(a.get("closest_coverage", -1)) - top) > 0.001:
                errors.append(f"{cid}: closest_coverage does not equal max coverage")
            best = next((c for c in comps if float(c.get("coverage", 0)) == top), None)
            if best and a.get("closest_prior") != best.get("paper_id"):
                errors.append(f"{cid}: closest_prior is not the max-coverage prior")
        for c in comps:
            if c.get("relation") not in ("identical", "overlapping", "related", "distinct"):
                errors.append(f"{cid}/{c.get('paper_id')}: invalid relation")
            cov, jac = float(c.get("coverage", 0)), float(c.get("jaccard", 0))
            expected = "distinct"
            if cov >= 0.80 and jac >= 0.45 and c.get("same_method_family"):
                expected = "identical"
            elif cov >= 0.55 or jac >= 0.35:
                expected = "overlapping"
            elif cov >= 0.30 or jac >= 0.15:
                expected = "related"
            if c.get("relation") != expected:
                errors.append(f"{cid}/{c.get('paper_id')}: relation {c.get('relation')} != {expected}")
        # Verdict consistency with the closest relation and support status.
        if a.get("type") == "performance" and a.get("support_status") == "asserted_without_evidence":
            if a["verdict"] != "unclear":
                errors.append(f"{cid}: unsupported performance claim must be unclear")
        elif comps:
            rel = best.get("relation") if best else "distinct"
            if rel == "identical" and a["verdict"] != "not_novel":
                errors.append(f"{cid}: identical prior must be not_novel")
            if rel == "overlapping" and a["verdict"] not in ("incremental", "not_novel"):
                errors.append(f"{cid}: overlapping prior must be incremental")
        if a.get("support_status") not in ("proposal_evidence_present", "asserted_without_evidence",
                                          "not_assessed"):
            errors.append(f"{cid}: invalid support_status")

    counts = result.get("counts") or {}
    for value, key in (("novel", "novel"), ("incremental", "incremental"),
                       ("not_novel", "not_novel"), ("unclear", "unclear")):
        if counts.get(key) != verdicts.count(value):
            errors.append(f"counts.{key}={counts.get(key)} != {verdicts.count(value)}")
    if counts.get("claims") != len(assessments):
        errors.append("counts.claims mismatch")
    if counts.get("prior_works") != len(prior_ids):
        errors.append("counts.prior_works mismatch")
    if counts.get("comparisons") != sum(len(a.get("comparisons") or []) for a in assessments):
        errors.append("counts.comparisons mismatch")

    if verdicts:
        if all(v == "not_novel" for v in verdicts):
            expected_project = "not_novel"
        elif all(v == "novel" for v in verdicts):
            expected_project = "novel"
        elif all(v == "unclear" for v in verdicts):
            expected_project = "unclear"
        else:
            expected_project = "incremental"
        if result.get("project_verdict") != expected_project:
            errors.append(f"project_verdict={result.get('project_verdict')} != {expected_project}")
    if not (0 <= float(result.get("project_confidence", -1)) <= 1):
        errors.append("project_confidence out of range")
    if result.get("status") == "ok" and "unclear" in verdicts:
        errors.append("status ok with an unclear claim")

    report = {"ok": not errors, "errors": errors, "warnings": warnings,
              "checked": {"claims": len(assessments), "prior_works": len(prior_ids),
                          "comparisons": counts.get("comparisons"),
                          "project_verdict": result.get("project_verdict")}}
    if errors:
        result["validation"] = {"ok": False, "errors": errors}
        K.write_json(result_path, result)
    if args.report:
        K.write_json(Path(args.report), report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
