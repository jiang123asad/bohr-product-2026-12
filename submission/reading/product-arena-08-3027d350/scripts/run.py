#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Research PDF structure parser.

Reads /input/case.json and the actual PDF(s) in /input.  Produces a structured
document model with sections, paragraphs, captions, tables, equations, figures,
references, page/bbox anchors and a parse-confidence report.

Backends: PyMuPDF (preferred), pypdf, pdftotext.  If the PDF has no usable text
layer the parser falls back to a provided text extraction only when one exists;
otherwise it reports ``ocr_required`` and never invents body text.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reading_common as rc  # noqa: E402

CHALLENGE_ID = "product-arena-08-3027d350"
VERSION = "1.0.0"

HEADING_NAMES = {
    "abstract", "summary", "introduction", "background", "related work", "methods",
    "method", "materials and methods", "material and methods", "methodology",
    "results", "results and discussion", "discussion", "conclusions", "conclusion",
    "references", "bibliography", "acknowledgements", "acknowledgments", "acknowledgement",
    "supplementary information", "supplementary material", "appendix", "keywords",
    "highlights", "author contributions", "funding", "data availability", "conflict of interest",
    "摘要", "引言", "前言", "方法", "材料与方法", "结果", "讨论", "结论", "参考文献", "致谢",
}
CAPTION_RE = re.compile(
    r"^\s*(?P<kind>Supplementary\s+)?(?P<label>Figure|Fig\.?|FIGURE|Table|TABLE|Scheme|Chart|Plate)\s*"
    r"(?P<number>[A-Za-z]?\d+(?:[.\-]\d+)?[a-zA-Z]?)\s*[.:|\u2014\-]?\s*", re.I)
EQ_NUM_RE = re.compile(r"[\(\[]\s*(\d+(?:\.\d+)?[a-zA-Z]?)\s*[\)\]]\s*$")
NUMBERED_HEAD_RE = re.compile(r"^\s*(\d+(?:\.\d+){0,3})\.?\s+(?P<title>[A-Z\u4e00-\u9fff(].{0,120})$")
DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")
PAGE_NO_RE = re.compile(r"^\s*(?:page\s*)?[-–—]?\s*\d{1,4}\s*[-–—]?\s*$", re.I)
MATH_CHARS = set("=≈≤≥<>±×÷∑∫√∂∇αβγδεζηθικλμνξοπρστυφχψωΓΔΘΛΞΠΣΦΨΩ∞→←↔∈∉⊂⊃∪∩")


# ------------------------------------------------------------------ input files
def collect_documents(case, input_dir):
    """Resolve PDF/text paths from many possible case shapes."""
    root = Path(input_dir)
    found = []

    def add(value, key=""):
        if isinstance(value, str):
            if value.lower().endswith((".pdf", ".txt", ".md")):
                found.append((value, key))
        elif isinstance(value, dict):
            for k in ("path", "file", "pdf", "filename", "local_path", "url"):
                v = value.get(k)
                if isinstance(v, str):
                    found.append((v, key or k))
                    break
        elif isinstance(value, list):
            for v in value:
                add(v, key)

    for key in ("pdf", "pdfs", "document", "documents", "files", "materials", "inputs", "sources", "paper", "papers"):
        if key in case:
            add(case[key], key)
    paths, seen = [], set()
    for raw, key in found:
        cand = Path(raw)
        if not cand.is_absolute():
            cand = root / raw
        if not cand.exists():
            hits = [p for p in rc.find_files(root, rc.PDF_EXTS | {".txt", ".md"}) if p.name == Path(raw).name]
            cand = hits[0] if hits else cand
        if cand.exists() and str(cand) not in seen:
            seen.add(str(cand))
            paths.append((cand, key))
    if not paths:
        for p in rc.find_files(root, rc.PDF_EXTS):
            if str(p) not in seen:
                seen.add(str(p))
                paths.append((p, "discovered_pdf"))
    if not paths:
        for p in rc.find_files(root, {".txt", ".md"}):
            if p.name.lower() in ("task.md", "readme.md", "submission.md"):
                continue
            if str(p) not in seen:
                seen.add(str(p))
                paths.append((p, "discovered_text"))
    return paths


def provided_text(case, input_dir, pdf_path=None):
    """Find a text extraction supplied with the case (only for unreadable PDFs)."""
    for key in ("extracted_text", "text", "full_text", "content", "plain_text", "ocr_text", "text_extraction"):
        v = case.get(key)
        if isinstance(v, str) and len(v.strip()) > 40:
            return v, f"case.json:{key}"
        if isinstance(v, dict):
            for k in ("text", "content", "value"):
                if isinstance(v.get(k), str) and len(v[k].strip()) > 40:
                    return v[k], f"case.json:{key}.{k}"
    if pdf_path:
        for suffix in (".txt", ".md"):
            p = Path(pdf_path).with_suffix(suffix)
            if p.exists():
                return rc.read_text(p), str(p)
        side = Path(pdf_path).parent / (Path(pdf_path).stem + "_extracted.txt")
        if side.exists():
            return rc.read_text(side), str(side)
    for p in rc.find_files(input_dir, {".txt"}):
        if "extract" in p.name.lower() or "ocr" in p.name.lower() or "text" in p.name.lower():
            return rc.read_text(p), str(p)
    return None, None


# ------------------------------------------------------------------- furniture
def mark_page_furniture(pdf):
    if not pdf.pages:
        return
    n = len(pdf.pages)
    counts = {}
    for page in pdf.pages:
        for b in page.blocks:
            if b.kind != "text" or not b.bbox:
                continue
            top = b.bbox[3] <= 0.085 * page.height
            bottom = b.bbox[1] >= 0.92 * page.height
            if not (top or bottom):
                continue
            key = re.sub(r"\d+", "#", rc.norm_ws(b.text).lower())[:120]
            if len(key) < 4:
                continue
            counts.setdefault(key, set()).add(page.number)
    threshold = max(2, int(0.30 * n)) if n >= 3 else 2
    for page in pdf.pages:
        for b in page.blocks:
            if b.kind != "text" or not b.bbox:
                continue
            top = b.bbox[3] <= 0.085 * page.height
            bottom = b.bbox[1] >= 0.92 * page.height
            if not (top or bottom):
                continue
            txt = rc.norm_ws(b.text)
            key = re.sub(r"\d+", "#", txt.lower())[:120]
            if PAGE_NO_RE.match(txt) or counts.get(key, set()).__len__() >= threshold:
                page.furniture.append({
                    "text": txt, "page": page.number, "bbox": rc.bbox_round(b.bbox),
                    "position": "header" if top else "footer",
                    "reason": "page_number" if PAGE_NO_RE.match(txt) else f"repeated_on_{len(counts.get(key, []))}_pages",
                })


