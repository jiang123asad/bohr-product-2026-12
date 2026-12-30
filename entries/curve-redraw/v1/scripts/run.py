#!/usr/bin/env python3
"""S05 - recover numerical data from a raster plot as editable SVG + CSV.

Runtime entry (platform contract)::

    digitize.py <image> <meta.json> <output_dir>

The axis calibration (plot-box pixels, tick anchors, x/y ranges, linear/log or
height-fraction y) comes from meta.json / the sidecar JSON.  Series are
separated by their configured colours, then traced as lines, bars or markers.
Every recovered point carries a pixel-quantisation uncertainty; gaps and merged
markers are reported instead of being interpolated or split by guesswork.

Outputs: data.csv (``series,x,y``), figure.svg (editable text, vector data),
digitized.csv (rich table with x_px/y_px for verification), figure.png,
overlay.png (recovered geometry drawn back on the source raster),
digitization_report.json and result.json.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import figurekit as fk  # noqa: E402
import meta as mt  # noqa: E402

CHALLENGE_ID = "challenge-c429b75d"
IMG_EXT = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp")


def find_col(cols, aliases):
    for a in aliases:
        for c in cols:
            if str(c).strip().lower() == str(a).lower():
                return c
    for a in aliases:
        for c in cols:
            if str(a).lower() in str(c).strip().lower():
                return c
    return None


def find_image(case, input_dir):
    for key in ("image", "image_path", "figure", "figure_path", "raster",
                "raster_path", "png", "input", "data", "plot_image", "plot"):
        p = fk.resolve_path(fk.case_get(case, key), input_dir)
        if p and os.path.isfile(p) and p.lower().endswith(IMG_EXT):
            return p
    for ext in IMG_EXT:
        p = fk.find_in_dir(input_dir, (), (ext,))
        if p:
            return p
    return None


def find_config(case, input_dir):
    for key in ("meta", "meta_file", "metafile", "meta_path", "config",
                "calibration", "params", "settings", "metadata", "config_file",
                "calibration_file", "axis_meta"):
        p = fk.resolve_path(fk.case_get(case, key), input_dir)
        if p and os.path.isfile(p) and p.lower().endswith(".json") \
                and os.path.basename(p).lower() != "case.json":
            return p
    for name in ("meta.json", "config.json", "calibration.json"):
        p = os.path.join(input_dir, name)
        if os.path.isfile(p):
            return p
    files = [p for p in fk.list_files(input_dir, (".json",), False)
             if os.path.basename(p).lower() != "case.json"]
    if files:
        files.sort(key=lambda p: (0 if "meta" in os.path.basename(p).lower() else 1,
                                  len(p), p.lower()))
        return files[0]
    return None


def _line_centers(indices):
    if not indices:
        return []
    groups = []
    cur = [indices[0]]
    for v in indices[1:]:
        if v - cur[-1] <= 2:
            cur.append(v)
        else:
            groups.append(cur)
            cur = [v]
    groups.append(cur)
    return [sum(g) / float(len(g)) for g in groups]


def auto_box(gray):
    """Largest dark rectangular frame: strongest vertical/horizontal dark lines."""
    import numpy as np
    h, w = gray.shape
    for thresh in (90, 130, 175):
        dark = gray < thresh
        col = dark.sum(axis=0)
        row = dark.sum(axis=1)
        cs = [i for i in range(w) if col[i] > 0.45 * h]
        rs = [i for i in range(h) if row[i] > 0.45 * w]
        cc = _line_centers(cs)
        rc = _line_centers(rs)
        if len(cc) >= 2 and len(rc) >= 2:
            box = [float(cc[0]), float(rc[0]), float(cc[-1]), float(rc[-1])]
            if box[2] - box[0] > 20 and box[3] - box[1] > 20:
                return box, "auto frame"
        # L-shaped axes (left + bottom only): extend from the axis line runs
        if len(cc) >= 1 and len(rc) >= 1:
            cx = int(round(cc[0]))
            ry = int(round(rc[-1]))

            def _extent(mask_1d):
                idx = np.where(mask_1d)[0]
                if len(idx) == 0:
                    return None
                runs = []
                cur = [int(idx[0])]
                for v in idx[1:]:
                    v = int(v)
                    if v - cur[-1] <= 4:
                        cur.append(v)
                    else:
                        runs.append(cur)
                        cur = [v]
                runs.append(cur)
                best = max(runs, key=len)
                return int(best[0]), int(best[-1])

            ey = _extent(dark[:, cx])
            ex = _extent(dark[ry, :])
            if ey and ex and ry > ey[0] + 10:
                box = [float(ex[0]), float(ey[0]), float(ex[1]), float(ry)]
                if box[2] - box[0] > 0.25 * w and box[3] - box[1] > 0.25 * h:
                    return box, "auto frame"
    return [0.08 * w, 0.08 * h, 0.92 * w, 0.92 * h], "image-bounds fallback"


def _frame_score(gray, box):
    """Mean darkest pixel (within ±2px) along the four candidate frame edges."""
    import numpy as np
    h, w = gray.shape
    x0, y0, x1, y1 = [int(round(v)) for v in box]

    def edge_score(points):
        vals = []
        for px, py in points:
            best = 255.0
            for dx in (-2, -1, 0, 1, 2):
                for dy in (-2, -1, 0, 1, 2):
                    xx = min(w - 1, max(0, px + dx))
                    yy = min(h - 1, max(0, py + dy))
                    g = float(gray[yy, xx])
                    if g < best:
                        best = g
            vals.append(best)
        return sum(vals) / max(1, len(vals))

    xs = [int(v) for v in np.linspace(x0, x1, 120)]
    ys = [int(v) for v in np.linspace(y0, y1, 120)]
    return (edge_score([(x, y0) for x in xs]) + edge_score([(x, y1) for x in xs]) +
            edge_score([(x0, y) for y in ys]) + edge_score([(x1, y) for y in ys])) / 4.0


def detect_tick_px(gray, rgb, box, axis, n_expected):
    """Locate axis tick marks along the frame when metadata lacks pixel anchors.

    Returns (sorted_pixel_positions, side) or (None, None).  Only achromatic
    dark pixels are considered so coloured data series are not mistaken for
    ticks.  The match is accepted only when the number of marks equals the
    number of metadata tick values.
    """
    import numpy as np
    if n_expected < 2:
        return None, None
    h, w = gray.shape
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    sat = rgb.max(axis=2) - rgb.min(axis=2)

    def dark_axis(px, py):
        if px < 0 or py < 0 or px >= w or py >= h:
            return False
        return bool(gray[py, px] < 125 and sat[py, px] < 70)

    def groups(vals, gap=2):
        if not vals:
            return []
        out = []
        cur = [vals[0]]
        for v in vals[1:]:
            if v - cur[-1] <= gap:
                cur.append(v)
            else:
                out.append(cur)
                cur = [v]
        out.append(cur)
        return [sum(g) / float(len(g)) for g in out]

    bands = (6, 8, 10)
    if axis == "x":
        for sign in (1, -1):  # outward (below) first, then inward (above)
            for band in bands:
                cand = []
                for px in range(max(0, x0 - 2), min(w, x1 + 3)):
                    hits = 0
                    for d in range(2, band + 1):
                        if dark_axis(px, y1 + sign * d):
                            hits += 1
                    if hits < 2:
                        continue
                    # inward ticks overlap possible gridlines; reject deep vertical lines
                    if sign == -1:
                        deep = sum(1 for d in range(13, 19) if dark_axis(px, y1 - d))
                        if deep > 1:
                            continue
                    cand.append(px)
                centers = [c for c in groups(cand) if x0 - 1 <= c <= x1 + 1]
                if len(centers) == n_expected:
                    return centers, ("outward" if sign == 1 else "inward")
    else:
        for sign in (-1, 1):  # outward (left, x0-d) first, then inward (right)
            for band in bands:
                cand = []
                for py in range(max(0, y0 - 2), min(h, y1 + 3)):
                    hits = 0
                    for d in range(2, band + 1):
                        if dark_axis(x0 + sign * d, py):
                            hits += 1
                    if hits < 2:
                        continue
                    # inward ticks overlap possible gridlines; reject deep horizontal lines
                    if sign == 1:
                        deep = sum(1 for d in range(13, 19) if dark_axis(x0 + d, py))
                        if deep > 1:
                            continue
                    cand.append(py)
                centers = [c for c in groups(cand) if y0 - 1 <= c <= y1 + 1]
                if len(centers) == n_expected:
                    return centers, ("outward" if sign == -1 else "inward")
    return None, None


# --------------------------------------------------------------------------- #
# calibration
# --------------------------------------------------------------------------- #
def fit_axis_pairs(pairs, scale):
    """Least-squares fit t = a*p + b, t=value (linear) or log10(value)."""
    pts = []
    for p, v in pairs:
        pv = mt.parse_number(p)
        vv = mt.parse_number(v)
        if pv is None or vv is None:
            continue
        if scale == "log":
            if vv <= 0:
                continue
            t = math.log10(vv)
        else:
            t = vv
        pts.append((pv, t))
    if len(pts) < 2:
        return None
    pts.sort()
    uniq = {}
    for p, t in pts:
        uniq.setdefault(round(p, 6), []).append(t)
    pts = [(p, sum(ts) / len(ts)) for p, ts in uniq.items()]
    if len(pts) < 2:
        return None
    n = len(pts)
    mp = sum(p for p, _ in pts) / n
    mtv = sum(t for _, t in pts) / n
    den = sum((p - mp) ** 2 for p, _ in pts)
    if den <= 0:
        return None
    a = sum((p - mp) * (t - mtv) for p, t in pts) / den
    b = mtv - a * mp
    resid = max(abs(a * p + b - t) for p, t in pts)
    return {"a": a, "b": b, "n": n, "max_resid": resid,
            "unit": "log10" if scale == "log" else "data"}


def _eval_axis(fit, p):
    t = fit["a"] * p + fit["b"]
    return 10 ** t if fit.get("unit") == "log10" else t


def build_axis_cal(axis, box, lim, scale, pairs):
    """Build one axis calibration dict or return None when limits are unknown."""
    if axis == "x":
        p_lo, p_hi = float(box[0]), float(box[2])
    else:
        p_lo, p_hi = float(box[3]), float(box[1])
    cal = {"axis": axis, "scale": scale, "fit": None, "tick_fit": None,
           "tick_check": None, "notes": [], "lim_source": None, "p_lo": p_lo, "p_hi": p_hi}
    fit = fit_axis_pairs(pairs, scale) if pairs and len(pairs) >= 2 else None
    if fit is not None:
        imp_lo, imp_hi = _eval_axis(fit, p_lo), _eval_axis(fit, p_hi)
        if imp_lo > imp_hi:
            fit = None
            cal["notes"].append("tick-anchor fit had inverted orientation; ignored")
        else:
            cal["tick_fit"] = fit
    if lim is not None:
        lim = [float(lim[0]), float(lim[1])]
        if lim[1] <= lim[0] or (scale == "log" and lim[0] <= 0):
            return None
        if fit is not None:
            imp_lo, imp_hi = _eval_axis(fit, p_lo), _eval_axis(fit, p_hi)
            span = max(abs(lim[1] - lim[0]), 1e-12)
            rel_lo = abs(imp_lo - lim[0]) / max(abs(lim[0]), 1e-12)
            rel_hi = abs(imp_hi - lim[1]) / max(abs(lim[1]), 1e-12)
            rel_lo2 = abs(imp_lo - lim[0]) / span
            rel_hi2 = abs(imp_hi - lim[1]) / span
            consistent = ((rel_lo <= 0.05 and rel_hi <= 0.05) or
                          (rel_lo2 <= 0.02 and rel_hi2 <= 0.02))
            cal["tick_check"] = {"implied_lim": [imp_lo, imp_hi], "meta_lim": lim,
                                 "consistent": bool(consistent),
                                 "max_rel_diff": max(rel_lo, rel_hi)}
            if consistent:
                cal["fit"] = fit
                cal["lim"] = lim
                cal["lim_source"] = "meta_limits+tick_anchors"
            else:
                cal["lim"] = lim
                cal["lim_source"] = "meta_limits"
                cal["notes"].append("tick anchors disagree with meta limits; using meta limits")
        else:
            cal["lim"] = lim
            cal["lim_source"] = "meta_limits"
    elif fit is not None:
        imp_lo, imp_hi = _eval_axis(fit, p_lo), _eval_axis(fit, p_hi)
        if imp_lo >= imp_hi:
            return None
        cal["fit"] = fit
        cal["lim"] = [imp_lo, imp_hi]
        cal["lim_source"] = "tick_anchors"
    else:
        return None
    if cal["fit"] is None:
        lo, hi = cal["lim"]
        if scale == "log":
            if lo <= 0 or hi <= 0:
                return None
            t_lo, t_hi = math.log10(lo), math.log10(hi)
        else:
            t_lo, t_hi = lo, hi
        a = (t_hi - t_lo) / (p_hi - p_lo)
        b = t_lo - a * p_lo
        cal["fit"] = {"a": a, "b": b, "n": 0, "max_resid": 0.0,
                      "unit": "log10" if scale == "log" else "data",
                      "derived_from": "box+limits"}
    cal["box"] = [float(v) for v in box]
    return cal


def cal_to_data(xcal, ycal, px, py):
    xt = xcal["fit"]["a"] * px + xcal["fit"]["b"]
    x = 10 ** xt if xcal["fit"]["unit"] == "log10" else xt
    yt = ycal["fit"]["a"] * py + ycal["fit"]["b"]
    y = 10 ** yt if ycal["fit"]["unit"] == "log10" else yt
    return x, y


def cal_to_px(xcal, ycal, x, y):
    xf, yf = xcal["fit"], ycal["fit"]
    xt = math.log10(x) if xf["unit"] == "log10" and x > 0 else x
    yt = math.log10(y) if yf["unit"] == "log10" and y > 0 else y
    px = (xt - xf["b"]) / xf["a"] if xf["a"] else xcal["p_lo"]
    py = (yt - yf["b"]) / yf["a"] if yf["a"] else ycal["p_lo"]
    return px, py


def cal_uncertainty(cal, representative=None):
    a = abs(cal["fit"]["a"])
    if cal["fit"].get("unit") == "log10":
        rel = 10 ** (a * 0.5) - 1.0
        rep = representative if representative and representative > 0 else 1.0
        return max(rep * rel, 1e-12), rel
    return max(a * 0.5, 1e-12), None


def _rep_value(cal):
    lo, hi = cal["lim"]
    if cal["scale"] == "log" and lo > 0 and hi > 0:
        return math.sqrt(lo * hi)
    return 0.5 * (lo + hi)


# --------------------------------------------------------------------------- #
# colour discovery / extraction helpers
# --------------------------------------------------------------------------- #
def discover_colors(rgb, box, k=8):
    import numpy as np
    from collections import Counter
    patch = rgb[int(box[1]):int(box[3]) + 1, int(box[0]):int(box[2]) + 1].reshape(-1, 3)
    if len(patch) == 0:
        return []
    sat = patch.max(axis=1) - patch.min(axis=1)
    cand = patch[(sat > 45) & (patch.min(axis=1) < 235)]
    if len(cand) == 0:
        return []
    q = (cand // 24).astype(int)
    counts = Counter(map(tuple, q.tolist()))
    chosen = []
    for key, _cnt in counts.most_common(300):
        center = (np.array(key) + 0.5) * 24.0
        if all(np.linalg.norm(center - np.array(c)) > 40 for c in chosen):
            chosen.append([float(x) for x in center])
        if len(chosen) >= k:
            break
    out = []
    for c in chosen:
        d = np.sqrt(((cand - np.array(c, dtype=np.float32)) ** 2).sum(axis=1))
        near = cand[d <= 40]
        if len(near) > 0:
            c = near.mean(axis=0)
        out.append(fk.rgb_to_hex(c))
    return out


def _is_neutral_dark(rgb):
    if not rgb:
        return False
    return (max(rgb) - min(rgb) < 45) and (sum(rgb) / 3.0 < 110)


def _snap(v, lim):
    if not lim or len(lim) < 2:
        return v
    span = abs(float(lim[1]) - float(lim[0]))
    tol = 1e-9 * max(1.0, span)
    if abs(v) <= tol:
        return 0.0
    for b in lim:
        if abs(v - float(b)) <= tol:
            return float(b)
    return v


def _fmt_num(v, lim):
    return f"{_snap(v, lim):.8g}"


# --------------------------------------------------------------------------- #
# figure redraw + QA
# --------------------------------------------------------------------------- #
def _in_lim(v, lim, scale):
    lo, hi = min(lim), max(lim)
    if scale == "log":
        return v > 0 and lo * (1 - 1e-6) <= v <= hi * (1 + 1e-6)
    span = max(abs(hi - lo), 1e-12)
    return (lo - 1e-6 * span) <= v <= (hi + 1e-6 * span)


def redraw_figure(out_svg, series, records, xcal, ycal, norm, width_mm, img_w, img_h):
    """Write an editable SVG that mirrors the recovered data and metadata."""
    import matplotlib
    matplotlib.use("Agg")
    matplotlib.rcParams["svg.fonttype"] = "none"
    matplotlib.rcParams["font.family"] = "DejaVu Sans"
    matplotlib.rcParams["svg.hashsalt"] = "curve-redraw-v1"
    matplotlib.rcParams["axes.unicode_minus"] = False
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator, LogLocator, FuncFormatter

    aspect = float(img_h) / max(1.0, float(img_w))
    fig_h_mm = max(36.0, min(220.0, width_mm * aspect))
    fig, ax = plt.subplots(figsize=(width_mm / 25.4, fig_h_mm / 25.4))
    fig.patch.set_facecolor("white")

    def _size_pt(px):
        return px / max(1.0, float(img_w)) * (width_mm / 25.4) * 72.0

    for s in series:
        rs = [r for r in records if r["series"] == s["name"]]
        if not rs:
            continue
        color = s["color"]
        alpha = s["alpha"] if s.get("alpha") is not None else 1.0
        if s["kind"] == "bar":
            xs = [r["x"] for r in rs]
            tops = [r["y"] for r in rs]
            bases = [r.get("y_base", ycal["lim"][0]) for r in rs]
            widths = [r.get("bar_width") for r in rs]
            fallback_w = abs(xcal["lim"][1] - xcal["lim"][0]) * 0.6 / max(1, len(rs))
            widths = [w if (w and w > 0) else fallback_w for w in widths]
            if ycal["scale"] == "log":
                positive = [v for v in tops if v > 0]
                floor = ycal["lim"][0] if ycal["lim"][0] > 0 else (min(positive) * 0.5 if positive else 1.0)
                bases = [b if b > 0 else floor for b in bases]
                tops = [t if t > 0 else floor for t in tops]
                heights = [max(t - b, abs(t) * 1e-6) if t > b else abs(t) * 1e-6
                           for t, b in zip(tops, bases)]
            else:
                heights = [max(t - b, 0.0) if t >= b else 0.0
                           for t, b in zip(tops, bases)]
            has_edge = any(r.get("has_edge") for r in rs)
            ax.bar(xs, heights, width=widths, bottom=bases, color=color, alpha=alpha,
                   label=s["name"], align="center",
                   edgecolor=("black" if has_edge else "none"),
                   linewidth=(0.5 if has_edge else 0.0))
        elif s["kind"] == "scatter":
            xs = [r["x"] for r in rs]
            ys = [r["y"] for r in rs]
            if s.get("marker_size"):
                ms = float(s["marker_size"])
            else:
                d_px = next((r.get("marker_diam_px") for r in rs
                             if r.get("marker_diam_px")), 0) or 4.0
                ms = _size_pt(d_px)
            ms = max(2.0, min(14.0, ms))
            ax.plot(xs, ys, linestyle="None", marker="o", markersize=ms,
                    color=color, alpha=alpha, label=s["name"], markeredgewidth=0.0)
        else:
            lw_px = s.get("line_width_px_est")
            if s.get("line_width_px"):
                lw = float(s["line_width_px"])
            elif lw_px:
                lw = max(0.6, min(4.0, _size_pt(float(lw_px)) * 0.95))
            else:
                lw = 1.4
            segs = sorted({r["segment"] for r in rs})
            for i, seg in enumerate(segs):
                part = sorted([r for r in rs if r["segment"] == seg], key=lambda r: r["x"])
                kw = {}
                if s.get("markers"):
                    d_px = s.get("marker_diam_px") or 4.0
                    kw = {"marker": "o", "markersize": max(2.0, min(12.0, _size_pt(float(d_px)))),
                          "markeredgewidth": 0.0}
                ax.plot([r["x"] for r in part], [r["y"] for r in part], "-",
                        lw=lw, color=color, alpha=alpha,
                        label=s["name"] if i == 0 else None, **kw)

    if xcal["scale"] == "log":
        ax.set_xscale("log")
    if ycal["scale"] == "log":
        ax.set_yscale("log")
    xlim, ylim = list(xcal["lim"]), list(ycal["lim"])
    ax.set_xlim(xlim)
    ax.set_ylim(ylim)

    applied = {"x": None, "y": None}

    def apply_ticks(which, vals, labels, scale, lim):
        if vals:
            pairs = [(v, l) for v, l in zip(vals, labels or [f"{v:g}"] * len(vals))
                     if _in_lim(v, lim, scale)]
            if pairs:
                tv = [v for v, _ in pairs]
                tl = [l for _, l in pairs]
                if which == "x":
                    ax.set_xticks(tv)
                    ax.set_xticklabels(tl)
                else:
                    ax.set_yticks(tv)
                    ax.set_yticklabels(tl)
                applied[which] = tl
                return
        if scale == "log":
            axis_obj = ax.xaxis if which == "x" else ax.yaxis
            axis_obj.set_major_locator(LogLocator(base=10.0, subs=(1.0,), numticks=8))
            axis_obj.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
        else:
            axis_obj = ax.xaxis if which == "x" else ax.yaxis
            axis_obj.set_major_locator(MaxNLocator(nbins=5))

    apply_ticks("x", norm.get("xticks") or [], norm.get("xtick_labels") or [], xcal["scale"], xlim)
    apply_ticks("y", norm.get("yticks") or [], norm.get("ytick_labels") or [], ycal["scale"], ylim)

    if norm.get("xlabel"):
        ax.set_xlabel(str(norm["xlabel"]), fontsize=8)
    if norm.get("ylabel"):
        ax.set_ylabel(str(norm["ylabel"]), fontsize=8)
    if norm.get("title"):
        ax.set_title(str(norm["title"]), fontsize=9)
    show_legend = norm.get("show_legend")
    if show_legend is None:
        show_legend = len(series) >= 1
    if show_legend and series:
        ax.legend(fontsize=6.5, frameon=False, loc="best")
    ax.tick_params(axis="both", labelsize=7, width=0.8, length=3.0)
    for sp in ax.spines.values():
        sp.set_visible(True)
        sp.set_linewidth(0.8)
        sp.set_color("black")
    fig.tight_layout(pad=0.5)
    meta_kw = {"Date": None, "Creator": "curve-redraw digitize.py"}
    if norm.get("title"):
        meta_kw["Title"] = str(norm["title"])
    fig.savefig(out_svg, format="svg", metadata=meta_kw)
    plt.close(fig)
    return fig_h_mm, applied


def draw_overlay(out_png, pil_image, records, series, box, w, h):
    """Raster overlay of recovered geometry on the source image (QA artifact)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    fig, ax = plt.subplots(figsize=(max(4.0, w / 120.0), max(3.0, h / 120.0)))
    ax.imshow(pil_image)
    for s in series:
        rs = [r for r in records if r["series"] == s["name"]]
        if not rs:
            continue
        if s["kind"] == "bar":
            for r in rs:
                wpx = float(r.get("width_px") or 4.0)
                y0 = float(r["y_px"])
                y1 = float(r.get("base_px") if r.get("base_px") is not None else box[3])
                ax.add_patch(Rectangle((r["x_px"] - wpx / 2.0, y0), wpx, max(1.0, y1 - y0),
                                       fill=False, edgecolor=s["color"], linewidth=0.8))
        elif s["kind"] == "scatter":
            ax.plot([r["x_px"] for r in rs], [r["y_px"] for r in rs], "o", ms=3,
                    mfc="none", mec=s["color"], mew=0.8)
        else:
            for seg in sorted({r["segment"] for r in rs}):
                part = sorted([r for r in rs if r["segment"] == seg], key=lambda r: r["x"])
                ax.plot([r["x_px"] for r in part], [r["y_px"] for r in part], "-",
                        color=s["color"], lw=0.9, alpha=0.95)
    ax.set_xlim(0, w)
    ax.set_ylim(h, 0)
    ax.set_axis_off()
    fig.tight_layout(pad=0.0)
    fig.savefig(out_png, dpi=130, facecolor="white")
    plt.close(fig)


