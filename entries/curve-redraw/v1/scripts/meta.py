#!/usr/bin/env python3
"""Normalize heterogeneous plot metadata (meta.json / config.json).

The platform describes the sidecar as providing coordinate ticks, axis types,
axis labels and, for every series, its name, colour and chart type.  Field
names are not frozen across cases, so this module accepts a wide range of
common layouts (flat ``xlim``/``xscale`` keys, nested ``x_axis``/``axes``
objects, tick lists with or without pixel anchors, calibration pairs, Chinese
labels, matplotlib colour names, ...) and records where every value came from.

Missing values are returned as ``None`` (never invented); ``run.py`` decides
how to degrade and reports it in ``uncertainty`` / ``missing``.
"""
from __future__ import annotations

import math
import re

import figurekit as fk


# --------------------------------------------------------------------------- #
# generic lookup helpers
# --------------------------------------------------------------------------- #
def _norm_key(k) -> str:
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", str(k).lower())


def _find(d, aliases, default=None):
    """Case/underscore/hyphen-insensitive lookup -> (value, original_key)."""
    if not isinstance(d, dict):
        return default, None
    norm = {}
    for k in d.keys():
        norm.setdefault(_norm_key(k), k)
    for a in aliases:
        ak = _norm_key(a)
        if ak in norm:
            k = norm[ak]
            return d[k], k
    return default, None


_SKIP_SUBTREE = {
    "series", "curves", "dataseries", "datasets", "dataset", "lines", "bars",
    "groups", "items", "serieslist", "plotseries", "outputcontract",
    "groundtruth", "validationdata", "referencecsv",
}


def _iter_dicts(cfg, max_depth=3):
    """Yield cfg and nested dicts (breadth-ish DFS) skipping series subtrees."""
    if not isinstance(cfg, dict):
        return
    seen = set()
    stack = [(cfg, 0)]
    while stack:
        cur, depth = stack.pop()
        if id(cur) in seen:
            continue
        seen.add(id(cur))
        yield cur
        if depth >= max_depth:
            continue
        children = []
        for k, v in cur.items():
            if isinstance(v, dict) and _norm_key(k) not in _SKIP_SUBTREE:
                children.append((v, depth + 1))
        for child in reversed(children):
            stack.append(child)


# --------------------------------------------------------------------------- #
# number / colour / kind parsing
# --------------------------------------------------------------------------- #
_SUP_TRANS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")


