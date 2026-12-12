#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Scientific figure interpreter.

Reads /input/case.json together with the actual figure image (PNG/JPEG/TIFF),
optional PDF pages and all supplied tables.  It measures image structure
(panels, plot frames, series colours, legend region), binds the figure caption
and statistics, separates visible structure from reported/inferred statements,
and flags labels it cannot read.

It never invents data points: values are emitted only from a supplied data file
or from a declared pixel-to-data calibration.  Without either, the output says
``not_extracted``.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reading_common as rc  # noqa: E402

CHALLENGE_ID = "challenge-f35e4ca5"
VERSION = "1.0.0"

CAPTION_RE = re.compile(
    r"^\s*(?P<label>Figure|Fig\.?|FIGURE|Scheme|Chart|Plate)\s*"
    r"(?P<number>[A-Za-z]?\d+(?:[.\-]\d+)?[a-zA-Z]?)\s*[.:|\u2014\-]?\s*", re.I)
STAT_PATTERNS = [
    ("sample_size", re.compile(r"\bn\s*=\s*\d+\b", re.I)),
    ("p_value", re.compile(r"\bp\s*[=<>]\s*(?:0?\.\d+|\d*\.\d+|\d+)\b", re.I)),
    ("mean_dispersion", re.compile(r"\bmean\s*(?:\u00b1|\+/-|\+-)\s*(?:SD|SEM|s\.d\.|s\.e\.m\.)?\s*[\d.]+\b", re.I)),
    ("dispersion", re.compile(r"\b(?:SD|SEM|s\.d\.|s\.e\.m\.)\s*[=:]?\s*[\d.]+\b", re.I)),
    ("confidence_interval", re.compile(r"\b95\s*%\s*(?:CI|confidence interval)\b[^.;]{0,60}", re.I)),
    ("significance", re.compile(r"(?:\*{1,3}|P\s*<\s*0\.\d+)\s*(?:indicates|denotes|marks)?", re.I)),
    ("test", re.compile(r"\b(?:t-test|ANOVA|Mann[-\u2013]Whitney|Wilcoxon|chi-square|\u03c7\u00b2|Kruskal[-\u2013]Wallis)\b", re.I)),
]
AXIS_WORDS = re.compile(r"\b([xy][- ]?axis|vertical axis|horizontal axis|left axis|right axis)\b[^.;]{0,120}", re.I)
SCALE_WORDS = re.compile(r"\b(log|logarithmic|linear|semi-log|log10|ln)\b[^.;]{0,80}", re.I)
UNIT_WORDS = re.compile(r"\b(?:units?|measured in|expressed in|given in)\s*(?:of\s*)?([A-Za-z\u00b0\u03bc%/^0-9.\-]+)", re.I)

SERIES_LIMIT = 6


# ------------------------------------------------------------------- discovery
def _resolve(raw, input_dir):
    p = Path(raw)
    if not p.is_absolute():
        p = Path(input_dir) / raw
    if p.exists():
        return p
    hits = [x for x in rc.find_files(input_dir) if x.name == Path(raw).name]
    return hits[0] if hits else None


