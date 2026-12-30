#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the cross-section consistency package."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import argue as A  # noqa: E402
import skillkit as K  # noqa: E402

ISSUE_TYPES = ("inconsistent_number", "number_not_in_results", "scope_contradiction",
               "overgeneralization", "policy_overreach", "certainty_overclaim",
               "causal_language", "unmeasured_outcome", "sample_size_mismatch",
               "direction_mismatch", "statistical_inconsistency", "missing_section")
SEVERITIES = ("high", "medium", "low", "info")
CLAIM_LINK_STATUSES = ("supported", "partially_supported", "contradicted",
                       "not_found", "unverified", "assumption")
AIM_STATUSES = ("addressed", "not_addressed")
CORE_SECTIONS = ("abstract", "methods", "results", "discussion", "conclusion")
UNIVERSAL = re.compile(r"\ball\b|\bevery\b|\bany\b|\balways\b|\buniversal|\bregardless\b|"
                       r"所有|全部|任何|普遍", re.I)
CAUSAL = re.compile(r"\bcaus|\bdriv|\bdue to\b|\bbecause\b|\bleads? to\b|\bresults? in\b|"
                    r"\brevers|导致|驱动|因为", re.I)
CERTAINTY = re.compile(r"\bprove|\bdemonstrat|\bestablish|\bconfirm|\bguarantee|"
                       r"\bconclusively|证明|证实|确定", re.I)
POLICY = re.compile(r"\bshould\b|\bmust\b|\brecommend|\bpolicy\b|\bapply\b|"
                    r"应当|必须|建议|推广", re.I)


