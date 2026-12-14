#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the defensive-language editor.

The original manuscript is re-read from ``case.json``/its referenced material;
``result.original_manuscript`` is only compared with that independent source.
Validation never reclassifies a revision against an empty evidence string.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402
import run as engine  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--report", default=None)
    ap.add_argument("--task", default=None, help="task.md (default: beside case.json when present)")
    ap.add_argument("--materials", default=None, help="optional external materials directory")
    args = ap.parse_args(argv)
    case_path = Path(args.input)
    if case_path.is_dir():
        case_path = case_path / "case.json"
    case = core.jload(case_path, {}) or {}
    result = core.jload(args.result, None)
    errors, warnings, checks = [], [], {}
    if result is None:
        errors.append(f"result.json missing or invalid: {args.result}")
        return report(args.report, errors, warnings, checks, None)
    if not isinstance(result, dict):
        errors.append("result.json is not a JSON object")
        return report(args.report, errors, warnings, checks, result)
    if not isinstance(case, dict):
        errors.append("case.json is not a JSON object")
        case = {}

    e, w = core.check_common(result, case)
    errors.extend(e)
    warnings.extend(w)
    for key in ("manuscript", "text", "main_result", "original_manuscript", "rationale", "diff_text",
                "fidelity", "counts", "status", "summary", "uncertainties"):
        if key not in result:
            errors.append(f"missing top-level field: {key}")

    # Re-discover the original from the case, not from the result payload.
    docs = core.discover_documents(case_path, case,
                                   [args.materials] if args.materials else [])
    task_path = Path(args.task) if args.task else case_path.parent / "task.md"
    task_text = ""
    if task_path.exists():
        task_text, _ = core.read_text(task_path)
        resolved = task_path.resolve()
        docs = [doc for doc in docs if not (doc.path and Path(doc.path).resolve() == resolved)]
    original, original_source = engine.locate_manuscript(case, docs)
    checks["original_source"] = original_source
    if not original and result.get("status") != "empty":
        errors.append("could not independently locate the original manuscript from case.json")
    if result.get("original_manuscript") != original:
        errors.append("original_manuscript does not match the manuscript re-read from case.json")

    out = Path(args.result).parent
    revised_path = out / "revised.md"
    result_text = result.get("text")
    if not isinstance(result_text, str):
        errors.append("result.text must be the complete revised manuscript string")
        result_text = ""
    if result_text != result.get("manuscript"):
        errors.append("result.text and result.manuscript differ")
    if result_text != result.get("revised_manuscript"):
        errors.append("result.text and result.revised_manuscript differ")
    if result_text != result.get("main_result"):
        errors.append("result.text and result.main_result differ; the final response is incomplete or stale")
    revised = result_text
    if original or revised:
        if not revised_path.exists():
            errors.append("revised.md is missing")
        else:
            file_revised, _ = core.read_text(revised_path)
            if file_revised != revised:
                errors.append("revised.md is not byte-for-byte equivalent to result.text after UTF-8 decoding")
    checks["revised_words"] = core.length_metrics(revised)["words_or_cjk"]

    uncertainties = result.get("uncertainties")
    if not isinstance(uncertainties, list):
        errors.append("uncertainties must be an array")
    if uncertainties != result.get("uncertainty"):
        errors.append("uncertainties and uncertainty must expose the same information")

    rows = result.get("rationale", [])
    if not isinstance(rows, list):
        errors.append("rationale must be an array")
        rows = []
    checks["issues"] = len(rows)
    ids = [row.get("issue_id") if isinstance(row, dict) else None for row in rows]
    if len(ids) != len(set(ids)):
        errors.append("issue ids are not unique")
    allowed = {"keep", "remove", "rewrite", "flag", "remove_unverified"}
    for row in rows:
        if not isinstance(row, dict):
            errors.append("rationale contains a non-object row")
            continue
        if row.get("action") not in allowed:
            errors.append(f"{row.get('issue_id')}: invalid action {row.get('action')!r}")
        if row.get("proposed_action") not in allowed:
            errors.append(f"{row.get('issue_id')}: invalid proposed_action {row.get('proposed_action')!r}")
        if not row.get("locator"):
            errors.append(f"{row.get('issue_id')}: missing locator")
        if not row.get("reason"):
            errors.append(f"{row.get('issue_id')}: missing reason")
        source_ranges = {}
        for prefix in ("span", "sentence"):
            start = row.get(f"source_{prefix}_start")
            end = row.get(f"source_{prefix}_end")
            if (not isinstance(start, int) or not isinstance(end, int)
                    or not 0 <= start <= end <= len(original)):
                errors.append(f"{row.get('issue_id')}: invalid source {prefix} offsets")
                continue
            source_ranges[prefix] = (start, end)
        if "span" in source_ranges:
            start, end = source_ranges["span"]
            if core.norm_ws(original[start:end]) != core.norm_ws(row.get("span", "")):
                errors.append(f"{row.get('issue_id')}: source span offsets do not match the original text")
        if "sentence" in source_ranges:
            start, end = source_ranges["sentence"]
            if core.norm_ws(original[start:end]) != core.norm_ws(row.get("sentence_text", "")):
                errors.append(f"{row.get('issue_id')}: source sentence offsets do not match the original text")
        if row.get("action") == "keep" and row.get("original_kind") == "necessary":
            span = core.norm_ws(row.get("span", ""))
            if span and span not in core.norm_ws(revised):
                errors.append(f"{row.get('issue_id')}: necessary limitation was lost")
        if row.get("action") in ("remove", "remove_unverified") and row.get("replacement"):
            errors.append(f"{row.get('issue_id')}: remove carries replacement text")
        if row.get("action") == "rewrite":
            if row.get("replacement_scope") not in ("span", "sentence"):
                errors.append(f"{row.get('issue_id')}: invalid rewrite replacement_scope")
            if not row.get("replacement"):
                errors.append(f"{row.get('issue_id')}: rewrite lacks final replacement text")
            if (row.get("replacement_scope") == "sentence"
                    and core.norm_ws(row.get("replacement", "")) not in core.norm_ws(revised)):
                errors.append(f"{row.get('issue_id')}: final-sentence replacement is absent from the revision")
        quote = row.get("evidence_quote", "")
        if quote and not any(quote in (record.get("text") or "") for record in
                             engine.collect_evidence_records(case, docs, original_source)):
            errors.append(f"{row.get('issue_id')}: evidence quote is not present in the case materials")

    counts = result.get("counts", {})
    actual = Counter(row.get("action") for row in rows if isinstance(row, dict))
    for key in ("keep", "remove", "rewrite", "flag", "remove_unverified"):
        if counts.get(key) != actual.get(key, 0):
            errors.append(f"counts.{key} does not match rationale")
    if counts.get("issues") != len(rows):
        errors.append("counts.issues does not match rationale")
    blocked_rows = sum(1 for row in rows if isinstance(row, dict)
                       and "[blocked:" in str(row.get("reason", "")))
    if counts.get("blocked") != blocked_rows:
        errors.append("counts.blocked does not match blocked rationale rows")

    # Counter subtraction preserves duplicate occurrences: {2, 2} -> {2} is a
    # loss even though the unique value 2 remains present.
    bnum, anum = Counter(core.extract_numbers(original)), Counter(core.extract_numbers(revised))
    bcite, acite = Counter(core.extract_citations(original)), Counter(core.extract_citations(revised))
    lost_numbers = sorted((bnum - anum).elements())
    introduced_numbers = sorted((anum - bnum).elements())
    lost_cites = sorted((bcite - acite).elements())
    introduced_cites = sorted((acite - bcite).elements())
    if lost_numbers:
        errors.append(f"number occurrences lost: {lost_numbers}")
    if introduced_numbers:
        errors.append(f"number occurrences introduced: {introduced_numbers}")
    if lost_cites:
        errors.append(f"citation occurrences lost: {lost_cites}")
    if introduced_cites:
        errors.append(f"citation occurrences introduced: {introduced_cites}")
    checks["number_occurrences"] = {"before": sum(bnum.values()), "after": sum(anum.values())}
    checks["citation_occurrences"] = {"before": sum(bcite.values()), "after": sum(acite.values())}
    if not result.get("fidelity", {}).get("ok"):
        errors.append("fidelity report is not ok")
    if result.get("fidelity", {}).get("necessary_limitations", {}).get("ok") is False:
        errors.append("a necessary limitation was not retained")

    policy = engine.build_edit_policy(case, task_text, original)
    bound_errors = engine.revision_bound_violations(original, revised, policy)
    if bound_errors:
        errors.extend(bound_errors)
    checks["scope_lock_ok"] = not bound_errors
    object_rows = [row for row in rows if isinstance(row, dict)]
    target_errors = engine.revision_target_violations(original, revised, object_rows)
    decision_errors = engine.revision_decision_violations(original, revised, object_rows)
    if target_errors:
        errors.extend(target_errors)
    if decision_errors:
        errors.extend(decision_errors)
    checks["defensive_targets_ok"] = not target_errors
    checks["decision_coverage_ok"] = not decision_errors
    if policy.get("conflicts") and result.get("status") != "partial":
        errors.append("edit constraints conflict or could not be resolved but status is not partial")

    diff_path = out / "diff.patch"
    if original != revised and not diff_path.exists():
        errors.append("diff.patch missing although the text changed")
    if original == revised and result.get("diff_text"):
        errors.append("unchanged manuscript carries a non-empty diff")
    if original != revised:
        expected_diff = core.unified_diff(original, revised, "original.md", "revised.md")
        if result.get("diff_text") != expected_diff:
            errors.append("diff_text does not describe the independently re-read original and result.text")
    if diff_path.exists():
        diff, _ = core.read_text(diff_path)
        if "--- original.md" not in diff:
            warnings.append("diff does not name original.md")

    if result.get("status") == "partial" and not uncertainties:
        warnings.append("partial status without uncertainties")
    if result.get("status") == "ok" and (actual.get("flag") or counts.get("blocked")):
        errors.append("status=ok despite flagged or blocked edits")

    return report(args.report, errors, warnings, checks, result)


def report(path, errors, warnings, checks, result) -> int:
    payload = {"ok": not errors, "errors": list(dict.fromkeys(errors)),
               "warnings": list(dict.fromkeys(warnings)), "checks": checks}
    if path:
        core.jdump(path, payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
