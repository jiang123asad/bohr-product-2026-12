#!/usr/bin/env python3
"""Academic presentation template and layout adaptation Skill.

Reads the supplied .pptx template/master, inventories layouts, placeholders,
theme fonts and theme colours, rebuilds the content into those layouts, checks
text overflow and WCAG contrast, and reports every placeholder decision. Brand
fonts and colours are inherited, not replaced by an ad-hoc palette.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import deckcore as D  # noqa: E402

CHALLENGE_ID = "ppt-710fbc72"


# --------------------------------------------------------------------------- #
# template inspection
# --------------------------------------------------------------------------- #


def _rgb(hexstr, default="000000"):
    try:
        s = str(hexstr).lstrip("#")
        if len(s) == 6:
            return D.RGBColor.from_string(s.upper())
    except Exception:
        pass
    return D.RGBColor.from_string(default)


def read_theme(prs) -> dict:
    out = {"major_font": None, "minor_font": None, "colors": {}}
    try:
        master = prs.slide_masters[0]
        theme_part = None
        for rel in master.part.rels.values():
            if "theme" in rel.reltype:
                theme_part = rel.target_part
                break
        if theme_part is None:
            return out
        from lxml import etree
        root = etree.fromstring(theme_part.blob)
        ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
        major = root.find(".//a:majorFont/a:latin", ns)
        minor = root.find(".//a:minorFont/a:latin", ns)
        out["major_font"] = major.get("typeface") if major is not None else None
        out["minor_font"] = minor.get("typeface") if minor is not None else None
        scheme = root.find(".//a:clrScheme", ns)
        if scheme is not None:
            for child in list(scheme):
                tag = etree.QName(child).localname
                srgb = child.find("a:srgbClr", ns)
                sysclr = child.find("a:sysClr", ns)
                if srgb is not None:
                    out["colors"][tag] = "#" + srgb.get("val", "000000")
                elif sysclr is not None:
                    out["colors"][tag] = "#" + sysclr.get("lastClr", "000000")
    except Exception as exc:
        out["error"] = str(exc)
    return out


def inspect_template(path: Path) -> dict:
    prs = D.Presentation(str(path))
    theme = read_theme(prs)
    layouts = []
    for i, layout in enumerate(prs.slide_layouts):
        phs = []
        for ph in layout.placeholders:
            try:
                phs.append({"idx": ph.placeholder_format.idx, "type": _ph_name(ph),
                            "name": ph.name,
                            "left": round(ph.left / 914400, 2) if ph.left is not None else None,
                            "top": round(ph.top / 914400, 2) if ph.top is not None else None,
                            "width": round(ph.width / 914400, 2) if ph.width is not None else None,
                            "height": round(ph.height / 914400, 2) if ph.height is not None else None})
            except Exception:
                continue
        layouts.append({"index": i, "name": layout.name, "placeholders": phs})
    return {"path": str(path), "slide_width_in": round(prs.slide_width / 914400, 3),
            "slide_height_in": round(prs.slide_height / 914400, 3),
            "masters": len(prs.slide_masters), "layouts": layouts,
            "theme": theme, "existing_slides": len(prs.slides)}


def _ph_name(ph) -> str:
    try:
        t = ph.placeholder_format.type
        return getattr(t, "name", None) or str(t).split()[0]
    except Exception:
        return ""


def _ph_types(layout):
    out = set()
    for p in layout.get("placeholders") or []:
        out.add(str(p.get("type", "")).split()[0])
    return out


def pick_layout(inv: dict, role: str, has_picture=False) -> dict:
    best, best_score = None, -1e9
    for layout in inv["layouts"]:
        types = _ph_types(layout)
        name = (layout.get("name") or "").lower()
        score = 0.0
        if role == "title":
            score += 6 if "CENTER_TITLE" in types or "TITLE" in types else 0
            score += 4 if "SUBTITLE" in types else 0
            score += 3 if "title" in name or "cover" in name else 0
        elif role == "section":
            score += 5 if "section" in name else 0
            score += 3 if "TITLE" in types else 0
        else:
            score += 5 if "TITLE" in types else 0
            score += 4 if ("BODY" in types or "OBJECT" in types) else 0
            score += 3 if ("content" in name or "body" in name) else 0
            if has_picture:
                score += 5 if "PICTURE" in types else 0
        # prefer layouts with usable area
        area = max([(p.get("width") or 0) * (p.get("height") or 0) for p in layout.get("placeholders") or []] or [0])
        score += min(area / 100, 2)
        if score > best_score:
            best, best_score = layout, score
    return best or inv["layouts"][0]


def find_ph(slide, types):
    for ph in slide.placeholders:
        if _ph_name(ph) in types:
            return ph
    return None


def background_color(prs, slide, layout, master, theme) -> tuple[str, str]:
    for label, obj in (("slide", slide), ("layout", layout), ("master", master)):
        try:
            fill = obj.background.fill
            if fill.type is not None and int(fill.type) == 1:
                return "#" + str(fill.fore_color.rgb), label
        except Exception:
            continue
    return theme.get("colors", {}).get("lt1", "#FFFFFF"), "theme lt1 (assumed)"


def choose_text_color(theme, bg) -> tuple[str, float]:
    candidates = [theme.get("colors", {}).get("dk1", "#000000"), "#000000", "#FFFFFF"]
    best, best_ratio = candidates[0], -1
    for c in candidates:
        r = D.contrast_ratio(c, bg)
        if r is not None and r > best_ratio:
            best, best_ratio = c, r
    return best, best_ratio or 0.0


def set_bullet_runs(tf, bullets, size, font, color):
    tf.clear()
    for i, b in enumerate(bullets):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = D.Pt(6)
        p.line_spacing = 1.05
        r = p.add_run()
        r.text = str(b)
        D._set_run(r, size=size, color=color, font=font)
        D._bullet(p)


def fit_bullets(bullets, width, height, base_size, min_size=13, font="Calibri"):
    """Return (size, chunks). Splits only when the minimum readable size still overflows."""
    bullets = [b for b in bullets if str(b).strip()]
    if not bullets:
        return base_size, [[]]
    size = base_size
    while size >= min_size:
        total = 0.0
        for b in bullets:
            est = D.estimate_overflow(str(b), width, 10, size)
            total += est["estimated_height_in"] + 6 / 72
        if total <= height:
            return size, [bullets]
        size -= 1
    # split at min size
    chunks, cur, cur_h = [], [], 0.0
    for b in bullets:
        h = D.estimate_overflow(str(b), width, 10, min_size)["estimated_height_in"] + 6 / 72
        if cur and cur_h + h > height:
            chunks.append(cur)
            cur, cur_h = [b], h
        else:
            cur.append(b)
            cur_h += h
    if cur:
        chunks.append(cur)
    return min_size, chunks


def fill_slide(prs, slide, item, inv, theme, design):
    width = prs.slide_width / 914400
    height = prs.slide_height / 914400
    margin = design.get("margin", 0.6)
    major = theme.get("major_font") or "Calibri Light"
    minor = theme.get("minor_font") or "Calibri"
    layout = slide.slide_layout
    master = prs.slide_masters[0]
    bg, bg_source = background_color(prs, slide, layout, master, theme)
    text_color, ratio = choose_text_color(theme, bg)
    rec = {"n": item.get("n"), "role": item.get("role"), "layout": layout.name,
           "background": bg, "background_source": bg_source,
           "text_color": text_color, "contrast_ratio": round(ratio, 2),
           "placeholder_fallback": [], "font_size": None, "overflow_before": None,
           "overflow_after": None, "split_slides": 1,
           "notes_present": bool(item.get("notes"))}

    title_ph = find_ph(slide, {"CENTER_TITLE", "TITLE"})
    body_ph = find_ph(slide, {"BODY", "OBJECT"})
    sub_ph = find_ph(slide, {"SUBTITLE"})
    title_text = str(item.get("message") or "")
    # title fit: shrink to 20 pt, then truncate
    title_size = 30 if item.get("role") == "title" else 28
    if title_ph is not None and title_ph.width and title_ph.height:
        est = D.estimate_overflow(title_text, title_ph.width / 914400, title_ph.height / 914400, title_size)
        while est["risk"] == "high" and title_size > 20:
            title_size -= 2
            est = D.estimate_overflow(title_text, title_ph.width / 914400, title_ph.height / 914400, title_size)
        if est["risk"] == "high":
            title_text = D._short(title_text, max(40, int(len(title_text) * 0.8)))
            rec["title_truncated"] = True
        rec["title_overflow"] = est
    if title_ph is not None:
        D.fill_placeholder(title_ph, title_text, size=title_size, bold=True,
                           color=_rgb(text_color), font=major)
    else:
        D.add_text(slide, margin, 0.4, width - 2 * margin, 0.9, title_text, size=title_size,
                   bold=True, color=_rgb(text_color), font=major)
        rec["placeholder_fallback"].append("title: textbox")

    if item.get("role") == "title" and sub_ph is not None and item.get("subtitle"):
        D.fill_placeholder(sub_ph, item["subtitle"], size=16, color=_rgb(text_color), font=minor)

    bullets = [b.get("text", "") for b in item.get("bullets", []) if b.get("text")]
    if bullets:
        box_w = (body_ph.width / 914400) if body_ph is not None and body_ph.width else (width - 2 * margin)
        box_h = (body_ph.height / 914400) if body_ph is not None and body_ph.height else (height - 2.1)
        base = 18 if item.get("role") != "title" else 16
        size, chunks = fit_bullets(bullets, box_w, box_h, base, min_size=13, font=minor)
        rec["font_size"] = size
        rec["overflow_before"] = D.estimate_overflow("\n".join(bullets), box_w, box_h, base)["risk"]
        rec["overflow_after"] = D.estimate_overflow("\n".join(chunks[0]), box_w, box_h, size)["risk"]
        if body_ph is not None:
            set_bullet_runs(body_ph.text_frame, chunks[0], size, minor, _rgb(text_color))
        else:
            D.add_bullets(slide, margin, 1.65, box_w, box_h, chunks[0], size=size,
                          color=_rgb(text_color), font=minor)
            rec["placeholder_fallback"].append("body: textbox")
        # continuation slides for overflow
        for extra in chunks[1:]:
            new = prs.slides.add_slide(layout)
            tph = find_ph(new, {"CENTER_TITLE", "TITLE"})
            if tph is not None:
                D.fill_placeholder(tph, title_text + " (cont.)", size=title_size, bold=True,
                                   color=_rgb(text_color), font=major)
            bph = find_ph(new, {"BODY", "OBJECT"})
            if bph is not None:
                set_bullet_runs(bph.text_frame, extra, size, minor, _rgb(text_color))
            else:
                D.add_bullets(new, margin, 1.65, box_w, box_h, extra, size=size,
                              color=_rgb(text_color), font=minor)
            rec["split_slides"] += 1

    # notes
    try:
        slide.notes_slide.notes_text_frame.text = item.get("notes", "")
    except Exception:
        pass

    # source anchor (small, inside the content margin)
    anchor = item.get("anchor") or {}
    if anchor.get("page"):
        src = f"Source: p. {anchor['page']}"
        if anchor.get("figure"):
            src += f" · {anchor['figure']}"
        D.add_text(slide, margin, height - 0.52, width * 0.8, 0.25, src, size=8,
                   color=_rgb(theme.get("colors", {}).get("dk2", text_color)), font=minor)

    # fill or remove remaining placeholders
    for ph in list(slide.placeholders):
        ptype = _ph_name(ph)
        if ptype == "SLIDE_NUMBER":
            try:
                ph.text_frame.text = str(item.get("n", ""))
                for p in ph.text_frame.paragraphs:
                    for r in p.runs:
                        D._set_run(r, size=9, color=_rgb(theme.get("colors", {}).get("dk2", text_color)), font=minor)
            except Exception:
                pass
            continue
        if ptype in {"DATE", "FOOTER"}:
            continue
        if ptype == "SUBTITLE" and ph.has_text_frame and not ph.text_frame.text.strip():
            el = ph._element
            el.getparent().remove(el)
            continue
        if ph.has_text_frame and not ph.text_frame.text.strip() and ptype not in {"TITLE", "CENTER_TITLE", "BODY", "OBJECT", "SUBTITLE"}:
            el = ph._element
            el.getparent().remove(el)
    return rec


def build_adapted(content: dict, template: Path, out_path: Path, inv: dict, theme: dict, design: dict) -> dict:
    prs = D.Presentation(str(template))
    slides_meta = []
    for item in content.get("slides", []):
        has_pic = bool(item.get("picture"))
        layout = pick_layout(inv, item.get("role", "content"), has_pic)
        layout_obj = next((l for l in prs.slide_layouts if l.name == layout["name"]), prs.slide_layouts[0])
        slide = prs.slides.add_slide(layout_obj)
        rec = fill_slide(prs, slide, item, inv, theme, design)
        slides_meta.append(rec)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    return {"ok": True, "path": str(out_path), "slides": slides_meta,
            "total_slides": len(prs.slides)}


def layout_report(inv: dict, theme: dict, build: dict, content: dict) -> dict:
    slides = build.get("slides") or []
    checks = {
        "all_layouts_from_template": all(s.get("layout") in [l["name"] for l in inv["layouts"]] for s in slides),
        "theme_fonts_used": sorted({theme.get("major_font"), theme.get("minor_font")} - {None}),
        "contrast_failures": [s["n"] for s in slides if s.get("contrast_ratio", 0) < 4.5],
        "overflow_after_high": [s["n"] for s in slides if s.get("overflow_after") == "high"],
        "placeholder_fallbacks": [{"slide": s["n"], "items": s.get("placeholder_fallback")} for s in slides if s.get("placeholder_fallback")],
        "split_slides": sum(1 for s in slides if s.get("split_slides", 1) > 1),
        "slides_built": build.get("total_slides", len(slides)),
        "template_layout_count": len(inv["layouts"]),
    }
    return {"template": {k: v for k, v in inv.items() if k != "layouts"},
            "layouts": inv["layouts"], "theme": theme, "slides": slides, "checks": checks,
            "brand": {"major_font": theme.get("major_font"), "minor_font": theme.get("minor_font"),
                      "theme_colors": theme.get("colors")}}


# --------------------------------------------------------------------------- #
# content
# --------------------------------------------------------------------------- #


def content_from_case(case: dict, input_dir: Path) -> dict | None:
    raw = C.deep_find(case, ["content_model", "slides_content", "deck_content", "slides"])
    if isinstance(raw, str):
        p = C.resolve_path(raw, input_dir)
        if p and p.exists():
            try:
                raw = C.read_json(p)
            except Exception:
                raw = None
        elif raw.strip().startswith("{"):
            try:
                raw = json.loads(raw)
            except Exception:
                raw = None
    if isinstance(raw, list) and raw and all(isinstance(x, dict) for x in raw):
        return {"slides": raw, "source": "case.slides"}
    if isinstance(raw, dict) and isinstance(raw.get("slides"), list):
        return raw
    return None


def main_report(path: Path, res: dict, rep: dict, preview: dict) -> None:
    lines = ["# Template adaptation report", "",
             f"- Template: `{rep['template'].get('path')}`",
             f"- Template size: {rep['template'].get('slide_width_in')} × {rep['template'].get('slide_height_in')} in; "
             f"{rep['template'].get('masters')} master(s), {len(rep['layouts'])} layout(s)",
             f"- Theme fonts: major = {rep['theme'].get('major_font')}, minor = {rep['theme'].get('minor_font')}",
             f"- Theme colours read: {len(rep['theme'].get('colors') or {})}",
             f"- Slides built: **{rep['checks']['slides_built']}** from {len(res.get('outline', {}).get('slides', []))} content slides",
             f"- Layouts from template: {'YES' if rep['checks']['all_layouts_from_template'] else 'NO'}",
             f"- Contrast failures (<4.5:1): {rep['checks']['contrast_failures'] or 'none'}",
             f"- High overflow after fitting: {rep['checks']['overflow_after_high'] or 'none'}",
             f"- Placeholder fallbacks: {len(rep['checks']['placeholder_fallbacks'])} slide(s)",
             f"- Preview: {'rendered' if preview.get('rendered') else 'NOT rendered — ' + str(preview.get('reason'))}",
             "", "## Slide mapping", "",
             "| # | Role | Layout | Placeholders used / fallback | Font pt | Contrast | Overflow after | Splits |",
             "|---:|---|---|---|---:|---:|---|---:|"]
    for s in rep["slides"]:
        used = ", ".join(s.get("placeholder_fallback") or []) or "template placeholders"
        lines.append(f"| {s['n']} | {s.get('role')} | {s.get('layout')} | {used} | {s.get('font_size') or '-'} | "
                     f"{s.get('contrast_ratio')} | {s.get('overflow_after')} | {s.get('split_slides')} |")
    lines += ["", "## Template rules applied", "",
              "- Content was rebuilt into the template's own layouts; the original master is inherited.",
              "- Title uses the theme major font; body and source lines use the theme minor font.",
              "- Text colour is the theme dark colour with the highest contrast against the resolved background.",
              "- Font size is reduced only to a 13 pt floor; beyond that the text is split across continuation slides, not shrunk further.",
              "- Unused empty placeholders are removed; date/footer placeholders are left untouched.",
              "", "## Limits", ""]
    for u in res.get("uncertainty") or []:
        lines.append(f"- {u}")
    C.write_text(path, "\n".join(lines) + "\n")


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
    rb.add_source(args.input)
    if args.task and Path(args.task).exists():
        rb.add_source(args.task)

    template = None
    for key in ("template", "template_path", "pptx_template", "master"):
        val = C.deep_find(case, [key])
        if isinstance(val, str):
            template = C.resolve_path(val, input_dir)
            if template:
                break
    if template is None:
        files = C.discover_files(input_dir, case, {".pptx"})
        template = next((p for p in files if "template" in p.name.lower() or "master" in p.name.lower()), None) or (files[0] if files else None)
    if template is None:
        rb.data["uncertainty"].append("No .pptx template/master was supplied; template adaptation cannot be performed.")
        rb.finish("partial", "No template supplied.")
        rb.apply_contract({})
        rb.write()
        return 0
    rb.add_source(template)
    if not D.HAVE_PPTX:
        rb.data["uncertainty"].append("python-pptx is not installed; no deck can be written.")
        rb.finish("partial", "python-pptx missing.")
        rb.apply_contract({})
        rb.write()
        return 0

    inv = inspect_template(template)
    theme = inv["theme"]
    C.write_json(out_dir / "template_inventory.json", inv)

    # content: explicit model takes precedence over paper extraction
    content = content_from_case(case, input_dir)
    source_text = ""
    if content is None:
        pdfs = C.discover_files(input_dir, case, {".pdf"})
        texts = [p for p in C.discover_files(input_dir, case, {".md", ".txt"})
                 if p.name.lower() not in {"task.md", "readme.md", "skill.md"}]
        source = pdfs[0] if pdfs else (texts[0] if texts else None)
        if source is None:
            rb.data["uncertainty"].append("No content model and no paper/text source found.")
            rb.finish("empty", "No content to adapt.")
            rb.apply_contract({})
            rb.write()
            return 0
        rb.add_source(source)
        if source.suffix.lower() == ".pdf":
            pages, _ = D.load_pages(source)
        else:
            text = C.read_text(source)
            pages = [{"page": i + 1, "text": text[i:i + 3500], "chars": len(text[i:i + 3500])}
                     for i in range(0, len(text), 3500)]
        source_text = "\n".join(p.get("text") or "" for p in pages)
        content = D.build_outline(pages, case, task, C.rel_to(source, input_dir))
        content = D.verify_outline(content, pages)
        kept = []
        for s in content["slides"]:
            if s.get("role") == "result" and not s.get("message_numbers_valid", True):
                continue
            s["bullets"] = s.get("verified_bullets") or []
            kept.append(s)
        for i, s in enumerate(kept, start=1):
            s["n"] = i
        content["slides"] = kept

    # agent-edited content model
    if args.stage == "finalize" and Path(args.work, "content_model.json").exists():
        try:
            agent = C.read_json(Path(args.work) / "content_model.json")
            if isinstance(agent, dict) and isinstance(agent.get("slides"), list):
                content = agent
                rb.data["change_records"].append({"at": C.utc_now(), "action": "agent content model merged", "version": "1.0.0"})
        except Exception as exc:
            rb.data["uncertainty"].append(f"Agent content model unreadable ({exc}); baseline used.")
    C.write_json(out_dir / "content_model.json", content)

    deck_path = out_dir / "deck.pptx"
    build = build_adapted(content, template, deck_path, inv, theme,
                          {"margin": 0.6})
    preview = D.render_preview(deck_path, out_dir)
    rep = layout_report(inv, theme, build, content)
    C.write_json(out_dir / "layout_report.json", rep)

    # audit final deck: editable text, overflow, contrast already recorded
    audit = D.deck_inventory(deck_path)
    counts = {"template_layouts": len(inv["layouts"]), "template_slides": inv["existing_slides"],
              "content_slides": len(content.get("slides") or []), "slides": rep["checks"]["slides_built"],
              "contrast_failures": len(rep["checks"]["contrast_failures"]),
              "overflow_high": len(rep["checks"]["overflow_after_high"]),
              "placeholder_fallbacks": len(rep["checks"]["placeholder_fallbacks"]),
              "split_slides": rep["checks"]["split_slides"],
              "preview_rendered": bool(preview.get("rendered"))}
    rb.data["counts"] = counts
    rb.data["template"] = {k: v for k, v in inv.items() if k != "layouts"}
    rb.data["layout_report"] = rep
    rb.data["preview"] = preview
    rb.data["content_model"] = content
    rb.data["deck_audit"] = {"slide_count": audit.get("slide_count"), "layouts": audit.get("layouts")}

    if not rep["checks"]["all_layouts_from_template"]:
        rb.data["uncertainty"].append("At least one slide does not use a template layout.")
    if rep["checks"]["contrast_failures"]:
        rb.data["uncertainty"].append(f"Contrast below 4.5:1 on slides {rep['checks']['contrast_failures']}.")
    if rep["checks"]["overflow_after_high"]:
        rb.data["uncertainty"].append(f"Text still has high overflow risk on slides {rep['checks']['overflow_after_high']} after fitting; review manually.")
    if rep["checks"]["placeholder_fallbacks"]:
        rb.data["uncertainty"].append("Some slides needed textbox fallbacks because the layout lacked a suitable placeholder; see layout_report.json.")
    if not theme.get("major_font") or not theme.get("minor_font"):
        rb.data["uncertainty"].append("Theme fonts could not be read; system fonts may be substituted.")
    if not preview.get("rendered"):
        rb.data["uncertainty"].append("Preview not rendered: " + str(preview.get("reason")) + ".")
    if inv.get("existing_slides"):
        rb.data["uncertainty"].append(f"The template file contained {inv['existing_slides']} example slide(s); only its masters/layouts were used.")

    status = "ok"
    if counts["slides"] == 0 or not rep["checks"]["all_layouts_from_template"]:
        status = "partial"
    main_report(out_dir / "deck_report.md", {**rb.data, "outline": content}, rep, preview)
    rb.finish(status, f"Rebuilt {counts['content_slides']} content slides into {counts['slides']} template-based slides; "
                      f"{counts['placeholder_fallbacks']} fallback(s), {counts['contrast_failures']} contrast failure(s), "
                      f"preview {'rendered' if counts['preview_rendered'] else 'not rendered'}.")
    rb.apply_contract({"layout_report": "layout_report", "template": "template", "counts": "counts",
                       "preview": "preview", "content_model": "content_model"})
    for p, kind in [(deck_path, "presentation"), (out_dir / "layout_report.json", "report"),
                    (out_dir / "template_inventory.json", "inventory"), (out_dir / "deck_report.md", "report"),
                    (out_dir / "content_model.json", "content"), (out_dir / "preview.pdf", "preview"),
                    (out_dir / "preview.png", "preview"), (out_dir / "preview_not_rendered.json", "preview")]:
        if p.exists():
            rb.add_artifact(p, kind)
    rb.write()
    return 0


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Academic presentation template and layout adaptation")
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--input-dir", default=None)
    ap.add_argument("--stage", default="prepare", choices=["prepare", "finalize"])
    return ap.parse_args(argv)


if __name__ == "__main__":
    sys.exit(run(parse_args()))
