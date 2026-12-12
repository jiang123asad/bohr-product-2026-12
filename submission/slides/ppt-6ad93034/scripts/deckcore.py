"""Shared helpers for paper-to-deck, deck editing and template adaptation.

Requires python-pptx for deck writing and PyMuPDF (or pypdf) for PDF text.
Every helper degrades with an explicit reason instead of inventing content.
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import common as C

try:
    from pptx import Presentation  # type: ignore
    from pptx.util import Inches, Pt, Emu  # type: ignore
    from pptx.dml.color import RGBColor  # type: ignore
    from pptx.enum.text import PP_ALIGN, MSO_ANCHOR  # type: ignore
    from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER  # type: ignore
    from pptx.oxml.ns import qn  # type: ignore
    HAVE_PPTX = True
except Exception:
    Presentation = None
    HAVE_PPTX = False
try:
    import pymupdf  # type: ignore
    HAVE_FITZ = True
except Exception:
    try:
        import fitz as pymupdf  # type: ignore
        HAVE_FITZ = True
    except Exception:
        pymupdf = None
        HAVE_FITZ = False


# --------------------------------------------------------------------------- #
# PDF extraction
# --------------------------------------------------------------------------- #


def load_pages(pdf_path: str | Path) -> tuple[list[dict], str]:
    """Return pages [{page, text, width, height}] and a status message."""
    text, pages = C.extract_pdf_text(pdf_path)
    out = []
    for p in pages:
        out.append({"page": p.get("page"), "text": p.get("text", ""),
                    "chars": p.get("chars", len(p.get("text", ""))),
                    "error": p.get("error")})
    if not text.strip():
        return out, "no_extractable_text"
    return out, "ok"


SECTION_RE = re.compile(
    r"^\s*(?:\d+(?:\.\d+)*[\.\s]+)?(abstract|summary|introduction|background|related work|"
    r"materials? and methods?|methods?|methodology|results?|findings|discussion|"
    r"conclusions?|limitations?|future work|references|acknowledg(?:e)?ments?|"
    r"supplementary(?: material)?|appendix)\s*$", re.IGNORECASE)
CAPTION_RE = re.compile(r"^\s*(figure|fig\.?|table)\s*([0-9]+[A-Za-z]?)\s*[\.:|\-–]?\s*(.*)$", re.IGNORECASE)


@dataclass
class Sentence:
    text: str
    page: int
    section: str
    order: int


def split_sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text or "").strip()
    if not text:
        return []
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(])", text)
    return [p.strip() for p in parts if len(p.strip()) >= 20]


def parse_document(pages: list[dict]) -> dict:
    sentences: list[Sentence] = []
    sections: list[dict] = []
    captions: list[dict] = []
    current = "Front matter"
    order = 0
    section_start_page = pages[0]["page"] if pages else 1
    section_start_text = ""
    for p in pages:
        lines = (p["text"] or "").splitlines()
        for line in lines:
            stripped = line.strip()
            if not stripped:
                continue
            m = SECTION_RE.match(stripped)
            if m and len(stripped) <= 60:
                if current and section_start_text:
                    sections.append({"name": current, "start_page": section_start_page,
                                     "end_page": p["page"], "text": section_start_text.strip()})
                current = m.group(1).title()
                section_start_page = p["page"]
                section_start_text = ""
                continue
            cap = CAPTION_RE.match(stripped)
            if cap:
                captions.append({"kind": cap.group(1).lower().replace(".", ""), "label": f"{cap.group(1).title()} {cap.group(2)}",
                                 "number": cap.group(2), "page": p["page"], "caption": stripped[:400]})
            for s in split_sentences(stripped):
                sentences.append(Sentence(s, p["page"], current, order))
                order += 1
            section_start_text += " " + stripped
    if section_start_text:
        sections.append({"name": current, "start_page": section_start_page,
                         "end_page": pages[-1]["page"] if pages else 1, "text": section_start_text.strip()})
    return {"sentences": [s.__dict__ for s in sentences], "sections": sections, "captions": captions}


def guess_title(pages: list[dict]) -> str:
    if not pages:
        return ""
    candidates = []
    for line in (pages[0]["text"] or "").splitlines()[:40]:
        s = line.strip()
        if 8 <= len(s) <= 220 and not re.match(r"^(abstract|keywords|doi|http|www|received|accepted|published)", s, re.I):
            if s.lower() not in {"research article", "original article", "article"}:
                candidates.append(s)
    if not candidates:
        return ""
    # prefer the longest early line that is not an author list
    for s in candidates[:6]:
        if len(s.split()) >= 3 and not re.match(r"^[\d\s,.;]+$", s):
            return s
    return candidates[0]


def guess_authors(pages: list[dict], title: str) -> str:
    if not pages:
        return ""
    lines = [l.strip() for l in (pages[0]["text"] or "").splitlines() if l.strip()]
    try:
        idx = lines.index(title)
    except ValueError:
        idx = 0
    for line in lines[idx + 1: idx + 5]:
        if 5 <= len(line) <= 200 and (" and " in line or "," in line) and not re.search(r"@|http|doi", line, re.I):
            return line
    return ""


def extract_figures(pdf_path: str | Path, out_dir: Path, captions: list[dict]) -> dict:
    """Extract the largest embedded image on each figure-caption page.

    This is deliberately conservative: if the page has no image, or the image is
    tiny (logo/icon), nothing is returned for that figure. A missing figure is
    reported, never replaced by a generated placeholder.
    """
    result: dict[str, dict] = {}
    if not HAVE_FITZ:
        return result
    try:
        doc = pymupdf.open(str(pdf_path))
    except Exception:
        return result
    assets = out_dir / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    for cap in captions:
        if cap.get("kind") != "figure":
            continue
        label = cap.get("label")
        page_no = cap.get("page")
        if not label or not isinstance(page_no, int) or page_no < 1 or page_no > len(doc):
            continue
        page = doc[page_no - 1]
        best = None
        for img in page.get_images(full=True):
            xref, width, height = img[0], img[2], img[3]
            if width * height < 40000:
                continue
            if best is None or width * height > best[1] * best[2]:
                best = (xref, width, height)
        if not best:
            continue
        try:
            pix = doc.extract_image(best[0])
            ext = pix.get("ext", "png")
            path = assets / f"{re.sub(r'[^A-Za-z0-9]+', '_', label)}.{ext}"
            path.write_bytes(pix["image"])
            result[label] = {"path": str(path), "page": page_no, "width": best[1], "height": best[2]}
        except Exception:
            continue
    doc.close()
    return result



# --------------------------------------------------------------------------- #
# outline
# --------------------------------------------------------------------------- #


def _norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _short(text: str, limit: int = 110) -> str:
    text = _norm_ws(text)
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return cut.rstrip(".,;:") + "…"


def _score_result(s: dict) -> float:
    t = s["text"]
    score = 0.0
    if re.search(r"\d", t):
        score += 3
    if re.search(r"\bp\s*[=<>]|95%\s*CI|confidence interval|%\b|\bn\s*=\s*\d+", t, re.I):
        score += 2.5
    if re.search(r"increas|decreas|higher|lower|reduc|improv|greater|significant|associated", t, re.I):
        score += 1.5
    if 45 <= len(t) <= 260:
        score += 1
    if re.search(r"figure|table", t, re.I):
        score += 0.5
    return score


def _pick(sentences: list[dict], section_names: set[str], predicate=None, limit=6) -> list[dict]:
    pool = [s for s in sentences if str(s.get("section", "")).lower() in section_names]
    if not pool:
        pool = list(sentences)
    if predicate:
        pool = [s for s in pool if predicate(s["text"])]
    return pool[:limit]


def build_outline(pages: list[dict], case: dict, task: str, source_name: str) -> dict:
    doc = parse_document(pages)
    sentences = doc["sentences"]
    title = guess_title(pages)
    authors = guess_authors(pages, title)
    target = int(C.deep_find(case, ["slide_count", "num_slides", "slides"]) or 9)
    audience = C.deep_find(case, ["audience", "target_audience"]) or "peer researchers"
    duration = C.deep_find(case, ["duration_min", "duration", "talk_minutes"]) or None
    language = C.deep_find(case, ["language"]) or "en"

    abstract = _pick(sentences, {"abstract", "summary"}, limit=8)
    if not abstract:
        abstract = sentences[:4]
    methods = _pick(sentences, {"methods", "method", "materials and methods", "methodology"}, limit=8)
    results_pool = [s for s in sentences if s["section"].lower() in {"results", "result", "findings"}]
    if not results_pool:
        results_pool = [s for s in abstract if re.search(r"\d", s["text"])] + [s for s in sentences if re.search(r"\d", s["text"])]
    results_pool = sorted(results_pool, key=lambda s: (-_score_result(s), s["order"]))
    conclusions = _pick(sentences, {"conclusion", "conclusions", "discussion"}, limit=10)
    if not conclusions:
        conclusions = sentences[-6:]
    limitations = [s for s in sentences if re.search(r"limitation|small sample|future (work|research)|cannot|not generaliz|single[- ]cent(er|re)|preclinical|further stud", s["text"], re.I)]
    limitations = sorted(limitations, key=lambda s: s["order"])[:5]

    # de-duplicate result sentences by leading 60 chars
    seen = set()
    unique_results = []
    for s in results_pool:
        key = s["text"][:80].lower()
        if key in seen:
            continue
        seen.add(key)
        unique_results.append(s)

    n_results = max(1, min(5, target - 5))
    n_results = min(n_results, max(1, len(unique_results)))
    chosen_results = unique_results[:n_results]
    used_quotes = set()

    def bullets_from(pool, count):
        out = []
        for s in pool:
            q = _norm_ws(s["text"])
            if q.lower() in used_quotes:
                continue
            used_quotes.add(q.lower())
            out.append({"text": _short(q, 180), "quote": q, "page": s["page"], "section": s["section"]})
            if len(out) >= count:
                break
        return out

    slides: list[dict] = []
    def add(role, message, bullets, anchor_page, section, notes, figure=None, table=None, subtitle=None):
        slides.append({"n": len(slides) + 1, "role": role, "message": _short(message, 120),
                       "subtitle": subtitle, "bullets": bullets,
                       "anchor": {"page": anchor_page, "section": section, "figure": figure, "table": table},
                       "notes": notes})

    add("title", title or f"Presentation of {Path(source_name).name}",
        [], pages[0]["page"] if pages else 1, "Title",
        "Open with the paper's own title. State the question and why the audience should care, then preview the arc.",
        subtitle=authors or f"Source: {Path(source_name).name}")

    qbul = bullets_from(abstract, 2)
    add("question", "What question does the paper address?", qbul, qbul[0]["page"] if qbul else 1, "Abstract",
        "Do not read the slide. Say the question in one sentence, then point to the gap the paper targets.")

    mbul = bullets_from(methods, 4)
    if not mbul:
        mbul = bullets_from(abstract, 3)
    add("approach", "How the study was designed", mbul, mbul[0]["page"] if mbul else 1, "Methods",
        "Walk the design left to right: population or material, intervention, comparator, outcome. Mention the main limitation of the design only if the paper does.")

    for s in chosen_results:
        caption = next((c for c in doc["captions"] if c["page"] == s["page"] and
                        (c["label"].lower() in s["text"].lower() or c["kind"] in s["text"].lower())), None)
        def _words(t):
            return {w.lower() for w in re.findall(r"[A-Za-z]{5,}", t)}
        base_words = _words(s["text"])
        support = [x for x in results_pool if x["order"] != s["order"]
                   and len(base_words & _words(x["text"])) >= 2]
        support = bullets_from(support, 2)
        bullets = []
        if caption:
            bullets.append({"text": _short(caption["caption"], 160), "quote": caption["caption"],
                            "page": caption["page"], "section": "Caption"})
        for b in support:
            if _norm_ws(b["quote"]).lower() != _norm_ws(s["text"]).lower():
                bullets.append(b)
        bullets = bullets[:3]
        add("result", s["text"], bullets, s["page"], s["section"],
            "State the claim in one sentence. Point to the figure or table and give the effect size, n and uncertainty exactly as reported. Do not extrapolate.",
            figure=caption["label"] if caption and caption["kind"] == "figure" else None,
            table=caption["label"] if caption and caption["kind"] == "table" else None)

    cbul = bullets_from(conclusions, 3)
    if cbul:
        add("interpretation", "What the authors conclude", cbul, cbul[0]["page"], "Discussion",
            "Separate what the data show from what the authors infer. Flag any causal language that the design cannot support.")
    lbul = bullets_from(limitations, 3)
    if lbul:
        add("limitations", "Limitations the authors report", lbul, lbul[0]["page"], "Limitations",
            "Read the limitation in the authors' own terms. If the paper does not state one, say that explicitly rather than inventing it.")
    tbul = bullets_from(conclusions + abstract, 3)
    if tbul:
        add("takeaways", "Take-home messages", tbul[:3], tbul[0]["page"], "Conclusion",
            "Close with two or three sentences the audience can repeat. Do not add a claim that is not on the earlier slides.")

    # add backup slides if the requested count is higher and source material remains
    extra = [s for s in unique_results[n_results:] if s["text"].lower() not in used_quotes]
    while len(slides) < target and extra:
        s = extra.pop(0)
        b = bullets_from([s], 2)
        if not b:
            continue
        add("backup", "Additional reported result", b, b[0]["page"], s["section"],
            "Backup slide: use only if a question requires it. It is not part of the main arc.")

    # trim to target, never below the core arc
    if len(slides) > target:
        keep_roles = ["title", "question", "approach"]
        prioritized = [s for s in slides if s["role"] in keep_roles]
        results = [s for s in slides if s["role"] == "result"]
        tail = [s for s in slides if s["role"] in {"interpretation", "limitations", "takeaways"}]
        remaining = target - len(prioritized) - len(tail)
        slides = prioritized + results[:max(1, remaining)] + tail

    for i, s in enumerate(slides, start=1):
        s["n"] = i
    return {"paper_title": title, "authors": authors, "source": source_name,
            "audience": audience, "duration_min": duration, "language": language,
            "target_slide_count": target, "actual_slide_count": len(slides),
            "sections": [{"name": x["name"], "start_page": x["start_page"], "end_page": x["end_page"]} for x in doc["sections"]],
            "captions": doc["captions"], "slides": slides,
            "notes": "Heuristic outline built only from extracted PDF text; verify every quote.",
            "created_by": "deterministic baseline"}


def verify_outline(outline: dict, pages: list[dict]) -> dict:
    page_text = {p["page"]: _norm_ws(p["text"]) for p in pages}
    rejected = []
    for slide in outline.get("slides", []):
        anchor_page = slide.get("anchor", {}).get("page")
        text_here = page_text.get(anchor_page, "")
        verified = []
        for b in slide.get("bullets", []):
            q = _norm_ws(b.get("quote", ""))
            ok_quote = bool(q) and _norm_ws(q).lower() in text_here.lower()
            nums = re.findall(r"(?<![A-Za-z])[-+]?\d+(?:\.\d+)?%?", f"{b.get('text','')} {q}")
            bad_nums = []
            for tok in nums:
                val = tok.rstrip("%")
                if not re.search(r"(?<![0-9.])" + re.escape(val) + r"(?![0-9])", text_here):
                    bad_nums.append(tok)
            ok_num = not bad_nums
            rec = {**b, "quote_verified": ok_quote, "numeric_check": "pass" if ok_num else "fail",
                   "missing_numbers": bad_nums}
            verified.append(rec)
            if not ok_quote or not ok_num:
                rejected.append({"slide": slide.get("n"), "text": b.get("text"), "quote_verified": ok_quote,
                                 "missing_numbers": bad_nums})
        slide["verified_bullets"] = [b for b in verified if b["quote_verified"] and b["numeric_check"] == "pass"]
        nums_msg = re.findall(r"(?<![A-Za-z])[-+]?\d+(?:\.\d+)?%?", slide.get("message", ""))
        slide["message_numbers_valid"] = all(
            re.search(r"(?<![0-9.])" + re.escape(t.rstrip("%")) + r"(?![0-9])", text_here) for t in nums_msg
        ) if nums_msg else True
        slide["anchor_valid"] = bool(text_here)
    outline["verification"] = {"rejected_bullets": rejected,
                               "verified_slides": sum(1 for s in outline["slides"] if s.get("verified_bullets")),
                               "total_slides": len(outline["slides"]),
                               "numeric_policy": "any number on a slide must appear on its anchor page"}
    return outline


# --------------------------------------------------------------------------- #
# pptx helpers
# --------------------------------------------------------------------------- #

FONT = "Arial"
INK = RGBColor(0x1A, 0x1A, 0x1A)
MUTED = RGBColor(0x5A, 0x5A, 0x5A)
BRAND = RGBColor(0x00, 0x72, 0xB2)


def _set_run(run, size=16, bold=False, color=INK, font=FONT, italic=False):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.name = font
    run.font.color.rgb = color


def _bullet(paragraph, char="•"):
    pPr = paragraph._p.get_or_add_pPr()
    for tag in ("a:buNone", "a:buChar", "a:buAutoNum"):
        for e in pPr.findall(qn(tag)):
            pPr.remove(e)
    buFont = pPr.makeelement(qn("a:buFont"), {"typeface": "Arial"})
    buChar = pPr.makeelement(qn("a:buChar"), {"char": char})
    pPr.append(buFont)
    pPr.append(buChar)


def add_text(slide, left, top, width, height, text, size=16, bold=False, color=INK,
             align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, font=FONT, line_spacing=1.0):
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(0.02)
    tf.margin_top = tf.margin_bottom = Inches(0.02)
    tf.vertical_anchor = anchor
    lines = str(text).split("\n")
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = line_spacing
        r = p.add_run()
        r.text = line
        _set_run(r, size=size, bold=bold, color=color, font=font)
    return box


def add_bullets(slide, left, top, width, height, bullets, size=16, color=INK,
                spacing_after=6, font=FONT):
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(0.02)
    tf.margin_top = tf.margin_bottom = Inches(0.02)
    tf.vertical_anchor = MSO_ANCHOR.TOP
    for i, b in enumerate(bullets):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(spacing_after)
        p.line_spacing = 1.05
        r = p.add_run()
        r.text = str(b)
        _set_run(r, size=size, color=color, font=font)
        _bullet(p)
    return box


def add_footer(slide, index, total, source_short, width=13.333, color=MUTED):
    add_text(slide, 0.55, 7.12, 8.0, 0.25, source_short, size=8, color=color)
    add_text(slide, width - 1.2, 7.12, 0.65, 0.25, f"{index}/{total}", size=8,
             color=color, align=PP_ALIGN.RIGHT)


def find_layout(prs, kind):
    layouts = list(prs.slide_layouts)
    if not layouts:
        return None
    patterns = {
        "title": ["title slide", "title", "cover"],
        "section": ["section header", "section"],
        "content": ["title and content", "content", "title, content", "body"],
        "picture": ["picture with caption", "title and content", "content"],
        "blank": ["blank"],
    }.get(kind, ["title and content", "content"])
    for pat in patterns:
        for layout in layouts:
            if pat in (layout.name or "").lower():
                return layout
    idx = {"title": 0, "section": 1, "content": 1, "picture": 1, "blank": 6}.get(kind, 1)
    return layouts[min(idx, len(layouts) - 1)]


def placeholder_by_type(slide, types):
    for ph in slide.placeholders:
        if ph.placeholder_format.type in types:
            return ph
    return None


def fill_placeholder(ph, text, size=None, bold=None, color=None, font=None):
    if ph is None:
        return False
    tf = ph.text_frame
    tf.clear()
    p = tf.paragraphs[0]
    r = p.add_run()
    r.text = str(text)
    _set_run(r, size=size or 20, bold=bold if bold is not None else False,
             color=color or INK, font=font or FONT)
    return True


def theme_fonts(prs) -> dict:
    """Read major/minor Latin typefaces from the theme XML, if present."""
    out = {"major": None, "minor": None}
    try:
        master = prs.slide_masters[0]
        from lxml import etree
        root = master.part.package.presentation_part.element
        # theme is not directly exposed; fall back to shape fonts
    except Exception:
        pass
    for master in prs.slide_masters:
        for shape in master.shapes:
            if shape.has_text_frame and shape.text_frame.text.strip():
                out["minor"] = shape.text_frame.paragraphs[0].runs[0].font.name if shape.text_frame.paragraphs[0].runs else None
                break
    return out


def build_deck(outline: dict, out_path: Path, template: str | None = None,
               design: dict | None = None, images: dict | None = None) -> dict:
    if not HAVE_PPTX:
        return {"ok": False, "reason": "python-pptx is not installed"}
    design = design or {}
    font = design.get("font") or FONT
    prs = Presentation(template) if template and Path(template).exists() else Presentation()
    blank_mode = not (template and Path(template).exists())
    if blank_mode:
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
    width_in = prs.slide_width / 914400
    height_in = prs.slide_height / 914400
    margin = float(design.get("margin", 0.6))
    title_top = float(design.get("title_top", 0.45))
    title_size = int(design.get("title_size", 28))
    body_size = int(design.get("body_size", 18))
    slides_meta = []
    total = len(outline["slides"])
    source_short = Path(outline.get("source", "")).name

    for item in outline["slides"]:
        role = item.get("role", "content")
        kind = "title" if role == "title" else ("section" if role == "backup" else "content")
        layout = find_layout(prs, "blank" if blank_mode else kind)
        slide = prs.slides.add_slide(layout) if layout is not None else prs.slides.add_slide(prs.slide_layouts[0])
        # remove empty placeholders except title/body/picture
        title_ph = placeholder_by_type(slide, {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE})
        body_ph = placeholder_by_type(slide, {PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT})
        filled = set()
        if role == "title":
            if title_ph is not None:
                fill_placeholder(title_ph, item.get("message", ""), size=max(24, title_size), bold=True, font=font)
                filled.add(id(title_ph))
            else:
                add_text(slide, margin, height_in * 0.28, width_in - 2 * margin, 1.5,
                         item.get("message", ""), size=max(24, title_size), bold=True, font=font)
            sub = item.get("subtitle") or ""
            sub_ph = placeholder_by_type(slide, {PP_PLACEHOLDER.SUBTITLE})
            if sub and sub_ph is not None:
                fill_placeholder(sub_ph, sub, size=16, color=MUTED, font=font)
                filled.add(id(sub_ph))
            elif sub:
                add_text(slide, margin, height_in * 0.58, width_in - 2 * margin, 0.8, sub, size=16, color=MUTED, font=font)
        else:
            if title_ph is not None:
                fill_placeholder(title_ph, item.get("message", ""), size=title_size, bold=True, font=font)
                filled.add(id(title_ph))
            else:
                add_text(slide, margin, title_top, width_in - 2 * margin, 0.9,
                         item.get("message", ""), size=title_size, bold=True, font=font)
            bullets = [b.get("text", "") for b in item.get("verified_bullets", item.get("bullets", []))]
            bullets = [b for b in bullets if b]
            picture = None
            if images:
                for key in (item.get("anchor", {}).get("figure"), item.get("anchor", {}).get("table")):
                    if key and key in images:
                        picture = images[key]
                        break
            if picture and Path(picture).exists():
                add_text(slide, margin, title_top + 1.05, width_in * 0.47 - margin, 0.4, "Evidence", size=11, bold=True, color=BRAND, font=font)
                try:
                    slide.shapes.add_picture(str(picture), Inches(margin), Inches(title_top + 1.45),
                                             width=Inches(width_in * 0.47 - margin))
                except Exception:
                    pass
                add_bullets(slide, width_in * 0.50, title_top + 1.15, width_in * 0.50 - margin,
                            height_in - title_top - 1.8, bullets, size=body_size, font=font)
            elif body_ph is not None and bullets:
                tf = body_ph.text_frame
                tf.clear()
                for i, b in enumerate(bullets):
                    p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                    p.space_after = Pt(6)
                    r = p.add_run()
                    r.text = b
                    _set_run(r, size=body_size, color=INK, font=font)
                    _bullet(p)
                filled.add(id(body_ph))
            else:
                add_bullets(slide, margin, title_top + 1.15, width_in - 2 * margin,
                            height_in - title_top - 1.8, bullets, size=body_size, font=font)
        # source line
        anchor = item.get("anchor", {})
        loc = f"p. {anchor.get('page')}"
        if anchor.get("figure"):
            loc += f" · {anchor['figure']}"
        if anchor.get("table"):
            loc += f" · {anchor['table']}"
        add_text(slide, margin, height_in - 0.62, width_in * 0.75, 0.3,
                 f"Source: {loc}" + (f" · {source_short}" if source_short else ""), size=8, color=MUTED, font=font)
        add_footer(slide, item.get("n", len(prs.slides)), total, "", width=width_in)
        # notes
        try:
            notes = slide.notes_slide.notes_text_frame
            notes.text = item.get("notes", "")
        except Exception:
            pass
        # remove unfilled placeholders
        for ph in list(slide.placeholders):
            if id(ph) in filled:
                continue
            if ph.has_text_frame and not ph.text_frame.text.strip():
                el = ph._element
                el.getparent().remove(el)
        slides_meta.append({"n": item.get("n"), "role": role, "message": item.get("message"),
                            "layout": layout.name if layout is not None else None,
                            "bullets": len(item.get("verified_bullets", item.get("bullets", []))),
                            "has_notes": bool(item.get("notes"))})
    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    return {"ok": True, "path": str(out_path), "slides": slides_meta,
            "slide_width_in": round(width_in, 3), "slide_height_in": round(height_in, 3),
            "template": str(template) if template else None}


# --------------------------------------------------------------------------- #
# preview
# --------------------------------------------------------------------------- #


def find_soffice() -> str | None:
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if exe:
        return exe
    candidates = [
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
        "/usr/bin/soffice", "/usr/local/bin/soffice", "/opt/libreoffice/program/soffice",
        "/Applications/LibreOffice.app/Contents/MacOS/soffice",
    ]
    for c in candidates:
        if Path(c).exists():
            return c
    return None


def render_preview(pptx_path: Path, out_dir: Path, timeout: int = 120) -> dict:
    soffice = find_soffice()
    if not soffice:
        payload = {"rendered": False, "reason": "LibreOffice/soffice was not found on PATH or in common install locations",
                   "checked": ["PATH:soffice", "PATH:libreoffice", r"C:\Program Files\LibreOffice\program\soffice.exe",
                               "/usr/bin/soffice", "/Applications/LibreOffice.app/Contents/MacOS/soffice"]}
        C.write_json(out_dir / "preview_not_rendered.json", payload)
        return payload
    try:
        subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(out_dir), str(pptx_path)],
                       check=True, capture_output=True, timeout=timeout)
        pdf = out_dir / (pptx_path.stem + ".pdf")
        if not pdf.exists():
            raise RuntimeError("LibreOffice reported success but produced no PDF")
        png = None
        if HAVE_FITZ:
            doc = pymupdf.open(str(pdf))
            if len(doc):
                pix = doc[0].get_pixmap(dpi=150)
                png = out_dir / "preview.png"
                pix.save(str(png))
            doc.close()
        return {"rendered": True, "renderer": soffice, "pdf": str(pdf),
                "png": str(png) if png else None, "pages": len(pymupdf.open(str(pdf))) if HAVE_FITZ else None}
    except Exception as exc:
        payload = {"rendered": False, "reason": f"LibreOffice conversion failed: {exc}", "renderer": soffice}
        C.write_json(out_dir / "preview_not_rendered.json", payload)
        return payload


# --------------------------------------------------------------------------- #
# deck inspection / editing helpers
# --------------------------------------------------------------------------- #


def deck_inventory(path: str | Path) -> dict:
    if not HAVE_PPTX:
        return {"ok": False, "reason": "python-pptx not installed"}
    prs = Presentation(str(path))
    slides = []
    for i, slide in enumerate(prs.slides, start=1):
        shapes = []
        for sh in slide.shapes:
            rec = {"name": sh.name, "shape_id": sh.shape_id, "type": str(sh.shape_type),
                   "left": round(sh.left / 914400, 3) if sh.left is not None else None,
                   "top": round(sh.top / 914400, 3) if sh.top is not None else None,
                   "width": round(sh.width / 914400, 3) if sh.width is not None else None,
                   "height": round(sh.height / 914400, 3) if sh.height is not None else None}
            if sh.has_text_frame:
                rec["text"] = sh.text_frame.text
                rec["paragraphs"] = len(sh.text_frame.paragraphs)
                rec["font_sizes"] = sorted({r.font.size.pt for p in sh.text_frame.paragraphs for r in p.runs if r.font.size})
                rec["fonts"] = sorted({r.font.name for p in sh.text_frame.paragraphs for r in p.runs if r.font.name})
            shapes.append(rec)
        notes = ""
        try:
            notes = slide.notes_slide.notes_text_frame.text
        except Exception:
            pass
        slides.append({"n": i, "layout": slide.slide_layout.name, "shapes": shapes, "notes": notes})
    return {"ok": True, "slide_width_in": round(prs.slide_width / 914400, 3),
            "slide_height_in": round(prs.slide_height / 914400, 3),
            "masters": len(prs.slide_masters), "layouts": [l.name for l in prs.slide_layouts],
            "slides": slides}


def estimate_overflow(text: str, width_in: float, height_in: float, font_pt: float) -> dict:
    """Coarse text-fit estimate used only to flag risk, never to silently shrink text."""
    if not text:
        return {"risk": "none", "estimated_lines": 0}
    # average glyph width ≈ 0.52 em for Latin, 0.95 em for CJK
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin = len(text) - cjk
    avg_em = (0.95 * cjk + 0.52 * latin) / max(1, len(text))
    chars_per_line = max(1, int(width_in * 72 / (font_pt * avg_em)))
    lines = 0
    for para in str(text).split("\n"):
        lines += max(1, math.ceil(len(para) / chars_per_line))
    line_h = font_pt * 1.2 / 72
    needed = lines * line_h
    risk = "high" if needed > height_in * 1.0 else ("medium" if needed > height_in * 0.85 else "low")
    return {"risk": risk, "estimated_lines": lines, "estimated_height_in": round(needed, 2),
            "box_height_in": round(height_in, 2), "chars_per_line": chars_per_line}


def contrast_ratio(fg_hex: str, bg_hex: str) -> float | None:
    def lum(h):
        h = h.lstrip("#")
        vals = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        vals = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in vals]
        return 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]
    try:
        a, b = lum(fg_hex), lum(bg_hex)
        hi, lo = max(a, b), min(a, b)
        return (hi + 0.05) / (lo + 0.05)
    except Exception:
        return None
