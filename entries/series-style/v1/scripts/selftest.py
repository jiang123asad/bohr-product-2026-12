#!/usr/bin/env python3
"""Synthetic end-to-end self-test for the G01 package.

The two SVG fixtures are SYNTHETIC and deliberately inconsistent.  The test
copies them to a temporary directory, runs the real entry point, runs the
independent validator, and asserts the concrete outcomes.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
EXAMPLE = PKG / "examples" / "case.json"


def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
    if p.returncode != 0:
        print(p.stdout)
        print(p.stderr)
    return p


def main():
    tmp = Path(tempfile.mkdtemp(prefix="g01-selftest-"))
    try:
        for name in ("case.json", "fig1.svg", "fig2.svg", "synthetic_a.csv", "synthetic_b.csv"):
            shutil.copy(EXAMPLE.parent / name, tmp / name)
        out = tmp / "out"
        p = run([sys.executable, str(HERE / "run.py"), "--input", str(tmp / "case.json"),
                 "--out", str(out)])
        assert p.returncode == 0, "run.py failed"
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        assert result["status"] == "ok", result["status"]
        assert result["validation"]["ok"], result["validation"]

        # corrected SVGs exist and share one canvas
        svgs = sorted(out.glob("figures/*.svg"))
        assert len(svgs) == 2, svgs
        import figurekit as fk
        sizes = set()
        for s in svgs:
            d = fk.SVGDocument(s)
            sizes.add((round(d.size["mm_w"], 1), round(d.size["mm_h"], 1)))
            assert d.texts(), f"no text in {s}"
        assert sizes == {(180.0, 120.0)}, sizes

        # fonts and widths normalised
        families = set()
        widths = set()
        for s in svgs:
            d = fk.SVGDocument(s)
            for t in d.texts():
                families.add(t["family"].split(",")[0].strip().strip("'\""))
            for el in d.root.iter():
                if fk.local_name(el.tag) in ("path", "line", "polyline"):
                    w = fk.to_float(d.computed(el).get("stroke-width"))
                    if w:
                        widths.add(round(w * d.size["pt_per_unit"], 2))
        assert families == {"Arial"}, families
        assert all(any(abs(w - x) <= 0.02 for x in (0.5, 0.8, 1.0)) for w in widths), widths

        # data preservation: curve point strings unchanged
        before = (EXAMPLE.parent / "fig1.svg").read_text(encoding="utf-8")
        after = (out / "figures" / "panel_a.svg").read_text(encoding="utf-8")
        for pts in ("60,170 110,150 160,110 210,120 260,70 330,60",
                    "60,180 110,168 160,160 210,140 260,120 330,100"):
            assert pts in before and pts in after, "curve geometry changed"

        # previews are real PNGs
        pngs = sorted(out.glob("figures/*.png"))
        assert len(pngs) == 2
        for png in pngs:
            info = fk.png_info(png)
            assert info["width"] > 100 and info["nonwhite_fraction"] > 0.005, info

        # style config is reusable
        style = json.loads((out / "style.json").read_text(encoding="utf-8"))
        assert style["canvas_mm"] == [180, 120]
        assert style["font_sizes_pt"]["panel"] == 11.0

        # output_contract fields are filled from real outputs, issues and anomalies are separate
        comp = result["contract_compliance"]
        assert comp["ok"], comp
        assert isinstance(result["figure_svg"], list) and len(result["figure_svg"]) == 2
        assert isinstance(result["figure_png"], list) and len(result["figure_png"]) == 2
        assert result["style_config"]["path"] == "style.json"
        assert result["style_report"]["path"] == "style_report.json"
        assert result["issues"] and result["anomalies"] == [], (result["issues"], result["anomalies"])
        assert result["consistency"]["role_font_sizes_pt"]["axis"] == [9.0]
        assert result["consistency"]["role_line_widths_pt"] == {"axis": [0.8], "data": [1.0]}
        assert len(result["evidence"]) >= 2
        assert all(ev.get("ok") for ev in result["evidence"][0]["checks"])

        # edge contract: path-typed style_config, unknown key stays null and is flagged, missing data flagged
        edge = tmp / "edge"
        edge.mkdir()
        case = json.loads((tmp / "case.json").read_text(encoding="utf-8"))
        case["case_id"] = "SYNTHETIC-G01-EDGE"
        case["output_contract"] = dict(case["output_contract"])
        case["output_contract"]["style_config"] = "path to reusable style configuration"
        case["output_contract"]["extra_field"] = "unknown field"
        case["figures"][0]["data"] = "missing_a.csv"
        case["figures"][1]["data"] = "missing_b.csv"
        (edge / "case.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
        for name in ("fig1.svg", "fig2.svg"):
            shutil.copy(EXAMPLE.parent / name, edge / name)
        eout = tmp / "edge_out"
        ep = run([sys.executable, str(HERE / "run.py"), "--input", str(edge / "case.json"),
                  "--out", str(eout)])
        assert ep.returncode == 0, "edge run failed"
        eres = json.loads((eout / "result.json").read_text(encoding="utf-8"))
        assert eres["style_config"] == "style.json", eres["style_config"]
        assert eres["extra_field"] is None
        assert "extra_field" in eres["contract_compliance"]["unmapped"]
        assert any(a.get("category") == "contract" and "extra_field" in a.get("detail", "")
                   for a in eres["anomalies"]), eres["anomalies"]
        assert any(a.get("category") == "data" and "missing_a.csv" in a.get("detail", "")
                   for a in eres["anomalies"]), eres["anomalies"]
        assert eres["missing"], eres["missing"]
        ev = run([sys.executable, str(HERE / "validate.py"), "--input", str(edge / "case.json"),
                  "--result", str(eout / "result.json"), "--report", str(eout / "validation.json")])
        assert ev.returncode == 0, ev.stdout + ev.stderr

        # validator must pass
        v = run([sys.executable, str(HERE / "validate.py"), "--input", str(tmp / "case.json"),
                 "--result", str(out / "result.json"), "--report", str(out / "validation.json")])
        assert v.returncode == 0, v.stdout + v.stderr
        print("SELF-TEST PASS")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
