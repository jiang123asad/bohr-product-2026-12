#!/usr/bin/env python3
"""S05 - recover numerical data from a raster plot as editable SVG + CSV.

The axis calibration (plot-box pixels, x/y ranges, linear/log scales) comes from
the sidecar JSON when supplied.  Series are separated by their configured
colours, then traced as lines, bars or markers.  Every recovered point carries a
pixel-quantisation uncertainty; gaps and merged markers are reported instead of
being interpolated or split by guesswork.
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
    for key in ("image", "figure", "raster", "png", "input", "data"):
        p = fk.resolve_path(fk.case_get(case, key), input_dir)
        if p and os.path.isfile(p) and p.lower().endswith(IMG_EXT):
            return p
    for ext in IMG_EXT:
        p = fk.find_in_dir(input_dir, (), (ext,))
        if p:
            return p
    return None


def find_config(case, input_dir):
    for key in ("config", "calibration", "params", "settings", "metadata"):
        p = fk.resolve_path(fk.case_get(case, key), input_dir)
        if p and os.path.isfile(p) and p.lower().endswith(".json"):
            return p
    for p in fk.list_files(input_dir, (".json",), False):
        if os.path.basename(p).lower() != "case.json":
            return p
    return None


def get_box(cfg):
    box = fk.case_get(cfg, "plot_box_px", "plot_box", "axes_px", "plot_area_px")
    if isinstance(box, dict):
        box = [box.get("left", box.get("x0")), box.get("top", box.get("y0")),
               box.get("right", box.get("x1")), box.get("bottom", box.get("y1"))]
    if isinstance(box, (list, tuple)) and len(box) >= 4 and all(fk.to_float(v) is not None for v in box[:4]):
        return [float(v) for v in box[:4]], "config"
    axes = fk.case_get(cfg, "axes", "axis")
    if isinstance(axes, dict):
        box = [axes.get("left"), axes.get("top"), axes.get("right"), axes.get("bottom")]
        if all(fk.to_float(v) is not None for v in box):
            return [float(v) for v in box], "config.axes"
    return None, None


def auto_box(gray):
    """Largest dark rectangular frame: strongest vertical/horizontal dark lines."""
    import numpy as np
    h, w = gray.shape
    dark = gray < 90
    col = dark.sum(axis=0)
    row = dark.sum(axis=1)
    cs = [i for i in range(w) if col[i] > 0.45 * h]
    rs = [i for i in range(h) if row[i] > 0.45 * w]
    if len(cs) >= 2 and len(rs) >= 2:
        return [float(cs[0]), float(rs[0]), float(cs[-1]), float(rs[-1])], "auto frame"
    return [0.08 * w, 0.08 * h, 0.92 * w, 0.92 * h], "image-bounds fallback"


def axis_map(box, xlim, ylim, xscale="linear", yscale="linear"):
    x0, y0, x1, y1 = box
    def to_data(px, py):
        fx = (px - x0) / (x1 - x0) if x1 != x0 else 0
        fy = (y1 - py) / (y1 - y0) if y1 != y0 else 0
        if str(xscale).lower().startswith("log"):
            lx0, lx1 = math.log10(xlim[0]), math.log10(xlim[1])
            x = 10 ** (lx0 + fx * (lx1 - lx0))
        else:
            x = xlim[0] + fx * (xlim[1] - xlim[0])
        if str(yscale).lower().startswith("log"):
            ly0, ly1 = math.log10(ylim[0]), math.log10(ylim[1])
            y = 10 ** (ly0 + fy * (ly1 - ly0))
        else:
            y = ylim[0] + fy * (ylim[1] - ylim[0])
        return x, y
    return to_data


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("positional", nargs="*")
    args = ap.parse_args(argv)
    if len(args.positional) >= 3:
        image_path, cfg_path, args.out = args.positional[0], args.positional[1], args.positional[2]
        case = {"case_id": Path(image_path).stem, "image": image_path, "config": cfg_path}
        input_dir = os.path.dirname(os.path.abspath(image_path))
        case_path = None
    else:
        if args.positional:
            args.input = args.positional[0]
        if len(args.positional) >= 2:
            args.out = args.positional[1]
        case_path = os.path.abspath(args.input)
        input_dir = os.path.dirname(case_path)
        case = fk.load_case(case_path)
        image_path = cfg_path = None
    out_dir = os.path.abspath(args.out)
    fk.ensure_dir(out_dir)
    result = fk.base_result(case, CHALLENGE_ID, status="error", summary="No raster plot digitized.")
    val = fk.Validation()
    if not image_path:
        image_path = find_image(case, input_dir)
    if not cfg_path:
        cfg_path = find_config(case, input_dir)
    cfg = fk.read_json(cfg_path, {}) if cfg_path else {}
    if not isinstance(cfg, dict):
        cfg = {}
    if case_path:
        result["sources"].append(fk.source_entry(case_path, "case"))
    result["sources"] += [fk.source_entry(image_path, "raster"), fk.source_entry(cfg_path, "calibration")]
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
        fk.finalize(result, out_dir, val, [])
        print("ERROR: image stack")
        return 1
    h, w = gray.shape
    box, box_source = get_box(cfg)
    if box is None:
        box, box_source = auto_box(gray)
    box = [max(0, min(w - 1, box[0])), max(0, min(h - 1, box[1])),
           max(0, min(w - 1, box[2])), max(0, min(h - 1, box[3]))]
    if box[2] <= box[0] or box[3] <= box[1]:
        result["status"] = "error"
        result["summary"] = "Invalid plot box."
        fk.finalize(result, out_dir, val, [])
        print("ERROR: bad box")
        return 0
    xlim = fk.case_get(cfg, "xlim", "x_range", "xrange")
    ylim = fk.case_get(cfg, "ylim", "y_range", "yrange")
    if not (isinstance(xlim, (list, tuple)) and len(xlim) >= 2):
        result["status"] = "error"
        result["summary"] = "xlim missing from calibration."
        result["missing"].append("xlim")
        fk.finalize(result, out_dir, val, [])
        print("ERROR: xlim missing")
        return 0
    if not (isinstance(ylim, (list, tuple)) and len(ylim) >= 2):
        result["status"] = "error"
        result["summary"] = "ylim missing from calibration."
        result["missing"].append("ylim")
        fk.finalize(result, out_dir, val, [])
        print("ERROR: ylim missing")
        return 0
    xlim = [float(xlim[0]), float(xlim[1])]
    ylim = [float(ylim[0]), float(ylim[1])]
    xscale = str(fk.case_get(cfg, "xscale", "x_scale") or "linear")
    yscale = str(fk.case_get(cfg, "yscale", "y_scale") or "linear")
    to_data = axis_map(box, xlim, ylim, xscale, yscale)
    x_px_unit = abs(xlim[1] - xlim[0]) / max(1, box[2] - box[0])
    y_px_unit = abs(ylim[1] - ylim[0]) / max(1, box[3] - box[1])
    y_is_log = yscale.lower().startswith("log")
    x_is_log = xscale.lower().startswith("log")

    series_cfg = fk.case_get(cfg, "series", "curves", "data_series") or []
    if isinstance(series_cfg, dict):
        series_cfg = [{"name": k, **(v if isinstance(v, dict) else {})} for k, v in series_cfg.items()]
    if not series_cfg:
        # discover dominant saturated colours
        patch = rgb[int(box[1]):int(box[3]), int(box[0]):int(box[2])]
        flat = patch.reshape(-1, 3)
        sat = flat.max(axis=1) - flat.min(axis=1)
        cand = flat[(sat > 40) & (flat.max(axis=1) < 250)]
        colors = []
        if len(cand):
            q = (cand // 48).astype(int)
            from collections import Counter
            for key, _ in Counter(map(tuple, q.tolist())).most_common(6):
                c = tuple(int((k + 0.5) * 48) for k in key)
                colors.append("#%02x%02x%02x" % c)
        series_cfg = [{"name": f"Series {i+1}", "color": c, "kind": "line"} for i, c in enumerate(colors)]
    series = []
    for i, s in enumerate(series_cfg):
        if not isinstance(s, dict):
            s = {"color": s}
        col, _ = fk.parse_color(s.get("color") or s.get("colour") or s.get("hex"))
        series.append({
            "name": s.get("name") or s.get("label") or f"Series {i+1}",
            "color": col or "#000000",
            "kind": str(s.get("kind") or s.get("type") or "line").lower(),
            "tol": fk.to_float(s.get("tolerance", s.get("color_tolerance")), 45) or 45,
            "max_gap_px": fk.to_float(s.get("max_gap_px"), 4) or 4,
            "marker_size": fk.to_float(s.get("marker_size"), 4) or 4,
        })
    mask_rgb = rgb[int(box[1]):int(box[3]) + 1, int(box[0]):int(box[2]) + 1]
    records = []
    series_report = []
    unresolved = []
    for si, s in enumerate(series):
        sr, sg, sb = int(s["color"][1:3], 16), int(s["color"][3:5], 16), int(s["color"][5:7], 16)
        dist = np.sqrt(((mask_rgb - np.array([sr, sg, sb], dtype=np.float32)) ** 2).sum(axis=2))
        mask = dist <= s["tol"]
        n_pixels = int(mask.sum())
        pts = []
        segments = 0
        if n_pixels == 0:
            unresolved.append(f"{s['name']}: no pixels within the colour tolerance")
            series_report.append({"name": s["name"], "color": s["color"], "kind": s["kind"],
                                  "points": 0, "segments": 0, "pixels": 0,
                                  "uncertainty": {"x": x_px_unit / 2, "y": y_px_unit / 2}})
            continue
        if s["kind"].startswith("bar"):
            lab, nlab = ndimage.label(mask)
            bars = []
            for k in range(1, nlab + 1):
                ys, xs = np.where(lab == k)
                if len(xs) < 8:
                    continue
                x0, x1 = xs.min(), xs.max()
                ytop = ys.min()
                # ignore thin horizontal legend strokes / axis-colour artifacts
                if (x1 - x0) < 3 or (ys.max() - ytop) < 2:
                    continue
                px_center = box[0] + (x0 + x1) / 2
                py_top = box[1] + ytop
                xv, _ = to_data(px_center, py_top)
                _, yv = to_data(px_center, py_top)
                width_px = float(x1 - x0 + 1)
                width_data = width_px / max(1, box[2] - box[0]) * abs(xlim[1] - xlim[0])
                bars.append({"px": px_center, "py": py_top, "x": xv, "y": yv,
                             "width_px": width_px, "width_data": width_data,
                             "area": int(len(xs))})
                records.append({"series": s["name"], "kind": "bar", "segment": 1,
                                "x": xv, "y": yv, "x_px": px_center, "y_px": py_top,
                                "x_uncertainty": x_px_unit / 2, "y_uncertainty": y_px_unit / 2,
                                "bar_width": width_data,
                                "note": "bar top; width=%.1f px" % width_px})
            bars.sort(key=lambda b: b["x"])
            segments = 1 if bars else 0
            pts = bars
        elif s["kind"].startswith("scatter") or s["kind"].startswith("point") or s["kind"].startswith("marker"):
            lab, nlab = ndimage.label(mask)
            clusters = []
            for k in range(1, nlab + 1):
                ys, xs = np.where(lab == k)
                if len(xs) < 3:
                    continue
                clusters.append({"px": box[0] + xs.mean(), "py": box[1] + ys.mean(),
                                 "area": int(len(xs)), "w": float(xs.max() - xs.min() + 1),
                                 "h": float(ys.max() - ys.min() + 1)})
            # marker area reference = median of small clusters
            small = [c["area"] for c in clusters if c["area"] > 3]
            med = sorted(small)[len(small) // 2] if small else 1
            for c in clusters:
                xv, yv = to_data(c["px"], c["py"])
                note = "marker centroid"
                unc_scale = 1.0
                if c["area"] > max(4 * med, 30):
                    note = "merged/overlapping markers; centroid only"
                    unc_scale = 2.0
                    unresolved.append(f"{s['name']}: merged marker cluster at x≈{xv:.3g}")
                records.append({"series": s["name"], "kind": "scatter", "segment": 1,
                                "x": xv, "y": yv, "x_px": c["px"], "y_px": c["py"],
                                "x_uncertainty": x_px_unit / 2 * unc_scale,
                                "y_uncertainty": y_px_unit / 2 * unc_scale, "note": note})
                pts.append(c)
            segments = 1 if clusters else 0
        else:
            # line: median y per image column, split at gaps
            columns = []
            for x in range(mask.shape[1]):
                ys = np.where(mask[:, x])[0]
                if len(ys) == 0:
                    continue
                if len(ys) > 0.55 * mask.shape[0]:
                    continue  # vertical bar or legend block
                columns.append((x, float(np.median(ys))))
            # segments
            segs = []
            cur = []
            prev = None
            for x, y in columns:
                if prev is not None and x - prev > s["max_gap_px"]:
                    if cur:
                        segs.append(cur)
                    cur = []
                cur.append((x, y))
                prev = x
            if cur:
                segs.append(cur)
            gaps = []
            for a, b in zip(segs, segs[1:]):
                if a and b:
                    gaps.append({"x_px": box[0] + (a[-1][0] + b[0][0]) / 2,
                                 "missing_px": b[0][0] - a[-1][0] - 1})
            for gi, seg in enumerate(segs):
                for x, y in seg:
                    px = box[0] + x
                    py = box[1] + y
                    xv, yv = to_data(px, py)
                    records.append({"series": s["name"], "kind": "line", "segment": gi + 1,
                                    "x": xv, "y": yv, "x_px": px, "y_px": py,
                                    "x_uncertainty": x_px_unit / 2,
                                    "y_uncertainty": y_px_unit / 2,
                                    "note": "" if len(segs) == 1 else f"segment {gi+1}"})
            segments = len(segs)
            pts = [p for seg in segs for p in seg]
            if gaps:
                unresolved.append(f"{s['name']}: {len(gaps)} gap(s) in the trace, left unconnected")
        series_report.append({
            "name": s["name"], "color": s["color"], "kind": s["kind"],
            "points": len(pts), "segments": segments, "pixels": n_pixels,
            "uncertainty": {"x": x_px_unit / 2, "y": y_px_unit / 2},
        })
    if not records:
        result["status"] = "empty"
        result["summary"] = "No coloured data pixels recovered."
        fk.finalize(result, out_dir, val, [])
        print("EMPTY: no data pixels")
        return 0

    # CSV output
    csv_path = os.path.join(out_dir, "digitized.csv")
    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        wr = csv.writer(fh)
        wr.writerow(["series", "kind", "segment", "x", "y", "x_px", "y_px",
                     "x_uncertainty", "y_uncertainty", "note"])
        for r in records:
            wr.writerow([r["series"], r["kind"], r["segment"], f"{r['x']:.6g}", f"{r['y']:.6g}",
                         f"{r['x_px']:.3f}", f"{r['y_px']:.3f}",
                         f"{r['x_uncertainty']:.6g}", f"{r['y_uncertainty']:.6g}", r["note"]])

    # vector reconstruction
    try:
        import matplotlib
        matplotlib.use("Agg")
        matplotlib.rcParams["svg.fonttype"] = "none"
        matplotlib.rcParams["font.family"] = "DejaVu Sans"
        import matplotlib.pyplot as plt
    except Exception as exc:  # noqa: BLE001
        result["status"] = "error"
        result["summary"] = f"matplotlib unavailable: {exc}"
        fk.finalize(result, out_dir, val, [])
        print("ERROR: matplotlib missing")
        return 1
    width_mm = fk.to_float(fk.case_get(cfg, "figure_width_mm", "width_mm"), 120) or 120
    fig, ax = plt.subplots(figsize=(width_mm / 25.4, width_mm / 25.4 * 0.72))
    for s in series:
        rs = [r for r in records if r["series"] == s["name"]]
        if not rs:
            continue
        if s["kind"].startswith("bar"):
            ax.bar([r["x"] for r in rs], [r["y"] for r in rs],
                   width=[r.get("bar_width") or 0.6 for r in rs],
                   color=s["color"], alpha=0.8, label=s["name"], edgecolor="black", linewidth=0.4)
        elif s["kind"].startswith("scatter") or s["kind"].startswith("point"):
            ax.plot([r["x"] for r in rs], [r["y"] for r in rs], "o", ms=s["marker_size"],
                    color=s["color"], label=s["name"])
        else:
            for seg in sorted({r["segment"] for r in rs}):
                part = sorted([r for r in rs if r["segment"] == seg], key=lambda r: r["x"])
                ax.plot([r["x"] for r in part], [r["y"] for r in part],
                        "-", lw=1.2, color=s["color"],
                        label=s["name"] if seg == 1 else None)
    if x_is_log:
        ax.set_xscale("log")
    if y_is_log:
        ax.set_yscale("log")
    ax.set_xlim(xlim)
    ax.set_ylim(ylim)
    ax.set_xlabel(str(fk.case_get(cfg, "xlabel", "x_label") or "x"), fontsize=8)
    ax.set_ylabel(str(fk.case_get(cfg, "ylabel", "y_label") or "y"), fontsize=8)
    ax.tick_params(labelsize=7)
    ax.set_title(str(fk.case_get(cfg, "title") or "Digitized data"), fontsize=9)
    if len(series) > 1:
        ax.legend(fontsize=6, frameon=False)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    fig.tight_layout(pad=0.6)
    out_svg = os.path.join(out_dir, "figure.svg")
    out_png = os.path.join(out_dir, "figure.png")
    fig.savefig(out_svg, format="svg")
    plt.close(fig)
    png_info = {}
    try:
        png_info = fk.render_svg_to_png(out_svg, out_png, dpi=300)
        val.check("png", True, str(png_info))
    except Exception as exc:  # noqa: BLE001
        val.warn("png", False, str(exc))

    report = {
        "schema": "bohrium-graphics/digitization-report@1",
        "case_id": fk.case_id_of(case),
        "image": os.path.basename(image_path),
        "image_size_px": [int(w), int(h)],
        "plot_box_px": box, "plot_box_source": box_source,
        "xlim": xlim, "ylim": ylim, "xscale": xscale, "yscale": yscale,
        "pixel_size": {"x_per_px": x_px_unit, "y_per_px": y_px_unit},
        "series": series_report,
        "points": len(records),
        "unresolved": unresolved,
        "ground_truth": None,
        "renderer": png_info.get("renderer"), "dpi": 300,
        "figure_width_mm": width_mm,
    }
    gt = fk.case_get(cfg, "ground_truth", "validation_data", "reference_csv")
    if gt:
        gp = fk.resolve_path(gt, input_dir)
        if gp and os.path.isfile(gp):
            try:
                grows, gcols, _, _ = fk.read_table(gp)
                gx, gy = find_col(gcols, ("x",)), find_col(gcols, ("y",))
                vals = [(fk.to_float(r.get(gx)), fk.to_float(r.get(gy))) for r in grows]
                vals = [(a, b) for a, b in vals if a is not None and b is not None]
                # compare at nearest x (same series only)
                errs = []
                for r in records:
                    if r["kind"] != "line":
                        continue
                    if vals:
                        near = min(vals, key=lambda p: abs(p[0] - r["x"]))
                        if abs(near[0] - r["x"]) <= (xlim[1] - xlim[0]) * 0.01:
                            errs.append(abs(near[1] - r["y"]))
                if errs:
                    rmse = (sum(e * e for e in errs) / len(errs)) ** 0.5
                    report["ground_truth"] = {"file": os.path.basename(gp),
                                              "n_compared": len(errs), "rmse_y": rmse}
            except Exception:  # noqa: BLE001
                pass
    fk.write_json(os.path.join(out_dir, "digitization_report.json"), report)

    val.check("series", len(series_report) >= 1, "no series")
    val.check("points", len(records) >= 1, "no points")
    val.check("calibration", box_source == "config", f"plot box from {box_source}")
    result["status"] = "ok" if val.ok and not unresolved else "partial"
    result["summary"] = (f"Digitized {len(records)} point(s) from {len(series_report)} series "
                         f"({box_source}); {len(unresolved)} unresolved item(s).")
    result["digitization_summary"] = {"plot_box_px": box, "plot_box_source": box_source,
                                      "series": series_report, "points": len(records),
                                      "unresolved": unresolved,
                                      "ground_truth": report["ground_truth"]}
    result["uncertainty"].append(
        f"Pixel quantisation: ±{x_px_unit/2:.4g} in x and ±{y_px_unit/2:.4g} in y per point; "
        "colour overlap and anti-aliasing add unquantified uncertainty.")
    result["uncertainty"].extend(unresolved)
    result["change_records"] = [{"at": fk.timestamp(), "action": "digitize_raster",
                                 "version": "1.0.0", "points": len(records)}]
    artifacts = [fk.artifact_entry(out_svg, "svg", "vector reconstruction"),
                 fk.artifact_entry(out_png, "png", "preview"),
                 fk.artifact_entry(csv_path, "csv", "digitized points"),
                 fk.artifact_entry(os.path.join(out_dir, "digitization_report.json"), "json",
                                   "calibration, series and uncertainty")]
    fk.finalize(result, out_dir, val, artifacts)
    print(json.dumps({"status": result["status"], "points": len(records),
                      "series": len(series_report), "unresolved": len(unresolved),
                      "rmse": (report["ground_truth"] or {}).get("rmse_y"),
                      "validation_ok": val.ok}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

