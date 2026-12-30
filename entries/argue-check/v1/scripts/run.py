#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Cross-section argument consistency review.

Compares the abstract, results, discussion and conclusion of a manuscript:
numbers, direction, scope, certainty, causal language and recommendations.
Every issue carries the involved section quotes and locators plus a correction.

Usage:
    python run.py --input /input/case.json --task /input/task.md --out /app/output
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import argue as A  # noqa: E402
import skillkit as K  # noqa: E402

CHALLENGE_ID = "challenge-16d4414d"

SECTION_ALIASES = {
    "abstract": "abstract", "summary": "abstract",
    "introduction": "introduction", "background": "introduction",
    "methods": "methods", "method": "methods", "materials and methods": "methods",
    "methods and materials": "methods", "methodology": "methods",
    "study design": "methods", "experimental design": "methods",
    "results": "results", "findings": "results",
    "results and discussion": "results",
    "discussion": "discussion", "discussion and conclusion": "discussion",
    "conclusion": "conclusion", "conclusions": "conclusion",
    "摘要": "abstract", "引言": "introduction", "背景": "introduction",
    "方法": "methods", "材料与方法": "methods", "研究方法": "methods",
    "研究设计": "methods", "结果": "results", "结果与讨论": "results",
    "讨论": "discussion", "结论": "conclusion",
}
CORE_SECTIONS = ("abstract", "methods", "results", "discussion", "conclusion")
OUTCOMES = ("soil organic carbon", "soil carbon", "dissolved organic carbon",
            "soil degradation", "degradation", "leaching", "respiration", "soc")
UNIVERSAL = A.UNIVERSAL
CAUSAL = A.CAUSAL
CERTAINTY = A.CERTAINTY
HEDGE = re.compile(r"\bsuggest|\bmay\b|\bmight\b|\bpotential|\bpossible|"
                   r"\bassociated\b|提示|可能|相关", re.I)
POLICY = A.POLICY
LIMIT_CUE = A.LIMIT_CUE
MECHANISM = A.MECHANISM


def split_sections(case, input_dir):
    manuscript = case.get("manuscript") or case.get("paper") or case.get("document") or {}
    title = ""
    text = ""
    if isinstance(manuscript, dict):
        title = str(K.first_value(manuscript, ("title", "paper_title")) or "")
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

    grouped = {}
    for block in K.segment_document(text, "manuscript", "") if text else []:
        raw = block.get("section") or "Body"
        key = SECTION_ALIASES.get(K.norm_key(raw), K.norm_key(raw))
        sentences = K.sentence_split(block["text"])
        if len(sentences) == 1:
            grouped.setdefault(key, []).append({
                "text": sentences[0][2],
                "locator": block["locator"],
                "section_raw": raw,
            })
            continue
        base = re.sub(r"/s\d+$", "", block["locator"])
        for i, (_, _, sentence) in enumerate(sentences, start=1):
            grouped.setdefault(key, []).append({
                "text": sentence,
                "locator": f"{base}/s{i}",
                "section_raw": raw,
            })
    return {"title": title, "text": text, "sections": grouped}


def direction(text):
    return A.direction(text)


def outcome_of(text):
    low = text.lower()
    for outcome in OUTCOMES:
        if outcome in low:
            return outcome
    return "unspecified"


def numbers_in(text):
    out = []
    for match in re.finditer(r"(\d+(?:\.\d+)?)\s*%", text or ""):
        out.append({"value": float(match.group(1)), "raw": match.group(0).strip(),
                    "metric": outcome_of(text)})
    return out


def claim_type(text):
    types = []
    if A.quantities_in(text):
        types.append("numeric")
    if UNIVERSAL.search(text):
        types.append("universal")
    if CAUSAL.search(text):
        types.append("causal")
    if CERTAINTY.search(text):
        types.append("certainty")
    if HEDGE.search(text):
        types.append("hedged")
    if POLICY.search(text):
        types.append("recommendation")
    return types or ["descriptive"]


