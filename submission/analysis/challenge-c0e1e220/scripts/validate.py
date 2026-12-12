#!/usr/bin/env python3
"""Independent validator for statistical-analysis outputs."""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

CHALLENGE_ID = "challenge-c0e1e220"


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
    check("case-id", str(res.get("case_id")) == str(case.get("case_id") or case.get("id") or "unknown"),
          f"{res.get('case_id')} vs {case.get('case_id')}")
    check("challenge-id", res.get("challenge_id") == CHALLENGE_ID, str(res.get("challenge_id")))
    check("status", res.get("status") in {"ok", "partial", "empty", "error"}, str(res.get("status")))
    if "output_contract" in case:
        check("contract", res.get("output_contract") == case.get("output_contract"), "contract changed")
    else:
        check("contract", res.get("output_contract") is None)

    out = Path(args.out)
    for art in res.get("artifacts") or []:
        p = out / art["path"]
        check(f"artifact:{art['path']}", p.exists(), str(p))
        if p.exists() and art.get("sha256"):
            check(f"artifact-hash:{art['path']}", C.sha256_file(p) == art["sha256"], "hash mismatch")

    counts = res.get("counts") or {}
    if res.get("status") not in {"empty", "error"}:
        check("counts", bool(counts), "missing counts")
        if counts:
            check("row-reconciliation",
                  int(counts.get("input_rows", -1)) == int(counts.get("rows_analysed", -2)) + int(counts.get("exact_duplicates_removed", -3)),
                  f"{counts.get('input_rows')} != {counts.get('rows_analysed')} + {counts.get('exact_duplicates_removed')}")
        tests = res.get("tests") or []
        check("tests-present", bool(tests), "no test rows")
        for t in tests:
            tid = t.get("analysis")
            if t.get("p_exact") is not None:
                p = float(t["p_exact"])
                check(f"p-range:{tid}", 0.0 <= p <= 1.0, str(p))
                check(f"method:{tid}", bool(t.get("method")), "missing method")
                check(f"effect:{tid}", t.get("effect_value") is not None or t.get("kind") == "categorical",
                      "missing effect size")
                check(f"n:{tid}", t.get("n_used") is not None, "missing n")
                if t.get("p_adjusted") is not None:
                    check(f"adjusted-ge-raw:{tid}", float(t["p_adjusted"]) + 1e-12 >= p,
                          f"{t['p_adjusted']} < {p}")
            check(f"mode:{tid}", t.get("mode") in {"confirmatory", "exploratory"}, str(t.get("mode")))
        check("descriptives", bool(res.get("descriptives")), "no descriptives")
        check("assumptions", bool(res.get("assumption_checks")), "no assumption checks")
        check("plan", bool(res.get("analysis_plan")), "no analysis plan")
        plan = res.get("analysis_plan") or {}
        if plan.get("mode") == "confirmatory":
            check("confirmatory-primary-declared", bool(plan.get("outcomes")), "confirmatory without outcomes")
        check("report", (out / "report.md").exists(), "report.md missing", warning_only=True)
        if (out / "tests.csv").exists():
            with open(out / "tests.csv", encoding="utf-8", newline="") as fh:
                n = sum(1 for _ in csv.DictReader(fh))
            check("tests.csv-row-count", n == len(tests), f"{n} vs {len(tests)}")

    ok = not errors
    C.write_json(args.report or out / "validation.json",
                 {"ok": ok, "challenge_id": CHALLENGE_ID, "checks": checks,
                  "errors": errors, "warnings": warnings, "validated_at": C.utc_now()})
    print(json.dumps({"ok": ok, "errors": errors, "warnings": warnings}, indent=2, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