# -------------------------------------------------------------------- headings
def heading_level(text, size, bold, body_size, order):
    numbered = NUMBERED_HEAD_RE.match(text)
    if numbered:
        return min(4, numbered.group(1).count(".") + 1)
    low = rc.norm_ws(text).lower().rstrip(":.")
    if low in HEADING_NAMES or low.startswith(("abstract", "introduction", "conclusion")):
        return 1
    if size >= body_size + 3.0:
        return 1
    if size >= body_size + 1.2:
        return 2
    return 3


def is_heading(block, body_size):
    text = rc.norm_ws(block.text)
    if not text or len(text) > 160 or len(text.split()) > 22:
        return False
    lines = [ln for ln in block.lines if ln.text.strip()]
    if len(lines) > 2:
        return False
    low = text.lower().rstrip(":.")
    if low in HEADING_NAMES:
        return True
    if NUMBERED_HEAD_RE.match(text) and len(text) < 140:
        # reject numbered list/table rows with many digits
        if sum(ch.isdigit() for ch in text) <= 4:
            return True
    sizes, bold_chars, chars = [], 0, 0
    for ln in lines:
        for s in ln.spans:
            t = s.get("text", "")
            if not t.strip():
                continue
            chars += len(t)
            sizes.append(s.get("size", body_size))
            if s.get("flags", 0) & 16 or "Bold" in (s.get("font") or "") or "bold" in (s.get("font") or ""):
                bold_chars += len(t)
    if not chars:
        return False
    size = max(sizes)
    bold = bold_chars / chars
    if size >= body_size + 1.2 and bold >= 0.35 and not text.endswith((".", "。", ";")):
        return True
    if bold >= 0.75 and len(text) <= 70 and not text.endswith((".", "。")):
        return True
    return False


# ------------------------------------------------------------------- captions
def caption_info(text):
    m = CAPTION_RE.match(text or "")
    if not m:
        return None
    kind = "table" if m.group("label").lower().startswith("table") else "figure"
    return {"kind": kind, "label": m.group("label"), "number": m.group("number"),
            "prefix": rc.norm_ws(m.group(0)), "rest": text[m.end():].strip()}


# --------------------------------------------------------------------- tables
def _page_module(pdf_path, page_no):
    mod = rc._pymupdf()
    if mod is None:
        return None, None
    try:
        doc = mod.open(str(pdf_path))
        page = doc[page_no - 1]
        return doc, page
    except Exception:
        return None, None


def collect_tables(pdf_path, page_no):
    """Return table dicts with bbox and cell text. Empty list if none."""
    doc, page = _page_module(pdf_path, page_no)
    if page is None:
        return []
    out = []
    try:
        finder = page.find_tables()
        tables = getattr(finder, "tables", []) or []
    except Exception:
        tables = []
    for t in tables:
        try:
            rows = t.extract() or []
            bbox = list(t.bbox)
        except Exception:
            continue
        clean_rows = [[rc.norm_ws(str(c)) if c is not None else "" for c in row] for row in rows]
        ncols = max((len(r) for r in clean_rows), default=0)
        clean_rows = [r + [""] * (ncols - len(r)) for r in clean_rows]
        nonempty = sum(1 for r in clean_rows for c in r if c)
        if len(clean_rows) < 2 or ncols < 2 or nonempty < 4:
            continue
        out.append({
            "rows": clean_rows,
            "bbox": rc.bbox_round(bbox),
            "n_rows": len(clean_rows),
            "n_cols": ncols,
            "header": clean_rows[0] if clean_rows else [],
            "structure_method": "pymupdf_find_tables",
            "structure_confidence": 0.85,
            "empty_cells": sum(1 for r in clean_rows for c in r if not c),
        })
    if not out:
        # Conservative fallback: >=3 consecutive lines with >=2 large x-gaps.
        blocks = []
        try:
            data = page.get_text("dict")
        except Exception:
            data = {}
        for b in data.get("blocks", []):
            if b.get("type") != 0:
                continue
            for ln in b.get("lines", []):
                spans = ln.get("spans", [])
                if not spans:
                    continue
                x0 = min(s["bbox"][0] for s in spans)
                x1 = max(s["bbox"][2] for s in spans)
                txt = "".join(s["text"] for s in spans).strip()
                if txt:
                    blocks.append((x0, ln["bbox"][1], x1, ln["bbox"][3], txt))
        blocks.sort(key=lambda r: (r[1], r[0]))
        run = []
        for row in blocks:
            if run and abs(row[1] - run[-1][1]) < 4:
                run.append(row)
            else:
                if len(run) >= 2 and _row_gaps(run):
                    out.append(_heuristic_table(run))
                run = [row]
        if len(run) >= 2 and _row_gaps(run):
            out.append(_heuristic_table(run))
        out = [t for t in out if t and t["n_rows"] >= 3]
    if doc is not None:
        doc.close()
    return out


def _row_gaps(run):
    gaps = 0
    row = run
    xs = sorted((r[0], r[2]) for r in row)
    for i in range(1, len(xs)):
        if xs[i][0] - xs[i - 1][1] > 12:
            gaps += 1
    return gaps >= 1


def _heuristic_table(run):
    cells = [r[4] for r in run]
    return {
        "rows": [[c] for c in cells],
        "bbox": rc.bbox_round([min(r[0] for r in run), min(r[1] for r in run),
                               max(r[2] for r in run), max(r[3] for r in run)]),
        "n_rows": len(cells), "n_cols": 1, "header": [cells[0]],
        "structure_method": "line_heuristic", "structure_confidence": 0.3,
        "empty_cells": 0,
    }


