#!/usr/bin/env python3
"""S01 - XRD two-panel figure self-check and repair.

Reads the figure package (data.json + figure.svg [+ figure.png]) and checks:
  * peak labels against the peak positions in data.json
  * sample names in labels / legend
  * standard-card (PDF) numbers
  * legend swatch colours vs. curve colours
  * axis limits / tick labels / axis titles
  * the experimental curve (when x/y arrays are supplied)

Only mismatched annotations are rewritten.  Curve geometry (`d`, `points`,
x/y arrays) is never touched; its hash is recorded before and after.  The PNG is
re-exported from the repaired SVG with a declared renderer.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import figurekit as fk  # noqa: E402

CHALLENGE_ID = "xrd-60bd1981"
CARD_RE = re.compile(r"(?:PDF|ICDD|JCPDS)?\s*#?\s*(\d{2}-\d{3}-\d{4})", re.I)
PEAK_HKL_RE = re.compile(r"\((\d{1,3}\s*[-\s]?\s*\d{0,2})\)")
NUM_RE = re.compile(r"[−\-+]?\d+(?:\.\d+)?")


def find_package(case, input_dir):
    for key in ("figure_package", "package_dir", "figure_dir", "input_dir", "package",
                "figure_package_dir", "data_dir"):
        p = fk.resolve_path(fk.case_get(case, key), input_dir)
        if p and os.path.isdir(p):
            return p
    # a directory containing data.json + figure.svg
    for root in (input_dir, os.path.join(input_dir, "figure_package"), os.path.join(input_dir, "package")):
        if os.path.isfile(os.path.join(root, "data.json")):
            return os.path.abspath(root)
    return input_dir


def find_file(case, input_dir, names, exts):
    for key in names:
        v = fk.case_get(case, key)
        if isinstance(v, str):
            if os.path.isabs(v):
                if os.path.isfile(v):
                    return os.path.abspath(v)
            else:
                direct = os.path.join(input_dir, v)
                if os.path.isfile(direct):
                    return os.path.abspath(direct)
    for n in ("data.json", "figure.svg", "figure.png"):
        p = os.path.join(input_dir, n)
        if os.path.isfile(p) and Path(p).suffix.lower() in exts:
            return p
    shallow = fk.list_files(input_dir, exts, recursive=False)
    if shallow:
        return shallow[0]
    deep = fk.list_files(input_dir, exts, recursive=True)
    return deep[0] if deep else None


def deep_get(obj, paths, default=None):
    for path in paths:
        cur = obj
        ok = True
        for part in path.split("."):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
                cur = cur[int(part)]
            else:
                ok = False
                break
        if ok and cur is not None:
            return cur
    return default


def as_list(v):
    if isinstance(v, list):
        return v
    if isinstance(v, dict):
        return [{"name": k, **(vv if isinstance(vv, dict) else {"peaks": vv})}
                for k, vv in v.items()]
    return []


def normalise_data(data):
    """Return a tolerant, documented view of an unknown XRD data.json."""
    if not isinstance(data, dict):
        data = {}
    axis = {}
    for key in ("axis", "axes", "plot", "settings"):
        if isinstance(data.get(key), dict):
            axis.update(data[key])
    xlim = deep_get(data, ["xlim", "x_range", "xrange", "axis.xlim", "axes.xlim",
                           "axis.x", "plot.xlim"])
    if isinstance(xlim, dict):
        xlim = [xlim.get("min"), xlim.get("max")]
    if not (isinstance(xlim, (list, tuple)) and len(xlim) >= 2):
        xlim = None
    xticks = deep_get(data, ["xticks", "x_ticks", "axis.xticks", "axes.xticks"])
    if isinstance(xticks, dict):
        xticks = xticks.get("values") or xticks.get("ticks")
    if not isinstance(xticks, list):
        xticks = None
    ylabel = deep_get(data, ["ylabel", "y_label", "axis.ylabel", "axes.ylabel"])
    xlabel = deep_get(data, ["xlabel", "x_label", "axis.xlabel", "axes.xlabel"]) or "2θ (degree)"
    samples = []
    raw_samples = None
    for key in ("samples", "series", "curves", "patterns", "datasets", "data"):
        v = data.get(key)
        if isinstance(v, (list, dict)) and v:
            raw_samples = v
            break
    for i, s in enumerate(as_list(raw_samples)):
        if not isinstance(s, dict):
            s = {"name": str(s)}
        name = None
        for k in ("name", "sample", "sample_name", "label", "id", "legend"):
            if isinstance(s.get(k), str) and s[k].strip():
                name = s[k].strip()
                break
        name = name or f"Sample {i + 1}"
        color = None
        for k in ("color", "colour", "line_color", "stroke", "hex", "color_hex"):
            if s.get(k):
                c, _ = fk.parse_color(s[k])
                if c:
                    color = c
                    break
        peaks = []
        raw_peaks = None
        for k in ("peaks", "peak_list", "reflections", "peak_positions", "markers", "peak_labels"):
            if isinstance(s.get(k), (list, dict)):
                raw_peaks = s[k]
                break
        if isinstance(raw_peaks, dict):
            # {position: label}
            raw_peaks = [{"x": k, "label": v} for k, v in raw_peaks.items()]
        for p in raw_peaks or []:
            if isinstance(p, (int, float)):
                peaks.append({"x": float(p), "label": None, "show": True})
            elif isinstance(p, dict):
                x = fk.to_float(p.get("x", p.get("position", p.get("two_theta", p.get("2theta")))))
                if x is None:
                    continue
                peaks.append({"x": x, "label": p.get("label") or p.get("hkl") or p.get("text"),
                              "show": bool(p.get("show", p.get("annotate", True))),
                              "y": fk.to_float(p.get("y", p.get("intensity"))),
                              "raw": p})
        card = None
        for k in ("card", "pdf_card", "standard_card", "card_no", "pdf", "reference", "pdf_number"):
            if s.get(k):
                m = CARD_RE.search(str(s[k]))
                card = m.group(1) if m else str(s[k])
                break
        curve = None
        for k in ("curve", "data", "xy", "points"):
            v = s.get(k)
            if isinstance(v, dict) and ("x" in v or "y" in v):
                curve = v
                break
            if isinstance(v, list) and v and isinstance(v[0], (list, tuple)):
                curve = {"xy": v}
                break
        xs = s.get("x") if isinstance(s.get("x"), list) else None
        ys = s.get("y") if isinstance(s.get("y"), list) else None
        if curve is None and xs and ys:
            curve = {"x": xs, "y": ys}
        offset = fk.to_float(s.get("offset", s.get("y_offset", s.get("shift"))), 0.0)
        samples.append({"id": str(s.get("id") or name), "name": name, "color": color,
                        "peaks": peaks, "card": card, "curve": curve, "offset": offset or 0.0,
                        "raw": s})
    standards = []
    raw_std = data.get("standards") or data.get("reference_cards") or data.get("pdf_cards")
    for s in as_list(raw_std):
        if isinstance(s, dict):
            m = CARD_RE.search(str(s.get("card") or s.get("pdf") or s.get("number") or ""))
            standards.append({"card": m.group(1) if m else s.get("card"),
                              "color": s.get("color"), "label": s.get("label") or s.get("name")})
    return {"samples": samples, "xlim": xlim, "xticks": xticks, "ylabel": ylabel,
            "xlabel": xlabel, "standards": standards,
            "dpi": int(fk.to_float(data.get("dpi") or data.get("export_dpi"), 300) or 300),
            "raw": data}


def element_geometry(doc):
    """Hash + count of every experimental-data element (paths, polylines, points)."""
    items = []
    for el in doc.root.iter():
        tag = fk.local_name(el.tag)
        if tag in ("path", "polyline", "polygon", "line", "circle", "ellipse"):
            items.append((tag, el.get("id") or "", el.get("d") or el.get("points") or "",
                          el.get("x1") or "", el.get("y1") or "", el.get("x2") or "",
                          el.get("y2") or "", el.get("cx") or "", el.get("cy") or "",
                          el.get("r") or ""))
    return fk.sha256_bytes(json.dumps(items, ensure_ascii=False).encode("utf-8")), len(items)


def style_of(doc, el):
    props = doc.computed(el)
    return {"fill": fk.parse_color(props.get("fill"))[0],
            "stroke": fk.parse_color(props.get("stroke"))[0],
            "stroke_width": fk.to_float(props.get("stroke-width")),
            "opacity": fk.to_float(props.get("opacity"), 1.0)}


def find_curves(doc, samples, frame):
    out = []
    colors = {s["color"] for s in samples if s["color"]}
    for el in doc.root.iter():
        tag = fk.local_name(el.tag)
        if tag not in ("path", "polyline"):
            continue
        st = style_of(doc, el)
        if not st["stroke"] or st["fill"] not in (None,):
            continue
        if st["stroke"].lower() in ("#000000", "#333333", "#666666", "#808080", "#999999"):
            continue
        if st["stroke_width"] is not None and st["stroke_width"] < 0.4:
            continue
        bb = doc.bbox(el)
        if not bb:
            continue
        if frame and (bb[3] - bb[1]) < 1 and (bb[2] - bb[0]) < 1:
            continue
        pts = fk.path_points(el.get("d", "")) if tag == "path" else []
        if tag == "polyline":
            nums = [float(v) for v in re.findall(r"[+-]?(?:\d+\.?\d*|\.\d+)", el.get("points", ""))]
            pts = list(zip(nums[0::2], nums[1::2]))
        if len(pts) < 3:
            continue
        out.append({"element": el, "id": el.get("id") or "", "stroke": st["stroke"],
                    "bbox": bb, "points": pts, "tag": tag})
    # explicit sample colors first, then long colourful polylines
    out.sort(key=lambda c: (c["stroke"] not in colors, -len(c["points"])))
    return out


def text_items(doc, frame):
    texts = doc.texts()
    for t in texts:
        bb = t["bbox"] or (t["x"], t["y"], t["x"], t["y"])
        cx, cy = (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2
        t["cx"], t["cy"] = cx, cy
        t["frame"] = frame
        t["numeric_value"] = None
        if re.match(r"^[−\-+]?\d+(?:\.\d+)?\s*°?$", t["text"].strip()):
            t["numeric_value"] = fk.to_float(t["text"].replace("°", ""))
        t["hkl"] = PEAK_HKL_RE.search(t["text"])
        t["card"] = CARD_RE.search(t["text"])
    return texts


def set_text(doc, el, text, fill=None):
    for c in list(el):
        el.remove(c)
    el.text = text
    if fill:
        fk.set_style_prop(el, "fill", fill)


def add_text(doc, text, x, y, size_pt=7.5, fill="#222222", anchor="middle", eid=None):
    family = "Arial"
    size_user = size_pt / doc.size["pt_per_unit"] if doc.size["pt_per_unit"] else size_pt
    el = fk.ET.SubElement(doc.root, f"{{{fk.SVG_NS}}}text", {
        "x": f"{x:.3f}", "y": f"{y:.3f}", "font-family": family,
        "font-size": f"{size_user:.4f}", "text-anchor": anchor, "fill": fill})
    if eid:
        el.set("id", eid)
    el.text = text
    return el


def nearest(items, value, key="x", max_dist=None):
    best = None
    for it in items:
        d = abs(float(it.get(key, 0)) - value)
        if max_dist is not None and d > max_dist:
            continue
        if best is None or d < abs(float(best.get(key, 0)) - value):
            best = it
    return best


def sample_for_text(t, samples, curves, calib):
    """Assign a peak label to the nearest sample curve by vertical distance."""
    if not curves:
        return samples[0] if len(samples) == 1 else None
    if calib and "value_of_x" in calib:
        bx = calib["x_of"](t["x"])
    else:
        bx = t["x"]
    best = None
    for i, c in enumerate(curves):
        if not c["points"]:
            continue
        # nearest curve x to the label, then y distance
        near = min(c["points"], key=lambda p: abs(p[0] - t["x"]))
        d = abs(near[1] - t["y"])
        if best is None or d < best[0]:
            best = (d, i, c)
    if best is None:
        return None
    idx = best[1]
    if idx < len(samples):
        return samples[idx]
    # colour match fallback
    for s in samples:
        if s["color"] and fk.color_distance(s["color"], best[2]["stroke"]) < 20:
            return s
    return samples[idx % len(samples)] if samples else None


def fmt_peak_label(p, default_decimals=1):
    if p.get("label"):
        return str(p["label"])
    return f"{p['x']:.{default_decimals}f}°"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("positional", nargs="*")
    args = ap.parse_args(argv)
    if args.positional:
        if len(args.positional) >= 1:
            args.input = args.positional[0]
        if len(args.positional) >= 2:
            args.out = args.positional[1]
    out_dir = os.path.abspath(args.out)
    fk.ensure_dir(out_dir)
    input_path = os.path.abspath(args.input)
    input_dir = os.path.dirname(input_path)
    case = fk.load_case(input_path)
    result = fk.base_result(case, CHALLENGE_ID, status="error", summary="No XRD package processed.")
    result["sources"].append(fk.source_entry(input_path, "case"))
    val = fk.Validation()

    # allow fix_figure.py <package_dir> <out_dir>
    if os.path.isdir(input_path):
        pkg_dir = input_path
        case = {}
    else:
        pkg_dir = find_package(case, input_dir)
    data_path = find_file(case, pkg_dir, ("data", "data_json", "data_file"), (".json",))
    if data_path and os.path.basename(data_path) == "case.json":
        data_path = None
    if not data_path:
        for n in ("data.json", "xrd_data.json"):
            p = os.path.join(pkg_dir, n)
            if os.path.isfile(p):
                data_path = p
                break
    svg_path = find_file(case, pkg_dir, ("figure", "svg", "figure_svg"), (".svg",))
    if not svg_path:
        for n in ("figure.svg", "xrd.svg"):
            p = os.path.join(pkg_dir, n)
            if os.path.isfile(p):
                svg_path = p
                break
    data = fk.read_json(data_path, {}) if data_path else {}
    nd = normalise_data(data if isinstance(data, dict) else {})
    if not svg_path:
        result["status"] = "empty"
        result["summary"] = "No figure.svg found in the XRD package."
        result["missing"].append("figure.svg")
        fk.finalize(result, out_dir, val, [])
        print("EMPTY: no figure.svg")
        return 0
    if not data_path:
        result["uncertainty"].append("No data.json found; only generic SVG checks can run.")
    result["sources"] += [fk.source_entry(svg_path, "figure_svg"),
                          fk.source_entry(data_path, "data")]

    try:
        doc = fk.SVGDocument(svg_path)
    except Exception as exc:  # noqa: BLE001
        result["status"] = "error"
        result["summary"] = f"figure.svg cannot be parsed: {exc}"
        fk.finalize(result, out_dir, val, [])
        print("ERROR: invalid SVG")
        return 1
    geo_before, n_geo = element_geometry(doc)
    frame = fk.find_plot_box(doc)
    plot_bbox = frame["bbox"] if frame else None
    if plot_bbox is None:
        data_bbox = None
        for el in doc.root.iter():
            if fk.local_name(el.tag) in ("path", "polyline"):
                data_bbox = fk.bbox_union(data_bbox, doc.bbox(el))
        if data_bbox:
            pad_x = 0.05 * max(1, data_bbox[2] - data_bbox[0])
            pad_y = 0.05 * max(1, data_bbox[3] - data_bbox[1])
            plot_bbox = (data_bbox[0] - pad_x, data_bbox[1] - pad_y,
                         data_bbox[2] + pad_x, data_bbox[3] + pad_y)
            result["uncertainty"].append(
                "No explicit axes frame found; the plot box was estimated from the data curves.")
    texts = text_items(doc, frame)
    curves = find_curves(doc, nd["samples"], frame)
    tick_els = set()
    if plot_bbox:
        for t in texts:
            if t["numeric_value"] is not None and not t["hkl"] and (
                    t["cy"] > plot_bbox[3] - 2 or t["cx"] < plot_bbox[0] - 2):
                tick_els.add(id(t["element"]))
    calib = None
    if plot_bbox and nd["xlim"] and nd["xlim"][1] != nd["xlim"][0]:
        calib = fk.axis_calibration(doc, plot_bbox, nd["xlim"], None)
    issues = []
    fixes = 0
    used_issue_ids = set()

    def add_issue(**kw):
        base = "issue"
        iid = kw.get("issue_id") or f"{kw.get('issue_type', base)}-{len(issues) + 1}"
        n = 1
        while iid in used_issue_ids:
            n += 1
            iid = f"{kw.get('issue_type', base)}-{n}"
        used_issue_ids.add(iid)
        kw["issue_id"] = iid
        kw.setdefault("severity", "error")
        kw.setdefault("status", "open")
        issues.append(kw)
        return kw

    # ---------- sample names in the figure / legend ----------
    all_text = [t["text"] for t in texts]
    legend_entries = []
    # collect small colour swatches (rect or line) and their nearest text
    swatches = []
    for el in doc.root.iter():
        tag = fk.local_name(el.tag)
        bb = doc.bbox(el)
        if not bb:
            continue
        w, h = bb[2] - bb[0], bb[3] - bb[1]
        canvas_w = doc.size["viewbox"][2]
        if tag == "rect" and 2 < w < 0.08 * canvas_w and 1 < h < 0.04 * doc.size["viewbox"][3]:
            st = style_of(doc, el)
            if st["fill"]:
                swatches.append({"element": el, "bbox": bb, "color": st["fill"], "tag": tag})
        elif tag == "line" and 3 < w < 0.08 * canvas_w and h < 2:
            st = style_of(doc, el)
            if st["stroke"]:
                swatches.append({"element": el, "bbox": bb, "color": st["stroke"], "tag": tag})
    for sw in swatches:
        sx, sy = (sw["bbox"][0] + sw["bbox"][2]) / 2, (sw["bbox"][1] + sw["bbox"][3]) / 2
        best, bestd = None, 1e9
        for t in texts:
            if t["cy"] < sw["bbox"][1] - 10 or t["cy"] > sw["bbox"][3] + 10:
                continue
            d = abs(t["bbox"][0] - sw["bbox"][2]) if t["bbox"][0] >= sw["bbox"][2] else \
                abs(sw["bbox"][0] - t["bbox"][2])
            if d < bestd:
                best, bestd = t, d
        if best is not None and bestd < 40:
            sw["text"] = best
            legend_entries.append(sw)
    for s in nd["samples"]:
        matching_texts = [t for t in texts if t["text"].strip().lower() == s["name"].lower()]
        if not matching_texts:
            # near-match typo
            near = None
            for t in texts:
                ratio = _ratio(t["text"].strip().lower(), s["name"].lower())
                if ratio >= 0.8 and len(t["text"]) > 2:
                    near = t
                    break
            if near is not None:
                before = near["text"]
                set_text(doc, near["element"], s["name"])
                fixes += 1
                add_issue(issue_type="sample_name_typo", element_id=near["id"], selector=fk.element_selector(near["element"]),
                          element_type="text", evidence={"matched": before, "expected": s["name"],
                                                         "ratio": round(_ratio(before.lower(), s["name"].lower()), 2)},
                          expected=s["name"], actual=before,
                          action="rewrite label to the data.json sample name", before=before,
                          after=s["name"], status="applied")
            else:
                # add a sample label at the top-left inside the axes
                if plot_bbox:
                    x = plot_bbox[0] + 0.02 * (plot_bbox[2] - plot_bbox[0])
                    y = plot_bbox[1] + (0.06 + 0.06 * nd["samples"].index(s)) * (plot_bbox[3] - plot_bbox[1])
                    el = add_text(doc, s["name"], x, y, fill=s["color"] or "#222222", anchor="start",
                                  eid=f"sample-label-{_slug(s['name'])}")
                    fixes += 1
                    add_issue(issue_type="sample_name_missing", element_id=el.get("id"),
                              selector=f"#{el.get('id')}", element_type="text",
                              evidence={"data_name": s["name"], "texts": all_text[:20]},
                              expected=s["name"], actual=None,
                              action="add the missing sample name inside the axes", before=None,
                              after=s["name"], status="applied")
        for sw in legend_entries:
            if fk.color_distance(sw["color"], s["color"]) < 25 if s["color"] else False:
                txt = "".join(sw["text"]["element"].itertext()).strip()
                if txt.lower() != s["name"].lower() and _ratio(txt.lower(), s["name"].lower()) >= 0.6:
                    set_text(doc, sw["text"]["element"], s["name"])
                    fixes += 1
                    add_issue(issue_type="legend_label_mismatch", element_id=sw["text"]["id"],
                              selector=fk.element_selector(sw["text"]["element"]), element_type="text",
                              evidence={"swatch_color": sw["color"], "expected": s["name"], "actual": txt},
                              expected=s["name"], actual=txt,
                              action="rewrite the legend label to match the sample of this colour",
                              before=txt, after=s["name"], status="applied")
    for sw in legend_entries:
        # swatch colour should match the sample whose name it carries
        txt = sw["text"]["text"].strip()
        s = next((x for x in nd["samples"] if x["name"].lower() == txt.lower()), None)
        if s and s["color"] and fk.color_distance(sw["color"], s["color"]) > 25:
            before = sw["color"]
            fk.set_style_prop(sw["element"], "fill" if sw["tag"] == "rect" else "stroke", s["color"])
            fixes += 1
            add_issue(issue_type="legend_color_mismatch", element_id=sw["element"].get("id"),
                      selector=fk.element_selector(sw["element"]), element_type="legend_swatch",
                      evidence={"legend_text": txt, "swatch": before, "sample_color": s["color"]},
                      expected=s["color"], actual=before,
                      action="set the legend swatch to the sample colour", before=before,
                      after=s["color"], status="applied")

    # ---------- peak labels ----------
    curve_sample = {}
    for i, c in enumerate(curves):
        s = None
        if i < len(nd["samples"]) and (not nd["samples"][i]["color"] or
                                       fk.color_distance(c["stroke"], nd["samples"][i]["color"]) < 30):
            s = nd["samples"][i]
        if s is None:
            s = next((x for x in nd["samples"]
                      if x["color"] and fk.color_distance(x["color"], c["stroke"]) < 20), None)
        if s is None and i < len(nd["samples"]):
            s = nd["samples"][i]
        if s is not None:
            curve_sample[id(c["element"])] = s
    # curve colour is presentation, not data: align it with the sample colour
    for c in curves:
        s = curve_sample.get(id(c["element"]))
        if s and s["color"] and fk.color_distance(c["stroke"], s["color"]) > 25:
            before = c["stroke"]
            st = fk.parse_style(c["element"].get("style", ""))
            st["stroke"] = s["color"]
            c["element"].set("style", fk.style_str(st))
            c["stroke"] = s["color"]
            fixes += 1
            add_issue(issue_type="curve_color_mismatch", element_id=c["id"],
                      selector=fk.element_selector(c["element"]), element_type="curve",
                      evidence={"sample": s["name"], "curve_color": before,
                                "declared_color": s["color"]},
                      expected=s["color"], actual=before,
                      action="align the curve stroke colour with data.json (geometry untouched)",
                      before=before, after=s["color"], status="applied")
    # guess which sample each in-plot label belongs to by vertical distance
    for t in texts:
        if id(t["element"]) in tick_els:
            continue
        by_color = None
        if t.get("fill"):
            by_color = next((s for s in nd["samples"] if s["color"] and
                             fk.color_distance(t["fill"], s["color"]) < 25), None)
        if by_color is not None:
            t["sample_guess"] = by_color
            continue
        best = None
        for i, c in enumerate(curves):
            if not c["points"]:
                continue
            near = min(c["points"], key=lambda p: abs(p[0] - t["cx"]))
            d = abs(near[1] - t["cy"])
            if best is None or d < best[0]:
                best = (d, i, c)
        if best is not None:
            s = curve_sample.get(id(best[2]["element"]))
            if s is None and nd["samples"]:
                s = nd["samples"][best[1] % len(nd["samples"])]
            t["sample_guess"] = s

    for s in nd["samples"]:
        for p in s["peaks"]:
            if not p.get("show", True):
                continue
            if calib:
                px = calib["x_of"](p["x"])
            else:
                px = None
            candidates = []
            for t in texts:
                if id(t["element"]) in tick_els:
                    continue
                if t.get("sample_guess") is not None and t["sample_guess"] is not s:
                    continue
                if t["card"]:
                    continue
                if t["hkl"] or t["numeric_value"] is not None:
                    numval = None
                    if t["numeric_value"] is not None and 5 <= t["numeric_value"] <= 120:
                        numval = t["numeric_value"]
                    dist_val = abs(numval - p["x"]) if numval is not None else None
                    dist_pos = abs(t["cx"] - px) if px is not None else None
                    if dist_val is not None and dist_val < 0.6:
                        candidates.append((t, "value", dist_val))
                    elif dist_pos is not None and dist_pos < 0.03 * (plot_bbox[2] - plot_bbox[0] if plot_bbox else 1):
                        candidates.append((t, "position", dist_pos))
            if not candidates:
                # hkl-only labels: nearest hkl text within 10% of the plot width
                for t in texts:
                    if id(t["element"]) in tick_els or t["card"]:
                        continue
                    if t.get("sample_guess") is not None and t["sample_guess"] is not s:
                        continue
                    if not t["hkl"] or px is None:
                        continue
                    d = abs(t["cx"] - px)
                    if d < 0.10 * (plot_bbox[2] - plot_bbox[0] if plot_bbox else 1):
                        candidates.append((t, "hkl-position", d))
            candidates.sort(key=lambda c: c[2])
            label_el = candidates[0][0] if candidates else None
            expected_label = fmt_peak_label(p)
            if label_el is None:
                has_any_label = any(t.get("sample_guess") is s and
                                    (t["hkl"] or t["numeric_value"] is not None) for t in texts)
                # only add when the data asks for annotation or this sample already
                # annotates some peaks (a partial annotation set is incomplete)
                if data.get("annotate_peaks") or s["raw"].get("annotate") or has_any_label:
                    if px is not None and plot_bbox:
                        y = _curve_y_at(curves, s, px, plot_bbox)
                        el = add_text(doc, expected_label, px, y, size_pt=7,
                                      fill=s["color"] or "#222222",
                                      eid=f"peak-{_slug(s['name'])}-{_slug(str(p['x']))}")
                        fixes += 1
                        add_issue(issue_type="peak_label_missing", element_id=el.get("id"),
                                  selector=f"#{el.get('id')}", element_type="text",
                                  evidence={"sample": s["name"], "peak_x": p["x"],
                                            "expected_label": expected_label},
                                  expected=expected_label, actual=None,
                                  action="add the missing peak label at the calibrated position",
                                  before=None, after=expected_label, status="applied")
                continue
            before = label_el["text"].strip()
            # content: numeric value
            if label_el["numeric_value"] is not None and abs(label_el["numeric_value"] - p["x"]) > 0.3:
                after = re.sub(r"[−\-+]?\d+(?:\.\d+)?", f"{p['x']:.1f}", before, count=1)
                set_text(doc, label_el["element"], after)
                fixes += 1
                add_issue(issue_type="peak_value_mismatch", element_id=label_el["id"],
                          selector=fk.element_selector(label_el["element"]), element_type="text",
                          evidence={"sample": s["name"], "data_peak": p["x"],
                                    "label_value": label_el["numeric_value"]},
                          expected=f"{p['x']:.1f}°", actual=before,
                          action="rewrite the peak value to data.json", before=before,
                          after=after, status="applied")
            # content: hkl
            elif label_el["hkl"] and p.get("label"):
                m = PEAK_HKL_RE.search(str(p["label"]))
                if m and m.group(1) != label_el["hkl"].group(1):
                    after = PEAK_HKL_RE.sub(f"({m.group(1)})", before, count=1)
                    set_text(doc, label_el["element"], after)
                    fixes += 1
                    add_issue(issue_type="peak_hkl_mismatch", element_id=label_el["id"],
                              selector=fk.element_selector(label_el["element"]), element_type="text",
                              evidence={"sample": s["name"], "data_label": p["label"],
                                        "actual": before},
                              expected=p["label"], actual=before,
                              action="rewrite the hkl label to data.json", before=before,
                              after=after, status="applied")
            # position
            if px is not None and label_el["bbox"]:
                dx = label_el["cx"] - px
                tol = 0.02 * (plot_bbox[2] - plot_bbox[0])
                if abs(dx) > tol:
                    old_x = label_el["element"].get("x")
                    label_el["element"].set("x", f"{px:.3f}")
                    fixes += 1
                    add_issue(issue_type="peak_label_misplaced", element_id=label_el["id"],
                              selector=fk.element_selector(label_el["element"]), element_type="text",
                              evidence={"sample": s["name"], "peak_x": p["x"],
                                        "label_x_value": round(calib["value_of_x"](label_el["cx"]), 3),
                                        "tolerance": round(calib["value_of_x"](px + tol) - p["x"], 3)},
                              expected=f"x at {p['x']:.1f}°", actual=f"x={old_x}",
                              action="move label to the calibrated peak position",
                              before=old_x, after=f"{px:.3f}", status="applied")

    # refresh text values after the peak-label edits
    texts = text_items(doc, frame)
    tick_els = set()
    if plot_bbox:
        for t in texts:
            if t["numeric_value"] is not None and not t["hkl"] and (
                    t["cy"] > plot_bbox[3] - 2 or t["cx"] < plot_bbox[0] - 2):
                tick_els.add(id(t["element"]))

    # extra peak labels not backed by any data peak
    for t in texts:
        if id(t["element"]) in tick_els:
            continue
        if not (t["hkl"] or (t["numeric_value"] is not None and 5 <= t["numeric_value"] <= 120)):
            continue
        if plot_bbox and not (plot_bbox[0] - 10 <= t["cx"] <= plot_bbox[2] + 10 and
                              plot_bbox[1] - 10 <= t["cy"] <= plot_bbox[3] + 10):
            continue
        matched = False
        for s in nd["samples"]:
            for p in s["peaks"]:
                if t["numeric_value"] is not None and abs(t["numeric_value"] - p["x"]) < 0.6:
                    matched = True
                if t["hkl"] and p.get("label") and t["hkl"].group(1) in str(p["label"]):
                    matched = True
        if not matched:
            add_issue(issue_type="peak_label_unmatched", element_id=t["id"],
                      selector=fk.element_selector(t["element"]), element_type="text",
                      evidence={"label": t["text"], "nearest_data_peaks":
                                sorted([p["x"] for s in nd["samples"] for p in s["peaks"]])[:20]},
                      expected=None, actual=t["text"],
                      action="flagged only: no matching peak in data.json, label preserved",
                      before=t["text"], after=t["text"], status="flagged",
                      severity="warning")

    # ---------- standard cards ----------
    card_texts = [t for t in texts if t["card"]]
    # match unmatched card numbers to samples in vertical order before adding new ones
    fixed_card_els = set()
    if card_texts and nd["samples"]:
        unmatched = [t for t in card_texts
                     if not any(t["card"].group(1) == s["card"] for s in nd["samples"] if s["card"])]
        missing = [s for s in nd["samples"] if s["card"] and
                   not any(t["card"].group(1) == s["card"] for t in card_texts)]
        unmatched.sort(key=lambda t: (t["cy"], t["cx"]))
        missing.sort(key=lambda s: _sample_curve_top(s, curves, doc) or 0)
        for t, s in zip(unmatched, missing):
            before = t["text"]
            prefix = "PDF#" if re.match(r"^\s*(?:PDF|ICDD|JCPDS)", before, re.I) else ""
            after = prefix + s["card"] if prefix else CARD_RE.sub(s["card"], before, count=1)
            set_text(doc, t["element"], after)
            t["card"] = CARD_RE.search(after)
            fixed_card_els.add(id(t["element"]))
            fixes += 1
            add_issue(issue_type="standard_card_mismatch", element_id=t["id"],
                      selector=fk.element_selector(t["element"]), element_type="text",
                      evidence={"sample": s["name"], "expected_card": s["card"],
                                "found_card": CARD_RE.search(before).group(1)},
                      expected=s["card"], actual=before,
                      action="rewrite the PDF/ICDD card number to data.json", before=before,
                      after=after, status="applied")
    for s in nd["samples"]:
        if not s["card"]:
            continue
        own = [t for t in card_texts if t["card"] and t["card"].group(1) == s["card"]]
        if own:
            continue
        near = None
        for t in card_texts:
            if CARD_RE.search(t["text"]) and abs(t["cy"] - _sample_curve_top(s, curves, doc)) < 0.25 * doc.size["viewbox"][3]:
                near = t
                break
        if near is not None:
            before = near["text"]
            prefix = "PDF#" if re.match(r"^\s*(?:PDF|ICDD|JCPDS)", before, re.I) else ""
            after = prefix + s["card"] if prefix else CARD_RE.sub(s["card"], before, count=1)
            set_text(doc, near["element"], after)
            fixes += 1
            add_issue(issue_type="standard_card_mismatch", element_id=near["id"],
                      selector=fk.element_selector(near["element"]), element_type="text",
                      evidence={"sample": s["name"], "expected_card": s["card"],
                                "found_card": near["card"].group(1)},
                      expected=s["card"], actual=before,
                      action="rewrite the PDF/ICDD card number to data.json", before=before,
                      after=after, status="applied")
        else:
            # add it next to the sample name if a position is known
            if plot_bbox:
                x = plot_bbox[0] + 0.02 * (plot_bbox[2] - plot_bbox[0])
                y = plot_bbox[1] + 0.12 * (plot_bbox[3] - plot_bbox[1]) + \
                    0.06 * nd["samples"].index(s) * (plot_bbox[3] - plot_bbox[1])
                el = add_text(doc, f"PDF#{s['card']}", x, y, size_pt=6.5,
                              fill=s["color"] or "#222222", anchor="start",
                              eid=f"card-{_slug(s['name'])}")
                fixes += 1
                add_issue(issue_type="standard_card_missing", element_id=el.get("id"),
                          selector=f"#{el.get('id')}", element_type="text",
                          evidence={"sample": s["name"], "card": s["card"]},
                          expected=s["card"], actual=None,
                          action="add the missing standard-card number", before=None,
                          after=f"PDF#{s['card']}", status="applied")

    # ---------- axis ticks / titles ----------
    if plot_bbox and nd["xlim"]:
        x_ticks = [t for t in texts if t["numeric_value"] is not None and
                   t["cy"] > plot_bbox[3] - 2 and plot_bbox[0] - 20 <= t["cx"] <= plot_bbox[2] + 20]
        x_ticks.sort(key=lambda t: t["cx"])
        for t in x_ticks:
            if calib:
                expected = calib["value_of_x"](t["cx"])
                if abs(expected - t["numeric_value"]) > 0.03 * (nd["xlim"][1] - nd["xlim"][0]):
                    before = t["text"]
                    after = f"{expected:.0f}" if abs(expected - round(expected)) < 0.05 else f"{expected:.1f}"
                    set_text(doc, t["element"], after)
                    fixes += 1
                    add_issue(issue_type="axis_tick_mismatch", element_id=t["id"],
                              selector=fk.element_selector(t["element"]), element_type="tick_label",
                              evidence={"tick_position_value": round(expected, 3),
                                        "tick_text": t["numeric_value"], "xlim": nd["xlim"]},
                              expected=after, actual=before,
                              action="rewrite the tick label to the calibrated axis value",
                              before=before, after=after, status="applied")
        # axis title
        if nd["xlabel"]:
            axis_title = next((t for t in texts if "2θ" in t["text"] or "2theta" in t["text"].lower()
                              or "degree" in t["text"].lower()), None)
            if axis_title and axis_title["text"].strip() != nd["xlabel"]:
                before = axis_title["text"]
                set_text(doc, axis_title["element"], nd["xlabel"])
                fixes += 1
                add_issue(issue_type="axis_title_mismatch", element_id=axis_title["id"],
                          selector=fk.element_selector(axis_title["element"]), element_type="text",
                          evidence={"data_xlabel": nd["xlabel"], "actual": before},
                          expected=nd["xlabel"], actual=before,
                          action="rewrite the x-axis title", before=before,
                          after=nd["xlabel"], status="applied")
        if nd["ylabel"]:
            y_title = next((t for t in texts if "intensity" in t["text"].lower()
                            or "cps" in t["text"].lower()), None)
            if y_title and y_title["text"].strip() != nd["ylabel"]:
                before = y_title["text"]
                set_text(doc, y_title["element"], nd["ylabel"])
                fixes += 1
                add_issue(issue_type="axis_title_mismatch", element_id=y_title["id"],
                          selector=fk.element_selector(y_title["element"]), element_type="text",
                          evidence={"data_ylabel": nd["ylabel"], "actual": before},
                          expected=nd["ylabel"], actual=before,
                          action="rewrite the y-axis title", before=before,
                          after=nd["ylabel"], status="applied")

    # ---------- experimental curve integrity ----------
    for s in nd["samples"]:
        curve = s.get("curve")
        if not curve or not calib:
            continue
        xs = curve.get("x") if isinstance(curve, dict) else None
        ys = curve.get("y") if isinstance(curve, dict) else None
        if not (isinstance(xs, list) and isinstance(ys, list) and len(xs) == len(ys) and len(xs) > 3):
            continue
        # find the SVG curve for this sample
        target = None
        for c in curves:
            if curve_sample.get(id(c["element"])) is s:
                target = c
                break
        if target is None:
            continue
        ext = [p for p in target["points"] if plot_bbox and plot_bbox[0] - 2 <= p[0] <= plot_bbox[2] + 2]
        if len(ext) < 5:
            continue
        # correlation of expected vs extracted on common x (tolerant to vertical offsets)
        pairs = []
        for px, py in ext[:: max(1, len(ext) // 60)]:
            xv = calib["value_of_x"](px)
            # linear interpolation into data x
            if xs[0] <= xs[-1]:
                if xv < xs[0] or xv > xs[-1]:
                    continue
                for k in range(len(xs) - 1):
                    if xs[k] <= xv <= xs[k + 1]:
                        t = (xv - xs[k]) / (xs[k + 1] - xs[k]) if xs[k + 1] != xs[k] else 0
                        pairs.append((ys[k] + t * (ys[k + 1] - ys[k]), py))
                        break
            else:
                continue
        if len(pairs) >= 8:
            a = [p[0] for p in pairs]
            b = [-p[1] for p in pairs]  # SVG y grows downward
            ma, mb = sum(a) / len(a), sum(b) / len(b)
            va = sum((x - ma) ** 2 for x in a) ** 0.5
            vb = sum((y - mb) ** 2 for y in b) ** 0.5
            r = sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (va * vb) if va * vb else 0
            if r < 0.95:
                add_issue(issue_type="experimental_curve_mismatch", element_id=target["id"],
                          selector=fk.element_selector(target["element"]), element_type="curve",
                          evidence={"sample": s["name"], "correlation": round(r, 4),
                                    "points_compared": len(pairs)},
                          expected="curve shape from data.json", actual=f"r={r:.3f}",
                          action="flagged only: experimental curve is preserved, not redrawn",
                          before=None, after=None, status="flagged", severity="warning")

    # never touch curve geometry
    geo_after, n_after = element_geometry(doc)
    val.check("curve-geometry-preserved", geo_before == geo_after,
              f"{n_geo} -> {n_after} data elements")
    # write outputs
    fixed_svg = os.path.join(out_dir, "figure.svg")
    doc.save(fixed_svg)
    png_path = os.path.join(out_dir, "figure.png")
    try:
        png_info = fk.render_svg_to_png(fixed_svg, png_path, dpi=nd["dpi"])
        val.check("png", True, str(png_info))
    except Exception as exc:  # noqa: BLE001
        png_info = {"error": str(exc)}
        val.check("png", False, str(exc))
    issues_doc = {
        "schema": "bohrium-graphics/xrd-issues@1",
        "case_id": fk.case_id_of(case) if case else "unknown-case",
        "figure": os.path.basename(svg_path),
        "data": os.path.basename(data_path) if data_path else None,
        "issues": issues,
        "checks": {
            "samples": [{"name": s["name"], "color": s["color"], "peaks": len(s["peaks"]),
                         "card": s["card"]} for s in nd["samples"]],
            "plot_box": plot_bbox,
            "calibrated_x": bool(calib),
            "curves_found": len(curves),
            "curve_geometry_preserved": geo_before == geo_after,
            "dpi": nd["dpi"],
        },
        "summary": {"issues": len(issues),
                    "applied": sum(1 for i in issues if i["status"] == "applied"),
                    "flagged": sum(1 for i in issues if i["status"] == "flagged")},
    }
    fk.write_json(os.path.join(out_dir, "issues.json"), issues_doc)
    unresolved = [i for i in issues if i["status"] != "applied"]
    result["status"] = "ok" if val.ok and not unresolved else "partial"
    result["summary"] = (f"XRD check: {len(nd['samples'])} sample(s), {len(issues)} issue(s), "
                         f"{issues_doc['summary']['applied']} repair(s), "
                         f"{len(unresolved)} flagged; curve geometry preserved={geo_before == geo_after}.")
    result["issues_summary"] = issues_doc["summary"]
    result["data_check"] = issues_doc["checks"]
    if not data_path:
        result["status"] = "partial"
    if unresolved:
        result["uncertainty"].append(
            f"{len(unresolved)} issue(s) were flagged but not changed because data.json does not "
            "supply enough evidence or the element is the experimental curve.")
    result["change_records"] = [{"at": fk.timestamp(), "action": "xrd_repair",
                                 "version": "1.0.0", "fixes": fixes}]
    artifacts = [fk.artifact_entry(fixed_svg, "svg", "repaired XRD figure"),
                 fk.artifact_entry(png_path, "png", "re-exported preview"),
                 fk.artifact_entry(os.path.join(out_dir, "issues.json"), "json", "per-element issues")]
    fk.finalize(result, out_dir, val, artifacts)
    print(json.dumps({"status": result["status"], "issues": len(issues), "fixes": fixes,
                      "validation_ok": val.ok}, ensure_ascii=False))
    return 0


def _ratio(a, b):
    import difflib
    return difflib.SequenceMatcher(None, a, b).ratio()


def _slug(s):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", str(s)).strip("_") or "x"


def _sample_curve_top(s, curves, doc):
    best = None
    for c in curves:
        if s.get("color") and fk.color_distance(s["color"], c["stroke"]) < 25:
            if best is None or c["bbox"][1] < best:
                best = c["bbox"][1]
    return best if best is not None else doc.size["viewbox"][1] + doc.size["viewbox"][3] / 2


def _curve_y_at(curves, sample, px, plot_bbox):
    best = None
    pool = [c for c in curves if sample.get("color") and
            fk.color_distance(sample["color"], c["stroke"]) < 25] or curves
    for c in pool:
        near = min(c["points"], key=lambda p: abs(p[0] - px)) if c["points"] else None
        if near is None:
            continue
        d = abs(near[0] - px)
        if best is None or d < best[0]:
            best = (d, near[1], c)
    if best:
        return max(plot_bbox[1] + 8, min(plot_bbox[3] - 8, best[1] - 10))
    return plot_bbox[1] + 0.15 * (plot_bbox[3] - plot_bbox[1])


if __name__ == "__main__":
    raise SystemExit(main())
