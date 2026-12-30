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
    for name in ("risk_register.csv", "gaps.csv", "uncertainty.csv", "contract_checklist.json"):
        expect(f"new output {name}", (out / name).exists())
    expect("risk register rows", len(res.get("risk_register") or []) == 9, str(len(res.get("risk_register") or [])))
    expect("V2 risk pass", by.get("V2", {}).get("categories", {}).get("risk_anomaly", {}).get("status") == "pass")
    expect("V2 complete risks", by.get("V2", {}).get("risk_complete") == 4, str(by.get("V2", {}).get("risk_complete")))
    expect("V1 risk conditional", by.get("V1", {}).get("categories", {}).get("risk_anomaly", {}).get("status") == "conditional")
    v3_samples = [x for x in res.get("resource_status") or [] if x.get("plan") == "V3" and x.get("kind") == "sample"]
    expect("V3 sample shortfall row", bool(v3_samples) and v3_samples[0].get("shortfall_qty") == 40,
           str(v3_samples[:1]))
    expect("gaps listed", len(res.get("gaps") or []) > 0 and len(res.get("missing") or []) == len(res.get("gaps") or []))
    expect("uncertainties listed", len(res.get("uncertainties") or []) > 0)
    chk = json.loads((out / "contract_checklist.json").read_text(encoding="utf-8"))
    expect("contract checklist ok", (chk.get("summary") or {}).get("ok") == 5 and
           (chk.get("summary") or {}).get("failed") == 0, str(chk.get("summary")))

    v = run([sys.executable, str(HERE / "validate.py"), "--input", str(inp / "case.json"),
             "--result", str(out / "result.json"), "--out", str(out)])
    expect("validator", v.returncode == 0, v.stdout + v.stderr)

    # second synthetic fixture: unit conversion, throughput, n x groups x replicates, risk grading,
    # negation-aware controls/ethics, finite parameter domains and output_contract aliases
    inp_q, out_q = tmp / "quantity_input", tmp / "quantity_output"
    for d in (inp_q, out_q):
        d.mkdir()
    case_q = json.loads((PKG / "examples" / "mini_case_quantity.json").read_text(encoding="utf-8"))
    (inp_q / "case.json").write_text(json.dumps(case_q, indent=2), encoding="utf-8")
    pq = run([sys.executable, str(HERE / "run.py"), "--input", str(inp_q / "case.json"),
              "--out", str(out_q)])
    expect("quantity fixture exit 0", pq.returncode == 0, pq.stdout + pq.stderr)
    res_q = json.loads((out_q / "result.json").read_text(encoding="utf-8"))
    qby = {x["plan"]: x for x in (res_q.get("review") or {}).get("plans") or []}
    expect("quantity fixture status ok", res_q.get("status") == "ok", str(res_q.get("status")))
    expect("P1 not feasible", qby.get("P1", {}).get("decision") == "not_feasible", str(qby.get("P1", {}).get("decision")))
    expect("P2 conditional", qby.get("P2", {}).get("decision") == "conditionally_feasible", str(qby.get("P2", {}).get("decision")))
    expect("P3 conditional", qby.get("P3", {}).get("decision") == "conditionally_feasible", str(qby.get("P3", {}).get("decision")))
    expect("P2 recommended", (res_q.get("review") or {}).get("recommended") == "P2",
           str((res_q.get("review") or {}).get("recommended")))
    p1_res = {x["requirement"]: x for x in qby.get("P1", {}).get("resources") or []}
    expect("P1 shaker throughput", p1_res.get("Shaker", {}).get("status") == "partial" and
           p1_res.get("Shaker", {}).get("days_needed") == 3, str(p1_res.get("Shaker")))
    expect("P1 buffer converted shortfall", abs((p1_res.get("Buffer", {}).get("shortfall_qty") or 0) - 1500) < 1e-6,
           str(p1_res.get("Buffer")))
    expect("P1 sample total 60", p1_res.get("Samples", {}).get("required_qty") == 60 and
           p1_res.get("Samples", {}).get("shortfall_qty") == 10, str(p1_res.get("Samples")))
    expect("P1 cost converted", abs((qby.get("P1", {}).get("known_cost") or 0) - 2020.0) < 0.01,
           str(qby.get("P1", {}).get("known_cost")))
    expect("P2 controls conditional", qby.get("P2", {}).get("categories", {}).get("controls", {}).get("status") == "conditional")
    expect("P2 risk pass", qby.get("P2", {}).get("categories", {}).get("risk_anomaly", {}).get("status") == "pass")
    expect("P3 risk conditional", qby.get("P3", {}).get("categories", {}).get("risk_anomaly", {}).get("status") == "conditional")
    expect("P3 ethics pending start 10", qby.get("P3", {}).get("ethics_status") == "pending" and
           qby.get("P3", {}).get("start_day") == 10, str(qby.get("P3", {}).get("start_day")))
    expect("P1 ethics no-trigger pass", qby.get("P1", {}).get("categories", {}).get("ethics_safety", {}).get("status") == "pass")
    chk_q = json.loads((out_q / "contract_checklist.json").read_text(encoding="utf-8"))
    expect("alias contract checklist 9/9", (chk_q.get("summary") or {}).get("ok") == 9 and
           (chk_q.get("summary") or {}).get("failed") == 0, str(chk_q.get("summary")))
    vq = run([sys.executable, str(HERE / "validate.py"), "--input", str(inp_q / "case.json"),
              "--result", str(out_q / "result.json"), "--out", str(out_q)])
    expect("quantity fixture validator", vq.returncode == 0, vq.stdout + vq.stderr)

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
