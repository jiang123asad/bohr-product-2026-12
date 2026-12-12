#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for literature data cleaning."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reading_common as rc  # noqa: E402

CHALLENGE_ID = "challenge-f4bca185"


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

    records = result.get("records") or []
    row_ids = set()
    for r in records:
        rid = r.get("row_id")
        if not rid:
            errors.append("record without row_id")
            continue
        if rid in row_ids:
            errors.append(f"duplicate row_id: {rid}")
        row_ids.add(rid)
        if not r.get("source_id"):
            errors.append(f"{rid}: missing source_id")
        if not r.get("table_id"):
            errors.append(f"{rid}: missing table_id")
        status = r.get("conversion_status")
        if status not in ("unchanged", "converted", "range", "below_detection", "above_detection",
                          "unknown_unit", None):
            errors.append(f"{rid}: invalid conversion_status {status}")
        if status == "unknown_unit" and not r.get("unit_raw"):
            errors.append(f"{rid}: unknown unit without unit_raw")
        if "missing_value" in (r.get("flags") or []) and r.get("value") is not None:
            errors.append(f"{rid}: missing_value but numeric value present")
        if status == "range" and not (r.get("value_low") is not None and r.get("value_high") is not None):
            errors.append(f"{rid}: range without low/high")
        if status in ("below_detection", "above_detection") and r.get("value") is not None:
            errors.append(f"{rid}: censored value was imputed")
        if r.get("conversion_status") == "converted" and r.get("value") is not None:
            if not isinstance(r.get("value"), (int, float)):
                errors.append(f"{rid}: converted value is not numeric")
            if not r.get("unit"):
                errors.append(f"{rid}: converted value without canonical unit")
        if r.get("duplicate_of") and r["duplicate_of"] not in row_ids:
            warnings.append(f"{rid}: duplicate_of points to a later/unknown row")

    dupes = result.get("duplicates") or []
    for d in dupes:
        if d.get("row_id") not in row_ids:
            errors.append(f"duplicate summary references unknown row {d.get('row_id')}")
        if d.get("status") not in ("duplicate_exact", "duplicate_key", "key_conflict"):
            errors.append(f"unknown duplicate status: {d.get('status')}")

    schema = result.get("schema") or {}
    if schema.get("row_count") != len(records):
        errors.append("schema.row_count mismatch")
    if schema.get("imputed_count") != 0:
        errors.append("schema.imputed_count must be 0")
    if not schema.get("fields"):
        errors.append("schema.fields missing")
    for f in schema.get("fields") or []:
        if not f.get("name") or not f.get("type"):
            errors.append("schema field without name/type")
    if result.get("row_count") != len(records):
        errors.append("row_count mismatch")
    if result.get("table_count") != len(result.get("tables") or []):
        errors.append("table_count mismatch")
    counts = result.get("counts") or {}
    for k, v in (("tables", len(result.get("tables") or [])), ("rows", len(records)),
                 ("changes", len(result.get("cleaning_log") or [])),
                 ("duplicates", len(dupes)), ("conflicts", sum(1 for d in dupes if d.get("status") == "key_conflict")),
                 ("unknown_units", sum(1 for r in records if r.get("conversion_status") == "unknown_unit")),
                 ("needs_review", sum(1 for r in records if r.get("needs_review")))):
        if counts.get(k) != v:
            errors.append(f"counts.{k}={counts.get(k)} != {v}")
    if counts.get("imputed") != 0:
        errors.append("counts.imputed must be 0")
    for log in result.get("cleaning_log") or []:
        if not log.get("rule"):
            errors.append("cleaning-log entry without rule")
        if not log.get("row_id"):
            errors.append("cleaning-log entry without row_id")

    if not records:
        if result.get("status") not in ("empty", "partial", "error"):
            errors.append("no records but status is not empty/partial/error")
    if result.get("status") == "ok" and any(r.get("conversion_status") == "unknown_unit" for r in records):
        errors.append("status ok but unknown-unit rows exist")
    if result.get("status") == "ok" and dupes and any(d.get("status") == "key_conflict" for d in dupes):
        errors.append("status ok but key conflicts exist")

    report = {"ok": not errors, "errors": errors, "warnings": warnings,
              "checked": {"tables": len(result.get("tables") or []), "rows": len(records),
                          "duplicates": len(dupes), "unknown_units": counts.get("unknown_units"),
                          "status": result.get("status"),
                          "contract_preserved": (result.get("output_contract") == case.get("output_contract")) if isinstance(case, dict) else None}}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.report:
        rc.dump_json(report, args.report)
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
