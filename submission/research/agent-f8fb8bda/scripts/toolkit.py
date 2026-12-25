#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Zero-Clobber Forensic Intake, Search, Deterministic Helper & Auditor Toolkit (v3.0).

Design principles:
  - NEVER overwrites or clobbers /app/output/result.json. DeepSeek Harness authors
    /app/output/result.json directly to match the exact output_contract of /input/case.json
    and /input/task.md.
  - Standard library only; gracefully uses PyMuPDF (fitz), pdftotext, pypdf,
    pdftoppm + tesseract OCR when available in the runtime container.
  - Subcommands:
      intake      Scan /input, hash/stat all files, extract [P###:L####] text cache
                  + embedded PDF/DOCX annotations into /app/work/, write briefing.md
                  and operations.jsonl.
      read        Read exact page or line range from a cached file_id.
      find        Case-insensitive literal search across cached files with locators.
      materialize (Library track) Copy verified readable files into /app/output/organized_library/
                  from a rename map JSON/CSV and emit standalone rollback_and_apply.py.
      audit       Independently verify /app/output/result.json (case_id, output_contract,
                  verbatim quote anchors, evidence/claim links, overclaiming guardrails)
                  and copy operations.jsonl to /app/output/operations.jsonl.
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
import zipfile
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

TOOLKIT_VERSION = "3.0.0"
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
    pages: list[dict] = []
    annots: list[dict] = []
    last_err = None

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
            sz = st.st_size
            mode_oct = oct(stat.S_IMODE(st.st_mode))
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

        files_meta.append({
            "file_id": fid, "rel_path": rel, "abs_path": str(p), "directory": str(Path(rel).parent.as_posix()),
            "filename": p.name, "ext": ext, "is_symlink": is_sym, "size_bytes": sz, "permissions_octal": mode_oct,
            "readable": readable and not bool(sha_err), "sha256": sha, "extraction_method": method,
            "extraction_warning": warn, "cache_path": cpath_str, **stats, "embedded_annotations": len(annots),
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
        f"# Forensic Intake Briefing — `{case_id}`",
        "",
        f"- Files: {len(files_meta)} (readable={inv['counts']['readable']}, unreadable={inv['counts']['unreadable']}) | Byte-duplicate groups: {len(byte_dups)} | Embedded PDF/DOCX annotations: {len(all_annots)}",
        f"- `output_contract` required fields: `{list(contract['fields'].keys())}`",
        "",
        "| ID | Path | Ext | Size | Perms | Method | Pages | Lines | SHA256[:12] | Warning |",
        "|---|---|---|---:|---|---|---:|---:|---|---|",
    ]
    for f in files_meta:
        brief.append(f"| {f['file_id']} | `{f['rel_path']}` | {f['ext']} | {f['size_bytes']} | {f['permissions_octal']} | {f['extraction_method']} | {f['pages']} | {f['lines']} | `{(f['sha256'] or '-')[:12]}` | {(f['extraction_warning'] or '')[:50]} |")
    if byte_dups:
        brief.extend(["", "## Byte-Identical Duplicates"])
        for g in byte_dups:
            brief.append(f"- `{g['sha256'][:16]}`: {', '.join(g['file_ids'])} ({', '.join(g['rel_paths'])})")
    atomic_write_text(work_dir / "briefing.md", "\n".join(brief))

    print(json.dumps({"ok": case_err is None, "case_id": case_id, "counts": inv["counts"], "contract_fields": list(contract["fields"].keys()), "briefing": str(work_dir / "briefing.md")}, ensure_ascii=False, indent=2))
    return 0 if case_err is None else 2


def cmd_read(work_dir: Path, file_id: str, page: int | None, start: int, end: int) -> int:
    cp = work_dir / "text_cache" / f"{file_id}.txt"
    if not cp.exists():
        print(json.dumps({"error": f"file_id not cached: {file_id}"}))
        return 1
    lines = cp.read_text(encoding="utf-8").splitlines()
    if page is not None:
        prefix = f"[P{page:03d}:"
        selected = [ln for ln in lines if ln.startswith(prefix)]
        print(f"=== {file_id} page {page} ({len(selected)} lines) ===")
        for ln in selected[:300]:
            print(ln)
        return 0
    s, e = max(1, start), min(len(lines), end)
    print(f"=== {file_id} lines {s}..{e} of {len(lines)} ===")
    for ln in lines[s - 1 : e]:
        print(ln)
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


def cmd_materialize(work_dir: Path, out_dir: Path, map_path: Path) -> int:
    """Safely copy files listed in a rename plan JSON/CSV into /app/output/organized_library/ and generate rollback_and_apply.py."""
    inv = json.loads((work_dir / "inventory.json").read_text(encoding="utf-8"))
    by_fid = {f["file_id"]: f for f in inv.get("files", [])}
    by_rel = {f["rel_path"]: f for f in inv.get("files", [])}

    raw = map_path.read_text(encoding="utf-8-sig")
    items = json.loads(raw) if map_path.suffix.lower() == ".json" else list(csv.DictReader(raw.splitlines()))
    if isinstance(items, dict):
        items = items.get("rename_map") or items.get("records") or items.get("items") or []

    rows_out = []
    copied = 0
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
        rows_out.append({
            "file_id": (src_f["file_id"] if src_f else (fid or "")),
            "old_rel_path": (src_f["rel_path"] if src_f else old_rel),
            "target_rel_path": tgt_rel,
            "action": it.get("action") or "organize_primary",
            "materialized": str(mat).lower(),
            "source_sha256": (src_f.get("sha256") if src_f else "") or "",
            "dest_sha256": dest_sha,
            "error": err,
        })

    # Write rename_map.csv + standalone rollback_and_apply.py
    rm_path = out_dir / "rename_map.csv"
    with open(rm_path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["file_id", "old_rel_path", "target_rel_path", "action", "materialized", "source_sha256", "dest_sha256", "error"])
        w.writeheader()
        w.writerows(rows_out)

    rb = out_dir / "rollback_and_apply.py"
    rb.write_text(
        '#!/usr/bin/env python3\n'
        'import argparse, csv, hashlib, json\nfrom pathlib import Path\n'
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
    errors, warnings = [], []
    checks = {}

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
        rep = {"ok": False, "audited_at": now_iso(), "errors": errors, "warnings": warnings, "checks": checks}
        atomic_write_json(out_dir / "audit_report.json", rep)
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 1

    try:
        res = json.loads(res_path.read_text(encoding="utf-8"))
        if not isinstance(res, dict):
            errors.append("result.json root is not an object")
            res = {}
    except Exception as exc:
        errors.append(f"result.json JSON parse error: {exc}")
        res = {}

    if exp_cid and str(res.get("case_id")) != str(exp_cid):
        errors.append(f"case_id mismatch: expected '{exp_cid}', got '{res.get('case_id')}'")

    missing_keys = [fk for fk, fm in contract["fields"].items() if fm.get("required") and fk not in res]
    if missing_keys:
        errors.append(f"missing required output_contract fields: {missing_keys}")
    checks["missing_contract_fields"] = missing_keys

    # Load text cache for verbatim quote verification
    by_id, corpus = {}, []
    inv_p = work_dir / "inventory.json"
    if inv_p.exists():
        inv = json.loads(inv_p.read_text(encoding="utf-8"))
        for f in inv.get("files", []):
            cp = f.get("cache_path")
            if cp and Path(cp).exists():
                bodies = [re.sub(r"^\[P\d+:L\d+\]\s?", "", ln) for ln in Path(cp).read_text(encoding="utf-8").splitlines()]
                txt = norm_cmp(" ".join(bodies))
                by_id[f["file_id"]] = txt
                by_id[f["rel_path"]] = txt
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
                fid = obj.get("file_id") or obj.get("rel_path")
                if (fid and fid in by_id and qn in by_id[fid]) or (qn in corpus_all):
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
        warnings.append(f"{len(bad_quotes)} quote(s) did not match verbatim in text cache; verify or fix wording")
    checks["quotes_checked"] = quotes_checked
    checks["quotes_verified"] = quotes_ok
    checks["unmatched_quotes"] = bad_quotes[:10]

    # Copy operations.jsonl into /app/output/
    ops_src, ops_dst = work_dir / "operations.jsonl", out_dir / "operations.jsonl"
    if ops_src.exists() and ops_src.resolve() != ops_dst.resolve():
        shutil.copy2(ops_src, ops_dst)
    checks["operations_log_present"] = ops_dst.exists()

    rep = {"ok": len(errors) == 0, "audited_at": now_iso(), "errors": errors, "warnings": warnings, "checks": checks}
    atomic_write_json(out_dir / "audit_report.json", rep)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Zero-Clobber Forensic Toolkit v3.0")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("intake")
    pr = sub.add_parser("read")
    pr.add_argument("file_id")
    pr.add_argument("--page", type=int, default=None)
    pr.add_argument("--start", type=int, default=1)
    pr.add_argument("--end", type=int, default=150)

    pf = sub.add_parser("find")
    pf.add_argument("query")
    pf.add_argument("--limit", type=int, default=20)

    pm = sub.add_parser("materialize")
    pm.add_argument("--map", required=True)

    sub.add_parser("audit")

    args = ap.parse_args(argv)
    in_arg = Path(args.input)
    in_dir = in_arg.parent if in_arg.is_file() else in_arg
    w_dir, o_dir = Path(args.work), Path(args.out)

    if args.cmd == "intake":
        return cmd_intake(in_dir, w_dir)
    if args.cmd == "read":
        return cmd_read(w_dir, args.file_id, args.page, args.start, args.end)
    if args.cmd == "find":
        return cmd_find(w_dir, args.query, args.limit)
    if args.cmd == "materialize":
        return cmd_materialize(w_dir, o_dir, Path(args.map))
    if args.cmd == "audit":
        return cmd_audit(in_dir, w_dir, o_dir)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
