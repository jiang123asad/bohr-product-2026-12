#!/usr/bin/env python3
"""Independent validator for the G04 text-correction package."""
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
        if not os.path.isfile(p):
            val.check(f"artifact:{a.get('path')}", False, "missing")
        else:
            val.check(f"hash:{os.path.basename(p)}", fk.sha256(p) == a.get("sha256"), "sha mismatch")

    labels = fk.read_json(os.path.join(out, "labels.json"), {}) or {}
    corrections = labels.get("corrections") or []
    language = labels.get("language")
    val.check("language", language in ("zh", "en", "bilingual"), str(language))
    val.check("corrections-count", len(corrections) >= 1, "no corrections audited")
    for c in corrections:
        val.check(f"correction-status:{c.get('index')}", c.get("status") in
                  ("applied", "skipped", "not_found", "layout_failed", "pending"),
                  str(c.get("status")))
        if c.get("status") == "applied":
            val.check(f"font-family:{c.get('index')}", bool(c.get("font_family")),
                      "no chosen font")
            if c.get("coverage_known") is False:
                val.warn(f"coverage:{c.get('index')}", False,
                         f"glyph coverage unknown for {c.get('font_family')}")

    final = os.path.join(out, "figure.svg")
    if os.path.isfile(final):
        try:
            doc = fk.SVGDocument(final)
        except Exception as exc:  # noqa: BLE001
            val.check("svg-parse", False, str(exc))
            doc = None
        if doc is not None:
            all_text = " ".join(t["text"] for t in doc.texts())
            for c in corrections:
                if c.get("status") != "applied":
                    continue
                after = c.get("after") or ""
                for chunk in after.replace("\n", " ").split():
                    if chunk.isascii() and len(chunk) > 2:
                        val.check(f"text-present:{c.get('index')}:{chunk}", chunk in all_text,
                                  f"{chunk!r} missing from SVG text")
            # non-target geometry unchanged compared with the source
            figure = None
            for key in ("figure", "svg", "image", "file"):
                p = fk.resolve_path(fk.case_get(case, key), os.path.dirname(os.path.abspath(args.input)))
                if p and os.path.isfile(p):
                    figure = p
                    break
            if figure and figure.lower().endswith(".svg"):
                b = fk.SVGDocument(figure)
                def geo(d):
                    items = []
                    for el in d.root.iter():
                        tag = fk.local_name(el.tag)
                        if tag in ("path", "polyline", "polygon", "line", "rect", "circle", "ellipse"):
                            props = d.computed(el)
                            bb = d.bbox(el)
                            items.append((tag, el.get("d") or el.get("points") or "",
                                          tuple(round(x, 3) for x in bb) if bb else None))
                    return sorted(items, key=lambda x: str(x))
                val.check("nontext-geometry", geo(b) == geo(doc),
                          "a non-text data element changed geometry")
    else:
        val.check("svg-present", False, "figure.svg missing")

    font_report = fk.read_json(os.path.join(out, "font_report.json"), {}) or {}
    val.check("font-report", "chosen_families" in font_report, "font report incomplete")
    png = os.path.join(out, "figure.png")
    if os.path.isfile(png):
        info = fk.png_info(png)
        val.check("png-readable", "error" not in info, info.get("error", ""))
        val.check("png-nonblank", info.get("nonwhite_fraction", 0) > 0.005, "blank")
        if os.path.isfile(final):
            d = fk.SVGDocument(final)
            val.check("png-aspect", abs(info["width"] / info["height"] -
                                        d.size["mm_w"] / d.size["mm_h"]) < 0.05,
                      f"{info['width']}x{info['height']}")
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
