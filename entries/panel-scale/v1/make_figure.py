#!/usr/bin/env python3
"""S03 fluorescence multi-panel figure with shared LUTs and physical scale bars.

Platform entry contract (challenge-b4718418):

    python -X utf8 make_figure.py <input_dir> <output_dir>

Input:  ``figure.json`` (``width_cm``, ordered ``samples``) plus multi-page
16-bit grayscale TIFFs whose metadata lives either in OME-XML (TIFF tag 270)
or in same-name JSON sidecars (case-insensitive keys).

Output: ``figure.svg`` (editable text), ``figure.pdf``, ``figure.png``
(300 dpi), ``figure_info.json`` (exact structure), ``figure_report.json`` and
``result.json``.

Rules implemented (references/method.md): channel rows/columns ordered by
emission wavelength, one shared linear [display_min, display_max] per channel,
wavelength-band merge colours, full-field aspect-preserving panels, a 1/2/5 x
10^n scale bar per sample occupying 8%-40% of the panel width, and the exact
``gid`` names required by the grader.  Missing or ambiguous metadata degrades
honestly into separate ``issues`` / ``uncertainty`` / ``missing`` lists rather
than fabricated values.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import figurekit as fk  # noqa: E402
import panelmeta as pm  # noqa: E402

CHALLENGE_ID = pm.CHALLENGE_ID
SKILL_VERSION = "1.1.0"
TEXT_PT = 7.0  # inside the required 6-8 pt window
BAR_Y0 = 0.075
BAR_HEIGHT = 0.024
BAR_RIGHT = 0.95


# --------------------------------------------------------------------------- #
# diagnostics
# --------------------------------------------------------------------------- #
class Diagnostics:
    def __init__(self):
        self.anomalies = []
        self.uncertainties = []
        self.missing = []

    def anomaly(self, code, detail, **ctx):
        rec = {"code": code, "detail": str(detail)}
        if ctx:
            rec["context"] = ctx
        if rec not in self.anomalies:
            self.anomalies.append(rec)

    def uncertainty(self, code, detail, **ctx):
        rec = {"code": code, "detail": str(detail)}
        if ctx:
            rec["context"] = ctx
        if rec not in self.uncertainties:
            self.uncertainties.append(rec)

    def miss(self, what):
        what = str(what)
        if what not in self.missing:
            self.missing.append(what)

    def add_sample(self, sample, index, name):
        for a in sample.get("anomalies") or []:
            self.anomalies.append({"code": a.get("code", "sample_anomaly"),
                                   "detail": a.get("detail", ""),
                                   "context": {"sample": name, "index": index}})
        for u in sample.get("uncertainties") or []:
            self.uncertainties.append({"code": u.get("code", "sample_uncertainty"),
                                       "detail": u.get("detail", ""),
                                       "context": {"sample": name, "index": index}})
        for m in sample.get("missing") or []:
            self.miss(f"sample[{name}].{m}")

    def as_strings(self, records):
        out = []
        for r in records:
            ctx = r.get("context")
            extra = ""
            if isinstance(ctx, dict) and ctx:
                extra = " [" + ", ".join(f"{k}={v}" for k, v in ctx.items()) + "]"
            out.append(f"{r.get('code')}: {r.get('detail')}{extra}")
        return out


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #
def est_text_width_in(text, pt=TEXT_PT):
    w = 0.0
    for ch in str(text or ""):
        if ord(ch) > 0x2E7F:
            w += 1.0
        elif ch in "ilI.,:;'|!":
            w += 0.28
        elif ch in "MW@%":
            w += 0.9
        elif ch == " ":
            w += 0.30
        else:
            w += 0.56
    return w * pt / 72.0


def find_figure_json(input_arg):
    p = Path(input_arg)
    if p.is_file():
        return str(p.resolve())
    if not p.is_dir():
        return None
    for f in sorted(p.iterdir()):
        if f.is_file() and f.name.lower() == "figure.json":
            return str(f.resolve())
    # fallback: a JSON object containing "samples"
    for f in sorted(p.iterdir()):
        if f.is_file() and f.suffix.lower() == ".json" and f.name.lower() != "case.json":
            obj = fk.read_json(str(f), None)
            if isinstance(obj, dict) and pm.ci_get(obj, "samples") is not None:
                return str(f.resolve())
    return None


def find_case_json(input_dir):
    for f in sorted(Path(input_dir).iterdir()):
        if f.is_file() and f.name.lower() == "case.json":
            return str(f.resolve())
    return None


def resolve_sample_path(value, input_dir):
    p = Path(str(value)).expanduser()
    if p.is_absolute():
        return str(p)
    cand = Path(input_dir) / p
    if cand.exists():
        return str(cand.resolve())
    # recursive basename search (case-insensitive)
    base = p.name.casefold()
    hits = []
    for root, _dirs, files in os.walk(input_dir):
        for fn in files:
            if fn.casefold() == base:
                hits.append(os.path.join(root, fn))
    if hits:
        hits.sort()
        return hits[0]
    return str(cand.resolve())


def save_figure(fig, svg_path, pdf_path, png_path, diagnostics):
    """Save SVG/PDF/PNG from the same matplotlib figure (no external tools)."""
    try:
        fig.savefig(svg_path, format="svg", metadata={"Date": None})
    except Exception:  # noqa: BLE001
        fig.savefig(svg_path, format="svg")
    try:
        fig.savefig(pdf_path, format="pdf",
                    metadata={"CreationDate": None, "Creator": "panel-scale",
                              "Producer": "matplotlib"})
    except Exception:  # noqa: BLE001
        try:
            fig.savefig(pdf_path, format="pdf")
        except Exception as exc:  # noqa: BLE001
            diagnostics.anomaly("pdf_export_failed", str(exc))
    fig.savefig(png_path, format="png", dpi=300)


def gid_text(doc, gid):
    for el in doc.root.iter():
        if el.get("id") == gid:
            return re.sub(r"\s+", " ", "".join(el.itertext())).strip()
    return None


def gid_elements(doc, gid):
    return [el for el in doc.root.iter() if el.get("id") == gid]


def embedded_image_size(doc, el):
    """Return (width_px, height_px, mode) of the PNG embedded in an <image>."""
    import base64
    import io
    from PIL import Image

    href = el.get("{http://www.w3.org/1999/xlink}href") or el.get("href") or ""
    if "data:" not in href or "," not in href:
        return None
    raw = base64.b64decode(href.split(",", 1)[1])
    im = Image.open(io.BytesIO(raw))
    return {"width": im.width, "height": im.height, "mode": im.mode,
            "image": im}


# --------------------------------------------------------------------------- #
# layout + rendering
# --------------------------------------------------------------------------- #
def compute_layout(width_cm, samples, canon, sample_arrays):
    n_samples = len(samples)
    n_ch = len(canon)
    has_merge = n_ch >= 2
    n_cols = n_ch + (1 if has_merge else 0)
    w_in = float(width_cm) / 2.54

    # fallback shape from any readable page
    fallback_shape = None
    for s in samples:
        if s.get("pages"):
            fallback_shape = s["pages"][0].shape[:2]
            break
    if fallback_shape is None:
        raise RuntimeError("no readable TIFF page in any sample")

    name_w = max([est_text_width_in(s["name"], TEXT_PT) for s in samples] + [0.18])
    left_in = min(max(0.24, name_w + 0.11), w_in * 0.40)
    right_in = max(0.03, w_in * 0.012)
    col_gap = min(max(w_in * 0.015, 0.040), 0.12)
    row_gap = min(max(w_in * 0.028, 0.070), 0.18)
    top_in = 0.20
    bottom_in = 0.04
    usable = w_in - left_in - right_in - (n_cols - 1) * col_gap
    col_w = usable / max(1, n_cols)
    if col_w < 0.18:  # extremely narrow figure: trim margins rather than distort
        left_in = max(0.16, left_in * 0.7)
        right_in = 0.02
        col_gap = max(0.02, col_gap * 0.6)
        usable = w_in - left_in - right_in - (n_cols - 1) * col_gap
        col_w = usable / max(1, n_cols)

    row_heights = []
    row_shapes = []
    for si, s in enumerate(samples):
        dims = [tuple(a.shape[:2]) for a in sample_arrays[si] if a is not None]
        if not dims:
            dims = [tuple(fallback_shape)]
        aspect = max(h / float(w) for h, w in dims)
        row_h = col_w * aspect
        row_heights.append(row_h)
        row_shapes.append(dims)

    total_h = top_in + sum(row_heights) + (n_samples - 1) * row_gap + bottom_in
    x_cols = [left_in + c * (col_w + col_gap) for c in range(n_cols)]
    row_rects = []
    cursor = total_h - top_in
    for r in range(n_samples):
        top = cursor
        bottom = top - row_heights[r]
        row_rects.append((top, bottom))
        cursor = bottom - row_gap
    return {
        "width_in": w_in, "total_h_in": total_h,
        "left_in": left_in, "right_in": right_in,
        "top_in": top_in, "bottom_in": bottom_in,
        "col_gap_in": col_gap, "row_gap_in": row_gap,
        "col_w_in": col_w, "n_cols": n_cols, "n_rows": n_samples,
        "has_merge": has_merge,
        "x_cols": x_cols, "row_rects": row_rects,
        "row_heights": row_heights, "row_shapes": row_shapes,
        "fallback_shape": tuple(fallback_shape),
    }


def blend_merge(arrays, ranges, bands, shape, diagnostics, sample_name):
    """Compose merge RGB; zero-pad only when channel shapes disagree."""
    import numpy as np

    max_h = max([shape[0]] + [a.shape[0] for a in arrays if a is not None])
    max_w = max([shape[1]] + [a.shape[1] for a in arrays if a is not None])
    aligned = []
    for idx, arr in enumerate(arrays):
        if arr is None:
            canvas = np.zeros((max_h, max_w), dtype=np.float32)
        elif arr.shape[:2] != (max_h, max_w):
            diagnostics.anomaly(
                "channel_size_mismatch",
                f"sample {sample_name!r} channel {idx + 1} shape {arr.shape[:2]} "
                f"padded to {(max_h, max_w)} for merge (no cropping/scaling)",
                sample=sample_name)
            canvas = np.zeros((max_h, max_w), dtype=arr.dtype)
            canvas[:arr.shape[0], :arr.shape[1]] = arr
        else:
            canvas = arr
        aligned.append(canvas)
    return pm.merge_rgb(aligned, ranges, bands)


def render_figure(out_dir, width_cm, samples, canon, ranges, sample_arrays,
                  bars, diagnostics):
    import matplotlib
    matplotlib.use("Agg")
    matplotlib.rcParams["svg.fonttype"] = "none"
    matplotlib.rcParams["font.family"] = "DejaVu Sans"
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    layout = compute_layout(width_cm, samples, canon, sample_arrays)
    n_samples = len(samples)
    n_ch = len(canon)
    has_merge = layout["has_merge"]
    w_in, total_h = layout["width_in"], layout["total_h_in"]

    fig = plt.figure(figsize=(w_in, total_h), dpi=300)
    fig.patch.set_facecolor("white")

    panel_records = []
    gids = []
    band_colors = [c["band"]["rgb"] for c in canon]

    for si, sample in enumerate(samples):
        row_top, row_bottom = layout["row_rects"][si]
        arrays = sample_arrays[si]
        base_dims = layout["row_shapes"][si][0]
        # ---- channel panels -------------------------------------------------
        for k in range(n_ch):
            arr = arrays[k]
            if arr is None:
                import numpy as np
                arr = np.zeros(base_dims, dtype=np.float32)
            h, w = arr.shape[:2]
            cell_x = layout["x_cols"][k]
            cell_w = layout["col_w_in"]
            cell_h = layout["row_heights"][si]
            scale = min(cell_w / float(w), cell_h / float(h))
            pw, ph = w * scale, h * scale
            px = cell_x + (cell_w - pw) / 2.0
            py = row_bottom + (cell_h - ph) / 2.0
            ax = fig.add_axes([px / w_in, py / total_h, pw / w_in, ph / total_h])
            ax.set_facecolor("white")
            ax.imshow(arr, cmap="gray",
                      vmin=ranges[k]["display_min"],
                      vmax=ranges[k]["display_max"],
                      interpolation="nearest", aspect="auto",
                      gid=f"img-{si + 1}-{k + 1}")
            ax.set_xlim(-0.5, w - 0.5)
            ax.set_ylim(h - 0.5, -0.5)
            ax.axis("off")
            gid = f"img-{si + 1}-{k + 1}"
            gids.append(gid)
            panel_records.append({
                "gid": gid, "sample": si + 1, "column": k + 1,
                "kind": "channel", "channel": canon[k]["name"],
                "width_px": int(w), "height_px": int(h),
                "rect_in": [px, py, pw, ph],
            })
            # ---- scale bar lives in the first channel panel -----------------
            if k == 0 and bars[si] is not None:
                bar = bars[si]
                frac = float(bar["fraction_of_width"])
                x1 = BAR_RIGHT
                x0 = x1 - frac
                y0 = BAR_Y0
                ax.add_patch(Rectangle(
                    (x0 - 0.010, y0 - 0.010), frac + 0.020, BAR_HEIGHT + 0.020,
                    transform=ax.transAxes, facecolor="black", alpha=0.65,
                    edgecolor="none", linewidth=0, zorder=5))
                ax.add_patch(Rectangle(
                    (x0, y0), frac, BAR_HEIGHT, transform=ax.transAxes,
                    facecolor="white", edgecolor="none", linewidth=0,
                    zorder=6, gid=f"scalebar-{si + 1}"))
                ax.text((x0 + x1) / 2.0, y0 + BAR_HEIGHT + 0.012,
                        bar["label"], transform=ax.transAxes,
                        ha="center", va="bottom", fontsize=TEXT_PT, color="white",
                        bbox=dict(facecolor="black", alpha=0.65, edgecolor="none",
                                  pad=1.0),
                        zorder=7, gid=f"scalelabel-{si + 1}")
                gids.extend([f"scalebar-{si + 1}", f"scalelabel-{si + 1}"])
        # ---- merge panel ----------------------------------------------------
        if has_merge:
            shape = arrays[0].shape[:2] if arrays and arrays[0] is not None else base_dims
            merge = blend_merge(arrays, [(r["display_min"], r["display_max"]) for r in ranges],
                                [{"rgb": c["band"]["rgb"]} for c in canon],
                                shape, diagnostics, sample["name"])
            mh, mw = merge.shape[:2]
            cell_x = layout["x_cols"][n_ch]
            cell_w = layout["col_w_in"]
            cell_h = layout["row_heights"][si]
            scale = min(cell_w / float(mw), cell_h / float(mh))
            pw, ph = mw * scale, mh * scale
            px = cell_x + (cell_w - pw) / 2.0
            py = row_bottom + (cell_h - ph) / 2.0
            ax = fig.add_axes([px / w_in, py / total_h, pw / w_in, ph / total_h])
            ax.set_facecolor("white")
            ax.imshow(merge, interpolation="nearest", aspect="auto",
                      gid=f"merge-{si + 1}")
            ax.set_xlim(-0.5, mw - 0.5)
            ax.set_ylim(mh - 0.5, -0.5)
            ax.axis("off")
            gid = f"merge-{si + 1}"
            gids.append(gid)
            panel_records.append({
                "gid": gid, "sample": si + 1, "column": n_ch + 1,
                "kind": "merge", "channel": "Merge",
                "width_px": int(mw), "height_px": int(mh),
                "rect_in": [px, py, pw, ph],
            })
        # ---- row name -------------------------------------------------------
        name_x = (layout["left_in"] - 0.06) / w_in
        name_y = ((row_top + row_bottom) / 2.0) / total_h
        fig.text(name_x, name_y, sample["name"], ha="right", va="center",
                 fontsize=TEXT_PT, color="black", gid=f"name-{si + 1}")
        gids.append(f"name-{si + 1}")

    # ---- column titles ------------------------------------------------------
    title_y = (total_h - layout["top_in"] + 0.04) / total_h
    col_titles = [(canon[k]["name"], f"chlabel-{k + 1}") for k in range(n_ch)]
    if has_merge:
        col_titles.append(("Merge", "chlabel-merge"))
    for c, (title, gid) in enumerate(col_titles):
        x = (layout["x_cols"][c] + layout["col_w_in"] / 2.0) / w_in
        fig.text(x, title_y, title, ha="center", va="bottom",
                 fontsize=TEXT_PT, color="black", gid=gid)
        gids.append(gid)

    svg_path = os.path.join(out_dir, "figure.svg")
    pdf_path = os.path.join(out_dir, "figure.pdf")
    png_path = os.path.join(out_dir, "figure.png")
    save_figure(fig, svg_path, pdf_path, png_path, diagnostics)
    plt.close(fig)

    return {
        "layout": layout, "gui": {}
    }, panel_records, gids, {"svg": svg_path, "pdf": pdf_path, "png": png_path}


# --------------------------------------------------------------------------- #
# internal audit of the rendered files
# --------------------------------------------------------------------------- #
def audit_outputs(out_dir, width_cm, samples, canon, ranges, bars,
                  panel_records, expected_gids, layout, sample_arrays):
    checks = []

    def check(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": str(detail)})

    result = {"ok": True, "checks": checks, "errors": [], "metrics": {}}
    svg_path = os.path.join(out_dir, "figure.svg")
    png_path = os.path.join(out_dir, "figure.png")
    pdf_path = os.path.join(out_dir, "figure.pdf")
    for label, p in (("svg", svg_path), ("pdf", pdf_path), ("png", png_path)):
        check(f"output-{label}-exists", os.path.isfile(p) and os.path.getsize(p) > 0,
              p if not os.path.isfile(p) else f"{os.path.getsize(p)} bytes")
    if not os.path.isfile(svg_path):
        result["ok"] = False
        result["errors"].append("figure.svg missing")
        return result
    try:
        doc = fk.SVGDocument(svg_path)
    except Exception as exc:  # noqa: BLE001
        check("svg-parse", False, str(exc))
        result["ok"] = False
        result["errors"].append(f"SVG parse failed: {exc}")
        return result
    check("svg-parse", True)

    # gids exactly once
    id_counts = {}
    for el in doc.root.iter():
        eid = el.get("id")
        if eid:
            id_counts[eid] = id_counts.get(eid, 0) + 1
    missing_gids = [g for g in expected_gids if id_counts.get(g, 0) != 1]
    check("gids-complete", not missing_gids, f"missing/duplicate: {missing_gids}")
    result["metrics"]["gid_count"] = len(expected_gids)

    # panel geometry / aspect / spacing
    bboxes = {}
    for rec in panel_records:
        els = gid_elements(doc, rec["gid"])
        if not els:
            continue
        bb = doc.bbox(els[0])
        if bb:
            bboxes[rec["gid"]] = bb
            bw, bh = bb[2] - bb[0], bb[3] - bb[1]
            exp = rec["width_px"] / float(rec["height_px"])
            err = abs((bw / bh) / exp - 1.0) if bh > 0 else 1.0
            rec["svg_bbox"] = [round(v, 4) for v in bb]
            rec["aspect_error"] = round(err, 6)
    aspect_bad = [r["gid"] for r in panel_records
                  if "aspect_error" in r and r["aspect_error"] >= 0.01]
    check("panel-aspect", not aspect_bad,
          f"max error {max([r.get('aspect_error', 0) for r in panel_records] + [0]):.5f}; bad={aspect_bad}")

    # column/row alignment and uniform gaps
    max_aspect_err = max([r.get("aspect_error", 0) for r in panel_records] + [0])
    result["metrics"]["max_aspect_error"] = round(max_aspect_err, 6)
    by_col = {}
    by_row = {}
    for r in panel_records:
        if "svg_bbox" not in r:
            continue
        bb = r["svg_bbox"]
        by_col.setdefault(r["column"], []).append(bb)
        by_row.setdefault(r["sample"], []).append(bb)
    col_widths = {}
    for c, bbs in by_col.items():
        ws = [b[2] - b[0] for b in bbs]
        col_widths[c] = (min(ws), max(ws))
    max_col_w_spread = max([hi - lo for lo, hi in col_widths.values()] + [0])
    col_w_avg = sum((lo + hi) / 2 for lo, hi in col_widths.values()) / max(1, len(col_widths))
    check("column-width-consistent", max_col_w_spread <= max(0.05, 0.005 * col_w_avg),
          f"spread={max_col_w_spread:.4f} pt, avg={col_w_avg:.4f} pt")
    row_heights_pt = {}
    for r_idx, bbs in by_row.items():
        hs = [b[3] - b[1] for b in bbs]
        row_heights_pt[r_idx] = (min(hs), max(hs))
    max_row_h_spread = max([hi - lo for lo, hi in row_heights_pt.values()] + [0])
    check("row-height-consistent", max_row_h_spread <= 0.15,
          f"max within-row spread={max_row_h_spread:.4f} pt")
    # horizontal gaps between columns (mm)
    gaps_mm = []
    for r_idx, bbs in by_row.items():
        ordered = sorted(bbs, key=lambda b: b[0])
        for a, b in zip(ordered[:-1], ordered[1:]):
            gaps_mm.append((b[0] - a[2]) * 25.4 / 72.0)
    gap_spread = (max(gaps_mm) - min(gaps_mm)) if gaps_mm else 0.0
    check("column-gap-uniform", gap_spread <= 0.15,
          f"spread={gap_spread:.4f} mm over {len(gaps_mm)} gaps")
    result["metrics"]["column_gap_spread_mm"] = round(gap_spread, 5)
    # vertical gaps between rows (mm)
    row_tops = []
    for r_idx in sorted(by_row):
        row_tops.append((r_idx, min(b[1] for b in by_row[r_idx]),
                         max(b[3] for b in by_row[r_idx])))
    row_tops.sort()
    vgaps_mm = [(row_tops[i + 1][1] - row_tops[i][2]) * 25.4 / 72.0
                for i in range(len(row_tops) - 1)]
    vgap_spread = (max(vgaps_mm) - min(vgaps_mm)) if vgaps_mm else 0.0
    check("row-gap-uniform", vgap_spread <= 0.15,
          f"spread={vgap_spread:.4f} mm over {len(vgaps_mm)} gaps")
    result["metrics"]["row_gap_spread_mm"] = round(vgap_spread, 5)

    # text sizes and contents
    texts = doc.texts()
    bad_sizes = [t["text"] for t in texts
                 if not (6.0 - 0.05 <= t["size_pt"] <= 8.0 + 0.05)]
    check("text-size-6-8pt", not bad_sizes, f"bad={bad_sizes}")
    result["metrics"]["text_count"] = len(texts)
    # gid labels
    for i, sample in enumerate(samples, start=1):
        txt = gid_text(doc, f"name-{i}")
        check(f"label-name-{i}", txt == sample["name"], f"{txt!r} vs {sample['name']!r}")
    for k, c in enumerate(canon, start=1):
        txt = gid_text(doc, f"chlabel-{k}") or ""
        check(f"label-channel-{k}", c["name"] in txt, f"{txt!r} lacks {c['name']!r}")
    if layout["has_merge"]:
        txt = gid_text(doc, "chlabel-merge") or ""
        check("label-merge", "Merge" in txt, repr(txt))

    # scale bars: visible length, containment, label value and unit
    scale_bad = []
    for i, bar in enumerate(bars, start=1):
        if bar is None:
            continue
        bar_els = gid_elements(doc, f"scalebar-{i}")
        panel_els = gid_elements(doc, f"img-{i}-1")
        if not bar_els or not panel_els:
            scale_bad.append(f"sample {i}: missing scalebar/img element")
            continue
        bb_bar = doc.bbox(bar_els[0])
        bb_panel = doc.bbox(panel_els[0])
        if not bb_bar or not bb_panel:
            scale_bad.append(f"sample {i}: empty bbox")
            continue
        bw = bb_bar[2] - bb_bar[0]
        pw = bb_panel[2] - bb_panel[0]
        frac_measured = bw / pw if pw > 0 else 0.0
        expected = bar["fraction_of_width"]
        rel_err = abs(frac_measured - expected) / expected if expected > 0 else 1.0
        bar["svg_measured_fraction"] = round(frac_measured, 6)
        bar["svg_length_error"] = round(rel_err, 6)
        inside = (bb_bar[0] >= bb_panel[0] - 1e-6 and bb_bar[1] >= bb_panel[1] - 1e-6 and
                  bb_bar[2] <= bb_panel[2] + 1e-6 and bb_bar[3] <= bb_panel[3] + 1e-6)
        text = gid_text(doc, f"scalelabel-{i}")
        parsed = pm.parse_bar_label(text)
        label_ok = bool(parsed) and abs(parsed["value_um"] - bar["length_um"]) <= max(
            1e-9, 1e-6 * bar["length_um"])
        unit_ok = bool(parsed) and "um" not in (text or "").replace("µm", "").replace("μm", "")
        nice_ok = bool(parsed) and pm.nice_length_ok(parsed["value"])
        frac_window = 0.08 - 1e-9 <= frac_measured <= 0.40 + 1e-9
        if not (rel_err < 0.01 and inside and label_ok and unit_ok and nice_ok and frac_window):
            scale_bad.append(
                f"sample {i}: err={rel_err:.5f} inside={inside} label={text!r} "
                f"frac={frac_measured:.5f}")
        bar["checks"] = {
            "length_error_lt_1pct": bool(rel_err < 0.01),
            "fraction_in_8_40pct": bool(frac_window),
            "inside_panel": bool(inside),
            "label_value_matches": bool(label_ok),
            "unit_is_um_or_nm": bool(unit_ok),
            "nice_length": bool(nice_ok),
        }
    check("scalebar-geometry", not scale_bad, "; ".join(scale_bad))

    # embedded raster resolution and decoded merge/grayscale consistency
    import numpy as np
    from PIL import Image

    raster_bad = []
    mapping_bad = []
    merge_bad = []
    panel_by_gid = {r["gid"]: r for r in panel_records}
    for rec in panel_records:
        els = gid_elements(doc, rec["gid"])
        if not els:
            continue
        info = embedded_image_size(doc, els[0])
        if not info:
            raster_bad.append(f"{rec['gid']}: no embedded raster")
            continue
        expected_px = int(round(rec["rect_in"][2] * 300))
        required = min(rec["width_px"], expected_px)
        if info["width"] < required - 1:
            raster_bad.append(f"{rec['gid']}: embedded {info['width']} < {required}")
        if rec["kind"] == "channel":
            k = rec["column"] - 1
            arr = sample_arrays[rec["sample"] - 1][k]
            if arr is not None:
                expected = pm.normalize_gray(arr, ranges[k]["display_min"],
                                             ranges[k]["display_max"])
                exp8 = (expected * 255.0)
                # an <image> transform with negative y scale renders the stored
                # buffer flipped; undo it to recover the displayed raster.
                m = doc.ctm(els[0])
                got = np.asarray(info["image"].convert("RGB"), dtype=np.float32)
                if m[3] < 0:
                    got = got[::-1]
                if m[0] < 0:
                    got = got[:, ::-1]
                if info["image"].size != (rec["width_px"], rec["height_px"]):
                    # embedded raster may be resampled; compare at embedded size
                    exp_img = Image.fromarray(np.clip(np.rint(exp8), 0, 255).astype(np.uint8))
                    exp_img = exp_img.resize(info["image"].size, Image.Resampling.NEAREST)
                    exp8 = np.asarray(exp_img, dtype=np.float32)
                gray = got.mean(axis=2)
                diff = float(np.abs(gray - exp8).mean())
                max_chroma = float(np.abs(got[..., 0] - got[..., 1]).max())
                max_chroma = max(max_chroma, float(np.abs(got[..., 1] - got[..., 2]).max()))
                rec["gray_mapping_mae"] = round(diff, 4)
                if diff > 2.0 or max_chroma > 1.0:
                    mapping_bad.append(
                        f"{rec['gid']}: mae={diff:.3f} chroma={max_chroma:.3f}")
        elif rec["kind"] == "merge":
            si = rec["sample"] - 1
            arrays = sample_arrays[si]
            base_shape = rec["height_px"], rec["width_px"]
            merge = blend_merge(arrays, [(r["display_min"], r["display_max"]) for r in ranges],
                                [{"rgb": c["band"]["rgb"]} for c in canon],
                                base_shape, Diagnostics(), samples[si]["name"])
            exp_rgb = np.clip(np.rint(merge * 255.0), 0, 255).astype(np.uint8)
            exp_img = Image.fromarray(exp_rgb)
            if exp_img.size != info["image"].size:
                exp_img = exp_img.resize(info["image"].size, Image.Resampling.NEAREST)
            got = np.asarray(info["image"].convert("RGB"), dtype=np.float32)
            m = doc.ctm(els[0])
            if m[3] < 0:
                got = got[::-1]
            if m[0] < 0:
                got = got[:, ::-1]
            exp_arr = np.asarray(exp_img, dtype=np.float32)
            diff = float(np.abs(got - exp_arr).mean())
            rec["merge_mapping_mae"] = round(diff, 4)
            if diff > 2.5:
                merge_bad.append(f"{rec['gid']}: mae={diff:.3f}")
    check("embedded-raster-resolution", not raster_bad, "; ".join(raster_bad))
    check("gray-mapping-consistent", not mapping_bad, "; ".join(mapping_bad))
    check("merge-colour-consistent", not merge_bad, "; ".join(merge_bad))
    result["metrics"]["max_gray_mapping_mae"] = max(
        [r.get("gray_mapping_mae", 0) for r in panel_records] + [0])
    result["metrics"]["max_merge_mapping_mae"] = max(
        [r.get("merge_mapping_mae", 0) for r in panel_records] + [0])

    # PNG properties (300 dpi, physical width)
    if os.path.isfile(png_path):
        try:
            with Image.open(png_path) as im:
                dpi = im.info.get("dpi") or (0, 0)
                dpi_val = float(dpi[0]) if isinstance(dpi, (tuple, list)) else float(dpi)
                exp_w = width_cm / 2.54 * 300.0
                exp_h = layout["total_h_in"] * 300.0
                check("png-300dpi", abs(dpi_val - 300.0) <= 1.0, f"dpi={dpi_val}")
                check("png-width", abs(im.width - exp_w) <= 2.0,
                      f"{im.width} vs {exp_w:.1f}")
                check("png-height", abs(im.height - exp_h) <= 2.0,
                      f"{im.height} vs {exp_h:.1f}")
                small = im.convert("RGB").resize((min(256, im.width), min(256, im.height)))
                arr_small = np.asarray(small, dtype=np.uint8)
                mask = (arr_small[..., 0] < 245) | (arr_small[..., 1] < 245) | (
                    arr_small[..., 2] < 245)
                frac = float(mask.mean()) if mask.size else 0.0
                check("png-nonblank", frac > 0.05, f"nonwhite={frac:.3f}")
                result["metrics"]["png"] = {"width": im.width, "height": im.height,
                                            "dpi": dpi_val, "nonwhite_fraction": round(frac, 4)}
        except Exception as exc:  # noqa: BLE001
            check("png-readable", False, str(exc))
    if os.path.isfile(pdf_path):
        raw = Path(pdf_path).read_bytes()
        check("pdf-header", raw.startswith(b"%PDF"), raw[:8].decode("latin-1", "ignore"))
        check("pdf-eof", b"%%EOF" in raw[-1024:], "missing %%EOF")

    result["errors"] = [c["detail"] for c in checks if not c["ok"] and c["detail"]]
    result["ok"] = all(c["ok"] for c in checks)
    return result


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def write_error_result(out_dir, case_obj, case_id, summary, sources, diag=None):
    out_dir = fk.ensure_dir(out_dir)
    result = fk.base_result(case_obj if isinstance(case_obj, dict) else {},
                            CHALLENGE_ID, status="error", summary=summary)
    if case_id:
        result["case_id"] = case_id
    result["skill_version"] = SKILL_VERSION
    result["sources"] = [s for s in sources if s]
    if diag is not None:
        result["issues"] = diag.as_strings(diag.anomalies)
        result["uncertainty"] = diag.as_strings(diag.uncertainties)
        result["missing"] = list(diag.missing)
    val = fk.Validation()
    val.check("execution", False, summary)
    fk.finalize(result, out_dir, val, [])
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description="S03 fluorescence figure builder")
    ap.add_argument("src", nargs="?", help="input directory (or figure.json)")
    ap.add_argument("dst", nargs="?", help="output directory")
    ap.add_argument("--input", dest="input_opt", default=None)
    ap.add_argument("--out", dest="out_opt", default=None)
    args = ap.parse_args(argv)
    input_arg = args.input_opt or args.src or "/input"
    output_arg = args.out_opt or args.dst or "/app/output"
    out_dir = os.path.abspath(output_arg)
    fk.ensure_dir(out_dir)

    diag = Diagnostics()
    cases = {}
    try:
        inp = os.path.abspath(input_arg)
        if os.path.isdir(inp):
            input_dir = inp
            figure_path = find_figure_json(inp)
        else:
            figure_path = inp if os.path.isfile(inp) else None
            input_dir = os.path.dirname(inp) if figure_path else inp
        if not figure_path or not os.path.isfile(figure_path):
            return _fatal(out_dir, "figure.json not found in input directory",
                          {"case_id": os.path.basename(input_dir.rstrip("/\\")) or "unknown-case"},
                          [], diag, code="figure_json_missing")

        fig_cfg = fk.read_json(figure_path, None)
        if not isinstance(fig_cfg, dict):
            return _fatal(out_dir, "figure.json is not a JSON object",
                          {"case_id": "unknown-case"}, [figure_path], diag,
                          code="figure_json_invalid")
        case_path = find_case_json(input_dir)
        case_obj = fk.read_json(case_path, {}) if case_path else {}
        if not isinstance(case_obj, dict):
            case_obj = {}
        case_id = None
        for source in (case_obj, fig_cfg):
            v = pm.ci_get(source, "case_id", "caseId", "id")
            if isinstance(v, (str, int)) and str(v).strip():
                case_id = str(v).strip()
                break
        if not case_id:
            case_id = os.path.basename(os.path.normpath(input_dir)) or "unknown-case"

        sources = []
        if case_path:
            sources.append(fk.source_entry(case_path, "case"))
        sources.append(fk.source_entry(figure_path, "figure"))

        width_cm = pm.to_float(pm.ci_get(fig_cfg, "width_cm", "widthCm", "width"), None)
        if width_cm is None or width_cm <= 0:
            diag.anomaly("width_cm_missing", "width_cm absent/invalid; fallback 17.1 cm")
            diag.uncertainty("width_cm_default", "width_cm absent; 17.1 cm assumed")
            width_cm = 17.1
        elif min(abs(width_cm - 8.3), abs(width_cm - 17.1)) > 1e-6:
            diag.anomaly("width_cm_nonstandard",
                         f"width_cm={width_cm} not in documented 8.3/17.1; value kept")

        samples_cfg = pm.ci_get(fig_cfg, "samples", "sample_list", "rows")
        if not isinstance(samples_cfg, list) or not samples_cfg:
            return _fatal(out_dir, "figure.json has no samples list",
                          case_obj if case_obj else {"case_id": case_id},
                          sources, diag, code="samples_missing")
        if len(samples_cfg) > 4:
            diag.anomaly("samples_exceed_documented_range",
                         f"{len(samples_cfg)} samples > documented 4; layout still general")

        samples = []
        for idx, item in enumerate(samples_cfg):
            if isinstance(item, str):
                item = {"name": Path(item).stem, "file": item}
            if not isinstance(item, dict):
                diag.anomaly("sample_entry_invalid", f"samples[{idx}] is not an object")
                item = {}
            name = str(pm.ci_get(item, "name", "label", "sample", "id") or f"Sample {idx + 1}")
            file_val = pm.ci_get(item, "file", "path", "image", "filename", "src")
            if not file_val:
                diag.anomaly("sample_file_missing", f"sample {name!r} has no file entry")
                sample_path = None
            else:
                sample_path = resolve_sample_path(file_val, input_dir)
            sample = pm.load_sample(sample_path, display_name=name)
            sample["name"] = name
            sample["configured_file"] = str(file_val) if file_val else None
            sample["resolved_file"] = sample_path
            diag.add_sample(sample, idx + 1, name)
            if sample_path and os.path.isfile(sample_path):
                sources.append(fk.source_entry(sample_path, "image"))
            if sample.get("sidecar"):
                sources.append(fk.source_entry(sample["sidecar"], "metadata"))
            samples.append(sample)

        if not any(s.get("exists") for s in samples):
            return _fatal(out_dir, "no readable sample image",
                          case_obj if case_obj else {"case_id": case_id},
                          sources, diag, code="no_readable_image")

        # ---- canonical channel order: emission wavelength ascending ---------
        canon = []
        by_key = {}
        for si, sample in enumerate(samples):
            for ch in sample["channels"]:
                key = pm.norm_name(ch["name"])
                if key not in by_key:
                    rec = {"key": key, "name": ch["name"],
                           "emission_nm": ch.get("emission_nm"),
                           "first_seen": (si, ch.get("index", 0)), "by_sample": {}}
                    by_key[key] = rec
                    canon.append(rec)
                rec = by_key[key]
                if ch.get("emission_nm") is not None:
                    if rec["emission_nm"] is None:
                        rec["emission_nm"] = ch["emission_nm"]
                    elif abs(rec["emission_nm"] - ch["emission_nm"]) > 1e-6:
                        diag.anomaly(
                            "emission_wavelength_conflict",
                            f"channel {rec['name']!r} emission {rec['emission_nm']} vs "
                            f"{ch['emission_nm']} in sample {sample['name']!r}; first kept")
                rec["by_sample"][si] = ch
        if not canon:
            return _fatal(out_dir, "no channels could be determined",
                          case_obj if case_obj else {"case_id": case_id},
                          sources, diag, code="no_channels")

        def sort_key(rec):
            if rec["emission_nm"] is not None:
                return (0, float(rec["emission_nm"]), rec["first_seen"][0],
                        rec["first_seen"][1], rec["name"].lower())
            return (1, 0.0, rec["first_seen"][0], rec["first_seen"][1], rec["name"].lower())

        canon.sort(key=sort_key)
        for rec in canon:
            if rec["emission_nm"] is None:
                diag.anomaly("emission_wavelength_missing",
                             f"channel {rec['name']!r} has no EmissionWavelength; "
                             "column order falls back to metadata order")
                diag.uncertainty("merge_band_fallback_gray",
                                 f"channel {rec['name']!r} band unknown; gray-white used")
            band = pm.band_for_wavelength(rec["emission_nm"])
            rec["band"] = band
            rec["band"]["rule"] = band["rule"]

        # ---- sample matrices aligned to canonical columns -------------------
        sample_arrays = []
        panel_shapes = {}
        fallback_shape = None
        for s in samples:
            if s.get("pages"):
                fallback_shape = s["pages"][0].shape[:2]
                break
        for si, sample in enumerate(samples):
            arrays = []
            base_shape = None
            for a in sample["pages"]:
                base_shape = a.shape[:2]
                break
            if base_shape is None:
                base_shape = fallback_shape
            for rec in canon:
                ch = rec["by_sample"].get(si)
                arr = None
                if ch is not None and ch.get("page_index") is not None:
                    pi = int(ch["page_index"])
                    if 0 <= pi < len(sample["pages"]):
                        arr = sample["pages"][pi]
                if arr is None:
                    diag.anomaly("channel_missing_in_sample",
                                 f"sample {sample['name']!r} lacks channel {rec['name']!r}; "
                                 "black placeholder drawn (no fabricated pixels)")
                    diag.miss(f"sample[{sample['name']}].channel[{rec['name']}]")
                arrays.append(arr)
            sample_arrays.append(arrays)

        # ---- shared display ranges per channel ------------------------------
        ranges = []
        for k, rec in enumerate(canon):
            arrs = [sample_arrays[si][k] for si in range(len(samples))
                    if sample_arrays[si][k] is not None]
            stats = pm.display_range_stats(arrs)
            if stats is None:
                diag.anomaly("channel_has_no_pixels",
                             f"channel {rec['name']!r} has no pixels in any sample")
                lo, hi = 0, 1
                verify = {"ok": False, "reason": "no pixels"}
            else:
                lo, hi = pm.choose_display_range(stats)
                verify = pm.verify_display_range(stats, lo, hi)
                if not verify["ok"]:
                    diag.anomaly("display_range_contract_violation",
                                 f"channel {rec['name']!r} range {lo}-{hi} fails {verify}")
            ranges.append({
                "name": rec["name"], "emission_nm": rec["emission_nm"],
                "band": rec["band"], "display_min": lo, "display_max": hi,
                "stats": stats, "range_check": verify,
                "range_source": "combined 0.5-99.5 percentile (floored/ceiled)",
            })

        # ---- scale bars per sample ------------------------------------------
        bars = []
        for si, sample in enumerate(samples):
            px_um = sample.get("pixel_size_um")
            w_px = sample.get("width_px")
            if w_px is None:
                for a in sample_arrays[si]:
                    if a is not None:
                        w_px = int(a.shape[1])
                        break
            if px_um is None or w_px is None:
                bars.append(None)
                continue
            bar = pm.choose_bar(w_px, px_um)
            if bar is None:
                bars.append(None)
                diag.anomaly("scalebar_impossible",
                             f"sample {sample['name']!r}: cannot choose bar for width {w_px}, px {px_um}")
                continue
            bar.update({
                "sample": si + 1, "name": sample["name"],
                "panel": f"img-{si + 1}-1",
                "pixel_size_um": float(px_um),
                "image_width_px": int(w_px),
                "fov_um": float(w_px) * float(px_um),
            })
            conv = abs(bar["pixels"] * px_um - bar["length_um"]) <= max(
                1e-9, 1e-9 * bar["length_um"])
            conv2 = abs(bar["pixels"] / float(w_px) - bar["length_um"] /
                        (float(w_px) * float(px_um))) <= 1e-12
            bar["conversion_check"] = {
                "pixels_times_pixel_size_eq_length": bool(conv),
                "fraction_eq_length_over_fov": bool(conv2),
                "ok": bool(conv and conv2),
            }
            if not (conv and conv2 and bar["nice_length"] and
                    0.08 - 1e-9 <= bar["fraction_of_width"] <= 0.40 + 1e-9):
                diag.anomaly("scalebar_contract_violation",
                             f"sample {sample['name']!r}: {bar}")
            bars.append(bar)

        # ---- figure_info.json (exact structure) ------------------------------
        figure_info = {"samples": []}
        for si, sample in enumerate(samples):
            px_val = sample.get("pixel_size_um")
            if px_val is not None:
                px_val = round(float(px_val), 9)
            figure_info["samples"].append({
                "name": sample["name"],
                "pixel_size_um": px_val,
                "bit_depth": int(sample["bit_depth"]),
                "channels": [{
                    "name": rec["name"],
                    "display_min": ranges[k]["display_min"],
                    "display_max": ranges[k]["display_max"],
                } for k, rec in enumerate(canon)],
            })
        info_path = os.path.join(out_dir, "figure_info.json")
        fk.write_json(info_path, figure_info)

        # ---- render ----------------------------------------------------------
        try:
            render_info, panel_records, gids, paths = render_figure(
                out_dir, width_cm, samples, canon, ranges, sample_arrays,
                bars, diag)
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            return _fatal(out_dir, f"render failed: {exc}",
                          case_obj if case_obj else {"case_id": case_id},
                          sources, diag, code="render_failed")

        layout = render_info["layout"]
        # add panel rects in mm + expected gids
        expected_gids = []
        for si in range(len(samples)):
            for k in range(len(canon)):
                expected_gids.append(f"img-{si + 1}-{k + 1}")
            if layout["has_merge"]:
                expected_gids.append(f"merge-{si + 1}")
            expected_gids.append(f"name-{si + 1}")
            if bars[si] is not None:
                expected_gids.extend([f"scalebar-{si + 1}", f"scalelabel-{si + 1}"])
        for k in range(len(canon)):
            expected_gids.append(f"chlabel-{k + 1}")
        if layout["has_merge"]:
            expected_gids.append("chlabel-merge")

        # ---- internal audit ---------------------------------------------------
        audit = audit_outputs(out_dir, width_cm, samples, canon, ranges, bars,
                              panel_records, expected_gids, layout, sample_arrays)
        if not audit["ok"]:
            for err in audit["errors"]:
                diag.anomaly("internal_audit_failed", err)

        # ---- figure_report.json ----------------------------------------------
        layout_mm = {
            "figure_width_mm": round(width_cm * 10.0, 4),
            "figure_height_mm": round(layout["total_h_in"] * 25.4, 4),
            "left_margin_mm": round(layout["left_in"] * 25.4, 4),
            "right_margin_mm": round(layout["right_in"] * 25.4, 4),
            "top_margin_mm": round(layout["top_in"] * 25.4, 4),
            "bottom_margin_mm": round(layout["bottom_in"] * 25.4, 4),
            "column_width_mm": round(layout["col_w_in"] * 25.4, 4),
            "column_gap_mm": round(layout["col_gap_in"] * 25.4, 4),
            "row_gap_mm": round(layout["row_gap_in"] * 25.4, 4),
            "row_heights_mm": [round(v * 25.4, 4) for v in layout["row_heights"]],
            "panel_rects_mm": [{
                "gid": r["gid"], "sample": r["sample"], "column": r["column"],
                "kind": r["kind"], "channel": r["channel"],
                "width_px": r["width_px"], "height_px": r["height_px"],
                "x_mm": round(r["rect_in"][0] * 25.4, 4),
                "y_mm": round((layout["total_h_in"] - r["rect_in"][1] - r["rect_in"][3]) * 25.4, 4),
                "width_mm": round(r["rect_in"][2] * 25.4, 4),
                "height_mm": round(r["rect_in"][3] * 25.4, 4),
                "aspect_error": r.get("aspect_error"),
                "gray_mapping_mae": r.get("gray_mapping_mae"),
                "merge_mapping_mae": r.get("merge_mapping_mae"),
            } for r in panel_records],
        }
        report_samples = []
        for si, sample in enumerate(samples):
            bar = bars[si]
            report_samples.append({
                "index": si + 1,
                "name": sample["name"],
                "file": os.path.basename(sample.get("resolved_file") or ""),
                "resolved": bool(sample.get("exists")),
                "metadata_source": sample.get("metadata_source"),
                "sidecar": os.path.basename(sample["sidecar"]) if sample.get("sidecar") else None,
                "page_count": sample.get("page_count"),
                "width_px": sample.get("width_px"),
                "height_px": sample.get("height_px"),
                "pixel_size_um": sample.get("pixel_size_um"),
                "pixel_size_raw": sample.get("pixel_size_raw"),
                "pixel_size_unit": sample.get("pixel_size_unit"),
                "bit_depth": sample.get("bit_depth"),
                "bit_depth_source": sample.get("bit_depth_source"),
                "bit_depth_declared": sample.get("bit_depth_declared"),
                "tiff_page_channels": [
                    {"name": c["name"], "emission_nm": c.get("emission_nm"),
                     "page_index": c.get("page_index")}
                    for c in sample.get("channels") or []
                ],
                "bar": bar,
            })
        columns = []
        for k, rec in enumerate(canon):
            columns.append({
                "k": k + 1,
                "name": rec["name"],
                "emission_nm": rec["emission_nm"],
                "band": rec["band"]["band"],
                "band_rgb": list(rec["band"]["rgb"]),
                "band_rule": rec["band"]["rule"],
                "display_min": ranges[k]["display_min"],
                "display_max": ranges[k]["display_max"],
                "range_source": ranges[k]["range_source"],
                "range_check": ranges[k]["range_check"],
                "stats": ranges[k]["stats"],
            })
        report = {
            "schema": "bohr-graphics/fluorescence-figure-report@2",
            "challenge_id": CHALLENGE_ID,
            "case_id": case_id,
            "config": {
                "width_cm": width_cm,
                "width_mm": round(width_cm * 10.0, 4),
                "n_samples": len(samples),
                "n_channels": len(canon),
                "has_merge": layout["has_merge"],
                "n_columns": layout["n_cols"],
                "n_rows": layout["n_rows"],
            },
            "layout": layout_mm,
            "text_font_sizes_pt": {"chlabel": TEXT_PT, "chlabel_merge": TEXT_PT,
                                   "name": TEXT_PT, "scalelabel": TEXT_PT},
            "samples": report_samples,
            "columns": columns,
            "merge": {
                "present": layout["has_merge"],
                "rule": "channel sums use the same display ranges; "
                        "band colours from EmissionWavelength",
                "bands": [{"channel": c["name"], "emission_nm": c["emission_nm"],
                           "band": c["band"]["band"], "rgb": list(c["band"]["rgb"])}
                          for c in canon] if layout["has_merge"] else [],
            },
            "display_ranges_shared": True,
            "scale_bars": [b for b in bars if b is not None],
            "gids": expected_gids,
            "panel_records": panel_records,
            "anomalies": diag.anomalies,
            "uncertainties": diag.uncertainties,
            "missing": diag.missing,
            "validation": audit,
            "renderer": "matplotlib Agg (SVG text editable, PNG/PDF 300 dpi)",
        }
        report_path = os.path.join(out_dir, "figure_report.json")
        fk.write_json(report_path, report)

        # ---- result.json ------------------------------------------------------
        result = fk.base_result(case_obj if case_obj else {"case_id": case_id},
                                CHALLENGE_ID, status="ok", summary="")
        result["case_id"] = case_id
        result["skill_version"] = SKILL_VERSION
        contract = fk.contract_copy(case_obj) if case_obj else None
        if contract is None:
            for key in ("output_contract", "outputContract", "contract"):
                if isinstance(fig_cfg, dict) and key in fig_cfg:
                    contract = json.loads(json.dumps(fig_cfg[key]))
                    break
        result["output_contract"] = contract
        result["sources"] = [s for s in sources if s]
        result["issues"] = diag.as_strings(diag.anomalies)
        result["uncertainty"] = diag.as_strings(diag.uncertainties)
        result["missing"] = list(diag.missing)
        result["figure_summary"] = {
            "width_cm": width_cm,
            "samples": len(samples),
            "channels": [{"name": c["name"], "emission_nm": c["emission_nm"],
                          "band": c["band"]["band"],
                          "display_min": ranges[k]["display_min"],
                          "display_max": ranges[k]["display_max"]}
                         for k, c in enumerate(canon)],
            "merge": layout["has_merge"],
            "scale_bars": [{"sample": b["sample"], "length_um": b["length_um"],
                            "label": b["label"], "pixels": round(b["pixels"], 6),
                            "fraction_of_width": round(b["fraction_of_width"], 6)}
                           for b in bars if b is not None],
            "gids": expected_gids,
        }

        val = fk.Validation()
        for chk in audit["checks"]:
            val.check(chk["name"], chk["ok"], chk["detail"])
        status = "ok" if (audit["ok"] and not diag.anomalies and not diag.missing
                          and not diag.uncertainties) else "partial"
        result["status"] = status
        if status == "ok":
            result["summary"] = (
                f"Fluorescence figure: {len(samples)} sample(s), {len(canon)} channel(s)"
                f"{', merge' if layout['has_merge'] else ''}, "
                f"{sum(1 for b in bars if b)} scale bar(s), width {width_cm:g} cm.")
        else:
            result["summary"] = (
                f"Fluorescence figure built with {len(diag.anomalies)} anomaly(ies), "
                f"{len(diag.uncertainties)} uncertainty(ies), "
                f"{len(diag.missing)} missing item(s); see issues/uncertainty/missing.")
        result["evidence"] = [
            {"claim": "channel order sorted by EmissionWavelength ascending",
             "source": os.path.basename(figure_path),
             "locator": "figure_report.json:columns"},
            {"claim": "shared display ranges and scale bar conversion verified",
             "source": "figure_info.json",
             "locator": "figure_report.json:columns/scale_bars"},
            {"claim": "gid geometry, 6-8 pt text and 300 dpi outputs audited",
             "source": "figure.svg",
             "locator": "figure_report.json:validation"},
        ]
        result["change_records"] = [{
            "at": fk.timestamp(), "action": "build_fluorescence_figure",
            "version": SKILL_VERSION, "samples": len(samples),
            "channels": len(canon), "merge": layout["has_merge"],
        }]

        artifacts = [
            fk.artifact_entry(paths["svg"], "svg", "editable vector figure"),
            fk.artifact_entry(paths["pdf"], "pdf", "vector PDF figure"),
            fk.artifact_entry(paths["png"], "png", "300 dpi preview"),
            fk.artifact_entry(info_path, "json", "figure_info metadata"),
            fk.artifact_entry(report_path, "json", "layout/ranges/bars/gid audit"),
        ]
        fk.finalize(result, out_dir, val, artifacts)
        print(json.dumps({
            "status": result["status"], "samples": len(samples),
            "channels": len(canon), "merge": layout["has_merge"],
            "scale_bars": sum(1 for b in bars if b),
            "issues": len(diag.anomalies), "uncertainty": len(diag.uncertainties),
            "missing": len(diag.missing), "validation_ok": val.ok,
        }, ensure_ascii=False))
        return 0
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        try:
            return _fatal(out_dir, f"unhandled error: {exc}",
                          cases if isinstance(cases, dict) else {},
                          [], diag, code="unhandled_error")
        except Exception:  # noqa: BLE001
            print("ERROR:", exc)
            return 1


def _fatal(out_dir, summary, case_obj, sources, diag, code="fatal"):
    diag.anomaly(code, summary)
    result = write_error_result(out_dir, case_obj, case_obj.get("case_id")
                                if isinstance(case_obj, dict) else None,
                                summary, sources, diag)
    print(json.dumps({"status": "error", "summary": summary}, ensure_ascii=False))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
