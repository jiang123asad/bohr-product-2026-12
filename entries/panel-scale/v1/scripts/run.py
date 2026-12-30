#!/usr/bin/env python3
"""S03 - fluorescence multi-panel figure with consistent display settings.

Reads a (multi-page) TIFF stack or a panel directory plus a JSON/OME metadata
sidecar, builds one shared display range per channel across all panels, applies
the channel LUTs, and adds vector panel labels and physical scale bars.

If the pixel size is absent no scale bar is invented; if a LUT is invalid it
falls back to greyscale and is reported.  The rendered preview is re-exported
from the final SVG, so labels and bars cannot drift between SVG and PNG.
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import math
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import figurekit as fk  # noqa: E402

CHALLENGE_ID = "challenge-b4718418"
IMG_EXT = (".tif", ".tiff", ".png", ".jpg", ".jpeg", ".bmp")


def find_meta(case, input_dir):
    for key in ("metadata", "meta", "sidecar", "config", "channels", "image_metadata"):
        p = fk.resolve_path(fk.case_get(case, key), input_dir)
        if p and os.path.isfile(p) and p.lower().endswith(".json"):
            return p
    for p in fk.list_files(input_dir, (".json",), False):
        if os.path.basename(p).lower() not in ("case.json",):
            return p
    return None


def find_image(case, input_dir):
    for key in ("image", "image_path", "stack", "tiff", "input", "data"):
        p = fk.resolve_path(fk.case_get(case, key), input_dir)
        if p and (os.path.isdir(p) or (os.path.isfile(p) and p.lower().endswith(IMG_EXT))):
            return p
    for ext in IMG_EXT:
        p = fk.find_in_dir(input_dir, (), (ext,))
        if p:
            return p
    return None


def ome_metadata(path):
    """Extract channel names/colours and pixel size from OME-XML in a TIFF tag."""
    try:
        from PIL import Image
    except Exception:  # noqa: BLE001
        return {}
    try:
        im = Image.open(path)
        desc = im.tag_v2.get(270) if hasattr(im, "tag_v2") else None
        if not desc:
            return {}
        root = ET.fromstring(desc if isinstance(desc, str) else desc.decode("utf-8", "ignore"))
        pixels = next((e for e in root.iter() if fk.local_name(e.tag) == "Pixels"), None)
        if pixels is None:
            return {}
        out = {}
        px = fk.to_float(pixels.get("PhysicalSizeX"))
        if px:
            unit = str(pixels.get("PhysicalSizeXUnit", "µm")).lower()
            if unit in ("nm",):
                px /= 1000.0
            elif unit in ("mm",):
                px *= 1000.0
            out["pixel_size_um"] = px
            out["pixel_size_unit"] = "µm"
        chans = []
        for ch in pixels:
            if fk.local_name(ch.tag) != "Channel":
                continue
            color = ch.get("Color")
            hexcol = None
            if color:
                try:
                    c = int(color)
                    hexcol = "#%06x" % (c & 0xFFFFFF)
                except ValueError:
                    hexcol = None
            chans.append({"name": ch.get("Name") or ch.get("ID") or f"Channel {len(chans)+1}",
                          "color": hexcol})
        if chans:
            out["channels"] = chans
        return out
    except Exception:  # noqa: BLE001
        return {}


def normalise_meta(meta):
    if not isinstance(meta, dict):
        meta = {}
    chans = []
    raw = meta.get("channels") or meta.get("channel") or []
    if isinstance(raw, dict):
        raw = [{"name": k, **(v if isinstance(v, dict) else {})} for k, v in raw.items()]
    for i, c in enumerate(raw if isinstance(raw, list) else []):
        if not isinstance(c, dict):
            c = {"name": str(c)}
        rng = c.get("display_range") or c.get("range") or c.get("contrast")
        if isinstance(rng, dict):
            rng = [rng.get("min"), rng.get("max")]
        lo = fk.to_float(c.get("display_min", c.get("min")))
        hi = fk.to_float(c.get("display_max", c.get("max")))
        if isinstance(rng, list) and len(rng) >= 2:
            lo = fk.to_float(rng[0], lo)
            hi = fk.to_float(rng[1], hi)
        chans.append({
            "name": c.get("name") or c.get("channel_name") or c.get("label") or f"Channel {i+1}",
            "color": c.get("color") or c.get("colour") or c.get("lut") or c.get("hex") or "#ffffff",
            "display_min": lo, "display_max": hi,
            "gamma": fk.to_float(c.get("gamma"), 1.0) or 1.0,
            "raw": c,
        })
    panels_meta = meta.get("panels") or meta.get("fields") or meta.get("images") or []
    labels = meta.get("panel_labels") or meta.get("labels") or []
    if isinstance(panels_meta, dict):
        panels_meta = [{"file": k, **(v if isinstance(v, dict) else {})}
                       for k, v in panels_meta.items()]
    return {
        "channels": chans,
        "panels": panels_meta if isinstance(panels_meta, list) else [],
        "panel_labels": labels if isinstance(labels, list) else [],
        "pixel_size_um": fk.to_float(meta.get("pixel_size_um", meta.get("pixel_size",
                                        meta.get("physical_size_x", meta.get("pixel_size_um_per_px"))))),
        "scale_bar_um": fk.to_float(meta.get("scale_bar_um", meta.get("scalebar_um",
                                     meta.get("scale_bar_length_um")))),
        "figure_width_mm": fk.to_float(meta.get("figure_width_mm", meta.get("width_mm")), 180) or 180,
        "dpi": int(fk.to_float(meta.get("dpi", meta.get("export_dpi")), 300) or 300),
        "layout": str(meta.get("layout") or "").lower(),
        "raw": meta,
    }


def load_frames(path):
    from PIL import Image
    import numpy as np
    im = Image.open(path)
    n = int(getattr(im, "n_frames", 1) or 1)
    frames = []
    for i in range(n):
        im.seek(i)
        arr = np.asarray(im, dtype=np.float32)
        if arr.ndim == 3 and arr.shape[2] == 4:
            arr = arr[:, :, :3]
        frames.append(arr)
    return frames


def is_rgb(arr):
    return arr.ndim == 3 and arr.shape[2] in (3, 4)


def find_panels(case, input_dir, meta, image_path):
    """Return list of panels; each panel has frames (channels) or an RGB array."""
    from PIL import Image
    import numpy as np
    panels = []
    meta_panels = meta.get("panels") or []
    if meta_panels:
        for i, p in enumerate(meta_panels):
            if isinstance(p, str):
                p = {"file": p}
            f = p.get("file") or p.get("path") or p.get("image")
            fp = fk.resolve_path(f, input_dir)
            if not fp or not os.path.isfile(fp):
                continue
            frames = load_frames(fp)
            panels.append({"file": fp, "label": p.get("label") or f"({chr(97+i)})",
                           "frames": frames, "meta": p})
        if panels:
            return panels
    if image_path and os.path.isdir(image_path):
        files = sorted([p for p in fk.list_files(image_path, IMG_EXT, False)])
        for i, fp in enumerate(files):
            panels.append({"file": fp, "label": f"({chr(97+i)})", "frames": load_frames(fp), "meta": {}})
        return panels
    if not image_path:
        return []
    frames = load_frames(image_path)
    n = len(frames)
    nch = len(meta["channels"])
    layout = meta.get("layout")
    if n > 1 and layout == "panels":
        return [{"file": image_path, "label": f"({chr(97+i)})", "frames": [fr], "meta": {}}
                for i, fr in enumerate(frames)]
    if n > 1 and nch and n == nch and layout != "panels":
        return [{"file": image_path, "label": "(a)", "frames": frames, "meta": {}}]
    if n > 1 and nch and n != nch:
        # ambiguous stack: treat as panels only when explicitly requested; otherwise channels
        return [{"file": image_path, "label": "(a)", "frames": frames, "meta": {}}]
    return [{"file": image_path, "label": "(a)", "frames": frames, "meta": {}}]


def choose_bar_um(width_px, pixel_size_um, requested):
    if requested and requested > 0:
        return requested
    target = width_px * pixel_size_um * 0.2
    if target <= 0:
        return None
    exp = 10 ** math.floor(math.log10(target))
    for m in (1, 2, 5, 10):
        if m * exp >= target * 0.65:
            return m * exp
    return 10 * exp


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("positional", nargs="*")
    args = ap.parse_args(argv)
    if len(args.positional) >= 3:
        image_path, meta_path, args.out = args.positional[0], args.positional[1], args.positional[2]
        case = {"case_id": Path(image_path).stem, "image": image_path, "metadata": meta_path}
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
        image_path = meta_path = None
    out_dir = os.path.abspath(args.out)
    fk.ensure_dir(out_dir)
    result = fk.base_result(case, CHALLENGE_ID, status="error",
                            summary="No fluorescence image processed.")
    val = fk.Validation()
    if not image_path:
        image_path = find_image(case, input_dir)
    if not meta_path:
        meta_path = find_meta(case, input_dir)
    meta = fk.read_json(meta_path, {}) if meta_path else {}
    if not isinstance(meta, dict):
        meta = {}
    if image_path and os.path.isfile(image_path) and image_path.lower().endswith((".tif", ".tiff")):
        ome = ome_metadata(image_path)
        for k, v in ome.items():
            meta.setdefault(k, v)
    nm = normalise_meta(meta)
    if case_path:
        result["sources"].append(fk.source_entry(case_path, "case"))
    result["sources"] += [fk.source_entry(image_path, "image"), fk.source_entry(meta_path, "metadata")]
    if not image_path:
        result["status"] = "empty"
        result["summary"] = "No TIFF/PNG image or panel directory found."
        result["missing"].append("image")
        fk.finalize(result, out_dir, val, [])
        print("EMPTY: no image")
        return 0
    try:
        panels = find_panels(case, input_dir, nm, image_path)
    except Exception as exc:  # noqa: BLE001
        result["status"] = "error"
        result["summary"] = f"Image unreadable: {exc}"
        fk.finalize(result, out_dir, val, [])
        print("ERROR: image unreadable")
        return 1
    if not panels:
        result["status"] = "empty"
        result["summary"] = "No panels could be loaded."
        fk.finalize(result, out_dir, val, [])
        print("EMPTY: no panels")
        return 0
    import numpy as np

    # decide channel count and shared ranges
    channels = nm["channels"]
    rgb_panels = [is_rgb(p["frames"][0]) for p in panels if p["frames"]]
    if not channels:
        if all(rgb_panels):
            channels = [{"name": "RGB", "color": "#ffffff", "display_min": None,
                         "display_max": None, "gamma": 1.0, "raw": {}}]
        else:
            nch = max(len(p["frames"]) for p in panels)
            defaults = ["#00bfff", "#00ff80", "#ff4d4d", "#ffd24d", "#c77dff"]
            channels = [{"name": f"Channel {i+1}", "color": defaults[i % len(defaults)],
                         "display_min": None, "display_max": None, "gamma": 1.0, "raw": {}}
                        for i in range(nch)]
    nch = len(channels)
    all_rgb = bool(panels) and all(is_rgb(p["frames"][0]) for p in panels if p["frames"])
    ranges = []
    for ci in range(nch):
        lo_meta = channels[ci].get("display_min")
        hi_meta = channels[ci].get("display_max")
        if lo_meta is not None and hi_meta is not None and hi_meta > lo_meta:
            ranges.append((float(lo_meta), float(hi_meta), "metadata"))
            continue
        vals = []
        for p in panels:
            if ci < len(p["frames"]) and not is_rgb(p["frames"][ci]):
                arr = p["frames"][ci]
                step = max(1, arr.size // 200000)
                vals.append(arr.ravel()[::step])
        if not vals:
            ranges.append((0.0, 255.0, "rgb input") if all_rgb else (0.0, 1.0, "fallback"))
            continue
        v = np.concatenate(vals)
        lo, hi = np.percentile(v, [0.5, 99.5])
        if hi <= lo:
            lo, hi = float(v.min()), float(v.max())
        if hi <= lo:
            hi = lo + 1
        ranges.append((float(lo), float(hi), "percentile 0.5-99.5 across panels"))
    # report per-panel display overrides that would break consistency
    conflicts = []
    for pi, p in enumerate(panels):
        pm = p.get("meta") or {}
        pr = pm.get("display_ranges") or pm.get("channel_ranges") or {}
        for ci, r in enumerate(pr if isinstance(pr, list) else []):
            if ci < nch and isinstance(r, (list, tuple)) and len(r) >= 2:
                if (fk.to_float(r[0]), fk.to_float(r[1])) != ranges[ci][:2]:
                    conflicts.append({"panel": pi, "channel": ci,
                                      "panel_range": list(r), "shared_range": list(ranges[ci][:2])})
    luts = []
    invalid_luts = []
    for ci, c in enumerate(channels):
        col, _ = fk.parse_color(c.get("color"))
        if not col:
            invalid_luts.append({"channel": ci, "requested": c.get("color")})
            col = "#ffffff"
        luts.append(col)

    # compose RGB arrays with the shared ranges
    def compose(p):
        frames = p["frames"]
        if frames and is_rgb(frames[0]):
            arr = frames[0]
            if arr.dtype != np.uint8:
                arr = np.clip(arr, 0, 255).astype(np.uint8)
            return arr
        h, w = frames[0].shape[:2]
        out = np.zeros((h, w, 3), dtype=np.float32)
        for ci in range(min(nch, len(frames))):
            arr = frames[ci]
            lo, hi, _ = ranges[ci]
            x = (arr.astype(np.float32) - lo) / (hi - lo) if hi > lo else arr * 0
            x = np.clip(x, 0, 1) ** (channels[ci].get("gamma") or 1.0)
            rgb = np.array([int(luts[ci][1:3], 16), int(luts[ci][3:5], 16),
                            int(luts[ci][5:7], 16)], dtype=np.float32) / 255.0
            out += x[..., None] * rgb
        return (np.clip(out, 0, 1) * 255).astype(np.uint8)

    try:
        import matplotlib
        matplotlib.use("Agg")
        matplotlib.rcParams["svg.fonttype"] = "none"
        matplotlib.rcParams["font.family"] = "DejaVu Sans"
        import matplotlib.pyplot as plt
        from matplotlib.patches import Rectangle
    except Exception as exc:  # noqa: BLE001
        result["status"] = "error"
        result["summary"] = f"matplotlib unavailable: {exc}"
        fk.finalize(result, out_dir, val, [])
        print("ERROR: matplotlib missing")
        return 1

    n = len(panels)
    cols = int(math.ceil(math.sqrt(n)))
    rows = int(math.ceil(n / cols))
    width_mm = nm["figure_width_mm"]
    width_in = width_mm / 25.4
    # panel aspect from the first panel
    h0, w0 = panels[0]["frames"][0].shape[:2]
    panel_w = width_in / cols
    panel_h = panel_w * h0 / w0
    fig, axes = plt.subplots(rows, cols, figsize=(width_in, panel_h * rows + 0.08),
                             squeeze=False)
    for ax in axes.ravel():
        ax.axis("off")
    bar_records = []
    panel_records = []
    for i, p in enumerate(panels):
        ax = axes[i // cols][i % cols]
        rgb = compose(p)
        ax.imshow(rgb, interpolation="nearest")
        h, w = rgb.shape[:2]
        labels = nm.get("panel_labels") or []
        label = p.get("label") or (labels[i] if i < len(labels) else None) or f"({chr(97+i)})"
        ax.text(0.02, 0.98, label, transform=ax.transAxes, va="top", ha="left",
                fontsize=10, color="white", fontweight="bold",
                bbox=dict(facecolor="black", alpha=0.55, edgecolor="none", pad=1.2))
        bar = None
        if nm["pixel_size_um"]:
            bar_um = choose_bar_um(w, nm["pixel_size_um"], nm["scale_bar_um"])
            bar_px = bar_um / nm["pixel_size_um"]
            frac = min(0.45, max(0.03, bar_px / w))
            x1, y1 = 0.96, 0.07
            x0 = x1 - frac
            ax.add_patch(Rectangle((x0 - 0.008, y1 - 0.022), frac + 0.016, 0.036,
                                   transform=ax.transAxes, facecolor="black", alpha=0.75,
                                   edgecolor="none", zorder=5))
            ax.add_patch(Rectangle((x0, y1), frac, 0.012, transform=ax.transAxes,
                                   facecolor="white", edgecolor="none", zorder=6))
            ax.text((x0 + x1) / 2, y1 + 0.028, _fmt_um(bar_um), transform=ax.transAxes,
                    ha="center", va="bottom", fontsize=7, color="white",
                    bbox=dict(facecolor="black", alpha=0.55, edgecolor="none", pad=1.0),
                    zorder=7)
            bar = {"panel": i, "length_um": bar_um, "pixels": bar_px,
                   "fraction_of_width": frac, "position": [x0, y1]}
            bar_records.append(bar)
        panel_records.append({"index": i, "label": label, "file": os.path.basename(p["file"]),
                              "width_px": w, "height_px": h, "scale_bar": bar})
    fig.subplots_adjust(left=0, right=1, top=1, bottom=0, wspace=0.02, hspace=0.02)
    out_svg = os.path.join(out_dir, "figure.svg")
    out_png = os.path.join(out_dir, "figure.png")
    fig.savefig(out_svg, format="svg")
    plt.close(fig)
    png_info = {}
    try:
        png_info = fk.render_svg_to_png(out_svg, out_png, dpi=nm["dpi"])
        val.check("png", True, str(png_info))
    except Exception as exc:  # noqa: BLE001
        val.warn("png", False, str(exc))

    issues = []
    uncertainties = []
    if not nm["pixel_size_um"]:
        uncertainties.append("pixel_size_um absent: no scale bar was drawn")
    if invalid_luts:
        issues.append(f"{len(invalid_luts)} invalid LUT(s) fell back to greyscale")
    if conflicts:
        issues.append(f"{len(conflicts)} per-panel display range override(s) ignored for consistency")
    if nch and len(panels[0]["frames"]) > nch and not is_rgb(panels[0]["frames"][0]):
        issues.append("more image channels than metadata; extra channels were ignored")
    if nch and nch > len(panels[0]["frames"]) and not is_rgb(panels[0]["frames"][0]):
        issues.append("fewer image channels than metadata channels; missing channels were not invented")
    # kept for backwards compatibility: unresolved = anomalies + uncertainties
    unresolved = issues + uncertainties
    report = {
        "schema": "bohrium-graphics/fluorescence-panel-report@1",
        "case_id": fk.case_id_of(case),
        "image": os.path.basename(image_path),
        "metadata": os.path.basename(meta_path) if meta_path else None,
        "channels": [{"name": c["name"], "color": luts[i],
                      "requested_color": c.get("color"),
                      "display_min": ranges[i][0], "display_max": ranges[i][1],
                      "range_source": ranges[i][2], "gamma": c.get("gamma")} for i, c in enumerate(channels)],
        "panels": panel_records,
        "scale_bars": bar_records,
        "pixel_size_um": nm["pixel_size_um"],
        "shared_display_ranges": True,
        "display_conflicts": conflicts,
        "invalid_luts": invalid_luts,
        "issues": issues,
        "uncertainty": uncertainties,
        "unresolved": unresolved,
        "renderer": png_info.get("renderer"),
        "dpi": nm["dpi"],
        "figure_width_mm": width_mm,
    }
    fk.write_json(os.path.join(out_dir, "panel_report.json"), report)

    val.check("panels", len(panels) >= 1, "no panels")
    val.check("panel-labels", all(p.get("label") for p in panels), "panel label missing")
    val.check("shared-ranges", all(r[2] != "fallback" for r in ranges), "display range fallback")
    if nm["pixel_size_um"]:
        val.check("scale-bars", len(bar_records) == len(panels), "scale bar missing on a panel")
    result["status"] = "ok" if val.ok and not unresolved else "partial"
    result["summary"] = (f"Fluorescence figure: {len(panels)} panel(s), {nch} channel(s), "
                         f"{'scale bars drawn' if bar_records else 'no scale bar (pixel size missing)'}.")
    result["panel_summary"] = {"panels": len(panels), "channels": nch,
                               "scale_bars": len(bar_records),
                               "shared_ranges": [{"channel": channels[i]["name"],
                                                  "min": ranges[i][0], "max": ranges[i][1],
                                                  "source": ranges[i][2]} for i in range(nch)]}
    result["issues"] = list(issues)
    result["uncertainty"].extend(uncertainties)
    result["change_records"] = [{"at": fk.timestamp(), "action": "render_fluorescence",
                                 "version": fk.SKILL_VERSION, "panels": len(panels)}]
    artifacts = [fk.artifact_entry(out_svg, "svg", "fluorescence figure"),
                 fk.artifact_entry(out_png, "png", "preview"),
                 fk.artifact_entry(os.path.join(out_dir, "panel_report.json"), "json",
                                   "channels, ranges, scale bars")]
    fk.finalize(result, out_dir, val, artifacts)
    print(json.dumps({"status": result["status"], "panels": len(panels), "channels": nch,
                      "scale_bars": len(bar_records), "validation_ok": val.ok},
                     ensure_ascii=False))
    return 0


def _fmt_um(v):
    if v >= 100:
        return f"{v:g} µm"
    if v >= 10:
        return f"{v:g} µm"
    if v >= 1:
        return f"{v:g} µm"
    return f"{v:g} µm"


if __name__ == "__main__":
    raise SystemExit(main())
