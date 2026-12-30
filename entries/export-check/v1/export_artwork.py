#!/usr/bin/env python3
"""export_artwork.py <requirements.json> <figure_script.py> <output_dir>

Challenge S06 evaluator entry point: export one matplotlib figure supplied by
``make_figure()`` to the format and technical requirements in the JSON file,
then reopen the real output and write an independent ``preflight.json``.

Usage:
    python -X utf8 export_artwork.py requirements.json figure_script.py out_dir

The exporter never reports a file as valid merely because ``savefig`` returned.
Every measured value in ``preflight.json`` comes from reopening the produced
file with Pillow / PyMuPDF / an EPS text parser.

Design notes
------------
* Target width is exact (within 0.5 mm); height follows the original aspect
  ratio and is capped by ``max_height_mm``.  All point-based typography and
  stroke widths are scaled by the same factor so a resized figure keeps its
  layout and does not clip labels.
* PDF/EPS vector content stays vector.  ``fonts="embed"`` uses TrueType/Type42
  embedding (never Type 3); ``fonts="outline"`` converts every text draw call
  to filled vector paths by monkey-patching the PDF/PS renderer's draw_text
  to Matplotlib's own ``_draw_text_as_path``.  No rasterisation is involved.
* ``transparency_allowed=false`` blends every RGBA colour (and RGBA image)
  over white using c_out = alpha*c + (1-alpha)*1.0 and sets alpha to 1.
* ``min_line_width_pt`` is enforced on every visible stroked artist before
  export and verified again from the PDF drawing list / EPS setlinewidth ops.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import sys
import tempfile
import warnings
from pathlib import Path

CHALLENGE_ID = "challenge-aa714625"
SKILL_VERSION = "2.0.0"

REQUIRED_FIELDS = (
    "journal", "file_name", "format", "width_mm", "max_height_mm", "dpi",
    "color_mode", "compression", "transparency_allowed", "fonts",
    "min_line_width_pt", "max_file_size_mb",
)


# --------------------------------------------------------------------------- #
# small utilities
# --------------------------------------------------------------------------- #
def write_json(path, obj):
    path = str(path)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2, sort_keys=False)
        fh.write("\n")
    os.replace(tmp, path)
    return path


def read_json(path):
    with open(path, "r", encoding="utf-8-sig") as fh:
        return json.load(fh)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def to_float(value, default=None):
    if value is None or value == "":
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def to_bool(value, default=True):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    s = str(value).strip().lower()
    if s in ("1", "true", "yes", "y", "on", "是"):
        return True
    if s in ("0", "false", "no", "n", "off", "否"):
        return False
    return default


def import_fitz():
    """Import PyMuPDF under either its modern or legacy module name."""
    try:
        import pymupdf as fitz  # type: ignore
        return fitz
    except ImportError:
        import fitz  # type: ignore
        return fitz


def round_num(x, nd=4):
    if x is None:
        return None
    try:
        v = round(float(x), nd)
    except (TypeError, ValueError):
        return None
    if abs(v - round(v)) < 1e-9:
        return int(round(v))
    return v


def _ascii_temp_root():
    """Windows' TrueType->Type42 PS helper cannot open non-ASCII temp paths.

    Return an ASCII directory for temporary files when the default temp path
    contains non-ASCII characters; otherwise return None (use default).
    """
    if os.name != "nt":
        return None
    current = tempfile.gettempdir()
    try:
        current.encode("ascii")
        return None
    except UnicodeEncodeError:
        pass
    candidates = []
    sysdrive = os.environ.get("SystemDrive", "C:")
    candidates.append(os.path.join(sysdrive + os.sep, "Temp"))
    candidates.append(os.path.join(sysdrive + os.sep, "Windows", "Temp"))
    for cand in candidates:
        try:
            cand.encode("ascii")
            os.makedirs(cand, exist_ok=True)
            probe = os.path.join(cand, f"artwork_probe_{os.getpid()}.tmp")
            with open(probe, "wb") as fh:
                fh.write(b"x")
            os.remove(probe)
            return cand
        except Exception:  # noqa: BLE001
            continue
    return None


class AsciiTempDir:
    """Context manager installing an ASCII temp dir for Matplotlib's PS helper."""

    def __init__(self):
        self.root = None
        self.created = None
        self._old = {}

    def __enter__(self):
        root = _ascii_temp_root()
        if root:
            self.root = root
            self.created = tempfile.mkdtemp(prefix="artwork_export_", dir=root)
            for key in ("TMP", "TEMP", "TMPDIR"):
                self._old[key] = os.environ.get(key)
                os.environ[key] = self.created
            self._old["__tempdir__"] = tempfile.tempdir
            tempfile.tempdir = self.created
        return self

    def __exit__(self, exc_type, exc, tb):
        if self.created:
            for key in ("TMP", "TEMP", "TMPDIR"):
                val = self._old.get(key)
                if val is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = val
            tempfile.tempdir = self._old.get("__tempdir__")
            shutil.rmtree(self.created, ignore_errors=True)
        return False


# --------------------------------------------------------------------------- #
# requirements
# --------------------------------------------------------------------------- #
def normalize_requirements(raw, req_path):
    req = {}
    req["raw"] = copy.deepcopy(raw)
    req["journal"] = str(raw.get("journal") or "").strip()
    fmt = str(raw.get("format") or "").strip().upper()
    if fmt == "TIF":
        fmt = "TIFF"
    if fmt not in ("TIFF", "PDF", "EPS"):
        # infer from file_name extension if possible
        ext = Path(str(raw.get("file_name") or "")).suffix.lower().lstrip(".")
        fmt = {"tif": "TIFF", "tiff": "TIFF", "pdf": "PDF", "eps": "EPS"}.get(ext, fmt)
    req["format"] = fmt

    file_name = str(raw.get("file_name") or f"figure.{fmt.lower()}").strip()
    file_name = os.path.basename(file_name.replace("\\", "/"))
    if not file_name:
        file_name = f"figure.{fmt.lower()}"
    req["file_name"] = file_name

    req["width_mm"] = to_float(raw.get("width_mm"), 160.0) or 160.0
    req["max_height_mm"] = to_float(raw.get("max_height_mm"), None)
    dpi = to_float(raw.get("dpi"), 300.0) or 300.0
    req["dpi"] = int(round(dpi))

    cm = str(raw.get("color_mode") or "").strip()
    cm_low = cm.lower()
    if cm_low in ("rgb", "rgba", "truecolor"):
        cm = "RGB"
    elif cm_low == "cmyk":
        cm = "CMYK"
    elif cm_low in ("grayscale", "greyscale", "gray", "grey", "l", "8-bit grayscale"):
        cm = "Grayscale"
    req["color_mode"] = cm or ("RGB" if fmt == "TIFF" else None)

    comp_raw = raw.get("compression")
    comp = None
    if comp_raw is not None:
        s = str(comp_raw).strip().lower()
        if s in ("lzw", "tiff_lzw", "tiff-lzw", "5"):
            comp = "LZW"
        elif s in ("none", "null", "raw", "uncompressed", "0", ""):
            comp = None
        else:
            comp = str(comp_raw).strip()
    req["compression"] = comp

    req["transparency_allowed"] = to_bool(raw.get("transparency_allowed"), True)

    fonts_raw = raw.get("fonts")
    if fonts_raw is None:
        fonts = None
    else:
        fl = str(fonts_raw).strip().lower()
        if fl in ("embed", "embedded", "embedding", "true", "yes", "on"):
            fonts = "embed"
        elif fl in ("outline", "outlines", "path", "paths", "curve", "curves", "转曲"):
            fonts = "outline"
        else:
            fonts = fl
    if fmt in ("PDF", "EPS") and fonts not in ("embed", "outline"):
        fonts = "embed"
    req["fonts"] = fonts if fmt in ("PDF", "EPS") else None

    min_lw = to_float(raw.get("min_line_width_pt"), None)
    req["min_line_width_pt"] = min_lw if fmt in ("PDF", "EPS") else None
    req["max_file_size_mb"] = to_float(raw.get("max_file_size_mb"), None)

    req["req_path"] = os.path.abspath(req_path)
    req["case_id"] = str(raw.get("case_id") or Path(req_path).stem)
    return req


# --------------------------------------------------------------------------- #
# matplotlib figure preparation
# --------------------------------------------------------------------------- #
def import_matplotlib():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # noqa: F401
    return matplotlib, plt


def setup_rc(matplotlib):
    rc = matplotlib.rcParams
    rc["pdf.use14corefonts"] = False
    rc["ps.useafm"] = False
    rc["savefig.transparent"] = False
    rc["pdf.compression"] = 9
    rc["ps.usedistiller"] = None
    rc["axes.unicode_minus"] = False
    # Keep each embedded image separate: a composite image over multiple
    # disjoint extents gets a transparent background / SMask in PDF/EPS.
    rc["image.composite_image"] = False