def collect_images(case, input_dir, out_dir):
    root = Path(input_dir)
    found, seen = [], set()

    def add(value):
        if isinstance(value, str):
            if Path(value).suffix.lower() in rc.IMAGE_EXTS | rc.PDF_EXTS:
                p = _resolve(value, root)
                if p and str(p) not in seen:
                    seen.add(str(p))
                    found.append(p)
        elif isinstance(value, dict):
            for k in ("path", "file", "image", "figure", "filename"):
                if isinstance(value.get(k), str):
                    add(value[k])
                    break
        elif isinstance(value, list):
            for v in value:
                add(v)

    for key in ("image", "images", "figure", "figures", "picture", "pictures", "file", "files", "materials", "inputs"):
        if key in case:
            add(case[key])
    if not found:
        for p in rc.find_files(root, rc.IMAGE_EXTS):
            if p.name.lower().endswith((".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".bmp")):
                found.append(p)
    images = [p for p in found if p.suffix.lower() in rc.IMAGE_EXTS]
    pdfs = [p for p in found if p.suffix.lower() == ".pdf"]
    if not pdfs:
        pdfs = rc.find_files(root, rc.PDF_EXTS)
    if not images:
        # render PDF pages: case page first, then up to 4 pages
        page_hint = case.get("page") or case.get("figure_page")
        for pdf in pdfs[:2]:
            try:
                import pymupdf as mod
                doc = mod.open(str(pdf))
                pages = [int(page_hint)] if page_hint and 1 <= int(page_hint) <= doc.page_count else list(range(1, min(5, doc.page_count + 1)))
                for pno in pages:
                    out_png = Path(out_dir) / "pages" / f"{pdf.stem}-p{pno}.png"
                    ok, method, err = rc.render_page(pdf, pno, out_png, dpi=170)
                    if ok:
                        found.append(out_png)
                        images.append(out_png)
                doc.close()
            except Exception:
                continue
    return images, pdfs


def collect_caption(case, input_dir, pdfs, image_paths):
    """Return caption dict {text, source, page, bbox, char_span} or None."""
    for key in ("caption", "figure_caption", "figure_legend", "legend_text", "caption_text"):
        v = case.get(key)
        if isinstance(v, str) and v.strip():
            return {"text": rc.norm_ws(v), "source": f"case.json:{key}", "page": case.get("page"),
                    "bbox": None, "char_span": None}
        if isinstance(v, dict) and isinstance(v.get("text"), str):
            return {"text": rc.norm_ws(v["text"]), "source": f"case.json:{key}",
                    "page": v.get("page") or case.get("page"), "bbox": v.get("bbox"),
                    "char_span": v.get("char_span")}
    caps = case.get("captions")
    if isinstance(caps, list):
        for c in caps:
            if isinstance(c, dict) and c.get("text"):
                return {"text": rc.norm_ws(c["text"]), "source": "case.json:captions",
                        "page": c.get("page"), "bbox": c.get("bbox"), "char_span": c.get("char_span")}
    for p in image_paths:
        for suffix in (".caption.txt", ".legend.txt", ".txt"):
            side = p.with_suffix(suffix)
            if side.exists():
                txt = rc.norm_ws(rc.read_text(side))
                if txt:
                    return {"text": txt, "source": str(side), "page": None, "bbox": None, "char_span": None}
        side = p.with_suffix(".json")
        if side.exists():
            obj = rc.load_json(side, {})
            if isinstance(obj, dict):
                for k in ("caption", "figure_caption", "legend"):
                    if isinstance(obj.get(k), str) and obj[k].strip():
                        return {"text": rc.norm_ws(obj[k]), "source": str(side), "page": obj.get("page"),
                                "bbox": obj.get("bbox"), "char_span": None}
    # PDF text: find caption blocks and choose the one nearest the requested page
    best = None
    for pdf in pdfs:
        doc = rc.extract_pdf(pdf)
        for page in doc.pages:
            for b in page.blocks:
                if b.kind != "text":
                    continue
                m = CAPTION_RE.match(b.text)
                if m:
                    cand = {"text": rc.norm_ws(b.text), "source": str(pdf), "page": page.number,
                            "bbox": rc.bbox_round(b.bbox), "char_span": None,
                            "label": m.group("label"), "number": m.group("number")}
                    hint = case.get("page") or case.get("figure_page")
                    if best is None or (hint and cand["page"] == int(hint)):
                        best = cand
                    if hint and cand["page"] == int(hint):
                        return best
    return best


def collect_tables(case, input_dir, pdfs):
    root = Path(input_dir)
    files, tables = [], []

    def add_inline(value):
        rows = value.get("rows")
        if isinstance(rows, list) and rows and all(isinstance(r, list) for r in rows):
            rows = [[str(c) for c in r] for r in rows]
            n = max(len(r) for r in rows)
            rows = [r + [""] * (n - len(r)) for r in rows]
            tables.append({"id": f"table-{len(tables) + 1:02d}", "source": value.get("source", "case.json:inline"),
                           "page": value.get("page"), "header": value.get("header") or rows[0],
                           "rows": rows, "n_rows": len(rows), "n_cols": n,
                           "units_in_header": _header_units(value.get("header") or rows[0]),
                           "notes": value.get("notes"), "verbatim": True})

    def add(v):
        if isinstance(v, str):
            p = _resolve(v, root)
            if p and p.suffix.lower() in (".csv", ".tsv", ".json", ".jsonl"):
                files.append(p)
        elif isinstance(v, dict):
            if isinstance(v.get("path"), str):
                add(v["path"])
            elif isinstance(v.get("rows"), list):
                add_inline(v)
        elif isinstance(v, list):
            for x in v:
                add(x)

    for key in ("tables", "table", "data_tables", "supplementary_tables"):
        if key in case:
            add(case[key])
    if not files:
        files = [p for p in rc.find_files(root, {".csv", ".tsv", ".json", ".jsonl"})
                 if p.name.lower() not in ("case.json", "task.json", "figure_notes.json")]
    for p in files:
        try:
            if p.suffix.lower() in (".csv", ".tsv"):
                with open(p, encoding="utf-8-sig", newline="") as fh:
                    rows = list(csv.reader(fh, delimiter="\t" if p.suffix.lower() == ".tsv" else ","))
                rows = [[rc.norm_ws(c) for c in r] for r in rows if any(c.strip() for c in r)]
                if rows:
                    ncols = max(len(r) for r in rows)
                    rows = [r + [""] * (ncols - len(r)) for r in rows]
                    tables.append({"id": f"table-{len(tables) + 1:02d}", "source": str(p), "page": None,
                                   "header": rows[0], "rows": rows, "n_rows": len(rows), "n_cols": ncols,
                                   "units_in_header": _header_units(rows[0]), "notes": None,
                                   "verbatim": True})
            else:
                obj = rc.load_json(p, None)
                if isinstance(obj, list) and obj and isinstance(obj[0], dict):
                    keys = list(obj[0].keys())
                    rows = [keys] + [[str(r.get(k, "")) for k in keys] for r in obj]
                    tables.append({"id": f"table-{len(tables) + 1:02d}", "source": str(p), "page": None,
                                   "header": keys, "rows": rows, "n_rows": len(rows), "n_cols": len(keys),
                                   "units_in_header": _header_units(keys), "notes": None, "verbatim": True})
                elif isinstance(obj, dict) and isinstance(obj.get("rows"), list):
                    rows = obj["rows"]
                    rows = [[str(c) for c in r] for r in rows if isinstance(r, list)]
                    if rows:
                        tables.append({"id": f"table-{len(tables) + 1:02d}", "source": str(p), "page": obj.get("page"),
                                       "header": obj.get("header") or rows[0], "rows": rows,
                                       "n_rows": len(rows), "n_cols": max(len(r) for r in rows),
                                       "units_in_header": _header_units(obj.get("header") or rows[0]),
                                       "notes": obj.get("notes"), "verbatim": True})
        except Exception:
            continue
    # PDF tables (all pages, bounded)
    for pdf in pdfs[:2]:
        for pno in range(1, min(6, _page_count(pdf) + 1)):
            for t in _pdf_tables(pdf, pno):
                tables.append({"id": f"table-{len(tables) + 1:02d}", "source": str(pdf), "page": pno,
                               "header": t["rows"][0] if t["rows"] else [], "rows": t["rows"],
                               "n_rows": len(t["rows"]), "n_cols": max((len(r) for r in t["rows"]), default=0),
                               "units_in_header": _header_units(t["rows"][0] if t["rows"] else []),
                               "notes": None, "verbatim": True, "structure_method": t["method"]})
    return tables


def _header_units(header):
    out = {}
    for i, h in enumerate(header or []):
        m = re.search(r"[\(\[]([^\)\]]+)[\)\]]", str(h))
        if m and re.search(r"[A-Za-z\u00b0\u03bc%]", m.group(1)):
            out[str(h)] = m.group(1)
    return out


def _page_count(pdf):
    try:
        import pymupdf as mod
        d = mod.open(str(pdf)); n = d.page_count; d.close(); return n
    except Exception:
        return 0


def _pdf_tables(pdf, pno):
    try:
        import pymupdf as mod
        d = mod.open(str(pdf))
        page = d[pno - 1]
        out = []
        for t in getattr(page.find_tables(), "tables", []) or []:
            rows = [[rc.norm_ws(str(c)) if c is not None else "" for c in row] for row in (t.extract() or [])]
            if len(rows) >= 2 and max((len(r) for r in rows), default=0) >= 2:
                n = max(len(r) for r in rows)
                out.append({"rows": [r + [""] * (n - len(r)) for r in rows], "method": "pymupdf_find_tables"})
        d.close()
        return out
    except Exception:
        return []


# --------------------------------------------------------------- image analysis
def _pil():
    try:
        from PIL import Image
        return Image
    except Exception:
        return None


def analyze_image(path, page_no=None):
    Image = _pil()
    base = {"source_file": str(path), "page": page_no, "readable": False, "error": None,
            "width": None, "height": None, "dpi": None, "mode": None}
    if Image is None:
        base["error"] = "Pillow not installed"
        return base
    try:
        im = Image.open(path)
        im.load()
    except Exception as exc:
        base["error"] = f"cannot open image: {exc}"
        return base
    base.update({"readable": True, "width": im.width, "height": im.height, "mode": im.mode,
                 "format": im.format, "dpi": list(im.info.get("dpi")) if im.info.get("dpi") else None})
    # analysis copy, capped for speed; coordinates scaled back to original pixels
    scale = min(1.0, 1200.0 / max(1, max(im.size)))
    work = im.convert("RGB")
    if scale < 1.0:
        work = work.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))))
    w, h = work.size
    px = work.load()
    bg = _corner_color(px, w, h)
    content, ink_fraction = _content_bbox(px, w, h, bg)
    base["analysis_size"] = [w, h]
    base["scale_to_original"] = round(1.0 / scale, 4) if scale else 1.0
    base["content_bbox"] = _scale_box(content, 1.0 / scale, im.width, im.height)
    base["ink_fraction"] = round(ink_fraction, 6)
    panels_small = _split_panels(px, w, h, content)
    panels = []
    for i, box in enumerate(panels_small):
        panels.append(_analyze_panel(px, w, h, box, i, scale, im.width, im.height))
    base["panels"] = panels
    base["panel_count"] = len(panels)
    base["background_rgb"] = bg
    base["unreadable"] = _unreadable_regions(panels, w, h, scale, im.width, im.height)
    all_series = []
    for p in panels:
        for s in p.get("series", []):
            s2 = dict(s)
            s2["panel_index"] = p["index"]
            all_series.append(s2)
    base["series"] = all_series
    base["legend"] = _legend_summary(panels)
    return base


