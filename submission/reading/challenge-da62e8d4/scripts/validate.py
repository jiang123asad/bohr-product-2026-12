#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for numerical reproduction results."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reading_common as rc  # noqa: E402

CHALLENGE_ID = "challenge-da62e8d4"
RUN_STATUS = {"ran", "ran_no_metrics", "failed", "timeout", "not_attempted"}
CLASSES = {"reproduced", "partially_reproduced", "not_reproduced", "not_attempted"}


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

    refs = result.get("reference_values") or []
    for r in refs:
        if r.get("metric") in (None, ""):
            errors.append("reference value without metric")
        if not isinstance(r.get("value"), (int, float)):
            errors.append(f"reference {r.get('metric')}: value is not numeric")
        if not isinstance(r.get("tolerance"), (int, float)) or r["tolerance"] < 0:
            errors.append(f"reference {r.get('metric')}: invalid tolerance")
        if r.get("tolerance_type") not in ("relative", "absolute"):
            errors.append(f"reference {r.get('metric')}: invalid tolerance_type")

    candidates = result.get("candidates") or []
    cids = set()
    for c in candidates:
        cid = c.get("candidate_id")
        if not cid:
            errors.append("candidate without candidate_id")
            continue
        if cid in cids:
            errors.append(f"duplicate candidate_id: {cid}")
        cids.add(cid)
        if c.get("status") not in RUN_STATUS:
            errors.append(f"{cid}: invalid run status {c.get('status')}")
        if c.get("timeout_s") is not None and not isinstance(c["timeout_s"], (int, float)):
            errors.append(f"{cid}: timeout_s is not numeric")
        if c.get("status") in ("ran", "ran_no_metrics") and c.get("exit_code") != 0:
            warnings.append(f"{cid}: ran status with non-zero exit")
        if c.get("status") == "ran" and not c.get("metrics"):
            warnings.append(f"{cid}: ran without parsed metrics")
        for a in c.get("attribution") or []:
            if not a.get("code"):
                errors.append(f"{cid}: attribution without code")

    comparison = result.get("comparison") or []
    comp_keys = set()
    for c in comparison:
        key = (c.get("candidate_id"), c.get("metric"))
        if key in comp_keys:
            errors.append(f"duplicate comparison cell: {key}")
        comp_keys.add(key)
        if c.get("candidate_id") not in cids:
            errors.append(f"comparison references unknown candidate: {c.get('candidate_id')}")
        if c.get("status") not in ("pass", "fail", "not_reported"):
            errors.append(f"comparison {key}: invalid status {c.get('status')}")
        if not isinstance(c.get("reference"), (int, float)):
            errors.append(f"comparison {key}: reference not numeric")
        if c.get("status") in ("pass", "fail") and not isinstance(c.get("observed"), (int, float)):
            errors.append(f"comparison {key}: observed not numeric")
        if c.get("status") == "pass" and c.get("abs_error") is not None and c.get("tolerance") is not None:
            limit = (c["tolerance"] * abs(c["reference"]) if c.get("tolerance_type", "relative") == "relative"
                     else c["tolerance"])
            if c["abs_error"] > limit + 1e-9:
                errors.append(f"comparison {key}: pass but abs_error > tolerance")

    counts = result.get("counts") or {}
    expected = {
        "candidates": len(candidates), "reference_values": len(refs), "comparisons": len(comparison),
        "pass": sum(1 for c in comparison if c.get("status") == "pass"),
        "fail": sum(1 for c in comparison if c.get("status") == "fail"),
        "not_reported": sum(1 for c in comparison if c.get("status") == "not_reported"),
    }
    for k, v in expected.items():
        if counts.get(k) != v:
            errors.append(f"counts.{k}={counts.get(k)} != {v}")
    if result.get("candidate_count") != len(candidates):
        errors.append("candidate_count mismatch")
    if result.get("reference_count") != len(refs):
        errors.append("reference_count mismatch")

    rep = result.get("reproducibility") or {}
    cls = rep.get("classification")
    if cls not in CLASSES:
        errors.append(f"invalid reproducibility classification: {cls}")
    passes = expected["pass"]; fails = expected["fail"]; missing = expected["not_reported"]
    if cls == "reproduced":
        if not refs or passes == 0 or fails or missing:
            errors.append("classification reproduced but not every reference metric passed")
    elif cls == "partially_reproduced":
        if not (passes and (fails or missing)):
            errors.append("classification partially_reproduced without a pass and a non-pass")
    elif cls == "not_reproduced":
        if passes or not (fails or missing):
            errors.append("classification not_reproduced but a pass exists or no failure")
    elif cls == "not_attempted":
        if passes:
            errors.append("classification not_attempted but a comparison passed")
    if result.get("status") == "ok" and cls != "reproduced":
        errors.append("status ok but reproducibility is not reproduced")
    if cls == "reproduced" and result.get("status") != "ok":
        errors.append("reproduced but status is not ok")
    if not candidates:
        if result.get("status") != "partial":
            warnings.append("no candidates and status is not partial")
        if cls != "not_attempted":
            errors.append("no candidates but classification is not not_attempted")

    env = result.get("environment") or {}
    for key in ("python_version", "platform", "cwd", "packages"):
        if key not in env:
            errors.append(f"environment missing {key}")
    if not isinstance(env.get("packages"), dict):
        errors.append("environment.packages is not an object")

    report = {"ok": not errors, "errors": errors, "warnings": warnings,
              "checked": {"candidates": len(candidates), "references": len(refs),
                          "comparisons": len(comparison), "classification": cls,
                          "status": result.get("status"),
                          "contract_preserved": (result.get("output_contract") == case.get("output_contract")) if isinstance(case, dict) else None}}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.report:
        rc.dump_json(report, args.report)
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
