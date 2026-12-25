#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Zero-Clobber Forensic Toolkit & Domain Verification Engine (v5.0).

Core design:
  - NEVER overwrites or clobbers /app/output/result.json. The Agent authors
    /app/output/result.json directly to match /input/case.json's exact output_contract.
  - Standard library only; gracefully leverages PyMuPDF (fitz), pdftotext, pypdf,
    pdftoppm + tesseract OCR when present in the Harbor container.
  - Subcommands:
      intake             One-shot forensic scan of /input (hashes, perms, duplicates,
                         PDF/DOCX/XLSX/text extraction to [P###:L####] cache, briefing.md).
      summary-all        Compact 1-turn preview of ALL cached files (headings + first lines).
      read               Read exact page or line range from a cached file_id.
      read-batch         Read bounded previews of multiple file_ids in ONE turn.
      find               Literal case-insensitive search across cached files with locators.
      build-kb           (80dd5ddc) Build 6-dim manifest, kb_index.json, and search_kb.py CLI.
      extract-annots     (c050aaed) Extract multi-carrier annotations (JSON/CSV/Zotero + PDF/DOCX),
                         audit anchor drift, build annotation_index.json & query_annotations.py CLI.
      materialize        (666fefb0) Copy readable files into /app/output/organized_library/ with
                         SHA-256 verification and emit standalone rollback_and_apply.py.
      rank-screen        (2dd1f64c) Deterministic 6-factor screening score, tie groups, duplicate
                         version merging, and review.csv/review.md (never clobbers result.json).
      check-prisma       (51977f9b) Reconcile PRISMA 2020 equations & check Boolean query syntax.
      check-constraints  (041f89c5 / Track 5) Deterministic quantitative feasibility/budget math.
      check-trends       (073af7d3) Deterministic annual series, window splits, and method shifts.
      audit              Independent zero-warning forensic audit of /app/output/result.json &
                         companion JSONL files + standalone CLI self-checks + operations.jsonl.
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
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

TOOLKIT_VERSION = "5.0.0"
MAX_TEXT_BYTES = 8 * 1024 * 1024

TEXT_EXTS = {
    ".md", ".markdown", ".txt", ".csv", ".tsv", ".json", ".jsonl",
    ".yaml", ".yml", ".tex", ".bib", ".ris", ".enw", ".nbib",
    ".html", ".htm", ".xml", ".rst", ".py", ".r", ".sh", ".ini", ".cfg", ".log",
}
PDF_EXTS = {".pdf"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def norm_newlines(s: str) -> str:
    return (s or "").replace("\r\n", "\n").replace("\r", "\n")


def norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def norm_cmp(s: str) -> str:
    return norm_ws(s).lower()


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
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(path)


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text.rstrip("\n") + "\n", encoding="utf-8", newline="\n")
    tmp.replace(path)


def write_csv(path: Path, rows: list[dict], cols: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            out = {}
            for c in cols:
                v = r.get(c)
                if isinstance(v, list):
                    out[c] = "; ".join(str(x) for x in v)
                elif isinstance(v, dict):
                    out[c] = json.dumps(v, ensure_ascii=False)
                elif v is None:
                    out[c] = ""
                else:
                    out[c] = v
            w.writerow(out)


def append_op(work_dir: Path, event: dict) -> None:
    p = work_dir / "operations.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({"timestamp": now_iso(), **event}, ensure_ascii=False) + "\n")


def decode_bytes(raw: bytes) -> tuple[str, str, str | None]:
    if len(raw) > MAX_TEXT_BYTES:
        raw = raw[:MAX_TEXT_BYTES]
    for enc in ("utf-8-sig", "utf-8", "gb18030", "cp1252"):
        try:
            return norm_newlines(raw.decode(enc)), enc, None
        except UnicodeDecodeError:
            continue
    return norm_newlines(raw.decode("latin-1", errors="replace")), "latin-1", "latin-1 fallback; verify non-ASCII text"


def extract_docx(path: Path) -> tuple[list[dict], list[dict], str | None]:
    pages, annots = [], []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            lines = []
            if "word/document.xml" in zf.namelist():
                root = ET.fromstring(zf.read("word/document.xml"))
                for elem in root.iter():
                    if elem.tag.rsplit("}", 1)[-1] == "p":
                        txt = "".join(t.text or "" for t in elem.iter() if t.tag.rsplit("}", 1)[-1] == "t")
                        if txt.strip():
                            lines.append(txt.strip())
            if "word/comments.xml" in zf.namelist():
                croot = ET.fromstring(zf.read("word/comments.xml"))
                for c in croot.iter():
                    if c.tag.rsplit("}", 1)[-1] == "comment":
                        cid = c.attrib.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}id") or c.attrib.get("id") or ""
                        author = c.attrib.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}author") or c.attrib.get("author") or ""
                        ctext = "".join(t.text or "" for t in c.iter() if t.tag.rsplit("}", 1)[-1] == "t").strip()
                        if ctext:
                            annots.append({"annotation_id": f"docx-c-{cid}", "type": "margin_note", "page": 1, "author": author, "note": ctext, "quote": "", "source": "docx_comments"})
            pages.append({"page": 1, "text": "\n".join(lines)})
        return pages, annots, None
    except Exception as exc:
        return [], [], f"docx_error: {exc}"


def extract_xlsx(path: Path) -> tuple[list[dict], str | None]:
    pages = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            shared = []
            if "xl/sharedStrings.xml" in zf.namelist():
                sroot = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in sroot.iter():
                    if si.tag.rsplit("}", 1)[-1] == "si":
                        shared.append("".join(t.text or "" for t in si.iter() if t.tag.rsplit("}", 1)[-1] == "t"))
            sheets = sorted(n for n in zf.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
            for idx, sn in enumerate(sheets, 1):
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
                                local = ch.tag.rsplit("}", 1)[-1]
                                if local == "v" and ch.text is not None:
                                    val = shared[int(ch.text)] if (ctype == "s" and ch.text.isdigit() and int(ch.text) < len(shared)) else ch.text
                                elif local == "is":
                                    val = "".join(t.text or "" for t in ch.iter() if t.tag.rsplit("}", 1)[-1] == "t")
                            cells.append(val)
                        if any(x.strip() for x in cells):
                            rows_txt.append("\t".join(cells))
                pages.append({"page": idx, "text": "\n".join(rows_txt)})
        return pages, None
    except Exception as exc:
        return [], f"xlsx_error: {exc}"


def extract_pdf(path: Path, work_dir: Path, file_id: str) -> tuple[list[dict], list[dict], str, str | None]:
    pages, annots, last_err = [], [], None
    try:
        import fitz  # type: ignore
        doc = fitz.open(str(path))
        if doc.is_encrypted:
            doc.close()
            return [], [], "encrypted_pdf", "PDF is password-encrypted"
        tmap = {8: "highlight", 9: "underline", 10: "underline", 11: "underline", 0: "margin_note", 2: "margin_note", 15: "handwritten"}
        for pno in range(len(doc)):
            page = doc[pno]
            pages.append({"page": pno + 1, "text": norm_newlines(page.get_text("text") or "")})
            for ai, annot in enumerate(page.annots() or []):
                ac = annot.type[0] if annot.type else -1
                an = annot.type[1] if annot.type and len(annot.type) > 1 else "unknown"
                nt = tmap.get(ac, an.lower() if an else "unknown")
                info = annot.info or {}
                rect = [round(x, 2) for x in annot.rect] if annot.rect else None
                quote = ""
                try:
                    if annot.vertices:
                        pts = annot.vertices
                        quads = [fitz.Quad(pts[i : i + 4]) for i in range(0, len(pts) - 3, 4)]
                        quote = norm_ws(" ".join(page.get_textbox(q.rect).strip() for q in quads))
                    elif rect and nt in ("highlight", "underline"):
                        quote = norm_ws(page.get_textbox(annot.rect))
                except Exception:
                    quote = ""
                cols = annot.colors or {}
                cval = cols.get("stroke") or cols.get("fill")
                annots.append({
                    "annotation_id": f"{file_id}-p{pno+1}-a{ai+1}", "type": nt, "page": pno + 1,
                    "bbox": rect, "color": [round(c, 3) for c in cval] if isinstance(cval, (list, tuple)) else cval,
                    "author": info.get("title") or "", "quote": quote, "note": norm_ws(info.get("content") or ""), "source": "pymupdf",
                })
        doc.close()
        if sum(len(p["text"].strip()) for p in pages) >= 20:
            return pages, annots, "pymupdf", None
    except ImportError:
        pass
    except Exception as exc:
        last_err = f"pymupdf_error: {exc}"

    if not pages or sum(len(p["text"].strip()) for p in pages) < 20:
        pdftotext = shutil.which("pdftotext")
        if pdftotext:
            try:
                proc = subprocess.run([pdftotext, "-enc", "UTF-8", str(path), "-"], capture_output=True, timeout=45)
                if proc.returncode == 0:
                    txt, _, _ = decode_bytes(proc.stdout)
                    parts = txt.split("\x0c")
                    if parts and not parts[-1].strip():
                        parts = parts[:-1]
                    if sum(len(s.strip()) for s in parts) >= 20:
                        return [{"page": i + 1, "text": s} for i, s in enumerate(parts)], annots, "pdftotext", None
            except Exception as exc:
                last_err = f"pdftotext_error: {exc}"

    if not pages or sum(len(p["text"].strip()) for p in pages) < 20:
        for mod_name in ("pypdf", "PyPDF2"):
            try:
                mod = __import__(mod_name)
                reader = mod.PdfReader(str(path))
                if getattr(reader, "is_encrypted", False):
                    return [], [], "encrypted_pdf", "PDF is password-encrypted"
                tmp = [{"page": i + 1, "text": norm_newlines(pg.extract_text() or "")} for i, pg in enumerate(reader.pages)]
                if sum(len(p["text"].strip()) for p in tmp) >= 20:
                    return tmp, annots, mod_name, None
                if not pages:
                    pages = tmp
                break
            except ImportError:
                continue
            except Exception as exc:
                last_err = f"{mod_name}_error: {exc}"

    pdftoppm, tesseract = shutil.which("pdftoppm"), shutil.which("tesseract")
    if pdftoppm and tesseract:
        ocr_dir = work_dir / "ocr_tmp" / file_id
        ocr_dir.mkdir(parents=True, exist_ok=True)
        try:
            proc = subprocess.run([pdftoppm, "-png", "-r", "150", "-f", "1", "-l", "15", str(path), str(ocr_dir / "page")], capture_output=True, timeout=90)
            if proc.returncode == 0:
                ocr_pages = []
                for idx, img in enumerate(sorted(ocr_dir.glob("page-*.png")), 1):
                    tp = subprocess.run([tesseract, str(img), "stdout", "-l", "chi_sim+eng"], capture_output=True, timeout=45)
                    if tp.returncode != 0:
                        tp = subprocess.run([tesseract, str(img), "stdout", "-l", "eng"], capture_output=True, timeout=45)
                    txt, _, _ = decode_bytes(tp.stdout)
                    ocr_pages.append({"page": idx, "text": txt})
                if sum(len(p["text"].strip()) for p in ocr_pages) >= 15:
                    return ocr_pages, annots, "ocr_tesseract", "Extracted via OCR; verify exact numbers/wording"
        except Exception as exc:
            last_err = f"ocr_error: {exc}"

    return pages, annots, "no_text_layer", last_err or "No extractable text layer"


def parse_output_contract(case: dict) -> dict:
    raw = None
    for k in ("output_contract", "outputContract", "contract"):
        if k in case:
            raw = case[k]
            break
    fields = {}
    if isinstance(raw, dict):
        if isinstance(raw.get("properties"), dict):
            req = set(raw.get("required") or [])
            for fk, fv in raw["properties"].items():
                fields[fk] = {"type": fv.get("type", "any") if isinstance(fv, dict) else str(fv), "required": (fk in req) or (not req)}
        else:
            for fk, fv in raw.items():
                if fk in ("required_files", "files", "artifacts") and isinstance(fv, list):
                    continue
                fields[fk] = {"type": fv.get("type", "object") if isinstance(fv, dict) else (fv if isinstance(fv, str) else type(fv).__name__), "required": True}
    elif isinstance(raw, list):
        for fk in raw:
            if isinstance(fk, str):
                fields[fk] = {"type": "any", "required": True}
    return {"raw": raw, "fields": fields}


def write_numbered_cache(cache_path: Path, pages: list[dict]) -> dict:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    out = []
    for p in pages:
        pno = int(p.get("page", 1))
        for lno, ln in enumerate(norm_newlines(p.get("text", "")).split("\n"), 1):
            out.append(f"[P{pno:03d}:L{lno:04d}] {ln}")
    cache_path.write_text("\n".join(out) + ("\n" if out else ""), encoding="utf-8", newline="\n")
    return {"pages": len(pages), "lines": len(out), "chars": sum(len(p.get("text", "")) for p in pages)}


def cmd_intake(input_dir: Path, work_dir: Path) -> int:
    work_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = work_dir / "text_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    if not (work_dir / "operations.jsonl").exists():
        (work_dir / "operations.jsonl").write_text("", encoding="utf-8")

    case_path = input_dir / "case.json"
    case, case_err = {}, None
    if case_path.exists():
        try:
            case = json.loads(case_path.read_text(encoding="utf-8-sig"))
            if not isinstance(case, dict):
                case_err, case = "case.json root is not a JSON object", {}
        except Exception as exc:
            case_err = f"case.json parse error: {exc}"
    else:
        case_err = f"case.json not found at {case_path}"

    case_id = "unknown"
    for k in ("case_id", "caseId", "id", "case"):
        if isinstance(case.get(k), (str, int)) and str(case[k]).strip():
            case_id = str(case[k]).strip()
            break
    contract = parse_output_contract(case)

    files_meta, all_annots = [], []
    sha_groups = defaultdict(list)
    seq = 0
    for p in (sorted(input_dir.rglob("*"), key=lambda x: x.relative_to(input_dir).as_posix()) if input_dir.exists() else []):
        if p.is_dir():
            continue
        seq += 1
        fid = f"F{seq:03d}"
        rel = p.relative_to(input_dir).as_posix()
        is_sym = p.is_symlink()
        try:
            st = os.lstat(p)
            sz, mode_oct = st.st_size, oct(stat.S_IMODE(st.st_mode))
            readable = os.access(p, os.R_OK) and not is_sym
        except OSError as exc:
            files_meta.append({"file_id": fid, "rel_path": rel, "abs_path": str(p), "ext": p.suffix.lower(), "is_symlink": is_sym, "size_bytes": None, "permissions_octal": None, "readable": False, "sha256": None, "extraction_method": "stat_error", "extraction_warning": str(exc), "cache_path": None, "pages": 0, "lines": 0, "chars": 0})
            continue

        sha, sha_err = (None, "symlink skipped") if is_sym else sha256_file(p)
        if sha:
            sha_groups[sha].append(fid)

        ext = p.suffix.lower()
        pages, annots, method, warn = [], [], "unparsed", sha_err
        if not readable or sha_err:
            method, warn = "permission_denied_or_unreadable", warn or "file not readable"
        elif ext in PDF_EXTS:
            pages, annots, method, warn = extract_pdf(p, work_dir, fid)
        elif ext == ".docx":
            pages, annots, warn = extract_docx(p)
            method = "docx_xml" if not warn else "docx_error"
        elif ext == ".xlsx":
            pages, warn = extract_xlsx(p)
            method = "xlsx_xml" if not warn else "xlsx_error"
        elif ext in TEXT_EXTS or (sz is not None and sz <= 512 * 1024):
            try:
                raw = p.read_bytes()
                if b"\x00" in raw[:4096]:
                    method, warn = "binary_unparsed", "binary file (NUL bytes)"
                else:
                    txt, enc, dec_warn = decode_bytes(raw)
                    parts = txt.split("\x0c") if "\x0c" in txt else [txt]
                    pages = [{"page": i + 1, "text": pt} for i, pt in enumerate(parts)]
                    method, warn = f"text_{enc}", dec_warn
            except OSError as exc:
                method, warn = "read_error", str(exc)

        cpath_str, stats = None, {"pages": 0, "lines": 0, "chars": 0}
        if pages:
            cp = cache_dir / f"{fid}.txt"
            stats = write_numbered_cache(cp, pages)
            cpath_str = str(cp)
        for a in annots:
            a["file_id"], a["rel_path"] = fid, rel
            all_annots.append(a)

        head_txt = " ".join(p_i.get("text", "") for p_i in pages)[:3000]
        doi_m = re.search(r"\b10\.\d{4,9}/[^\s\"'<>)\]]+", head_txt)
        arxiv_m = re.search(r"\barXiv:\s*(\d{4}\.\d{4,5}(?:v\d+)?)", head_txt, re.I)

        files_meta.append({
            "file_id": fid, "rel_path": rel, "abs_path": str(p), "directory": str(Path(rel).parent.as_posix()),
            "filename": p.name, "ext": ext, "is_symlink": is_sym, "size_bytes": sz, "permissions_octal": mode_oct,
            "readable": readable and not bool(sha_err), "sha256": sha, "extraction_method": method,
            "extraction_warning": warn, "cache_path": cpath_str, **stats, "embedded_annotations": len(annots),
            "detected_doi": doi_m.group(0).rstrip(".,;") if doi_m else None,
            "detected_arxiv": arxiv_m.group(1) if arxiv_m else None,
        })
        append_op(work_dir, {"phase": "intake", "action": "extract_file", "file_id": fid, "rel_path": rel, "sha256": sha, "method": method, "pages": stats["pages"], "chars": stats["chars"], "warning": warn})

    byte_dups = [{"sha256": h, "file_ids": fids, "rel_paths": [f["rel_path"] for f in files_meta if f["file_id"] in fids]} for h, fids in sorted(sha_groups.items()) if len(fids) > 1]
    inv = {
        "toolkit_version": TOOLKIT_VERSION, "case_id": case_id, "case_error": case_err, "generated_at": now_iso(),
        "output_contract": contract, "byte_duplicates": byte_dups, "files": files_meta,
        "counts": {"total_files": len(files_meta), "readable": sum(1 for f in files_meta if f["readable"]), "unreadable": sum(1 for f in files_meta if not f["readable"]), "byte_duplicate_groups": len(byte_dups), "embedded_annotations": len(all_annots)},
    }
    atomic_write_json(work_dir / "inventory.json", inv)
    if all_annots:
        atomic_write_json(work_dir / "extracted_annotations.json", all_annots)

    brief = [
        f"# Forensic Intake Briefing — `{case_id}`", "",
        f"- Files: {len(files_meta)} (readable={inv['counts']['readable']}, unreadable={inv['counts']['unreadable']}) | Byte-duplicate groups: {len(byte_dups)} | Embedded PDF/DOCX annotations: {len(all_annots)}",
        f"- `output_contract` required fields: `{list(contract['fields'].keys())}`", "",
        "| ID | Path | Ext | Size | Perms | Method | Pages | Lines | SHA256[:12] | DOI/arXiv | Warning |",
        "|---|---|---|---:|---|---|---:|---:|---|---|---|",
    ]
    for f in files_meta:
        id_cue = f.get("detected_doi") or f.get("detected_arxiv") or ""
        brief.append(f"| {f['file_id']} | `{f['rel_path']}` | {f['ext']} | {f['size_bytes']} | {f['permissions_octal']} | {f['extraction_method']} | {f['pages']} | {f['lines']} | `{(f['sha256'] or '-')[:12]}` | {id_cue[:28]} | {(f['extraction_warning'] or '')[:40]} |")
    if byte_dups:
        brief.extend(["", "## Byte-Identical Duplicates"])
        for g in byte_dups:
            brief.append(f"- `{g['sha256'][:16]}`: {', '.join(g['file_ids'])} ({', '.join(g['rel_paths'])})")
    atomic_write_text(work_dir / "briefing.md", "\n".join(brief))
    print(json.dumps({"ok": case_err is None, "case_id": case_id, "counts": inv["counts"], "contract_fields": list(contract["fields"].keys()), "briefing": str(work_dir / "briefing.md")}, ensure_ascii=False, indent=2))
    return 0 if case_err is None else 2


def cmd_summary_all(work_dir: Path, lines_per_file: int) -> int:
    inv = json.loads((work_dir / "inventory.json").read_text(encoding="utf-8"))
    for f in inv.get("files", []):
        if f["rel_path"] == "case.json":
            continue
        print(f"=== {f['file_id']} | {f['rel_path']} | pages={f['pages']} lines={f['lines']} perms={f['permissions_octal']} sha={(f['sha256'] or '-')[:10]} ===")
        cp = f.get("cache_path")
        if not cp or not Path(cp).exists():
            print(f"[UNREADABLE/NO TEXT: {f['extraction_method']} — {f['extraction_warning']}]")
            continue
        lines = [ln for ln in Path(cp).read_text(encoding="utf-8").splitlines() if re.sub(r"^\[P\d+:L\d+\]\s?", "", ln).strip()]
        for ln in lines[:lines_per_file]:
            print(ln[:180])
        if len(lines) > lines_per_file:
            print(f"... ({len(lines) - lines_per_file} more non-empty lines)")
    return 0


def cmd_read(work_dir: Path, file_id: str, page: int | None, start: int, end: int) -> int:
    cp = work_dir / "text_cache" / f"{file_id}.txt"
    if not cp.exists():
        print(json.dumps({"error": f"file_id not cached: {file_id}"}))
        return 1
    lines = cp.read_text(encoding="utf-8").splitlines()
    if page is not None:
        selected = [ln for ln in lines if ln.startswith(f"[P{page:03d}:")]
        print(f"=== {file_id} page {page} ({len(selected)} lines) ===")
        for ln in selected[:300]:
            print(ln)
        return 0
    s, e = max(1, start), min(len(lines), end)
    print(f"=== {file_id} lines {s}..{e} of {len(lines)} ===")
    for ln in lines[s - 1 : e]:
        print(ln)
    return 0


def cmd_read_batch(work_dir: Path, file_ids: list[str], max_lines: int) -> int:
    inv = json.loads((work_dir / "inventory.json").read_text(encoding="utf-8"))
    by_fid = {f["file_id"]: f for f in inv.get("files", [])}
    for fid in file_ids:
        fm = by_fid.get(fid, {})
        cp = work_dir / "text_cache" / f"{fid}.txt"
        print(f"=== {fid} | {fm.get('rel_path', '?')} | pages={fm.get('pages', 0)} lines={fm.get('lines', 0)} ===")
        if not cp.exists():
            print(f"[NO TEXT CACHE: {fm.get('extraction_method')} / {fm.get('extraction_warning')}]")
            continue
        lines = cp.read_text(encoding="utf-8").splitlines()
        for ln in lines[:max_lines]:
            print(ln)
        if len(lines) > max_lines:
            print(f"... [{len(lines) - max_lines} more lines]")
    return 0


def cmd_find(work_dir: Path, query: str, limit: int) -> int:
    inv = json.loads((work_dir / "inventory.json").read_text(encoding="utf-8"))
    q = norm_cmp(query)
    hits = []
    for f in inv.get("files", []):
        cp = f.get("cache_path")
        if not cp or not Path(cp).exists():
            continue
        lines = Path(cp).read_text(encoding="utf-8").splitlines()
        for i, ln in enumerate(lines):
            m = re.match(r"^\[P(\d+):L(\d+)\]\s?(.*)$", ln)
            pno, lno, body = (int(m.group(1)), int(m.group(2)), m.group(3)) if m else (1, i + 1, ln)
            win, elno = body, lno
            if q not in norm_cmp(body) and i + 1 < len(lines):
                m2 = re.match(r"^\[P(\d+):L(\d+)\]\s?(.*)$", lines[i + 1])
                if m2 and int(m2.group(1)) == pno:
                    win, elno = body + " " + m2.group(3), int(m2.group(2))
            if q in norm_cmp(win):
                hits.append({"file_id": f["file_id"], "rel_path": f["rel_path"], "page": pno, "line_start": lno, "line_end": elno, "excerpt": norm_ws(win)[:260]})
                if len(hits) >= limit:
                    break
        if len(hits) >= limit:
            break
    print(json.dumps({"query": query, "count": len(hits), "matches": hits}, ensure_ascii=False, indent=2))
    return 0


def cmd_build_kb(work_dir: Path, out_dir: Path) -> int:
    inv = json.loads((work_dir / "inventory.json").read_text(encoding="utf-8"))
    docs, blocks = [], []
    work_groups, sha_seen = defaultdict(list), defaultdict(list)
    for f in inv.get("files", []):
        if f["rel_path"] in ("case.json", "task.md"):
            continue
        stem = Path(f["rel_path"]).stem
        vm = re.search(r"(?:^|[_\-\s\.])(?:v|ver|version|rev)[_\-\s]?(\d+(?:\.\d+)?)", stem, re.I)
        ver = f"v{vm.group(1)}" if vm else "v1"
        vnum = int(re.search(r"(\d+)", ver).group(1))
        base = re.sub(r"[_\-\s\.]*(?:v|ver|version|rev)[_\-\s]?\d+(?:\.\d+)?$", "", stem, flags=re.I)
        base = re.sub(r"[_\-\s\.]*(?:copy|dup|duplicate)\d*$", "", base, flags=re.I).lower() or stem.lower()
        d = {
            "file_id": f["file_id"], "rel_path": f["rel_path"], "directory": f["directory"], "file_type": f["ext"],
            "work_id": base, "version": ver, "version_num": vnum, "version_status": "active_latest", "superseded_by": None,
            "duplicate_of": None, "sha256": f["sha256"], "size_bytes": f["size_bytes"],
            "permissions_octal": f["permissions_octal"], "readable": f["readable"],
            "extraction_method": f["extraction_method"], "extraction_warning": f["extraction_warning"],
            "detected_doi": f.get("detected_doi"), "cache_path": f.get("cache_path"),
        }
        docs.append(d); work_groups[base].append(d)
        if f["sha256"]:
            sha_seen[f["sha256"]].append(d)

    for sha, grp in sha_seen.items():
        if len(grp) > 1:
            canon = sorted(grp, key=lambda x: (len(x["rel_path"]), x["file_id"]))[0]
            for d in grp:
                if d["file_id"] != canon["file_id"]:
                    d["duplicate_of"], d["version_status"] = canon["file_id"], "exact_duplicate"

    vgroups = []
    for wid, grp in sorted(work_groups.items()):
        nd = [d for d in grp if d["duplicate_of"] is None]
        if len(nd) > 1:
            ordered = sorted(nd, key=lambda x: (-x["version_num"], x["file_id"]))
            latest = ordered[0]
            for old in ordered[1:]:
                old["version_status"], old["superseded_by"] = "superseded", latest["file_id"]
            vgroups.append({"work_id": wid, "canonical_latest_id": latest["file_id"], "members": [{"file_id": x["file_id"], "version": x["version"], "status": x["version_status"], "rel_path": x["rel_path"]} for x in ordered]})

    for d in docs:
        cp = d.get("cache_path")
        if not d["readable"] or not cp or not Path(cp).exists():
            continue
        cur_sec, cur_p, p_idx, buf = "Body", 1, 0, []

        def flush():
            nonlocal p_idx, buf
            if not buf:
                return
            txt = norm_ws(" ".join(x[2] for x in buf))
            if txt:
                p_idx += 1
                ps, ls, le = buf[0][0], buf[0][1], buf[-1][1]
                sec_c = re.sub(r"[/#]", "-", cur_sec)[:48]
                blocks.append({"file_id": d["file_id"], "rel_path": d["rel_path"], "work_id": d["work_id"], "version": d["version"], "version_status": d["version_status"], "page": ps, "section": cur_sec, "paragraph": p_idx, "line_start": ls, "line_end": le, "locator": f"{d['file_id']}#{d['version']}/p{ps}/§{sec_c}/¶{p_idx}/L{ls}-L{le}", "text": txt})
            buf = []

        for ln in Path(cp).read_text(encoding="utf-8").splitlines():
            m = re.match(r"^\[P(\d+):L(\d+)\]\s?(.*)$", ln)
            if not m:
                continue
            pno, lno, body = int(m.group(1)), int(m.group(2)), m.group(3)
            if pno != cur_p:
                flush(); cur_p = pno
            if not body.strip():
                flush(); continue
            hm = re.match(r"^#{1,4}\s+(.+)$", body.strip())
            if hm:
                flush(); cur_sec = hm.group(1).strip()[:64]; p_idx = 0
                buf.append((pno, lno, body.strip())); flush(); continue
            buf.append((pno, lno, body.strip()))
            if len(buf) >= 12:
                flush()
        flush()

    clean_docs = [{k: v for k, v in d.items() if k != "cache_path"} for d in docs]
    kb = {"schema": "versioned-kb-index/v5", "generated_at": now_iso(), "documents": clean_docs, "version_groups": vgroups, "blocks": blocks}
    atomic_write_json(out_dir / "kb_index.json", kb)
    atomic_write_json(out_dir / "manifest_6dim.json", {"dimensions": ["file_type", "metadata", "directory_hierarchy", "duplicates", "version_lineage", "permissions_and_provenance"], "documents": clean_docs, "version_groups": vgroups})
    write_csv(out_dir / "manifest_6dim.csv", clean_docs, ["file_id", "rel_path", "directory", "file_type", "work_id", "version", "version_status", "superseded_by", "duplicate_of", "permissions_octal", "readable", "extraction_method", "sha256"])
    src_cli = Path(__file__).resolve().parent / "search_kb.py"
    if src_cli.exists():
        shutil.copy2(src_cli, out_dir / "search_kb.py")
    append_op(work_dir, {"phase": "build_kb", "documents": len(clean_docs), "blocks": len(blocks), "version_groups": len(vgroups)})
    print(json.dumps({"ok": True, "documents": len(clean_docs), "blocks": len(blocks), "version_groups": len(vgroups), "cli": str(out_dir / "search_kb.py")}, ensure_ascii=False, indent=2))
    return 0


def cmd_extract_annots(input_dir: Path, work_dir: Path, out_dir: Path) -> int:
    """Multi-carrier annotation extraction + anchor-drift check + standalone query_annotations.py CLI (NEVER clobbers result.json)."""
    inv = json.loads((work_dir / "inventory.json").read_text(encoding="utf-8"))
    case_p = input_dir / "case.json"
    case = json.loads(case_p.read_text(encoding="utf-8-sig")) if case_p.exists() else {}

    # Load per-page text cache
    by_page, by_full = {}, {}
    for f in inv.get("files", []):
        cp = f.get("cache_path")
        if not cp or not Path(cp).exists():
            continue
        pbuf, all_b = defaultdict(list), []
        for ln in Path(cp).read_text(encoding="utf-8").splitlines():
            m = re.match(r"^\[P(\d+):L\d+\]\s?(.*)$", ln)
            pno, body = (int(m.group(1)), m.group(2)) if m else (1, ln)
            pbuf[pno].append(body); all_b.append(body)
        pmap = {p: norm_cmp(" ".join(ls)) for p, ls in pbuf.items()}
        ftxt = norm_cmp(" ".join(all_b))
        for k in (f["file_id"], f["rel_path"], f["filename"]):
            by_page[k], by_full[k] = pmap, ftxt

    raw = []
    for k in ("annotations", "highlights", "notes", "items", "records"):
        if isinstance(case.get(k), list) and case[k]:
            raw.extend(x for x in case[k] if isinstance(x, dict)); break
    for fn in ("annotations.json", "highlights.json", "zotero_annotations.json"):
        p = input_dir / fn
        if p.exists():
            try:
                d = json.loads(p.read_text(encoding="utf-8-sig"))
                if isinstance(d, list): raw.extend(x for x in d if isinstance(x, dict))
                elif isinstance(d, dict) and isinstance(d.get("annotations"), list): raw.extend(x for x in d["annotations"] if isinstance(x, dict))
            except Exception: pass
    for fn in ("annotations.csv", "highlights.csv"):
        p = input_dir / fn
        if p.exists():
            try:
                with open(p, encoding="utf-8-sig", newline="") as fh: raw.extend(dict(r) for r in csv.DictReader(fh))
            except Exception: pass
    ext_p = work_dir / "extracted_annotations.json"
    if ext_p.exists():
        raw.extend(json.loads(ext_p.read_text(encoding="utf-8")))

    tmap = {"highlight": "highlight", "高亮": "highlight", "underline": "underline", "划线": "underline", "margin_note": "margin_note", "页边批注": "margin_note", "批注": "margin_note", "text": "margin_note", "freetext": "margin_note", "handwritten": "handwritten", "手写": "handwritten", "ink": "handwritten", "note": "note", "image": "image"}
    normed = []
    for idx, it in enumerate(raw, 1):
        src = dict(it.get("data")) if isinstance(it.get("data"), dict) else dict(it)
        aid = str(src.get("annotation_id") or src.get("id") or it.get("key") or f"A{idx:03d}")
        doc_ref = str(src.get("document_id") or src.get("document") or it.get("file_id") or it.get("rel_path") or src.get("parentItem") or "unknown")
        rp = src.get("page") if src.get("page") not in (None, "") else src.get("annotationPageLabel")
        pnum = int(re.search(r"(\d+)", str(rp)).group(1)) if (rp not in (None, "") and re.search(r"\d+", str(rp))) else None
        if pnum is None and isinstance(src.get("annotationPosition"), dict) and src["annotationPosition"].get("pageIndex") is not None:
            pnum = int(src["annotationPosition"]["pageIndex"]) + 1
        quote = str(src.get("quote") or src.get("text") or src.get("highlight") or src.get("annotationText") or "")
        note = str(src.get("note") or src.get("comment") or src.get("annotationComment") or "")
        atype = tmap.get(str(src.get("type") or src.get("kind") or src.get("annotationType") or "").strip().lower(), "unknown")
        ev_st, mp = "no_quote", None
        if quote.strip():
            qc = norm_cmp(quote)
            pm = by_page.get(doc_ref)
            if pm is None:
                # Try scanning all cached files
                hit_any = next(((k, p) for k, m in by_page.items() for p, txt in m.items() if qc in txt), None)
                ev_st, mp = ("verified_cross_file", hit_any[1]) if hit_any else ("source_unavailable", None)
            elif pnum is not None and pnum in pm and qc in pm[pnum]:
                ev_st, mp = "verified_same_page", pnum
            else:
                hp = next((p for p, txt in pm.items() if qc in txt), None)
                ev_st, mp = ("page_quote_mismatch" if pnum is not None else "matched_unlocated_page", hp) if hp is not None else ("quote_not_found", None)
        raw_tags = src.get("tags") or []
        if isinstance(raw_tags, str):
            raw_tags = [x.strip() for x in re.split(r"[,;，；]", raw_tags) if x.strip()]
        tags = [re.sub(r"[^0-9a-z\u4e00-\u9fff-]+", "-", (t.get("tag") if isinstance(t, dict) else str(t)).strip().lower()).strip("-") for t in raw_tags]
        tags = [t for t in tags if t]
        normed.append({
            "annotation_id": aid, "document_id": doc_ref, "canonical_document_id": doc_ref, "document_version": str(src.get("version") or "v1"),
            "page": pnum, "page_label": str(rp) if rp not in (None, "") else None, "matched_source_page": mp,
            "anchor_status": "located" if pnum is not None else "unlocated", "evidence_status": ev_st,
            "type": atype, "color": src.get("color") or src.get("annotationColor"), "bbox": src.get("bbox"),
            "quote": quote, "note": note, "tags": tags, "source": src.get("source") or "export",
        })

    idx_obj = {"schema": "annotation-index/v5", "generated_at": now_iso(), "canonical_annotations": normed, "structured_notes": [], "concepts": []}
    atomic_write_json(out_dir / "annotations_normalized.json", normed)
    atomic_write_json(out_dir / "annotation_index.json", idx_obj)
    src_cli = Path(__file__).resolve().parent / "query_annotations.py"
    if src_cli.exists():
        shutil.copy2(src_cli, out_dir / "query_annotations.py")
    append_op(work_dir, {"phase": "extract_annots", "count": len(normed)})
    print(json.dumps({"ok": True, "extracted_annotations": len(normed), "verified_same_page": sum(1 for a in normed if a["evidence_status"] == "verified_same_page"), "drift_or_missing": sum(1 for a in normed if a["evidence_status"] in ("page_quote_mismatch", "quote_not_found") or a["page"] is None)}, ensure_ascii=False, indent=2))
    return 0


def cmd_check_prisma(screening_path: Path) -> int:
    raw = screening_path.read_text(encoding="utf-8-sig").strip()
    rows = json.loads(raw) if raw.startswith("[") else [json.loads(ln) for ln in raw.splitlines() if ln.strip()]
    identified = len(rows)
    dups = sum(1 for r in rows if r.get("is_duplicate") or str(r.get("decision") or r.get("stage1_ta_decision") or "").lower() == "duplicate")
    screened = identified - dups
    non_dup = [r for r in rows if not (r.get("is_duplicate") or str(r.get("decision") or r.get("stage1_ta_decision") or "").lower() == "duplicate")]
    excl_ta = sum(1 for r in non_dup if str(r.get("stage1_ta_decision") or "").lower() == "exclude")
    pend_ta = sum(1 for r in non_dup if str(r.get("stage1_ta_decision") or "").lower() in ("pending", "pending_review", "maybe"))
    ft_pool = [r for r in non_dup if str(r.get("stage1_ta_decision") or "").lower() == "include"]
    ft_assessed = len(ft_pool)
    excl_ft = sum(1 for r in ft_pool if str(r.get("stage2_ft_decision") or "").lower() == "exclude")
    pend_ft = sum(1 for r in ft_pool if str(r.get("stage2_ft_decision") or "").lower() in ("pending", "pending_review", "maybe"))
    included = sum(1 for r in ft_pool if str(r.get("stage2_ft_decision") or "").lower() == "include")
    ok = (identified == dups + screened) and (screened == excl_ta + pend_ta + ft_assessed) and (ft_assessed == excl_ft + pend_ft + included)
    print(json.dumps({"ok": ok, "reconciled": ok, "counts": {"identified": identified, "duplicates_removed": dups, "screened_ta": screened, "excluded_ta": excl_ta, "pending_ta": pend_ta, "fulltext_assessed": ft_assessed, "excluded_ft": excl_ft, "pending_ft": pend_ft, "included": included}}, ensure_ascii=False, indent=2))
    return 0 if ok else 1


def cmd_check_constraints(spec_path: Path) -> int:
    items = json.loads(spec_path.read_text(encoding="utf-8-sig"))
    if isinstance(items, dict):
        items = items.get("constraints") or items.get("quantitative_constraint_checks") or []
    results, violations = [], 0
    for c in items:
        req, lim, op = c.get("required_value"), c.get("available_limit"), str(c.get("operator") or "<=").strip()
        if isinstance(req, (int, float)) and isinstance(lim, (int, float)):
            margin = round(float(lim) - float(req), 4)
            passed = {"<=": req <= lim, "<": req < lim, ">=": req >= lim, ">": req > lim, "==": req == lim}.get(op)
            if passed is False:
                violations += 1
            results.append({**c, "computed_margin": margin, "computed_status": "satisfied" if passed else "violated"})
        else:
            results.append({**c, "computed_margin": None, "computed_status": "insufficient_numeric_inputs"})
    print(json.dumps({"ok": violations == 0, "violations": violations, "checks": results}, ensure_ascii=False, indent=2))
    return 0


def cmd_check_trends(meta_path: Path) -> int:
    items = json.loads(meta_path.read_text(encoding="utf-8-sig"))
    if isinstance(items, dict):
        items = items.get("papers") or items.get("records") or []
    unique = [p for p in items if not p.get("duplicate_of")]
    dated = [p for p in unique if isinstance(p.get("year"), int)]
    years = sorted(p["year"] for p in dated)
    if not years:
        print(json.dumps({"ok": True, "unique_works": len(unique), "dated_works": 0, "annual_series": []}))
        return 0
    lo, hi = years[0], years[-1]
    mid = lo + (hi - lo) // 2
    by_y = Counter(p["year"] for p in dated)
    series = [{"year": y, "count": by_y[y], "share": round(by_y[y] / len(dated), 4)} for y in range(lo, hi + 1)]
    themes = Counter(str(p.get("theme") or p.get("primary_theme") or "unclassified") for p in unique)
    print(json.dumps({"ok": True, "unique_works": len(unique), "dated_works": len(dated), "year_span": [lo, hi], "early_window": [lo, mid], "late_window": [mid + 1, hi] if hi > lo else [lo, hi], "annual_series": series, "theme_counts": dict(themes)}, ensure_ascii=False, indent=2))
    return 0


def cmd_rank_screen(judgments_path: Path, out_dir: Path) -> int:
    """Deterministic 6-factor screening score, tie-group assignment, and review.csv/review.md (NEVER clobbers result.json)."""
    raw = json.loads(judgments_path.read_text(encoding="utf-8-sig"))
    items = raw if isinstance(raw, list) else (raw.get("candidates") or raw.get("judgments") or raw.get("records") or [])
    rel_map = {"direct": 1.0, "indirect": 0.55, "irrelevant": 0.0}
    lbl_ord = {"keep": 0, "maybe": 1, "exclude": 2}
    scored = []
    for r in items:
        lbl = str(r.get("label") or "maybe").lower()
        rel = rel_map.get(str(r.get("relevance") or "indirect").lower(), 0.55)
        des = float(r.get("design_score", 0.80))
        met = float(r.get("method_score", 0.70))
        rec = float(r.get("recency_score", 0.80))
        ev = float(r.get("evidence_score", 0.80))
        meta = float(r.get("metadata_score", 0.85))
        sc = round(100.0 * (0.50 * rel + 0.15 * des + 0.15 * met + 0.08 * rec + 0.07 * ev + 0.05 * meta), 2)
        scored.append({**r, "label": lbl, "computed_score": sc})
    scored.sort(key=lambda x: (lbl_ord.get(x["label"], 1), -x["computed_score"], -(int(x["year"]) if isinstance(x.get("year"), int) else 0), str(x.get("title") or "").lower(), str(x.get("id") or "")))
    tie_counts = Counter((x["label"], x["computed_score"]) for x in scored)
    tie_ids, tseq = {}, 0
    for idx, x in enumerate(scored, 1):
        x["rank"] = idx
        k = (x["label"], x["computed_score"])
        if tie_counts[k] > 1:
            if k not in tie_ids:
                tseq += 1; tie_ids[k] = f"T{tseq:02d}"
            x["tie_group"] = tie_ids[k]
        else:
            x["tie_group"] = None
    write_csv(out_dir / "review.csv", scored, ["rank", "id", "label", "relevance", "sublabel", "computed_score", "tie_group", "duplicate_of", "reason_codes", "title"])
    atomic_write_json(out_dir / "ranked_candidates.json", scored)
    print(json.dumps({"ok": True, "ranked_count": len(scored), "keep": sum(1 for x in scored if x["label"] == "keep"), "maybe": sum(1 for x in scored if x["label"] == "maybe"), "exclude": sum(1 for x in scored if x["label"] == "exclude"), "tie_groups": len(tie_ids)}, ensure_ascii=False, indent=2))
    return 0


def cmd_materialize(work_dir: Path, out_dir: Path, map_path: Path) -> int:
    inv = json.loads((work_dir / "inventory.json").read_text(encoding="utf-8"))
    by_fid, by_rel = {f["file_id"]: f for f in inv.get("files", [])}, {f["rel_path"]: f for f in inv.get("files", [])}
    raw = map_path.read_text(encoding="utf-8-sig")
    items = json.loads(raw) if map_path.suffix.lower() == ".json" else list(csv.DictReader(raw.splitlines()))
    if isinstance(items, dict):
        items = items.get("rename_map") or items.get("records") or items.get("items") or []
    rows_out, copied = [], 0
    for it in items:
        fid = it.get("file_id")
        old_rel = str(it.get("old_rel_path") or it.get("rel_path") or it.get("source") or "").replace("\\", "/").lstrip("./")
        tgt_rel = str(it.get("target_rel_path") or it.get("target") or "").replace("\\", "/").lstrip("./")
        if not tgt_rel:
            continue
        if not tgt_rel.startswith("organized_library/"):
            tgt_rel = f"organized_library/{tgt_rel}"
        src_f = by_fid.get(fid) or by_rel.get(old_rel)
        mat, dest_sha, err = False, "", ""
        if src_f and src_f.get("readable") and Path(src_f["abs_path"]).exists():
            dst = out_dir / tgt_rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_f["abs_path"], dst)
            dest_sha, _ = sha256_file(dst)
            dest_sha = dest_sha or ""
            mat = (dest_sha == (src_f.get("sha256") or dest_sha))
            copied += 1 if mat else 0
            append_op(work_dir, {"phase": "materialize", "source_rel": src_f["rel_path"], "target_rel": tgt_rel, "source_sha256": src_f.get("sha256"), "dest_sha256": dest_sha, "verified": mat})
        else:
            err = "unreadable_or_missing_source"
        rows_out.append({"file_id": (src_f["file_id"] if src_f else (fid or "")), "old_rel_path": (src_f["rel_path"] if src_f else old_rel), "target_rel_path": tgt_rel, "action": it.get("action") or "organize_primary", "materialized": str(mat).lower(), "source_sha256": (src_f.get("sha256") if src_f else "") or "", "dest_sha256": dest_sha, "error": err})
    write_csv(out_dir / "rename_map.csv", rows_out, ["file_id", "old_rel_path", "target_rel_path", "action", "materialized", "source_sha256", "dest_sha256", "error"])
    rb = out_dir / "rollback_and_apply.py"
    rb.write_text(
        '#!/usr/bin/env python3\nimport argparse, csv, hashlib, json\nfrom pathlib import Path\n'
        'def hfile(p):\n    h=hashlib.sha256()\n    with open(p,"rb") as f:\n        for c in iter(lambda:f.read(1<<20),b""): h.update(c)\n    return h.hexdigest()\n'
        'ap=argparse.ArgumentParser()\nap.add_argument("--verify",action="store_true")\nap.add_argument("--rollback",action="store_true")\na=ap.parse_args()\n'
        'root=Path(__file__).resolve().parent\nrows=list(csv.DictReader(open(root/"rename_map.csv",encoding="utf-8")))\n'
        'if a.rollback:\n    n=0\n    for r in rows:\n        if r["materialized"]=="true" and (root/r["target_rel_path"]).exists(): (root/r["target_rel_path"]).unlink(); n+=1\n    print(json.dumps({"ok":True,"removed":n}))\n'
        'else:\n    bad=[]\n    n=0\n    for r in rows:\n        if r["materialized"]!="true": continue\n        p=root/r["target_rel_path"]; n+=1\n        if not p.exists() or (r["source_sha256"] and hfile(p)!=r["source_sha256"]): bad.append(r["target_rel_path"])\n    print(json.dumps({"ok":not bad,"checked":n,"mismatches":bad}))\n    raise SystemExit(0 if not bad else 1)\n',
        encoding="utf-8", newline="\n",
    )
    print(json.dumps({"ok": True, "materialized_files": copied, "total_entries": len(rows_out), "rollback_script": str(rb)}, ensure_ascii=False, indent=2))
    return 0


def cmd_audit(input_dir: Path, work_dir: Path, out_dir: Path) -> int:
    errors, warnings, checks = [], [], {}
    case_path = input_dir / "case.json"
    case = json.loads(case_path.read_text(encoding="utf-8-sig")) if case_path.exists() else {}
    exp_cid = None
    for k in ("case_id", "caseId", "id", "case"):
        if isinstance(case.get(k), (str, int)) and str(case[k]).strip():
            exp_cid = str(case[k]).strip()
            break
    contract = parse_output_contract(case)

    res_path = out_dir / "result.json"
    if not res_path.exists():
        errors.append("missing /app/output/result.json")
        rep = {"ok": False, "zero_warnings": False, "audited_at": now_iso(), "errors": errors, "warnings": warnings, "checks": checks}
        atomic_write_json(out_dir / "audit_report.json", rep)
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 1
    try:
        res = json.loads(res_path.read_text(encoding="utf-8"))
        if not isinstance(res, dict):
            errors.append("result.json root is not an object"); res = {}
    except Exception as exc:
        errors.append(f"result.json JSON parse error: {exc}"); res = {}

    if exp_cid and str(res.get("case_id")) != str(exp_cid):
        errors.append(f"case_id mismatch: expected '{exp_cid}', got '{res.get('case_id')}'")
    missing_keys = [fk for fk, fm in contract["fields"].items() if fm.get("required") and fk not in res]
    if missing_keys:
        errors.append(f"missing required output_contract fields: {missing_keys}")
    checks["missing_contract_fields"] = missing_keys

    for k, v in res.items():
        if isinstance(v, str) and v.strip().upper() in ("TODO", "TBD", "PLACEHOLDER"):
            errors.append(f"field '{k}' contains placeholder '{v}'")
    if res.get("live_search") is True:
        errors.append("live_search=true is forbidden on finite snapshots")
    if res.get("global_novelty_claim") is True or res.get("field_wide") is True:
        errors.append("global_novelty_claim=true / field_wide=true is forbidden on bounded corpora")
    if res.get("dual_human_screening") is True:
        errors.append("dual_human_screening=true is forbidden for automated Skill execution")

    by_id, by_page, corpus = {}, {}, []
    inv_p = work_dir / "inventory.json"
    if inv_p.exists():
        inv = json.loads(inv_p.read_text(encoding="utf-8"))
        for f in inv.get("files", []):
            cp = f.get("cache_path")
            if cp and Path(cp).exists():
                pbuf, bodies = defaultdict(list), []
                for ln in Path(cp).read_text(encoding="utf-8").splitlines():
                    m = re.match(r"^\[P(\d+):L\d+\]\s?(.*)$", ln)
                    pno, body = (int(m.group(1)), m.group(2)) if m else (1, ln)
                    pbuf[pno].append(body); bodies.append(body)
                txt = norm_cmp(" ".join(bodies))
                pmap = {p: norm_cmp(" ".join(ls)) for p, ls in pbuf.items()}
                by_id[f["file_id"]] = by_id[f["rel_path"]] = txt
                by_page[f["file_id"]] = by_page[f["rel_path"]] = pmap
                corpus.append(txt)
    if case_path.exists():
        corpus.append(norm_cmp(case_path.read_text(encoding="utf-8-sig")))
    corpus_all = "\n".join(corpus)

    quotes_checked, quotes_ok, bad_quotes = 0, 0, []

    def walk_quotes(obj, pth="result"):
        nonlocal quotes_checked, quotes_ok
        if isinstance(obj, dict):
            q = obj.get("quote")
            if isinstance(q, str) and len(q.strip()) >= 10 and obj.get("verified") is not False:
                quotes_checked += 1
                qn = norm_cmp(q)
                fid, pno = obj.get("file_id") or obj.get("rel_path"), obj.get("page")
                hit = False
                if fid and fid in by_id:
                    if isinstance(pno, int) and pno in by_page.get(fid, {}) and qn in by_page[fid][pno]:
                        hit = True
                    elif qn in by_id[fid]:
                        hit = True
                        if isinstance(pno, int) and by_page.get(fid):
                            warnings.append(f"{pth}: quote found in {fid} but on different page than declared p{pno}")
                if not hit and qn in corpus_all:
                    hit = True
                if hit:
                    quotes_ok += 1
                else:
                    bad_quotes.append({"path": pth, "file_id": fid, "quote": q[:80]})
            for k, v in obj.items():
                walk_quotes(v, f"{pth}.{k}")
        elif isinstance(obj, list):
            for i, it in enumerate(obj):
                walk_quotes(it, f"{pth}[{i}]")

    walk_quotes(res)
    for jl in ("evidence.jsonl", "claims.jsonl", "screening.jsonl"):
        jp = out_dir / jl
        if jp.exists():
            for idx, ln in enumerate(jp.read_text(encoding="utf-8").splitlines(), 1):
                if ln.strip():
                    try:
                        walk_quotes(json.loads(ln), f"{jl}:{idx}")
                    except Exception as exc:
                        errors.append(f"invalid JSONL {jl}:{idx}: {exc}")

    if bad_quotes:
        warnings.append(f"{len(bad_quotes)} quote(s) not matched verbatim in text cache; replace with exact substring or mark verified=false")
    checks["quotes_checked"], checks["quotes_verified"], checks["unmatched_quotes"] = quotes_checked, quotes_ok, bad_quotes[:10]

    for cli_name, flag in (("search_kb.py", "--self-check"), ("query_annotations.py", "--self-check"), ("rollback_and_apply.py", "--verify")):
        cp = out_dir / cli_name
        if cp.exists():
            proc = subprocess.run([sys.executable, str(cp), flag], capture_output=True, text=True)
            if proc.returncode != 0:
                errors.append(f"{cli_name} {flag} failed: {proc.stdout} {proc.stderr}")
            else:
                checks[f"{cli_name}_ok"] = True

    ops_src, ops_dst = work_dir / "operations.jsonl", out_dir / "operations.jsonl"
    if ops_src.exists() and ops_src.resolve() != ops_dst.resolve():
        shutil.copy2(ops_src, ops_dst)
    checks["operations_log_present"] = ops_dst.exists()

    rep = {"ok": len(errors) == 0, "zero_warnings": len(warnings) == 0, "audited_at": now_iso(), "errors": errors, "warnings": warnings, "checks": checks}
    atomic_write_json(out_dir / "audit_report.json", rep)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Zero-Clobber Forensic Toolkit v5.0")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("intake")
    ps = sub.add_parser("summary-all")
    ps.add_argument("--lines", type=int, default=20)
    pr = sub.add_parser("read")
    pr.add_argument("file_id")
    pr.add_argument("--page", type=int, default=None)
    pr.add_argument("--start", type=int, default=1)
    pr.add_argument("--end", type=int, default=150)
    prb = sub.add_parser("read-batch")
    prb.add_argument("file_ids", nargs="+")
    prb.add_argument("--max-lines", type=int, default=90)
    pf = sub.add_parser("find")
    pf.add_argument("query")
    pf.add_argument("--limit", type=int, default=20)
    sub.add_parser("build-kb")
    sub.add_parser("extract-annots")
    pm = sub.add_parser("materialize")
    pm.add_argument("--map", required=True)
    prs = sub.add_parser("rank-screen")
    prs.add_argument("--judgments", required=True)
    pp = sub.add_parser("check-prisma")
    pp.add_argument("--screening", required=True)
    pc = sub.add_parser("check-constraints")
    pc.add_argument("--spec", required=True)
    pt = sub.add_parser("check-trends")
    pt.add_argument("--meta", required=True)
    sub.add_parser("audit")

    args = ap.parse_args(argv)
    in_arg = Path(args.input)
    in_dir = in_arg.parent if in_arg.is_file() else in_arg
    w_dir, o_dir = Path(args.work), Path(args.out)

    if args.cmd == "intake": return cmd_intake(in_dir, w_dir)
    if args.cmd == "summary-all": return cmd_summary_all(w_dir, args.lines)
    if args.cmd == "read": return cmd_read(w_dir, args.file_id, args.page, args.start, args.end)
    if args.cmd == "read-batch": return cmd_read_batch(w_dir, args.file_ids, args.max_lines)
    if args.cmd == "find": return cmd_find(w_dir, args.query, args.limit)
    if args.cmd == "build-kb": return cmd_build_kb(w_dir, o_dir)
    if args.cmd == "extract-annots": return cmd_extract_annots(in_dir, w_dir, o_dir)
    if args.cmd == "materialize": return cmd_materialize(w_dir, o_dir, Path(args.map))
    if args.cmd == "rank-screen": return cmd_rank_screen(Path(args.judgments), o_dir)
    if args.cmd == "check-prisma": return cmd_check_prisma(Path(args.screening))
    if args.cmd == "check-constraints": return cmd_check_constraints(Path(args.spec))
    if args.cmd == "check-trends": return cmd_check_trends(Path(args.meta))
    if args.cmd == "audit": return cmd_audit(in_dir, w_dir, o_dir)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