def svg_qa(svg_path, expected_texts, series, val):
    doc = fk.SVGDocument(svg_path)
    raw = doc.raw.lower()
    images = [e for e in doc.root.iter() if fk.local_name(e.tag) == "image"]
    val.check("svg-no-raster", len(images) == 0, f"{len(images)} <image> element(s)")
    texts = doc.texts()
    text_join = " ".join(t["text"] for t in texts)
    val.check("svg-text-editable", len(texts) >= 2, f"{len(texts)} <text> element(s)")
    seen = set()
    for t in expected_texts:
        if not t or t in seen:
            continue
        seen.add(t)
        val.check(f"svg-text:{t}", t in text_join, "label missing from SVG text")
    geo = [e for e in doc.root.iter()
           if fk.local_name(e.tag) in ("path", "line", "rect", "polyline", "polygon", "circle")]
    val.check("svg-vector-geometry", len(geo) >= 1, "no vector primitives")
    for s in series:
        if s.get("color"):
            val.check(f"svg-color:{s['name']}", s["color"].lower() in raw, s["color"])
    return {"text_elements": len(texts),
            "texts": [t["text"] for t in texts][:80],
            "vector_elements": len(geo),
            "image_elements": len(images)}


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--meta", default=None)
    ap.add_argument("positional", nargs="*")
    args = ap.parse_args(argv)

    image_path = None
    cfg_path = args.meta
    case = None
    case_path = None
    pos = list(args.positional)
    if len(pos) >= 3:
        image_path, cfg_path, args.out = pos[0], pos[1], pos[2]
    elif len(pos) == 2:
        if pos[0].lower().endswith(IMG_EXT):
            image_path = pos[0]
            if pos[1].lower().endswith(".json"):
                cfg_path = pos[1]
            else:
                args.out = pos[1]
        else:
            args.input, args.out = pos[0], pos[1]
    elif len(pos) == 1:
        if pos[0].lower().endswith(IMG_EXT):
            image_path = pos[0]
        else:
            args.input = pos[0]

    out_dir = os.path.abspath(args.out)
    fk.ensure_dir(out_dir)

    if image_path:
        image_path = os.path.abspath(image_path)
        input_dir = os.path.dirname(image_path)
        if not cfg_path:
            cfg_path = find_config({}, input_dir)
        cfg = fk.read_json(cfg_path, {}) if cfg_path else {}
        if not isinstance(cfg, dict):
            cfg = {}
        case = dict(cfg)
        case["image"] = image_path
        if cfg_path:
            case.setdefault("config", cfg_path)
            case.setdefault("meta", cfg_path)
        if not any(k in case for k in ("case_id", "caseId", "id", "task_id")):
            case["case_id"] = Path(image_path).stem
    else:
        case_path = os.path.abspath(args.input)
        input_dir = os.path.dirname(case_path)
        case = fk.load_case(case_path)

    result = fk.base_result(case, CHALLENGE_ID, status="error",
                            summary="No raster plot digitized.")
    val = fk.Validation()
    if case_path:
        result["sources"].append(fk.source_entry(case_path, "case"))
    if not image_path:
        image_path = find_image(case, input_dir)
    if not cfg_path:
        cfg_path = find_config(case, input_dir)
    cfg = fk.read_json(cfg_path, {}) if cfg_path else {}
    if not isinstance(cfg, dict):
        cfg = {}
    if image_path:
        result["sources"].append(fk.source_entry(image_path, "raster"))
    if cfg_path:
        result["sources"].append(fk.source_entry(cfg_path, "meta"))

    if not image_path:
        result["status"] = "empty"
        result["summary"] = "No raster figure found."
        result["missing"].append("raster image")
        fk.finalize(result, out_dir, val, [])
        print("EMPTY: no image")
        return 0
    try:
        from PIL import Image
        import numpy as np
        from scipy import ndimage
        im = Image.open(image_path).convert("RGB")
        rgb = np.asarray(im, dtype=np.float32)
        gray = np.asarray(im.convert("L"), dtype=np.float32)
    except Exception as exc:  # noqa: BLE001
        result["status"] = "error"
        result["summary"] = f"Image unreadable or numpy/PIL/scipy missing: {exc}"
        val.check("pipeline", False, result["summary"])
        fk.finalize(result, out_dir, val, [])
        print("ERROR: image stack")
        return 1
    h, w = gray.shape

    # merge case + sidecar so inline fields are not lost
    meta_src = {}
    if isinstance(case, dict):
        for k, v in case.items():
            if k not in ("output_contract", "outputContract", "contract"):
                meta_src[k] = v
    if isinstance(cfg, dict):
        meta_src.update(cfg)
    norm = mt.normalize_meta(meta_src, (w, h))
    extra_notes = list(norm.get("notes") or [])
    case_id = norm.get("case_id") or fk.case_id_of(case)
    if not case_id or case_id == "unknown-case":
        case_id = Path(image_path).stem
    result["case_id"] = case_id
    if isinstance(case, dict):
        case["case_id"] = case_id

    box = norm.get("plot_box_px")
    if box is None:
        box, box_source = auto_box(gray)
    else:
        box_source = "config"
        alt = norm.get("plot_box_alt")
        if alt and alt[2] <= w - 1 and alt[3] <= h - 1 \
                and alt[2] > alt[0] and alt[3] > alt[1]:
            s_cur = _frame_score(gray, box)
            s_alt = _frame_score(gray, alt)
            if s_alt + 25 < s_cur:
                extra_notes.append(
                    f"plot box list interpreted as [x,y,width,height] -> {alt} "
                    f"(frame score {s_alt:.0f} vs {s_cur:.0f})")
                box = alt
    box = [max(0, min(w - 1, float(box[0]))), max(0, min(h - 1, float(box[1]))),
           max(0, min(w - 1, float(box[2]))), max(0, min(h - 1, float(box[3])))]
    if box[2] <= box[0] or box[3] <= box[1]:
        result["status"] = "error"
        result["summary"] = "Invalid plot box."
        val.check("pipeline", False, result["summary"])
        fk.finalize(result, out_dir, val, [])
        print("ERROR: bad box")
        return 0

    xlim = norm.get("xlim")
    ylim = norm.get("ylim")
    xscale_norm = norm.get("xscale") or "linear"
    yscale_norm = norm.get("yscale") or "linear"
    xscale = "log" if str(xscale_norm).startswith("log") else "linear"
    y_axis_mode = "log" if str(yscale_norm).startswith("log") else (
        "height_ratio" if str(yscale_norm).startswith("height_ratio") else "linear")
    yscale = "log" if y_axis_mode == "log" else "linear"

    xcal = build_axis_cal("x", box, xlim, xscale, norm.get("xtick_pairs") or [])
    if xcal is None and len(norm.get("xticks") or []) >= 2:
        tv = sorted(float(v) for v in norm["xticks"] if (v > 0 if xscale == "log" else True))
        if len(tv) >= 2:
            det_px, side = detect_tick_px(gray, rgb, box, "x", len(tv))
            if det_px and len(det_px) == len(tv):
                xcal = build_axis_cal("x", box, None, xscale, list(zip(det_px, tv)))
                if xcal is not None:
                    xcal["lim_source"] = "image_tick_marks"
                    extra_notes.append(
                        f"x tick marks detected on the frame ({side}); limits derived from ticks")
            if xcal is None:
                xcal = build_axis_cal("x", box, [tv[0], tv[-1]], xscale,
                                      norm.get("xtick_pairs") or [])
                if xcal is not None:
                    xcal["lim_source"] = "ticks_span"
                    extra_notes.append("x limits inferred from the outermost metadata ticks")
    if xcal is None:
        result["status"] = "error"
        result["summary"] = "xlim missing from calibration."
        result["missing"].append("xlim")
        val.check("pipeline", False, result["summary"])
        fk.finalize(result, out_dir, val, [])
        print("ERROR: xlim missing")
        return 0

    ycal = build_axis_cal("y", box, ylim, yscale, norm.get("ytick_pairs") or [])
    if ycal is None and len(norm.get("yticks") or []) >= 2:
        tv = sorted(float(v) for v in norm["yticks"] if (v > 0 if yscale == "log" else True))
        if len(tv) >= 2:
            det_px, side = detect_tick_px(gray, rgb, box, "y", len(tv))
            if det_px and len(det_px) == len(tv):
                pairs_y = list(zip(sorted(det_px, reverse=True), tv))
                ycal = build_axis_cal("y", box, None, yscale, pairs_y)
                if ycal is not None:
                    ycal["lim_source"] = "image_tick_marks"
                    extra_notes.append(
                        f"y tick marks detected on the frame ({side}); limits derived from ticks")
            if ycal is None:
                ycal = build_axis_cal("y", box, [tv[0], tv[-1]], yscale,
                                      norm.get("ytick_pairs") or [])
                if ycal is not None:
                    ycal["lim_source"] = "ticks_span"
                    extra_notes.append("y limits inferred from the outermost metadata ticks")
    if ycal is None:
        result["status"] = "error"
        result["summary"] = "ylim missing from calibration."
        result["missing"].append("ylim")
        val.check("pipeline", False, result["summary"])
        fk.finalize(result, out_dir, val, [])
        print("ERROR: ylim missing")
        return 0

    xlim = list(xcal["lim"])
    ylim = list(ycal["lim"])
    x_unc, x_rel = cal_uncertainty(xcal, _rep_value(xcal))
    y_unc, y_rel = cal_uncertainty(ycal, _rep_value(ycal))

    # ---- series configuration ----
    series_cfg = norm.get("series") or []
    detected = []
    if (not series_cfg) or any(s.get("color") is None for s in series_cfg):
        detected = discover_colors(rgb, box, 8)
    series = []
    for i, s in enumerate(series_cfg):
        color = s.get("color")
        if color is None:
            if detected:
                color = detected[i % len(detected)]
            else:
                color = mt._TAB10[i % len(mt._TAB10)]
            extra_notes.append(
                f"series '{s.get('name')}': colour missing in metadata; assigned {color} from image/palette")
        series.append({
            "name": str(s.get("name") or f"Series {i+1}"),
            "color": color,
            "kind": s.get("kind") or "line",
            "markers": bool(s.get("markers")),
            "tol": s.get("tol"),
            "max_gap_px": float(s.get("max_gap_px") or 6.0),
            "marker_size": s.get("marker_size"),
            "line_width_px": s.get("line_width_px"),
            "alpha": s.get("alpha"),
            "edgecolor": s.get("edgecolor"),
        })
    if not series:
        for i, c in enumerate(detected[:6]):
            series.append({"name": f"Series {i+1}", "color": c, "kind": "line",
                           "markers": False, "tol": None, "max_gap_px": 6.0,
                           "marker_size": None, "line_width_px": None,
                           "alpha": None, "edgecolor": None})
    if not series:
        result["status"] = "empty"
        result["summary"] = "No series configured and no dominant colours found in the plot area."
        result["missing"].append("series")
        fk.finalize(result, out_dir, val, [])
        print("EMPTY: no series")
        return 0

    # default and explicit tolerances
    min_pair = 1e9
    color_rgb = []
    for s in series:
        c = fk.color_rgb(s["color"])
        if c is None:
            c = (0, 0, 0)
            s["color"] = "#000000"
        color_rgb.append(c)
    for i in range(len(series)):
        for j in range(i + 1, len(series)):
            min_pair = min(min_pair, math.sqrt(sum((a - b) ** 2 for a, b in zip(color_rgb[i], color_rgb[j]))))
    default_tol = 45.0
    if len(series) > 1 and min_pair < 1e8:
        default_tol = min(45.0, max(22.0, 0.48 * min_pair))

    mask_rgb = rgb[int(box[1]):int(box[3]) + 1, int(box[0]):int(box[2]) + 1]
    bh, bw = mask_rgb.shape[:2]
    dists = []
    for c in color_rgb:
        dists.append(np.sqrt(((mask_rgb - np.array(c, dtype=np.float32)) ** 2).sum(axis=2)))
    overlap_frac = 0.0
    if len(series) > 1:
        counts = np.zeros((bh, bw), dtype=np.int16)
        for d in dists:
            counts += (d <= 45).astype(np.int16)
        overlap_frac = float((counts > 1).mean())
    for si, s in enumerate(series):
        d = dists[si]
        tol = float(s["tol"]) if s.get("tol") else default_tol
        tol = max(5.0, min(180.0, tol))
        mask = d <= tol
        if len(series) > 1:
            other = np.min(np.stack([dists[j] for j in range(len(series)) if j != si]), axis=0)
            mask &= d <= other + 0.5
        if _is_neutral_dark(color_rgb[si]):
            ring = 2
            mask[:ring, :] = False
            mask[-ring:, :] = False
            mask[:, :ring] = False
            mask[:, -ring:] = False
        s["_mask"] = mask
        s["_tol"] = tol
        s["_dist"] = d

    # ---- extract per series ----
    records = []
    series_report = []
    unresolved = []
    fit_metrics = {}
    for si, s in enumerate(series):
        mask = s["_mask"]
        n_pixels = int(mask.sum())
        sr = {"name": s["name"], "color": s["color"], "kind": s["kind"],
              "tolerance_rgb": round(s["_tol"], 2),
              "points": 0, "segments": 0, "pixels": n_pixels,
              "uncertainty": {"x": x_unc, "y": y_unc}}
        if x_rel:
            sr["uncertainty"]["x_rel"] = x_rel
        if y_rel:
            sr["uncertainty"]["y_rel"] = y_rel
        local = []
        fit = {}
        seg_count = 0
        if n_pixels == 0:
            unresolved.append(f"{s['name']}: no pixels within the colour tolerance")
            series_report.append(sr)
            fit_metrics[s["name"]] = {"pixels": 0, "points": 0}
            continue

        if s["kind"] == "bar":
            lab, nlab = ndimage.label(mask)
            ious = []
            wpix = []
            comps = []
            for k in range(1, nlab + 1):
                ys, xs = np.where(lab == k)
                if len(xs) < 6:
                    continue
                x0, x1 = int(xs.min()), int(xs.max())
                ytop, ybot = int(ys.min()), int(ys.max())
                if (x1 - x0) < 1 or (ybot - ytop) < 2:
                    continue
                # thin horizontal legend swatch away from the baseline
                if (ybot - ytop) <= 3 and (x1 - x0) > 2 * (ybot - ytop + 1) and ybot < bh - 4:
                    continue
                gx0, gx1 = int(box[0]) + x0, int(box[0]) + x1
                gy0, gy1 = int(box[1]) + ytop, int(box[1]) + ybot
                mid_y = min(h - 1, max(0, (gy0 + gy1) // 2))
                mid_x = min(w - 1, max(0, (gx0 + gx1) // 2))

                def _dark_px(px, py):
                    if px < 0 or py < 0 or px >= w or py >= h:
                        return False
                    if gray[py, px] >= 110:
                        return False
                    c = rgb[py, px]
                    return float(c.max() - c.min()) < 60

                left_edge = _dark_px(gx0 - 1, mid_y)
                right_edge = _dark_px(gx1 + 1, mid_y)
                top_edge = _dark_px(mid_x, gy0 - 1)
                x0_eff = x0 - (1 if left_edge else 0)
                x1_eff = x1 + (1 if right_edge else 0)
                ytop_eff = ytop - (1 if top_edge else 0)
                px_center = box[0] + (x0_eff + x1_eff) / 2.0
                py_top = box[1] + ytop_eff
                xv, yv = cal_to_data(xcal, ycal, px_center, py_top)
                width_px = float(x1_eff - x0_eff + 1)
                xl, _ = cal_to_data(xcal, ycal, px_center - width_px / 2.0, py_top)
                xr, _ = cal_to_data(xcal, ycal, px_center + width_px / 2.0, py_top)
                width_data = abs(xr - xl)
                touches_bottom = ybot >= bh - 3
                if touches_bottom:
                    _, yb = cal_to_data(xcal, ycal, px_center, box[3])
                    base_px = float(box[3])
                else:
                    _, yb = cal_to_data(xcal, ycal, px_center, box[1] + ybot + 1)
                    base_px = box[1] + ybot + 1
                bbox_area = (x1 - x0 + 1) * (ybot - ytop + 1)
                fill_iou = len(xs) / max(1, bbox_area)
                comps.append({
                    "area": int(len(xs)), "width": float(x1 - x0 + 1),
                    "height": float(ybot - ytop + 1), "touches_bottom": bool(touches_bottom),
                    "x_px": px_center, "fill_iou": fill_iou, "width_px": width_px,
                    "record": {
                        "series": s["name"], "kind": "bar", "segment": 1,
                        "x": xv, "y": yv, "x_px": px_center, "y_px": py_top,
                        "x_uncertainty": x_unc, "y_uncertainty": y_unc,
                        "bar_width": width_data, "y_base": yb,
                        "width_px": width_px, "base_px": base_px,
                        "has_edge": bool(left_edge or right_edge or top_edge),
                        "note": "bar top; width=%.1f px%s" % (
                            width_px, "; dark edge included" if (left_edge or right_edge or top_edge) else ""),
                    },
                })
            # conservative legend-swatch filter: tiny isolated corner block, not on baseline
            if len(comps) >= 3:
                med_area = sorted(c["area"] for c in comps)[len(comps) // 2]
                keptc = []
                for c in comps:
                    aspect = c["width"] / max(1.0, c["height"])
                    if (c["area"] < 0.25 * med_area and c["height"] <= max(6.0, 0.06 * bh)
                            and not c["touches_bottom"] and 0.35 <= aspect <= 3.0):
                        extra_notes.append(
                            f"{s['name']}: ignored small legend-like block at x≈{c['x_px']:.0f}px")
                        continue
                    keptc.append(c)
                comps = keptc
            for c in comps:
                ious.append(c["fill_iou"])
                wpix.append(c["width_px"])
                local.append(c["record"])
            local.sort(key=lambda r: (r["x"], r["y"]))
            seg_count = 1 if local else 0
            fit = {"bars": len(local),
                   "fill_iou_mean": round(sum(ious) / len(ious), 4) if ious else None,
                   "width_px_median": round(sorted(wpix)[len(wpix) // 2], 2) if wpix else None}

        elif s["kind"] == "scatter":
            lab, nlab = ndimage.label(mask)
            clusters = []
            for k in range(1, nlab + 1):
                ys, xs = np.where(lab == k)
                if len(xs) < 3:
                    continue
                clusters.append({
                    "px": box[0] + float(xs.mean()), "py": box[1] + float(ys.mean()),
                    "area": int(len(xs)),
                    "w": float(xs.max() - xs.min() + 1),
                    "h": float(ys.max() - ys.min() + 1),
                    "xs": xs, "ys": ys,
                })
            small = [c["area"] for c in clusters if c["area"] > 3]
            med = sorted(small)[len(small) // 2] if small else 1
            diams = [max(c["w"], c["h"]) for c in clusters]
            diam = sorted(diams)[len(diams) // 2] if diams else 4.0
            contains = []
            for c in clusters:
                xv, yv = cal_to_data(xcal, ycal, c["px"], c["py"])
                note = "marker centroid"
                unc_scale = 1.0
                if c["area"] > max(4 * med, 30):
                    note = "merged/overlapping markers; centroid only"
                    unc_scale = 2.0
                    unresolved.append(f"{s['name']}: merged marker cluster at x≈{xv:.3g}")
                cx = c["px"] - box[0]
                cy = c["py"] - box[1]
                rr = max(1.0, diam / 2.0 + 0.75)
                dd = np.sqrt((c["xs"] - cx) ** 2 + (c["ys"] - cy) ** 2)
                contain = float((dd <= rr).mean())
                contains.append(contain)
                local.append({
                    "series": s["name"], "kind": "scatter", "segment": 1,
                    "x": xv, "y": yv, "x_px": c["px"], "y_px": c["py"],
                    "x_uncertainty": x_unc * unc_scale,
                    "y_uncertainty": y_unc * unc_scale,
                    "marker_diam_px": c["w"],
                    "note": note,
                })
            local.sort(key=lambda r: (r["x"], r["y"]))
            seg_count = 1 if local else 0
            fit = {"markers": len(local),
                   "diameter_px_median": round(float(diam), 2) if clusters else None,
                   "centroid_containment_mean": round(sum(contains) / len(contains), 4) if contains else None}
            if clusters:
                s["marker_diam_px"] = diam

        else:
            # line: connected components (drops legend swatches), then per-column
            # median y; pieces are chained across small occlusions, split at gaps
            lab, nlab = ndimage.label(mask, structure=np.ones((3, 3), dtype=int))
            pieces = []
            for k in range(1, nlab + 1):
                ys_k, xs_k = np.where(lab == k)
                if len(xs_k) < 3:
                    continue
                xmin_k, xmax_k = int(xs_k.min()), int(xs_k.max())
                ymin_k, ymax_k = int(ys_k.min()), int(ys_k.max())
                cw = xmax_k - xmin_k + 1
                ch = ymax_k - ymin_k + 1
                xs_img_k = box[0] + xs_k
                ys_img_k = box[1] + ys_k
                in_band_k = (ys_img_k.max() < box[1] + 0.30 * bh or
                             ys_img_k.min() > box[3] - 0.30 * bh or
                             xs_img_k.max() < box[0] + 0.24 * bw or
                             xs_img_k.min() > box[2] - 0.24 * bw)
                if (ch <= max(6, int(0.025 * bh)) and cw <= max(40, int(0.12 * bw))
                        and cw >= 2.0 * ch and in_band_k):
                    extra_notes.append(
                        f"{s['name']}: ignored legend-like horizontal swatch near "
                        f"x≈{xs_img_k.min():.0f}px")
                    continue
                comp_cols = []
                for xcol in np.unique(xs_k):
                    ysc = ys_k[xs_k == xcol]
                    if len(ysc) > 0.55 * bh:
                        continue  # vertical block, not a trace
                    comp_cols.append((int(xcol), ysc, float(np.median(ysc))))
                if comp_cols:
                    comp_cols.sort(key=lambda c: c[0])
                    pieces.append(comp_cols)
            pieces.sort(key=lambda pc: pc[0][0])
            segs = []
            for pc in pieces:
                if segs:
                    prev_end = segs[-1][-1][0]
                    start = pc[0][0]
                    if start > prev_end and start - prev_end <= s["max_gap_px"]:
                        segs[-1].extend(pc)
                        continue
                segs.append(list(pc))
            columns = [c for sg in segs for c in sg]
            if not columns:
                unresolved.append(
                    f"{s['name']}: colour mask present but no column-like trace (vertical block?)")
                series_report.append(sr)
                fit_metrics[s["name"]] = {"pixels": n_pixels, "columns": 0, "points": 0}
                continue
            thick_samples = [len(c[1]) for c in columns]
            thickness = float(np.median(thick_samples)) if thick_samples else 1.0
            r_match = max(2.0, thickness / 2.0 + 1.5)
            gaps = []
            for a, b in zip(segs, segs[1:]):
                if a and b and b[0][0] > a[-1][0]:
                    gaps.append({"x_px": box[0] + (a[-1][0] + b[0][0]) / 2.0,
                                 "missing_px": b[0][0] - a[-1][0] - 1})
            seg_count = len(segs)
            total_px = 0
            matched_px = 0
            for gi, seg in enumerate(segs):
                for xcol, ys, ymed in seg:
                    px = box[0] + xcol
                    py = box[1] + ymed
                    xv, yv = cal_to_data(xcal, ycal, px, py)
                    local.append({
                        "series": s["name"], "kind": "line", "segment": gi + 1,
                        "x": xv, "y": yv, "x_px": px, "y_px": py,
                        "x_uncertainty": x_unc, "y_uncertainty": y_unc,
                        "note": "" if seg_count == 1 else f"segment {gi + 1}",
                    })
                    total_px += len(ys)
                    matched_px += int((np.abs(ys - ymed) <= r_match).sum())
            local.sort(key=lambda r: (r["segment"], r["x"], r["y"]))
            s["line_width_px_est"] = thickness
            fit = {"columns": len(columns),
                   "line_width_px": round(thickness, 2),
                   "pixel_recall": round(matched_px / max(1, total_px), 4),
                   "match_radius_px": round(r_match, 2),
                   "coverage_fraction": round(len(columns) / max(1, bw), 4)}
            if gaps:
                unresolved.append(f"{s['name']}: {len(gaps)} gap(s) in the trace, left unconnected")

        records.extend(local)
        sr["points"] = len(local)
        sr["segments"] = seg_count
        sr["fit"] = fit
        series_report.append(sr)
        fit_metrics[s["name"]] = fit

    if not records:
        result["status"] = "empty"
        result["summary"] = "No coloured data pixels recovered."
        fk.finalize(result, out_dir, val, [])
        print("EMPTY: no data pixels")
        return 0

    # ---- CSV outputs ----
    data_csv = os.path.join(out_dir, "data.csv")
    with open(data_csv, "w", newline="", encoding="utf-8") as fh:
        wr = csv.writer(fh)
        wr.writerow(["series", "x", "y"])
        for r in records:
            wr.writerow([r["series"], _fmt_num(r["x"], xlim), _fmt_num(r["y"], ylim)])

    csv_path = os.path.join(out_dir, "digitized.csv")
    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        wr = csv.writer(fh)
        wr.writerow(["series", "kind", "segment", "x", "y", "x_px", "y_px",
                     "x_uncertainty", "y_uncertainty", "bar_width", "y_base", "note"])
        for r in records:
            wr.writerow([
                r["series"], r["kind"], r["segment"],
                _fmt_num(r["x"], xlim), _fmt_num(r["y"], ylim),
                f"{r['x_px']:.3f}", f"{r['y_px']:.3f}",
                f"{r['x_uncertainty']:.6g}", f"{r['y_uncertainty']:.6g}",
                f"{r['bar_width']:.8g}" if r.get("bar_width") is not None else "",
                f"{r['y_base']:.8g}" if r.get("y_base") is not None else "",
                r.get("note", ""),
            ])

    # ---- vector reconstruction ----
    try:
        import matplotlib  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        result["status"] = "error"
        result["summary"] = f"matplotlib unavailable: {exc}"
        val.check("pipeline", False, result["summary"])
        fk.finalize(result, out_dir, val, [])
        print("ERROR: matplotlib missing")
        return 1
    width_mm = float(norm.get("figure_width_mm") or 120.0)
    out_svg = os.path.join(out_dir, "figure.svg")
    out_png = os.path.join(out_dir, "figure.png")
    overlay_png = os.path.join(out_dir, "overlay.png")
    try:
        fig_h_mm, applied_ticks = redraw_figure(
            out_svg, series, records, xcal, ycal, norm, width_mm, w, h)
    except Exception as exc:  # noqa: BLE001
        result["status"] = "error"
        result["summary"] = f"SVG redraw failed: {exc}"
        val.check("pipeline", False, result["summary"])
        fk.finalize(result, out_dir, val, [])
        print("ERROR: redraw")
        return 1

    png_info = {}
    try:
        png_info = fk.render_svg_to_png(out_svg, out_png, dpi=300)
        val.check("png", True, str(png_info))
    except Exception as exc:  # noqa: BLE001
        val.warn("png", False, str(exc))

    overlay_ok = False
    try:
        draw_overlay(overlay_png, im, records, series, box, w, h)
        overlay_ok = os.path.isfile(overlay_png)
        val.warn("overlay", overlay_ok,
                 "overlay.png written" if overlay_ok else "overlay.png not written")
    except Exception as exc:  # noqa: BLE001
        val.warn("overlay", False, str(exc))

    # ---- SVG editable/vector QA ----
    expected_texts = []
    for s in series:
        if any(r["series"] == s["name"] for r in records):
            expected_texts.append(s["name"])
    if norm.get("xlabel"):
        expected_texts.append(str(norm["xlabel"]))
    if norm.get("ylabel"):
        expected_texts.append(str(norm["ylabel"]))
    if norm.get("title"):
        expected_texts.append(str(norm["title"]))
    for key in ("x", "y"):
        for lab in (applied_ticks.get(key) or []):
            expected_texts.append(str(lab))
    svg_info = {}
    try:
        svg_info = svg_qa(out_svg, expected_texts, series, val)
    except Exception as exc:  # noqa: BLE001
        val.check("svg-parse", False, str(exc))

    # ---- verification metrics ----
    max_dev = 0.0
    for r in records:
        px2, py2 = cal_to_px(xcal, ycal, r["x"], r["y"])
        max_dev = max(max_dev, abs(px2 - r["x_px"]), abs(py2 - r["y_px"]))
    fit_global = {
        "backprojection_max_dev_px": round(max_dev, 6),
        "color_overlap_fraction_within_45rgb": round(overlap_frac, 6),
        "min_inter_series_color_distance": None if min_pair >= 1e8 else round(min_pair, 2),
        "box_area_px": int(bw * bh),
        "mask_pixels": {s["name"]: int(s["_mask"].sum()) for s in series},
    }

    report = {
        "schema": "bohrium-graphics/digitization-report@2",
        "case_id": case_id,
        "image": os.path.basename(image_path),
        "image_size_px": [int(w), int(h)],
        "plot_box_px": box,
        "plot_box_source": box_source,
        "plot_box_key": norm.get("plot_box_key"),
        "xlim": xlim,
        "ylim": ylim,
        "xscale": xscale,
        "yscale": yscale,
        "y_axis_mode": y_axis_mode,
        "xlim_source": xcal.get("lim_source"),
        "ylim_source": ycal.get("lim_source"),
        "xlabel": norm.get("xlabel"),
        "ylabel": norm.get("ylabel"),
        "title": norm.get("title"),
        "xticks": norm.get("xticks") or [],
        "yticks": norm.get("yticks") or [],
        "x_tick_labels_applied": applied_ticks.get("x"),
        "y_tick_labels_applied": applied_ticks.get("y"),
        "calibration": {
            "x": {k: xcal.get(k) for k in ("scale", "fit", "tick_fit", "tick_check", "lim", "lim_source", "p_lo", "p_hi")},
            "y": {k: ycal.get(k) for k in ("scale", "fit", "tick_fit", "tick_check", "lim", "lim_source", "p_lo", "p_hi")},
        },
        "pixel_size": {"x_per_px": x_unc * 2 if not x_rel else None,
                       "y_per_px": y_unc * 2 if not y_rel else None},
        "series": series_report,
        "points": len(records),
        "fit_metrics": fit_metrics,
        "fit_metrics_global": fit_global,
        "svg_qa": svg_info,
        "unresolved": unresolved,
        "ground_truth": None,
        "renderer": png_info.get("renderer"),
        "dpi": 300,
        "figure_width_mm": width_mm,
        "figure_height_mm": round(fig_h_mm, 3),
        "outputs": {
            "data_csv": "data.csv",
            "figure_svg": "figure.svg",
            "figure_png": "figure.png",
            "overlay_png": "overlay.png" if overlay_ok else None,
            "digitized_csv": "digitized.csv",
            "report": "digitization_report.json",
            "result_json": "result.json",
        },
    }

    gt_val = norm.get("ground_truth")
    if gt_val:
        gp = fk.resolve_path(gt_val, input_dir) if isinstance(gt_val, (str, dict)) else None
        if gp and os.path.isfile(gp):
            try:
                grows, gcols, _, _ = fk.read_table(gp)
                gx = find_col(gcols, ("x",))
                gy = find_col(gcols, ("y",))
                gs = find_col(gcols, ("series", "name", "curve"))
                vals = []
                for row in grows:
                    xv = fk.to_float(row.get(gx))
                    yv = fk.to_float(row.get(gy))
                    if xv is None or yv is None:
                        continue
                    sv = str(row.get(gs)).strip() if gs and row.get(gs) is not None else None
                    vals.append((sv, xv, yv))
                errs = []
                for r in records:
                    if r["kind"] != "line":
                        continue
                    pool = [p for p in vals if p[0] is None or p[0] == r["series"]] or vals
                    if not pool:
                        continue
                    near = min(pool, key=lambda p: abs(p[1] - r["x"]))
                    if abs(near[1] - r["x"]) <= (xlim[1] - xlim[0]) * 0.01:
                        errs.append(abs(near[2] - r["y"]))
                if errs:
                    rmse = (sum(e * e for e in errs) / len(errs)) ** 0.5
                    report["ground_truth"] = {"file": os.path.basename(gp),
                                              "n_compared": len(errs), "rmse_y": rmse}
            except Exception:  # noqa: BLE001
                pass
    fk.write_json(os.path.join(out_dir, "digitization_report.json"), report)

    val.check("series", len(series_report) >= 1, "no series")
    val.check("points", len(records) >= 1, "no points")
    tick_calibrated = ("tick" in str(xcal.get("lim_source")) and
                       "tick" in str(ycal.get("lim_source")))
    val.check("calibration",
              box_source == "config" or (box_source == "auto frame" and tick_calibrated),
              f"plot box from {box_source}; limits from {xcal.get('lim_source')}/{ycal.get('lim_source')}")
    val.check("data-csv", os.path.isfile(data_csv), "data.csv missing")
    result["status"] = "ok" if val.ok and not unresolved else "partial"
    result["summary"] = (
        f"Digitized {len(records)} point(s) from {len(series_report)} series "
        f"({box_source}); {len(unresolved)} unresolved item(s).")
    result["digitization_summary"] = {
        "plot_box_px": box, "plot_box_source": box_source,
        "xlim": xlim, "ylim": ylim, "xscale": xscale, "yscale": yscale,
        "y_axis_mode": y_axis_mode,
        "series": series_report, "points": len(records),
        "unresolved": unresolved, "ground_truth": report["ground_truth"],
        "fit_metrics_global": fit_global,
        "outputs": report["outputs"],
        "calibration_source": {"x": xcal.get("lim_source"), "y": ycal.get("lim_source")},
    }
    result["uncertainty"].append(
        f"Pixel quantisation: ±{x_unc:.4g} in x and ±{y_unc:.4g} in y per point; "
        "colour overlap and anti-aliasing add unquantified uncertainty.")
    if x_rel or y_rel:
        result["uncertainty"].append(
            "Log-axis uncertainty is multiplicative: x_rel=%s y_rel=%s per half pixel." % (
                f"{x_rel:.4g}" if x_rel else "n/a", f"{y_rel:.4g}" if y_rel else "n/a"))
    if y_axis_mode == "height_ratio":
        result["uncertainty"].append(
            "y axis is expressed as a fraction of the plot-box height (0 at bottom, 1 at top).")
    result["uncertainty"].extend(extra_notes)
    if box_source != "config":
        result["uncertainty"].append(
            f"Plot box not supplied by metadata; used {box_source}: {box}.")
    if overlap_frac > 0.001:
        result["uncertainty"].append(
            f"{overlap_frac:.2%} of plot-box pixels lie within 45 RGB units of more than one series colour.")
    result["uncertainty"].extend(unresolved)
    result["missing"] = [m for m in result.get("missing", []) if m]

    # structured evidence
    if result.get("evidence") is None:
        result["evidence"] = []
    result["evidence"] = [{
        "claim": f"calibration: x={xlim} ({xcal.get('lim_source')}), y={ylim} ({ycal.get('lim_source')})",
        "source": os.path.basename(cfg_path) if cfg_path else os.path.basename(image_path),
        "locator": "digitization_report.json#calibration",
    }, {
        "claim": f"data table: {len(records)} rows in data.csv with fixed header series,x,y",
        "source": "data.csv",
        "locator": "data.csv#rows",
    }, {
        "claim": "editable vector figure: %d text elements, %d vector primitives, %d raster images" % (
            svg_info.get("text_elements", 0), svg_info.get("vector_elements", 0),
            svg_info.get("image_elements", 0)),
        "source": "figure.svg",
        "locator": "figure.svg#elements",
    }, {
        "claim": "verification overlay and per-series pixel-fit metrics recorded",
        "source": "overlay.png" if overlay_ok else "digitization_report.json",
        "locator": "digitization_report.json#fit_metrics",
    }]
    result["change_records"] = [{"at": fk.timestamp(), "action": "digitize_raster",
                                 "version": fk.SKILL_VERSION, "points": len(records)}]

    artifacts = [
        fk.artifact_entry(data_csv, "csv", "recovered points (series,x,y)"),
        fk.artifact_entry(out_svg, "svg", "editable vector reconstruction"),
        fk.artifact_entry(out_png, "png", "preview rendered from figure.svg"),
        fk.artifact_entry(overlay_png, "png", "recovered geometry overlaid on source raster") if overlay_ok else None,
        fk.artifact_entry(csv_path, "csv", "digitized points with pixel positions and uncertainty"),
        fk.artifact_entry(os.path.join(out_dir, "digitization_report.json"), "json",
                          "calibration, series, uncertainty and verification metrics"),
    ]
    fk.finalize(result, out_dir, val, artifacts)
    print(json.dumps({"status": result["status"], "points": len(records),
                      "series": len(series_report), "unresolved": len(unresolved),
                      "data_csv": os.path.basename(data_csv),
                      "rmse": (report["ground_truth"] or {}).get("rmse_y"),
                      "validation_ok": val.ok}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