def parse_number(v):
    """Parse int/float/numeric label ('' -> None). Never raises."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        try:
            f = float(v)
            return f if math.isfinite(f) else None
        except Exception:  # noqa: BLE001
            return None
    s = str(v).strip()
    if not s:
        return None
    s = s.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
    s = s.replace("\u00a0", " ").strip()
    # 10⁻² / 2×10³ with unicode superscripts
    if any(ch in "⁰¹²³⁴⁵⁶⁷⁸⁹" for ch in s):
        m = re.match(r"^([+-]?(?:\d+\.?\d*|\.\d+)?)\s*(?:×|x|X|\*|·)?\s*10\s*([⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)$", s)
        if m:
            mant_s = m.group(1)
            mant = parse_number(mant_s) if mant_s not in ("", "+", "-") else 1.0
            exp_s = m.group(2).translate(_SUP_TRANS)
            try:
                exp = int(exp_s)
                if mant is not None:
                    return mant * (10.0 ** exp)
            except ValueError:
                pass
    # 2 x 10^3 / 2×10^3
    m = re.match(r"^([+-]?(?:\d+\.?\d*|\.\d+))\s*(?:×|x|X|\*|·)\s*10\s*\^?\s*([+-]?\d+)\s*$", s)
    if m:
        try:
            return float(m.group(1)) * (10.0 ** int(m.group(2)))
        except ValueError:
            return None
    # 10^3
    m = re.match(r"^10\s*\^\s*([+-]?\d+)\s*$", s)
    if m:
        try:
            return 10.0 ** int(m.group(1))
        except ValueError:
            return None
    # thousands separators
    if re.fullmatch(r"[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?", s):
        s = s.replace(",", "")
    elif "," in s and "." not in s and s.count(",") == 1:
        s = s.replace(",", ".")
    else:
        s = s.replace(",", "")
    m = re.match(r"^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", s)
    if not m:
        return None
    try:
        f = float(m.group(0))
        return f if math.isfinite(f) else None
    except ValueError:
        return None


_MPL_COLORS = {
    "tabblue": "#1f77b4", "taborange": "#ff7f0e", "tabgreen": "#2ca02c",
    "tabred": "#d62728", "tabpurple": "#9467bd", "tabbrown": "#8c564b",
    "tabpink": "#e377c2", "tabgray": "#7f7f7f", "tabgrey": "#7f7f7f",
    "tabolive": "#bcbd22", "tabcyan": "#17becf",
    "steelblue": "#4682b4", "royalblue": "#4169e1", "forestgreen": "#228b22",
    "firebrick": "#b22222", "crimson": "#dc143c", "navy": "#000080",
    "teal": "#008080", "gold": "#ffd700", "indigo": "#4b0082",
    "violet": "#ee82ee", "pink": "#ffc0cb", "brown": "#a52a2a",
    "salmon": "#fa8072", "turquoise": "#40e0d0", "skyblue": "#87ceeb",
    "lightblue": "#add8e6", "lightgreen": "#90ee90", "lightgray": "#d3d3d3",
    "lightgrey": "#d3d3d3", "darkgray": "#a9a9a9", "darkgrey": "#a9a9a9",
    "darkblue": "#00008b", "darkred": "#8b0000", "darkgreen": "#006400",
    "darkorange": "#ff8c00", "purple": "#800080", "magenta": "#ff00ff",
    "cyan": "#00ffff", "orange": "#ffa500", "yellow": "#ffff00",
    "lime": "#00ff00", "aqua": "#00ffff", "fuchsia": "#ff00ff",
    "maroon": "#800000", "olive": "#808000", "silver": "#c0c0c0",
    "black": "#000000", "white": "#ffffff", "red": "#ff0000",
    "green": "#008000", "blue": "#0000ff", "gray": "#808080", "grey": "#808080",
}
_CN_COLORS = {
    "红色": "#ff0000", "红": "#ff0000", "蓝色": "#0000ff", "蓝": "#0000ff",
    "绿色": "#008000", "绿": "#008000", "橙色": "#ffa500", "橙": "#ffa500",
    "紫色": "#800080", "紫": "#800080", "黑色": "#000000", "黑": "#000000",
    "灰色": "#808080", "灰": "#808080", "黄色": "#ffff00", "黄": "#ffff00",
    "青色": "#00ffff", "青": "#00ffff", "棕色": "#a52a2a", "棕": "#a52a2a",
    "品红": "#ff00ff", "粉色": "#ffc0cb", "粉": "#ffc0cb",
}
_TAB10 = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd",
          "#8c564b", "#e377c2", "#7f7f7f", "#bcbd22", "#17becf"]


def parse_color(value):
    """Return '#rrggbb' or None."""
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        nums = [parse_number(x) for x in value[:4]]
        if len(nums) >= 3 and all(n is not None for n in nums[:3]):
            if max(nums[:3]) <= 1.0 and min(nums[:3]) >= 0.0:
                rgb = [n * 255.0 for n in nums[:3]]
            else:
                rgb = nums[:3]
            return fk.rgb_to_hex(rgb)
        return None
    if isinstance(value, dict):
        for k in ("hex", "hexcolor", "color", "colour", "value", "fill", "stroke"):
            v, _ = _find(value, [k])
            if v is not None:
                c = parse_color(v)
                if c:
                    return c
        r, _ = _find(value, ["r", "red"])
        g, _ = _find(value, ["g", "green"])
        b, _ = _find(value, ["b", "blue"])
        if r is not None and g is not None and b is not None:
            return parse_color([parse_number(r), parse_number(g), parse_number(b)])
        return None
    s = str(value).strip()
    if not s:
        return None
    low = s.lower()
    low_alpha = re.sub(r"[^a-z0-9]", "", low)
    if low in _MPL_COLORS:
        return _MPL_COLORS[low]
    if low_alpha in _MPL_COLORS:
        return _MPL_COLORS[low_alpha]
    if low in _CN_COLORS:
        return _CN_COLORS[low]
    m = re.fullmatch(r"c(\d+)", low)
    if m:
        return _TAB10[int(m.group(1)) % 10]
    if re.fullmatch(r"#?[0-9a-f]{6}", low):
        return "#" + low.lstrip("#")
    if re.fullmatch(r"#?[0-9a-f]{3}", low) and not low.startswith("tab"):
        h = low.lstrip("#")
        return "#" + "".join(ch * 2 for ch in h)
    c, _ = fk.parse_color(low)
    if c:
        return c
    m = re.search(r"#[0-9a-f]{6}", low)
    if m:
        return m.group(0)
    return None


def norm_scale(raw, log_flag=None, which="y"):
    """Return 'linear' | 'log' | 'height_ratio'."""
    if isinstance(log_flag, bool):
        if log_flag:
            return "log"
    elif isinstance(log_flag, str):
        low = log_flag.strip().lower()
        if low in ("1", "true", "yes", "y", "log", "log10", "对数"):
            return "log"
    elif isinstance(log_flag, (int, float)) and not isinstance(log_flag, bool):
        if float(log_flag) == 1.0:
            return "log"
    if isinstance(raw, bool):
        return "log" if raw else "linear"
    s = str(raw or "").strip().lower()
    if not s:
        return "linear"
    if "log" in s or "对数" in s:
        return "log"
    if any(k in s for k in ("height", "ratio", "fraction", "proportion",
                            "relative", "percent", "norm", "比例", "高度", "相对")):
        return "height_ratio"
    return "linear"


def norm_kind(raw):
    """Return (kind, markers_flag)."""
    s = str(raw or "").strip().lower()
    if not s:
        return "line", False
    if any(t in s for t in ("bar", "column", "hist", "竖棒", "柱状", "柱", "条形")):
        return "bar", False
    has_line = any(t in s for t in ("line", "curve", "trace", "step", "area", "折线", "曲线", "线"))
    has_marker = any(t in s for t in ("marker", "point", "dot", "scatter", "带点", "带标记", "散点"))
    if has_line:
        return "line", has_marker
    if has_marker:
        return "scatter", False
    return "line", False


def _pair(v):
    """Parse an axis limit pair [lo, hi] from list/str/dict, else None."""
    if isinstance(v, dict):
        lo, _ = _find(v, ["min", "minimum", "lo", "low", "start", "from",
                          "left", "bottom", "first", "lower", "xmin", "ymin"])
        hi, _ = _find(v, ["max", "maximum", "hi", "high", "end", "to",
                          "right", "top", "last", "upper", "xmax", "ymax"])
        a, b = parse_number(lo), parse_number(hi)
        if a is not None and b is not None:
            return [a, b]
        return None
    if isinstance(v, str):
        nums = [parse_number(x) for x in re.findall(
            r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", v)]
        nums = [n for n in nums if n is not None]
        if len(nums) >= 2:
            return [nums[0], nums[1]]
        return None
    if isinstance(v, (list, tuple)) and len(v) >= 2:
        a, b = parse_number(v[0]), parse_number(v[1])
        if a is not None and b is not None:
            return [a, b]
    return None


# --------------------------------------------------------------------------- #
# plot box
# --------------------------------------------------------------------------- #
_BOX_ALIASES = [
    "plot_box_px", "plot_box", "plotbox", "plotboxpx", "plot_area", "plot_area_px",
    "plotarea", "plotareapx", "plot_rect", "plotrect", "plotrectpx", "plot_region",
    "plotregionpx", "plot_bbox", "plotbbox", "plotbboxpx", "axes_px", "axespx",
    "axes_box", "axesbox", "axesboxpx", "axes_rect", "axesrectpx",
    "axis_box", "axisbox", "axes_bbox", "axis_bbox", "inner_box", "data_area",
    "dataarea", "data_rect", "box_px", "boxpx", "coords_box", "plot_bounds",
    "plot_boundspx", "plot_frame", "plotframepx", "frame_box", "plot_rect_px",
    "roi", "bbox", "bbox_px", "rect", "box",
]


def _looks_normalized(box):
    return all(0.0 <= v <= 1.5 for v in box) and max(box) <= 1.5


def _parse_box(v, w=None, h=None):
    if v is None:
        return None
    if isinstance(v, str):
        nums = re.findall(r"[+-]?(?:\d+\.?\d*|\.\d+)", v)
        if len(nums) >= 4:
            v = [float(x) for x in nums[:4]]
        else:
            return None
    if isinstance(v, (list, tuple)):
        if len(v) >= 4 and all(parse_number(x) is not None for x in v[:4]):
            a, b, c, d = [float(parse_number(x)) for x in v[:4]]
            # tolerate [x, y, width, height]
            if c <= a:
                c = a + c
            if d <= b:
                d = b + d
            box = [a, b, c, d]
            if w and h and _looks_normalized(box):
                box = [a * w, b * h, c * w, d * h]
            return box
        return None
    if isinstance(v, dict):
        def g(*keys):
            val, _ = _find(v, list(keys))
            return parse_number(val)

        left = g("left", "l", "x0", "xmin", "x_min", "xleft", "leftpx", "startx",
                 "x_start", "x_left", "xmin_px")
        right = g("right", "r", "x1", "xmax", "x_max", "xright", "rightpx", "endx",
                  "x_end", "x_right", "xmax_px")
        top = g("top", "t", "y0", "ymin", "y_min", "ytop", "toppx", "starty",
                "y_start", "y_top", "ymin_px")
        bottom = g("bottom", "b", "y1", "ymax", "y_max", "ybottom", "bottompx",
                   "endy", "y_end", "y_bottom", "ymax_px")
        width = g("width", "w", "wpx", "widthpx", "width_px", "xsize")
        height = g("height", "h", "hpx", "heightpx", "height_px", "ysize")
        if left is None:
            left = g("x", "xpx", "start_x")
        if top is None:
            top = g("y", "ypx", "start_y")
        if right is None and left is not None and width is not None:
            right = left + width
        if bottom is None and top is not None and height is not None:
            bottom = top + height
        if None not in (left, top, right, bottom):
            if right > left and bottom > top:
                box = [left, top, right, bottom]
                if w and h and _looks_normalized(box):
                    box = [left * w, top * h, right * w, bottom * h]
                return box
        # {"x": [80, 560], "y": [40, 340]}
        xv, _ = _find(v, ["x", "xpix", "x_pixels", "xinterval", "x_span", "x_extent",
                          "horizontal", "x_range_px"])
        yv, _ = _find(v, ["y", "ypix", "y_pixels", "yinterval", "y_span", "y_extent",
                          "vertical", "y_range_px"])
        if isinstance(xv, (list, tuple)) and len(xv) >= 2 and \
                isinstance(yv, (list, tuple)) and len(yv) >= 2:
            xs = [parse_number(xv[0]), parse_number(xv[1])]
            ys = [parse_number(yv[0]), parse_number(yv[1])]
            if all(n is not None for n in xs + ys):
                xs.sort()
                ys.sort()
                box = [xs[0], ys[0], xs[1], ys[1]]
                if w and h and _looks_normalized(box):
                    box = [box[0] * w, box[1] * h, box[2] * w, box[3] * h]
                return box
        return None
    return None


def find_plot_box(cfg, w=None, h=None):
    """Return (box, key, alt_xywh) or (None, None, None)."""
    for cont in _iter_dicts(cfg):
        for a in _BOX_ALIASES:
            v, k = _find(cont, [a])
            if v is None:
                continue
            box = _parse_box(v, w, h)
            if box and box[2] > box[0] and box[3] > box[1]:
                alt = None
                if isinstance(v, (list, tuple)) and len(v) >= 4 and \
                        all(parse_number(x) is not None for x in v[:4]):
                    raw = [float(parse_number(x)) for x in v[:4]]
                    if raw[2] > raw[0] and raw[3] > raw[1] and max(raw) > 1.5:
                        alt = [raw[0], raw[1], raw[0] + raw[2], raw[1] + raw[3]]
                return box, k, alt
    # last chance: an inline dict carrying left/x0 + right/x1
    for cont in _iter_dicts(cfg):
        keys = {_norm_key(k) for k in cont.keys()}
        if keys & {"left", "x0", "leftpx", "xleft"} and keys & {"right", "x1", "rightpx", "xright"}:
            box = _parse_box(cont, w, h)
            if box and box[2] > box[0] and box[3] > box[1]:
                return box, "inline-box", None
    return None, None, None


# --------------------------------------------------------------------------- #
# axes and ticks
# --------------------------------------------------------------------------- #
_AXIS_OBJ_KEYS = {
    "x": ["x_axis", "xaxis", "x-axis", "x", "横轴", "x轴", "x_info", "x_meta",
          "x_coord", "xaxisinfo", "horizontal_axis"],
    "y": ["y_axis", "yaxis", "y-axis", "y", "纵轴", "y轴", "y_info", "y_meta",
          "y_coord", "yaxisinfo", "vertical_axis"],
}
_LIM_KEYS_OBJ = ["lim", "limits", "limit", "range", "value_range", "valuerange",
                 "extent", "bounds", "span", "minmax", "interval", "axis_range"]
_LIM_KEYS_FLAT = {
    "x": ["xlim", "x_limit", "x_limits", "xlims", "xrange", "x_range", "x_span",
          "xspan", "x_interval", "xinterval"],
    "y": ["ylim", "y_limit", "y_limits", "ylims", "yrange", "y_range", "y_span",
          "yspan", "y_interval", "yinterval"],
}
_MINMAX_OBJ = (
    ["min", "minimum", "lo", "low", "start", "from", "lower"],
    ["max", "maximum", "hi", "high", "end", "to", "upper"],
)
_MINMAX_FLAT = {
    "x": (["xmin", "x_min", "x_min_value", "x_low", "xlow", "x_start", "xstart"],
          ["xmax", "x_max", "x_max_value", "x_high", "xhigh", "x_end", "xend"]),
    "y": (["ymin", "y_min", "y_min_value", "y_low", "ylow", "y_start", "ystart"],
          ["ymax", "y_max", "y_max_value", "y_high", "yhigh", "y_end", "yend"]),
}
_SCALE_KEYS_OBJ = ["scale", "axis_type", "axistype", "axis_scale", "log", "is_log",
                   "islog", "transform", "scale_type", "scaletype", "mode", "type"]
_SCALE_KEYS_FLAT = {
    "x": ["xscale", "x_scale", "x_type", "xtype", "x_axis_type", "xaxistype",
          "x_transform", "x_mode", "xlog", "x_log", "is_x_log", "x_is_log", "x_islog"],
    "y": ["yscale", "y_scale", "y_type", "ytype", "y_axis_type", "yaxistype",
          "y_transform", "y_mode", "ylog", "y_log", "is_y_log", "y_is_log", "y_islog"],
}
_LABEL_KEYS_OBJ = ["label", "name", "title", "axis_label", "axislabel", "caption", "text"]
_LABEL_KEYS_FLAT = {
    "x": ["xlabel", "x_label", "x_name", "xname", "x_title", "xtitle",
          "x_axis_label", "xaxislabel", "x_caption"],
    "y": ["ylabel", "y_label", "y_name", "yname", "y_title", "ytitle",
          "y_axis_label", "yaxislabel", "y_caption"],
}
_UNIT_KEYS_OBJ = ["unit", "units"]
_UNIT_KEYS_FLAT = {
    "x": ["x_unit", "xunit", "x_units", "xunits"],
    "y": ["y_unit", "yunit", "y_units", "yunits"],
}
_TICK_KEYS_OBJ = ["ticks", "major_ticks", "tick_marks", "tickmarks", "scale_ticks",
                  "tick_list", "刻度", "tick_values", "tickvalues"]
_TICK_LABEL_KEYS_OBJ = ["tick_labels", "ticklabels", "labels", "texts", "tick_texts",
                        "ticktexts"]
_TICK_POS_KEYS_OBJ = ["tick_px", "ticks_px", "tick_pixels", "tick_positions",
                      "tick_positions_px", "tick_pos", "positions", "position",
                      "pixels", "px", "pixel_positions"]


def _looks_like_axis(v):
    if not isinstance(v, dict):
        return False
    keys = {_norm_key(k) for k in v.keys()}
    keyset = set()
    for group in (_LIM_KEYS_OBJ, _MINMAX_OBJ[0], _MINMAX_OBJ[1], _SCALE_KEYS_OBJ,
                  _LABEL_KEYS_OBJ, _TICK_KEYS_OBJ):
        keyset |= {_norm_key(k) for k in group}
    return bool(keys & keyset)


def _ticks_from(raw, labels=None, positions=None, which="x"):
    """Normalize a tick list/dict to [{'value','label','px'}]."""
    ticks = []
    if raw is None:
        return ticks
    if isinstance(raw, dict):
        vals, _ = _find(raw, ["values", "value", "vals", "ticks", "ticks_value",
                              "labels", "label", "texts", "names", "刻度值"])
        poss, _ = _find(raw, ["positions", "position", "pos", "px", "pixels",
                              "tick_px", "tick_positions", "coords", "locations",
                              "pixel_positions"])
        labs, _ = _find(raw, ["tick_labels", "labels", "texts", "tick_texts", "names"])
        if isinstance(vals, (list, tuple)):
            raw_list = vals
        elif isinstance(poss, (list, tuple)) and isinstance(labs, (list, tuple)):
            raw_list = labs
        else:
            # mapping label -> px or value -> label
            raw_list = [{"label": str(k), "value": parse_number(k), "px": parse_number(v)}
                        for k, v in raw.items()]
            poss = labs = None
        pos_list = poss if isinstance(poss, (list, tuple)) else None
        lab_list = labs if isinstance(labs, (list, tuple)) else None
        return _ticks_from(raw_list, lab_list, pos_list, which)
    if isinstance(raw, (list, tuple)):
        for i, item in enumerate(raw):
            t = {"value": None, "label": None, "px": None}
            if isinstance(item, dict):
                v, _ = _find(item, ["value", "val", "v", "value_num", "number",
                                    "data", "x", "y"])
                lab, _ = _find(item, ["label", "text", "name", "tick", "tick_label"])
                p, _ = _find(item, ["px", "pixel", "position", "pos", "coordinate",
                                    "coord", "location", "at", "offset", "p",
                                    "pixel_position", "pixels"])
                if v is None:
                    v = lab
                t["value"] = parse_number(v)
                t["label"] = str(lab).strip() if lab is not None and not isinstance(lab, (dict, list)) else None
                if p is not None:
                    if isinstance(p, (list, tuple)):
                        p = p[0] if which == "x" or len(p) < 2 else p[1]
                    elif isinstance(p, dict):
                        pv, _ = _find(p, [which, "px", "value", "coord"])
                        p = pv
                    t["px"] = parse_number(p)
            elif isinstance(item, (list, tuple)):
                if len(item) >= 2:
                    t["value"] = parse_number(item[0])
                    t["px"] = parse_number(item[1])
                    t["label"] = str(item[0]).strip()
                elif len(item) == 1:
                    t["value"] = parse_number(item[0])
            else:
                t["value"] = parse_number(item)
                if isinstance(item, str):
                    t["label"] = item.strip()
                elif t["value"] is not None:
                    t["label"] = f"{t['value']:g}"
            if positions is not None and i < len(positions):
                if t["px"] is None:
                    p = positions[i]
                    if isinstance(p, (list, tuple)):
                        p = p[0] if which == "x" or len(p) < 2 else p[1]
                    t["px"] = parse_number(p)
            if labels is not None and i < len(labels):
                lab_item = labels[i]
                if isinstance(lab_item, dict):
                    lv, _ = _find(lab_item, ["label", "text", "name", "value"])
                    lab_item = lv
                if lab_item is not None:
                    t["label"] = str(lab_item).strip()
                    if t["value"] is None:
                        t["value"] = parse_number(lab_item)
            if t["value"] is None and isinstance(item, str):
                t["value"] = parse_number(item)
            ticks.append(t)
        return ticks
    return ticks


def _merge_px_ticks(base_ticks, pxv):
    """Attach pixel anchors from ``pxv`` to a tick list.

    ``pxv`` may be a list of ``{"px": .., "value": ..}`` dicts (independent
    anchors merged by value) or a list of numbers aligned 1:1 with the ticks.
    """
    if not isinstance(pxv, (list, tuple)) or not base_ticks:
        return base_ticks
    if any(isinstance(x, dict) for x in pxv):
        for it in pxv:
            if not isinstance(it, dict):
                continue
            p, _ = _find(it, ["px", "pixel", "pixels", "position", "pos",
                              "coordinate", "coord", "location"])
            if isinstance(p, (list, tuple)):
                p = p[0] if len(p) < 2 else p[0]
            pv = parse_number(p)
            if pv is None:
                continue
            v, _ = _find(it, ["value", "val", "v", "data", "label", "text", "name"])
            vv = parse_number(v)
            if vv is not None:
                merged = False
                for t in base_ticks:
                    if t.get("value") is not None and \
                            abs(t["value"] - vv) <= 1e-9 * max(1.0, abs(vv)):
                        if t.get("px") is None:
                            t["px"] = pv
                        merged = True
                        break
                if not merged:
                    base_ticks.append({"value": vv,
                                       "label": (str(v).strip() if isinstance(v, str) else f"{vv:g}"),
                                       "px": pv})
            elif len(pxv) == len(base_ticks):
                for t, item in zip(base_ticks, pxv):
                    if t.get("px") is None:
                        pp, _ = _find(item, ["px", "pixel", "position", "pos"]) \
                            if isinstance(item, dict) else (item, None)
                        t["px"] = parse_number(pp)
        return base_ticks
    if len(pxv) == len(base_ticks):
        for t, p in zip(base_ticks, pxv):
            if t.get("px") is None:
                t["px"] = parse_number(p)
    return base_ticks


def axis_info(cfg, which):
    """Return normalized information for axis ``which`` ('x' or 'y')."""
    containers = list(_iter_dicts(cfg))
    obj = None
    for cont in containers:
        v, _ = _find(cont, _AXIS_OBJ_KEYS[which])
        if _looks_like_axis(v):
            obj = v
            break
    info = {"label": None, "unit": None, "scale_raw": None, "log_flag": None,
            "lim": None, "lim_source": None, "ticks": [], "obj": obj is not None}

    if obj is not None:
        for key in _LIM_KEYS_OBJ:
            v, _ = _find(obj, [key])
            p = _pair(v)
            if p:
                info["lim"] = p
                info["lim_source"] = f"{which}_axis.{key}"
                break
        if info["lim"] is None:
            lo, _ = _find(obj, _MINMAX_OBJ[0])
            hi, _ = _find(obj, _MINMAX_OBJ[1])
            a, b = parse_number(lo), parse_number(hi)
            if a is not None and b is not None:
                info["lim"] = [a, b]
                info["lim_source"] = f"{which}_axis.min/max"
        for key in _SCALE_KEYS_OBJ:
            v, _ = _find(obj, [key])
            if v is None:
                continue
            if key in ("log", "is_log", "islog"):
                info["log_flag"] = v
            elif info["scale_raw"] is None and not isinstance(v, bool):
                info["scale_raw"] = v
        lab, _ = _find(obj, _LABEL_KEYS_OBJ)
        if lab is not None and not isinstance(lab, (dict, list)):
            info["label"] = str(lab).strip()
        unit, _ = _find(obj, _UNIT_KEYS_OBJ)
        if unit is not None and not isinstance(unit, (dict, list)):
            info["unit"] = str(unit).strip()
        raw_ticks, _ = _find(obj, _TICK_KEYS_OBJ)
        pxv, _ = _find(obj, _TICK_POS_KEYS_OBJ)
        labels_v, _ = _find(obj, _TICK_LABEL_KEYS_OBJ)
        valv, _ = _find(obj, ["values", "value", "vals", "tick_values"])
        labels_ok = labels_v if isinstance(labels_v, (list, tuple)) else None
        pos_ok = pxv if isinstance(pxv, (list, tuple)) and not any(isinstance(x, dict) for x in pxv) else None
        if raw_ticks is not None:
            aligned = pos_ok if (pos_ok is not None and len(pos_ok) == len(raw_ticks)) else None
            info["ticks"] = _ticks_from(raw_ticks, labels_ok, aligned, which)
            info["ticks"] = _merge_px_ticks(info["ticks"], pxv)
        elif isinstance(pxv, (list, tuple)) and isinstance(valv, (list, tuple)) \
                and len(pxv) >= 2 and len(valv) >= 2:
            info["ticks"] = _ticks_from(valv, labels_ok, pxv, which)
        elif isinstance(valv, (list, tuple)) and labels_ok is not None:
            info["ticks"] = _ticks_from(valv, labels_ok, None, which)

    def flat(aliases):
        for cont in containers:
            if cont is obj:
                continue
            v, _ = _find(cont, aliases)
            if v is not None:
                return v
        return None

    if info["lim"] is None:
        for key in _LIM_KEYS_FLAT[which]:
            p = _pair(flat([key]))
            if p:
                info["lim"] = p
                info["lim_source"] = key
                break
    if info["lim"] is None:
        lo = flat(_MINMAX_FLAT[which][0])
        hi = flat(_MINMAX_FLAT[which][1])
        a, b = parse_number(lo), parse_number(hi)
        if a is not None and b is not None:
            info["lim"] = [a, b]
            info["lim_source"] = f"{which}min/{which}max"
    if info["scale_raw"] is None or info["log_flag"] is None:
        for key in _SCALE_KEYS_FLAT[which]:
            v = flat([key])
            if v is None:
                continue
            if "log" in key or key.endswith("islog"):
                if info["log_flag"] is None:
                    info["log_flag"] = v
            elif info["scale_raw"] is None:
                info["scale_raw"] = v
    if info["label"] is None:
        v = flat(_LABEL_KEYS_FLAT[which])
        if v is not None and not isinstance(v, (dict, list)):
            info["label"] = str(v).strip()
    if info["unit"] is None:
        v = flat(_UNIT_KEYS_FLAT[which])
        if v is not None and not isinstance(v, (dict, list)):
            info["unit"] = str(v).strip()
    if not info["ticks"]:
        raw = flat([f"{which}ticks", f"{which}_ticks", f"{which}major_ticks",
                    f"{which}_major_ticks", f"{which}tick_values", f"{which}_tick_values",
                    f"{which}ticks_values", f"{which}_ticks_values",
                    f"{which}tick", f"{which}_tick", f"{which}刻度"])
        labels = flat([f"{which}ticklabels", f"{which}_tick_labels", f"{which}tick_labels",
                       f"{which}_ticklabels", f"{which}ticks_labels", f"{which}tickslabels",
                       f"{which}tick_texts", f"{which}_tick_texts"])
        positions = flat([f"{which}tickpx", f"{which}_tick_px", f"{which}tickpositions",
                          f"{which}_tick_positions", f"{which}tick_positions",
                          f"{which}_tick_positions_px", f"{which}tick_pixels",
                          f"{which}_tick_pixels", f"{which}ticks_px", f"{which}tickspx",
                          f"{which}_ticks_px", f"{which}ticks_positions",
                          f"{which}ticks_pixels", f"{which}tickpos"])
        labels_ok = labels if isinstance(labels, (list, tuple)) else None
        pos_ok = positions if isinstance(positions, (list, tuple)) else None
        if raw is not None:
            aligned = pos_ok if (pos_ok is not None and len(pos_ok) == len(raw)) else None
            info["ticks"] = _ticks_from(raw, labels_ok, aligned, which)
            info["ticks"] = _merge_px_ticks(info["ticks"], positions)
        elif pos_ok is not None and labels_ok is not None:
            info["ticks"] = _ticks_from(labels_ok, labels_ok, pos_ok, which)

    ticks = [t for t in info["ticks"] if t.get("value") is not None or t.get("px") is not None]
    # sort by value when every tick has a value, keeping labels paired
    if ticks and all(t.get("value") is not None for t in ticks):
        ticks.sort(key=lambda t: t["value"])
    for t in ticks:
        if t.get("label") is None and t.get("value") is not None:
            t["label"] = f"{t['value']:g}"
    info["ticks"] = ticks
    info["scale"] = norm_scale(info["scale_raw"], info["log_flag"], which)
    if which == "x" and info["scale"] == "height_ratio":
        info["scale"] = "linear"
    label, unit = info["label"], info["unit"]
    if label and unit and "(" not in label and unit.lower() not in label.lower():
        label = f"{label} ({unit})"
    elif not label and unit:
        label = f"({unit})"
    info["label"] = label or None
    return info


# --------------------------------------------------------------------------- #
# series
# --------------------------------------------------------------------------- #
_SERIES_KEYS = ["series", "curves", "data_series", "dataseries", "datasets", "dataset",
                "series_list", "serieslist", "plot_series", "plotseries", "lines",
                "bars", "groups", "items", "datalines", "data_lines", "样式", "系列"]


def _merge_style(item):
    out = dict(item)
    for key in ("style", "appearance", "marker", "line", "fill", "stroke",
                "plot", "visual", "options"):
        v, _ = _find(out, [key])
        if isinstance(v, dict):
            for k2, v2 in v.items():
                if k2 not in out:
                    out[k2] = v2
    return out


def _series_attr(item, aliases):
    v, _ = _find(item, aliases)
    if isinstance(v, (dict, list, tuple)):
        return None
    return v


def normalize_series(cfg, notes=None):
    """Return normalized series list (colour may be None)."""
    notes = notes if notes is not None else []
    raw = None
    default_kind = None
    for cont in _iter_dicts(cfg):
        for key in _SERIES_KEYS:
            v, k = _find(cont, [key])
            if v is None:
                continue
            if isinstance(v, (list, tuple)) or isinstance(v, dict):
                raw = v
                nk = _norm_key(k)
                if nk in ("bars",):
                    default_kind = "bar"
                elif nk in ("lines", "datalines"):
                    default_kind = "line"
                break
        if raw is not None:
            break
    if raw is None:
        # a list called "legend" can still carry series names
        for cont in _iter_dicts(cfg):
            v, _ = _find(cont, ["legend"])
            if isinstance(v, list) and v and all(isinstance(x, (str, dict)) for x in v):
                raw = v
                break
    if raw is None:
        return []
    items = []
    if isinstance(raw, dict):
        # single series object?
        keys_norm = {_norm_key(k) for k in raw.keys()}
        single_markers = {"name", "color", "colour", "hex", "kind", "type", "charttype", "label"}
        if keys_norm & single_markers and not all(isinstance(v, (dict, list)) for v in raw.values()):
            items = [raw]
        else:
            for k, v in raw.items():
                if isinstance(v, dict):
                    item = {"name": str(k)}
                    item.update(v)
                    items.append(item)
                elif isinstance(v, (list, tuple)) and len(v) >= 3:
                    items.append({"name": str(k), "color": v})
                elif isinstance(v, str):
                    c = parse_color(v)
                    if c:
                        items.append({"name": str(k), "color": c})
                    else:
                        items.append({"name": str(k), "kind": v})
                else:
                    items.append({"name": str(k)})
    elif isinstance(raw, (list, tuple)):
        for it in raw:
            if isinstance(it, dict):
                items.append(_merge_style(it))
            elif isinstance(it, (list, tuple)) and it:
                item = {"name": str(it[0])}
                if len(it) >= 2:
                    c = parse_color(it[1])
                    if c:
                        item["color"] = c
                    else:
                        item["kind"] = str(it[1])
                if len(it) >= 3:
                    item["kind"] = str(it[2])
                items.append(item)
            elif isinstance(it, str):
                items.append({"name": it})
            else:
                items.append({"name": f"Series {len(items)+1}"})

    series = []
    for i, item in enumerate(items):
        name = _series_attr(item, ["name", "label", "title", "id", "series",
                                   "series_name", "seriesname", "legend",
                                   "display_name", "displayname", "key", "text"])
        name = str(name).strip() if name not in (None, "") else f"Series {i+1}"
        color_raw, _ = _find(item, ["color", "colour", "hex", "hexcolor", "rgb", "rgba",
                                    "stroke", "fill", "line_color", "linecolor",
                                    "line_colour", "marker_color", "markercolor",
                                    "marker_colour", "bar_color", "barcolor",
                                    "series_color", "seriescolor", "color_hex", "c"])
        if isinstance(color_raw, dict):
            color_raw = _find(color_raw, ["color", "colour", "hex", "fill", "stroke", "value"])[0]
        color = parse_color(color_raw)
        kind_raw = _series_attr(item, ["kind", "type", "chart_type", "charttype",
                                       "plot_type", "plottype", "plot_kind", "plotkind",
                                       "geometry", "shape", "mode", "chart_kind",
                                       "chartkind", "series_type", "render"])
        kind, markers = norm_kind(kind_raw or default_kind)
        tol = parse_number(_series_attr(item, ["tolerance", "color_tolerance",
                                               "color_tolerance_rgb", "threshold",
                                               "color_threshold", "dist", "max_dist"]))
        gap = parse_number(_series_attr(item, ["max_gap_px", "max_gap", "maxgap",
                                               "gap_px", "gap"]))
        marker_size = parse_number(_series_attr(item, ["marker_size", "markersize", "ms"]))
        line_w = parse_number(_series_attr(item, ["line_width_px", "linewidth_px",
                                                  "linewidth", "line_width", "lw"]))
        alpha = parse_number(_series_attr(item, ["alpha", "opacity"]))
        edge_raw, _ = _find(item, ["edge_color", "edgecolor", "border_color",
                                   "bordercolor", "edge"])
        edge = parse_color(edge_raw) if not isinstance(edge_raw, dict) else None
        series.append({
            "name": name, "color": color, "kind": kind, "markers": bool(markers),
            "tol": tol, "max_gap_px": gap, "marker_size": marker_size,
            "line_width_px": line_w, "alpha": alpha, "edgecolor": edge,
        })
    return series


# --------------------------------------------------------------------------- #
# top-level
# --------------------------------------------------------------------------- #
def normalize_meta(cfg, image_size=None):
    """Normalize a meta.json / config.json dict.

    Returns a dict with keys: case_id, title, plot_box_px, plot_box_key,
    xlim, ylim, xlim_source, ylim_source, xscale, yscale, xlabel, ylabel,
    xticks, xtick_labels, yticks, ytick_labels, series, figure_width_mm,
    show_legend, ground_truth, output_contract, notes.
    """
    cfg = cfg if isinstance(cfg, dict) else {}
    w = h = None
    if image_size and len(image_size) >= 2:
        w, h = image_size[0], image_size[1]
    notes = []

    case_id = None
    for key in ("case_id", "caseId", "case", "id", "task_id", "name"):
        v, _ = _find(cfg, [key])
        if isinstance(v, (str, int)) and str(v).strip():
            case_id = str(v).strip()
            break
    title = None
    for key in ("title", "figure_title", "chart_title", "plot_title", "caption"):
        v, _ = _find(cfg, [key])
        if isinstance(v, str) and v.strip():
            title = v.strip()
            break

    box, box_key, box_alt = find_plot_box(cfg, w, h)
    xi = axis_info(cfg, "x")
    yi = axis_info(cfg, "y")

    xlim, xlim_source = xi["lim"], xi["lim_source"]
    ylim, ylim_source = yi["lim"], yi["lim_source"]
    if xlim and xlim[0] > xlim[1]:
        xlim = [xlim[1], xlim[0]]
        notes.append("x limits were reversed; sorted ascending")
    if ylim and ylim[0] > ylim[1]:
        ylim = [ylim[1], ylim[0]]
        notes.append("y limits were reversed; sorted ascending")
    yscale = yi["scale"]
    xscale = xi["scale"]
    if yscale == "height_ratio" and ylim is None:
        ylim = [0.0, 1.0]
        ylim_source = "height_ratio_default_[0,1]"
        notes.append("y axis is a height fraction; defaulted ylim to [0,1] of the plot box height")
    if yscale == "log" and ylim and min(ylim) <= 0:
        notes.append("log y axis with non-positive limit; treated as linear")
        yscale = "linear"

    # ticks
    def tick_lists(ax):
        ticks = ax["ticks"]
        vals = [t["value"] for t in ticks if t.get("value") is not None]
        labels = [t["label"] for t in ticks if t.get("label") is not None]
        pairs = [(t["px"], t["value"]) for t in ticks
                 if t.get("px") is not None and t.get("value") is not None]
        return vals, labels, pairs

    xticks, xtick_labels, xtick_pairs = tick_lists(xi)
    yticks, ytick_labels, ytick_pairs = tick_lists(yi)

    series = normalize_series(cfg, notes)
    # a top-level colour list aligned with the series order
    if series and any(s.get("color") is None for s in series):
        for key in ("colors", "colours", "series_colors", "seriescolors", "palette",
                    "line_colors", "linecolors", "bar_colors", "barcolors"):
            v, _ = _find(cfg, [key])
            if isinstance(v, (list, tuple)) and v:
                for i, s in enumerate(series):
                    if s.get("color") is None and i < len(v):
                        c = parse_color(v[i])
                        if c:
                            s["color"] = c
                break

    width_mm = None
    for key in ("figure_width_mm", "width_mm", "fig_width_mm", "figurewidthmm", "widthmm"):
        v = parse_number(_find(cfg, [key])[0])
        if v and 20 <= v <= 400:
            width_mm = v
            break
    if width_mm is None:
        figsize, _ = _find(cfg, ["figsize", "figure_size", "figure_size_in"])
        if isinstance(figsize, (list, tuple)) and len(figsize) >= 2:
            v = parse_number(figsize[0])
            if v and 1 <= v <= 20:
                width_mm = v * 25.4

    show_legend = None
    v, _ = _find(cfg, ["show_legend", "showlegend", "legend_visible", "legendvisible",
                       "legend_enabled", "legend_enable", "legend_show"])
    if isinstance(v, bool):
        show_legend = v
    if show_legend is None:
        v, _ = _find(cfg, ["legend", "show_key", "key"])
        if isinstance(v, bool):
            show_legend = v
        elif isinstance(v, dict):
            b, _ = _find(v, ["show", "visible", "enabled", "display"])
            if isinstance(b, bool):
                show_legend = b

    ground_truth = None
    for key in ("ground_truth", "groundtruth", "validation_data", "reference_csv",
                "reference_csv_path", "truth", "expected_csv", "ground_truth_csv",
                "answer_csv"):
        v, _ = _find(cfg, [key])
        if v is not None:
            ground_truth = v
            break

    contract = fk.contract_copy(cfg)

    return {
        "case_id": case_id,
        "title": title,
        "plot_box_px": box,
        "plot_box_key": box_key,
        "plot_box_alt": box_alt,
        "xlim": xlim,
        "ylim": ylim,
        "xlim_source": xlim_source,
        "ylim_source": ylim_source,
        "xscale": xscale,
        "yscale": yscale,
        "xlabel": xi["label"],
        "ylabel": yi["label"],
        "xticks": xticks,
        "xtick_labels": xtick_labels,
        "xtick_pairs": xtick_pairs,
        "yticks": yticks,
        "ytick_labels": ytick_labels,
        "ytick_pairs": ytick_pairs,
        "xunit": xi["unit"],
        "yunit": yi["unit"],
        "series": series,
        "figure_width_mm": width_mm,
        "show_legend": show_legend,
        "ground_truth": ground_truth,
        "output_contract": contract,
        "notes": notes,
    }
