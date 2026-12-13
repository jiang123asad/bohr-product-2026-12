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
    """Resolve exactly the same sentence units and locators as run.py."""
    manuscript = K.load_manuscript(case, input_dir)
    units = {unit["locator"]: unit["text"] for unit in manuscript["units"]}
    return manuscript["text"], units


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
    contract = K.get_contract(case)
    if contract is not None and result.get("output_contract") != contract:
        errors.append("output_contract not preserved verbatim")
    for key in K.contract_keys(contract):
        target = K.DEFAULT_CONTRACT_ALIASES.get(key)
        if target and key != target:
            if key not in result:
                errors.append(f"known contract alias {key} was not materialised")
            elif result.get(key) != result.get(target):
                errors.append(f"contract alias {key} does not equal {target}")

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
    expected_overall = K.overall_severity(issues, bool(units))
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
    facets = result.get("reporting_facets") or []
    facet_names = [row.get("facet") for row in facets]
    if len(facet_names) != len(set(facet_names)):
        errors.append("duplicate reporting facet names")
    for row in facets:
        name = row.get("facet")
        if name not in ("sample_size_basis", "variable_definitions"):
            errors.append(f"{name}: invalid reporting facet")
        if row.get("status") not in ("pass", "not_reported", "not_applicable"):
            errors.append(f"{name}: invalid reporting facet status")
        locator = row.get("locator")
        if locator and locator not in units:
            errors.append(f"{name}: reporting facet locator does not resolve")
        if row.get("status") == "pass" and not locator:
            errors.append(f"{name}: passing reporting facet needs a locator")
    if result.get("status") == "ok" and issues:
        errors.append("status ok with issues")
    if result.get("status") == "ok" and result.get("not_checked"):
        errors.append("status ok with unchecked sources")
    if result.get("status") != "error" and not isinstance(result.get("scope"), dict):
        errors.append("scope record missing")

    inventory = result.get("stats_inventory") or []
    for row in inventory:
        locator = row.get("locator")
        if locator not in units:
            errors.append(f"stats row locator does not resolve: {locator}")
            continue
        quote = row.get("quote") or ""
        if K.norm_ws(quote) not in K.norm_ws(units[locator]):
            errors.append("stats row quote is not verbatim")
        observed_p = [p.strip() for p in str(row.get("p_values") or "").split(";")
                      if p.strip()]
        expected_p = K.p_value_strings(quote)
        if observed_p != expected_p:
            errors.append(f"stats row p-values/operators mismatch: {observed_p} != {expected_p}")
        if "ci_levels" in row:
            raw_levels = row.get("ci_levels") or []
            if not isinstance(raw_levels, list):
                errors.append(f"stats row CI levels are not a list: {raw_levels}")
                raw_levels = []
            try:
                observed_levels = sorted({float(level) for level in raw_levels})
            except (TypeError, ValueError):
                errors.append(f"stats row has invalid CI levels: {raw_levels}")
                observed_levels = []
            expected_levels = sorted({
                float(match.group(1)) for match in re.finditer(
                    r"\b(\d{1,2}(?:\.\d+)?)\s*%\s*(?:CI|confidence intervals?)\b",
                    quote, re.I)
            })
            if observed_levels != expected_levels:
                errors.append(
                    f"stats row CI levels mismatch: {observed_levels} != {expected_levels}")
            if observed_levels and not row.get("confidence_interval"):
                errors.append("stats row has CI levels but confidence_interval is false")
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
        num = re.sub(r"^(?:<=|>=|≤|≥|=|<|>)", "", p)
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
