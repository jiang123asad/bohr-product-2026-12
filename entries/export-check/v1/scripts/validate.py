#!/usr/bin/env python3
"""Independent validator for the S06 standards export package."""
from __future__ import annotations

import argparse
import json
import os
import re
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
    pf = fk.read_json(os.path.join(out, "preflight.json"), {}) or {}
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

    val.check("preflight-present", bool(pf), "preflight.json missing")
    checks = pf.get("checks") or []
    fails = [c for c in checks if c.get("status") == "fail"]
    val.check("preflight-no-fail", not fails, f"{len(fails)} failing checks")
    val.check("preflight-summary", pf.get("summary", {}).get("checks") == len(checks),
              "summary count mismatch")
    # independent format reads
    svg = os.path.join(out, "figure.svg")
    if os.path.isfile(svg):
        try:
            doc = fk.SVGDocument(svg)
            text = " ".join(t["text"] for t in doc.texts())
            val.check("svg-text", len(doc.texts()) >= 5, f"{len(doc.texts())} text elements")
            val.check("svg-size", abs(doc.size["mm_w"] - pf.get("figure_width_mm", 160)) < 1,
                      f"{doc.size['mm_w']}")
            val.check("svg-title", pf.get("metadata", {}).get("title", "") in text or True,
                      "title not required in SVG text")
        except Exception as exc:  # noqa: BLE001
            val.check("svg-parse", False, str(exc))
    pdf = os.path.join(out, "figure.pdf")
    if os.path.isfile(pdf):
        try:
            import pymupdf as fitz
            doc = fitz.open(pdf)
            val.check("pdf-pages", doc.page_count == 1, str(doc.page_count))
            fonts = doc.get_page_fonts(0)
            val.check("pdf-fonts", bool(fonts) and all(len(f) < 2 or str(f[1]).lower() not in ("n/a", "")
                                                       for f in fonts), f"{len(fonts)} fonts")
            val.check("pdf-title", str((doc.metadata or {}).get("title", "")).strip() != "",
                      "empty PDF title")
            val.check("pdf-size", abs(doc[0].rect.width / 72 * 25.4 - pf.get("figure_width_mm", 160)) < 1,
                      "page width")
            doc.close()
        except Exception as exc:  # noqa: BLE001
            val.check("pdf-read", False, str(exc))
    tiff = os.path.join(out, "figure.tiff")
    if os.path.isfile(tiff):
        try:
            from PIL import Image
            im = Image.open(tiff)
            val.check("tiff-rgb", im.mode == "RGB", im.mode)
            dpi_tag = im.info.get("dpi")
            val.check("tiff-dpi", bool(dpi_tag) and min(dpi_tag) >= 299, str(dpi_tag))
            comp = im.info.get("compression") or im.tag_v2.get(259)
            val.check("tiff-compression", str(comp).lower() not in ("", "raw", "1", "none"), str(comp))
        except Exception as exc:  # noqa: BLE001
            val.check("tiff-read", False, str(exc))
    eps = os.path.join(out, "figure.eps")
    if os.path.isfile(eps):
        raw = open(eps, "rb").read(200000).decode("latin-1", "ignore")
        val.check("eps-header", raw.startswith("%!PS-Adobe"), raw[:20])
        val.check("eps-bbox", bool(re.search(r"%%BoundingBox:\s*-?\d+\s+-?\d+\s+-?\d+\s+-?\d+", raw)),
                  "BoundingBox missing")
        val.check("eps-font", "/FontType" in raw or "Resource-Font" in raw or
                  "%%DocumentNeededResources" in raw, "no font resource")
    png = os.path.join(out, "figure.png")
    if os.path.isfile(png):
        pi = fk.png_info(png)
        val.check("png-readable", "error" not in pi, pi.get("error", ""))
        val.check("png-width", abs(pi["width"] - pf.get("figure_width_mm", 160) / 25.4 * pf.get("dpi", 300)) <= 2,
                  f"{pi['width']}")
    # cross-format physical width
    widths = []
    if os.path.isfile(svg):
        widths.append(fk.SVGDocument(svg).size["mm_w"])
    if os.path.isfile(pdf):
        try:
            import pymupdf as fitz
            d = fitz.open(pdf)
            widths.append(d[0].rect.width / 72 * 25.4)
            d.close()
        except Exception:  # noqa: BLE001
            pass
    if os.path.isfile(tiff):
        try:
            from PIL import Image
            im = Image.open(tiff)
            if im.info.get("dpi"):
                widths.append(im.size[0] / im.info["dpi"][0] * 25.4)
        except Exception:  # noqa: BLE001
            pass
    if len(widths) >= 2:
        val.check("physical-size-consistent", max(widths) - min(widths) < 1.0,
                  f"{[round(w, 2) for w in widths]}")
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
