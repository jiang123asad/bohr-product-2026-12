#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for defensive-language routing decisions."""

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
        case_path = (case_path / "case.json") if (case_path / "case.json").exists() else (case_path / "input.json")
    elif not case_path.exists() and case_path.name.lower() == "case.json" and (case_path.parent / "input.json").exists():
        case_path = case_path.parent / "input.json"
    case = core.jload(case_path, {}) or {}
    result = core.jload(args.result, None)
    errors, warnings, checks = [], [], {}
    if result is None:
        errors.append(f"result.json missing or invalid: {args.result}")
        return report(args.report, errors, warnings, checks, None)

    e, w = core.check_common(result, case)
    errors.extend(e)
    warnings.extend(w)
    for key in ("decisions", "routing", "counts", "status", "summary", "result", "evidence", "uncertainties"):
        if key not in result:
            errors.append(f"missing top-level field: {key}")

    turns = engine.collect_turns(case, "", case_path.parent)
    routing = result.get("routing", [])
    rows = result.get("decisions", [])
    checks["input_turns"] = len(turns)
    checks["routing_turns"] = len(routing)
    checks["decision_rows"] = len(rows)
    if len(routing) != len(turns):
        errors.append("routing does not cover every input turn")
    if {str(t.get("turn_id") or t.get("id")) for t in routing} != {
            str(t.get("id") or t.get("turn_id")) for t in turns}:
        errors.append("routing turn ids do not match the input")

    allowed_decisions = {"trigger", "no_trigger", "clarify", "split"}
    allowed_routes = {"defensive_editor", "drafting_checklist", "translation",
                      "verbatim_quote", "reviewer_response", "legal_safety",
                      "judge_only", "refuse_protected_content", "protected_section",
                      "clarify", "split", "not_an_editing_request"}
    boundaries = {"B1", "B2", "B3", "B4", "B5", "B6", "B7"}
    for turn in routing:
        if turn.get("decision") not in allowed_decisions:
            errors.append(f"{turn.get('turn_id')}: invalid decision")
        for sub in turn.get("sub_decisions", []):
            sid = f"{sub.get('turn_id')}/{sub.get('sub_id')}"
            if sub.get("decision") not in allowed_decisions - {"split"}:
                errors.append(f"{sid}: invalid sub-decision {sub.get('decision')!r}")
            if sub.get("route") not in allowed_routes:
                errors.append(f"{sid}: invalid route {sub.get('route')!r}")
            if sub.get("trigger_editor") != (sub.get("decision") == "trigger"):
                errors.append(f"{sid}: trigger_editor inconsistent with decision")
            if sub.get("decision") == "trigger":
                if sub.get("scope") in ("", "unspecified", None):
                    errors.append(f"{sid}: trigger without a scope")
                if sub.get("object") in ("", "multiple attachments", None):
                    errors.append(f"{sid}: trigger without a single target")
                if sub.get("version") == "conflict":
                    errors.append(f"{sid}: trigger with conflicting versions")
            if not sub.get("reasons"):
                errors.append(f"{sid}: decision without a reason")
            for b in sub.get("boundaries", []):
                if b not in boundaries:
                    errors.append(f"{sid}: unknown boundary code {b}")
    if any(t.get("decision") == "split" for t in routing):
        for turn in routing:
            if turn.get("decision") == "split" and len(turn.get("sub_decisions", [])) < 2:
                errors.append(f"{turn.get('turn_id')}: split with fewer than two sub-decisions")

    counts = result.get("counts", {})
    actual = Counter(r.get("decision") for r in rows)
    for key, value in (("trigger", "trigger"), ("no_trigger", "no_trigger"),
                       ("clarify", "clarify")):
        if counts.get(key) != actual.get(value, 0):
            errors.append(f"counts.{key} does not match decisions")
    if counts.get("turns") != len(routing):
        errors.append("counts.turns does not match routing")
    if counts.get("trigger_turns") != sum(1 for t in routing if t.get("trigger_editor")):
        errors.append("counts.trigger_turns does not match routing")

    out = Path(args.result).parent
    if (out / "revised.md").exists() or (out / "diff.patch").exists():
        errors.append("the routing Skill must not emit an edited manuscript or diff")
    if not (out / "routing.json").exists():
        errors.append("routing.json is missing")
    if rows and not (out / "decisions.csv").exists():
        errors.append("decisions.csv is missing")

    return report(args.report, errors, warnings, checks, result)


def report(path, errors, warnings, checks, result) -> int:
    payload = {"ok": not errors, "errors": errors, "warnings": warnings, "checks": checks}
    if path:
        core.jdump(path, payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
