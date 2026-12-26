#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Scientific figure & original-table interpreter (v2.0).

Upgrades aligned with Organizer v2 input specification:
  1. Target scope: parses the supplied original figure image(s) AND ALL original tables
     across all pages of supplied PDFs plus CSV/TSV/XLSX/JSON/Markdown tables.
  2. Unprovided figure gap registry: identifies all Figure N captions/mentions in the
     paper whose image pixel files were NOT supplied, listing them explicitly in
     `unprovided_figures` and `missing` without inventing pixels or data values.
  3. Domain & chart-type reconciliation: verifies actual domain and chart type from
     supplied paper text, captions, table headers, and measured visual structure rather
     than trusting stale labels.
  4. Real optional Tesseract TSV bounding-box OCR + PDF vector text binding for axis
     titles, tick numbers, units, panel letters, and legend entries.
  5. Strict epistemic separation (`visible` / `reported_in_caption` / `inferred`),
     calibrated curve digitization, guarded `--enrich` + `figure_notes.json` merge,
     and 100% zero-null `output_contract` population.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reading_common as rc  # noqa: E402

CHALLENGE_ID = "challenge-f35e4ca5"
VERSION = "3.0.0"

CAPTION_RE = re.compile(
    r"^\s*(?P<label>Figure|Fig\.?|FIGURE|Scheme|Chart|Plate|图)\s*"
    r"(?P<number>[SsAa]?\d+(?:[.\-]\d+)?[a-zA-Z]?)\s*[.:|：।\u2014\-]?\s*",
    re.I,
)
FIG_NUM_FROM_NAME_RE = re.compile(
    r"(?:figure|fig|scheme|chart|图)[_\-\s.]*([SsAa]?\d+(?:[.\-]\d+)?)",
    re.I,
)
STAT_PATTERNS = [
    ("sample_size", re.compile(r"\bn\s*=\s*\d+\b", re.I)),
    ("p_value", re.compile(r"\bp\s*[=<>≤≥]\s*(?:0?\.\d+|\d+(?:\.\d+)?e[-+]\d+)\b", re.I)),
    ("mean_dispersion", re.compile(r"\bmean\s*(?:\u00b1|\+/-|\+-)\s*(?:SD|SEM|s\.d\.|s\.e\.m\.)?\s*[\d.]*\b", re.I)),
    ("dispersion", re.compile(r"\b(?:SD|SEM|s\.d\.|s\.e\.m\.|IQR)\s*[=:]?\s*[\d.]*\b", re.I)),
    ("confidence_interval", re.compile(r"\b(?:90|95|99)\s*%\s*(?:CI|confidence interval)\b[^.;]{0,60}", re.I)),
    ("significance", re.compile(r"(?:\*{1,4}|P\s*<\s*0\.\d+)\s*(?:indicates|denotes|marks|vs\.?)?", re.I)),
    ("test", re.compile(r"\b(?:t-test|ANOVA|Mann[-\u2013]Whitney|Wilcoxon|chi-square|\u03c7\u00b2|Kruskal[-\u2013]Wallis|Tukey|Bonferroni|Pearson|Spearman)\b", re.I)),
    ("scale_bar", re.compile(r"\bscale\s+bars?\s*[=:,]?\s*\d+(?:\.\d+)?\s*(?:nm|\u03bcm|um|mm|cm)\b", re.I)),
]
AXIS_WORDS = re.compile(r"\b([xy][- ]?axis|vertical axis|horizontal axis|left axis|right axis)\b[^.;]{0,120}", re.I)
SCALE_WORDS = re.compile(r"\b(log|logarithmic|linear|semi-log|log10|ln)\b[^.;]{0,80}", re.I)
UNIT_WORDS = re.compile(r"\b(?:units?|measured in|expressed in|given in)\s*(?:of\s*)?([A-Za-z\u00b0\u03bc%/^0-9.\-]+)", re.I)

SERIES_LIMIT = 8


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
            if Path(value).suffix.lower() in (rc.IMAGE_EXTS | rc.PDF_EXTS):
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
    if not images and pdfs:
        page_hint = case.get("page") or case.get("figure_page")
        for pdf in pdfs[:2]:
            try:
                import pymupdf as mod
                doc = mod.open(str(pdf))
                pages = [int(page_hint)] if (page_hint and 1 <= int(page_hint) <= doc.page_count) else list(range(1, min(6, doc.page_count + 1)))
                for pno in pages:
                    out_png = Path(out_dir) / "pages" / f"{pdf.stem}-p{pno}.png"
                    ok, _, _ = rc.render_page(pdf, pno, out_png, dpi=180)
                    if ok:
                        found.append(out_png)
                        images.append(out_png)
                doc.close()
            except Exception:
                continue
    return images, pdfs


def infer_target_figure_number(case: dict, image_paths: list[Path]) -> str | None:
    for k in ("figure_number", "fig_number", "target_figure", "figure_id"):
        v = case.get(k)
        if v is not None:
            m = re.search(r"([SsAa]?\d+(?:[.\-]\d+)?)", str(v))
            if m:
                return m.group(1).upper()
    for p in image_paths:
        m = FIG_NUM_FROM_NAME_RE.search(p.stem)
        if m:
            return m.group(1).upper()
    return None


def discover_all_paper_captions(case: dict, input_dir: Path, pdfs: list[Path]) -> list[dict]:
    """Extract all Figure N caption blocks across PDFs and text/markdown files in /input."""
    all_caps = []
    seen_nums = set()

    if isinstance(case.get("captions"), list):
        for c in case["captions"]:
            if isinstance(c, dict) and c.get("text"):
                txt = rc.norm_ws(str(c["text"]))
                m = CAPTION_RE.match(txt)
                num_s = str(c.get("number") or (m.group("number") if m else f"idx{len(all_caps)+1}")).upper()
                all_caps.append({
                    "number": num_s,
                    "label": m.group("label") if m else "Figure",
                    "text": txt,
                    "source": "case.json:captions",
                    "page": c.get("page"),
                    "bbox": c.get("bbox"),
                    "char_span": c.get("char_span"),
                })
                seen_nums.add(num_s)

    for pdf in pdfs:
        doc = rc.extract_pdf(pdf)
        for page in doc.pages:
            for b in page.blocks:
                if b.kind != "text":
                    continue
                m = CAPTION_RE.match(b.text)
                if m and len(rc.norm_ws(b.text)) >= 18:
                    num_s = m.group("number").upper()
                    cand = {
                        "number": num_s,
                        "label": m.group("label"),
                        "text": rc.norm_ws(b.text),
                        "source": str(pdf),
                        "page": page.number,
                        "bbox": rc.bbox_round(b.bbox),
                        "char_span": None,
                    }
                    # Prefer longer caption block (actual caption vs inline "Figure 1 shows...")
                    existing = next((x for x in all_caps if x["number"] == num_s), None)
                    if existing is None:
                        all_caps.append(cand)
                        seen_nums.add(num_s)
                    elif len(cand["text"]) > len(existing["text"]) and not re.match(r"^Fig(?:ure|\.)?\s*\S+\s+(?:shows|illustrates|depicts)\b", cand["text"], re.I):
                        existing.update(cand)

    # Also scan .md / .txt files in input_dir for Figure captions
    for tf in rc.find_files(input_dir, {".md", ".markdown", ".txt"}):
        if tf.name.lower() == "task.md":
            continue
        txt = rc.read_text(tf)
        for para in re.split(r"\n\s*\n", txt):
            clean_p = rc.norm_ws(para)
            m = CAPTION_RE.match(clean_p)
            if m and len(clean_p) >= 18:
                num_s = m.group("number").upper()
                if num_s not in seen_nums:
                    all_caps.append({
                        "number": num_s,
                        "label": m.group("label"),
                        "text": clean_p,
                        "source": str(tf),
                        "page": None,
                        "bbox": None,
                        "char_span": None,
                    })
                    seen_nums.add(num_s)
    return all_caps


def collect_caption_and_gaps(case: dict, input_dir: Path, pdfs: list[Path],
                             image_paths: list[Path]) -> tuple[dict | None, list[dict]]:
    """Bind primary caption for the supplied figure AND list unprovided-pixel figures as gaps."""
    all_caps = discover_all_paper_captions(case, input_dir, pdfs)
    target_num = infer_target_figure_number(case, image_paths)
    primary = None

    for key in ("caption", "figure_caption", "figure_legend", "legend_text", "caption_text"):
        v = case.get(key)
        if isinstance(v, str) and v.strip():
            txt = rc.norm_ws(v)
            m = CAPTION_RE.match(txt)
            primary = {
                "number": m.group("number").upper() if m else target_num,
                "text": txt,
                "source": f"case.json:{key}",
                "page": case.get("page"),
                "bbox": None,
                "char_span": None,
            }
            break
        if isinstance(v, dict) and isinstance(v.get("text"), str) and v["text"].strip():
            txt = rc.norm_ws(v["text"])
            m = CAPTION_RE.match(txt)
            primary = {
                "number": str(v.get("number") or (m.group("number") if m else target_num or "")).upper() or None,
                "text": txt,
                "source": f"case.json:{key}",
                "page": v.get("page") or case.get("page"),
                "bbox": v.get("bbox"),
                "char_span": v.get("char_span"),
            }
            break

    if primary is None:
        for p in image_paths:
            for suffix in (".caption.txt", ".legend.txt", ".txt"):
                side = p.with_suffix(suffix)
                if side.exists():
                    txt = rc.norm_ws(rc.read_text(side))
                    if txt:
                        m = CAPTION_RE.match(txt)
                        primary = {
                            "number": m.group("number").upper() if m else target_num,
                            "text": txt,
                            "source": str(side),
                            "page": None, "bbox": None, "char_span": None,
                        }
                        break
            if primary:
                break
            side_j = p.with_suffix(".json")
            if side_j.exists():
                obj = rc.load_json(side_j, {})
                if isinstance(obj, dict):
                    for k in ("caption", "figure_caption", "legend"):
                        if isinstance(obj.get(k), str) and obj[k].strip():
                            txt = rc.norm_ws(obj[k])
                            m = CAPTION_RE.match(txt)
                            primary = {
                                "number": m.group("number").upper() if m else target_num,
                                "text": txt,
                                "source": str(side_j),
                                "page": obj.get("page"), "bbox": obj.get("bbox"), "char_span": None,
                            }
                            break

    if primary is None and all_caps:
        hint_page = case.get("page") or case.get("figure_page")
        if target_num:
            primary = next((c for c in all_caps if c.get("number") == target_num), None)
        if primary is None and hint_page:
            primary = next((c for c in all_caps if c.get("page") == int(hint_page)), None)
        if primary is None:
            primary = all_caps[0]

    bound_num = (primary or {}).get("number") or target_num
    supplied_nums = {bound_num} if bound_num else set()
    for p in image_paths:
        m = FIG_NUM_FROM_NAME_RE.search(p.stem)
        if m:
            supplied_nums.add(m.group(1).upper())

    unprovided = []
    for c in all_caps:
        cnum = c.get("number")
        if cnum and supplied_nums and cnum not in supplied_nums:
            unprovided.append({
                "figure_label": f"{c.get('label', 'Figure')} {cnum}",
                "figure_number": cnum,
                "caption_excerpt": c["text"][:300],
                "source": c["source"],
                "page": c.get("page"),
                "pixel_supplied": False,
                "gap_status": "pixel_image_not_supplied",
                "handling": "Explicitly recorded as an unprovided-pixel figure gap; no visual measurements or data points are constructed.",
            })
    return primary, unprovided


