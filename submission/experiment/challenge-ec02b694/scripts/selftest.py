#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end & booking-contract test for challenge-ec02b694 (v2.0)."""

from __future__ import annotations

import csv
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent


def run_cmd(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="opt_selftest_"))
    failures = []

    def expect(name, cond, detail=""):
        print(("PASS " if cond else "FAIL ") + name + (f" :: {detail}" if detail and not cond else ""))
        if not cond:
            failures.append(name)

    try:
        # 1. Base synthetic case without response data
        inp, out = tmp / "input", tmp / "output"
        inp.mkdir(); out.mkdir()
        case = json.loads((PKG / "examples" / "mini_case.json").read_text(encoding="utf-8"))
        (inp / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")
        (inp / "task.md").write_text("Recommend a bounded design and parameter settings; do not claim an optimum without data.", encoding="utf-8")

        # Verify --stage intake writes briefing.md without prematurely creating result.json
        p_in = run_cmd([sys.executable, "-B", str(HERE / "run.py"), "--input", str(inp / "case.json"),
                        "--task", str(inp / "task.md"), "--out", str(out), "--work", str(tmp / "w1"), "--stage", "intake"])
        expect("intake exit 0", p_in.returncode == 0, p_in.stdout + p_in.stderr)
        expect("intake no premature result.json", not (out / "result.json").exists() and (tmp / "w1" / "briefing.md").exists())

        p = run_cmd([sys.executable, "-B", str(HERE / "run.py"), "--input", str(inp / "case.json"),
                     "--task", str(inp / "task.md"), "--out", str(out), "--work", str(tmp / "w1")])
        expect("exit 0", p.returncode == 0, p.stdout + p.stderr)
        res = json.loads((out / "result.json").read_text(encoding="utf-8"))
        c = res.get("counts") or {}
        model = res.get("response_model") or {}
        expect("status ok", res.get("status") == "ok", str(res.get("status")))
        expect("feasible grid", c.get("feasible_points", 0) > 0)
        expect("three designs", c.get("plans") == 3 and all(bool(x.get("points")) for x in res.get("plans") or []))
        expect("one recommended", sum(1 for x in res.get("plans") or [] if x.get("recommended")) == 1)
        expect("no optimum without data", res.get("optimum") is None)
        expect("no_data model", model.get("status") == "no_data")
        expect("prospective disclaimer", "NOT claimed as actual laboratory execution" in str(res.get("prospective_disclaimer")))

        v = run_cmd([sys.executable, "-B", str(HERE / "validate.py"), "--input", str(inp / "case.json"),
                     "--result", str(out / "result.json"), "--out", str(out)])
        expect("validator base", v.returncode == 0, v.stdout + v.stderr)

        # 2. Low/high range schema + prospective booking block contract + historical data + custom contract keys
        inp2, out2 = tmp / "data_input", tmp / "data_output"
        inp2.mkdir(); out2.mkdir()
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
        (inp2 / "source_note.md").write_text("Synthetic catalyst thermal stability limit is 60 C.", encoding="utf-8")
        case2 = {
            "case_id": "SYNTH-OPT-BOOKING",
            "factors": [
                {"name": "temperature", "low": 20, "high": 80, "step": 10, "unit": "C"},
                {"name": "pH", "range": [5.0, 8.0], "step": 0.5, "unit": ""},
                {"name": "catalyst", "choices": ["A", "B"], "type": "categorical"},
            ],
            "constraints": ["temperature <= 60", "pH <= 7.5"],
            "booking_contract": {
                "max_runs": 36,
                "max_cost": 4000,
                "fixed_cost": 200,
                "cost_per_run": 50,
                "hours_per_run": 1.5,
                "batch_size": 2,
                "booking_block_hours": 4.0,
                "cost_per_block": 300,
            },
            "data_files": ["history.csv"],
            "output_contract": ["plans", "optimum", "booking_audit_summary", "safety_confirmations"],
        }
        (inp2 / "case.json").write_text(json.dumps(case2, indent=2), encoding="utf-8")
        p2 = run_cmd([sys.executable, "-B", str(HERE / "run.py"), "--input", str(inp2 / "case.json"),
                      "--out", str(out2), "--work", str(tmp / "w2")])
        expect("booking exit 0", p2.returncode == 0, p2.stdout + p2.stderr)
        res2 = json.loads((out2 / "result.json").read_text(encoding="utf-8"))
        m2 = res2.get("response_model") or {}
        expect("model fitted", m2.get("status") == "fitted")
        expect("R2 > 0.95", (m2.get("r2") or 0) > 0.95)
        expect("custom contract filled", res2.get("booking_audit_summary") is not None and res2.get("safety_confirmations") is not None)
        v2 = run_cmd([sys.executable, "-B", str(HERE / "validate.py"), "--input", str(inp2 / "case.json"),
                      "--result", str(out2 / "result.json"), "--out", str(out2)])
        expect("validator booking", v2.returncode == 0, v2.stdout + v2.stderr)

        # 3. Conflicting constraints: empty feasible region
        inp3, out3 = tmp / "conflict_input", tmp / "conflict_output"
        inp3.mkdir(); out3.mkdir()
        case3 = json.loads(json.dumps(case))
        case3["case_id"] = "SYNTH-OPT-CONFLICT"
        case3["constraints"] = [{"factor": "temperature", "op": "<=", "value": 10}]
        (inp3 / "case.json").write_text(json.dumps(case3, indent=2), encoding="utf-8")
        p3 = run_cmd([sys.executable, "-B", str(HERE / "run.py"), "--input", str(inp3 / "case.json"),
                      "--out", str(out3), "--work", str(tmp / "w3")])
        expect("conflict exit 0", p3.returncode == 0)
        res3 = json.loads((out3 / "result.json").read_text(encoding="utf-8"))
        expect("conflict partial", res3.get("status") == "partial")
        expect("conflict no optimum", res3.get("optimum") is None)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if failures:
        print("SELF-TEST FAIL: " + ", ".join(failures))
        return 1
    print("SELF-TEST PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
