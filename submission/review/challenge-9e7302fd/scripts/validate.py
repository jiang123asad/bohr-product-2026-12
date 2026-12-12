#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the methods/statistics review package."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import skillkit as K  # noqa: E402

DOMAINS = ("design", "sample_size", "randomization", "blinding", "missing_data",
           "statistics", "multiplicity", "effect_size", "reporting")
SEVERITIES = ("high", "medium", "low", "info")
STATUSES = ("pass", "concern", "not_reported", "not_applicable")


def load_manuscript(case, input_dir):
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
    units = {}
    for block in K.segment_document(text, "manuscript", "") if text else []:
        base = block["locator"].rsplit("/s", 1)[0]
        for i, (_, _, sentence) in enumerate(K.sentence_split(block["text"]), start=1):
            units[f"{base}/s{i}"] = sentence
    return text, units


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
    if result.get("challenge_id") != "challenge-9e7302fd":
        errors.append("challenge_id mismatch")
    if K.get_contract(case) is not None and result.get("output_contract") != K.get_contract(case):
        errors.append("output_contract not preserved verbatim")

    text, units = load_manuscript(case, input_dir)
    issues = result.get("issues") or []
    issue_ids = [i.get("issue_id") for i in issues]
    if len(issue_ids) != len(set(issue_ids)):
        errors.append("duplicate issue ids")
    severity_counts = {s: 0 for s in SEVERITIES}
    for issue in issues:
        iid = issue.get("issue_id")
        if issue.get("domain") not in DOMAINS:
            errors.append(f"{iid}: invalid domain")
        if issue.get("severity") not in SEVERITIES:
            errors.append(f"{iid}: invalid severity")
        else:
            severity_counts[issue["severity"]] += 1
        if not issue.get("finding"):
            errors.append(f"{iid}: missing finding")
        if not issue.get("recommendation"):
            errors.append(f"{iid}: missing recommendation")
        if not (0 <= float(issue.get("confidence", -1)) <= 1):
            errors.append(f"{iid}: confidence out of range")
        if not issue.get("confidence_basis"):
            errors.append(f"{iid}: missing confidence_basis")
        locator = issue.get("locator")
        quote = issue.get("quote") or ""
        if locator:
            if locator not in units:
                errors.append(f"{iid}: locator does not resolve: {locator}")
            elif K.norm_ws(quote) not in K.norm_ws(units[locator]):
                errors.append(f"{iid}: quote is not verbatim at its locator")
        else:
            if quote:
                errors.append(f"{iid}: no locator but a quote was supplied")
            if issue.get("severity") == "high":
                errors.append(f"{iid}: high-severity issue without a locator")

    counts = result.get("counts") or {}
    if counts.get("issues") != len(issues):
        errors.append("counts.issues mismatch")
    for sev in SEVERITIES:
        if counts.get(sev) != severity_counts[sev]:
            errors.append(f"counts.{sev}={counts.get(sev)} != {severity_counts[sev]}")
    expected_overall = ("high" if severity_counts["high"] else
                        "medium" if severity_counts["medium"] else
                        "low" if severity_counts["low"] else "not_assessable")
    if result.get("overall") != expected_overall:
        errors.append(f"overall={result.get('overall')} != {expected_overall}")

    checklist = result.get("checklist") or []
    domains = [c.get("domain") for c in checklist]
    if sorted(domains) != sorted(DOMAINS):
        errors.append(f"checklist domains mismatch: {domains}")
    for item in checklist:
        if item.get("status") not in STATUSES:
            errors.append(f"{item.get('domain')}: invalid checklist status")
        if item.get("locator") and item["locator"] not in units:
            errors.append(f"{item.get('domain')}: checklist locator does not resolve")
        if item.get("status") == "concern" and not any(
                i.get("domain") == item.get("domain") for i in issues):
            errors.append(f"{item.get('domain')}: concern without a corresponding issue")
    if result.get("status") == "ok" and issues:
        errors.append("status ok with issues")

    inventory = result.get("stats_inventory") or []
    for row in inventory:
        locator = row.get("locator")
        if locator not in units:
            errors.append(f"stats row locator does not resolve: {locator}")
            continue
        quote = row.get("quote") or ""
        if K.norm_ws(quote) not in K.norm_ws(units[locator]):
            errors.append("stats row quote is not verbatim")
        for p in str(row.get("p_values") or "").split(";"):
            p = p.strip()
            if p and re.sub(r"^[=<>]", "", p) not in quote:
                errors.append(f"stats row reports p={p} not present in its quote")
        for test in str(row.get("tests") or "").split(";"):
            test = test.strip()
            if test and not re.search(re.escape(test), quote, re.I):
                errors.append(f"stats row reports test {test} not present in its quote")
    if counts.get("stats_rows") != len(inventory):
        errors.append("counts.stats_rows mismatch")

    # No fabricated p-values.
    reported = set()
    for row in inventory:
        for p in str(row.get("p_values") or "").split(";"):
            if p.strip():
                reported.add(p.strip())
    for p in reported:
        num = re.sub(r"^[=<>]", "", p)
        if num not in text:
            errors.append(f"p-value {p} is not present in the manuscript")

    report = {"ok": not errors, "errors": errors, "warnings": warnings,
              "checked": {"issues": len(issues), "high": severity_counts["high"],
                          "medium": severity_counts["medium"], "low": severity_counts["low"],
                          "overall": result.get("overall"),
                          "stats_rows": len(inventory)}}
    if errors:
        result["validation"] = {"ok": False, "errors": errors}
        K.write_json(result_path, result)
    if args.report:
        K.write_json(Path(args.report), report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
