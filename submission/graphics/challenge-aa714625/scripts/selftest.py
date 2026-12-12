#!/usr/bin/env python3
"""Synthetic end-to-end self-test for the S06 standards export package."""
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
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")


def main():
    tmp = Path(tempfile.mkdtemp(prefix="s06-selftest-"))
    try:
        shutil.copy(PKG / "examples" / "case.json", tmp / "case.json")
        out = tmp / "out"
        p = run([sys.executable, str(HERE / "run.py"), "--input", str(tmp / "case.json"),
                 "--out", str(out)])
        assert p.returncode == 0, p.stdout + p.stderr
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        pf = json.loads((out / "preflight.json").read_text(encoding="utf-8"))
        assert result["status"] == "ok", result
        assert pf["summary"]["fail"] == 0 and pf["summary"]["warn"] == 0, pf["summary"]
        for ext in ("svg", "pdf", "tiff", "eps", "png"):
            assert (out / f"figure.{ext}").is_file(), ext
        import pymupdf as fitz
        doc = fitz.open(out / "figure.pdf")
        assert doc.page_count == 1
        assert abs(doc[0].rect.width / 72 * 25.4 - 160) < 1
        fonts = doc.get_page_fonts(0)
        assert fonts and all(len(f) < 2 or str(f[1]).lower() not in ("n/a", "") for f in fonts), fonts
        assert doc.metadata.get("title") == "Synthetic standards figure"
        doc.close()
        from PIL import Image
        im = Image.open(out / "figure.tiff")
        assert im.mode == "RGB" and min(im.info["dpi"]) >= 299, (im.mode, im.info.get("dpi"))
        raw = (out / "figure.eps").read_bytes()[:64].decode("latin-1")
        assert raw.startswith("%!PS-Adobe") and "EPSF" in raw
        import figurekit as fk
        text = " ".join(t["text"] for t in fk.SVGDocument(out / "figure.svg").texts())
        for s in ("(a)", "Time (s)", "Amplitude (a.u.)", "signal A", "signal B"):
            assert s in text, s
        v = run([sys.executable, str(HERE / "validate.py"), "--input", str(tmp / "case.json"),
                 "--result", str(out / "result.json"), "--report", str(out / "validation.json")])
        assert v.returncode == 0, v.stdout + v.stderr

        # CLI contract
        out2 = tmp / "out_cli"
        p2 = run([sys.executable, str(HERE / "export_figure.py"),
                  str(HERE / "figure_source.py"), str(out2)])
        assert p2.returncode == 0, p2.stdout + p2.stderr
        assert (out2 / "figure.pdf").is_file() and (out2 / "figure.eps").is_file()

        # supplied SVG: PDF/TIFF/PNG export works, but EPS is not invented
        case2 = {"case_id": "SVG-INPUT-001", "figure_svg": str(out / "figure.svg"),
                 "title": "SVG input", "dpi": 300}
        (tmp / "case_svg.json").write_text(json.dumps(case2), encoding="utf-8")
        out3 = tmp / "out_svg"
        p3 = run([sys.executable, str(HERE / "run.py"), "--input", str(tmp / "case_svg.json"),
                  "--out", str(out3)])
        assert p3.returncode == 0, p3.stdout + p3.stderr
        r3 = json.loads((out3 / "result.json").read_text(encoding="utf-8"))
        assert r3["status"] == "partial", r3["status"]
        assert (out3 / "figure.pdf").is_file() and (out3 / "figure.tiff").is_file()
        assert not (out3 / "figure.eps").exists()
        assert any("EPS" in u for u in r3["uncertainty"])

        # a source without make_figure must fail honestly
        (tmp / "bad.py").write_text("VALUE = 1\n", encoding="utf-8")
        out4 = tmp / "out_bad"
        p4 = run([sys.executable, str(HERE / "run.py"), str(tmp / "bad.py"), str(out4)])
        assert p4.returncode in (0, 1), p4.stdout + p4.stderr
        r4 = json.loads((out4 / "result.json").read_text(encoding="utf-8"))
        assert r4["status"] == "error" and "make_figure" in r4["summary"]
        print("SELF-TEST PASS")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())

