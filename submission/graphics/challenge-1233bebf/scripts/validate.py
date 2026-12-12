#!/usr/bin/env python3
"""Independent validator for the G02 relationship-diagram package."""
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


def parse_path_pts(d):
    return fk.path_points(d or "")


def seg_hits_box(a, b, box, pad=1.0):
    if not box:
        return False
    bb = (min(a[0], b[0]) - pad, min(a[1], b[1]) - pad,
          max(a[0], b[0]) + pad, max(a[1], b[1]) + pad)
    return fk.bbox_intersects(bb, box)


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
            val.check(f"hash:{os.path.basename(p)}", fk.sha256(p) == a.get("sha256"),
                      "sha mismatch")

    change = fk.read_json(os.path.join(out, "change_list.json"), {}) or {}
    issues = change.get("issues") or []
    val.check("change-list", bool(change), "change_list.json missing")
    for i, it in enumerate(issues):
        ok = all(k in it for k in ("issue_id", "type", "element", "evidence", "action"))
        if not ok:
            val.check(f"issue:{i}", False, "issue lacks required fields")

    svg_p = os.path.join(out, "figure.svg")
    if not os.path.isfile(svg_p):
        val.check("svg-present", False, "figure.svg missing")
    else:
        try:
            doc = fk.SVGDocument(svg_p)
        except Exception as exc:  # noqa: BLE001
            val.check("svg-parse", False, str(exc))
            doc = None
        if doc is not None:
            nodes = [g for g in doc.root.iter()
                     if fk.local_name(g.tag) == "g" and g.get("class") == "node"]
            edges = [g for g in doc.root.iter()
                     if fk.local_name(g.tag) == "g" and g.get("class") == "edge"]
            val.check("node-count", len(nodes) == len(change.get("topology", {}).get("nodes", [])),
                      f"{len(nodes)}")
            val.check("edge-count", len(edges) == len(change.get("topology", {}).get("edges", [])),
                      f"{len(edges)}")
            # marker on every edge path and no path through a foreign node
            boxes = []
            for g in nodes:
                bb = doc.bbox(g)
                boxes.append((g.get("id", "").replace("node-", ""), bb))
            for g in edges:
                paths = [p for p in g.iter() if fk.local_name(p.tag) == "path"]
                if not paths:
                    val.check(f"edge-path:{g.get('id')}", False, "no path")
                    continue
                p = paths[0]
                val.check(f"marker:{g.get('id')}", "arrowhead" in (p.get("marker-end") or ""),
                          "missing consistent arrowhead")
                pts = parse_path_pts(p.get("d", ""))
                src = g.get("data-from")
                dst = g.get("data-to")
                for nid, box in boxes:
                    if nid in (src, dst) or box is None:
                        continue
                    for a, b in zip(pts[:-1], pts[1:]):
                        if seg_hits_box(a, b, box, pad=2):
                            val.check(f"edge-cross:{g.get('id')}:{nid}", False,
                                      "edge crosses an unrelated node")
            # labels exactly match the change list
            got = sorted("".join(g.itertext()).strip() for g in nodes)
            exp = sorted(n.get("label", "") for n in change.get("topology", {}).get("nodes", []))
            val.check("node-labels", got == exp, f"{got} != {exp}")

    png_p = os.path.join(out, "figure.png")
    if os.path.isfile(png_p):
        info = fk.png_info(png_p)
        val.check("png-readable", "error" not in info, info.get("error", ""))
        val.check("png-nonblank", info.get("nonwhite_fraction", 0) > 0.005, "blank")
        if doc is not None:
            aspect = doc.size["mm_w"] / doc.size["mm_h"]
            val.check("png-aspect", abs(info["width"] / info["height"] - aspect) / aspect < 0.02,
                      f"{info['width']}x{info['height']} vs {aspect:.3f}")
    else:
        val.check("png-present", False, "figure.png missing")

    val.check("issues-count", isinstance(change.get("summary", {}).get("detected_issues"), int),
              "change list summary missing detected_issues")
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
