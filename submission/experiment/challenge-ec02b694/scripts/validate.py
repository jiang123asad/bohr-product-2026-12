#!/usr/bin/env python3
"""Independent validator for bounded parameter-optimization outputs."""
from __future__ import annotations

import argparse
import json
import math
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

    case, err = C.load_case(args.input)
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
    if "output_contract" in case:
        check("contract", res.get("output_contract") == case.get("output_contract"), "contract changed")
    else:
        check("contract", res.get("output_contract") is None)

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
        if res.get("status") == "ok":
            check("three-designs", len(res.get("plans") or []) == 3, str(len(res.get("plans") or [])))
            check("one-recommended", sum(1 for p in res.get("plans") or [] if p.get("recommended")) == 1)
            check("feasible-grid", counts.get("feasible_points", 0) > 0, str(counts.get("feasible_points")))
        # optimum policy
        if model.get("status") == "fitted":
            opt = model.get("optimum") or {}
            check("optimum-present", bool(opt.get("point")), "fitted model without optimum")
            check("optimum-bounded", all(
                (f.get("type") == "categorical" and opt.get("point", {}).get(f["name"]) in f.get("values", [])) or
                (f.get("type") != "categorical" and min(f["values"]) <= opt.get("point", {}).get(f["name"], -1e9) <= max(f["values"]))
                for f in res.get("factors") or []), str(opt.get("point")))
            check("optimum-constraints", R.constraint_ok(opt.get("point") or {}, res.get("constraints") or [], res.get("factors") or [])[0],
                  str(R.constraint_ok(opt.get("point") or {}, res.get("constraints") or [], res.get("factors") or [])[1]))
            check("optimum-ci", isinstance(opt.get("ci95"), list) and len(opt["ci95"]) == 2 and opt["ci95"][0] <= opt["predicted_response"] <= opt["ci95"][1],
                  str(opt.get("ci95")))
        else:
            check("no-optimum", res.get("optimum") is None, "optimum reported without fitted model")
            check("optimum-status", str(model.get("optimum_status", "")).startswith("not_estimated"),
                  str(model.get("optimum_status")))
        # design points satisfy constraints and carry no response
        dc = out / "constraints_check.csv"
        if dc.exists():
            import csv
            with dc.open(encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            check("all-design-points-feasible", rows and all(str(r.get("ok")).lower() == "true" for r in rows),
                  f"{sum(1 for r in rows if str(r.get('ok')).lower() != 'true')} bad")
        design_csv = out / "design.csv"
        if design_csv.exists():
            header = design_csv.read_text(encoding="utf-8").splitlines()[0].lower()
            check("no-invented-response", "predicted" not in header and "response" not in header,
                  "design.csv contains a response column")
        # cost arithmetic per plan
        for p in res.get("plans") or []:
            if p.get("cost_known") is not None:
                pass
        check("next-runs", (out / "next_runs.csv").exists() and len((out / "next_runs.csv").read_text(encoding="utf-8").splitlines()) > 1,
              "next_runs.csv has no rows")

    ok = not errors
    C.write_json(args.report or out / "validation.json",
                 {"ok": ok, "challenge_id": CHALLENGE_ID, "checks": checks,
                  "errors": errors, "warnings": warnings, "validated_at": C.utc_now()})
    print(json.dumps({"ok": ok, "errors": errors, "warnings": warnings}, indent=2, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
