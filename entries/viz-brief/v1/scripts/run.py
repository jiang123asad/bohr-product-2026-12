#!/usr/bin/env python3
"""Research data visualisation Skill.

Chooses a chart from the data semantics, builds a traceable mapping from source
columns to visual channels, shows uncertainty and n, checks colour-vision and
grayscale readability, and exports editable SVG plus 300 dpi PNG with a caption
that states the statistical encoding. No data is invented.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import audit as AUDIT  # noqa: E402

CHALLENGE_ID = "challenge-9562cc8d"
SEED = 20261212

try:
    import numpy as np  # type: ignore
    HAVE_NUMPY = True
except Exception:
    np = None
    HAVE_NUMPY = False
try:
    import matplotlib  # type: ignore
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # type: ignore
    from matplotlib import font_manager  # type: ignore
    from matplotlib.lines import Line2D  # type: ignore
    from matplotlib.patches import Patch  # type: ignore
    HAVE_MPL = True
except Exception:
    plt = None
    HAVE_MPL = False
try:
    from scipy import stats as st  # type: ignore
    HAVE_SCIPY = True
except Exception:
    st = None
    HAVE_SCIPY = False

OKABE_ITO = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#F0E442", "#000000"]
GRAY = "#4D4D4D"


# --------------------------------------------------------------------------- #
# colour science
# --------------------------------------------------------------------------- #


def _hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def _lin(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _srgb_to_xyz(rgb):
    r, g, b = (_lin(c) for c in rgb)
    return (0.4124 * r + 0.3576 * g + 0.1805 * b,
            0.2126 * r + 0.7152 * g + 0.0722 * b,
            0.0193 * r + 0.1192 * g + 0.9505 * b)


def _xyz_to_lab(xyz):
    x, y, z = xyz
    x, y, z = x / 0.95047, y / 1.0, z / 1.08883

    def f(t):
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
    fx, fy, fz = f(x), f(y), f(z)
    return (116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz))


def _lab(rgb):
    return _xyz_to_lab(_srgb_to_xyz(rgb))


def delta_e(c1, c2):
    a, b = _lab(_hex_rgb(c1)), _lab(_hex_rgb(c2))
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def luminance(c):
    r, g, b = _hex_rgb(c)
    r, g, b = _lin(r), _lin(g), _lin(b)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def simulate_deuteranopia(hex_color):
    r, g, b = _hex_rgb(hex_color)
    x, y, z = _srgb_to_xyz((r, g, b))
    L = 0.4002 * x + 0.7076 * y - 0.0808 * z
    M = -0.2263 * x + 1.1653 * y + 0.0457 * z
    S = 0.9182 * z
    M2 = 0.494207 * L + 1.24827 * S
    x2 = 1.91019 * L - 1.11214 * M2 + 0.20195 * S
    y2 = 0.37095 * L + 0.62905 * M2
    z2 = S
    # XYZ -> linear sRGB
    rl = 3.2406 * x2 - 1.5372 * y2 - 0.4986 * z2
    gl = -0.9689 * x2 + 1.8758 * y2 + 0.0415 * z2
    bl = 0.0557 * x2 - 0.2040 * y2 + 1.0570 * z2

    def enc(v):
        v = max(0.0, min(1.0, v))
        return 12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055
    return "#%02x%02x%02x" % tuple(round(enc(v) * 255) for v in (rl, gl, bl))


def check_palette(colors):
    sim = [simulate_deuteranopia(c) for c in colors]
    de = [delta_e(sim[i], sim[j]) for i in range(len(sim)) for j in range(i + 1, len(sim))]
    dl = [abs(luminance(colors[i]) - luminance(colors[j])) for i in range(len(colors)) for j in range(i + 1, len(colors))]
    return {
        "palette": colors,
        "deuteranopia_simulated": sim,
        "min_deuteranopia_delta_e": round(min(de), 2) if de else None,
        "min_grayscale_luminance_difference": round(min(dl), 4) if dl else None,
        "delta_e_threshold": 10.0,
        "luminance_threshold": 0.03,
        "pass": (not de or min(de) >= 10.0) and (not dl or min(dl) >= 0.03),
    }


# --------------------------------------------------------------------------- #
# data / plan
# --------------------------------------------------------------------------- #


def norm(name):
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")


def header_unit(column):
    m = re.match(r"^(.*?)[\s_]*[\(\[]([^\)\]]+)[\)\]]\s*$", column)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    toks = re.split(r"[_\s]+", column)
    for i in range(1, len(toks)):
        cand = C.normalize_unit("/".join(toks[i:]))
        if cand in C.UNIT_BASE:
            return "_".join(toks[:i]), cand
    return column, None


def column_profile(table):
    out = {}
    for col in table.columns:
        vals = table.texts(col)
        inf = C.infer_type(vals)
        out[col] = {"type": inf["inferred_type"], "n": inf["n"], "missing": inf["missing"],
                    "unique": inf["unique"], "numeric_rate": inf["numeric_rate"]}
    return out


def detect_roles(table, case, task):
    prof = column_profile(table)
    numeric = [c for c in table.columns if prof[c]["type"] == "number" and not norm(c).endswith("_id")]
    dates = [c for c in table.columns if prof[c]["type"] == "date"]
    categorical = [c for c in table.columns if prof[c]["type"] in {"categorical", "text"}
                   and 1 < prof[c]["unique"] <= 30 and not norm(c).endswith("_id")]
    return {"numeric": numeric, "dates": dates, "categorical": categorical, "profile": prof}


def match_col(name, table):
    if not name or not isinstance(name, str):
        return None
    for c in table.columns:
        if c == name or norm(c) == norm(name):
            return c
    return None


def auto_spec(table, roles, task):
    low = (task or "").lower()
    num, cat, dates = roles["numeric"], roles["categorical"], roles["dates"]
    chart = None
    x = y = group = None
    if "distribution" in low or "分布" in (task or ""):
        if num:
            chart, y = "histogram", num[0]
    if ("trend" in low or "time" in low or "over time" in low or "趋势" in (task or "") or "时间" in (task or "")):
        if dates and num:
            chart, x, y = "line", dates[0], num[0]
        elif len(num) >= 2:
            chart, x, y = "line", num[0], num[1]
    if ("correlation" in low or "relationship" in low or "相关" in (task or "")) and len(num) >= 2:
        chart, x, y = "scatter", num[0], num[1]
    if chart is None:
        if dates and num:
            chart, x, y = "line", dates[0], num[0]
        elif cat and num:
            chart, x, y = "bar", cat[0], num[0]
        elif len(num) >= 2:
            chart, x, y = "scatter", num[0], num[1]
        elif len(num) == 1:
            chart, y = "histogram", num[0]
        elif len(cat) >= 2:
            chart, x, group = "stacked_bar", cat[0], cat[1]
    return {"chart": chart, "x": x, "y": y, "group": group,
            "title": None, "error": "ci", "width_mm": 85, "height_mm": 70,
            "x_label": None, "y_label": None, "unit": None, "log_y": False,
            "zero": None, "bins": None, "trend": True, "palette": "okabe_ito",
            "reason": "auto-selected from data semantics and the task wording"}


def build_plan(table, case, task):
    roles = detect_roles(table, case, task)
    plan = C.deep_find(case, ["chart_plan", "figure_plan", "plot_plan", "visualization_plan"])
    if isinstance(plan, dict) and isinstance(plan.get("panels"), list) and plan["panels"]:
        panels = []
        for i, p in enumerate(plan["panels"], start=1):
            if not isinstance(p, dict):
                continue
            spec = auto_spec(table, roles, task)
            spec.update({k: v for k, v in p.items() if v is not None})
            spec["panel"] = p.get("panel") or chr(64 + i)
            panels.append(spec)
        return panels, roles, plan.get("figure_title")
    spec = auto_spec(table, roles, task)
    if isinstance(plan, dict):
        spec.update({k: v for k, v in plan.items() if k != "panels" and v is not None})
    # flat explicit hints
    for key, target in [("chart", "chart"), ("chart_type", "chart"), ("plot_type", "chart"),
                        ("x", "x"), ("y", "y"), ("group", "group"), ("facet", "facet"),
                        ("unit", "unit"), ("error", "error"), ("title", "title")]:
        val = C.deep_find(case, [key])
        if val is not None and not isinstance(val, (dict, list)):
            spec[target] = val
    return [spec], roles, None


# --------------------------------------------------------------------------- #
# data extraction and statistics
# --------------------------------------------------------------------------- #


def extract(table, spec):
    xcol, ycol, gcol = spec.get("x"), spec.get("y"), spec.get("group")
    xcol, ycol, gcol = match_col(xcol, table), match_col(ycol, table), match_col(gcol, table)
    x_is_num = bool(xcol) and C.infer_type(table.texts(xcol))["inferred_type"] == "number"
    x_is_date = bool(xcol) and C.infer_type(table.texts(xcol))["inferred_type"] == "date"
    rows = []
    excluded = []
    missing = 0
    for row in table.rows:
        rec = {}
        reasons = []
        if xcol:
            raw = row.get(xcol)
            p = C.parse_cell(raw)
            if p["missing_kind"]:
                reasons.append(f"{xcol}:{p['missing_kind']}")
            elif p["numeric"] and x_is_num:
                if math.isfinite(float(p["value"])):
                    rec["x"] = float(p["value"])
                else:
                    reasons.append(f"{xcol}:non_finite")
            elif x_is_date:
                dt, _, _ = C.parse_date(str(raw))
                rec["x"] = dt if dt is not None else str(raw).strip()
            else:
                rec["x"] = str(raw).strip()
        if ycol:
            raw = row.get(ycol)
            p = C.parse_cell(raw)
            if p["missing_kind"] or p["value"] is None:
                reasons.append(f"{ycol}:{p['missing_kind'] or 'non_numeric'}")
            elif not math.isfinite(float(p["value"])):
                reasons.append(f"{ycol}:non_finite")
            else:
                rec["y"] = float(p["value"])
        if gcol:
            raw = row.get(gcol)
            s = "" if raw is None else str(raw).strip()
            if not s or s.lower() in C.MISSING_TOKENS:
                reasons.append(f"{gcol}:missing")
            else:
                rec["group"] = s
        if not reasons:
            rec["__row__"] = row.get("__row__")
            rows.append(rec)
        else:
            missing += 1
            excluded.append({"source_row": row.get("__row__"), "reasons": reasons})
    return {"rows": rows, "x": xcol, "y": ycol, "group": gcol, "missing": missing,
            "excluded": excluded, "input_rows": len(table.rows)}


def rows_outliers(rows):
    """Tukey 1.5xIQR outlier candidates per group (retained, never removed)."""
    buckets = {}
    for r in rows:
        if r.get("y") is None:
            continue
        g = str(r.get("group")) if r.get("group") is not None else "all"
        buckets.setdefault(g, []).append((r.get("__row__"), r["y"]))
    flagged = []
    for g, pairs in buckets.items():
        hits, lo, hi = AUDIT.detect_outliers(pairs)
        for source_row, value in hits:
            flagged.append({"group": g, "source_row": source_row, "value": value,
                            "fence_low": round(lo, 6), "fence_high": round(hi, 6)})
    return flagged


def summarize(vals, error="ci", alpha=0.05):
    vals = [v for v in vals if v is not None]
    n = len(vals)
    if n == 0:
        return {"n": 0}
    m = sum(vals) / n
    s = math.sqrt(sum((v - m) ** 2 for v in vals) / (n - 1)) if n > 1 else 0.0
    se = s / math.sqrt(n) if n else 0.0
    med = C.summary_stats(vals)["median"]
    q1, q3 = C.summary_stats(vals)["q1"], C.summary_stats(vals)["q3"]
    crit = 1.96
    if HAVE_SCIPY and n > 1:
        try:
            crit = float(st.t.ppf(1 - alpha / 2, n - 1))
        except Exception:
            pass
    if error == "sd":
        lo, hi, label = m - s, m + s, "mean ± SD"
    elif error == "se":
        lo, hi, label = m - se, m + se, "mean ± SE"
    elif error == "iqr":
        lo, hi, label = q1, q3, "median with IQR"
    elif error == "none":
        lo, hi, label = m, m, "no error bars"
    else:
        lo, hi, label = m - crit * se, m + crit * se, "mean with 95% CI (t-based)"
    return {"n": n, "mean": m, "sd": s, "se": se, "median": med, "q1": q1, "q3": q3,
            "ci_low": m - crit * se, "ci_high": m + crit * se, "error_low": lo,
            "error_high": hi, "error_label": label, "min": min(vals), "max": max(vals)}


def group_order(rows, key="group"):
    vals = sorted({str(r.get(key)) for r in rows if r.get(key) is not None})
    def sort_key(v):
        try:
            return (0, float(v), v)
        except ValueError:
            return (1, 0.0, v.lower())
    return sorted(vals, key=sort_key)


# --------------------------------------------------------------------------- #
# drawing
# --------------------------------------------------------------------------- #


def setup_style(cjk=False):
    families = ["DejaVu Sans", "Arial", "Liberation Sans"]
    if cjk:
        families = ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "Source Han Sans SC",
                    "WenQuanYi Zen Hei"] + families
    available = {f.name for f in font_manager.fontManager.ttflist}
    families = [f for f in families if f in available] or ["DejaVu Sans"]
    plt.rcParams.update({
        "font.family": "sans-serif", "font.sans-serif": families,
        "font.size": 8, "axes.titlesize": 9, "axes.labelsize": 8,
        "xtick.labelsize": 7, "ytick.labelsize": 7, "legend.fontsize": 7,
        "axes.linewidth": 0.8, "xtick.major.width": 0.7, "ytick.major.width": 0.7,
        "xtick.major.size": 3, "ytick.major.size": 3,
        "axes.spines.top": False, "axes.spines.right": False,
        "svg.fonttype": "none", "pdf.fonttype": 42, "ps.fonttype": 42,
        "savefig.dpi": 300, "figure.dpi": 120,
        "axes.grid": False, "grid.alpha": 0.25, "grid.linewidth": 0.5,
    })
    return families


def axis_labels(spec):
    return (spec.get("x_label") or spec.get("x") or "",
            spec.get("y_label") or spec.get("y") or "")


def style_axes(ax, spec, xlab, ylab):
    unit = spec.get("unit")
    xunit = spec.get("x_unit")
    is_count = str(ylab).strip().lower() in {"count", "counts", "frequency"}
    if unit and not is_count and unit.lower() not in str(ylab).lower():
        ylab = f"{ylab} ({unit})" if ylab else unit
    if unit and is_count and unit.lower() not in str(xlab).lower():
        xlab = f"{xlab} ({unit})" if xlab else unit
    if xunit and xunit.lower() not in str(xlab).lower():
        xlab = f"{xlab} ({xunit})" if xlab else xunit
    ax.set_xlabel(xlab)
    ax.set_ylabel(ylab)
    if spec.get("log_y"):
        ax.set_yscale("log")
    ax.tick_params(axis="both", length=3)
    ax.grid(True, axis="y", color="#B0B0B0", alpha=0.25, linewidth=0.5)
    ax.set_axisbelow(True)


def color_map(groups, spec):
    palette = OKABE_ITO[:]
    if len(groups) > len(palette):
        # for many categories use a sequential map and rely on direct labels
        cmap = plt.get_cmap("viridis")
        palette = ["#%02x%02x%02x" % tuple(int(255 * v) for v in cmap(i / max(1, len(groups) - 1))[:3])
                   for i in range(len(groups))]
    return {g: palette[i % len(palette)] for i, g in enumerate(groups)}


def sort_x(values):
    def key(v):
        if isinstance(v, datetime):
            return (0, v.timestamp(), "")
        if isinstance(v, (int, float)):
            return (1, float(v), "")
        return (2, 0.0, str(v).lower())
    return sorted(values, key=key)


def draw_bar(ax, data, spec):
    rows = data["rows"]
    groups = group_order(rows)
    colors = color_map(groups, spec)
    stats = []
    for g in groups:
        vals = [r["y"] for r in rows if str(r.get("group", "")) == g]
        stats.append((g, vals, summarize(vals, spec.get("error", "ci"))))
    xpos = list(range(len(groups)))
    heights = [s[2]["mean"] for s in stats]
    lows = [s[2]["mean"] - s[2]["error_low"] for s in stats]
    highs = [s[2]["error_high"] - s[2]["mean"] for s in stats]
    ax.bar(xpos, heights, color=[colors[g] for g in groups], width=0.62,
           edgecolor="white", linewidth=0.6, zorder=2)
    ax.errorbar(xpos, heights, yerr=[lows, highs], fmt="none", ecolor="#222222",
                elinewidth=0.8, capsize=3, capthick=0.8, zorder=3)
    rng = np.random.default_rng(SEED) if HAVE_NUMPY else None
    for i, (g, vals, s) in enumerate(stats):
        if len(vals) <= 200:
            jitter = rng.uniform(-0.16, 0.16, len(vals)) if rng is not None else [0] * len(vals)
            ax.scatter([i + j for j in jitter], vals, s=6, color="#222222", alpha=0.45,
                       linewidths=0, zorder=4)
    ax.set_xticks(xpos)
    ax.set_xticklabels([f"{g}\n(n={s['n']})" for g, _, s in stats],
                       rotation=0 if max(len(g) for g in groups) <= 8 else 30,
                       ha="right" if max(len(g) for g in groups) > 8 else "center")
    if spec.get("zero") is not False:
        observed = [v for _, vals, _ in stats for v in vals]
        low = min([0.0] + [s[2]["error_low"] for s in stats] + observed)
        high = max([s[2]["error_high"] for s in stats] + [s[2]["mean"] for s in stats] + observed)
        pad = (high - low) * 0.08 if high > low else 1.0
        ax.set_ylim(bottom=low - pad, top=high + pad)
    style_axes(ax, spec, *axis_labels(spec))
    return {"groups": [{"group": g, **s} for g, _, s in stats], "colors": colors}


def draw_dot(ax, data, spec):
    rows = data["rows"]
    groups = group_order(rows)
    colors = color_map(groups, spec)
    stats = []
    for i, g in enumerate(groups):
        vals = [r["y"] for r in rows if str(r.get("group", "")) == g]
        s = summarize(vals, spec.get("error", "ci"))
        stats.append((g, vals, s))
        ax.errorbar(i, s["mean"], yerr=[[s["mean"] - s["error_low"]], [s["error_high"] - s["mean"]]],
                    fmt="o", color=colors[g], markersize=5, capsize=3, elinewidth=0.9, zorder=3)
        rng = np.random.default_rng(SEED + i) if HAVE_NUMPY else None
        jitter = rng.uniform(-0.10, 0.10, len(vals)) if rng is not None else [0] * len(vals)
        ax.scatter([i + j for j in jitter], vals, s=5, color=colors[g], alpha=0.45, linewidths=0, zorder=2)
    ax.set_xticks(range(len(groups)))
    ax.set_xticklabels([f"{g}\n(n={s['n']})" for g, _, s in stats])
    style_axes(ax, spec, *axis_labels(spec))
    return {"groups": [{"group": g, **s} for g, _, s in stats], "colors": colors}


def draw_box(ax, data, spec):
    rows = data["rows"]
    groups = group_order(rows)
    colors = color_map(groups, spec)
    series = [[r["y"] for r in rows if str(r.get("group", "")) == g] for g in groups]
    bp = ax.boxplot(series, patch_artist=True, widths=0.55, showfliers=True,
                    medianprops={"color": "#111111", "linewidth": 1.0},
                    whiskerprops={"linewidth": 0.8}, capprops={"linewidth": 0.8},
                    flierprops={"marker": "o", "markersize": 3, "markerfacecolor": "none",
                                "markeredgecolor": "#555555", "alpha": 0.7})
    for patch, g in zip(bp["boxes"], groups):
        patch.set_facecolor(colors[g])
        patch.set_alpha(0.55)
        patch.set_edgecolor("#222222")
        patch.set_linewidth(0.7)
    for i, vals in enumerate(series, start=1):
        rng = np.random.default_rng(SEED + i) if HAVE_NUMPY else None
        jitter = rng.uniform(-0.18, 0.18, len(vals)) if rng is not None else [0] * len(vals)
        ax.scatter([i + j for j in jitter], vals, s=4, color="#111111", alpha=0.4, linewidths=0, zorder=4)
    ax.set_xticks(range(1, len(groups) + 1))
    ax.set_xticklabels([f"{g}\n(n={len(v)})" for g, v in zip(groups, series)])
    style_axes(ax, spec, *axis_labels(spec))
    return {"groups": [{"group": g, "n": len(v)} for g, v in zip(groups, series)], "colors": colors}


def draw_violin(ax, data, spec):
    rows = data["rows"]
    groups = group_order(rows)
    colors = color_map(groups, spec)
    series = [[r["y"] for r in rows if str(r.get("group", "")) == g] for g in groups]
    parts = ax.violinplot(series, showmeans=False, showmedians=True, showextrema=False, widths=0.7)
    for body, g in zip(parts["bodies"], groups):
        body.set_facecolor(colors[g])
        body.set_edgecolor("#222222")
        body.set_alpha(0.45)
        body.set_linewidth(0.6)
    for i, vals in enumerate(series, start=1):
        ax.scatter([i] * len(vals), vals, s=3, color="#111111", alpha=0.35, linewidths=0, zorder=3)
    ax.set_xticks(range(1, len(groups) + 1))
    ax.set_xticklabels([f"{g}\n(n={len(v)})" for g, v in zip(groups, series)])
    style_axes(ax, spec, *axis_labels(spec))
    return {"groups": [{"group": g, "n": len(v)} for g, v in zip(groups, series)], "colors": colors}


def draw_line(ax, data, spec):
    rows = data["rows"]
    groups = group_order(rows) if data["group"] else ["all"]
    colors = color_map(groups, spec)
    all_stats = []
    for g in groups:
        subset = [r for r in rows if not data["group"] or str(r.get("group", "")) == g]
        by_x = {}
        for r in subset:
            by_x.setdefault(r["x"], []).append(r["y"])
        xs = sort_x(by_x.keys())
        means, los, his, ns, labels = [], [], [], [], []
        for x in xs:
            s = summarize(by_x[x], spec.get("error", "ci"))
            means.append(s["mean"])
            los.append(s["mean"] - s["error_low"])
            his.append(s["error_high"] - s["mean"])
            ns.append(s["n"])
            if s.get("error_label") and s["error_label"] not in labels:
                labels.append(s["error_label"])
        ax.plot(xs, means, marker="o", markersize=3.2, linewidth=1.0, color=colors[g],
                label=f"{g} (n={sum(ns)})" if data["group"] else None, zorder=3)
        base_label = "; ".join(labels) if labels else "mean with 95% CI"
        if all(n >= 3 for n in ns):
            ax.errorbar(xs, means, yerr=[los, his], fmt="none", ecolor=colors[g],
                        elinewidth=0.7, capsize=2, alpha=0.8, zorder=2)
            intervals = base_label
        else:
            # n<3: show the individual observations instead of an uninformative interval
            for x in xs:
                ax.scatter([x] * len(by_x[x]), by_x[x], s=4, color=colors[g], alpha=0.35,
                           linewidths=0, zorder=1)
            intervals = f"{base_label}; omitted where n<3, individual points shown"
        all_stats.append({"group": g, "points": [{"x": x, "mean": m, "n": n, "ci_low": m - lo, "ci_high": m + hi}
                                                for x, m, n, lo, hi in zip(xs, means, ns, los, his)],
                          "n_total": sum(ns), "intervals": intervals})
    if data["group"]:
        ax.legend(title=data["group"], frameon=False, loc="best")
    else:
        ax.text(0.98, 0.96, f"n = {sum(s['n_total'] for s in all_stats)}", transform=ax.transAxes,
                ha="right", va="top", fontsize=7)
    style_axes(ax, spec, *axis_labels(spec))
    return {"groups": all_stats, "colors": colors}


def draw_scatter(ax, data, spec):
    rows = data["rows"]
    groups = group_order(rows) if data["group"] else ["all"]
    colors = color_map(groups, spec)
    stats = []
    for g in groups:
        subset = [r for r in rows if not data["group"] or str(r.get("group", "")) == g]
        xs = [r["x"] for r in subset]
        ys = [r["y"] for r in subset]
        ax.scatter(xs, ys, s=9, color=colors[g], alpha=0.65, linewidths=0,
                   label=g if data["group"] else None, zorder=3)
        if spec.get("trend", True) and len(xs) >= 5 and HAVE_NUMPY:
            try:
                coef = np.polyfit(np.asarray(xs, dtype=float), np.asarray(ys, dtype=float), 1)
                xx = np.linspace(min(xs), max(xs), 100)
                ax.plot(xx, coef[0] * xx + coef[1], color=colors[g], linewidth=0.9, alpha=0.8, zorder=2)
            except Exception:
                pass
        st = {"group": g, "n": len(xs)}
        if HAVE_SCIPY and len(xs) >= 4 and len(set(xs)) > 1:
            try:
                pr = st.pearsonr(xs, ys)
                st.update({"pearson_r": float(pr[0]), "pearson_p": float(pr[1])})
            except Exception:
                pass
            try:
                sr = st.spearmanr(xs, ys)
                st.update({"spearman_rho": float(sr.statistic), "spearman_p": float(sr.pvalue)})
            except Exception:
                pass
        stats.append(st)
    if data["group"]:
        ax.legend(title=data["group"], frameon=False, loc="best")
    if len(stats) == 1 and "pearson_r" in stats[0]:
        ax.text(0.02, 0.98, f"r = {stats[0]['pearson_r']:.2f}\np = {stats[0]['pearson_p']:.2g}\nn = {stats[0]['n']}",
                transform=ax.transAxes, va="top", ha="left", fontsize=7)
    style_axes(ax, spec, *axis_labels(spec))
    return {"groups": stats, "colors": colors}


def draw_histogram(ax, data, spec):
    vals = [r["y"] for r in data["rows"]]
    if not vals:
        raise ValueError("no numeric values to plot")
    bins = spec.get("bins")
    if not bins:
        n = len(vals)
        bins = max(5, min(50, int(round(math.sqrt(n)))))
    ax.hist(vals, bins=bins, color=OKABE_ITO[0], alpha=0.75, edgecolor="white", linewidth=0.5)
    med = C.summary_stats(vals)["median"]
    ax.axvline(med, color=OKABE_ITO[1], linewidth=1.0, linestyle="--", label=f"median = {med:.3g}")
    ax.legend(frameon=False, loc="best")
    ax.text(0.98, 0.96, f"n = {len(vals)}", transform=ax.transAxes, ha="right", va="top", fontsize=7)
    style_axes(ax, spec, axis_labels(spec)[1], "Count")
    return {"n": len(vals), "bins": bins, "median": med, "colors": {"hist": OKABE_ITO[0]}}


def draw_stacked_bar(ax, data, spec):
    rows = data["rows"]
    xlevels = group_order(rows, "x")
    glevels = group_order(rows, "group")
    counts = {x: {g: 0 for g in glevels} for x in xlevels}
    for r in rows:
        counts[r["x"]][r["group"]] += 1
    bottoms = [0] * len(xlevels)
    colors = color_map(glevels, spec)
    for g in glevels:
        vals = [counts[x][g] for x in xlevels]
        ax.bar(range(len(xlevels)), vals, bottom=bottoms, color=colors[g], width=0.65,
               edgecolor="white", linewidth=0.6, label=g)
        bottoms = [b + v for b, v in zip(bottoms, vals)]
    ax.set_xticks(range(len(xlevels)))
    ax.set_xticklabels(xlevels, rotation=0 if max(len(x) for x in xlevels) <= 8 else 30,
                       ha="right" if max(len(x) for x in xlevels) > 8 else "center")
    ax.legend(title=data["group"], frameon=False, loc="best")
    style_axes(ax, spec, axis_labels(spec)[0], "Count")
    return {"x_levels": xlevels, "group_levels": glevels,
            "counts": {x: counts[x] for x in xlevels}, "colors": colors}


def draw_heatmap(ax, data, spec, table):
    numeric = [c for c in table.columns if C.infer_type(table.texts(c))["inferred_type"] == "number"][:8]
    if len(numeric) < 2:
        raise ValueError("need at least two numeric columns for a correlation heatmap")
    n = len(numeric)
    mat = [[None] * n for _ in range(n)]
    ns = [[0] * n for _ in range(n)]
    for i in range(n):
        for j in range(n):
            xs, ys = [], []
            for row in table.rows:
                a, b = C.parse_cell(row.get(numeric[i])), C.parse_cell(row.get(numeric[j]))
                if a["value"] is not None and b["value"] is not None:
                    xs.append(a["value"])
                    ys.append(b["value"])
            ns[i][j] = len(xs)
            if len(xs) >= 3 and len(set(xs)) > 1 and len(set(ys)) > 1 and HAVE_SCIPY:
                mat[i][j] = float(st.pearsonr(xs, ys)[0])
    arr = (np.array([[0 if v is None else v for v in row] for row in mat]) if HAVE_NUMPY
           else [[0 if v is None else v for v in row] for row in mat])
    edges = [i - 0.5 for i in range(n + 1)]
    # pcolormesh keeps every cell a vector patch; imshow would embed a raster in the SVG
    im = ax.pcolormesh(edges, edges, arr, cmap="RdBu_r", vmin=-1, vmax=1,
                       edgecolors="white", linewidth=0.5)
    ax.set_xlim(-0.5, n - 0.5)
    ax.set_ylim(n - 0.5, -0.5)
    for i in range(n):
        for j in range(n):
            v = mat[i][j]
            ax.text(j, i, "NA" if v is None else f"{v:.2f}", ha="center", va="center", fontsize=6.5,
                    color="white" if v is not None and abs(v) > 0.55 else "#111111")
    ax.set_xticks(range(n))
    ax.set_yticks(range(n))
    ax.set_xticklabels(numeric, rotation=35, ha="right")
    ax.set_yticklabels(numeric)
    ax.grid(False)
    cbar = plt.colorbar(im, ax=ax, fraction=0.046, pad=0.03)
    cbar.set_label("Pearson r", fontsize=7)
    cbar.ax.tick_params(labelsize=6)
    try:
        # matplotlib rasterises colour bars with many levels by default; keep the SVG vector
        cbar.solids.set_rasterized(False)
    except Exception:
        pass
    return {"variables": numeric, "matrix": mat, "n_matrix": ns,
            "color_scale": {"cmap": "RdBu_r", "vmin": -1, "vmax": 1, "label": "Pearson r"}}


# --------------------------------------------------------------------------- #
# render
# --------------------------------------------------------------------------- #


def render_panel(ax, table, spec, fig_index=0):
    data = extract(table, spec)
    chart = str(spec.get("chart") or "bar").lower()
    aliases = {"bar_chart": "bar", "boxplot": "box", "scatterplot": "scatter", "hist": "histogram",
               "line_chart": "line", "grouped_bar": "bar", "dotplot": "dot"}
    chart = aliases.get(chart, chart)
    result = {"chart": chart, "mapping": {k: data.get(k) for k in ("x", "y", "group")},
              "n": len(data["rows"]), "missing": data["missing"], "input_rows": data["input_rows"],
              "excluded": data.get("excluded") or []}
    if chart in {"bar", "dot", "box", "violin", "pie"} and not data.get("group") and data.get("x"):
        # a single categorical x column is its own grouping; otherwise a bare
        # auto-selected bar chart would have no groups to draw
        for r in data["rows"]:
            r["group"] = str(r.get("x"))
        data["group"] = data["x"]
        result["mapping"]["group"] = data["x"]
        result["group_source"] = "x column reused as group because no group column was given"
    if chart == "pie":
        chart = "bar" if data.get("y") and data.get("group") else "stacked_bar"
        result["chart_switch_reason"] = ("pie charts were rejected: angle and area encodings are hard to compare "
                                         "and a colour-only legend fails in grayscale; a bar chart is used instead")
        result["requested_chart"] = "pie"
        result["chart"] = chart
    if not data["rows"]:
        raise ValueError("no complete rows for the requested mapping")
    if chart in {"bar", "dot"}:
        counts = {}
        for r in data["rows"]:
            counts[str(r.get("group"))] = counts.get(str(r.get("group")), 0) + 1
        rel = 0.0
        ys = [r["y"] for r in data["rows"]]
        if ys and max(ys) != 0:
            rel = (max(ys) - min(ys)) / abs(max(ys))
        if chart == "bar" and rel < 0.15 and min(ys) > 0:
            result["chart"] = chart = "dot"
            result["chart_switch_reason"] = ("relative range < 15% with a positive baseline; "
                                             "a bar chart would exaggerate small differences")
        result.update(draw_dot(ax, data, spec) if chart == "dot" else draw_bar(ax, data, spec))
    elif chart == "box":
        result.update(draw_box(ax, data, spec))
    elif chart == "violin":
        result.update(draw_violin(ax, data, spec))
    elif chart == "line":
        result.update(draw_line(ax, data, spec))
    elif chart == "scatter":
        result.update(draw_scatter(ax, data, spec))
    elif chart == "histogram":
        result.update(draw_histogram(ax, data, spec))
    elif chart == "stacked_bar":
        result.update(draw_stacked_bar(ax, data, spec))
    elif chart == "heatmap":
        result.update(draw_heatmap(ax, data, spec, table))
    else:
        raise ValueError(f"unsupported chart type: {chart}")
    result["outliers"] = rows_outliers(data["rows"])
    result["data"] = data
    return result


def fig_size(spec, n_panels=1):
    w = float(spec.get("width_mm") or 85) / 25.4
    h = float(spec.get("height_mm") or 70) / 25.4
    if n_panels > 1:
        w = max(w, 170 / 25.4)
        h = max(h, 70 / 25.4 * math.ceil(n_panels / 2))
    return w, h


def caption_for(results, specs, table, source, fig_title, software_note):
    lines = []
    title = fig_title or (specs[0].get("title") if len(specs) == 1 else None) or "Figure"
    lines.append(f"**{title}**")
    for i, (res, spec) in enumerate(zip(results, specs)):
        panel = f"({res.get('panel')}) " if len(results) > 1 else ""
        chart = res.get("chart")
        x, y, g = res["mapping"].get("x"), res["mapping"].get("y"), res["mapping"].get("group")
        xlab = spec.get("x_label") or x or ""
        ylab = spec.get("y_label") or y or ""
        unit = spec.get("unit")
        if not unit and y:
            unit = header_unit(y)[1]
        stat = ""
        if chart in {"bar", "dot"}:
            groups = res.get("groups") or []
            ns = ", ".join(f"{gg['group']} n={gg['n']}" for gg in groups)
            err = groups[0].get("error_label") if groups else "mean with 95% CI"
            stat = f"Bars/dots show the mean; error bars show {err}; individual observations are overlaid; {ns}."
        elif chart in {"box", "violin"}:
            groups = res.get("groups") or []
            ns = ", ".join(f"{gg['group']} n={gg['n']}" for gg in groups)
            stat = f"Boxes show median and IQR with whiskers at 1.5×IQR; points are individual observations; {ns}."
        elif chart == "line":
            defs = [gg.get("intervals") for gg in (res.get("groups") or []) if gg.get("intervals")]
            err_txt = defs[0] if defs else "95% CI (t-based)"
            stat = ("Points are group means at each x; error definition: "
                    f"{err_txt}; n per point is listed in chart_spec.json; complete cases n={res.get('n')}.")
        elif chart == "scatter":
            gs = res.get("groups") or []
            r = gs[0].get("pearson_r") if len(gs) == 1 else None
            if r is not None:
                stat = (f"Each point is one observation; no error bars; line is an ordinary least-squares fit; "
                        f"Pearson r={r:.2f}, p={gs[0].get('pearson_p'):.2g}, n={gs[0]['n']}.")
            else:
                stat = f"Each point is one observation; no error bars; n={res.get('n')}."
        elif chart == "histogram":
            stat = f"Bin count={res.get('bins')}; dashed line is the median; no error bars; n={res.get('n')}."
        elif chart == "stacked_bar":
            stat = "Segment heights are counts; totals per x are the sum of segments; no error bars."
        elif chart == "heatmap":
            cs = res.get("color_scale") or {}
            stat = ("Cells are Pearson r on pairwise complete observations; colour scale is fixed from "
                    f"{cs.get('vmin', -1)} to {cs.get('vmax', 1)}; values are printed in each cell; "
                    "diagonal is 1; no error bars.")
        unit_txt = f" Unit: {unit}." if unit else ""
        lines.append(f"{panel}{xlab} vs {ylab}.{unit_txt} {stat} "
                     f"Complete rows used: n={res.get('n')}; excluded for missing/invalid values: {res.get('missing')}.")
    lines.append(f"Source: `{source}`, table `{table.name}`. No values were imputed or simulated. "
                 f"Colour palette: Okabe-Ito (colour-vision-deficiency checked; see palette_check.json). {software_note}")
    return "\n\n".join(lines)


def error_definition(res):
    """One-line error-bar definition for chart_spec.statistical_encoding."""
    groups = res.get("groups") or []
    first = groups[0] if groups and isinstance(groups[0], dict) else {}
    if first.get("error_label"):
        return first["error_label"]
    if first.get("intervals"):
        return first["intervals"]
    chart = res.get("chart")
    if chart == "box":
        return "box: median, IQR, whiskers at 1.5×IQR; no error bars"
    if chart == "violin":
        return "violin: kernel density with median; no error bars"
    if chart in {"bar", "dot"}:
        return summarize([0.0, 1.0], (res.get("spec") or {}).get("error", "ci")).get("error_label", "n/a")
    if chart == "histogram":
        return "histogram: counts per bin; dashed line is the median"
    if chart == "heatmap":
        return "heatmap: Pearson r with colour bar from -1 to 1"
    if chart == "stacked_bar":
        return "stacked bar: counts; no error bars"
    if chart == "scatter":
        return "scatter: individual observations; OLS line where n>=5; no error bars"
    return "n/a"


def attach_audit(rb, args, out_dir, input_dir):
    """Run the independent audit on the written artifacts and record it."""
    try:
        report = AUDIT.audit_run(args.input, out_dir, result=rb.data, input_dir=str(input_dir))
        path = out_dir / "audit.json"
        C.write_json(path, report)
        rb.add_artifact(path, "audit")
        rb.data["audit"] = {"ok": bool(report.get("ok")), "errors": report.get("errors", []),
                            "warnings": report.get("warnings", []),
                            "checks": (report.get("counts") or {}).get("checks"),
                            "contract_ok": (report.get("contract") or {}).get("ok"),
                            "report": path.name}
        rb.data["validation"] = {"ok": bool(report.get("ok")), "errors": report.get("errors", [])}
    except Exception as exc:  # the audit must never break the main deliverable
        rb.data["uncertainty"].append(f"audit skipped after an internal error: {exc}")


def run(args) -> int:
    out_dir = C.ensure_dir(args.out)
    input_path = Path(args.input)
    input_dir = Path(args.input_dir) if args.input_dir else (input_path.parent if input_path.exists() else Path("/input"))
    case, err = C.load_case(args.input)
    rb = C.ResultBuilder(case, CHALLENGE_ID, out_dir, input_dir)
    if err:
        rb.data["uncertainty"].append(err)
        rb.finish("error", f"Cannot read input: {err}")
        rb.apply_contract({})
        rb.write()
        return 2
    task = C.load_task(args.task)
    # Optional figure brief: explicit --brief, or /app/work/figure_brief.json on finalize.
    brief = None
    brief_path = Path(args.brief) if getattr(args, "brief", None) else None
    if brief_path is None and args.stage == "finalize":
        candidate = Path(args.work) / "figure_brief.json"
        if candidate.exists():
            brief_path = candidate
    if brief_path and brief_path.exists():
        try:
            brief = C.read_json(brief_path)
            if isinstance(brief, dict):
                base = C.deep_find(case, ["figure", "figure_brief", "chart_spec"]) or {}
                if not isinstance(base, dict):
                    base = {}
                merged = dict(base)
                merged.update(brief)
                case["figure"] = merged
                for k in ("chart", "x", "y", "group", "facet", "unit", "error", "title", "palette"):
                    if merged.get(k) is not None:
                        case[k] = merged[k]
                rb.data["change_records"].append({"at": C.utc_now(), "action": "figure brief merged",
                                                  "version": "1.0.0", "source": brief_path.name})
        except Exception as exc:
            rb.data["uncertainty"].append(f"Figure brief unreadable ({exc}); baseline selection used.")

    rb.add_source(args.input)
    if args.task and Path(args.task).exists():
        rb.add_source(args.task)
    if brief_path and brief_path.exists():
        rb.add_source(brief_path)

    data_files = C.discover_files(input_dir, case, C.DATA_SUFFIXES)
    tables = []
    for f in data_files:
        got = C.read_tables(f)
        for t in got:
            if t.columns:
                tables.append((f, t))
        if got:
            rb.add_source(f)
    if not tables:
        rb.finish("empty", "No tabular data found to visualise.")
        rb.data["uncertainty"].append("No readable table under the input directory.")
        rb.apply_contract({})
        rb.write()
        return 0
    source_file, table = max(tables, key=lambda ft: len(ft[1]))
    panels, roles, fig_title = build_plan(table, case, task)

    # resolve columns and units
    for spec in panels:
        for key in ("x", "y", "group"):
            if spec.get(key):
                spec[key] = match_col(spec[key], table) or spec[key]
        if spec.get("y") and not spec.get("unit"):
            spec["unit"] = header_unit(spec["y"])[1]
        if not spec.get("x_label") and spec.get("x"):
            spec["x_label"] = header_unit(spec["x"])[0].replace("_", " ")
        if not spec.get("x_unit") and spec.get("x"):
            spec["x_unit"] = header_unit(spec["x"])[1]
        if not spec.get("y_label") and spec.get("y"):
            spec["y_label"] = header_unit(spec["y"])[0].replace("_", " ")

    cjk = any(re.search(r"[\u4e00-\u9fff]", str(s)) for s in
              [task, json.dumps(panels, ensure_ascii=False), json.dumps(case, ensure_ascii=False)])
    families = setup_style(cjk) if HAVE_MPL else []

    if not HAVE_MPL:
        reason = "matplotlib is not installed"
        rb.data["uncertainty"].append(
            "matplotlib is not installed: chart specification and caption were produced, but no figure was rendered.")
        C.write_json(out_dir / "chart_spec.json", {
            "panels": panels, "status": "not_rendered", "reason": reason,
            "source": {"file": C.rel_to(source_file, input_dir), "table": table.name,
                       "columns": table.columns, "rows_input": len(table),
                       "sha256": C.sha256_file(source_file)},
        })
        C.write_text(out_dir / "caption.md",
                     f"**{fig_title or 'Figure'}**\n\nFigure not rendered: {reason}. "
                     "The planned encodings are recorded in chart_spec.json; no values were invented "
                     "and no figure is claimed.\n")
        rb.data["counts"] = {"panels": len(panels), "rendered": 0}
        rb.data["degraded"] = {"stage": "render", "reason": reason, "kept": ["chart_spec.json", "caption.md"]}
        rb.data["missing"].append("figure.svg, figure.png and figure.pdf were not produced (matplotlib unavailable)")
        rb.finish("partial", "Chart specification and caption produced, rendering skipped because matplotlib is missing.")
        rb.apply_contract({"counts": "counts"})
        attach_audit(rb, args, out_dir, input_dir)
        rb.write()
        return 0

    # palette check on the union of category colours
    all_colors = []
    for spec in panels:
        if spec.get("group"):
            data = extract(table, spec)
            all_colors.extend(list(color_map(group_order(data["rows"]), spec).values()))
    all_colors = list(dict.fromkeys(all_colors)) or OKABE_ITO[:1]
    palette = check_palette(all_colors)

    n = len(panels)
    ncols = 1 if n == 1 else 2
    nrows = 1 if n == 1 else math.ceil(n / 2)
    w, h = fig_size(panels[0], n)
    fig, axes = plt.subplots(nrows, ncols, figsize=(w, h), squeeze=False)
    flat = [ax for row in axes for ax in row]
    results = []
    try:
        for i, spec in enumerate(panels):
            ax = flat[i]
            res = render_panel(ax, table, spec, i)
            res["panel"] = spec.get("panel") or chr(65 + i)
            res["spec"] = {k: v for k, v in spec.items() if k != "data"}
            results.append(res)
            title = spec.get("title") or ""
            if n > 1:
                # panel letter is drawn on the figure itself, not only in the caption
                title = f"({res['panel']}) {title}".strip()
            ax.set_title(title, fontsize=8.5, loc="left")
        for j in range(n, len(flat)):
            flat[j].axis("off")
        fig.tight_layout(pad=0.6, w_pad=1.2, h_pad=1.2)
    except Exception as exc:
        plt.close(fig)
        rb.data["uncertainty"].append(f"Rendering failed: {exc}")
        C.write_json(out_dir / "chart_spec.json", {
            "panels": panels, "status": "render_error", "error": str(exc),
            "source": {"file": C.rel_to(source_file, input_dir), "table": table.name,
                       "columns": table.columns, "rows_input": len(table),
                       "sha256": C.sha256_file(source_file)},
        })
        C.write_text(out_dir / "caption.md",
                     f"**{fig_title or 'Figure'}**\n\nFigure not rendered: rendering failed ({exc}). "
                     "The planned encodings are recorded in chart_spec.json; no values were invented "
                     "and no figure is claimed.\n")
        rb.data["degraded"] = {"stage": "render", "reason": str(exc)[:500], "kept": ["chart_spec.json", "caption.md"]}
        rb.data["missing"].append("figure.svg, figure.png and figure.pdf were not produced (rendering failed)")
        rb.finish("partial", f"Chart plan produced but rendering failed: {exc}")
        rb.apply_contract({})
        attach_audit(rb, args, out_dir, input_dir)
        rb.write()
        return 0

    stem = args.figure_name or "figure"
    svg = out_dir / f"{stem}.svg"
    png = out_dir / f"{stem}.png"
    pdf = out_dir / f"{stem}.pdf"
    export_errors = []
    for target, kwargs in ((svg, {"format": "svg"}), (png, {"format": "png", "dpi": 300}), (pdf, {"format": "pdf"})):
        try:
            fig.savefig(target, bbox_inches="tight", pad_inches=0.02, **kwargs)
        except Exception as exc:
            export_errors.append(f"{target.name}: {exc}")
    plt.close(fig)
    if not svg.exists():
        svg = None
    if not png.exists():
        png = None
    if not pdf.exists():
        pdf = None

    import matplotlib as _mpl
    software = f"Rendered with matplotlib {_mpl.__version__} (Python {sys.version.split()[0]}); SVG text kept editable (svg.fonttype=none)."
    caption = caption_for(results, panels, table, C.rel_to(source_file, input_dir), fig_title, software)
    C.write_text(out_dir / "caption.md", caption + "\n")

    # data used (long format, all panels)
    used_rows = []
    for res in results:
        for r in res["data"]["rows"]:
            used_rows.append({"panel": res["panel"], "chart": res["chart"],
                              "x": r.get("x"), "y": r.get("y"), "group": r.get("group"),
                              "source_row": r.get("__row__")})
    C.write_csv(out_dir / "data_used.csv", used_rows, ["panel", "chart", "x", "y", "group", "source_row"])

    ndup = 0
    seen = set()
    for row in table.rows:
        key = tuple(str(row.get(c)).strip().lower() for c in table.columns)
        if key in seen:
            ndup += 1
        seen.add(key)
    rb.data["duplicate_rows"] = ndup

    anomalies = []
    for res in results:
        for o in res.get("outliers") or []:
            anomalies.append({"kind": "outlier_candidate", "panel": res["panel"],
                              "column": res["mapping"].get("y"),
                              "rule": "Tukey 1.5xIQR within group (n>=4, IQR>0)",
                              "action": "retained and plotted; not removed", **o})
        excluded = res.get("excluded") or []
        if excluded:
            by_reason = {}
            for e in excluded:
                for reason in e.get("reasons") or ["unknown"]:
                    by_reason[reason] = by_reason.get(reason, 0) + 1
            anomalies.append({"kind": "excluded_rows", "panel": res["panel"],
                              "count": len(excluded), "by_reason": by_reason,
                              "source_rows": [e.get("source_row") for e in excluded][:20],
                              "action": "excluded from statistics and plot; no imputation"})
    if ndup:
        anomalies.append({"kind": "duplicate_rows", "count": ndup,
                          "rule": "exact duplicate across all source columns",
                          "action": "retained as supplied; confirm they are not export artefacts"})
    rb.data["anomalies"] = anomalies

    spec_out = {
        "figure": {"width_mm": round(w * 25.4, 1), "height_mm": round(h * 25.4, 1),
                   "dpi_png": 300, "svg_text_editable": True, "font_family": families,
                   "stem": stem, "panel_labels_in_figure": n > 1},
        "source": {"file": C.rel_to(source_file, input_dir), "table": table.name,
                   "columns": table.columns, "rows_input": len(table),
                   "sha256": C.sha256_file(source_file)},
        "panels": [],
        "palette_check": palette,
        "anomalies": anomalies,
        "statistical_encoding": {
            "error_bars": {r["panel"]: error_definition(r) for r in results},
            "n": {r["panel"]: r.get("n") for r in results},
            "missing_excluded": {r["panel"]: r.get("missing") for r in results},
            "tests": {r["panel"]: {k: v for k, v in ((r.get("groups") or [{}])[0]).items()
                                   if isinstance(k, str) and k.startswith(("pearson", "spearman"))}
                      for r in results},
        },
    }
    for r in results:
        spec_out["panels"].append({"panel": r["panel"], "chart": r["chart"],
                                   "mapping": r["mapping"], "n": r["n"], "missing": r["missing"],
                                   "groups": r.get("groups"), "bins": r.get("bins"),
                                   "counts": r.get("counts"), "x_levels": r.get("x_levels"),
                                   "group_levels": r.get("group_levels"),
                                   "variables": r.get("variables"), "matrix": r.get("matrix"),
                                   "n_matrix": r.get("n_matrix"),
                                   "chart_switch_reason": r.get("chart_switch_reason"),
                                   "group_source": r.get("group_source"),
                                   "outliers": r.get("outliers") or [],
                                   "excluded_count": len(r.get("excluded") or []),
                                   "color_scale": r.get("color_scale"),
                                   "spec": r["spec"]})
    C.write_json(out_dir / "chart_spec.json", spec_out)

    counts = {"panels": len(results), "rendered": len(results),
              "rows_used": len(used_rows), "missing_excluded": sum(r["missing"] for r in results),
              "input_rows": len(table), "categories": len(all_colors)}
    rb.data["counts"] = counts
    rb.data["figures"] = [{"panel": r["panel"], "chart": r["chart"], "mapping": r["mapping"],
                           "n": r["n"], "missing": r["missing"],
                           "requested_chart": r.get("requested_chart"),
                           "chart_switch_reason": r.get("chart_switch_reason"),
                           "caption": caption} for r in results]
    rb.data["chart_spec"] = spec_out
    rb.data["palette_check"] = palette
    rb.data["caption"] = caption
    rb.data["roles"] = {k: v for k, v in roles.items() if k != "profile"}
    if not palette["pass"]:
        rb.data["uncertainty"].append("The palette did not meet the deuteranopia or grayscale separation threshold; direct labels and shapes should be used.")
    if counts["missing_excluded"]:
        rb.data["uncertainty"].append(f"{counts['missing_excluded']} rows were excluded for missing/invalid values; no imputation was performed.")
    if any(r["chart"] == "bar" for r in results) and any(r.get("chart_switch_reason") for r in results):
        rb.data["uncertainty"].append("A bar chart was switched to a dot chart because the relative range was <15% and the baseline was positive.")
    if ndup:
        rb.data["uncertainty"].append(f"{ndup} exact duplicate rows are present and were plotted as supplied; confirm whether they are export artefacts.")
    outliers = [a for a in anomalies if a.get("kind") == "outlier_candidate"]
    if outliers:
        desc = "; ".join(f"panel {o['panel']} group {o['group']} row {o['source_row']} = {o['value']:.6g}" for o in outliers[:8])
        rb.data["uncertainty"].append(
            f"{len(outliers)} outlier candidate(s) flagged by Tukey 1.5xIQR ({desc}); retained and plotted, not removed; confirm before excluding.")
    if cjk and not any(f in families for f in ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "Source Han Sans SC"]):
        rb.data["uncertainty"].append("CJK text was requested but no CJK font was found; glyphs may render as boxes.")
    if export_errors:
        rb.data["uncertainty"].append("One or more exports failed: " + "; ".join(export_errors))
        rb.data["degraded"] = {"stage": "export", "reason": "; ".join(export_errors)[:500],
                               "kept": [p.name for p in (svg, png, pdf) if p and Path(p).exists()]}
        rb.data["missing"].append("One or more figure export files were not written; see degraded and uncertainty.")

    rb.add_evidence("Every plotted value is traceable to a source row.", "data_used.csv",
                    f"{len(used_rows)} plotted rows; source rows recorded")
    for idx, r in enumerate(results):
        pid = r["panel"]
        prow = [u for u in used_rows if u["panel"] == pid]
        srows = [u["source_row"] for u in prow if u.get("source_row") is not None]
        span = f"{min(srows)}-{max(srows)}" if srows else "n/a"
        rb.add_evidence(f"Panel {pid} ({r['chart']}) mapping and n", "chart_spec.json",
                        f"panels[{idx}] panel={pid}, mapping={r['mapping']}, n={r['n']}")
        rb.add_evidence(f"Panel {pid} plotted values", "data_used.csv",
                        f"panel={pid}: {len(prow)} rows; source_row span {span}; table {table.name} "
                        f"columns x={r['mapping'].get('x')}, y={r['mapping'].get('y')}, group={r['mapping'].get('group')}")
        label_txt = f"SVG text '({pid})'" if len(results) > 1 else "single panel (no letter prefix)"
        rb.add_evidence(f"Panel {pid} label, units and encoding on the figure", f"{stem}.svg; caption.md",
                        f"{label_txt}; caption paragraph {idx + 1}")
    rb.add_evidence("The figure caption states the error definition and n.", "caption.md", "statistical encoding paragraph")
    rb.add_evidence("The palette was checked for deuteranopia and grayscale separation.", "palette_check.json",
                    f"min ΔE={palette['min_deuteranopia_delta_e']}, min luminance diff={palette['min_grayscale_luminance_difference']}")

    ok_export = (svg is not None) and (png is not None) and not export_errors
    rb.finish("ok" if ok_export else "partial",
              f"Rendered {len(results)} panel(s) as editable SVG and 300 dpi PNG from {len(used_rows)} rows; "
              f"caption and chart_spec include n, missing, outliers and error definitions."
              + ("" if ok_export else " Some export files are missing; see degraded and uncertainty."))
    rb.apply_contract({"figures": "figures", "chart_spec": "chart_spec", "caption": "caption",
                       "palette_check": "palette_check", "counts": "counts"})
    C.write_json(out_dir / "palette_check.json", palette)
    for p, kind in [(svg, "figure"), (png, "figure"), (pdf, "figure"),
                    (out_dir / "caption.md", "caption"), (out_dir / "chart_spec.json", "spec"),
                    (out_dir / "data_used.csv", "data"), (out_dir / "palette_check.json", "report")]:
        if p and Path(p).exists():
            rb.add_artifact(p, kind)
    attach_audit(rb, args, out_dir, input_dir)
    rb.write()
    return 0


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Research data visualisation")
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--input-dir", default=None)
    ap.add_argument("--figure-name", default="figure")
    ap.add_argument("--brief", default=None)
    ap.add_argument("--stage", default="prepare", choices=["prepare", "finalize"])
    return ap.parse_args(argv)


if __name__ == "__main__":
    sys.exit(run(parse_args()))


