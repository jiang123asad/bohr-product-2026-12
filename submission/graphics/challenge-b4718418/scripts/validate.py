#!/usr/bin/env python3
"""Independent validator for the S03 fluorescence package."""
from __future__ import annotations

import argparse
import json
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
    report = fk.read_json(os.path.join(out, "panel_report.json"), {}) or {}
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

    val.check("report-present", bool(report), "panel_report.json missing")
    channels = report.get("channels") or []
    panels = report.get("panels") or []
    bars = report.get("scale_bars") or []
    val.check("channels", len(channels) >= 1, "no channels")
    val.check("panels", len(panels) >= 1, "no panels")
    labels = [p.get("label") for p in panels]
    val.check("labels-unique", len(set(labels)) == len(labels), f"duplicate labels {labels}")
    for c in channels:
        val.check(f"range:{c.get('name')}", (c.get("display_max") or 0) > (c.get("display_min") or 0),
                  "empty display range")
        val.check(f"color:{c.get('name')}", bool(fk.parse_color(c.get("color"))[0]),
                  "invalid rendered colour")
    if report.get("pixel_size_um"):
        val.check("bars-all-panels", len(bars) == len(panels), "scale bar missing")
        for b in bars:
            expected_px = b["length_um"] / report["pixel_size_um"]
            val.check(f"bar-px:{b.get('panel')}", abs(b["pixels"] - expected_px) < 1e-6,
                      f"{b['pixels']} vs {expected_px}")
            val.check(f"bar-fraction:{b.get('panel')}", 0 < b["fraction_of_width"] <= 0.45,
                      "bar too wide")
    else:
        val.check("no-fake-bar", len(bars) == 0, "scale bar drawn without pixel size")
    # panel image geometry must agree with the source TIFF pages
    src = report.get("image")
    src_path = os.path.join(os.path.dirname(os.path.abspath(args.input)), src) if src else None
    if src_path and os.path.isfile(src_path):
        try:
            from PIL import Image
            im = Image.open(src_path)
            w, h = im.size
            if panels and len(im.__dict__.get("_frame_positions", []) or []) == 0:
                pass
            val.check("panel-width", panels[0].get("width_px") == w, f"{panels[0].get('width_px')} vs {w}")
            val.check("panel-height", panels[0].get("height_px") == h, f"{panels[0].get('height_px')} vs {h}")
        except Exception as exc:  # noqa: BLE001
            val.warn("image-readable", False, str(exc))

    svg = os.path.join(out, "figure.svg")
    if os.path.isfile(svg):
        try:
            doc = fk.SVGDocument(svg)
            text = " ".join(t["text"] for t in doc.texts())
            val.check("svg-label", all(lbl in text for lbl in labels), "panel label missing")
            if report.get("pixel_size_um"):
                val.check("svg-scale-text", "µm" in text or "μm" in text, "scale label missing")
            val.check("svg-embedded-raster", len([e for e in doc.root.iter()
                                                  if fk.local_name(e.tag) == "image"]) >= 1,
                      "no raster image embedded")
            val.check("svg-size", abs(doc.size["mm_w"] - report.get("figure_width_mm", 180)) < 1,
                      f"{doc.size['mm_w']}")
        except Exception as exc:  # noqa: BLE001
            val.check("svg-parse", False, str(exc))
    else:
        val.check("svg-present", False, "figure.svg missing")
    png = os.path.join(out, "figure.png")
    if os.path.isfile(png):
        pi = fk.png_info(png)
        val.check("png-readable", "error" not in pi, pi.get("error", ""))
        val.check("png-nonblank", pi.get("nonwhite_fraction", 0) > 0.2, "blank")
        expected = report.get("figure_width_mm", 180) / 25.4 * report.get("dpi", 300)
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
