#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Universal Forensic Intake & Text Cache Engine for Harbor Skill Execution.

Standard-library only (gracefully uses PyMuPDF/pypdf/pdftotext/pdftoppm/tesseract
when installed in the Harbor runtime). Zero network access, zero credentials.

Subcommands:
  intake   Scan /input, hash/stat every file, extract page+line-numbered text
           into /app/work/text_cache, parse case.json + output_contract,
           write /app/work/inventory.json, /app/work/briefing.md,
           /app/work/operations.jsonl, and an initial safe checkpoint
           /app/output/result.json.
  dump     Print compact numbered text previews of extracted files in one turn.
  read     Read exact line range from a cached file_id.
  find     Case-insensitive literal search across all cached files with locators.
"""

from __future__ import annotations

import argparse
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
import zipfile
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ENGINE_VERSION = "2.0.0"
MAX_TEXT_BYTES = 8 * 1024 * 1024

TEXT_EXTS = {
    ".md", ".markdown", ".txt", ".csv", ".tsv", ".json", ".jsonl",
    ".yaml", ".yml", ".tex", ".bib", ".ris", ".enw", ".nbib",
    ".html", ".htm", ".xml", ".rst", ".py", ".r", ".sh", ".ini", ".cfg", ".log",
}
OFFICE_EXTS = {".docx", ".xlsx", ".pptx"}
PDF_EXTS = {".pdf"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def norm_newlines(text: str) -> str:
    return (text or "").replace("\r\n", "\n").replace("\r", "\n")


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def sha256_file(path: Path) -> tuple[str | None, str | None]:
    h = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest(), None
    except OSError as exc:
        return None, str(exc)


def atomic_write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    tmp.replace(path)


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text.rstrip("\n") + "\n", encoding="utf-8", newline="\n")
    tmp.replace(path)


def append_op(work_dir: Path, event: dict) -> None:
    log_path = work_dir / "operations.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    rec = {"timestamp": now_iso(), **event}
    with open(log_path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


def decode_bytes(raw: bytes) -> tuple[str, str, str | None]:
    if len(raw) > MAX_TEXT_BYTES:
        raw = raw[:MAX_TEXT_BYTES]
    for enc in ("utf-8-sig", "utf-8", "gb18030", "cp1252"):
        try:
            return norm_newlines(raw.decode(enc)), enc, None
        except UnicodeDecodeError:
            continue
    return (
        norm_newlines(raw.decode("latin-1", errors="replace")),
        "latin-1",
        "decoded with latin-1 fallback; non-ASCII characters may be lossy",
    )


def extract_docx(path: Path) -> tuple[list[dict], list[dict], str | None]:
    """Extract paragraphs, tables, and embedded Word comments from .docx via stdlib."""
    pages = []
    annotations = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            lines = []
            if "word/document.xml" in zf.namelist():
                root = ET.fromstring(zf.read("word/document.xml"))
                for elem in root.iter():
                    tag = elem.tag.rsplit("}", 1)[-1]
                    if tag == "p":
                        txt = "".join(t.text or "" for t in elem.iter() if t.tag.rsplit("}", 1)[-1] == "t")
                        if txt.strip():
                            lines.append(txt.strip())
            if "word/comments.xml" in zf.namelist():
                croot = ET.fromstring(zf.read("word/comments.xml"))
                for c in croot.iter():
                    if c.tag.rsplit("}", 1)[-1] == "comment":
                        cid = c.attrib.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}id") or c.attrib.get("id") or ""
                        author = c.attrib.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}author") or c.attrib.get("author") or ""
                        date = c.attrib.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}date") or c.attrib.get("date") or ""
                        ctext = "".join(t.text or "" for t in c.iter() if t.tag.rsplit("}", 1)[-1] == "t").strip()
                        if ctext:
                            annotations.append({
                                "annotation_id": f"docx-comment-{cid}",
                                "type": "margin_note",
                                "page": 1,
                                "author": author,
                                "created_at": date,
                                "note": ctext,
                                "quote": "",
                                "source": "docx_comments_xml",
                            })
            pages.append({"page": 1, "text": "\n".join(lines)})
        return pages, annotations, None
    except Exception as exc:
        return [], [], f"docx_parse_error: {exc}"


def extract_xlsx(path: Path) -> tuple[list[dict], str | None]:
    """Extract sheets from .xlsx via stdlib zipfile + XML."""
    pages = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            shared = []
            if "xl/sharedStrings.xml" in zf.namelist():
                sroot = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in sroot.iter():
                    if si.tag.rsplit("}", 1)[-1] == "si":
                        shared.append("".join(t.text or "" for t in si.iter() if t.tag.rsplit("}", 1)[-1] == "t"))
            sheet_names = sorted(n for n in zf.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
            for idx, sname in enumerate(sheet_names, 1):
                root = ET.fromstring(zf.read(sname))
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
                                local = ch.tag.rsplit("}", 1)[-1]
                                if local == "v" and ch.text is not None:
                                    if ctype == "s" and ch.text.isdigit() and int(ch.text) < len(shared):
                                        val = shared[int(ch.text)]
                                    else:
                                        val = ch.text
                                elif local == "is":
                                    val = "".join(t.text or "" for t in ch.iter() if t.tag.rsplit("}", 1)[-1] == "t")
                            cells.append(val)
                        if any(x.strip() for x in cells):
                            rows_txt.append("\t".join(cells))
                pages.append({"page": idx, "text": "\n".join(rows_txt)})
        return pages, None
    except Exception as exc:
        return [], f"xlsx_parse_error: {exc}"


def extract_pdf(path: Path, work_dir: Path, file_id: str) -> tuple[list[dict], list[dict], str, str | None]:
    """Extract PDF page text AND embedded PDF annotations with graceful fallbacks."""
    pages: list[dict] = []
    annotations: list[dict] = []

    # 1. Try PyMuPDF (fitz) — best for physical pages + embedded annotations/coords/colors
    try:
        import fitz  # type: ignore

        doc = fitz.open(str(path))
        if doc.is_encrypted:
            doc.close()
            return [], [], "encrypted_pdf", "PDF is password-encrypted; cannot extract text"
        annot_type_map = {
            8: "highlight",
            9: "underline",
            10: "underline",
            11: "underline",
            0: "margin_note",
            2: "margin_note",
            15: "handwritten",
        }
        for pno in range(len(doc)):
            page = doc[pno]
            text = norm_newlines(page.get_text("text") or "")
            pages.append({"page": pno + 1, "text": text})
            for a_idx, annot in enumerate(page.annots() or []):
                atype_code = annot.type[0] if annot.type else -1
                atype_name = annot.type[1] if annot.type and len(annot.type) > 1 else "unknown"
                norm_type = annot_type_map.get(atype_code, atype_name.lower() if atype_name else "unknown")
                info = annot.info or {}
                rect = list(annot.rect) if annot.rect else None
                quote = ""
                try:
                    if annot.vertices:
                        pts = annot.vertices
                        quads = [fitz.Quad(pts[i : i + 4]) for i in range(0, len(pts) - 3, 4)]
                        clips = [page.get_textbox(q.rect).strip() for q in quads]
                        quote = norm_ws(" ".join(c for c in clips if c))
                    elif rect and norm_type in ("highlight", "underline"):
                        quote = norm_ws(page.get_textbox(annot.rect))
                except Exception:
                    quote = ""
                colors = annot.colors or {}
                color_val = colors.get("stroke") or colors.get("fill")
                annotations.append({
                    "annotation_id": f"{file_id}-p{pno + 1}-a{a_idx + 1}",
                    "type": norm_type,
                    "raw_type": atype_name,
                    "page": pno + 1,
                    "bbox": [round(x, 2) for x in rect] if rect else None,
                    "color": [round(c, 3) for c in color_val] if isinstance(color_val, (list, tuple)) else color_val,
                    "author": info.get("title") or "",
                    "created_at": info.get("creationDate") or info.get("modDate") or "",
                    "quote": quote,
                    "note": norm_ws(info.get("content") or ""),
                    "source": "pymupdf_annot",
                })
        doc.close()
        total_chars = sum(len(p["text"].strip()) for p in pages)
        if total_chars >= 20:
            return pages, annotations, "pymupdf", None
        # Keep pages count in case OCR is needed below
    except ImportError:
        pass
    except Exception as exc:
        pages = []
        # Fall through to pdftotext / pypdf
        last_err = f"pymupdf_error: {exc}"
    else:
        last_err = None

    # 2. Try pdftotext (Poppler)
    if not pages or sum(len(p["text"].strip()) for p in pages) < 20:
        pdftotext = shutil.which("pdftotext")
        if pdftotext:
            try:
                proc = subprocess.run(
                    [pdftotext, "-enc", "UTF-8", str(path), "-"],
                    capture_output=True,
                    timeout=45,
                )
                if proc.returncode == 0:
                    raw_txt, _, _ = decode_bytes(proc.stdout)
                    split_pages = raw_txt.split("\x0c")
                    if split_pages and not split_pages[-1].strip():
                        split_pages = split_pages[:-1]
                    if sum(len(s.strip()) for s in split_pages) >= 20:
                        pages = [{"page": i + 1, "text": s} for i, s in enumerate(split_pages)]
                        return pages, annotations, "pdftotext", None
            except Exception as exc:
                last_err = f"pdftotext_error: {exc}"

    # 3. Try pypdf / PyPDF2
    if not pages or sum(len(p["text"].strip()) for p in pages) < 20:
        for mod_name in ("pypdf", "PyPDF2"):
            try:
                mod = __import__(mod_name)
                reader = mod.PdfReader(str(path))
                if getattr(reader, "is_encrypted", False):
                    return [], [], "encrypted_pdf", "PDF is password-encrypted; cannot extract text"
                tmp_pages = []
                for idx, page in enumerate(reader.pages):
                    txt = norm_newlines(page.extract_text() or "")
                    tmp_pages.append({"page": idx + 1, "text": txt})
                    # Extract pypdf annotations if not already collected
                    if not annotations and "/Annots" in page:
                        try:
                            for a_idx, ref in enumerate(page["/Annots"]):
                                obj = ref.get_object()
                                subtype = str(obj.get("/Subtype") or "").lstrip("/")
                                contents = str(obj.get("/Contents") or "").strip()
                                if subtype in ("Highlight", "Underline", "Squiggly", "Text", "FreeText", "Ink") or contents:
                                    annotations.append({
                                        "annotation_id": f"{file_id}-p{idx + 1}-a{a_idx + 1}",
                                        "type": subtype.lower() if subtype else "unknown",
                                        "page": idx + 1,
                                        "bbox": [float(v) for v in obj.get("/Rect")] if obj.get("/Rect") else None,
                                        "author": str(obj.get("/T") or ""),
                                        "quote": "",
                                        "note": contents,
                                        "source": f"{mod_name}_annot",
                                    })
                        except Exception:
                            pass
                if sum(len(p["text"].strip()) for p in tmp_pages) >= 20:
                    return tmp_pages, annotations, mod_name, None
                if not pages:
                    pages = tmp_pages
                break
            except ImportError:
                continue
            except Exception as exc:
                last_err = f"{mod_name}_error: {exc}"

    # 4. OCR fallback for scanned PDFs with empty text layer (pdftoppm + tesseract)
    pdftoppm = shutil.which("pdftoppm")
    tesseract = shutil.which("tesseract")
    if pdftoppm and tesseract:
        ocr_dir = work_dir / "ocr_tmp" / file_id
        ocr_dir.mkdir(parents=True, exist_ok=True)
        try:
            proc = subprocess.run(
                [pdftoppm, "-png", "-r", "150", "-f", "1", "-l", "15", str(path), str(ocr_dir / "page")],
                capture_output=True,
                timeout=90,
            )
            if proc.returncode == 0:
                imgs = sorted(ocr_dir.glob("page-*.png"))
                ocr_pages = []
                for idx, img in enumerate(imgs, 1):
                    # Prefer eng+chi_sim if available, else eng
                    tproc = subprocess.run(
                        [tesseract, str(img), "stdout", "-l", "chi_sim+eng"],
                        capture_output=True,
                        timeout=45,
                    )
                    if tproc.returncode != 0:
                        tproc = subprocess.run(
                            [tesseract, str(img), "stdout", "-l", "eng"],
                            capture_output=True,
                            timeout=45,
                        )
                    txt, _, _ = decode_bytes(tproc.stdout)
                    ocr_pages.append({"page": idx, "text": txt})
                if sum(len(p["text"].strip()) for p in ocr_pages) >= 15:
                    return (
                        ocr_pages,
                        annotations,
                        "ocr_tesseract",
                        "PDF lacked native text layer; extracted via OCR (verify visually/numerically)",
                    )
        except Exception as exc:
            last_err = f"ocr_error: {exc}"

    return (
        pages,
        annotations,
        "no_text_layer",
        last_err or "PDF has no extractable text layer and OCR produced no text",
    )


def extract_image_ocr(path: Path) -> tuple[list[dict], str, str | None]:
    tesseract = shutil.which("tesseract")
    if not tesseract:
        return [], "image_no_ocr", "image file present; tesseract OCR not available"
    try:
        proc = subprocess.run([tesseract, str(path), "stdout", "-l", "chi_sim+eng"], capture_output=True, timeout=45)
        if proc.returncode != 0:
            proc = subprocess.run([tesseract, str(path), "stdout", "-l", "eng"], capture_output=True, timeout=45)
        txt, _, _ = decode_bytes(proc.stdout)
        if txt.strip():
            return [{"page": 1, "text": txt}], "ocr_tesseract", "extracted from image via OCR; verify exact wording"
        return [], "image_ocr_empty", "OCR produced empty text for image"
    except Exception as exc:
        return [], "image_ocr_error", f"image OCR failed: {exc}"


def parse_output_contract(case: dict) -> dict:
    """Normalize output_contract from case.json into an actionable field checklist."""
    raw = None
    for k in ("output_contract", "outputContract", "contract", "expected_output"):
        if k in case:
            raw = case[k]
            break
    fields: dict[str, dict] = {}
    if isinstance(raw, dict):
        # JSON Schema form: {"type": "object", "properties": {...}, "required": [...]}
        if isinstance(raw.get("properties"), dict):
            req_set = set(raw.get("required") or [])
            for fk, fv in raw["properties"].items():
                ftype = fv.get("type", "any") if isinstance(fv, dict) else str(fv)
                fdesc = fv.get("description", "") if isinstance(fv, dict) else ""
                fields[fk] = {"type": ftype, "required": fk in req_set or not req_set, "description": fdesc}
        else:
            for fk, fv in raw.items():
                if fk in ("required_files", "files", "artifacts") and isinstance(fv, list):
                    fields[fk] = {"type": "array", "required": True, "spec": fv}
                elif isinstance(fv, str):
                    fields[fk] = {"type": fv, "required": True}
                elif isinstance(fv, dict):
                    fields[fk] = {"type": fv.get("type", "object"), "required": True, "spec": fv}
                elif isinstance(fv, list):
                    fields[fk] = {"type": "array", "required": True, "spec": fv}
                else:
                    fields[fk] = {"type": type(fv).__name__, "required": True}
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, str):
                fields[item] = {"type": "any", "required": True}
    return {"raw": raw, "fields": fields}


def default_value_for_type(ftype) -> object:
    t = str(ftype).lower()
    if "array" in t or "list" in t:
        return []
    if "object" in t or "dict" in t or "map" in t:
        return {}
    if "bool" in t:
        return False
    if "int" in t or "num" in t or "float" in t:
        return None
    if "str" in t:
        return ""
    return None


def write_numbered_cache(cache_path: Path, pages: list[dict]) -> dict:
    """Write [P001:L0001] numbered lines to cache_path and return line/page stats."""
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    out_lines = []
    total_lines = 0
    for p in pages:
        pno = int(p.get("page", 1))
        text = norm_newlines(p.get("text", ""))
        page_lines = text.split("\n")
        for lno, line in enumerate(page_lines, 1):
            out_lines.append(f"[P{pno:03d}:L{lno:04d}] {line}")
            total_lines += 1
    cache_path.write_text("\n".join(out_lines) + ("\n" if out_lines else ""), encoding="utf-8", newline="\n")
    return {"pages": len(pages), "lines": total_lines, "chars": sum(len(p.get("text", "")) for p in pages)}


def run_intake(input_dir: Path, work_dir: Path, out_dir: Path, challenge_id: str) -> int:
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = work_dir / "text_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)

    # Fresh operations log for this intake pass
    ops_path = work_dir / "operations.jsonl"
    if not ops_path.exists():
        ops_path.write_text("", encoding="utf-8")

    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case = {}
    case_err = None
    if case_path.exists():
        try:
            case = json.loads(case_path.read_text(encoding="utf-8-sig"))
            if not isinstance(case, dict):
                case_err = "case.json root is not a JSON object"
                case = {}
        except Exception as exc:
            case_err = f"failed to parse case.json: {exc}"
    else:
        case_err = f"case.json not found at {case_path}"

    case_id = "unknown"
    for k in ("case_id", "caseId", "id", "case"):
        if isinstance(case.get(k), (str, int)) and str(case[k]).strip():
            case_id = str(case[k]).strip()
            break

    task_md = ""
    if task_path.exists():
        raw_task = task_path.read_bytes()
        task_md, _, _ = decode_bytes(raw_task)

    contract = parse_output_contract(case)
    append_op(work_dir, {
        "phase": "intake",
        "action": "load_case_and_contract",
        "case_id": case_id,
        "case_error": case_err,
        "contract_fields": list(contract["fields"].keys()),
    })

    # Walk EVERY entry under input_dir deterministically
    files_meta = []
    all_extracted_annotations = []
    sha_groups = defaultdict(list)

    all_paths = sorted(input_dir.rglob("*"), key=lambda p: p.relative_to(input_dir).as_posix()) if input_dir.exists() else []
    seq = 0
    for p in all_paths:
        rel = p.relative_to(input_dir).as_posix()
        if p.is_dir():
            continue
        seq += 1
        file_id = f"F{seq:03d}"
        is_symlink = p.is_symlink()
        try:
            st = os.lstat(p)
            size_bytes = st.st_size
            mode_oct = oct(stat.S_IMODE(st.st_mode))
            readable = os.access(p, os.R_OK) and not is_symlink
        except OSError as exc:
            size_bytes = None
            mode_oct = None
            readable = False
            files_meta.append({
                "file_id": file_id,
                "rel_path": rel,
                "abs_path": str(p),
                "ext": p.suffix.lower(),
                "is_symlink": is_symlink,
                "size_bytes": None,
                "permissions_octal": None,
                "readable": False,
                "sha256": None,
                "extraction_method": "stat_error",
                "extraction_warning": str(exc),
                "cache_path": None,
                "pages": 0,
                "lines": 0,
                "chars": 0,
            })
            append_op(work_dir, {"phase": "intake", "action": "stat_file", "file_id": file_id, "rel_path": rel, "status": "error", "error": str(exc)})
            continue

        sha, sha_err = (None, "symlink skipped for safety") if is_symlink else sha256_file(p)
        if sha:
            sha_groups[sha].append(file_id)

        ext = p.suffix.lower()
        pages: list[dict] = []
        annots: list[dict] = []
        method = "unparsed"
        warn = sha_err

        if not readable or sha_err:
            method = "permission_denied_or_unreadable"
            warn = warn or "file is not readable (check permissions)"
        elif ext in PDF_EXTS:
            pages, annots, method, warn = extract_pdf(p, work_dir, file_id)
        elif ext == ".docx":
            pages, annots, warn = extract_docx(p)
            method = "docx_xml" if not warn else "docx_error"
        elif ext == ".xlsx":
            pages, warn = extract_xlsx(p)
            method = "xlsx_xml" if not warn else "xlsx_error"
        elif ext in IMAGE_EXTS:
            pages, method, warn = extract_image_ocr(p)
        elif ext in TEXT_EXTS or (size_bytes is not None and size_bytes <= 512 * 1024):
            try:
                raw = p.read_bytes()
                if b"\x00" in raw[:4096]:
                    method = "binary_unparsed"
                    warn = "contains NUL bytes; binary file not decoded as text"
                else:
                    txt, enc, dec_warn = decode_bytes(raw)
                    # Respect explicit page markers if present
                    if "\x0c" in txt:
                        parts = txt.split("\x0c")
                        pages = [{"page": i + 1, "text": part} for i, part in enumerate(parts)]
                    else:
                        pages = [{"page": 1, "text": txt}]
                    method = f"text_{enc}"
                    warn = dec_warn
            except OSError as exc:
                method = "read_error"
                warn = str(exc)
        else:
            method = "binary_unparsed"
            warn = f"unsupported binary extension {ext}"

        cache_path_str = None
        stats = {"pages": 0, "lines": 0, "chars": 0}
        if pages:
            cpath = cache_dir / f"{file_id}.txt"
            stats = write_numbered_cache(cpath, pages)
            cache_path_str = str(cpath)

        for a in annots:
            a["file_id"] = file_id
            a["rel_path"] = rel
            all_extracted_annotations.append(a)

        first_nonempty = ""
        if pages:
            for p_item in pages:
                for ln in p_item["text"].splitlines():
                    if ln.strip():
                        first_nonempty = ln.strip()[:140]
                        break
                if first_nonempty:
                    break

        files_meta.append({
            "file_id": file_id,
            "rel_path": rel,
            "abs_path": str(p),
            "directory": str(Path(rel).parent.as_posix()),
            "filename": p.name,
            "ext": ext,
            "is_symlink": is_symlink,
            "size_bytes": size_bytes,
            "permissions_octal": mode_oct,
            "readable": readable and not bool(sha_err),
            "sha256": sha,
            "extraction_method": method,
            "extraction_warning": warn,
            "cache_path": cache_path_str,
            "pages": stats["pages"],
            "lines": stats["lines"],
            "chars": stats["chars"],
            "embedded_annotations_count": len(annots),
            "preview_line": first_nonempty,
        })
        append_op(work_dir, {
            "phase": "intake",
            "action": "extract_file",
            "file_id": file_id,
            "rel_path": rel,
            "sha256": sha,
            "method": method,
            "pages": stats["pages"],
            "chars": stats["chars"],
            "warning": warn,
        })

    byte_duplicates = [
        {"sha256": h, "file_ids": fids, "rel_paths": [f["rel_path"] for f in files_meta if f["file_id"] in fids]}
        for h, fids in sorted(sha_groups.items())
        if len(fids) > 1
    ]

    inventory = {
        "engine_version": ENGINE_VERSION,
        "challenge_id": challenge_id,
        "case_id": case_id,
        "case_error": case_err,
        "input_dir": str(input_dir),
        "generated_at": now_iso(),
        "case_top_keys": sorted(case.keys()),
        "output_contract": contract,
        "counts": {
            "total_files": len(files_meta),
            "readable_files": sum(1 for f in files_meta if f["readable"]),
            "unreadable_files": sum(1 for f in files_meta if not f["readable"]),
            "byte_duplicate_groups": len(byte_duplicates),
            "embedded_annotations": len(all_extracted_annotations),
        },
        "byte_duplicates": byte_duplicates,
        "files": files_meta,
    }
    atomic_write_json(work_dir / "inventory.json", inventory)
    if all_extracted_annotations:
        atomic_write_json(work_dir / "extracted_annotations.json", all_extracted_annotations)

    # Write compact high-signal briefing.md for the agent
    brief = [
        f"# Forensic Intake Briefing — `{case_id}`",
        "",
        f"- **Challenge**: `{challenge_id}` | **Total files in `/input`**: {len(files_meta)} (readable: {inventory['counts']['readable_files']}, unreadable: {inventory['counts']['unreadable_files']})",
        f"- **Byte-identical duplicate groups**: {len(byte_duplicates)} | **Embedded PDF/DOCX annotations extracted**: {len(all_extracted_annotations)}",
        f"- **`case.json` top-level keys**: `{', '.join(sorted(case.keys()))}`",
        "",
        "## Required `output_contract` fields (MUST ALL be populated accurately in `/app/output/result.json`)",
    ]
    if contract["fields"]:
        for fk, fmeta in contract["fields"].items():
            brief.append(f"- `{fk}` (`{fmeta.get('type', 'any')}`, required={fmeta.get('required', True)})")
    else:
        brief.append("- *(No explicit `output_contract` keys declared in `case.json`; use standard Skill output schema + `case_id`)*")

    brief.extend(["", "## File Inventory (6-Dimension Snapshot)", "| ID | Rel Path | Ext | Size | Perms | Method | Pages | Chars | SHA256[:12] | Warning |", "|---|---|---|---:|---|---|---:|---:|---|---|"])
    for f in files_meta:
        sha12 = (f["sha256"] or "-")[:12]
        warn_s = (f["extraction_warning"] or "").replace("|", "/")[:60]
        brief.append(
            f"| {f['file_id']} | `{f['rel_path']}` | {f['ext']} | {f['size_bytes']} | {f['permissions_octal']} | {f['extraction_method']} | {f['pages']} | {f['chars']} | `{sha12}` | {warn_s} |"
        )

    if byte_duplicates:
        brief.extend(["", "## Byte-Identical Duplicate Groups"])
        for grp in byte_duplicates:
            brief.append(f"- SHA256 `{grp['sha256'][:16]}`: {', '.join(grp['file_ids'])} ({', '.join(grp['rel_paths'])})")

    if task_md.strip():
        brief.extend(["", "## `/input/task.md` Excerpt", "```markdown", task_md[:4000], "```"])

    atomic_write_text(work_dir / "briefing.md", "\n".join(brief))

    # Write safe initial checkpoint /app/output/result.json (only if none exists yet)
    res_path = out_dir / "result.json"
    if not res_path.exists():
        checkpoint = {
            "case_id": case_id,
            "challenge_id": challenge_id,
            "status": "error" if case_err else "partial",
            "summary": case_err or "Initial forensic intake checkpoint created; awaiting domain synthesis and audit.",
            "output_contract": contract["raw"],
            "sources": [
                {
                    "file_id": f["file_id"],
                    "rel_path": f["rel_path"],
                    "sha256": f["sha256"],
                    "permissions_octal": f["permissions_octal"],
                    "extraction_method": f["extraction_method"],
                    "readable": f["readable"],
                }
                for f in files_meta
            ],
            "uncertainty": [
                {"kind": "checkpoint", "detail": "Initial intake checkpoint; full semantic analysis pending."}
            ],
            "change_records": [{"timestamp": now_iso(), "action": "intake_checkpoint"}],
        }
        for fk, fmeta in contract["fields"].items():
            if fk not in checkpoint:
                checkpoint[fk] = default_value_for_type(fmeta.get("type", "any"))
        atomic_write_json(res_path, checkpoint)

    print(json.dumps({
        "ok": case_err is None,
        "case_id": case_id,
        "total_files": len(files_meta),
        "readable_files": inventory["counts"]["readable_files"],
        "unreadable_files": inventory["counts"]["unreadable_files"],
        "byte_duplicates": len(byte_duplicates),
        "embedded_annotations": len(all_extracted_annotations),
        "contract_fields": list(contract["fields"].keys()),
        "briefing": str(work_dir / "briefing.md"),
        "inventory": str(work_dir / "inventory.json"),
    }, ensure_ascii=False, indent=2))
    return 0 if case_err is None else 2


def run_read(work_dir: Path, file_id: str, start: int, end: int) -> int:
    cpath = work_dir / "text_cache" / f"{file_id}.txt"
    if not cpath.exists():
        print(json.dumps({"error": f"cached file not found: {file_id}"}))
        return 1
    lines = cpath.read_text(encoding="utf-8").splitlines()
    s = max(1, start)
    e = min(len(lines), end)
    print(f"=== {file_id} (lines {s}..{e} of {len(lines)}) ===")
    for ln in lines[s - 1 : e]:
        print(ln)
    return 0


def run_dump(work_dir: Path, max_chars: int, exclude_case_json: bool) -> int:
    inv_path = work_dir / "inventory.json"
    if not inv_path.exists():
        print("inventory.json not found; run intake first", file=sys.stderr)
        return 1
    inv = json.loads(inv_path.read_text(encoding="utf-8"))
    for f in inv.get("files", []):
        if exclude_case_json and f["rel_path"] == "case.json":
            continue
        cpath = f.get("cache_path")
        if not cpath or not Path(cpath).exists():
            print(f"=== {f['file_id']} | {f['rel_path']} | NO TEXT ({f['extraction_method']}: {f['extraction_warning']}) ===\n")
            continue
        txt = Path(cpath).read_text(encoding="utf-8")
        truncated = len(txt) > max_chars
        print(f"=== {f['file_id']} | {f['rel_path']} | pages={f['pages']} lines={f['lines']} sha256={(f['sha256'] or '')[:12]} ===")
        print(txt[:max_chars])
        if truncated:
            print(f"... [TRUNCATED at {max_chars} chars; use `read {f['file_id']} --start N --end M` for more] ...")
        print()
    return 0


def run_find(work_dir: Path, query: str, limit: int) -> int:
    inv_path = work_dir / "inventory.json"
    if not inv_path.exists():
        print(json.dumps({"error": "inventory.json not found"}))
        return 1
    inv = json.loads(inv_path.read_text(encoding="utf-8"))
    q = norm_ws(query).lower()
    if not q:
        print(json.dumps({"matches": []}))
        return 0
    matches = []
    for f in inv.get("files", []):
        cpath = f.get("cache_path")
        if not cpath or not Path(cpath).exists():
            continue
        lines = Path(cpath).read_text(encoding="utf-8").splitlines()
        for idx, line in enumerate(lines):
            m = re.match(r"^\[P(\d+):L(\d+)\]\s?(.*)$", line)
            pno = int(m.group(1)) if m else 1
            lno = int(m.group(2)) if m else idx + 1
            body = m.group(3) if m else line
            # Check single line or 2-line wrapped phrase
            window = body
            end_lno = lno
            if q not in norm_ws(body).lower() and idx + 1 < len(lines):
                m2 = re.match(r"^\[P(\d+):L(\d+)\]\s?(.*)$", lines[idx + 1])
                if m2 and int(m2.group(1)) == pno:
                    window = body + " " + m2.group(3)
                    end_lno = int(m2.group(2))
            if q in norm_ws(window).lower():
                matches.append({
                    "file_id": f["file_id"],
                    "rel_path": f["rel_path"],
                    "page": pno,
                    "line_start": lno,
                    "line_end": end_lno,
                    "excerpt": norm_ws(window)[:300],
                })
                if len(matches) >= limit:
                    break
        if len(matches) >= limit:
            break
    print(json.dumps({"query": query, "count": len(matches), "matches": matches}, ensure_ascii=False, indent=2))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Universal Forensic Intake & Text Cache")
    parser.add_argument("--input", default="/input")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--out", default="/app/output")
    parser.add_argument("--challenge-id", default="unknown")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("intake", help="Scan /input, hash/extract all files, write briefing and checkpoint")

    p_read = sub.add_parser("read", help="Read numbered lines from cached file")
    p_read.add_argument("file_id")
    p_read.add_argument("--start", type=int, default=1)
    p_read.add_argument("--end", type=int, default=150)

    p_dump = sub.add_parser("dump", help="Dump compact numbered text of extracted files")
    p_dump.add_argument("--max-chars", type=int, default=6000)
    p_dump.add_argument("--include-case-json", action="store_true")

    p_find = sub.add_parser("find", help="Search verbatim phrases across cached text")
    p_find.add_argument("query")
    p_find.add_argument("--limit", type=int, default=20)

    args = parser.parse_args(argv)
    if args.cmd == "intake":
        return run_intake(Path(args.input), Path(args.work), Path(args.out), args.challenge_id)
    if args.cmd == "read":
        return run_read(Path(args.work), args.file_id, args.start, args.end)
    if args.cmd == "dump":
        return run_dump(Path(args.work), args.max_chars, not args.include_case_json)
    if args.cmd == "find":
        return run_find(Path(args.work), args.query, args.limit)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
