#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for numerical reproduction results."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reading_common as rc  # noqa: E402

CHALLENGE_ID = "challenge-da62e8d4"
RUN_STATUS = {"ran", "ran_no_metrics", "failed", "timeout", "not_attempted"}
CLASSES = {"reproduced", "partially_reproduced", "not_reproduced", "not_attempted"}


def is_number(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def close(actual, expected):
    return math.isclose(actual, expected, rel_tol=1e-9, abs_tol=1e-12)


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
    if not isinstance(result, dict):
        print(json.dumps({"ok": False, "errors": ["result.json is not a JSON object"], "warnings": []}, indent=2))
        return 1
    inp = Path(args.input)
    case = rc.load_json(inp, {}) or {} if inp.is_file() and inp.suffix.lower() == ".json" else rc.find_case(args.input)[0]
    ce, cw = rc.check_core(result, case, rp.parent, CHALLENGE_ID)
    errors.extend(ce); warnings.extend(cw)
    for req_k in ("result", "uncertainties", "parameter_alignment", "reproduction_checklist"):
        if req_k not in result:
            errors.append(f"missing top-level field: {req_k}")

    refs = result.get("reference_values") or []
    for r in refs:
        if r.get("metric") in (None, ""):
            errors.append("reference value without metric")
        if not is_number(r.get("value")):
            errors.append(f"reference {r.get('metric')}: value is not finite numeric")
        if not is_number(r.get("tolerance")) or r["tolerance"] < 0:
            errors.append(f"reference {r.get('metric')}: invalid tolerance")
        if r.get("tolerance_type") not in ("relative", "absolute", "percent"):
            errors.append(f"reference {r.get('metric')}: invalid tolerance_type")

    candidates = result.get("candidates") or []
    cids = set()
    candidate_by_id = {}
    for c in candidates:
        cid = c.get("candidate_id")
        if not cid:
            errors.append("candidate without candidate_id")
            continue
        if cid in cids:
            errors.append(f"duplicate candidate_id: {cid}")
        cids.add(cid)
        candidate_by_id[cid] = c
        if c.get("status") not in RUN_STATUS:
            errors.append(f"{cid}: invalid run status {c.get('status')}")
        if c.get("timeout_s") is not None and (not is_number(c["timeout_s"]) or c["timeout_s"] <= 0):
            errors.append(f"{cid}: timeout_s is not a positive finite number")
        if c.get("status") in ("ran", "ran_no_metrics") and c.get("exit_code") != 0:
            warnings.append(f"{cid}: ran status with non-zero exit")
        if c.get("status") == "ran" and not c.get("metrics"):
            warnings.append(f"{cid}: ran without parsed metrics")
        for metric, value in (c.get("metrics") or {}).items():
            if not is_number(value):
                errors.append(f"{cid}: metric {metric} is not finite numeric")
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
        state = c.get("status")
        if state not in ("pass", "fail", "not_reported"):
            errors.append(f"comparison {key}: invalid status {state}")
        if not is_number(c.get("reference")):
            errors.append(f"comparison {key}: reference not finite numeric")
        if c.get("tolerance_type") not in ("relative", "absolute", "percent"):
            errors.append(f"comparison {key}: invalid tolerance_type")
        if not is_number(c.get("tolerance")) or c.get("tolerance", -1) < 0:
            errors.append(f"comparison {key}: invalid tolerance")
        if state == "not_reported" and c.get("observed") is not None:
            errors.append(f"comparison {key}: not_reported must have null observed")
        if state in ("pass", "fail"):
            run = candidate_by_id.get(c.get("candidate_id")) or {}
            if run.get("status") != "ran":
                errors.append(f"comparison {key}: {state} from non-successful run {run.get('status')}")
            if not is_number(c.get("observed")):
                errors.append(f"comparison {key}: observed not finite numeric")
            numeric = all(is_number(c.get(k)) for k in ("reference", "observed", "tolerance"))
            if numeric and c.get("tolerance_type") in ("relative", "absolute", "percent"):
                expected_abs = abs(c["observed"] - c["reference"])
                expected_rel = None if c["reference"] == 0 else expected_abs / abs(c["reference"])
                if c["tolerance_type"] == "relative":
                    limit = c["tolerance"] * abs(c["reference"])
                elif c["tolerance_type"] == "percent":
                    limit = c["tolerance"] * abs(c["reference"]) / 100.0
                else:
                    limit = c["tolerance"]
                if not is_number(c.get("abs_error")) or not close(c["abs_error"], expected_abs):
                    errors.append(f"comparison {key}: abs_error does not match observed/reference")
                if expected_rel is None:
                    if c.get("rel_error") is not None or c.get("relative_error_defined") is not False:
                        errors.append(f"comparison {key}: relative error must be undefined at zero reference")
                elif not is_number(c.get("rel_error")) or not close(c["rel_error"], expected_rel):
                    errors.append(f"comparison {key}: rel_error does not match observed/reference")
                if c.get("limit") is not None and (not is_number(c["limit"]) or not close(c["limit"], limit)):
                    errors.append(f"comparison {key}: limit does not match tolerance")
                expected_state = "pass" if expected_abs <= limit else "fail"
                if state != expected_state:
                    errors.append(f"comparison {key}: status {state} != {expected_state} at declared tolerance")
                if c.get("within_tolerance") is not (expected_state == "pass"):
                    errors.append(f"comparison {key}: within_tolerance inconsistent with status")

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
    successful = any(c.get("status") in ("ran", "ran_no_metrics") for c in candidates)
    expected_all_pass = (bool(refs) and bool(candidates) and bool(comparison) and passes == len(comparison)
                         and all(c.get("status") == "ran" for c in candidates))
    if rep.get("all_pass") is not expected_all_pass:
        errors.append("reproducibility.all_pass inconsistent with runs/comparisons")
    if rep.get("any_pass") is not bool(passes):
        errors.append("reproducibility.any_pass inconsistent with comparisons")
    if cls in ("reproduced", "partially_reproduced", "not_reproduced") and not successful:
        errors.append(f"classification {cls} but no candidate completed successfully")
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
    # Keep the machine-readable result self-contained as well as printing/reporting.
    result["validation"] = report
    rc.dump_json(result, rp)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.report:
        rc.dump_json(report, args.report)
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
