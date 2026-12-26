#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end self-test for Scientific Figure & Original-Table Interpreter (v2.0)."""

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

CAPTION = (
    "Figure 1. Synthetic two-panel response. Left: signal versus time for two "
    "illustrative series. Right: bar chart of a synthetic treatment. "
    "n = 12; mean \u00b1 SD; p = 0.02 (Mann\u2013Whitney test)."
)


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
    cal = {
        "plot_bbox": [b.x0, H - b.y1, b.x1, H - b.y0],
        "xlim": [0, 10], "ylim": [-1.2, 1.2], "xscale": "linear", "yscale": "linear",
        "series_colors": ["#1f77b4", "#d62728"], "panel": 1,
    }
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return cal


def make_table(path):
    path.write_text("Treatment,Mean (mV),SD (mV),n\ncontrol,1.02,0.11,6\ntreated,0.61,0.08,6\n", encoding="utf-8")


def run_cmd(cmd):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    failures = []
    with tempfile.TemporaryDirectory(prefix="figure-selftest-") as td:
        tmp = Path(td)
        inp, out, work = tmp / "input", tmp / "output", tmp / "work"
        inp.mkdir(); work.mkdir()
        cal = make_figure(inp / "figure_1.png")
        if cal is None:
            print("SELF-TEST SKIP (matplotlib unavailable)")
            return 0
        make_table(inp / "table_1.csv")
        # Add a second markdown table + an unprovided Figure 2 caption mention + mismatched domain label
        (inp / "paper_excerpt.md").write_text(
            "Figure 1. " + CAPTION[10:] + "\n\n"
            "Figure 2. Secondary microscopy validation panel (scale bar = 20 um, n = 8) whose pixel image is omitted here.\n\n"
            "| Metric | Baseline | Treated |\n|---|---|---|\n| Peak (mV) | 1.02 | 0.61 |\n",
            encoding="utf-8",
        )
        case = {
            "case_id": "synthetic-figure-001",
            "domain": "wrong_astronomy_label",
            "image": "figure_1.png",
            "page": 3,
            "caption": CAPTION,
            "calibration": cal,
            "output_contract": {
                "caption": "string",
                "panels": "list",
                "statistics": "list",
                "tables": "list",
                "data_points": "list",
                "missing_figure_gaps": "object",
            },
        }
        (inp / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
        (inp / "task.md").write_text(
            "SYNTHETIC EXAMPLE - NOT A FORMAL CASE ANSWER\nDescribe axes, units, legend, panels, all original tables, and unprovided figure gaps.\n",
            encoding="utf-8",
        )

        # Verify --stage intake writes briefing.md & cropped panels WITHOUT prematurely creating result.json
        in_rc, in_out, in_err = run_cmd([sys.executable, "-B", str(RUN), "--input", str(inp), "--out", str(out), "--work", str(work), "--stage", "intake"])
        if in_rc != 0 or (out / "result.json").exists() or not (work / "briefing.md").exists():
            failures.append(f"intake stage failed or prematurely created result.json: rc={in_rc}")

        code, stdout, stderr = run_cmd([sys.executable, "-B", str(RUN), "--input", str(inp), "--out", str(out), "--work", str(work)])
        if code != 0:
            failures.append(f"run.py failed: {stderr or stdout}")
            return _finish(failures)
        result = load(out / "result.json")
        counts = result.get("counts") or {}
        if counts.get("figures") != 1:
            failures.append(f"figures={counts.get('figures')} != 1")
        if (counts.get("panels") or 0) < 2:
            failures.append(f"panels={counts.get('panels')} < 2")
        if (counts.get("tables") or 0) != 2:
            failures.append(f"expected 2 original tables (CSV + MD), got {counts.get('tables')}")
        if len(result.get("unprovided_figures") or []) != 1:
            failures.append(f"expected Figure 2 unprovided gap, got {result.get('unprovided_figures')}")
        if result.get("panels") is None or result.get("data_points") is None or result.get("missing_figure_gaps") is None:
            failures.append(f"output_contract keys left null: {result.get('contract_compliance')}")
        if not (result.get("label_reconciliation") or {}).get("label_mismatch_detected"):
            failures.append("failed to detect mismatched wrong_astronomy_label against mV/Time materials")

        # Agent notes + enrichment test
        notes = {
            "observations": [
                {"statement": "x axis is Time in seconds", "evidence_type": "visible", "bbox": [200, 520, 600, 560], "panel": 1},
                {"statement": "unanchored claim", "evidence_type": "inferred"},
            ],
            "axes": [{"axis": "x", "label": "Time", "unit": "s", "scale": "linear", "evidence_type": "visible", "bbox": [200, 520, 600, 560], "panel": 1}],
        }
        (work / "figure_notes.json").write_text(json.dumps(notes, ensure_ascii=False, indent=2), encoding="utf-8")
        (work / "enrichment.json").write_text(json.dumps({
            "panels": [
                {"panel": 1, "panel_label": "a", "y_title": "Signal", "y_unit": "mV", "legend_entries": ["series A", "series B"]},
            ],
            "table_comparisons": [{"table_id": "table-01", "comparison": "matches bar height"}],
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        code, stdout, stderr = run_cmd([sys.executable, "-B", str(RUN), "--input", str(inp), "--out", str(out), "--work", str(work), "--stage", "finalize"])
        if code != 0:
            failures.append(f"notes run failed: {stderr or stdout}")
        else:
            r2 = load(out / "result.json")
            if (r2.get("counts") or {}).get("accepted_notes", 0) < 2 or (r2.get("counts") or {}).get("rejected_notes", 0) < 1:
                failures.append("agent note locator gate malfunctioned")
            p1 = ((r2.get("figures") or [{}])[0].get("panels") or [{}])[0]
            if p1.get("units", {}).get("y") != "mV" or (p1.get("panel_label") or {}).get("value") != "a":
                failures.append("unified enrichment.json panel axes/units/label did not update figures[0].panels[0]")

        code, stdout, stderr = run_cmd([sys.executable, "-B", str(VALIDATE), "--input", str(inp), "--result", str(out / "result.json")])
        if code != 0:
            failures.append(f"validate.py failed: {stdout or stderr}")

        # No-caption branch
        inp2, out2 = tmp / "input_nocap", tmp / "output_nocap"
        inp2.mkdir()
        shutil.copy(inp / "figure_1.png", inp2 / "figure_1.png")
        make_table(inp2 / "table.csv")
        (inp2 / "case.json").write_text(json.dumps({"case_id": "synthetic-figure-nocap", "image": "figure_1.png"}), encoding="utf-8")
        code, _, _ = run_cmd([sys.executable, "-B", str(RUN), "--input", str(inp2), "--out", str(out2), "--work", str(tmp / "w2")])
        if code != 0 or load(out2 / "result.json").get("status") != "partial":
            failures.append("no-caption case did not produce status=partial")

    return _finish(failures)


def _finish(failures):
    print("SELF-TEST", "PASS" if not failures else "FAIL")
    for item in failures:
        print(" -", item)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
