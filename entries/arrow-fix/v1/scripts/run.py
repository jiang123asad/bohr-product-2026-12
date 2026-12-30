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
sys.dont_write_bytecode = True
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
    return {"nodes": nodes, "edges": edges, "orientation": orientation,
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
    est, _ = fk.text_metrics(label, font_px)
    w = max(110.0, est + 28)
    h = 42.0
    if len(label) > 28:
        h = 58.0
    return w, h


def fit_font_size(label, w, h, base=12.0, minimum=7.0):
    """Largest font size <= base whose estimated text box fits inside (w, h)."""
    tw, th = fk.text_metrics(label, base)
    scale = min((w - 10.0) / max(tw, 1e-6), (h - 8.0) / max(th, 1e-6), 1.0)
    return max(minimum, base * scale)


def point_along(pts, frac):
    """Point at arc-length fraction ``frac`` of a polyline."""
    segs = list(zip(pts[:-1], pts[1:]))
    lens = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in segs]
    total = sum(lens)
    if total <= 1e-9:
        return pts[0]
    target = total * (frac if frac is not None else 0.5)
    acc = 0.0
    for (a, b), L in zip(segs, lens):
        if L > 0 and acc + L >= target:
            t = (target - acc) / L
            return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
        acc += L
    return pts[-1]


def place_edge_label(pts, label, node_boxes, placed_boxes, canvas_w, canvas_h):
    """Choose a point on the path whose label box overlaps the fewest nodes/labels."""
    tw, _ = fk.text_metrics(label, 11)
    w = tw + 6.0
    h = 14.0
    best = None
    for frac in (0.5, 0.35, 0.65, 0.22, 0.78):
        mid = point_along(pts, frac)
        box = (mid[0] - w / 2, mid[1] - h / 2, mid[0] + w / 2, mid[1] + h / 2)
        score = 0.0
        for nb in node_boxes:
            score += 100.0 * fk.bbox_overlap_area(box, nb)
        for pb in placed_boxes:
            score += 100.0 * fk.bbox_overlap_area(box, pb)
        if box[0] < 0 or box[1] < 0 or box[2] > canvas_w or box[3] > canvas_h:
            score += 50.0
        if best is None or score < best[0] - 1e-9:
            best = (score, mid, box)
    return best[1], best[2]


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


def _face_toward(box, other_box):
    """Dominant face of ``box`` facing the centre of ``other_box``."""
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    ox, oy = (other_box[0] + other_box[2]) / 2, (other_box[1] + other_box[3]) / 2
    dx, dy = ox - cx, oy - cy
    w, h = max(x1 - x0, 1e-6), max(y1 - y0, 1e-6)
    if abs(dx) / w >= abs(dy) / h:
        return "right" if dx >= 0 else "left"
    return "bottom" if dy >= 0 else "top"


def anchor_on_face(box, face, off=0.0, pad=1.0):
    """Boundary anchor on a named face, shifted along the face by ``off`` (-0.5..0.5)."""
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    w, h = x1 - x0, y1 - y0
    if face == "right":
        return (x1 + pad, cy + off * h)
    if face == "left":
        return (x0 - pad, cy + off * h)
    if face == "bottom":
        return (cx + off * w, y1 + pad)
    return (cx + off * w, y0 - pad)


def assign_anchors(nodes, edges):
    """Spread edges that share a node face over distinct slots so arrowheads never coincide."""
    by_id = {n["id"]: n for n in nodes if n.get("box")}
    groups = defaultdict(list)
    faces = {}
    for idx, e in enumerate(edges):
        a, b = by_id.get(e["from"]), by_id.get(e["to"])
        if not a or not b:
            continue
        fa, fb = _face_toward(a["box"], b["box"]), _face_toward(b["box"], a["box"])
        # edges that need an orthogonal detour get their anchors from that route
        q0 = anchor_on_face(a["box"], fa, 0.0, pad=1)
        q1 = anchor_on_face(b["box"], fb, 0.0, pad=1)
        obs = [o["box"] for o in nodes if o["id"] not in (e["from"], e["to"]) and o.get("box")]
        if any(fk.segment_intersects_box(q0, q1, ob, pad=2) for ob in obs):
            continue
        faces[e["id"]] = (fa, fb)
        groups[(e["from"], fa)].append((idx, e["id"], "from"))
        groups[(e["to"], fb)].append((idx, e["id"], "to"))
    slots = {}
    for items in groups.values():
        items.sort()
        k = len(items)
        offs = [0.0] if k == 1 else [-0.3 + 0.6 * i / (k - 1) for i in range(k)]
        for (_idx, eid, role), off in zip(items, offs):
            slots[(eid, role)] = off
    out = {}
    for eid, (fa, fb) in faces.items():
        out[eid] = {"from": (fa, slots.get((eid, "from"), 0.0)),
                    "to": (fb, slots.get((eid, "to"), 0.0))}
    return out


def _clip_seg_params(a, b, box, pad=0.0):
    """Parameter interval (t0, t1) of segment a->b inside the padded box, or None."""
    x0, y0, x1, y1 = box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad
    dx, dy = b[0] - a[0], b[1] - a[1]
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, a[0] - x0), (dx, x1 - a[0]), (-dy, a[1] - y0), (dy, y1 - a[1])):
        if abs(p) < 1e-12:
            if q < 0:
                return None
        else:
            r = q / p
            if p < 0:
                if r > t1:
                    return None
                t0 = max(t0, r)
            else:
                if r < t0:
                    return None
                t1 = min(t1, r)
    return (t0, t1) if t0 <= t1 else None


