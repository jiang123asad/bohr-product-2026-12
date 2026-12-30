#!/usr/bin/env python3
"""G01 - series-figure style normalisation.

Reads a real /input/case.json plus the SVG figures it references, then writes
corrected SVGs, PNG previews, a reusable style configuration and a per-element
style report under /app/output.

The engine never redraws data.  It only changes presentation attributes (root
canvas/viewBox, fonts, sizes, stroke widths, colours, panel labels) and records
the geometry signature of every data element before and after.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from collections import Counter, OrderedDict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import figurekit as fk  # noqa: E402

CHALLENGE_ID = "challenge-c6011c12"

DEFAULTS = {
    "canvas_mm": None,
    "margin_mm": 4.0,
    "font_family": "Arial",
    "font_fallback": ["Arial", "DejaVu Sans", "Liberation Sans", "Noto Sans", "sans-serif"],
    "font_sizes_pt": {"panel": 11.0, "title": 10.0, "axis": 9.0, "tick": 7.5, "annotation": 8.0},
    "line_widths_pt": {"axis": 0.8, "data": 1.0, "guide": 0.5, "other": 0.75},
    "palette": [],
    "panel_label_format": "A",
    "panel_label_position": "top-left",
    "export_dpi": 300,
    "text_color": "#222222",
    "background": "#ffffff",
}

ROLE_ORDER = ["panel", "title", "axis", "tick", "annotation"]


def deep_merge(base, update):
    out = dict(base)
    for k, v in (update or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        elif v is not None:
            out[k] = v
    return out


def normalise_style_spec(case):
    raw = {}
    for key in ("style", "style_spec", "target_style", "series_style", "figure_style"):
        v = fk.case_get(case, key)
        if isinstance(v, dict):
            raw = deep_merge(raw, v)
    cfg = fk.case_get(case, "config")
    if isinstance(cfg, dict) and isinstance(cfg.get("style"), dict):
        raw = deep_merge(raw, cfg["style"])
    # alias mapping
    spec = {}
    canvas = fk.case_get(raw, "canvas_mm", "canvas", "size_mm", "figure_size_mm")
    if isinstance(canvas, (list, tuple)) and len(canvas) >= 2:
        spec["canvas_mm"] = [float(canvas[0]), float(canvas[1])]
    elif isinstance(canvas, dict):
        w = fk.to_float(canvas.get("width_mm") or canvas.get("width"))
        h = fk.to_float(canvas.get("height_mm") or canvas.get("height"))
        if w and h:
            spec["canvas_mm"] = [w, h]
    w = fk.to_float(fk.case_get(raw, "width_mm", "width"))
    h = fk.to_float(fk.case_get(raw, "height_mm", "height"))
    if "canvas_mm" not in spec and w and h:
        spec["canvas_mm"] = [w, h]
    for src, dst in (("margin_mm", "margin_mm"), ("margin", "margin_mm")):
        v = fk.to_float(fk.case_get(raw, src))
        if v is not None:
            spec["margin_mm"] = v
    fam = fk.case_get(raw, "font_family", "font", "fonts")
    if isinstance(fam, str) and fam.strip():
        spec["font_family"] = fam.strip().strip("'\"")
    elif isinstance(fam, (list, tuple)) and fam:
        spec["font_family"] = str(fam[0])
        spec["font_fallback"] = [str(x) for x in fam]
    sizes = fk.case_get(raw, "font_sizes_pt", "font_sizes", "font_size_pt", "font_roles")
    if isinstance(sizes, (int, float)):
        spec["font_sizes_pt"] = {k: float(sizes) for k in ROLE_ORDER}
    elif isinstance(sizes, dict):
        clean = {}
        for k, v in sizes.items():
            if isinstance(v, dict):
                v = v.get("size_pt", v.get("size", v.get("pt")))
            fv = fk.to_float(v)
            if fv:
                clean[str(k)] = fv
        if clean:
            spec["font_sizes_pt"] = clean
    lws = fk.case_get(raw, "line_widths_pt", "line_widths", "line_width_pt", "line_width_roles")
    if isinstance(lws, (int, float)):
        spec["line_widths_pt"] = {k: float(lws) for k in ("axis", "data", "guide", "other")}
    elif isinstance(lws, dict):
        clean = {}
        for k, v in lws.items():
            if isinstance(v, dict):
                v = v.get("width_pt", v.get("width", v.get("pt")))
            fv = fk.to_float(v)
            if fv:
                clean[str(k)] = fv
        if clean:
            spec["line_widths_pt"] = clean
    pal = fk.case_get(raw, "palette", "colors", "colour_palette")
    if isinstance(pal, list) and pal:
        spec["palette"] = [str(x) for x in pal]
    for key in ("panel_label_format", "panel_labels", "panel_label"):
        v = fk.case_get(raw, key)
        if isinstance(v, str) and v:
            spec["panel_label_format"] = v
    dpi = fk.to_float(fk.case_get(raw, "export_dpi", "dpi", "output_dpi"))
    if dpi:
        spec["export_dpi"] = int(round(dpi))
    tc = fk.case_get(raw, "text_color", "font_color")
    if isinstance(tc, str):
        spec["text_color"] = tc
    for key in ("color_map", "colour_map", "series_colors", "series_color_map"):
        v = fk.case_get(raw, key)
        if isinstance(v, dict):
            spec["color_map"] = v
    return spec


def discover_figures(case, input_dir):
    entries = []
    candidates = []
    for key in ("figures", "figure_series", "series", "items", "svgs"):
        v = fk.case_get(case, key)
        if isinstance(v, list):
            candidates.extend(v)
        elif isinstance(v, dict):
            for name, sub in v.items():
                if isinstance(sub, dict):
                    sub = dict(sub)
                    sub.setdefault("name", name)
                    candidates.append(sub)
                elif isinstance(sub, str):
                    candidates.append({"name": name, "path": sub})
    if not candidates:
        for key in ("figure", "svg", "figure_svg", "series_dir", "figures_dir", "input_dir"):
            v = fk.case_get(case, key)
            if isinstance(v, str):
                p = fk.resolve_path(v, input_dir)
                if p and os.path.isdir(p):
                    for svg in fk.list_files(p, (".svg",)):
                        candidates.append({"path": svg})
                elif p and p.lower().endswith(".svg"):
                    candidates.append({"path": p})
    if not candidates:
        for svg in fk.list_files(input_dir, (".svg",), recursive=False):
            candidates.append({"path": svg})
        if not candidates:
            for svg in fk.list_files(input_dir, (".svg",), recursive=True):
                if "output" not in Path(svg).parts:
                    candidates.append({"path": svg})
    seen = set()
    for i, item in enumerate(candidates):
        if isinstance(item, str):
            item = {"path": item}
        if not isinstance(item, dict):
            continue
        p = None
        for k in ("path", "file", "svg", "src", "filename"):
            if item.get(k):
                p = fk.resolve_path(item[k], input_dir)
                break
        if not p or not os.path.isfile(p) or not p.lower().endswith(".svg"):
            continue
        rp = os.path.abspath(p)
        if rp in seen:
            continue
        seen.add(rp)
        entries.append({
            "index": len(entries) + 1,
            "name": str(item.get("name") or item.get("id") or Path(p).stem),
            "path": rp,
            "data": item.get("data") or item.get("dataset") or item.get("csv"),
            "panel_label": item.get("panel_label") or item.get("panel"),
        })
    return entries


NUMERIC_TICK_RE = re.compile(
    r"^[−\-+]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][−\-+]?\d+)?"
    r"(?:[x×]10(?:\^?[−\-]?\{?\d+\}?|[⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+))?%?$"
    r"|^[−\-+]?10(?:\^?\{?[−\-+]?\d+\}?|[⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+)%?$")


def is_numeric_tick(txt):
    s = re.sub(r"\s+", "", str(txt or "").replace("°", ""))
    return bool(s and NUMERIC_TICK_RE.match(s))


def role_of(t, frame, content):
    """Return (role, basis) for a text element.

    A tick label must be numeric as a whole: an axis title such as
    ``2θ (degree)`` starts with a digit but is still an axis title.  The basis
    string records why the role was chosen so ambiguous assignments can be
    listed separately in the per-figure evidence and anomalies.
    """
    txt = t["text"].strip()
    bb = t["bbox"] or (t["x"], t["y"], t["x"], t["y"])
    cx, cy = (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2
    if content:
        cw = max(1e-6, content[2] - content[0])
        ch = max(1e-6, content[3] - content[1])
        in_topleft = (bb[0] - content[0] < 0.25 * cw and bb[1] - content[1] < 0.25 * ch)
    else:
        in_topleft = False
    if re.match(r"^[\(\[]?[A-Za-z][\)\]]?[.:]?$", txt) and in_topleft:
        return "panel", "single-letter-top-left"
    numeric = is_numeric_tick(txt)
    if frame:
        fb = frame["bbox"]
        if cy < fb[1] - 1 and not in_topleft:
            return "title", "above-plot-frame"
        if cy > fb[3] + 1 or cx < fb[0] - 1 or bb[0] > fb[2] + 1:
            if numeric:
                return "tick", "numeric-outside-plot-frame"
            if len(txt) > 1:
                return "axis", "axis-title-outside-plot-frame"
            return "tick", "short-label-outside-plot-frame"
        if fb[0] - 1 <= cx <= fb[2] + 1 and fb[1] - 1 <= cy <= fb[3] + 1:
            if numeric and (bb[1] >= fb[3] - 1 or bb[2] <= fb[0] + 1):
                return "tick", "numeric-at-plot-edge"
            return "annotation", "inside-plot-annotation"
    if numeric:
        return "tick", "numeric-no-frame"
    if t["size_pt"] <= 6.5:
        return "tick", "small-text-no-frame"
    return "annotation", "fallback-annotation"


def classify_line_role(doc, el, props, frame, tag):
    """Assign a stroked element to axis / data / guide / other with a basis."""
    fb = frame["bbox"] if frame else None
    if frame and el is frame.get("element"):
        return "axis", "plot-frame"
    dash = props.get("stroke-dasharray")
    if dash and str(dash).strip().lower() not in ("none", "0"):
        return "guide", "dashed-stroke"
    bb = doc.bbox(el)
    if fb and bb:
        fw, fh = max(1e-6, fb[2] - fb[0]), max(1e-6, fb[3] - fb[1])
        w, h = bb[2] - bb[0], bb[3] - bb[1]
        if tag == "line":
            near_h = min(abs(bb[1] - fb[1]), abs(bb[1] - fb[3]))
            near_v = min(abs(bb[0] - fb[0]), abs(bb[0] - fb[2]))
            if (w >= 0.75 * fw and h <= 2 and near_h <= 0.03 * fh) or \
                    (h >= 0.75 * fh and w <= 2 and near_v <= 0.03 * fw):
                return "axis", "axis-line-at-frame"
            if (w >= 0.85 * fw and h <= 2) or (h >= 0.85 * fh and w <= 2):
                return "guide", "full-span-reference-line"
        inside = (bb[0] >= fb[0] - 2 and bb[1] >= fb[1] - 2 and
                  bb[2] <= fb[2] + 2 and bb[3] <= fb[3] + 2)
        if inside:
            if tag == "rect":
                if w < 0.9 * fw and h < 0.9 * fh:
                    return "data", "inside-plot-rect"
            elif tag in ("path", "polyline", "polygon", "circle", "ellipse", "line"):
                return "data", "inside-plot-mark"
    return "other", "nearest-width-ladder"


def quantise(value, targets):
    return min(targets, key=lambda x: abs(x - value))


def data_signature(doc):
    sig = []
    for el in doc.root.iter():
        tag = fk.local_name(el.tag)
        if tag in ("path", "polyline", "polygon", "line", "circle", "ellipse", "rect", "image"):
            if tag == "rect":
                # a page background rect carries no scientific data
                props = doc.computed(el)
                bb = doc.bbox(el)
                vx, vy, vw, vh = doc.size["viewbox"]
                area = max(0.0, (bb[2] - bb[0]) * (bb[3] - bb[1])) if bb else 0.0
                if el.get("id") == "series-bg":
                    continue
                if bb and area >= 0.85 * vw * vh and \
                        (fk.parse_color(props.get("fill"))[0] in (None, "#ffffff")):
                    continue
            sig.append([tag, el.get("id") or "", el.get("d") or "", el.get("points") or "",
                        el.get("x") or "", el.get("y") or "", el.get("x1") or "", el.get("y1") or "",
                        el.get("x2") or "", el.get("y2") or "", el.get("width") or "",
                        el.get("height") or "", el.get("cx") or "", el.get("cy") or "",
                        el.get("r") or ""])
    return fk.sha256_bytes(json.dumps(sig, ensure_ascii=False).encode("utf-8")), len(sig)


def panel_label_text(seq, fmt):
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    base = letters[(seq - 1) % 26]
    if fmt in ("a", "lower", "(a)", "lower-paren"):
        base = base.lower()
    if fmt in ("(A)", "paren", "(a)", "lower-paren"):
        return f"({base})"
    if fmt in ("A.", "dot", "a.", "lower-dot"):
        return f"{base}."
    return base


def style_stats(doc):
    texts = doc.texts()
    families = sorted({t["family"].split(",")[0].strip().strip("'\"") for t in texts if t["family"]})
    sizes = sorted({round(t["size_pt"], 2) for t in texts})
    widths = []
    colors = set()
    for el in doc.root.iter():
        tag = fk.local_name(el.tag)
        if tag not in ("path", "line", "polyline", "polygon", "circle", "ellipse", "rect"):
            continue
        props = doc.computed(el)
        if tag != "text":
            for key in ("fill", "stroke"):
                c, a = fk.parse_color(props.get(key))
                if c and a > 0:
                    colors.add(c)
        sw = fk.to_float(props.get("stroke-width"))
        if sw:
            widths.append(round(sw * doc.size["pt_per_unit"], 3))
    return {"font_families": families, "font_sizes_pt": sizes,
            "stroke_widths_pt": sorted(set(widths)), "colors": sorted(colors),
            "n_texts": len(texts),
            "canvas_mm": [round(doc.size["mm_w"], 3), round(doc.size["mm_h"], 3)]}


def normalise_figure(entry, spec, out_dir):
    doc = fk.SVGDocument(entry["path"])
    before = style_stats(doc)
    texts_before = doc.texts()
    original_pt = {id(t["element"]): t["size_pt"] for t in texts_before}
    original_family = {id(t["element"]): t["family"] for t in texts_before}
    data_hash_before, n_data = data_signature(doc)
    content = doc.doc_bbox()
    vx, vy, vw, vh = doc.size["viewbox"]
    if content is None:
        content = (vx, vy, vx + vw, vy + vh)
    cw, ch = content[2] - content[0], content[3] - content[1]
    target_w, target_h = spec["canvas_mm"] if spec.get("canvas_mm") else (doc.size["mm_w"], doc.size["mm_h"])
    margin = float(spec.get("margin_mm") or 0)
    changes = []

    # ---- canvas + viewBox: uniform scale, content centred, no distortion
    fit_w = max(1e-6, target_w - 2 * margin)
    fit_h = max(1e-6, target_h - 2 * margin)
    scale_mm_per_unit = doc.size["mm_w"] / vw if vw else 1.0
    content_w_mm = cw * scale_mm_per_unit
    content_h_mm = ch * scale_mm_per_unit
    if content_w_mm > 0 and content_h_mm > 0:
        k = min(fit_w / content_w_mm, fit_h / content_h_mm)
        new_vw = target_w / (scale_mm_per_unit * k)
        new_vh = target_h / (scale_mm_per_unit * k)
    else:
        new_vw, new_vh = vw, vh
    cx, cy = (content[0] + content[2]) / 2, (content[1] + content[3]) / 2
    new_vx, new_vy = cx - new_vw / 2, cy - new_vh / 2
    old_canvas = [round(doc.size["mm_w"], 3), round(doc.size["mm_h"], 3)]
    doc.set_physical_size(target_w, target_h)
    doc.set_viewbox(new_vx, new_vy, new_vw, new_vh)
    changes.append({"category": "canvas", "element": "svg", "selector": "svg",
                    "before": {"width_mm": old_canvas[0], "height_mm": old_canvas[1],
                               "viewBox": [vx, vy, vw, vh]},
                    "after": {"width_mm": round(target_w, 3), "height_mm": round(target_h, 3),
                              "viewBox": [round(new_vx, 3), round(new_vy, 3),
                                          round(new_vw, 3), round(new_vh, 3)]},
                    "reason": "uniformly fit content into the series canvas and margin; data geometry untouched"})

    # white background (insert only when missing)
    has_bg = False
    for el in list(doc.root):
        if fk.local_name(el.tag) == "rect":
            bb = doc.bbox(el)
            if bb and bb[0] <= new_vx + 1e-6 and bb[1] <= new_vy + 1e-6 and \
                    bb[2] >= new_vx + new_vw - 1e-6 and bb[3] >= new_vy + new_vh - 1e-6:
                has_bg = True
                break
    if not has_bg:
        bg = fk.ET.Element(f"{{{fk.SVG_NS}}}rect", {
            "id": "series-bg", "x": f"{new_vx:.4f}", "y": f"{new_vy:.4f}",
            "width": f"{new_vw:.4f}", "height": f"{new_vh:.4f}",
            "fill": spec.get("background", "#ffffff")})
        idx = 0
        for i, child in enumerate(list(doc.root)):
            if fk.local_name(child.tag) in ("defs", "style", "metadata"):
                idx = i + 1
        doc.root.insert(idx, bg)
        changes.append({"category": "background", "element": "series-bg", "selector": "#series-bg",
                        "before": None, "after": spec.get("background", "#ffffff"),
                        "reason": "series figures need an opaque white page"})

    pt_per_unit = doc.size["pt_per_unit"]
    texts = doc.texts()
    frame = fk.find_plot_box(doc)
    content_after = doc.doc_bbox() or content
    families = [spec["font_family"]] + [f for f in spec.get("font_fallback", []) if f != spec["font_family"]]
    family_value = ", ".join(f'"{f}"' if " " in f else f for f in families)
    target_sizes = spec["font_sizes_pt"]
    raw_roles = [role_of(t, frame, content_after) for t in texts]
    legend_idx = set()
    if "legend" in target_sizes:
        ann_idx = [i for i, (r, b) in enumerate(raw_roles)
                   if r == "annotation" and b == "inside-plot-annotation"]
        cur_vw = doc.size["viewbox"][2]
        for i in ann_idx:
            xi = texts[i]["x"]
            if any(j != i and abs(texts[j]["x"] - xi) <= 0.02 * max(1.0, cur_vw)
                   for j in ann_idx):
                legend_idx.add(i)
    role_assignments = []
    role_by_el = {}
    role_basis_counts = Counter()
    for ti, t in enumerate(texts):
        el = t["element"]
        role, basis = raw_roles[ti]
        if ti in legend_idx:
            role, basis = "legend", "aligned-inside-plot-text"
        role_by_el[id(el)] = role
        role_basis_counts[basis] += 1
        target_pt = float(target_sizes.get(role, target_sizes.get("annotation", 8)))
        before_pt = round(original_pt.get(id(el), t["size_pt"]), 3)
        before_family = original_family.get(id(el), t["family"])
        new_size_user = target_pt / pt_per_unit if pt_per_unit else target_pt
        fk.set_style_prop(el, "font-size", f"{new_size_user:.4f}px")
        fk.set_style_prop(el, "font-family", family_value)
        if role == "panel":
            fk.set_style_prop(el, "font-weight", "bold")
        if spec.get("text_color") and role != "panel":
            fk.set_style_prop(el, "fill", spec["text_color"])
        changed_size = abs(before_pt - target_pt) > 0.05
        changed_family = (before_family.split(",")[0].strip().strip("'\"") != spec["font_family"])
        if changed_size or changed_family:
            changes.append({"category": "font", "element": t["id"] or "text", "selector": fk.element_selector(el),
                            "role": role, "before": {"family": before_family, "size_pt": before_pt},
                            "after": {"family": family_value, "size_pt": target_pt},
                            "reason": "normalise typography to the series style"})
        role_assignments.append({
            "element": t["id"] or "text", "selector": fk.element_selector(el),
            "text": t["text"].strip()[:80], "role": role, "basis": basis,
            "before": {"family": before_family, "size_pt": before_pt},
            "after": {"family": family_value, "size_pt": target_pt},
            "changed": bool(changed_size or changed_family),
        })

    # line widths on stroked, non-text leaves, by role (axis / data / guide / other)
    lw_map = {str(k).lower(): float(v) for k, v in spec["line_widths_pt"].items() if fk.to_float(v)}
    targets_w = sorted(set(lw_map.values())) or [0.75]
    role_widths = {}
    line_roles_count = Counter()
    line_basis_counts = Counter()
    line_assignments = []
    for el in doc.root.iter():
        tag = fk.local_name(el.tag)
        if tag not in ("path", "line", "polyline", "polygon", "circle", "ellipse", "rect"):
            continue
        props = doc.computed(el)
        c, a = fk.parse_color(props.get("stroke"))
        if not c or a <= 0:
            continue
        sw = fk.to_float(props.get("stroke-width"))
        if sw is None or sw <= 0:
            continue
        cur_pt = sw * pt_per_unit
        role, basis = classify_line_role(doc, el, props, frame, tag)
        line_roles_count[role] += 1
        line_basis_counts[basis] += 1
        target_pt = lw_map.get(role)
        if target_pt is None:
            target_pt = quantise(cur_pt, targets_w)
        needed = abs(target_pt - cur_pt) >= (0.005 if role in lw_map else 0.04)
        observed = cur_pt
        if needed:
            fk.set_style_prop(el, "stroke-width", f"{target_pt / pt_per_unit:.4f}")
            observed = target_pt
            changes.append({"category": "line_width", "element": el.get("id") or "path",
                            "selector": fk.element_selector(el),
                            "role": role, "basis": basis,
                            "before": round(cur_pt, 3), "after": round(target_pt, 3),
                            "reason": "set stroke width to the series width for this element role"})
        role_widths.setdefault(role, []).append(round(observed, 2))
        line_assignments.append({"element": el.get("id") or tag,
                                 "selector": fk.element_selector(el),
                                 "role": role, "basis": basis,
                                 "before_pt": round(cur_pt, 3),
                                 "after_pt": round(target_pt, 3),
                                 "changed": bool(needed)})
    role_line_widths = {r: sorted(set(v)) for r, v in role_widths.items()}

    # colours: snap near-duplicates, apply explicit mapping, then palette
    color_map = {}
    for k, v in (spec.get("color_map") or {}).items():
        ck, _ = fk.parse_color(k)
        cv, _ = fk.parse_color(v)
        if ck and cv:
            color_map[ck.lower()] = cv.lower()
    reps = []
    colors = []
    for el in doc.root.iter():
        tag = fk.local_name(el.tag)
        if tag not in ("path", "line", "polyline", "polygon", "circle", "ellipse", "rect"):
            continue
        props = doc.computed(el)
        for key in ("fill", "stroke"):
            c, a = fk.parse_color(props.get(key))
            if c and a > 0:
                colors.append((el, key, c.lower()))
    for c in sorted({x[2] for x in colors}):
        applied = color_map.get(c)
        if not applied:
            near = [r for r in reps if fk.color_distance(c, r) < 18]
            if near:
                applied = near[0]
            else:
                reps.append(c)
        if applied and applied != c:
            for el, key, cc in colors:
                if cc == c:
                    props = doc.computed(el)
                    fk.set_style_prop(el, key, applied)
                    changes.append({"category": "color", "element": el.get("id") or "shape",
                                    "selector": fk.element_selector(el), "attribute": key,
                                    "before": c, "after": applied,
                                    "reason": "map colour to the series palette"})

    # panel label: normalise existing or add one
    panel_fmt = spec.get("panel_label_format", "A")
    seq = entry.get("index", 1)
    label = panel_label_text(seq, panel_fmt)
    panel_label_value = label
    panel_label_added = False
    panel_els = []
    for t in doc.texts():
        if re.match(r"^[\(\[]?[A-Za-z][\)\]]?[.:]?$", t["text"].strip()):
            bb = t["bbox"] or (t["x"], t["y"], t["x"], t["y"])
            if bb[0] - content_after[0] < 0.3 * max(1e-6, content_after[2] - content_after[0]) and \
                    bb[1] - content_after[1] < 0.3 * max(1e-6, content_after[3] - content_after[1]):
                panel_els.append(t)
    if panel_els:
        t = panel_els[0]
        el = t["element"]
        before_txt = t["text"].strip()
        el.text = label
        size_user = target_sizes.get("panel", 11) / pt_per_unit
        fk.set_style_prop(el, "font-size", f"{size_user:.4f}px")
        fk.set_style_prop(el, "font-weight", "bold")
        fk.set_style_prop(el, "font-family", family_value)
        if before_txt != label:
            changes.append({"category": "panel_label", "element": t["id"] or "panel",
                            "selector": fk.element_selector(el), "before": before_txt,
                            "after": label, "reason": "normalise panel-label format"})
    else:
        x = content_after[0]
        y = content_after[1] + target_sizes.get("panel", 11) / pt_per_unit
        el = fk.ET.SubElement(doc.root, f"{{{fk.SVG_NS}}}text", {
            "id": "panel-label", "x": f"{x:.4f}", "y": f"{y:.4f}",
            "font-family": family_value, "font-size": f"{target_sizes.get('panel', 11) / pt_per_unit:.4f}",
            "font-weight": "bold", "fill": spec.get("text_color", "#222222"),
            "text-anchor": "start"})
        el.text = label
        panel_label_added = True
        changes.append({"category": "panel_label", "element": "panel-label", "selector": "#panel-label",
                        "before": None, "after": label,
                        "reason": "series figures require a panel label"})

    after = style_stats(doc)
    data_hash_after, n_after = data_signature(doc)
    data_preserved = data_hash_before == data_hash_after and n_data == n_after

    # per-role typography actually present after normalisation
    after_texts = doc.texts()
    role_sizes = {}
    for t in after_texts:
        role = role_by_el.get(id(t["element"]), "annotation")
        role_sizes.setdefault(role, []).append(round(t["size_pt"], 2))
    role_font_sizes = {r: sorted(set(v)) for r, v in role_sizes.items()}
    text_role_counts = Counter(role_by_el.values())

    stem = fk.safe_name(entry["name"], Path(entry["path"]).stem)
    out_svg = os.path.join(out_dir, "figures", stem + ".svg")
    doc.save(out_svg)
    png_info = None
    out_png = os.path.join(out_dir, "figures", stem + ".png")
    try:
        png_info = fk.render_svg_to_png(out_svg, out_png, dpi=spec["export_dpi"])
    except Exception as exc:  # noqa: BLE001
        png_info = {"error": str(exc)}
    # alias for single-figure contracts
    if entry.get("alias_figure"):
        try:
            doc.save(os.path.join(out_dir, "figure.svg"))
            fk.render_svg_to_png(os.path.join(out_dir, "figure.svg"),
                                 os.path.join(out_dir, "figure.png"), dpi=spec["export_dpi"])
        except Exception:
            pass

    anomalies = []
    if frame is None:
        anomalies.append({"figure": entry["name"], "category": "axes", "severity": "warning",
                          "status": "flagged",
                          "detail": "no axis frame detected; axis/tick roles and axis line width were not verified"})
    fallback_texts = [a for a in role_assignments if a["basis"] == "fallback-annotation"]
    if fallback_texts:
        anomalies.append({"figure": entry["name"], "category": "text-role", "severity": "warning",
                          "status": "flagged",
                          "detail": f"{len(fallback_texts)} text element(s) got the annotation fallback role",
                          "items": [a["text"][:60] for a in fallback_texts[:10]]})
    other_lines = [a for a in line_assignments if a["role"] == "other"]
    if other_lines:
        anomalies.append({"figure": entry["name"], "category": "line-role", "severity": "info",
                          "status": "flagged",
                          "detail": (f"{len(other_lines)} stroked element(s) used the nearest width ladder "
                                     "instead of a named axis/data/guide role"),
                          "items": [a["selector"] for a in other_lines[:10]]})
    if spec.get("palette"):
        palette = {fk.parse_color(c)[0] for c in spec["palette"] if fk.parse_color(c)[0]}
        allowed = palette | {fk.parse_color(spec.get("text_color") or "#222222")[0],
                             fk.parse_color(spec.get("background") or "#ffffff")[0]} - {None}
        off = [c for c in after["colors"] if c not in allowed]
        if off:
            anomalies.append({"figure": entry["name"], "category": "color", "severity": "info",
                              "status": "flagged",
                              "detail": (f"{len(off)} colour(s) kept because they are outside the supplied "
                                         "palette and no color_map maps them"),
                              "items": off})
    if (png_info or {}).get("error"):
        anomalies.append({"figure": entry["name"], "category": "render", "severity": "error",
                          "status": "unresolved", "detail": str(png_info["error"])})

    def _role_sizes_ok():
        for role, vals in role_font_sizes.items():
            target = float(target_sizes.get(role, target_sizes.get("annotation", 8)))
            if any(abs(v - target) > 0.05 for v in vals):
                return False
        return True

    def _role_widths_ok():
        for role, vals in role_line_widths.items():
            if role in lw_map:
                if any(abs(v - lw_map[role]) > 0.03 for v in vals):
                    return False
            elif any(all(abs(v - t) > 0.03 for t in targets_w) for v in vals):
                return False
        return True

    evidence = [
        {"check": "data-geometry", "ok": data_preserved,
         "detail": (f"{n_data} data element(s); signature before={data_hash_before[:16]} "
                    f"after={data_hash_after[:16]}")},
        {"check": "canvas",
         "ok": abs(doc.size["mm_w"] - target_w) < 0.05 and abs(doc.size["mm_h"] - target_h) < 0.05,
         "detail": f"{old_canvas[0]}x{old_canvas[1]} mm -> {target_w:g}x{target_h:g} mm"},
        {"check": "text-roles", "ok": True,
         "detail": ", ".join(f"{k}={v}" for k, v in sorted(text_role_counts.items()))},
        {"check": "role-font-sizes", "ok": _role_sizes_ok(),
         "detail": json.dumps(role_font_sizes, ensure_ascii=False, sort_keys=True)},
        {"check": "role-line-widths", "ok": _role_widths_ok(),
         "detail": json.dumps(role_line_widths, ensure_ascii=False, sort_keys=True)},
        {"check": "png", "ok": not (png_info or {}).get("error"),
         "detail": (f"renderer={png_info.get('renderer') if png_info else None} "
                    f"dpi={png_info.get('dpi') if png_info else None}")},
    ]
    return {
        "name": entry["name"], "source": entry["path"], "output_svg": out_svg,
        "output_png": out_png, "before": before, "after": after,
        "changes": changes, "data_elements": n_data,
        "data_signature_before": data_hash_before, "data_signature_after": data_hash_after,
        "data_preserved": data_preserved, "png": png_info,
        "panel_label": panel_label_value, "panel_label_added": panel_label_added,
        "role_assignments": role_assignments, "role_basis_counts": dict(role_basis_counts),
        "line_assignments": line_assignments, "line_role_counts": dict(line_roles_count),
        "line_basis_counts": dict(line_basis_counts),
        "role_font_sizes_pt": role_font_sizes, "role_line_widths_pt": role_line_widths,
        "axes": {"frame_detected": frame is not None,
                 "frame_source": frame.get("source") if frame else None,
                 "tick_labels": text_role_counts.get("tick", 0),
                 "axis_titles": text_role_counts.get("axis", 0),
                 "titles": text_role_counts.get("title", 0),
                 "panel_labels": text_role_counts.get("panel", 0),
                 "inside_plot_annotations": text_role_counts.get("annotation", 0),
                 "legend_candidates": text_role_counts.get("legend", 0)},
        "anomalies": anomalies, "evidence": evidence,
        "svg_sha256": fk.sha256(out_svg),
        "png_sha256": fk.sha256(out_png) if os.path.isfile(out_png) else None,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("positional", nargs="*", help="optional <case.json> <out_dir>")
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
    result = fk.base_result(case, CHALLENGE_ID, status="error",
                            summary="No figures processed.")
    result["sources"].append(fk.source_entry(input_path, "case"))
    if not os.path.isfile(input_path) or case.get("_case_read_error"):
        result["uncertainty"].append("case.json missing or unreadable; no figures were touched")
        fk.finalize(result, out_dir, fk.Validation(), [])
        print("ERROR: case.json missing")
        return 1

    spec = deep_merge(DEFAULTS, normalise_style_spec(case))
    figures = discover_figures(case, input_dir)
    if not figures:
        result["status"] = "empty"
        result["summary"] = "The case contains no readable SVG figures."
        result["uncertainty"].append("no .svg figure found next to case.json or in the declared figure list")
        fk.finalize(result, out_dir, fk.Validation(), [])
        print("EMPTY: no SVG figures")
        return 0
    # one figure: also emit figure.svg / figure.png
    for e in figures:
        e["alias_figure"] = len(figures) == 1
    case_anomalies = []
    if not spec.get("canvas_mm"):
        sizes = []
        for e in figures:
            try:
                d = fk.SVGDocument(e["path"])
                sizes.append((round(d.size["mm_w"], 2), round(d.size["mm_h"], 2)))
            except Exception:
                continue
        if sizes:
            spec["canvas_mm"] = list(Counter(sizes).most_common(1)[0][0])
        else:
            spec["canvas_mm"] = [180.0, 120.0]
            result["uncertainty"].append("no canvas size in the case; used the 180x120 mm default")
            case_anomalies.append({"figure": None, "category": "canvas", "severity": "warning",
                                   "status": "flagged",
                                   "detail": "no canvas size in the case; used the 180x120 mm default"})

    records = []
    artifacts = []
    val = fk.Validation()
    for entry in figures:
        try:
            rec = normalise_figure(entry, spec, out_dir)
            records.append(rec)
            result["sources"].append(fk.source_entry(entry["path"], "svg"))
            artifacts.append(fk.artifact_entry(rec["output_svg"], "svg", "corrected series figure"))
            artifacts.append(fk.artifact_entry(rec["output_png"], "png", "preview rendered from corrected SVG"))
            if not rec["data_preserved"]:
                val.check(f"data-preserved:{entry['name']}", False,
                          "data-element geometry signature changed")
            if rec["png"].get("error"):
                val.warn(f"png:{entry['name']}", False, rec["png"]["error"])
            for ev in rec.get("evidence") or []:
                if ev["check"] in ("data-geometry", "canvas", "role-font-sizes", "role-line-widths", "png"):
                    val.check(f"fig:{entry['name']}:{ev['check']}", bool(ev.get("ok")),
                              ev.get("detail", ""))
        except Exception as exc:  # noqa: BLE001
            val.check(f"figure:{entry.get('name')}", False, f"{type(exc).__name__}: {exc}")
            result["uncertainty"].append(f"figure {entry.get('name')} failed: {exc}")

    # cross-figure consistency, including per-role font sizes and line widths
    def union(key):
        out = set()
        for r in records:
            v = r["after"].get(key, [])
            out.update(v if isinstance(v, list) else [v])
        return sorted(out)
    role_font_union = {}
    role_line_union = {}
    for r in records:
        for role, vals in r["role_font_sizes_pt"].items():
            role_font_union.setdefault(role, set()).update(vals)
        for role, vals in r["role_line_widths_pt"].items():
            role_line_union.setdefault(role, set()).update(vals)
    role_font_union = {k: sorted(v) for k, v in sorted(role_font_union.items())}
    role_line_union = {k: sorted(v) for k, v in sorted(role_line_union.items())}
    consistency = {
        "canvas_mm": sorted({tuple(r["after"]["canvas_mm"]) for r in records}),
        "font_families": union("font_families"),
        "font_sizes_pt": union("font_sizes_pt"),
        "stroke_widths_pt": union("stroke_widths_pt"),
        "colors": union("colors"),
        "role_font_sizes_pt": role_font_union,
        "role_line_widths_pt": role_line_union,
        "panel_labels": [r.get("panel_label") for r in records],
        "axes": {r["name"]: r["axes"] for r in records},
        "all_panel_labels": all(bool(r.get("panel_label")) for r in records),
    }
    val.check("canvas-uniform", len(consistency["canvas_mm"]) <= 1,
              f"{len(consistency['canvas_mm'])} canvas sizes")
    val.check("font-family-uniform", len(consistency["font_families"]) <= 1,
              f"families={consistency['font_families']}")
    expected_sizes = sorted({round(float(v), 2) for v in spec["font_sizes_pt"].values()})
    val.check("font-sizes-in-ladder",
              all(any(abs(s - t) <= 0.05 for t in expected_sizes)
                  for s in consistency["font_sizes_pt"]),
              f"sizes={consistency['font_sizes_pt']} ladder={expected_sizes}")
    role_size_ok = True
    role_size_detail = []
    for role, vals in role_font_union.items():
        target = float(spec["font_sizes_pt"].get(role, spec["font_sizes_pt"].get("annotation", 8)))
        ok = len(vals) == 1 and abs(vals[0] - target) <= 0.05
        role_size_ok = role_size_ok and ok
        role_size_detail.append(f"{role}={vals} target={target}")
    val.check("role-font-sizes-uniform", role_size_ok, "; ".join(role_size_detail))
    lw_map = {str(k).lower(): float(v) for k, v in spec["line_widths_pt"].items() if fk.to_float(v)}
    ladder = sorted({round(float(v), 2) for v in spec["line_widths_pt"].values()})
    widths_ok = all(any(abs(w - t) <= 0.02 for t in ladder) for w in consistency["stroke_widths_pt"])
    val.check("line-widths-in-ladder", widths_ok,
              f"widths={consistency['stroke_widths_pt']} ladder={ladder}")
    role_width_ok = True
    role_width_detail = []
    for role, vals in role_line_union.items():
        if role in lw_map:
            ok = len(vals) == 1 and abs(vals[0] - lw_map[role]) <= 0.03
        else:
            ok = all(any(abs(v - t) <= 0.03 for t in ladder) for v in vals)
        role_width_ok = role_width_ok and ok
        role_width_detail.append(f"{role}={vals} target={lw_map.get(role, 'ladder')}")
    val.check("role-line-widths-uniform", role_width_ok, "; ".join(role_width_detail))
    expected_labels = [panel_label_text(i + 1, spec["panel_label_format"]) for i in range(len(records))]
    actual_labels = [r.get("panel_label") for r in records]
    val.check("panel-labels-uniform", actual_labels == expected_labels,
              f"expected={expected_labels} actual={actual_labels}")
    frames = [r["axes"]["frame_detected"] for r in records]
    val.warn("axes-frame-consistent", len(set(frames)) <= 1, f"frame detected per figure={frames}")
    if spec.get("palette"):
        pal = {fk.parse_color(c)[0] for c in spec["palette"] if fk.parse_color(c)[0]}
        allowed = pal | {fk.parse_color(spec.get("text_color"))[0],
                         fk.parse_color(spec.get("background"))[0]} - {None}
        off = [c for c in consistency["colors"] if c not in allowed]
        val.warn("colors-within-palette", not off, f"off-palette colours kept: {off}")
    val.check("data-preserved-all", all(r["data_preserved"] for r in records),
              "one or more figures changed their data geometry")
    val.check("png-rendered", all(not r["png"].get("error") for r in records),
              "PNG preview missing for at least one figure")

    style = {
        "schema": "bohrium-graphics/series-style@1",
        "challenge_id": CHALLENGE_ID,
        "version": fk.SKILL_VERSION,
        "canvas_mm": spec["canvas_mm"],
        "margin_mm": spec["margin_mm"],
        "font_family": spec["font_family"],
        "font_stack": [spec["font_family"]] + spec.get("font_fallback", []),
        "font_sizes_pt": spec["font_sizes_pt"],
        "line_widths_pt": spec["line_widths_pt"],
        "text_roles": ROLE_ORDER + (["legend"] if "legend" in spec["font_sizes_pt"] else []),
        "line_roles": ["axis", "data", "guide", "other"],
        "palette": spec.get("palette", []),
        "panel_label_format": spec["panel_label_format"],
        "export_dpi": spec["export_dpi"],
        "background": spec.get("background", "#ffffff"),
        "text_color": spec.get("text_color", "#222222"),
        "color_map": spec.get("color_map", {}),
        "reuse_rules": [
            "Keep each figure's data coordinates and content geometry; only presentation attributes are normalised.",
            "Fit content uniformly into the canvas minus the declared margin; never stretch one axis.",
            "Reuse font_sizes_pt by role (panel/title/axis/tick/annotation); a tick label must be numeric as a whole.",
            "Set stroke width by element role: axis frame/axis lines -> axis, marks inside the plot -> data, dashed strokes -> guide, other -> nearest width ladder.",
            "Map colours through color_map when a semantic series mapping is known; otherwise only snap near-duplicate shades.",
            "Keep panel labels top-left, same format, bold, panel size.",
            "Carry this style.json forward unchanged for added or replaced figures; re-run run.py and validate.py on the enlarged series.",
        ],
        "figures": [{"name": r["name"], "source": r["source"],
                     "output": fk.rel(r["output_svg"], out_dir),
                     "panel_label": r.get("panel_label"),
                     "data_preserved": r["data_preserved"]} for r in records],
    }

    # fixed issues (one row per figure/category) and unresolved/flagged anomalies kept apart
    issue_fix_text = {
        "canvas": "fit content uniformly into the series canvas and margin without touching data coordinates",
        "background": "insert an opaque page background rect",
        "font": "set font family and role-appropriate size to the series typography",
        "line_width": "set stroke width to the series width for the element role",
        "color": "map a near-duplicate or declared colour to its series representative",
        "panel_label": "normalise or add the panel label in the series format",
    }
    issues = []
    for rec in records:
        groups = OrderedDict()
        for ch in rec["changes"]:
            groups.setdefault(ch.get("category", "other"), []).append(ch)
        for cat, items in groups.items():
            issues.append({
                "id": f"ISS-{len(issues) + 1:03d}",
                "figure": rec["name"],
                "category": cat,
                "status": "fixed",
                "count": len(items),
                "fix": issue_fix_text.get(cat, "normalise to the series style"),
                "examples": [{"element": c.get("element"), "before": c.get("before"),
                              "after": c.get("after")} for c in items[:12]],
                "examples_truncated": len(items) > 12,
                "full_detail": "style_report.json",
            })
    anomalies = list(case_anomalies)
    for rec in records:
        anomalies.extend(rec.get("anomalies") or [])
    for entry in figures:
        declared = entry.get("data")
        if not declared:
            continue
        dp = fk.resolve_path(declared, input_dir)
        if dp and os.path.isfile(dp):
            result["sources"].append(fk.source_entry(dp, "data"))
        else:
            result["missing"].append(f"declared data file not found: {declared}")
            anomalies.append({"figure": entry["name"], "category": "data", "severity": "warning",
                              "status": "flagged",
                              "detail": f"declared data file not found: {declared}"})

    report = {
        "schema": "bohrium-graphics/style-report@1",
        "challenge_id": CHALLENGE_ID,
        "case_id": fk.case_id_of(case),
        "style_spec": spec,
        "figures": records,
        "consistency": consistency,
        "issues": issues,
        "anomalies": anomalies,
        "summary": {
            "figures": len(records),
            "changes": sum(len(r["changes"]) for r in records),
            "issue_groups": len(issues),
            "anomalies": len(anomalies),
            "data_elements_checked": sum(r["data_elements"] for r in records),
            "data_preserved_all": all(r["data_preserved"] for r in records),
            "renderers": sorted({r["png"].get("renderer") for r in records if r["png"].get("renderer")}),
        },
        "uncertainty": [],
    }
    if not spec.get("color_map"):
        report["uncertainty"].append(
            "No semantic color_map was supplied: only near-duplicate shades merged; "
            "different hues were preserved rather than guessed onto another series.")
    if len(consistency["canvas_mm"]) <= 1:
        aspect_note = ("Canvas normalisation changes the physical scale and viewBox, not the "
                       "data coordinates of any element.")
        report["uncertainty"].append(aspect_note)
    if anomalies:
        report["uncertainty"].append(
            f"{len(anomalies)} flagged item(s) are listed separately in anomalies; "
            "they were not silently treated as passed checks.")
    fk.write_json(os.path.join(out_dir, "style.json"), style)
    fk.write_json(os.path.join(out_dir, "style_report.json"), report)
    issues_doc = {
        "schema": "bohrium-graphics/issues@1",
        "challenge_id": CHALLENGE_ID,
        "case_id": fk.case_id_of(case),
        "fixed": issues,
        "anomalies": anomalies,
        "summary": {
            "fixed_groups": len(issues),
            "element_changes": sum(i["count"] for i in issues),
            "anomalies": len(anomalies),
            "unresolved": sum(1 for a in anomalies if a.get("status") == "unresolved"),
        },
    }
    fk.write_json(os.path.join(out_dir, "issues.json"), issues_doc)
    artifacts.append(fk.artifact_entry(os.path.join(out_dir, "style.json"), "json",
                                       "reusable style configuration"))
    artifacts.append(fk.artifact_entry(os.path.join(out_dir, "style_report.json"), "json",
                                       "per-element style report"))
    artifacts.append(fk.artifact_entry(os.path.join(out_dir, "issues.json"), "json",
                                       "style issues, fixes and separately flagged anomalies"))
    # single-figure aliases
    if len(records) == 1:
        artifacts.append(fk.artifact_entry(os.path.join(out_dir, "figure.svg"), "svg", "single-figure alias"))
        artifacts.append(fk.artifact_entry(os.path.join(out_dir, "figure.png"), "png", "single-figure alias"))

    if any(a.get("status") == "unresolved" for a in anomalies):
        val.check("anomalies-resolved", False,
                  "one or more anomalies remain unresolved; see anomalies in result.json/issues.json")
    result["status"] = "ok" if val.ok else "partial"
    result["summary"] = (f"Normalised {len(records)} SVG figure(s): canvas, fonts, sizes, line widths, "
                         f"colours and panel labels; {sum(len(r['changes']) for r in records)} element changes; "
                         f"{len(issues)} issue group(s) fixed; {len(anomalies)} flagged; "
                         f"data signatures preserved={all(r['data_preserved'] for r in records)}.")
    result["style_summary"] = report["summary"]
    result["consistency"] = consistency
    result["uncertainty"].extend(report["uncertainty"])
    result["change_records"] = [{"at": fk.timestamp(), "action": "normalise_series",
                                 "version": fk.SKILL_VERSION, "figures": len(records)}]
    if not val.ok:
        result["uncertainty"].append("Validation found structural issues; see validation.errors.")

    # per-figure evidence and explicit output_contract values
    result["evidence"] = []
    for i, r in enumerate(records):
        result["evidence"].append({
            "claim": (f"{r['name']}: {len(r['changes'])} style change(s); data geometry preserved="
                      f"{r['data_preserved']} ({r['data_elements']} data elements); canvas "
                      f"{r['after']['canvas_mm']} mm"),
            "source": r["source"],
            "locator": (f"{fk.rel(r['output_svg'], out_dir)} sha256={r['svg_sha256']}; "
                        f"style_report.json#figures[{i}]"),
            "checks": r["evidence"],
        })
    result["evidence"].append({
        "claim": "output_contract fields filled from real outputs; every artifact carries a sha256",
        "source": "output_contract",
        "locator": "contract_compliance + artifacts",
        "checks": [{"check": "artifacts-hashed",
                    "ok": all(bool(a and a.get("sha256")) for a in artifacts),
                    "detail": f"{len(artifacts)} artifact(s)"}],
    })

    contract = fk.contract_copy(case)

    def _expected(key):
        if isinstance(contract, dict) and key in contract:
            return fk.contract_type_expectation(contract[key])
        return None

    svg_paths = [fk.rel(r["output_svg"], out_dir) for r in records]
    png_paths = [fk.rel(r["output_png"], out_dir) for r in records]
    style_cfg_obj = {
        "path": "style.json",
        "sha256": fk.sha256(os.path.join(out_dir, "style.json")),
        "style": style,
    }
    style_report_obj = {
        "path": "style_report.json",
        "sha256": fk.sha256(os.path.join(out_dir, "style_report.json")),
        "summary": report["summary"],
        "consistency": consistency,
        "figures": [{"name": r["name"], "output_svg": fk.rel(r["output_svg"], out_dir),
                     "output_png": fk.rel(r["output_png"], out_dir),
                     "data_preserved": r["data_preserved"],
                     "changes": len(r["changes"])} for r in records],
    }
    if _expected("figure_svg") == "string":
        result["figure_svg"] = svg_paths[0] if svg_paths else ""
    else:
        result["figure_svg"] = svg_paths
    if _expected("figure_png") == "string":
        result["figure_png"] = png_paths[0] if png_paths else ""
    else:
        result["figure_png"] = png_paths
    result["style_config"] = "style.json" if _expected("style_config") == "string" else style_cfg_obj
    result["style_report"] = "style_report.json" if _expected("style_report") == "string" else style_report_obj
    result["figures"] = [{
        "name": r["name"],
        "source": r["source"],
        "svg": fk.rel(r["output_svg"], out_dir),
        "png": fk.rel(r["output_png"], out_dir),
        "panel_label": r.get("panel_label"),
        "data_preserved": r["data_preserved"],
        "changes": len(r["changes"]),
        "data_elements": r["data_elements"],
    } for r in records]
    result["issues"] = issues
    result["anomalies"] = anomalies

    fk.finalize(result, out_dir, val, artifacts)

    # if an unexpected contract key could not be mapped, surface it as a flagged anomaly
    comp = result.get("contract_compliance") or {}
    if comp.get("unmapped"):
        for k in comp["unmapped"]:
            anomalies.append({"figure": None, "category": "contract", "severity": "warning",
                              "status": "flagged",
                              "detail": f"output_contract key {k!r} could not be mapped to an output"})
        result["anomalies"] = anomalies
        issues_doc["anomalies"] = anomalies
        issues_doc["summary"]["anomalies"] = len(anomalies)
        fk.write_json(os.path.join(out_dir, "issues.json"), issues_doc)
        for a in result.get("artifacts", []):
            if a.get("path") == "issues.json":
                a["sha256"] = fk.sha256(os.path.join(out_dir, "issues.json"))
                a["bytes"] = os.path.getsize(os.path.join(out_dir, "issues.json"))
        fk.write_json(os.path.join(out_dir, "result.json"), result)

    print(json.dumps({"status": result["status"], "figures": len(records),
                      "changes": report["summary"]["changes"],
                      "issues": len(issues), "anomalies": len(anomalies),
                      "contract_ok": bool(comp.get("ok")),
                      "validation_ok": val.ok}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
