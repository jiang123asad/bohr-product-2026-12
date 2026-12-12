#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for equation extraction and consistency checks."""

from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reading_common as rc  # noqa: E402

CHALLENGE_ID = "challenge-7c37626c"
ORIGINS = {"mathml", "case_supplied", "pdf_text_reconstruction"}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--report", default="")
    args = ap.parse_args(argv)
    errors, warnings = [], []
    rp = Path(args.result)
    if not rp.exists():
        print('{"ok": false, "errors": ["result.json missing"]}')
        return 1
    result = rc.load_json(rp, {})
    inp = Path(args.input)
    case = rc.load_json(inp, {}) or {} if inp.is_file() and inp.suffix.lower() == ".json" else rc.find_case(args.input)[0]
    ce, cw = rc.check_core(result, case, rp.parent, CHALLENGE_ID)
    errors.extend(ce); warnings.extend(cw)

    equations = result.get("equations") or []
    ids = set()
    for e in equations:
        eid = e.get("equation_id")
        if not eid:
            errors.append("equation without equation_id")
            continue
        if eid in ids:
            errors.append(f"duplicate equation_id: {eid}")
        ids.add(eid)
        if not e.get("latex"):
            errors.append(f"{eid}: no latex")
        if not e.get("source"):
            errors.append(f"{eid}: no source")
        if e.get("page") is None and not e.get("paragraph_id"):
            if e.get("origin") != "mathml" or not e.get("source"):
                errors.append(f"{eid}: no page, paragraph, or MathML source locator")
        if e.get("origin") not in ORIGINS:
            errors.append(f"{eid}: unknown origin {e.get('origin')}")
        if not isinstance(e.get("confidence"), (int, float)) or not 0 <= e["confidence"] <= 1:
            errors.append(f"{eid}: confidence not in [0,1]")
        if e.get("mathml"):
            try:
                ET.fromstring(e["mathml"])
            except Exception:
                errors.append(f"{eid}: mathml is not well-formed XML")
        if e.get("origin") == "pdf_text_reconstruction" and not e.get("ambiguities"):
            warnings.append(f"{eid}: reconstructed equation without ambiguity notes")

    symbols = result.get("symbols") or {}
    if not isinstance(symbols, dict):
        errors.append("symbols is not an object")
        symbols = {}
    for sym, s in symbols.items():
        if not isinstance(s, dict):
            errors.append(f"symbol {sym} is not an object")
            continue
        if s.get("symbol") != sym:
            errors.append(f"symbol key mismatch: {sym}")
        if s.get("origin") not in ("explicit", "context", "unknown"):
            errors.append(f"{sym}: invalid origin {s.get('origin')}")
        if s.get("origin") == "explicit" and not (s.get("definition_quote") and s.get("paragraph_id")):
            errors.append(f"{sym}: explicit definition without quote/paragraph")
        if s.get("origin") == "unknown" and not s.get("description"):
            errors.append(f"{sym}: unknown symbol without description")
        for eid in s.get("equation_ids") or []:
            if eid not in ids:
                errors.append(f"{sym}: references unknown equation {eid}")

    verification = result.get("verification") or {}
    checks = verification.get("checks") or []
    statuses = {"pass": 0, "fail": 0, "insufficient": 0, "error": 0}
    for c in checks:
        if not c.get("check_id") or not c.get("type"):
            errors.append("check without id/type")
        if c.get("status") not in statuses:
            errors.append(f"check {c.get('check_id')}: invalid status {c.get('status')}")
        else:
            statuses[c["status"]] += 1
        if c.get("proof") is not False:
            errors.append(f"check {c.get('check_id')}: proof must be false")
        if c.get("equation_id") and c["equation_id"] not in ids:
            errors.append(f"check {c.get('check_id')}: unknown equation {c['equation_id']}")
    if verification.get("proof_claimed") is not False:
        errors.append("verification.proof_claimed must be false")
    for k, v in statuses.items():
        if verification.get(k) != v:
            errors.append(f"verification.{k}={verification.get(k)} != {v}")

    if result.get("equation_count") != len(equations):
        errors.append("equation_count mismatch")
    if result.get("symbol_count") != len(symbols):
        errors.append("symbol_count mismatch")
    if result.get("insufficient_evidence") and equations:
        errors.append("insufficient_evidence=true but equations exist")
    if not equations:
        if result.get("status") not in ("partial", "error", "empty"):
            errors.append("no equations but status is not partial/error/empty")
        if not result.get("insufficient_evidence"):
            warnings.append("no equations and insufficient_evidence is not true")
    else:
        if any(c.get("status") in ("fail", "error", "insufficient") for c in checks) and result.get("status") == "ok":
            errors.append("status ok but a check failed/errored/insufficient")
        if result.get("status") == "ok" and not checks and verification.get("checks_requested"):
            errors.append("status ok with requested checks that were not executed")

    report = {"ok": not errors, "errors": errors, "warnings": warnings,
              "checked": {"equations": len(equations), "symbols": len(symbols), "checks": len(checks),
                          "check_status": statuses, "status": result.get("status"),
                          "contract_preserved": (result.get("output_contract") == case.get("output_contract")) if isinstance(case, dict) else None}}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.report:
        rc.dump_json(report, args.report)
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
