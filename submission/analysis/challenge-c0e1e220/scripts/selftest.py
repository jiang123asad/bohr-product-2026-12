#!/usr/bin/env python3
"""Synthetic end-to-end test for statistical-analysis-interpretation."""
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


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="stats_selftest_"))
    inp, out, work = tmp / "input", tmp / "output", tmp / "work"
    for d in (inp, out, work):
        d.mkdir()
    case = json.loads((PKG / "examples" / "mini_case.json").read_text(encoding="utf-8"))
    shutil.copy(PKG / "examples" / "mini_stats.csv", inp / "mini_stats.csv")
    (inp / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")
    (inp / "task.md").write_text(
        "Compare y and y2 across groups. This is an exploratory analysis. "
        "Check assumptions, report effect sizes and exact p-values, and correct for multiplicity across the two outcomes.",
        encoding="utf-8")
    failures = []

    def expect(name, cond, detail=""):
        print(("PASS " if cond else "FAIL ") + name + (f" :: {detail}" if detail and not cond else ""))
        if not cond:
            failures.append(name)

    base = [sys.executable, str(HERE / "run.py"), "--input", str(inp / "case.json"),
            "--task", str(inp / "task.md"), "--out", str(out), "--work", str(work)]
    p = run(base)
    expect("prepare exit 0", p.returncode == 0, p.stdout + p.stderr)
    if not (out / "result.json").exists():
        print(p.stdout, p.stderr)
        return 1
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    c = res.get("counts", {})
    expect("status ok", res.get("status") == "ok", str(res.get("status")))
    expect("16 input rows", c.get("input_rows") == 16, str(c.get("input_rows")))
    expect("1 exact duplicate removed", c.get("exact_duplicates_removed") == 1, str(c.get("exact_duplicates_removed")))
    expect("15 rows analysed", c.get("rows_analysed") == 15, str(c.get("rows_analysed")))
    expect("at least 3 analyses", c.get("analyses", 0) >= 3, str(c.get("analyses")))
    expect("tests run", c.get("tests_run", 0) >= 2, str(c.get("tests_run")))
    expect("exploratory mode", res.get("mode") == "exploratory", str(res.get("mode")))
    expect("claim strength honest", "exploratory" in str(res.get("claim_strength")), str(res.get("claim_strength")))
    expect("contract mapped", all(k in res for k in case["output_contract"]), str(res.get("contract_compliance")))

    tests = res.get("tests") or []
    y_tests = [t for t in tests if t.get("outcome") == "y" and t.get("p_exact") is not None]
    expect("y test present", bool(y_tests))
    if y_tests:
        t = y_tests[0]
        expect("exact p in range", 0 <= float(t["p_exact"]) <= 1, str(t["p_exact"]))
        expect("effect size present", t.get("effect_value") is not None, str(t.get("effect_value")))
        expect("effect CI present", t.get("effect_ci_low") is not None and t.get("effect_ci_high") is not None,
               str((t.get("effect_ci_low"), t.get("effect_ci_high"))))
        expect("p adjusted present", t.get("p_adjusted") is not None, str(t.get("p_adjusted")))
        expect("adjusted >= raw", float(t["p_adjusted"]) + 1e-12 >= float(t["p_exact"]),
               f"{t['p_adjusted']} < {t['p_exact']}")
    expect("assumption checks present", len(res.get("assumption_checks") or []) >= 2)
    expect("report exists", (out / "report.md").exists())
    expect("tests.csv exists", (out / "tests.csv").exists())

    with open(out / "tests.csv", encoding="utf-8", newline="") as fh:
        csv_rows = list(csv.DictReader(fh))
    expect("tests.csv has rows", len(csv_rows) == len(tests), f"{len(csv_rows)} vs {len(tests)}")

    v = run([sys.executable, str(HERE / "validate.py"), "--input", str(inp / "case.json"),
             "--result", str(out / "result.json"), "--out", str(out)])
    expect("validator", v.returncode == 0, v.stdout + v.stderr)

    # paired design in a second synthetic case
    inp2, out2, work2 = tmp / "input2", tmp / "output2", tmp / "work2"
    for d in (inp2, out2, work2):
        d.mkdir()
    shutil.copy(PKG / "examples" / "mini_paired.csv", inp2 / "mini_paired.csv")
    case2 = {
        "case_id": "SYNTH-STATS-PAIRED",
        "challenge_id": "challenge-c0e1e220",
        "data_files": ["mini_paired.csv"],
        "analysis_plan": {"outcome": "post", "pre": "pre", "post": "post", "design": "paired",
                          "alpha": 0.05, "multiplicity": "none", "mode": "confirmatory"},
        "output_contract": {"analyses": "array", "tests": "array"},
    }
    (inp2 / "case.json").write_text(json.dumps(case2, indent=2), encoding="utf-8")
    p2 = run([sys.executable, str(HERE / "run.py"), "--input", str(inp2 / "case.json"),
              "--task", str(inp2 / "task.md"), "--out", str(out2), "--work", str(work2)])
    expect("paired exit 0", p2.returncode == 0, p2.stdout + p2.stderr)
    res2 = json.loads((out2 / "result.json").read_text(encoding="utf-8"))
    tests2 = res2.get("tests") or []
    expect("paired analysis present", any(t.get("kind") == "numeric_group" for t in tests2))
    paired = next((t for t in tests2 if t.get("kind") == "numeric_group"), None)
    expect("paired n=10", bool(paired) and paired.get("n_used") == 10, str(paired.get("n_used") if paired else None))
    expect("paired method", bool(paired) and paired.get("method") in {"Paired t-test", "Wilcoxon signed-rank"},
           str(paired.get("method") if paired else None))
    expect("paired effect", bool(paired) and paired.get("effect_value") is not None)

    v2 = run([sys.executable, str(HERE / "validate.py"), "--input", str(inp2 / "case.json"),
              "--result", str(out2 / "result.json"), "--out", str(out2)])
    expect("paired validator", v2.returncode == 0, v2.stdout + v2.stderr)

    shutil.rmtree(tmp, ignore_errors=True)
    if failures:
        print("SELF-TEST FAIL: " + ", ".join(failures))
        return 1
    print("SELF-TEST PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
