#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared deterministic helpers for challenge-2bfd9194 (v2.0).

Standard library core with multi-backend extraction for PDF (PyMuPDF/fitz,
pdftotext, pypdf, PyPDF2, optional OCR), DOCX (document.xml + core.xml),
XLSX (sharedStrings + worksheets), and UTF-8/GB18030 text files.
Never crashes on permission-denied or corrupt files, and never invents data.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from pathlib import Path

VERSION = "2.0.0"
MAX_READ = 8 * 1024 * 1024

TEXT_EXTS = {
    ".md", ".markdown", ".txt", ".csv", ".tsv", ".json", ".jsonl",
    ".yaml", ".yml", ".tex", ".html", ".htm", ".xml", ".rst", ".py",
    ".r", ".sh", ".bib", ".ris", ".enw", ".ini", ".cfg", ".log", ".cff",
}
BINARY_EXTS = {
    ".pdf", ".docx", ".pptx", ".xlsx", ".xls", ".png", ".jpg", ".jpeg",
    ".tif", ".tiff", ".zip", ".gz", ".tar", ".7z", ".bin", ".raw", ".dat",
}

SIDECAR_FILENAMES = {"metadata.json", "aliases.json", "version_notes.json", "workorder.json"}

SECTION_NAMES = {
    "abstract", "summary", "introduction", "background", "related work",
    "methods", "method", "materials and methods", "methodology", "study design",
    "results", "findings", "discussion", "conclusion", "conclusions",
    "limitations", "references", "acknowledgements", "acknowledgments",
    "supplementary", "appendix", "data availability", "funding",
    "conflict of interest", "author contributions",
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file_safe(path: Path) -> tuple[str | None, str | None]:
    h = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest(), None
    except OSError as exc:
        return None, f"cannot read bytes: {exc}"


def sha256_file(path: Path) -> str:
    digest, err = sha256_file_safe(path)
    if err or digest is None:
        raise OSError(err or f"cannot hash {path}")
    return digest


def file_permissions_octal(path: Path) -> tuple[str | None, bool]:
    try:
        st = os.lstat(path)
        mode_oct = oct(stat.S_IMODE(st.st_mode))
        readable = os.access(path, os.R_OK) and not path.is_symlink()
        return mode_oct, readable
    except OSError:
        return None, False


def normalize_newlines(text: str) -> str:
    return (text or "").replace("\r\n", "\n").replace("\r", "\n")


def sha256_text(text: str) -> str:
    norm = "\n".join(line.rstrip() for line in normalize_newlines(text).split("\n"))
    return sha256_bytes((norm.strip() + "\n").encode("utf-8"))


def decode_bytes(raw: bytes) -> tuple[str, str, str | None]:
    if len(raw) > MAX_READ:
        raw = raw[:MAX_READ]
    for enc in ("utf-8-sig", "utf-8", "gb18030", "cp1252"):
        try:
            return normalize_newlines(raw.decode(enc)), enc, None
        except UnicodeDecodeError:
            continue
    return (
        normalize_newlines(raw.decode("latin-1", errors="replace")),
        "latin-1",
        "decoded with latin-1 fallback; non-ASCII characters may require verification",
    )


def read_text(path: Path) -> tuple[str, str | None, str | None]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return "", None, f"cannot read: {exc}"
    if b"\x00" in raw[:4096]:
        return "", None, "binary file contains NUL bytes; text extraction skipped"
    return decode_bytes(raw)


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
                   encoding="utf-8", newline="\n")
    tmp.replace(path)


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text.rstrip("\n") + "\n", encoding="utf-8", newline="\n")
    tmp.replace(path)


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
    if path.is_dir():
        for cand in (path / "case.json", path / "input.json"):
            if cand.exists():
                path = cand
                break
        else:
            path = path / "case.json"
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
            return str(value).strip()
    meta = case.get("meta")
    if isinstance(meta, dict):
        for key in ("case_id", "id"):
            if meta.get(key):
                return str(meta[key]).strip()
    return fallback


def get_contract(case: dict):
    for key in ("output_contract", "outputContract", "contract"):
        if isinstance(case, dict) and key in case:
            return case[key]
    return None


