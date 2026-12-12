#!/usr/bin/env python3
"""Independent validator for the S05 digitization package."""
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


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--report", default="/app/output/validation.json")
    args = ap.parse_args(argv)
    out = os.path.dirname(os.path.abspath(args.result))
    case = fk.load_case(args.input)
    result = fk.read_json(args.result, {}) or {}
    report = fk.read_json(os.path.join(out, "digitization_report.json"), {}) or {}
    val = fk.Validation()
    val.check("result-present", bool(result), "result.json missing")
    val.check("case-id", str(result.get("case_id")) == fk.case_id_of(case),
              f"{result.get('case_id')} != {fk.case_id_of(case)}")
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
    series = report.get("series") or []
    val.check("series", len(series) >= 1, "no series")
    for s in series:
        val.check(f"points:{s.get('name')}", s.get("points", 0) >= 1, "no points")
        val.check(f"uncertainty:{s.get('name')}",
                  (s.get("uncertainty") or {}).get("x", 0) > 0 and
                  (s.get("uncertainty") or {}).get("y", 0) > 0, "zero uncertainty")
    rows = []
    csv_path = os.path.join(out, "digitized.csv")
    if os.path.isfile(csv_path):
        with open(csv_path, newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        val.check("csv-rows", len(rows) == report.get("points"), f"{len(rows)} vs {report.get('points')}")
        for r in rows[:50]:
            try:
                x, y = float(r["x"]), float(r["y"])
                px, py = float(r["x_px"]), float(r["y_px"])
            except Exception:  # noqa: BLE001
                val.check("csv-numeric", False, str(r))
                continue
            if not all(math.isfinite(v) for v in (x, y, px, py)):
                val.check("csv-finite", False, str(r))
            # calibrate the pixel back to data coordinates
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
            tol_x = abs(xlim[1] - xlim[0]) * 1e-6 + 1e-9
            tol_y = abs(ylim[1] - ylim[0]) * 1e-6 + 1e-9
            val.check(f"calib-x:{r['series']}:{r['x']}", abs(ex - x) <= tol_x, f"{ex} vs {x}")
            val.check(f"calib-y:{r['series']}:{r['y']}", abs(ey - y) <= tol_y, f"{ey} vs {y}")
    else:
        val.check("csv-present", False, "digitized.csv missing")

    svg = os.path.join(out, "figure.svg")
    if os.path.isfile(svg):
        try:
            doc = fk.SVGDocument(svg)
            text = " ".join(t["text"] for t in doc.texts())
            for s in series:
                val.check(f"legend:{s['name']}", s["name"] in text, "series label missing")
            val.check("svg-size", abs(doc.size["mm_w"] - report.get("figure_width_mm", 120)) < 1,
                      f"{doc.size['mm_w']}")
            val.check("vector-paths", len([e for e in doc.root.iter()
                                           if fk.local_name(e.tag) in ("path", "line", "rect")]) >= 1,
                      "no vector geometry")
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
    val.check("result-validation", bool((result.get("validation") or {}).get("ok")),
              "result.validation.ok false")
    rep = val.as_dict()
    fk.write_json(args.report, rep)
    print(json.dumps({"ok": rep["ok"], "errors": len(rep["errors"]),
                      "warnings": len(rep["warnings"])}, ensure_ascii=False))
    for e in rep["errors"]:
        print("ERROR:", e)
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