def parse(case, input_dir):
    manuscript = case.get("manuscript") or case.get("paper") or case.get("document") or {}
    text = ""
    if isinstance(manuscript, dict):
        text = str(K.first_value(manuscript, ("text", "fulltext", "full_text", "body", "content")) or "")
        sections = manuscript.get("sections")
        if not text and isinstance(sections, dict):
            text = "\n\n".join(f"# {k}\n{v}" for k, v in sections.items())
        elif not text and isinstance(sections, list):
            text = "\n\n".join(
                f"# {s.get('title') or s.get('heading') or ''}\n{s.get('text') or ''}"
                if isinstance(s, dict) else str(s) for s in sections)
        path = manuscript.get("path") or manuscript.get("file")
        if path:
            candidate = Path(str(path))
            if not candidate.is_absolute():
                candidate = input_dir / str(path).replace("\\", "/")
            if candidate.exists():
                info = K.extract_text(candidate)
                if info.get("text"):
                    text = info["text"]
    else:
        text = str(manuscript or "")
    aliases = {"abstract": "abstract", "summary": "abstract", "introduction": "introduction",
               "background": "introduction", "methods": "methods", "method": "methods",
               "materials and methods": "methods", "methods and materials": "methods",
               "methodology": "methods", "study design": "methods",
               "experimental design": "methods", "results": "results", "findings": "results",
               "results and discussion": "results", "discussion": "discussion",
               "discussion and conclusion": "discussion", "conclusion": "conclusion",
               "conclusions": "conclusion", "摘要": "abstract", "引言": "introduction",
               "背景": "introduction", "方法": "methods", "材料与方法": "methods",
               "研究方法": "methods", "研究设计": "methods", "结果": "results",
               "结果与讨论": "results", "讨论": "discussion", "结论": "conclusion"}
    units = {}
    sections = {}
    for block in K.segment_document(text, "manuscript", "") if text else []:
        key = aliases.get(K.norm_key(block.get("section") or "Body"), K.norm_key(block.get("section") or "body"))
        sections[key] = True
        sentences = K.sentence_split(block["text"])
        if len(sentences) == 1:
            units[block["locator"]] = (key, sentences[0][2])
            continue
        base = re.sub(r"/s\d+$", "", block["locator"])
        for i, (_, _, sentence) in enumerate(sentences, start=1):
            units[f"{base}/s{i}"] = (key, sentence)
    return text, units, sections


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
    input_dir = case_path.parent if case_path.exists() else Path(".")

    if result.get("status") not in ("ok", "partial", "empty", "error"):
        errors.append("invalid status")
    if str(result.get("case_id")) != str(K.get_case_id(case)):
        errors.append("case_id mismatch")
    if result.get("challenge_id") != "challenge-16d4414d":
        errors.append("challenge_id mismatch")
    contract = K.get_contract(case)
    if contract is not None and result.get("output_contract") != contract:
        errors.append("output_contract not preserved verbatim")
    for key in K.contract_keys(contract):
        if key not in result:
            errors.append(f"contract key was not materialised: {key}")
            continue
        target = K.DEFAULT_CONTRACT_ALIASES.get(key)
        if target and target in result and result.get(key) != result.get(target):
            errors.append(f"contract alias {key} does not equal {target}")
    compliance = result.get("contract_compliance") or {}
    if contract is not None and compliance.get("preserved") is not True:
        errors.append("contract_compliance.preserved is not true")

    text, units, actual_sections = parse(case, input_dir)
    section_rows = result.get("sections") or []
    if sorted(r.get("section") for r in section_rows if r.get("present")) != sorted(actual_sections):
        errors.append(f"section coverage mismatch: {sorted(actual_sections)} vs "
                      f"{sorted(r.get('section') for r in section_rows if r.get('present'))}")
    for row in section_rows:
        if row.get("locator") and row["locator"] not in units:
            errors.append(f"section {row.get('section')}: locator does not resolve")
        if row.get("present") and not row.get("sentences"):
            errors.append(f"section {row.get('section')}: present but zero sentences")

    issues = result.get("issues") or []
    ids = [i.get("issue_id") for i in issues]
    if len(ids) != len(set(ids)):
        errors.append("duplicate issue ids")
    severity_counts = {s: 0 for s in SEVERITIES}
    for issue in issues:
        iid = issue.get("issue_id")
        itype = issue.get("type")
        if itype not in ISSUE_TYPES:
            errors.append(f"{iid}: invalid type {itype}")
        if issue.get("severity") not in SEVERITIES:
            errors.append(f"{iid}: invalid severity")
        else:
            severity_counts[issue["severity"]] += 1
        if not issue.get("finding") or not issue.get("correction"):
            errors.append(f"{iid}: missing finding/correction")
        if not (0 <= float(issue.get("confidence", -1)) <= 1):
            errors.append(f"{iid}: confidence out of range")
        if not issue.get("confidence_basis"):
            errors.append(f"{iid}: missing confidence_basis")
        quotes = issue.get("quotes") or []
        if not quotes and itype != "missing_section":
            errors.append(f"{iid}: no supporting quote")
        for q in quotes:
            loc = q.get("locator")
            if loc not in units:
                errors.append(f"{iid}: locator does not resolve: {loc}")
                continue
            section, sentence = units[loc]
            if K.norm_ws(q.get("text")) not in K.norm_ws(sentence):
                errors.append(f"{iid}: quote is not verbatim")
            if q.get("section") != section and q.get("section") not in ("body",):
                errors.append(f"{iid}: quoted section {q.get('section')} != locator section {section}")

        joined = " ".join(q.get("text") or "" for q in quotes)
        if itype == "inconsistent_number":
            values = {round(q["value"], 8) for q in A.quantities_in(joined)}
            if len(values) < 2:
                errors.append(f"{iid}: inconsistent_number needs two distinct numeric values")
        if itype in ("scope_contradiction", "overgeneralization") and not UNIVERSAL.search(joined):
            errors.append(f"{iid}: universal claim without a universal cue")
        if itype == "certainty_overclaim" and not CERTAINTY.search(joined):
            errors.append(f"{iid}: certainty issue without a certainty cue")
        if itype == "causal_language" and not CAUSAL.search(joined):
            errors.append(f"{iid}: causal issue without a causal cue")
        if itype == "policy_overreach" and not POLICY.search(joined):
            errors.append(f"{iid}: policy issue without a policy cue")
        if itype == "unmeasured_outcome" and "degradation" not in joined.lower():
            errors.append(f"{iid}: unmeasured outcome does not reference the outcome")
        if itype == "number_not_in_results":
            value = re.search(r"(\d+(?:\.\d+)?)\s*%", joined)
            if not value:
                errors.append(f"{iid}: missing percentage")
            else:
                result_text = " ".join(u[1] for u in units.values() if u[0] == "results")
                if re.search(rf"{re.escape(value.group(1))}\s*%", result_text):
                    errors.append(f"{iid}: value is present in results")
        if itype == "direction_mismatch":
            dirs = [A.direction(q.get("text") or "") for q in quotes]
            dirs = [d for d in dirs if d is not None]
            if len(quotes) < 2 or len(dirs) < 2 or len(set(dirs)) < 2:
                errors.append(f"{iid}: direction_mismatch needs two quotes with different directions")
        if itype == "statistical_inconsistency":
            if not re.search(r"\bp\s*=", joined, re.I):
                errors.append(f"{iid}: statistical issue without an exact p-value")
            if not (A.POS_SIG.search(joined) or A.NEG_SIG.search(joined)):
                errors.append(f"{iid}: statistical issue without a significance cue")

    for pct in re.findall(r"(\d+(?:\.\d+)?)\s*%", " ".join(
            q.get("text") or "" for i in issues for q in i.get("quotes") or [])):
        if f"{pct}%" not in text.replace(" %", "%"):
            errors.append(f"percentage {pct}% is not present in the manuscript")

    claims = result.get("claims") or []
    for claim in claims:
        loc = claim.get("locator")
        if loc not in units:
            errors.append(f"{claim.get('claim_id')}: claim locator does not resolve")
        elif K.norm_ws(claim.get("text")) not in K.norm_ws(units[loc][1]):
            errors.append(f"{claim.get('claim_id')}: claim text is not verbatim")
        if claim.get("section") not in actual_sections:
            errors.append(f"{claim.get('claim_id')}: unknown section")

    claim_by_id = {c.get("claim_id"): c for c in claims}
    claim_evidence = result.get("claim_evidence") or []
    link_ids = [row.get("link_id") for row in claim_evidence]
    if len(link_ids) != len(set(link_ids)):
        errors.append("duplicate claim_evidence link ids")
    for row in claim_evidence:
        lid = row.get("link_id")
        if row.get("status") not in CLAIM_LINK_STATUSES:
            errors.append(f"{lid}: invalid claim evidence status")
        claim = claim_by_id.get(row.get("claim_id"))
        if not claim:
            errors.append(f"{lid}: unknown claim_id")
        else:
            if row.get("claim_locator") != claim.get("locator"):
                errors.append(f"{lid}: claim locator differs from claims.csv")
            if row.get("claim_text") != claim.get("text"):
                errors.append(f"{lid}: claim text differs from claims.csv")
        loc = row.get("claim_locator")
        if loc not in units:
            errors.append(f"{lid}: claim locator does not resolve")
        elif K.norm_ws(row.get("claim_text")) not in K.norm_ws(units[loc][1]):
            errors.append(f"{lid}: claim text is not verbatim")
        eloc = row.get("evidence_locator")
        if eloc:
            if eloc not in units:
                errors.append(f"{lid}: evidence locator does not resolve")
            else:
                esec, esent = units[eloc]
                if K.norm_ws(row.get("evidence_text")) not in K.norm_ws(esent):
                    errors.append(f"{lid}: evidence text is not verbatim")
                if row.get("evidence_section") != esec:
                    errors.append(f"{lid}: evidence section != locator section")
        elif row.get("status") in ("supported", "partially_supported", "contradicted"):
            errors.append(f"{lid}: {row.get('status')} link has no evidence locator")
        if not row.get("reason"):
            errors.append(f"{lid}: missing reason")
        if not (0 <= float(row.get("confidence", -1)) <= 1):
            errors.append(f"{lid}: confidence out of range")

    aims = result.get("aims") or []
    aim_ids = [row.get("aim_id") for row in aims]
    if len(aim_ids) != len(set(aim_ids)):
        errors.append("duplicate aim ids")
    for row in aims:
        aid = row.get("aim_id")
        if row.get("status") not in AIM_STATUSES:
            errors.append(f"{aid}: invalid aim status")
        loc = row.get("locator")
        if loc not in units:
            errors.append(f"{aid}: aim locator does not resolve")
        elif K.norm_ws(row.get("text")) not in K.norm_ws(units[loc][1]):
            errors.append(f"{aid}: aim text is not verbatim")
        eloc = row.get("evidence_locator")
        if row.get("status") == "addressed":
            if not eloc or eloc not in units:
                errors.append(f"{aid}: addressed aim needs a resolving evidence locator")
            elif K.norm_ws(row.get("evidence_text")) not in K.norm_ws(units[eloc][1]):
                errors.append(f"{aid}: aim evidence is not verbatim")
        elif eloc:
            errors.append(f"{aid}: not_addressed aim should not carry evidence")

    review_gaps = result.get("review_gaps") or []
    for gap in review_gaps:
        if gap.get("kind") not in ("claim_evidence", "aim_delivery"):
            errors.append(f"review gap has invalid kind: {gap.get('kind')}")
        if gap.get("locator") and gap["locator"] not in units:
            errors.append(f"review gap locator does not resolve: {gap.get('locator')}")
    if result.get("status") == "ok" and review_gaps:
        errors.append("status ok with review_gaps")
    if not isinstance(result.get("not_checked"), list):
        errors.append("not_checked is not a list")

    counts = result.get("counts") or {}
    for key, value in (("issues", len(issues)), ("claims", len(claims)),
                       ("sections_present", len(actual_sections)),
                       ("sections_missing", sum(
                           1 for s in CORE_SECTIONS if s not in actual_sections)),
                       ("high", severity_counts["high"]),
                       ("medium", severity_counts["medium"]),
                       ("low", severity_counts["low"]),
                       ("checks", len(result.get("checks") or []))):
        if counts.get(key) != value:
            errors.append(f"counts.{key}={counts.get(key)} != {value}")
    expected_overall = ("high" if severity_counts["high"] else
                        "medium" if severity_counts["medium"] else
                        "low" if severity_counts["low"] else "none")
    if result.get("overall") != expected_overall:
        errors.append(f"overall={result.get('overall')} != {expected_overall}")
    if result.get("status") == "ok" and issues:
        errors.append("status ok with issues")

    report = {"ok": not errors, "errors": errors, "warnings": warnings,
              "checked": {"sections": len(actual_sections), "claims": len(claims),
                          "issues": len(issues), "claim_evidence": len(claim_evidence),
                          "aims": len(aims), "high": severity_counts["high"],
                          "medium": severity_counts["medium"],
                          "overall": result.get("overall")}}
    result["validation"] = {"ok": not errors, "errors": errors,
                            "warnings": warnings, "checked": report["checked"]}
    K.write_json(result_path, result)
    if args.report:
        K.write_json(Path(args.report), report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
