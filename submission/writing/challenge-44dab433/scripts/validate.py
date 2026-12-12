#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the defensive-language editor."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402
import defensive  # noqa: E402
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
    for key in ("manuscript", "original_manuscript", "rationale", "diff_text",
                "fidelity", "counts", "status", "summary"):
        if key not in result:
            errors.append(f"missing top-level field: {key}")

    out = Path(args.result).parent
    revised_path = out / "revised.md"
    if not revised_path.exists():
        errors.append("revised.md is missing")
        revised = ""
    else:
        revised, _ = core.read_text(revised_path)
    original = result.get("original_manuscript", "")
    checks["revised_words"] = core.length_metrics(revised)["words_or_cjk"]

    rows = result.get("rationale", [])
    checks["issues"] = len(rows)
    ids = [r.get("issue_id") for r in rows]
    if len(ids) != len(set(ids)):
        errors.append("issue ids are not unique")
    allowed = {"keep", "remove", "rewrite", "flag", "remove_unverified"}
    for row in rows:
        if row.get("action") not in allowed:
            errors.append(f"{row.get('issue_id')}: invalid action {row.get('action')!r}")
        if not row.get("locator"):
            errors.append(f"{row.get('issue_id')}: missing locator")
        if not row.get("reason"):
            errors.append(f"{row.get('issue_id')}: missing reason")
        if row.get("action") == "keep" and row.get("original_kind") == "necessary":
            sentence = core.norm_ws(row.get("span", ""))
            if sentence and sentence not in core.norm_ws(revised):
                errors.append(f"{row.get('issue_id')}: necessary limitation was lost")
        if row.get("action") in ("remove", "remove_unverified") and row.get("replacement"):
            errors.append(f"{row.get('issue_id')}: remove carries replacement text")

    counts = result.get("counts", {})
    actual = Counter(r.get("action") for r in rows)
    for key in ("keep", "remove", "rewrite", "flag", "remove_unverified"):
        if counts.get(key) != actual.get(key, 0):
            errors.append(f"counts.{key} does not match rationale")
    if counts.get("issues") != len(rows):
        errors.append("counts.issues does not match rationale")

    bnum, anum = set(core.extract_numbers(original)), set(core.extract_numbers(revised))
    bcite, acite = set(core.extract_citations(original)), set(core.extract_citations(revised))
    if bnum - anum:
        errors.append(f"numbers lost: {sorted(bnum - anum)}")
    if anum - bnum:
        errors.append(f"numbers introduced: {sorted(anum - bnum)}")
    if bcite - acite:
        errors.append(f"citations lost: {sorted(bcite - acite)}")
    if acite - bcite:
        errors.append(f"citations introduced: {sorted(acite - bcite)}")
    if not result.get("fidelity", {}).get("ok"):
        errors.append("fidelity report is not ok")
    if result.get("fidelity", {}).get("necessary_limitations", {}).get("ok") is False:
        errors.append("a necessary limitation was not retained")

    diff_path = out / "diff.patch"
    if original != revised and not diff_path.exists():
        errors.append("diff.patch missing although the text changed")
    if diff_path.exists():
        diff, _ = core.read_text(diff_path)
        if "--- original.md" not in diff:
            warnings.append("diff does not name original.md")

    remaining = defensive.classify_text(revised, "")
    redundant_left = [i for i in remaining if i["kind"] == "redundant"]
    checks["remaining_redundant"] = len(redundant_left)
    if result.get("status") == "ok" and redundant_left:
        errors.append(f"status=ok but {len(redundant_left)} redundant span(s) remain")
    if result.get("status") == "partial" and not result.get("uncertainty"):
        warnings.append("partial status without uncertainty")

    return report(args.report, errors, warnings, checks, result)


def report(path, errors, warnings, checks, result) -> int:
    payload = {"ok": not errors, "errors": errors, "warnings": warnings, "checks": checks}
    if path:
        core.jdump(path, payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