def _extract_xlsx_tables(path: Path) -> list[dict]:
    out = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            shared = []
            if "xl/sharedStrings.xml" in zf.namelist():
                sroot = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in sroot.iter():
                    if si.tag.rsplit("}", 1)[-1] == "si":
                        shared.append("".join(t.text or "" for t in si.iter() if t.tag.rsplit("}", 1)[-1] == "t"))
            for idx, sn in enumerate(sorted(n for n in zf.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n)), 1):
                root = ET.fromstring(zf.read(sn))
                rows = []
                for row in root.iter():
                    if row.tag.rsplit("}", 1)[-1] == "row":
                        cells = []
                        for c in row:
                            if c.tag.rsplit("}", 1)[-1] != "c":
                                continue
                            ctype = c.attrib.get("t", "")
                            val = ""
                            for ch in c:
                                ln = ch.tag.rsplit("}", 1)[-1]
                                if ln == "v" and ch.text is not None:
                                    val = shared[int(ch.text)] if (ctype == "s" and ch.text.isdigit() and int(ch.text) < len(shared)) else ch.text
                                elif ln == "is":
                                    val = "".join(t.text or "" for t in ch.iter() if t.tag.rsplit("}", 1)[-1] == "t")
                            cells.append(rc.norm_ws(val))
                        if any(cells):
                            rows.append(cells)
                if rows:
                    ncols = max(len(r) for r in rows)
                    rows = [r + [""] * (ncols - len(r)) for r in rows]
                    out.append({"rows": rows, "sheet": idx})
    except Exception:
        pass
    return out


def _extract_markdown_pipe_tables(text: str) -> list[list[list[str]]]:
    tables = []
    cur = []
    for ln in (text or "").splitlines():
        s = ln.strip()
        if "|" in s and len(s) >= 3:
            cur.append(s)
        else:
            if len(cur) >= 3 and re.search(r"^\|?[\s:\-|]+\|?$", cur[1]):
                parsed = [[rc.norm_ws(c) for c in row.strip("|").split("|")]
                          for idx, row in enumerate(cur) if idx != 1]
                if len(parsed) >= 2 and max(len(r) for r in parsed) >= 2:
                    ncols = max(len(r) for r in parsed)
                    tables.append([r + [""] * (ncols - len(r)) for r in parsed])
            cur = []
    if len(cur) >= 3 and re.search(r"^\|?[\s:\-|]+\|?$", cur[1]):
        parsed = [[rc.norm_ws(c) for c in row.strip("|").split("|")]
                  for idx, row in enumerate(cur) if idx != 1]
        if len(parsed) >= 2 and max(len(r) for r in parsed) >= 2:
            ncols = max(len(r) for r in parsed)
            tables.append([r + [""] * (ncols - len(r)) for r in parsed])
    return tables


def collect_tables(case, input_dir, pdfs):
    """Collect ALL original tables across CSV/TSV/XLSX/JSON/MD and ALL pages of supplied PDFs."""
    root = Path(input_dir)
    files, tables = [], []
    seen_files = set()

    def add_inline(value):
        rows = value.get("rows")
        if isinstance(rows, list) and rows and all(isinstance(r, list) for r in rows):
            rows = [[str(c) for c in r] for r in rows]
            n = max(len(r) for r in rows)
            rows = [r + [""] * (n - len(r)) for r in rows]
            hdr = value.get("header") or rows[0]
            tables.append({
                "id": f"table-{len(tables) + 1:02d}",
                "source": value.get("source", "case.json:inline"),
                "page": value.get("page"),
                "header": hdr,
                "rows": rows,
                "n_rows": len(rows),
                "n_cols": n,
                "units_in_header": _header_units(hdr),
                "notes": value.get("notes"),
                "verbatim": True,
            })

    def add(v):
        if isinstance(v, str):
            p = _resolve(v, root)
            if p and p.suffix.lower() in (".csv", ".tsv", ".json", ".jsonl", ".xlsx", ".md") and str(p) not in seen_files:
                seen_files.add(str(p))
                files.append(p)
        elif isinstance(v, dict):
            if isinstance(v.get("path"), str):
                add(v["path"])
            elif isinstance(v.get("rows"), list):
                add_inline(v)
        elif isinstance(v, list):
            for x in v:
                add(x)

    for key in ("tables", "table", "data_tables", "supplementary_tables", "original_tables"):
        if key in case:
            add(case[key])
    # Always scan all tabular files in input_dir so "全部原表" are never missed!
    for p in rc.find_files(root, {".csv", ".tsv", ".xlsx", ".json", ".jsonl", ".md"}):
        if p.name.lower() in ("case.json", "input.json", "task.json", "task.md", "figure_notes.json", "enrichment.json"):
            continue
        if str(p) not in seen_files:
            seen_files.add(str(p))
            files.append(p)

    for p in files:
        ext = p.suffix.lower()
        try:
            if ext in (".csv", ".tsv"):
                with open(p, encoding="utf-8-sig", newline="") as fh:
                    rows = list(csv.reader(fh, delimiter="\t" if ext == ".tsv" else ","))
                rows = [[rc.norm_ws(c) for c in r] for r in rows if any(c.strip() for c in r)]
                if rows:
                    ncols = max(len(r) for r in rows)
                    rows = [r + [""] * (ncols - len(r)) for r in rows]
                    tables.append({
                        "id": f"table-{len(tables) + 1:02d}", "source": str(p), "page": None,
                        "header": rows[0], "rows": rows, "n_rows": len(rows), "n_cols": ncols,
                        "units_in_header": _header_units(rows[0]), "notes": None, "verbatim": True,
                    })
            elif ext == ".xlsx":
                for xt in _extract_xlsx_tables(p):
                    rows = xt["rows"]
                    tables.append({
                        "id": f"table-{len(tables) + 1:02d}", "source": f"{p}#sheet{xt['sheet']}", "page": xt["sheet"],
                        "header": rows[0], "rows": rows, "n_rows": len(rows), "n_cols": len(rows[0]),
                        "units_in_header": _header_units(rows[0]), "notes": None, "verbatim": True,
                    })
            elif ext == ".md":
                for mt in _extract_markdown_pipe_tables(rc.read_text(p)):
                    tables.append({
                        "id": f"table-{len(tables) + 1:02d}", "source": str(p), "page": None,
                        "header": mt[0], "rows": mt, "n_rows": len(mt), "n_cols": len(mt[0]),
                        "units_in_header": _header_units(mt[0]), "notes": None, "verbatim": True,
                    })
            else:
                obj = rc.load_json(p, None)
                if isinstance(obj, list) and obj and isinstance(obj[0], dict):
                    keys = list(obj[0].keys())
                    rows = [keys] + [[str(r.get(k, "")) for k in keys] for r in obj]
                    tables.append({
                        "id": f"table-{len(tables) + 1:02d}", "source": str(p), "page": None,
                        "header": keys, "rows": rows, "n_rows": len(rows), "n_cols": len(keys),
                        "units_in_header": _header_units(keys), "notes": None, "verbatim": True,
                    })
                elif isinstance(obj, dict) and isinstance(obj.get("rows"), list):
                    rows = [[str(c) for c in r] for r in obj["rows"] if isinstance(r, list)]
                    if rows:
                        ncols = max(len(r) for r in rows)
                        rows = [r + [""] * (ncols - len(r)) for r in rows]
                        hdr = obj.get("header") if (isinstance(obj.get("header"), list) and len(obj["header"]) == ncols) else rows[0]
                        tables.append({
                            "id": f"table-{len(tables) + 1:02d}", "source": str(p), "page": obj.get("page"),
                            "header": hdr, "rows": rows, "n_rows": len(rows), "n_cols": ncols,
                            "units_in_header": _header_units(hdr), "notes": obj.get("notes"), "verbatim": True,
                        })
        except Exception:
            continue

    # Scan ALL pages of ALL supplied PDFs (no 5-page cutoff!)
    for pdf in pdfs:
        pcnt = _page_count(pdf)
        for pno in range(1, pcnt + 1):
            for t in _pdf_tables(pdf, pno):
                tables.append({
                    "id": f"table-{len(tables) + 1:02d}", "source": str(pdf), "page": pno,
                    "header": t["rows"][0] if t["rows"] else [], "rows": t["rows"],
                    "n_rows": len(t["rows"]), "n_cols": max((len(r) for r in t["rows"]), default=0),
                    "units_in_header": _header_units(t["rows"][0] if t["rows"] else []),
                    "notes": None, "verbatim": True, "structure_method": t["method"],
                })
    return tables