def collect_figure_regions(pdf_path, page_no, page_width, page_height):
    """Image blocks plus clustered vector drawings (figures are often vector)."""
    regions = []
    doc, page = _page_module(pdf_path, page_no)
    if page is None:
        return regions
    try:
        data = page.get_text("dict")
        for b in data.get("blocks", []):
            if b.get("type") == 1:
                box = b.get("bbox")
                if box and (box[2] - box[0]) > 30 and (box[3] - box[1]) > 30:
                    regions.append({"bbox": rc.bbox_round(box), "kind": "raster_image"})
    except Exception:
        pass
    try:
        rects = []
        for d in page.get_drawings():
            r = d.get("rect")
            if r and r.width > 4 and r.height > 4:
                rects.append([r.x0, r.y0, r.x1, r.y1])
        # cluster rects by proximity
        clusters = []
        for r in sorted(rects, key=lambda b: (b[1], b[0])):
            placed = False
            for c in clusters:
                u = rc.bbox_union([c["bbox"], r])
                if u and rc.bbox_area(u) <= rc.bbox_area(c["bbox"]) + rc.bbox_area(r) + 0.02 * page_width * page_height:
                    pad = 6
                    if not (r[2] < c["bbox"][0] - pad or r[0] > c["bbox"][2] + pad or
                            r[3] < c["bbox"][1] - pad or r[1] > c["bbox"][3] + pad):
                        c["bbox"] = u
                        c["n"] += 1
                        placed = True
                        break
            if not placed:
                clusters.append({"bbox": r, "n": 1})
        for c in clusters:
            b = c["bbox"]
            if (b[2] - b[0]) > 0.12 * page_width and (b[3] - b[1]) > 0.08 * page_height and c["n"] >= 3:
                regions.append({"bbox": rc.bbox_round(b), "kind": "vector_drawing", "elements": c["n"]})
    except Exception:
        pass
    # merge overlapping raster/vector boxes
    merged = []
    for r in sorted(regions, key=lambda x: (x["bbox"][1], x["bbox"][0])):
        for m in merged:
            u = rc.bbox_union([m["bbox"], r["bbox"]])
            inter = rc.overlap_1d(m["bbox"][0], m["bbox"][2], r["bbox"][0], r["bbox"][2]) * \
                    rc.overlap_1d(m["bbox"][1], m["bbox"][3], r["bbox"][1], r["bbox"][3])
            if inter > 0.5 * min(rc.bbox_area(m["bbox"]), rc.bbox_area(r["bbox"])):
                m["bbox"] = u
                m["kind"] = "mixed" if m["kind"] != r["kind"] else m["kind"]
                break
        else:
            merged.append(dict(r))
    if doc is not None:
        doc.close()
    return merged


# ------------------------------------------------------------------ core parse
def _text_pages_document(txt, source, method="provided_text"):
    pdf = rc.PdfDocument(str(source), [], {}, method, [])
    raw_pages = txt.split("\f") if "\f" in txt else [txt]
    for j, ptxt in enumerate(raw_pages):
        paras = rc.split_paragraphs(ptxt)
        if len(paras) <= 1:
            lines = [ln.strip() for ln in ptxt.splitlines() if ln.strip()]
            blocks = [rc.PdfBlock("text", line, None, j + 1) for line in lines]
        else:
            blocks = [rc.PdfBlock("text", para, None, j + 1) for _, _, para in paras]
        pdf.pages.append(rc.PdfPage(j + 1, 612.0, 792.0, blocks, ptxt, method))
    pdf.page_count = len(pdf.pages)
    return pdf


def parse_virtual_text(txt, source, input_dir, case, doc_index):
    pdf = _text_pages_document(txt, source, "provided_text")
    doc, _, issues = parse_document(pdf, source, input_dir, case, doc_index)
    doc["backend"] = "provided_text"
    doc["parse_confidence"]["score"] = min(doc["parse_confidence"]["score"], 0.4)
    doc["parse_confidence"]["issues"].append("provided_text_no_original_page_geometry")
    for p in doc["paragraphs"]:
        p["bbox"] = None
        p["source"] = "provided_text"
    for key in ("captions", "tables", "equations", "figures"):
        for item in doc[key]:
            item["bbox"] = None
    doc["page_bbox_available"] = False
    doc["virtual"] = True
    doc["source_locator"] = source
    return doc, issues


def parse_pdf(path, input_dir, case, doc_index):
    pdf = rc.extract_pdf(path)
    return parse_document(pdf, path, input_dir, case, doc_index)


