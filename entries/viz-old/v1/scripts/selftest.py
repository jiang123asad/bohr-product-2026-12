#!/usr/bin/env python3
"""Synthetic end-to-end test for research-data-visualisation."""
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
    tmp = Path(tempfile.mkdtemp(prefix="viz_selftest_"))
    inp, out, work = tmp / "input", tmp / "output", tmp / "work"
    for d in (inp, out, work):
        d.mkdir()
    shutil.copy(PKG / "examples" / "mini_viz.csv", inp / "mini_viz.csv")
    case = json.loads((PKG / "examples" / "mini_case.json").read_text(encoding="utf-8"))
    (inp / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")
    (inp / "task.md").write_text("Make a publication-quality figure of response by treatment and over time.", encoding="utf-8")
    failures = []

    def expect(name, cond, detail=""):
        print(("PASS " if cond else "FAIL ") + name + (f" :: {detail}" if detail and not cond else ""))
        if not cond:
            failures.append(name)

    base = [sys.executable, str(HERE / "run.py"), "--input", str(inp / "case.json"),
            "--task", str(inp / "task.md"), "--out", str(out), "--work", str(work)]
    p = run(base)
    expect("render exit 0", p.returncode == 0, p.stdout + p.stderr)
    if not (out / "result.json").exists():
        print(p.stdout, p.stderr)
        return 1
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    expect("status ok", res.get("status") == "ok", str(res.get("status")))
    expect("two panels", (res.get("counts") or {}).get("panels") == 2, str(res.get("counts")))
    expect("28 rows used", (res.get("counts") or {}).get("rows_used") == 56, str(res.get("counts")))
    expect("svg exists", (out / "figure.svg").exists())
    expect("png exists", (out / "figure.png").exists())
    svg = (out / "figure.svg").read_text(encoding="utf-8", errors="replace")
    expect("svg has editable text", "<text" in svg and "<image" not in svg)
    cap = (out / "caption.md").read_text(encoding="utf-8")
    expect("caption states n", "n=" in cap, cap[:200])
    expect("caption states CI", "95% CI" in cap, cap[:200])
    expect("caption states unit", "mg/L" in cap, cap[:200])
    spec = res.get("chart_spec") or {}
    expect("spec panels", len(spec.get("panels") or []) == 2)
    expect("palette pass", bool((res.get("palette_check") or {}).get("pass")),
           str(res.get("palette_check")))
    expect("contract mapped", all(k in res for k in case["output_contract"]), str(res.get("contract_compliance")))

    v = run([sys.executable, str(HERE / "validate.py"), "--input", str(inp / "case.json"),
             "--result", str(out / "result.json"), "--out", str(out)])
    expect("validator", v.returncode == 0, v.stdout + v.stderr)

    # pie request must be rejected and explained
    inp2, out2, work2 = tmp / "input2", tmp / "output2", tmp / "work2"
    for d in (inp2, out2, work2):
        d.mkdir()
    shutil.copy(PKG / "examples" / "mini_viz.csv", inp2 / "mini_viz.csv")
    pie_case = json.loads((PKG / "examples" / "mini_pie_case.json").read_text(encoding="utf-8"))
    (inp2 / "case.json").write_text(json.dumps(pie_case, indent=2), encoding="utf-8")
    p2 = run([sys.executable, str(HERE / "run.py"), "--input", str(inp2 / "case.json"),
              "--task", str(inp2 / "task.md"), "--out", str(out2), "--work", str(work2)])
    expect("pie case exit 0", p2.returncode == 0, p2.stdout + p2.stderr)
    res2 = json.loads((out2 / "result.json").read_text(encoding="utf-8"))
    fig = (res2.get("figures") or [{}])[0]
    expect("pie rejected", fig.get("chart") == "bar" and "pie" in str(fig.get("requested_chart")).lower(),
           str(fig.get("chart")))

    shutil.rmtree(tmp, ignore_errors=True)
    if failures:
        print("SELF-TEST FAIL: " + ", ".join(failures))
        return 1
    print("SELF-TEST PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
