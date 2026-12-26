#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared, dependency-light helpers for the reading-track Skills.

The module is copied into every package so that each Skill is self-contained.
It provides: UTF-8 IO, hashing, sentence/paragraph splitting, optional PDF
extraction (PyMuPDF -> pypdf -> pdftotext), page rendering, reading-order
ordering for multi-column pages, contract preservation and core validation.

Third-party imports are guarded.  If no PDF backend exists the caller receives
an explicit ``method="unavailable"`` and must degrade honestly.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

VERSION = "1.0.0"
STATUSES = ("ok", "partial", "empty", "error")
TEXT_EXTS = {".txt", ".md", ".markdown", ".json", ".jsonl", ".csv", ".tsv", ".xml", ".html", ".htm", ".tex", ".yaml", ".yml"}
PDF_EXTS = {".pdf"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".bmp", ".gif"}


# --------------------------------------------------------------------------- IO
def read_text(path) -> str:
    p = Path(path)
    for enc in ("utf-8-sig", "utf-16", "gb18030", "latin-1"):
        try:
            return p.read_text(encoding=enc)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return p.read_bytes().decode("utf-8", errors="replace")


def load_json(path, default=None):
    p = Path(path)
    if not p.exists():
        return default
    try:
        return json.loads(read_text(p))
    except Exception:
        return default


def dump_json(obj, path, indent=2) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=indent, sort_keys=False), encoding="utf-8")
    return p