def collect_claims(sections):
    claims = []
    for section in ("abstract", "results", "discussion", "conclusion"):
        for unit in sections.get(section, []):
            claims.append({
                "claim_id": f"A{len(claims) + 1:02d}",
                "section": section,
                "text": unit["text"],
                "locator": unit["locator"],
                "types": claim_type(unit["text"]),
                "direction": direction(unit["text"]),
                "numbers": numbers_in(unit["text"]),
                "quantities": A.quantities_in(unit["text"]),
                "hypothetical": A.is_hypothetical(unit["text"]),
                "attributed_other": A.is_attributed_other(unit["text"]),
            })
    return claims


def add_issue(issues, seen, issue_type, severity, sections, quotes, finding, correction,
              confidence=0.8, basis=None):
    key = (issue_type, tuple(q["locator"] for q in quotes), finding)
    if key in seen:
        return
    seen.add(key)
    issues.append({
        "issue_id": f"C{len(issues) + 1:03d}",
        "type": issue_type,
        "severity": severity,
        "sections": sections,
        "quotes": quotes,
        "finding": finding,
        "correction": correction,
        "confidence": confidence,
        "confidence_basis": basis or ["quoted manuscript sentences"],
    })


def review(sections):
    issues, seen = [], set()
    checks = []

    def quote(section, unit):
        return {"section": section, "locator": unit["locator"], "text": unit["text"]}

    # 1. Abstract vs results numbers, same metric.
    abstract_units = sections.get("abstract", [])
    result_units = sections.get("results", [])
    discussion_units = sections.get("discussion", [])
    conclusion_units = sections.get("conclusion", [])
    result_nums = [(unit, n) for unit in result_units for n in numbers_in(unit["text"])]
    abstract_pairs, discussion_pairs = [], []
    for unit in abstract_units:
        if A.is_hypothetical(unit["text"]) or A.is_attributed_other(unit["text"]):
            continue
        for num in numbers_in(unit["text"]):
            matches = [(ru, rn) for ru, rn in result_nums
                       if num["metric"] != "unspecified" and rn["metric"] == num["metric"]]
            if not matches:
                continue
            ru, rn = matches[0]
            abstract_pairs.append((unit, num, ru, rn))
            if abs(num["value"] - rn["value"]) > 1e-9:
                add_issue(issues, seen, "inconsistent_number", "high",
                          ["abstract", "results"],
                          [quote("abstract", unit), quote("results", ru)],
                          f"Abstract reports {num['raw']} for {num['metric']}, but the results "
                          f"report {rn['raw']} for the same outcome.",
                          "Use the results value in the abstract, or explain the discrepancy.",
                          0.9)
    for unit in discussion_units:
        if A.is_hypothetical(unit["text"]) or A.is_attributed_other(unit["text"]):
            continue
        for num in numbers_in(unit["text"]):
            matches = [(ru, rn) for ru, rn in result_nums
                       if num["metric"] != "unspecified" and rn["metric"] == num["metric"]]
            if not matches:
                if num["metric"] == "unspecified" and result_nums and not any(
                        abs(num["value"] - rn["value"]) < 1e-9 for _, rn in result_nums):
                    # Require a real topic/action overlap before comparing against a
                    # result sentence; otherwise "18% of surveyed doctors" could be
                    # compared with an unrelated 15% soil result.
                    ranked = []
                    for ru, rn in result_nums:
                        ov = A.overlap(unit["text"], ru["text"])
                        if ov["shared_count"] >= 1:
                            ranked.append((ov["shared_count"] + ov["coverage"], ru, rn, ov))
                    if not ranked:
                        continue
                    ranked.sort(key=lambda item: item[0], reverse=True)
                    _, ru, rn, ov = ranked[0]
                    add_issue(issues, seen, "number_not_in_results", "high",
                              ["discussion", "results"],
                              [quote("discussion", unit), quote("results", ru)],
                              f"Discussion reports {num['raw']}, which does not appear in the "
                              f"matched results sentence (reported value: {rn['raw']}).",
                              "Use the value reported in the results, or explain where it comes from.",
                              0.75)
                continue
            ru, rn = matches[0]
            discussion_pairs.append((unit, num, ru, rn))
            if abs(num["value"] - rn["value"]) > 1e-9:
                add_issue(issues, seen, "inconsistent_number", "high",
                          ["discussion", "results"],
                          [quote("discussion", unit), quote("results", ru)],
                          f"Discussion repeats {num['raw']} for {num['metric']}, while the results "
                          f"report {rn['raw']}.",
                          "Align the discussion with the reported result and correct the number.",
                          0.9)
    # Generic same-kind/same-label numeric comparison for outcomes outside the
    # legacy soil vocabulary (p-values, effect measures, other percentages).
    for item in A.generic_number_conflicts(sections, issues):
        sec = item["source_section"]
        q1, q2 = item["q1"], item["q2"]
        add_issue(issues, seen, "inconsistent_number", "high",
                  [sec, "results"],
                  [quote(sec, item["unit"]), quote("results", item["result_unit"])],
                  f"{sec.capitalize()} reports {q1['raw']} for '{q1['metric']}', while the "
                  f"matched results sentence reports {q2['raw']} for the same measure.",
                  "Align the value across sections, or state why the two values use different "
                  "definitions, models or populations.", 0.85,
                  basis=["same quantity kind and local measure label",
                         "verbatim sentences from two sections"])
    checks.append({"check": "abstract_results_numbers", "status": "fail" if any(
        i["type"] == "inconsistent_number" and "abstract" in i["sections"] for i in issues) else "pass",
        "detail": f"{len(abstract_pairs)} comparable abstract-result number pair(s)"})
    checks.append({"check": "discussion_results_numbers", "status": "fail" if any(
        i["type"] in ("inconsistent_number", "number_not_in_results") and "discussion" in i["sections"]
        for i in issues) else "pass",
        "detail": f"{len(discussion_pairs)} comparable discussion-result number pair(s)"})

    # 2. Abstract universal vs limited results.
    limited = [u for u in result_units if LIMIT_CUE.search(u["text"])]
    for unit in abstract_units:
        if A.is_hypothetical(unit["text"]) or A.is_attributed_other(unit["text"]):
            continue
        if UNIVERSAL.search(unit["text"]):
            if limited:
                add_issue(issues, seen, "scope_contradiction", "high",
                          ["abstract", "results"],
                          [quote("abstract", unit), quote("results", limited[0])],
                          "The abstract makes a universal claim while the results report a "
                          "limited or null finding.",
                          "Restrict the abstract claim to the studied soil/site/depth, or report "
                          "evidence covering the claimed scope.",
                          0.85)
            else:
                add_issue(issues, seen, "overgeneralization", "medium",
                          ["abstract"], [quote("abstract", unit)],
                          "The abstract makes a universal claim without results covering that scope.",
                          "Qualify the claim to the observed population, site and depth.", 0.7)

    # 3. Conclusion universal and policy claims.
    for unit in conclusion_units:
        if A.is_hypothetical(unit["text"]) or A.is_attributed_other(unit["text"]):
            continue
        if UNIVERSAL.search(unit["text"]):
            add_issue(issues, seen, "overgeneralization", "high",
                      ["conclusion"], [quote("conclusion", unit)],
                      "The conclusion generalises beyond the reported single-site/short-term evidence.",
                      "Limit the conclusion to the studied system and state the boundary conditions.",
                      0.85)
        if POLICY.search(unit["text"]):
            add_issue(issues, seen, "policy_overreach", "medium",
                      ["conclusion"], [quote("conclusion", unit)],
                      "The conclusion makes an application recommendation not tested by the study.",
                      "Separate evidence from recommendation and state what implementation evidence is missing.",
                      0.75)

    # 4. Certainty escalation.
    for section in ("abstract", "conclusion"):
        for unit in sections.get(section, []):
            if A.is_hypothetical(unit["text"]) or A.is_attributed_other(unit["text"]):
                continue
            if CERTAINTY.search(unit["text"]):
                candidates = []
                for ru in result_units:
                    if direction(ru["text"]) is None:
                        continue
                    ov = A.overlap(unit["text"], ru["text"])
                    score = ov["shared_count"] + ov["coverage"]
                    candidates.append((score, ru))
                evidence_unit = max(candidates, key=lambda item: item[0])[1] if candidates else None
                if evidence_unit and A.overlap(unit["text"], evidence_unit["text"])["shared_count"] == 0:
                    evidence_unit = None
                quotes = [quote(section, unit)] + ([quote("results", evidence_unit)] if evidence_unit else [])
                add_issue(issues, seen, "certainty_overclaim", "high" if section == "abstract" else "medium",
                          [section] + (["results"] if evidence_unit else []), quotes,
                          f"The {section} uses certainty language ('proves/demonstrates') that the "
                          "reported result does not support.",
                          "Replace certainty language with the strength of evidence actually reported "
                          "(e.g., 'was associated with' or 'increased at this site').", 0.8)

    # 5. Causal language without mechanism evidence.
    mechanism = [u for u in result_units if MECHANISM.search(u["text"])]
    if not mechanism:
        for section in ("discussion", "conclusion"):
            for unit in sections.get(section, []):
                if A.is_hypothetical(unit["text"]) or A.is_attributed_other(unit["text"]):
                    continue
                if CAUSAL.search(unit["text"]):
                    add_issue(issues, seen, "causal_language", "medium",
                              [section], [quote(section, unit)],
                              f"The {section} uses causal language, but the results section reports "
                              "no mechanism or mediation analysis.",
                              "Use associational language or report a mechanism test before causal wording.",
                              0.75)

    # 6. Outcome not measured in results.
    result_text = " ".join(u["text"] for u in result_units).lower()
    for section in ("abstract", "conclusion"):
        for unit in sections.get(section, []):
            if A.is_hypothetical(unit["text"]) or A.is_attributed_other(unit["text"]):
                continue
            for outcome in OUTCOMES:
                if outcome == "soil degradation":
                    continue
                if outcome == "degradation" and outcome in unit["text"].lower():
                    not_measured = re.search(r"degradation[^.]{0,40}(not measured|not assessed|"
                                             r"未测量|未评估)", result_text, re.I)
                    if "degradation" not in result_text or not_measured:
                        add_issue(issues, seen, "unmeasured_outcome", "high",
                                  [section], [quote(section, unit)],
                                  f"The {section} claims an effect on '{outcome}', but the results "
                                  "section reports no measurement of that outcome.",
                                  "Remove the outcome claim or report the measurement that supports it.",
                                  0.85)

    # 7. Methods vs results sample size.
    methods_units = sections.get("methods", [])
    methods_text = " ".join(u["text"] for u in methods_units)
    methods_n = [int(x) for x in re.findall(r"\b[nN]\s*=\s*(\d+)", methods_text)]
    n_unit = (r"(?:plots?|participants?|samples?|sites?|patients?|adults?|"
              r"subjects?|children|animals?|cases?|cohorts?|schools?|villages?|"
              r"fields?|cent(?:er|re)s?)")
    methods_n += [int(x) for x in re.findall(rf"\b(\d+)\s+{n_unit}\b", methods_text, re.I)]
    result_text_raw = " ".join(u["text"] for u in result_units)
    result_n = [int(x) for x in re.findall(r"\b[nN]\s*=\s*(\d+)", result_text_raw)]
    result_n += [int(x) for x in re.findall(rf"\b(\d+)\s+{n_unit}\b", result_text_raw, re.I)]
    if methods_n and result_n and set(result_n).isdisjoint(set(methods_n)):
        n_pat = re.compile(rf"\b[nN]\s*=\s*\d+|\b\d+\s+{n_unit}\b", re.I)
        m_unit = next((u for u in methods_units if n_pat.search(u["text"])), methods_units[0])
        r_unit = next((u for u in result_units if n_pat.search(u["text"])), result_units[0])
        add_issue(issues, seen, "sample_size_mismatch", "medium",
                  ["methods", "results"],
                  [quote("methods", m_unit), quote("results", r_unit)],
                  f"Methods report n={sorted(set(methods_n))}, results report n={sorted(set(result_n))}.",
                  "Reconcile the analysed sample size and account for exclusions.", 0.8)
    checks.append({"check": "methods_results_sample_size",
                   "status": "fail" if any(i["type"] == "sample_size_mismatch" for i in issues)
                   else ("pass" if methods_n else "not_applicable"),
                   "detail": f"methods n={methods_n}, results n={result_n}"})

    # 8. Section presence.
    present = [s for s in CORE_SECTIONS + tuple(k for k in sections if k not in CORE_SECTIONS)
               if sections.get(s)]
    missing = [s for s in CORE_SECTIONS if not sections.get(s)]
    if missing:
        add_issue(issues, seen, "missing_section", "medium", missing,
                  [], f"Missing core section(s): {', '.join(missing)}.",
                  "Add the missing section or state explicitly that it is not applicable.", 0.9)
    checks.append({"check": "section_presence", "status": "fail" if missing else "pass",
                   "detail": f"present={present}"})

    # 9. Same-topic direction reversal between summary/discussion and results.
    for item in A.direction_conflicts(sections):
        sec = item["source_section"]
        label = {1: "increase/higher", -1: "decrease/lower", 0: "null/no change"}.get(item["d1"], "unclear")
        rlabel = {1: "increase/higher", -1: "decrease/lower", 0: "null/no change"}.get(item["d2"], "unclear")
        add_issue(issues, seen, "direction_mismatch", "high",
                  [sec, "results"],
                  [quote(sec, item["unit"]), quote("results", item["result_unit"])],
                  f"The {sec} reports a {label} direction for a shared topic, while the matched "
                  f"results sentence reports {rlabel}.",
                  "Make the direction identical in both sections; if subgroups differ, name the "
                  "subgroup and report both outcomes instead of a blanket direction.", 0.82,
                  basis=["shared topic terms", "opposing or null direction cues"])

    # 10. Unambiguous significance versus p-value clashes.
    for item in A.statistical_conflicts(sections):
        sec = item["section"]
        unit = item["unit"]
        quotes = [quote(sec, unit)]
        sections_list = [sec]
        if item.get("evidence_unit"):
            quotes.append(quote(item.get("evidence_section", "results"), item["evidence_unit"]))
            sections_list.append(item.get("evidence_section", "results"))
        add_issue(issues, seen, "statistical_inconsistency", "high",
                  sections_list, quotes, item["finding"],
                  "Align the significance wording with the reported p-value and stated alpha, "
                  "or report the test and threshold that justify the claim.", 0.8,
                  basis=["significance cue and exact p-value in the quoted evidence"])

    severity_counts = {s: sum(1 for i in issues if i["severity"] == s)
                       for s in ("high", "medium", "low", "info")}
    if severity_counts["high"]:
        overall = "high"
    elif severity_counts["medium"]:
        overall = "medium"
    elif severity_counts["low"]:
        overall = "low"
    else:
        overall = "none"
    return {"issues": issues, "checks": checks, "severity_counts": severity_counts,
            "overall": overall, "present_sections": present, "missing_sections": missing}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Cross-section argument consistency review")
    parser.add_argument("--input", default="/input/case.json")
    parser.add_argument("--task", default="/input/task.md")
    parser.add_argument("--out", default="/app/output")
    parser.add_argument("--stage", default="prepare", choices=("prepare", "finalize"))
    args = parser.parse_args(argv)

    case_path = Path(args.input)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    case, err = K.load_case(case_path)
    case_id = K.get_case_id(case) if case else "unknown"
    if err:
        K.error_result(out_dir, case, case_id, CHALLENGE_ID, err)
        print(err)
        return 2
    input_dir = case_path.parent
    data = split_sections(case, input_dir)
    result = K.result_skeleton(case_id, CHALLENGE_ID, K.get_contract(case))

    if not data["sections"]:
        result["status"] = "empty"
        result["summary"] = "No manuscript sections were supplied; consistency cannot be checked."
        result["counts"] = {"sections_present": 0, "sections_missing": len(CORE_SECTIONS),
                            "claims": 0, "issues": 0, "high": 0, "medium": 0,
                            "low": 0, "checks": 0}
        result["sections"] = []
        result["claims"] = []
        result["issues"] = []
        result["checks"] = []
        result["severity_counts"] = {"high": 0, "medium": 0, "low": 0, "info": 0}
        result["overall"] = "none"
        result["missing_sections"] = list(CORE_SECTIONS)
        result["not_checked"] = ["No manuscript text was available; no review facet was checked."]
        K.finalize(result, out_dir, case, input_dir, summary=result["summary"])
        return 0

    review_data = review(data["sections"])
    claims = collect_claims(data["sections"])
    issues = review_data["issues"]
    claim_evidence = A.build_claim_evidence(claims, data["sections"])
    aims = A.build_aims(data["sections"])

    def locator_has_issue(locator):
        return any(q.get("locator") == locator for issue in issues
                   for q in issue.get("quotes") or [])

    ce_statuses = ("supported", "partially_supported", "contradicted",
                   "not_found", "unverified", "assumption")
    ce_counts = {status: sum(1 for row in claim_evidence if row["status"] == status)
                 for status in ce_statuses}
    aim_counts = {
        "extracted": len(aims),
        "addressed": sum(1 for row in aims if row["status"] == "addressed"),
        "not_addressed": sum(1 for row in aims if row["status"] == "not_addressed"),
    }
    review_gaps = []
    for row in claim_evidence:
        if row["status"] in ("not_found", "unverified", "contradicted") and \
                not locator_has_issue(row["claim_locator"]):
            review_gaps.append({
                "kind": "claim_evidence",
                "id": row["link_id"],
                "claim_id": row["claim_id"],
                "status": row["status"],
                "locator": row["claim_locator"],
                "reason": row["reason"],
            })
    for row in aims:
        if row["status"] == "not_addressed":
            review_gaps.append({
                "kind": "aim_delivery",
                "id": row["aim_id"],
                "status": "not_addressed",
                "locator": row["locator"],
                "reason": "No results/discussion sentence matched the stated aim closely enough.",
            })

    section_rows = []
    for key in CORE_SECTIONS + tuple(k for k in data["sections"] if k not in CORE_SECTIONS):
        units = data["sections"].get(key, [])
        section_rows.append({
            "section": key,
            "present": bool(units),
            "sentences": len(units),
            "words": sum(len(u["text"].split()) for u in units),
            "numbers": sum(len(A.quantities_in(u["text"])) for u in units),
            "universal_sentences": sum(1 for u in units if UNIVERSAL.search(u["text"])),
            "causal_sentences": sum(1 for u in units if CAUSAL.search(u["text"])),
            "certainty_sentences": sum(1 for u in units if CERTAINTY.search(u["text"])),
            "locator": units[0]["locator"] if units else None,
        })

    not_checked = [
        "External literature and citation support: no reference corpus was supplied or verified.",
        "Raw data, code, tables/figures and statistical recomputation: not re-analysed.",
    ]
    if review_data["missing_sections"]:
        not_checked.append(
            "Missing section(s) not checked: " + ", ".join(review_data["missing_sections"]) + ".")

    result.update({
        "status": "partial" if (issues or review_gaps) else "ok",
        "manuscript_title": data["title"],
        "sections": section_rows,
        "claims": claims,
        "issues": issues,
        "checks": review_data["checks"],
        "severity_counts": review_data["severity_counts"],
        "overall": review_data["overall"],
        "missing_sections": review_data["missing_sections"],
        "counts": {
            "sections_present": len(review_data["present_sections"]),
            "sections_missing": len(review_data["missing_sections"]),
            "claims": len(claims),
            "issues": len(issues),
            "high": review_data["severity_counts"]["high"],
            "medium": review_data["severity_counts"]["medium"],
            "low": review_data["severity_counts"]["low"],
            "checks": len(review_data["checks"]),
        },
        "claim_evidence": claim_evidence,
        "claim_evidence_counts": ce_counts,
        "aims": aims,
        "aims_counts": aim_counts,
        "review_gaps": review_gaps,
        "not_checked": not_checked,
        "outputs": {"report": "consistency_report.md", "issues": "issues.csv",
                    "sections": "sections.csv", "claims": "claims.csv",
                    "claim_evidence": "claim_evidence.csv", "aims": "aims.csv"},
    })

    issue_rows = []
    for issue in issues:
        primary = issue["quotes"][0] if issue["quotes"] else {}
        issue_rows.append({
            "issue_id": issue["issue_id"], "type": issue["type"],
            "severity": issue["severity"], "sections": "; ".join(issue["sections"]),
            "locator": primary.get("locator"), "quote": primary.get("text"),
            "finding": issue["finding"], "correction": issue["correction"],
            "confidence": issue["confidence"],
        })
    K.write_csv(out_dir / "issues.csv", issue_rows,
                ["issue_id", "type", "severity", "sections", "locator", "quote",
                 "finding", "correction", "confidence"])
    K.write_csv(out_dir / "sections.csv", section_rows,
                ["section", "present", "sentences", "words", "numbers",
                 "universal_sentences", "causal_sentences", "certainty_sentences", "locator"])
    K.write_csv(out_dir / "claims.csv", claims,
                ["claim_id", "section", "text", "locator", "types", "direction", "numbers",
                 "quantities", "hypothetical", "attributed_other"])
    K.write_csv(out_dir / "claim_evidence.csv", claim_evidence,
                ["link_id", "claim_id", "claim_section", "claim_locator", "claim_text",
                 "status", "evidence_section", "evidence_locator", "evidence_text",
                 "reason", "confidence"])
    K.write_csv(out_dir / "aims.csv", aims,
                ["aim_id", "locator", "status", "evidence_section", "evidence_locator",
                 "evidence_text", "text", "confidence"])

    lines = [f"# Argument consistency review — {case_id}", "",
             f"**Overall:** `{review_data['overall']}` · "
             f"**Sections present:** {', '.join(review_data['present_sections']) or 'none'} · "
             f"**Claim links:** {len(claim_evidence)} · **Review gaps:** {len(review_gaps)}", "",
             "## Checks", "",
             K.md_table(review_data["checks"], ["check", "status", "detail"],
                        ["Check", "Status", "Detail"]), "",
             "## Section map", "",
             K.md_table(section_rows, ["section", "present", "sentences", "words", "numbers",
                                       "universal_sentences", "causal_sentences"],
                        ["Section", "Present", "Sentences", "Words", "Numbers",
                         "Universal", "Causal"]), "",
             "## Claim–evidence ledger", ""]
    if claim_evidence:
        lines.append(K.md_table(
            claim_evidence,
            ["link_id", "claim_id", "claim_section", "status", "evidence_locator", "reason"],
            ["Link", "Claim", "Section", "Status", "Evidence locator", "Reason"]))
    else:
        lines.append("No summary claim could be linked to a candidate evidence sentence.")
    lines += ["", "## Aim coverage", ""]
    if aims:
        lines.append(K.md_table(aims, ["aim_id", "status", "locator", "evidence_locator", "text"],
                                ["Aim", "Status", "Locator", "Evidence locator", "Text"]))
    else:
        lines.append("No explicit aim/objective sentence was detected in the introduction.")
    lines += ["", "## Review gaps (not confirmed issues)", ""]
    if review_gaps:
        lines.append(K.md_table(review_gaps, ["id", "kind", "status", "locator", "reason"],
                                ["ID", "Kind", "Status", "Locator", "Reason"]))
    else:
        lines.append("None. Unconfirmed evidence gaps are not promoted to issues.")
    lines += ["", "## Issues", ""]
    for issue in issues:
        lines.append(f"### {issue['issue_id']} · {issue['type']} · {issue['severity']}")
        lines.append("")
        lines.append(issue["finding"])
        lines.append("")
        for q in issue["quotes"]:
            lines.append(f"> [{q['section']}] {q['text']}")
            lines.append("")
            lines.append(f"`{q['locator']}`")
            lines.append("")
        lines.append(f"**Correction.** {issue['correction']}")
        lines.append("")
    lines += ["## Not checked", ""] + [f"- {item}" for item in not_checked]
    lines += ["", "## Limits", "",
              "- Compares only the supplied sections; no external facts or citations are verified.",
              "- Claim links are conservative lexical candidates, not semantic entailment proof.",
              "- A missing section may be a formatting choice; it is flagged for the author to resolve.",
              "- No judgement of novelty, importance or ethics."]
    K.write_text(out_dir / "consistency_report.md", "\n".join(lines))

    result["evidence"] = []
    for issue in issues:
        for q in issue.get("quotes") or []:
            result["evidence"].append({
                "issue_id": issue["issue_id"], "claim": issue["finding"],
                "source": "manuscript", "section": q.get("section"),
                "locator": q.get("locator"), "quote": q.get("text"),
            })
    for row in claim_evidence:
        if row.get("evidence_locator"):
            result["evidence"].append({
                "link_id": row["link_id"], "claim": row["claim_text"],
                "source": "claim_evidence", "section": row["evidence_section"],
                "locator": row["evidence_locator"], "quote": row["evidence_text"],
                "status": row["status"],
            })
    if review_data["missing_sections"]:
        result["uncertainty"].append(
            f"Core section(s) missing: {', '.join(review_data['missing_sections'])}.")
    if not issues:
        result["uncertainty"].append(
            "No cue-based inconsistency was found; this is not a guarantee of argument validity.")
    if review_gaps:
        result["uncertainty"].append(
            f"{len(review_gaps)} claim/aim link(s) remain unresolved and are listed in review_gaps, "
            "not promoted to confirmed issues.")
    if aim_counts["not_addressed"]:
        result["uncertainty"].append(
            f"{aim_counts['not_addressed']} stated aim(s) were not matched to a results/discussion sentence.")
    result["uncertainty"].append(
        "Review is limited to the supplied manuscript; no external verification or re-analysis.")
    result["summary"] = (
        f"Mapped {len(section_rows)} sections and {len(claims)} claims; "
        f"{len(issues)} issue(s): {review_data['severity_counts']['high']} high, "
        f"{review_data['severity_counts']['medium']} medium, "
        f"{review_data['severity_counts']['low']} low; overall={review_data['overall']}; "
        f"claim links {ce_counts['supported']} supported, "
        f"{ce_counts['partially_supported']} partial, {ce_counts['contradicted']} contradicted, "
        f"{ce_counts['not_found']} not found; {len(review_gaps)} review gap(s).")
    K.add_change(result, "prepare", detail="initial deterministic review")
    if args.stage == "finalize":
        K.add_change(result, "finalize", detail="review artefacts written")

    K.finalize(result, out_dir, case, input_dir,
               artifacts=[(out_dir / "consistency_report.md", "report"),
                          (out_dir / "issues.csv", "issues"),
                          (out_dir / "sections.csv", "sections"),
                          (out_dir / "claims.csv", "claims"),
                          (out_dir / "claim_evidence.csv", "claim_evidence"),
                          (out_dir / "aims.csv", "aims")],
               summary=result["summary"],
               alias_map={"report": "issues", "issues": "issues",
                          "sections": "sections", "claims": "claims",
                          "claim_evidence": "claim_evidence", "aims": "aims"})
    print(json.dumps({"status": result["status"], "issues": len(issues),
                      "overall": review_data["overall"],
                      "claim_links": len(claim_evidence),
                      "review_gaps": len(review_gaps),
                      "missing_sections": review_data["missing_sections"],
                      "out": str(out_dir)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
