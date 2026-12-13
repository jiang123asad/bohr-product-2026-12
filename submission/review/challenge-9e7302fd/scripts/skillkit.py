#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared deterministic helpers for this Skill package.

Standard library only.  The helpers never invent data: text is read from the
supplied files, every locator points into a real block, and missing values stay
``null``.
"""

from __future__ import annotations

import copy
import csv
import hashlib
import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

VERSION = "1.1.0"
MAX_READ = 4 * 1024 * 1024

TEXT_EXTS = {
    ".md", ".txt", ".csv", ".tsv", ".json", ".jsonl", ".yaml", ".yml",
    ".tex", ".html", ".htm", ".xml", ".rst", ".py", ".bib", ".ris",
}
BINARY_EXTS = {".pdf", ".docx", ".pptx", ".xlsx", ".png", ".jpg", ".jpeg",
               ".tif", ".tiff", ".zip", ".gz", ".bin"}

SECTION_NAMES = {
    "abstract", "summary", "introduction", "background", "related work",
    "methods", "method", "materials and methods", "methodology", "study design",
    "results", "findings", "discussion", "conclusion", "conclusions",
    "limitations", "references", "acknowledgements", "acknowledgments",
    "supplementary", "appendix", "data availability", "funding",
    "conflict of interest", "author contributions",
}


# --------------------------------------------------------------------------
# Hashing and IO
# --------------------------------------------------------------------------
def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def normalize_newlines(text: str) -> str:
    return (text or "").replace("\r\n", "\n").replace("\r", "\n")


def sha256_text(text: str) -> str:
    """Stable normalised hash for text: newlines, trailing spaces, final NL."""
    norm = "\n".join(line.rstrip() for line in normalize_newlines(text).split("\n"))
    return sha256_bytes((norm.strip() + "\n").encode("utf-8"))


def read_text(path: Path):
    """Return (text, encoding, error).  Never raises for a readable file."""
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return "", None, f"cannot read: {exc}"
    if len(raw) > MAX_READ:
        raw = raw[:MAX_READ]
    for enc in ("utf-8-sig", "utf-8", "gb18030", "cp1252"):
        try:
            return normalize_newlines(raw.decode(enc)), enc, None
        except UnicodeDecodeError:
            continue
    return normalize_newlines(raw.decode("latin-1", errors="replace")), "latin-1", \
        "decoded with latin-1 fallback; characters may be wrong"


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
                    encoding="utf-8", newline="\n")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.rstrip("\n") + "\n", encoding="utf-8", newline="\n")


def write_csv(path: Path, rows, columns) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({c: _csv_cell(row.get(c)) for c in columns})


def _csv_cell(value):
    if isinstance(value, (list, tuple)):
        return "; ".join(str(v) for v in value)
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    if value is None:
        return ""
    return value


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def load_case(path: Path):
    """Load case.json.  Returns (case, error)."""
    if not path.exists():
        return {}, f"case file not found: {path}"
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except UnicodeDecodeError as exc:
        return {}, f"case file is not UTF-8: {exc}"
    except json.JSONDecodeError as exc:
        return {}, f"case file is not valid JSON: {exc}"
    if not isinstance(data, dict):
        return {}, "case.json root is not an object"
    return data, None


def get_case_id(case: dict, fallback: str = "unknown") -> str:
    for key in ("case_id", "caseId", "id", "case"):
        value = case.get(key)
        if isinstance(value, (str, int)) and str(value).strip():
            return str(value)
    meta = case.get("meta")
    if isinstance(meta, dict):
        for key in ("case_id", "id"):
            if meta.get(key):
                return str(meta[key])
    return fallback


def get_contract(case: dict):
    for key in ("output_contract", "outputContract", "contract"):
        if key in case:
            return case[key]
    return None


def first_value(record: dict, keys, default=None):
    for key in keys:
        if isinstance(record, dict) and key in record and record[key] not in (None, ""):
            return record[key]
    return default


def as_records(case: dict, container_keys, nested_keys=()) -> list:
    """Collect records from common container shapes without inventing any."""
    for key in container_keys:
        value = case.get(key)
        if isinstance(value, list):
            return [r for r in value if isinstance(r, dict)]
        if isinstance(value, dict):
            out = []
            for rid, rec in value.items():
                if isinstance(rec, dict):
                    item = dict(rec)
                    item.setdefault("id", str(rid))
                    out.append(item)
                elif isinstance(rec, str):
                    out.append({"id": str(rid), "text": rec})
            return out
    for key in nested_keys:
        value = case.get(key)
        if isinstance(value, list):
            out = []
            for group in value:
                if isinstance(group, dict):
                    inner = group.get("records") or group.get("papers") or group.get("items")
                    if isinstance(inner, list):
                        out.extend(r for r in inner if isinstance(r, dict))
            if out:
                return out
    return []


# --------------------------------------------------------------------------
# Text utilities
# --------------------------------------------------------------------------
def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def norm_key(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "").lower()
    return re.sub(r"\s+", " ", text).strip()


def slugify(text: str, maxlen: int = 80, ascii_only: bool = False) -> str:
    text = unicodedata.normalize("NFKC", text or "")
    text = re.sub(r"[\s/\\:*?\"<>|]+", "-", text)
    if ascii_only:
        text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff._-]+", "-", text)
    text = re.sub(r"-{2,}", "-", text).strip("-._")
    return (text[:maxlen].rstrip("-._") or "untitled")


STOPWORDS = set("""
a an the and or of for to in on with without by from as at is are was were be been
being this that these those it its their our we you they he she them his her not no
do does did can could may might should would will shall than then there here which who
whom whose what when where why how all any both each few more most other some such
only own same so too very just about into over under between among during before after
above below up down out off again further once also however therefore thus while whereas
study studies paper papers article articles result results method methods approach
using used use based analysis data show shows showed found find findings suggest suggests
compared comparison versus vs group groups patient patients case cases effect effects
new novel high low increase decrease significant significantly associated association
research question review systematic literature search candidate candidates record records
""".split())


def tokenize(text: str) -> list:
    """Latin words plus CJK character bigrams; lowercase, stopwords removed."""
    text = norm_key(text)
    latin = re.findall(r"[a-z][a-z0-9\-]{1,}", text)
    cjk_runs = re.findall(r"[\u4e00-\u9fff]+", text)
    tokens = [t for t in latin if t not in STOPWORDS and len(t) > 1]
    for run in cjk_runs:
        if len(run) == 1:
            tokens.append(run)
        else:
            tokens.extend(run[i:i + 2] for i in range(len(run) - 1))
    return tokens


def jaccard(a, b) -> float:
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def overlap_coefficient(query_terms, text_terms) -> float:
    """Fraction of query terms present in the text (0..1)."""
    q = set(query_terms)
    if not q:
        return 0.0
    return len(q & set(text_terms)) / len(q)


def sentence_split(text: str) -> list:
    """Split into sentences, keeping offsets.  Handles CJK punctuation."""
    text = text or ""
    out = []
    start = 0
    for match in re.finditer(r"(?<=[.!?。！？])(?:[\"'”’)\]]*)\s+|(?<=[。！？])(?=[^\s])", text):
        end = match.start()
        piece = text[start:match.end()].strip()
        if piece:
            out.append((start, match.end(), piece))
        start = match.end()
    tail = text[start:].strip()
    if tail:
        out.append((start, len(text), tail))
    return out or ([(0, len(text), text.strip())] if text.strip() else [])


PAGE_PATTERNS = [
    re.compile(r"^\s*\[\[?page\s*[:#]?\s*(\d+)\]\]?\s*$", re.I),
    re.compile(r"^\s*---+\s*page\s*[:#]?\s*(\d+)\s*---+\s*$", re.I),
    re.compile(r"^\s*<!--\s*page\s*[:#]?\s*(\d+)\s*-->\s*$", re.I),
    re.compile(r"^\s*\{\{page\s*[:#]?\s*(\d+)\}\}\s*$", re.I),
]


def _is_heading(line: str):
    stripped = line.strip()
    if not stripped:
        return None
    m = re.match(r"^(#{1,6})\s+(.+?)\s*#*$", stripped)
    if m:
        return m.group(2).strip()
    m = re.match(r"^(?:\d+(?:\.\d+)*)[.)]?\s+([A-Z][A-Za-z][A-Za-z &/\-]{2,60})$", stripped)
    if m:
        return m.group(1).strip()
    low = norm_key(stripped).rstrip(":.")
    if low in SECTION_NAMES and len(stripped) < 60:
        return stripped.rstrip(":.")
    if stripped.isupper() and 3 <= len(stripped) <= 50 and re.search(r"[A-Z]", stripped):
        if low in SECTION_NAMES:
            return stripped.title()
    return None


def segment_document(text: str, doc_id: str, title: str = "") -> list:
    """Split a document into sentences with page/section/paragraph locators.

    Every block is a real substring of the input (whitespace-normalised only
    inside ``text``).  ``start``/``end`` are offsets into the original text.
    """
    text = normalize_newlines(text)
    blocks = []
    page = 1
    section = title or "body"
    paragraph = 0
    offset = 0
    para_lines = []

    def flush_para(para_text, start, end):
        nonlocal paragraph
        paragraph += 1
        for s_idx, (s_start, s_end, sent) in enumerate(sentence_split(para_text), start=1):
            clean = norm_ws(sent)
            if not clean:
                continue
            blocks.append({
                "doc_id": doc_id,
                "page": page,
                "section": section,
                "paragraph": paragraph,
                "sentence": s_idx,
                "text": clean,
                "start": start + s_start,
                "end": start + s_end,
                "locator": f"{doc_id}#p{page}/§{slugify(section, 40)}/¶{paragraph}/s{s_idx}",
            })

    for line in text.split("\n"):
        line_start = offset
        offset += len(line) + 1
        page_match = None
        for pat in PAGE_PATTERNS:
            page_match = pat.match(line)
            if page_match:
                break
        if page_match:
            if para_lines:
                joined = "\n".join(p[0] for p in para_lines)
                flush_para(joined, para_lines[0][1], para_lines[-1][1] + len(para_lines[-1][0]))
                para_lines = []
            page = int(page_match.group(1))
            paragraph = 0
            continue
        if "\f" in line:
            parts = line.split("\f")
            for i, part in enumerate(parts):
                if i > 0:
                    if para_lines:
                        joined = "\n".join(p[0] for p in para_lines)
                        flush_para(joined, para_lines[0][1], para_lines[-1][1] + len(para_lines[-1][0]))
                        para_lines = []
                    page += 1
                    paragraph = 0
                if part.strip():
                    para_lines.append((part, line_start, line_start))
            continue
        heading = _is_heading(line)
        if heading:
            if para_lines:
                joined = "\n".join(p[0] for p in para_lines)
                flush_para(joined, para_lines[0][1], para_lines[-1][1] + len(para_lines[-1][0]))
                para_lines = []
            section = heading
            paragraph = 0
            continue
        if not line.strip():
            if para_lines:
                joined = "\n".join(p[0] for p in para_lines)
                flush_para(joined, para_lines[0][1], para_lines[-1][1] + len(para_lines[-1][0]))
                para_lines = []
            continue
        para_lines.append((line, line_start, line_start))

    if para_lines:
        joined = "\n".join(p[0] for p in para_lines)
        flush_para(joined, para_lines[0][1], para_lines[-1][1] + len(para_lines[-1][0]))
    return blocks


def locate_quote(blocks: list, quote: str, doc_id: str = None):
    """Return (locator, block) when the quote is a verbatim sentence run."""
    target = norm_ws(quote)
    if not target:
        return None, None
    for i, block in enumerate(blocks):
        if doc_id and block["doc_id"] != doc_id:
            continue
        if target == block["text"] or target in block["text"]:
            return block["locator"], block
    # Try spanning consecutive blocks in the same paragraph.
    for i in range(len(blocks) - 1):
        if doc_id and blocks[i]["doc_id"] != doc_id:
            continue
        joined = blocks[i]["text"]
        for j in range(i + 1, min(i + 4, len(blocks))):
            if blocks[j]["doc_id"] != blocks[i]["doc_id"]:
                break
            joined = joined + " " + blocks[j]["text"]
            if target in joined:
                return blocks[i]["locator"], blocks[i]
    return None, None


def quote_in_text(text: str, quote: str) -> bool:
    return norm_ws(quote) in norm_ws(text)


P_VALUE_RX = re.compile(
    r"\bp\s*(<=|>=|≤|≥|=|<|>)\s*"
    r"(-?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?)",
    re.I,
)


def p_value_strings(text: str) -> list:
    """Return reported p-values with their original comparison operators."""
    return [match.group(1) + match.group(2)
            for match in P_VALUE_RX.finditer(text or "")]


def count_words(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9\u4e00-\u9fff]+", text or ""))


def md_table(rows, columns, headers=None) -> str:
    headers = headers or columns
    def cell(v):
        if isinstance(v, (list, tuple)):
            v = "; ".join(str(x) for x in v)
        if isinstance(v, dict):
            v = json.dumps(v, ensure_ascii=False, sort_keys=True)
        return str("" if v is None else v).replace("|", "\\|").replace("\n", " ")
    lines = ["| " + " | ".join(cell(h) for h in headers) + " |",
             "|" + "|".join("---" for _ in headers) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(cell(row.get(c)) for c in columns) + " |")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# File discovery and extraction
# --------------------------------------------------------------------------
def discover_input_files(input_dir: Path, exclude_names=("case.json", "task.md")) -> list:
    """Recursively list regular, non-hidden files in /input (no symlinks)."""
    files = []
    if not input_dir.exists():
        return files
    for root, dirs, names in os.walk(input_dir):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and
                         not os.path.islink(os.path.join(root, d)))
        for name in sorted(names):
            if name.startswith(".") or name in exclude_names:
                continue
            path = Path(root) / name
            if path.is_symlink() or not path.is_file():
                continue
            files.append(path)
    return files


def relative_posix(path: Path, base: Path) -> str:
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except (ValueError, OSError):
        return path.name


def extract_text(path: Path):
    """Return dict(text, method, error, pages, kind).  PDF is optional."""
    suffix = path.suffix.lower()
    if suffix in TEXT_EXTS or suffix == "":
        text, enc, err = read_text(path)
        method = f"text/{enc}" if enc else "text"
        if suffix == ".json":
            try:
                obj = json.loads(text)
                if isinstance(obj, dict) and isinstance(obj.get("text"), str):
                    text = obj["text"]
                    method = "json.text"
            except json.JSONDecodeError:
                pass
        return {"text": text, "method": method, "error": err,
                "pages": len(re.split(r"\f|\[\[page", text, flags=re.I)),
                "kind": "text"}
    if suffix == ".pdf":
        try:
            import pypdf  # type: ignore
            reader = pypdf.PdfReader(str(path))
            pages = []
            for page in reader.pages:
                pages.append(page.extract_text() or "")
            text = "\n\f\n".join(pages)
            return {"text": normalize_newlines(text), "method": "pypdf",
                    "error": None if text.strip() else "no text layer extracted",
                    "pages": len(pages), "kind": "pdf"}
        except ImportError:
            return {"text": "", "method": "unavailable", "error":
                    "PDF text extraction requires optional pypdf; not installed",
                    "pages": None, "kind": "pdf"}
        except Exception as exc:  # noqa: BLE001 - report, never crash
            return {"text": "", "method": "pypdf", "error": f"PDF parse failed: {exc}",
                    "pages": None, "kind": "pdf"}
    if suffix == ".docx":
        try:
            import zipfile
            with zipfile.ZipFile(path) as zf:
                xml = zf.read("word/document.xml").decode("utf-8", "replace")
            text = re.sub(r"<w:p[ >]", "\n<w:p ", xml)
            text = re.sub(r"<[^>]+>", "", text)
            return {"text": normalize_newlines(text), "method": "docx-xml",
                    "error": None, "pages": None, "kind": "docx"}
        except Exception as exc:  # noqa: BLE001
            return {"text": "", "method": "docx-xml", "error": f"DOCX parse failed: {exc}",
                    "pages": None, "kind": "docx"}
    return {"text": "", "method": "unsupported", "error":
            f"unsupported binary type {suffix}; hash recorded, text not extracted",
            "pages": None, "kind": "binary"}


def source_entry(path: Path, base: Path, status: str = "ok") -> dict:
    digest = None
    try:
        digest = sha256_file(path)
    except OSError:
        status = "missing"
    return {"path": relative_posix(path, base), "sha256": digest, "status": status}


def load_manuscript(case: dict, input_dir: Path) -> dict:
    """Load and segment a manuscript once for both review and validation.

    ``segment_document`` already returns sentence-level blocks.  The review
    units are those exact blocks, not a second split of their normalised text;
    consequently s1/s2 identifiers and quotes resolve identically everywhere.
    """
    manuscript = (case.get("manuscript") or case.get("paper") or
                  case.get("document") or {})
    text = ""
    path = None
    title = ""
    not_checked = []
    if isinstance(manuscript, dict):
        title = str(first_value(manuscript, ("title", "paper_title")) or "")
        text = str(first_value(
            manuscript, ("text", "fulltext", "full_text", "body", "content")) or "")
        sections = manuscript.get("sections")
        if not text and isinstance(sections, dict):
            text = "\n\n".join(f"# {key}\n{value}" for key, value in sections.items())
        elif not text and isinstance(sections, list):
            text = "\n\n".join(
                f"# {section.get('title') or section.get('heading') or ''}\n"
                f"{section.get('text') or ''}"
                if isinstance(section, dict) else str(section) for section in sections)
        path = manuscript.get("path") or manuscript.get("file")
    else:
        text = str(manuscript or "")

    if path:
        declared_path = str(path)
        candidate = Path(declared_path)
        if not candidate.is_absolute():
            candidate = input_dir / declared_path.replace("\\", "/")
        source_path = relative_posix(candidate, input_dir)
        path = source_path
        if not candidate.is_file():
            not_checked.append({"path": source_path, "status": "not_checked",
                                "reason": "file not found"})
        else:
            info = extract_text(candidate)
            if info.get("text"):
                text = info["text"]
            else:
                reason = info.get("error") or "no reviewable text extracted"
                not_checked.append({"path": source_path, "status": "not_checked",
                                    "reason": reason})

    blocks = segment_document(text, "manuscript", title) if text else []
    units = [dict(block) for block in blocks]
    return {"title": title, "text": text, "path": path, "blocks": blocks,
            "units": units, "not_checked": not_checked}


# --------------------------------------------------------------------------
# Result skeleton and contract handling
# --------------------------------------------------------------------------
def result_skeleton(case_id: str, challenge_id: str, contract) -> dict:
    return {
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
        "validation": {"ok": True, "errors": []},
    }


def contract_keys(contract) -> list:
    if isinstance(contract, dict):
        return list(contract.keys())
    if isinstance(contract, list):
        return [str(x) for x in contract]
    return []


DEFAULT_CONTRACT_ALIASES = {
    "report": "issues",
    "issues": "issues",
    "checklist": "checklist",
    "statistics": "stats_inventory",
}


def apply_contract(result: dict, contract, alias_map=None) -> dict:
    """Preserve the contract and materialise known aliases with real values."""
    aliases = dict(DEFAULT_CONTRACT_ALIASES)
    aliases.update(alias_map or {})
    compliance = {"preserved": contract is not None, "mapped": [], "unmapped": [],
                  "nulled": []}
    if contract is None:
        return compliance
    result["output_contract"] = contract
    for key in contract_keys(contract):
        if key in result:
            compliance["mapped"].append(key)
            continue
        target = aliases.get(key)
        if target and target in result:
            # The alias is part of the requested output, not just audit metadata.
            result[key] = copy.deepcopy(result[target])
            compliance["mapped"].append(key)
        elif target:
            result[key] = None
            compliance["nulled"].append(key)
        else:
            result[key] = None
            compliance["unmapped"].append(key)
    return compliance


def add_artifact(result: dict, out_dir: Path, path: Path, kind: str) -> None:
    try:
        rel = path.resolve().relative_to(out_dir.resolve()).as_posix()
    except (ValueError, OSError):
        rel = path.name
    result["artifacts"].append({"path": rel, "kind": kind, "sha256": sha256_file(path)})


def add_change(result: dict, action: str, version: str = "1.1.0", detail: str = None) -> None:
    record = {"at": now_iso(), "action": action, "version": version}
    if detail:
        record["detail"] = detail
    result["change_records"].append(record)


def finalize(result: dict, out_dir: Path, case: dict, input_dir: Path,
             artifacts=(), summary: str = "", alias_map=None) -> dict:
    """Fill artifacts/sources/contract and write result.json last."""
    result["summary"] = summary or result.get("summary", "")
    for path, kind in artifacts:
        if Path(path).exists():
            add_artifact(result, out_dir, Path(path), kind)
    sources = {entry.get("path"): dict(entry)
               for entry in (result.get("sources") or []) if entry.get("path")}
    for entry in (source_entry(path, input_dir)
                  for path in discover_input_files(input_dir)):
        previous = sources.get(entry["path"])
        if previous and previous.get("status") == "not_checked":
            previous["sha256"] = entry.get("sha256")
        else:
            sources[entry["path"]] = entry
    result["sources"] = list(sources.values())
    contract = get_contract(case)
    result["contract_compliance"] = apply_contract(result, contract, alias_map)
    result["validation"] = internal_validation(result)
    write_json(out_dir / "result.json", result)
    return result


def overall_severity(issues: list, has_text: bool) -> str:
    """Single severity rule shared by the reviewer and independent validator."""
    if not has_text:
        return "not_assessable"
    for severity in ("high", "medium", "low"):
        if any(issue.get("severity") == severity for issue in issues):
            return severity
    return "low"


def internal_validation(result: dict) -> dict:
    errors = []
    if not result.get("case_id"):
        errors.append("case_id missing")
    if result.get("status") not in ("ok", "partial", "empty", "error"):
        errors.append("invalid status")
    if not isinstance(result.get("artifacts"), list):
        errors.append("artifacts is not a list")
    return {"ok": not errors, "errors": errors}


def error_result(out_dir: Path, case: dict, case_id: str, challenge_id: str,
                 message: str) -> dict:
    result = result_skeleton(case_id, challenge_id, get_contract(case))
    result["status"] = "error"
    result["summary"] = message
    result["uncertainty"] = [message]
    result["missing"] = ["input"]
    result["validation"] = {"ok": False, "errors": [message]}
    result["contract_compliance"] = apply_contract(result, get_contract(case))
    write_json(out_dir / "result.json", result)
    return result


def read_json_arg(path: str):
    if not path:
        return None, None
    p = Path(path)
    if not p.exists():
        return None, f"file not found: {p}"
    try:
        return json.loads(p.read_text(encoding="utf-8-sig")), None
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        return None, f"invalid JSON: {exc}"


def emit_stdout(obj) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")

