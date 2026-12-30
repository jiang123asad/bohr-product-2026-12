#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the AI-like prose editor."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402
import features  # noqa: E402
import fidelity  # noqa: E402
import run as engine  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--report", default=None)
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

    e, w = core.check_common(result, case)
    errors.extend(e)
    warnings.extend(w)
    for key in ("manuscript", "feature_ledger", "diff_text", "fidelity",
                "coverage", "targets", "status", "summary",
                "fidelity_checklist", "replacements", "sentence_changes",
                "scope_check", "contract_selfcheck"):
        if key not in result:
            errors.append(f"missing top-level field: {key}")

    out = Path(args.result).parent
    edited_path = out / "edited_manuscript.md"
    if not edited_path.exists():
        errors.append("edited_manuscript.md is missing")
        edited = ""
    else:
        edited, _ = core.read_text(edited_path)
    checks["edited_chars"] = len(edited)
    if not edited.strip():
        errors.append("edited_manuscript.md is empty")

    before = result.get("before_manuscript", "")
    rows = result.get("feature_ledger", [])
    checks["features"] = len(rows)
    ids = [r.get("feature_id") for r in rows]
    if len(ids) != len(set(ids)):
        errors.append("feature_id values are not unique")
    allowed = {"rewrite", "delete", "delete_sentence", "keep", "flag"}
    for row in rows:
        fid = row.get("feature_id")
        if row.get("action") not in allowed:
            errors.append(f"{fid}: invalid action {row.get('action')!r}")
        if row.get("action") == "rewrite":
            if not row.get("replacement"):
                errors.append(f"{fid}: rewrite without replacement text")
            elif core.norm_ws(row.get("replacement")) == core.norm_ws(row.get("quote")):
                errors.append(f"{fid}: rewrite is a no-op")
        if row.get("action") in ("delete", "delete_sentence") and row.get("replacement"):
            errors.append(f"{fid}: delete carries replacement text")
        if not row.get("locator"):
            errors.append(f"{fid}: missing locator")
        if row.get("type") not in {"formulaic_transition", "inflated_claim", "empty_triad",
                                   "not_x_but_y", "generic_summary", "excessive_hedging",
                                   "em_dash_overuse", "unsupported_generalization",
                                   "mechanical_sequence"}:
            errors.append(f"{fid}: unknown feature type {row.get('type')!r}")

    coverage = result.get("coverage", {})
    if coverage.get("features") != len(rows):
        errors.append("coverage.features does not match the ledger")
    if coverage.get("targets") != len(result.get("targets", [])):
        errors.append("coverage.targets does not match targets")
    target_ids = {r.get("target_id") for r in rows}
    for target in result.get("targets", []):
        if target.get("id") not in target_ids:
            warnings.append(f"target {target.get('id')} has no detected feature")

    # fidelity checklist, replacements and sentence-level comparison coverage
    checklist = result.get("fidelity_checklist", []) or []
    target_list = result.get("targets", []) or []
    target_id_set = {t.get("id") for t in target_list}
    checklist_ids = [r.get("target_id") for r in checklist]
    checks["checklist_rows"] = len(checklist)
    if set(checklist_ids) != target_id_set:
        errors.append("fidelity_checklist does not cover exactly the targets: "
                      f"missing={sorted(target_id_set - set(checklist_ids))} "
                      f"extra={sorted(set(checklist_ids) - target_id_set)}")
    if len(checklist_ids) != len(set(checklist_ids)):
        errors.append("fidelity_checklist has duplicate target_id rows")
    allowed_check_status = {"ok", "unchanged", "locked", "flagged", "needs_review", "error"}
    expected_by_target: dict = {}
    for r in rows:
        act = {"action": r.get("action"), "before": r.get("quote", ""),
               "replacement": r.get("replacement", "") if r.get("action") == "rewrite" else "",
               "feature": {"sentence_text": r.get("sentence_before", "")}}
        expected_by_target.setdefault(r.get("target_id"), []).append(act)
    for row in checklist:
        tid = row.get("target_id")
        if row.get("status") not in allowed_check_status:
            errors.append(f"checklist {tid}: invalid status {row.get('status')!r}")
        if "original" not in row or "revised" not in row:
            errors.append(f"checklist {tid}: original/revised text missing")
            continue
        check = fidelity.check_target(row.get("original", ""), row.get("revised", ""), tid,
                                      fidelity.expected_deltas(expected_by_target.get(tid, [])))
        if check["errors"]:
            errors.append(f"checklist {tid}: independent fidelity check failed: {check['errors']}")
        if check["review"] and row.get("status") not in ("needs_review", "flagged", "error"):
            warnings.append(f"checklist {tid}: review items but status={row.get('status')}")
        if row.get("errors"):
            errors.append(f"checklist {tid}: row records errors: {row['errors']}")
    checks["checklist_status"] = {}
    for row in checklist:
        s = row.get("status", "")
        checks["checklist_status"][s] = checks["checklist_status"].get(s, 0) + 1
    replacements = result.get("replacements", []) or []
    if len(replacements) != len(target_list):
        errors.append("replacements do not cover every target")
    for row in replacements:
        if not {"id", "original", "revised"} <= set(row.keys()):
            errors.append(f"replacement row missing id/original/revised: {row.get('id')}")
    for row in checklist:
        if row.get("changed") and row.get("revised") and edited:
            if core.norm_ws(row["revised"]) not in core.norm_ws(edited):
                warnings.append(f"checklist {row.get('target_id')}: revised text not found in edited manuscript")
    if not result.get("sentence_changes"):
        warnings.append("sentence_changes is empty")
    scope = result.get("scope_check", {}) or {}
    if scope and not scope.get("locked_scope_ok", False):
        errors.append(f"locked scope violated: out_of_scope_changed={scope.get('out_of_scope_changed')}")
    checks["locked_scope_ok"] = scope.get("locked_scope_ok")

    selfcheck = result.get("contract_selfcheck") or {}
    unmapped = set((result.get("contract_compliance") or {}).get("unmapped", []))
    if selfcheck:
        for field in selfcheck.get("missing", []):
            errors.append(f"output_contract field missing from result: {field}")
        for field in selfcheck.get("null", []):
            if field not in unmapped:
                warnings.append(f"output_contract field is null: {field}")
        checks["contract_fields"] = len(selfcheck.get("fields", []))
    else:
        warnings.append("contract_selfcheck is empty")

    # independent fidelity check
    bnum, anum = set(core.extract_numbers(before)), set(core.extract_numbers(edited))
    bcite, acite = set(core.extract_citations(before)), set(core.extract_citations(edited))
    if bnum != anum:
        errors.append(f"numbers differ: lost={sorted(bnum - anum)} introduced={sorted(anum - bnum)}")
    if bcite != acite:
        errors.append(f"citations differ: lost={sorted(bcite - acite)} introduced={sorted(acite - bcite)}")
    bq, aq = set(fidelity.extract_quotes(before)), set(fidelity.extract_quotes(edited))
    if bq != aq:
        errors.append(f"quotes differ: lost={sorted(bq - aq)} introduced={sorted(aq - bq)}")
    checks["numbers"] = len(bnum)
    checks["citations"] = len(bcite)
    checks["quotes"] = len(bq)
    if not result.get("fidelity", {}).get("ok"):
        errors.append("fidelity report is not ok")
    if result.get("fidelity", {}).get("numbers", {}).get("lost"):
        errors.append("fidelity report lists lost numbers")
    if result.get("fidelity", {}).get("citations", {}).get("lost"):
        errors.append("fidelity report lists lost citations")

    diff_path = out / "edit_diff.patch"
    if before != edited and not diff_path.exists():
        errors.append("edit_diff.patch missing although the manuscript changed")
    if diff_path.exists():
        diff, _ = core.read_text(diff_path)
        if "--- before.md" not in diff and "---" not in diff:
            warnings.append("diff does not look like a unified diff")

    flags = [r["feature_id"] for r in rows if r.get("action") == "flag"]
    if flags:
        checks["flagged"] = flags
        if not result.get("missing"):
            warnings.append("flagged spans are not listed in missing")
        if result.get("status") == "ok":
            warnings.append("status=ok despite flagged author decisions")

    if result.get("status") == "partial" and not result.get("uncertainty"):
        warnings.append("partial status without an uncertainty explanation")
    return report(args.report, errors, warnings, checks, result)


def report(path, errors, warnings, checks, result) -> int:
    payload = {"ok": not errors, "errors": errors, "warnings": warnings, "checks": checks}
    if path:
        core.jdump(path, payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
