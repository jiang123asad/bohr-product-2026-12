#!/usr/bin/env python3
"""Synthetic end-to-end test for result interpretation and anomaly analysis."""
from __future__ import annotations

import csv
import json
import math
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def make_results(path: Path) -> None:
    rng = random.Random(7)
    rows = [("time", "group", "batch", "sample", "value", "unit")]
    for t in range(1, 11):
        for g in ("control", "treatment"):
            for b in ("batch1", "batch2"):
                base = 5 + 0.45 * t + (2.0 if g == "treatment" else 0) + (1.0 if b == "batch2" else 0)
                val = base + rng.gauss(0, 0.25)
                rows.append((t, g, b, f"{g}-{b}-{t}", round(val, 3), "mg/L"))
    # inject a transcription/measurement outlier
    rows.append((6, "treatment", "batch1", "treatment-batch1-6b", 99.0, "mg/L"))
    with path.open("w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows(rows)


def make_traces(dirpath: Path) -> None:
    dirpath.mkdir()
    rng = random.Random(11)
    for i in range(1, 9):
        rows = [("displacement", "load")]
        scale = 10 + i
        for k in range(30):
            x = k * 0.1
            y = scale * (1 - math.exp(-3 * x)) + rng.gauss(0, 0.05)
            if i == 8:
                y *= 0.05  # weak trace, a clear trace-level outlier
            rows.append((round(x, 4), round(y, 4)))
        with (dirpath / f"group{(i % 2) + 1}_trace{i:02d}.csv").open("w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows(rows)


def make_iris(path: Path) -> None:
    rng = random.Random(3)
    centers = {"setosa": (5.0, 3.4, 1.5, 0.2), "versicolor": (5.9, 2.8, 4.3, 1.3), "virginica": (6.6, 3.0, 5.6, 2.0)}
    rows = [("sepal_length", "sepal_width", "petal_length", "petal_width", "species")]
    for species, c in centers.items():
        for _ in range(50):
            rows.append(tuple(round(c[j] + rng.gauss(0, 0.25), 3) for j in range(4)) + (species,))
    with path.open("w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows(rows)


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    tmp = Path(tempfile.mkdtemp(prefix="interp_selftest_"))
    failures = []

    def expect(name, cond, detail=""):
        print(("PASS " if cond else "FAIL ") + name + (f" :: {detail}" if detail and not cond else ""))
        if not cond:
            failures.append(name)

    # 1. generic tidy table
    inp, out = tmp / "generic", tmp / "generic_out"
    for d in (inp, out):
        d.mkdir()
    make_results(inp / "mini_results.csv")
    case = json.loads((PKG / "examples" / "mini_case.json").read_text(encoding="utf-8"))
    (inp / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")
    (inp / "task.md").write_text("Interpret trend, anomalies, causes, verification and follow-up.", encoding="utf-8")
    p = run([sys.executable, str(HERE / "run.py"), "--input", str(inp / "case.json"),
             "--task", str(inp / "task.md"), "--out", str(out)])
    expect("generic exit 0", p.returncode == 0, p.stdout + p.stderr)
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    c = res.get("counts") or {}
    expect("generic status ok", res.get("status") == "ok", str(res.get("status")))
    expect("observations", c.get("observations", 0) >= 40, str(c.get("observations")))
    expect("trends", c.get("trends", 0) >= 2, str(c.get("trends")))
    expect("anomalies", c.get("anomalies", 0) >= 1, str(c.get("anomalies")))
    expect("hypotheses", c.get("hypotheses", 0) >= 5, str(c.get("hypotheses")))
    expect("followups", c.get("followups", 0) >= 1, str(c.get("followups")))
    expect("control present", c.get("control_present") is True)
    expect("interpretation.md", (out / "interpretation.md").exists())
    expect("anomalies.csv", (out / "anomalies.csv").exists())
    expect("hypotheses.csv", (out / "hypotheses.csv").exists())
    expect("followups.csv", (out / "followups.csv").exists())
    expect("five sections", all(s in (out / "interpretation.md").read_text(encoding="utf-8")
                                for s in ("Trend", "Anomalies", "Ranked hypotheses", "Verification steps", "Follow-up experiments")))
    expect("no causal assertion", all(h.get("status") == "hypothesis_only" for h in res.get("hypotheses") or []))
    v = run([sys.executable, str(HERE / "validate.py"), "--input", str(inp / "case.json"),
             "--result", str(out / "result.json"), "--out", str(out)])
    expect("generic validator", v.returncode == 0, v.stdout + v.stderr)

    # 2. bending traces
    inp2, out2 = tmp / "traces", tmp / "traces_out"
    for d in (inp2, out2):
        d.mkdir()
    make_traces(inp2 / "traces")
    case2 = {"case_id": "SYNTH-INTERP-TRACES", "challenge_id": "challenge-8354c69a",
             "traces_dir": "traces", "output_contract": case["output_contract"]}
    (inp2 / "case.json").write_text(json.dumps(case2, indent=2), encoding="utf-8")
    p2 = run([sys.executable, str(HERE / "run.py"), "--input", str(inp2 / "case.json"),
              "--task", str(inp2 / "task.md"), "--out", str(out2)])
    expect("trace exit 0", p2.returncode == 0, p2.stdout + p2.stderr)
    res2 = json.loads((out2 / "result.json").read_text(encoding="utf-8"))
    c2 = res2.get("counts") or {}
    expect("trace features", c2.get("traces") == 8, str(c2.get("traces")))
    expect("trace anomaly", c2.get("trace_anomalies", 0) >= 1, str(c2.get("trace_anomalies")))
    expect("trace_features.csv", (out2 / "trace_features.csv").exists())
    expect("trace section", "Bending traces" in (out2 / "interpretation.md").read_text(encoding="utf-8"))

    # 3. Iris computational experiment
    inp3, out3 = tmp / "iris", tmp / "iris_out"
    for d in (inp3, out3):
        d.mkdir()
    make_results(inp3 / "mini_results.csv")
    make_iris(inp3 / "iris.csv")
    case3 = {"case_id": "SYNTH-INTERP-IRIS", "challenge_id": "challenge-8354c69a",
             "data_files": ["mini_results.csv"],
             "computational_experiment": {"dataset_path": "iris.csv", "splits": 5,
                                           "estimators": ["logistic", "knn"], "seed": 7},
             "output_contract": case["output_contract"]}
    (inp3 / "case.json").write_text(json.dumps(case3, indent=2), encoding="utf-8")
    p3 = run([sys.executable, str(HERE / "run.py"), "--input", str(inp3 / "case.json"),
              "--task", str(inp3 / "task.md"), "--out", str(out3)])
    expect("iris exit 0", p3.returncode == 0, p3.stdout + p3.stderr)
    res3 = json.loads((out3 / "result.json").read_text(encoding="utf-8"))
    iris = res3.get("computational_experiment") or {}
    expect("iris ok", iris.get("status") == "ok", str(iris.get("status")))
    expect("iris 5 splits", iris.get("splits") == 5, str(iris.get("splits")))
    expect("iris 2 estimators", len(iris.get("estimators") or []) == 2, str(iris.get("estimators")))
    expect("iris 10 fold metrics", len(iris.get("fold_metrics") or []) == 10, str(len(iris.get("fold_metrics") or [])))
    expect("iris comparison", bool(iris.get("comparison")))
    expect("iris not wet lab", "Computational experiment" in (out3 / "interpretation.md").read_text(encoding="utf-8"))

    # 4. empty
    inp4, out4 = tmp / "empty", tmp / "empty_out"
    for d in (inp4, out4):
        d.mkdir()
    (inp4 / "case.json").write_text(json.dumps({"case_id": "EMPTY", "challenge_id": "challenge-8354c69a"}), encoding="utf-8")
    p4 = run([sys.executable, str(HERE / "run.py"), "--input", str(inp4 / "case.json"),
              "--task", str(inp4 / "task.md"), "--out", str(out4)])
    expect("empty exit 0", p4.returncode == 0, p4.stdout + p4.stderr)
    res4 = json.loads((out4 / "result.json").read_text(encoding="utf-8"))
    expect("empty status", res4.get("status") == "empty", str(res4.get("status")))

    shutil.rmtree(tmp, ignore_errors=True)
    if failures:
        print("SELF-TEST FAIL: " + ", ".join(failures))
        return 1
    print("SELF-TEST PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
