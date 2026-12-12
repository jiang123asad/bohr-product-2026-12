#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the contextual AI-feature triage Skill."""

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
    for key in ("decisions", "candidates", "counts", "by_decision", "scope",
                "status", "summary"):
        if key not in result:
            errors.append(f"missing top-level field: {key}")

    decisions = result.get("decisions", [])
    checks["decisions"] = len(decisions)
    if not decisions:
        errors.append("decisions is empty")

    allowed_decision = {"must_fix", "optional", "preserve"}
    allowed_binary = {"revise", "keep", "author_choice"}
    allowed_codes = set(engine.REASON_TEXT)
    for d in decisions:
        did = d.get("decision_id")
        if d.get("decision") not in allowed_decision:
            errors.append(f"{did}: invalid decision {d.get('decision')!r}")
        if d.get("binary_verdict") not in allowed_binary:
            errors.append(f"{did}: invalid binary_verdict {d.get('binary_verdict')!r}")
        expected_binary = {"must_fix": "revise", "preserve": "keep",
                           "optional": "author_choice"}.get(d.get("decision"))
        if d.get("binary_verdict") != expected_binary:
            errors.append(f"{did}: binary_verdict does not match the three-way decision")
        codes = d.get("reason_codes") or []
        if not codes:
            errors.append(f"{did}: no reason code")
        for code in codes:
            if code not in allowed_codes:
                errors.append(f"{did}: unknown reason code {code}")
        if not d.get("context_function"):
            errors.append(f"{did}: no context function")
        if not d.get("handling_direction"):
            errors.append(f"{did}: no handling direction")
        if not d.get("locator"):
            errors.append(f"{did}: no locator")
        if d.get("decision") == "must_fix" and not any(
                str(c).startswith(("M1", "M2", "M3")) for c in codes):
            errors.append(f"{did}: must_fix without a meaning/clarity/tone reason")
        if d.get("decision") == "preserve" and not any(
                str(c).startswith(("P", "O2")) for c in codes):
            warnings.append(f"{did}: preserve without a protected-function code")

    # coverage: input candidate ids exactly once in candidates
    input_candidates = engine.collect_candidates(case, [])
    input_ids = [c["id"] for c in input_candidates]
    result_ids = [c["id"] for c in result.get("candidates", [])]
    checks["input_candidates"] = len(input_ids)
    if sorted(input_ids) != sorted(result_ids):
        errors.append("candidate ids do not match the input candidate list")
    decided_ids = {d.get("candidate_id") for d in decisions}
    for cid in input_ids:
        if cid not in decided_ids:
            errors.append(f"candidate {cid} has no decision")

    counts = result.get("counts", {})
    actual = Counter(d.get("decision") for d in decisions)
    for key in ("must_fix", "optional", "preserve"):
        if counts.get(key) != actual.get(key, 0):
            errors.append(f"counts.{key} does not match decisions")
    if counts.get("decisions") != len(decisions):
        errors.append("counts.decisions does not match decisions")

    if result.get("scope", {}).get("rewriting") is not False:
        errors.append("scope.rewriting must be false: this Skill does not rewrite")
    if (Path(args.result).parent / "edited_manuscript.md").exists():
        errors.append("edited_manuscript.md exists although this Skill must not rewrite")
    if any(d.get("decision") == "optional" for d in decisions) and not result.get("uncertainty"):
        warnings.append("optional decisions are not explained in uncertainty")

    return report(args.report, errors, warnings, checks, result)


def report(path, errors, warnings, checks, result) -> int:
    payload = {"ok": not errors, "errors": errors, "warnings": warnings, "checks": checks}
    if path:
        core.jdump(path, payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
