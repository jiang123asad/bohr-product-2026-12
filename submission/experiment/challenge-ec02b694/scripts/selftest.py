#!/usr/bin/env python3
"""Synthetic end-to-end test for bounded parameter optimization."""
from __future__ import annotations

import csv
import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    tmp = Path(tempfile.mkdtemp(prefix="opt_selftest_"))
    inp, out = tmp / "input", tmp / "output"
    for d in (inp, out):
        d.mkdir()
    case = json.loads((PKG / "examples" / "mini_case.json").read_text(encoding="utf-8"))
    (inp / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")
    (inp / "task.md").write_text("Recommend a bounded design and parameter settings; do not claim an optimum without data.", encoding="utf-8")
    failures = []

    def expect(name, cond, detail=""):
        print(("PASS " if cond else "FAIL ") + name + (f" :: {detail}" if detail and not cond else ""))
        if not cond:
            failures.append(name)

    base = [sys.executable, str(HERE / "run.py"), "--input", str(inp / "case.json"),
            "--task", str(inp / "task.md"), "--out", str(out)]
    p = run(base)
    expect("exit 0", p.returncode == 0, p.stdout + p.stderr)
    if not (out / "result.json").exists():
        print(p.stdout, p.stderr)
        return 1
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    c = res.get("counts") or {}
    model = res.get("response_model") or {}
    expect("status ok", res.get("status") == "ok", str(res.get("status")))
    expect("feasible grid", c.get("feasible_points", 0) > 0, str(c.get("feasible_points")))
    expect("three designs", c.get("plans") == 3, str(c.get("plans")))
    expect("one recommended", sum(1 for x in res.get("plans") or [] if x.get("recommended")) == 1)
    expect("no optimum without data", res.get("optimum") is None, str(res.get("optimum")))
    expect("no_data model", model.get("status") == "no_data", str(model.get("status")))
    expect("optimum status explicit", model.get("optimum_status") == "not_estimated_no_data", str(model.get("optimum_status")))
    expect("design.csv", (out / "design.csv").exists())
    expect("next_runs.csv", (out / "next_runs.csv").exists())
    expect("constraints_check.csv", (out / "constraints_check.csv").exists())
    expect("optimization.md", (out / "optimization.md").exists())
    expect("plan files", len(list((out / "plans").glob("V*.md"))) == 3)
    expect("no predicted response in design", "predicted" not in (out / "design.csv").read_text(encoding="utf-8").lower())
    expect("contract fields", all(k in res for k in case["output_contract"]), str(res.get("contract_compliance")))

    with (out / "constraints_check.csv").open(encoding="utf-8") as f:
        checks = list(csv.DictReader(f))
    expect("all points feasible", checks and all(r["ok"] == "True" for r in checks), f"{sum(1 for r in checks if r['ok'] != 'True')} bad")

    v = run([sys.executable, str(HERE / "validate.py"), "--input", str(inp / "case.json"),
             "--result", str(out / "result.json"), "--out", str(out)])
    expect("validator", v.returncode == 0, v.stdout + v.stderr)

    # with synthetic response data
    inp2, out2 = tmp / "data_input", tmp / "data_output"
    for d in (inp2, out2):
        d.mkdir()
    rows = []
    for temp in (20, 30, 40, 50, 60):
        for ph in (5.0, 5.5, 6.0, 6.5, 7.0, 7.5):
            for cat in ("A", "B"):
                y = 50 + 0.8 * temp - 0.008 * temp ** 2 + 4 * ph - 0.3 * ph ** 2 + (3 if cat == "B" else 0) + 0.02 * temp * ph
                rows.append({"temperature": temp, "pH": ph, "catalyst": cat, "response": round(y, 3)})
    with (inp2 / "history.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["temperature", "pH", "catalyst", "response"])
        w.writeheader()
        w.writerows(rows)
    case2 = json.loads(json.dumps(case))
    case2["case_id"] = "SYNTH-OPT-DATA"
    case2["data_files"] = ["history.csv"]
    case2["budget"]["runs"] = 30
    (inp2 / "case.json").write_text(json.dumps(case2, indent=2), encoding="utf-8")
    p2 = run([sys.executable, str(HERE / "run.py"), "--input", str(inp2 / "case.json"),
              "--task", str(inp2 / "task.md"), "--out", str(out2)])
    expect("data exit 0", p2.returncode == 0, p2.stdout + p2.stderr)
    res2 = json.loads((out2 / "result.json").read_text(encoding="utf-8"))
    m2 = res2.get("response_model") or {}
    opt = m2.get("optimum") or {}
    expect("model fitted", m2.get("status") == "fitted", str(m2.get("status")))
    expect("R2 high", (m2.get("r2") or 0) > 0.95, str(m2.get("r2")))
    expect("optimum estimated", m2.get("optimum_status") == "estimated_from_fitted_model", str(m2.get("optimum_status")))
    expect("optimum point bounded", opt.get("point", {}).get("temperature", 999) <= 60 and
           opt.get("point", {}).get("pH", 999) <= 7.5, str(opt.get("point")))
    expect("CI present", isinstance(opt.get("ci95"), list) and len(opt["ci95"]) == 2, str(opt.get("ci95")))

    # conflicting constraints: no feasible point
    inp3, out3 = tmp / "conflict_input", tmp / "conflict_output"
    for d in (inp3, out3):
        d.mkdir()
    case3 = json.loads(json.dumps(case))
    case3["case_id"] = "SYNTH-OPT-CONFLICT"
    case3["constraints"] = [{"factor": "temperature", "op": "<=", "value": 10}]
    (inp3 / "case.json").write_text(json.dumps(case3, indent=2), encoding="utf-8")
    p3 = run([sys.executable, str(HERE / "run.py"), "--input", str(inp3 / "case.json"),
              "--task", str(inp3 / "task.md"), "--out", str(out3)])
    expect("conflict exit 0", p3.returncode == 0, p3.stdout + p3.stderr)
    res3 = json.loads((out3 / "result.json").read_text(encoding="utf-8"))
    expect("conflict partial", res3.get("status") == "partial", str(res3.get("status")))
    expect("conflict no optimum", res3.get("optimum") is None)
    expect("conflict no plans", (res3.get("counts") or {}).get("plans") == 0)

    shutil.rmtree(tmp, ignore_errors=True)
    if failures:
        print("SELF-TEST FAIL: " + ", ".join(failures))
        return 1
    print("SELF-TEST PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
