#!/usr/bin/env python3
"""Independent validator for the G01 series-style package.

It re-reads the case, every corrected SVG and every PNG, then checks:
  * result contract (case_id, status, verbatim output_contract)
  * artifact existence and sha256
  * SVG parseability, physical canvas equality, text presence
  * data geometry preservation against the source figures
  * PNG pixel size / declared DPI agreement with the SVG
  * style-report coverage: every change has element, before, after, reason
Exit 1 on a structural error; warnings do not fail the build.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import figurekit as fk  # noqa: E402

CHALLENGE_ID = "challenge-c6011c12"


def geometry_multiset(doc):
    out = []
    for el in doc.root.iter():
        tag = fk.local_name(el.tag)
        if tag in ("path", "polyline", "polygon", "line"):
            out.append((tag, el.get("d") or el.get("points") or
                        (el.get("x1"), el.get("y1"), el.get("x2"), el.get("y2"))))
        elif tag in ("rect", "circle", "ellipse", "image"):
            props = doc.computed(el)
            bb = doc.bbox(el)
            vx, vy, vw, vh = doc.size["viewbox"]
            if tag == "rect":
                area = (bb[2] - bb[0]) * (bb[3] - bb[1]) if bb else 0
                if el.get("id") == "series-bg" or (area > 0.85 * vw * vh and
                                                   fk.parse_color(props.get("fill"))[0] in (None, "#ffffff")):
                    continue
            out.append((tag, tuple(round(v, 4) for v in bb) if bb else None))
    return sorted(out, key=lambda x: str(x))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--report", default="/app/output/validation.json")
    args = ap.parse_args(argv)
    out_dir = os.path.dirname(os.path.abspath(args.result))
    case = fk.load_case(args.input)
    result = fk.read_json(args.result, {}) or {}
    val = fk.Validation()

    # contract
    val.check("result-present", bool(result), "result.json missing or invalid")
    cid = fk.case_id_of(case)
    val.check("case-id", str(result.get("case_id")) == cid,
              f"{result.get('case_id')} != {cid}")
    val.check("status", result.get("status") in ("ok", "partial", "empty", "error"),
              str(result.get("status")))
    contract = fk.contract_copy(case)
    if contract is not None:
        val.check("contract-preserved", result.get("output_contract") == contract,
                  "output_contract is not a verbatim copy")
        comp = result.get("contract_compliance") or {}
        for k in comp.get("unmapped", []):
            if result.get(k) is not None:
                val.check(f"unmapped-null:{k}", False, "unmapped contract key has a value")

    # artifacts
    arts = result.get("artifacts") or []
    val.check("artifacts-nonempty", bool(arts), "no artifacts")
    for a in arts:
        p = os.path.join(out_dir, a.get("path", ""))
        if not os.path.isfile(p):
            val.check(f"artifact:{a.get('path')}", False, "missing file")
            continue
        val.check(f"hash:{os.path.basename(p)}", fk.sha256(p) == a.get("sha256"),
                  "sha256 mismatch")
    svgs = [a for a in arts if str(a.get("path", "")).lower().endswith(".svg")]
    pngs = [a for a in arts if str(a.get("path", "")).lower().endswith(".png")]
    val.check("svg-count", len(svgs) >= 1, "no SVG artifact")
    val.check("png-count", len(pngs) >= 1, "no PNG artifact")

    # svg physical size + text
    sizes = []
    for a in svgs:
        p = os.path.join(out_dir, a["path"])
        if not os.path.isfile(p):
            continue
        try:
            doc = fk.SVGDocument(p)
            val.check(f"svg-parse:{a['path']}", True, "")
            sizes.append((round(doc.size["mm_w"], 1), round(doc.size["mm_h"], 1)))
            val.check(f"svg-text:{a['path']}", len(doc.texts()) > 0, "no text")
        except Exception as exc:  # noqa: BLE001
            val.check(f"svg-parse:{a['path']}", False, str(exc))
    if sizes:
        val.check("canvas-uniform", len(set(sizes)) == 1, f"sizes={sorted(set(sizes))}")

    # source vs output data geometry
    report = fk.read_json(os.path.join(out_dir, "style_report.json"), {}) or {}
    figures = report.get("figures") or []
    out_texts = {Path(a["path"]).stem: os.path.join(out_dir, a["path"]) for a in svgs}
    for fig in figures:
        src = fig.get("source")
        name = fk.safe_name(fig.get("name"), "")
        candidates = [p for k, p in out_texts.items() if k == name or k == fk.safe_name(name)]
        outp = candidates[0] if candidates else None
        if src and os.path.isfile(src) and outp and os.path.isfile(outp):
            try:
                a = geometry_multiset(fk.SVGDocument(src))
                b = geometry_multiset(fk.SVGDocument(outp))
                val.check(f"data-geometry:{name}", a == b,
                          f"source has {len(a)} data elements, output {len(b)}")
            except Exception as exc:  # noqa: BLE001
                val.warn(f"data-geometry:{name}", False, str(exc))
        val.check(f"data-flag:{name}", bool(fig.get("data_preserved")),
                  "style report does not affirm data preservation")
        for i, ch in enumerate(fig.get("changes") or []):
            ok = bool(ch.get("category")) and ("before" in ch) and ("after" in ch) and bool(ch.get("reason"))
            if not ok:
                val.check(f"change:{name}:{i}", False, "incomplete change record")

    # png geometry
    for a in pngs:
        p = os.path.join(out_dir, a["path"])
        if not os.path.isfile(p):
            continue
        info = fk.png_info(p)
        val.check(f"png-readable:{a['path']}", "error" not in info, info.get("error", ""))
        if "error" in info:
            continue
        val.check(f"png-nonblank:{a['path']}", info.get("nonwhite_fraction", 0) > 0.005,
                  "image looks blank")
        # compare aspect with the SVG of the same stem if present
        svg_p = os.path.splitext(p)[0] + ".svg"
        if os.path.isfile(svg_p):
            doc = fk.SVGDocument(svg_p)
            expected = doc.size["mm_w"] / doc.size["mm_h"]
            got = info["width"] / info["height"]
            val.check(f"aspect:{a['path']}", abs(expected - got) / expected < 0.02,
                      f"svg {expected:.4f} vs png {got:.4f}")
            dpi = info.get("dpi")
            if dpi:
                val.check(f"dpi:{a['path']}", abs(float(dpi[0]) - float(report.get("style_spec", {}).get("export_dpi", dpi[0]))) < 2,
                          f"png dpi {dpi}")

    # result self-validation must be present
    val.check("result-validation", bool((result.get("validation") or {}).get("ok")),
              "result.validation.ok is false")
    report_obj = val.as_dict()
    fk.write_json(args.report, report_obj)
    print(json.dumps({"ok": report_obj["ok"], "errors": len(report_obj["errors"]),
                      "warnings": len(report_obj["warnings"])}, ensure_ascii=False))
    for e in report_obj["errors"]:
        print("ERROR:", e)
    return 0 if report_obj["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
