#!/usr/bin/env python3
"""Synthetic end-to-end self-test for the G04 package.

Covers the basic bilingual example, English-only mode, the Greek/minus/subscript
and narrow-container example, the raster fallback, and a tamper check proving
that validate.py rejects a changed non-text graphic.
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


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")


def validate(case, out):
    return run([sys.executable, str(HERE / "validate.py"), "--input", str(case),
                "--result", str(out / "result.json"), "--report", str(out / "validation.json")])


def make_raster_case(tmp):
    try:
        from PIL import Image, ImageDraw, ImageFont  # type: ignore
    except Exception:
        return None
    sys.path.insert(0, str(HERE))
    import figurekit as fk
    fonts = [r for r in fk.discover_fonts() if r.get("path")]
    if not fonts:
        return None
    preferred = ("arial", "dejavu sans", "liberation sans", "noto sans")
    rec = next((r for r in fonts if any(p in r["family"].lower() for p in preferred)), fonts[0])
    im = Image.new("RGB", (520, 260), "white")
    d = ImageDraw.Draw(im)
    f = ImageFont.truetype(rec["path"], 24)
    d.text((50, 40), "Temperatrue (C)", font=f, fill=(30, 30, 30))
    d.text((50, 130), "Sample A", font=f, fill=(30, 30, 30))
    im.save(tmp / "raster_input.png", dpi=(300, 300))
    case = {
        "case_id": "SYNTHETIC-G04-RASTER", "challenge_id": "challenge-f2630d48",
        "note": "SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER",
        "figure": "raster_input.png", "language": "bilingual",
        "font": {"font_family": rec["family"], "cjk_font": "Microsoft YaHei", "min_font_pt": 6},
        "corrections": [
            {"id": "r1", "old": "Temperatrue (C)", "bbox": [45, 30, 330, 80],
             "zh": "温度 (°C)", "en": "Temperature (°C)"},
            {"id": "r2", "old": "Sample A", "bbox": [45, 120, 330, 175],
             "zh": "10 mM NaCl 处理样品", "en": "Treated sample with 10 mM NaCl"},
        ],
        "output_contract": {
            "case_id": "string", "status": "string",
            "figure_svg": "corrected raster wrapper", "figure_png": "corrected raster",
            "labels": "label audit", "font_report": "font coverage",
            "required_files": ["figure.svg", "figure.png", "labels.json", "font_report.json"],
        },
    }
    (tmp / "raster_case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    return tmp / "raster_case.json"


def main():
    tmp = Path(tempfile.mkdtemp(prefix="g04-selftest-"))
    try:
        # ---------------- basic bilingual example ----------------
        for name in ("case.json", "labels.xml"):
            shutil.copy(PKG / "examples" / name, tmp / name)
        out = tmp / "out"
        p = run([sys.executable, str(HERE / "run.py"), "--input", str(tmp / "case.json"),
                 "--out", str(out)])
        assert p.returncode == 0, p.stdout + p.stderr
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        assert result["status"] == "ok", result
        assert result["label_audit"]["applied"] == 3
        assert result["contract_compliance"]["ok"] is True, result["contract_compliance"]
        for k in ("figure_svg", "figure_png", "labels", "font_report"):
            assert result.get(k), (k, result.get(k))
        assert result["preservation"]["non_text_preserved"] is True
        assert result["preservation"]["non_target_text_preserved"] is True

        import figurekit as fk
        doc = fk.SVGDocument(out / "figure.svg")
        texts = " ".join(t["text"] for t in doc.texts())
        assert "温度 (°C)" in texts and "Temperature (°C)" in texts, texts
        assert "处理样品" in texts and "Treated sample" in texts
        assert "比例尺" in texts and "Scale bar 20 μm" in texts
        assert "Temperatrue" not in texts
        assert "80,300 180,240 280,260 380,180 480,200 580,120" in (out / "figure.svg").read_text(encoding="utf-8")
        labels = json.loads((out / "labels.json").read_text(encoding="utf-8"))
        assert all(c["status"] == "applied" for c in labels["corrections"])
        assert all(c["text_fidelity"] and c["symbols_preserved"] for c in labels["corrections"])
        assert all(c["font_stack"] and c["coverage_known"] for c in labels["corrections"])
        assert labels["font_report"]["chosen_families"]
        info = fk.png_info(out / "figure.png")
        assert info["width"] > 500 and info["nonwhite_fraction"] > 0.005
        v = validate(tmp / "case.json", out)
        assert v.returncode == 0, v.stdout + v.stderr

        # ---------------- English-only variant ----------------
        en = json.loads((tmp / "case.json").read_text(encoding="utf-8"))
        en["language"] = "en"
        (tmp / "case_en.json").write_text(json.dumps(en, ensure_ascii=False), encoding="utf-8")
        out_en = tmp / "out_en"
        p2 = run([sys.executable, str(HERE / "run.py"), "--input", str(tmp / "case_en.json"),
                  "--out", str(out_en)])
        assert p2.returncode == 0, p2.stdout + p2.stderr
        en_doc = fk.SVGDocument(out_en / "figure.svg")
        en_texts = " ".join(t["text"] for t in en_doc.texts())
        assert "Temperature (°C)" in en_texts
        assert "温度" not in en_texts, "English-only variant leaked Chinese"

        # ---------------- symbols / narrow box / wrapping ----------------
        sym_dir = tmp / "sym"
        sym_dir.mkdir()
        for name in ("symbols_case.json", "symbols.xml"):
            shutil.copy(PKG / "examples" / name, sym_dir / name)
        out_sym = tmp / "out_sym"
        ps = run([sys.executable, str(HERE / "run.py"), "--input", str(sym_dir / "symbols_case.json"),
                  "--out", str(out_sym)])
        assert ps.returncode == 0, ps.stdout + ps.stderr
        rs = json.loads((out_sym / "result.json").read_text(encoding="utf-8"))
        assert rs["status"] == "ok", rs
        assert rs["label_audit"]["applied"] == 6
        assert rs["issues_summary"]["overflow"] == 0
        assert rs["issues_summary"]["fidelity_failed"] == 0
        ls = json.loads((out_sym / "labels.json").read_text(encoding="utf-8"))
        by_id = {c["id"]: c for c in ls["corrections"]}
        t1 = by_id["t1"]
        assert t1["after"].startswith("ΔT = −20 °C, α/β, 10 μm")
        assert t1["lines"][0] == "ΔT = −20 °C, α/β, 10 μm"
        assert t1["symbols_after"]["minus_sign"] >= 2
        assert t1["symbols_after"]["greek"] >= 6
        assert t1["text_fidelity"] and t1["symbols_preserved"]
        t2 = by_id["t2"]
        assert t2["wrap_count"] >= 3, t2
        assert t2["line_roles"].count("secondary") >= 2, t2["line_roles"]
        assert t2["container"] is not None
        assert all(t2["bbox"][0] >= t2["container"][0] and t2["bbox"][2] <= t2["container"][2]
                   for _ in [0]), (t2["bbox"], t2["container"])
        t5 = by_id["t5"]
        assert t5["moved_y"] < 0 and t5["bbox"][3] <= 460.5, t5
        sym_svg = (out_sym / "figure.svg").read_text(encoding="utf-8")
        assert "^{" not in sym_svg and "_{" not in sym_svg, "markup leaked as literal text"
        sym_doc = fk.SVGDocument(out_sym / "figure.svg")
        t3el = sym_doc.get_element_by_id("t3")
        kids = list(t3el)
        assert "".join(kids[0].itertext()) == "CO"
        assert "".join(kids[1].itertext()).startswith("2")
        assert kids[1].get("baseline-shift") == "sub"
        assert kids[1].get("x") is None, "inline subscript must not reset x"
        vs = validate(sym_dir / "symbols_case.json", out_sym)
        assert vs.returncode == 0, vs.stdout + vs.stderr

        # ---------------- tamper check ----------------
        bad = tmp / "tampered"
        shutil.copytree(out_sym, bad)
        tampered = (bad / "figure.svg").read_text(encoding="utf-8").replace(
            "60,320 180,260 300,280 420,190 540,210 680,120",
            "60,320 180,260 300,274 420,190 540,210 680,120")
        (bad / "figure.svg").write_text(tampered, encoding="utf-8")
        vt = validate(sym_dir / "symbols_case.json", bad)
        assert vt.returncode != 0, "validator accepted changed non-text geometry"

        # ---------------- raster fallback (optional on PIL availability) ----------------
        rcase = make_raster_case(tmp)
        if rcase is not None:
            out_r = tmp / "out_raster"
            pr = run([sys.executable, str(HERE / "run.py"), "--input", str(rcase), "--out", str(out_r)])
            assert pr.returncode == 0, pr.stdout + pr.stderr
            rr = json.loads((out_r / "result.json").read_text(encoding="utf-8"))
            assert rr["status"] in ("ok", "partial"), rr
            assert rr["label_audit"]["applied"] == 2
            lr = json.loads((out_r / "labels.json").read_text(encoding="utf-8"))
            assert lr.get("mode") == "raster"
            assert all(c["text_fidelity"] for c in lr["corrections"] if c["status"] == "applied")
            vr = validate(rcase, out_r)
            assert vr.returncode == 0, vr.stdout + vr.stderr

        print("SELF-TEST PASS")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
