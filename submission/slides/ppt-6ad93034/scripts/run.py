#!/usr/bin/env python3
"""Academic presentation generation and editing Skill.

Two modes:
  * generate: build an editable deck from a paper (PDF/text) with a consistent grid;
  * edit: apply explicit, reversible operations to an existing .pptx while keeping
    all untouched text and formatting.

Every edit is logged with before/after text, the deck is reopened and audited for
overflow and off-slide shapes, and a PDF/PNG preview is produced only if a real
renderer exists.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import deckcore as D  # noqa: E402

CHALLENGE_ID = "ppt-6ad93034"


def find_starting_deck(input_dir: Path, case: dict) -> Path | None:
    for key in ("starting_deck", "source_deck", "input_pptx", "deck_path", "deck"):
        val = C.deep_find(case, [key])
        if isinstance(val, str):
            p = C.resolve_path(val, input_dir)
            if p and p.suffix.lower() == ".pptx":
                return p
    files = C.discover_files(input_dir, case, {".pptx"})
    templates = [p for p in files if "template" in p.name.lower() or "master" in p.name.lower()]
    rest = [p for p in files if p not in templates]
    return rest[0] if rest else None


def find_template(input_dir: Path, case: dict) -> Path | None:
    for key in ("template", "template_path", "pptx_template"):
        val = C.deep_find(case, [key])
        if isinstance(val, str):
            p = C.resolve_path(val, input_dir)
            if p and p.suffix.lower() == ".pptx":
                return p
    files = C.discover_files(input_dir, case, {".pptx"})
    return next((p for p in files if "template" in p.name.lower()), None)


def find_source(input_dir: Path, case: dict) -> Path | None:
    pdfs = C.discover_files(input_dir, case, {".pdf"})
    if pdfs:
        return pdfs[0]
    texts = [p for p in C.discover_files(input_dir, case, {".md", ".txt"})
             if p.name.lower() not in {"task.md", "readme.md", "skill.md"}]
    return texts[0] if texts else None


# --------------------------------------------------------------------------- #
# edit plan
# --------------------------------------------------------------------------- #


def normalise_ops(raw) -> list[dict]:
    if isinstance(raw, dict):
        raw = raw.get("operations") or raw.get("ops") or raw.get("edits") or []
    if not isinstance(raw, list):
        return []
    ops = []
    for i, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            continue
        op = str(item.get("op") or item.get("action") or "").strip().lower()
        rec = {k: v for k, v in item.items()}
        rec["op"] = op
        rec["op_id"] = item.get("op_id") or f"E{i:03d}"
        ops.append(rec)
    return ops


def ops_from_task(task: str) -> list[dict]:
    ops = []
    text = task or ""
    for m in re.finditer(r'replace\s+["“](.+?)["”]\s+with\s+["“](.+?)["”]', text, re.I | re.S):
        ops.append({"op": "replace_text", "find": m.group(1), "replace": m.group(2),
                    "op_id": f"T{len(ops)+1:03d}"})
    for m in re.finditer(r'shorten\s+(?:the\s+)?(?:text\s+)?(?:on\s+)?slide\s+(\d+)(?:\s+to\s+(\d+)\s+characters)?', text, re.I):
        ops.append({"op": "shorten_slide", "slide": int(m.group(1)),
                    "max_chars": int(m.group(2) or 110), "op_id": f"T{len(ops)+1:03d}"})
    for m in re.finditer(r'set\s+(?:the\s+)?title\s+(?:of\s+)?slide\s+(\d+)\s+to\s+["“](.+?)["”]', text, re.I | re.S):
        ops.append({"op": "set_title", "slide": int(m.group(1)), "text": m.group(2),
                    "op_id": f"T{len(ops)+1:03d}"})
    for m in re.finditer(r'(?:add\s+)?(?:speaker\s+)?notes?\s+(?:to\s+)?slide\s+(\d+)\s*[:\-]\s*(.+)', text, re.I):
        ops.append({"op": "set_notes", "slide": int(m.group(1)), "text": m.group(2).strip(),
                    "op_id": f"T{len(ops)+1:03d}"})
    if re.search(r"compress|shorten the deck|reduce text", text, re.I):
        ops.append({"op": "compress", "max_bullets": 4, "max_chars": 120, "op_id": f"T{len(ops)+1:03d}"})
    return ops


def build_edit_plan(inventory: dict, case: dict, task: str) -> dict:
    raw = C.deep_find(case, ["edit_plan", "edits", "operations"])
    ops = normalise_ops(raw)
    if not ops:
        ops = ops_from_task(task)
    return {"mode": "edit", "operations": ops,
            "source_slide_count": len(inventory.get("slides") or []),
            "note": "Baseline plan. Add operations and save as /app/work/edit_plan.json before --stage finalize.",
            "supported_ops": ["replace_text", "shorten_slide", "compress", "set_title", "set_notes",
                              "set_bullets", "delete_slide", "reorder", "add_slide", "normalize_grid"]}


# --------------------------------------------------------------------------- #
# editing
# --------------------------------------------------------------------------- #


def title_shape(slide):
    for ph in slide.placeholders:
        try:
            if ph.placeholder_format.type in (D.PP_PLACEHOLDER.TITLE, D.PP_PLACEHOLDER.CENTER_TITLE):
                return ph
        except Exception:
            continue
    for sh in slide.shapes:
        if sh.has_text_frame and sh.text_frame.text.strip():
            return sh
    return None


def body_shapes(slide):
    out = []
    for sh in slide.shapes:
        if not sh.has_text_frame:
            continue
        try:
            if sh.placeholder_format.type in (D.PP_PLACEHOLDER.TITLE, D.PP_PLACEHOLDER.CENTER_TITLE):
                continue
        except Exception:
            pass
        if sh.text_frame.text.strip():
            out.append(sh)
    return out


def _copy_run_format(src_run, dst_run):
    try:
        dst_run.font.size = src_run.font.size
        dst_run.font.bold = src_run.font.bold
        dst_run.font.italic = src_run.font.italic
        dst_run.font.name = src_run.font.name
        if src_run.font.color and src_run.font.color.type is not None:
            dst_run.font.color.rgb = src_run.font.color.rgb
    except Exception:
        pass


def replace_in_paragraph(paragraph, find, replace, count=1):
    if find not in paragraph.text:
        return 0
    before = paragraph.text
    new_text = before.replace(find, replace, count)
    if new_text == before:
        return 0
    fmt = paragraph.runs[0] if paragraph.runs else None
    for r in list(paragraph.runs):
        r._r.getparent().remove(r._r)
    run = paragraph.add_run()
    run.text = new_text
    if fmt is not None:
        _copy_run_format(fmt, run)
    return 1


def shorten_text(text: str, max_chars: int) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars].rsplit(" ", 1)[0].rstrip(".,;:")
    return cut + "…"


def apply_ops(prs, ops: list[dict]) -> list[dict]:
    log = []
    for op in ops:
        rec = {"op_id": op.get("op_id"), "op": op.get("op"), "status": "skipped",
               "slide": op.get("slide"), "before": None, "after": None, "detail": ""}
        try:
            kind = op.get("op")
            if kind == "replace_text":
                find, repl = str(op.get("find", "")), str(op.get("replace", ""))
                if not find:
                    rec["detail"] = "empty find string"
                    log.append(rec)
                    continue
                targets = list(prs.slides) if not op.get("slide") else [prs.slides[int(op["slide"]) - 1]]
                hits, befores, afters = 0, [], []
                for slide in targets:
                    for sh in slide.shapes:
                        if not sh.has_text_frame:
                            continue
                        for p in sh.text_frame.paragraphs:
                            if find in p.text:
                                befores.append(p.text)
                                hits += replace_in_paragraph(p, find, repl, 999 if op.get("all") else 1)
                                afters.append(p.text)
                rec.update({"status": "applied" if hits else "skipped", "hits": hits,
                            "before": befores[:5], "after": afters[:5],
                            "detail": f"{hits} paragraph(s) changed"})
            elif kind in {"shorten_slide", "compress"}:
                slide_idx = op.get("slide")
                slides = [prs.slides[int(slide_idx) - 1]] if slide_idx else list(prs.slides)
                max_chars = int(op.get("max_chars") or 110)
                max_bullets = int(op.get("max_bullets") or 99)
                changed = 0
                befores, afters = [], []
                for slide in slides:
                    for sh in body_shapes(slide):
                        tf = sh.text_frame
                        paras = [p for p in tf.paragraphs if p.text.strip()]
                        for p in paras[max_bullets:]:
                            befores.append(p.text)
                            p._p.getparent().remove(p._p)
                            afters.append("")
                            changed += 1
                        for p in tf.paragraphs:
                            new = shorten_text(p.text, max_chars)
                            if new != p.text:
                                befores.append(p.text)
                                if p.runs:
                                    p.runs[0].text = new
                                    for r in list(p.runs)[1:]:
                                        r._r.getparent().remove(r._r)
                                afters.append(new)
                                changed += 1
                rec.update({"status": "applied" if changed else "skipped", "changed": changed,
                            "before": befores[:8], "after": afters[:8]})
            elif kind == "set_title":
                slide = prs.slides[int(op["slide"]) - 1]
                sh = title_shape(slide)
                if sh is None:
                    rec["detail"] = "no title shape"
                else:
                    before = sh.text_frame.text
                    D.fill_placeholder(sh, str(op.get("text", "")), size=op.get("size") or 28, bold=True)
                    rec.update({"status": "applied", "before": before, "after": sh.text_frame.text})
            elif kind == "set_notes":
                slide = prs.slides[int(op["slide"]) - 1]
                before = ""
                try:
                    before = slide.notes_slide.notes_text_frame.text
                except Exception:
                    pass
                slide.notes_slide.notes_text_frame.text = str(op.get("text", ""))
                rec.update({"status": "applied", "before": before, "after": str(op.get("text", ""))})
            elif kind == "set_bullets":
                slide = prs.slides[int(op["slide"]) - 1]
                bodies = body_shapes(slide)
                before = bodies[0].text_frame.text if bodies else ""
                if bodies:
                    tf = bodies[0].text_frame
                    tf.clear()
                    for i, b in enumerate(op.get("bullets") or []):
                        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                        r = p.add_run()
                        r.text = str(b)
                        D._set_run(r, size=op.get("size") or 18)
                        D._bullet(p)
                else:
                    D.add_bullets(slide, 0.6, 1.6, 8.0, 4.8, op.get("bullets") or [], size=18)
                rec.update({"status": "applied", "before": before, "after": "\n".join(op.get("bullets") or [])})
            elif kind == "delete_slide":
                idx = int(op["slide"]) - 1
                sldIdLst = prs.slides._sldIdLst
                items = list(sldIdLst)
                if 0 <= idx < len(items):
                    rId = items[idx].get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
                    prs.part.drop_rel(rId)
                    sldIdLst.remove(items[idx])
                    rec["status"] = "applied"
                else:
                    rec["detail"] = "slide out of range"
            elif kind == "reorder":
                order = op.get("order") or []
                items = list(prs.slides._sldIdLst)
                if sorted(order) == list(range(1, len(items) + 1)):
                    for item in items:
                        prs.slides._sldIdLst.remove(item)
                    for n in order:
                        prs.slides._sldIdLst.append(items[n - 1])
                    rec["status"] = "applied"
                else:
                    rec["detail"] = "order must be a permutation of 1..N"
            elif kind == "add_slide":
                layout = D.find_layout(prs, op.get("layout") or "content")
                slide = prs.slides.add_slide(layout)
                sh = title_shape(slide)
                if sh is not None:
                    D.fill_placeholder(sh, str(op.get("title", "New slide")), size=28, bold=True)
                if op.get("bullets"):
                    bodies = body_shapes(slide)
                    if bodies:
                        D.fill_placeholder(bodies[0], "", size=18)
                    D.add_bullets(slide, 0.6, 1.6, 8.0, 4.8, op["bullets"], size=18)
                rec.update({"status": "applied", "slide": len(prs.slides), "after": str(op.get("title", ""))})
            elif kind == "normalize_grid":
                w = prs.slide_width / 914400
                for slide in prs.slides:
                    sh = title_shape(slide)
                    if sh is not None:
                        sh.left, sh.top = D.Inches(0.6), D.Inches(0.45)
                        sh.width, sh.height = D.Inches(w - 1.2), D.Inches(0.9)
                    for b in body_shapes(slide):
                        b.left, b.top = D.Inches(0.6), D.Inches(1.55)
                        b.width, b.height = D.Inches(w - 1.2), D.Inches(5.0)
                rec["status"] = "applied"
            else:
                rec["detail"] = f"unsupported op: {kind}"
        except Exception as exc:
            rec["status"] = "error"
            rec["detail"] = str(exc)
        log.append(rec)
    return log


# --------------------------------------------------------------------------- #
# audits
# --------------------------------------------------------------------------- #


def audit_deck(prs, design: dict) -> dict:
    w = prs.slide_width / 914400
    h = prs.slide_height / 914400
    slides = []
    fonts, sizes = set(), set()
    for i, slide in enumerate(prs.slides, start=1):
        shapes = []
        tshape = title_shape(slide)
        bshapes = body_shapes(slide)
        for sh in slide.shapes:
            rec = {"name": sh.name, "type": str(sh.shape_type),
                   "left": round(sh.left / 914400, 2) if sh.left is not None else None,
                   "top": round(sh.top / 914400, 2) if sh.top is not None else None,
                   "width": round(sh.width / 914400, 2) if sh.width is not None else None,
                   "height": round(sh.height / 914400, 2) if sh.height is not None else None}
            if rec["left"] is not None:
                rec["off_slide"] = (rec["left"] < -0.01 or rec["top"] < -0.01 or
                                    rec["left"] + rec["width"] > w + 0.01 or rec["top"] + rec["height"] > h + 0.01)
            if sh.has_text_frame:
                text = sh.text_frame.text
                rec["text"] = text[:300]
                rec["font_sizes"] = sorted({round(r.font.size.pt, 1) for p in sh.text_frame.paragraphs
                                            for r in p.runs if r.font.size})
                rec["fonts"] = sorted({r.font.name for p in sh.text_frame.paragraphs
                                       for r in p.runs if r.font.name})
                fonts.update(rec["fonts"])
                sizes.update(rec["font_sizes"])
                if rec["width"] and rec["height"]:
                    rec["overflow"] = D.estimate_overflow(text, rec["width"], rec["height"],
                                                          max(rec["font_sizes"] or [18]))
            shapes.append(rec)
        slides.append({"n": i, "layout": slide.slide_layout.name,
                       "title": tshape.text_frame.text if tshape is not None else None,
                       "title_box": [round(tshape.left / 914400, 2), round(tshape.top / 914400, 2)] if tshape is not None else None,
                       "body_count": len(bshapes), "shapes": shapes,
                       "notes": (slide.notes_slide.notes_text_frame.text if slide.notes_slide else "")})
    title_lefts = {s["title_box"][0] for s in slides if s["title_box"]}
    title_tops = {s["title_box"][1] for s in slides if s["title_box"]}
    overflows = [{"slide": s["n"], "shape": sh["name"], "risk": sh["overflow"]["risk"]}
                 for s in slides for sh in s["shapes"] if sh.get("overflow", {}).get("risk") in {"high", "medium"}]
    return {"slide_width_in": round(w, 3), "slide_height_in": round(h, 3),
            "slide_count": len(slides), "slides": slides,
            "fonts": sorted(fonts), "font_sizes": sorted(sizes),
            "grid": {"title_left_values": sorted(title_lefts), "title_top_values": sorted(title_tops),
                     "title_left_consistent": len(title_lefts) <= 2, "title_top_consistent": len(title_tops) <= 2},
            "overflow_flags": overflows,
            "off_slide": [{"slide": s["n"], "shape": sh["name"]} for s in slides for sh in s["shapes"] if sh.get("off_slide")],
            "editable_text_shapes": sum(1 for s in slides for sh in s["shapes"] if "text" in sh),
            "non_text_shapes": sum(1 for s in slides for sh in s["shapes"] if "text" not in sh)}


def numeric_audit(prs, allowed_text: str) -> list[dict]:
    allowed = C.numbers_in_text(allowed_text)
    out = []
    for i, slide in enumerate(prs.slides, start=1):
        for sh in slide.shapes:
            if not sh.has_text_frame:
                continue
            nums = C.numbers_in_text(sh.text_frame.text)
            bad = sorted(n for n in nums if n not in allowed)
            if bad:
                out.append({"slide": i, "shape": sh.name, "numbers_not_in_source": bad,
                            "text": sh.text_frame.text[:200]})
    return out


def deck_text(prs) -> str:
    parts = []
    for slide in prs.slides:
        for sh in slide.shapes:
            if sh.has_text_frame:
                parts.append(sh.text_frame.text)
    return "\n".join(parts)


# --------------------------------------------------------------------------- #
# reports
# --------------------------------------------------------------------------- #


def write_diff(path: Path, log: list[dict]) -> None:
    lines = ["# Edit diff", "", "| Op | Kind | Slide | Status | Before | After |", "|---|---|---:|---|---|---|"]
    for e in log:
        before = e.get("before")
        after = e.get("after")
        if isinstance(before, list):
            before = " / ".join(str(x) for x in before[:3])
        if isinstance(after, list):
            after = " / ".join(str(x) for x in after[:3])
        lines.append(f"| {e.get('op_id')} | {e.get('op')} | {e.get('slide') or '-'} | {e.get('status')} | "
                     f"{str(before or '')[:90]} | {str(after or '')[:90]} |")
    C.write_text(path, "\n".join(lines) + "\n")


def write_report(path: Path, result: dict, audit: dict, log: list[dict], preview: dict, mode: str) -> None:
    lines = ["# Presentation generation/editing report", "",
             f"- Mode: **{mode}**",
             f"- Slides: **{audit['slide_count']}**; size: {audit['slide_width_in']} × {audit['slide_height_in']} in",
             f"- Editable text shapes: {audit['editable_text_shapes']}; non-text shapes: {audit['non_text_shapes']}",
             f"- Fonts: {', '.join(audit['fonts']) or 'not set explicitly'}; sizes: {', '.join(str(x) for x in audit['font_sizes']) or 'not set explicitly'}",
             f"- Grid: title-left values {audit['grid']['title_left_values']}; title-top values {audit['grid']['title_top_values']}",
             f"- Overflow flags: **{len(audit['overflow_flags'])}**; off-slide shapes: **{len(audit['off_slide'])}**",
             f"- Preview: {'rendered' if preview.get('rendered') else 'NOT rendered — ' + str(preview.get('reason'))}",
             "", "## Edit operations", "",
             "| Op | Kind | Slide | Status | Detail |", "|---|---|---:|---|---|"]
    for e in log:
        lines.append(f"| {e.get('op_id')} | {e.get('op')} | {e.get('slide') or '-'} | {e.get('status')} | {str(e.get('detail') or '')[:100]} |")
    lines += ["", "## Slide audit", "",
              "| # | Layout | Title | Text shapes | Overflow risks |", "|---:|---|---|---:|---|"]
    for s in audit["slides"]:
        risks = [sh["name"] for sh in s["shapes"] if sh.get("overflow", {}).get("risk") in {"high", "medium"}]
        lines.append(f"| {s['n']} | {s['layout']} | {str(s['title'] or '')[:60]} | "
                     f"{sum(1 for sh in s['shapes'] if 'text' in sh)} | {', '.join(risks) or '-'} |")
    lines += ["", "## Limits", ""]
    for u in result.get("uncertainty") or []:
        lines.append(f"- {u}")
    C.write_text(path, "\n".join(lines) + "\n")


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #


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

    starting = find_starting_deck(input_dir, case)
    template = find_template(input_dir, case)
    source = find_source(input_dir, case)
    mode = "edit" if starting else "generate"
    if starting:
        rb.add_source(starting)
    if template:
        rb.add_source(template)
    if source:
        rb.add_source(source)

    if not starting and not source:
        rb.data["uncertainty"].append("Neither a starting .pptx nor a paper/text source was found.")
        rb.finish("empty", "No presentation source to generate or edit.")
        rb.apply_contract({})
        rb.write()
        return 0

    if not D.HAVE_PPTX:
        rb.data["uncertainty"].append("python-pptx is not installed: no deck can be written.")
        rb.finish("partial", "python-pptx missing; text plan only.")
        rb.apply_contract({})
        rb.write()
        return 0

    source_text = ""
    outline = None
    if mode == "edit":
        inventory = D.deck_inventory(starting)
        plan = build_edit_plan(inventory, case, task)
        versions = C.ensure_dir(out_dir / "versions")
        shutil.copy2(starting, versions / "v1_starting.pptx")
        deck_path = out_dir / "deck.pptx"
        shutil.copy2(starting, deck_path)
        prs = D.Presentation(str(deck_path))
        before_text = deck_text(prs)
        source_text = before_text + "\n" + (C.read_text(source) if source and source.suffix.lower() in {".md", ".txt"} else "")
        if args.stage == "finalize" and Path(args.work, "edit_plan.json").exists():
            try:
                agent = C.read_json(Path(args.work) / "edit_plan.json")
                ops = normalise_ops(agent)
                if ops:
                    plan["operations"] = ops
                    plan["agent_plan"] = True
            except Exception as exc:
                rb.data["uncertainty"].append(f"Agent edit plan unreadable ({exc}); baseline plan used.")
        log = apply_ops(prs, plan["operations"])
        prs.save(str(deck_path))
    else:
        if source.suffix.lower() == ".pdf":
            pages, status = D.load_pages(source)
        else:
            text = C.read_text(source)
            pages = [{"page": i + 1, "text": text[i:i + 3500], "chars": len(text[i:i + 3500])}
                     for i in range(0, len(text), 3500)]
            status = "ok"
        source_text = "\n".join(p.get("text") or "" for p in pages)
        if not source_text.strip():
            rb.finish("partial", "Source has no extractable text; no deck fabricated.")
            rb.data["uncertainty"].append("No extractable text in the source.")
            rb.apply_contract({})
            rb.write()
            return 0
        outline = D.build_outline(pages, case, task, C.rel_to(source, input_dir))
        outline = D.verify_outline(outline, pages)
        # drop slides with failed headline numbers, and failed bullets
        kept = []
        for s in outline["slides"]:
            if s.get("role") == "result" and not s.get("message_numbers_valid", True):
                continue
            s["bullets"] = s.get("verified_bullets") or []
            kept.append(s)
        for i, s in enumerate(kept, start=1):
            s["n"] = i
        outline["slides"] = kept
        deck_path = out_dir / "deck.pptx"
        build = D.build_deck(outline, deck_path, template=str(template) if template else None,
                             design={"margin": 0.6, "title_size": 28, "body_size": 18})
        log = [{"op_id": "G001", "op": "generate", "slide": None, "status": "applied" if build.get("ok") else "error",
                "detail": f"{len(outline['slides'])} slides from {Path(source).name}", "before": None, "after": None}]
        C.write_json(out_dir / "outline.json", outline)

    audit = audit_deck(D.Presentation(str(deck_path)), {})
    preview = D.render_preview(deck_path, out_dir)
    nums = numeric_audit(D.Presentation(str(deck_path)), source_text)

    # content preservation
    if mode == "edit":
        before_prs = D.Presentation(str(out_dir / "versions" / "v1_starting.pptx"))
        before_chars = len(deck_text(before_prs))
        after_chars = len(deck_text(D.Presentation(str(deck_path))))
        changes = {"before_chars": before_chars, "after_chars": after_chars,
                   "delta_chars": after_chars - before_chars,
                   "unexplained_removed_chars": max(0, before_chars - after_chars -
                                                    sum(len(str(x)) for e in log for x in (e.get("before") or []) if isinstance(x, str)))}
        diff = " | ".join(f"{e['op_id']}:{e['status']}" for e in log)
    else:
        changes = {"before_chars": 0, "after_chars": len(deck_text(D.Presentation(str(deck_path)))),
                   "delta_chars": len(deck_text(D.Presentation(str(deck_path)))), "unexplained_removed_chars": 0}
        diff = "generated"

    C.write_json(out_dir / "edit_plan.json", plan if mode == "edit" else {"mode": "generate", "operations": log,
                                                                          "note": "No edits; generation log only."})
    C.write_json(out_dir / "change_log.json", {"mode": mode, "operations": log, "content": changes})
    C.write_json(out_dir / "grid_report.json", audit)
    C.write_json(out_dir / "numeric_check.json", {"violations": nums,
                                                  "policy": "every number in the final deck must occur in the source deck/text or an explicit replacement"})
    write_diff(out_dir / "diff.md", log)
    write_report(out_dir / "deck_report.md", rb.data, audit, log, preview, mode)

    counts = {"source_slides": (len(D.deck_inventory(starting).get("slides") or []) if mode == "edit" else 0),
              "slides": audit["slide_count"], "operations": len(log),
              "applied": sum(1 for e in log if e["status"] == "applied"),
              "errors": sum(1 for e in log if e["status"] == "error"),
              "overflow_flags": len(audit["overflow_flags"]),
              "off_slide": len(audit["off_slide"]),
              "numeric_violations": len(nums),
              "preview_rendered": bool(preview.get("rendered"))}
    rb.data["counts"] = counts
    rb.data["mode"] = mode
    rb.data["edit_log"] = log
    rb.data["grid_report"] = audit
    rb.data["content_preservation"] = changes
    rb.data["numeric_check"] = {"violations": nums}
    rb.data["preview"] = preview
    rb.data["outline"] = outline

    if mode == "edit" and not plan.get("operations"):
        rb.data["uncertainty"].append("No edit operation was specified; the deck is byte-identical to the starting deck except for the copy.")
        counts["applied"] = 0
    if nums:
        rb.data["uncertainty"].append(f"{len(nums)} text shapes contain numbers that are not in the source deck/text; review before delivery.")
    if audit["overflow_flags"]:
        rb.data["uncertainty"].append(f"{len(audit['overflow_flags'])} text shapes have a medium/high overflow risk; font size was not silently reduced.")
    if audit["off_slide"]:
        rb.data["uncertainty"].append(f"{len(audit['off_slide'])} shapes extend beyond the slide boundary.")
    if changes.get("unexplained_removed_chars", 0) > 20:
        rb.data["uncertainty"].append("Text was removed that is not accounted for by the logged operations; review diff.md.")
    if not preview.get("rendered"):
        rb.data["uncertainty"].append("Preview not rendered: " + str(preview.get("reason")) + ".")
    if mode == "edit":
        rb.data["uncertainty"].append("The starting deck was preserved as versions/v1_starting.pptx; untouched shapes were not reformatted.")

    status = "ok"
    if counts["errors"] or counts["numeric_violations"] or counts["slides"] == 0:
        status = "partial"
    rb.finish(status, f"{mode} mode: {counts['slides']} slides, {counts['applied']}/{counts['operations']} operations applied, "
                      f"{counts['overflow_flags']} overflow flags, preview {'rendered' if counts['preview_rendered'] else 'not rendered'}.")
    rb.apply_contract({"edit_log": "edit_log", "grid_report": "grid_report", "counts": "counts",
                       "preview": "preview", "outline": "outline"})
    for p, kind in [(deck_path, "presentation"), (out_dir / "change_log.json", "log"),
                    (out_dir / "diff.md", "log"), (out_dir / "grid_report.json", "report"),
                    (out_dir / "deck_report.md", "report"), (out_dir / "numeric_check.json", "report"),
                    (out_dir / "versions" / "v1_starting.pptx", "presentation"),
                    (out_dir / "preview.pdf", "preview"), (out_dir / "preview.png", "preview"),
                    (out_dir / "preview_not_rendered.json", "preview")]:
        if p.exists():
            rb.add_artifact(p, kind)
    rb.write()
    return 0


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Academic presentation generation and editing")
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--input-dir", default=None)
    ap.add_argument("--stage", default="prepare", choices=["prepare", "finalize"])
    return ap.parse_args(argv)


if __name__ == "__main__":
    sys.exit(run(parse_args()))