def _corner_color(px, w, h):
    pts = [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]
    vals = [px[x, y] for x, y in pts]
    return tuple(sorted(v[i] for v in vals)[len(vals) // 2] for i in range(3))


def _is_ink(rgb, bg, tol=38):
    return sum(abs(int(rgb[i]) - int(bg[i])) for i in range(3)) > tol


def _content_bbox(px, w, h, bg):
    xs, ys = [], []
    step = max(1, min(w, h) // 500)
    total = 0
    ink = 0
    for y in range(0, h, step):
        for x in range(0, w, step):
            total += 1
            if _is_ink(px[x, y], bg):
                xs.append(x); ys.append(y); ink += 1
    if not xs:
        return [0, 0, w, h], 0.0
    return [max(0, min(xs) - 2), max(0, min(ys) - 2), min(w, max(xs) + 3), min(h, max(ys) + 3)], ink / max(1, total)


def _scale_box(box, factor, W, H):
    if not box:
        return None
    return [round(min(W, max(0, box[0] * factor)), 1), round(min(H, max(0, box[1] * factor)), 1),
            round(min(W, max(0, box[2] * factor)), 1), round(min(H, max(0, box[3] * factor)), 1)]


def _split_panels(px, w, h, content):
    """Find panels from long axis/spine line pairs; fall back to white gutters."""
    x0, y0, x1, y1 = content
    cw, ch = max(1, x1 - x0), max(1, y1 - y0)
    bg = _corner_color(px, w, h)
    ystep = max(1, ch // 320)
    xstep = max(1, cw // 320)
    col_stats = []
    for x in range(x0, x1):
        c, ymin, ymax = 0, None, None
        for y in range(y0, y1, ystep):
            if _is_ink(px[x, y], bg, 60):
                c += 1
                ymin = y if ymin is None else min(ymin, y)
                ymax = y if ymax is None else max(ymax, y)
        col_stats.append((x, c, ymin, ymax))
    vcand = [(x, ymin, ymax) for x, c, ymin, ymax in col_stats
             if c >= 0.62 * ch and ymin is not None and _thin_vertical(px, x, ymin, ymax, bg)]
    vclusters = _clusters(vcand, gap=3)
    boxes = []
    for i in range(len(vclusters) - 1):
        a, b = vclusters[i], vclusters[i + 1]
        ax, bx = int(round(a[0])), int(round(b[0]))
        dx = bx - ax
        if not (0.15 * cw <= dx <= 0.68 * cw):
            continue
        top = int(min(a[1], b[1])); bottom = int(max(a[2], b[2]))
        if bottom - top < 0.25 * ch:
            continue
        # split this column band by long horizontal lines
        rows = []
        for y in range(top, bottom + 1):
            c = 0
            for x in range(ax, bx + 1, xstep):
                if _is_ink(px[x, y], bg, 60):
                    c += 1
            if c >= 0.30 * max(1, (bx - ax)):
                rows.append((y, ax, bx))
        hclusters = _clusters(rows, gap=3)
        sub = []
        for j in range(len(hclusters) - 1):
            ya, yb = int(round(hclusters[j][0])), int(round(hclusters[j + 1][0]))
            if 0.12 * (bottom - top) <= yb - ya <= 0.75 * (bottom - top):
                sub.append([ax, ya, bx, yb])
        boxes.extend(sub or [[ax, top, bx, bottom]])
    # deduplicate
    dedup = []
    for box in boxes:
        if not any(_iou(box, d) > 0.75 for d in dedup):
            dedup.append(box)
    if dedup:
        dedup = sorted(dedup, key=lambda b: (round(b[1] / 20), b[0]))
        return dedup[:6]
    # fallback: white gutters across the content box
    col_ink = [c for _, c, _, _ in col_stats]
    row_ink = []
    for y in range(y0, y1):
        c = 0
        for x in range(x0, x1, xstep):
            if _is_ink(px[x, y], bg):
                c += 1
        row_ink.append(c)

    def gutters(profile, length, min_frac, max_frac=0.45):
        out, start = [], None
        thresh = max(1, int(0.004 * max(profile) if profile else 1))
        for i, v in enumerate(profile):
            if v <= thresh:
                if start is None:
                    start = i
            else:
                if start is not None and (i - start) >= min_frac * length:
                    out.append((start, i))
                start = None
        if start is not None and (len(profile) - start) >= min_frac * length:
            out.append((start, len(profile)))
        return [(a, b) for a, b in out if b - a < max_frac * length]

    boxes = []
    vg = gutters(col_ink, cw, 0.035)
    xcuts = [x0] + [(x0 + (a + b) // 2) for a, b in vg] + [x1]
    for i in range(len(xcuts) - 1):
        left, right = xcuts[i], xcuts[i + 1]
        if right - left < 0.12 * cw:
            continue
        boxes.append([left, y0, right, y1])
    return boxes or [content]


def _thin_vertical(px, x, ymin, ymax, bg):
    y = int((ymin + ymax) / 2)
    left = x
    while left > 0 and _is_ink(px[left - 1, y], bg, 60):
        left -= 1
    right = x
    while right < 100000 and _is_ink(px[right + 1, y], bg, 60):
        right += 1
        if right - x > 20:
            break
    return (right - left + 1) <= 7


def _clusters(items, gap=3):
    """items: [(pos, start, end)] -> [(mean_pos, min_start, max_end)]."""
    if not items:
        return []
    items = sorted(items, key=lambda t: t[0])
    groups = [[items[0]]]
    for it in items[1:]:
        if it[0] - groups[-1][-1][0] <= gap:
            groups[-1].append(it)
        else:
            groups.append([it])
    out = []
    for g in groups:
        out.append((sum(t[0] for t in g) / len(g), min(t[1] for t in g), max(t[2] for t in g)))
    return out


def _hsv(rgb):
    import colorsys
    return colorsys.rgb_to_hsv(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)


def _iou(a, b):
    if not a or not b:
        return 0.0
    ix = rc.overlap_1d(a[0], a[2], b[0], b[2])
    iy = rc.overlap_1d(a[1], a[3], b[1], b[3])
    inter = ix * iy
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def _analyze_panel(px, w, h, box, index, scale, W, H):
    x0, y0, x1, y1 = box
    pw, ph = max(1, x1 - x0), max(1, y1 - y0)
    bg = _corner_color(px, w, h)
    # long vertical/horizontal dark runs = candidate axes / frame
    vcols, hrows = [], []
    for x in range(x0, x1 + 1):
        c = sum(1 for y in range(y0, y1 + 1) if _is_ink(px[x, y], bg, 60))
        if c >= 0.35 * ph:
            vcols.append(x)
    for y in range(y0, y1 + 1):
        c = sum(1 for x in range(x0, x1 + 1) if _is_ink(px[x, y], bg, 60))
        if c >= 0.35 * pw:
            hrows.append(y)
    left = min(vcols) if vcols else None
    right = max(vcols) if vcols else None
    top = min(hrows) if hrows else None
    bottom = max(hrows) if hrows else None
    frame_conf = 0.85 if (left is not None and bottom is not None) else (0.45 if vcols or hrows else 0.2)
    frame = [left, top if top is not None else y0, right if right is not None else x1,
             bottom if bottom is not None else y1] if left is not None and bottom is not None else None
    # colours
    counts = {}
    minx = {}
    maxx = {}
    miny = {}
    maxy = {}
    step = max(1, min(pw, ph) // 350)
    for y in range(y0, y1, step):
        for x in range(x0, x1, step):
            r, g, b = px[x, y]
            if not _is_ink((r, g, b), bg, 60):
                continue
            if max(r, g, b) - min(r, g, b) < 45 or min(r, g, b) > 215:
                continue
            key = (r // 24 * 24 + 12, g // 24 * 24 + 12, b // 24 * 24 + 12)
            counts[key] = counts.get(key, 0) + 1
            minx[key] = min(minx.get(key, x), x); maxx[key] = max(maxx.get(key, x), x)
            miny[key] = min(miny.get(key, y), y); maxy[key] = max(maxy.get(key, y), y)
    total = max(1, sum(counts.values()))
    raw = sorted(counts.items(), key=lambda kv: -kv[1])
    grouped = []
    for color, c in raw:
        if c < max(5, 0.0006 * pw * ph):
            continue
        h, s, v = _hsv(color)
        if s < 0.30 or v < 0.25:
            continue
        placed = False
        for g in grouped:
            gh, gs, gv = g["hsv"]
            dh = min(abs(h - gh), 1 - abs(h - gh))
            if dh < 0.075:
                g["count"] += c
                g["bbox"] = [min(g["bbox"][0], minx[color]), min(g["bbox"][1], miny[color]),
                             max(g["bbox"][2], maxx[color]), max(g["bbox"][3], maxy[color])]
                placed = True
                break
        if not placed:
            grouped.append({"rgb": list(color), "count": c, "hsv": (h, s, v),
                            "bbox": [minx[color], miny[color], maxx[color], maxy[color]]})
    grouped.sort(key=lambda g: -g["count"])
    series = []
    for g in grouped[:SERIES_LIMIT]:
        color = tuple(g["rgb"])
        series.append({
            "rgb": list(color), "hex": "#%02x%02x%02x" % color, "pixel_count": g["count"],
            "pixel_fraction": round(g["count"] / total, 4),
            "bbox_pixels": _scale_box(g["bbox"], 1.0 / scale, W, H),
            "visible": True,
        })
    # legend candidate: series-coloured ink concentrated in the upper-right 40%
    legend = {"detected": False, "bbox": None, "entries": [], "status": "not_read",
              "reason": "legend text requires OCR or agent labels; only its colour region is measured"}
    if len(series) >= 2:
        lx0, ly0 = x0 + 0.55 * pw, y0 + 0.02 * ph
        in_legend = [s for s in series if s["bbox_pixels"] and
                     s["bbox_pixels"][0] >= lx0 * (1 / scale) and s["bbox_pixels"][1] <= (ly0 + 0.35 * ph) * (1 / scale)]
        if len(in_legend) >= 2:
            legend.update({"detected": True, "bbox": _scale_box([lx0, ly0, x1, y0 + 0.38 * ph], 1.0 / scale, W, H)})
    # panel label candidate: small ink in top-left 18% x 10%
    label_box = _scale_box([x0, y0, x0 + 0.18 * pw, y0 + 0.10 * ph], 1.0 / scale, W, H)
    return {
        "index": index + 1,
        "bbox_pixels": _scale_box(box, 1.0 / scale, W, H),
        "plot_frame_pixels": _scale_box(frame, 1.0 / scale, W, H) if frame else None,
        "frame_confidence": frame_conf,
        "axis_lines": {"left": _scale_box([left, y0, left, y1], 1.0 / scale, W, H) if left else None,
                       "right": _scale_box([right, y0, right, y1], 1.0 / scale, W, H) if right else None,
                       "top": _scale_box([x0, top, x1, top], 1.0 / scale, W, H) if top is not None else None,
                       "bottom": _scale_box([x0, bottom, x1, bottom], 1.0 / scale, W, H) if bottom is not None else None},
        "scale_x": "unknown", "scale_y": "unknown",
        "tick_labels": {"status": "not_read", "reason": "no OCR backend; tick text is not transcribed"},
        "axis_titles": {"x": None, "y": None, "status": "not_read"},
        "units": {"x": None, "y": None, "status": "not_read"},
        "series": series,
        "legend": legend,
        "panel_label": {"value": None, "bbox_pixels": label_box, "status": "unreadable_candidate"},
    }


def _unreadable_regions(panels, w, h, scale, W, H):
    out = []
    for p in panels:
        frame = p.get("plot_frame_pixels")
        if frame:
            fx0, fy0, fx1, fy1 = frame
            bands = {
                "y_tick_labels": [max(0, fx0 - 0.16 * W), fy0, fx0, fy1],
                "x_tick_labels": [fx0, fy1, fx1, min(H, fy1 + 0.10 * H)],
            }
            for kind, b in bands.items():
                out.append({"panel": p["index"], "region": kind,
                            "bbox_pixels": [round(v, 1) for v in b],
                            "status": "unreadable",
                            "reason": "text-like region; no OCR and no agent transcription"})
        out.append({"panel": p["index"], "region": "panel_label",
                    "bbox_pixels": p["panel_label"]["bbox_pixels"],
                    "status": "unreadable", "reason": "panel letter not transcribed"})
    return out


def _legend_summary(panels):
    legends = [p["legend"] for p in panels if p.get("legend", {}).get("detected")]
    return {"detected": bool(legends), "panels": [p["index"] for p in panels if p.get("legend", {}).get("detected")],
            "entries": [], "status": "not_read",
            "reason": "colour region detected; legend text not transcribed"}


# ----------------------------------------------------------------- caption facts
def caption_facts(caption):
    facts = []
    if not caption or not caption.get("text"):
        return facts
    text = caption["text"]
    for kind, pat in STAT_PATTERNS:
        for m in pat.finditer(text):
            facts.append({"kind": kind, "text": m.group(0), "start": m.start(), "end": m.end(),
                          "source": caption.get("source"), "page": caption.get("page"),
                          "bbox": caption.get("bbox"), "evidence_type": "reported_in_caption"})
    for pat, kind in ((AXIS_WORDS, "axis_description"), (SCALE_WORDS, "scale_description"), (UNIT_WORDS, "unit_description")):
        for m in pat.finditer(text):
            facts.append({"kind": kind, "text": m.group(0), "start": m.start(), "end": m.end(),
                          "source": caption.get("source"), "page": caption.get("page"),
                          "bbox": caption.get("bbox"), "evidence_type": "reported_in_caption"})
    return facts


def caption_sentences(caption):
    if not caption or not caption.get("text"):
        return []
    return [{"text": s, "start": a, "end": b, "source": caption.get("source"), "page": caption.get("page")}
            for a, b, s in rc.split_sentences(caption["text"])]


# -------------------------------------------------------------------- calibration
def trace_series(image_info, calibration):
    """Digitise coloured series inside a declared plot box. No smoothing."""
    Image = _pil()
    if Image is None or not image_info.get("readable"):
        return {"status": "not_attempted", "reason": "Pillow/image unavailable", "series": []}
    box = calibration.get("plot_bbox")
    xlim = calibration.get("xlim")
    ylim = calibration.get("ylim")
    if not (box and xlim and ylim):
        return {"status": "not_attempted", "reason": "calibration needs plot_bbox, xlim and ylim", "series": []}
    try:
        im = Image.open(image_info["source_file"]).convert("RGB")
    except Exception as exc:
        return {"status": "not_attempted", "reason": f"cannot reopen image: {exc}", "series": []}
    W, H = im.size
    left, top, right, bottom = [float(v) for v in box]
    if not (0 <= left < right <= W and 0 <= top < bottom <= H):
        return {"status": "invalid", "reason": "plot_bbox outside image", "series": []}
    px = im.load()
    colors = calibration.get("series_colors") or []
    out = []
    if not colors:
        # reuse dominant colours measured in the panel that contains the box centre
        cx, cy = (left + right) / 2, (top + bottom) / 2
        panel = next((p for p in image_info.get("panels", []) if p["bbox_pixels"] and
                      p["bbox_pixels"][0] <= cx <= p["bbox_pixels"][2] and
                      p["bbox_pixels"][1] <= cy <= p["bbox_pixels"][3]), None)
        colors = [s["hex"] for s in (panel or {}).get("series", [])]
    for hexcolor in colors[:SERIES_LIMIT]:
        hexcolor = str(hexcolor).lstrip("#")
        if len(hexcolor) != 6:
            continue
        target = tuple(int(hexcolor[i:i + 2], 16) for i in (0, 2, 4))
        pts = []
        for x in range(int(left), int(right) + 1):
            ys = [y for y in range(int(top), int(bottom) + 1)
                  if sum(abs(px[x, y][i] - target[i]) for i in range(3)) < 55]
            if not ys:
                continue
            y = sorted(ys)[len(ys) // 2]
            xd = _map_axis(x, left, right, xlim, calibration.get("xscale", "linear"))
            yd = _map_axis(y, bottom, top, ylim, calibration.get("yscale", "linear"))
            pts.append([round(xd, 6), round(yd, 6)])
        if len(pts) > 400:
            step = max(1, len(pts) // 400)
            pts = pts[::step] + ([pts[-1]] if pts and pts[-1] not in pts[::step] else [])
        out.append({"color": "#" + hexcolor, "n_points": len(pts),
                    "points": pts, "method": "colour_trace_median_y_per_pixel_column",
                    "calibration_source": calibration.get("source", "case.json"),
                    "pixel_to_data": {"x_per_px": (xlim[1] - xlim[0]) / max(1e-9, right - left),
                                      "y_per_px": (ylim[1] - ylim[0]) / max(1e-9, bottom - top)}})
    return {"status": "ok" if any(s["n_points"] for s in out) else "no_pixels_matched",
            "method": "colour_trace_median_y_per_pixel_column",
            "caveat": "traced pixels are not the authors' data; see calibration and pixel uncertainty",
            "series": out}


def _map_axis(v, p0, p1, lim, scale):
    den = p1 - p0
    if abs(den) < 1e-9:
        return lim[0]
    f = (v - p0) / den
    if str(scale).lower() in ("log", "log10", "logarithmic"):
        lo, hi = math.log10(lim[0]), math.log10(lim[1])
        return 10 ** (lo + f * (hi - lo))
    if str(scale).lower() == "ln":
        lo, hi = math.log(lim[0]), math.log(lim[1])
        return math.exp(lo + f * (hi - lo))
    return lim[0] + f * (lim[1] - lim[0])


def find_calibration(case, image_info):
    cal = case.get("calibration")
    if isinstance(cal, dict) and cal.get("xlim") and cal.get("ylim"):
        c = dict(cal)
        if not c.get("plot_bbox"):
            panels = image_info.get("panels") or []
            if panels and panels[0].get("plot_frame_pixels"):
                c["plot_bbox"] = panels[0]["plot_frame_pixels"]
        c.setdefault("source", "case.json:calibration")
        return c
    cals = case.get("calibrations")
    if isinstance(cals, list):
        for c in cals:
            if isinstance(c, dict) and c.get("xlim") and c.get("ylim"):
                c = dict(c)
                if not c.get("plot_bbox"):
                    idx = int(c.get("panel", 1)) - 1
                    panels = image_info.get("panels") or []
                    if 0 <= idx < len(panels) and panels[idx].get("plot_frame_pixels"):
                        c["plot_bbox"] = panels[idx]["plot_frame_pixels"]
                c.setdefault("source", "case.json:calibrations")
                return c
    return None


# --------------------------------------------------------------------- notes
def load_notes(case, work_dir, input_dir):
    for key in ("figure_notes", "notes", "annotations"):
        v = case.get(key)
        if isinstance(v, dict):
            return v, f"case.json:{key}"
        if isinstance(v, list):
            return {"observations": v}, f"case.json:{key}"
    for p in (Path(work_dir) / "figure_notes.json", Path(input_dir) / "figure_notes.json",
              Path(input_dir) / "notes.json"):
        if p.exists():
            obj = rc.load_json(p, {})
            if isinstance(obj, dict):
                return obj, str(p)
    return {}, None


def _has_locator(obj):
    if not isinstance(obj, dict):
        return False
    if obj.get("bbox") or obj.get("page") or obj.get("char_span") or obj.get("region"):
        return True
    loc = obj.get("locator")
    return isinstance(loc, dict) and bool(loc.get("bbox") or loc.get("page") or loc.get("char_span") or loc.get("region"))


def merge_notes(notes, source, has_calibration):
    accepted, rejected = [], []
    if not notes:
        return accepted, rejected
    groups = []
    if isinstance(notes.get("observations"), list):
        groups += [("observation", x) for x in notes["observations"]]
    for key in ("axes", "legend", "panels", "statistics", "unreadable", "data_points"):
        if isinstance(notes.get(key), list):
            groups += [(key, x) for x in notes[key]]
    for kind, item in groups:
        if not isinstance(item, dict):
            rejected.append({"kind": kind, "item": item, "reason": "not an object"})
            continue
        if not _has_locator(item):
            rejected.append({"kind": kind, "item": item, "reason": "missing locator (page/bbox/region/char_span)"})
            continue
        if kind == "data_points" and not (has_calibration or item.get("source_file")):
            rejected.append({"kind": kind, "item": item,
                             "reason": "data values require calibration or a supplied data file"})
            continue
        item = dict(item)
        item["kind"] = kind
        item["source"] = source
        item["reviewed_by_agent"] = True
        accepted.append(item)
    return accepted, rejected


# ------------------------------------------------------------------- artifacts
def write_artifacts(result, out_dir):
    out = Path(out_dir)
    rc.dump_json({"figures": result["figures"], "tables": result["tables"]}, out / "figures.json")
    rc.dump_json({"observations": result["observations"], "unreadable": result["unreadable"],
                  "rejected_notes": result["rejected_notes"]}, out / "observations.json")
    rows = []
    for fig in result["figures"]:
        for p in fig["panels"]:
            rows.append({"figure_id": fig["figure_id"], "panel": p["index"],
                         "bbox": p["bbox_pixels"], "frame_confidence": p["frame_confidence"],
                         "series": len(p["series"]), "legend": p["legend"]["detected"]})
    rc.write_csv(rows, out / "panels.csv", ["figure_id", "panel", "bbox", "frame_confidence", "series", "legend"])
    rc.write_csv(result["tables"], out / "tables.csv") if result["tables"] else rc.write_text("", out / "tables.csv")
    md = ["# Figure interpretation report", "",
          "All statements are tagged visible / reported / inferred. No data points are invented.", ""]
    for fig in result["figures"]:
        md.append(f"## {fig['figure_id']}")
        md.append(f"- source: `{fig['source_file']}` page={fig.get('page')}")
        md.append(f"- image: {fig.get('width')}x{fig.get('height')} px; panels: {fig['panel_count']}")
        if fig.get("caption"):
            c = fig["caption"]
            md.append(f"- caption ({c.get('source')}): {c.get('text')}")
        md.append("")
        md.append("| panel | bbox (px) | frame conf. | series colours | legend |")
        md.append("|---|---|---|---|---|")
        for p in fig["panels"]:
            md.append(f"| {p['index']} | {p['bbox_pixels']} | {p['frame_confidence']} | "
                      f"{', '.join(s['hex'] for s in p['series']) or '-'} | {p['legend']['detected']} |")
        md.append("")
        md.append("### Reported caption facts")
        for f in fig["caption_facts"]:
            md.append(f"- `{f['kind']}`: “{f['text']}” (char {f['start']}–{f['end']})")
        if not fig["caption_facts"]:
            md.append("- none")
        md.append("")
        md.append("### Unreadable regions")
        for u in fig["unreadable"]:
            md.append(f"- panel {u['panel']} {u['region']}: {u['reason']} bbox={u['bbox_pixels']}")
        md.append("")
        md.append("### Data extraction")
        md.append(f"- status: `{fig['data_extraction']['status']}`; {fig['data_extraction'].get('reason','')}")
        for s in fig["data_extraction"].get("series", []):
            md.append(f"  - {s['color']}: {s['n_points']} points")
    md.append("")
    md.append("## Limits")
    md.append("- Tick/axis/legend text is not OCR'd; only image structure and caption text are reported.")
    md.append("- Pixel traces depend on the declared calibration and are not the authors' data.")
    rc.write_text("\n".join(md), out / "figure-report.md")
    return ["figures.json", "observations.json", "panels.csv", "tables.csv", "figure-report.md"]


# ------------------------------------------------------------------------ main
def main(argv=None):
    ap = argparse.ArgumentParser(description="Interpret scientific figures with anchored, non-invented output.")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--task", default="")
    ap.add_argument("--stage", default="auto", choices=["auto", "prepare", "finalize"])
    args = ap.parse_args(argv)

    rc.ensure_utf8_stdout()
    input_dir, out_dir, work_dir = Path(args.input), Path(args.out), Path(args.work)
    explicit_case = None
    if input_dir.is_file() and input_dir.suffix.lower() == ".json":
        explicit_case = input_dir
        input_dir = input_dir.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    if explicit_case:
        case = rc.load_json(explicit_case, {}) or {}
        case_path = explicit_case
    else:
        case, case_path = rc.find_case(input_dir)
    task = rc.read_text(args.task) if args.task and Path(args.task).exists() else rc.task_text(input_dir)

    builder = rc.ResultBuilder(rc.case_id_of(case), CHALLENGE_ID, case.get("output_contract"), out_dir)
    builder.add_change("start", f"figure-interpreter {VERSION}; pillow={bool(_pil())}")
    if case_path:
        builder.add_source(case_path, "ok", "case input")
    for p in rc.find_files(input_dir, {".md"}):
        if p.name.lower() == "task.md":
            builder.add_source(p, "ok", "task instructions")

    images, pdfs = collect_images(case, input_dir, out_dir)
    if not images:
        builder.result["status"] = "empty"
        builder.result["summary"] = "No figure image or renderable PDF page was found under /input."
        builder.add_missing("figure image (PNG/JPEG/TIFF) or PDF page")
        if pdfs:
            builder.add_uncertainty("PDF present but no page could be rendered; install PyMuPDF or Poppler pdftoppm.")
        rc.apply_contract(builder, case.get("output_contract"), CONTRACT_ALIASES)
        builder.add_change("finish_empty")
        builder.write(out_dir)
        print(f"EMPTY -> {out_dir / 'result.json'}")
        return 0

    caption = collect_caption(case, input_dir, pdfs, images)
    facts = caption_facts(caption)
    tables = collect_tables(case, input_dir, pdfs)
    notes, notes_source = load_notes(case, work_dir, input_dir)

    figures = []
    for i, img in enumerate(images, 1):
        page_no = None
        m = re.search(r"-p(\d+)$", img.stem)
        if m:
            page_no = int(m.group(1))
        elif case.get("page"):
            try:
                page_no = int(case["page"])
            except Exception:
                page_no = None
        info = analyze_image(img, page_no)
        builder.add_source(img, "ok", "figure image")
        fig_caption = caption
        # If PDF caption page differs, still keep it; page anchor is explicit.
        cal = find_calibration(case, info) if info.get("readable") else None
        data_extraction = {"status": "not_extracted",
                           "reason": "no calibration and no supplied data file; pixel values are not converted to data",
                           "attempted": bool(cal)}
        if cal:
            trace = trace_series(info, cal)
            data_extraction = {"status": trace["status"], "reason": trace.get("caveat", ""),
                               "attempted": True, "calibration": cal, **trace}
        fig = {
            "figure_id": f"figure-{i:02d}",
            "source_file": str(img),
            "page": page_no,
            "width": info.get("width"), "height": info.get("height"), "dpi": info.get("dpi"),
            "mode": info.get("mode"), "readable": info.get("readable"), "error": info.get("error"),
            "ink_fraction": info.get("ink_fraction"),
            "content_bbox_pixels": info.get("content_bbox"),
            "panel_count": info.get("panel_count", 0),
            "panels": info.get("panels", []),
            "series": info.get("series", []),
            "legend": info.get("legend", {}),
            "caption": fig_caption,
            "caption_facts": facts,
            "caption_sentences": caption_sentences(fig_caption),
            "unreadable": info.get("unreadable", []),
            "data_extraction": data_extraction,
            "calibration": cal,
        }
        figures.append(fig)

    accepted, rejected = merge_notes(notes, notes_source, any(f.get("calibration") for f in figures))
    # Attach accepted notes to the matching figure (first by default, or by figure_id/page)
    for note in accepted:
        target = None
        fid = note.get("figure_id")
        if fid:
            target = next((f for f in figures if f["figure_id"] == fid), None)
        pg = note.get("page") or (note.get("locator") or {}).get("page")
        if target is None and pg:
            target = next((f for f in figures if f.get("page") == pg), None)
        if target is None:
            target = figures[0]
        target.setdefault("agent_notes", []).append(note)

    observations = []
    for f in figures:
        for p in f["panels"]:
            observations.append({
                "figure_id": f["figure_id"], "panel": p["index"], "kind": "panel_structure",
                "statement": f"Panel {p['index']} occupies {p['bbox_pixels']} px; "
                             f"plot frame confidence {p['frame_confidence']}; "
                             f"{len(p['series'])} colour series measured.",
                "evidence_type": "visible", "locator": {"image": f["source_file"], "bbox": p["bbox_pixels"]},
                "basis": "pixel projection and colour clustering"})
            if p["series"]:
                observations.append({
                    "figure_id": f["figure_id"], "panel": p["index"], "kind": "series_colour",
                    "statement": "Coloured series: " + ", ".join(s["hex"] for s in p["series"]),
                    "evidence_type": "visible",
                    "locator": {"image": f["source_file"], "bbox": p["bbox_pixels"]},
                    "basis": "quantized saturated colours above 0.06% of panel pixels"})
        if f["caption"]:
            observations.append({
                "figure_id": f["figure_id"], "kind": "caption",
                "statement": f["caption"]["text"],
                "evidence_type": "reported_in_caption",
                "locator": {"source": f["caption"].get("source"), "page": f["caption"].get("page"),
                            "bbox": f["caption"].get("bbox")},
                "basis": "figure caption text"})
        for fact in f["caption_facts"]:
            observations.append({
                "figure_id": f["figure_id"], "kind": fact["kind"], "statement": fact["text"],
                "evidence_type": "reported_in_caption",
                "locator": {"source": fact["source"], "page": fact["page"], "bbox": fact["bbox"],
                            "char_span": [fact["start"], fact["end"]]},
                "basis": "caption regex"})
        for note in f.get("agent_notes", []):
            observations.append({
                "figure_id": f["figure_id"], "kind": note.get("kind"),
                "statement": note.get("statement") or note.get("text") or note.get("label"),
                "evidence_type": note.get("evidence_type", "visible"),
                "locator": note.get("locator") or {"bbox": note.get("bbox"), "page": note.get("page")},
                "basis": note.get("basis", f"agent note from {note.get('source')}"),
                "reviewed_by_agent": True})

    # dedicated visible/reported/inferred buckets
    buckets = {"visible": [], "reported": [], "inferred": []}
    for o in observations:
        et = o.get("evidence_type")
        key = "reported" if et in ("reported_in_caption", "reported") else ("inferred" if et == "inferred" else "visible")
        buckets[key].append(o)

    readable = [f for f in figures if f["readable"]]
    structured = [f for f in readable if f["panel_count"] > 0 and
                  (f.get("ink_fraction") or 0) >= 0.002 and
                  (f["series"] or any(p["frame_confidence"] >= 0.45 for p in f["panels"]) or
                   (f.get("ink_fraction") or 0) >= 0.02)]
    if not readable:
        status = "partial"
        summary = "Figure file(s) could not be decoded; no visual structure was measured."
        builder.add_missing("decodable figure image")
    elif not caption:
        status = "partial"
        summary = (f"Measured {len(readable)} image(s), {sum(f['panel_count'] for f in readable)} panel(s) and "
                   f"{sum(len(f['series']) for f in readable)} colour series, but no caption was supplied; "
                   "axis/units/statistics remain unreported.")
        builder.add_missing("figure caption text; axis labels and units cannot be bound")
    elif not structured:
        status = "partial"
        summary = "Caption found, but no plot frame or colour series could be measured; inspect the image."
    else:
        status = "ok"
        summary = (f"Measured {len(readable)} figure(s), {sum(f['panel_count'] for f in readable)} panel(s), "
                   f"{sum(len(f['series']) for f in readable)} colour series; bound the caption and "
                   f"{len(facts)} caption facts; labels flagged unreadable, no data points invented.")
    builder.result["status"] = status
    builder.result["summary"] = summary

    builder.result.update({
        "figures": figures,
        "figure_count": len(figures),
        "caption": caption,
        "caption_text": caption.get("text") if caption else None,
        "caption_facts": facts,
        "statistics": [f for f in facts if f["kind"] in ("sample_size", "p_value", "mean_dispersion",
                                                          "dispersion", "confidence_interval", "significance", "test")],
        "observations": observations,
        "visible_observations": buckets["visible"],
        "reported_observations": buckets["reported"],
        "inferred_observations": buckets["inferred"],
        "unreadable": [u for f in figures for u in f["unreadable"]],
        "agent_notes": accepted,
        "rejected_notes": rejected,
        "tables": tables,
        "table_count": len(tables),
        "counts": {
            "figures": len(figures), "readable_figures": len(readable),
            "panels": sum(f["panel_count"] for f in readable),
            "series": sum(len(f["series"]) for f in readable),
            "caption_facts": len(facts), "tables": len(tables),
            "observations": len(observations), "accepted_notes": len(accepted), "rejected_notes": len(rejected),
        },
        "labels": {"ocr_available": False,
                   "status": "unreadable_without_ocr_or_agent_labels",
                   "note": "axis titles, tick values, units and legend entries are not OCR'd; supply figure_notes.json to transcribe them"},
        "task_notes": task[:1500] if task else None,
    })

    for f in figures:
        builder.add_evidence(f"Figure image {f['figure_id']} decoded", f["source_file"],
                             f"image {f['width']}x{f['height']}", quote=None)
        for p in f["panels"]:
            builder.add_evidence(f"Panel {p['index']} plot frame", f["source_file"],
                                 f"bbox={p['bbox_pixels']}", quote=None)
    for fact in facts:
        builder.add_evidence(f"Caption {fact['kind']}", str(fact["source"]),
                             rc.locator_str(page=fact.get("page"), bbox=fact.get("bbox"),
                                            span=f"{fact['start']}-{fact['end']}"),
                             quote=fact["text"])
    for t in tables:
        builder.add_evidence(f"Table {t['id']} ({t['n_rows']}x{t['n_cols']})", t["source"],
                             rc.locator_str(page=t.get("page")), quote=" | ".join(t["header"])[:200])
    for u in builder.result["unreadable"]:
        builder.add_missing(f"unreadable {u['region']} in panel {u['panel']} ({u['reason']})")
    if rejected:
        builder.add_uncertainty(f"{len(rejected)} agent note(s) rejected for missing locator or unsupported data values")
    builder.add_uncertainty("Pixel measurements are on a downscaled analysis copy and scaled back; ±1–2 original pixels")
    builder.add_uncertainty("No OCR: axis titles, tick labels, units and legend text are not transcribed by the script")
    if any(f.get("calibration") for f in figures):
        builder.add_uncertainty("Digitised points are pixel traces from the declared calibration, not the authors' original data")
    else:
        builder.add_missing("calibration (plot_bbox, xlim, ylim) and/or source data file; data points not extracted")

    rc.apply_contract(builder, case.get("output_contract"), CONTRACT_ALIASES)
    builder.add_change("analysis_complete", f"{len(figures)} figures")
    rc.dump_json(builder.result, out_dir / "result.json")
    for name in write_artifacts(builder.result, out_dir):
        builder.add_artifact(name, "figure_analysis" if name.endswith(".json") else "report")
    rc.dump_json(builder.result, out_dir / "result.json")
    print(f"{status.upper()} -> {out_dir / 'result.json'} ({len(figures)} figures, "
          f"{builder.result['counts']['panels']} panels, {len(tables)} tables)")
    return 0


CONTRACT_ALIASES = {
    "caption": "caption_text", "figure_caption": "caption_text", "panels": "figures",
    "axes": "figures", "legend": "figures", "statistics": "statistics", "data_points": "figures",
    "observations": "observations", "tables": "tables", "units": "figures",
    "unreadable": "unreadable", "figure": "figures", "figures": "figures",
}


if __name__ == "__main__":
    sys.exit(main())
