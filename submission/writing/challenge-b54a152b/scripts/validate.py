#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the discussion-drafting Skill."""

from __future__ import annotations

import argparse
import json
import re
import sys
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
    checks["status"] = result.get("status")
    if result.get("status") in ("empty", "error"):
        # These states intentionally have no manuscript or claim map.  Their
        # honest status/result shell is the contract to validate.
        return report(args.report, errors, warnings, checks, result)
    for key in ("manuscript", "claim_map", "checklist", "lint_report",
                "suppressed", "status", "summary"):
        if key not in result:
            errors.append(f"missing top-level field: {key}")

    out = Path(args.result).parent
    draft_path = out / "discussion.md"
    if not draft_path.exists():
        errors.append("discussion.md is missing")
        draft = ""
    else:
        draft, _ = core.read_text(draft_path)
    checks["draft_words"] = core.length_metrics(draft)["words_or_cjk"]
    if len(draft.strip()) < 40:
        errors.append("discussion.md is effectively empty")

    docs = core.discover_documents(case_path, case)
    units, _ = engine.collect_records(case, docs)
    unit_by_key = {(u["record_id"], u["locator"]): u for u in units}
    unverified = {u["text"] for u in units if u["status"] == "unverified"}
    checks["record_sentences"] = len(units)

    claims = result.get("claim_map", [])
    checks["claims"] = len(claims)
    if not claims:
        errors.append("claim_map is empty")
    for c in claims:
        if not c.get("record_id"):
            errors.append("claim without a record_id")
        if not c.get("locator"):
            errors.append("claim without a locator")
        sentence = c.get("sentence", "")
        if not sentence:
            errors.append("claim without a sentence")
        # The sentence must be present in the draft (locator comment removed).
        plain = re.sub(r"<!--.*?-->", "", draft, flags=re.DOTALL)
        if core.norm_ws(sentence) not in core.norm_ws(plain):
            warnings.append(f"claim sentence not found verbatim in draft: {core.truncate(sentence, 60)}")
    evidence = result.get("evidence")
    if not isinstance(evidence, list):
        errors.append("evidence must be an array")
        evidence = []
    checks["evidence_rows"] = len(evidence)
    if result.get("evidence_log") != evidence:
        errors.append("evidence_log must mirror evidence")
    if len(evidence) != len(claims):
        errors.append(f"evidence/claim count mismatch: {len(evidence)} != {len(claims)}")
    claim_by_id = {c.get("claim_id"): c for c in claims if c.get("claim_id")}
    for row in evidence:
        key = (row.get("record_id"), row.get("locator"))
        source = unit_by_key.get(key)
        if source is None:
            errors.append(f"evidence does not resolve to an input record: {key}")
        elif core.norm_ws(row.get("quote", "")) != core.norm_ws(source["text"]):
            errors.append(f"evidence quote differs from input record: {key}")
        claim = claim_by_id.get(row.get("claim_id"))
        if claim is None:
            errors.append(f"evidence has no matching claim_id: {row.get('claim_id')!r}")
        elif core.norm_ws(claim.get("sentence", "")) != core.norm_ws(row.get("claim", "")):
            errors.append(f"evidence/claim sentence mismatch: {row.get('claim_id')}")
    if any(core.norm_ws(u) in core.norm_ws(draft) for u in unverified):
        errors.append("an unverified record was written into the discussion")
    outline = engine.collect_outline(case)
    unverified_outline = [o["text"] for o in outline if o["status"] == "unverified"]
    if any(core.norm_ws(o) in core.norm_ws(draft) for o in unverified_outline):
        errors.append("an unverified outline item was written into the discussion")

    clean_draft = re.sub(r"<!--.*?-->", "", draft, flags=re.DOTALL)
    mat_text = "\n".join(u["text"] for u in units)
    verified_evidence = ("\n".join(u["text"] for u in units if u["status"] != "unverified") + "\n" +
                         "\n".join(o["text"] for o in outline if o["status"] != "unverified"))
    mapped_lint = engine.lint_mapped_claims(claims, verified_evidence)
    blocking_lint = [i for i in mapped_lint
                     if i.get("kind") in ("redundant", "unverified", "overgeneralized")]
    checks["blocking_lint"] = [f"{i.get('claim_id')}:{i.get('category')}" for i in blocking_lint]
    if blocking_lint:
        errors.append(f"unsupported defensive content remains in mapped claims: {checks['blocking_lint']}")
    extra = sorted(set(core.extract_numbers(clean_draft)) - set(core.extract_numbers(mat_text)))
    checks["unsupported_numbers"] = extra
    if extra:
        errors.append(f"unsupported numbers in draft: {extra}")

    checks_list = result.get("checklist", [])
    checks["checklist"] = {c["id"]: c["status"] for c in checks_list}
    if len(checks_list) != 8:
        errors.append("checklist must contain D1-D8")
    failed = [c["id"] for c in checks_list if c["status"] == "fail"]
    if result.get("status") == "ok" and failed:
        errors.append(f"status=ok with failed checklist items: {failed}")
    gate = result.get("edit_gate")
    if result.get("status") == "ok" and isinstance(gate, dict) and gate.get("status") == "rejected":
        errors.append("status=ok with rejected agent edits")
    if result.get("status") == "partial" and not result.get("uncertainty"):
        warnings.append("partial status without uncertainty")

    lint = result.get("lint_report", [])
    allowed_actions = {"suppressed", "cleaned", "kept", "needs_review", "flagged_in_draft",
                       "blocked_before_entry"}
    for row in lint:
        if row.get("action") not in allowed_actions:
            errors.append(f"invalid lint action: {row.get('action')!r}")
    suppressed = result.get("suppressed", [])
    if any("unverified" in str(s.get("reason", "")) for s in suppressed):
        checks["unverified_suppressed"] = sum(
            1 for s in suppressed if "unverified" in str(s.get("reason")))
    if not result.get("claim_map") and result.get("status") not in ("empty", "error"):
        warnings.append("no claim map for a non-empty run")

    return report(args.report, errors, warnings, checks, result)


def report(path, errors, warnings, checks, result) -> int:
    payload = {"ok": not errors, "errors": errors, "warnings": warnings, "checks": checks}
    if path:
        core.jdump(path, payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
