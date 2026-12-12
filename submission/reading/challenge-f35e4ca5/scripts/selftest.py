#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end self-test for the figure interpreter.

Generates a two-panel PNG and a CSV table at runtime, runs the Skill, checks
panel/colour/caption/statistic extraction, calibration tracing, agent-note
acceptance/rejection and the no-caption branch.  All content is synthetic.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "scripts" / "run.py"
VALIDATE = ROOT / "scripts" / "validate.py"

CAPTION = ("Figure 1. Synthetic two-panel response. Left: signal versus time for two "
           "illustrative series. Right: bar chart of a synthetic treatment. "
           "n = 12; mean \u00b1 SD; p = 0.02 (Mann\u2013Whitney test).")


def make_figure(path):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import numpy as np
    except Exception:
        return None
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), dpi=150)
    x = np.linspace(0, 10, 100)
    axes[0].plot(x, np.sin(x), color="#1f77b4", label="series A")
    axes[0].plot(x, np.cos(x), color="#d62728", label="series B")
    axes[0].set_xlabel("Time (s)")
    axes[0].set_ylabel("Signal (mV)")
    axes[0].set_xlim(0, 10)
    axes[0].set_ylim(-1.2, 1.2)
    axes[0].legend(loc="upper right", fontsize=8)
    axes[1].bar(["ctrl", "trt"], [1.0, 0.6], color=["#7f7f7f", "#2ca02c"])
    axes[1].set_ylabel("Response (a.u.)")
    axes[1].set_ylim(0, 1.2)
    fig.tight_layout()
    fig.canvas.draw()
    b = axes[0].get_window_extent()
    W, H = fig.canvas.get_width_height()
    cal = {"plot_bbox": [b.x0, H - b.y1, b.x1, H - b.y0],
           "xlim": [0, 10], "ylim": [-1.2, 1.2], "xscale": "linear", "yscale": "linear",
           "series_colors": ["#1f77b4", "#d62728"], "panel": 1}
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return cal


def make_table(path):
    path.write_text("Treatment,Mean (mV),SD (mV),n\ncontrol,1.02,0.11,6\ntreated,0.61,0.08,6\n", encoding="utf-8")


def run(cmd):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    failures = []
    tmp = Path(tempfile.mkdtemp(prefix="figure-selftest-"))
    inp, out, work = tmp / "input", tmp / "output", tmp / "work"
    inp.mkdir(); work.mkdir()
    cal = make_figure(inp / "figure.png")
    if cal is None:
        print("SELF-TEST SKIP (matplotlib unavailable)")
        return 0
    make_table(inp / "table.csv")
    case = {"case_id": "synthetic-figure-001", "image": "figure.png", "page": 3,
            "caption": CAPTION, "tables": ["table.csv"],
            "calibration": cal,
            "output_contract": {"caption": "string", "panels": "list", "statistics": "list",
                                "tables": "list", "data_points": "list"}}
    (inp / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    (inp / "task.md").write_text("SYNTHETIC EXAMPLE - NOT A FORMAL CASE ANSWER\nDescribe axes, units, legend, panels and statistics; separate visible from inferred.\n", encoding="utf-8")

    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp), "--out", str(out), "--work", str(work)])
    if code != 0:
        failures.append(f"run.py failed: {stderr or stdout}")
        print("SELF-TEST FAIL")
        for f in failures:
            print(" -", f)
        return 1
    result = load(out / "result.json")
    if result.get("status") not in ("ok", "partial"):
        failures.append(f"unexpected status {result.get('status')}: {result.get('summary')}")
    counts = result.get("counts") or {}
    if counts.get("figures") != 1:
        failures.append(f"figures={counts.get('figures')} != 1")
    if (counts.get("panels") or 0) < 2:
        failures.append(f"panels={counts.get('panels')} < 2")
    if (counts.get("series") or 0) < 2:
        failures.append(f"series={counts.get('series')} < 2")
    if (counts.get("tables") or 0) != 1:
        failures.append(f"tables={counts.get('tables')} != 1")
    if (counts.get("caption_facts") or 0) < 3:
        failures.append(f"caption facts={counts.get('caption_facts')} < 3")

    fig = (result.get("figures") or [{}])[0]
    if not fig.get("caption"):
        failures.append("caption not bound")
    stats = result.get("statistics") or []
    kinds = {s.get("kind") for s in stats}
    if "sample_size" not in kinds:
        failures.append("n = 12 not parsed")
    if "p_value" not in kinds:
        failures.append("p = 0.02 not parsed")
    if not result.get("unreadable"):
        failures.append("unreadable label regions were not flagged")
    de = fig.get("data_extraction") or {}
    if de.get("status") != "ok":
        failures.append(f"calibrated trace status {de.get('status')}: {de.get('reason')}")
    traced = [s for s in de.get("series") or [] if s.get("n_points", 0) > 20]
    if not traced:
        failures.append("no calibrated series traced")
    else:
        pts = traced[0]["points"]
        if any(not (0 <= p[0] <= 10 and -1.2 <= p[1] <= 1.2) for p in pts):
            failures.append("traced points fall outside the declared calibration")

    if result.get("output_contract") != case["output_contract"]:
        failures.append("output_contract not preserved")
    if result.get("visible_observations") is None or result.get("reported_observations") is None:
        failures.append("visible/reported buckets missing")

    # agent notes: one valid with bbox, one invalid without locator
    notes = {
        "observations": [
            {"statement": "x axis is Time in seconds", "evidence_type": "visible",
             "bbox": [200, 520, 600, 560], "panel": 1},
            {"statement": "the trend is significant", "evidence_type": "inferred"}
        ],
        "axes": [{"axis": "x", "label": "Time", "unit": "s", "scale": "linear",
                  "evidence_type": "visible", "bbox": [200, 520, 600, 560]}]
    }
    (work / "figure_notes.json").write_text(json.dumps(notes, ensure_ascii=False, indent=2), encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp), "--out", str(out), "--work", str(work)])
    if code != 0:
        failures.append(f"notes run failed: {stderr or stdout}")
    else:
        r2 = load(out / "result.json")
        if (r2.get("counts") or {}).get("accepted_notes", 0) < 2:
            failures.append("valid agent notes were not accepted")
        if (r2.get("counts") or {}).get("rejected_notes", 0) < 1:
            failures.append("agent note without locator was not rejected")

    code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input", str(inp), "--result", str(out / "result.json")])
    if code != 0:
        failures.append(f"validate.py failed: {stdout or stderr}")

    # no-caption branch
    inp2, out2 = tmp / "input_nocap", tmp / "output_nocap"
    inp2.mkdir()
    shutil.copy(inp / "figure.png", inp2 / "figure.png")
    make_table(inp2 / "table.csv")
    case2 = {"case_id": "synthetic-figure-nocap", "image": "figure.png", "tables": ["table.csv"]}
    (inp2 / "case.json").write_text(json.dumps(case2), encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp2), "--out", str(out2), "--work", str(work)])
    if code != 0:
        failures.append(f"no-caption run failed: {stderr or stdout}")
    else:
        r3 = load(out2 / "result.json")
        if r3.get("status") != "partial":
            failures.append(f"no-caption status {r3.get('status')} != partial")
        if "caption" not in " ".join(r3.get("missing") or []).lower():
            failures.append("missing caption not listed")

    print("SELF-TEST", "PASS" if not failures else "FAIL")
    for item in failures:
        print(" -", item)
    print("artifacts:", tmp)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
