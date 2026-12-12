#!/usr/bin/env python3
"""Synthetic end-to-end test for protocol generation/refinement."""
from __future__ import annotations

import json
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
    tmp = Path(tempfile.mkdtemp(prefix="protocol_selftest_"))
    inp, out = tmp / "input", tmp / "output"
    for d in (inp, out):
        d.mkdir()
    case = json.loads((PKG / "examples" / "mini_case.json").read_text(encoding="utf-8"))
    (inp / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")
    (inp / "task.md").write_text("Generate and compare three versioned protocols for this objective.", encoding="utf-8")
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
    ss = res.get("sample_size") or {}
    c = res.get("counts") or {}
    expect("status ok", res.get("status") == "ok", str(res.get("status")))
    expect("n per group computed", ss.get("n_per_group") == 63, str(ss.get("n_per_group")))
    expect("power method", ss.get("method") == "two_group_mean", str(ss.get("method")))
    expect("three candidates", c.get("candidates") == 3, str(c.get("candidates")))
    expect("one recommended", sum(1 for x in res.get("candidates") or [] if x.get("recommended")) == 1,
           str(res.get("candidates")))
    expect("protocol.md", (out / "protocol.md").exists())
    expect("variables.csv", (out / "variables.csv").exists())
    expect("controls.csv", (out / "controls.csv").exists())
    expect("steps.csv", (out / "steps.csv").exists())
    expect("timeline.json", (out / "timeline.json").exists())
    expect("assumptions.csv", (out / "assumptions.csv").exists())
    expect("candidate files", len(list((out / "candidate_plans").glob("V*.md"))) == 3)
    expect("contract fields", all(k in res for k in case["output_contract"]), str(res.get("contract_compliance")))
    expect("not execution ready", (res.get("protocol") or {}).get("execution_ready") is False)

    from common import read_text
    import csv
    mat_rows = list(csv.DictReader((out / "materials.csv").open(encoding="utf-8")))
    mat = read_text(out / "materials.csv")
    expect("catalog preserved", "SX-001" in mat)
    vehicle = next((r for r in mat_rows if r["item"] == "Vehicle (DMSO)"), {})
    expect("missing catalog not invented", vehicle.get("catalog") == "", str(vehicle))
    expect("missing price not invented", vehicle.get("unit_price") == "", str(vehicle))
    protocol = read_text(out / "protocol.md")
    expect("formula in protocol", "n/group = 2*(z(1-a/2)+z(power))^2" in protocol)
    expect("planning disclaimer", "planning document" in protocol)
    expect("to-confirm items", "Vehicle (DMSO) unit_price" in read_text(out / "assumptions.csv"))

    v = run([sys.executable, str(HERE / "validate.py"), "--input", str(inp / "case.json"),
             "--result", str(out / "result.json"), "--out", str(out)])
    expect("validator", v.returncode == 0, v.stdout + v.stderr)

    # under-specified case: no effect size, no steps, no materials
    inp2, out2 = tmp / "under_input", tmp / "under_output"
    for d in (inp2, out2):
        d.mkdir()
    under = {"case_id": "SYNTH-PROTOCOL-UNDER", "challenge_id": "challenge-cf1995b5",
             "objective": "Test whether a treatment changes a response.",
             "arms": ["control", "treatment"],
             "output_contract": {"protocol": "object", "sample_size": "object", "timeline": "object",
                                 "candidates": "array", "counts": "object"}}
    (inp2 / "case.json").write_text(json.dumps(under, indent=2), encoding="utf-8")
    p2 = run([sys.executable, str(HERE / "run.py"), "--input", str(inp2 / "case.json"),
              "--task", str(inp2 / "task.md"), "--out", str(out2)])
    expect("under exit 0", p2.returncode == 0, p2.stdout + p2.stderr)
    res2 = json.loads((out2 / "result.json").read_text(encoding="utf-8"))
    expect("under partial", res2.get("status") == "partial", str(res2.get("status")))
    expect("sensitivity grid", (res2.get("sample_size") or {}).get("status") == "assumption_grid",
           str((res2.get("sample_size") or {}).get("status")))
    expect("under three candidates", (res2.get("counts") or {}).get("candidates") == 3,
           str((res2.get("counts") or {}).get("candidates")))
    expect("under disclaimer", "TO CONFIRM" in read_text(out2 / "protocol.md"))

    # empty case
    inp3, out3 = tmp / "empty_input", tmp / "empty_output"
    for d in (inp3, out3):
        d.mkdir()
    (inp3 / "case.json").write_text(json.dumps({"case_id": "EMPTY", "challenge_id": "challenge-cf1995b5"}), encoding="utf-8")
    p3 = run([sys.executable, str(HERE / "run.py"), "--input", str(inp3 / "case.json"),
              "--task", str(inp3 / "task.md"), "--out", str(out3)])
    expect("empty exit 0", p3.returncode == 0, p3.stdout + p3.stderr)
    res3 = json.loads((out3 / "result.json").read_text(encoding="utf-8"))
    expect("empty status", res3.get("status") == "empty", str(res3.get("status")))

    shutil.rmtree(tmp, ignore_errors=True)
    if failures:
        print("SELF-TEST FAIL: " + ", ".join(failures))
        return 1
    print("SELF-TEST PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