def parse_document(pdf, path, input_dir, case, doc_index):
    method = pdf.method
    issues = list(pdf.errors)
    meta = pdf.metadata or {}
    mark_page_furniture(pdf)
    body_size = rc.body_font_size(pdf.pages)
    total_chars = sum(p.chars for p in pdf.pages)
    fallback_note = None

    pages_out, paragraphs, sections, captions, tables, equations, figures, footnotes = [], [], [], [], [], [], [], []
    page_furniture = []
    for page in pdf.pages:
        for f in page.furniture:
            page_furniture.append(f)
        pages_out.append({
            "number": page.number, "width": round(page.width, 2), "height": round(page.height, 2),
            "chars": page.chars, "text_layer": "text" if page.chars > 20 else "empty_or_image_only",
        })

    # Fallback to provided text only when the PDF is effectively unreadable.
    chars_per_page = total_chars / max(1, len(pdf.pages))
    used_fallback = False
    if chars_per_page < 120:
        txt, src = provided_text(case, input_dir, path)
        if txt:
            used_fallback = True
            fallback_note = f"PDF text layer sparse ({chars_per_page:.0f} chars/page); used provided extraction {src}"
            method = "provided_text_fallback"
            raw_pages = txt.split("\f")
            if len(raw_pages) == 1:
                raw_pages = re.split(r"\n\s*(?:-{2,}\s*)?\[?page\s+\d+\]?\s*(?:-{2,})?\s*\n", txt, flags=re.I)
            pdf.pages = []
            for i, ptxt in enumerate(raw_pages):
                blocks = [rc.PdfBlock("text", para, None, i + 1) for _, _, para in rc.split_paragraphs(ptxt)]
                pdf.pages.append(rc.PdfPage(i + 1, 612.0, 792.0, blocks, ptxt, "provided_text"))
            pages_out = [{"number": p.number, "width": None, "height": None, "chars": p.chars,
                          "text_layer": "provided_text", "bbox_available": False} for p in pdf.pages]
            page_furniture = []

    # order blocks per page and collect heading candidates
    ordered_by_page = {}
    for page in pdf.pages:
        blocks = [b for b in page.blocks if b.kind == "text" and b not in
                  [x for x in page.furniture]]
        furniture_texts = {rc.norm_ws(f["text"]) for f in page.furniture}
        blocks = [b for b in blocks if rc.norm_ws(b.text) not in furniture_texts and len(rc.norm_ws(b.text)) > 0]
        ordered_by_page[page.number] = rc.order_blocks(blocks, page.width, page.height)
        for j, b in enumerate(ordered_by_page[page.number]):
            b.id = f"pg{page.number:03d}b{j:04d}"
    heading_meta = {}
    for pno, blocks in ordered_by_page.items():
        for b in blocks:
            if is_heading(b, body_size):
                text = rc.norm_ws(b.text)
                sizes, bold_chars, chars = [], 0, 0
                for ln in b.lines:
                    for s in ln.spans:
                        t = s.get("text", "")
                        if t.strip():
                            chars += len(t)
                            sizes.append(s.get("size", body_size))
                            if s.get("flags", 0) & 16 or "bold" in (s.get("font") or "").lower():
                                bold_chars += len(t)
                size = max(sizes) if sizes else body_size
                heading_meta[b.id] = {"size": size, "bold": bold_chars / max(1, chars),
                                      "level": heading_level(text, size, bold_chars / max(1, chars), body_size, 0)}

    # second pass: build sections and paragraphs
    current_section = None
    section_stack = []
    title_block_id = None
    title_candidate = None
    if pdf.pages:
        first_blocks = ordered_by_page.get(pdf.pages[0].number, [])
        for b in first_blocks[:4]:
            if b.id in heading_meta and b.bbox and b.bbox[1] < 0.30 * pdf.pages[0].height and len(b.text) < 300:
                title_block_id = b.id
                title_candidate = rc.norm_ws(b.text)
                break
    para_no = 0
    eq_no = 0
    cap_no = 0
    table_no = 0
    fig_no = 0
    ref_mode = False
    references = []
    page_offsets = {}

    for page in pdf.pages:
        blocks = ordered_by_page.get(page.number, [])
        page_text_parts, cursor = [], 0
        page_offsets[page.number] = {}
        page_tables = collect_tables(path, page.number) if not used_fallback else []
        page_figures = collect_figure_regions(path, page.number, page.width, page.height) if not used_fallback else []
        table_boxes = [t["bbox"] for t in page_tables]
        figure_boxes = [f["bbox"] for f in page_figures]

        # captions first (block-level)
        page_captions = []
        for b in blocks:
            info = caption_info(b.text)
            if info:
                cap_no += 1
                cap = {
                    "id": f"cap-{cap_no:03d}", "kind": info["kind"], "label": info["label"],
                    "number": info["number"], "text": rc.norm_ws(b.text), "page": page.number,
                    "bbox": rc.bbox_round(b.bbox), "section": current_section["title"] if current_section else None,
                    "caption_of": None, "source": "pdf_text",
                }
                # associate to nearest table/figure region
                candidates = []
                if info["kind"] == "table":
                    candidates = [(table_no + i + 1, t["bbox"]) for i, t in enumerate(page_tables)]
                else:
                    candidates = [(fig_no + i + 1, f["bbox"]) for i, f in enumerate(page_figures)]
                best = None
                for idx, box in candidates:
                    if not box:
                        continue
                    vgap = min(abs(b.bbox[1] - box[3]), abs(box[1] - b.bbox[3]))
                    hov = rc.overlap_1d(b.bbox[0], b.bbox[2], box[0], box[2])
                    if hov > 0 and vgap < 220:
                        if best is None or vgap < best[0]:
                            best = (vgap, idx)
                cap["caption_of"] = (f"{info['kind']}-{best[1]:03d}" if best else None)
                page_captions.append(cap)
                captions.append(cap)

        # tables
        for i, t in enumerate(page_tables):
            table_no += 1
            cap = next((c for c in page_captions if c["kind"] == "table" and c["caption_of"] == f"table-{table_no:03d}"), None)
            t.update({"id": f"table-{table_no:03d}", "page": page.number,
                      "section": current_section["title"] if current_section else None,
                      "caption_id": cap["id"] if cap else None,
                      "caption": cap["text"] if cap else None,
                      "cell_locator": "row/col indices in rows"})
            if cap:
                cap["caption_of"] = t["id"]
            tables.append(t)

        # figures
        for i, f in enumerate(page_figures):
            fig_no += 1
            cap = next((c for c in page_captions if c["kind"] == "figure" and c["caption_of"] == f"figure-{fig_no:03d}"), None)
            fig = {"id": f"figure-{fig_no:03d}", "page": page.number, "bbox": f["bbox"], "kind": f["kind"],
                   "section": current_section["title"] if current_section else None,
                   "caption_id": cap["id"] if cap else None, "caption": cap["text"] if cap else None,
                   "label": cap["label"] + " " + cap["number"] if cap else None}
            if cap:
                cap["caption_of"] = fig["id"]
            figures.append(fig)

        # body
        for b in blocks:
            text_norm = rc.norm_ws(b.text)
            if not text_norm:
                continue
            if b.id in heading_meta:
                if b.id == title_block_id:
                    continue
                h = heading_meta[b.id]
                level = h["level"]
                sec = {"id": f"sec-{len(sections) + 1:03d}", "title": text_norm, "level": level,
                       "page": page.number, "bbox": rc.bbox_round(b.bbox),
                       "paragraph_ids": [], "char_count": 0}
                sections.append(sec)
                while section_stack and section_stack[-1]["level"] >= level:
                    section_stack.pop()
                section_stack.append(sec)
                current_section = sec
                ref_mode = text_norm.lower().rstrip(":.") in ("references", "bibliography", "参考文献")
                continue
            if any(c["text"] == text_norm for c in page_captions):
                continue
            if b.bbox and any(
                    rc.overlap_1d(b.bbox[0], b.bbox[2], tb[0], tb[2]) *
                    rc.overlap_1d(b.bbox[1], b.bbox[3], tb[1], tb[3]) > 0.45 * max(1.0, rc.bbox_area(b.bbox))
                    for tb in table_boxes):
                continue
            if b.bbox and any(
                    rc.overlap_1d(b.bbox[0], b.bbox[2], fb[0], fb[2]) *
                    rc.overlap_1d(b.bbox[1], b.bbox[3], fb[1], fb[3]) > 0.45 * max(1.0, rc.bbox_area(b.bbox))
                    for fb in figure_boxes):
                continue
            # footnotes
            is_foot = b.bbox and b.bbox[1] >= 0.87 * page.height and b.bbox[3] <= 0.97 * page.height
            small = False
            if b.lines and b.lines[0].spans:
                small = max((s.get("size", body_size) for s in b.lines[0].spans), default=body_size) <= body_size - 0.8
            if is_foot and (small or text_norm[:1] in "*†‡§¶"):
                footnotes.append({"id": f"fn-{len(footnotes) + 1:03d}", "page": page.number,
                                  "bbox": rc.bbox_round(b.bbox), "text": text_norm,
                                  "section": current_section["title"] if current_section else None})
                continue

            # equations: look at lines
            eq_lines = []
            for ln in b.lines:
                t = rc.clean(ln.text)
                if not t:
                    continue
                m = EQ_NUM_RE.search(t)
                has_math = any(ch in MATH_CHARS for ch in t)
                centered = b.bbox and abs(((ln.bbox[0] + ln.bbox[2]) / 2) - page.width / 2) < 0.10 * page.width
                if (m and has_math and len(t) < 200) or (centered and has_math and len(t) < 160 and
                                                         not t.endswith(('.', '。')) and t.count(" ") < 18):
                    eq_lines.append((ln, t, m))
            if eq_lines and len(eq_lines) == len([ln for ln in b.lines if ln.text.strip()]):
                for ln, t, m in eq_lines:
                    eq_no += 1
                    number = m.group(1) if m else None
                    equations.append({
                        "id": f"eq-{eq_no:03d}", "number": number,
                        "text": t, "linear_text": t, "latex": None,
                        "latex_source": "not_available_in_pdf",
                        "page": page.number, "bbox": rc.bbox_round(ln.bbox),
                        "section": current_section["title"] if current_section else None,
                        "confidence": 0.9 if (m and centered) else (0.65 if centered else 0.45),
                        "note": "structure identified; LaTeX reconstruction not attempted to avoid inventing notation",
                    })
                continue

            # paragraph(s)
            para_parts = _paragraph_parts(b)
            for part in para_parts:
                para_no += 1
                pid = f"p{para_no:04d}"
                start = cursor
                page_text_parts.append(part)
                cursor += len(part) + 2
                page_offsets[page.number][pid] = [start, start + len(part)]
                sec = current_section
                path_titles = [s["title"] for s in section_stack] if section_stack else []
                para = {
                    "id": pid, "text": part, "page": page.number,
                    "bbox": rc.bbox_round(b.bbox), "section": sec["title"] if sec else None,
                    "section_id": sec["id"] if sec else None, "section_path": path_titles,
                    "char_span": [start, start + len(part)],
                    "line_count": len([ln for ln in b.lines if ln.text.strip()]),
                    "source": "pdf_text",
                }
                paragraphs.append(para)
                if sec:
                    sec["paragraph_ids"].append(pid)
                    sec["char_count"] += len(part)
                if ref_mode:
                    references.append(_reference_entry(part, page.number, b.bbox, len(references) + 1))
        page.text = "\n\n".join(page_text_parts)
        pages_out[[p["number"] for p in pages_out].index(page.number)]["reading_text_chars"] = len(page.text)

    # If fallback produced no headings because blocks are paragraphs, try heading by text pattern
    if not sections and paragraphs:
        for para in paragraphs[:6]:
            if re.match(r"^(abstract|introduction|摘要|引言)\b", para["text"], re.I):
                pass

    # references that were not captured under a heading: explicit list after "References"
    if not references:
        refs_heading = next((s for s in sections if s["title"].lower().strip(":.") in ("references", "bibliography", "参考文献")), None)
        if refs_heading:
            ids = set(refs_heading["paragraph_ids"])
            references = [_reference_entry(p["text"], p["page"], p["bbox"], i + 1)
                          for i, p in enumerate([x for x in paragraphs if x["id"] in ids])]

    title = meta.get("title") or title_candidate or _guess_title(paragraphs, sections)
    authors = _guess_authors(paragraphs, meta)
    abstract = _abstract_text(paragraphs, sections)

    confidence = _confidence(pdf, pages_out, paragraphs, sections, captions, tables, equations, references, used_fallback)
    doc = {
        "document_id": f"doc-{doc_index:02d}",
        "file": str(path),
        "sha256": rc.sha256_file(path) if Path(path).is_file() else rc.sha256_text(pdf.text),
        "backend": method,
        "metadata": {k: meta.get(k) for k in ("title", "author", "subject", "keywords", "creator", "producer", "creationDate", "modDate") if meta.get(k)} or {},
        "page_count": pdf.page_count,
        "pages": pages_out,
        "title": title, "authors": authors, "abstract": abstract,
        "sections": sections, "paragraphs": paragraphs, "captions": captions,
        "tables": tables, "equations": equations, "figures": figures,
        "references": references, "footnotes": footnotes,
        "page_furniture": page_furniture,
        "parse_confidence": confidence,
        "page_offsets": page_offsets,
    }
    return doc, fallback_note, issues