def _header_units(header):
    out = {}
    for h in header or []:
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
        # Fallback for three-line / booktabs academic tables lacking vertical rules
        if not out:
            ptxt = page.get_text("text") or ""
            if re.search(r"(?:^|\n)\s*(?:Table|TABLE|表)\s*[SsAa]?\d+", ptxt):
                try:
                    for t in getattr(page.find_tables(strategy="text"), "tables", []) or []:
                        rows = [[rc.norm_ws(str(c)) if c is not None else "" for c in row] for row in (t.extract() or [])]
                        rows = [r for r in rows if sum(1 for c in r if c) >= 2]
                        if len(rows) >= 2 and max((len(r) for r in rows), default=0) >= 2:
                            n = max(len(r) for r in rows)
                            out.append({"rows": [r + [""] * (n - len(r)) for r in rows], "method": "pymupdf_find_tables_text"})
                except Exception:
                    pass
        d.close()
        return out
    except Exception:
        return []


def collect_paper_mentions(input_dir: Path, pdfs: list[Path]) -> list[dict]:
    """Collect Results/Discussion paragraphs across PDFs and Markdown/text files citing Figure/Fig./Table."""
    mentions = []
    cite_re = re.compile(r"\b(?:Figures?|Figs?\.?|Tables?|图\s*\d+|表\s*\d+)\s*[SsAa]?\d*", re.I)
    for pdf in pdfs:
        doc = rc.extract_pdf(pdf)
        for page in doc.pages:
            for b in page.blocks:
                if b.kind != "text":
                    continue
                txt = rc.norm_ws(b.text)
                if len(txt) >= 35 and cite_re.search(txt):
                    mentions.append({
                        "source": str(pdf),
                        "page": page.number,
                        "bbox": rc.bbox_round(b.bbox),
                        "text": txt[:700],
                    })
    for tf in rc.find_files(input_dir, {".md", ".markdown", ".txt"}):
        if tf.name.lower() == "task.md":
            continue
        for para in re.split(r"\n\s*\n", rc.read_text(tf)):
            txt = rc.norm_ws(para)
            if len(txt) >= 25 and cite_re.search(txt):
                mentions.append({"source": str(tf), "page": None, "bbox": None, "text": txt[:700]})
    return mentions[:60]


