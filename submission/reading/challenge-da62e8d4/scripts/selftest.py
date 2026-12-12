#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end test for numerical reproduction.

Two candidate Euler solvers: A uses dt=0.1 and matches the synthetic reference;
B uses dt=0.2 and deviates. Tests pass/fail comparison, attribution, a fully
reproduced single-candidate branch, the missing-code branch and the validator.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "scripts" / "run.py"
VALIDATE = ROOT / "scripts" / "validate.py"

A = """import json
y = 1.0
dt = 0.1
for _ in range(10):
    y -= dt * y
print(f"y_final={y:.6f}")
json.dump({"y_final": y, "dt": dt, "steps": 10}, open("metrics.json", "w"))
"""
B = """import json
y = 1.0
dt = 0.2
for _ in range(5):
    y -= dt * y
print(f"y_final={y:.6f}")
json.dump({"y_final": y, "dt": dt, "steps": 5}, open("metrics.json", "w"))
"""


def run(cmd):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    failures = []
    tmp = Path(tempfile.mkdtemp(prefix="numerical-selftest-"))
    inp, out, work = tmp / "input", tmp / "output", tmp / "work"
    inp.mkdir(); work.mkdir()
    (inp / "candidate_a.py").write_text(A, encoding="utf-8")
    (inp / "candidate_b.py").write_text(B, encoding="utf-8")
    (inp / "paper.txt").write_text(
        "Synthetic method: explicit Euler for dy/dt=-y, y(0)=1, dt=0.1 for 10 steps. "
        "Reported y_final = 0.348678 with absolute tolerance 0.01.\n", encoding="utf-8")
    refs = [{"metric": "y_final", "value": 0.348678, "tolerance": 0.01, "tolerance_type": "absolute",
             "source": "paper.txt", "page": 1, "quote": "Reported y_final = 0.348678"}]
    case = {"case_id": "synthetic-numerical-001",
            "candidates": [{"id": "A", "path": "candidate_a.py", "note": "dt=0.1"},
                           {"id": "B", "path": "candidate_b.py", "note": "dt=0.2"}],
            "reference_values": refs,
            "output_contract": {"candidates": "list", "comparison": "list",
                                "reproduction": "object", "environment": "object"}}
    (inp / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    (inp / "task.md").write_text("SYNTHETIC EXAMPLE - NOT A FORMAL CASE ANSWER\nRun candidates and compare with the declared tolerance.\n", encoding="utf-8")

    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp), "--out", str(out), "--work", str(work)])
    if code != 0:
        failures.append(f"run failed: {stderr or stdout}")
        print("SELF-TEST FAIL")
        for f in failures:
            print(" -", f)
        return 1
    result = load(out / "result.json")
    runs = result.get("candidates") or []
    if len(runs) != 2:
        failures.append(f"candidates={len(runs)} != 2")
    by = {r["candidate_id"]: r for r in runs}
    if by.get("A", {}).get("status") != "ran":
        failures.append(f"A status {by.get('A', {}).get('status')} != ran")
    if by.get("B", {}).get("status") != "ran":
        failures.append(f"B status {by.get('B', {}).get('status')} != ran")
    comp = result.get("comparison") or []
    cby = {c["candidate_id"]: c for c in comp}
    if cby.get("A", {}).get("status") != "pass":
        failures.append(f"A comparison {cby.get('A', {}).get('status')} != pass")
    if cby.get("B", {}).get("status") != "fail":
        failures.append(f"B comparison {cby.get('B', {}).get('status')} != fail")
    if result.get("reproducibility", {}).get("classification") != "partially_reproduced":
        failures.append(f"classification {result.get('reproducibility', {}).get('classification')} != partially_reproduced")
    if result.get("status") != "partial":
        failures.append(f"status {result.get('status')} != partial")
    codes = {a["code"] for a in by.get("B", {}).get("attribution") or []}
    if "deviation_beyond_tolerance" not in codes:
        failures.append(f"B attribution missing deviation: {codes}")
    if "implementation_or_parameter_difference" not in codes:
        failures.append(f"B attribution missing cross-candidate difference: {codes}")
    env = result.get("environment") or {}
    if env.get("python_version") is None or not env.get("packages"):
        failures.append("environment snapshot incomplete")

    code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input", str(inp), "--result", str(out / "result.json")])
    if code != 0:
        failures.append(f"validate failed: {stdout or stderr}")

    # fully reproduced with A only
    inp2, out2 = tmp / "pass", tmp / "pass_out"
    inp2.mkdir()
    for name in ("candidate_a.py", "paper.txt"):
        (inp2 / name).write_text((inp / name).read_text(encoding="utf-8"), encoding="utf-8")
    case2 = dict(case); case2["candidates"] = [{"id": "A", "path": "candidate_a.py"}]
    (inp2 / "case.json").write_text(json.dumps(case2, ensure_ascii=False, indent=2), encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp2), "--out", str(out2), "--work", str(work)])
    if code != 0:
        failures.append(f"pass run failed: {stderr or stdout}")
    else:
        pr = load(out2 / "result.json")
        if pr.get("reproducibility", {}).get("classification") != "reproduced":
            failures.append(f"A-only classification {pr.get('reproducibility', {}).get('classification')} != reproduced")
        if pr.get("status") != "ok":
            failures.append(f"A-only status {pr.get('status')} != ok")
        code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input", str(inp2), "--result", str(out2 / "result.json")])
        if code != 0:
            failures.append(f"A-only validate failed: {stdout or stderr}")

    # missing code
    inp3, out3 = tmp / "none", tmp / "none_out"
    inp3.mkdir()
    (inp3 / "case.json").write_text(json.dumps({"case_id": "synthetic-no-code",
                                                "reference_values": refs}), encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp3), "--out", str(out3), "--work", str(work)])
    if code != 0:
        failures.append(f"no-code run failed: {stderr or stdout}")
    else:
        nr = load(out3 / "result.json")
        if nr.get("status") != "partial":
            failures.append(f"no-code status {nr.get('status')} != partial")
        if nr.get("reproducibility", {}).get("classification") != "not_attempted":
            failures.append("no-code classification not not_attempted")
        if not any("candidate numerical implementation" in m for m in nr.get("missing") or []):
            failures.append("no-code missing implementation not recorded")

    print("SELF-TEST", "PASS" if not failures else "FAIL")
    for f in failures:
        print(" -", f)
    print("artifacts:", tmp)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
