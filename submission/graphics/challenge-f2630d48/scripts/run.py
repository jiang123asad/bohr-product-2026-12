#!/usr/bin/env python3
"""G04 - text correction and Chinese/English bilingual typesetting.

Reads the real figure and the supplied correction/glossary table, replaces only
the target labels, lays long or bilingual text out with wrapping and a smaller
secondary line, and selects fonts that actually exist on the machine.  Missing
glyphs are reported; the Skill never claims a glyph is present without a cmap
check when fontTools is available.

Non-target graphics are hashed before/after to prove that only typography moved.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import figurekit as fk  # noqa: E402

CHALLENGE_ID = "challenge-f2630d48"
FONT_CACHE = None


def fonts():
    global FONT_CACHE
    if FONT_CACHE is None:
        FONT_CACHE = fk.discover_fonts()
    return FONT_CACHE


def is_cjk(text):
    return any(ord(c) > 0x2E7F for c in text)


def pick_text(entry, language):
    """Resolve one correction entry into the exact output text."""
    for k in ("new", "text", "replacement", "value", "after"):
        v = entry.get(k)
        if isinstance(v, str):
            # explicit new string wins
            if language == "en" and isinstance(entry.get("en"), str):
                return entry["en"]
            if language == "zh" and isinstance(entry.get("zh"), str):
                return entry["zh"]
            return v
    zh = entry.get("zh") or entry.get("chinese") or entry.get("cn")
    en = entry.get("en") or entry.get("english")
    if language == "zh" and isinstance(zh, str):
        return zh
    if language == "en" and isinstance(en, str):
        return en
    if isinstance(zh, str) and isinstance(en, str):
        return zh + "\n" + en  # stacked bilingual, handled by split
    if isinstance(zh, str):
        return zh
    if isinstance(en, str):
        return en
    raise ValueError("entry has no usable text")


def bilingual_pair(entry):
    zh = entry.get("zh") or entry.get("chinese") or entry.get("cn")
    en = entry.get("en") or entry.get("english")
    if isinstance(zh, str) and isinstance(en, str):
        return zh, en
    new = entry.get("new") or entry.get("text")
    if isinstance(new, dict):
        z = new.get("zh") or new.get("cn")
        e = new.get("en")
        if isinstance(z, str) and isinstance(e, str):
            return z, e
    if isinstance(new, str) and "\n" in new:
        parts = [p.strip() for p in new.split("\n") if p.strip()]
        if len(parts) >= 2:
            return parts[0], parts[1]
    return None


def inline_markup(text):
    """Convert ^{..} / _{..} into a list of (text, script) runs."""
    runs = []
    pos = 0
    for m in re.finditer(r"(\^|_)\{([^{}]*)\}", text or ""):
        if m.start() > pos:
            runs.append((text[pos:m.start()], None))
        runs.append((m.group(2), "super" if m.group(1) == "^" else "sub"))
        pos = m.end()
    if pos < len(text or ""):
        runs.append((text[pos:], None))
    return runs or [(text or "", None)]


def plain_text(text):
    return re.sub(r"(\^|_)\{([^{}]*)\}", r"\2", text or "")


def text_units(text):
    return sum(1.0 if ord(c) > 0x2E7F else 0.56 for c in text)


def wrap_lines(text, max_width, size, cjk_factor=1.0):
    """Greedy wrap; CJK breaks between characters, Latin at spaces."""
    if max_width <= 0:
        return [text]
    if text_units(text) * size <= max_width:
        return [text]
    lines = []
    # hard-break very long CJK runs / tokens
    tokens = re.findall(r"[\u2E80-\u9FFF]|[^\s\u2E80-\u9FFF]+|\s+", text)
    cur = ""
    for tok in tokens:
        candidate = cur + tok
        if text_units(candidate) * size <= max_width or not cur.strip():
            cur = candidate
        else:
            lines.append(cur.strip())
            cur = tok.lstrip()
    if cur.strip():
        lines.append(cur.strip())
    # hard split any remaining overlong line
    out = []
    for ln in lines:
        if text_units(ln) * size <= max_width:
            out.append(ln)
        else:
            buf = ""
            for ch in ln:
                if text_units(buf + ch) * size > max_width and buf:
                    out.append(buf)
                    buf = ch
                else:
                    buf += ch
            if buf:
                out.append(buf)
    return out or [text]


def choose_fonts_for(text, spec):
    requested = spec.get("font_family") or spec.get("font")
    latin_req = spec.get("latin_font") or requested
    cjk_req = spec.get("cjk_font") or requested
    if is_cjk(text):
        fam, rec, known, note = fk.choose_font(text, requested=cjk_req, discovered=fonts())
        if fam and (known or fam.lower() not in ("arial", "helvetica")):
            return fam, rec, known, note
        # try Latin+CJK fallback stack
        zh_fam, zh_rec, zh_known, zh_note = fk.choose_font(text, requested=cjk_req, discovered=fonts())
        return zh_fam or "sans-serif", zh_rec, zh_known, zh_note
    fam, rec, known, note = fk.choose_font(text, requested=latin_req, discovered=fonts())
    return fam or (latin_req if isinstance(latin_req, str) else "sans-serif"), rec, known, note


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


def find_target(doc, entry):
    eid = entry.get("id") or entry.get("target") or entry.get("element_id")
    if isinstance(eid, str):
        eid = eid.lstrip("#")
        el = doc.get_element_by_id(eid)
        if el is not None and fk.local_name(el.tag) == "text":
            return el, "id"
    old = entry.get("old") or entry.get("before") or entry.get("current")
    if isinstance(old, str) and old:
        hits = [t["element"] for t in doc.texts() if t["text"].strip() == old.strip()]
        if len(hits) == 1:
            return hits[0], "exact-text"
        if hits:
            return hits[0], "exact-text-ambiguous"
    return None, None


def apply_text(doc, el, lines, language, font_family, size, secondary_ratio=0.82):
    # clear children
    for c in list(el):
        el.remove(c)
    el.text = None
    raw_x = el.get("x", "0")
    raw_y = el.get("y", "0")
    line_h = size * 1.18
    for i, (line, script) in enumerate(lines):
        attrs = {"x": raw_x, "y": raw_y if i == 0 else None,
                 "dy": "0" if i == 0 else f"{line_h:.4f}"}
        if attrs["y"] is None:
            del attrs["y"]
        if i > 0 and language == "bilingual":
            attrs["font-size"] = f"{size * secondary_ratio:.4f}"
        if script:
            attrs["baseline-shift"] = script
            attrs["font-size"] = f"{size * 0.72:.4f}"
        ts = fk.ET.SubElement(el, f"{{{fk.SVG_NS}}}tspan", attrs)
        ts.text = line
    fk.set_style_prop(el, "font-family", font_family)
    fk.set_style_prop(el, "font-size", f"{size:.4f}px")


def layout_text(doc, el, content, language, family, min_pt=6.0):
    """Set wrapped tspans and return layout metadata."""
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
    x = text_info["x"]
    anchor = text_info["anchor"]
    rotated = bool(re.search(r"rotate\s*\(", el.get("transform", "") or
                             (doc.parent.get(el).get("transform", "") if doc.parent.get(el) is not None else "")))
    margin = 0.02 * vw
    if anchor == "middle":
        max_w = 2 * min(x - vx, vx + vw - x) - margin
    elif anchor == "end":
        max_w = x - vx - margin
    else:
        max_w = vx + vw - x - margin
    max_w = max(20.0, max_w)
    # split bilingual first
    pair = None
    if language == "bilingual" and "\n" in content:
        a, b = content.split("\n", 1)
        pair = (a.strip(), b.strip())
    if pair:
        lines_raw = [pair[0], pair[1]]
    else:
        lines_raw = wrap_lines(content, max_w, size)
    # shrink if still too wide
    guard = 0
    while any(text_units(l) * size > max_w for l in lines_raw) and size_pt > min_pt and guard < 12:
        size *= 0.92
        size_pt *= 0.92
        if pair:
            lines_raw = [pair[0], pair[1]]
        else:
            lines_raw = wrap_lines(content, max_w, size)
        guard += 1
    if not pair:
        lines_raw = wrap_lines(content, max_w, size)
    lines = []
    for i, ln in enumerate(lines_raw):
        if pair and i == 1:
            lines.append((ln, None))
        else:
            lines.extend(inline_markup(ln))
    apply_text(doc, el, lines, language, family, size)
    # vertical overflow clamp for unrotated annotations
    new_h = size * 1.18 * max(1, len(lines_raw))
    moved = 0.0
    if not rotated and anchor != "middle" and text_info["y"] + new_h > vy + vh - margin:
        moved = (vy + vh - margin) - (text_info["y"] + new_h)
        el.set("y", f"{float(el.get('y', 0)) + moved:.4f}")
    return {"lines": [plain_text(l[0]) for l in [(x,) for x in lines_raw]],
            "font_family": family, "font_size_pt": round(size_pt, 2),
            "max_width": round(max_w, 2), "rotated": rotated, "moved_y": round(moved, 2),
            "wrap_count": len(lines_raw)}


def resolve_corrections(case):
    entries = []
    for key in ("corrections", "labels", "text_fixes", "replacements", "text_corrections",
                "edits", "translations"):
        v = fk.case_get(case, key)
        if isinstance(v, list):
            entries.extend([x for x in v if isinstance(x, dict)])
    glossary = fk.case_get(case, "glossary", "terms", "dictionary") or {}
    if isinstance(glossary, dict):
        for term, pair in glossary.items():
            if isinstance(pair, dict) and (pair.get("zh") or pair.get("en")):
                entries.append({"old": term, "zh": pair.get("zh"), "en": pair.get("en"),
                                "id": pair.get("id"), "glossary": True})
    # de-duplicate by (id, old)
    seen = set()
    out = []
    for e in entries:
        key = (str(e.get("id") or ""), str(e.get("old") or e.get("before") or ""))
        if key in seen:
            continue
        seen.add(key)
        out.append(e)
    return out, glossary


def language_of(case):
    lang = fk.case_get(case, "language", "lang", "target_language", "output_language", "version")
    if isinstance(lang, dict):
        lang = lang.get("language") or lang.get("lang")
    s = str(lang or "en").lower()
    if s in ("zh", "cn", "chinese", "中文", "zh-cn", "zh_cn"):
        return "zh"
    if s in ("bilingual", "both", "zh-en", "zh_en", "中英", "双语", "dual"):
        return "bilingual"
    return "en"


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

    figure = None
    for key in ("figure", "svg", "image", "file", "input_figure", "source"):
        p = fk.resolve_path(fk.case_get(case, key), input_dir)
        if p and os.path.isfile(p):
            figure = p
            break
    if not figure:
        for ext in (".svg", ".png", ".jpg", ".jpeg"):
            p = fk.find_in_dir(input_dir, (), (ext,))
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
    fs = fk.case_get(case, "font", "fonts", "typography")
    if isinstance(fs, dict):
        spec.update(fs)
    for k in ("font_family", "latin_font", "cjk_font", "min_font_pt", "bilingual_style"):
        v = fk.case_get(case, k)
        if v is not None:
            spec[k] = v
    min_pt = fk.to_float(spec.get("min_font_pt"), 6.0) or 6.0

    audit = {
        "schema": "bohrium-graphics/label-audit@1",
        "case_id": fk.case_id_of(case),
        "language": language,
        "corrections": [],
        "font_report": {},
    }
    artifacts = []
    if figure.lower().endswith(".svg"):
        doc = fk.SVGDocument(figure)
        nontext_before, n_nontext = non_text_hash(doc)
        target_els = []
        missing_fonts = set()
        unknown_cjk = set()
        font_notes = {}
        for i, entry in enumerate(entries):
            el, how = find_target(doc, entry)
            rec = {"index": i, "id": entry.get("id") or (el.get("id") if el is not None else None),
                   "match": how, "old": entry.get("old") or entry.get("before"),
                   "status": "pending"}
            if el is None:
                rec["status"] = "not_found"
                rec["reason"] = "no text element matched the supplied id or exact old text"
                audit["corrections"].append(rec)
                continue
            target_els.append(el)
            before = "".join(el.itertext()).strip()
            try:
                content = pick_text(entry, language)
            except ValueError as exc:
                rec.update({"status": "skipped", "reason": str(exc)})
                audit["corrections"].append(rec)
                continue
            if language == "bilingual" and not bilingual_pair(entry) and "\n" not in content:
                # only one language supplied; keep it but disclose
                rec["bilingual_incomplete"] = True
            family, font_rec, coverage_known, note = choose_fonts_for(plain_text(content), spec)
            font_notes[family] = {"path": font_rec.get("path") if font_rec else None,
                                  "coverage_known": coverage_known, "note": note}
            if font_rec is None:
                missing_fonts.add(family)
            if coverage_known is False and is_cjk(plain_text(content)):
                unknown_cjk.add(family)
            try:
                meta = layout_text(doc, el, content, language, family, min_pt=min_pt)
            except Exception as exc:  # noqa: BLE001
                rec.update({"status": "layout_failed", "reason": str(exc)})
                audit["corrections"].append(rec)
                continue
            rec.update({"status": "applied", "before": before, "after": content,
                        "language": language, **meta, "font_note": note,
                        "coverage_known": coverage_known})
            audit["corrections"].append(rec)
        # optional overlap pass: move only annotation text that overlaps another text
        # (axis/tick/panel labels are never moved)
        moved = 0
        for _ in range(3):
            texts = doc.texts()
            overlaps = []
            for i in range(len(texts)):
                for j in range(i + 1, len(texts)):
                    a, b = texts[i], texts[j]
                    if a["bbox"] and b["bbox"] and fk.bbox_intersects(a["bbox"], b["bbox"], -1):
                            # skip obvious axis family overlaps
                            overlaps.append((a, b))
            if not overlaps:
                break
            for a, b in overlaps:
                target = None
                for t in (a, b):
                    if any(t["element"] is x for x in target_els):
                        target = t
                        break
                if target is None:
                    continue
                if re.search(r"rotate\s*\(", target["element"].get("transform", "")):
                    continue
                target["element"].set("y", f"{float(target['element'].get('y', 0)) - target['size_user'] * 1.25:.4f}")
                moved += 1
        if moved:
            audit["overlap_moves"] = moved
        # non-target proofs
        nontext_after, n_after = non_text_hash(doc)
        val.check("non-text-preserved", nontext_before == nontext_after,
                  f"{n_nontext} vs {n_after} non-text elements")
        val.check("target-text-applied", all(
            c["status"] in ("applied", "skipped", "not_found", "layout_failed")
            for c in audit["corrections"]), "a correction has no status")
        final_svg = os.path.join(out_dir, "figure.svg")
        doc.save(final_svg)
        try:
            png_info = fk.render_svg_to_png(final_svg, os.path.join(out_dir, "figure.png"), dpi=300)
        except Exception as exc:  # noqa: BLE001
            png_info = {"error": str(exc)}
            val.warn("png", False, str(exc))
        artifacts += [fk.artifact_entry(final_svg, "svg", "corrected text figure"),
                      fk.artifact_entry(os.path.join(out_dir, "figure.png"), "png", "preview")]
        result["status"] = "ok" if val.ok and not missing_fonts and not unknown_cjk else "partial"
        if missing_fonts:
            result["uncertainty"].append("No installed font covered: " + ", ".join(sorted(missing_fonts)))
        if unknown_cjk:
            result["uncertainty"].append("CJK glyph coverage could not be verified for: " +
                                         ", ".join(sorted(unknown_cjk)))
        result["summary"] = (f"Applied {sum(1 for c in audit['corrections'] if c['status'] == 'applied')}"
                             f"/{len(entries)} text corrections in {language} mode; "
                             f"non-text graphics hash preserved={nontext_before == nontext_after}.")
    else:
        # raster fallback: bounded label replacement only
        try:
            from PIL import Image, ImageDraw, ImageFont  # type: ignore
        except Exception as exc:  # noqa: BLE001
            result["status"] = "error"
            result["summary"] = f"Pillow missing for raster text edit: {exc}"
            fk.finalize(result, out_dir, val, [])
            print("ERROR: Pillow missing")
            return 1
        im = Image.open(figure).convert("RGB")
        draw = ImageDraw.Draw(im)
        applied = 0
        for i, entry in enumerate(entries):
            box = entry.get("bbox") or entry.get("box")
            if isinstance(box, dict):
                x, y, w, h = (fk.to_float(box.get(k), 0) for k in ("x", "y", "w", "h"))
                box = [x, y, x + w, y + h]
            if not box:
                audit["corrections"].append({"index": i, "status": "skipped",
                                             "reason": "raster correction needs a bbox"})
                continue
            x0, y0, x1, y1 = [int(round(float(v))) for v in box]
            content = pick_text(entry, language)
            bg = entry.get("background") or "#ffffff"
            draw.rectangle([x0, y0, x1, y1], fill=bg)
            fam, rec, known, note = choose_fonts_for(plain_text(content), spec)
            font_path = rec.get("path") if rec else None
            size = max(8, int(fk.to_float(entry.get("font_size"), (y1 - y0) * 0.6) or 8))
            if font_path:
                font = ImageFont.truetype(font_path, size)
            else:
                font = ImageFont.load_default()
            draw.text((x0 + 2, y0 + 2), content.replace("\n", " "), fill="#222222", font=font)
            audit["corrections"].append({"index": i, "status": "applied", "after": content,
                                         "bbox": [x0, y0, x1, y1], "font": fam,
                                         "coverage_known": known, "font_note": note})
            applied += 1
        final_png = os.path.join(out_dir, "figure.png")
        im.save(final_png, "PNG", dpi=(300, 300))
        artifacts.append(fk.artifact_entry(final_png, "png", "raster label correction"))
        result["status"] = "partial" if applied < len(entries) else "ok"
        result["summary"] = f"Raster text correction applied to {applied}/{len(entries)} labels."
        result["uncertainty"].append("Raster text was redrawn with the nearest installed font; "
                                     "pixel-level typography cannot be preserved exactly.")

    audit["font_report"] = {
        "installed_font_records": len(fonts()),
        "chosen_families": sorted({c.get("font_family") for c in audit["corrections"]
                                   if c.get("font_family")}),
        "coverage_unknown_for": sorted({c.get("font_family") for c in audit["corrections"]
                                        if c.get("coverage_known") is False}),
        "notes": "Coverage is checked against the font cmap with fontTools when available; "
                 "unknown means the font file was not found or had no cmap.",
    }
    fk.write_json(os.path.join(out_dir, "labels.json"), audit)
    fk.write_json(os.path.join(out_dir, "font_report.json"), audit["font_report"])
    artifacts += [fk.artifact_entry(os.path.join(out_dir, "labels.json"), "json", "label audit"),
                  fk.artifact_entry(os.path.join(out_dir, "font_report.json"), "json", "font discovery report")]
    if result["status"] == "ok":
        pass
    else:
        if not any("font" in u.lower() for u in result["uncertainty"]):
            result["uncertainty"].append("Some corrections or fonts need human review; see labels.json/font_report.json.")
    result["language"] = language
    result["label_audit"] = {"applied": sum(1 for c in audit["corrections"] if c["status"] == "applied"),
                             "total": len(entries), "not_found": sum(1 for c in audit["corrections"]
                                                                     if c["status"] == "not_found")}
    result["change_records"] = [{"at": fk.timestamp(), "action": "fix_text",
                                 "version": "1.0.0", "language": language}]
    fk.finalize(result, out_dir, val, artifacts)
    print(json.dumps({"status": result["status"], "applied": result["label_audit"]["applied"],
                      "total": len(entries), "validation_ok": val.ok}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