# --------------------------------------------------- optional OCR & label audit
def run_tesseract_tsv(image_path: Path, work_dir: Path | None = None) -> list[dict]:
    """Extract word-level OCR tokens with pixel bboxes (using 2x Lanczos upscaling for small ticks)."""
    tess = shutil.which("tesseract")
    if not tess:
        return []
    Image = _pil()
    ocr_target = image_path
    up_factor = 1.0
    tmp_up = None
    try:
        if Image is not None:
            im = Image.open(image_path).convert("RGB")
            if max(im.size) < 1800:
                up_factor = 2.0
                resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS", 1)
                im_up = im.resize((int(im.width * 2), int(im.height * 2)), resample)
                base_tmp = Path(work_dir) if work_dir else image_path.parent
                base_tmp.mkdir(parents=True, exist_ok=True)
                tmp_up = base_tmp / f"_ocr_up_{image_path.stem}.png"
                im_up.save(tmp_up)
                ocr_target = tmp_up
        proc = subprocess.run(
            [tess, str(ocr_target), "stdout", "--psm", "11", "tsv"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return []
        tokens = []
        lines = proc.stdout.splitlines()
        for row in csv.DictReader(lines, delimiter="\t"):
            txt = (row.get("text") or "").strip()
            try:
                conf = float(row.get("conf") or -1)
                left = int(row.get("left") or 0) / up_factor
                top = int(row.get("top") or 0) / up_factor
                width = int(row.get("width") or 0) / up_factor
                height = int(row.get("height") or 0) / up_factor
            except ValueError:
                continue
            if txt and conf >= 38 and width > 0 and height > 0:
                tokens.append({
                    "text": txt,
                    "confidence": round(conf, 1),
                    "bbox": [round(left, 1), round(top, 1), round(left + width, 1), round(top + height, 1)],
                })
        return tokens
    except Exception:
        return []
    finally:
        if tmp_up and tmp_up.exists():
            try:
                tmp_up.unlink()
            except OSError:
                pass


def ocr_rotated_y_axis(image_path: Path, y_band: list[float] | None, work_dir: Path | None = None) -> str | None:
    """Read 90-degree rotated vertical Y-axis title by rotating the left axis margin strip clockwise."""
    tess = shutil.which("tesseract")
    Image = _pil()
    if not tess or Image is None or not y_band or work_dir is None:
        return None
    tmp_y = None
    try:
        im = Image.open(image_path).convert("RGB")
        x0, y0, x1, y1 = [int(round(v)) for v in y_band]
        x0, y0 = max(0, x0), max(0, y0)
        x1, y1 = min(im.width, x1), min(im.height, y1)
        if x1 - x0 < 10 or y1 - y0 < 20:
            return None
        crop = im.crop((x0, y0, x1, y1)).rotate(-90, expand=True)
        resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS", 1)
        crop = crop.resize((crop.width * 2, crop.height * 2), resample)
        Path(work_dir).mkdir(parents=True, exist_ok=True)
        tmp_y = Path(work_dir) / f"_ocr_y_{x0}_{y0}.png"
        crop.save(tmp_y)
        proc = subprocess.run(
            [tess, str(tmp_y), "stdout", "--psm", "6"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            lines = [rc.norm_ws(ln) for ln in proc.stdout.splitlines() if rc.norm_ws(ln)]
            non_num = [ln for ln in lines if re.search(r"[A-Za-z\u4e00-\u9fff]", ln)]
            return " ".join(non_num)[:120] if non_num else None
    except Exception:
        return None
    finally:
        if tmp_y and tmp_y.exists():
            try:
                tmp_y.unlink()
            except OSError:
                pass
    return None


def reconcile_domain_and_chart_type(case: dict, caption: dict | None, tables: list[dict], figures: list[dict]) -> dict:
    """Verify domain and chart type from actual supplied materials rather than trusting stale labels."""
    declared_domain = case.get("domain") or case.get("field") or case.get("subject")
    declared_chart = case.get("chart_type") or case.get("figure_type") or case.get("plot_type")
    cap_txt = (caption or {}).get("text") or ""
    hdr_txt = " ".join(" ".join(str(c) for c in (t.get("header") or [])) for t in tables)
    blob = f"{cap_txt} {hdr_txt}".lower()

    domain_rules = [
        ("biomedical_or_life_science", ("patient", "mice", "cell", "clinical", "protein", "gene", "serum", "tumor", "cohort", "survival", "mrna", "患者", "细胞", "小鼠")),
        ("chemistry_or_materials_science", ("catalyst", "xrd", "xps", "raman", "ftir", "nmr", "electro", "battery", "cathode", "yield", "spectrum", "spectra", "wavelength", "cm-1", "ev", "催化", "光谱", "电极")),
        ("ecology_or_environmental_science", ("species", "soil", "forest", "climate", "carbon", "ecosystem", "biomass", "precipitation", "生态", "土壤", "物种")),
        ("physics_or_engineering", ("voltage", "current", "frequency", "hz", "mv", "magnetic", "quantum", "optical", "laser", "stress", "strain")),
        ("computer_science_or_data_science", ("accuracy", "loss", "epoch", "benchmark", "latency", "throughput", "f1", "auc", "token", "model")),
    ]
    verified_domain = None
    for dname, kws in domain_rules:
        if any(k in blob for k in kws):
            verified_domain = dname
            break

    chart_rules = [
        ("multi_panel_composite", lambda: any((f.get("panel_count") or 0) >= 2 for f in figures)),
        ("spectrum_or_chromatogram", lambda: any(k in blob for k in ("spectrum", "spectra", "xrd", "raman", "ftir", "wavelength", "wavenumber", "2theta", "intensity"))),
        ("microscopy_or_imaging", lambda: any(k in blob for k in ("microscop", "sem", "tem", "scale bar", "fluorescence", "stain", "μm"))),
        ("statistical_bar_or_box_plot", lambda: any(k in blob for k in ("bar chart", "bar plot", "boxplot", "box plot", "violin", "histogram", "mean ±"))),
        ("line_or_scatter_curve", lambda: any(k in blob for k in ("curve", "time", "vs.", "versus", "trajectory", "scatter", "kinetics", "profile"))),
    ]
    verified_chart = None
    for cname, pred in chart_rules:
        if pred():
            verified_chart = cname
            break
    if verified_chart is None and figures:
        verified_chart = "scientific_plot"

    mismatch = False
    if declared_domain and verified_domain and str(declared_domain).lower() not in verified_domain:
        mismatch = True
    if declared_chart and verified_chart and str(declared_chart).lower() not in verified_chart:
        mismatch = True

    return {
        "declared_domain": declared_domain,
        "verified_domain": verified_domain or declared_domain or "determined_from_actual_materials",
        "declared_chart_type": declared_chart,
        "verified_chart_type": verified_chart or declared_chart or "scientific_figure",
        "label_mismatch_detected": mismatch,
        "policy": "Actual supplied figure pixels, original tables, and paper text take precedence over external domain/type labels.",
    }


# --------------------------------------------------------------- image analysis
def _pil():
    try:
        from PIL import Image
        return Image
    except Exception:
        return None


def analyze_image(path, page_no=None, work_dir: Path | None = None):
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
    base.update({
        "readable": True, "width": im.width, "height": im.height, "mode": im.mode,
        "format": im.format, "dpi": list(im.info.get("dpi")) if im.info.get("dpi") else None,
    })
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

    ocr_tokens = run_tesseract_tsv(Path(path), work_dir=work_dir)
    base["ocr_tokens"] = ocr_tokens
    base["ocr_available"] = bool(shutil.which("tesseract"))

    panels_small = _split_panels(px, w, h, content)
    panels = []
    panel_dir = (Path(work_dir) / "panels") if work_dir else None
    if panel_dir:
        panel_dir.mkdir(parents=True, exist_ok=True)
    full_rgb = im.convert("RGB")
    for i, box in enumerate(panels_small):
        p_obj = _analyze_panel(px, w, h, box, i, scale, im.width, im.height, ocr_tokens, img_path=Path(path), work_dir=work_dir)
        if panel_dir and p_obj.get("bbox_pixels"):
            bx = [int(round(v)) for v in p_obj["bbox_pixels"]]
            if bx[2] > bx[0] + 4 and bx[3] > bx[1] + 4:
                crop_p = panel_dir / f"{Path(path).stem}_panel_{i+1}.png"
                full_rgb.crop((max(0, bx[0]), max(0, bx[1]), min(im.width, bx[2]), min(im.height, bx[3]))).save(crop_p)
                p_obj["cropped_panel_png"] = str(crop_p)
        panels.append(p_obj)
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
    total = ink = 0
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
    return [
        round(min(W, max(0, box[0] * factor)), 1),
        round(min(H, max(0, box[1] * factor)), 1),
        round(min(W, max(0, box[2] * factor)), 1),
        round(min(H, max(0, box[3] * factor)), 1),
    ]


def _split_panels(px, w, h, content):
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
             if c >= 0.62 * (ch / max(1, ystep)) and ymin is not None and _thin_vertical(px, x, ymin, ymax, bg, w)]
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
        rows = []
        for y in range(top, bottom + 1):
            c = sum(1 for x in range(ax, bx + 1, xstep) if _is_ink(px[x, y], bg, 60))
            if c >= 0.30 * max(1, (bx - ax) / max(1, xstep)):
                rows.append((y, ax, bx))
        hclusters = _clusters(rows, gap=3)
        sub = []
        for j in range(len(hclusters) - 1):
            ya, yb = int(round(hclusters[j][0])), int(round(hclusters[j + 1][0]))
            if 0.12 * (bottom - top) <= yb - ya <= 0.75 * (bottom - top):
                sub.append([ax, ya, bx, yb])
        boxes.extend(sub or [[ax, top, bx, bottom]])
    dedup = []
    for box in boxes:
        if not any(_iou(box, d) > 0.75 for d in dedup):
            dedup.append(box)
    if dedup:
        return sorted(dedup, key=lambda b: (round(b[1] / 20), b[0]))[:8]

    col_ink = [c for _, c, _, _ in col_stats]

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


def _thin_vertical(px, x, ymin, ymax, bg, w):
    y = int((ymin + ymax) / 2)
    left = x
    while left > 0 and _is_ink(px[left - 1, y], bg, 60):
        left -= 1
    right = x
    while right + 1 < w and _is_ink(px[right + 1, y], bg, 60):
        right += 1
        if right - x > 20:
            break
    return (right - left + 1) <= 7


def _clusters(items, gap=3):
    if not items:
        return []
    items = sorted(items, key=lambda t: t[0])
    groups = [[items[0]]]
    for it in items[1:]:
        if it[0] - groups[-1][-1][0] <= gap:
            groups[-1].append(it)
        else:
            groups.append([it])
    return [(sum(t[0] for t in g) / len(g), min(t[1] for t in g), max(t[2] for t in g)) for g in groups]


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


def _tokens_in_bbox(tokens: list[dict], bbox: list[float] | None, pad: float = 12.0) -> list[dict]:
    if not tokens or not bbox:
        return []
    x0, y0, x1, y1 = bbox[0] - pad, bbox[1] - pad, bbox[2] + pad, bbox[3] + pad
    hits = []
    for t in tokens:
        tb = t["bbox"]
        cx, cy = (tb[0] + tb[2]) / 2.0, (tb[1] + tb[3]) / 2.0
        if x0 <= cx <= x1 and y0 <= cy <= y1:
            hits.append(t)
    return hits


def _analyze_panel(px, w, h, box, index, scale, W, H, ocr_tokens: list[dict],
                   img_path: Path | None = None, work_dir: Path | None = None):
    x0, y0, x1, y1 = box
    pw, ph = max(1, x1 - x0), max(1, y1 - y0)
    bg = _corner_color(px, w, h)
    vcols = [x for x in range(x0, min(w, x1 + 1)) if sum(1 for y in range(y0, min(h, y1 + 1)) if _is_ink(px[x, y], bg, 60)) >= 0.35 * ph]
    hrows = [y for y in range(y0, min(h, y1 + 1)) if sum(1 for x in range(x0, min(w, x1 + 1)) if _is_ink(px[x, y], bg, 60)) >= 0.35 * pw]
    left = min(vcols) if vcols else None
    right = max(vcols) if vcols else None
    top = min(hrows) if hrows else None
    bottom = max(hrows) if hrows else None
    frame_conf = 0.85 if (left is not None and bottom is not None) else (0.45 if (vcols or hrows) else 0.2)
    frame = [left, top if top is not None else y0, right if right is not None else x1, bottom if bottom is not None else y1] if (left is not None and bottom is not None) else None

    counts, minx, maxx, miny, maxy = {}, {}, {}, {}, {}
    step = max(1, min(pw, ph) // 350)
    for y in range(y0, min(h, y1), step):
        for x in range(x0, min(w, x1), step):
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
    grouped = []
    for color, c in sorted(counts.items(), key=lambda kv: -kv[1]):
        if c < max(5, 0.0006 * pw * ph):
            continue
        hv, sv, vv = _hsv(color)
        if sv < 0.30 or vv < 0.25:
            continue
        placed = False
        for g in grouped:
            gh, _, _ = g["hsv"]
            if min(abs(hv - gh), 1 - abs(hv - gh)) < 0.075:
                g["count"] += c
                g["bbox"] = [min(g["bbox"][0], minx[color]), min(g["bbox"][1], miny[color]),
                             max(g["bbox"][2], maxx[color]), max(g["bbox"][3], maxy[color])]
                placed = True
                break
        if not placed:
            grouped.append({"rgb": list(color), "count": c, "hsv": (hv, sv, vv),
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

    panel_bbox_orig = _scale_box(box, 1.0 / scale, W, H)
    frame_orig = _scale_box(frame, 1.0 / scale, W, H) if frame else None
    label_box = _scale_box([x0, y0, x0 + 0.18 * pw, y0 + 0.12 * ph], 1.0 / scale, W, H)

    # Bind OCR tokens if tesseract ran
    x_band = [frame_orig[0], frame_orig[3], frame_orig[2], min(H, frame_orig[3] + 0.14 * H)] if frame_orig else None
    y_band = [max(0, frame_orig[0] - 0.18 * W), frame_orig[1], frame_orig[0], frame_orig[3]] if frame_orig else None
    x_toks = _tokens_in_bbox(ocr_tokens, x_band)
    y_toks = _tokens_in_bbox(ocr_tokens, y_band)
    lbl_toks = _tokens_in_bbox(ocr_tokens, label_box, pad=4.0)

    legend = {
        "detected": False, "bbox": None, "entries": [],
        "status": "not_read",
        "reason": "legend text requires OCR or agent figure_notes.json; colour region measured",
    }
    if len(series) >= 2:
        lx0, ly0 = x0 + 0.52 * pw, y0 + 0.02 * ph
        leg_box = _scale_box([lx0, ly0, x1, y0 + 0.38 * ph], 1.0 / scale, W, H)
        in_legend = [s for s in series if s["bbox_pixels"] and s["bbox_pixels"][0] >= lx0 * (1 / scale) and s["bbox_pixels"][1] <= (ly0 + 0.35 * ph) * (1 / scale)]
        if len(in_legend) >= 2:
            leg_toks = _tokens_in_bbox(ocr_tokens, leg_box, pad=4.0)
            legend.update({
                "detected": True,
                "bbox": leg_box,
                "entries": [t["text"] for t in leg_toks],
                "status": "ocr_read" if leg_toks else "not_read",
            })

    tick_status = "ocr_read" if (x_toks or y_toks) else "not_read"
    x_txt = " ".join(t["text"] for t in x_toks if not re.fullmatch(r"[-+]?\d+(?:\.\d+)?", t["text"]))
    y_txt = " ".join(t["text"] for t in y_toks if not re.fullmatch(r"[-+]?\d+(?:\.\d+)?", t["text"]))
    if not y_txt and img_path is not None and y_band is not None:
        rot_y = ocr_rotated_y_axis(img_path, y_band, work_dir=work_dir)
        if rot_y:
            y_txt = rot_y
    x_ticks = [t["text"] for t in x_toks if re.fullmatch(r"[-+]?\d+(?:\.\d+)?(?:e[-+]?\d+)?", t["text"], re.I)]
    y_ticks = [t["text"] for t in y_toks if re.fullmatch(r"[-+]?\d+(?:\.\d+)?(?:e[-+]?\d+)?", t["text"], re.I)]

    def infer_scale(tick_vals: list[str]) -> str:
        nums = sorted({float(v) for v in tick_vals if _can_float(v) and float(v) > 0})
        if len(nums) >= 3:
            ratios = [nums[i + 1] / nums[i] for i in range(len(nums) - 1) if nums[i] > 0]
            if ratios and all(8.5 <= r <= 11.5 for r in ratios):
                return "log10"
            diffs = [nums[i + 1] - nums[i] for i in range(len(nums) - 1)]
            if diffs and max(diffs) - min(diffs) <= 0.15 * max(1e-9, abs(diffs[0])):
                return "linear"
        return "unknown"

    def parse_unit(title_s: str) -> str | None:
        m = re.search(r"[\(\[]([A-Za-z\u00b0\u03bc%/^0-9.\- ]{1,20})[\)\]]", title_s or "")
        return m.group(1).strip() if m else None

    plabel_val = lbl_toks[0]["text"].strip("(). ") if (lbl_toks and len(lbl_toks[0]["text"]) <= 3) else None

    return {
        "index": index + 1,
        "bbox_pixels": panel_bbox_orig,
        "plot_frame_pixels": frame_orig,
        "frame_confidence": frame_conf,
        "axis_lines": {
            "left": _scale_box([left, y0, left, y1], 1.0 / scale, W, H) if left else None,
            "right": _scale_box([right, y0, right, y1], 1.0 / scale, W, H) if right else None,
            "top": _scale_box([x0, top, x1, top], 1.0 / scale, W, H) if top is not None else None,
            "bottom": _scale_box([x0, bottom, x1, bottom], 1.0 / scale, W, H) if bottom is not None else None,
        },
        "scale_x": infer_scale(x_ticks),
        "scale_y": infer_scale(y_ticks),
        "tick_labels": {
            "status": tick_status,
            "x_ticks": x_ticks,
            "y_ticks": y_ticks,
            "reason": "extracted via tesseract TSV bbox OCR" if tick_status == "ocr_read" else "no OCR backend or low-res tick text; supply figure_notes.json after visual inspection",
        },
        "axis_titles": {"x": x_txt or None, "y": y_txt or None, "status": "ocr_read" if (x_txt or y_txt) else "not_read"},
        "units": {"x": parse_unit(x_txt), "y": parse_unit(y_txt), "status": "ocr_read" if (parse_unit(x_txt) or parse_unit(y_txt)) else "not_read"},
        "series": series,
        "legend": legend,
        "panel_label": {
            "value": plabel_val,
            "bbox_pixels": label_box,
            "status": "ocr_read" if plabel_val else "unreadable_candidate",
        },
    }


def _can_float(s: str) -> bool:
    try:
        float(s)
        return True
    except Exception:
        return False


def _unreadable_regions(panels, w, h, scale, W, H):
    out = []
    for p in panels:
        frame = p.get("plot_frame_pixels")
        if frame and p["tick_labels"]["status"] != "ocr_read":
            fx0, fy0, fx1, fy1 = frame
            for kind, b in {
                "y_tick_labels": [max(0, fx0 - 0.16 * W), fy0, fx0, fy1],
                "x_tick_labels": [fx0, fy1, fx1, min(H, fy1 + 0.10 * H)],
            }.items():
                out.append({
                    "panel": p["index"], "region": kind,
                    "bbox_pixels": [round(v, 1) for v in b],
                    "status": "unreadable",
                    "reason": "tick text not OCR-confirmed; requires visual inspection or figure_notes.json",
                })
        if not p["panel_label"].get("value"):
            out.append({
                "panel": p["index"], "region": "panel_label",
                "bbox_pixels": p["panel_label"]["bbox_pixels"],
                "status": "unreadable",
                "reason": "panel letter not OCR-confirmed",
            })
    return out


def _legend_summary(panels):
    legends = [p["legend"] for p in panels if p.get("legend", {}).get("detected")]
    entries = [e for l in legends for e in (l.get("entries") or [])]
    return {
        "detected": bool(legends),
        "panels": [p["index"] for p in panels if p.get("legend", {}).get("detected")],
        "entries": entries,
        "status": "ocr_read" if entries else "not_read",
        "reason": "OCR entries bound" if entries else "colour region detected; legend text awaits agent visual transcription",
    }


# ----------------------------------------------------------------- caption facts
def caption_facts(caption):
    facts = []
    if not caption or not caption.get("text"):
        return facts
    text = caption["text"]
    for kind, pat in STAT_PATTERNS:
        for m in pat.finditer(text):
            facts.append({
                "kind": kind, "text": m.group(0), "start": m.start(), "end": m.end(),
                "source": caption.get("source"), "page": caption.get("page"),
                "bbox": caption.get("bbox"), "evidence_type": "reported_in_caption",
            })
    for pat, kind in ((AXIS_WORDS, "axis_description"), (SCALE_WORDS, "scale_description"), (UNIT_WORDS, "unit_description")):
        for m in pat.finditer(text):
            facts.append({
                "kind": kind, "text": m.group(0), "start": m.start(), "end": m.end(),
                "source": caption.get("source"), "page": caption.get("page"),
                "bbox": caption.get("bbox"), "evidence_type": "reported_in_caption",
            })
    return facts


def caption_sentences(caption):
    if not caption or not caption.get("text"):
        return []
    return [
        {"text": s, "start": a, "end": b, "source": caption.get("source"), "page": caption.get("page")}
        for a, b, s in rc.split_sentences(caption["text"])
    ]


# -------------------------------------------------------------------- calibration
def trace_series(image_info, calibration):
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
        cx, cy = (left + right) / 2, (top + bottom) / 2
        panel = next((
            p for p in image_info.get("panels", [])
            if p["bbox_pixels"] and p["bbox_pixels"][0] <= cx <= p["bbox_pixels"][2]
            and p["bbox_pixels"][1] <= cy <= p["bbox_pixels"][3]
        ), None)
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
        out.append({
            "color": "#" + hexcolor, "n_points": len(pts),
            "points": pts, "method": "colour_trace_median_y_per_pixel_column",
            "calibration_source": calibration.get("source", "case.json"),
            "pixel_to_data": {
                "x_per_px": (xlim[1] - xlim[0]) / max(1e-9, right - left),
                "y_per_px": (ylim[1] - ylim[0]) / max(1e-9, bottom - top),
            },
        })
    return {
        "status": "ok" if any(s["n_points"] for s in out) else "no_pixels_matched",
        "method": "colour_trace_median_y_per_pixel_column",
        "caveat": "traced pixels are calibrated image measurements, not the authors' raw data file",
        "series": out,
    }


def _map_axis(v, p0, p1, lim, scale):
    den = p1 - p0
    if abs(den) < 1e-9:
        return lim[0]
    f = (v - p0) / den
    if str(scale).lower() in ("log", "log10", "logarithmic"):
        lo, hi = math.log10(max(1e-12, lim[0])), math.log10(max(1e-12, lim[1]))
        return 10 ** (lo + f * (hi - lo))
    if str(scale).lower() == "ln":
        lo, hi = math.log(max(1e-12, lim[0])), math.log(max(1e-12, lim[1]))
        return math.exp(lo + f * (hi - lo))
    return lim[0] + f * (lim[1] - lim[0])


def find_calibration(case, image_info, notes: dict | None = None):
    for src_name, container in (("case.json", case), ("figure_notes.json", notes or {})):
        cal = container.get("calibration") if isinstance(container, dict) else None
        if isinstance(cal, dict) and cal.get("xlim") and cal.get("ylim"):
            c = dict(cal)
            if not c.get("plot_bbox"):
                panels = image_info.get("panels") or []
                idx = int(c.get("panel", 1)) - 1
                if 0 <= idx < len(panels) and panels[idx].get("plot_frame_pixels"):
                    c["plot_bbox"] = panels[idx]["plot_frame_pixels"]
            c.setdefault("source", f"{src_name}:calibration")
            return c
        cals = container.get("calibrations") if isinstance(container, dict) else None
        if isinstance(cals, list):
            for c in cals:
                if isinstance(c, dict) and c.get("xlim") and c.get("ylim"):
                    c = dict(c)
                    if not c.get("plot_bbox"):
                        idx = int(c.get("panel", 1)) - 1
                        panels = image_info.get("panels") or []
                        if 0 <= idx < len(panels) and panels[idx].get("plot_frame_pixels"):
                            c["plot_bbox"] = panels[idx]["plot_frame_pixels"]
                    c.setdefault("source", f"{src_name}:calibrations")
                    return c
    return None


# --------------------------------------------------------------------- notes
def load_notes(case, work_dir, input_dir, explicit_notes_path: str = ""):
    if explicit_notes_path and Path(explicit_notes_path).exists():
        obj = rc.load_json(explicit_notes_path, {})
        if isinstance(obj, dict):
            return obj, str(explicit_notes_path)
    for p in (Path(work_dir) / "figure_notes.json", Path(input_dir) / "figure_notes.json", Path(input_dir) / "notes.json"):
        if p.exists():
            obj = rc.load_json(p, {})
            if isinstance(obj, dict):
                return obj, str(p)
    for key in ("figure_notes", "notes", "annotations"):
        v = case.get(key)
        if isinstance(v, dict):
            return v, f"case.json:{key}"
        if isinstance(v, list):
            return {"observations": v}, f"case.json:{key}"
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
            rejected.append({"kind": kind, "item": item, "reason": "data values require calibration or a supplied data file"})
            continue
        item = dict(item)
        item["kind"] = kind
        item["source"] = source
        item["reviewed_by_agent"] = True
        accepted.append(item)
    return accepted, rejected


def apply_enrichment_panels(figures: list[dict], eobj: dict) -> list[dict]:
    """Apply rich per-panel visual/caption/table-grounded updates directly from enrichment.json."""
    synth_notes = []
    if not figures or not isinstance(eobj, dict):
        return synth_notes
    raw_panels = eobj.get("panels")
    if not isinstance(raw_panels, list):
        return synth_notes
    fig = figures[0]
    panels = fig.get("panels") or []
    for item in raw_panels:
        if not isinstance(item, dict):
            continue
        pidx = int(item.get("panel") or item.get("index") or 1) - 1
        panel = panels[pidx] if 0 <= pidx < len(panels) else (panels[0] if panels else None)
        if not panel:
            continue
        pbox = panel.get("bbox_pixels")
        plbl = item.get("panel_label") or item.get("label")
        if isinstance(plbl, str) and plbl.strip() and not rc.is_placeholder(plbl):
            panel["panel_label"]["value"] = plbl.strip()
            panel["panel_label"]["status"] = "agent_transcribed"
        for ax, tk, uk, sk, tick_k in (
            ("x", ("x_title", "x_axis", "xlabel"), ("x_unit",), ("scale_x", "xscale"), ("x_ticks",)),
            ("y", ("y_title", "y_axis", "ylabel"), ("y_unit",), ("scale_y", "yscale"), ("y_ticks",)),
        ):
            tval = next((item.get(k) for k in tk if item.get(k) and not rc.is_placeholder(item.get(k))), None)
            uval = next((item.get(k) for k in uk if item.get(k) and not rc.is_placeholder(item.get(k))), None)
            sval = next((item.get(k) for k in sk if item.get(k) and not rc.is_placeholder(item.get(k))), None)
            tkval = next((item.get(k) for k in tick_k if isinstance(item.get(k), list) and item.get(k)), None)
            if tval:
                panel["axis_titles"][ax] = str(tval)
                panel["axis_titles"]["status"] = "agent_transcribed"
            if uval:
                panel["units"][ax] = str(uval)
                panel["units"]["status"] = "agent_transcribed"
            if sval:
                panel[f"scale_{ax}"] = str(sval)
            if tkval:
                panel["tick_labels"][f"{ax}_ticks"] = list(tkval)
                panel["tick_labels"]["status"] = "agent_transcribed"
            if (tval or uval) and pbox:
                synth_notes.append({
                    "kind": "axes", "panel": panel["index"], "axis": ax,
                    "label": str(tval or ""), "unit": str(uval or ""),
                    "evidence_type": "visible", "bbox": pbox,
                    "source": "enrichment.json:panels", "reviewed_by_agent": True,
                })
        legs = item.get("legend_entries") or item.get("legend")
        if isinstance(legs, list) and legs:
            clean_legs = [str(x.get("entry") if isinstance(x, dict) else x).strip() for x in legs if str(x).strip()]
            if clean_legs:
                panel["legend"]["detected"] = True
                panel["legend"]["entries"] = list(dict.fromkeys([*(panel["legend"].get("entries") or []), *clean_legs]))
                panel["legend"]["status"] = "agent_transcribed"
        if item.get("chart_type") and not rc.is_placeholder(item.get("chart_type")):
            panel["chart_type"] = str(item["chart_type"])
        trends = item.get("visual_trends") or item.get("trends") or item.get("findings")
        if isinstance(trends, list):
            panel["visual_trends"] = [str(t) for t in trends if str(t).strip()]
            for tr in panel["visual_trends"]:
                if pbox:
                    synth_notes.append({
                        "kind": "observation", "panel": panel["index"],
                        "statement": tr, "evidence_type": "visible",
                        "bbox": pbox, "source": "enrichment.json:panels", "reviewed_by_agent": True,
                    })
    fig["legend"] = _legend_summary(panels)
    # Drop unreadable entries that have now been resolved by agent panel transcription
    fig["unreadable"] = [
        u for u in (fig.get("unreadable") or [])
        if not (
            (u.get("region") == "panel_label" and panels[u["panel"] - 1]["panel_label"].get("value"))
            or (u.get("region") in ("x_tick_labels", "y_tick_labels") and panels[u["panel"] - 1]["tick_labels"].get("status") == "agent_transcribed")
        )
    ]
    return synth_notes
def apply_notes_to_panels(figures: list[dict], accepted: list[dict]) -> None:
    if not figures:
        return
    for note in accepted:
        fig = figures[0]
        pidx = int(note.get("panel", 1)) - 1
        panels = fig.get("panels") or []
        panel = panels[pidx] if 0 <= pidx < len(panels) else (panels[0] if panels else None)
        if not panel:
            continue
        if note["kind"] == "axes":
            ax = str(note.get("axis") or "").lower()
            if ax in ("x", "y"):
                if note.get("label"):
                    panel["axis_titles"][ax] = str(note["label"])
                    panel["axis_titles"]["status"] = "agent_transcribed"
                if note.get("unit"):
                    panel["units"][ax] = str(note["unit"])
                    panel["units"]["status"] = "agent_transcribed"
                if note.get("scale"):
                    panel[f"scale_{ax}"] = str(note["scale"])
                if note.get("ticks"):
                    panel["tick_labels"][f"{ax}_ticks"] = list(note["ticks"])
                    panel["tick_labels"]["status"] = "agent_transcribed"
        elif note["kind"] == "legend" and note.get("entry"):
            panel["legend"].setdefault("entries", []).append(str(note["entry"]))
            panel["legend"]["status"] = "agent_transcribed"


# ------------------------------------------------------------------- artifacts & briefing
def write_artifacts(result, out_dir):
    out = Path(out_dir)
    rc.dump_json({
        "figures": result["figures"],
        "tables": result["tables"],
        "unprovided_figures": result.get("unprovided_figures", []),
        "label_reconciliation": result.get("label_reconciliation", {}),
    }, out / "figures.json")
    rc.dump_json({
        "observations": result["observations"],
        "unreadable": result["unreadable"],
        "unprovided_figures": result.get("unprovided_figures", []),
        "rejected_notes": result["rejected_notes"],
    }, out / "observations.json")
    rows = []
    for fig in result["figures"]:
        for p in fig["panels"]:
            rows.append({
                "figure_id": fig["figure_id"], "panel": p["index"],
                "panel_label": p["panel_label"].get("value"),
                "bbox": p["bbox_pixels"], "frame_confidence": p["frame_confidence"],
                "scale_x": p["scale_x"], "scale_y": p["scale_y"],
                "x_title": p["axis_titles"].get("x"), "y_title": p["axis_titles"].get("y"),
                "x_unit": p["units"].get("x"), "y_unit": p["units"].get("y"),
                "series": len(p["series"]), "legend": p["legend"]["detected"],
            })
    rc.write_csv(
        rows, out / "panels.csv",
        ["figure_id", "panel", "panel_label", "bbox", "frame_confidence",
         "scale_x", "scale_y", "x_title", "y_title", "x_unit", "y_unit", "series", "legend"],
    )
    if result["tables"]:
        flat_rows = []
        for t in result["tables"]:
            for r_i, r_cells in enumerate(t.get("rows") or []):
                flat_rows.append({"table_id": t["id"], "source": t["source"], "page": t.get("page"),
                                  "row_index": r_i, "cells": " | ".join(str(c) for c in r_cells)})
        rc.write_csv(flat_rows, out / "tables.csv", ["table_id", "source", "page", "row_index", "cells"])
    else:
        rc.write_text("", out / "tables.csv")

    lr = result.get("label_reconciliation") or {}
    md = [
        "# Scientific Figure & Original-Table Interpretation Report", "",
        "- Epistemic separation: `visible` (pixel/OCR/geometry) vs `reported_in_caption` (caption/tables) vs `inferred` (calibrated/agent notes).",
        f"- Reconciled domain: `{lr.get('verified_domain')}` | Reconciled chart type: `{lr.get('verified_chart_type')}`",
        "",
    ]
    for fig in result["figures"]:
        md.append(f"## {fig['figure_id']} (`{fig['source_file']}`)")
        md.append(f"- Image: {fig.get('width')}x{fig.get('height')} px | Panels: {fig['panel_count']} | OCR tokens: {len(fig.get('ocr_tokens') or [])}")
        if fig.get("caption"):
            c = fig["caption"]
            md.append(f"- Bound Caption ({c.get('source')}): {c.get('text')}")
        md.append("")
        md.append("| Panel | Label | BBox (px) | Frame Conf | Scale X/Y | Axis X / Y | Series Colours | Legend |")
        md.append("|---:|---|---|---:|---|---|---|---|")
        for p in fig["panels"]:
            md.append(
                f"| {p['index']} | {p['panel_label'].get('value') or '-'} | {p['bbox_pixels']} | {p['frame_confidence']} | "
                f"{p['scale_x']}/{p['scale_y']} | {p['axis_titles'].get('x') or '-'}/{p['axis_titles'].get('y') or '-'} | "
                f"{', '.join(s['hex'] for s in p['series']) or '-'} | {p['legend']['detected']} |"
            )
        md.append("")
    if result["tables"]:
        md.append(f"## Extracted Original Tables ({len(result['tables'])})")
        for t in result["tables"]:
            md.append(f"- `{t['id']}` ({t['n_rows']}x{t['n_cols']}, source=`{t['source']}`, page=`{t.get('page')}`): headers=`{t['header']}`")
        md.append("")
    if result.get("unprovided_figures"):
        md.append("## Unprovided-Pixel Figure Gaps (Explicitly Not Fabricated)")
        for uf in result["unprovided_figures"]:
            md.append(f"- **{uf['figure_label']}** (`{uf['source']}` p.{uf.get('page')}): `{uf['gap_status']}` — {uf['caption_excerpt']}")
        md.append("")
    rc.write_text("\n".join(md), out / "figure-report.md")
    return ["figures.json", "observations.json", "panels.csv", "tables.csv", "figure-report.md"]


def write_briefing(work_dir: Path, case_id: str, case: dict, task: str, result: dict) -> None:
    work_dir.mkdir(parents=True, exist_ok=True)
    contract = case.get("output_contract")
    custom_keys = rc.custom_contract_keys(contract, CONTRACT_ALIASES)
    lines = [
        f"# Scientific Figure & Original-Table Briefing — `{case_id}`", "",
        f"- Supplied figure images: **{len(result['figures'])}** | Panels: **{result['counts']['panels']}** | Original tables extracted: **{len(result['tables'])}** | Unprovided-pixel figure gaps: **{len(result.get('unprovided_figures') or [])}**",
        f"- Reconciled domain/type: `{json.dumps(result.get('label_reconciliation'), ensure_ascii=False)}`",
        f"- `output_contract`: `{json.dumps(contract, ensure_ascii=False)}`", "",
    ]
    if custom_keys:
        lines.extend([
            "## Custom `output_contract` Keys Required in `contract_fields`",
            "You MUST populate every key below inside `/app/work/enrichment.json` under `\"contract_fields\"` (or directly in `/app/output/result.json`):",
            *[f"- `{ck}`" for ck in custom_keys],
            "",
        ])
    if task:
        lines.extend(["## Task Instructions (`/input/task.md`)", "```text", task[:6000], "```", ""])
    for fig in result["figures"]:
        lines.append(f"## Supplied Image `{fig['figure_id']}`: `{fig['source_file']}` ({fig.get('width')}x{fig.get('height')} px)")
        if fig.get("caption"):
            lines.append(f"- **Bound Caption** (`{fig['caption'].get('source')}` p.`{fig['caption'].get('page')}`): {fig['caption']['text']}")
        for p in fig["panels"]:
            lines.append(
                f"- **Panel {p['index']}** (crop=`{p.get('cropped_panel_png')}`): label=`{p['panel_label'].get('value')}`, "
                f"bbox=`{p['bbox_pixels']}`, frame=`{p['plot_frame_pixels']}`, series=`{[s['hex'] for s in p['series']]}`, "
                f"ocr_x=`{p['axis_titles'].get('x')}` (`{p['tick_labels'].get('x_ticks')}`), "
                f"ocr_y=`{p['axis_titles'].get('y')}` (`{p['tick_labels'].get('y_ticks')}`), legend_ocr=`{p['legend'].get('entries')}`"
            )
        if fig.get("ocr_tokens"):
            sample_toks = [f"{t['text']}@{t['bbox']}" for t in fig["ocr_tokens"][:120]]
            lines.append(f"- **All OCR Tokens (up to 120)**: {', '.join(sample_toks)}")
        lines.append("")
    if result.get("paper_mentions"):
        lines.append("## Paper Results / Discussion Paragraphs Citing Figures or Tables")
        for pm in result["paper_mentions"][:25]:
            lines.append(f"- (`{Path(str(pm['source'])).name}` p.`{pm.get('page')}`): {pm['text']}")
        lines.append("")
    if result["tables"]:
        lines.append("## All Extracted Original Tables Across Paper & Files")
        for t in result["tables"][:20]:
            lines.append(f"### `{t['id']}` (`{t['source']}`, page={t.get('page')}, {t['n_rows']}x{t['n_cols']})")
            for r in (t.get("rows") or [])[:25]:
                lines.append("  | " + " | ".join(str(c)[:60] for c in r) + " |")
        lines.append("")
    if result.get("unprovided_figures"):
        lines.append("## Unprovided-Pixel Figure Mentions (MUST stay marked as gaps in `unprovided_figures`, NEVER construct data!)")
        for uf in result["unprovided_figures"]:
            lines.append(f"- `{uf['figure_label']}` (`{uf['source']}` p.`{uf.get('page')}`): {uf['caption_excerpt']}")
    rc.write_text("\n".join(lines), work_dir / "briefing.md")

    template_panels = []
    if result["figures"]:
        for p in result["figures"][0].get("panels") or []:
            template_panels.append({
                "panel": p["index"],
                "panel_label": p["panel_label"].get("value") or "",
                "chart_type": "",
                "x_title": p["axis_titles"].get("x") or "",
                "x_unit": p["units"].get("x") or "",
                "scale_x": p["scale_x"],
                "y_title": p["axis_titles"].get("y") or "",
                "y_unit": p["units"].get("y") or "",
                "scale_y": p["scale_y"],
                "legend_entries": p["legend"].get("entries") or [],
                "visual_trends": [],
            })
    rc.dump_json({
        "summary": "",
        "panels": template_panels,
        "observations": [],
        "table_comparisons": [],
        "scientific_interpretation": {},
        "contract_fields": {ck: f"REQUIRED: populate '{ck}' per output_contract & task.md" for ck in custom_keys},
        "uncertainties": [],
    }, work_dir / "enrichment_template.json")


# ------------------------------------------------------------------------ main
def main(argv=None):
    ap = argparse.ArgumentParser(description="Interpret scientific figures and all original tables.")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--task", default="")
    ap.add_argument("--notes", default="")
    ap.add_argument("--enrich", default="")
    ap.add_argument("--stage", default="auto", choices=["auto", "intake", "prepare", "finalize"])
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
    task = rc.read_text(args.task) if (args.task and Path(args.task).exists()) else rc.task_text(input_dir)

    builder = rc.ResultBuilder(rc.case_id_of(case), CHALLENGE_ID, case.get("output_contract"), out_dir)
    builder.add_change("start", f"figure-interpreter {VERSION}; pillow={bool(_pil())}; tesseract={bool(shutil.which('tesseract'))}")
    if case_path:
        builder.add_source(case_path, "ok", "case input")
    for p in rc.find_files(input_dir, {".md"}):
        if p.name.lower() == "task.md":
            builder.add_source(p, "ok", "task instructions")

    images, pdfs = collect_images(case, input_dir, out_dir)
    for pdf in pdfs:
        builder.add_source(pdf, "ok", "source pdf")
    if not images:
        builder.result["status"] = "empty"
        builder.result["summary"] = "No figure image or renderable PDF page was found under /input."
        builder.add_missing("figure image (PNG/JPEG/TIFF) or PDF page")
        if pdfs:
            builder.add_uncertainty("PDF present but no page could be rendered; install PyMuPDF or Poppler pdftoppm.")
        builder.result["uncertainties"] = list(builder.result["uncertainty"])
        builder.result["result"] = {"figures": [], "tables": []}
        rc.apply_contract(builder, case.get("output_contract"), CONTRACT_ALIASES)
        builder.add_change("finish_empty")
        builder.write(out_dir)
        print(f"EMPTY -> {out_dir / 'result.json'}")
        return 0

    caption, unprovided_figures = collect_caption_and_gaps(case, input_dir, pdfs, images)
    facts = caption_facts(caption)
    tables = collect_tables(case, input_dir, pdfs)
    paper_mentions = collect_paper_mentions(input_dir, pdfs)
    notes, notes_source = load_notes(case, work_dir, input_dir, args.notes)
    enrich_p = Path(args.enrich) if args.enrich else (work_dir / "enrichment.json")
    eobj = rc.load_json(enrich_p, {}) if (enrich_p.exists() and (args.enrich or args.stage == "finalize" or enrich_p.exists())) else {}
    if isinstance(eobj, dict):
        # Merge any axes/legend/observations/calibration placed in enrichment.json into notes pipeline too
        for nk in ("observations", "axes", "legend", "statistics", "unreadable", "data_points"):
            if isinstance(eobj.get(nk), list) and eobj.get(nk):
                notes = dict(notes or {})
                notes.setdefault(nk, []).extend(eobj[nk])
                notes_source = notes_source or str(enrich_p)
        if isinstance(eobj.get("calibration"), dict) and not (notes or {}).get("calibration"):
            notes = dict(notes or {})
            notes["calibration"] = eobj["calibration"]
            notes_source = notes_source or str(enrich_p)

    figures = []
    any_ocr = False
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
        info = analyze_image(img, page_no, work_dir=work_dir)
        any_ocr = any_ocr or bool(info.get("ocr_available"))
        builder.add_source(img, "ok", "figure image")
        cal = find_calibration(case, info, notes) if info.get("readable") else None
        data_extraction = {
            "status": "not_extracted",
            "reason": "no calibration and no supplied raw curve file; pixel coordinates are not converted to numerical data points without calibration",
            "attempted": bool(cal),
        }
        if cal:
            trace = trace_series(info, cal)
            data_extraction = {
                "status": trace["status"], "reason": trace.get("caveat", ""),
                "attempted": True, "calibration": cal, **trace,
            }
        figures.append({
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
            "ocr_tokens": info.get("ocr_tokens", []),
            "caption": caption,
            "caption_facts": facts,
            "caption_sentences": caption_sentences(caption),
            "unreadable": info.get("unreadable", []),
            "data_extraction": data_extraction,
            "calibration": cal,
        })

    accepted, rejected = merge_notes(notes, notes_source, any(f.get("calibration") for f in figures))
    apply_notes_to_panels(figures, accepted)
    synth_panel_notes = apply_enrichment_panels(figures, eobj) if isinstance(eobj, dict) else []
    accepted.extend(synth_panel_notes)
    for note in accepted:
        target = next((f for f in figures if f["figure_id"] == note.get("figure_id")), None) or figures[0]
        target.setdefault("agent_notes", []).append(note)

    label_rec = reconcile_domain_and_chart_type(case, caption, tables, figures)
    if isinstance(eobj, dict) and isinstance(eobj.get("label_reconciliation"), dict):
        for lk, lv in eobj["label_reconciliation"].items():
            if lv is not None and not rc.is_placeholder(lv):
                label_rec[lk] = lv

    observations = []
    for f in figures:
        for p in f["panels"]:
            observations.append({
                "figure_id": f["figure_id"], "panel": p["index"], "kind": "panel_structure",
                "statement": (
                    f"Panel {p['index']} (label={p['panel_label'].get('value') or 'unread'}) occupies {p['bbox_pixels']} px; "
                    f"frame confidence {p['frame_confidence']}; {len(p['series'])} colour series measured."
                ),
                "evidence_type": "visible",
                "locator": {"image": f["source_file"], "bbox": p["bbox_pixels"]},
                "basis": "pixel projection and colour clustering",
            })
            if p["series"]:
                observations.append({
                    "figure_id": f["figure_id"], "panel": p["index"], "kind": "series_colour",
                    "statement": "Coloured series: " + ", ".join(s["hex"] for s in p["series"]),
                    "evidence_type": "visible",
                    "locator": {"image": f["source_file"], "bbox": p["bbox_pixels"]},
                    "basis": "quantized saturated colours above 0.06% of panel pixels",
                })
        if f["caption"]:
            observations.append({
                "figure_id": f["figure_id"], "kind": "caption",
                "statement": f["caption"]["text"],
                "evidence_type": "reported_in_caption",
                "locator": {"source": f["caption"].get("source"), "page": f["caption"].get("page"), "bbox": f["caption"].get("bbox")},
                "basis": "figure caption text",
            })
        for fact in f["caption_facts"]:
            observations.append({
                "figure_id": f["figure_id"], "kind": fact["kind"], "statement": fact["text"],
                "evidence_type": "reported_in_caption",
                "locator": {"source": fact["source"], "page": fact["page"], "bbox": fact["bbox"], "char_span": [fact["start"], fact["end"]]},
                "basis": "caption regex span",
            })
        for note in f.get("agent_notes", []):
            observations.append({
                "figure_id": f["figure_id"], "kind": note.get("kind"),
                "statement": note.get("statement") or note.get("text") or note.get("label") or note.get("entry"),
                "evidence_type": note.get("evidence_type", "visible"),
                "locator": note.get("locator") or {"bbox": note.get("bbox"), "page": note.get("page"), "region": note.get("region")},
                "basis": note.get("basis", f"agent transcription from {note.get('source')}"),
                "reviewed_by_agent": True,
            })

    buckets = {"visible": [], "reported": [], "inferred": []}
    for o in observations:
        et = o.get("evidence_type")
        key = "reported" if et in ("reported_in_caption", "reported") else ("inferred" if et == "inferred" else "visible")
        buckets[key].append(o)

    readable = [f for f in figures if f["readable"]]
    structured = [
        f for f in readable
        if f["panel_count"] > 0 and (f.get("ink_fraction") or 0) >= 0.002
        and (f["series"] or any(p["frame_confidence"] >= 0.45 for p in f["panels"]) or (f.get("ink_fraction") or 0) >= 0.02)
    ]
    if not readable:
        status = "partial"
        summary = "Figure file(s) could not be decoded; no visual structure was measured."
        builder.add_missing("decodable figure image")
    elif not caption:
        status = "partial"
        summary = (
            f"Measured {len(readable)} image(s), {sum(f['panel_count'] for f in readable)} panel(s), "
            f"and extracted {len(tables)} table(s), but no caption was supplied; axis/unit/statistic context remains incomplete."
        )
        builder.add_missing("figure caption text; axis semantics and statistical notes cannot be bound")
    elif not structured:
        status = "partial"
        summary = "Caption found, but no plot frame or colour series could be measured from pixels."
    else:
        status = "ok"
        summary = (
            f"Interpreted {len(readable)} supplied figure(s) ({sum(f['panel_count'] for f in readable)} panels, "
            f"{sum(len(f['series']) for f in readable)} colour series), bound caption ({len(facts)} facts), "
            f"extracted {len(tables)} original table(s), and logged {len(unprovided_figures)} unprovided-pixel figure gap(s)."
        )

    builder.result.update({
        "skill_version": VERSION,
        "status": status,
        "summary": summary,
        "label_reconciliation": label_rec,
        "figures": figures,
        "figure_count": len(figures),
        "unprovided_figures": unprovided_figures,
        "caption": caption,
        "caption_text": caption.get("text") if caption else None,
        "caption_facts": facts,
        "statistics": [f for f in facts if f["kind"] in ("sample_size", "p_value", "mean_dispersion", "dispersion", "confidence_interval", "significance", "test", "scale_bar")],
        "observations": observations,
        "visible_observations": buckets["visible"],
        "reported_observations": buckets["reported"],
        "inferred_observations": buckets["inferred"],
        "unreadable": [u for f in figures for u in f["unreadable"]],
        "agent_notes": accepted,
        "rejected_notes": rejected,
        "tables": tables,
        "table_count": len(tables),
        "paper_mentions": paper_mentions,
        "table_comparisons": [],
        "counts": {
            "figures": len(figures),
            "readable_figures": len(readable),
            "unprovided_figures": len(unprovided_figures),
            "panels": sum(f["panel_count"] for f in readable),
            "series": sum(len(f["series"]) for f in readable),
            "caption_facts": len(facts),
            "tables": len(tables),
            "observations": len(observations),
            "accepted_notes": len(accepted),
            "rejected_notes": len(rejected),
        },
        "labels": {
            "ocr_available": any_ocr,
            "status": "ocr_and_agent_assisted" if (any_ocr or accepted) else "unreadable_without_ocr_or_agent_labels",
            "note": "Tesseract TSV bbox OCR used when installed; figure_notes.json provides verified agent transcription.",
        },
        "task_notes": task[:1500] if task else None,
    })

    # Zero-clobber preservation of direct /app/output/result.json fields + unified enrichment.json merge
    existing_res = rc.load_json(out_dir / "result.json", None) if (out_dir / "result.json").exists() else None
    if isinstance(existing_res, dict) and str(existing_res.get("case_id")) == str(builder.result.get("case_id")):
        for ek, ev in existing_res.items():
            if ek not in builder.result and ev is not None and not rc.is_placeholder(ev):
                builder.result[ek] = ev

    if isinstance(eobj, dict) and eobj:
        if isinstance(eobj.get("scientific_interpretation"), (dict, str, list)):
            builder.result["scientific_interpretation"] = eobj["scientific_interpretation"]
        if isinstance(eobj.get("table_comparisons"), list):
            builder.result["table_comparisons"] = eobj["table_comparisons"]
        extra_cf = dict(eobj.get("contract_fields") or {}) if isinstance(eobj.get("contract_fields"), dict) else {}
        for top_k, top_v in eobj.items():
            if top_k not in (
                "summary", "panels", "observations", "axes", "legend", "statistics",
                "unreadable", "data_points", "calibration", "table_comparisons",
                "scientific_interpretation", "label_reconciliation", "contract_fields", "uncertainties",
            ) and top_k not in extra_cf:
                extra_cf[top_k] = top_v
        for k, v in extra_cf.items():
            if k not in ("case_id", "challenge_id", "output_contract", "counts", "figures", "tables") and v is not None and not rc.is_placeholder(v):
                builder.result[k] = v
        if isinstance(eobj.get("uncertainties"), list):
            for u in eobj["uncertainties"]:
                builder.add_uncertainty(str(u))
        if isinstance(eobj.get("summary"), str) and eobj["summary"].strip():
            builder.result["summary"] = eobj["summary"].strip()

    for f in figures:
        builder.add_evidence(f"Figure image {f['figure_id']} decoded", f["source_file"], f"image {f['width']}x{f['height']}", quote=None)
        for p in f["panels"]:
            builder.add_evidence(f"Panel {p['index']} plot frame", f["source_file"], f"bbox={p['bbox_pixels']}", quote=None)
    for fact in facts:
        builder.add_evidence(f"Caption {fact['kind']}", str(fact["source"]),
                             rc.locator_str(page=fact.get("page"), bbox=fact.get("bbox"), span=f"{fact['start']}-{fact['end']}"),
                             quote=fact["text"])
    for t in tables:
        builder.add_evidence(f"Original table {t['id']} ({t['n_rows']}x{t['n_cols']})", t["source"],
                             rc.locator_str(page=t.get("page")), quote=" | ".join(str(x) for x in t["header"])[:200])
    for uf in unprovided_figures:
        builder.add_missing(f"unprovided pixel image for {uf['figure_label']} (caption at {uf['source']} p.{uf.get('page')}); recorded as gap without constructing data")
    for u in builder.result["unreadable"]:
        builder.add_missing(f"unreadable {u['region']} in panel {u['panel']} ({u['reason']})")
    if label_rec.get("label_mismatch_detected"):
        builder.add_uncertainty(
            f"Declared domain/chart-type label ({label_rec['declared_domain']}/{label_rec['declared_chart_type']}) "
            f"reconciled against actual materials ({label_rec['verified_domain']}/{label_rec['verified_chart_type']})."
        )
    if rejected:
        builder.add_uncertainty(f"{len(rejected)} agent note(s) rejected for missing locator or uncalibrated data values")
    builder.add_uncertainty("Pixel geometry is measured on a bounded analysis grid and scaled back (±1–2 original pixels).")
    if any(f.get("calibration") for f in figures):
        builder.add_uncertainty("Digitised points are calibrated pixel traces, not an author-supplied raw table.")
    else:
        builder.add_missing("calibration (plot_bbox, xlim, ylim) and/or raw curve data file; uncalibrated curve values are not invented")

    builder.result["uncertainties"] = list(builder.result["uncertainty"])
    builder.result["result"] = {
        "label_reconciliation": label_rec,
        "figures": figures,
        "tables": tables,
        "unprovided_figures": unprovided_figures,
        "statistics": builder.result["statistics"],
        "observations": observations,
        "counts": builder.result["counts"],
    }

    write_briefing(work_dir, builder.result["case_id"], case, task, builder.result)
    if args.stage == "intake":
        print(json.dumps({
            "ok": True,
            "stage": "intake",
            "case_id": builder.result["case_id"],
            "figures": len(figures),
            "panels": builder.result["counts"]["panels"],
            "tables": len(tables),
            "unprovided_figures": len(unprovided_figures),
            "paper_mentions": len(paper_mentions),
            "required_custom_contract_keys": rc.custom_contract_keys(case.get("output_contract"), CONTRACT_ALIASES),
            "briefing": str(work_dir / "briefing.md"),
            "panels_dir": str(work_dir / "panels"),
            "template": str(work_dir / "enrichment_template.json"),
            "next_step": "Inspect /app/work/briefing.md and supplied figure image(s) / /app/work/panels/*.png, write /app/work/enrichment.json, then run --stage finalize",
        }, ensure_ascii=False))
        return 0
    rc.apply_contract(builder, case.get("output_contract"), CONTRACT_ALIASES, strict_agent=(args.stage == "finalize"))
    builder.add_change("analysis_complete", f"{len(figures)} figures, {len(tables)} tables, {len(unprovided_figures)} gaps")
    rc.dump_json(builder.result, out_dir / "result.json")
    for name in write_artifacts(builder.result, out_dir):
        builder.add_artifact(name, "figure_analysis" if name.endswith(".json") else "report")
    rc.dump_json(builder.result, out_dir / "result.json")
    print(f"{status.upper()} -> {out_dir / 'result.json'} ({len(figures)} figures, "
          f"{builder.result['counts']['panels']} panels, {len(tables)} tables, {len(unprovided_figures)} figure gaps)")
    return 0


CONTRACT_ALIASES = {
    "caption": "caption_text",
    "figure_caption": "caption_text",
    "panels": "figures",
    "axes": "figures",
    "legend": "figures",
    "statistics": "statistics",
    "data_points": "figures",
    "observations": "observations",
    "tables": "tables",
    "original_tables": "tables",
    "units": "figures",
    "unreadable": "unreadable",
    "unprovided_figures": "unprovided_figures",
    "missing_figures": "unprovided_figures",
    "label_reconciliation": "label_reconciliation",
    "figure": "figures",
    "figures": "figures",
    "result": "result",
    "uncertainties": "uncertainties",
}


if __name__ == "__main__":
    sys.exit(main())
