#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared runtime helpers for the writing-track Skill packages.

Standard library only.  The module deliberately makes no network call, writes
nothing outside the requested output directory, and never fabricates a value:
missing data stays empty / null and is reported by the caller.

The helpers cover the concerns every package in this track shares:

* tolerant reading of ``case.json`` and of the material files (txt/md/json,
  docx via ``zipfile`` + XML, PDF only when ``pypdf`` is installed);
* discovery of documents referenced by the case or shipped next to it;
* paragraph / sentence units with stable ids and locators;
* number and citation extraction for fidelity checks;
* deterministic JSON / CSV / Markdown output;
* verbatim preservation of ``output_contract`` plus a compliance report;
* artifact and source manifests with SHA-256.
"""

from __future__ import annotations

import csv
import difflib
import hashlib
import json
import os
import re
import sys
import unicodedata
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable
from xml.etree import ElementTree as ET

SKILL_VERSION = "1.2.0"
MAX_TEXT_BYTES = 4 * 1024 * 1024
TEXT_SUFFIXES = {
    ".md", ".markdown", ".txt", ".text", ".rst", ".tex", ".bib",
    ".csv", ".tsv", ".json", ".jsonl", ".yaml", ".yml",
}
DOC_SUFFIXES = TEXT_SUFFIXES | {".docx", ".pdf"}
INSTRUCTION_HINTS = (
    "task", "instruction", "requirement", "contract", "rubric", "readme",
    "schema", "manifest", "license", "prompt", "output-format", "checklist",
)

W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


# ---------------------------------------------------------------------------
# basic IO
# ---------------------------------------------------------------------------

def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_text(path: str | Path) -> tuple[str, str]:
    """Return (text, encoding).  Never raises for a readable file."""
    raw = Path(path).read_bytes()
    if len(raw) > MAX_TEXT_BYTES:
        raw = raw[:MAX_TEXT_BYTES]
    for enc in ("utf-8-sig", "utf-8", "gb18030", "big5", "cp1252"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8/replace"


def jload(path: str | Path, default: Any = None) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def jdump(path: str | Path, obj: Any) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str) + "\n",
                   encoding="utf-8", newline="\n")
    os.replace(tmp, p)


def write_text(path: str | Path, text: str) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text if text.endswith("\n") else text + "\n",
                 encoding="utf-8", newline="\n")


def write_csv(path: str | Path, rows: Iterable[dict], fieldnames: list[str]) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: _csv_value(row.get(k)) for k in fieldnames})


def _csv_value(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return "; ".join(str(v) for v in value)
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return value


def read_docx(path: str | Path) -> dict:
    """Extract paragraphs, heading styles and highlighted runs from a .docx.

    Returns ``{"text": str, "paragraphs": [{"style","text","highlights"}]}``.
    No third-party dependency: a .docx is a zip with ``word/document.xml``.
    """
    out = {"text": "", "paragraphs": [], "error": None}
    try:
        with zipfile.ZipFile(path) as zf:
            xml = zf.read("word/document.xml")
    except Exception as exc:  # corrupt zip, missing part, permission
        out["error"] = f"{type(exc).__name__}: {exc}"
        return out
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        out["error"] = f"XML parse error: {exc}"
        return out
    paras = []
    for p in root.iter(W_NS + "p"):
        style = ""
        ppr = p.find(W_NS + "pPr")
        if ppr is not None:
            ps = ppr.find(W_NS + "pStyle")
            if ps is not None:
                style = ps.get(W_NS + "val", "") or ""
        chunks: list[str] = []
        for node in p.iter():
            if node.tag == W_NS + "t":
                chunks.append(node.text or "")
            elif node.tag == W_NS + "tab":
                chunks.append("\t")
            elif node.tag in (W_NS + "br", W_NS + "cr"):
                chunks.append("\n")
        text = "".join(chunks).strip()
        highlights = []
        for run in p.iter(W_NS + "r"):
            rpr = run.find(W_NS + "rPr")
            if rpr is None:
                continue
            hl = rpr.find(W_NS + "highlight")
            if hl is not None and (hl.get(W_NS + "val") or "none") != "none":
                rt = "".join(t.text or "" for t in run.iter(W_NS + "t")).strip()
                if rt:
                    highlights.append(rt)
        if text:
            paras.append({"style": style, "text": text, "highlights": highlights})
    lines = []
    for para in paras:
        style = para["style"].lower()
        if "heading" in style or style.startswith("title"):
            level = 1
            m = re.search(r"(\d)", style)
            if m:
                level = max(1, min(6, int(m.group(1))))
            lines.append("#" * level + " " + para["text"])
        elif "list" in style:
            lines.append("- " + para["text"])
        else:
            lines.append(para["text"])
    out["text"] = "\n\n".join(lines)
    out["paragraphs"] = paras
    return out


def read_pdf(path: str | Path) -> dict:
    """Best-effort PDF text.  Uses pypdf if present; otherwise reports honestly."""
    out = {"text": "", "pages": 0, "error": None, "engine": None}
    reader_cls = None
    try:
        from pypdf import PdfReader  # type: ignore
        reader_cls = PdfReader
        out["engine"] = "pypdf"
    except Exception:
        try:
            from PyPDF2 import PdfReader  # type: ignore
            reader_cls = PdfReader
            out["engine"] = "PyPDF2"
        except Exception:
            out["error"] = "pdf_reader_unavailable"
            return out
    try:
        reader = reader_cls(str(path))
        pages = []
        for page in reader.pages:
            pages.append(page.extract_text() or "")
        out["text"] = "\n\n".join(pages)
        out["pages"] = len(pages)
    except Exception as exc:
        out["error"] = f"{type(exc).__name__}: {exc}"
    return out


def read_document(path: str | Path) -> dict:
    """Dispatch on suffix.  Returns text plus metadata and an honest error."""
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix == ".docx":
        data = read_docx(p)
        data.update({"encoding": "docx", "pages": None})
        return data
    if suffix == ".pdf":
        data = read_pdf(p)
        data.update({"encoding": "pdf", "pages": data.get("pages")})
        return data
    try:
        text, enc = read_text(p)
        return {"text": text, "encoding": enc, "error": None,
                "paragraphs": [], "pages": None}
    except Exception as exc:
        return {"text": "", "encoding": None, "error": f"{type(exc).__name__}: {exc}",
                "paragraphs": [], "pages": None}


# ---------------------------------------------------------------------------
# documents and case discovery
# ---------------------------------------------------------------------------

@dataclass
class Doc:
    doc_id: str
    name: str
    path: str | None
    text: str
    sha256: str
    kind: str = "text"
    encoding: str | None = None
    error: str | None = None
    structured: Any = None
    paragraphs: list = field(default_factory=list)
    meta: dict = field(default_factory=dict)


def slug(text: str, fallback: str = "doc") -> str:
    text = unicodedata.normalize("NFKC", str(text or ""))
    text = re.sub(r"[^\w\u4e00-\u9fff.-]+", "-", text, flags=re.UNICODE).strip("-._")
    return text[:80] or fallback


def _is_instruction_name(name: str) -> bool:
    low = name.lower()
    return any(h in low for h in INSTRUCTION_HINTS)


def _is_package_doc(path: Path) -> bool:
    """Skip this package's own documentation during a local example run.

    Formal inputs live under /input/materials and never contain these names.
    Explicit references from case.json are still honoured.
    """
    name = path.name.lower()
    parent = path.parent.name.lower()
    if name in ("skill.md", "submission.md", "github_url.txt"):
        return True
    return parent in ("references", "examples") and name in (
        "method.md", "failure-modes.md", "output-contract.md", "expected.md", "none.md")


def _resolve(ref: str, bases: Iterable[Path]) -> Path | None:
    raw = str(ref).strip().strip('"').strip("'")
    if not raw:
        return None
    p = Path(raw)
    candidates = []
    if p.is_absolute():
        candidates.append(p)
    for base in bases:
        candidates.append(base / raw)
        # tolerate "input/..." or "materials/..." prefixes
        candidates.append(base / raw.replace("\\", "/").split("/")[-1])
    for cand in candidates:
        try:
            if cand.is_file():
                return cand.resolve()
        except OSError:
            continue
    return None


def _walk_dicts(obj: Any, depth: int = 0):
    if depth > 8:
        return
    if isinstance(obj, dict):
        yield obj
        for value in obj.values():
            yield from _walk_dicts(value, depth + 1)
    elif isinstance(obj, list):
        for item in obj[:500]:
            yield from _walk_dicts(item, depth + 1)


def _walk_keyed(obj: Any, parent_key: str = "", depth: int = 0):
    """Like _walk_dicts but yields (dict, key_of_the_container)."""
    if depth > 8:
        return
    if isinstance(obj, dict):
        yield obj, parent_key
        for key, value in obj.items():
            yield from _walk_keyed(value, key, depth + 1)
    elif isinstance(obj, list):
        for item in obj[:500]:
            yield from _walk_keyed(item, parent_key, depth + 1)


def discover_documents(case_path: str | Path, case: Any,
                       extra_roots: Iterable[str | Path] = ()) -> list[Doc]:
    """Collect material documents.

    Priority: explicit path references in ``case.json`` -> files shipped next
    to it -> inline text objects in ``case.json``.  Instruction-like files
    (task.md, *requirements*, *rubric*, ...) are excluded unless referenced.
    """
    case_path = Path(case_path)
    base = case_path.parent
    bases = [base]
    for root in extra_roots:
        if root:
            bases.append(Path(root))
    docs: list[Doc] = []
    seen_paths: set[str] = set()
    seen_hashes: set[str] = set()

    # 1. explicit references
    ref_keys = ("path", "file", "filename", "file_path", "filepath",
                "source_path", "src", "document", "attachment")
    explicit: list[Path] = []
    for node in _walk_dicts(case):
        for key in ref_keys:
            val = node.get(key)
            if isinstance(val, str) and Path(val).suffix.lower() in DOC_SUFFIXES:
                resolved = _resolve(val, bases)
                if resolved and str(resolved) not in seen_paths:
                    seen_paths.add(str(resolved))
                    explicit.append(resolved)
    explicit_set = {str(p) for p in explicit}

    # 2. files shipped in the case directory / materials directory
    scan_roots = [base]
    for candidate in (base / "materials", base / "files", base / "cases",
                      base.parent / "materials"):
        if candidate.is_dir():
            scan_roots.append(candidate)
    for root in extra_roots:
        if root and Path(root).is_dir():
            scan_roots.append(Path(root))
    files: list[Path] = []
    skip_dirs = {"output", "work", "submission", ".git", "__pycache__",
                 "node_modules", ".venv", "venv", "dist", "build"}
    for root in scan_roots:
        try:
            if root.name.lower() in skip_dirs:
                candidates = [p for p in root.iterdir() if p.is_file()]
            else:
                candidates = []
                for path in root.rglob("*"):
                    rel_parts = path.relative_to(root).parts
                    if len(rel_parts) > 4:
                        continue
                    if any(part.lower() in skip_dirs or part.startswith(".")
                           for part in rel_parts[:-1]):
                        continue
                    if path.is_file():
                        candidates.append(path)
            for path in sorted(candidates):
                if path.suffix.lower() not in DOC_SUFFIXES:
                    continue
                if path.name.lower() in ("case.json", "task.md"):
                    continue
                if str(path.resolve()) == str(case_path.resolve()):
                    continue
                if _is_instruction_name(path.name) and str(path.resolve()) not in explicit_set:
                    continue
                if _is_package_doc(path) and str(path.resolve()) not in explicit_set:
                    continue
                if str(path.resolve()) in seen_paths:
                    continue
                files.append(path.resolve())
        except OSError:
            continue
    # bound the scan
    files = files[:200]

    for path in explicit + files:
        key = str(path)
        if key in seen_paths and path not in explicit:
            continue
        seen_paths.add(key)
        data = read_document(path)
        text = data.get("text") or ""
        if not text.strip() and not data.get("error"):
            continue
        digest = sha256_bytes(text.encode("utf-8")) if text else ""
        if digest and digest in seen_hashes:
            continue
        if digest:
            seen_hashes.add(digest)
        doc_id = slug(path.stem, "material")
        existing = {d.doc_id for d in docs}
        n = 2
        while doc_id in existing:
            doc_id = f"{slug(path.stem)}-{n}"
            n += 1
        structured = jload(path) if path.suffix.lower() == ".json" else None
        docs.append(Doc(
            doc_id=doc_id, name=path.name, path=str(path), text=text,
            sha256=sha256_file(path), kind=path.suffix.lower().lstrip("."),
            encoding=data.get("encoding"), error=data.get("error"),
            structured=structured, paragraphs=data.get("paragraphs") or [],
            meta={"pages": data.get("pages")},
        ))

    # 3. inline text objects (id + one text field)
    text_keys = ("text", "content", "body", "manuscript", "draft", "source_text",
                 "raw_text", "excerpt", "quote", "passage")
    skip_inline = {"targets", "candidates", "passages", "segments", "items",
                   "proposals", "edits", "paragraphs", "sentences", "requests",
                   "turns", "routes", "decisions"}
    inline_no = 0
    for node, parent_key in _walk_keyed(case):
        if parent_key in skip_inline:
            continue
        label = node.get("id") or node.get("name") or node.get("label")
        for key in text_keys:
            val = node.get(key)
            if not isinstance(val, str) or len(val.strip()) < 2:
                continue
            # A list of candidate spans is handled by the task engine, not here.
            if isinstance(node.get("candidates"), list) or isinstance(node.get("items"), list):
                continue
            digest = sha256_bytes(val.encode("utf-8"))
            if digest in seen_hashes:
                continue
            seen_hashes.add(digest)
            inline_no += 1
            doc_id = slug(str(label) if label else f"inline-{inline_no:02d}", f"inline-{inline_no:02d}")
            existing = {d.doc_id for d in docs}
            while doc_id in existing:
                doc_id = f"{doc_id}-{inline_no}"
            docs.append(Doc(
                doc_id=doc_id, name=str(label or f"inline-{inline_no:02d}"),
                path=None, text=val, sha256=digest, kind="inline",
                meta={"field": key},
            ))
    return docs


def source_manifest(docs: Iterable[Doc], extra: Iterable[tuple[str, str, str]] = ()) -> list[dict]:
    rows = []
    for doc in docs:
        rows.append({
            "path": doc.path or f"inline:{doc.doc_id}",
            "name": doc.name,
            "sha256": doc.sha256,
            "status": "ok" if (doc.text.strip() and not doc.error) else "missing",
            "bytes": Path(doc.path).stat().st_size if doc.path and Path(doc.path).exists() else len(doc.text.encode("utf-8")),
            "note": doc.error or "",
        })
    for path, digest, status in extra:
        rows.append({"path": path, "name": Path(path).name, "sha256": digest,
                     "status": status, "bytes": None, "note": ""})
    return rows


# ---------------------------------------------------------------------------
# paragraphs and sentences
# ---------------------------------------------------------------------------

@dataclass
class Paragraph:
    pid: str
    doc_id: str
    index: int
    text: str
    style: str = "body"
    highlights: list = field(default_factory=list)


@dataclass
class Sentence:
    sid: str
    pid: str
    doc_id: str
    index: int
    text: str
    start: int
    end: int


def split_paragraphs(text: str) -> list[str]:
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n[ \t]*\n", text)
    blocks = [b.strip() for b in blocks if b and b.strip()]
    if len(blocks) <= 1:
        lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
        if len(lines) > 1:
            blocks = lines
    return blocks


def build_paragraphs(docs: Iterable[Doc]) -> list[Paragraph]:
    out: list[Paragraph] = []
    for doc in docs:
        if doc.paragraphs:
            for i, para in enumerate(doc.paragraphs, 1):
                out.append(Paragraph(
                    pid=f"{doc.doc_id}#P{i:03d}", doc_id=doc.doc_id, index=i,
                    text=para.get("text", ""),
                    style=_style_of(para.get("style", "")),
                    highlights=para.get("highlights", []) or [],
                ))
            continue
        for i, block in enumerate(split_paragraphs(doc.text), 1):
            style = "heading" if re.match(r"^#{1,6}\s", block) else "body"
            out.append(Paragraph(
                pid=f"{doc.doc_id}#P{i:03d}", doc_id=doc.doc_id, index=i,
                text=block, style=style,
            ))
    return out


def _style_of(raw: str) -> str:
    low = (raw or "").lower()
    if "heading" in low or low.startswith("title"):
        return "heading"
    if "list" in low:
        return "list"
    return "body"


_ABBREV = {
    "e.g", "i.e", "et al", "fig", "figs", "eq", "eqs", "vs", "etc", "approx",
    "no", "nos", "dr", "prof", "mr", "ms", "ref", "refs", "sec", "tab", "suppl",
    "ca", "cf", "al", "resp", "min", "max", "s.d", "s.e", "st", "jr",
}


def _is_abbrev(text: str, start: int, dot: int) -> bool:
    if dot > 0 and text[dot - 1].isdigit() and dot + 1 < len(text) and text[dot + 1].isdigit():
        return True
    word = re.findall(r"[A-Za-z.]+$", text[start:dot])
    if not word:
        return False
    token = word[0].lower().strip(".")
    return token in _ABBREV


def split_sentences(text: str) -> list[tuple[int, int, str]]:
    """Return (start, end, sentence) with offsets into ``text``."""
    text = text or ""
    spans: list[tuple[int, int, str]] = []
    start = 0
    i = 0
    closing = "”’\"')]}）】」』"
    while i < len(text):
        ch = text[i]
        if ch in ".!?。！？":
            j = i + 1
            while j < len(text) and text[j] in closing:
                j += 1
            boundary = j >= len(text) or text[j].isspace() or ord(text[j]) > 0x2E80
            if boundary:
                if ch == "." and _is_abbrev(text, start, i):
                    i += 1
                    continue
                seg = text[start:j].strip()
                if seg:
                    real_start = start + (len(text[start:j]) - len(text[start:j].lstrip()))
                    real_end = j - (len(text[start:j]) - len(text[start:j].rstrip()))
                    spans.append((real_start, real_end, seg))
                start = j
                i = j
                continue
        i += 1
    tail = text[start:].strip()
    if tail:
        real_start = start + (len(text[start:]) - len(text[start:].lstrip()))
        spans.append((real_start, len(text.rstrip()), tail))
    if not spans and text.strip():
        spans = [(0, len(text), text.strip())]
    return spans


def build_sentences(paragraphs: Iterable[Paragraph]) -> list[Sentence]:
    out = []
    for para in paragraphs:
        if para.style == "heading":
            continue
        for k, (start, end, seg) in enumerate(split_sentences(para.text), 1):
            out.append(Sentence(
                sid=f"{para.pid}S{k:02d}", pid=para.pid, doc_id=para.doc_id,
                index=k, text=seg, start=start, end=end,
            ))
    return out


def sentence_of_offset(paragraph: Paragraph, start: int) -> tuple[int, int, str]:
    for s, e, seg in split_sentences(paragraph.text):
        if s <= start <= e:
            return s, e, seg
    return 0, len(paragraph.text), paragraph.text


def is_cjk(text: str) -> bool:
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text or ""))
    latin = len(re.findall(r"[A-Za-z]", text or ""))
    return cjk > latin


def length_metrics(text: str) -> dict:
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text or ""))
    latin_words = len(re.findall(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*", text or ""))
    return {
        "characters": len(text or ""),
        "cjk_characters": cjk,
        "latin_words": latin_words,
        "words_or_cjk": latin_words + cjk,
        "paragraphs": len(split_paragraphs(text or "")),
        "sentences": len(split_sentences(text or "")),
    }


# ---------------------------------------------------------------------------
# fidelity helpers
# ---------------------------------------------------------------------------

_NUM_RE = re.compile(
    r"(?<![\w.])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:\s?[%％])?"
)
_CITE_PATTERNS = [
    re.compile(r"\[\d+(?:\s*[-,;]\s*\d+)*\]"),
    re.compile(r"\([A-Z][A-Za-z'\-]+(?:\s+et al\.)?,?\s+\d{4}[a-z]?(?:\s*[;,]\s*[A-Z][A-Za-z'\-]+(?:\s+et al\.)?,?\s+\d{4}[a-z]?)*\)"),
    re.compile(r"\\cite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{[^}]+\}"),
    re.compile(r"\\ref\{[^}]+\}"),
    re.compile(r"\b10\.\d{4,9}/[^\s,;)\]]+"),
]


def extract_numbers(text: str) -> list[str]:
    out = []
    for m in _NUM_RE.finditer(text or ""):
        token = m.group(0).replace(" ", "").replace("％", "%")
        out.append(token)
    return out


def extract_citations(text: str) -> list[str]:
    out = []
    for pat in _CITE_PATTERNS:
        out.extend(m.group(0).strip() for m in pat.finditer(text or ""))
    return sorted(out)


HEDGE_EN = [
    "may", "might", "could", "possibly", "potentially", "presumably", "arguably",
    "seemingly", "apparently", "likely", "unlikely", "perhaps", "somewhat",
    "relatively", "to some extent", "it is possible", "it seems", "suggest",
    "indicate", "tend to", "in our view", "we believe",
]
HEDGE_ZH = [
    "可能", "或许", "也许", "似乎", "大概", "在一定程度上", "相对来说",
    "有可能", "推测", "我们认为", "尚不清楚", "有待", "有望",
]
DEFENSIVE_PATTERNS = [
    (r"\b(?:it (?:is|should be) (?:important|worth) (?:to note|noting)|it must be noted|needless to say)\b", "empty_framing"),
    (r"\b(?:may|might|could)\s+(?:potentially|possibly|conceivably)\b", "double_hedge"),
    (r"\b(?:potentially|possibly)\s+(?:may|might|could)\b", "double_hedge"),
    (r"\b(?:several|many|various|other)(?:\s+[A-Za-z\-]+){0,3}\s+(?:factors|variables|confounders|mechanisms)(?:\s+[A-Za-z0-9\-]+){0,4}\s+(?:may|might|could)\s+(?:have\s+)?(?:contributed|influenced|affected|explained)\b", "unsourced_alternative"),
    (r"\b(?:cannot|can not|could not)\s+(?:be\s+)?(?:entirely\s+)?(?:rule[d]?\s+out|excluded)\b", "unsourced_alternative"),
    (r"\b(?:further|more|future)\s+(?:research|studies|work)\s+(?:is|are)\s+(?:needed|required|warranted)\b", "generic_future_work"),
    (r"\b(?:should|must)\s+be\s+(?:interpreted|read|viewed)\s+with\s+(?:caution|care)\b", "generic_caution"),
    (r"\b(?:due|owing)\s+to\s+(?:the\s+)?(?:limited|constraints? of)\s+(?:time|resources?|data|sample)\b", "resource_disclaimer"),
    (r"\b(?:in|within)\s+the\s+(?:author'?s?|our)\s+(?:view|opinion)\b", "opinion_hedge"),
    (r"\b(?:to\s+(?:some|a\s+certain)\s+extent|more\s+or\s+less|by\s+and\s+large)\b", "vague_qualifier"),
    (r"(?:可能|或许|也许|似乎)(?:可能|或许|也许)", "double_hedge_zh"),
    (r"(?:可能|或许|也许)(?:会)?(?:存在|有)(?:一些|某些|一定的)?(?:其他|别的)?(?:因素|影响|局限性)", "unsourced_alternative_zh"),
    (r"(?:可能|或许|也许)(?:会)?(?:(?:受到|受)(?:多种|其他|多种其他)(?:因素|变量|机制)(?:的)?影响|由(?:多种|其他|多种其他)(?:因素|变量|机制)(?:造成|导致|解释))", "unsourced_alternative_zh"),
    (r"(?:尚|仍)(?:不能|无法)(?:完全)?(?:排除|确定)", "unsourced_alternative_zh"),
    (r"(?:需要|有待)(?:进一步|后续)(?:的)?(?:研究|验证|探索)", "generic_future_work_zh"),
    (r"(?:需要|应当|应该|必须|应)(?:谨慎|小心)(?:解读|解释|看待)", "generic_caution_zh"),
    (r"(?:在|从)(?:一定|某种)(?:程度|意义)上", "vague_qualifier_zh"),
    (r"(?:值得|应当|必须)(?:指出|注意|强调)(?:的是)?", "empty_framing_zh"),
]
DEFENSIVE_RE = [(re.compile(p, re.IGNORECASE), cat) for p, cat in DEFENSIVE_PATTERNS]


def count_hedges(text: str) -> int:
    low = (text or "").lower()
    n = 0
    for term in HEDGE_EN:
        n += len(re.findall(r"\b" + re.escape(term) + r"\b", low))
    for term in HEDGE_ZH:
        n += (text or "").count(term)
    return n


def find_defensive_spans(text: str) -> list[dict]:
    out = []
    for regex, category in DEFENSIVE_RE:
        for m in regex.finditer(text or ""):
            out.append({"start": m.start(), "end": m.end(),
                        "text": m.group(0), "category": category})
    out.sort(key=lambda x: (x["start"], x["end"]))
    # drop nested duplicates
    filtered = []
    for span in out:
        if filtered and span["start"] >= filtered[-1]["start"] and span["end"] <= filtered[-1]["end"]:
            continue
        filtered.append(span)
    return filtered


# ---------------------------------------------------------------------------
# text utilities
# ---------------------------------------------------------------------------

def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def norm_key(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "").casefold()
    text = re.sub(r"[\s\-_/·.。,，;；:：()（）\[\]【】\"'“”‘’]+", "", text)
    return text


def strip_markdown(text: str) -> str:
    text = re.sub(r"^#{1,6}\s+", "", text or "", flags=re.MULTILINE)
    text = re.sub(r"(\*\*|__|\*|_|`)", "", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    return text


def unified_diff(before: str, after: str, fromfile: str = "before", tofile: str = "after") -> str:
    a = (before or "").replace("\r\n", "\n").replace("\r", "\n").splitlines(keepends=True)
    b = (after or "").replace("\r\n", "\n").replace("\r", "\n").splitlines(keepends=True)
    diff = difflib.unified_diff(a, b, fromfile=fromfile, tofile=tofile, lineterm="")
    return "\n".join(diff) + ("\n" if diff else "")


def similarity(a: str, b: str) -> float:
    return round(difflib.SequenceMatcher(None, a or "", b or "").ratio(), 4)


def markdown_table(headers: list[str], rows: list[list[Any]]) -> str:
    def cell(v: Any) -> str:
        s = "" if v is None else str(v)
        return s.replace("|", "\\|").replace("\n", " ")

    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join(["---"] * len(headers)) + "|"]
    for row in rows:
        out.append("| " + " | ".join(cell(v) for v in row) + " |")
    return "\n".join(out)


def truncate(text: str, n: int = 220) -> str:
    text = norm_ws(text)
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


# ---------------------------------------------------------------------------
# contract preservation
# ---------------------------------------------------------------------------

ALIASES = {
    "result": "main_result",
    "text": "manuscript",
    "final_text": "manuscript",
    "revised_text": "revised_manuscript",
    "revised_manuscript": "revised_manuscript",
    "manuscript": "manuscript",
    "draft": "manuscript",
    "evidence": "evidence_log",
    "evidence_log": "evidence_log",
    "uncertainties": "uncertainty",
    "uncertainty": "uncertainty",
    "missing": "missing",
    "missing_items": "missing",
    "sources": "sources",
    "artifacts": "artifacts",
    "summary": "summary",
    "status": "status",
    "case_id": "case_id",
    "notes": "notes",
    "terms": "terms",
    "term_table": "terms",
    "pending": "pending",
    "changes": "changes",
    "decisions": "decisions",
    "routes": "routes",
    "routing": "routes",
    "claim_ledger": "claim_ledger",
    "feature_ledger": "feature_ledger",
    "diff": "diff_text",
    "compile_report": "compile_report",
    "validation": "validation",
    "run_log": "run_log",
}


_CONTRACT_META = ("required_fields", "fields", "required", "properties", "keys")


def _spec_from_entry(entry: Any, default_required: bool = True) -> dict | None:
    """Normalize one contract field entry into name/type/required."""
    if isinstance(entry, str):
        return {"name": entry, "type": "any", "required": default_required}
    if isinstance(entry, dict):
        name = entry.get("name") or entry.get("field") or entry.get("key") or entry.get("id")
        if name is None:
            return None
        return {
            "name": str(name),
            "type": str(entry.get("type") or entry.get("expected_type") or "any"),
            "required": bool(entry.get("required", default_required)),
        }
    return None


def contract_field_specs(contract: Any) -> list[dict]:
    """Return ordered field specs, accepting list, mapping and object forms."""
    specs: list[dict] = []
    seen: set[str] = set()

    def add(spec: dict | None) -> None:
        if spec and spec["name"] not in seen:
            seen.add(spec["name"])
            specs.append(spec)

    if isinstance(contract, dict):
        for key in _CONTRACT_META:
            val = contract.get(key)
            if isinstance(val, list):
                for item in val:
                    add(_spec_from_entry(item))
            elif isinstance(val, dict):
                for name, spec in val.items():
                    if isinstance(spec, dict):
                        add(_spec_from_entry({"name": str(name), **spec}))
                    else:
                        add({"name": str(name),
                             "type": str(spec) if isinstance(spec, str) else "any",
                             "required": True})
            elif isinstance(val, str):
                add(_spec_from_entry(val))
        # direct keys are also contractual fields
        for key, val in contract.items():
            if key in _CONTRACT_META:
                continue
            if isinstance(val, dict):
                add(_spec_from_entry({"name": str(key), **val}))
            else:
                add({"name": str(key), "type": "any", "required": True})
    elif isinstance(contract, list):
        for item in contract:
            add(_spec_from_entry(item))
    return specs


def _contract_field_names(contract: Any) -> list[str]:
    return [spec["name"] for spec in contract_field_specs(contract)]


def _value_type_name(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def _type_matches(value: Any, expected: str) -> bool:
    if value is None:
        return True
    expected = (expected or "any").strip().lower()
    if expected in ("", "any", "*"):
        return True
    if expected in ("string", "str", "text", "markdown", "path"):
        return isinstance(value, str)
    if expected in ("array", "list"):
        return isinstance(value, list)
    if expected in ("object", "dict", "mapping"):
        return isinstance(value, dict)
    if expected in ("number", "float"):
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected in ("integer", "int"):
        return isinstance(value, int) and not isinstance(value, bool)
    if expected in ("boolean", "bool"):
        return isinstance(value, bool)
    return True


def build_contract_check(result: dict, contract: Any) -> dict:
    """Independently check every contract field's presence and type.

    The contract itself must already be copied verbatim.  Unknown keys become
    warnings because ``apply_contract`` keeps them null and lists them in
    ``contract_compliance.unmapped``; a missing key or an explicit type
    mismatch is a failure.
    """
    compliance = result.get("contract_compliance")
    compliance = compliance if isinstance(compliance, dict) else {}
    unmapped = list(compliance.get("unmapped") or [])
    null_keys = list(compliance.get("null_keys") or [])
    status = result.get("status")
    specs = contract_field_specs(contract)
    fields = []
    warnings = []
    counts = {"fields": len(specs), "ok": 0, "warn": 0, "fail": 0}
    for spec in specs:
        name = spec["name"]
        present = name in result
        value = result.get(name)
        actual_type = _value_type_name(value)
        expected_type = spec.get("type") or "any"
        type_ok = _type_matches(value, expected_type) if present else False
        if not present:
            state = "fail"
            note = "field is absent from result.json"
        elif not type_ok:
            state = "fail"
            note = f"expected {expected_type}, got {actual_type}"
        elif value is None:
            state = "warn"
            if status in ("empty", "error") or name in null_keys:
                note = "null value allowed for this status or preserved from input"
            else:
                note = "field is present but null; author must fill or confirm it"
        elif name in unmapped:
            state = "warn"
            note = "unknown contract key kept null and listed in contract_compliance.unmapped"
        else:
            state = "ok"
            note = "present and type-compatible"
        if name in unmapped and state != "fail":
            state = "warn"
            if not value:
                note = "unknown contract key kept null and listed in contract_compliance.unmapped"
        fields.append({
            "name": name,
            "expected_type": expected_type,
            "required": bool(spec.get("required", True)),
            "present": present,
            "actual_type": actual_type,
            "type_ok": type_ok,
            "status": state,
            "note": note,
        })
        counts[state] += 1
        if state != "ok":
            warnings.append(f"{name}: {note}")
    verbatim = "output_contract" in result and result.get("output_contract") == contract
    ok = bool(verbatim and counts["fail"] == 0)
    return {
        "schema": "output-contract-check/v1",
        "ok": ok,
        "verbatim_preserved": bool(verbatim),
        "contract_type": type(contract).__name__,
        "result_status": status,
        "counts": counts,
        "fields": fields,
        "unmapped": unmapped,
        "null_keys": null_keys,
        "warnings": warnings,
    }


def apply_contract(result: dict, contract: Any) -> dict:
    """Copy the contract verbatim and report which fields were filled.

    Unknown keys are set to ``null`` and listed in ``unmapped``.  Existing
    values are never overwritten.
    """
    result["output_contract"] = contract
    compliance = {"preserved": True, "filled": [], "unmapped": [], "null_keys": [],
                  "contract_type": type(contract).__name__}
    if contract is None:
        compliance.update({"preserved": True, "filled": [], "unmapped": [],
                           "note": "case.json has no output_contract"})
        result["contract_compliance"] = compliance
        return result
    names = []
    seen = set()
    for name in _contract_field_names(contract):
        if name not in seen:
            seen.add(name)
            names.append(name)
    for name in names:
        if name in result and result[name] is not None:
            compliance["filled"].append(name)
            continue
        alias = ALIASES.get(name)
        if alias and alias in result and result[alias] is not None:
            result[name] = result[alias]
            compliance["filled"].append(name)
            continue
        if name in result:
            compliance["null_keys"].append(name)
            continue
        result[name] = None
        compliance["unmapped"].append(name)
        compliance["null_keys"].append(name)
    result["contract_compliance"] = compliance
    return result


# ---------------------------------------------------------------------------
# artifacts and result shell
# ---------------------------------------------------------------------------

class Artifacts:
    def __init__(self, out_dir: str | Path):
        self.out_dir = Path(out_dir)
        self.rows: list[dict] = []

    def add(self, path: str | Path, kind: str, note: str = "") -> dict:
        p = Path(path)
        if not p.exists():
            return {}
        try:
            rel = p.resolve().relative_to(self.out_dir.resolve()).as_posix()
        except ValueError:
            rel = p.name
        row = {
            "path": str(p.resolve()),
            "relative_path": rel,
            "kind": kind,
            "sha256": sha256_file(p),
            "bytes": p.stat().st_size,
        }
        if note:
            row["note"] = note
        self.rows.append(row)
        return row


def new_result(case: dict, challenge_id: str, case_id: str,
               status: str = "ok", summary: str = "") -> dict:
    return {
        "case_id": case_id,
        "challenge_id": challenge_id,
        "skill_version": SKILL_VERSION,
        "status": status,
        "summary": summary,
        "artifacts": [],
        "evidence": [],
        "evidence_log": [],
        "uncertainty": [],
        "missing": [],
        "sources": [],
        "change_records": [],
        "validation": {"ok": True, "errors": [], "warnings": []},
        "output_contract": None,
        "contract_compliance": {},
    }


def case_identity(case: Any, fallback: str = "unknown-case") -> str:
    if not isinstance(case, dict):
        return fallback
    for key in ("case_id", "caseId", "id", "name", "case"):
        val = case.get(key)
        if isinstance(val, (str, int)) and str(val).strip():
            return str(val).strip()
    return fallback


def read_context(input_arg: str | Path | None, task_arg: str | Path | None,
                 out_arg: str | Path | None, work_arg: str | Path | None,
                 materials_arg: str | Path | None) -> dict:
    """Resolve CLI defaults used by every run.py."""
    input_path = Path(input_arg) if input_arg else Path("/input/case.json")
    if input_path.is_dir():
        input_path = input_path / "case.json"
    task_path = Path(task_arg) if task_arg else input_path.parent / "task.md"
    out_dir = Path(out_arg) if out_arg else Path("/app/output")
    work_dir = Path(work_arg) if work_arg else Path("/app/work")
    materials = Path(materials_arg) if materials_arg else None
    case = jload(input_path)
    error = None
    if case is None:
        error = f"case.json missing or unreadable: {input_path}"
        case = {}
    task_text = ""
    if task_path.exists():
        task_text, _ = read_text(task_path)
    else:
        task_path = None
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        work_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        work_dir = out_dir / "work"
        work_dir.mkdir(parents=True, exist_ok=True)
    return {
        "input_path": input_path, "task_path": task_path, "out_dir": out_dir,
        "work_dir": work_dir, "materials": materials, "case": case,
        "task_text": task_text, "error": error,
    }


def base_change(action: str, note: str = "") -> dict:
    rec = {
        "at": os.environ.get("SKILL_RUN_AT", "runtime"),
        "action": action,
        "version": SKILL_VERSION,
    }
    if note:
        rec["note"] = note
    return rec


def error_result(ctx: dict, challenge_id: str, out_dir: Path) -> dict:
    result = new_result(ctx["case"], challenge_id, case_identity(ctx["case"]),
                        status="error", summary=ctx.get("error") or "input error")
    result["missing"] = [str(ctx["input_path"])]
    result["uncertainty"] = ["No output was generated because the input could not be read."]
    result["validation"] = {"ok": False, "errors": [ctx.get("error")], "warnings": []}
    result["change_records"] = [base_change("error", ctx.get("error") or "")]
    contract = (ctx["case"] or {}).get("output_contract") if isinstance(ctx["case"], dict) else None
    apply_contract(result, contract)
    check = build_contract_check(result, contract)
    result["contract_check"] = check
    out_dir.mkdir(parents=True, exist_ok=True)
    jdump(out_dir / "contract_checklist.json", check)
    jdump(out_dir / "result.json", result)
    return result


def finalize(ctx: dict, result: dict, artifacts: Artifacts,
             artifact_paths: Iterable[tuple[str | Path, str, str]] = ()) -> dict:
    for path, kind, note in artifact_paths:
        artifacts.add(path, kind, note)
    result["artifacts"] = artifacts.rows
    result["sources"] = source_manifest(ctx.get("docs", []))
    contract = (ctx.get("case") or {}).get("output_contract") if isinstance(ctx.get("case"), dict) else None
    apply_contract(result, contract)
    _finalize_contract_check(ctx["out_dir"], result, contract, artifacts)
    jdump(ctx["out_dir"] / "result.json", result)
    return result


def _finalize_contract_check(out_dir: str | Path, result: dict, contract: Any,
                             artifacts: "Artifacts") -> None:
    """Write contract_checklist.json and keep its artifact row in sync."""
    out = Path(out_dir)
    cp = out / "contract_checklist.json"
    check = build_contract_check(result, contract)
    result["contract_check"] = check
    jdump(cp, check)
    row = artifacts.add(cp, "contract_checklist", "output_contract field self-check")
    result["artifacts"] = artifacts.rows
    final = build_contract_check(result, contract)
    if final != check:
        result["contract_check"] = final
        jdump(cp, final)
        if row:
            row["sha256"] = sha256_file(cp)
            row["bytes"] = cp.stat().st_size
        result["artifacts"] = artifacts.rows
    if not final.get("ok"):
        if result.get("status") == "ok":
            result["status"] = "partial"
            note = "output_contract self-check failed; see contract_check."
            if note not in result.setdefault("uncertainty", []):
                result["uncertainty"].append(note)
            final = build_contract_check(result, contract)
            result["contract_check"] = final
            jdump(cp, final)
            if row:
                row["sha256"] = sha256_file(cp)
                row["bytes"] = cp.stat().st_size
            result["artifacts"] = artifacts.rows


# ---------------------------------------------------------------------------
# small validation helpers shared by validate.py
# ---------------------------------------------------------------------------

ALLOWED_STATUS = {"ok", "partial", "empty", "error"}


def check_common(result: dict, case: dict) -> tuple[list[str], list[str]]:
    errors, warnings = [], []
    if not isinstance(result, dict):
        return ["result.json is not a JSON object"], warnings
    if result.get("status") not in ALLOWED_STATUS:
        errors.append(f"invalid status: {result.get('status')!r}")
    expected = case_identity(case) if isinstance(case, dict) else None
    if expected and result.get("case_id") != expected:
        errors.append(f"case_id {result.get('case_id')!r} != input {expected!r}")
    if "output_contract" not in result:
        errors.append("output_contract is missing")
    elif isinstance(case, dict) and result.get("output_contract") != case.get("output_contract"):
        errors.append("output_contract is not preserved verbatim")
    for item in result.get("artifacts", []) or []:
        path = Path(item.get("path", ""))
        if not path.exists():
            errors.append(f"artifact missing: {path}")
            continue
        digest = sha256_file(path)
        if item.get("sha256") and digest != item["sha256"]:
            errors.append(f"artifact hash mismatch: {path}")
    return errors, warnings


def require_keys(result: dict, keys: Iterable[str]) -> list[str]:
    return [f"missing required result field: {k}" for k in keys if k not in result]


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def ensure_list(value: Any) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def first_present(mapping: dict, keys: Iterable[str], default: Any = None) -> Any:
    if not isinstance(mapping, dict):
        return default
    for key in keys:
        if key in mapping and mapping[key] not in (None, "", [], {}):
            return mapping[key]
    return default


def deep_first_list(case: dict, names: Iterable[str]) -> list:
    """Find the first non-empty list under any of ``names`` at any depth."""
    names = tuple(names)
    for node in _walk_dicts(case):
        for name in names:
            val = node.get(name)
            if isinstance(val, list) and val:
                return val
    return []


def deep_first_str(case: dict, names: Iterable[str], default: str = "") -> str:
    for node in _walk_dicts(case):
        for name in names:
            val = node.get(name)
            if isinstance(val, str) and val.strip():
                return val.strip()
    return default


def find_section_text(text: str, names: Iterable[str]) -> str:
    """Return the body of the first Markdown heading matching a name."""
    lines = (text or "").splitlines()
    start = None
    level = None
    for i, line in enumerate(lines):
        m = re.match(r"^(#{1,6})\s+(.*)$", line.strip())
        if m and any(n.lower() in m.group(2).lower() for n in names):
            start = i + 1
            level = len(m.group(1))
            break
    if start is None:
        return ""
    body = []
    for line in lines[start:]:
        m = re.match(r"^(#{1,6})\s+", line.strip())
        if m and len(m.group(1)) <= level:
            break
        body.append(line)
    return "\n".join(body).strip()


def print_json(obj: Any) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2, default=str))


def cli_defaults(argv: list[str] | None = None) -> Any:
    import argparse
    parser = argparse.ArgumentParser(add_help=True)
    parser.add_argument("--input", default="/input/case.json")
    parser.add_argument("--task", default="/input/task.md")
    parser.add_argument("--out", default="/app/output")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--materials", default=None)
    parser.add_argument("--edits", default=None)
    parser.add_argument("--stage", default="auto", choices=["auto", "prepare", "finalize"])
    return parser.parse_args(argv)