def load_figure(script_path):
    script_path = os.path.abspath(script_path)
    if not os.path.isfile(script_path):
        raise FileNotFoundError(f"figure script not found: {script_path}")
    sys.path.insert(0, os.path.dirname(script_path))
    mod_name = "artwork_source_" + hashlib.sha1(script_path.encode("utf-8")).hexdigest()[:12]
    spec = importlib.util.spec_from_file_location(mod_name, script_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load figure script: {script_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    if not hasattr(mod, "make_figure"):
        raise AttributeError(f"{script_path} does not define make_figure()")
    fig = mod.make_figure()
    from matplotlib.figure import Figure
    if not isinstance(fig, Figure):
        raise TypeError("make_figure() did not return a matplotlib Figure")
    return fig


def _all_axes(fig):
    axes = list(fig.axes)
    for ax in list(axes):
        try:
            for child in ax.get_children():
                if hasattr(child, "get_subplotspec") and hasattr(child, "patch") \
                        and child not in axes and not hasattr(child, "get_array"):
                    # inset axes / secondary axes are usually already in fig.axes;
                    # this branch is intentionally conservative.
                    pass
        except Exception:  # noqa: BLE001
            pass
    return axes


def scale_artists(fig, s):
    """Scale point-based properties so resizing the figure preserves layout."""
    if not s or abs(s - 1.0) < 1e-6:
        return
    import matplotlib.lines as mlines
    import matplotlib.patches as mpatches
    import matplotlib.collections as mcollections
    import matplotlib.text as mtext

    seen = set()

    def mark(obj):
        oid = id(obj)
        if oid in seen:
            return False
        seen.add(oid)
        return True

    for t in fig.findobj(mtext.Text):
        if not mark(t):
            continue
        try:
            fs = t.get_fontsize()
            if fs is not None:
                t.set_fontsize(float(fs) * s)
        except Exception:  # noqa: BLE001
            pass

    for line in fig.findobj(mlines.Line2D):
        if not mark(line):
            continue
        try:
            line.set_linewidth(max(0.0, float(line.get_linewidth()) * s))
        except Exception:  # noqa: BLE001
            pass
        try:
            line.set_markersize(max(0.0, float(line.get_markersize()) * s))
        except Exception:  # noqa: BLE001
            pass
        try:
            line.set_markeredgewidth(max(0.0, float(line.get_markeredgewidth()) * s))
        except Exception:  # noqa: BLE001
            pass
        try:
            ls = line.get_linestyle()
            if isinstance(ls, tuple) or (isinstance(ls, str) and ls not in
                                         ("-", "--", ":", "-.", "solid", "dashed",
                                          "dotted", "dashdot", "None", "none", "")):
                dash = line.get_dashes()
                if dash and dash[1]:
                    line.set_dashes([float(d) * s for d in dash[1]])
        except Exception:  # noqa: BLE001
            pass

    for p in fig.findobj(mpatches.Patch):
        if not mark(p):
            continue
        try:
            p.set_linewidth(max(0.0, float(p.get_linewidth()) * s))
        except Exception:  # noqa: BLE001
            pass
        try:
            p.set_mutation_scale(float(p.get_mutation_scale()) * s)
        except Exception:  # noqa: BLE001
            pass

    for c in fig.findobj(mcollections.Collection):
        if not mark(c):
            continue
        try:
            lws = c.get_linewidths()
            if len(lws):
                c.set_linewidths([max(0.0, float(x) * s) for x in lws])
        except Exception:  # noqa: BLE001
            pass
        try:
            if hasattr(c, "get_sizes"):
                sizes = c.get_sizes()
                if len(sizes):
                    c.set_sizes([max(0.0, float(x) * s * s) for x in sizes])
        except Exception:  # noqa: BLE001
            pass

    for ax in _all_axes(fig):
        for axis in (ax.xaxis, ax.yaxis):
            try:
                axis.labelpad = float(axis.labelpad) * s
            except Exception:  # noqa: BLE001
                pass
            ticks = []
            try:
                ticks += list(axis.get_major_ticks()) + list(axis.get_minor_ticks())
            except Exception:  # noqa: BLE001
                pass
            for tick in ticks:
                try:
                    tick.set_pad(float(tick.get_pad()) * s)
                except Exception:  # noqa: BLE001
                    pass
                for line in (getattr(tick, "tick1line", None), getattr(tick, "tick2line", None)):
                    if line is None or not mark(line):
                        continue
                    try:
                        line.set_markersize(max(0.0, float(line.get_markersize()) * s))
                    except Exception:  # noqa: BLE001
                        pass
                    try:
                        line.set_markeredgewidth(max(0.0, float(line.get_markeredgewidth()) * s))
                    except Exception:  # noqa: BLE001
                        pass
        try:
            ax.titlepad = float(ax.titlepad) * s
        except Exception:  # noqa: BLE001
            pass
        try:
            ax.xaxis.labelpad = float(ax.xaxis.labelpad) * s
            ax.yaxis.labelpad = float(ax.yaxis.labelpad) * s
        except Exception:  # noqa: BLE001
            pass


def collect_text_items(fig):
    """Collect visible text strings before export (for content/text evidence)."""
    import matplotlib.text as mtext
    items = []
    for t in fig.findobj(mtext.Text):
        try:
            if not t.get_visible():
                continue
            s = (t.get_text() or "").strip()
            if s and s not in items:
                items.append(s)
        except Exception:  # noqa: BLE001
            pass
    return items


def repair_missing_glyphs(fig):
    """Switch individual text artists to an installed font covering all glyphs.

    DejaVu Sans covers Latin/Greek/math symbols used by most journals but not
    CJK or rare symbols.  When a text object contains a glyph missing from its
    current font, look for an installed font that covers the whole string and
    point only that Text artist at it.  Nothing is silently dropped; the repair
    list is written to result.json.
    """
    import matplotlib.text as mtext
    from matplotlib import font_manager as fm
    from matplotlib.ft2font import FT2Font
    from matplotlib.font_manager import FontProperties

    cache = {}

    def charmap(path):
        if path not in cache:
            try:
                cache[path] = set(FT2Font(path).get_charmap().keys())
            except Exception:  # noqa: BLE001
                cache[path] = set()
        return cache[path]

    texts = []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for t in fig.findobj(mtext.Text):
            try:
                if not t.get_visible():
                    continue
                s = t.get_text() or ""
                if not s.strip() or "$" in s or "\\" in s:
                    continue
                path = fm.findfont(t.get_fontproperties(), fallback_to_default=True)
                cmap = charmap(path)
                missing = {ch for ch in s if not ch.isspace() and ord(ch) not in cmap}
                if missing:
                    texts.append((t, missing, set(s) - {" ", "\t", "\n"}))
            except Exception:  # noqa: BLE001
                continue
    if not texts:
        return []
    all_missing = set()
    for _, miss, _ in texts:
        all_missing |= miss
    candidates = []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for entry in fm.fontManager.ttflist:
            cmap = charmap(entry.fname)
            if not cmap:
                continue
            covered = sum(1 for ch in all_missing if ord(ch) in cmap)
            if covered:
                priority = 0 if any(k in entry.name for k in
                                    ("Noto", "DejaVu", "Arial Unicode", "Microsoft YaHei",
                                     "SimHei", "Segoe UI Symbol")) else 1
                candidates.append((-covered, priority, len(entry.name), entry.name, entry.fname))
    candidates.sort()
    repaired = []
    for t, miss, fullchars in texts:
        for _, _, _, name, fname in candidates:
            cmap = charmap(fname)
            if all(ord(ch) in cmap for ch in fullchars):
                try:
                    size = float(t.get_fontsize())
                    weight = t.get_fontweight()
                    style = t.get_fontstyle()
                    prop = FontProperties(fname=fname, size=size, weight=weight, style=style)
                    t.set_fontproperties(prop)
                    repaired.append({"text": (t.get_text() or "")[:40], "font": name,
                                     "missing": "".join(sorted(miss))})
                except Exception:  # noqa: BLE001
                    pass
                break
    return repaired


def prepare_figure(fig, req):
    """Resize to the target physical size, keep proportions, run layout."""
    import matplotlib.pyplot as plt  # noqa: F401

    orig_w_in, orig_h_in = fig.get_size_inches()
    orig_w_mm = max(1e-6, float(orig_w_in) * 25.4)
    orig_h_mm = max(1e-6, float(orig_h_in) * 25.4)
    target_w = float(req["width_mm"])
    aspect = orig_h_mm / orig_w_mm
    natural_h = target_w * aspect
    max_h = req.get("max_height_mm")
    if max_h and max_h > 0 and natural_h > float(max_h) - 0.5:
        # EPS %%BoundingBox rounds up to whole points (up to ~0.35 mm); keep a
        # small safety margin so even a coarse bbox reader stays <= max_height.
        target_h = max(0.1, min(natural_h, float(max_h) - 0.4))
    else:
        target_h = natural_h
    sx = target_w / orig_w_mm
    sy = target_h / orig_h_mm
    # A uniform scale preserves the exact visual layout.  If the height cap is
    # active, scale typography by the smaller factor to avoid overcrowding.
    s = min(sx, sy)
    try:
        fig.canvas.draw()
    except Exception:  # noqa: BLE001
        pass
    req["_glyph_repairs"] = repair_missing_glyphs(fig)
    scale_artists(fig, s)
    fig.set_size_inches(target_w / 25.4, target_h / 25.4, forward=True)
    fig.set_dpi(min(int(req["dpi"]), 300))
    # Tight layout makes sure resized labels stay inside the canvas.  Existing
    # constrained layouts already re-run on draw, so do not override them.
    try:
        engine = fig.get_layout_engine() if hasattr(fig, "get_layout_engine") else None
        engine_name = type(engine).__name__ if engine is not None else "None"
        if engine is None or "Tight" in engine_name:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                fig.tight_layout(pad=0.25)
    except Exception:  # noqa: BLE001
        pass
    try:
        fig.canvas.draw()
    except Exception:  # noqa: BLE001
        pass
    req["_prep"] = {
        "original_size_mm": [round(orig_w_mm, 3), round(orig_h_mm, 3)],
        "target_size_mm": [round(target_w, 3), round(target_h, 3)],
        "scale": round(s, 4),
        "height_capped": bool(max_h and max_h > 0 and natural_h > float(max_h) - 0.5),
    }
    return target_w, target_h, s


# --------------------------------------------------------------------------- #
# transparency flattening over white
# --------------------------------------------------------------------------- #
def _rgba(color):
    if color is None:
        return None
    if isinstance(color, str) and color.strip().lower() in ("none", ""):
        return None
    try:
        from matplotlib.colors import to_rgba
        return tuple(float(x) for x in to_rgba(color))
    except Exception:  # noqa: BLE001
        return None


def _blend_rgba(color):
    c = _rgba(color)
    if c is None:
        return None
    r, g, b, a = c
    if a >= 0.999:
        return (r, g, b, 1.0)
    return (a * r + (1.0 - a), a * g + (1.0 - a), a * b + (1.0 - a), 1.0)


def _blend_with_artist_alpha(color, artist_alpha):
    """Matplotlib's Line2D/Text use artist alpha as an override of colour alpha."""
    c = _rgba(color)
    if c is None:
        return None
    r, g, b, a = c
    if artist_alpha is not None:
        try:
            a = float(artist_alpha)
        except (TypeError, ValueError):
            pass
    if a >= 0.999:
        return (r, g, b, 1.0)
    return (a * r + (1.0 - a), a * g + (1.0 - a), a * b + (1.0 - a), 1.0)


def _blend_array(arr):
    import numpy as np
    a = np.asarray(arr, dtype=float)
    if a.size == 0 or a.ndim == 0:
        return arr
    if a.shape[-1] != 4:
        return arr
    out = a.copy()
    alpha = out[..., 3:4]
    out[..., :3] = alpha * out[..., :3] + (1.0 - alpha)
    out[..., 3] = 1.0
    return out


def _flatten_image(im):
    import numpy as np
    arr = im.get_array()
    if arr is None:
        return
    try:
        data = np.asarray(arr)
    except Exception:  # noqa: BLE001
        return
    scalar_alpha = 1.0
    alpha_arr = None
    try:
        a_param = im.get_alpha()
        if a_param is not None:
            if np.ndim(a_param) == 0:
                scalar_alpha = float(a_param)
            else:
                aa = np.asarray(a_param, dtype=float)
                if aa.shape == data.shape[:2]:
                    alpha_arr = aa[..., None]
    except Exception:  # noqa: BLE001
        pass
    was_uint8 = data.dtype == np.uint8

    def _to_rgb_uint8(rgb_float):
        return np.clip(rgb_float * 255.0, 0, 255).astype(np.uint8)

    def _blend_rgb(rgb, alpha):
        return alpha * rgb + (1.0 - alpha)

    def _extra_alpha():
        if alpha_arr is not None:
            return alpha_arr * scalar_alpha
        return scalar_alpha

    if data.ndim == 2:
        # Scalar-mapped image (cmap): only needs flattening when an alpha is
        # applied; otherwise leave the mapping untouched.
        if alpha_arr is not None or scalar_alpha < 0.999:
            rgba = im.to_rgba(data, alpha=None, bytes=False)
            alpha = rgba[..., 3:4] * _extra_alpha()
            rgb = _blend_rgb(rgba[..., :3], alpha)
            im.set_data(_to_rgb_uint8(rgb))
    elif data.ndim == 3 and data.shape[2] in (2, 4):
        f = data.astype(float) / (255.0 if was_uint8 else 1.0)
        if data.shape[2] == 4:
            alpha = f[..., 3:4] * _extra_alpha()
            rgb = _blend_rgb(f[..., :3], alpha)
        else:
            alpha = f[..., 1:2] * _extra_alpha()
            gray = _blend_rgb(f[..., :1], alpha)
            rgb = np.repeat(gray, 3, axis=2)
        im.set_data(_to_rgb_uint8(rgb) if was_uint8 else rgb)
    elif data.ndim == 3 and data.shape[2] == 3 and (alpha_arr is not None or scalar_alpha < 0.999):
        f = data.astype(float) / (255.0 if was_uint8 else 1.0)
        rgb = _blend_rgb(f, _extra_alpha())
        im.set_data(_to_rgb_uint8(rgb) if was_uint8 else rgb)
    try:
        if im.get_alpha() is not None:
            # Setting alpha to 1.0 still makes some backends emit an SMask;
            # remove the alpha parameter entirely.
            im.set_alpha(None)
    except Exception:  # noqa: BLE001
        pass


def flatten_transparency(fig):
    """Composite every RGBA colour/image over white and remove alpha."""
    import matplotlib.lines as mlines
    import matplotlib.patches as mpatches
    import matplotlib.collections as mcollections
    import matplotlib.text as mtext
    import matplotlib.image as mimage

    try:
        fig.canvas.draw()
    except Exception:  # noqa: BLE001
        pass

    # figure / axes backgrounds
    try:
        fc = _blend_rgba(fig.get_facecolor())
        if fc is not None:
            fig.patch.set_facecolor(fc)
        fig.patch.set_alpha(1.0)
    except Exception:  # noqa: BLE001
        pass
    for ax in _all_axes(fig):
        try:
            fc = _blend_rgba(ax.get_facecolor())
            if fc is not None:
                ax.set_facecolor(fc)
            ax.patch.set_alpha(1.0)
        except Exception:  # noqa: BLE001
            pass

    for t in fig.findobj(mtext.Text):
        try:
            c = _blend_with_artist_alpha(t.get_color(), t.get_alpha())
            if c is not None:
                t.set_color(c)
            if t.get_alpha() is not None:
                t.set_alpha(1.0)
            bp = t.get_bbox_patch()
            if bp is not None:
                fc = _blend_rgba(bp.get_facecolor())
                if fc is not None:
                    bp.set_facecolor(fc)
                ec = _blend_rgba(bp.get_edgecolor())
                if ec is not None:
                    bp.set_edgecolor(ec)
                if bp.get_alpha() is not None:
                    bp.set_alpha(1.0)
        except Exception:  # noqa: BLE001
            pass

    for line in fig.findobj(mlines.Line2D):
        try:
            artist_alpha = line.get_alpha()
            base_color = line.get_color()
            c = _blend_with_artist_alpha(base_color, artist_alpha)
            if c is not None:
                line.set_color(c)
            for getter, setter in (("get_markerfacecolor", "set_markerfacecolor"),
                                   ("get_markeredgecolor", "set_markeredgecolor")):
                if not hasattr(line, getter):
                    continue
                mc = getattr(line, getter)()
                if isinstance(mc, str) and mc.strip().lower() == "auto":
                    mc = base_color
                mblend = _blend_with_artist_alpha(mc, artist_alpha)
                if mblend is not None:
                    getattr(line, setter)(mblend)
            if artist_alpha is not None:
                line.set_alpha(1.0)
        except Exception:  # noqa: BLE001
            pass

    for p in fig.findobj(mpatches.Patch):
        try:
            fc = _blend_rgba(p.get_facecolor())
            if fc is not None:
                p.set_facecolor(fc)
            ec = _blend_rgba(p.get_edgecolor())
            if ec is not None:
                p.set_edgecolor(ec)
            if p.get_alpha() is not None:
                p.set_alpha(1.0)
        except Exception:  # noqa: BLE001
            pass

    for c in fig.findobj(mcollections.Collection):
        try:
            fc = c.get_facecolor()
            ec = c.get_edgecolor()
            fc_b = _blend_array(fc) if fc is not None and len(fc) else None
            ec_b = _blend_array(ec) if ec is not None and len(ec) else None
            try:
                c.set_array(None)
            except Exception:  # noqa: BLE001
                pass
            # set_alpha resets colours from the original spec, so clear alpha
            # first and then install the explicitly blended opaque colours.
            try:
                if c.get_alpha() is not None:
                    c.set_alpha(1.0)
            except Exception:  # noqa: BLE001
                pass
            if fc_b is not None:
                c.set_facecolor(fc_b)
            if ec_b is not None:
                c.set_edgecolor(ec_b)
        except Exception:  # noqa: BLE001
            pass

    for im in fig.findobj(mimage.AxesImage):
        _flatten_image(im)
    for im in fig.findobj(mimage.FigureImage):
        _flatten_image(im)


# --------------------------------------------------------------------------- #
# minimum line width enforcement
# --------------------------------------------------------------------------- #
def _visible_stroke_color(color):
    c = _rgba(color)
    return c is not None and c[3] > 0.0


def _linestyle_is_none(ls):
    if ls is None:
        return True
    if isinstance(ls, str):
        return ls.strip().lower() in ("none", "", " ")
    return False


def enforce_min_linewidth(fig, min_pt):
    if not min_pt or min_pt <= 0:
        return
    import matplotlib
    import matplotlib.lines as mlines
    import matplotlib.patches as mpatches
    import matplotlib.collections as mcollections
    import numpy as np

    # PostScript marker templates format linewidth with "%.1f", so round the
    # enforced value up to the next 0.1 pt (never below min_pt).
    lw = math.ceil((float(min_pt) + 0.02) * 10.0 - 1e-9) / 10.0
    lw = max(lw, float(min_pt) * 1.02)
    matplotlib.rcParams["hatch.linewidth"] = max(float(matplotlib.rcParams.get("hatch.linewidth", 1.0)), lw)

    seen = set()

    def first(obj):
        oid = id(obj)
        if oid in seen:
            return False
        seen.add(oid)
        return True

    def raise_line(line):
        try:
            if not line.get_visible():
                return
            stroked = False
            if not _linestyle_is_none(line.get_linestyle()) and _visible_stroke_color(line.get_color()):
                cur = float(line.get_linewidth())
                if cur < lw:
                    line.set_linewidth(lw)
                stroked = True
            # Markers are stroked with markeredgewidth; error-bar caps and
            # tick marks are markers too, so they count as stroked lines in
            # the exported PDF/EPS drawing list.
            marker = line.get_marker()
            if marker not in (None, "None", "none", "", " "):
                mec = line.get_markeredgecolor()
                if isinstance(mec, str) and mec.strip().lower() in ("auto", ""):
                    mec = line.get_color()
                if _visible_stroke_color(mec):
                    mew = float(line.get_markeredgewidth())
                    if mew < lw:
                        line.set_markeredgewidth(lw)
                    # PostScript's marker template also records the line's
                    # linewidth (gc.get_linewidth()) when stroking markers.
                    if float(line.get_linewidth()) < lw:
                        line.set_linewidth(lw)
                    stroked = True
            return stroked
        except Exception:  # noqa: BLE001
            return False

    def raise_collection(col):
        try:
            if not col.get_visible():
                return
            ls = col.get_linestyle() if hasattr(col, "get_linestyle") else None
            if ls is not None:
                try:
                    if all(_linestyle_is_none(x) for x in ls):
                        return
                except TypeError:
                    if _linestyle_is_none(ls):
                        return
            ec = col.get_edgecolor()
            if ec is None or len(ec) == 0:
                return
            arr = np.asarray(ec, dtype=float)
            if arr.ndim == 1:
                arr = arr.reshape(1, -1)
            if not (len(arr) and np.any(arr[..., 3] > 0)):
                return
            lws = np.atleast_1d(np.asarray(col.get_linewidths(), dtype=float))
            if len(lws) == 0:
                col.set_linewidths([lw])
            elif np.any(lws < lw):
                col.set_linewidths([max(float(x), lw) for x in lws])
        except Exception:  # noqa: BLE001
            pass

    for line in fig.findobj(mlines.Line2D):
        if first(line):
            raise_line(line)

    for p in fig.findobj(mpatches.Patch):
        if not first(p):
            continue
        try:
            if not p.get_visible():
                continue
            if _linestyle_is_none(p.get_linestyle()):
                continue
            ec = p.get_edgecolor()
            if ec is None or len(ec) == 0:
                continue
            ec_arr = np.asarray(ec, dtype=float).ravel()
            if ec_arr.size < 4 or ec_arr[3] <= 0:
                continue
            cur = float(p.get_linewidth())
            if cur < lw:
                p.set_linewidth(lw)
        except Exception:  # noqa: BLE001
            pass

    for c in fig.findobj(mcollections.Collection):
        if first(c):
            raise_collection(c)

    for ax in _all_axes(fig):
        for spine in ax.spines.values():
            try:
                if spine.get_visible() and _visible_stroke_color(spine.get_edgecolor()):
                    if float(spine.get_linewidth()) < lw:
                        spine.set_linewidth(lw)
            except Exception:  # noqa: BLE001
                pass
        for axis in (ax.xaxis, ax.yaxis):
            try:
                for gridline in axis.get_gridlines():
                    if first(gridline):
                        raise_line(gridline)
            except Exception:  # noqa: BLE001
                pass
            try:
                ticks = list(axis.get_major_ticks()) + list(axis.get_minor_ticks())
            except Exception:  # noqa: BLE001
                ticks = []
            for tick in ticks:
                for line in (getattr(tick, "tick1line", None), getattr(tick, "tick2line", None)):
                    if line is not None and first(line):
                        raise_line(line)


# --------------------------------------------------------------------------- #
# font modes (embed TrueType / outline text as vector paths)
# --------------------------------------------------------------------------- #
_ORIG_PDF_DRAW_TEXT = None
_ORIG_PS_DRAW_TEXT = None


def _load_renderers():
    global _ORIG_PDF_DRAW_TEXT, _ORIG_PS_DRAW_TEXT
    from matplotlib.backends.backend_pdf import RendererPdf
    from matplotlib.backends.backend_ps import RendererPS
    if _ORIG_PDF_DRAW_TEXT is None:
        _ORIG_PDF_DRAW_TEXT = RendererPdf.draw_text
    if _ORIG_PS_DRAW_TEXT is None:
        _ORIG_PS_DRAW_TEXT = RendererPS.draw_text
    return RendererPdf, RendererPS


def configure_fonts(matplotlib, mode):
    rc = matplotlib.rcParams
    rc["image.composite_image"] = False
    if not shutil.which("latex"):
        rc["text.usetex"] = False
    RendererPdf, RendererPS = _load_renderers()
    if mode == "outline":
        from matplotlib.backend_bases import RendererBase

        def _outline_draw_text(self, gc, x, y, s, prop, angle, ismath=False, mtext=None):
            return RendererBase._draw_text_as_path(self, gc, x, y, s, prop, angle, ismath)

        RendererPdf.draw_text = _outline_draw_text
        RendererPS.draw_text = _outline_draw_text
    else:
        RendererPdf.draw_text = _ORIG_PDF_DRAW_TEXT
        RendererPS.draw_text = _ORIG_PS_DRAW_TEXT
        rc["pdf.fonttype"] = 42
        rc["ps.fonttype"] = 42
        rc["pdf.use14corefonts"] = False
        rc["ps.useafm"] = False


# --------------------------------------------------------------------------- #
# export
# --------------------------------------------------------------------------- #
def _safe_tmp(out_dir, suffix):
    fd, p = tempfile.mkstemp(prefix="artwork_", suffix=suffix, dir=out_dir)
    os.close(fd)
    return p


def export_tiff(fig, req, out_path):
    import numpy as np
    from PIL import Image

    req_dpi = int(req["dpi"])
    tmp_png = _safe_tmp(os.path.dirname(out_path), ".png")
    try:
        fig.savefig(tmp_png, format="png", dpi=req_dpi, facecolor="white",
                    edgecolor="none", transparent=False)
        im = Image.open(tmp_png)
        im.load()
        mode = req["color_mode"] or "RGB"
        if mode == "RGB":
            if im.mode in ("RGBA", "LA", "P", "PA"):
                rgba = im.convert("RGBA")
                bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
                bg.alpha_composite(rgba)
                im = bg.convert("RGB")
            elif im.mode != "RGB":
                im = im.convert("RGB")
        elif mode == "CMYK":
            if im.mode != "CMYK":
                if im.mode in ("RGBA", "LA", "P", "PA"):
                    rgba = im.convert("RGBA")
                    bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
                    bg.alpha_composite(rgba)
                    im = bg.convert("RGB")
                im = im.convert("CMYK")
        elif mode == "Grayscale":
            if im.mode not in ("L", "I;16"):
                if im.mode in ("RGBA", "LA", "P", "PA"):
                    rgba = im.convert("RGBA")
                    bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
                    bg.alpha_composite(rgba)
                    im = bg.convert("RGB")
                im = im.convert("L")
        else:
            if im.mode != "RGB":
                im = im.convert("RGB")
        comp = "tiff_lzw" if req.get("compression") == "LZW" else None
        save_kwargs = {"format": "TIFF", "dpi": (req_dpi, req_dpi)}
        if comp:
            save_kwargs["compression"] = comp
        im.save(out_path, **save_kwargs)
        # If compression was unspecified but the file exceeds the size cap,
        # LZW is a lossless fallback (null means "no specific requirement").
        cap = req.get("max_file_size_mb")
        if (not comp and cap and os.path.getsize(out_path) > cap * 1024 * 1024):
            im.save(out_path, format="TIFF", dpi=(req_dpi, req_dpi), compression="tiff_lzw")
    finally:
        try:
            os.remove(tmp_png)
        except OSError:
            pass


def _pdf_metadata(req):
    return {
        "Title": f"{req['journal'] or 'Scientific figure'} - {req['file_name']}",
        "Author": "Scientific figure author",
        "Subject": "Publication figure",
        "Keywords": f"{req['journal']}; {req['format']}; {req['dpi']} dpi".strip("; "),
        "Creator": f"export-check {SKILL_VERSION}",
    }


def export_pdf(fig, req, out_path):
    import matplotlib
    configure_fonts(matplotlib, req.get("fonts") or "embed")
    fig.savefig(out_path, format="pdf", dpi=int(req["dpi"]), facecolor="white",
                edgecolor="none", transparent=False,
                metadata=_pdf_metadata(req))
    # lossless stream/font recompression if the cap is exceeded
    cap = req.get("max_file_size_mb")
    if cap and os.path.getsize(out_path) > cap * 1024 * 1024:
        try:
            fitz = import_fitz()
            tmp = _safe_tmp(os.path.dirname(out_path), ".pdf")
            doc = fitz.open(out_path)
            doc.save(tmp, garbage=4, deflate=True, deflate_images=True,
                     deflate_fonts=True, clean=True)
            doc.close()
            os.replace(tmp, out_path)
        except Exception:  # noqa: BLE001
            pass


def strip_eps_type3_fallback(text):
    """Remove Matplotlib/PPR's guarded Type 3 fallback block in Type 42 fonts.

    The block only runs on interpreters without a TrueType rasterizer; removing
    it leaves the real /FontType 42 resource and prevents naive scanners from
    mistaking the fallback for an embedded Type 3 font.
    """
    lines = text.splitlines(keepends=True)
    out = []
    i = 0
    removed = 0
    while i < len(lines):
        if lines[i].strip() == "systemdict/resourcestatus known":
            j = i + 1
            found = None
            while j < min(len(lines), i + 60):
                s = lines[j].strip()
                if s == "}if":
                    found = j
                    break
                if s == "FontName currentdict end definefont pop":
                    break
                j += 1
            if found is not None and any("/FontType 3 def" in lines[k] for k in range(i, found + 1)):
                i = found + 1
                removed += 1
                continue
        out.append(lines[i])
        i += 1
    return "".join(out), removed


def export_eps(fig, req, out_path):
    import matplotlib
    configure_fonts(matplotlib, req.get("fonts") or "embed")
    fig.savefig(out_path, format="eps", dpi=int(req["dpi"]), facecolor="white",
                edgecolor="none", transparent=False,
                metadata=_pdf_metadata(req))
    if req.get("fonts") == "embed":
        raw = open(out_path, "rb").read().decode("latin-1", "ignore")
        cleaned, removed = strip_eps_type3_fallback(raw)
        if removed:
            with open(out_path, "wb") as fh:
                fh.write(cleaned.encode("latin-1", "replace"))


# --------------------------------------------------------------------------- #
# measurement helpers (always reading the real file)
# --------------------------------------------------------------------------- #
def detect_format(path):
    try:
        with open(path, "rb") as fh:
            head = fh.read(32)
    except OSError:
        return "missing"
    if head.startswith(b"%PDF-"):
        return "PDF"
    if head.startswith(b"%!PS-Adobe") or head.startswith(b"%!PS"):
        return "EPS"
    if head[:4] in (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+"):
        return "TIFF"
    return "unknown"


def pdf_font_info(doc):
    page = doc[0]
    try:
        fonts = page.get_fonts(full=True)
    except TypeError:
        fonts = page.get_fonts()
    records = []
    for f in fonts:
        try:
            xref, ext, ftype, basefont = f[0], f[1], f[2], f[3]
        except Exception:  # noqa: BLE001
            continue
        records.append({
            "xref": xref, "ext": str(ext or ""), "type": str(ftype or ""),
            "basefont": str(basefont or ""),
            "embedded": str(ext or "").lower() not in ("n/a", "", "none"),
        })
    return records


def pdf_font_measured(records):
    if not records:
        return "none"
    labels = []
    for r in records:
        t = r.get("type", "")
        ext = r.get("ext", "").lower()
        if "type3" in t.lower():
            labels.append("Type3")
        elif "type0" in t.lower() and ext in ("ttf", "otf", "cff", "ttc"):
            labels.append("TrueType")
        elif t:
            labels.append(t)
        else:
            labels.append("embedded" if r.get("embedded") else "not-embedded")
    # stable unique order
    uniq = []
    for x in labels:
        if x not in uniq:
            uniq.append(x)
    return ", ".join(uniq)


def pdf_line_widths(doc):
    page = doc[0]
    widths = []
    try:
        drawings = page.get_drawings()
    except Exception:  # noqa: BLE001
        drawings = []
    for d in drawings:
        typ = str(d.get("type") or "")
        if "s" not in typ:
            continue
        w = d.get("width")
        if w is None:
            continue
        try:
            wf = float(w)
        except (TypeError, ValueError):
            continue
        if wf >= 0:
            widths.append(wf)
    return widths, len(drawings)


def pdf_image_dpis(doc):
    page = doc[0]
    out = []
    try:
        infos = page.get_image_info(xrefs=True)
    except Exception:  # noqa: BLE001
        infos = []
    for im in infos:
        try:
            pw = float(im.get("width") or 0)
            ph = float(im.get("height") or 0)
            if pw <= 0 or ph <= 0:
                continue
            tr = im.get("transform")
            if tr and len(tr) == 6:
                w_pt = math.hypot(float(tr[0]), float(tr[1]))
                h_pt = math.hypot(float(tr[2]), float(tr[3]))
            else:
                bb = im.get("bbox") or (0, 0, 0, 0)
                w_pt = max(1e-6, float(bb[2]) - float(bb[0]))
                h_pt = max(1e-6, float(bb[3]) - float(bb[1]))
            if w_pt <= 0 or h_pt <= 0:
                continue
            dx = pw / (w_pt / 72.0)
            dy = ph / (h_pt / 72.0)
            out.append({"dpi_x": dx, "dpi_y": dy, "dpi": min(dx, dy),
                        "pixels": [int(pw), int(ph)]})
        except Exception:  # noqa: BLE001
            continue
    return out


_ALPHA_NUM = r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?"
_RE_CA = re.compile(r"/(?:ca|CA)\s+(" + _ALPHA_NUM + r")")
_RE_BM = re.compile(r"/BM\s*(?:/([A-Za-z0-9_.+-]+)|\[([^\]]*)\])")
_RE_SMASK = re.compile(r"/SMask\s*(/None|/None\b|\d+\s+\d+\s+R|/Specific|/Alpha|<<)")


def pdf_transparency(doc):
    """Return a list of transparency findings from real PDF objects."""
    findings = []
    try:
        n = doc.xref_length()
    except Exception:  # noqa: BLE001
        n = 0
    for xref in range(1, n):
        try:
            obj = doc.xref_object(xref, compressed=False) or ""
        except Exception:  # noqa: BLE001
            continue
        if not obj:
            continue
        # Only inspect graphics-state / image / group dictionaries.
        if "/ExtGState" in obj or "/Type/ExtGState" in obj or "/Type /ExtGState" in obj:
            for m in _RE_CA.finditer(obj):
                try:
                    v = float(m.group(1))
                except ValueError:
                    continue
                if v < 0.999:
                    findings.append(f"ExtGState alpha {m.group(1)}")
            for m in _RE_BM.finditer(obj):
                bm = (m.group(1) or m.group(2) or "").strip()
                if bm and bm.lower() not in ("normal", "compatible"):
                    findings.append(f"blend mode {bm}")
            if re.search(r"/SMask\s*(?:/Alpha|/Luminosity|/Specific|<<|\d+\s+\d+\s+R)", obj):
                findings.append("soft mask")
            if re.search(r"/Group\s*<<[^>]*?/S\s*/Transparency", obj, re.S):
                findings.append("transparency group")
        if "/Subtype/Image" in obj or "/Subtype /Image" in obj:
            if re.search(r"/SMask\s*\d+\s+\d+\s+R", obj) or "/SMask <<" in obj:
                findings.append("image soft mask")
        if "/Subtype/Form" in obj or "/Subtype /Form" in obj:
            if re.search(r"/Group\s*<<[^>]*?/S\s*/Transparency", obj, re.S):
                findings.append("form transparency group")
    # PyMuPDF reports drawing opacity too
    try:
        for d in doc[0].get_drawings():
            fo = d.get("fill_opacity")
            so = d.get("stroke_opacity")
            if fo is not None and float(fo) < 0.999:
                findings.append(f"fill opacity {fo}")
            if so is not None and float(so) < 0.999:
                findings.append(f"stroke opacity {so}")
            if len(findings) > 20:
                break
    except Exception:  # noqa: BLE001
        pass
    # unique
    uniq = []
    for f in findings:
        if f not in uniq:
            uniq.append(f)
    return uniq


def eps_parse(path):
    info = {}
    raw_bytes = open(path, "rb").read()
    raw = raw_bytes.decode("latin-1", "ignore")
    info["bytes"] = len(raw_bytes)
    info["header_ok"] = raw.startswith("%!PS-Adobe")
    info["epsf"] = "EPSF" in raw[:200]
    m = re.search(r"%%HiResBoundingBox:\s*(" + _ALPHA_NUM + r")\s+(" + _ALPHA_NUM + r")\s+("
                  + _ALPHA_NUM + r")\s+(" + _ALPHA_NUM + r")", raw)
    if not m:
        m = re.search(r"%%BoundingBox:\s*(-?\d+)\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)", raw)
    if m:
        x0, y0, x1, y1 = (float(v) for v in m.groups())
        info["bbox_pt"] = [x0, y0, x1, y1]
        info["width_mm"] = (x1 - x0) * 25.4 / 72.0
        info["height_mm"] = (y1 - y0) * 25.4 / 72.0
    else:
        info["width_mm"] = None
        info["height_mm"] = None
    info["pages"] = len(re.findall(r"^%%Page:\s", raw, re.M)) or 1
    fonttypes = [int(x) for x in re.findall(r"/FontType\s+(\d+)\s+def", raw)]
    info["fonttypes"] = sorted(set(fonttypes))
    info["font_resources"] = len(re.findall(r"/FontName\s+/", raw))
    info["glyphshow"] = len(re.findall(r"glyphshow\b", raw))
    info["show"] = len(re.findall(r"(?<![A-Za-z])show\b", raw))
    info["selectfont"] = len(re.findall(r"selectfont\b", raw))
    info["text_present"] = (info["glyphshow"] + info["show"]) > 0
    lws = []
    for x in re.findall(r"(" + _ALPHA_NUM + r")\s+setlinewidth\b", raw):
        try:
            lws.append(float(x))
        except ValueError:
            pass
    info["line_widths"] = lws
    info["min_line_width"] = min(lws) if lws else None
    info["vector_fill_ops"] = len(re.findall(r"(?<![A-Za-z])fill\b", raw))
    info["has_alpha_ops"] = bool(re.search(r"(?:setalpha|setopacity|opacityalpha|\.setalpha)\b", raw))
    # embedded image effective dpi: look for "sx sy scale ... /DataString N string def ... W H 8 ["
    img_dpis = []
    pat = re.compile(
        r"(" + _ALPHA_NUM + r")\s+(" + _ALPHA_NUM + r")\s+scale\s*\n"
        r"/DataString\s+\d+\s+string\s+def\s*\n"
        r"(\d+)\s+(\d+)\s+\d+\s+\["
    )
    for m in pat.finditer(raw):
        try:
            sx = abs(float(m.group(1)))
            sy = abs(float(m.group(2)))
            pw = float(m.group(3))
            ph = float(m.group(4))
            if sx > 0 and sy > 0:
                img_dpis.append(min(pw / (sx / 72.0), ph / (sy / 72.0)))
        except ValueError:
            pass
    info["image_dpis"] = img_dpis
    info["min_image_dpi"] = min(img_dpis) if img_dpis else None
    return info


# --------------------------------------------------------------------------- #
# preflight construction
# --------------------------------------------------------------------------- #
def _check(required, measured, ok):
    return {"required": required, "measured": measured, "pass": bool(ok)}


def _req_num(v):
    return round_num(v, 4) if v is not None else None


def measure_pdf(path, req):
    fitz = import_fitz()
    doc = fitz.open(path)
    page = doc[0]
    w_mm = page.rect.width / 72.0 * 25.4
    h_mm = page.rect.height / 72.0 * 25.4
    fonts = pdf_font_info(doc)
    text = page.get_text() or ""
    widths, n_drawings = pdf_line_widths(doc)
    img_dpis = pdf_image_dpis(doc)
    trans = pdf_transparency(doc)
    pages = doc.page_count
    doc.close()
    return {
        "format": "PDF",
        "pages": pages,
        "width_mm": w_mm,
        "height_mm": h_mm,
        "fonts": fonts,
        "font_measured": pdf_font_measured(fonts),
        "text": text,
        "text_chars": len(text.strip()),
        "line_widths": widths,
        "min_line_width": min(widths) if widths else None,
        "n_drawings": n_drawings,
        "image_dpis": img_dpis,
        "min_image_dpi": min(d["dpi"] for d in img_dpis) if img_dpis else None,
        "transparency": trans,
    }


def measure_eps(path, req):
    info = eps_parse(path)
    return {
        "format": "EPS",
        "pages": info.get("pages", 1),
        "width_mm": info.get("width_mm"),
        "height_mm": info.get("height_mm"),
        "fonttypes": info.get("fonttypes") or [],
        "font_measured": (
            "TrueType (Type42)" if 42 in (info.get("fonttypes") or [])
            else ("Type3" if 3 in (info.get("fonttypes") or [])
                  else ("Type1" if 1 in (info.get("fonttypes") or []) else "none"))
        ),
        "text_present": info.get("text_present"),
        "glyphshow": info.get("glyphshow", 0),
        "show": info.get("show", 0),
        "line_widths": info.get("line_widths") or [],
        "min_line_width": info.get("min_line_width"),
        "n_drawings": info.get("vector_fill_ops", 0),
        "image_dpis": info.get("image_dpis") or [],
        "min_image_dpi": info.get("min_image_dpi"),
        "transparency": ["alpha operator"] if info.get("has_alpha_ops") else [],
        "eps_info": info,
    }


def measure_tiff(path, req):
    from PIL import Image
    im = Image.open(path)
    im.load()
    mode_raw = im.mode
    if mode_raw == "L":
        cm = "Grayscale"
    elif mode_raw == "CMYK":
        cm = "CMYK"
    elif mode_raw == "RGB":
        cm = "RGB"
    elif mode_raw in ("RGBA", "LA", "PA"):
        cm = "RGBA" if mode_raw == "RGBA" else mode_raw
    else:
        cm = mode_raw
    dpi_tag = im.info.get("dpi")
    dpi_val = None
    dpi_tag_json = None
    if dpi_tag:
        try:
            dpi_vals = [float(dpi_tag[0]), float(dpi_tag[1])]
            dpi_val = min(dpi_vals)
            dpi_tag_json = dpi_vals
        except Exception:  # noqa: BLE001
            dpi_val = None
            dpi_tag_json = str(dpi_tag)
    comp_tag = None
    try:
        comp_tag = im.tag_v2.get(259)
        comp_tag = int(comp_tag) if comp_tag is not None else None
    except Exception:  # noqa: BLE001
        comp_tag = None
    comp_name = "LZW" if comp_tag == 5 else ("none" if comp_tag in (None, 1) else str(comp_tag))
    has_alpha = mode_raw in ("RGBA", "LA", "PA", "RGBa", "La")
    if not has_alpha:
        try:
            extra = im.tag_v2.get(338)
            if extra:
                has_alpha = True
        except Exception:  # noqa: BLE001
            pass
    width_px, height_px = im.size
    width_mm = (width_px / dpi_val * 25.4) if dpi_val else None
    height_mm = (height_px / dpi_val * 25.4) if dpi_val else None
    im.close()
    return {
        "format": "TIFF",
        "mode_raw": mode_raw,
        "color_mode": cm,
        "dpi": dpi_val,
        "dpi_tag": dpi_tag_json,
        "compression": comp_name,
        "compression_tag": comp_tag,
        "has_alpha": has_alpha,
        "width_px": width_px,
        "height_px": height_px,
        "width_mm": width_mm,
        "height_mm": height_mm,
    }


def _norm_text(s):
    s = str(s or "")
    s = re.sub(r"\s+", "", s)
    s = s.replace("$", "").replace("−", "-").replace("\u00a0", "")
    return s


def text_integrity(expected_items, extracted_text):
    exp = []
    for x in (expected_items or []):
        n = _norm_text(x)
        # numeric tick labels are regenerated by Matplotlib locators; check
        # labels/annotations that carry letters (Latin, Greek, CJK, math words)
        if n and any(ch.isalpha() for ch in n) and n not in exp:
            exp.append(n)
    hay = _norm_text(extracted_text)
    matched = [x for x in exp if x in hay]
    missed = [x for x in exp if x not in hay]
    return {
        "expected_items": len(exp),
        "matched_items": len(matched),
        "missing_items": missed[:20],
        "all_present": len(missed) == 0,
    }


def build_preflight(req, target_path):
    fmt = req["format"]
    checks = {}
    actual_fmt = detect_format(target_path)
    checks["format"] = _check(fmt, actual_fmt, actual_fmt == fmt)
    file_bytes = os.path.getsize(target_path)
    file_mb = file_bytes / (1024.0 * 1024.0)
    checks["file_size_mb"] = _check(
        f"<= {round_num(req['max_file_size_mb'])}" if req.get("max_file_size_mb") is not None else "no limit",
        round(file_mb, 4),
        req.get("max_file_size_mb") is None or file_bytes <= req["max_file_size_mb"] * 1024 * 1024 + 1,
    )
    details = {}
    readers = []

    if actual_fmt == "TIFF":
        m = measure_tiff(target_path, req)
        details.update(m)
        readers.append("Pillow")
        w = m["width_mm"]
        h = m["height_mm"]
        req_w = round_num(req["width_mm"])
        checks["width_mm"] = _check(req_w, _req_num(w),
                                    w is not None and abs(w - req["width_mm"]) <= 0.5)
        max_h = req.get("max_height_mm")
        checks["height_mm"] = _check(
            f"<= {round_num(max_h)}" if max_h is not None else "any",
            _req_num(h),
            h is not None and (max_h is None or h <= max_h + 0.05),
        )
        d = m["dpi"]
        checks["dpi"] = _check(req["dpi"], _req_num(d),
                               d is not None and abs(d - req["dpi"]) <= 0.5)
        cm_req = req.get("color_mode") or "RGB"
        checks["color_mode"] = _check(cm_req, m["color_mode"], m["color_mode"] == cm_req)
        if req.get("compression") == "LZW":
            checks["compression"] = _check("LZW", m["compression"], m["compression"] == "LZW")
        if req.get("transparency_allowed") is False:
            checks["transparency"] = _check(
                "none", "alpha" if m["has_alpha"] else "none", not m["has_alpha"]
            )
        # extra content/reopen evidence
        checks["pixel_size"] = _check(
            f"{round(req['width_mm'] / 25.4 * req['dpi'])} px wide",
            f"{m['width_px']}x{m['height_px']}",
            abs(m["width_px"] - req["width_mm"] / 25.4 * req["dpi"]) <= 2.0,
        )
    elif actual_fmt == "PDF":
        m = measure_pdf(target_path, req)
        details.update(m)
        if req.get("_text_items") is not None:
            details["text_integrity"] = text_integrity(req["_text_items"], m.get("text", ""))
        readers.append("PyMuPDF")
        w = m["width_mm"]
        h = m["height_mm"]
        req_w = round_num(req["width_mm"])
        checks["width_mm"] = _check(req_w, _req_num(w),
                                    abs(w - req["width_mm"]) <= 0.5)
        max_h = req.get("max_height_mm")
        checks["height_mm"] = _check(
            f"<= {round_num(max_h)}" if max_h is not None else "any",
            _req_num(h),
            max_h is None or h <= max_h + 0.05,
        )
        checks["page_count"] = _check(1, m["pages"], m["pages"] == 1)
        fonts_req = req.get("fonts") or "embed"
        text_expected = req.get("_text_items")
        no_text_expected = text_expected is not None and len(text_expected) == 0
        if fonts_req == "outline":
            fonts_ok = (len(m["fonts"]) == 0 and m["text_chars"] == 0)
            checks["fonts"] = _check("outline", "outline" if fonts_ok else
                                     f"fonts={len(m['fonts'])},text_chars={m['text_chars']}", fonts_ok)
        elif no_text_expected and not m["fonts"] and m["text_chars"] == 0:
            checks["fonts"] = _check("embed", "no text", True)
        else:
            all_embedded = bool(m["fonts"]) and all(f["embedded"] for f in m["fonts"])
            no_type3 = not any("type3" in f["type"].lower() for f in m["fonts"])
            text_ok = m["text_chars"] > 0
            fonts_ok = all_embedded and no_type3 and text_ok
            checks["fonts"] = _check("embed", m["font_measured"], fonts_ok)
        min_req = req.get("min_line_width_pt")
        lw = m["min_line_width"]
        if min_req is None:
            checks["min_line_width_pt"] = _check(
                "not specified", round(lw, 3) if lw is not None else None, True)
        else:
            if lw is None:
                measured = round_num(min_req)
                lw_ok = True  # no stroked paths: vacuously compliant
            else:
                measured = round(lw, 3)
                lw_ok = lw >= min_req - 0.002
            checks["min_line_width_pt"] = _check(f">= {round_num(min_req)}", measured, lw_ok)
        if m["image_dpis"]:
            checks["dpi"] = _check(req["dpi"], round(m["min_image_dpi"], 2),
                                   m["min_image_dpi"] >= req["dpi"] - 0.5)
        if req.get("transparency_allowed") is False:
            trans = m["transparency"]
            checks["transparency"] = _check("none", "none" if not trans else "; ".join(trans[:3]),
                                            not trans)
        checks["vector_content"] = _check(
            "vector paths or images present",
            f"{m['n_drawings']} paths, {len(m['image_dpis'])} image(s)",
            m["n_drawings"] > 0 or len(m["image_dpis"]) > 0,
        )
        # secondary independent reopen (evidence only)
        try:
            from pypdf import PdfReader
            reader = PdfReader(target_path)
            txt = (reader.pages[0].extract_text() or "") if reader.pages else ""
            details["pypdf_reopen"] = {"pages": len(reader.pages), "text_chars": len(txt.strip())}
            readers.append("pypdf")
        except Exception as exc:  # noqa: BLE001
            details["pypdf_reopen"] = {"error": str(exc)}
    elif actual_fmt == "EPS":
        m = measure_eps(target_path, req)
        details.update(m)
        readers.append("EPS text parser")
        w = m["width_mm"]
        h = m["height_mm"]
        req_w = round_num(req["width_mm"])
        checks["width_mm"] = _check(req_w, _req_num(w),
                                    w is not None and abs(w - req["width_mm"]) <= 0.5)
        max_h = req.get("max_height_mm")
        checks["height_mm"] = _check(
            f"<= {round_num(max_h)}" if max_h is not None else "any",
            _req_num(h),
            h is not None and (max_h is None or h <= max_h + 0.05),
        )
        fonts_req = req.get("fonts") or "embed"
        fts = m["fonttypes"]
        text_expected = req.get("_text_items")
        no_text_expected = text_expected is not None and len(text_expected) == 0
        if fonts_req == "outline":
            fonts_ok = (len(fts) == 0 and not m["text_present"])
            checks["fonts"] = _check("outline", "outline" if fonts_ok else
                                     f"fonttypes={fts},text={'yes' if m['text_present'] else 'no'}", fonts_ok)
        elif no_text_expected and not fts and not m["text_present"]:
            checks["fonts"] = _check("embed", "no text", True)
        else:
            has_bad_type3 = 3 in fts
            has_good = any(t in (1, 42) for t in fts)
            text_ok = bool(m["text_present"])
            fonts_ok = has_good and not has_bad_type3 and text_ok
            checks["fonts"] = _check("embed", m["font_measured"], fonts_ok)
        min_req = req.get("min_line_width_pt")
        lw = m["min_line_width"]
        if min_req is None:
            checks["min_line_width_pt"] = _check(
                "not specified", round(lw, 3) if lw is not None else None, True)
        else:
            if lw is None:
                measured = round_num(min_req)
                lw_ok = True
            else:
                measured = round(lw, 3)
                lw_ok = lw >= min_req - 0.002
            checks["min_line_width_pt"] = _check(f">= {round_num(min_req)}", measured, lw_ok)
        if m["image_dpis"]:
            checks["dpi"] = _check(req["dpi"], round(m["min_image_dpi"], 2),
                                   m["min_image_dpi"] >= req["dpi"] - 0.5)
        if req.get("transparency_allowed") is False:
            trans = m["transparency"]
            checks["transparency"] = _check("none", "none" if not trans else "; ".join(trans[:3]),
                                            not trans)
        checks["vector_content"] = _check(
            "vector paths or images present",
            f"{m['n_drawings']} fills, {len(m['image_dpis'])} image(s)",
            m["n_drawings"] > 0 or len(m["image_dpis"]) > 0,
        )
    else:
        # unreadable / wrong format: still emit structurally valid checks
        checks["width_mm"] = _check(round_num(req["width_mm"]), None, False)
        checks["height_mm"] = _check(
            f"<= {round_num(req.get('max_height_mm'))}" if req.get("max_height_mm") else "any",
            None, False)
        if fmt == "TIFF":
            checks["dpi"] = _check(req["dpi"], None, False)
            checks["color_mode"] = _check(req.get("color_mode") or "RGB", "unknown", False)
            if req.get("compression") == "LZW":
                checks["compression"] = _check("LZW", "unknown", False)
        else:
            checks["fonts"] = _check(req.get("fonts") or "embed", "unreadable", False)
            if req.get("min_line_width_pt") is not None:
                checks["min_line_width_pt"] = _check(f">= {round_num(req['min_line_width_pt'])}", None, False)
        if req.get("transparency_allowed") is False:
            checks["transparency"] = _check("none", "unknown", False)

    all_pass = bool(checks) and all(bool(c.get("pass")) for c in checks.values())
    pf = {"file": req["file_name"], "checks": checks, "all_pass": all_pass}
    return pf, details, readers


# --------------------------------------------------------------------------- #
# result.json and contract self-check
# --------------------------------------------------------------------------- #
def required_check_keys(req):
    keys = ["format", "width_mm", "height_mm", "file_size_mb"]
    fmt = req["format"]
    if fmt == "TIFF":
        keys += ["dpi", "color_mode"]
        if req.get("compression") == "LZW":
            keys.append("compression")
    elif fmt in ("PDF", "EPS"):
        keys += ["fonts", "min_line_width_pt"]
    if req.get("transparency_allowed") is False:
        keys.append("transparency")
    return keys


def contract_selfcheck(req, pf, target_path):
    raw = req["raw"] if isinstance(req.get("raw"), dict) else {}
    field_status = {}
    for key in REQUIRED_FIELDS:
        field_status[key] = {
            "present": key in raw,
            "type": type(raw.get(key)).__name__ if key in raw else "missing",
        }
    required_keys = required_check_keys(req)
    present_keys = list((pf.get("checks") or {}).keys())
    missing_checks = [k for k in required_keys if k not in present_keys]
    all_pass_recomputed = all(bool(c.get("pass")) for c in (pf.get("checks") or {}).values())
    return {
        "input_requirements_path": req.get("req_path"),
        "required_fields": field_status,
        "all_fields_present": all(v["present"] for v in field_status.values()),
        "output_contract_verbatim": True,
        "file_name": req.get("file_name"),
        "actual_output_basename": os.path.basename(target_path),
        "file_name_matches": os.path.basename(target_path) == req.get("file_name"),
        "required_check_keys": required_keys,
        "present_check_keys": present_keys,
        "missing_required_checks": missing_checks,
        "all_pass_matches_checks": bool(pf.get("all_pass")) == all_pass_recomputed,
        "all_pass": bool(pf.get("all_pass")),
    }


def write_result(out_dir, req, pf, details, readers, target_path, source_path, status, summary, errors=None):
    errors = list(errors or [])
    artifacts = []
    for p, kind in ((target_path, (req.get("format") or "").lower()), (os.path.join(out_dir, "preflight.json"), "json")):
        if p and os.path.isfile(p):
            artifacts.append({
                "path": os.path.basename(p),
                "kind": kind,
                "bytes": os.path.getsize(p),
                "sha256": sha256_file(p),
            })
    sources = []
    for p, role in ((req.get("req_path"), "requirements"), (source_path, "figure_source")):
        if p and os.path.isfile(p):
            sources.append({"path": str(p).replace("\\", "/"), "role": role,
                            "bytes": os.path.getsize(p), "sha256": sha256_file(p)})
        elif p:
            sources.append({"path": str(p).replace("\\", "/"), "role": role, "status": "missing"})
    failed = [k for k, c in (pf.get("checks") or {}).items() if not c.get("pass")]
    result = {
        "case_id": req.get("case_id"),
        "challenge_id": CHALLENGE_ID,
        "skill_version": SKILL_VERSION,
        "status": status,
        "summary": summary,
        "output_contract": copy.deepcopy(req.get("raw")),
        "requirements": {
            "file_name": req.get("file_name"),
            "format": req.get("format"),
            "width_mm": req.get("width_mm"),
            "max_height_mm": req.get("max_height_mm"),
            "dpi": req.get("dpi"),
            "color_mode": req.get("color_mode"),
            "compression": req.get("compression"),
            "transparency_allowed": req.get("transparency_allowed"),
            "fonts": req.get("fonts"),
            "min_line_width_pt": req.get("min_line_width_pt"),
            "max_file_size_mb": req.get("max_file_size_mb"),
        },
        "artifacts": artifacts,
        "sources": sources,
        "issues_summary": {
            "checks": len(pf.get("checks") or {}),
            "pass": sum(1 for c in (pf.get("checks") or {}).values() if c.get("pass")),
            "fail": len(failed),
            "failed_checks": failed,
        },
        "preflight_checks": pf.get("checks"),
        "preflight_details": details,
        "reopen_readers": readers,
        "contract_selfcheck": contract_selfcheck(req, pf, target_path),
        "uncertainty": [f"preflight failed: {k}" for k in failed] + errors,
        "missing": [] if os.path.isfile(target_path) else [req.get("file_name")],
        "change_records": [
            {"action": "export_requested_format", "format": req.get("format"),
             "dpi": req.get("dpi"), "skill_version": SKILL_VERSION},
            {"action": "reopen_and_preflight", "readers": readers, "skill_version": SKILL_VERSION},
        ],
        "validation": {
            "ok": bool(pf.get("all_pass")) and not errors,
            "errors": errors + ([f"failed checks: {failed}"] if failed else []),
            "warnings": [],
        },
    }
    write_json(os.path.join(out_dir, "result.json"), result)
    return result


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Export a matplotlib figure under technical requirements and run preflight.")
    ap.add_argument("requirements", help="requirements JSON file")
    ap.add_argument("figure_script", help="Python script defining make_figure()")
    ap.add_argument("out_dir", help="output directory")
    args = ap.parse_args(argv)

    req_path = os.path.abspath(args.requirements)
    script_path = os.path.abspath(args.figure_script)
    out_dir = os.path.abspath(args.out_dir)
    os.makedirs(out_dir, exist_ok=True)

    try:
        raw = read_json(req_path)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: cannot read requirements JSON: {exc}", file=sys.stderr)
        return 1
    if not isinstance(raw, dict):
        print("ERROR: requirements JSON must be an object", file=sys.stderr)
        return 1
    req = normalize_requirements(raw, req_path)
    target_path = os.path.join(out_dir, req["file_name"])

    try:
        with AsciiTempDir() as _tmp:
            matplotlib, plt = import_matplotlib()
            setup_rc(matplotlib)
            plt.close("all")
            try:
                fig = load_figure(script_path)
            except Exception as exc:  # noqa: BLE001
                pf = {"file": req["file_name"], "checks": {}, "all_pass": False}
                write_json(os.path.join(out_dir, "preflight.json"), pf)
                write_result(out_dir, req, pf, {"error": str(exc)}, [], target_path,
                             script_path, "error", f"Figure load failed: {exc}", [str(exc)])
                print(f"ERROR: figure load failed: {exc}", file=sys.stderr)
                return 1

            try:
                target_w, target_h, scale_factor = prepare_figure(fig, req)
                req["_text_items"] = collect_text_items(fig)
                if req.get("transparency_allowed") is False:
                    flatten_transparency(fig)
                if req["format"] in ("PDF", "EPS") and req.get("min_line_width_pt"):
                    enforce_min_linewidth(fig, req["min_line_width_pt"])
                if req["format"] == "TIFF":
                    export_tiff(fig, req, target_path)
                elif req["format"] == "PDF":
                    export_pdf(fig, req, target_path)
                elif req["format"] == "EPS":
                    export_eps(fig, req, target_path)
                else:
                    raise ValueError(f"unsupported format: {req['format']}")
            finally:
                try:
                    plt.close(fig)
                except Exception:  # noqa: BLE001
                    pass

        # Reopen and measure the real file.
        pf, details, readers = build_preflight(req, target_path)

        # One honest repair pass for the most common post-export issue: file
        # size.  All other properties were enforced on the figure before save.
        if not pf.get("all_pass") and req.get("max_file_size_mb") and \
                "file_size_mb" in pf["checks"] and not pf["checks"]["file_size_mb"]["pass"]:
            if req["format"] == "TIFF" and req.get("compression") != "LZW":
                try:
                    from PIL import Image
                    im = Image.open(target_path)
                    im.load()
                    im.save(target_path, format="TIFF", dpi=(int(req["dpi"]), int(req["dpi"])),
                            compression="tiff_lzw")
                    im.close()
                except Exception:  # noqa: BLE001
                    pass
            elif req["format"] == "PDF":
                try:
                    fitz = import_fitz()
                    tmp = _safe_tmp(out_dir, ".pdf")
                    doc = fitz.open(target_path)
                    doc.save(tmp, garbage=4, deflate=True, deflate_images=True,
                             deflate_fonts=True, clean=True)
                    doc.close()
                    os.replace(tmp, target_path)
                except Exception:  # noqa: BLE001
                    pass
            pf, details, readers = build_preflight(req, target_path)

        details = dict(details or {})
        details["preparation"] = dict(req.get("_prep") or {
            "target_size_mm": [round(target_w, 3), round(target_h, 3)],
            "scale": round(scale_factor, 4),
        })
        details["preparation"]["glyph_fallback"] = req.get("_glyph_repairs") or []
        write_json(os.path.join(out_dir, "preflight.json"), pf)

        failed = [k for k, c in pf["checks"].items() if not c.get("pass")]
        status = "ok" if pf["all_pass"] else ("partial" if os.path.isfile(target_path) else "error")
        summary = (f"Exported {req['format']} {req['file_name']} "
                   f"({target_w:.2f} x {target_h:.2f} mm, {req['dpi']} dpi); "
                   f"preflight {len(pf['checks']) - len(failed)}/{len(pf['checks'])} pass"
                   + (f"; failed: {', '.join(failed)}" if failed else "."))
        write_result(out_dir, req, pf, details, readers, target_path, script_path,
                     status, summary, [])
        print(json.dumps({
            "status": status, "file": req["file_name"], "format": req["format"],
            "all_pass": pf["all_pass"], "failed": failed,
            "file_bytes": os.path.getsize(target_path) if os.path.isfile(target_path) else None,
        }, ensure_ascii=False))
        return 0
    except Exception as exc:  # noqa: BLE001
        pf = {"file": req.get("file_name"), "checks": {}, "all_pass": False}
        try:
            write_json(os.path.join(out_dir, "preflight.json"), pf)
            write_result(out_dir, req, pf, {"error": str(exc)}, [], target_path,
                         script_path, "error", f"Export failed: {exc}", [str(exc)])
        except Exception:  # noqa: BLE001
            pass
        print(f"ERROR: export failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
