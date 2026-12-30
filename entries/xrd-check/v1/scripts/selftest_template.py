#!/usr/bin/env python3
"""End-to-end self-test for the exact S01 template contract.

It feeds a synthetic two-panel figure package (text SVG + data.json + a low-dpi
PNG) to the root ``fix_figure.py`` entry, checks the exact issue set, verifies
curve geometry/ids/text-count preservation, PNG dpi/width metadata, and runs a
second pass to prove idempotence (a repaired figure yields zero issues).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import figurekit as fk  # noqa: E402


def run(cmd):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          env=env, cwd=str(PKG))


def load_svg_texts(path):
    doc = fk.SVGDocument(path)
    out = {}
    for el in doc.root.iter():
        eid = el.get("id")
        if eid and eid.startswith(("plabel-", "name-", "card-", "legend-", "panel-",
                                   "xtick-", "xlabel-", "ylabel-")):
            txt = "".join(el.itertext()).strip()
            if txt:
                out[eid] = txt
    return doc, out


def curve_sig(doc):
    vals = []
    for el in doc.root.iter():
        eid = el.get("id") or ""
        if eid.startswith("curve-") and fk.local_name(el.tag) in ("polyline", "path"):
            vals.append((eid, el.get("points") or el.get("d") or ""))
        elif eid.startswith("curve-"):
            for c in el.iter():
                if fk.local_name(c.tag) in ("polyline", "path"):
                    vals.append((eid, c.get("points") or c.get("d") or ""))
    return sorted(vals)


def main():
    tmp = Path(tempfile.mkdtemp(prefix="s01-template-selftest-"))
    try:
        src_dir = PKG / "examples" / "template"
        pkg_dir = tmp / "case"
        pkg_dir.mkdir()
        data_path = src_dir / "data.json"
        corrupt_svg = src_dir / "figure.svg"
        clean_svg = src_dir / "figure_clean.svg"
        shutil.copy(data_path, pkg_dir / "data.json")
        shutil.copy(corrupt_svg, pkg_dir / "figure.svg")
        # input PNG deliberately at 150 dpi so the figure.png issue must fire
        fk.render_svg_to_png(str(pkg_dir / "figure.svg"), str(pkg_dir / "figure.png"), dpi=150)

        out = tmp / "out"
        p = run([sys.executable, "-X", "utf8", str(PKG / "fix_figure.py"),
                 str(pkg_dir), str(out)])
        assert p.returncode == 0, p.stdout + p.stderr
        assert (out / "figure.svg").is_file()
        assert (out / "figure.png").is_file()
        assert (out / "issues.json").is_file()

        issues = json.loads((out / "issues.json").read_text(encoding="utf-8"))
        assert isinstance(issues, list), "issues.json must be a JSON array"
        for it in issues:
            assert set(it.keys()) == {"element", "problem", "fix"}, it
            assert all(isinstance(it[k], str) and it[k] for k in ("element", "problem", "fix"))
        got = [it["element"] for it in issues]
        assert len(got) == len(set(got)), f"duplicate element records: {got}"
        expected = {"plabel-1-1", "plabel-2-2", "name-2", "card-1", "leghandle-2",
                    "curve-b1", "xtick-b3", "sticks-2", "legend-1", "card-2",
                    "panel-b", "figure.png"}
        assert set(got) == expected, (sorted(set(got) - expected), sorted(expected - set(got)))

        src_doc = fk.SVGDocument(corrupt_svg)
        dst_doc, texts = load_svg_texts(out / "figure.svg")
        assert curve_sig(src_doc) == curve_sig(dst_doc), "curve geometry changed"
        ids_src = {el.get("id") for el in src_doc.root.iter() if el.get("id")}
        ids_dst = {el.get("id") for el in dst_doc.root.iter() if el.get("id")}
        assert ids_src == ids_dst, "element ids changed"
        n_src = sum(1 for el in src_doc.root.iter() if fk.local_name(el.tag) == "text")
        n_dst = sum(1 for el in dst_doc.root.iter() if fk.local_name(el.tag) == "text")
        assert n_src == n_dst, "text element count changed"

        assert texts["plabel-1-1"] == "30.5", texts["plabel-1-1"]
        assert texts["card-1"] == "In₂O₃ PDF#71-2194", texts["card-1"]
        assert texts["card-2"] == "Co₉S₈ PDF#65-1765", texts["card-2"]
        assert texts["name-2"] == "Co₉S₈", texts["name-2"]
        assert texts["xtick-b3"] == "29.5", texts["xtick-b3"]
        assert texts["panel-b"] == "(b)", texts["panel-b"]

        # curve and legend handle colours repaired
        def stroke_of(eid):
            el = dst_doc.get_element_by_id(eid)
            for c in [el] + list(el.iter()):
                if c.get("stroke"):
                    return c.get("stroke").lower()
            return None

        assert stroke_of("curve-b1") == "#1f77b4", stroke_of("curve-b1")
        assert stroke_of("leghandle-2") == "#d62728", stroke_of("leghandle-2")

        # sticks-2 aligned to card.two_theta (30.0 and 30.4 in panel b)
        sticks = dst_doc.get_element_by_id("sticks-2")
        xs = []
        for c in sticks.iter():
            if fk.local_name(c.tag) == "line":
                xs.append(float(c.get("x1")))
        xs.sort()
        assert len(xs) == 2 and abs((xs[1] - xs[0]) - (0.4 / 4.0 * 690)) < 1.5, xs
        assert abs(xs[0] - (70 + (30.0 - 28.5) / 4.0 * 690)) < 1.0, xs

        # legend font size repaired into 6-8 pt physical
        leg = dst_doc.get_element_by_id("legend-1")
        leg_text = next(c for c in leg.iter() if fk.local_name(c.tag) == "text")
        size_pt = dst_doc.font_size_user(leg_text) * dst_doc.size["pt_per_unit"]
        assert 6.0 <= size_pt <= 8.05, size_pt

        info = fk.png_info(out / "figure.png")
        assert "error" not in info, info
        dpi = info.get("dpi") or (0, 0)
        assert float(dpi[0]) >= 299.5 and float(dpi[1]) >= 299.5, dpi
        w_cm = info["width"] / float(dpi[0]) * 2.54
        assert abs(w_cm - 8.3) <= 0.02, (info["width"], dpi, w_cm)
        assert info["nonwhite_fraction"] > 0.005

        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        assert result["validation"]["ok"] is True, result["validation"]
        assert result["checks"]["curve_geometry_preserved"] is True
        assert result["checks"]["element_ids_preserved"] is True
        assert result["checks"]["text_count_preserved"] is True

        # second pass on the repaired package must produce no issues and leave
        # the SVG byte-identical (no false positives on an already-clean figure)
        pkg2 = tmp / "case2"
        pkg2.mkdir()
        shutil.copy(data_path, pkg2 / "data.json")
        shutil.copy(out / "figure.svg", pkg2 / "figure.svg")
        shutil.copy(out / "figure.png", pkg2 / "figure.png")
        out2 = tmp / "out2"
        p2 = run([sys.executable, "-X", "utf8", str(PKG / "fix_figure.py"),
                  str(pkg2), str(out2)])
        assert p2.returncode == 0, p2.stdout + p2.stderr
        issues2 = json.loads((out2 / "issues.json").read_text(encoding="utf-8"))
        assert issues2 == [], issues2
        assert (out / "figure.svg").read_bytes() == (out2 / "figure.svg").read_bytes()

        # clean reference template with a valid 300 dpi PNG must also have zero issues
        pkg3 = tmp / "case3"
        pkg3.mkdir()
        shutil.copy(data_path, pkg3 / "data.json")
        shutil.copy(clean_svg, pkg3 / "figure.svg")
        fk.render_svg_to_png(str(pkg3 / "figure.svg"), str(pkg3 / "figure.png"), dpi=300)
        out3 = tmp / "out3"
        p3 = run([sys.executable, "-X", "utf8", str(PKG / "fix_figure.py"),
                  str(pkg3), str(out3)])
        assert p3.returncode == 0, p3.stdout + p3.stderr
        issues3 = json.loads((out3 / "issues.json").read_text(encoding="utf-8"))
        assert issues3 == [], issues3

        # extra contract edge: card number wrongly subscripted must be fixed
        pkg4 = tmp / "case4"
        pkg4.mkdir()
        shutil.copy(data_path, pkg4 / "data.json")
        txt = clean_svg.read_text(encoding="utf-8")
        needle = ">In₂O₃ PDF#71-2194</text>"
        assert needle in txt
        txt = txt.replace(needle, '>In₂O₃ PDF#<tspan baseline-shift="sub">71-2194</tspan></text>', 1)
        (pkg4 / "figure.svg").write_text(txt, encoding="utf-8")
        fk.render_svg_to_png(str(pkg4 / "figure.svg"), str(pkg4 / "figure.png"), dpi=300)
        out4 = tmp / "out4"
        p4 = run([sys.executable, "-X", "utf8", str(PKG / "fix_figure.py"),
                  str(pkg4), str(out4)])
        assert p4.returncode == 0, p4.stdout + p4.stderr
        issues4 = json.loads((out4 / "issues.json").read_text(encoding="utf-8"))
        assert [it["element"] for it in issues4] == ["card-1"], issues4
        _, texts4 = load_svg_texts(out4 / "figure.svg")
        assert texts4["card-1"] == "In₂O₃ PDF#71-2194", texts4["card-1"]

        print("TEMPLATE SELF-TEST PASS")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
