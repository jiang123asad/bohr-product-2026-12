#!/usr/bin/env python3
"""Synthetic end-to-end test for feasibility review."""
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
    tmp = Path(tempfile.mkdtemp(prefix="feas_selftest_"))
    inp, out = tmp / "input", tmp / "output"
    for d in (inp, out):
        d.mkdir()
    case = json.loads((PKG / "examples" / "mini_case.json").read_text(encoding="utf-8"))
    (inp / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")
    (inp / "task.md").write_text("Review the three candidate plans against the resource contract and give one decision per plan.", encoding="utf-8")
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
    plans = (res.get("review") or {}).get("plans") or []
    by = {x["plan"]: x for x in plans}
    c = res.get("counts") or {}
    expect("status ok", res.get("status") == "ok", str(res.get("status")))
    expect("three plans", c.get("plans") == 3, str(c.get("plans")))
    expect("one recommended", sum(1 for x in res.get("scorecard") or [] if x.get("recommended")) == 1)
    expect("V2 recommended", (res.get("review") or {}).get("recommended") == "V2",
           str((res.get("review") or {}).get("recommended")))
    expect("V2 feasible", by.get("V2", {}).get("decision") == "feasible", str(by.get("V2", {}).get("decision")))
    expect("V1 conditional", by.get("V1", {}).get("decision") == "conditionally_feasible",
           str(by.get("V1", {}).get("decision")))
    expect("V3 not feasible", by.get("V3", {}).get("decision") == "not_feasible", str(by.get("V3", {}).get("decision")))
    expect("V3 critical blockers", any(b["severity"] == "critical" for b in by.get("V3", {}).get("blockers") or []))
    expect("V3 sample shortfall", any("Samples" in str(b.get("issue")) or "quantity" in str(b.get("issue")).lower()
                                       for b in by.get("V3", {}).get("blockers") or []))
    expect("unknown LC-MS", any(x["requirement"] == "LC-MS" and x["status"] == "missing"
                                for x in res.get("resource_status") or []))
    expect("review.md", (out / "review.md").exists())
    expect("scorecard.csv", (out / "scorecard.csv").exists())
    expect("blockers.csv", (out / "blockers.csv").exists())
    expect("seven categories", all(len((by.get(v, {}).get("categories") or {})) == 7 for v in ("V1", "V2", "V3")))
    expect("not an approval", "not an approval" in (out / "review.md").read_text(encoding="utf-8").lower())

    v = run([sys.executable, str(HERE / "validate.py"), "--input", str(inp / "case.json"),
             "--result", str(out / "result.json"), "--out", str(out)])
    expect("validator", v.returncode == 0, v.stdout + v.stderr)

    # missing contract and one plan must be partial, not feasible
    inp2, out2 = tmp / "no_contract", tmp / "no_contract_out"
    for d in (inp2, out2):
        d.mkdir()
    case2 = dict(case)
    case2["case_id"] = "SYNTH-FEASIBILITY-NOCONTRACT"
    case2["resource_contract"] = []
    case2["candidate_plans"] = case["candidate_plans"][:1]
    (inp2 / "case.json").write_text(json.dumps(case2, indent=2), encoding="utf-8")
    p2 = run([sys.executable, str(HERE / "run.py"), "--input", str(inp2 / "case.json"),
              "--task", str(inp2 / "task.md"), "--out", str(out2)])
    expect("no contract exit 0", p2.returncode == 0, p2.stdout + p2.stderr)
    res2 = json.loads((out2 / "result.json").read_text(encoding="utf-8"))
    expect("no contract partial", res2.get("status") == "partial", str(res2.get("status")))
    expect("no contract not feasible", all(x.get("decision") != "feasible" for x in (res2.get("scorecard") or [])),
           str(res2.get("scorecard")))

    shutil.rmtree(tmp, ignore_errors=True)
    if failures:
        print("SELF-TEST FAIL: " + ", ".join(failures))
        return 1
    print("SELF-TEST PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