def _paragraph_parts(block):
    lines = [ln for ln in block.lines if ln.text.strip()]
    if len(lines) <= 1:
        return [rc.norm_ws(block.text)] if rc.norm_ws(block.text) else []
    heights = [max(1.0, ln.bbox[3] - ln.bbox[1]) for ln in lines if ln.bbox]
    med_h = rc.median(heights) or 10.0
    parts, buf = [], []
    prev = None
    for ln in lines:
        t = rc.clean(ln.text)
        if not t:
            continue
        new = False
        if prev is not None:
            gap = ln.bbox[1] - prev.bbox[3] if (ln.bbox and prev.bbox) else 0
            if gap > 1.25 * med_h:
                new = True
            if prev.text.rstrip().endswith(('.', '。', ':', ';')) and t[:1].isupper() and gap > 0.55 * med_h:
                new = True
        if new and buf:
            parts.append(rc.dedupe_ws_join(buf))
            buf = []
        buf.append(t)
        prev = ln
    if buf:
        parts.append(rc.dedupe_ws_join(buf))
    return [p for p in parts if p]


def _reference_entry(text, page, bbox, idx):
    t = rc.norm_ws(text)
    m = re.match(r"^\s*[\[\(]?(\d{1,3})[\]\).]\s*", t)
    return {
        "index": int(m.group(1)) if m else idx,
        "text": t, "page": page, "bbox": rc.bbox_round(bbox),
        "doi": (DOI_RE.search(t).group(0) if DOI_RE.search(t) else None),
        "year": (YEAR_RE.search(t).group(0) if YEAR_RE.search(t) else None),
        "source": "pdf_text",
    }


