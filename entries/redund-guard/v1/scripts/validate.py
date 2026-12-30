#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the discussion-drafting Skill."""

from __future__ import annotations

import argparse
import json
import re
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
    checks["status"] = result.get("status")
    contract = case.get("output_contract") if isinstance(case, dict) else None
    fresh_contract = core.build_contract_check(result, contract)
    checks["contract_check"] = fresh_contract.get("counts")
    if not fresh_contract.get("verbatim_preserved"):
        errors.append("output_contract is not preserved verbatim")
    if not fresh_contract.get("ok"):
        bad_fields = [f["name"] for f in fresh_contract.get("fields", [])
                      if f.get("status") == "fail"]
        errors.append(f"contract field self-check failed: {bad_fields}")
    stored_contract = result.get("contract_check")
    if not isinstance(stored_contract, dict):
        errors.append("contract_check is missing from result.json")
    elif (stored_contract.get("ok") != fresh_contract.get("ok")
            or stored_contract.get("counts") != fresh_contract.get("counts")
            or stored_contract.get("verbatim_preserved") != fresh_contract.get("verbatim_preserved")):
        errors.append("stored contract_check does not match recomputed contract fields")
    out = Path(args.result).parent
    cpath = out / "contract_checklist.json"
    if not cpath.exists():
        errors.append("contract_checklist.json is missing")
    else:
        stored_file = core.jload(cpath, None)
        if not isinstance(stored_file, dict):
            errors.append("contract_checklist.json is not a JSON object")
        elif (stored_file.get("ok") != fresh_contract.get("ok")
              or stored_file.get("counts") != fresh_contract.get("counts")):
            errors.append("contract_checklist.json does not match recomputed contract check")
    if result.get("status") in ("empty", "error"):
        # These states intentionally have no manuscript or claim map.  Their
        # honest status/result shell is the contract to validate.
        return report(args.report, errors, warnings, checks, result)
    for key in ("manuscript", "claim_map", "checklist", "lint_report",
                "suppressed", "status", "summary", "rewrite_audit",
                "rewrite_summary", "unchanged_items", "rejected_items"):
        if key not in result:
            errors.append(f"missing top-level field: {key}")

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
    plain = re.sub(r"<!--.*?-->", "", draft, flags=re.DOTALL)
    for c in claims:
        if not c.get("record_id"):
            errors.append("claim without a record_id")
        if not c.get("locator"):
            errors.append("claim without a locator")
        sentence = c.get("sentence", "")
        if not sentence:
            errors.append("claim without a sentence")
        # The sentence must be present in the draft (locator comment removed).
        if core.norm_ws(sentence) not in core.norm_ws(plain):
            warnings.append(f"claim sentence not found verbatim in draft: {core.truncate(sentence, 60)}")
        unit = unit_by_key.get((c.get("record_id"), c.get("locator")))
        if unit is not None:
            expected_span = {"start": unit.get("source_start"), "end": unit.get("source_end")}
            if c.get("source_span") != expected_span:
                errors.append(f"claim source_span does not match input sentence offsets: "
                              f"{(c.get('record_id'), c.get('locator'))}")
        dspan = c.get("draft_span")
        dloc = c.get("draft_locator")
        if not isinstance(dspan, dict) or dspan.get("start") is None:
            errors.append(f"claim lacks a draft_span: {c.get('record_id')}/{c.get('locator')}")
        else:
            s, e = dspan.get("start"), dspan.get("end")
            if not (isinstance(s, int) and isinstance(e, int) and 0 <= s <= e <= len(plain)):
                errors.append(f"claim draft_span is out of range: {c.get('claim_id')}")
            elif core.norm_ws(plain[s:e]) != core.norm_ws(sentence):
                errors.append(f"claim draft_span slice differs from sentence: {c.get('claim_id')}")
        if not isinstance(dloc, dict) or (isinstance(dspan, dict) and
                                          dloc.get("char_start") != dspan.get("start")):
            errors.append(f"claim draft_locator disagrees with draft_span: {c.get('claim_id')}")
        elif dloc.get("char_end") != dspan.get("end"):
            errors.append(f"claim draft_locator disagrees with draft_span end: {c.get('claim_id')}")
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
        else:
            if core.norm_ws(row.get("quote", "")) != core.norm_ws(source["text"]):
                errors.append(f"evidence quote differs from input record: {key}")
            expected_span = {"start": source.get("source_start"), "end": source.get("source_end")}
            if row.get("quote_span") != expected_span:
                errors.append(f"evidence quote_span does not match input sentence offsets: {key}")
            record_text = source.get("record_text", "")
            s, e = expected_span.get("start"), expected_span.get("end")
            if not (isinstance(s, int) and isinstance(e, int) and 0 <= s <= e <= len(record_text)):
                errors.append(f"evidence quote_span is out of range in parent record: {key}")
            elif core.norm_ws(record_text[s:e]) != core.norm_ws(row.get("quote", "")):
                errors.append(f"evidence quote_span slice differs from quote: {key}")
        claim = claim_by_id.get(row.get("claim_id"))
        if claim is None:
            errors.append(f"evidence has no matching claim_id: {row.get('claim_id')!r}")
        elif core.norm_ws(claim.get("sentence", "")) != core.norm_ws(row.get("claim", "")):
            errors.append(f"evidence/claim sentence mismatch: {row.get('claim_id')}")
        dspan = row.get("draft_span")
        if not isinstance(dspan, dict) or dspan.get("start") is None:
            errors.append(f"evidence row lacks draft_span: {row.get('claim_id')}")
        else:
            s, e = dspan.get("start"), dspan.get("end")
            if not (isinstance(s, int) and isinstance(e, int) and 0 <= s <= e <= len(plain)):
                errors.append(f"evidence draft_span is out of range: {row.get('claim_id')}")
            elif core.norm_ws(plain[s:e]) != core.norm_ws(row.get("claim", "")):
                errors.append(f"evidence draft_span slice differs from claim: {row.get('claim_id')}")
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

    # --- rewrite audit: before/after comparison, meaning preservation,
    # unchanged and rejected items -----------------------------------------
    suppressed = result.get("suppressed", [])
    if not isinstance(suppressed, list):
        errors.append("suppressed must be an array")
        suppressed = []
    audit = result.get("rewrite_audit")
    if not isinstance(audit, list):
        errors.append("rewrite_audit must be an array")
        audit = []
    unit_rows = [row for row in audit if row.get("action") != "blocked_before_entry"]
    expected_keys = [(u["record_id"], u["locator"]) for u in units]
    actual_keys = [(row.get("record_id"), row.get("locator")) for row in unit_rows]
    checks["rewrite_rows"] = len(audit)
    checks["rewrite_unit_rows"] = len(unit_rows)
    if actual_keys != expected_keys:
        errors.append("rewrite_audit does not cover every input sentence exactly once")
    claims_by_key = {(c.get("record_id"), c.get("locator")): c for c in claims}
    allowed_rewrite_actions = {"unchanged", "preserved_for_review", "cleaned",
                               "suppressed_unverified", "suppressed_redundant",
                               "blocked_before_entry"}
    suppressed_keys = {(s.get("record_id"), s.get("locator")) for s in suppressed}
    gate = result.get("edit_gate")
    for row in audit:
        action = row.get("action")
        if action not in allowed_rewrite_actions:
            errors.append(f"invalid rewrite_audit action: {action!r}")
            continue
        key = (row.get("record_id"), row.get("locator"))
        if action == "blocked_before_entry":
            if not (isinstance(gate, dict) and gate.get("status") == "rejected"):
                errors.append("blocked_before_entry row without a rejected edit_gate")
            continue
        unit = unit_by_key.get(key)
        if unit is None:
            errors.append(f"rewrite_audit row does not resolve to an input sentence: {key}")
            continue
        if core.norm_ws(row.get("before", "")) != core.norm_ws(unit["text"]):
            errors.append(f"rewrite_audit before differs from input sentence: {key}")
        expected_span = {"start": unit.get("source_start"), "end": unit.get("source_end")}
        if row.get("source_span") != expected_span:
            errors.append(f"rewrite_audit source_span differs from input offsets: {key}")
        claim = claims_by_key.get(key)
        pres = row.get("preservation") if isinstance(row.get("preservation"), dict) else {}
        if action in ("unchanged", "preserved_for_review", "cleaned"):
            if claim is None:
                errors.append(f"rewrite_audit row has no matching claim: {key}")
                continue
            if core.norm_ws(row.get("after", "")) != core.norm_ws(claim.get("sentence", "")):
                errors.append(f"rewrite_audit after differs from draft claim: {key}")
            if action in ("unchanged", "preserved_for_review") and core.norm_ws(
                    row.get("before", "")) != core.norm_ws(row.get("after", "")):
                errors.append(f"unchanged rewrite row changed its sentence: {key}")
            if not pres.get("numbers_preserved"):
                errors.append(f"rewrite_audit lost numbers: {key}")
            if not pres.get("citations_preserved"):
                errors.append(f"rewrite_audit lost citations: {key}")
            if pres.get("meaning_check") != "pass":
                errors.append(f"rewrite_audit meaning_check is not pass: {key}")
            if action == "cleaned" and pres.get("anchor_tokens_missing"):
                errors.append(f"cleaned sentence lost source tokens {pres.get('anchor_tokens_missing')}: {key}")
        else:
            if claim is not None:
                errors.append(f"suppressed rewrite_audit row still has a claim: {key}")
            if row.get("after"):
                errors.append(f"suppressed rewrite_audit row has non-empty after: {key}")
            if key not in suppressed_keys:
                errors.append(f"suppressed rewrite_audit row is missing from suppressed: {key}")
    summary = result.get("rewrite_summary")
    if not isinstance(summary, dict):
        errors.append("rewrite_summary must be an object")
        summary = {}
    else:
        action_counts = Counter(row.get("action") for row in audit)
        if summary.get("total") != len(audit):
            errors.append(f"rewrite_summary.total {summary.get('total')} != {len(audit)}")
        for action in allowed_rewrite_actions:
            if summary.get(action, 0) != action_counts.get(action, 0):
                errors.append(f"rewrite_summary.{action} does not match audit rows")
        pass_count = sum(1 for row in audit
                         if (row.get("preservation") or {}).get("meaning_check") == "pass")
        fail_count = sum(1 for row in audit
                         if (row.get("preservation") or {}).get("meaning_check") == "fail")
        if summary.get("meaning_check_pass") != pass_count:
            errors.append("rewrite_summary.meaning_check_pass does not match audit rows")
        if summary.get("meaning_check_fail") != fail_count:
            errors.append("rewrite_summary.meaning_check_fail does not match audit rows")
        if fail_count:
            errors.append(f"{fail_count} rewrite_audit rows failed meaning_check")
    unchanged = result.get("unchanged_items")
    rejected = result.get("rejected_items")
    if not isinstance(unchanged, list):
        errors.append("unchanged_items must be an array")
        unchanged = []
    if not isinstance(rejected, list):
        errors.append("rejected_items must be an array")
        rejected = []
    expected_unchanged = sum(1 for row in audit
                             if row.get("action") in ("unchanged", "preserved_for_review"))
    if len(unchanged) != expected_unchanged:
        errors.append(f"unchanged_items count {len(unchanged)} != {expected_unchanged}")
    rejected_keys = {(r.get("record_id"), r.get("locator")) for r in rejected}
    missing_rejected = sorted(suppressed_keys - rejected_keys)
    if missing_rejected:
        errors.append(f"rejected_items omits suppressed items: {missing_rejected}")
    for name in ("rewrite_audit.json", "rewrite_audit.csv"):
        if not (out / name).exists():
            errors.append(f"{name} is missing")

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
