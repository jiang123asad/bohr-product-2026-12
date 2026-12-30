#!/usr/bin/env python3
"""Synthetic end-to-end test for research-data-visualisation.

Runs the packaged synthetic fixtures through run.py, validate.py and audit.py,
then exercises the pure helpers (outlier fence, contract checklist) and one
deliberately damaged copy to confirm the audit fails when evidence breaks.
All fixtures are synthetic engineering data, not formal case answers.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
sys.path.insert(0, str(HERE))
import audit as AUDIT  # noqa: E402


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
    expect("56 rows used", (res.get("counts") or {}).get("rows_used") == 56, str(res.get("counts")))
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

    # panel letters are drawn on the figure, not only written in the caption
    expect("svg panel labels", "(A)" in svg and "(B)" in svg)
    expect("svg caption free of mojibake", not any(ch in cap for ch in AUDIT.MOJIBAKE_MARKERS), cap[:300])

    # outlier is flagged, retained and plotted (row 18 = DrugA 45.0)
    outliers = [a for a in (res.get("anomalies") or []) if a.get("kind") == "outlier_candidate"]
    expect("outlier flagged", any(a.get("source_row") == 18 and abs(float(a.get("value")) - 45.0) < 1e-9
                                  for a in outliers), str(outliers[:2]))
    expect("excluded rows recorded", any(a.get("kind") == "excluded_rows" and a.get("count") == 2
                                         for a in (res.get("anomalies") or [])))
    import csv as _csv
    with open(out / "data_used.csv", encoding="utf-8", newline="") as fh:
        used = list(_csv.DictReader(fh))
    expect("outlier row retained in data_used",
           any(r.get("panel") == "A" and r.get("source_row") == "18" and abs(float(r.get("y")) - 45.0) < 1e-9
               for r in used), str([r for r in used if r.get("source_row") == "18"][:2]))

    v = run([sys.executable, str(HERE / "validate.py"), "--input", str(inp / "case.json"),
             "--result", str(out / "result.json"), "--out", str(out)])
    expect("validator", v.returncode == 0, v.stdout + v.stderr)

    aud_path = out / "audit.json"
    expect("audit written", aud_path.exists())
    aud = json.loads(aud_path.read_text(encoding="utf-8")) if aud_path.exists() else {}
    expect("audit ok", aud.get("ok") is True and not aud.get("errors"), str(aud.get("errors")))
    expect("audit contract checklist ok", (aud.get("contract") or {}).get("ok") is True,
           str((aud.get("contract") or {}).get("items")))
    expect("audit has per-panel evidence", len(aud.get("panels") or []) == 2
           and all(p.get("caption_paragraph") and p.get("data_used", {}).get("rows") for p in aud.get("panels") or []))
    expect("png dpi 300", (AUDIT.png_info(out / "figure.png").get("dpi") or 0) == 300,
           str(AUDIT.png_info(out / "figure.png")))
    expect("result audit summary", (res.get("audit") or {}).get("ok") is True and (res.get("validation") or {}).get("ok") is True)

    # unit-level checks of the pure helpers
    hits, low, high = AUDIT.detect_outliers([("r1", 1.0), ("r2", 1.1), ("r3", 1.2), ("r4", 1.15), ("r5", 9.9)])
    expect("outlier rule pure", len(hits) == 1 and hits[0][0] == "r5" and low < 1.0 and high < 9.9, str(hits))
    bad_cc = AUDIT.contract_checklist({"output_contract": {"figures": "array", "counts": "object"}},
                                      {"figures": "not-a-list", "counts": {}, "contract_compliance": {"mapped": {}}})
    expect("contract checklist catches wrong type", bad_cc["ok"] is False
           and not bad_cc["items"][0]["ok"] and not bad_cc["items"][1]["ok"], str(bad_cc["items"]))

    # a deliberately damaged copy must fail the audit
    broken = tmp / "broken"
    shutil.copytree(out, broken)
    lines = (broken / "data_used.csv").read_text(encoding="utf-8").splitlines()
    cells = lines[1].split(",")
    cells[3] = "999.0"
    lines[1] = ",".join(cells)
    (broken / "data_used.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    rep = AUDIT.audit_run(inp / "case.json", broken, input_dir=inp)
    expect("audit catches tampered value", rep["ok"] is False
           and any("panel:A:source-rows" in e for e in rep["errors"]), str(rep["errors"])[:300])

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
    expect("pie case audit ok", (res2.get("audit") or {}).get("ok") is True, str(res2.get("audit")))

    shutil.rmtree(tmp, ignore_errors=True)
    if failures:
        print("SELF-TEST FAIL: " + ", ".join(failures))
        return 1
    print("SELF-TEST PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