def _guess_title(paragraphs, sections):
    for p in paragraphs[:5]:
        if len(p["text"].split()) >= 3 and len(p["text"]) < 300 and not p["section"]:
            return p["text"]
    return None


def _guess_authors(paragraphs, meta):
    if meta.get("author"):
        return [a.strip() for a in re.split(r"[;,]", meta["author"]) if a.strip()]
    for p in paragraphs[:6]:
        t = p["text"]
        if re.search(r"[A-Z][a-z]+ [A-Z]\.?\s?[A-Z]?\.?\s?[A-Z][a-z]+", t) and len(t) < 400:
            return [t]
    return []


def _abstract_text(paragraphs, sections):
    sec = next((s for s in sections if s["title"].lower().strip(":.") in ("abstract", "summary", "摘要")), None)
    if not sec:
        return None
    ids = set(sec["paragraph_ids"])
    txt = " ".join(p["text"] for p in paragraphs if p["id"] in ids)
    return txt or None


def _confidence(pdf, pages, paragraphs, sections, captions, tables, equations, references, fallback):
    n_pages = max(1, len(pages))
    chars = sum(p.get("chars", 0) for p in pages or pdf.pages)
    text_layer = min(1.0, (chars / n_pages) / 1200.0) if chars else 0.0
    if fallback:
        text_layer = min(text_layer, 0.35)
    anchor = (sum(1 for p in paragraphs if p.get("bbox")) / len(paragraphs)) if paragraphs else 0.0
    structure = 0.0
    if sections:
        structure += 0.45 * min(1.0, len(sections) / 5.0)
    if captions:
        structure += 0.25 * min(1.0, len(captions) / 3.0)
    if references:
        structure += 0.15
    if tables or equations:
        structure += 0.15
    structure = min(1.0, structure)
    ambiguous_cols = 0
    for page in pdf.pages:
        if page.width and len(page.blocks) > 4:
            xs = [b.bbox[0] for b in page.blocks if b.kind == "text" and b.bbox]
            if xs:
                mids = sum(1 for x in xs if abs(x - page.width / 2) < 0.06 * page.width)
                ambiguous_cols += 1 if mids >= 2 else 0
    order = 1.0 - min(0.5, 0.12 * ambiguous_cols)
    text_all = pdf.text or ""
    bad = sum(1 for ch in text_all if ch == "\ufffd" or (ord(ch) < 32 and ch not in "\n\t\f"))
    clean_score = 1.0 - min(0.6, bad / max(1, len(text_all)) * 20)
    score = round(0.34 * text_layer + 0.22 * anchor + 0.20 * structure + 0.12 * order + 0.12 * clean_score, 3)
    issues = []
    if text_layer < 0.3:
        issues.append("sparse_text_layer")
    if anchor < 0.8:
        issues.append("some_paragraphs_without_bbox")
    if not sections:
        issues.append("no_sections_detected")
    if not references:
        issues.append("no_reference_list_detected")
    if ambiguous_cols:
        issues.append(f"{ambiguous_cols}_pages_with_ambiguous_column_boundary")
    if bad:
        issues.append("replacement_or_control_characters")
    return {
        "score": score,
        "components": {"text_layer": round(text_layer, 3), "bbox_anchor_coverage": round(anchor, 3),
                       "structure": round(structure, 3), "reading_order": round(order, 3),
                       "character_cleanliness": round(clean_score, 3)},
        "issues": issues,
        "method": "heuristic_v1",
        "not_measured": ["true reading-order accuracy", "table cell accuracy", "OCR accuracy"],
        "per_page": [{"page": p["number"], "chars": p["chars"],
                      "text_layer": p["text_layer"]} for p in pages],
    }


# ------------------------------------------------------------------- artifacts
def write_artifacts(doc, out_dir):
    out = Path(out_dir)
    rc.dump_json(doc, out / "document.json")
    lines = [f"# Parsed document: {doc['title'] or Path(doc['file']).name}", ""]
    lines.append(f"- source: `{doc['file']}`")
    lines.append(f"- pages: {doc['page_count']}  |  backend: {doc['backend']}")
    lines.append(f"- parse confidence: {doc['parse_confidence']['score']}")
    for page in doc["pages"]:
        lines.append("")
        lines.append(f"## Page {page['number']}")
        if page.get("text_layer") not in ("text",):
            lines.append(f"_[{page.get('text_layer')}]_")
    # one reading-order stream with page markers
    lines = [f"# {doc['title'] or Path(doc['file']).name}", ""]
    by_page = {}
    for item in doc["paragraphs"]:
        by_page.setdefault(item["page"], []).append(("p", item))
    for cap in doc["captions"]:
        by_page.setdefault(cap["page"], []).append(("c", cap))
    for tab in doc["tables"]:
        by_page.setdefault(tab["page"], []).append(("t", tab))
    for eq in doc["equations"]:
        by_page.setdefault(eq["page"], []).append(("e", eq))
    for pno in sorted(by_page):
        lines.append(f"\n---\n\n## Page {pno}\n")
        # sort by bbox y then x, captions/tables after body where possible
        items = by_page[pno]
        items.sort(key=lambda kv: ((kv[1].get("bbox") or [0, 0, 0, 0])[1], (kv[1].get("bbox") or [0, 0, 0, 0])[0], kv[0]))
        for typ, item in items:
            if typ == "p":
                sec = item.get("section")
                lines.append(f"**[{item['id']} | p.{pno} | {sec or '-'}]** {item['text']}\n")
            elif typ == "c":
                lines.append(f"> **{item['label']} {item['number']}** ({item['id']}, p.{pno}) {item['text']}\n")
            elif typ == "t":
                lines.append(f"> **Table {item['id']}** (p.{pno}, confidence {item['structure_confidence']})")
                lines.append(_table_md(item["rows"]))
                lines.append("")
            elif typ == "e":
                lines.append(f"> **Equation {item['number'] or item['id']}** (p.{pno}) `{item['text']}`\n")
    rc.write_text("\n".join(lines), out / "document.md")

    rc.dump_json({"tables": doc["tables"]}, out / "tables.json")
    rc.dump_json({"references": doc["references"]}, out / "references.json")
    rc.dump_json(doc["parse_confidence"], out / "confidence.json")
    rows = []
    for p in doc["paragraphs"]:
        rows.append({"id": p["id"], "page": p["page"], "section": p["section"] or "",
                     "bbox": p["bbox"], "chars": len(p["text"]), "text": p["text"][:300]})
    rc.write_csv(rows, out / "paragraphs.csv",
                 ["id", "page", "section", "bbox", "chars", "text"])
    return ["document.json", "document.md", "tables.json", "references.json", "confidence.json", "paragraphs.csv"]