def first_value(record: dict, keys, default=None):
    for key in keys:
        if isinstance(record, dict) and key in record and record[key] not in (None, "", []):
            return record[key]
    return default


def as_records(case: dict, container_keys, nested_keys=()) -> list:
    if not isinstance(case, dict):
        return []
    for key in container_keys:
        value = case.get(key)
        if isinstance(value, list) and value:
            return [r for r in value if isinstance(r, dict)]
        if isinstance(value, dict) and value:
            out = []
            for rid, rec in value.items():
                if isinstance(rec, dict):
                    item = dict(rec)
                    item.setdefault("id", str(rid))
                    out.append(item)
                elif isinstance(rec, str):
                    out.append({"id": str(rid), "text": rec})
            if out:
                return out
    for key in nested_keys:
        value = case.get(key)
        if isinstance(value, list):
            out = []
            for group in value:
                if isinstance(group, dict):
                    inner = group.get("records") or group.get("papers") or group.get("items") or group.get("files")
                    if isinstance(inner, list):
                        out.extend(r for r in inner if isinstance(r, dict))
            if out:
                return out
    return []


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
""".split())


def tokenize(text: str) -> list[str]:
    text = norm_key(text)
    latin = re.findall(r"[a-z0-9][a-z0-9._\-]{1,}", text)
    cjk_runs = re.findall(r"[\u4e00-\u9fff]+", text)
    tokens = [t for t in latin if t not in STOPWORDS and len(t) > 1]
    for run in cjk_runs:
        if len(run) == 1:
            tokens.append(run)
        else:
            tokens.extend(run[i:i + 2] for i in range(len(run) - 1))
    return tokens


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


def relative_posix(path: Path, base: Path) -> str:
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except (ValueError, OSError):
        return path.name


def is_sidecar_path(rel_posix: str, declared_paths: set[str] | None = None) -> bool:
    """Consistent rule shared by run.py and validate.py for sidecar vs library files."""
    name = Path(rel_posix).name
    if name in ("case.json", "input.json", "task.md"):
        return True
    if name.endswith(".meta.json"):
        return True
    if declared_paths and (rel_posix in declared_paths or name in declared_paths):
        return False
    if name in SIDECAR_FILENAMES and "/" not in rel_posix:
        return True
    return False


def discover_input_files(input_dir: Path, exclude_names=("case.json", "input.json", "task.md")) -> list[Path]:
    files = []
    if not input_dir.exists():
        return files
    for root, dirs, names in os.walk(input_dir):
        dirs[:] = sorted(
            d for d in dirs
            if not d.startswith(".") and d != "__pycache__"
            and not os.path.islink(os.path.join(root, d))
        )
        for name in sorted(names):
            if name.startswith(".") or name in exclude_names or name.endswith(".pyc"):
                continue
            path = Path(root) / name
            if path.is_symlink():
                continue
            try:
                if path.is_file():
                    files.append(path)
            except OSError:
                files.append(path)
    return files


def _extract_pdf_multi(path: Path) -> dict:
    """Try PyMuPDF (fitz/pymupdf) -> pdftotext -> pypdf -> PyPDF2."""
    last_err = None
    for mod_name in ("fitz", "pymupdf"):
        try:
            mod = __import__(mod_name)
            doc = mod.open(str(path))
            if getattr(doc, "is_encrypted", False):
                doc.close()
                return {"text": "", "method": mod_name, "error": "PDF is password-encrypted", "pages": None, "kind": "pdf", "doc_props": {}}
            meta = dict(getattr(doc, "metadata", {}) or {})
            pages = [normalize_newlines(doc[i].get_text("text") or "") for i in range(len(doc))]
            doc.close()
            txt = "\n\f\n".join(pages)
            if txt.strip():
                return {"text": txt, "method": mod_name, "error": None, "pages": len(pages), "kind": "pdf", "doc_props": meta}
            last_err = "PDF has no extractable text layer (scanned image PDF)"
            break
        except ImportError:
            continue
        except Exception as exc:
            last_err = f"{mod_name} failed: {exc}"

    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        try:
            proc = subprocess.run([pdftotext, "-enc", "UTF-8", str(path), "-"], capture_output=True, timeout=45)
            if proc.returncode == 0:
                txt, _, _ = decode_bytes(proc.stdout)
                pages = [p for p in txt.split("\f")]
                if pages and not pages[-1].strip():
                    pages = pages[:-1]
                if txt.strip():
                    return {"text": txt, "method": "pdftotext", "error": None, "pages": max(1, len(pages)), "kind": "pdf", "doc_props": {}}
        except Exception as exc:
            last_err = f"pdftotext failed: {exc}"

    for mod_name in ("pypdf", "PyPDF2"):
        try:
            mod = __import__(mod_name)
            reader = mod.PdfReader(str(path))
            if getattr(reader, "is_encrypted", False):
                return {"text": "", "method": mod_name, "error": "PDF is password-encrypted", "pages": None, "kind": "pdf", "doc_props": {}}
            pages = [normalize_newlines(pg.extract_text() or "") for pg in reader.pages]
            txt = "\n\f\n".join(pages)
            return {
                "text": txt, "method": mod_name,
                "error": None if txt.strip() else "no text layer extracted from PDF",
                "pages": len(pages), "kind": "pdf", "doc_props": {},
            }
        except ImportError:
            continue
        except Exception as exc:
            last_err = f"{mod_name} failed: {exc}"

    return {
        "text": "",
        "method": "pdf_unavailable",
        "error": last_err or "No PDF text backend available or PDF has no text layer",
        "pages": None,
        "kind": "pdf",
        "doc_props": {},
    }


def _extract_docx_multi(path: Path) -> dict:
    try:
        props = {}
        lines = []
        with zipfile.ZipFile(path, "r") as zf:
            if "docProps/core.xml" in zf.namelist():
                try:
                    croot = ET.fromstring(zf.read("docProps/core.xml"))
                    for el in croot.iter():
                        ln = el.tag.rsplit("}", 1)[-1]
                        if ln in ("title", "creator", "subject", "keywords", "modified", "created") and el.text and el.text.strip():
                            props[ln] = el.text.strip()
                except Exception:
                    pass
            if "word/document.xml" not in zf.namelist():
                return {"text": "", "method": "docx-xml", "error": "word/document.xml missing", "pages": None, "kind": "docx", "doc_props": props}
            root = ET.fromstring(zf.read("word/document.xml"))
            for el in root.iter():
                if el.tag.rsplit("}", 1)[-1] == "p":
                    pt = "".join(t.text or "" for t in el.iter() if t.tag.rsplit("}", 1)[-1] in ("t", "delText"))
                    if pt.strip():
                        lines.append(pt.strip())
        txt = "\n".join(lines)
        return {"text": txt, "method": "docx-xml", "error": None if txt.strip() else "empty docx body", "pages": 1, "kind": "docx", "doc_props": props}
    except Exception as exc:
        return {"text": "", "method": "docx-xml", "error": f"DOCX parse failed: {exc}", "pages": None, "kind": "docx", "doc_props": {}}


def _extract_xlsx_multi(path: Path) -> dict:
    try:
        with zipfile.ZipFile(path, "r") as zf:
            shared = []
            if "xl/sharedStrings.xml" in zf.namelist():
                sroot = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in sroot.iter():
                    if si.tag.rsplit("}", 1)[-1] == "si":
                        shared.append("".join(t.text or "" for t in si.iter() if t.tag.rsplit("}", 1)[-1] == "t"))
            sheets = sorted(n for n in zf.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
            sheet_texts = []
            for sn in sheets:
                root = ET.fromstring(zf.read(sn))
                rows_txt = []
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
                            cells.append(val)
                        if any(x.strip() for x in cells):
                            rows_txt.append("\t".join(cells))
                if rows_txt:
                    sheet_texts.append("\n".join(rows_txt))
        txt = "\n\f\n".join(sheet_texts)
        return {"text": txt, "method": "xlsx-xml", "error": None if txt.strip() else "empty xlsx", "pages": max(1, len(sheet_texts)), "kind": "xlsx", "doc_props": {}}
    except Exception as exc:
        return {"text": "", "method": "xlsx-xml", "error": f"XLSX parse failed: {exc}", "pages": None, "kind": "xlsx", "doc_props": {}}


def extract_text(path: Path) -> dict:
    """Extract text and embedded properties safely across formats."""
    _, readable = file_permissions_octal(path)
    if not readable:
        return {"text": "", "method": "permission_denied", "error": f"permission denied or unreadable: {path.name}", "pages": None, "kind": "unreadable", "doc_props": {}}
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return _extract_pdf_multi(path)
    if suffix == ".docx":
        return _extract_docx_multi(path)
    if suffix == ".xlsx":
        return _extract_xlsx_multi(path)
    if suffix in TEXT_EXTS or suffix == "":
        text, enc, err = read_text(path)
        method = f"text/{enc}" if enc else "text"
        if suffix == ".json" and not err:
            try:
                obj = json.loads(text)
                if isinstance(obj, dict) and isinstance(obj.get("text"), str):
                    text = obj["text"]
                    method = "json.text"
            except json.JSONDecodeError:
                pass
        return {
            "text": text, "method": method, "error": err,
            "pages": len(re.split(r"\f|\[\[page", text, flags=re.I)) if text else 0,
            "kind": "text", "doc_props": {},
        }
    return {
        "text": "", "method": "unsupported_binary",
        "error": f"unsupported binary type {suffix}; raw SHA-256 recorded, text not extracted",
        "pages": None, "kind": "binary", "doc_props": {},
    }


def source_entry(path: Path, base: Path, status: str = "ok") -> dict:
    digest, err = sha256_file_safe(path)
    if err:
        status = "unreadable" if path.exists() else "missing"
    return {"path": relative_posix(path, base), "sha256": digest, "status": status}


def result_skeleton(case_id: str, challenge_id: str, contract) -> dict:
    return {
        "case_id": case_id,
        "challenge_id": challenge_id,
        "skill_version": VERSION,
        "status": "ok",
        "output_contract": contract,
        "summary": "",
        "result": {},
        "artifacts": [],
        "evidence": [],
        "uncertainty": [],
        "uncertainties": [],
        "missing": [],
        "sources": [],
        "change_records": [],
        "validation": {"ok": True, "errors": []},
    }


def is_placeholder(val) -> bool:
    return isinstance(val, str) and (
        val.strip().upper() in ("TODO", "TBD", "PLACEHOLDER")
        or val.strip().startswith("REQUIRED:")
    )


def contract_keys(contract) -> list[str]:
    if isinstance(contract, dict):
        if isinstance(contract.get("properties"), dict):
            return [str(k) for k in contract["properties"].keys()]
        if isinstance(contract.get("required_fields"), list):
            return [str(k) for k in contract["required_fields"]]
        if isinstance(contract.get("fields"), list):
            return [str(k) for k in contract["fields"]]
        if isinstance(contract.get("required"), list) and len(contract.keys()) <= 3:
            return [str(k) for k in contract["required"]]
        return [str(k) for k in contract.keys() if k not in ("required", "required_fields", "fields", "type", "$schema")]
    if isinstance(contract, list):
        out = []
        for x in contract:
            if isinstance(x, dict) and (x.get("name") or x.get("field") or x.get("key")):
                out.append(str(x.get("name") or x.get("field") or x.get("key")))
            elif isinstance(x, str):
                out.append(x)
        return out
    return []


BUILTIN_LIBRARY_KEYS = {
    "case_id", "challenge_id", "skill_version", "status", "output_contract",
    "summary", "result", "artifacts", "evidence", "uncertainty", "uncertainties",
    "missing", "sources", "change_records", "validation", "files", "inventory",
    "documents", "version_chains", "duplicates", "aliases", "administrative_notes",
    "workorder_results", "search_results", "question_answers", "answers",
    "conflicts", "conflict_log", "missing_declared_files", "archive",
    "archive_manifest", "restore", "restore_plan", "search_index", "counts",
    "metadata_sidecars", "outputs",
}


def custom_contract_keys(contract, alias_map=None) -> list[str]:
    alias_keys = {str(k).lower() for k in (alias_map or {}).keys()}
    return [
        k for k in dict.fromkeys(contract_keys(contract))
        if k.lower() not in BUILTIN_LIBRARY_KEYS and k.lower() not in alias_keys
    ]


def apply_contract(result: dict, contract, alias_map=None, strict_agent: bool = False) -> dict:
    """Copy contract verbatim, map known aliases, and avoid fake-stuffing custom agent keys in strict mode."""
    alias_map = alias_map or {}
    compliance = {"preserved": contract is not None, "mapped": [], "semantic_filled": [], "unmapped": [], "nulled": []}
    if contract is None:
        return compliance
    result["output_contract"] = contract
    lower_aliases = {str(k).lower(): v for k, v in alias_map.items()}
    for key in dict.fromkeys(contract_keys(contract)):
        if key in result and result[key] is not None and not is_placeholder(result[key]):
            compliance["mapped"].append(key)
            continue
        if key in result and is_placeholder(result[key]):
            result.pop(key, None)
        target = alias_map.get(key) or lower_aliases.get(key.lower())
        if target and target in result and result[target] is not None:
            result[key] = result[target]
            compliance["mapped"].append(key)
            continue
        if strict_agent:
            compliance["unmapped"].append(key)
            continue
        low = key.lower()
        if any(w in low for w in ("file", "doc", "inventory", "manifest", "item", "library")):
            result[key] = result.get("files")
            compliance["semantic_filled"].append(key)
        elif any(w in low for w in ("version", "chain", "lineage", "history")):
            result[key] = result.get("version_chains")
            compliance["semantic_filled"].append(key)
        elif "dup" in low:
            result[key] = result.get("duplicates")
            compliance["semantic_filled"].append(key)
        elif "alias" in low:
            result[key] = result.get("aliases")
            compliance["semantic_filled"].append(key)
        elif any(w in low for w in ("search", "query", "question", "qa", "answer", "workorder", "operation")):
            result[key] = result.get("workorder_results")
            compliance["semantic_filled"].append(key)
        elif any(w in low for w in ("conflict", "skip", "fail", "error", "quarantine")):
            result[key] = result.get("conflicts")
            compliance["semantic_filled"].append(key)
        elif any(w in low for w in ("archive", "package", "checksum")):
            result[key] = result.get("archive")
            compliance["semantic_filled"].append(key)
        elif any(w in low for w in ("restore", "rollback", "recovery")):
            result[key] = result.get("restore")
            compliance["semantic_filled"].append(key)
        elif "evidence" in low or "provenance" in low or "log" in low:
            result[key] = result.get("evidence")
            compliance["semantic_filled"].append(key)
        elif "uncertain" in low or "limit" in low:
            result[key] = result.get("uncertainties")
            compliance["semantic_filled"].append(key)
        elif "count" in low or "stat" in low:
            result[key] = result.get("counts")
            compliance["semantic_filled"].append(key)
        else:
            result[key] = result.get("result") or {"summary": result.get("summary"), "counts": result.get("counts")}
            compliance["semantic_filled"].append(key)
    return compliance


def add_artifact(result: dict, out_dir: Path, path: Path, kind: str) -> None:
    try:
        rel = path.resolve().relative_to(out_dir.resolve()).as_posix()
    except (ValueError, OSError):
        rel = path.name
    digest, _ = sha256_file_safe(path)
    result["artifacts"].append({"path": rel, "kind": kind, "sha256": digest})


def add_change(result: dict, action: str, version: str = VERSION, detail: str | None = None) -> None:
    record = {"at": now_iso(), "action": action, "version": version}
    if detail:
        record["detail"] = detail
    result["change_records"].append(record)


def finalize(result: dict, out_dir: Path, case: dict, input_dir: Path,
             artifacts=(), summary: str = "", alias_map=None, strict_agent: bool = False) -> dict:
    result["summary"] = summary or result.get("summary", "")
    result["uncertainties"] = list(dict.fromkeys(list(result.get("uncertainty") or []) + list(result.get("uncertainties") or [])))
    result["uncertainty"] = list(result["uncertainties"])
    for path, kind in artifacts:
        if Path(path).exists():
            add_artifact(result, out_dir, Path(path), kind)
    result["sources"] = [source_entry(p, input_dir) for p in discover_input_files(input_dir)]
    contract = get_contract(case)
    result["contract_compliance"] = apply_contract(result, contract, alias_map, strict_agent=strict_agent)
    result["validation"] = internal_validation(result)
    write_json(out_dir / "result.json", result)
    return result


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
    result["uncertainties"] = [message]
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
