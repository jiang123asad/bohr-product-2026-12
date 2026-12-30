#!/usr/bin/env python3
"""Synthetic end-to-end self-test for the S05 curve-redraw package.

All fixtures are generated at run time (no binary files in the package).
Covers the legacy case.json workflow and the platform runtime contract
``digitize.py <image> <meta.json> <output_dir>`` with nested metadata,
log y axis, height-fraction y axis and sidecar meta auto-discovery.
"""
from __future__ import annotations

import csv
import json
import math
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


def make_log_plot(path, box=(90, 50, 590, 430)):
    """One red line, x linear 0..4, y log10 1..1000, y=10**(0.3+0.55x)."""
    w, h = 680, 480
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)

    def px(x):
        return box[0] + (x / 4.0) * (box[2] - box[0])

    def py(y):
        return box[3] - (math.log10(y) / 3.0) * (box[3] - box[1])

    d.rectangle(box, outline="black", width=2)
    last = None
    for i in range(201):
        x = 4.0 * i / 200.0
        y = 10 ** (0.3 + 0.55 * x)
        cur = (px(x), py(y))
        if last is not None:
            d.line([last, cur], fill=(214, 39, 40), width=3)
        last = cur
    im.save(path)


def make_ratio_plot(path, box=(80, 40, 560, 340)):
    """One blue line, x 0..5, y = fraction of plot-box height (0.1..0.85)."""
    w, h = 600, 400
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)

    def px(x):
        return box[0] + (x / 5.0) * (box[2] - box[0])

    def py(frac):
        return box[3] - frac * (box[3] - box[1])

    d.rectangle(box, outline="black", width=2)
    last = None
    for i in range(101):
        x = 5.0 * i / 100.0
        frac = 0.1 + 0.15 * x
        cur = (px(x), py(frac))
        if last is not None:
            d.line([last, cur], fill=(31, 119, 180), width=3)
        last = cur
    im.save(path)


def make_tick_plot(path):
    """Frame with outward tick marks; xlim=(-0.5,10.5), ylim=(-5,105), y=10+8x."""
    w, h = 700, 440
    box = (90, 50, 620, 380)
    xlim, ylim = (-0.5, 10.5), (-5, 105)
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)

    def px(x):
        return box[0] + (x - xlim[0]) / (xlim[1] - xlim[0]) * (box[2] - box[0])

    def py(y):
        return box[3] - (y - ylim[0]) / (ylim[1] - ylim[0]) * (box[3] - box[1])

    d.rectangle(box, outline="black", width=2)
    for xv in [0, 2, 4, 6, 8, 10]:
        x = px(xv)
        d.line([(x, box[3]), (x, box[3] + 6)], fill="black", width=2)
    for yv in [0, 20, 40, 60, 80, 100]:
        y = py(yv)
        d.line([(box[0], y), (box[0] - 6, y)], fill="black", width=2)
    last = None
    for i in range(201):
        x = 10.0 * i / 200.0
        y = 10.0 + 8.0 * x
        cur = (px(x), py(y))
        if last is not None:
            d.line([last, cur], fill=(31, 119, 180), width=3)
        last = cur
    im.save(path)


def make_legend_plot(path):
    """Two crossing lines plus same-colour legend swatches that overlap the line x-range."""
    w, h = 600, 400
    box = (60, 40, 540, 340)
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)

    def px(x):
        return box[0] + (x / 10.0) * (box[2] - box[0])

    def py(y):
        return box[3] - (y / 10.0) * (box[3] - box[1])

    d.rectangle(box, outline="black", width=2)
    blue, orange = (31, 119, 180), (255, 127, 14)
    last_b = last_o = None
    for i in range(301):
        x = 10.0 * i / 300.0
        cb = (px(x), py(2.0 + 0.5 * x))
        co = (px(x), py(8.0 - 0.3 * x))
        if last_b is not None:
            d.line([last_b, cb], fill=blue, width=3)
            d.line([last_o, co], fill=orange, width=3)
        last_b, last_o = cb, co
    # legend swatches in the upper-right, overlapping the lines' x-range
    lx0, lx1 = px(8.0), px(8.6)
    for col, yv in [(blue, 9.4), (orange, 8.7)]:
        yy = py(yv)
        d.line([(lx0, yy), (lx1, yy)], fill=col, width=3)
    im.save(path)


