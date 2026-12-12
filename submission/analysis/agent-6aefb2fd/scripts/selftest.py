#!/usr/bin/env python3
"""Synthetic end-to-end test for the multistep analysis Skill."""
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
    tmp = Path(tempfile.mkdtemp(prefix="step_selftest_"))
    failures = []

    def expect(name, cond, detail=""):
        print(("PASS " if cond else "FAIL ") + name + (f" :: {detail}" if detail and not cond else ""))
        if not cond:
            failures.append(name)

    def prepare(name, csv_name, case_name):
        d = tmp / name
        inp, out, work = d / "input", d / "output", d / "work"
        for x in (inp, out, work):
            x.mkdir(parents=True)
        shutil.copy(PKG / "examples" / csv_name, inp / csv_name)
        case = json.loads((PKG / "examples" / case_name).read_text(encoding="utf-8"))
        (inp / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")
        (inp / "task.md").write_text("Run the full ingest-clean-analyse-visualise-report chain. Do not invent numbers.", encoding="utf-8")
        return inp, out, work, case

    inp, out, work, case = prepare("main", "mini_step.csv", "mini_case.json")
    cmd = [sys.executable, str(HERE / "run.py"), "--input", str(inp / "case.json"),
           "--task", str(inp / "task.md"), "--out", str(out), "--work", str(work)]
    p = run(cmd)
    expect("run exit 0", p.returncode == 0, p.stdout + p.stderr)
    if not (out / "result.json").exists():
        print(p.stdout, p.stderr)
        return 1
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    c = res.get("counts", {})
    expect("status ok", res.get("status") == "ok", str(res.get("status")))
    expect("31 input rows", c.get("input_rows") == 31, str(c.get("input_rows")))
    expect("30 after dedup", c.get("rows_after_dedup") == 30, str(c.get("rows_after_dedup")))
    expect("1 duplicate", c.get("duplicates_removed") == 1, str(c.get("duplicates_removed")))
    expect("28 complete", c.get("complete_outcome_rows") == 28, str(c.get("complete_outcome_rows")))
    expect("5 steps", c.get("steps") == 5, str(c.get("steps")))
    expect("all steps completed", c.get("steps_completed") == 5, str(c.get("steps_completed")))
    expect("all claims supported", c.get("claims_supported") == c.get("claims_total"),
           f"{c.get('claims_supported')}/{c.get('claims_total')}")
    expect("figure svg", (out / "figure.svg").exists())
    expect("figure png", (out / "figure.png").exists())
    expect("report", (out / "report.md").exists())
    expect("pipeline", (out / "pipeline.json").exists())
    expect("ledger", (out / "claim_ledger.json").exists())
    expect("manifest seed", (json.loads((out / "run_manifest.json").read_text(encoding="utf-8")).get("seed")) == 20261212)
    expect("contract mapped", all(k in res for k in case["output_contract"]), str(res.get("contract_compliance")))

    report = (out / "report.md").read_text(encoding="utf-8")
    expect("report cites claims", "[C0" in report)
    expect("report states p", "Exact p-value" in report)
    expect("report no unverified values", "withheld" not in report or "Unsupported" in report)

    # determinism of the cleaned artifact
    out2 = tmp / "main2"
    work2 = tmp / "work2"
    work2.mkdir()
    p2 = run([sys.executable, str(HERE / "run.py"), "--input", str(inp / "case.json"),
              "--task", str(inp / "task.md"), "--out", str(out2), "--work", str(work2)])
    expect("second run exit 0", p2.returncode == 0, p2.stdout + p2.stderr)
    if (out2 / "intermediate" / "01_cleaned.csv").exists():
        expect("deterministic cleaned data",
               (out / "intermediate" / "01_cleaned.csv").read_bytes() == (out2 / "intermediate" / "01_cleaned.csv").read_bytes())
    ledger2 = json.loads((out2 / "claim_ledger.json").read_text(encoding="utf-8"))
    vals = [(x["text"], x["value"]) for x in json.loads((out / "claim_ledger.json").read_text(encoding="utf-8"))["claims"]]
    vals2 = [(x["text"], x["value"]) for x in ledger2["claims"]]
    expect("deterministic claims", vals == vals2)

    v = run([sys.executable, str(HERE / "validate.py"), "--input", str(inp / "case.json"),
             "--result", str(out / "result.json"), "--out", str(out)])
    expect("validator", v.returncode == 0, v.stdout + v.stderr)

    # unsupported step: no group column
    inp3, out3, work3, case3 = prepare("nogroup", "mini_nogroup.csv", "mini_nogroup_case.json")
    p3 = run([sys.executable, str(HERE / "run.py"), "--input", str(inp3 / "case.json"),
              "--task", str(inp3 / "task.md"), "--out", str(out3), "--work", str(work3)])
    expect("nogroup exit 0", p3.returncode == 0, p3.stdout + p3.stderr)
    res3 = json.loads((out3 / "result.json").read_text(encoding="utf-8"))
    pipe = json.loads((out3 / "pipeline.json").read_text(encoding="utf-8"))
    analyse = next(n for n in pipe["nodes"] if n["id"] == "analyse")
    expect("analyse skipped", analyse["status"] == "skipped", analyse["status"])
    expect("partial status", res3.get("status") == "partial", str(res3.get("status")))
    report3 = (out3 / "report.md").read_text(encoding="utf-8")
    expect("report explains no group", "No group column" in report3 or "no group column" in report3, report3[:300])
    expect("no p-value claim", "Exact p-value" not in report3)

    shutil.rmtree(tmp, ignore_errors=True)
    if failures:
        print("SELF-TEST FAIL: " + ", ".join(failures))
        return 1
    print("SELF-TEST PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
