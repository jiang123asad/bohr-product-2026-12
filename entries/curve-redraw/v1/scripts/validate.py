#!/usr/bin/env python3
"""Independent validator for the S05 curve-redraw package.

Checks the platform-required outputs (data.csv with fixed header ``series,x,y``
and figure.svg) as well as the richer digitized.csv / report.  Structural
errors cause exit code 1.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import figurekit as fk  # noqa: E402


def _in_lim(v, lim, scale):
    if not lim or len(lim) < 2:
        return True
    lo, hi = min(float(lim[0]), float(lim[1])), max(float(lim[0]), float(lim[1]))
    if str(scale).startswith("log"):
        return v > 0 and lo * (1 - 1e-4) <= v <= hi * (1 + 1e-4)
    span = max(abs(hi - lo), 1e-12)
    return (lo - 1e-4 * span) <= v <= (hi + 1e-4 * span)


def _expected_xy(report, px, py):
    cal = report.get("calibration") or {}
    xf = (cal.get("x") or {}).get("fit")
    yf = (cal.get("y") or {}).get("fit")
    if xf and yf and xf.get("a") is not None and yf.get("a") is not None:
        xt = xf["a"] * px + xf["b"]
        yt = yf["a"] * py + yf["b"]
        ex = 10 ** xt if xf.get("unit") == "log10" else xt
        ey = 10 ** yt if yf.get("unit") == "log10" else yt
        return ex, ey
    box = report.get("plot_box_px") or []
    xlim, ylim = report.get("xlim"), report.get("ylim")
    if len(box) == 4 and xlim and ylim:
        x0, y0, x1, y1 = box
        fx = (px - x0) / (x1 - x0)
        fy = (y1 - py) / (y1 - y0)
        if str(report.get("xscale", "linear")).startswith("log"):
            ex = 10 ** (math.log10(xlim[0]) + fx * (math.log10(xlim[1]) - math.log10(xlim[0])))
        else:
            ex = xlim[0] + fx * (xlim[1] - xlim[0])
        if str(report.get("yscale", "linear")).startswith("log"):
            ey = 10 ** (math.log10(ylim[0]) + fy * (math.log10(ylim[1]) - math.log10(ylim[0])))
        else:
            ey = ylim[0] + fy * (ylim[1] - ylim[0])
        return ex, ey
    return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--result", default=None)
    ap.add_argument("--report", default=None)
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    out = os.path.abspath(args.out) if args.out else None
    result_path = args.result or (os.path.join(out, "result.json") if out else "/app/output/result.json")
    report_path = args.report or (os.path.join(out, "validation.json") if out else "/app/output/validation.json")
    out = os.path.dirname(os.path.abspath(result_path))

    case = fk.load_case(args.input)
    result = fk.read_json(result_path, {}) or {}
    report = fk.read_json(os.path.join(out, "digitization_report.json"), {}) or {}
    val = fk.Validation()
    val.check("result-present", bool(result), "result.json missing")

    expected_id = fk.case_id_of(case)
    res_id = str(result.get("case_id") or "")
    if expected_id in ("unknown-case", ""):
        val.check("case-id", bool(res_id) and res_id == str(report.get("case_id") or ""),
                  f"meta has no case_id; result {res_id!r} vs report {report.get('case_id')!r}")
    else:
        val.check("case-id", res_id == expected_id, f"{res_id} != {expected_id}")
    val.check("status", result.get("status") in ("ok", "partial", "empty", "error"),
              str(result.get("status")))
    contract = fk.contract_copy(case)
    if contract is not None:
        val.check("contract-preserved", result.get("output_contract") == contract,
                  "output_contract not verbatim")
    for a in result.get("artifacts") or []:
        p = os.path.join(out, a.get("path", ""))
        val.check(f"artifact:{a.get('path')}", os.path.isfile(p), "missing")
        if os.path.isfile(p):
            val.check(f"hash:{os.path.basename(p)}", fk.sha256(p) == a.get("sha256"), "sha mismatch")

    val.check("report-present", bool(report), "digitization_report.json missing")
    box = report.get("plot_box_px") or []
    val.check("box", len(box) == 4 and box[2] > box[0] and box[3] > box[1], str(box))
    xlim, ylim = report.get("xlim"), report.get("ylim")
    val.check("limits", bool(xlim and ylim and xlim[1] > xlim[0] and ylim[1] > ylim[0]), "bad limits")
    xscale = report.get("xscale", "linear")
    yscale = report.get("yscale", "linear")
    series = report.get("series") or []
    series_names = [str(s.get("name")) for s in series if s.get("name") is not None]
    val.check("series", len(series) >= 1, "no series")
    for s in series:
        val.check(f"points:{s.get('name')}", s.get("points", 0) >= 1, "no points")
        val.check(f"uncertainty:{s.get('name')}",
                  (s.get("uncertainty") or {}).get("x", 0) > 0 and
                  (s.get("uncertainty") or {}).get("y", 0) > 0, "zero uncertainty")

    # ---- platform-required data.csv: fixed header series,x,y ----
    data_path = os.path.join(out, "data.csv")
    if os.path.isfile(data_path):
        with open(data_path, newline="", encoding="utf-8") as fh:
            reader = csv.reader(fh)
            try:
                header = next(reader)
            except StopIteration:
                header = []
            drows = [r for r in reader if any(str(c).strip() for c in r)]
        val.check("data-csv-header", [h.strip() for h in header] == ["series", "x", "y"],
                  f"header={header}")
        val.check("data-csv-rows", len(drows) == report.get("points"),
                  f"{len(drows)} vs {report.get('points')}")
        bad = 0
        out_of_range = 0
        unknown = 0
        seen_series = set()
        for r in drows:
            if len(r) != 3:
                bad += 1
                continue
            try:
                xv, yv = float(r[1]), float(r[2])
            except Exception:  # noqa: BLE001
                bad += 1
                continue
            if not (math.isfinite(xv) and math.isfinite(yv)):
                bad += 1
                continue
            if series_names and r[0] not in series_names:
                unknown += 1
            seen_series.add(r[0])
            if not (_in_lim(xv, xlim, xscale) and _in_lim(yv, ylim, yscale)):
                out_of_range += 1
        val.check("data-csv-numeric", bad == 0, f"{bad} non-numeric/non-finite rows")
        val.check("data-csv-series-names", unknown == 0, f"{unknown} rows with unknown series")
        val.check("data-csv-within-limits", out_of_range == 0,
                  f"{out_of_range} rows outside xlim/ylim")
        if len(series) >= 1:
            val.check("data-csv-all-series", seen_series == set(series_names),
                      f"{sorted(seen_series)} vs {sorted(series_names)}")
    else:
        val.check("data-csv-present", False, "data.csv missing")

    # ---- rich digitized.csv with pixel positions ----
    rows = []
    csv_path = os.path.join(out, "digitized.csv")
    if os.path.isfile(csv_path):
        with open(csv_path, newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        val.check("csv-rows", len(rows) == report.get("points"),
                  f"{len(rows)} vs {report.get('points')}")
        max_dev = {}
        bad_rows = 0
        for r in rows:
            try:
                x, y = float(r["x"]), float(r["y"])
                px, py = float(r["x_px"]), float(r["y_px"])
            except Exception:  # noqa: BLE001
                bad_rows += 1
                continue
            if not all(math.isfinite(v) for v in (x, y, px, py)):
                bad_rows += 1
                continue
            exp = _expected_xy(report, px, py)
            if exp is None:
                continue
            ex, ey = exp
            tol_x = max(abs(xlim[1] - xlim[0]) * 1e-5, 1e-9)
            tol_y = max(abs(ylim[1] - ylim[0]) * 1e-5, 1e-9)
            dx = abs(ex - x) / tol_x
            dy = abs(ey - y) / tol_y
            max_dev["x"] = max(max_dev.get("x", 0.0), dx)
            max_dev["y"] = max(max_dev.get("y", 0.0), dy)
        val.check("csv-numeric-finite", bad_rows == 0, f"{bad_rows} bad rows")
        val.check("calibration-backprojection",
                  max_dev.get("x", 0.0) <= 1.0 and max_dev.get("y", 0.0) <= 1.0,
                  f"max deviation in tolerance units: {max_dev}")
    else:
        val.check("csv-present", False, "digitized.csv missing")

    # ---- SVG: editable text, vector data objects, no embedded raster ----
    svg = os.path.join(out, "figure.svg")
    if os.path.isfile(svg):
        try:
            doc = fk.SVGDocument(svg)
            raw = doc.raw.lower()
            text = " ".join(t["text"] for t in doc.texts())
            for s in series:
                val.check(f"legend:{s['name']}", s["name"] in text, "series label missing")
                if s.get("color"):
                    val.check(f"color:{s['name']}", str(s["color"]).lower() in raw,
                              f"colour {s['color']} not found in SVG")
            val.check("svg-size", abs(doc.size["mm_w"] - report.get("figure_width_mm", 120)) < 1,
                      f"{doc.size['mm_w']}")
            geo = [e for e in doc.root.iter()
                   if fk.local_name(e.tag) in ("path", "line", "rect", "polyline", "polygon", "circle")]
            val.check("vector-paths", len(geo) >= 1, "no vector geometry")
            images = [e for e in doc.root.iter() if fk.local_name(e.tag) == "image"]
            val.check("svg-no-embedded-raster",
                      len(images) == 0 and "data:image" not in raw,
                      f"{len(images)} <image> elements")
            texts = doc.texts()
            val.check("svg-editable-text", len(texts) >= 2, f"{len(texts)} <text> elements")
            for key in ("xlabel", "ylabel", "title"):
                lab = report.get(key)
                if lab:
                    val.check(f"svg-label:{key}", str(lab) in text, f"{lab!r} missing from SVG text")
            for key in ("x_tick_labels_applied", "y_tick_labels_applied"):
                labs = report.get(key) or []
                for lab in labs:
                    val.check(f"svg-tick:{lab}", str(lab) in text, f"tick {lab!r} missing")
        except Exception as exc:  # noqa: BLE001
            val.check("svg-parse", False, str(exc))
    else:
        val.check("svg-present", False, "figure.svg missing")

    png = os.path.join(out, "figure.png")
    if os.path.isfile(png):
        pi = fk.png_info(png)
        val.check("png-readable", "error" not in pi, pi.get("error", ""))
        val.check("png-nonblank", pi.get("nonwhite_fraction", 0) > 0.005, "blank")
        expected = report.get("figure_width_mm", 120) / 25.4 * report.get("dpi", 300)
        val.check("png-width", abs(pi["width"] - expected) <= 2, f"{pi['width']} vs {expected:.1f}")
    else:
        val.check("png-present", False, "figure.png missing")

    overlay = os.path.join(out, "overlay.png")
    if os.path.isfile(overlay):
        oi = fk.png_info(overlay)
        val.warn("overlay-readable", "error" not in oi, oi.get("error", ""))
        val.warn("overlay-nonblank", oi.get("nonwhite_fraction", 0) > 0.01, "overlay blank")

    val.check("result-validation", bool((result.get("validation") or {}).get("ok")),
              "result.validation.ok false")
    rep = val.as_dict()
    fk.write_json(report_path, rep)
    print(json.dumps({"ok": rep["ok"], "errors": len(rep["errors"]),
                      "warnings": len(rep["warnings"])}, ensure_ascii=False))
    for e in rep["errors"]:
        print("ERROR:", e)
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