def _table_md(rows):
    if not rows:
        return ""
    out = []
    ncols = max(len(r) for r in rows)
    out.append("| " + " | ".join((rows[0] + [""] * ncols)[:ncols]) + " |")
    out.append("|" + "---|" * ncols)
    for r in rows[1:]:
        out.append("| " + " | ".join((r + [""] * ncols)[:ncols]) + " |")
    return "\n".join(out)


# ------------------------------------------------------------------------ main
def main(argv=None):
    ap = argparse.ArgumentParser(description="Parse research PDFs into an anchored structure.")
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
    if explicit_case is not None:
        case = rc.load_json(explicit_case, {}) or {}
        case.setdefault("_case_file", str(explicit_case))
        case_path = explicit_case
    else:
        case, case_path = rc.find_case(input_dir)
    task = rc.read_text(args.task) if args.task and Path(args.task).exists() else rc.task_text(input_dir)
    if task:
        rc.write_text(task, work_dir / "task.md")

    builder = rc.ResultBuilder(rc.case_id_of(case), CHALLENGE_ID, case.get("output_contract"), out_dir)
    builder.add_change("start", f"pdf-parser {VERSION}; backend={rc.pdf_backend()}")
    if case_path:
        builder.add_source(case_path, "ok", "case input")
    for p in rc.find_files(input_dir, {".md"}):
        if p.name.lower() == "task.md":
            builder.add_source(p, "ok", "task instructions")

    paths = collect_documents(case, input_dir)
    if not paths:
        txt, src = provided_text(case, input_dir)
        if txt:
            real_src = Path(src) if Path(src).is_file() else (case_path if case_path and Path(case_path).is_file() else None)
            if real_src is not None:
                builder.add_source(real_src, "ok", "provided text extraction")
            doc, issues = parse_virtual_text(txt, src, input_dir, case, 1)
            if real_src is not None:
                doc["file"] = str(real_src)
            docs = [doc]
            fallback_notes = [f"No PDF file found; parsed provided text extraction {src} without page geometry."]
            builder.add_uncertainty(fallback_notes[0])
            paths = []
        else:
            builder.result["status"] = "empty"
            builder.result["summary"] = "No PDF or text document was found under /input; no parsing was attempted."
            builder.add_missing("input document (PDF or text)")
            rc.apply_contract(builder, case.get("output_contract"), CONTRACT_ALIASES)
            builder.add_change("finish_empty")
            path = builder.write(out_dir)
            print(f"EMPTY -> {path}")
            return 0
    else:
        docs, fallback_notes = [], []
    for i, (path, key) in enumerate(paths, 1):
        builder.add_source(path, "ok", f"input role={key}")
        if path.suffix.lower() != ".pdf":
            txt = rc.read_text(path)
            pdf = _text_pages_document(txt, path, "text_file")
            doc, fb, issues = parse_document(pdf, path, input_dir, case, i)
            doc["backend"] = "text_file"
            doc["parse_confidence"]["score"] = min(doc["parse_confidence"]["score"], 0.45)
            doc["parse_confidence"]["issues"].append("plain_text_input_no_original_page_geometry")
            for p in doc["paragraphs"]:
                p["bbox"] = None
                p["source"] = "text_file"
            for key in ("captions", "tables", "equations", "figures"):
                for item in doc[key]:
                    item["bbox"] = None
            doc["page_bbox_available"] = False
            docs.append(doc)
            continue
        doc, fb, issues = parse_pdf(path, input_dir, case, i)
        if fb:
            fallback_notes.append(fb)
            builder.add_uncertainty(fb)
        if issues:
            for msg in issues[:5]:
                builder.add_uncertainty(f"{path.name}: {msg}")
        docs.append(doc)

    total_paras = sum(len(d["paragraphs"]) for d in docs)
    total_tables = sum(len(d["tables"]) for d in docs)
    total_eqs = sum(len(d["equations"]) for d in docs)
    total_refs = sum(len(d["references"]) for d in docs)
    any_text = any(sum(p["chars"] for p in d["pages"]) > 20 for d in docs)
    scores = [d["parse_confidence"]["score"] for d in docs]
    low = [d for d in docs if d["parse_confidence"]["score"] < 0.55]

    if not any_text and total_paras == 0:
        builder.result["status"] = "partial"
        builder.result["summary"] = ("PDF opened but no usable text layer was found and no provided text "
                                     "extraction existed. OCR was not attempted; no body text was invented.")
        builder.add_missing("text layer or OCR text; scanned PDF requires OCR/manual transcription")
        builder.add_uncertainty("ocr_required: page images exist but text is not machine-readable")
    elif low or total_paras == 0:
        builder.result["status"] = "partial"
        builder.result["summary"] = (f"Parsed {len(docs)} document(s): {total_paras} paragraphs, {total_tables} tables, "
                                     f"{total_eqs} equations, {total_refs} references; at least one document has low confidence.")
    else:
        builder.result["status"] = "ok"
        builder.result["summary"] = (f"Parsed {len(docs)} document(s), {sum(d['page_count'] for d in docs)} pages: "
                                     f"{total_paras} paragraphs, {len(sum([d['sections'] for d in docs], []))} sections, "
                                     f"{sum(len(d['captions']) for d in docs)} captions, {total_tables} tables, "
                                     f"{total_eqs} equations, {sum(len(d['figures']) for d in docs)} figures, "
                                     f"{total_refs} references with page/bbox anchors.")

    builder.result.update({
        "documents": docs,
        "document_count": len(docs),
        "counts": {
            "documents": len(docs), "pages": sum(d["page_count"] for d in docs),
            "sections": sum(len(d["sections"]) for d in docs),
            "paragraphs": total_paras, "captions": sum(len(d["captions"]) for d in docs),
            "tables": total_tables, "equations": total_eqs, "figures": sum(len(d["figures"]) for d in docs),
            "references": total_refs, "footnotes": sum(len(d["footnotes"]) for d in docs),
        },
        "parse_confidence": {
            "score": round(sum(scores) / len(scores), 3) if scores else 0.0,
            "min_document_score": min(scores) if scores else 0.0,
            "documents": [{"document_id": d["document_id"], "score": d["parse_confidence"]["score"],
                           "issues": d["parse_confidence"]["issues"]} for d in docs],
            "method": "heuristic_v1",
            "caveat": "Score measures text-layer density, anchoring and structure coverage, not verified word accuracy.",
        },
        "backend": rc.pdf_backend(),
        "task_notes": task[:2000] if task else None,
    })

    # single-document aliases for contract compatibility
    if len(docs) == 1:
        d = docs[0]
        for key in ("title", "authors", "abstract", "sections", "paragraphs", "captions", "tables",
                    "equations", "figures", "references", "footnotes", "pages", "page_furniture"):
            builder.result[key] = d[key]
        builder.result["page_anchors"] = [
            {"page": p["number"], "paragraph_ids": [x["id"] for x in d["paragraphs"] if x["page"] == p["number"]],
             "bbox_available": any(x["bbox"] for x in d["paragraphs"] if x["page"] == p["number"])}
            for p in d["pages"]]
    else:
        for key in ("title", "authors", "abstract", "sections", "paragraphs", "captions", "tables",
                    "equations", "figures", "references", "page_anchors"):
            builder.result[key] = None
        builder.result["paragraphs"] = [p for d in docs for p in d["paragraphs"]]
        builder.result["sections"] = [s for d in docs for s in d["sections"]]
        builder.result["tables"] = [t for d in docs for t in d["tables"]]
        builder.result["equations"] = [e for d in docs for e in d["equations"]]
        builder.result["references"] = [r for d in docs for r in d["references"]]

    # evidence entries: every section + captions + a sample of paragraphs
    for d in docs:
        for s in d["sections"][:80]:
            builder.add_evidence(f"Section heading: {s['title']}", d["file"],
                                 rc.locator_str(page=s["page"], bbox=s["bbox"], section=s["title"]),
                                 quote=s["title"])
        for c in d["captions"][:80]:
            builder.add_evidence(f"Caption for {c['caption_of'] or 'unresolved object'}", d["file"],
                                 rc.locator_str(page=c["page"], bbox=c["bbox"]), quote=c["text"][:300])
        for t in d["tables"][:20]:
            builder.add_evidence(f"Table {t['id']} structure ({t['n_rows']}x{t['n_cols']})", d["file"],
                                 rc.locator_str(page=t["page"], bbox=t["bbox"]),
                                 quote=" | ".join(t["header"])[:200])
        if d["paragraphs"]:
            first = d["paragraphs"][0]
            builder.add_evidence("First body paragraph in reading order", d["file"],
                                 rc.locator_str(page=first["page"], paragraph=first["id"], bbox=first["bbox"]),
                                 quote=first["text"][:200])

    for d in docs:
        if not d["title"]:
            builder.add_missing(f"{d['document_id']}: title not present in PDF metadata or first page")
        if not d["authors"]:
            builder.add_missing(f"{d['document_id']}: authors not confidently extractable")
        if not d["references"]:
            builder.add_missing(f"{d['document_id']}: reference list not detected")
        if d["equations"] and all(e["latex"] is None for e in d["equations"]):
            builder.add_uncertainty(f"{d['document_id']}: equations identified as layout elements; LaTeX not reconstructed from PDF text")
        if d["tables"] and any(t["structure_confidence"] < 0.7 for t in d["tables"]):
            builder.add_uncertainty(f"{d['document_id']}: some tables use line heuristics; cell boundaries may be incomplete")
        if any(p.get("bbox") for p in d["paragraphs"]):
            builder.add_uncertainty(f"{d['document_id']}: page/bbox anchors use PDF coordinates with origin at top-left at 72 dpi")
        else:
            builder.add_uncertainty(f"{d['document_id']}: no bbox anchors available for this text-only input")

    rc.apply_contract(builder, case.get("output_contract"), CONTRACT_ALIASES)
    builder.add_change("parse_complete", f"{len(docs)} documents")
    rc.dump_json(builder.result, out_dir / "result.json")
    # artifacts after result fields exist
    for d in docs:
        prefix = "" if len(docs) == 1 else d["document_id"] + "_"
        for name in write_artifacts(d, out_dir):
            if len(docs) > 1:
                src = out_dir / name
                dst = out_dir / (prefix + name)
                if src.exists() and src != dst:
                    src.replace(dst)
                builder.add_artifact(dst.name, "parsed_document" if name.endswith((".json", ".md")) else "table")
            else:
                builder.add_artifact(name, "parsed_document" if name.endswith((".json", ".md")) else "table")
    for name in ("result.json",):
        pass
    rc.dump_json(builder.result, out_dir / "result.json")
    print(f"{builder.result['status'].upper()} -> {out_dir / 'result.json'} "
          f"({total_paras} paragraphs, {total_tables} tables, {total_eqs} equations)")
    return 0


CONTRACT_ALIASES = {
    "sections": "sections", "paragraphs": "paragraphs", "tables": "tables", "equations": "equations",
    "figures": "figures", "references": "references", "captions": "captions", "title": "title",
    "authors": "authors", "abstract": "abstract", "page_anchors": "page_anchors",
    "parse_confidence": "parse_confidence", "confidence": "parse_confidence",
    "full_text": "documents", "document": "documents", "pages": "pages", "footnotes": "footnotes",
}


if __name__ == "__main__":
    sys.exit(main())
