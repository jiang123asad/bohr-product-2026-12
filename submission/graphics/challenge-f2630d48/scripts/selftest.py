#!/usr/bin/env python3
"""Synthetic end-to-end self-test for the G04 package."""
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
    tmp = Path(tempfile.mkdtemp(prefix="g04-selftest-"))
    try:
        for name in ("case.json", "labels.svg"):
            shutil.copy(PKG / "examples" / name, tmp / name)
        out = tmp / "out"
        p = run([sys.executable, str(HERE / "run.py"), "--input", str(tmp / "case.json"),
                 "--out", str(out)])
        assert p.returncode == 0, p.stdout + p.stderr
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        assert result["status"] == "ok", result
        assert result["label_audit"]["applied"] == 3

        import figurekit as fk
        doc = fk.SVGDocument(out / "figure.svg")
        texts = " ".join(t["text"] for t in doc.texts())
        assert "温度 (°C)" in texts and "Temperature (°C)" in texts, texts
        assert "处理样品" in texts and "Treated sample" in texts
        assert "比例尺" in texts and "Scale bar 20 μm" in texts
        assert "Temperatrue" not in texts
        # non-text data untouched
        assert "80,300 180,240 280,260 380,180 480,200 580,120" in (out / "figure.svg").read_text(encoding="utf-8")
        labels = json.loads((out / "labels.json").read_text(encoding="utf-8"))
        assert all(c["status"] == "applied" for c in labels["corrections"])
        assert labels["font_report"]["chosen_families"]
        assert all(c["coverage_known"] for c in labels["corrections"])
        info = fk.png_info(out / "figure.png")
        assert info["width"] > 500 and info["nonwhite_fraction"] > 0.005

        v = run([sys.executable, str(HERE / "validate.py"), "--input", str(tmp / "case.json"),
                 "--result", str(out / "result.json"), "--report", str(out / "validation.json")])
        assert v.returncode == 0, v.stdout + v.stderr

        # English-only variant: no Chinese line may leak into the figure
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
        print("SELF-TEST PASS")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
