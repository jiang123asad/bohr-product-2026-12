#!/usr/bin/env python3
"""Independent validator for the G02 relationship-diagram package.

Checks result.json structure, verbatim output_contract and field self-check,
artifact hashes, the editable SVG (node text, per-edge arrow direction and
endpoint contact, edge labels, no foreign-node crossing), the layout audit
(relations_check.json / layout_check.json), and that figure.png is a real
render of the current figure.svg.  Structural errors exit with code 1.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
import figurekit as fk  # noqa: E402

FILE_EXTS = (".json", ".svg", ".png", ".csv", ".pdf", ".jpg", ".jpeg", ".tif", ".tiff")


def parse_path_pts(d):
    return fk.path_points(d or "")


def contract_keys(contract):
    keys = []
    if isinstance(contract, dict):
        for k in contract.keys():
            if str(k) not in ("required_fields", "fields", "properties", "required"):
                keys.append(str(k))
        for sub in ("required_fields", "fields", "properties", "required"):
            v = contract.get(sub)
            if isinstance(v, list):
                keys.extend(str(x) for x in v)
            elif isinstance(v, dict):
                keys.extend(str(x) for x in v.keys())
    return list(dict.fromkeys(keys))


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
        # output_contract field self-check: every declared key must be filled
        missing_fields, bad_refs = [], []
        for k in contract_keys(contract):
            v = result.get(k)
            if v is None:
                missing_fields.append(k)
            elif isinstance(v, str) and os.path.splitext(v)[1].lower() in FILE_EXTS:
                if not os.path.isfile(os.path.join(out, v)):
                    bad_refs.append(f"{k}={v}")
        val.check("contract-fields", not missing_fields, f"missing/null: {missing_fields}")
        val.check("contract-field-refs", not bad_refs, f"missing files: {bad_refs}")
        cc = result.get("contract_compliance") or {}
        val.check("contract-compliance",
                  cc.get("present") is True and not cc.get("unmapped") and cc.get("all_filled") is True,
                  f"unmapped: {cc.get('unmapped')}")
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
    topo_nodes = change.get("topology", {}).get("nodes", [])
    topo_edges = change.get("topology", {}).get("edges", [])

    # before/after node positions present for every node
    lba = change.get("layout_before_after") or {}
    rows = lba.get("nodes") or []
    val.check("before-after-rows", len(rows) == len(topo_nodes),
              f"{len(rows)} rows vs {len(topo_nodes)} nodes")
    val.check("before-after-fields",
              all(all(k in r for k in ("id", "before_center", "after_center", "after_box"))
                  for r in rows), "row lacks before/after fields")

    # relations_check.json: topology + per-edge arrow ledger + per-node text check
    rc = fk.read_json(os.path.join(out, "relations_check.json"), {}) or {}
    val.check("relations-check", bool(rc), "relations_check.json missing")
    val.check("relations-topology", bool(rc.get("topology_preserved")), "topology_preserved false")
    per_edge = rc.get("per_edge") or []
    val.check("relations-edge-ledger", len(per_edge) == len(topo_edges),
              f"{len(per_edge)} ledger rows vs {len(topo_edges)} edges")
    for rec in per_edge:
        val.check(f"relation:{rec.get('id')}", rec.get("pass") is True,
                  json.dumps(rec.get("output"), ensure_ascii=False))
    per_node = rc.get("per_node") or []
    val.check("relations-node-ledger", len(per_node) == len(topo_nodes),
              f"{len(per_node)} node rows vs {len(topo_nodes)} nodes")
    for rec in per_node:
        val.check(f"node-text:{rec.get('id')}",
                  rec.get("text_fits") is True and rec.get("label_matches") is True,
                  json.dumps({"fits": rec.get("text_fits"), "match": rec.get("label_matches")}))

    # layout_check.json: text overflow and occlusion audit
    lc = fk.read_json(os.path.join(out, "layout_check.json"), {}) or {}
    val.check("layout-check", bool(lc), "layout_check.json missing")
    val.check("layout-quality", lc.get("ok") is True,
              json.dumps({k: v for k, v in (lc.get("counts") or {}).items() if v}, ensure_ascii=False))
    val.check("layout-before-after",
              len((lc.get("layout_before_after") or {}).get("nodes") or []) == len(topo_nodes),
              "layout_check layout_before_after incomplete")

    svg_p = os.path.join(out, "figure.svg")
    doc = None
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
            val.check("node-count", len(nodes) == len(topo_nodes), f"{len(nodes)}")
            val.check("edge-count", len(edges) == len(topo_edges), f"{len(edges)}")
            boxes = {}
            for g in nodes:
                nid = g.get("id", "").replace("node-", "")
                bb = doc.bbox(g)
                boxes[nid] = bb
                # node text must stay editable <text>, not outlines
                has_text = any(fk.local_name(c.tag) == "text" and "".join(c.itertext()).strip()
                               for c in g.iter())
                val.check(f"editable-text:{nid}", has_text, "node label is not an SVG <text>")
            exp_edges = {str(e.get("id")): e for e in topo_edges}
            for g in edges:
                paths = [p for p in g.iter() if fk.local_name(p.tag) == "path"]
                if not paths:
                    val.check(f"edge-path:{g.get('id')}", False, "no path")
                    continue
                p = paths[0]
                eid = (g.get("id") or "").replace("edge-", "")
                val.check(f"marker:{g.get('id')}", "arrowhead" in (p.get("marker-end") or ""),
                          "missing consistent arrowhead")
                direction = g.get("data-direction") or "forward"
                src = g.get("data-from")
                dst = g.get("data-to")
                exp = exp_edges.get(eid)
                if exp is not None:
                    val.check(f"edge-relation:{eid}",
                              (src, dst, direction) == (exp.get("from"), exp.get("to"), exp.get("direction")),
                              f"{(src, dst, direction)} != {(exp.get('from'), exp.get('to'), exp.get('direction'))}")
                    label = "".join(t for t in g.itertext()).strip()
                    exp_label = exp.get("label") or ""
                    val.check(f"edge-label:{eid}", label == exp_label,
                              f"{label!r} != {exp_label!r}")
                if direction == "both":
                    val.check(f"arrowtail:{eid}", "arrowtail" in (p.get("marker-start") or ""),
                              "bidirectional edge lacks the tail arrowhead")
                else:
                    val.check(f"no-source-arrow:{eid}", not (p.get("marker-start") or "").strip(),
                              "one-way edge has an arrowhead at the source end")
                polys = [c for c in g if fk.local_name(c.tag) == "polygon"
                         and (c.get("class") or "") == "arrowhead"]
                need_shapes = 2 if direction == "both" else 1
                val.check(f"arrowhead-shape:{eid}", len(polys) >= need_shapes,
                          f"{len(polys)} polygon arrowhead(s); rasterisers may ignore SVG markers")
                pts = parse_path_pts(p.get("d", ""))
                if len(pts) >= 2 and src in boxes and dst in boxes:
                    sgap = fk.point_box_distance(pts[0], boxes[src])
                    egap = fk.point_box_distance(pts[-1], boxes[dst])
                    val.check(f"edge-start:{eid}", sgap <= 1.5, f"start gap {sgap:.2f}px")
                    val.check(f"edge-end:{eid}", egap <= 1.5, f"end gap {egap:.2f}px")
                    rstart = fk.point_box_distance(pts[0], boxes[dst])
                    rend = fk.point_box_distance(pts[-1], boxes[src])
                    val.check(f"arrow-direction:{eid}",
                              not (rend + 1.5 < egap and rstart + 1.5 < sgap),
                              "path appears to run from target to source")
                for nid, box in boxes.items():
                    if nid in (src, dst) or box is None:
                        continue
                    for a, b in zip(pts[:-1], pts[1:]):
                        if fk.segment_intersects_box(a, b, box, pad=2.0):
                            val.check(f"edge-cross:{eid}:{nid}", False,
                                      "edge crosses an unrelated node")
                            break
            got = sorted("".join(g.itertext()).strip() for g in nodes)
            exp_labels = sorted(n.get("label", "") for n in topo_nodes)
            val.check("node-labels", got == exp_labels, f"{got} != {exp_labels}")

    # result.render must point at the current SVG/PNG bytes
    render = result.get("render") or {}
    if os.path.isfile(svg_p):
        val.check("render-svg-hash", render.get("svg_sha256") == fk.sha256(svg_p),
                  "result.render.svg_sha256 does not match figure.svg")
    png_p = os.path.join(out, "figure.png")
    if os.path.isfile(png_p):
        info = fk.png_info(png_p)
        val.check("png-readable", "error" not in info, info.get("error", ""))
        val.check("png-nonblank", info.get("nonwhite_fraction", 0) > 0.005, "blank")
        val.check("render-png-hash", render.get("png_sha256") == fk.sha256(png_p),
                  "result.render.png_sha256 does not match figure.png")
        val.check("render-source", render.get("source_of_png") == "figure.svg",
                  "PNG is not declared as rendered from figure.svg")
        if doc is not None:
            aspect = doc.size["mm_w"] / doc.size["mm_h"]
            val.check("png-aspect", abs(info["width"] / info["height"] - aspect) / aspect < 0.02,
                      f"{info['width']}x{info['height']} vs {aspect:.3f}")
            # rendered pixels: every node centre must carry visible ink
            vx, vy, vw, vh = doc.size["viewbox"]
            box_list = [r.get("after_box") for r in rows if r.get("after_box")]
            fracs = [(((b[0] + b[2]) / 2 - vx) / vw, ((b[1] + b[3]) / 2 - vy) / vh)
                     for b in box_list]
            if fracs:
                samples = fk.png_sample_points(png_p, fracs)
                if samples is None:
                    val.warn("png-node-ink", True, "Pillow unavailable; pixel sampling skipped")
                else:
                    blank = [i for i, (r, g, b) in enumerate(samples)
                             if r >= 245 and g >= 245 and b >= 245]
                    val.check("png-node-ink", not blank,
                              f"node centres blank at row indices {blank}")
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