def make_corner_tick_bars(path):
    """Bars with a y tick exactly on the bottom frame (corner tick, as matplotlib does)."""
    w, h = 700, 460
    box = (100, 60, 620, 420)
    xlim, ylim = (0.47, 5.53), (0.0, 68.25)

    def px(x):
        return box[0] + (x - xlim[0]) / (xlim[1] - xlim[0]) * (box[2] - box[0])

    def py(y):
        return box[3] - (y - ylim[0]) / (ylim[1] - ylim[0]) * (box[3] - box[1])

    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    for x, val in [(1, 20), (2, 35), (3, 50), (4, 40), (5, 65)]:
        d.rectangle([px(x - 0.3), py(val), px(x + 0.3), box[3]], fill=(255, 127, 14))
    # axes drawn on top of the bars (as matplotlib does)
    d.rectangle(box, outline="black", width=2)
    for xv in [1, 2, 3, 4, 5]:
        x = px(xv)
        d.line([(x, box[3]), (x, box[3] + 7)], fill="black", width=2)
    for yv in [0, 10, 20, 30, 40, 50, 60]:
        y = py(yv)
        d.line([(box[0], y), (box[0] - 7, y)], fill="black", width=2)
    im.save(path)


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")


def _rounded_series(path, kind=None, series=None):
    rows = list(csv.DictReader(Path(path).open(encoding="utf-8")))
    if kind:
        rows = [r for r in rows if r["kind"] == kind]
    if series:
        rows = [r for r in rows if r["series"] == series]
    return rows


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
        # platform-required data.csv
        with (out / "data.csv").open(encoding="utf-8", newline="") as fh:
            rd = list(csv.reader(fh))
        assert rd[0] == ["series", "x", "y"], rd[0]
        assert len(rd) - 1 == report["points"]
        assert len(rd) - 1 == len(rows)
        import figurekit as fk
        text = " ".join(t["text"] for t in fk.SVGDocument(out / "figure.svg").texts())
        for s in ("Trace", "Bars", "Points", "Time (s)", "Response (a.u.)"):
            assert s in text, s
        pi = fk.png_info(out / "figure.png")
        assert abs(pi["width"] - 120 / 25.4 * 300) <= 2
        assert (out / "overlay.png").is_file()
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

        # ------------------------------------------------------------------
        # NEW: platform runtime contract digitize.py <image> <meta.json> <out>
        # nested meta schema: plot_area_px dict, x_axis/y_axis objects, ticks_px
        # ------------------------------------------------------------------
        meta_demo = json.loads((PKG / "examples" / "meta.json").read_text(encoding="utf-8"))
        (tmp / "meta_demo.json").write_text(json.dumps(meta_demo, ensure_ascii=False),
                                            encoding="utf-8")
        out5 = tmp / "out5"
        p5 = run([sys.executable, str(PKG / "digitize.py"), str(tmp / "plot.png"),
                  str(tmp / "meta_demo.json"), str(out5)])
        assert p5.returncode == 0, p5.stdout + p5.stderr
        r5 = json.loads((out5 / "result.json").read_text(encoding="utf-8"))
        rep5 = json.loads((out5 / "digitization_report.json").read_text(encoding="utf-8"))
        assert r5["status"] == "ok", r5
        assert r5["case_id"] == "SYNTHETIC-S05-META-001", r5["case_id"]
        assert r5["output_contract"] == meta_demo["output_contract"]
        assert r5["contract_compliance"]["unmapped"] == [], r5["contract_compliance"]
        with (out5 / "data.csv").open(encoding="utf-8", newline="") as fh:
            d5 = list(csv.reader(fh))
        assert d5[0] == ["series", "x", "y"], d5[0]
        assert len(d5) - 1 == rep5["points"]
        names = {row[0] for row in d5[1:]}
        assert names == {"Trace", "Bars", "Points"}, names
        bars5 = sorted((round(float(r[1]), 1), round(float(r[2]), 1))
                       for r in d5[1:] if r[0] == "Bars")
        assert bars5 == [(1.0, 20.0), (3.0, 35.0), (5.0, 50.0), (7.0, 40.0), (9.0, 65.0)], bars5
        assert rep5["ground_truth"]["rmse_y"] < 0.3, rep5["ground_truth"]
        assert rep5["calibration"]["x"]["lim_source"] == "meta_limits+tick_anchors"
        svg_text5 = " ".join(t["text"] for t in fk.SVGDocument(out5 / "figure.svg").texts())
        for s in ("Time (s)", "Response (a.u.)", "Trace", "Bars", "Points", "0", "10", "100"):
            assert s in svg_text5, (s, svg_text5)
        assert rep5["fit_metrics_global"]["backprojection_max_dev_px"] < 1e-3
        assert rep5["fit_metrics"]["Trace"]["pixel_recall"] > 0.95
        assert rep5["fit_metrics"]["Bars"]["fill_iou_mean"] > 0.9
        assert rep5["fit_metrics"]["Points"]["centroid_containment_mean"] > 0.9
        assert "<image" not in (out5 / "figure.svg").read_text(encoding="utf-8")
        v5 = run([sys.executable, str(HERE / "validate.py"), "--input",
                  str(tmp / "meta_demo.json"), "--result", str(out5 / "result.json"),
                  "--report", str(out5 / "validation.json")])
        assert v5.returncode == 0, v5.stdout + v5.stderr

        # ------------------------------------------------------------------
        # NEW: log y axis
        # ------------------------------------------------------------------
        make_log_plot(tmp / "log.png")
        meta_log = {
            "case_id": "SYNTHETIC-S05-LOG-001",
            "plot_box_px": [90, 50, 590, 430],
            "x_axis": {"label": "Time (h)", "type": "linear", "range": [0, 4],
                       "ticks": [0, 1, 2, 3, 4]},
            "y_axis": {"label": "Rate (a.u.)", "type": "log", "range": [1, 1000],
                       "ticks": [1, 10, 100, 1000]},
            "series": [{"name": "Rate", "color": "#d62728", "type": "line"}],
        }
        (tmp / "meta_log.json").write_text(json.dumps(meta_log), encoding="utf-8")
        out6 = tmp / "out6"
        p6 = run([sys.executable, str(PKG / "digitize.py"), str(tmp / "log.png"),
                  str(tmp / "meta_log.json"), str(out6)])
        assert p6.returncode == 0, p6.stdout + p6.stderr
        r6 = json.loads((out6 / "result.json").read_text(encoding="utf-8"))
        rep6 = json.loads((out6 / "digitization_report.json").read_text(encoding="utf-8"))
        assert r6["status"] == "ok", r6
        assert rep6["yscale"] == "log" and rep6["y_axis_mode"] == "log"
        log_rows = list(csv.DictReader((out6 / "data.csv").open(encoding="utf-8")))
        assert len(log_rows) > 300
        max_rel = 0.0
        for row in log_rows:
            xv, yv = float(row["x"]), float(row["y"])
            truth = 10 ** (0.3 + 0.55 * xv)
            max_rel = max(max_rel, abs(yv - truth) / truth)
        assert max_rel < 0.02, max_rel
        svg6 = " ".join(t["text"] for t in fk.SVGDocument(out6 / "figure.svg").texts())
        for s in ("Time (h)", "Rate (a.u.)", "1", "10", "100", "1000", "Rate"):
            assert s in svg6, (s, svg6)
        v6 = run([sys.executable, str(HERE / "validate.py"), "--input",
                  str(tmp / "meta_log.json"), "--result", str(out6 / "result.json"),
                  "--report", str(out6 / "validation.json")])
        assert v6.returncode == 0, v6.stdout + v6.stderr

        # ------------------------------------------------------------------
        # NEW: y axis as fraction of plot-box height
        # ------------------------------------------------------------------
        make_ratio_plot(tmp / "ratio.png")
        meta_ratio = {
            "case_id": "SYNTHETIC-S05-RATIO-001",
            "plot_area_px": {"x0": 80, "y0": 40, "x1": 560, "y1": 340},
            "x_axis": {"label": "Elution volume (mL)", "scale": "linear",
                       "range": [0, 5]},
            "y_axis": {"label": "Relative height", "type": "height_ratio"},
            "series": [{"name": "Profile", "color": "tab:blue", "chart_type": "line"}],
        }
        (tmp / "meta_ratio.json").write_text(json.dumps(meta_ratio), encoding="utf-8")
        out7 = tmp / "out7"
        p7 = run([sys.executable, str(PKG / "digitize.py"), str(tmp / "ratio.png"),
                  str(tmp / "meta_ratio.json"), str(out7)])
        assert p7.returncode == 0, p7.stdout + p7.stderr
        r7 = json.loads((out7 / "result.json").read_text(encoding="utf-8"))
        rep7 = json.loads((out7 / "digitization_report.json").read_text(encoding="utf-8"))
        assert r7["status"] == "ok", r7
        assert rep7["y_axis_mode"] == "height_ratio"
        assert rep7["yscale"] == "linear" and rep7["ylim"] == [0.0, 1.0], rep7["ylim"]
        ratio_rows = list(csv.DictReader((out7 / "data.csv").open(encoding="utf-8")))
        max_err = 0.0
        for row in ratio_rows:
            xv, yv = float(row["x"]), float(row["y"])
            truth = 0.1 + 0.15 * xv
            max_err = max(max_err, abs(yv - truth))
        assert max_err < 0.01, max_err
        v7 = run([sys.executable, str(HERE / "validate.py"), "--input",
                  str(tmp / "meta_ratio.json"), "--result", str(out7 / "result.json"),
                  "--report", str(out7 / "validation.json")])
        assert v7.returncode == 0, v7.stdout + v7.stderr

        # ------------------------------------------------------------------
        # NEW: two-argument invocation, meta.json auto-discovered beside image
        # ------------------------------------------------------------------
        side = tmp / "side"
        side.mkdir()
        shutil.copy(tmp / "plot.png", side / "plot.png")
        shutil.copy(tmp / "meta_demo.json", side / "meta.json")
        out8 = tmp / "out8"
        p8 = run([sys.executable, str(PKG / "digitize.py"), str(side / "plot.png"), str(out8)])
        assert p8.returncode == 0, p8.stdout + p8.stderr
        r8 = json.loads((out8 / "result.json").read_text(encoding="utf-8"))
        assert r8["status"] == "ok" and (out8 / "data.csv").is_file(), r8["status"]
        assert r8["case_id"] == "SYNTHETIC-S05-META-001"

        # ------------------------------------------------------------------
        # NEW: no plot box / no limits, ticks only -> tick marks on the frame
        # ------------------------------------------------------------------
        make_tick_plot(tmp / "ticks.png")
        meta_ticks = {
            "case_id": "SYNTHETIC-S05-TICKS-001",
            "x_axis": {"label": "X (mm)", "type": "linear",
                       "ticks": [0, 2, 4, 6, 8, 10]},
            "y_axis": {"label": "Y (a.u.)", "type": "linear",
                       "ticks": [0, 20, 40, 60, 80, 100]},
            "series": [{"name": "Line", "color": "#1f77b4", "type": "line"}],
        }
        (tmp / "meta_ticks.json").write_text(json.dumps(meta_ticks), encoding="utf-8")
        out9 = tmp / "out9"
        p9 = run([sys.executable, str(PKG / "digitize.py"), str(tmp / "ticks.png"),
                  str(tmp / "meta_ticks.json"), str(out9)])
        assert p9.returncode == 0, p9.stdout + p9.stderr
        r9 = json.loads((out9 / "result.json").read_text(encoding="utf-8"))
        rep9 = json.loads((out9 / "digitization_report.json").read_text(encoding="utf-8"))
        assert r9["status"] == "ok", r9
        assert rep9["plot_box_source"] == "auto frame"
        assert rep9["xlim_source"] == "image_tick_marks", rep9["xlim_source"]
        assert rep9["ylim_source"] == "image_tick_marks", rep9["ylim_source"]
        assert abs(rep9["xlim"][0] + 0.5) < 0.05 and abs(rep9["xlim"][1] - 10.5) < 0.05, rep9["xlim"]
        assert abs(rep9["ylim"][0] + 5) < 0.5 and abs(rep9["ylim"][1] - 105) < 0.5, rep9["ylim"]
        tick_rows = list(csv.DictReader((out9 / "data.csv").open(encoding="utf-8")))
        tick_err = max(abs(float(row["y"]) - (10.0 + 8.0 * float(row["x"]))) for row in tick_rows)
        assert tick_err < 0.6, tick_err
        v9 = run([sys.executable, str(HERE / "validate.py"), "--input",
                  str(tmp / "meta_ticks.json"), "--result", str(out9 / "result.json"),
                  "--report", str(out9 / "validation.json")])
        assert v9.returncode == 0, v9.stdout + v9.stderr

        # ------------------------------------------------------------------
        # NEW: crossing lines + legend swatches overlapping the curve x-range
        # ------------------------------------------------------------------
        make_legend_plot(tmp / "legend.png")
        meta_legend = {
            "case_id": "SYNTHETIC-S05-LEGEND-001",
            "plot_box_px": [60, 40, 540, 340],
            "xlim": [0, 10], "ylim": [0, 10],
            "x_axis": {"label": "x", "type": "linear"},
            "y_axis": {"label": "y", "type": "linear"},
            "series": [
                {"name": "Blue", "color": "#1f77b4", "type": "line"},
                {"name": "Orange", "color": "#ff7f0e", "type": "line"},
            ],
        }
        (tmp / "meta_legend.json").write_text(json.dumps(meta_legend), encoding="utf-8")
        out10 = tmp / "out10"
        p10 = run([sys.executable, str(PKG / "digitize.py"), str(tmp / "legend.png"),
                   str(tmp / "meta_legend.json"), str(out10)])
        assert p10.returncode == 0, p10.stdout + p10.stderr
        r10 = json.loads((out10 / "result.json").read_text(encoding="utf-8"))
        rep10 = json.loads((out10 / "digitization_report.json").read_text(encoding="utf-8"))
        assert r10["status"] == "ok", r10
        rows10 = list(csv.DictReader((out10 / "data.csv").open(encoding="utf-8")))
        blue_rows = [row for row in rows10 if row["series"] == "Blue"]
        orange_rows = [row for row in rows10 if row["series"] == "Orange"]
        assert blue_rows and orange_rows, r10
        err_b = max(abs(float(row["y"]) - (2.0 + 0.5 * float(row["x"]))) for row in blue_rows)
        err_o = max(abs(float(row["y"]) - (8.0 - 0.3 * float(row["x"]))) for row in orange_rows)
        assert err_b < 0.12 and err_o < 0.12, (err_b, err_o)
        segs10 = {s["name"]: s["segments"] for s in rep10["series"]}
        assert segs10.get("Blue") == 1 and segs10.get("Orange") == 1, segs10
        notes10 = " ".join(r10["uncertainty"])
        assert "legend-like" in notes10, r10["uncertainty"]
        assert rep10["fit_metrics"]["Blue"]["pixel_recall"] > 0.95, rep10["fit_metrics"]
        v10 = run([sys.executable, str(HERE / "validate.py"), "--input",
                   str(tmp / "meta_legend.json"), "--result", str(out10 / "result.json"),
                   "--report", str(out10 / "validation.json")])
        assert v10.returncode == 0, v10.stdout + v10.stderr

        # ------------------------------------------------------------------
        # NEW: bar chart with a y tick on the bottom frame corner
        # ------------------------------------------------------------------
        make_corner_tick_bars(tmp / "corner_bars.png")
        meta_bars = {
            "case_id": "SYNTHETIC-S05-CORNER-TICK-BARS-001",
            "x_axis": {"label": "Category", "type": "linear",
                       "ticks": [1, 2, 3, 4, 5]},
            "y_axis": {"label": "Score", "type": "linear",
                       "ticks": [0, 10, 20, 30, 40, 50, 60]},
            "series": [{"name": "Bars", "color": "#ff7f0e", "type": "bar"}],
        }
        (tmp / "meta_bars.json").write_text(json.dumps(meta_bars), encoding="utf-8")
        out11 = tmp / "out11"
        p11 = run([sys.executable, str(PKG / "digitize.py"), str(tmp / "corner_bars.png"),
                   str(tmp / "meta_bars.json"), str(out11)])
        assert p11.returncode == 0, p11.stdout + p11.stderr
        rep11 = json.loads((out11 / "digitization_report.json").read_text(encoding="utf-8"))
        r11 = json.loads((out11 / "result.json").read_text(encoding="utf-8"))
        assert r11["status"] == "ok", r11
        assert rep11["ylim_source"] == "image_tick_marks", rep11["ylim_source"]
        assert rep11["xlim_source"] == "image_tick_marks", rep11["xlim_source"]
        rows11 = list(csv.DictReader((out11 / "data.csv").open(encoding="utf-8")))
        assert len(rows11) == 5, rows11
        truth11 = [20.0, 35.0, 50.0, 40.0, 65.0]
        bar_err = max(abs(float(row["y"]) - truth11[i]) for i, row in enumerate(rows11))
        assert bar_err < 0.5, (bar_err, rows11)
        v11 = run([sys.executable, str(HERE / "validate.py"), "--input",
                   str(tmp / "meta_bars.json"), "--result", str(out11 / "result.json"),
                   "--report", str(out11 / "validation.json")])
        assert v11.returncode == 0, v11.stdout + v11.stderr

        print("SELF-TEST PASS")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
