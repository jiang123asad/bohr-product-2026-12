#!/usr/bin/env python3
"""Synthetic end-to-end self-test for the S05 digitization package."""
from __future__ import annotations

import csv
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
PKG = HERE.parent


def make_plot(path, box=(80, 40, 560, 340), gap=None):
    w, h = 600, 400
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)

    def px(x):
        return box[0] + (x / 10) * (box[2] - box[0])

    def py(y):
        return box[3] - (y / 100) * (box[3] - box[1])

    d.rectangle(box, outline="black", width=2)
    for x, hgt in [(1, 20), (3, 35), (5, 50), (7, 40), (9, 65)]:
        d.rectangle([px(x) - 16, py(hgt), px(x) + 16, box[3]], fill=(255, 127, 14))
    for x in [0.5, 2.5, 4.5, 6.5, 8.5]:
        y = 10 + 2 * x
        d.ellipse([px(x) - 4, py(y) - 4, px(x) + 4, py(y) + 4], fill=(44, 160, 44))
    last = None
    for i in range(0, 101):
        x = i / 10
        cur = (px(x), py(70 + 2 * x))
        if gap and gap[0] <= x <= gap[1]:
            last = None
            continue
        if last is not None:
            d.line([last, cur], fill=(31, 119, 180), width=3)
        last = cur
    im.save(path)


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")


def main():
    tmp = Path(tempfile.mkdtemp(prefix="s05-selftest-"))
    try:
        for name in ("case.json", "config.json"):
            shutil.copy(PKG / "examples" / name, tmp / name)
        make_plot(tmp / "plot.png")
        with (tmp / "line_truth.csv").open("w", newline="", encoding="utf-8") as fh:
            wr = csv.writer(fh)
            wr.writerow(["x", "y"])
            for i in range(101):
                wr.writerow([i / 10, 70 + 2 * (i / 10)])
        out = tmp / "out"
        p = run([sys.executable, str(HERE / "run.py"), "--input", str(tmp / "case.json"),
                 "--out", str(out)])
        assert p.returncode == 0, p.stdout + p.stderr
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        report = json.loads((out / "digitization_report.json").read_text(encoding="utf-8"))
        assert result["status"] == "ok", result
        assert report["ground_truth"]["rmse_y"] < 0.3, report["ground_truth"]
        rows = list(csv.DictReader((out / "digitized.csv").open(encoding="utf-8")))
        bars = sorted((float(r["x"]), float(r["y"])) for r in rows if r["kind"] == "bar")
        assert [round(b[0], 1) for b in bars] == [1.0, 3.0, 5.0, 7.0, 9.0]
        assert [round(b[1], 1) for b in bars] == [20.0, 35.0, 50.0, 40.0, 65.0], bars
        pts = sorted((float(r["x"]), float(r["y"])) for r in rows if r["kind"] == "scatter")
        assert [round(p[0], 1) for p in pts] == [0.5, 2.5, 4.5, 6.5, 8.5]
        assert [round(p[1], 1) for p in pts] == [11.0, 15.0, 19.0, 23.0, 27.0], pts
        assert report["series"][0]["segments"] == 1
        import figurekit as fk
        text = " ".join(t["text"] for t in fk.SVGDocument(out / "figure.svg").texts())
        for s in ("Trace", "Bars", "Points", "Time (s)", "Response (a.u.)"):
            assert s in text, s
        pi = fk.png_info(out / "figure.png")
        assert abs(pi["width"] - 120 / 25.4 * 300) <= 2
        v = run([sys.executable, str(HERE / "validate.py"), "--input", str(tmp / "case.json"),
                 "--result", str(out / "result.json"), "--report", str(out / "validation.json")])
        assert v.returncode == 0, v.stdout + v.stderr

        # no configured plot box: auto-detect the frame, but mark the calibration as inferred
        cfg = json.loads((tmp / "config.json").read_text(encoding="utf-8"))
        cfg.pop("plot_box_px", None)
        (tmp / "auto.json").write_text(json.dumps(cfg), encoding="utf-8")
        out2 = tmp / "out2"
        p2 = run([sys.executable, str(HERE / "run.py"), str(tmp / "plot.png"),
                  str(tmp / "auto.json"), str(out2)])
        assert p2.returncode == 0, p2.stdout + p2.stderr
        r2 = json.loads((out2 / "result.json").read_text(encoding="utf-8"))
        rep2 = json.loads((out2 / "digitization_report.json").read_text(encoding="utf-8"))
        assert r2["status"] == "partial", r2["status"]
        assert rep2["plot_box_source"] == "auto frame", rep2["plot_box_source"]
        assert abs(rep2["plot_box_px"][0] - 80) < 8 and abs(rep2["plot_box_px"][3] - 340) < 8

        # a visible gap in a trace must be reported, not interpolated
        make_plot(tmp / "gap.png", gap=(4.6, 5.4))
        out3 = tmp / "out3"
        p3 = run([sys.executable, str(HERE / "run.py"), str(tmp / "gap.png"),
                  str(tmp / "config.json"), str(out3)])
        assert p3.returncode == 0, p3.stdout + p3.stderr
        rep3 = json.loads((out3 / "digitization_report.json").read_text(encoding="utf-8"))
        assert rep3["series"][0]["segments"] >= 2, rep3["series"][0]
        assert any("gap" in u for u in rep3["unresolved"])

        # missing calibration range: refuse rather than guess
        cfg.pop("xlim", None)
        (tmp / "nocal.json").write_text(json.dumps(cfg), encoding="utf-8")
        out4 = tmp / "out4"
        p4 = run([sys.executable, str(HERE / "run.py"), str(tmp / "plot.png"),
                  str(tmp / "nocal.json"), str(out4)])
        assert p4.returncode == 0, p4.stdout + p4.stderr
        r4 = json.loads((out4 / "result.json").read_text(encoding="utf-8"))
        assert r4["status"] == "error" and "xlim" in r4["missing"]
        print("SELF-TEST PASS")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())

