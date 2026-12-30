#!/usr/bin/env python3
"""G04 - text correction and Chinese/English bilingual typesetting.

Reads the real figure and the supplied correction/glossary table, replaces only
the target labels, lays long or bilingual text out with wrapping and a smaller
secondary line, selects installed font stacks that cover Latin/Greek/symbols
and CJK, and reports missing glyphs instead of claiming coverage.

The text of every corrected label is checked against the requested text
including minus signs, Greek letters, units, subscripts and superscripts.
Non-target graphics and non-target text are hashed before/after.
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import math
import os
import re
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import figurekit as fk  # noqa: E402

CHALLENGE_ID = "challenge-f2630d48"
FONT_CACHE = None
FONT_INDEX_CACHE = None

GENERIC_FAMILIES = {"sans-serif", "serif", "monospace", "system-ui",
                    "ui-sans-serif", "ui-serif", "inherit", "initial", "cursive"}
CJK_FALLBACKS = ("Noto Sans CJK SC", "Noto Sans SC", "Source Han Sans SC",
                 "Microsoft YaHei", "DengXian", "PingFang SC", "Hiragino Sans GB",
                 "WenQuanYi Zen Hei", "SimHei", "SimSun", "Arial Unicode MS")
SYMBOL_FALLBACKS = ("DejaVu Sans", "Segoe UI Symbol", "Noto Sans Symbols 2",
                    "Noto Sans Symbols", "Cambria Math", "FreeSans",
                    "Arial Unicode MS")


# --------------------------------------------------------------------------- #
# fonts
# --------------------------------------------------------------------------- #
def fonts():
    global FONT_CACHE
    if FONT_CACHE is None:
        FONT_CACHE = fk.discover_fonts()
    return FONT_CACHE


def _best_record(recs):
    def score(r):
        b = os.path.basename(str(r.get("path", ""))).lower()
        s = 0
        if any(t in b for t in ("bold", "bd", "heavy", "black")):
            s += 5
        if any(t in b for t in ("italic", "oblique")):
            s += 3
        if "light" in b:
            s += 4
        if "condensed" in b or "narrow" in b:
            s += 2
        if r.get("codepoints") is None:
            s += 10
        return (s, len(b))
    return sorted(recs, key=score)[0]


def font_index():
    global FONT_INDEX_CACHE
    if FONT_INDEX_CACHE is None:
        idx = {}
        for r in fonts():
            key = str(r.get("family", "")).lower()
            if not key:
                continue
            g = idx.setdefault(key, {"family": r["family"], "records": []})
            g["records"].append(r)
        for g in idx.values():
            known = [r["codepoints"] for r in g["records"] if r.get("codepoints") is not None]
            g["codepoints"] = set().union(*known) if known else None
            g["record"] = _best_record(g["records"])
        FONT_INDEX_CACHE = idx
    return FONT_INDEX_CACHE


def _family_tokens(value):
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        raw = [str(x) for x in value]
    else:
        raw = re.split(r",", str(value))
    out = []
    for tok in raw:
        name = tok.strip().strip("'\"")
        if not name or name.lower() in GENERIC_FAMILIES:
            continue
        if name not in out:
            out.append(name)
    return out


def _css_family(name):
    n = str(name).strip()
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9-]*", n):
        return n
    return "'" + n.replace("'", "") + "'"


def choose_font_stack_for(text, spec):
    """Choose installed families covering each character, preserving a CSS stack.

    Returns (font_stack, primary_family, info, coverage_known, note).
    Latin/Greek/units and CJK are checked separately against real cmap data, so
    a mixed label gets e.g. ``Arial, 'Microsoft YaHei', sans-serif`` rather
    than forcing a CJK face onto the Latin runs (or vice versa).
    """
    spec = spec if isinstance(spec, dict) else {}
    req_tokens = _family_tokens(spec.get("font_family") or spec.get("font"))
    latin_req = _family_tokens(spec.get("latin_font")) or req_tokens
    cjk_req = _family_tokens(spec.get("cjk_font")) or req_tokens
    explicit = []
    for seq in (latin_req, cjk_req, req_tokens):
        for fam in seq:
            if fam.lower() not in [x.lower() for x in explicit]:
                explicit.append(fam)
    chars = {c for c in (text or "") if not c.isspace()}
    rem = set(chars)
    idx = font_index()
    selected = []
    records = {}
    requested_missing = []
    unknown_selected = False

    def add(fam, allow_unknown=False):
        nonlocal rem, unknown_selected
        g = idx.get(str(fam).lower())
        if not g:
            if fam not in requested_missing and str(fam).lower() not in GENERIC_FAMILIES:
                requested_missing.append(fam)
            return False
        cps = g.get("codepoints")
        if cps is None:
            if not allow_unknown and g["family"] not in selected:
                return False
            if g["family"] not in selected:
                selected.append(g["family"])
                records[g["family"]] = {"path": g["record"].get("path"), "coverage_known": False}
                unknown_selected = True
            return True
        cov = {c for c in rem if ord(c) in cps}
        if not cov:
            return False
        if g["family"] not in selected:
            selected.append(g["family"])
            records[g["family"]] = {"path": g["record"].get("path"), "coverage_known": True}
        rem -= cov
        return True

    for fam in explicit:
        add(fam, allow_unknown=True)
    if rem and any(fk.is_cjk_char(c) for c in rem):
        for fam in CJK_FALLBACKS:
            add(fam)
            if not rem:
                break
    if rem:
        for fam in SYMBOL_FALLBACKS:
            add(fam)
            if not rem:
                break
    if rem and not unknown_selected:
        ranked = []
        for g in idx.values():
            cps = g.get("codepoints")
            if not cps:
                continue
            n = sum(1 for c in rem if ord(c) in cps)
            if n:
                ranked.append((n, g["family"]))
        for _n, fam in sorted(ranked, key=lambda x: (-x[0], x[1].lower()))[:40]:
            add(fam)
            if not rem:
                break
    if not selected:
        for fam in explicit + ["DejaVu Sans", "Arial", "Noto Sans SC"]:
            if add(fam, allow_unknown=True):
                break
        if not selected and idx:
            add(next(iter(idx.values()))["family"], allow_unknown=True)

    unresolved = set(rem)
    if unknown_selected:
        coverage_known = not unresolved and bool(chars)
        missing_chars = []
        unverified_chars = sorted(unresolved)
    else:
        coverage_known = not unresolved
        missing_chars = sorted(unresolved)
        unverified_chars = []
    if not chars:
        coverage_known = True
        missing_chars = []
        unverified_chars = []

    stack_names = []
    for fam in requested_missing + selected + ["sans-serif"]:
        if fam not in stack_names:
            stack_names.append(fam)
    font_stack = ", ".join(_css_family(f) for f in stack_names)
    primary = selected[0] if selected else (requested_missing[0] if requested_missing else "sans-serif")
    if missing_chars:
        note = "missing glyph(s) for %d character(s): %s" % (
            len(missing_chars), " ".join("U+%04X" % ord(c) for c in missing_chars))
    elif unverified_chars:
        note = "glyph coverage could not be verified (fontTools unavailable or font has no cmap)"
    elif coverage_known:
        note = "glyph coverage verified for all non-space characters"
    else:
        note = "fontTools unavailable"
    info = {
        "font_family": primary,
        "font_families": selected,
        "font_stack": font_stack,
        "requested": req_tokens or latin_req or cjk_req,
        "requested_missing": requested_missing,
        "coverage_known": coverage_known,
        "missing_chars": missing_chars,
        "missing_glyphs": missing_chars,
        "unverified_chars": unverified_chars,
        "note": note,
        "records": records,
    }
    return font_stack, primary, info, coverage_known, note


# --------------------------------------------------------------------------- #
# correction schema helpers
# --------------------------------------------------------------------------- #
NEW_KEYS = ("new", "new_text", "corrected", "correction", "replacement",
            "replacement_text", "target_text", "after", "value", "correct",
            "to", "text")
OLD_KEYS = ("old", "old_text", "before", "current", "original",
            "original_text", "from", "src", "find", "wrong", "source_text")
ZH_KEYS = ("zh", "chinese", "cn", "zh_text", "new_zh", "text_zh",
           "target_zh", "translation_zh")
EN_KEYS = ("en", "english", "en_text", "new_en", "text_en",
           "target_en", "translation_en")


def _as_text(v):
    if isinstance(v, str):
        return v if v.strip() else None
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, dict):
        for k in ("text", "value", "label", "content", "new", "after"):
            t = _as_text(v.get(k))
            if t is not None:
                return t
    return None


def _first_text(mapping, keys):
    if not isinstance(mapping, dict):
        return None
    for k in keys:
        t = _as_text(mapping.get(k))
        if t is not None:
            return t
    return None


def _lang_pair(entry):
    maps = [entry]
    for key in ("new", "text", "translations", "translation", "bilingual", "target"):
        v = entry.get(key)
        if isinstance(v, dict):
            maps.append(v)
    for m in maps:
        zh = _first_text(m, ZH_KEYS)
        en = _first_text(m, EN_KEYS)
        if zh or en:
            return zh, en
    return None, None


def _old_text(entry):
    t = _first_text(entry, OLD_KEYS)
    if t is not None:
        return t
    # In schemas like {"text": "Temprature", "zh": "...", "en": "..."}, or
    # {"text": "Temprature", "new": "Temperature"}, "text" is the source.
    zh, en = _lang_pair(entry)
    has_new_key = any(k in entry and k != "text" for k in NEW_KEYS)
    if zh or en or has_new_key:
        for k in ("text", "label"):
            v = _as_text(entry.get(k))
            if v is None or not v.strip():
                continue
            same_as_new = False
            for nk in NEW_KEYS:
                if nk == "text":
                    continue
                nv = entry.get(nk)
                if isinstance(nv, str) and nv.strip() == v.strip():
                    same_as_new = True
                    break
            if not same_as_new:
                return v
    return None


def _explicit_new(entry):
    old = _old_text(entry)
    for k in NEW_KEYS:
        v = entry.get(k)
        if k == "text" and old is not None and isinstance(v, str) and v.strip() == old.strip():
            continue
        if isinstance(v, dict):
            zh = _first_text(v, ZH_KEYS)
            en = _first_text(v, EN_KEYS)
            if zh and en:
                return zh + "\n" + en
            if zh or en:
                return zh or en
            t = _as_text(v)
            if t is not None:
                return t
            continue
        t = _as_text(v)
        if t is not None:
            return t
    return None


def split_bilingual_string(s):
    lines = [ln.strip() for ln in str(s or "").splitlines() if ln.strip()]
    if len(lines) < 2:
        return None
    zh = next((ln for ln in lines if fk.contains_cjk(ln)), None)
    en = next((ln for ln in lines if not fk.contains_cjk(ln)), None)
    if zh and en:
        return zh, en
    if len(lines) == 2:
        return lines[0], lines[1]
    return lines[0], "\n".join(lines[1:])


def bilingual_pair(entry):
    zh, en = _lang_pair(entry)
    if zh and en:
        return zh, en
    new = _explicit_new(entry)
    if isinstance(new, str) and "\n" in new:
        return split_bilingual_string(new)
    return None


def pick_text(entry, language):
    """Resolve one correction entry into the exact requested output text."""
    zh, en = _lang_pair(entry)
    new = _explicit_new(entry)
    if language == "bilingual":
        if zh and en:
            return zh + "\n" + en
        if zh and isinstance(new, str) and new.strip() and new.strip() != en and not fk.contains_cjk(new):
            return zh + "\n" + new
        if en and isinstance(new, str) and new.strip() and new.strip() != zh and fk.contains_cjk(new):
            return new + "\n" + en
        if new:
            return new
        if zh:
            return zh
        if en:
            return en
    if language == "zh":
        if zh:
            return zh
        if new:
            pair = split_bilingual_string(new)
            return pair[0] if pair else new
        if en:
            return en
    if language == "en":
        if en:
            return en
        if new:
            pair = split_bilingual_string(new)
            return pair[1] if pair else new
        if zh:
            return zh
    raise ValueError("entry has no usable text")


def _cleanup_content(content, language, rec):
    """Honor the requested language without inventing translations."""
    content = (content or "").strip()
    if language == "en" and fk.contains_cjk(content):
        cleaned = fk.strip_cjk(content)
        cleaned = re.sub(r"\s{2,}", " ", cleaned)
        cleaned = re.sub(r"\s+([,.;:])", r"\1", cleaned).strip()
        if cleaned:
            content = cleaned
            rec["language_cleanup"] = "removed CJK characters because no English text was supplied"
        else:
            rec["language_violation"] = "English mode requested but only CJK text was supplied"
    if language == "zh" and content and not fk.contains_cjk(content):
        rec["zh_missing"] = True
    if language == "bilingual":
        if "\n" not in content:
            rec["bilingual_incomplete"] = True
    return content


# --------------------------------------------------------------------------- #
# hashing / target lookup
# --------------------------------------------------------------------------- #
def non_text_hash(doc, skip_ids=()):
    items = []
    for el in doc.root.iter():
        tag = fk.local_name(el.tag)
        if tag in ("text", "tspan", "defs", "style", "metadata", "title", "desc"):
            continue
        if el.get("id") in skip_ids:
            continue
        items.append((tag, el.get("id") or "",
                      json.dumps(sorted(el.attrib.items()), ensure_ascii=False)))
    return fk.sha256_bytes(json.dumps(items, ensure_ascii=False).encode("utf-8")), len(items)


def text_hash_except(doc, target_els):
    items = []
    for el in doc.root.iter():
        if fk.local_name(el.tag) != "text":
            continue
        if any(el is t for t in target_els):
            continue
        items.append(("".join(el.itertext()), json.dumps(sorted(el.attrib.items()), ensure_ascii=False)))
    return fk.sha256_bytes(json.dumps(items, ensure_ascii=False).encode("utf-8"))


def _parse_bbox_entry(entry, vw, vh):
    raw = None
    for k in ("bbox", "box", "rect", "region", "position", "location"):
        v = entry.get(k) if isinstance(entry, dict) else None
        if isinstance(v, dict) or (isinstance(v, (list, tuple)) and len(v) >= 4):
            raw = v
            break
    if raw is None:
        return None
    try:
        if isinstance(raw, dict):
            if all(k in raw for k in ("x", "y", "w", "h")):
                x, y, w, h = (float(raw[k]) for k in ("x", "y", "w", "h"))
                box = [x, y, x + w, y + h]
            elif all(k in raw for k in ("x", "y", "width", "height")):
                x, y, w, h = (float(raw[k]) for k in ("x", "y", "width", "height"))
                box = [x, y, x + w, y + h]
            elif all(k in raw for k in ("x0", "y0", "x1", "y1")):
                box = [float(raw[k]) for k in ("x0", "y0", "x1", "y1")]
            elif all(k in raw for k in ("left", "top", "right", "bottom")):
                box = [float(raw[k]) for k in ("left", "top", "right", "bottom")]
            else:
                return None
        else:
            box = [float(x) for x in list(raw)[:4]]
    except Exception:
        return None
    is_xyxy_dict = isinstance(raw, dict) and (
        all(k in raw for k in ("x0", "y0", "x1", "y1")) or
        all(k in raw for k in ("left", "top", "right", "bottom")))
    # A four-number list can mean [x, y, w, h].  If the second corner is
    # behind the first in either axis, reinterpret it as width/height.
    if not is_xyxy_dict and (box[2] <= box[0] or box[3] <= box[1]):
        x0, y0, w, h = box
        box = [x0, y0, x0 + abs(w), y0 + abs(h)]
    if max(abs(v) for v in box) <= 1.0 and (vw > 2 or vh > 2):
        box = [box[0] * vw, box[1] * vh, box[2] * vw, box[3] * vh]
    if box[2] < box[0]:
        box[0], box[2] = box[2], box[0]
    if box[3] < box[1]:
        box[1], box[3] = box[3], box[1]
    return box


def find_target(doc, entry):
    eid = None
    for k in ("id", "target", "element_id", "label_id", "text_id", "target_id"):
        v = entry.get(k)
        if isinstance(v, (str, int)):
            eid = str(v)
            break
    if eid:
        eid = eid.lstrip("#")
        el = doc.get_element_by_id(eid)
        if el is not None:
            if fk.local_name(el.tag) == "text":
                return el, "id"
            inner = [x for x in el.iter() if fk.local_name(x.tag) == "text"]
            if len(inner) == 1:
                return inner[0], "id-parent"
    old = _old_text(entry)
    texts = doc.texts()
    if old:
        norm = lambda s: re.sub(r"\s+", " ", s or "").strip()
        hits = [t["element"] for t in texts if norm(t["text"]) == norm(old)]
        if len(hits) == 1:
            return hits[0], "exact-text"
        if hits:
            return hits[0], "exact-text-ambiguous"
        old_sig = fk.text_signature(old)
        hits = [t["element"] for t in texts if fk.text_signature(t["text"]) == old_sig]
        if len(hits) == 1:
            return hits[0], "markup-insensitive-text"
    vx, vy, vw, vh = doc.size["viewbox"]
    box = _parse_bbox_entry(entry, vw, vh)
    if box:
        hits = []
        for t in texts:
            bb = t["bbox"]
            if not bb:
                continue
            cx, cy = (bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0
            inter = _bbox_intersection(bb, box)
            area = max(1e-9, (bb[2] - bb[0]) * (bb[3] - bb[1]))
            if (box[0] <= cx <= box[2] and box[1] <= cy <= box[3]) or inter / area > 0.5:
                hits.append((inter, t["element"]))
        if hits:
            hits.sort(key=lambda x: -x[0])
            if len(hits) == 1 or hits[0][0] > hits[1][0]:
                return hits[0][1], "bbox"
    return None, None


def _bbox_intersection(a, b):
    if not a or not b:
        return 0.0
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    return max(0.0, x1 - x0) * max(0.0, y1 - y0)


def _overlap_ratio(a, b):
    inter = _bbox_intersection(a, b)
    if inter <= 0:
        return 0.0
    aa = max(1e-9, (a[2] - a[0]) * (a[3] - a[1]))
    bb = max(1e-9, (b[2] - b[0]) * (b[3] - b[1]))
    return inter / min(aa, bb)


# --------------------------------------------------------------------------- #
# text layout
# --------------------------------------------------------------------------- #
def _content_pair(content, language):
    if language != "bilingual" or "\n" not in (content or ""):
        return None
    first, rest = content.split("\n", 1)
    first, rest = first.strip(), rest.strip()
    if not first or not rest:
        return None
    return first, rest


def _build_lines(content, language, max_w, size, ratio, script_scale=0.72):
    lines = []
    pair = _content_pair(content, language)
    if pair:
        for wl in fk.wrap_markup_lines(pair[0], max_w, size, script_scale):
            if wl["runs"]:
                lines.append({"runs": wl["runs"], "text": wl["text"], "width": wl["width"],
                              "size": size, "role": "primary"})
        for wl in fk.wrap_markup_lines(pair[1], max_w, size * ratio, script_scale):
            if wl["runs"]:
                lines.append({"runs": wl["runs"], "text": wl["text"], "width": wl["width"],
                              "size": size * ratio, "role": "secondary"})
    else:
        for para in (content or "").split("\n"):
            if not para.strip():
                continue
            for wl in fk.wrap_markup_lines(para, max_w, size, script_scale):
                if wl["runs"]:
                    lines.append({"runs": wl["runs"], "text": wl["text"], "width": wl["width"],
                                  "size": size, "role": "primary"})
    if not lines:
        txt = fk.plain_text(content or "")
        lines.append({"runs": [(txt, None)], "text": txt, "width": 0.0,
                      "size": size, "role": "primary"})
    return lines


def _line_gaps(lines):
    gaps = [0.0]
    for i in range(1, len(lines)):
        gaps.append(0.25 * lines[i - 1]["size"] + 0.94 * lines[i]["size"])
    return gaps


def _block_height(lines):
    if not lines:
        return 0.0
    gaps = _line_gaps(lines)
    return 0.80 * lines[0]["size"] + sum(gaps) + 0.25 * lines[-1]["size"]


def apply_text(doc, el, lines, font_stack, base_size):
    """Replace text children; one x reset per line, scripts stay inline."""
    for c in list(el):
        el.remove(c)
    el.text = None
    raw_x = el.get("x", "0")
    gaps = _line_gaps(lines)
    for i, line in enumerate(lines):
        for j, (txt, script) in enumerate(line["runs"]):
            attrs = {}
            if i > 0 and j == 0:
                attrs["x"] = raw_x
                attrs["dy"] = f"{gaps[i]:.4f}"
            fs = line["size"] * (0.72 if script else 1.0)
            attrs["font-size"] = f"{fs:.4f}"
            if script:
                attrs["baseline-shift"] = script
            ts = fk.ET.SubElement(el, f"{{{fk.SVG_NS}}}tspan", attrs)
            ts.text = txt
    fk.set_style_prop(el, "font-family", font_stack)
    fk.set_style_prop(el, "font-size", f"{base_size:.4f}px")


def _is_rotated(doc, el):
    cur = el
    while cur is not None:
        tr = cur.get("transform") or ""
        if re.search(r"rotate\s*\(", tr):
            return True
        cur = doc.parent.get(cur)
    if el.get("rotate"):
        return True
    props = doc.computed(el)
    wm = str(props.get("writing-mode", "")).lower()
    return wm.startswith(("vertical", "tb"))


def _find_container(doc, text_info, size):
    vx, vy, vw, vh = doc.size["viewbox"]
    ax, ay = text_info["x"], text_info["y"] - 0.25 * size
    best = None
    for r in doc.iter("rect"):
        bb = doc.bbox(r)
        if not bb:
            continue
        x0, y0, x1, y1 = bb
        w, h = x1 - x0, y1 - y0
        if w <= 0 or h <= 0:
            continue
        if w >= 0.98 * vw and h >= 0.98 * vh:
            continue
        if w < 2.2 * size or h < 2.2 * size:
            continue
        if not (x0 - 0.5 <= ax <= x1 + 0.5 and y0 - 0.5 <= ay <= y1 + 0.5):
            continue
        area = w * h
        if best is None or area < best[0]:
            best = (area, (x0, y0, x1, y1))
    return best[1] if best else None


def layout_text(doc, el, content, language, font_stack, min_pt=6.0,
                secondary_ratio=0.82):
    """Wrap, shrink to fit the enclosing box/canvas, align and clamp one label."""
    text_info = None
    for t in doc.texts():
        if t["element"] is el:
            text_info = t
            break
    if text_info is None:
        raise ValueError("text element vanished")
    size = text_info["size_user"]
    size_pt = text_info["size_pt"]
    vx, vy, vw, vh = doc.size["viewbox"]
    x, y = text_info["x"], text_info["y"]
    anchor = text_info["anchor"]
    rotated = _is_rotated(doc, el)
    container = None if rotated else _find_container(doc, text_info, size)
    bounds = container if container else (vx, vy, vx + vw, vy + vh)
    left, top, right, bottom = bounds
    pad_x = max(2.0, min(0.02 * vw, 0.04 * (right - left)))
    pad_y = max(2.0, min(0.02 * vh, 0.04 * (bottom - top)))
    if rotated:
        max_w = max(12.0, 2.0 * min(y - top, bottom - y) - pad_y)
    elif anchor == "middle":
        max_w = 2.0 * min(x - left, right - x) - pad_x
    elif anchor == "end":
        max_w = x - left - pad_x
    else:
        max_w = right - x - pad_x
    max_w = max(12.0, max_w)
    max_h = max(12.0, (bottom - top) - 2.0 * pad_y)

    guard = 0
    while True:
        lines = _build_lines(content, language, max_w, size, secondary_ratio)
        max_lw = max(l["width"] for l in lines)
        bh = _block_height(lines)
        over_x = max_lw > max_w + 0.25
        over_h = bh > max_h + 0.25
        if (not over_x and not over_h) or size_pt <= min_pt + 1e-6 or guard >= 20:
            break
        scale = 0.94
        if over_x and max_lw > 0:
            scale = min(scale, max_w / max_lw)
        if over_h and bh > 0:
            scale = min(scale, max_h / bh)
        scale = max(0.70, min(0.96, scale))
        if size_pt > 0 and size_pt * scale < min_pt:
            scale = max(0.70, min_pt / size_pt)
        if scale >= 0.999:
            break
        size *= scale
        size_pt *= scale
        guard += 1

    apply_text(doc, el, lines, font_stack, size)
    moved = 0.0
    if not rotated:
        raw_y = doc._num_first(el.get("y"), 0.0)
        m = doc.ctm(el)
        sy = math.hypot(m[2], m[3]) if len(m) > 3 else 1.0
        sy = sy if sy > 1e-6 else 1.0
        for _ in range(2):
            bb = doc.bbox(el)
            if not bb:
                break
            top_lim, bot_lim = top + pad_y, bottom - pad_y
            delta = 0.0
            if bb[3] > bot_lim + 0.25:
                delta = bot_lim - bb[3]
            if bb[1] + delta < top_lim - 0.25:
                delta = top_lim - bb[1]
            if abs(delta) < 0.25:
                break
            raw_y += delta / sy
            el.set("y", f"{raw_y:.4f}")
            moved += delta / sy

    bb = doc.bbox(el)
    tol = max(0.75, 0.01 * size)
    if bb:
        overflow_x = bb[0] < left - tol or bb[2] > right + tol
        overflow_y = bb[1] < top - tol or bb[3] > bottom + tol
    else:
        overflow_x = overflow_y = True
    roles = [l["role"] for l in lines]
    return {
        "lines": [l["text"] for l in lines],
        "line_sizes": [round(l["size"], 3) for l in lines],
        "line_roles": roles,
        "font_size_pt": round(size_pt, 2),
        "secondary_size_pt": round(size_pt * secondary_ratio, 2) if "secondary" in roles else None,
        "max_width": round(max_w, 2),
        "max_width_source": "enclosing-rect" if container else "canvas",
        "container": [round(v, 2) for v in container] if container else None,
        "bounds": [round(v, 2) for v in bounds],
        "bbox": [round(v, 2) for v in bb] if bb else None,
        "block_height": round(_block_height(lines), 2),
        "rotated": bool(rotated),
        "moved_y": round(moved, 2),
        "wrap_count": len(lines),
        "overflow_x": bool(overflow_x),
        "overflow_y": bool(overflow_y),
        "fit_shrinks": guard,
        "base_font_size_pt": round(text_info["size_pt"], 2),
    }


def _resolve_overlaps(doc, applied, rec_by_el, iterations=4):
    """Move only target annotations, preferring a collision-free candidate."""
    moved = 0
    for _ in range(iterations):
        texts = doc.texts()
        pair = None
        for i in range(len(texts)):
            for j in range(i + 1, len(texts)):
                if _overlap_ratio(texts[i]["bbox"], texts[j]["bbox"]) > 0.12:
                    if (texts[i]["element"] is not None and id(texts[i]["element"]) in rec_by_el) or \
                       (texts[j]["element"] is not None and id(texts[j]["element"]) in rec_by_el):
                        pair = (texts[i], texts[j])
                        break
            if pair:
                break
        if pair is None:
            break
        a, b = pair
        target = a if id(a["element"]) in rec_by_el else b
        other = b if target is a else a
        rec = rec_by_el[id(target["element"])]
        if rec.get("rotated"):
            break
        bb = target["bbox"]
        ob = other["bbox"]
        if not bb or not ob:
            break
        w, h = bb[2] - bb[0], bb[3] - bb[1]
        step = h * 1.15 + 2.0
        side = w * 0.5 + 2.0
        candidates = [(0.0, -step), (0.0, step), (side, 0.0), (-side, 0.0)]
        bounds = rec.get("bounds") or list(doc.size["viewbox"])
        left, top, right, bottom = bounds
        tol = max(0.75, 0.01 * (rec.get("line_sizes") or [10])[0])
        applied_move = None
        for dx, dy in candidates:
            test = (bb[0] + dx, bb[1] + dy, bb[2] + dx, bb[3] + dy)
            if test[0] < left - tol or test[2] > right + tol or test[1] < top - tol or test[3] > bottom + tol:
                continue
            if any(o["element"] is not target["element"] and
                   _overlap_ratio(test, o["bbox"]) > 0.08 for o in texts):
                continue
            applied_move = (dx, dy)
            break
        if applied_move is None:
            rec["overlap_unresolved"] = True
            break
        dx, dy = applied_move
        el = target["element"]
        m = doc.ctm(el)
        sx = math.hypot(m[0], m[1]) if len(m) > 1 else 1.0
        sy = math.hypot(m[2], m[3]) if len(m) > 3 else 1.0
        sx = sx if sx > 1e-6 else 1.0
        sy = sy if sy > 1e-6 else 1.0
        raw_x = doc._num_first(el.get("x"), 0.0) + dx / sx
        raw_y = doc._num_first(el.get("y"), 0.0) + dy / sy
        el.set("x", f"{raw_x:.4f}")
        el.set("y", f"{raw_y:.4f}")
        rec["moved_x"] = round(rec.get("moved_x", 0.0) + dx, 2)
        rec["moved_y"] = round(rec.get("moved_y", 0.0) + dy, 2)
        moved += 1
    # refresh bboxes and overflow flags after any move
    for rec, el in applied:
        bb = doc.bbox(el)
        rec["bbox"] = [round(v, 2) for v in bb] if bb else None
        bounds = rec.get("bounds")
        if bb and bounds:
            tol = max(0.75, 0.01 * rec.get("font_size_pt", 6.0) / max(1e-6, doc.size["pt_per_unit"]))
            rec["overflow_x"] = bb[0] < bounds[0] - tol or bb[2] > bounds[2] + tol
            rec["overflow_y"] = bb[1] < bounds[1] - tol or bb[3] > bounds[3] + tol
    return moved


# --------------------------------------------------------------------------- #
# case parsing
# --------------------------------------------------------------------------- #
def resolve_corrections(case):
    raw = []
    for key in ("corrections", "labels", "text_fixes", "replacements",
                "text_corrections", "edits", "translations", "label_corrections",
                "text_updates", "text_items", "targets"):
        v = fk.case_get(case, key)
        if isinstance(v, list):
            raw.extend(x for x in v if isinstance(x, dict))
        elif isinstance(v, dict):
            for k, x in v.items():
                if isinstance(x, dict):
                    e = dict(x)
                    if "id" not in e:
                        e["id"] = k
                    # A mapping keyed by source text (e.g. translations) is
                    # still usable as the old text if the key is not an id.
                    if not any(e.get(ok) for ok in OLD_KEYS):
                        e["old"] = k
                    raw.append(e)
    glossary = fk.case_get(case, "glossary", "terms", "dictionary") or {}
    if isinstance(glossary, dict):
        for term, pair in glossary.items():
            if isinstance(pair, dict) and (pair.get("zh") or pair.get("en")):
                e = {"old": term, "zh": pair.get("zh"), "en": pair.get("en"),
                     "glossary": True, "optional": True}
                if pair.get("id"):
                    e["id"] = pair.get("id")
                raw.append(e)
            elif isinstance(pair, (list, tuple)) and len(pair) == 2:
                raw.append({"old": term, "zh": pair[0], "en": pair[1],
                            "glossary": True, "optional": True})
    elif isinstance(glossary, list):
        for pair in glossary:
            if isinstance(pair, dict) and (pair.get("zh") or pair.get("en")):
                e = dict(pair)
                e.setdefault("old", pair.get("term") or pair.get("source") or pair.get("key"))
                e["optional"] = True
                raw.append(e)
    by_id = {}
    out = []
    seen = set()
    for e in raw:
        eid = None
        for k in ("id", "target", "element_id", "label_id", "text_id", "target_id"):
            if isinstance(e.get(k), (str, int)):
                eid = str(e.get(k)).lstrip("#")
                break
        if eid:
            e["id"] = eid
        old = _old_text(e)
        if eid and eid in by_id:
            cur = by_id[eid]
            for k, v in e.items():
                if cur.get(k) in (None, "") and v not in (None, ""):
                    cur[k] = v
            continue
        key = (str(eid or ""), str(old or ""))
        if key in seen:
            continue
        seen.add(key)
        out.append(e)
        if eid:
            by_id[eid] = e
    return out, glossary


def language_of(case):
    lang = fk.case_get(case, "language", "lang", "target_language",
                       "output_language", "target_lang", "output_lang", "version")
    return fk.normalize_language(lang)


# --------------------------------------------------------------------------- #
# processing: SVG
# --------------------------------------------------------------------------- #
def process_svg(figure, out_dir, entries, language, spec, min_pt, audit, result, val):
    doc = fk.SVGDocument(figure)
    nontext_before, n_nontext = non_text_hash(doc)
    resolved = []
    seen_el = {}
    rec_by_el = {}
    for i, entry in enumerate(entries):
        el, how = find_target(doc, entry)
        rec = {"index": i, "id": None, "match": how, "old": _old_text(entry), "status": "pending"}
        if el is None:
            if entry.get("optional"):
                continue
            rec.update({"status": "not_found",
                        "reason": "no text element matched the supplied id, text or bbox"})
            audit["corrections"].append(rec)
            continue
        if id(el) in seen_el:
            if entry.get("optional"):
                continue
            rec.update({"id": el.get("id"), "status": "skipped",
                        "reason": f"same target element as correction #{seen_el[id(el)]}"})
            audit["corrections"].append(rec)
            continue
        seen_el[id(el)] = i
        rec["id"] = el.get("id") or (str(entry.get("id")) if entry.get("id") is not None else None)
        resolved.append((i, entry, el, how, rec))
    target_els = [el for _i, _e, el, _h, _r in resolved]
    text_before = text_hash_except(doc, target_els)
    applied = []

    for i, entry, el, how, rec in resolved:
        before = "".join(el.itertext()).strip()
        rec["before"] = before
        if not rec.get("old"):
            rec["old"] = before
        try:
            content = pick_text(entry, language)
        except ValueError as exc:
            rec.update({"status": "skipped", "reason": str(exc)})
            audit["corrections"].append(rec)
            continue
        content = _cleanup_content(content, language, rec)
        if not content:
            rec.update({"status": "skipped", "reason": "resolved text is empty"})
            audit["corrections"].append(rec)
            continue
        font_stack, primary, finfo, coverage_known, note = choose_font_stack_for(
            fk.plain_text(content), spec)
        rec.update({
            "font_family": primary,
            "font_families": finfo["font_families"],
            "font_stack": font_stack,
            "font_note": note,
            "coverage_known": coverage_known,
            "missing_chars": finfo["missing_chars"],
            "unverified_chars": finfo["unverified_chars"],
            "requested_missing": finfo["requested_missing"],
        })
        try:
            meta = layout_text(doc, el, content, language, font_stack, min_pt=min_pt)
        except Exception as exc:  # noqa: BLE001
            rec.update({"status": "layout_failed", "reason": str(exc)})
            audit["corrections"].append(rec)
            continue
        rec.update(meta)
        rec["font_family"] = primary
        rec["after"] = content
        rec["language"] = language
        rec["status"] = "applied"
        actual = "".join(el.itertext())
        expected_sig = fk.text_signature(content)
        actual_sig = fk.text_signature(actual)
        rec["text_fidelity"] = expected_sig == actual_sig
        rec["symbols_before"] = fk.symbol_inventory(before)
        rec["symbols_after"] = fk.symbol_inventory(actual)
        rec["symbols_preserved"] = rec["text_fidelity"]
        if not rec["text_fidelity"]:
            rec["fidelity_detail"] = f"expected {expected_sig!r}, got {actual_sig!r}"
            val.check(f"text-fidelity:{i}", False, rec["fidelity_detail"])
        if rec.get("overflow_x") or rec.get("overflow_y"):
            val.check(f"text-overflow:{i}", False,
                      f"bbox {rec.get('bbox')} outside bounds {rec.get('bounds')}")
        if rec.get("bilingual_incomplete"):
            val.warn(f"bilingual-incomplete:{i}", False,
                     "only one language was supplied for bilingual mode")
        if rec.get("language_cleanup"):
            val.warn(f"language-cleanup:{i}", False, rec["language_cleanup"])
        if rec.get("language_violation"):
            val.warn(f"language-violation:{i}", False, rec["language_violation"])
        audit["corrections"].append(rec)
        applied.append((rec, el))
        rec_by_el[id(el)] = rec

    moved = _resolve_overlaps(doc, applied, rec_by_el)
    if moved:
        audit["overlap_moves"] = moved
    for rec, el in applied:
        if rec.get("overflow_x") or rec.get("overflow_y"):
            val.check(f"text-overflow:{rec['index']}", False,
                      f"bbox {rec.get('bbox')} outside bounds {rec.get('bounds')}")
    # unresolved text overlaps on target labels
    final_texts = doc.texts()
    unresolved = []
    for i in range(len(final_texts)):
        for j in range(i + 1, len(final_texts)):
            if (id(final_texts[i]["element"]) in rec_by_el or
                    id(final_texts[j]["element"]) in rec_by_el):
                if _overlap_ratio(final_texts[i]["bbox"], final_texts[j]["bbox"]) > 0.18:
                    unresolved.append((final_texts[i]["id"], final_texts[j]["id"]))
    if unresolved:
        audit["overlap_unresolved"] = len(unresolved)
        val.check("text-overlap-resolved", False, f"{len(unresolved)} target overlap(s) remain")

    nontext_after, n_after = non_text_hash(doc)
    text_after = text_hash_except(doc, target_els)
    val.check("non-text-preserved", nontext_before == nontext_after,
              f"{n_nontext} vs {n_after} non-text elements")
    val.check("non-target-text-preserved", text_before == text_after,
              "a non-target text element changed")
    final_svg = os.path.join(out_dir, "figure.svg")
    doc.save(final_svg)
    png_info = {}
    try:
        render_dpi = int(fk.to_float(spec.get("dpi") or spec.get("png_dpi"), 300) or 300)
        png_info = fk.render_svg_to_png(final_svg, os.path.join(out_dir, "figure.png"),
                                        dpi=render_dpi)
    except Exception as exc:  # noqa: BLE001
        png_info = {"error": str(exc)}
        val.check("png-rendered", False, str(exc))
    artifacts = [fk.artifact_entry(final_svg, "svg", "corrected text figure"),
                 fk.artifact_entry(os.path.join(out_dir, "figure.png"), "png",
                                   "preview rendered from final SVG")]
    preservation = {
        "mode": "svg",
        "non_text_elements": n_nontext,
        "non_text_preserved": nontext_before == nontext_after,
        "non_text_hash_before": nontext_before,
        "non_text_hash_after": nontext_after,
        "non_target_text_preserved": text_before == text_after,
        "non_target_text_hash_before": text_before,
        "non_target_text_hash_after": text_after,
    }
    result["render"] = {"renderer": png_info.get("renderer"), "dpi": png_info.get("dpi"),
                        "width_px": png_info.get("width_px"),
                        "height_px": png_info.get("height_px"),
                        "source": "figure.svg", "target": "figure.png",
                        "ok": "error" not in png_info and bool(png_info.get("renderer"))}
    return artifacts, preservation


# --------------------------------------------------------------------------- #
# processing: raster
# --------------------------------------------------------------------------- #
def _sample_background(im, box, fallback="#ffffff"):
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    pix = im.convert("RGB")
    pts = []
    for x in range(max(0, x0), min(pix.width, x1 + 1)):
        for y in (max(0, y0 - 1), max(0, y0), max(0, y1), min(pix.height - 1, y1 + 1)):
            if 0 <= y < pix.height:
                pts.append(pix.getpixel((x, y)))
    for y in range(max(0, y0), min(pix.height, y1 + 1)):
        for x in (max(0, x0 - 1), max(0, x0), max(0, x1), min(pix.width - 1, x1 + 1)):
            if 0 <= x < pix.width:
                pts.append(pix.getpixel((x, y)))
    if not pts:
        return fallback
    r = int(statistics.median(p[0] for p in pts))
    g = int(statistics.median(p[1] for p in pts))
    b = int(statistics.median(p[2] for p in pts))
    return fk.rgb_to_hex((r, g, b))


def _sample_foreground(im, box, bg, fallback="#222222"):
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    br, bgc, bb = fk.color_rgb(bg) or (255, 255, 255)
    pts = []
    pix = im.convert("RGB")
    for y in range(max(0, y0), min(pix.height, y1 + 1), max(1, (y1 - y0) // 60)):
        for x in range(max(0, x0), min(pix.width, x1 + 1), max(1, (x1 - x0) // 120)):
            r, g, b = pix.getpixel((x, y))
            if math.sqrt((r - br) ** 2 + (g - bgc) ** 2 + (b - bb) ** 2) > 70:
                pts.append((r, g, b))
    if not pts:
        return fallback
    return fk.rgb_to_hex(tuple(int(statistics.median(p[i] for p in pts)) for i in range(3)))


def process_raster(figure, out_dir, entries, language, spec, min_pt, audit, result, val):
    try:
        from PIL import Image, ImageChops, ImageDraw, ImageFont  # type: ignore
    except Exception as exc:  # noqa: BLE001
        result["status"] = "error"
        result["summary"] = f"Pillow missing for raster text edit: {exc}"
        result["missing"].append("Pillow")
        return [], {"mode": "raster", "error": str(exc)}
    original = Image.open(figure).convert("RGB")
    im = original.copy()
    W, H = im.size
    draw = ImageDraw.Draw(im)
    mask = Image.new("L", (W, H), 255)
    mask_draw = ImageDraw.Draw(mask)
    dpi = int(fk.to_float(spec.get("dpi") or spec.get("png_dpi"), 300) or 300)
    applied = 0
    boxes = []
    path_cache = {}
    for i, entry in enumerate(entries):
        rec = {"index": i, "id": entry.get("id"), "match": None,
               "old": _old_text(entry), "before": _old_text(entry), "status": "pending"}
        box = _parse_bbox_entry(entry, W, H)
        if not box:
            if entry.get("optional"):
                continue
            rec.update({"status": "skipped", "reason": "raster correction needs a bbox"})
            audit["corrections"].append(rec)
            continue
        x0, y0, x1, y1 = [int(round(v)) for v in box]
        x0, y0 = max(0, min(W - 1, x0)), max(0, min(H - 1, y0))
        x1, y1 = max(x0 + 1, min(W, x1)), max(y0 + 1, min(H, y1))
        rec["bbox"] = [x0, y0, x1, y1]
        rec["match"] = "bbox"
        try:
            content = pick_text(entry, language)
        except ValueError as exc:
            rec.update({"status": "skipped", "reason": str(exc)})
            audit["corrections"].append(rec)
            continue
        content = _cleanup_content(content, language, rec)
        if not content:
            rec.update({"status": "skipped", "reason": "resolved text is empty"})
            audit["corrections"].append(rec)
            continue
        font_stack, primary, finfo, coverage_known, note = choose_font_stack_for(
            fk.plain_text(content), spec)
        need = {c for c in fk.plain_text(content) if not c.isspace()}
        path = None
        actual_family = primary
        full_cover = False
        idx = font_index()
        for fam in finfo["font_families"]:
            g = idx.get(fam.lower())
            cps = g.get("codepoints") if g else None
            if cps and all(ord(c) in cps for c in need):
                path = g["record"].get("path")
                actual_family = g["family"]
                full_cover = True
                break
        if not path:
            for g in idx.values():
                cps = g.get("codepoints")
                if cps and all(ord(c) in cps for c in need):
                    path = g["record"].get("path")
                    actual_family = g["family"]
                    full_cover = True
                    break
        if not path:
            for fam in finfo["font_families"]:
                r = finfo["records"].get(fam)
                if r and r.get("path"):
                    path = r["path"]
                    actual_family = fam
                    break
        if not path:
            for r in fonts():
                if r.get("path"):
                    path = r["path"]
                    break
        if actual_family != primary:
            font_stack = _css_family(actual_family) + ", sans-serif"

        def get_font(px):
            key = (path, max(1, int(round(px))))
            if key not in path_cache:
                try:
                    path_cache[key] = ImageFont.truetype(path, key[1]) if path else ImageFont.load_default()
                except Exception:
                    path_cache[key] = ImageFont.load_default()
            return path_cache[key]

        def actual_line_width(line):
            total = 0.0
            for txt, script in line["runs"]:
                fs = line["size"] * (0.72 if script else 1.0)
                total += draw.textlength(txt, font=get_font(fs))
            return total

        bg = entry.get("background") or _sample_background(original, (x0, y0, x1, y1))
        fg = entry.get("color") or entry.get("fill") or _sample_foreground(original, (x0, y0, x1, y1), bg)
        max_w, max_h = max(4.0, (x1 - x0) - 6.0), max(4.0, (y1 - y0) - 6.0)
        size = float(fk.to_float(entry.get("font_size"), max(8.0, (y1 - y0) * 0.62)) or 8.0)
        min_px = max(5.0, min_pt * 96.0 / 72.0)
        guard = 0
        while True:
            lines = _build_lines(content, language, max_w, size, 0.82)
            max_lw = max(actual_line_width(l) for l in lines)
            bh = _block_height(lines)
            if (max_lw <= max_w and bh <= max_h) or size <= min_px or guard >= 20:
                break
            size *= 0.94
            guard += 1
        overflow_x = max(actual_line_width(l) for l in lines) > max_w + 0.25
        overflow_y = _block_height(lines) > max_h + 0.25
        draw.rectangle([x0, y0, x1, y1], fill=bg)
        mask_draw.rectangle([max(0, x0 - 1), max(0, y0 - 1), min(W, x1 + 1), min(H, y1 + 1)], fill=0)
        anchor = str(entry.get("text_anchor") or entry.get("align") or "start").lower()
        block_h = _block_height(lines)
        y_top = y0 + max(2.0, ((y1 - y0) - block_h) / 2.0)
        line_boxes = []
        for li, line in enumerate(lines):
            if li > 0:
                prev = lines[li - 1]["size"]
                y_top += 1.05 * prev + 0.14 * line["size"]
            widths = []
            for txt, script in line["runs"]:
                fs = line["size"] * (0.72 if script else 1.0)
                fnt = get_font(fs)
                widths.append(draw.textlength(txt, font=fnt))
            total_w = sum(widths)
            if anchor in ("middle", "center"):
                x_cur = x0 + ((x1 - x0) - total_w) / 2.0
            elif anchor in ("end", "right"):
                x_cur = x1 - 2.0 - total_w
            else:
                x_cur = x0 + 2.0
            for (txt, script), tw in zip(line["runs"], widths):
                fs = line["size"] * (0.72 if script else 1.0)
                fnt = get_font(fs)
                y_draw = y_top
                if script == "super":
                    y_draw -= 0.16 * line["size"]
                elif script == "sub":
                    y_draw += 0.38 * line["size"]
                draw.text((x_cur, y_draw), txt, font=fnt, fill=fg)
                x_cur += tw
            line_boxes.append([round(x_cur, 2), round(y_top, 2)])
        boxes.append((x0, y0, x1, y1))
        actual_families = [actual_family] if actual_family != primary else finfo["font_families"]
        actual_note = note
        if actual_family != primary:
            actual_note += f"; raster uses {actual_family}" + (" for full glyph coverage" if full_cover else "")
            coverage_known = bool(full_cover)
        rec.update({
            "status": "applied", "after": content, "language": language,
            "font_family": actual_family, "font_families": actual_families,
            "font_stack": font_stack, "font_note": actual_note,
            "requested_font_stack": finfo["font_stack"],
            "coverage_known": coverage_known, "missing_chars": finfo["missing_chars"],
            "unverified_chars": finfo["unverified_chars"],
            "requested_missing": finfo["requested_missing"],
            "line_count": len(lines), "line_roles": [l["role"] for l in lines],
            "line_sizes": [round(l["size"], 2) for l in lines],
            "font_size_pt": round(size * 72.0 / max(1, dpi), 2),
            "bbox": [x0, y0, x1, y1], "background": bg, "foreground": fg,
            "overflow_x": bool(overflow_x), "overflow_y": bool(overflow_y),
            "text_fidelity": True, "fidelity_method": "exact runs drawn with installed font",
            "symbols_after": fk.symbol_inventory(fk.plain_text(content)),
            "symbols_preserved": None,
        })
        if overflow_x or overflow_y:
            val.check(f"raster-overflow:{i}", False,
                      f"bbox {[x0, y0, x1, y1]} too small for fitted text")
        if rec.get("language_cleanup"):
            val.warn(f"language-cleanup:{i}", False, rec["language_cleanup"])
        audit["corrections"].append(rec)
        applied += 1
    final_png = os.path.join(out_dir, "figure.png")
    im.save(final_png, "PNG", dpi=(dpi, dpi))
    diff = ImageChops.difference(original, im).convert("L")
    outside = Image.composite(diff, Image.new("L", (W, H), 0), mask)
    outside_changed = outside.getbbox() is not None
    val.check("raster-outside-bbox-unchanged", not outside_changed,
              "pixels outside edited bboxes changed")
    # Embed the corrected raster in an SVG wrapper so figure.svg exists too.
    buf = io.BytesIO()
    im.save(buf, "PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    mm_w, mm_h = W / dpi * 25.4, H / dpi * 25.4
    svg = (fk.svg_header(mm_w, mm_h, viewbox=f"0 0 {W} {H}") +
           f'<image x="0" y="0" width="{W}" height="{H}" '
           f'href="data:image/png;base64,{b64}" preserveAspectRatio="none"/>\n</svg>\n')
    final_svg = os.path.join(out_dir, "figure.svg")
    fk.write_text(final_svg, svg)
    artifacts = [fk.artifact_entry(final_svg, "svg", "raster correction wrapped for preview"),
                 fk.artifact_entry(final_png, "png", "raster label correction")]
    preservation = {
        "mode": "raster",
        "outside_bbox_unchanged": not outside_changed,
        "edited_bboxes": [list(b) for b in boxes],
    }
    result["render"] = {"renderer": "PIL", "dpi": dpi, "width_px": W, "height_px": H,
                        "source": "figure.png", "target": "figure.svg-wrapper", "ok": True}
    return artifacts, preservation


def build_font_report(audit, spec, requested):
    corr = audit.get("corrections") or []
    chosen = set()
    stacks = set()
    missing = {}
    unknown = set()
    requested_missing = set()
    for c in corr:
        for fam in c.get("font_families") or ([c.get("font_family")] if c.get("font_family") else []):
            if fam and fam != "sans-serif":
                chosen.add(fam)
        if c.get("font_stack"):
            stacks.add(c["font_stack"])
        if c.get("missing_chars"):
            missing[str(c.get("id") or c.get("index"))] = c["missing_chars"]
        if c.get("coverage_known") is False:
            unknown.add(c.get("font_stack") or c.get("font_family") or "unknown")
        for fam in c.get("requested_missing") or []:
            requested_missing.add(fam)
    return {
        "requested": requested,
        "installed_font_records": len(fonts()),
        "chosen_families": sorted(chosen),
        "chosen_stacks": sorted(stacks),
        "coverage_unknown_for": sorted(unknown),
        "missing_glyphs": missing,
        "requested_missing": sorted(requested_missing),
        "notes": "Coverage is checked against installed font cmap tables with fontTools; "
                 "unknown means fontTools/font cmap was unavailable.",
    }


# --------------------------------------------------------------------------- #
# entry point
# --------------------------------------------------------------------------- #
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("positional", nargs="*")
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
    result = fk.base_result(case, CHALLENGE_ID, status="error", summary="No text processed.")
    result["sources"].append(fk.source_entry(input_path, "case"))
    val = fk.Validation()
    if case.get("_case_read_error"):
        result["status"] = "error"
        result["summary"] = f"case.json is missing or unreadable: {case.get('_case_read_error')}"
        result["missing"].append("case.json")
        fk.finalize(result, out_dir, val, [])
        print("ERROR: case.json unreadable")
        return 1

    figure = None
    for key in ("figure", "svg", "image", "file", "input_figure", "source"):
        p = fk.resolve_path(fk.case_get(case, key), input_dir)
        if p and os.path.isfile(p):
            figure = p
            break
    if not figure:
        for ext in (".svg", ".xml", ".png", ".jpg", ".jpeg"):
            p = fk.find_in_dir(input_dir, (), (ext,))
            if ext == ".xml" and p and not fk.looks_like_svg(p):
                continue
            if p and os.path.basename(p).lower() != "case.json":
                figure = p
                break
    if not figure:
        result["status"] = "empty"
        result["summary"] = "No figure found."
        result["missing"].append("figure")
        fk.finalize(result, out_dir, val, [])
        print("EMPTY: no figure")
        return 0
    result["sources"].append(fk.source_entry(figure, "figure"))
    language = language_of(case)
    entries, glossary = resolve_corrections(case)
    spec = {}
    fs = fk.case_get(case, "font", "fonts", "typography",
                     "font_requirements", "font_spec", "typography_spec")
    if isinstance(fs, dict):
        spec.update(fs)
    elif isinstance(fs, str):
        spec["font_family"] = fs
    for k in ("font_family", "latin_font", "cjk_font", "min_font_pt", "bilingual_style",
              "dpi", "png_dpi"):
        v = fk.case_get(case, k)
        if v is not None:
            spec[k] = v
    min_pt = fk.to_float(spec.get("min_font_pt"), 6.0) or 6.0
    audit = {
        "schema": "bohrium-graphics/label-audit@1",
        "case_id": fk.case_id_of(case),
        "language": language,
        "mode": "svg" if fk.looks_like_svg(figure) else "raster",
        "corrections": [],
        "font_report": {},
    }
    result["language"] = language
    result["status"] = "partial"
    if audit["mode"] == "svg":
        artifacts, preservation = process_svg(figure, out_dir, entries, language, spec,
                                              min_pt, audit, result, val)
    else:
        artifacts, preservation = process_raster(figure, out_dir, entries, language, spec,
                                                 min_pt, audit, result, val)
        if result.get("status") == "error":
            audit["font_report"] = build_font_report(audit, spec, spec.get("font_family"))
            fk.finalize(result, out_dir, val, [])
            print("ERROR: raster dependency missing")
            return 1

    audit["font_report"] = build_font_report(audit, spec, spec.get("font_family"))
    fk.write_json(os.path.join(out_dir, "labels.json"), audit)
    fk.write_json(os.path.join(out_dir, "font_report.json"), audit["font_report"])
    artifacts += [fk.artifact_entry(os.path.join(out_dir, "labels.json"), "json", "label audit"),
                  fk.artifact_entry(os.path.join(out_dir, "font_report.json"), "json",
                                    "font discovery and glyph coverage report")]
    artifacts = [a for a in artifacts if a]

    corr = audit["corrections"]
    applied_count = sum(1 for c in corr if c.get("status") == "applied")
    total_count = len(corr)
    issues = {
        "total": total_count,
        "applied": applied_count,
        "not_found": sum(1 for c in corr if c.get("status") == "not_found"),
        "skipped": sum(1 for c in corr if c.get("status") == "skipped"),
        "layout_failed": sum(1 for c in corr if c.get("status") == "layout_failed"),
        "overflow": sum(1 for c in corr if c.get("overflow_x") or c.get("overflow_y")),
        "fidelity_failed": sum(1 for c in corr if c.get("status") == "applied" and c.get("text_fidelity") is False),
        "bilingual_incomplete": sum(1 for c in corr if c.get("bilingual_incomplete")),
        "language_cleanup": sum(1 for c in corr if c.get("language_cleanup")),
        "language_violation": sum(1 for c in corr if c.get("language_violation")),
        "zh_missing": sum(1 for c in corr if c.get("zh_missing")),
        "not_found_ids": [c.get("id") or c.get("index") for c in corr if c.get("status") == "not_found"],
    }
    result["label_audit"] = {
        "applied": applied_count, "total": total_count,
        "not_found": issues["not_found"], "skipped": issues["skipped"],
        "layout_failed": issues["layout_failed"], "overflow": issues["overflow"],
        "fidelity_failed": issues["fidelity_failed"],
    }
    result["issues_summary"] = issues
    result["preservation"] = preservation
    result["glossary_terms"] = len(glossary) if isinstance(glossary, (dict, list)) else 0
    result["change_records"] = [
        {"id": c.get("id"), "action": "replace_text", "language": language,
         "before": c.get("before"), "after": c.get("after"),
         "font_stack": c.get("font_stack"), "line_count": c.get("wrap_count") or c.get("line_count"),
         "bbox": c.get("bbox")}
        for c in corr if c.get("status") == "applied"
    ]
    missing_glyph = any(c.get("missing_chars") for c in corr)
    unknown_cov = any(c.get("coverage_known") is False for c in corr if c.get("status") == "applied")
    layout_bad = bool(issues["not_found"] or issues["skipped"] or issues["layout_failed"] or
                      issues["overflow"] or issues["fidelity_failed"] or
                      issues["bilingual_incomplete"] or issues["language_cleanup"] or
                      issues["language_violation"] or issues["zh_missing"] or
                      audit.get("overlap_unresolved"))
    if missing_glyph:
        result["uncertainty"].append("Some requested characters have no glyph in any installed font; "
                                     "see font_report.json missing_glyphs.")
    if unknown_cov:
        result["uncertainty"].append("Glyph coverage could not be verified for at least one label; "
                                     "see font_report.json coverage_unknown_for.")
    if audit.get("overlap_unresolved"):
        result["uncertainty"].append("One or more target labels still overlap another text; "
                                     "see labels.json overlap_unresolved.")
    if issues["bilingual_incomplete"]:
        result["uncertainty"].append("Some bilingual labels only supplied one language; "
                                     "the missing line was not invented.")
    if issues["language_violation"] or issues["zh_missing"]:
        result["uncertainty"].append("At least one label did not contain text in the requested "
                                     "language; the supplied text was kept and flagged.")
    if issues["not_found"]:
        result["uncertainty"].append("Some corrections did not match a target label; see labels.json.")
    if audit["mode"] == "raster":
        result["uncertainty"].append("Raster text was redrawn with an installed font; pixel-level "
                                     "typography inside the edited boxes cannot equal the original exactly.")
    render_ok = bool((result.get("render") or {}).get("ok"))
    result["summary"] = (
        f"Applied {applied_count}/{total_count} text corrections in {language} mode; "
        f"figure.svg + figure.png " + ("rendered" if render_ok else "PARTIAL (render failed)") +
        f"; non-target graphics preserved="
        f"{preservation.get('non_text_preserved', preservation.get('outside_bbox_unchanged', False))}."
    )
    if not corr:
        result["status"] = "empty"
        result["missing"].append("corrections")
        result["summary"] = "No applicable correction entries were found in case.json."
    else:
        result["status"] = "ok" if (val.ok and not missing_glyph and not unknown_cov and not layout_bad and applied_count > 0) else "partial"
    fk.finalize(result, out_dir, val, artifacts)
    print(json.dumps({"status": result["status"], "applied": applied_count,
                      "total": total_count, "validation_ok": val.ok,
                      "non_text_preserved": preservation.get("non_text_preserved",
                                                              preservation.get("outside_bbox_unchanged"))},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