def _trim_route_to_boxes(pts, start_box, end_box, pad=1.0):
    """Trim a centre-to-centre route at the two node boundaries (perpendicular entry)."""
    if len(pts) < 2:
        return pts
    a, b = pts[0], pts[1]
    r = _clip_seg_params(a, b, start_box, pad)
    if r is None:
        return pts
    t_exit = r[1]
    start = (a[0] + t_exit * (b[0] - a[0]), a[1] + t_exit * (b[1] - a[1]))
    c, d = pts[-2], pts[-1]
    r2 = _clip_seg_params(c, d, end_box, pad)
    if r2 is None:
        return pts
    t_enter = r2[0]
    end = (c[0] + t_enter * (d[0] - c[0]), c[1] + t_enter * (d[1] - c[1]))
    raw = [start] + list(pts[1:-1]) + [end]
    clean = [raw[0]]
    for p in raw[1:]:
        if abs(p[0] - clean[-1][0]) > 1e-6 or abs(p[1] - clean[-1][1]) > 1e-6:
            clean.append(p)
    return clean


def edge_geometry(nodes_by_id, edge, obstacles, anchors=None):
    a, b = nodes_by_id.get(edge["from"]), nodes_by_id.get(edge["to"])
    if not a or not b or not a.get("box") or not b.get("box"):
        return None
    ab, bb = a["box"], b["box"]
    ca = ((ab[0] + ab[2]) / 2, (ab[1] + ab[3]) / 2)
    cb = ((bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2)
    spec = (anchors or {}).get(edge["id"])
    if spec:
        p0 = anchor_on_face(ab, spec["from"][0], spec["from"][1], pad=1)
        p1 = anchor_on_face(bb, spec["to"][0], spec["to"][1], pad=1)
    else:
        p0 = fk.anchor_on_box(ab, cb, pad=1)
        p1 = fk.anchor_on_box(bb, ca, pad=1)
    obs = [o["box"] for o in obstacles if o["id"] not in (edge["from"], edge["to"]) and o.get("box")]
    blocked = any(fk.segment_intersects_box(p0, p1, ob, pad=2) for ob in obs)
    if not blocked:
        return [p0, p1]
    # route between box centres, then trim at the boundaries so the arrow enters
    # the target face perpendicular to the approach direction
    raw = fk.route_orthogonal(ca, cb, obs, pad=8)
    pts = _trim_route_to_boxes(raw, ab, bb, pad=1)
    return pts if pts and len(pts) >= 2 else [p0, p1]


def arrow_polygon(tip, prev, length=10.0, half=4.5):
    """Explicit filled arrowhead triangle at ``tip`` pointing away from ``prev``.

    SVG markers are ignored by some rasterisers (PyMuPDF/MuPDF), so the
    exported PNG needs a real polygon as well as the semantic marker attribute.
    """
    dx, dy = tip[0] - prev[0], tip[1] - prev[1]
    L = math.hypot(dx, dy)
    if L < 1e-6:
        return None
    ux, uy = dx / L, dy / L
    bx, by = tip[0] - ux * length, tip[1] - uy * length
    px, py = -uy, ux
    return [tip, (bx + px * half, by + py * half), (bx - px * half, by - py * half)]


def rebuild_svg(nodes, edges, width_px, height_px, orientation, anchors=None):
    width_mm = width_px / 96 * 25.4
    height_mm = height_px / 96 * 25.4
    vb = f"0 0 {width_px:.4f} {height_px:.4f}"
    out = [fk.svg_header(width_mm, height_mm, vb)]
    out.append(f'<rect id="background" x="0" y="0" width="{width_px:.3f}" height="{height_px:.3f}" fill="#ffffff"/>')
    out.append(fk.marker_def("arrowhead", "#44546A", 8))
    out.append(fk.marker_def("arrowtail", "#44546A", 8))
    nodes_by_id = {n["id"]: n for n in nodes}
    node_boxes = [n["box"] for n in nodes if n.get("box")]
    placed_label_boxes = []
    # nodes first (edges on top)
    for n in nodes:
        x0, y0, x1, y1 = n["box"]
        out.append(f'<g id="node-{fk.esc(n["id"])}" class="node" data-label="{fk.esc(n["label"])}">')
        out.append(f'<rect x="{x0:.2f}" y="{y0:.2f}" width="{x1 - x0:.2f}" height="{y1 - y0:.2f}" '
                   f'rx="6" ry="6" fill="#EAF2FB" stroke="#2F5597" stroke-width="1.2"/>')
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        size_px = fit_font_size(n["label"], x1 - x0, y1 - y0)
        out.append(fk.svg_text(cx, cy + size_px * 0.36, n["label"], size=size_px,
                               family="Arial", anchor="middle", fill="#1F2A37"))
        out.append("</g>")
    # edges
    for e in edges:
        pts = edge_geometry(nodes_by_id, e, nodes, anchors)
        if not pts:
            continue
        d = "M " + " L ".join(f"{x:.2f} {y:.2f}" for x, y in pts)
        marker_start = ' marker-start="url(#arrowtail)"' if e["direction"] == "both" else ""
        marker_end = ' marker-end="url(#arrowhead)"'
        out.append(f'<g id="edge-{fk.esc(e["id"])}" class="edge" data-from="{fk.esc(e["from"])}" '
                   f'data-to="{fk.esc(e["to"])}" data-direction="{e["direction"]}">')
        out.append(f'<path d="{d}" fill="none" stroke="#44546A" stroke-width="1.2" '
                   f'stroke-linejoin="round"{marker_start}{marker_end}/>')
        heads = [arrow_polygon(pts[-1], pts[-2])]
        if e["direction"] == "both":
            heads.append(arrow_polygon(pts[0], pts[1]))
        for hp in heads:
            if hp:
                pts_txt = " ".join(f"{x:.2f},{y:.2f}" for x, y in hp)
                out.append(f'<polygon class="arrowhead" points="{pts_txt}" fill="#44546A"/>')
        if e.get("label"):
            mid, lbox = place_edge_label(pts, e["label"], node_boxes, placed_label_boxes,
                                         width_px, height_px)
            placed_label_boxes.append(lbox)
            tw = lbox[2] - lbox[0]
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


def marker_val(el, prop):
    """Marker reference from the attribute or an inline style declaration."""
    v = el.get(prop)
    if v:
        return v
    st = fk.parse_style(el.get("style", ""))
    return st.get(prop, "") or ""


def el_points(doc, el):
    """Absolute user-unit points of a line/path/polyline element."""
    tag = fk.local_name(el.tag)
    if tag == "line":
        pts = [(fk.to_float(el.get("x1"), 0.0), fk.to_float(el.get("y1"), 0.0)),
               (fk.to_float(el.get("x2"), 0.0), fk.to_float(el.get("y2"), 0.0))]
    elif tag == "path":
        pts = fk.path_points(el.get("d", "")) or []
    else:
        nums = [float(x) for x in re.findall(r"[+-]?(?:\d+\.?\d*|\.\d+)", el.get("points", ""))]
        pts = list(zip(nums[0::2], nums[1::2]))
    if not pts:
        return []
    m = doc.ctm(el)
    return [fk.apply_mat(m, x, y) for x, y in pts]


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
        if marker_val(el, "marker-end") or marker_val(el, "marker-start"):
            edge_els.append(el)
    spec_ids = set()
    for e in edges:
        spec_ids.add(e["id"])
        spec_ids.add("edge-" + e["id"])
    unused = [el for el in edge_els if (el.get("id") or "") not in spec_ids]
    for e in edges:
        el = doc.get_element_by_id(e["id"])
        if el is None:
            el = doc.get_element_by_id("edge-" + e["id"])
        if el is None and unused:
            # no matching id: accept an unclaimed marker element whose endpoints
            # sit on the required pair of nodes (in either order)
            best = None
            for cand in unused:
                cpts = el_points(doc, cand)
                if len(cpts) < 2:
                    continue
                n0 = min(nodes, key=lambda n: fk.point_box_distance(cpts[0], n.get("detected_box")))
                n1 = min(nodes, key=lambda n: fk.point_box_distance(cpts[-1], n.get("detected_box")))
                d0 = fk.point_box_distance(cpts[0], n0.get("detected_box"))
                d1 = fk.point_box_distance(cpts[-1], n1.get("detected_box"))
                exact = ((n0["id"], n1["id"]) == (e["from"], e["to"])) or \
                        ((n0["id"], n1["id"]) == (e["to"], e["from"]))
                score = (0 if exact else 1000) + d0 + d1
                if best is None or score < best[0]:
                    best = (score, cand)
            if best is not None and best[0] < 1200:
                el = best[1]
                unused.remove(el)
        if el is None:
            # nearest edge element by midpoint? leave unmatched
            e["detected"] = None
            e["detected_summary"] = {"detected": None, "detected_id": None,
                                     "detected_from": None, "detected_to": None,
                                     "marker_end": None, "marker_start": None,
                                     "required_from": e["from"], "required_to": e["to"],
                                     "required_direction": e["direction"]}
            issues.append({"issue_id": f"edge-missing-{e['id']}", "type": "edge_not_found",
                           "element": e["id"], "evidence": "no line/path element with this id or marker",
                           "action": "edge rebuilt from the supplied relation specification",
                           "before": None, "after": {"from": e["from"], "to": e["to"]}})
            continue
        e["detected"] = el
        e["detected_id"] = el.get("id") or ""
        issue_start = len(issues)
        pts = el_points(doc, el)
        if len(pts) < 2:
            continue
        p0, p1 = pts[0], pts[-1]
        # nearest nodes
        def dist(pt, box):
            return fk.point_box_distance(pt, box)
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
                           "before": {"start": list(p0), "end": list(p1)},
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
        # marker semantics: the arrowhead must sit on the head (``to``) end
        mk_end = marker_val(el, "marker-end")
        mk_start = marker_val(el, "marker-start")
        has_end = bool(mk_end.strip())
        has_start = bool(mk_start.strip())
        if e["direction"] == "both":
            if not has_start:
                issues.append({"issue_id": f"arrowtail-{e['id']}", "type": "missing_arrowtail",
                               "element": e["detected_id"] or e["id"],
                               "evidence": {"direction": "both", "marker_start": mk_start or None},
                               "action": "add the tail arrowhead for the bidirectional relation",
                               "before": mk_start or None, "after": "url(#arrowtail)"})
        elif has_start and not has_end:
            issues.append({"issue_id": f"arrow-wrong-end-{e['id']}", "type": "arrow_at_wrong_end",
                           "element": e["detected_id"] or e["id"],
                           "evidence": {"direction": e["direction"], "marker_start": mk_start,
                                        "marker_end": None},
                           "action": "move the arrowhead from the source end to the target end",
                           "before": {"marker_start": mk_start, "marker_end": None},
                           "after": {"marker_start": None, "marker_end": "url(#arrowhead)"}})
        elif has_start and has_end and e["direction"] == "forward":
            issues.append({"issue_id": f"extra-arrow-{e['id']}", "type": "inconsistent_direction",
                           "element": e["detected_id"] or e["id"],
                           "evidence": {"direction": e["direction"], "marker_start": mk_start,
                                        "marker_end": mk_end},
                           "action": "remove the source-end arrowhead on a one-way relation",
                           "before": {"marker_start": mk_start, "marker_end": mk_end},
                           "after": {"marker_start": None, "marker_end": "url(#arrowhead)"}})
        elif not has_end and not has_start:
            issues.append({"issue_id": f"arrow-missing-{e['id']}", "type": "missing_arrowhead",
                           "element": e["detected_id"] or e["id"],
                           "evidence": {"direction": e["direction"]},
                           "action": "add the single series arrowhead at the target end",
                           "before": None, "after": "url(#arrowhead)"})
        if mk_end and "arrowhead" not in mk_end:
            issues.append({"issue_id": f"marker-{e['id']}", "type": "inconsistent_arrowhead",
                           "element": e["detected_id"] or e["id"],
                           "evidence": {"marker_end": mk_end or None, "marker_start": mk_start or None},
                           "action": "use the single series arrowhead marker",
                           "before": mk_end or None, "after": "url(#arrowhead)"})
        # overlap with an unrelated node (true segment test, not endpoint bbox)
        hit_node = None
        for n in nodes:
            if n["id"] in (e["from"], e["to"]) or not n.get("detected_box"):
                continue
            if any(fk.segment_intersects_box(a, b, n["detected_box"], pad=1.0)
                   for a, b in zip(pts[:-1], pts[1:])):
                hit_node = n["id"]
                break
        if hit_node:
            issues.append({"issue_id": f"overlap-{e['id']}", "type": "edge_overlaps_node",
                           "element": e["detected_id"] or e["id"],
                           "evidence": {"node": hit_node},
                           "action": "reroute orthogonally around the node",
                           "before": [list(p) for p in pts],
                           "after": "orthogonal route avoiding " + hit_node})
        e["detected_summary"] = {
            "detected": True, "detected_id": e["detected_id"] or e["id"],
            "detected_from": actual_from, "detected_to": actual_to,
            "start_gap_px": round(d0, 2), "end_gap_px": round(d1, 2),
            "marker_end": mk_end or None, "marker_start": mk_start or None,
            "required_from": e["from"], "required_to": e["to"],
            "required_direction": e["direction"],
            "issues": [it["type"] for it in issues[issue_start:]],
        }
    return issues


def _round_box(b):
    if b is None:
        return None
    return [round(float(v), 2) for v in b]


def audit_output(doc, canvas_w, canvas_h, tol=1.5):
    """Independent audit of the emitted SVG: per-edge arrow ledger + layout quality.

    Every measurement is taken from the final figure element coordinates, not
    from the drawing model, so wrong anchors, markers or label placement are
    caught before the PNG is rendered.
    """
    issues = {"text_overflow": [], "label_label_overlap": [], "edge_node_crossing": [],
              "edge_edge_crossing": [], "edge_label_overlap": [], "out_of_canvas": [],
              "endpoint_gap": [], "arrow_direction": []}
    per_node, per_edge = [], []
    node_geo = {}
    for g in doc.root.iter():
        if fk.local_name(g.tag) == "g" and g.get("class") == "node":
            nid = (g.get("id") or "").replace("node-", "")
            rect = next((c for c in g if fk.local_name(c.tag) == "rect"), None)
            tel = next((c for c in g if fk.local_name(c.tag) == "text"), None)
            rb = doc.bbox(rect) if rect is not None else doc.bbox(g)
            tb = doc.bbox(tel) if tel is not None else None
            label = "".join(g.itertext()).strip()
            node_geo[nid] = {"box": rb, "text_box": tb, "label": label}
            overflow = {"left": 0.0, "right": 0.0, "top": 0.0, "bottom": 0.0}
            fits = tb is not None
            if rb and tb:
                overflow = {"left": max(0.0, rb[0] - tb[0]), "right": max(0.0, tb[2] - rb[2]),
                            "top": max(0.0, rb[1] - tb[1]), "bottom": max(0.0, tb[3] - rb[3])}
                fits = max(overflow.values()) <= 0.5
            per_node.append({"id": nid, "label": label, "box": _round_box(rb),
                             "text_box": _round_box(tb), "text_fits": bool(fits),
                             "text_overflow_px": {k: round(v, 2) for k, v in overflow.items()}})
            if not fits:
                issues["text_overflow"].append({"node": nid, "label": label,
                                                "overflow_px": {k: round(v, 2) for k, v in overflow.items()}})
            if rb and (rb[0] < -0.5 or rb[1] < -0.5 or rb[2] > canvas_w + 0.5 or rb[3] > canvas_h + 0.5):
                issues["out_of_canvas"].append({"element": "node-" + nid, "box": _round_box(rb)})
    nids = list(node_geo)
    for i in range(len(nids)):
        for j in range(i + 1, len(nids)):
            a, b = node_geo[nids[i]]["text_box"], node_geo[nids[j]]["text_box"]
            if a and b and fk.bbox_overlap_area(a, b) > 1.0:
                issues["label_label_overlap"].append({"a": nids[i], "b": nids[j]})
    edge_geo = []
    for g in doc.root.iter():
        if fk.local_name(g.tag) != "g" or g.get("class") != "edge":
            continue
        eid = (g.get("id") or "").replace("edge-", "")
        src, dst = g.get("data-from") or "", g.get("data-to") or ""
        direction = g.get("data-direction") or "forward"
        pel = next((c for c in g if fk.local_name(c.tag) == "path"), None)
        pts = fk.path_points(pel.get("d", "")) if pel is not None else []
        mk_end = (pel.get("marker-end") or "") if pel is not None else ""
        mk_start = (pel.get("marker-start") or "") if pel is not None else ""
        tel = next((c for c in g if fk.local_name(c.tag) == "text"), None)
        lrect = next((c for c in g if fk.local_name(c.tag) == "rect"), None)
        lbox = doc.bbox(lrect) if lrect is not None else None
        ltext = "".join(tel.itertext()).strip() if tel is not None else ""
        sbox = node_geo.get(src, {}).get("box")
        dbox = node_geo.get(dst, {}).get("box")
        gs = fk.point_box_distance(pts[0], sbox) if pts and sbox else None
        ge = fk.point_box_distance(pts[-1], dbox) if pts and dbox else None
        rev_end = bool(pts and sbox and dbox and
                       fk.point_box_distance(pts[-1], sbox) + tol < fk.point_box_distance(pts[-1], dbox))
        start_ok = gs is not None and gs <= tol
        end_ok = ge is not None and ge <= tol
        arrow_to_ok = ("arrowhead" in mk_end) and (direction != "both" or "arrowtail" in mk_start)
        arrow_wrong_end = direction == "forward" and bool(mk_start.strip()) and not mk_end.strip()
        polys = [c for c in g if fk.local_name(c.tag) == "polygon"
                 and (c.get("class") or "") == "arrowhead"]
        need_shapes = 2 if direction == "both" else 1
        shape_ok = len(polys) >= need_shapes
        rec = {"id": eid, "from": src, "to": dst, "direction": direction,
               "start_point": _round_box(pts[0]) if pts else None,
               "end_point": _round_box(pts[-1]) if pts else None,
               "start_gap_px": round(gs, 2) if gs is not None else None,
               "end_gap_px": round(ge, 2) if ge is not None else None,
               "start_on_from": bool(start_ok), "end_on_to": bool(end_ok),
               "marker_end": mk_end or None, "marker_start": mk_start or None,
               "arrow_at_to": bool(arrow_to_ok and not arrow_wrong_end),
               "arrowhead_shapes": len(polys), "arrowhead_shape_ok": bool(shape_ok),
               "label": ltext or None, "label_box": _round_box(lbox)}
        rec["pass"] = bool(start_ok and end_ok and arrow_to_ok and not arrow_wrong_end
                           and not rev_end and shape_ok)
        per_edge.append(rec)
        if not (start_ok and end_ok):
            issues["endpoint_gap"].append({"edge": eid, "start_gap_px": rec["start_gap_px"],
                                           "end_gap_px": rec["end_gap_px"]})
        if arrow_wrong_end or not arrow_to_ok or rev_end or not shape_ok:
            issues["arrow_direction"].append({"edge": eid, "direction": direction,
                                              "marker_end": mk_end or None,
                                              "marker_start": mk_start or None,
                                              "arrowhead_shapes": len(polys),
                                              "reversed_endpoint": rev_end})
        for nid, ng in node_geo.items():
            if nid in (src, dst) or not ng["box"] or not pts:
                continue
            if any(fk.segment_intersects_box(a, b, ng["box"], pad=1.0)
                   for a, b in zip(pts[:-1], pts[1:])):
                issues["edge_node_crossing"].append({"edge": eid, "node": nid})
        if lbox:
            for nid, ng in node_geo.items():
                if ng["box"] and fk.bbox_overlap_area(lbox, ng["box"]) > 1.0:
                    issues["edge_label_overlap"].append({"edge": eid, "node": nid})
        if pts and (min(p[0] for p in pts) < -0.5 or min(p[1] for p in pts) < -0.5 or
                    max(p[0] for p in pts) > canvas_w + 0.5 or max(p[1] for p in pts) > canvas_h + 0.5):
            issues["out_of_canvas"].append({"element": "edge-" + eid})
        edge_geo.append({"id": eid, "pts": pts, "src": src, "dst": dst, "label_box": lbox})
    for i in range(len(edge_geo)):
        for j in range(i + 1, len(edge_geo)):
            ea, eb = edge_geo[i], edge_geo[j]
            for a, b in zip(ea["pts"][:-1], ea["pts"][1:]):
                for c, d in zip(eb["pts"][:-1], eb["pts"][1:]):
                    pt = fk.segment_cross_point(a, b, c, d)
                    if pt is None:
                        continue
                    near_node = any(fk.point_box_distance(pt, ng["box"]) <= 1.5
                                    for ng in node_geo.values() if ng["box"])
                    if not near_node:
                        issues["edge_edge_crossing"].append(
                            {"a": ea["id"], "b": eb["id"], "point": [round(pt[0], 2), round(pt[1], 2)]})
            la, lb = ea["label_box"], eb["label_box"]
            if la and lb and fk.bbox_overlap_area(la, lb) > 1.0:
                issues["edge_label_overlap"].append({"edge": ea["id"], "other_edge": eb["id"]})
    hard = ["text_overflow", "label_label_overlap", "edge_node_crossing",
            "edge_label_overlap", "out_of_canvas", "endpoint_gap", "arrow_direction"]
    return {"per_node": per_node, "per_edge": per_edge, "issues": issues,
            "counts": {k: len(v) for k, v in issues.items()},
            "crossing_free": len(issues["edge_edge_crossing"]) == 0,
            "ok": all(len(issues[k]) == 0 for k in hard)}


def is_svg_file(path):
    """True for *.svg or any XML/text file whose content is an <svg> document."""
    if not path or not os.path.isfile(path):
        return False
    if str(path).lower().endswith(".svg"):
        return True
    try:
        with open(path, "rb") as fh:
            head = fh.read(4096).lower()
        return b"<svg" in head
    except Exception:
        return False


def load_observations(path):
    obj = fk.read_json(path, None)
    return obj if isinstance(obj, dict) else None


def observation_issues(obs, edges):
    """Turn the agent's visual inspection of an image input into typed issue records.

    observations.json for an image input:
      {"observed_edges": [{"edge_id": "e1", "from": "n1", "to": "n2",
                           "arrow_at": "to|from|none|both", "note": "..."}],
       "observed_defects": [{"type": "...", "element": "e2", "note": "..."}]}
    """
    out = []
    by_id = {e["id"]: e for e in edges}
    for item in obs.get("observed_edges") or []:
        if not isinstance(item, dict):
            continue
        eid = str(item.get("edge_id") or item.get("id") or "")
        e = by_id.get(eid)
        if not e:
            continue
        of, ot = item.get("from"), item.get("to")
        arrow_at = str(item.get("arrow_at") or "to").lower()
        before = {"from": of, "to": ot, "arrow_at": arrow_at}
        req = {"from": e["from"], "to": e["to"],
               "arrow_at": "both" if e["direction"] == "both" else "to"}
        if of and ot and of == e["to"] and ot == e["from"]:
            typ = "observed_reversed_arrow"
            action = "redraw the arrow from the required source to the required target"
        elif (of and of != e["from"]) or (ot and ot != e["to"]):
            typ = "observed_wrong_endpoint"
            action = "reconnect the line to the required pair of nodes"
        elif arrow_at == "from":
            typ = "observed_arrow_at_wrong_end"
            action = "move the arrowhead to the target end"
        elif arrow_at == "none":
            typ = "observed_missing_arrowhead"
            action = "add the arrowhead at the target end"
        elif arrow_at == "both" and e["direction"] != "both":
            typ = "observed_inconsistent_direction"
            action = "remove the extra arrowhead at the source end"
        elif arrow_at == "to" and e["direction"] == "both":
            typ = "observed_inconsistent_direction"
            action = "add the arrowhead at the source end for a bidirectional relation"
        else:
            continue
        out.append({"issue_id": f"observed-{eid}", "type": typ, "element": eid,
                    "source": "visual_inspection",
                    "evidence": {"observed": before,
                                 "required": {"from": e["from"], "to": e["to"],
                                              "direction": e["direction"]},
                                 "note": item.get("note")},
                    "action": action, "before": before, "after": req})
    for k, item in enumerate(obs.get("observed_defects") or []):
        if not isinstance(item, dict):
            continue
        typ = str(item.get("type") or "observed_defect")
        eid = str(item.get("element") or item.get("edge_id") or "svg")
        out.append({"issue_id": f"observed-defect-{k + 1}", "type": typ, "element": eid,
                    "source": "visual_inspection",
                    "evidence": {"note": item.get("note") or item.get("evidence")},
                    "action": "corrected in the rebuilt figure",
                    "before": item.get("before"), "after": item.get("after")})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--observations", default=None,
                    help="optional observations.json with the agent's visual inspection of an image input")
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
        for ext in (".svg", ".xml", ".png", ".jpg", ".jpeg"):
            p = fk.find_in_dir(input_dir, (), (ext,))
            if p and os.path.basename(p).lower() != "case.json" and \
                    (ext != ".xml" or is_svg_file(p)):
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
    is_svg = is_svg_file(diagram)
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

    # optional visual inspection notes for image inputs (raster has no native geometry)
    obs_path = args.observations
    if not obs_path:
        obs_path = fk.resolve_path(fk.case_get(case, "observations", "observations_file"), input_dir)
    obs = load_observations(obs_path) if obs_path and os.path.isfile(obs_path) else None
    if obs:
        obs_issues = observation_issues(obs, edges)
        issues.extend(obs_issues)
        result["visual_observations"] = {
            "source": obs_path,
            "observed_edges": len(obs.get("observed_edges") or []),
            "observed_defects": len(obs.get("observed_defects") or []),
            "derived_issues": len(obs_issues)}
    elif not is_svg:
        result["uncertainty"].append("No observations.json was supplied: defects visible only in the "
                                     "raster input are not itemised; the figure was rebuilt from the "
                                     "supplied relation specification.")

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

    # snapshot node positions before re-layout (detected SVG box, else supplied box)
    before_boxes = {}
    for n in nodes:
        b = n.get("detected_box") or n.get("box")
        before_boxes[n["id"]] = {
            "box": _round_box(b) if b else None,
            "origin": "detected_from_svg" if n.get("detected_box")
            else ("case_spec" if n.get("box") else "none")}
    before_canvas = None
    if doc is not None:
        _vx, _vy, _vw, _vh = doc.size["viewbox"]
        before_canvas = [round(_vw, 2), round(_vh, 2)]
    before_orientation = None
    det_boxes = [n["detected_box"] for n in nodes if n.get("detected_box")] or \
                [n["box"] for n in nodes if n.get("box")]
    if det_boxes:
        bxs = [(b[0] + b[2]) / 2 for b in det_boxes]
        bys = [(b[1] + b[3]) / 2 for b in det_boxes]
        before_orientation = ("horizontal" if max(bxs) - min(bxs) > 1.4 * max(1e-6, max(bys) - min(bys))
                              else "vertical")
    if orientation not in ("horizontal", "vertical"):
        orientation = before_orientation or "vertical"
    target_orientation = orientation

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
    if not need_layout:
        # preserved manual layout: still grow boxes that cannot fit their label
        for n in nodes:
            x0, y0, x1, y1 = n["box"]
            tw, _ = fk.text_metrics(n["label"], 11)
            need_w, need_h = tw + 16.0, 26.0
            w, h = x1 - x0, y1 - y0
            if w < need_w or h < need_h:
                nw, nh = max(w, need_w), max(h, need_h)
                cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
                n["box"] = (cx - nw / 2, cy - nh / 2, cx + nw / 2, cy + nh / 2)
        minx = min(n["box"][0] for n in nodes)
        miny = min(n["box"][1] for n in nodes)
        if minx < 10 or miny < 10:
            dx, dy = max(0.0, 10 - minx), max(0.0, 10 - miny)
            for n in nodes:
                b = n["box"]
                n["box"] = (b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy)
        boxes = [n["box"] for n in nodes]
        overlaps = any(fk.bbox_intersects(boxes[i], boxes[j], 2)
                       for i in range(len(boxes)) for j in range(i + 1, len(boxes)))
        if overlaps:
            need_layout = True
    if need_layout:
        width_px, height_px, cyclic = auto_layout(nodes, edges, orientation, canvas_px)
    else:
        width_px = max(n["box"][2] for n in nodes) + 40
        height_px = max(n["box"][3] for n in nodes) + 40
        cyclic = []
    width_px = max(width_px, 520)
    height_px = max(height_px, 360)

    anchors = assign_anchors(nodes, edges)
    new_doc = rebuild_svg(nodes, edges, width_px, height_px, orientation, anchors)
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

    # independent per-edge / per-node audit of the emitted figure
    audit = audit_output(rebuilt, width_px, height_px)
    edge_fail = [r["id"] for r in audit["per_edge"] if not r["pass"]]
    val.check("edge-arrows", not edge_fail, f"failed edges: {edge_fail}")
    val.check("layout-clean", audit["ok"],
              json.dumps({k: v for k, v in audit["counts"].items() if v}, ensure_ascii=False))
    val.warn("edge-crossings", audit["crossing_free"],
             f"{audit['counts']['edge_edge_crossing']} unrelated edge crossings")

    # PNG preview (always rendered from the final SVG)
    png_path = os.path.join(out_dir, "figure.png")
    png_info = {}
    try:
        png_info = fk.render_svg_to_png(out_svg, png_path, dpi=200)
    except Exception as exc:  # noqa: BLE001
        val.check("png", False, str(exc))
    if png_info and png_info.get("width_px"):
        val.check("png-size", png_info["width_px"] >= 500, str(png_info))

    # before/after node position table
    node_by_id = {n["id"]: n for n in nodes}
    after_boxes = {n["id"]: _round_box(n["box"]) for n in nodes}
    position_rows = []
    moved_count = 0
    for n in nodes:
        b = before_boxes[n["id"]]["box"]
        a = after_boxes[n["id"]]
        bc = [round((b[0] + b[2]) / 2, 2), round((b[1] + b[3]) / 2, 2)] if b else None
        ac = [round((a[0] + a[2]) / 2, 2), round((a[1] + a[3]) / 2, 2)]
        delta = round(math.hypot(ac[0] - bc[0], ac[1] - bc[1]), 2) if bc else None
        moved = delta is None or delta > 1.0
        moved_count += 1 if moved else 0
        position_rows.append({
            "id": n["id"], "label": n["label"],
            "before_box": b, "after_box": a,
            "before_center": bc, "after_center": ac,
            "moved_px": delta, "moved": bool(moved),
            "before_origin": before_boxes[n["id"]]["origin"]})
    layout_before_after = {
        "before_orientation": before_orientation,
        "target_orientation": target_orientation,
        "after_orientation": orientation,
        "layout_applied": bool(need_layout),
        "before_canvas_px": before_canvas,
        "after_canvas_px": [round(width_px, 2), round(height_px, 2)],
        "nodes_moved": moved_count,
        "nodes": position_rows,
    }

    changes = list(issues)
    if need_layout:
        changes.append({"issue_id": "layout", "type": "layout_change",
                        "element": "svg",
                        "evidence": {"target": orientation,
                                     "detected_orientation": before_orientation,
                                     "detected": "current orientation did not match"},
                        "action": "re-layer nodes by topology and redraw all edges",
                        "before": {"orientation": before_orientation, "canvas_px": before_canvas},
                        "after": {"orientation": orientation,
                                  "canvas_px": layout_before_after["after_canvas_px"],
                                  "nodes": len(nodes), "edges": len(edges),
                                  "nodes_moved": moved_count}})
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
        "layout_before_after": layout_before_after,
        "issues": issues,
        "changes": changes,
        "summary": {"detected_issues": len(issues), "emitted_changes": len(changes),
                    "nodes": len(nodes), "edges": len(edges),
                    "layout_applied": bool(need_layout), "nodes_moved": moved_count},
    }
    fk.write_json(os.path.join(out_dir, "change_list.json"), change_doc)

    # per-edge arrow ledger: required relation vs detected source vs emitted figure
    edge_by_id = {e["id"]: e for e in edges}
    per_edge_ledger = []
    for rec in audit["per_edge"]:
        e = edge_by_id.get(rec["id"], {})
        d = e.get("detected_summary") or {}
        per_edge_ledger.append({
            "id": rec["id"],
            "required": {"from": e.get("from"), "to": e.get("to"),
                         "direction": e.get("direction"), "label": e.get("label") or None},
            "detected_before": {"from": d.get("detected_from"), "to": d.get("detected_to"),
                                "marker_end": d.get("marker_end"), "marker_start": d.get("marker_start"),
                                "start_gap_px": d.get("start_gap_px"), "end_gap_px": d.get("end_gap_px"),
                                "issue_types": d.get("issues", [])},
            "output": {"from": rec["from"], "to": rec["to"], "direction": rec["direction"],
                       "start_point": rec["start_point"], "end_point": rec["end_point"],
                       "start_gap_px": rec["start_gap_px"], "end_gap_px": rec["end_gap_px"],
                       "start_on_from": rec["start_on_from"], "end_on_to": rec["end_on_to"],
                       "marker_end": rec["marker_end"], "marker_start": rec["marker_start"],
                       "arrow_at_to": rec["arrow_at_to"],
                       "arrowhead_shapes": rec["arrowhead_shapes"], "label": rec["label"]},
            "pass": rec["pass"],
        })
    per_node_ledger = [{"id": rec["id"], "label": rec["label"],
                        "expected_label": node_by_id.get(rec["id"], {}).get("label"),
                        "label_matches": rec["label"] == node_by_id.get(rec["id"], {}).get("label"),
                        "text_fits": rec["text_fits"], "text_overflow_px": rec["text_overflow_px"],
                        "box": rec["box"]} for rec in audit["per_node"]]
    layout_check_doc = {
        "schema": "bohrium-graphics/layout-check@1",
        "case_id": fk.case_id_of(case),
        "canvas_px": [round(width_px, 2), round(height_px, 2)],
        "orientation": orientation,
        "ok": audit["ok"],
        "crossing_free": audit["crossing_free"],
        "counts": audit["counts"],
        "issues": audit["issues"],
        "per_node": audit["per_node"],
        "per_edge": audit["per_edge"],
        "layout_before_after": layout_before_after,
    }
    fk.write_json(os.path.join(out_dir, "layout_check.json"), layout_check_doc)
    relations_doc = {
        "node_labels_output": label_set,
        "node_labels_expected": expected_labels,
        "edge_topology_output": edge_sig,
        "edge_topology_expected": exp_edge,
        "topology_preserved": label_set == expected_labels and edge_sig == exp_edge,
        "per_edge": per_edge_ledger,
        "per_node": per_node_ledger,
        "edges_all_pass": all(r["pass"] for r in per_edge_ledger),
        "edges_passing": sum(1 for r in per_edge_ledger if r["pass"]),
        "layout_quality": {"ok": audit["ok"], "crossing_free": audit["crossing_free"],
                           "counts": audit["counts"], "issues": audit["issues"]},
    }
    fk.write_json(os.path.join(out_dir, "relations_check.json"), relations_doc)

    result["status"] = "ok" if val.ok else "partial"
    result["summary"] = (f"Repaired relationship diagram: {len(nodes)} nodes, {len(edges)} edges, "
                         f"{len(issues)} detected defects, orientation={orientation}, "
                         f"edges_pass={relations_doc['edges_passing']}/{len(per_edge_ledger)}, "
                         f"layout_clean={audit['ok']}.")
    result["change_list"] = change_doc["summary"]
    result["topology_check"] = {"node_labels_preserved": label_set == expected_labels,
                                "edge_topology_preserved": edge_sig == exp_edge,
                                "edges_all_pass": relations_doc["edges_all_pass"],
                                "cycles": bool(cyclic)}
    result["layout_check"] = {"ok": audit["ok"], "crossing_free": audit["crossing_free"],
                              "counts": audit["counts"], "artifact": "layout_check.json"}
    result["render"] = {"svg": "figure.svg", "svg_sha256": fk.sha256(out_svg),
                        "png": "figure.png",
                        "png_sha256": fk.sha256(png_path) if os.path.isfile(png_path) else None,
                        "renderer": png_info.get("renderer"), "dpi": png_info.get("dpi"),
                        "width_px": png_info.get("width_px"), "height_px": png_info.get("height_px"),
                        "source_of_png": "figure.svg"}
    result["uncertainty"].append("Node text and edge direction are taken from the case specification; "
                                 "no biological mechanism was inferred.")
    if cyclic:
        result["uncertainty"].append("The relation graph contains a cycle; layers use a relaxed ordering.")
    if not is_svg:
        result["uncertainty"].append("The source was a raster image; the corrected figure is a vector "
                                     "rebuild from the supplied node/edge specification, not a pixel edit.")
    if audit["counts"]["edge_edge_crossing"]:
        result["uncertainty"].append(f"{audit['counts']['edge_edge_crossing']} unrelated edge crossings "
                                     "remain; listed in layout_check.json.")
    result["change_records"] = [{"at": fk.timestamp(), "action": "repair_relations",
                                 "version": fk.SKILL_VERSION, "issues": len(issues),
                                 "layout_applied": bool(need_layout), "nodes_moved": moved_count}]
    arts = [fk.artifact_entry(out_svg, "svg", "corrected vector diagram"),
            fk.artifact_entry(png_path, "png", "preview rendered from corrected SVG"),
            fk.artifact_entry(os.path.join(out_dir, "change_list.json"), "json",
                              "per-issue change list and before/after node positions"),
            fk.artifact_entry(os.path.join(out_dir, "relations_check.json"), "json",
                              "per-edge arrow ledger and topology check"),
            fk.artifact_entry(os.path.join(out_dir, "layout_check.json"), "json",
                              "text overflow and occlusion audit")]
    fk.finalize(result, out_dir, val, arts)
    print(json.dumps({"status": result["status"], "nodes": len(nodes), "edges": len(edges),
                      "issues": len(issues), "edges_passing": relations_doc["edges_passing"],
                      "layout_clean": audit["ok"], "validation_ok": val.ok}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
