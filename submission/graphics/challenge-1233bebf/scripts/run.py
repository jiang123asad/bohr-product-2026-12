#!/usr/bin/env python3
"""G02 - relationship-diagram arrow and layout repair.

Input: a relationship diagram (SVG preferred, raster accepted) plus the correct
node/edge specification and target orientation.  Output: a corrected editable
SVG (or, when only a raster exists and no node specification is available, an
honest analysis-only package), a PNG preview and a per-change list.

The scientific relationship is never inferred: nodes, edge directions and edge
labels come from the case specification.  Node text found in the SVG wins over
the specification text so that no wording is silently rewritten.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from collections import defaultdict, deque
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import figurekit as fk  # noqa: E402

CHALLENGE_ID = "challenge-1233bebf"
NAME_KEYS = ("name", "label", "title", "text")
ID_KEYS = ("id", "node_id", "key", "uid")
FROM_KEYS = ("from", "source", "src", "start", "tail")
TO_KEYS = ("to", "target", "dst", "end", "head")


def pick(d, keys, default=None):
    if not isinstance(d, dict):
        return default
    for k in keys:
        if d.get(k) is not None:
            return d[k]
    return default


def spec_from_case(case, input_dir):
    spec = {}
    for key in ("relations", "graph", "diagram_spec", "relation_spec", "spec", "network"):
        v = fk.case_get(case, key)
        if isinstance(v, dict):
            spec.update(v)
            break
    nodes = fk.case_get(spec, "nodes", "vertices", "objects")
    edges = fk.case_get(spec, "edges", "relations", "links", "arrows", "connections")
    if not isinstance(nodes, list):
        nodes = []
    if not isinstance(edges, list):
        edges = []
    # separate sidecar file
    if not nodes and not edges:
        for key in ("relations_file", "graph_file", "spec_file", "relations_path"):
            p = fk.resolve_path(fk.case_get(case, key), input_dir)
            if p and os.path.isfile(p):
                obj = fk.read_json(p, {}) or {}
                if isinstance(obj, dict):
                    spec.update(obj)
                    nodes = fk.case_get(obj, "nodes", "vertices", "objects", default=[]) or []
                    edges = fk.case_get(obj, "edges", "relations", "links", "arrows", default=[]) or []
                break
    if not nodes:
        for p in fk.list_files(input_dir, (".json",), recursive=False):
            if os.path.basename(p).lower() in ("case.json",):
                continue
            obj = fk.read_json(p, {}) or {}
            n = fk.case_get(obj, "nodes", "vertices")
            e = fk.case_get(obj, "edges", "relations", "links")
            if isinstance(n, list) and n and isinstance(e, list):
                spec.update(obj)
                nodes, edges = n, e
                break
    orientation = fk.case_get(spec, "layout", "orientation", "target_layout", "target_orientation")
    orientation = fk.case_get(case, "layout", "orientation", "target_layout", "target_orientation",
                              default=orientation)
    if isinstance(orientation, str):
        o = orientation.lower()
        if o in ("h", "horizontal", "landscape", "lr", "left-to-right"):
            orientation = "horizontal"
        elif o in ("v", "vertical", "portrait", "tb", "top-to-bottom"):
            orientation = "vertical"
    canvas = fk.case_get(spec, "canvas", "canvas_px", "size")
    return {"nodes": nodes, "edges": edges, "orientation": orientation or "vertical",
            "canvas": canvas, "raw": spec}


def normalise_nodes(spec_nodes):
    out = []
    for i, n in enumerate(spec_nodes):
        if isinstance(n, str):
            n = {"id": n, "label": n}
        nid = str(pick(n, ID_KEYS, f"n{i + 1}"))
        label = str(pick(n, NAME_KEYS, nid))
        box = None
        b = n.get("bbox") or n.get("box") or n.get("bounds")
        if isinstance(b, (list, tuple)) and len(b) == 4:
            box = tuple(float(x) for x in b)
        elif isinstance(b, dict):
            x, y = float(b.get("x", 0)), float(b.get("y", 0))
            w, h = float(b.get("w", b.get("width", 0))), float(b.get("h", b.get("height", 0)))
            if w and h:
                box = (x, y, x + w, y + h)
        if box is None:
            x = fk.to_float(n.get("x"))
            y = fk.to_float(n.get("y"))
            w = fk.to_float(n.get("w", n.get("width")))
            h = fk.to_float(n.get("h", n.get("height")))
            cx = n.get("center") is True or n.get("anchor") == "center"
            if x is not None and y is not None and w and h:
                box = (x - w / 2, y - h / 2, x + w / 2, y + h / 2) if cx else (x, y, x + w, y + h)
            elif x is not None and y is not None:
                box = (x - 60, y - 22, x + 60, y + 22)
        out.append({"id": nid, "label": label, "box": box,
                    "shape": n.get("shape") or "rect", "raw": n})
    return out


def normalise_edges(spec_edges, nodes):
    ids = {n["id"] for n in nodes}
    labels = {}
    for n in nodes:
        labels.setdefault(n["label"].strip().lower(), n["id"])
    out = []
    for i, e in enumerate(spec_edges):
        if isinstance(e, (list, tuple)) and len(e) >= 2:
            e = {"from": e[0], "to": e[1]}
        if isinstance(e, str):
            continue
        src = pick(e, FROM_KEYS)
        dst = pick(e, TO_KEYS)
        # labels may be used instead of ids
        if src not in ids and isinstance(src, str):
            src = labels.get(src.strip().lower(), src)
        if dst not in ids and isinstance(dst, str):
            dst = labels.get(dst.strip().lower(), dst)
        direction = str(e.get("direction") or e.get("dir") or "forward").lower()
        if direction in ("reverse", "reversed", "backward", "back"):
            direction = "reverse"
        elif direction in ("both", "bidirectional", "two-way", "double"):
            direction = "both"
        else:
            direction = "forward"
        out.append({"id": str(e.get("id") or f"e{i + 1}"), "from": str(src or ""),
                    "to": str(dst or ""), "label": str(e.get("label") or e.get("name") or ""),
                    "direction": direction, "raw": e})
    return out


def node_size(n, font_px=12):
    label = n["label"]
    est = sum(1.0 if ord(c) > 0x2E7F else 0.56 for c in label) * font_px
    w = max(110.0, est + 28)
    h = 42.0
    if len(label) > 28:
        h = 58.0
    return w, h


def compute_layers(nodes, edges):
    ids = [n["id"] for n in nodes]
    preds = defaultdict(list)
    succs = defaultdict(list)
    indeg = {i: 0 for i in ids}
    for e in edges:
        if e["from"] in indeg and e["to"] in indeg:
            succs[e["from"]].append(e["to"])
            preds[e["to"]].append(e["from"])
            indeg[e["to"]] += 1
    q = deque([i for i in ids if indeg[i] == 0])
    order = []
    deg = dict(indeg)
    while q:
        u = q.popleft()
        order.append(u)
        for v in succs[u]:
            deg[v] -= 1
            if deg[v] == 0:
                q.append(v)
    # cycles: append the rest in input order and flag
    cyclic = [i for i in ids if i not in order]
    order += cyclic
    layer = {i: 0 for i in ids}
    for u in order:
        for v in succs[u]:
            layer[v] = max(layer[v], layer[u] + 1)
    # collapse runaway layers caused by cycles
    if layer:
        mx = max(layer.values())
        if mx > max(1, len(ids) - 1):
            layer = {i: (layer[i] % max(1, len(ids))) for i in ids}
    return layer, cyclic


def auto_layout(nodes, edges, orientation, canvas=None, font_px=12):
    layer, cyclic = compute_layers(nodes, edges)
    layers = defaultdict(list)
    for n in nodes:
        layers[layer[n["id"]]].append(n)
    sizes = {n["id"]: node_size(n, font_px) for n in nodes}
    max_layer = max(layers) if layers else 0
    pad = 40.0
    gap_main = 86.0
    gap_cross = 26.0
    if orientation == "vertical":
        thickness = [sum(sizes[n["id"]][1] for n in layers[i]) + gap_cross * max(0, len(layers[i]) - 1)
                     for i in range(max_layer + 1)]
        widest = max((sum(sizes[n["id"]][0] for n in layers[i]) + gap_main * max(0, len(layers[i]) - 1))
                     for i in range(max_layer + 1)) if layers else 600
        canvas_w = max(canvas[0] if canvas else 0, widest + 2 * pad)
        canvas_h = max(canvas[1] if canvas else 0, sum(thickness) + gap_main * max_layer + 2 * pad)
        y = pad
        for i in range(max_layer + 1):
            row = layers[i]
            row_w = sum(sizes[n["id"]][0] for n in row) + gap_main * max(0, len(row) - 1)
            x = (canvas_w - row_w) / 2
            for n in row:
                w, h = sizes[n["id"]]
                n["box"] = (x, y + (thickness[i] - h) / 2, x + w, y + (thickness[i] - h) / 2 + h)
                x += w + gap_main
            y += thickness[i] + gap_main
    else:
        layer_w = [max((sizes[n["id"]][0] for n in layers[i]), default=110) for i in range(max_layer + 1)]
        layer_h = [sum(sizes[n["id"]][1] for n in layers[i]) + gap_cross * max(0, len(layers[i]) - 1)
                   for i in range(max_layer + 1)]
        canvas_w = max(canvas[0] if canvas else 0, sum(layer_w) + gap_main * max_layer + 2 * pad)
        canvas_h = max(canvas[1] if canvas else 0, max(layer_h, default=300) + 2 * pad)
        x = pad
        for i in range(max_layer + 1):
            col = layers[i]
            total_h = layer_h[i]
            y = (canvas_h - total_h) / 2
            for n in col:
                w, h = sizes[n["id"]]
                n["box"] = (x + (layer_w[i] - w) / 2, y, x + (layer_w[i] - w) / 2 + w, y + h)
                y += h + gap_cross
            x += layer_w[i] + gap_main
    return canvas_w, canvas_h, cyclic


def edge_geometry(nodes_by_id, edge, obstacles):
    a, b = nodes_by_id.get(edge["from"]), nodes_by_id.get(edge["to"])
    if not a or not b or not a.get("box") or not b.get("box"):
        return None
    ab, bb = a["box"], b["box"]
    ca = ((ab[0] + ab[2]) / 2, (ab[1] + ab[3]) / 2)
    cb = ((bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2)
    p0 = fk.anchor_on_box(ab, cb, pad=2)
    p1 = fk.anchor_on_box(bb, ca, pad=2)
    obs = [o["box"] for o in obstacles if o["id"] not in (edge["from"], edge["to"]) and o.get("box")]
    direct = (min(p0[0], p1[0]), min(p0[1], p1[1]), max(p0[0], p1[0]), max(p0[1], p1[1]))
    blocked = any(fk.bbox_intersects(direct, ob, 2) for ob in obs)
    if not blocked:
        pts = [p0, p1]
    else:
        pts = fk.route_orthogonal(p0, p1, obs, pad=8)
    return pts


def rebuild_svg(nodes, edges, width_px, height_px, orientation):
    width_mm = width_px / 96 * 25.4
    height_mm = height_px / 96 * 25.4
    vb = f"0 0 {width_px:.4f} {height_px:.4f}"
    out = [fk.svg_header(width_mm, height_mm, vb)]
    out.append(f'<rect id="background" x="0" y="0" width="{width_px:.3f}" height="{height_px:.3f}" fill="#ffffff"/>')
    out.append(fk.marker_def("arrowhead", "#44546A", 8))
    out.append(fk.marker_def("arrowtail", "#44546A", 8))
    nodes_by_id = {n["id"]: n for n in nodes}
    # nodes first (edges on top)
    for n in nodes:
        x0, y0, x1, y1 = n["box"]
        out.append(f'<g id="node-{fk.esc(n["id"])}" class="node" data-label="{fk.esc(n["label"])}">')
        out.append(f'<rect x="{x0:.2f}" y="{y0:.2f}" width="{x1 - x0:.2f}" height="{y1 - y0:.2f}" '
                   f'rx="6" ry="6" fill="#EAF2FB" stroke="#2F5597" stroke-width="1.2"/>')
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        size_px = 12.0
        out.append(fk.svg_text(cx, cy + size_px * 0.36, n["label"], size=size_px,
                               family="Arial", anchor="middle", fill="#1F2A37"))
        out.append("</g>")
    # edges
    for e in edges:
        pts = edge_geometry(nodes_by_id, e, nodes)
        if not pts:
            continue
        d = "M " + " L ".join(f"{x:.2f} {y:.2f}" for x, y in pts)
        marker_start = ' marker-start="url(#arrowtail)"' if e["direction"] == "both" else ""
        marker_end = ' marker-end="url(#arrowhead)"'
        out.append(f'<g id="edge-{fk.esc(e["id"])}" class="edge" data-from="{fk.esc(e["from"])}" '
                   f'data-to="{fk.esc(e["to"])}" data-direction="{e["direction"]}">')
        out.append(f'<path d="{d}" fill="none" stroke="#44546A" stroke-width="1.2" '
                   f'stroke-linejoin="round"{marker_start}{marker_end}/>')
        if e.get("label"):
            mid = pts[len(pts) // 2]
            # place the label at the true midpoint of the middle segment
            if len(pts) >= 2:
                seg = (pts[len(pts) // 2 - 1], pts[len(pts) // 2])
                mid = ((seg[0][0] + seg[1][0]) / 2, (seg[0][1] + seg[1][1]) / 2)
            tw = sum(1.0 if ord(c) > 0x2E7F else 0.56 for c in e["label"]) * 11 + 6
            out.append(f'<rect x="{mid[0] - tw / 2:.2f}" y="{mid[1] - 8:.2f}" width="{tw:.2f}" '
                       f'height="14" fill="#ffffff" opacity="0.92"/>')
            out.append(fk.svg_text(mid[0], mid[1] + 3.2, e["label"], size=11,
                                   family="Arial", anchor="middle", fill="#44546A"))
        out.append("</g>")
    out.append("</svg>")
    svg = "\n".join(out)
    root = fk.ET.fromstring(svg)
    return fk.SVGDocument.from_root(root, svg) if hasattr(fk.SVGDocument, "from_root") else _doc_from_text(svg)


def _doc_from_text(text):
    import tempfile
    tmp = tempfile.NamedTemporaryFile("w", suffix=".svg", delete=False, encoding="utf-8")
    tmp.write(text)
    tmp.close()
    try:
        return fk.SVGDocument(tmp.name)
    finally:
        os.unlink(tmp.name)


def detect_native(doc, nodes, edges):
    """Match specification nodes/edges to actual SVG elements and measure faults."""
    texts = doc.texts()
    issues = []
    # node boxes: explicit ids first, then rect containing the label text
    for n in nodes:
        el = doc.get_element_by_id(n["id"])
        if el is None:
            el = doc.get_element_by_id("node-" + n["id"])
        box = None
        if el is not None:
            box = doc.bbox(el)
        if box is None:
            for t in texts:
                if t["text"].strip().lower() == n["label"].strip().lower():
                    tb = t["bbox"]
                    # smallest rect containing the label centre
                    best = None
                    for r in doc.iter("rect"):
                        rb = doc.bbox(r)
                        if rb and tb and fk.bbox_contains(rb, tb):
                            if best is None or (rb[2] - rb[0]) * (rb[3] - rb[1]) < \
                                    (best[2] - best[0]) * (best[3] - best[1]):
                                best = rb
                    box = best or ((tb[0] - 12, tb[1] - 8, tb[2] + 12, tb[3] + 8) if tb else None)
                    if box:
                        n["label_el"] = t["element"]
                    break
        n["detected_box"] = box
        n["detected_id"] = el.get("id") if el is not None else None
    # edges: explicit ids or elements with markers
    edge_els = []
    for el in doc.root.iter():
        tag = fk.local_name(el.tag)
        if tag not in ("line", "path", "polyline"):
            continue
        if el.get("marker-end") or el.get("marker-start") or \
                any(str(el.get(k, "")).startswith("url(#") for k in ("marker-end", "marker-start")):
            edge_els.append(el)
    for e in edges:
        el = doc.get_element_by_id(e["id"])
        if el is None:
            el = doc.get_element_by_id("edge-" + e["id"])
        if el is None:
            # nearest edge element by midpoint? leave unmatched
            e["detected"] = None
            issues.append({"issue_id": f"edge-missing-{e['id']}", "type": "edge_not_found",
                           "element": e["id"], "evidence": "no line/path element with this id or marker",
                           "action": "edge rebuilt from the supplied relation specification",
                           "before": None, "after": {"from": e["from"], "to": e["to"]}})
            continue
        e["detected"] = el
        e["detected_id"] = el.get("id") or ""
        if fk.local_name(el.tag) == "line":
            p0 = (fk.to_float(el.get("x1"), 0), fk.to_float(el.get("y1"), 0))
            p1 = (fk.to_float(el.get("x2"), 0), fk.to_float(el.get("y2"), 0))
        else:
            pts = fk.path_points(el.get("d", "")) or []
            if not pts:
                nums = [float(x) for x in re.findall(r"[+-]?(?:\d+\.?\d*|\.\d+)", el.get("points", ""))]
                pts = list(zip(nums[0::2], nums[1::2]))
            p0, p1 = (pts[0] if pts else None), (pts[-1] if pts else None)
        if not p0 or not p1:
            continue
        m = doc.ctm(el)
        p0, p1 = fk.apply_mat(m, *p0), fk.apply_mat(m, *p1)
        # nearest nodes
        def dist(pt, box):
            if not box:
                return 1e9
            dx = max(box[0] - pt[0], 0, pt[0] - box[2])
            dy = max(box[1] - pt[1], 0, pt[1] - box[3])
            return math.hypot(dx, dy)
        nearest0 = min(nodes, key=lambda n: dist(p0, n.get("detected_box")))
        nearest1 = min(nodes, key=lambda n: dist(p1, n.get("detected_box")))
        d0 = dist(p0, nearest0.get("detected_box"))
        d1 = dist(p1, nearest1.get("detected_box"))
        if d0 > 2.5 or d1 > 2.5:
            issues.append({"issue_id": f"endpoint-{e['id']}", "type": "endpoint_miss",
                           "element": e["detected_id"] or e["id"],
                           "evidence": {"start_gap_px": round(d0, 2), "end_gap_px": round(d1, 2),
                                        "nearest_start": nearest0["id"], "nearest_end": nearest1["id"]},
                           "action": "snap endpoints to the node boundary",
                           "before": {"start": p0, "end": p1},
                           "after": {"start": "boundary of " + e["from"],
                                     "end": "boundary of " + e["to"]}})
        actual_from, actual_to = nearest0["id"], nearest1["id"]
        if actual_from != e["from"] or actual_to != e["to"]:
            if actual_from == e["to"] and actual_to == e["from"]:
                issues.append({"issue_id": f"reversed-{e['id']}", "type": "reversed_arrow",
                               "element": e["detected_id"] or e["id"],
                               "evidence": {"detected": [actual_from, actual_to],
                                            "required": [e["from"], e["to"]]},
                               "action": "swap endpoints and arrow marker direction",
                               "before": {"from": actual_from, "to": actual_to},
                               "after": {"from": e["from"], "to": e["to"]}})
            else:
                issues.append({"issue_id": f"wrong-target-{e['id']}", "type": "wrong_endpoint",
                               "element": e["detected_id"] or e["id"],
                               "evidence": {"detected": [actual_from, actual_to],
                                            "required": [e["from"], e["to"]]},
                               "action": "reconnect to the specified nodes",
                               "before": {"from": actual_from, "to": actual_to},
                               "after": {"from": e["from"], "to": e["to"]}})
        # marker consistency
        mk = el.get("marker-end") or ""
        if "arrowhead" not in mk:
            issues.append({"issue_id": f"marker-{e['id']}", "type": "inconsistent_arrowhead",
                           "element": e["detected_id"] or e["id"],
                           "evidence": {"marker_end": mk or None},
                           "action": "use the single series arrowhead marker",
                           "before": mk or None, "after": "url(#arrowhead)"})
        # overlap with an unrelated node
        if p0 and p1:
            seg = (min(p0[0], p1[0]) - 2, min(p0[1], p1[1]) - 2,
                   max(p0[0], p1[0]) + 2, max(p0[1], p1[1]) + 2)
            for n in nodes:
                if n["id"] in (e["from"], e["to"]):
                    continue
                if fk.bbox_intersects(seg, n.get("detected_box")):
                    issues.append({"issue_id": f"overlap-{e['id']}", "type": "edge_overlaps_node",
                                   "element": e["detected_id"] or e["id"],
                                   "evidence": {"node": n["id"]},
                                   "action": "reroute orthogonally around the node",
                                   "before": [p0, p1],
                                   "after": "orthogonal route avoiding " + n["id"]})
                    break
    return issues


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("positional", nargs="*")
    args = ap.parse_args(argv)
    if args.positional:
        if len(args.positional) >= 1 and os.path.isfile(args.positional[0]):
            args.input = args.positional[0]
        if len(args.positional) >= 2:
            args.out = args.positional[1]
    input_path = os.path.abspath(args.input)
    input_dir = os.path.dirname(input_path)
    out_dir = os.path.abspath(args.out)
    fk.ensure_dir(out_dir)
    case = fk.load_case(input_path)
    result = fk.base_result(case, CHALLENGE_ID, status="error", summary="No diagram processed.")
    result["sources"].append(fk.source_entry(input_path, "case"))
    val = fk.Validation()

    # input diagram
    diagram = None
    for key in ("figure", "diagram", "image", "svg", "file", "source_figure", "input_figure"):
        p = fk.resolve_path(fk.case_get(case, key), input_dir)
        if p and os.path.isfile(p):
            diagram = p
            break
    if not diagram:
        for ext in (".svg", ".png", ".jpg", ".jpeg"):
            p = fk.find_in_dir(input_dir, (), (ext,))
            if p and os.path.basename(p).lower() != "case.json":
                diagram = p
                break
    spec = spec_from_case(case, input_dir)
    nodes = normalise_nodes(spec["nodes"])
    edges = normalise_edges(spec["edges"], nodes)
    orientation = spec["orientation"]
    canvas = spec.get("canvas") or {}
    if isinstance(canvas, dict):
        canvas_px = (fk.to_float(canvas.get("width"), 0) or 520, fk.to_float(canvas.get("height"), 0) or 360)
    elif isinstance(canvas, (list, tuple)) and len(canvas) >= 2:
        canvas_px = (float(canvas[0]), float(canvas[1]))
    else:
        canvas_px = (520.0, 360.0)

    if not diagram:
        result["status"] = "empty"
        result["summary"] = "No diagram image or SVG was found."
        result["missing"].append("diagram file")
        fk.finalize(result, out_dir, val, [])
        print("EMPTY: no diagram")
        return 0
    result["sources"].append(fk.source_entry(diagram, "diagram"))
    is_svg = diagram.lower().endswith(".svg")
    issues = []
    node_text_preserved = True

    if not nodes or not edges:
        # analysis-only mode: cannot invent relationships
        result["status"] = "partial"
        result["summary"] = ("Diagram analysed, but the case did not supply both a node list and an "
                             "edge list; no arrow geometry was guessed.")
        result["uncertainty"].append("Missing node and/or edge specification: only detectable defects are reported.")
        if is_svg:
            try:
                doc = fk.SVGDocument(diagram)
                n_marker = sum(1 for el in doc.root.iter()
                               if el.get("marker-end") or el.get("marker-start"))
                result["detected"] = {"texts": len(doc.texts()), "marker_edges": n_marker,
                                      "canvas_mm": [doc.size["mm_w"], doc.size["mm_h"]]}
            except Exception as exc:  # noqa: BLE001
                result["uncertainty"].append(f"SVG could not be parsed: {exc}")
        fk.write_json(os.path.join(out_dir, "change_list.json"), {"issues": [], "changes": []})
        # preserve the original as the deliverable preview; no fake repair
        if not is_svg:
            import shutil
            shutil.copy(diagram, os.path.join(out_dir, "figure.png"))
        fk.finalize(result, out_dir, val,
                    [fk.artifact_entry(os.path.join(out_dir, "change_list.json"), "json")] +
                    ([fk.artifact_entry(os.path.join(out_dir, "figure.png"), "png", "unmodified input")] if not is_svg else []))
        print("PARTIAL: missing relations spec")
        return 0

    # detect faults on a native SVG before rebuilding/repairing
    doc = None
    if is_svg:
        try:
            doc = fk.SVGDocument(diagram)
            issues = detect_native(doc, nodes, edges)
        except Exception as exc:  # noqa: BLE001
            result["uncertainty"].append(f"native SVG detection failed: {exc}")

    # node text: prefer text found in the source SVG for matched labels
    if doc is not None:
        src_texts = [t["text"].strip() for t in doc.texts()]
        for n in nodes:
            if n["label"] not in src_texts:
                # a near match by case-insensitive comparison keeps original casing
                for t in src_texts:
                    if t.lower() == n["label"].lower() or n["id"].lower() in t.lower():
                        n["label"] = t
                        break

    # choose layout: honours explicit boxes only if the target orientation matches
    need_layout = True
    have_boxes = all(n.get("box") for n in nodes)
    if have_boxes:
        xs = [(n["box"][0] + n["box"][2]) / 2 for n in nodes]
        ys = [(n["box"][1] + n["box"][3]) / 2 for n in nodes]
        spread_x = max(xs) - min(xs)
        spread_y = max(ys) - min(ys)
        current = "horizontal" if spread_x > 1.4 * max(1e-6, spread_y) else "vertical"
        if current == orientation:
            need_layout = False
    if need_layout:
        width_px, height_px, cyclic = auto_layout(nodes, edges, orientation, canvas_px)
    else:
        width_px = max(n["box"][2] for n in nodes) + 40
        height_px = max(n["box"][3] for n in nodes) + 40
        cyclic = []
    width_px = max(width_px, 520)
    height_px = max(height_px, 360)

    new_doc = rebuild_svg(nodes, edges, width_px, height_px, orientation)
    out_svg = os.path.join(out_dir, "figure.svg")
    new_doc.save(out_svg)

    # topology check
    rebuilt = fk.SVGDocument(out_svg)
    node_groups = [el for el in rebuilt.root.iter()
                   if fk.local_name(el.tag) == "g" and (el.get("class") == "node")]
    edge_groups = [el for el in rebuilt.root.iter()
                   if fk.local_name(el.tag) == "g" and (el.get("class") == "edge")]
    label_set = sorted("".join(g.itertext()).strip() for g in node_groups)
    expected_labels = sorted(n["label"] for n in nodes)
    val.check("node-count", len(node_groups) == len(nodes), f"{len(node_groups)} vs {len(nodes)}")
    val.check("node-text", label_set == expected_labels, f"{label_set} vs {expected_labels}")
    edge_sig = sorted((g.get("data-from"), g.get("data-to"), g.get("data-direction")) for g in edge_groups)
    exp_edge = sorted((e["from"], e["to"], e["direction"]) for e in edges)
    val.check("edge-topology", edge_sig == exp_edge, f"{len(edge_sig)} vs {len(exp_edge)}")

    # PNG preview
    png_path = os.path.join(out_dir, "figure.png")
    png_info = {}
    try:
        png_info = fk.render_svg_to_png(out_svg, png_path, dpi=200)
    except Exception as exc:  # noqa: BLE001
        val.check("png", False, str(exc))
    if png_info and png_info.get("width_px"):
        val.check("png-size", png_info["width_px"] >= 500, str(png_info))

    changes = list(issues)
    if need_layout:
        changes.append({"issue_id": "layout", "type": "layout_change",
                        "element": "svg", "evidence": {"target": orientation,
                                                       "detected": "current orientation did not match"},
                        "action": "re-layer nodes by topology and redraw all edges",
                        "before": None, "after": {"orientation": orientation,
                                                  "nodes": len(nodes), "edges": len(edges)}})
    # add per-edge rebuild records
    for e in edges:
        changes.append({"issue_id": f"rebuilt-{e['id']}", "type": "edge_rebuilt",
                        "element": f"edge-{e['id']}",
                        "evidence": {"from": e["from"], "to": e["to"], "direction": e["direction"]},
                        "action": "connect boundary anchors with one consistent arrowhead",
                        "before": None, "after": {"from": e["from"], "to": e["to"]}})
    change_doc = {
        "schema": "bohrium-graphics/relation-changes@1",
        "case_id": fk.case_id_of(case),
        "source": diagram,
        "target_orientation": orientation,
        "topology": {"nodes": [{"id": n["id"], "label": n["label"], "box": n["box"]} for n in nodes],
                     "edges": [{"id": e["id"], "from": e["from"], "to": e["to"],
                                "direction": e["direction"], "label": e["label"]} for e in edges],
                     "cyclic_nodes": cyclic},
        "issues": issues,
        "changes": changes,
        "summary": {"detected_issues": len(issues), "emitted_changes": len(changes),
                    "nodes": len(nodes), "edges": len(edges)},
    }
    fk.write_json(os.path.join(out_dir, "change_list.json"), change_doc)
    fk.write_json(os.path.join(out_dir, "relations_check.json"), {
        "node_labels_output": label_set,
        "node_labels_expected": expected_labels,
        "edge_topology_output": edge_sig,
        "edge_topology_expected": exp_edge,
        "topology_preserved": label_set == expected_labels and edge_sig == exp_edge,
    })
    result["status"] = "ok" if val.ok else "partial"
    result["summary"] = (f"Repaired relationship diagram: {len(nodes)} nodes, {len(edges)} edges, "
                         f"{len(issues)} detected defects, orientation={orientation}.")
    result["change_list"] = change_doc["summary"]
    result["topology_check"] = {"node_labels_preserved": label_set == expected_labels,
                                "edge_topology_preserved": edge_sig == exp_edge,
                                "cycles": bool(cyclic)}
    result["uncertainty"].append("Node text and edge direction are taken from the case specification; "
                                 "no biological mechanism was inferred.")
    if cyclic:
        result["uncertainty"].append("The relation graph contains a cycle; layers use a relaxed ordering.")
    if not is_svg:
        result["uncertainty"].append("The source was a raster image; the corrected figure is a vector "
                                     "rebuild from the supplied node/edge specification, not a pixel edit.")
    result["change_records"] = [{"at": fk.timestamp(), "action": "repair_relations",
                                 "version": "1.0.0", "issues": len(issues)}]
    arts = [fk.artifact_entry(out_svg, "svg", "corrected vector diagram"),
            fk.artifact_entry(png_path, "png", "preview rendered from corrected SVG"),
            fk.artifact_entry(os.path.join(out_dir, "change_list.json"), "json", "per-issue change list"),
            fk.artifact_entry(os.path.join(out_dir, "relations_check.json"), "json", "topology check")]
    fk.finalize(result, out_dir, val, arts)
    print(json.dumps({"status": result["status"], "nodes": len(nodes), "edges": len(edges),
                      "issues": len(issues), "validation_ok": val.ok}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
