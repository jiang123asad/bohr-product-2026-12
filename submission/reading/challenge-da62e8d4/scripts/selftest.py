#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end regressions for numerical reproduction.

The original Euler demo remains A=0.348678 (pass), B=0.32768 (fail). Additional
cases cover CSV ingestion, per-reference absolute tolerance, candidate-scoped
references, fresh work directories, failed processes, deterministic metric
matching, effective environments, and validator tamper detection.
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
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def expect(failures, condition, message):
    if not condition:
        failures.append(message)


def write_input(path, case, files=None):
    path.mkdir(parents=True, exist_ok=True)
    (path / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    for name, text in (files or {}).items():
        (path / name).write_text(text, encoding="utf-8")


def engine(inp, out, work, failures, label):
    code, stdout, stderr = run([sys.executable, "-B", str(RUN), "--input", str(inp),
                                "--out", str(out), "--work", str(work)])
    if code != 0:
        failures.append(f"{label}: run failed: {stderr or stdout}")
        return None
    return load(out / "result.json")


def validator(inp, out, failures, label):
    code, stdout, stderr = run([sys.executable, "-B", str(VALIDATE), "--input", str(inp),
                                "--result", str(out / "result.json"), "--report", str(out / "validation.json")])
    expect(failures, code == 0, f"{label}: validate failed: {stdout or stderr}")
    if code == 0:
        expect(failures, load(out / "validation.json").get("ok") is True,
               f"{label}: validation report is not ok")
        expect(failures, load(out / "result.json").get("validation", {}).get("ok") is True,
               f"{label}: validation report was not persisted in result.json")


def main():
    failures = []
    tmp = Path(tempfile.mkdtemp(prefix="numerical-selftest-"))
    refs = [{"metric": "y_final", "value": 0.348678, "tolerance": 0.01, "tolerance_type": "absolute",
             "source": "paper.txt", "page": 1, "quote": "Reported y_final = 0.348678"}]
    paper = ("Synthetic method: explicit Euler for dy/dt=-y, y(0)=1, dt=0.1 for 10 steps. "
             "Reported y_final = 0.348678 with absolute tolerance 0.01.\n")
    task = "SYNTHETIC EXAMPLE - NOT A FORMAL CASE ANSWER\nRun candidates and compare with the declared tolerance.\n"
    contract = {"candidates": "list", "comparison": "list", "reproduction": "object", "environment": "object"}

    # Original two-candidate demo: its numerical result and classification must not change.
    inp, out, work = tmp / "two" / "input", tmp / "two" / "output", tmp / "two" / "work"
    case = {"case_id": "synthetic-numerical-001",
            "candidates": [{"id": "A", "path": "candidate_a.py", "note": "dt=0.1"},
                           {"id": "B", "path": "candidate_b.py", "note": "dt=0.2"}],
            "reference_values": refs, "output_contract": contract}
    write_input(inp, case, {"candidate_a.py": A, "candidate_b.py": B, "paper.txt": paper, "task.md": task})
    result = engine(inp, out, work, failures, "two-candidate")
    if result is not None:
        runs = result.get("candidates") or []
        expect(failures, len(runs) == 2, f"two-candidate: candidates={len(runs)} != 2")
        by = {r["candidate_id"]: r for r in runs}
        expect(failures, by.get("A", {}).get("status") == "ran", "two-candidate: A did not run")
        expect(failures, by.get("B", {}).get("status") == "ran", "two-candidate: B did not run")
        cby = {c["candidate_id"]: c for c in result.get("comparison") or []}
        expect(failures, cby.get("A", {}).get("status") == "pass", "two-candidate: A comparison != pass")
        expect(failures, cby.get("A", {}).get("observed") == 0.348678, "two-candidate: A observed changed")
        expect(failures, cby.get("B", {}).get("status") == "fail", "two-candidate: B comparison != fail")
        expect(failures, cby.get("B", {}).get("observed") == 0.32768, "two-candidate: B observed changed")
        expect(failures, cby.get("A", {}).get("tolerance_type") == "absolute",
               "two-candidate: per-reference tolerance_type was dropped")
        expect(failures, result.get("reproducibility", {}).get("classification") == "partially_reproduced",
               "two-candidate: classification != partially_reproduced")
        expect(failures, result.get("status") == "partial", "two-candidate: status != partial")
        codes = {a["code"] for a in by.get("B", {}).get("attribution") or []}
        expect(failures, "deviation_beyond_tolerance" in codes, "two-candidate: B missing deviation attribution")
        expect(failures, "implementation_or_parameter_difference" in codes,
               "two-candidate: B missing cross-candidate attribution")
        env = result.get("environment") or {}
        expect(failures, env.get("python_version") is not None and bool(env.get("packages")),
               "two-candidate: environment snapshot incomplete")
        expect(failures, env.get("env", {}).get("PYTHONHASHSEED") == "0",
               "two-candidate: effective child hash seed not recorded")
        validator(inp, out, failures, "two-candidate")

        # A tampered error field must be rejected rather than trusted.
        tampered = dict(result)
        tampered["comparison"] = [dict(c) for c in result["comparison"]]
        tampered["comparison"][0]["abs_error"] = 99.0
        bad_path = tmp / "tampered-result.json"
        bad_path.write_text(json.dumps(tampered), encoding="utf-8")
        code, stdout, stderr = run([sys.executable, "-B", str(VALIDATE), "--input", str(inp), "--result", str(bad_path)])
        expect(failures, code == 1 and "abs_error" in stdout,
               "validator: inconsistent abs_error was not rejected")

    # Fully reproduced with A only.
    inp2, out2 = tmp / "pass" / "input", tmp / "pass" / "output"
    case2 = dict(case)
    case2["candidates"] = [{"id": "A", "path": "candidate_a.py"}]
    write_input(inp2, case2, {"candidate_a.py": A, "paper.txt": paper})
    pr = engine(inp2, out2, tmp / "pass" / "work", failures, "A-only")
    if pr is not None:
        expect(failures, pr.get("reproducibility", {}).get("classification") == "reproduced",
               "A-only: classification != reproduced")
        expect(failures, pr.get("status") == "ok", "A-only: status != ok")
        validator(inp2, out2, failures, "A-only")

    # Missing code remains missing.
    inp3, out3 = tmp / "none" / "input", tmp / "none" / "output"
    write_input(inp3, {"case_id": "synthetic-no-code", "reference_values": refs})
    nr = engine(inp3, out3, tmp / "none" / "work", failures, "no-code")
    if nr is not None:
        expect(failures, nr.get("status") == "partial", "no-code: status != partial")
        expect(failures, nr.get("reproducibility", {}).get("classification") == "not_attempted",
               "no-code: classification != not_attempted")
        expect(failures, any("candidate numerical implementation" in m for m in nr.get("missing") or []),
               "no-code: implementation absence not recorded")
        validator(inp3, out3, failures, "no-code")

    # CSV references and metrics, absolute tolerance, timeout and per-candidate env.
    inp4, out4 = tmp / "csv" / "input", tmp / "csv" / "output"
    csv_candidate = """import os
from pathlib import Path
Path("metrics.csv").write_text("metric,value\\nrmse,0.0104\\nomp_threads," + os.environ["OMP_NUM_THREADS"] + "\\n", encoding="utf-8")
"""
    case4 = {"case_id": "synthetic-csv-absolute",
             "candidates": [{"id": "csv", "path": "candidate.py", "timeout": 7,
                             "env": {"OMP_NUM_THREADS": "2"}}]}
    write_input(inp4, case4, {
        "candidate.py": csv_candidate,
        "reference-values.csv": "metric,value,tolerance,tolerance_type\nrmse,0.01,0.0005,absolute\nomp_threads,2,0,absolute\n",
    })
    cr = engine(inp4, out4, tmp / "csv" / "work", failures, "CSV")
    if cr is not None:
        rows = {c["metric"]: c for c in cr.get("comparison") or []}
        expect(failures, cr.get("reproducibility", {}).get("classification") == "reproduced",
               "CSV: absolute-tolerance case was not reproduced")
        expect(failures, rows.get("rmse", {}).get("tolerance_type") == "absolute",
               "CSV: tolerance_type not ingested")
        expect(failures, rows.get("rmse", {}).get("limit") == 0.0005, "CSV: incorrect absolute limit")
        expect(failures, rows.get("omp_threads", {}).get("observed") == 2.0,
               "CSV: candidate env override was discarded")
        candidate = (cr.get("candidates") or [{}])[0]
        expect(failures, candidate.get("timeout_s") == 7, "CSV: candidate timeout was discarded")
        expect(failures, candidate.get("effective_env", {}).get("OMP_NUM_THREADS") == "2",
               "CSV: effective candidate environment not recorded")
        validator(inp4, out4, failures, "CSV")

    # Reusing work/id must not reuse stale metrics from a previous invocation.
    inp5, out5a, out5b, work5 = (tmp / "stale" / "input", tmp / "stale" / "out-first",
                                  tmp / "stale" / "out-second", tmp / "stale" / "work")
    stale_ref = [{"metric": "y_final", "value": 1.0, "tolerance": 0.0, "tolerance_type": "absolute"}]
    case5 = {"case_id": "synthetic-stale-first", "candidates": [{"id": "reuse", "path": "candidate.py"}],
             "reference_values": stale_ref}
    write_input(inp5, case5, {"candidate.py": "import json\njson.dump({'y_final': 1.0}, open('metrics.json', 'w'))\n"})
    engine(inp5, out5a, work5, failures, "stale-first")
    case5["case_id"] = "synthetic-stale-second"
    write_input(inp5, case5, {"candidate.py": "print('completed without numeric metrics')\n"})
    sr = engine(inp5, out5b, work5, failures, "stale-second")
    if sr is not None:
        candidate = (sr.get("candidates") or [{}])[0]
        expect(failures, candidate.get("status") == "ran_no_metrics",
               "stale-second: previous metrics contaminated new run")
        expect(failures, (sr.get("comparison") or [{}])[0].get("status") == "not_reported",
               "stale-second: stale value produced a comparison")
        validator(inp5, out5b, failures, "stale-second")

    # A process that prints a target and then exits non-zero cannot reproduce it.
    inp6, out6 = tmp / "failed" / "input", tmp / "failed" / "output"
    case6 = {"case_id": "synthetic-failed-not-pass", "candidates": [{"id": "bad", "path": "bad.py"}],
             "reference_values": [{"metric": "rmse", "value": 1.0, "tolerance": 0.0, "tolerance_type": "absolute"}]}
    write_input(inp6, case6, {"bad.py": "print('rmse=1.0')\nraise SystemExit(3)\n"})
    fr = engine(inp6, out6, tmp / "failed" / "work", failures, "failed-candidate")
    if fr is not None:
        expect(failures, (fr.get("candidates") or [{}])[0].get("status") == "failed",
               "failed-candidate: process status not failed")
        expect(failures, (fr.get("comparison") or [{}])[0].get("status") == "not_reported",
               "failed-candidate: crashed process produced a pass/fail comparison")
        expect(failures, fr.get("reproducibility", {}).get("classification") == "not_attempted",
               "failed-candidate: crashed process was classified as reproduced")
        expect(failures, fr.get("status") == "partial", "failed-candidate: status != partial")
        validator(inp6, out6, failures, "failed-candidate")

    # First stdout value wins; ambiguous train/test suffixes never choose arbitrarily.
    inp7, out7 = tmp / "matching" / "input", tmp / "matching" / "output"
    case7 = {"case_id": "synthetic-metric-integrity",
             "candidates": [{"id": "first", "path": "first.py"}, {"id": "ambiguous", "path": "ambiguous.py"}],
             "reference_values": [{"metric": "rmse", "value": 0.0, "tolerance": 0.1, "tolerance_type": "absolute"}]}
    write_input(inp7, case7, {
        "first.py": "print('rmse=0.0')\nprint('rmse=9.0')\n",
        "ambiguous.py": "import json\njson.dump({'train_rmse': 0.0, 'test_rmse': 9.0}, open('metrics.json', 'w'))\n",
    })
    mr = engine(inp7, out7, tmp / "matching" / "work", failures, "metric-integrity")
    if mr is not None:
        rows = {c["candidate_id"]: c for c in mr.get("comparison") or []}
        expect(failures, rows.get("first", {}).get("status") == "pass" and rows.get("first", {}).get("observed") == 0.0,
               "metric-integrity: stdout first-occurrence rule not applied")
        expect(failures, rows.get("ambiguous", {}).get("status") == "not_reported",
               "metric-integrity: ambiguous train/test metric was arbitrarily selected")
        validator(inp7, out7, failures, "metric-integrity")

    # Candidate-scoped dict reference plus a quoted command string, with no global refs.
    inp8, out8 = tmp / "scoped" / "input", tmp / "scoped" / "output"
    case8 = {"case_id": "synthetic-candidate-reference",
             "candidates": [{"id": "local", "code": "print('y=2.0')\n",
                             "command": '"{python}" "{path}"',
                             "reference": {"y": {"value": 2.0, "tolerance": 0.1,
                                                  "tolerance_type": "absolute", "source": "candidate-case"}}}]}
    write_input(inp8, case8)
    lr = engine(inp8, out8, tmp / "scoped" / "work", failures, "candidate-reference")
    if lr is not None:
        expect(failures, lr.get("reproducibility", {}).get("classification") == "reproduced",
               "candidate-reference: candidate-only reference was ignored")
        expect(failures, lr.get("reference_count") == 1 and lr.get("status") == "ok",
               "candidate-reference: effective reference catalog/status incorrect")
        expect(failures, (lr.get("comparison") or [{}])[0].get("tolerance_type") == "absolute",
               "candidate-reference: reference metadata was dropped")
        validator(inp8, out8, failures, "candidate-reference")

    # A single reference object overrides only its matching global metric.
    inp9, out9 = tmp / "override" / "input", tmp / "override" / "output"
    case9 = {"case_id": "synthetic-reference-merge",
             "candidates": [{"id": "merged", "code": "print('rmse=1.04')\nprint('bias=0.0')\n",
                             "reference": {"metric": "rmse", "value": 1.0,
                                           "tolerance": 5, "tolerance_type": "percentage"}}],
             "reference_values": [
                 {"metric": "rmse", "value": 1.0, "tolerance": 1, "tolerance_type": "percent"},
                 {"metric": "bias", "value": 0.0, "tolerance": 0.05, "tolerance_type": "relative"}]}
    write_input(inp9, case9)
    rr = engine(inp9, out9, tmp / "override" / "work", failures, "reference-merge")
    if rr is not None:
        comparisons = rr.get("comparison") or []
        by_metric = {c["metric"]: c for c in comparisons}
        expect(failures, len(comparisons) == 2 and set(by_metric) == {"rmse", "bias"},
               "reference-merge: candidate override discarded a global metric")
        expect(failures, by_metric.get("rmse", {}).get("status") == "pass" and
               by_metric.get("rmse", {}).get("tolerance_type") == "percent",
               "reference-merge: single-object percent override was not applied")
        expect(failures, by_metric.get("bias", {}).get("status") == "pass" and
               by_metric.get("bias", {}).get("rel_error") is None,
               "reference-merge: zero-reference relative error should be undefined")
        expect(failures, rr.get("status") == "ok", "reference-merge: all effective metrics should pass")
        validator(inp9, out9, failures, "reference-merge")

    # A nonzero observation at a zero reference cannot pass a relative tolerance.
    inp10, out10 = tmp / "zero-relative" / "input", tmp / "zero-relative" / "output"
    case10 = {"case_id": "synthetic-zero-relative",
              "candidates": [{"id": "zero", "code": "print('bias=0.01')\n"}],
              "reference_values": [{"metric": "bias", "value": 0.0,
                                    "tolerance": 5, "tolerance_type": "percent"}]}
    write_input(inp10, case10)
    zr = engine(inp10, out10, tmp / "zero-relative" / "work", failures, "zero-relative")
    if zr is not None:
        comparison = (zr.get("comparison") or [{}])[0]
        expect(failures, comparison.get("status") == "fail" and comparison.get("limit") == 0.0,
               "zero-relative: nonzero observation passed a zero reference")
        expect(failures, comparison.get("rel_error") is None and
               comparison.get("relative_error_defined") is False,
               "zero-relative: relative error must be null, not an arbitrary 1e-12 ratio")
        validator(inp10, out10, failures, "zero-relative")

    # Disjoint candidate-specific reference subsets must NOT create false not_reported rows,
    # and contract aliases (like "reproduction") must be populated with non-null objects.
    inp11, out11 = tmp / "disjoint-scoped" / "input", tmp / "disjoint-scoped" / "output"
    case11 = {
        "case_id": "synthetic-disjoint-candidate-refs",
        "output_contract": {"candidates": "list", "comparison": "list", "reproduction": "object", "custom_slot": "string"},
        "reference_values": [
            {"metric": "y_a", "value": 1.5, "tolerance": 0.01, "tolerance_type": "absolute"},
            {"metric": "y_b", "value": 2.5, "tolerance": 0.01, "tolerance_type": "absolute"},
        ],
        "candidates": [
            {"id": "candA", "code": "dt = 0.1\nprint('y_a=1.5')\n", "reference": {"y_a": {"value": 1.5, "tolerance": 0.01, "tolerance_type": "absolute"}}},
            {"id": "candB", "code": "dt = 0.1\nprint('y_b=2.5')\n", "reference": {"y_b": {"value": 2.5, "tolerance": 0.01, "tolerance_type": "absolute"}}},
        ],
    }
    write_input(inp11, case11, {"paper.md": "Paper states dt = 0.1 for both trials.\n"})
    dr = engine(inp11, out11, tmp / "disjoint-scoped" / "work", failures, "disjoint-scoped")
    if dr is not None:
        expect(failures, dr.get("status") == "ok" and dr.get("reproducibility", {}).get("classification") == "reproduced",
               f"disjoint-scoped: expected ok/reproduced, got {dr.get('status')}/{dr.get('reproducibility')}")
        expect(failures, isinstance(dr.get("reproduction"), dict) and dr["reproduction"].get("classification") == "reproduced",
               "disjoint-scoped: aliased contract key 'reproduction' was left null!")
        expect(failures, not dr.get("contract_compliance", {}).get("null_keys") and not dr.get("contract_compliance", {}).get("unmapped"),
               f"disjoint-scoped: contract had null/unmapped keys: {dr.get('contract_compliance')}")
        expect(failures, any(p.get("parameter") == "dt" and p.get("status") == "aligned_with_paper"
                             for p in dr.get("parameter_alignment") or []),
               "disjoint-scoped: AST + paper parameter_alignment did not align dt=0.1")
        validator(inp11, out11, failures, "disjoint-scoped")

    print("SELF-TEST", "PASS" if not failures else "FAIL")
    for f in failures:
        print(" -", f)
    print("artifacts:", tmp)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
