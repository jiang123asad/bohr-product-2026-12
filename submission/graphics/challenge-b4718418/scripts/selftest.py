#!/usr/bin/env python3
"""Synthetic end-to-end self-test for the S03 fluorescence package."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
PKG = HERE.parent


def make_stack(path):
    h, w = 72, 96
    yy, xx = np.mgrid[0:h, 0:w]
    dapi = np.zeros((h, w), float)
    for cy, cx, s, a in ((22, 26, 5, 1.0), (44, 62, 7, 0.8), (30, 80, 4, 0.6)):
        dapi += a * np.exp(-(((yy - cy) ** 2 + (xx - cx) ** 2) / (2 * s * s)))
    gfp = 0.15 + 0.5 * np.exp(-(((yy - 35) ** 2 / (2 * 22 ** 2)) +
                                ((xx - 48) ** 2 / (2 * 38 ** 2))))
    rfp = np.zeros((h, w), float)
    for cy, cx in ((25, 45), (38, 70), (55, 30), (20, 68)):
        rfp += np.exp(-(((yy - cy) ** 2 + (xx - cx) ** 2) / (2 * 1.8 ** 2)))
    def u16(a):
        return np.clip(a / a.max() * 65535, 0, 65535).astype(np.uint16)
    pages = [Image.fromarray(u16(dapi)), Image.fromarray(u16(gfp)), Image.fromarray(u16(rfp))]
    pages[0].save(path, save_all=True, append_images=pages[1:], compression="tiff_lzw")


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")


def main():
    tmp = Path(tempfile.mkdtemp(prefix="s03-selftest-"))
    try:
        for name in ("case.json", "metadata.json"):
            shutil.copy(PKG / "examples" / name, tmp / name)
        make_stack(tmp / "stack.tif")
        out = tmp / "out"
        p = run([sys.executable, str(HERE / "run.py"), "--input", str(tmp / "case.json"),
                 "--out", str(out)])
        assert p.returncode == 0, p.stdout + p.stderr
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        report = json.loads((out / "panel_report.json").read_text(encoding="utf-8"))
        assert result["status"] == "ok", result
        assert len(report["channels"]) == 3, report["channels"]
        assert len(report["panels"]) == 1
        assert len(report["scale_bars"]) == 1
        assert abs(report["scale_bars"][0]["pixels"] - 5 / 0.2) < 1e-6
        assert report["panels"][0]["width_px"] == 96
        import figurekit as fk
        doc = fk.SVGDocument(out / "figure.svg")
        text = " ".join(t["text"] for t in doc.texts())
        assert "(a)" in text and "µm" in text, text
        assert any(fk.local_name(e.tag) == "image" for e in doc.root.iter())
        pi = fk.png_info(out / "figure.png")
        assert abs(pi["width"] - 120 / 25.4 * 300) <= 2, pi
        v = run([sys.executable, str(HERE / "validate.py"), "--input", str(tmp / "case.json"),
                 "--result", str(out / "result.json"), "--report", str(out / "validation.json")])
        assert v.returncode == 0, v.stdout + v.stderr

        # two-panel directory
        pdir = tmp / "panels"
        pdir.mkdir()
        make_stack(pdir / "p1.tif")
        make_stack(pdir / "p2.tif")
        out2 = tmp / "out2"
        p2 = run([sys.executable, str(HERE / "run.py"), str(pdir),
                  str(tmp / "metadata.json"), str(out2)])
        assert p2.returncode == 0, p2.stdout + p2.stderr
        rep2 = json.loads((out2 / "panel_report.json").read_text(encoding="utf-8"))
        assert len(rep2["panels"]) == 2 and len(rep2["scale_bars"]) == 2
        assert [x["label"] for x in rep2["panels"]] == ["(a)", "(b)"]

        # invalid LUT: fall back to greyscale and report, do not silently keep a bad colour
        bad = json.loads((tmp / "metadata.json").read_text(encoding="utf-8"))
        bad["channels"][0]["color"] = "not-a-colour"
        (tmp / "bad_meta.json").write_text(json.dumps(bad), encoding="utf-8")
        out3 = tmp / "out3"
        p3 = run([sys.executable, str(HERE / "run.py"), str(tmp / "stack.tif"),
                  str(tmp / "bad_meta.json"), str(out3)])
        assert p3.returncode == 0, p3.stdout + p3.stderr
        r3 = json.loads((out3 / "result.json").read_text(encoding="utf-8"))
        rep3 = json.loads((out3 / "panel_report.json").read_text(encoding="utf-8"))
        assert r3["status"] == "partial", r3["status"]
        assert rep3["invalid_luts"] and rep3["channels"][0]["color"] == "#ffffff"

        # no pixel size: no scale bar may be drawn
        nom = json.loads((tmp / "metadata.json").read_text(encoding="utf-8"))
        nom.pop("pixel_size_um", None)
        nom.pop("scale_bar_um", None)
        (tmp / "nom_meta.json").write_text(json.dumps(nom), encoding="utf-8")
        out4 = tmp / "out4"
        p4 = run([sys.executable, str(HERE / "run.py"), str(tmp / "stack.tif"),
                  str(tmp / "nom_meta.json"), str(out4)])
        assert p4.returncode == 0, p4.stdout + p4.stderr
        r4 = json.loads((out4 / "result.json").read_text(encoding="utf-8"))
        rep4 = json.loads((out4 / "panel_report.json").read_text(encoding="utf-8"))
        assert r4["status"] == "partial" and rep4["scale_bars"] == []
        assert any("scale bar" in u for u in r4["uncertainty"])
        print("SELF-TEST PASS")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
