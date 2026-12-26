#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for source-grounded bounded parameter optimization (v2.0)."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import run as R  # noqa: E402

CHALLENGE_ID = "challenge-ec02b694"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--report", default=None)
    args = ap.parse_args(argv)
    errors, warnings, checks = [], [], []

    def check(name, ok, detail="", warning_only=False):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})
        if not ok:
            (warnings if warning_only else errors).append(f"{name}: {detail}")

    inp = Path(args.input)
    if inp.is_dir():
        inp = (inp / "case.json") if (inp / "case.json").exists() else (inp / "input.json")
    case, err = C.load_case(inp)
    check("case-readable", not err, err)
    rp = Path(args.result)
    check("result-exists", rp.exists(), str(rp))
    if not rp.exists():
        C.write_json(args.report or Path(args.out) / "validation.json",
                     {"ok": False, "errors": errors, "warnings": warnings, "checks": checks})
        print(json.dumps({"ok": False, "errors": errors}, indent=2))
        return 1

    res = C.read_json(rp)
    out = Path(args.out)
    check("case-id", str(res.get("case_id")) == str(case.get("case_id") or case.get("id") or "unknown"),
          f"{res.get('case_id')} vs {case.get('case_id')}")
    check("challenge-id", res.get("challenge_id") == CHALLENGE_ID, str(res.get("challenge_id")))
    check("status", res.get("status") in {"ok", "partial", "empty", "error"}, str(res.get("status")))
    for outer in ("case_id", "result", "evidence", "status", "uncertainties"):
        check(f"outer:{outer}", outer in res, f"missing {outer}")

    if "output_contract" in case:
        check("contract-echo", res.get("output_contract") == case.get("output_contract"), "contract changed")
        req_keys = R.extract_contract_key_list(case.get("output_contract"))
        model_st = (res.get("response_model") or {}).get("status")
        missing_live = [
            k for k in req_keys
            if not ("optim" in k.lower() and model_st != "fitted" and k in res)
            and (k not in res or res.get(k) is None or R._is_placeholder(res.get(k)))
        ]
        check("contract-zero-unmapped", len(missing_live) == 0,
              f"missing_or_placeholder={missing_live} (populate in enrichment.json contract_fields or result.json)")

    for art in res.get("artifacts") or []:
        p = out / art["path"]
        check(f"artifact:{art['path']}", p.exists(), str(p))
        if p.exists() and art.get("sha256"):
            check(f"artifact-hash:{art['path']}", C.sha256_file(p) == art["sha256"], "hash mismatch")

    if res.get("status") in {"ok", "partial"}:
        for f in ("optimization.md", "design.json", "design.csv", "next_runs.csv",
                  "constraints_check.csv", "candidates.csv", "response_model.json"):
            check(f"file:{f}", (out / f).exists(), f"{f} missing")
        counts = res.get("counts") or {}
        model = res.get("response_model") or {}
        check("factors", counts.get("factors", 0) > 0, "no factors")
        check("finite-domain", all(f.get("finite") for f in res.get("factors") or []), "non-finite factor")
        check("prospective-disclaimer", bool(res.get("prospective_disclaimer")), "missing prospective planning disclaimer")
        if res.get("status") == "ok":
            check("three-designs", len(res.get("plans") or []) == 3, str(len(res.get("plans") or [])))
            check("one-recommended", sum(1 for p in res.get("plans") or [] if p.get("recommended")) == 1)
            check("feasible-grid", counts.get("feasible_points", 0) > 0, str(counts.get("feasible_points")))

        if model.get("status") == "fitted":
            opt = model.get("optimum") or {}
            check("optimum-present", bool(opt.get("point")), "fitted model without optimum")
            check("optimum-bounded", all(
                (f.get("type") == "categorical" and str(opt.get("point", {}).get(f["name"])) in [str(v) for v in f.get("values", [])]) or
                (f.get("type") != "categorical" and min(f["values"]) <= float(opt.get("point", {}).get(f["name"], -1e9)) <= max(f["values"]))
                for f in res.get("factors") or []
            ), str(opt.get("point")))
            ok_c, why_c = R.constraint_ok(opt.get("point") or {}, res.get("constraints") or [], res.get("factors") or [])
            check("optimum-constraints", ok_c, why_c)
            check("optimum-ci", isinstance(opt.get("ci95"), list) and len(opt["ci95"]) == 2 and opt["ci95"][0] <= opt["predicted_response"] <= opt["ci95"][1],
                  str(opt.get("ci95")))
        else:
            check("no-optimum", res.get("optimum") is None, "optimum fabricated without fitted model")
            check("optimum-status", str(model.get("optimum_status", "")).startswith("not_estimated"),
                  str(model.get("optimum_status")))

        dc = out / "constraints_check.csv"
        if dc.exists():
            with dc.open(encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            if counts.get("feasible_points", 0) > 0:
                check("all-design-points-feasible", bool(rows) and all(str(r.get("ok")).lower() == "true" for r in rows),
                      f"{sum(1 for r in rows if str(r.get('ok')).lower() != 'true')} infeasible")
        design_csv = out / "design.csv"
        if design_csv.exists() and design_csv.read_text(encoding="utf-8").strip():
            header = design_csv.read_text(encoding="utf-8").splitlines()[0].lower()
            check("no-invented-response", "predicted" not in header and "response" not in header,
                  "design.csv contains an invented response column")

        # Verify booking/price arithmetic independently
        contract = res.get("booking_contract") or {}
        for p in res.get("plans") or []:
            expected_ec = R.compute_plan_economics(int(p["n_runs"]), contract)
            if expected_ec["cost_known"] is not None:
                check(f"cost-arithmetic:{p['version']}", abs(float(p.get("cost_known") or 0) - expected_ec["cost_known"]) < 1e-2,
                      f"got {p.get('cost_known')} vs expected {expected_ec['cost_known']}")

    ok = not errors
    C.write_json(args.report or out / "validation.json",
                 {"ok": ok, "challenge_id": CHALLENGE_ID, "checks": checks,
                  "errors": errors, "warnings": warnings, "validated_at": C.utc_now()})
    print(json.dumps({"ok": ok, "errors": errors, "warnings": warnings}, indent=2, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