def write_text(text: str, path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def write_csv(rows, path, fieldnames=None) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    rows = list(rows or [])
    if fieldnames is None:
        fieldnames = []
        for row in rows:
            for k in row:
                if k not in fieldnames:
                    fieldnames.append(k)
    with open(p, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
        w.writeheader()
        for row in rows:
            w.writerow({k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v) for k, v in row.items()})
    return p


# ------------------------------------------------------------------ text utils
def clean(text: str) -> str:
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\u00ad", "").replace("\ufb01", "fi").replace("\ufb02", "fl")
    text = text.replace("\u00a0", " ").replace("\u2009", " ").replace("\u202f", " ")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", clean(text or "")).strip()


def dedupe_ws_join(parts) -> str:
    out = ""
    for part in parts:
        part = (part or "").strip()
        if not part:
            continue
        if out.endswith("-") and part[:1].islower():
            out = out[:-1] + part
        elif out:
            out += " " + part
        else:
            out = part
    return out


SENT_END = re.compile(r"(?<=[.!?。！？])\s+(?=[A-Z0-9\u4e00-\u9fff(\[])")


def split_sentences(text: str):
    """Return [(start, end, sentence)] with offsets into ``text``."""
    text = text or ""
    out, start = [], 0
    for m in SENT_END.finditer(text):
        seg = text[start:m.start()].strip()
        if seg:
            s = start + (len(text[start:m.start()]) - len(text[start:m.start()].lstrip()))
            out.append((s, s + len(seg), seg))
        start = m.end()
    tail = text[start:].strip()
    if tail:
        s = start + (len(text[start:]) - len(text[start:].lstrip()))
        out.append((s, s + len(tail), tail))
    return out or ([(0, len(text), text.strip())] if text.strip() else [])


def split_paragraphs(text: str):
    """Split on blank lines, keeping (start, end, text) offsets."""
    text = text or ""
    out = []
    for m in re.finditer(r"\S(?:.|\n)*?(?=\n\s*\n|\Z)", text):
        seg = m.group(0)
        lead = len(seg) - len(seg.lstrip())
        body = seg.strip()
        if body:
            out.append((m.start() + lead, m.start() + lead + len(body), body))
    return out


NUM_RE = re.compile(r"(?<![\w.])[-+\u2212]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?(?:[×x]\s*10\^?\{?[-+]?\d+\}?)?")
UNIT_RE = re.compile(r"(?:[m\u03bc\u00b5npk]?[A-Za-z]{1,4}(?:\s*[/\u00b7]\s*[A-Za-z]{1,4})?(?:\^?-?\d)?|%|\u00b0C|\u00b0)")


def numeric_tokens(text: str):
    return [m.group(0).replace("\u2212", "-").replace(" ", "") for m in NUM_RE.finditer(text or "")]


def sentence_with(text: str, needle: str, width: int = 220) -> str:
    idx = (text or "").find(needle)
    if idx < 0:
        return ""
    start = max(0, idx - width // 2)
    end = min(len(text), idx + len(needle) + width // 2)
    return text[start:end].strip()


def slug(text: str, maxlen: int = 48) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = text.encode("ascii", "ignore").decode("ascii").lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return (text[:maxlen].strip("-") or "item")


def stable_id(prefix: str, text: str) -> str:
    return f"{prefix}-{hashlib.sha1((text or '').encode('utf-8')).hexdigest()[:8]}"


def bbox_union(boxes):
    boxes = [b for b in boxes if b and len(b) == 4]
    if not boxes:
        return None
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def bbox_round(box, nd=2):
    if not box or len(box) != 4:
        return None
    return [round(float(v), nd) for v in box]


def bbox_area(box) -> float:
    if not box:
        return 0.0
    return max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])


def overlap_1d(a0, a1, b0, b1) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


# --------------------------------------------------------------------- discovery
def find_files(root, exts=None, recursive=True):
    root = Path(root)
    if not root.exists():
        return []
    out = []
    it = root.rglob("*") if recursive else root.glob("*")
    for p in it:
        if p.is_file() and (exts is None or p.suffix.lower() in exts):
            out.append(p)
    return sorted(out, key=lambda p: str(p).lower())


def find_case(input_dir):
    """Return (case dict, case_path or None). Accepts case.json / workorder."""
    root = Path(input_dir)
    for name in ("case.json", "comparison-workorder.json", "workorder.json", "task.json"):
        p = root / name
        if p.exists():
            obj = load_json(p)
            if isinstance(obj, dict):
                obj.setdefault("_case_file", str(p))
                return obj, p
    # nested case.json
    for p in find_files(root, {".json"}):
        if p.name.lower() in ("case.json", "comparison-workorder.json"):
            obj = load_json(p)
            if isinstance(obj, dict):
                obj.setdefault("_case_file", str(p))
                return obj, p
    return {}, None


def case_id_of(case) -> str:
    if not isinstance(case, dict):
        return "unknown-case"
    for key in ("case_id", "caseId", "id", "uid", "task_id"):
        if case.get(key) not in (None, ""):
            return str(case[key])
    nested = case.get("case")
    if isinstance(nested, dict):
        for key in ("case_id", "id"):
            if nested.get(key) not in (None, ""):
                return str(nested[key])
    return "unknown-case"


def task_text(input_dir) -> str:
    for name in ("task.md", "TASK.md", "instructions.md"):
        p = Path(input_dir) / name
        if p.exists():
            return read_text(p)
    return ""


# --------------------------------------------------------------------------- PDF
class PdfLine:
    __slots__ = ("text", "bbox", "spans")

    def __init__(self, text, bbox, spans):
        self.text, self.bbox, self.spans = text, bbox, spans


class PdfBlock:
    __slots__ = ("id", "kind", "text", "bbox", "page", "lines", "image_bbox")

    def __init__(self, kind, text, bbox, page, lines=None, image_bbox=None):
        self.kind, self.text, self.bbox, self.page = kind, text, bbox, page
        self.lines = lines or []
        self.image_bbox = image_bbox
        self.id = ""


class PdfPage:
    def __init__(self, number, width, height, blocks, text="", method=""):
        self.number, self.width, self.height = number, width, height
        self.blocks, self.text, self.method = blocks, text, method
        self.furniture = []

    @property
    def chars(self):
        return len(self.text or "")


class PdfDocument:
    def __init__(self, path, pages, metadata, method, errors):
        self.path, self.pages, self.metadata = path, pages, metadata
        self.method, self.errors = method, errors
        self.page_count = len(pages)

    @property
    def text(self):
        return "\n\f\n".join(p.text for p in self.pages)


def _pymupdf():
    try:
        import pymupdf  # type: ignore
        return pymupdf
    except Exception:
        try:
            import fitz  # type: ignore
            return fitz
        except Exception:
            return None


def _spans_of(line):
    spans = []
    for s in line.get("spans", []):
        spans.append({
            "text": s.get("text", ""),
            "bbox": s.get("bbox"),
            "size": round(float(s.get("size", 0)), 2),
            "font": s.get("font", ""),
            "flags": s.get("flags", 0),
        })
    return spans


def extract_pdf_pymupdf(path):
    mod = _pymupdf()
    if mod is None:
        return None
    errors = []
    try:
        doc = mod.open(str(path))
    except Exception as exc:
        return PdfDocument(str(path), [], {}, "pymupdf", [f"open failed: {exc}"])
    pages = []
    for pno, page in enumerate(doc):
        try:
            data = page.get_text("dict")
        except Exception as exc:
            errors.append(f"page {pno + 1}: {exc}")
            data = {"blocks": []}
        blocks = []
        for b in data.get("blocks", []):
            bbox = b.get("bbox") or [0, 0, 0, 0]
            if b.get("type") == 1:
                blocks.append(PdfBlock("image", "", list(bbox), pno + 1, image_bbox=list(bbox)))
                continue
            lines = []
            for line in b.get("lines", []):
                spans = _spans_of(line)
                text = "".join(s["text"] for s in spans)
                if text.strip():
                    lines.append(PdfLine(text, list(line.get("bbox") or bbox), spans))
            if not lines:
                continue
            text = "\n".join(ln.text for ln in lines)
            blocks.append(PdfBlock("text", text, list(bbox), pno + 1, lines))
        try:
            text = page.get_text("text") or ""
        except Exception:
            text = "\n".join(b.text for b in blocks)
        pages.append(PdfPage(pno + 1, float(page.rect.width), float(page.rect.height), blocks, text, "pymupdf"))
    meta = {}
    try:
        meta = {k: v for k, v in (doc.metadata or {}).items() if v}
    except Exception:
        pass
    info = {"page_count": doc.page_count, "encrypted": bool(getattr(doc, "is_encrypted", False)), "metadata": meta}
    doc.close()
    out = PdfDocument(str(path), pages, info, "pymupdf", errors)
    return out


def extract_pdf_pypdf(path):
    try:
        from pypdf import PdfReader  # type: ignore
    except Exception:
        return None
    try:
        reader = PdfReader(str(path))
    except Exception as exc:
        return PdfDocument(str(path), [], {}, "pypdf", [f"open failed: {exc}"])
    pages = []
    for i, page in enumerate(reader.pages):
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        blocks, paras = [], split_paragraphs(text)
        for j, (s, e, para) in enumerate(paras):
            blocks.append(PdfBlock("text", para, None, i + 1))
        pages.append(PdfPage(i + 1, 612.0, 792.0, blocks, text, "pypdf"))
    return PdfDocument(str(path), pages, {"page_count": len(pages)}, "pypdf", [])


def extract_pdf_pdftotext(path):
    exe = shutil.which("pdftotext")
    if not exe:
        return None
    try:
        proc = subprocess.run([exe, "-layout", "-enc", "UTF-8", str(path), "-"], capture_output=True, timeout=120)
    except Exception as exc:
        return PdfDocument(str(path), [], {}, "pdftotext", [f"pdftotext failed: {exc}"])
    if proc.returncode != 0:
        return PdfDocument(str(path), [], {}, "pdftotext", [proc.stderr.decode("utf-8", "replace")[:500]])
    text = proc.stdout.decode("utf-8", "replace")
    raw_pages = text.split("\f")
    pages = []
    for i, ptxt in enumerate(raw_pages):
        if i == len(raw_pages) - 1 and not ptxt.strip():
            continue
        blocks = [PdfBlock("text", para, None, i + 1) for _, _, para in split_paragraphs(ptxt)]
        pages.append(PdfPage(i + 1, 612.0, 792.0, blocks, ptxt, "pdftotext"))
    return PdfDocument(str(path), pages, {"page_count": len(pages)}, "pdftotext", [])


def extract_pdf(path):
    """Try PyMuPDF, then pypdf, then pdftotext. Never raises for a bad PDF."""
    p = Path(path)
    if not p.exists():
        return PdfDocument(str(path), [], {}, "missing", ["file not found"])
    for fn in (extract_pdf_pymupdf, extract_pdf_pypdf, extract_pdf_pdftotext):
        doc = fn(p)
        if doc is not None:
            if doc.pages and any(pg.chars > 0 for pg in doc.pages):
                return doc
            last = doc
            if doc.pages:
                continue
    try:
        return last  # type: ignore[possibly-undefined]
    except Exception:
        return PdfDocument(str(path), [], {}, "unavailable", ["no PDF backend available"])


def pdf_backend():
    if _pymupdf() is not None:
        return "pymupdf"
    try:
        import pypdf  # noqa: F401
        return "pypdf"
    except Exception:
        pass
    return "pdftotext" if shutil.which("pdftotext") else "unavailable"


def render_page(path, page_no, out_png, dpi=150, clip=None):
    """Render one 1-based page to PNG. Returns (ok, method, error)."""
    out = Path(out_png)
    out.parent.mkdir(parents=True, exist_ok=True)
    mod = _pymupdf()
    if mod is not None:
        try:
            doc = mod.open(str(path))
            page = doc[page_no - 1]
            mat = mod.Matrix(dpi / 72.0, dpi / 72.0)
            kwargs = {"matrix": mat}
            if clip:
                kwargs["clip"] = mod.Rect(*clip)
            pix = page.get_pixmap(**kwargs)
            pix.save(str(out))
            doc.close()
            return True, "pymupdf", ""
        except Exception as exc:
            return False, "pymupdf", str(exc)
    exe = shutil.which("pdftoppm")
    if exe:
        try:
            prefix = str(out.with_suffix(""))
            proc = subprocess.run([exe, "-f", str(page_no), "-l", str(page_no), "-r", str(dpi), "-png", str(path), prefix],
                                  capture_output=True, timeout=120)
            candidate = Path(prefix + "-" + str(page_no).zfill(2) + ".png")
            if not candidate.exists():
                candidate = Path(prefix + "-1.png")
            if candidate.exists():
                shutil.move(str(candidate), str(out))
                return True, "pdftoppm", ""
            return False, "pdftoppm", proc.stderr.decode("utf-8", "replace")[:300]
        except Exception as exc:
            return False, "pdftoppm", str(exc)
    return False, "unavailable", "no renderer"


# ----------------------------------------------------------------- ordering
def _is_full_width(block, width):
    box = block.bbox
    return bool(box) and (box[2] - box[0]) >= 0.62 * width


def _cluster_columns(blocks, width):
    """Cluster x0 values into columns using large gaps. Deterministic."""
    if not blocks:
        return []
    xs = [(b.bbox[0], i, b) for i, b in enumerate(blocks) if b.bbox]
    xs.sort(key=lambda t: (t[0], t[1]))
    if not xs:
        return [list(blocks)]
    threshold = max(18.0, 0.10 * width)
    groups = [[xs[0][2]]]
    last = xs[0][0]
    for x0, _, block in xs[1:]:
        if x0 - last > threshold:
            groups.append([block])
        else:
            groups[-1].append(block)
        last = max(last, x0)
    # A real column must contain more than one small block; merge slivers left.
    merged = []
    for g in groups:
        if merged and (len(g) == 1 and bbox_area(g[0].bbox) < 0.02 * width * width):
            merged[-1].extend(g)
        else:
            merged.append(g)
    merged.sort(key=lambda g: min((b.bbox[0] for b in g), default=0))
    return merged


def order_blocks(blocks, width, height):
    """Return blocks in reading order with a ``reading_index`` attribute.

    Full-width blocks split the page into horizontal bands; inside a band,
    columns are ordered left to right and blocks top to bottom.
    """
    blocks = [b for b in blocks if b.kind != "image"]
    if not blocks:
        return []
    without_bbox = [b for b in blocks if not b.bbox]
    blocks = [b for b in blocks if b.bbox]
    if not blocks:
        for i, b in enumerate(without_bbox):
            b.id = f"blk{i:04d}"
        return without_bbox
    blocks.sort(key=lambda b: (round(b.bbox[1], 1), round(b.bbox[0], 1)))
    bands, current = [], []
    for b in blocks:
        if _is_full_width(b, width) and current:
            bands.append(current)
            bands.append([b])
            current = []
        elif _is_full_width(b, width):
            bands.append([b])
        else:
            current.append(b)
    if current:
        bands.append(current)
    ordered = []
    for band in bands:
        if len(band) == 1 and _is_full_width(band[0], width):
            ordered.append(band[0])
            continue
        cols = _cluster_columns(band, width)
        for col in cols:
            col.sort(key=lambda b: (round(b.bbox[1], 1), round(b.bbox[0], 1)))
            ordered.extend(col)
    for i, b in enumerate(ordered):
        b.id = f"blk{i:04d}"
    return ordered


def median(values):
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return 0.0
    n = len(vals)
    return vals[n // 2] if n % 2 else 0.5 * (vals[n // 2 - 1] + vals[n // 2])


def body_font_size(pages):
    sizes = []
    for page in pages:
        for b in page.blocks:
            for ln in b.lines:
                for s in ln.spans:
                    if s.get("text", "").strip():
                        sizes.extend([s.get("size", 0)] * min(len(s["text"]), 60))
    return median(sizes) or 10.0


# ----------------------------------------------------------------------- result
REQUIRED_RESULT_KEYS = [
    "case_id", "challenge_id", "status", "output_contract", "summary", "artifacts",
    "evidence", "uncertainty", "missing", "sources", "change_records", "validation",
]


class ResultBuilder:
    def __init__(self, case_id, challenge_id, contract=None, output_dir=None):
        self.result = {
            "case_id": case_id,
            "challenge_id": challenge_id,
            "status": "ok",
            "output_contract": contract,
            "summary": "",
            "artifacts": [],
            "evidence": [],
            "uncertainty": [],
            "missing": [],
            "sources": [],
            "change_records": [],
            "validation": {"ok": None, "errors": [], "warnings": [], "note": "written by validate.py"},
            "contract_compliance": {"preserved": contract is not None, "mapped": [], "unmapped": [], "null_keys": []},
        }
        self.output_dir = Path(output_dir) if output_dir else None
        self.add_change("init", f"reading_common {VERSION}")

    def add_artifact(self, path, kind, note=""):
        p = Path(path)
        if not p.is_absolute() and self.output_dir is not None:
            p = Path(self.output_dir) / p
        if not p.exists():
            self.result["uncertainty"].append(f"artifact missing after write: {path}")
            return
        rel = str(path)
        if Path(path).is_absolute() and self.output_dir is not None:
            try:
                rel = str(Path(path).relative_to(self.output_dir))
            except ValueError:
                rel = Path(path).name
        self.result["artifacts"].append({"path": rel.replace("\\", "/"), "kind": kind,
                                         "sha256": sha256_file(p), "bytes": p.stat().st_size, "note": note})

    def add_source(self, path, status="ok", note=""):
        p = Path(path)
        entry = {"path": str(p), "sha256": sha256_file(p) if p.exists() else None,
                 "status": status if p.exists() else "missing", "bytes": p.stat().st_size if p.exists() else None}
        if note:
            entry["note"] = note
        self.result["sources"].append(entry)

    def add_evidence(self, claim, source, locator, quote=None, kind="source"):
        item = {"claim": claim, "source": source, "locator": locator, "kind": kind}
        if quote is not None:
            item["quote"] = quote
        self.result["evidence"].append(item)

    def add_uncertainty(self, msg):
        if msg and msg not in self.result["uncertainty"]:
            self.result["uncertainty"].append(msg)

    def add_missing(self, msg):
        if msg and msg not in self.result["missing"]:
            self.result["missing"].append(msg)

    def add_change(self, action, version=VERSION):
        self.result["change_records"].append({"at": _now(), "action": action, "version": version})

    def write(self, out_dir=None, extra=None):
        out_dir = Path(out_dir or self.output_dir or ".")
        out_dir.mkdir(parents=True, exist_ok=True)
        if extra:
            for k, v in extra.items():
                if k not in self.result:
                    self.result[k] = v
        dump_json(self.result, out_dir / "result.json")
        return out_dir / "result.json"


def _now():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def is_placeholder(val):
    return isinstance(val, str) and (
        val.strip().upper() in ("TODO", "TBD", "PLACEHOLDER")
        or val.strip().startswith("REQUIRED:")
    )


def extract_contract_keys(contract):
    keys = []
    if isinstance(contract, dict):
        if isinstance(contract.get("properties"), dict):
            keys.extend(str(k) for k in contract["properties"].keys())
        elif isinstance(contract.get("required_fields"), list):
            keys.extend(str(k) for k in contract["required_fields"])
        elif isinstance(contract.get("fields"), list):
            keys.extend(str(k) for k in contract["fields"])
        else:
            for k in contract:
                if k not in ("required_fields", "fields", "required", "type", "$schema"):
                    keys.append(str(k))
    elif isinstance(contract, list):
        for k in contract:
            if isinstance(k, dict) and (k.get("name") or k.get("field") or k.get("key")):
                keys.append(str(k.get("name") or k.get("field") or k.get("key")))
            else:
                keys.append(str(k))
    return list(dict.fromkeys(keys))


BUILTIN_FIGURE_KEYS = {
    "case_id", "challenge_id", "skill_version", "status", "output_contract",
    "summary", "result", "artifacts", "evidence", "uncertainty", "uncertainties",
    "missing", "sources", "change_records", "validation", "caption",
    "figure_caption", "caption_text", "caption_facts", "panels", "axes",
    "legend", "statistics", "data_points", "observations", "visible_observations",
    "reported_observations", "inferred_observations", "tables", "original_tables",
    "table_count", "table_comparisons", "paper_mentions", "units", "unreadable",
    "unprovided_figures", "missing_figures", "missing_figure_gaps",
    "label_reconciliation", "figure", "figures", "figure_count",
    "scientific_interpretation", "counts", "labels",
}


def custom_contract_keys(contract, aliases=None):
    alias_low = {str(k).lower() for k in (aliases or {}).keys()}
    return [
        k for k in extract_contract_keys(contract)
        if k.lower() not in BUILTIN_FIGURE_KEYS and k.lower() not in alias_low
    ]


def apply_contract(builder, contract, aliases=None, strict_agent=False):
    """Preserve the contract verbatim, copy aliased values, and avoid fake-stuffing custom agent keys in strict mode."""
    result = builder.result
    aliases = aliases or {}
    lower_aliases = {str(k).lower(): v for k, v in aliases.items()}
    result["output_contract"] = contract
    if contract is None:
        result["contract_compliance"] = {
            "preserved": False, "mapped": [], "unmapped": [], "null_keys": [],
            "note": "case.json had no output_contract",
        }
        return
    keys = extract_contract_keys(contract)

    mapped, unmapped, nulls = [], [], []
    for key in keys:
        if key in result and result.get(key) is not None and not is_placeholder(result.get(key)):
            mapped.append(key)
            continue
        if key in result and is_placeholder(result.get(key)):
            result.pop(key, None)
        target = aliases.get(key) or lower_aliases.get(key.lower(), key)
        if target in result and result.get(target) is not None and not is_placeholder(result.get(target)):
            result[key] = result[target]
            mapped.append(key)
            continue
        low = key.lower()
        if low in ("missing_figure_gaps", "missing_figures", "figure_gaps"):
            result[key] = {
                "unprovided_figures": result.get("unprovided_figures") or [],
                "unreadable_regions": result.get("unreadable") or [],
                "missing": result.get("missing") or [],
            }
            mapped.append(key)
            continue
        if strict_agent:
            unmapped.append(key)
            continue
        if any(w in low for w in ("panel", "subfig", "subplot")):
            result[key] = [p for f in (result.get("figures") or []) for p in (f.get("panels") or [])]
            mapped.append(key)
        elif any(w in low for w in ("axis", "axes", "scale", "unit", "tick")):
            result[key] = [
                {"figure_id": f.get("figure_id"), "panel": p.get("index"),
                 "axis_titles": p.get("axis_titles"), "units": p.get("units"),
                 "scale_x": p.get("scale_x"), "scale_y": p.get("scale_y"), "tick_labels": p.get("tick_labels")}
                for f in (result.get("figures") or []) for p in (f.get("panels") or [])
            ]
            mapped.append(key)
        elif "legend" in low or "series" in low:
            result[key] = [s for f in (result.get("figures") or []) for s in (f.get("series") or [])]
            mapped.append(key)
        elif "table" in low:
            result[key] = result.get("tables") or []
            mapped.append(key)
        elif "caption" in low:
            result[key] = result.get("caption_text") or ""
            mapped.append(key)
        elif "stat" in low:
            result[key] = result.get("statistics") or []
            mapped.append(key)
        elif any(w in low for w in ("point", "curve", "digit", "trace", "data")):
            result[key] = [f.get("data_extraction") for f in (result.get("figures") or [])]
            mapped.append(key)
        elif any(w in low for w in ("gap", "missing", "unprovided", "unread")):
            result[key] = {
                "unprovided_figures": result.get("unprovided_figures") or [],
                "unreadable_regions": result.get("unreadable") or [],
                "missing": result.get("missing") or [],
            }
            mapped.append(key)
        elif any(w in low for w in ("domain", "label", "type", "reconcil")):
            result[key] = result.get("label_reconciliation") or {}
            mapped.append(key)
        elif any(w in low for w in ("observ", "finding", "trend", "claim")):
            result[key] = result.get("observations") or []
            mapped.append(key)
        elif "evidence" in low:
            result[key] = result.get("evidence") or []
            mapped.append(key)
        elif "uncertain" in low or "limit" in low:
            result[key] = result.get("uncertainties") or result.get("uncertainty") or []
            mapped.append(key)
        elif target in result:
            nulls.append(key)
        else:
            result[key] = result.get("result") or {"summary": result.get("summary"), "counts": result.get("counts")}
            mapped.append(key)
    result["contract_compliance"] = {
        "preserved": True,
        "mapped": sorted(set(mapped)),
        "unmapped": sorted(set(unmapped)),
        "null_keys": sorted(set(nulls)),
    }


def guard_import(name):
    try:
        mod = __import__(name)
        return mod
    except Exception:
        return None


def module_version(name):
    mod = guard_import(name)
    if mod is None:
        return None
    return getattr(mod, "__version__", "present")


# ------------------------------------------------------------------- validation
def check_core(result, case, out_dir, challenge_id):
    """Checks shared by every package validator. Returns (errors, warnings)."""
    errors, warnings = [], []
    if not isinstance(result, dict):
        return ["result.json is not a JSON object"], []
    for key in REQUIRED_RESULT_KEYS:
        if key not in result:
            errors.append(f"missing required key: {key}")
    if result.get("status") not in STATUSES:
        errors.append(f"invalid status: {result.get('status')}")
    if str(result.get("case_id")) != str(case_id_of(case)):
        errors.append(f"case_id mismatch: {result.get('case_id')} != {case_id_of(case)}")
    if result.get("challenge_id") != challenge_id:
        warnings.append(f"challenge_id {result.get('challenge_id')} != package {challenge_id}")
    out_dir = Path(out_dir)
    for art in result.get("artifacts") or []:
        rel = art.get("path")
        p = Path(rel)
        if not p.is_absolute():
            p = out_dir / p
        if not p.exists():
            errors.append(f"artifact missing: {rel}")
        elif art.get("sha256") and sha256_file(p) != art.get("sha256"):
            errors.append(f"artifact hash mismatch: {rel}")
    for src in result.get("sources") or []:
        p = Path(str(src.get("path")))
        if src.get("status") == "missing":
            continue
        if not p.exists():
            errors.append(f"source missing but marked {src.get('status')}: {p}")
        elif src.get("sha256") and sha256_file(p) != src.get("sha256"):
            errors.append(f"source hash mismatch: {p}")
    contract = case.get("output_contract") if isinstance(case, dict) else None
    if contract is not None and result.get("output_contract") != contract:
        errors.append("output_contract was not preserved verbatim")
    if not result.get("summary"):
        warnings.append("summary is empty")
    for key in ("uncertainty", "missing", "evidence", "sources", "change_records"):
        if not isinstance(result.get(key), list):
            errors.append(f"{key} is not a list")
    return errors, warnings


def contract_report(result):
    return result.get("contract_compliance") or {}


def locator_str(**kwargs):
    parts = []
    for key in ("page", "section", "paragraph", "table", "figure", "equation", "span", "paragraph_id", "bbox"):
        v = kwargs.get(key)
        if v not in (None, "", []):
            if key == "bbox" and isinstance(v, (list, tuple)):
                v = "[" + ",".join(f"{float(x):.1f}" for x in v) + "]"
            parts.append(f"{key}={v}")
    return "; ".join(parts)


def excerpt(text, start, end, pad=60):
    text = text or ""
    return text[max(0, start - pad): min(len(text), end + pad)].strip()


def ensure_utf8_stdout():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def jaccard(a, b):
    sa, sb = set(re.findall(r"[a-z0-9]+", (a or "").lower())), set(re.findall(r"[a-z0-9]+", (b or "").lower()))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def safe_rel(path, root):
    try:
        return str(Path(path).resolve().relative_to(Path(root).resolve())).replace("\\", "/")
    except Exception:
        return Path(path).name
