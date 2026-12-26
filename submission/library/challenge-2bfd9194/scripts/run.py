#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Ingest, repair, version-link, index, archive, and query a finite research document library (v2.0).

Supports:
  - Multi-format extraction (PDF via PyMuPDF/pdftotext/pypdf, DOCX, XLSX, CSV/TSV, JSON/YAML/BibTeX, MD/TXT/LaTeX).
  - Real files, aliases, administrative version notes, permission/quarantine handling, and declared-vs-actual audits.
  - Content-addressed SHA-256 immutable archive + standalone verification/rollback CLI (rollback_archive.py).
  - Full-text + metadata + alias + version-aware library index + standalone search CLI (search_library.py).
  - Workorder execution (searches, questions, recovery/index operations) + guarded --enrich / --decisions merge.
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import search_library as SL  # noqa: E402
import skillkit as K  # noqa: E402

CHALLENGE_ID = "challenge-2bfd9194"
META_FIELDS = (
    "title", "authors", "year", "doi", "venue", "project",
    "instrument", "version_label", "status", "tags",
)

TITLE_KEYS = ("title", "paper_title", "document_title", "doc_title", "name")
AUTHOR_KEYS = ("authors", "author", "creator", "creators", "byline", "owner")
YEAR_KEYS = ("year", "publication_year", "published_year", "date", "created_year")
DOI_KEYS = ("doi", "DOI")
PROJECT_KEYS = ("project", "project_id", "grant", "study", "dataset", "topic")
INSTRUMENT_KEYS = ("instrument", "device", "equipment", "model", "platform")
VERSION_KEYS = ("version", "version_label", "revision", "rev", "edition")


def clean_year(value):
    if value is None:
        return None
    m = re.search(r"(19|20)\d{2}", str(value))
    return int(m.group(0)) if m else None


def as_authors(value):
    if value is None:
        return None
    if isinstance(value, list):
        out = []
        for v in value:
            if isinstance(v, dict):
                nm = v.get("name") or " ".join(x for x in (v.get("given"), v.get("family")) if x)
                if nm.strip():
                    out.append(nm.strip())
            elif str(v).strip():
                out.append(str(v).strip())
        return out or None
    text = str(value).strip()
    if not text:
        return None
    parts = re.split(r"[;；]", text) if re.search(r"[;；]", text) else re.split(r",|\band\b|、", text)
    out = [p.strip() for p in parts if p.strip()]
    return out or None


def norm_doi(value):
    if not value:
        return None
    doi = str(value).strip().lower()
    doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi)
    doi = re.sub(r"^doi:\s*", "", doi, flags=re.I)
    return doi.rstrip(".,;) ") or None


def strip_version_markers(name: str) -> str:
    stem = Path(name).stem
    s = K.norm_key(stem)
    s = re.sub(r"\s*[\(\[]\s*\d+\s*[\)\]]\s*$", "", s)
    s = re.sub(r"\s*[-_ ]?(copy|dup|duplicate|副本|拷贝|备份)\d*\s*$", "", s)
    s = re.sub(r"\s*[-_ ]?v(?:er(?:sion)?|rev)?\s*\d+(?:[._]\d+)*[a-z]?\s*$", "", s)
    s = re.sub(r"\s*[-_ ]?(final|draft|revised|clean|annotated|old|new|初稿|草稿|修订|修订版|终稿|修改稿|定稿)\d*\s*$", "", s)
    s = re.sub(r"\s*[-_ ]?(19|20)\d{2}[-_.]?\d{2}[-_.]?\d{2}\s*$", "", s)
    s = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", s)
    return s


def filename_metadata(path: Path) -> dict:
    stem = path.stem
    out = {}
    m = re.search(r"(?<!\d)((?:19|20)\d{2})(?!\d)", stem)
    if m:
        out["year"] = int(m.group(1))
    m = re.search(r"\b(10\.\d{4,9}/[^\s,;]+)", stem, re.I)
    if m:
        out["doi"] = norm_doi(m.group(1))
    m = re.search(r"(?:^|[_\- ])v(?:er(?:sion)?|rev)?\s*(\d+(?:\.\d+)*)", stem, re.I)
    if m:
        out["version_label"] = m.group(1)
    elif re.search(r"(?:初稿|draft)", stem, re.I):
        out["version_hint"] = "draft"
    elif re.search(r"(?:终稿|定稿|final)", stem, re.I):
        out["version_hint"] = "final"
    if re.search(r"补充|supplement|supp", stem, re.I):
        out["kind_hint"] = "supplement"
    return out


def content_metadata(text: str, doc_props: dict | None = None) -> dict:
    out = {}
    props = doc_props or {}
    if props.get("title") and len(str(props["title"]).strip()) >= 3:
        out["title"] = str(props["title"]).strip()
    if props.get("creator") or props.get("author"):
        out["authors"] = props.get("creator") or props.get("author")
    for dk in ("creationDate", "modDate", "created", "modified"):
        if props.get(dk) and "year" not in out:
            yr = clean_year(props[dk])
            if yr:
                out["year"] = yr
    if not text:
        return out
    head = "\n".join(text.split("\n")[:60])
    if head.lstrip().startswith("---"):
        s_head = head.lstrip()
        end = s_head.find("\n---", 3)
        if end != -1:
            for line in s_head[3:end].split("\n"):
                if ":" in line:
                    key, val = line.split(":", 1)
                    key = key.strip().lower()
                    val = val.strip().strip('"').strip("'")
                    if key in ("title", "year", "date", "authors", "author", "doi",
                               "journal", "venue", "project", "instrument", "version", "tags") and val:
                        out[key] = val
    # Key-value metadata headers in plain text / markdown / BibTeX
    for pat, target in (
        (r"^\s*(?:Title|标题|题目)\s*[:：]\s*(.+)$", "title"),
        (r"^\s*(?:Authors?|作者)\s*[:：]\s*(.+)$", "authors"),
        (r"^\s*(?:Year|Date|年份|日期)\s*[:：]\s*(.+)$", "year"),
        (r"^\s*(?:Project|项目(?:编号|号)?|课题)\s*[:：]\s*(.+)$", "project"),
        (r"^\s*(?:Instrument|Device|仪器(?:型号)?|设备)\s*[:：]\s*(.+)$", "instrument"),
        (r"^\s*(?:Version|版本)\s*[:：]\s*(.+)$", "version"),
    ):
        if target not in out:
            m = re.search(pat, head, re.I | re.M)
            if m and m.group(1).strip():
                out[target] = m.group(1).strip()
    m_bib_title = re.search(r"\btitle\s*=\s*[\{\"]([^\}\"]+)[\}\"]", head, re.I)
    if m_bib_title and "title" not in out:
        out["title"] = K.norm_ws(m_bib_title.group(1))
    m_h1 = re.search(r"^\s*#\s+(.+)$", head, re.M)
    if m_h1 and "title" not in out:
        out["title"] = m_h1.group(1).strip()
    if "title" not in out:
        # First non-empty substantive line of PDF/text if reasonable title length
        for ln in head.splitlines()[:10]:
            s = ln.strip()
            if 8 <= len(s) <= 180 and not s.startswith(("{", "[", "http", "DOI:", "doi:")):
                if not re.match(r"^[\d\W]+$", s):
                    out["title_candidate"] = s
                    break
    if "doi" not in out:
        m = re.search(r"\b(10\.\d{4,9}/[^\s\"'<>)\],;]+)", head, re.I)
        if m:
            out["doi"] = norm_doi(m.group(1))
    if "year" not in out:
        m = re.search(r"(?<!\d)((?:19|20)\d{2})(?!\d)", head)
        if m:
            out["year"] = int(m.group(1))
    return out


def collect_declared_and_admin(case: dict, input_dir: Path) -> dict:
    """Collect declared records, alias mappings, and administrative version notes."""
    records = K.as_records(
        case,
        ("files", "documents", "items", "materials", "library", "file_manifest", "records"),
        nested_keys=("batches", "collections", "folders"),
    )
    declared_map: dict[str, tuple[int, dict]] = {}
    declared_paths: set[str] = set()
    for i, rec in enumerate(records):
        raw = K.first_value(rec, ("path", "file", "filepath", "source_path", "rel_path", "filename", "name"))
        if not raw:
            continue
        key = str(raw).replace("\\", "/").lstrip("./")
        declared_map[key] = (i, rec)
        declared_paths.add(key)
        declared_paths.add(Path(key).name)

    # Sidecars: *.meta.json, metadata.json, aliases.json, version_notes.json
    sidecars: dict[str, dict] = {}
    for path in sorted(input_dir.rglob("*.meta.json")) if input_dir.exists() else []:
        try:
            rel_base = K.relative_posix(path, input_dir)[:-10]
            obj = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(obj, dict):
                sidecars[rel_base] = obj
                sidecars[path.name[:-10]] = obj
        except Exception:
            continue

    for sname in ("metadata.json",):
        p = input_dir / sname
        if p.exists() and sname not in declared_paths:
            try:
                data = json.loads(p.read_text(encoding="utf-8-sig"))
                if isinstance(data, dict):
                    for k, v in data.items():
                        if isinstance(v, dict):
                            sidecars.setdefault(str(k).replace("\\", "/").lstrip("./"), v)
                elif isinstance(data, list):
                    for item in data:
                        if isinstance(item, dict):
                            rk = K.first_value(item, ("path", "file", "filename", "name", "id"))
                            if rk:
                                sidecars.setdefault(str(rk).replace("\\", "/").lstrip("./"), item)
            except Exception:
                pass

    # Aliases & administrative version notes
    aliases_raw = []
    for k in ("aliases", "file_aliases", "alias_map", "name_mappings"):
        val = case.get(k)
        if val:
            aliases_raw.append(val)
    ap = input_dir / "aliases.json"
    if ap.exists() and "aliases.json" not in declared_paths:
        try:
            aliases_raw.append(json.loads(ap.read_text(encoding="utf-8-sig")))
        except Exception:
            pass

    alias_by_target: dict[str, list[str]] = {}
    for block in aliases_raw:
        if isinstance(block, dict):
            for k, v in block.items():
                k_clean = str(k).replace("\\", "/").lstrip("./")
                if isinstance(v, list):
                    for a in v:
                        alias_by_target.setdefault(k_clean, []).append(str(a))
                elif isinstance(v, str):
                    # Could be alias -> target or target -> alias; record symmetrically for lookup
                    v_clean = v.replace("\\", "/").lstrip("./")
                    alias_by_target.setdefault(v_clean, []).append(k_clean)
                    alias_by_target.setdefault(k_clean, []).append(v_clean)
        elif isinstance(block, list):
            for entry in block:
                if isinstance(entry, dict):
                    tgt = K.first_value(entry, ("canonical", "target", "path", "file", "current", "file_id"))
                    als = entry.get("aliases") or entry.get("former_names") or entry.get("alias")
                    if tgt and als:
                        t_clean = str(tgt).replace("\\", "/").lstrip("./")
                        alist = als if isinstance(als, list) else [als]
                        for a in alist:
                            alias_by_target.setdefault(t_clean, []).append(str(a))

    admin_notes = []
    for k in ("administrative_notes", "version_notes", "admin_notes", "notes", "history_notes", "repair_notes"):
        v = case.get(k)
        if isinstance(v, list):
            admin_notes.extend(v)
        elif isinstance(v, dict):
            admin_notes.append(v)
        elif isinstance(v, str) and v.strip():
            admin_notes.append({"note": v.strip()})
    vnp = input_dir / "version_notes.json"
    if vnp.exists() and "version_notes.json" not in declared_paths:
        try:
            vn_obj = json.loads(vnp.read_text(encoding="utf-8-sig"))
            if isinstance(vn_obj, list):
                admin_notes.extend(vn_obj)
            elif isinstance(vn_obj, dict):
                admin_notes.append(vn_obj)
        except Exception:
            pass

    return {
        "declared_map": declared_map,
        "declared_paths": declared_paths,
        "sidecars": sidecars,
        "alias_by_target": alias_by_target,
        "admin_notes": admin_notes,
    }


def merge_metadata(path: Path, rel: str, declared: dict, sidecar: dict,
                   text: str, doc_props: dict | None = None):
    meta = {k: None for k in META_FIELDS}
    prov = {}
    fname = filename_metadata(path)
    content = content_metadata(text, doc_props)

    sources = [
        ("declared", declared or {}),
        ("sidecar", sidecar or {}),
        ("content", content),
        ("filename", fname),
    ]
    key_map = {
        "title": TITLE_KEYS,
        "authors": AUTHOR_KEYS,
        "year": YEAR_KEYS,
        "doi": DOI_KEYS,
        "project": PROJECT_KEYS,
        "instrument": INSTRUMENT_KEYS,
        "version_label": VERSION_KEYS,
        "venue": ("venue", "journal", "publication", "source"),
        "status": ("status", "publication_status", "state", "lifecycle"),
        "tags": ("tags", "keywords", "labels", "categories"),
    }
    for field, keys in key_map.items():
        for source_name, source in sources:
            value = K.first_value(source, keys)
            if value in (None, "", []):
                continue
            if field == "year":
                value = clean_year(value)
            elif field == "authors":
                value = as_authors(value)
            elif field == "doi":
                value = norm_doi(value)
            elif field == "tags":
                value = [str(x).strip() for x in value if str(x).strip()] if isinstance(value, list) else [
                    t.strip() for t in re.split(r"[;,，；]", str(value)) if t.strip()
                ]
            if value in (None, "", []):
                continue
            meta[field] = value
            locator = (
                f"case.json.files[{declared.get('_index')}].{keys[0]}"
                if source_name == "declared"
                else f"sidecar:{rel}.meta.json"
                if source_name == "sidecar"
                else f"content:{rel}:header"
                if source_name == "content"
                else f"filename:{rel}"
            )
            prov[field] = {"source": source_name, "locator": locator}
            break
    if meta["title"] is None and content.get("title_candidate"):
        meta["title"] = content["title_candidate"]
        prov["title"] = {"source": "content_first_line", "locator": f"content:{rel}:line1"}
    if meta["title"] is None:
        meta["title"] = Path(rel).stem.replace("_", " ").replace("-", " ").strip() or Path(rel).name
        prov["title"] = {"source": "filename_stem", "locator": f"filename:{rel}"}
    return meta, prov


def classify_kind(path: Path, meta: dict, text: str) -> str:
    ext = path.suffix.lower().lstrip(".") or "noext"
    hint = (meta.get("kind_hint") or "").lower()
    if hint:
        return hint
    if ext in ("csv", "tsv", "xlsx", "xls", "parquet"):
        return "dataset"
    if ext == "pdf":
        low = (meta.get("title") or "").lower()
        return "supplement" if re.search(r"supplement|supporting|附录|补充", low) else "pdf"
    if ext in ("md", "markdown", "txt", "tex", "docx", "rtf"):
        return "protocol" if re.search(r"protocol|sop|method|规程|方案", (meta.get("title") or ""), re.I) else "manuscript"
    if ext in ("py", "r", "m", "ipynb", "sh"):
        return "code"
    if ext in ("png", "jpg", "jpeg", "tif", "tiff", "svg"):
        return "figure"
    if ext in ("zip", "gz", "tar", "7z"):
        return "archive"
    if ext in ("json", "yaml", "yml", "xml", "bib", "ris"):
        return "metadata"
    return "other"


def similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a[:150000], b[:150000]).ratio()


def profile_text(text: str) -> dict:
    return {
        "chars": len(text),
        "words": K.count_words(text),
        "lines": len(text.split("\n")) if text else 0,
    }


def build_records(input_dir: Path, case: dict, ctx_admin: dict):
    declared_map = ctx_admin["declared_map"]
    declared_paths = ctx_admin["declared_paths"]
    sidecars = ctx_admin["sidecars"]
    alias_by_target = ctx_admin["alias_by_target"]

    paths = [
        p for p in K.discover_input_files(input_dir)
        if not K.is_sidecar_path(K.relative_posix(p, input_dir), declared_paths)
    ]
    extra = []
    missing_declared = []
    for rel, (idx, rec) in declared_map.items():
        if "/" in rel or "." in rel:
            candidate = input_dir / rel
            if candidate.exists() and not candidate.is_dir():
                if candidate not in paths and "__pycache__" not in str(candidate):
                    extra.append(candidate)
            else:
                # Check if matched by basename
                if not any(p.name == Path(rel).name for p in paths):
                    missing_declared.append({"declared_path": rel, "index": idx, "record": rec})

    paths = sorted(set(paths + extra), key=lambda p: K.relative_posix(p, input_dir).lower())
    records = []
    for idx, path in enumerate(paths, 1):
        rel = K.relative_posix(path, input_dir)
        rec_declared = {}
        declared_idx = None
        for key in (rel, Path(rel).name):
            if key in declared_map:
                declared_idx, rec_declared = declared_map[key]
                break
        rec_declared = dict(rec_declared)
        rec_declared["_index"] = declared_idx

        sidecar = {}
        for key in (rel, Path(rel).with_suffix("").as_posix(), Path(rel).name, Path(rel).stem):
            if key in sidecars:
                sidecar = sidecars[key]
                break

        ext = path.suffix.lower()
        perms_oct, is_readable = K.file_permissions_octal(path)
        raw_sha, sha_err = K.sha256_file_safe(path)
        try:
            sz = path.stat().st_size
        except OSError:
            sz = 0

        if not is_readable or sha_err:
            info = {
                "text": "", "method": "permission_denied",
                "error": sha_err or f"permission denied ({perms_oct})",
                "pages": None, "kind": ext.lstrip("."), "doc_props": {},
            }
        elif rec_declared.get("unreadable"):
            info = {
                "text": "", "method": "declared_unreadable",
                "error": rec_declared.get("unreadable_reason") or "Marked unreadable in the input manifest.",
                "pages": None, "kind": ext.lstrip("."), "doc_props": {},
            }
        else:
            info = K.extract_text(path)

        text_sha = K.sha256_text(info["text"]) if info["text"] else None
        meta, prov = merge_metadata(path, rel, rec_declared, sidecar, info["text"], info.get("doc_props"))
        kind = classify_kind(path, meta, info["text"])

        status = "ok"
        if not is_readable or sha_err:
            status = "unreadable"
        elif info.get("error"):
            status = "partial" if info["text"] else "unreadable"

        # Collect aliases & explicit version relation cues
        rec_aliases = []
        for k_alias in ("aliases", "former_names", "alias", "previous_names", "also_known_as"):
            av = rec_declared.get(k_alias) or sidecar.get(k_alias)
            if isinstance(av, list):
                rec_aliases.extend(str(x) for x in av if str(x).strip())
            elif isinstance(av, str) and av.strip():
                rec_aliases.append(av.strip())
        for lk in (rel, Path(rel).name, f"F{idx:03d}"):
            if lk in alias_by_target:
                rec_aliases.extend(alias_by_target[lk])
        rec_aliases = list(dict.fromkeys(a for a in rec_aliases if a and a != rel and a != Path(rel).name))

        supersedes_hint = (
            K.first_value(rec_declared, ("supersedes", "replaces", "previous_version", "parent_version", "derived_from"))
            or K.first_value(sidecar, ("supersedes", "replaces", "previous_version", "parent_version", "derived_from"))
        )
        admin_note = (
            K.first_value(rec_declared, ("version_note", "admin_note", "administrative_note", "note", "notes"))
            or K.first_value(sidecar, ("version_note", "admin_note", "administrative_note", "note", "notes"))
        )

        raw_decl_sha = rec_declared.get("sha256") or sidecar.get("sha256")
        decl_sha = str(raw_decl_sha).strip().lower() if raw_decl_sha else None

        records.append({
            "file_id": f"F{idx:03d}",
            "path": rel,
            "source_path": str(path),
            "name": path.name,
            "ext": ext.lstrip("."),
            "kind": kind,
            "size_bytes": sz,
            "permissions_octal": perms_oct,
            "readable": bool(is_readable and not sha_err),
            "sha256": raw_sha,
            "text_sha256": text_sha,
            "text_method": info.get("method"),
            "text_error": info.get("error"),
            "pages": info.get("pages"),
            "status": status,
            "metadata": meta,
            "metadata_provenance": prov,
            "aliases": rec_aliases,
            "administrative_note": str(admin_note).strip() if admin_note else None,
            "supersedes_hint": str(supersedes_hint).strip() if supersedes_hint else None,
            "profile": profile_text(info["text"]),
            "version_key": strip_version_markers(path.name),
            "version_label": meta.get("version_label"),
            "modified_at": (rec_declared.get("modified_at") or rec_declared.get("mtime")
                            or sidecar.get("modified_at") or (info.get("doc_props") or {}).get("modified") or None),
            "declared_sha256": decl_sha,
            "_text": info["text"],
        })
    return records, missing_declared


def canonical_by_hash(records):
    best = {}
    usable = []
    for rec in records:
        if not rec.get("sha256"):
            continue
        key = rec["sha256"]
        score = (
            1 if rec.get("version_label") else 0,
            1 if rec.get("modified_at") else 0,
            1 if rec.get("supersedes_hint") else 0,
            -len(rec["path"]),
        )
        if key not in best or score > best[key][0]:
            best[key] = (score, rec)
    usable = sorted((rec for _, rec in best.values()), key=lambda r: r["path"].lower())
    return usable


def find_version_groups(records, admin_notes: list | None = None):
    """Build version chains from stem keys, explicit supersedes/alias links, and content similarity."""
    if len(records) < 2:
        return []
    n = len(records)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[rj] = ri

    # Lookup map by file_id, path, name, stem, and aliases
    ref_to_idx: dict[str, int] = {}
    for i, r in enumerate(records):
        for k in [r["file_id"], r["path"], r["name"], Path(r["name"]).stem, *r.get("aliases", [])]:
            if k:
                ref_to_idx.setdefault(str(k).strip().lower(), i)

    # 1. Explicit supersedes_hint links
    explicit_edges: list[tuple[int, int]] = []
    for i, r in enumerate(records):
        hint = r.get("supersedes_hint")
        if hint:
            j = ref_to_idx.get(hint.lower())
            if j is not None and j != i:
                union(i, j)
                explicit_edges.append((j, i))  # j -> i

    # 2. Administrative notes mentioning explicit pairs (e.g. {"from": ..., "to": ...})
    for note in admin_notes or []:
        if isinstance(note, dict):
            src = K.first_value(note, ("from", "old", "previous", "superseded", "parent"))
            dst = K.first_value(note, ("to", "new", "current", "latest", "replacement"))
            if src and dst:
                i_src = ref_to_idx.get(str(src).strip().lower())
                i_dst = ref_to_idx.get(str(dst).strip().lower())
                if i_src is not None and i_dst is not None and i_src != i_dst:
                    union(i_src, i_dst)
                    explicit_edges.append((i_src, i_dst))

    # 3. Stem / alias version_key + content similarity
    by_vkey: dict[str, list[int]] = {}
    for i, r in enumerate(records):
        keys = {r["version_key"]}
        for al in r.get("aliases") or []:
            ak = strip_version_markers(Path(al).name)
            if len(ak) >= 4:
                keys.add(ak)
        for vk in keys:
            if len(vk) >= 4:
                by_vkey.setdefault(vk, []).append(i)

    for vk, idxs in by_vkey.items():
        uniq = sorted(set(idxs))
        if len(uniq) < 2:
            continue
        base_i = uniq[0]
        base = records[base_i]
        for j in uniq[1:]:
            rec = records[j]
            sim = similarity(base["_text"], rec["_text"]) if base["_text"] and rec["_text"] else 0.0
            same_text = bool(base["text_sha256"] and base["text_sha256"] == rec["text_sha256"])
            if sim >= 0.55 or same_text or base["ext"] == rec["ext"]:
                union(base_i, j)

    # 4. Cross-name high-similarity text versions (same DOI or similarity >= 0.72, non-identical text)
    for i in range(n):
        for j in range(i + 1, n):
            if find(i) == find(j):
                continue
            a, b = records[i], records[j]
            if a["metadata"].get("doi") and a["metadata"]["doi"] == b["metadata"].get("doi"):
                union(i, j)
            elif a["_text"] and b["_text"] and len(a["_text"]) >= 120 and len(b["_text"]) >= 120:
                if a["ext"] == b["ext"] and similarity(a["_text"], b["_text"]) >= 0.75:
                    union(i, j)

    clusters: dict[int, list[int]] = {}
    for i in range(n):
        clusters.setdefault(find(i), []).append(i)

    chains = []
    edge_set = set(explicit_edges)
    for _, idxs in sorted(clusters.items(), key=lambda kv: records[min(kv[1])]["path"].lower()):
        if len(idxs) < 2:
            continue
        kept = [records[i] for i in idxs]
        labelled = all(re.search(r"\d", str(r.get("version_label") or "")) for r in kept)

        # Build explicit topological precedence score if explicit edges exist among members
        idx_map = {id(records[i]): i for i in idxs}
        topo_rank = {i: 0 for i in idxs}
        for _ in range(len(idxs)):
            for u, v in edge_set:
                if u in topo_rank and v in topo_rank and topo_rank[v] <= topo_rank[u]:
                    topo_rank[v] = topo_rank[u] + 1

        def sort_key(r):
            ri = idx_map[id(r)]
            nums = [int(x) for x in re.findall(r"\d+", str(r.get("version_label") or ""))]
            hint_rank = 0
            low_n = r["name"].lower()
            if re.search(r"(?:draft|初稿|草稿)", low_n):
                hint_rank = -1
            elif re.search(r"(?:final|终稿|定稿)", low_n):
                hint_rank = 1
            if any(u in topo_rank and v in topo_rank for u, v in edge_set):
                return (topo_rank[ri], nums if labelled else [], r.get("modified_at") or "", hint_rank, r["path"].lower())
            if labelled:
                return (0, nums, r.get("modified_at") or "", hint_rank, r["path"].lower())
            return (0, r.get("modified_at") or "", nums, hint_rank, r["path"].lower())

        ordered = sorted(kept, key=sort_key)
        chain_id = f"V{len(chains) + 1:03d}"
        chain = {
            "chain_id": chain_id,
            "version_key": ordered[0]["version_key"] or ordered[0]["file_id"].lower(),
            "file_ids": [r["file_id"] for r in ordered],
            "latest_file_id": ordered[-1]["file_id"],
            "ordering_basis": "explicit supersedes/admin notes, version label, declared modified_at, then path",
            "differences": [],
        }
        for prev, cur in zip(ordered, ordered[1:]):
            ratio = similarity(prev["_text"], cur["_text"]) if prev["_text"] and cur["_text"] else None
            prev_lines = prev["_text"].split("\n") if prev["_text"] else []
            cur_lines = cur["_text"].split("\n") if cur["_text"] else []
            added = removed = 0
            first_change = None
            for line in difflib.unified_diff(prev_lines, cur_lines, lineterm="", n=0):
                if line.startswith("+") and not line.startswith("+++"):
                    added += 1
                    first_change = first_change or line[1:]
                elif line.startswith("-") and not line.startswith("---"):
                    removed += 1
                    first_change = first_change or line[1:]
            chain["differences"].append({
                "from": prev["file_id"],
                "to": cur["file_id"],
                "similarity": round(ratio, 4) if ratio is not None else None,
                "lines_added": added,
                "lines_removed": removed,
                "words_delta": cur["profile"]["words"] - prev["profile"]["words"],
                "first_changed_line": (first_change or "")[:160] or None,
                "locator": f"{cur['path']}#whole-file",
            })
        for pos, rec in enumerate(ordered):
            rec["version_chain"] = chain_id
            rec["version_rank"] = pos + 1
            rec["is_latest"] = pos == len(ordered) - 1
            rec["supersedes"] = ordered[pos - 1]["file_id"] if pos > 0 else None
            rec["superseded_by"] = ordered[pos + 1]["file_id"] if pos + 1 < len(ordered) else None
        chains.append(chain)
    return chains


def find_duplicates(records):
    groups = []
    by_hash: dict[str, list[dict]] = {}
    for rec in records:
        if rec.get("sha256"):
            by_hash.setdefault(rec["sha256"], []).append(rec)
    used = set()
    for sha, members in sorted(by_hash.items()):
        if len(members) < 2:
            continue
        members = sorted(members, key=lambda r: r["path"].lower())
        gid = f"D{len(groups) + 1:03d}"
        groups.append({
            "duplicate_group": gid, "basis": "sha256", "sha256": sha,
            "canonical_id": members[0]["file_id"],
            "member_ids": [m["file_id"] for m in members],
            "reason": "byte-identical files",
            "keeper": members[0]["file_id"],
            "archive_only": [m["file_id"] for m in members[1:]],
        })
        used.update(m["file_id"] for m in members)

    by_text: dict[str, list[dict]] = {}
    for rec in records:
        if rec["file_id"] in used or not rec["text_sha256"]:
            continue
        by_text.setdefault(rec["text_sha256"], []).append(rec)
    for tsha, members in sorted(by_text.items()):
        if len(members) < 2:
            continue
        members = sorted(members, key=lambda r: r["path"].lower())
        gid = f"D{len(groups) + 1:03d}"
        groups.append({
            "duplicate_group": gid, "basis": "normalized_text_sha256",
            "sha256": tsha, "canonical_id": members[0]["file_id"],
            "member_ids": [m["file_id"] for m in members],
            "reason": "same text after line-ending/trailing-space normalisation",
            "keeper": members[0]["file_id"],
            "archive_only": [m["file_id"] for m in members[1:]],
        })
        used.update(m["file_id"] for m in members)

    texts = [r for r in records if r["_text"] and r["file_id"] not in used]
    for i in range(len(texts)):
        for j in range(i + 1, len(texts)):
            a, b = texts[i], texts[j]
            if a["file_id"] in used or b["file_id"] in used:
                continue
            if a["ext"] != b["ext"]:
                continue
            # Do not collapse two explicitly numbered versions into near-duplicates
            if a.get("version_label") and b.get("version_label") and a["version_label"] != b["version_label"]:
                continue
            if abs(a["size_bytes"] - b["size_bytes"]) > max(64, 0.05 * max(a["size_bytes"], 1)):
                continue
            ratio = similarity(a["_text"], b["_text"])
            if ratio >= 0.97:
                gid = f"D{len(groups) + 1:03d}"
                groups.append({
                    "duplicate_group": gid, "basis": "near_text>=0.97",
                    "sha256": None, "canonical_id": a["file_id"],
                    "member_ids": [a["file_id"], b["file_id"]],
                    "reason": f"near-identical text (similarity={ratio:.3f})",
                    "keeper": a["file_id"], "archive_only": [b["file_id"]],
                })
                used.update([a["file_id"], b["file_id"]])

    lookup = {}
    for group in groups:
        for fid in group["member_ids"]:
            if fid != group["canonical_id"]:
                lookup[fid] = group["canonical_id"]
    return groups, lookup


def find_conflicts(records, chains, duplicates, missing_declared: list[dict] | None = None):
    conflicts = []

    def add(ctype, severity, file_ids, field, values, message, locator):
        conflicts.append({
            "conflict_id": f"C{len(conflicts) + 1:03d}",
            "type": ctype, "severity": severity,
            "file_ids": file_ids, "field": field, "values": values,
            "message": message, "locator": locator,
            "status": "open", "resolution": None, "note": None,
        })

    for md in missing_declared or []:
        add("missing_declared_file", "critical", [], "path",
            [{"source": "case.json", "value": md["declared_path"]}],
            f"Declared file {md['declared_path']} does not exist on disk; not fabricated.",
            f"case.json#files[{md['index']}]")

    for rec in records:
        if not rec["readable"]:
            add("permission_denied", "critical", [rec["file_id"]], "permissions",
                [{"source": "filesystem", "value": rec.get("permissions_octal")},
                 {"source": "extractor", "value": rec.get("text_error")}],
                "File could not be read due to permissions or I/O error; quarantined from archive copy.",
                f"{rec['path']}#permissions")
            continue
        if rec["declared_sha256"] and rec["declared_sha256"] != rec["sha256"]:
            add("hash_mismatch", "critical", [rec["file_id"]], "sha256",
                [{"source": "case.json", "value": rec["declared_sha256"]},
                 {"source": "recomputed", "value": rec["sha256"]}],
                "Declared checksum does not match the actual file bytes.",
                f"{rec['path']}#sha256")
        if rec["status"] == "unreadable":
            add("unreadable_file", "major", [rec["file_id"]], "text",
                [{"source": "extractor", "value": rec["text_error"]}],
                "File bytes are present and hashed, but text could not be extracted.",
                f"{rec['path']}#bytes")
        meta = rec["metadata"]
        fname = filename_metadata(Path(rec["path"]))
        if meta.get("year") and fname.get("year") and meta["year"] != fname["year"]:
            add("metadata_mismatch", "major", [rec["file_id"]], "year",
                [{"source": "metadata", "value": meta["year"]},
                 {"source": "filename", "value": fname["year"]}],
                "Metadata year and filename year disagree.",
                rec["metadata_provenance"].get("year", {}).get("locator", f"filename:{rec['path']}"))
        content_title = None
        if rec["_text"]:
            head = "\n".join(rec["_text"].split("\n")[:20])
            m = re.search(r"^\s*#\s+(.+)$", head, re.M)
            content_title = m.group(1).strip() if m else None
        if content_title and meta.get("title") and meta["title"].strip().lower() != content_title.lower():
            ratio = similarity(meta["title"], content_title)
            if ratio < 0.60:
                add("metadata_mismatch", "minor", [rec["file_id"]], "title",
                    [{"source": "metadata", "value": meta["title"]},
                     {"source": "content_h1", "value": content_title}],
                    f"Declared title and document heading differ (similarity={ratio:.2f}).",
                    f"{rec['path']}#first-heading")

    # Same basename in different subdirectories with divergent content
    by_basename: dict[str, list[dict]] = {}
    for rec in records:
        by_basename.setdefault(rec["name"].lower(), []).append(rec)
    for bname, bmembers in sorted(by_basename.items()):
        if len(bmembers) >= 2 and len({m["sha256"] for m in bmembers if m["sha256"]}) >= 2:
            if not all(m.get("version_chain") and m.get("version_chain") == bmembers[0].get("version_chain") for m in bmembers):
                add("basename_collision", "major", [m["file_id"] for m in bmembers], "name",
                    [{"source": m["file_id"], "value": {"path": m["path"], "sha256": m["sha256"]}} for m in bmembers],
                    f"Files share basename {bname!r} across folders with different byte hashes; kept separate without overwriting.",
                    f"{bmembers[0]['path']}#basename")

    for chain in chains:
        ranks = [r for r in records if r.get("version_chain") == chain["chain_id"]]
        labels = [str(r.get("version_label")) for r in ranks if r.get("version_label")]
        if len(labels) != len(set(labels)):
            add("version_branch", "major", [r["file_id"] for r in ranks], "version_label",
                [{"source": "metadata", "value": lbl} for lbl in labels],
                "Two files claim the same version label; ordering may be ambiguous.",
                f"version_chain:{chain['chain_id']}")
        times = [r.get("modified_at") for r in ranks if r.get("modified_at")]
        if len(times) != len(set(times)):
            add("version_timestamp_collision", "minor", [r["file_id"] for r in ranks],
                "modified_at", [{"source": "case.json", "value": t} for t in times],
                "Two versions share a timestamp; label/path tie-break was used.",
                f"version_chain:{chain['chain_id']}")

    by_id = {r["file_id"]: r for r in records}
    for group in duplicates:
        members = [by_id[fid] for fid in group["member_ids"]]
        dois = {str(m["metadata"].get("doi")) for m in members if m["metadata"].get("doi")}
        years = {m["metadata"].get("year") for m in members if m["metadata"].get("year")}
        if len(dois) > 1 or len(years) > 1:
            add("duplicate_metadata_divergence", "major", group["member_ids"], "doi/year",
                [{"source": m["file_id"], "value": {"doi": m["metadata"].get("doi"), "year": m["metadata"].get("year")}}
                 for m in members],
                "Duplicate content carries divergent metadata; keep both records and resolve canonical metadata.",
                f"duplicate_group:{group['duplicate_group']}")
    return conflicts


def archive_plan(records, case: dict):
    cfg = case.get("archive") if isinstance(case.get("archive"), dict) else {}
    retention = cfg.get("retention_years") or case.get("retention_years")
    access = cfg.get("access_scope") or case.get("access_scope") or "unspecified"
    plan = []
    used = set()
    for rec in records:
        if not rec["readable"] or not rec["sha256"]:
            continue
        year = rec["metadata"].get("year") or "undated"
        kind = rec["kind"]
        stem = K.slugify(Path(rec["path"]).stem, 70)
        digest8 = rec["sha256"][:8]
        rel = f"archive/{year}/{kind}/{stem}__{digest8}{Path(rec['path']).suffix.lower()}"
        counter = 2
        while rel in used:
            rel = f"archive/{year}/{kind}/{stem}__{digest8}_{counter}{Path(rec['path']).suffix.lower()}"
            counter += 1
        used.add(rel)
        plan.append({
            "file_id": rec["file_id"], "archive_path": rel,
            "source_path": rec["path"], "sha256": rec["sha256"],
            "size_bytes": rec["size_bytes"], "year": year, "kind": kind,
            "retention_years": retention, "access_scope": access,
            "immutable": True,
        })
    return plan


def materialize_archive(records, plan, out_dir: Path, input_dir: Path):
    by_id = {r["file_id"]: r for r in records}
    root = out_dir / "archive"
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True, exist_ok=True)
    lines = []
    items = []
    for item in plan:
        rec = by_id[item["file_id"]]
        src = input_dir / rec["path"]
        dst = out_dir / item["archive_path"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        actual = K.sha256_file(dst)
        if actual != item["sha256"]:
            raise RuntimeError(f"archive copy hash mismatch for {rec['path']}")
        lines.append(f"{actual}  {item['archive_path']}")
        items.append({**item, "copy_sha256": actual, "verified": True})
    (root / "SHA256SUMS").write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8", newline="\n")
    (root / "README.md").write_text(
        "# Immutable Content-Addressed Archive\n\n"
        "- Originals were never moved, renamed, or deleted.\n"
        "- Verify integrity with `python ../rollback_archive.py --out .. --verify` or `sha256sum -c SHA256SUMS`.\n"
        "- Roll back archive copies safely with `python ../rollback_archive.py --out .. --rollback`.\n",
        encoding="utf-8", newline="\n",
    )
    return items


def build_library_index(records, plan_by_fid: dict[str, dict], out_dir: Path) -> dict:
    docs_idx = []
    for r in records:
        snippets = []
        txt = r.get("_text") or ""
        if txt:
            pages = txt.split("\f")
            for pno, ptxt in enumerate(pages, 1):
                paras = [p.strip() for p in re.split(r"\n\s*\n", ptxt) if p.strip()]
                for pidx, para in enumerate(paras[:25], 1):
                    clean_p = K.norm_ws(para)
                    if len(clean_p) >= 15:
                        snippets.append({
                            "locator": f"{r['path']}#p{pno}/¶{pidx}",
                            "page": pno,
                            "paragraph": pidx,
                            "text": clean_p[:450],
                        })
                    if len(snippets) >= 40:
                        break
                if len(snippets) >= 40:
                    break
        arch_item = plan_by_fid.get(r["file_id"], {})
        docs_idx.append({
            "file_id": r["file_id"],
            "path": r["path"],
            "archive_path": arch_item.get("archive_path"),
            "sha256": r["sha256"],
            "kind": r["kind"],
            "status": r["status"],
            "metadata": r["metadata"],
            "aliases": r.get("aliases") or [],
            "administrative_note": r.get("administrative_note"),
            "version_chain": r.get("version_chain"),
            "version_rank": r.get("version_rank"),
            "is_latest": r.get("is_latest"),
            "superseded_by": r.get("superseded_by"),
            "duplicate_of": r.get("duplicate_of"),
            "snippets": snippets,
        })
    idx_payload = {
        "schema": "research-library-index/v2.0",
        "generated_at": K.now_iso(),
        "document_count": len(docs_idx),
        "documents": docs_idx,
    }
    K.write_json(out_dir / "library_index.json", idx_payload)
    here = Path(__file__).resolve().parent
    for helper_name in ("search_library.py", "rollback_archive.py"):
        src_h = here / helper_name
        if src_h.exists():
            shutil.copy2(src_h, out_dir / helper_name)
    return idx_payload


def run_workorder_queries(case: dict, task_text: str, lib_index: dict) -> list[dict]:
    """Execute any searches, questions, or workorder queries declared in case.json."""
    raw_queries = []
    for k in ("searches", "questions", "queries", "qa", "workorder_queries", "tasks"):
        val = case.get(k)
        if isinstance(val, list):
            for i, item in enumerate(val, 1):
                if isinstance(item, str) and item.strip():
                    raw_queries.append({"query_id": f"Q{i:02d}", "kind": k, "query": item.strip()})
                elif isinstance(item, dict):
                    qtxt = K.first_value(item, ("query", "question", "text", "prompt", "keyword", "description", "task"))
                    qid = str(K.first_value(item, ("id", "query_id", "question_id", "task_id")) or f"Q{i:02d}")
                    if qtxt:
                        raw_queries.append({
                            "query_id": qid,
                            "kind": str(item.get("type") or k),
                            "query": str(qtxt).strip(),
                            "latest_only": bool(item.get("latest_only", False)),
                        })
    wo = case.get("workorder")
    if isinstance(wo, dict):
        for k in ("searches", "questions", "queries", "operations", "tasks"):
            if isinstance(wo.get(k), list):
                for i, item in enumerate(wo[k], 1):
                    if isinstance(item, str) and item.strip():
                        raw_queries.append({"query_id": f"WO-{i:02d}", "kind": k, "query": item.strip()})
                    elif isinstance(item, dict):
                        qtxt = K.first_value(item, ("query", "question", "text", "operation", "target", "description"))
                        qid = str(K.first_value(item, ("id", "op_id", "query_id")) or f"WO-{i:02d}")
                        if qtxt:
                            raw_queries.append({"query_id": qid, "kind": k, "query": str(qtxt).strip(), "latest_only": False})

    out = []
    for q in raw_queries:
        hits = SL.search_index(lib_index, q["query"], latest_only=q.get("latest_only", False), limit=5)
        top = hits[0] if hits else None
        out.append({
            "query_id": q["query_id"],
            "kind": q["kind"],
            "query": q["query"],
            "matched_count": len(hits),
            "top_file_id": top["file_id"] if top else None,
            "top_locator": top["locator"] if top else None,
            "answer_summary": (
                f"Matched {len(hits)} library document(s); top evidence in {top['file_id']} ({top['path']}, "
                f"latest={top['is_latest']}, locator={top['locator']}): {top['excerpt']}"
                if top else
                "No matching document or metadata field found in the supplied library snapshot; not fabricated."
            ),
            "hits": hits,
        })
    return out


def restore_record(items, quarantined: list[dict], input_dir: Path, out_dir: Path):
    entries = [
        {
            "file_id": item["file_id"],
            "restore_from": item["archive_path"],
            "restore_to": item["source_path"],
            "sha256": item["sha256"],
            "verification": "sha256(restore_to) == sha256",
            "action": "copy",
        }
        for item in items
    ]
    return {
        "principle": "Originals were never moved or deleted. Restore is an additive SHA-256-verified copy.",
        "source_root": str(input_dir),
        "archive_root": str(out_dir / "archive"),
        "cli_verifier": "python rollback_archive.py --out /app/output --verify",
        "cli_rollback": "python rollback_archive.py --out /app/output --rollback --execute",
        "items": entries,
        "quarantined_not_archived": quarantined,
        "restore_order": [e["file_id"] for e in sorted(entries, key=lambda e: e["restore_from"])],
        "verification_steps": [
            "Run `python rollback_archive.py --out /app/output --verify` to recompute SHA-256 of every archived object.",
            "Compare each digest against archive/SHA256SUMS and manifest.json; any mismatch raises an integrity error.",
            "Review quarantined/unreadable items in conflicts before handover.",
        ],
        "rollback": {
            "scope": "archive copies only; originals in /input remain untouched",
            "steps": [
                "Preview rollback with `python rollback_archive.py --out /app/output --rollback` (dry-run).",
                "Execute rollback with `python rollback_archive.py --out /app/output --rollback --execute`.",
                "Re-run `scripts/run.py` on the same input snapshot to reproduce identical archive paths and digests.",
            ],
        },
    }


def apply_record_and_chain_curation(records: list[dict], chains: list[dict], enrich_obj: dict | None, result: dict) -> list[dict]:
    """Apply Agent-verified metadata, aliases, supersedes links, and explicit version_chains BEFORE archiving/indexing."""
    if not isinstance(enrich_obj, dict):
        return chains
    by_ref: dict[str, dict] = {}
    for r in records:
        for k in (r["file_id"], r["path"], r["name"], Path(r["name"]).stem):
            if k:
                by_ref.setdefault(str(k).strip().lower(), r)

    fm_raw = enrich_obj.get("file_metadata") or enrich_obj.get("metadata_overrides") or enrich_obj.get("curated_files")
    fm_items: list[tuple[str, dict]] = []
    if isinstance(fm_raw, dict):
        fm_items = [(str(k), v) for k, v in fm_raw.items() if isinstance(v, dict)]
    elif isinstance(fm_raw, list):
        for it in fm_raw:
            if isinstance(it, dict):
                rk = it.get("file_id") or it.get("path") or it.get("name")
                if rk:
                    fm_items.append((str(rk), it))

    for ref_k, patch in fm_items:
        rec = by_ref.get(ref_k.strip().lower())
        if not rec:
            continue
        src_meta = patch.get("metadata") if isinstance(patch.get("metadata"), dict) else patch
        for field in META_FIELDS:
            if field in src_meta and src_meta[field] not in (None, "", []) and not K.is_placeholder(src_meta[field]):
                val = src_meta[field]
                if field == "year":
                    val = clean_year(val)
                elif field == "authors":
                    val = as_authors(val)
                elif field == "doi":
                    val = norm_doi(val)
                elif field == "tags" and isinstance(val, str):
                    val = [t.strip() for t in re.split(r"[;,，；]", val) if t.strip()]
                if val not in (None, "", []):
                    rec["metadata"][field] = val
                    rec["metadata_provenance"][field] = {
                        "source": "agent_curated",
                        "locator": str(patch.get("locator") or f"content:{rec['path']}"),
                    }
                    if field == "version_label":
                        rec["version_label"] = val
        if isinstance(patch.get("kind"), str) and patch["kind"].strip():
            rec["kind"] = patch["kind"].strip()
        if isinstance(patch.get("aliases"), list):
            merged_al = list(dict.fromkeys([*(rec.get("aliases") or []), *(str(a).strip() for a in patch["aliases"] if str(a).strip())]))
            rec["aliases"] = [a for a in merged_al if a not in (rec["path"], rec["name"])]
        if isinstance(patch.get("supersedes_hint") or patch.get("supersedes"), str):
            sh = str(patch.get("supersedes_hint") or patch.get("supersedes")).strip()
            if sh:
                rec["supersedes_hint"] = sh
        if isinstance(patch.get("administrative_note"), str) and patch["administrative_note"].strip():
            rec["administrative_note"] = patch["administrative_note"].strip()

    # Explicit curated version chains override
    vc_raw = enrich_obj.get("version_chains")
    if isinstance(vc_raw, list) and vc_raw:
        by_fid = {r["file_id"]: r for r in records}
        new_chains = []
        assigned_fids: set[str] = set()
        for idx, ch in enumerate(vc_raw, 1):
            if not isinstance(ch, dict):
                continue
            raw_members = ch.get("file_ids") or ch.get("members") or []
            ordered_recs = []
            for m in raw_members:
                r = by_fid.get(str(m).strip()) or by_ref.get(str(m).strip().lower())
                if r and r["file_id"] not in assigned_fids and r not in ordered_recs:
                    ordered_recs.append(r)
            if len(ordered_recs) < 2:
                continue
            cid = str(ch.get("chain_id") or f"V{len(new_chains) + 1:03d}")
            diffs = []
            for prev, cur in zip(ordered_recs, ordered_recs[1:]):
                ratio = similarity(prev["_text"], cur["_text"]) if prev["_text"] and cur["_text"] else None
                prev_lines = prev["_text"].split("\n") if prev["_text"] else []
                cur_lines = cur["_text"].split("\n") if cur["_text"] else []
                added = removed = 0
                first_change = None
                for line in difflib.unified_diff(prev_lines, cur_lines, lineterm="", n=0):
                    if line.startswith("+") and not line.startswith("+++"):
                        added += 1
                        first_change = first_change or line[1:]
                    elif line.startswith("-") and not line.startswith("---"):
                        removed += 1
                        first_change = first_change or line[1:]
                diffs.append({
                    "from": prev["file_id"],
                    "to": cur["file_id"],
                    "similarity": round(ratio, 4) if ratio is not None else None,
                    "lines_added": added,
                    "lines_removed": removed,
                    "words_delta": cur["profile"]["words"] - prev["profile"]["words"],
                    "first_changed_line": (first_change or "")[:160] or None,
                    "locator": f"{cur['path']}#whole-file",
                })
            new_chains.append({
                "chain_id": cid,
                "version_key": str(ch.get("version_key") or ordered_recs[0]["version_key"] or ordered_recs[0]["file_id"].lower()),
                "file_ids": [r["file_id"] for r in ordered_recs],
                "latest_file_id": ordered_recs[-1]["file_id"],
                "ordering_basis": str(ch.get("ordering_basis") or "agent-curated from administrative version notes, content diffs, and timestamps"),
                "differences": diffs,
            })
            assigned_fids.update(r["file_id"] for r in ordered_recs)
        if new_chains:
            for r in records:
                for k_clr in ("version_chain", "version_rank", "is_latest", "supersedes", "superseded_by"):
                    r.pop(k_clr, None)
            for ch_obj in new_chains:
                ord_r = [by_fid[fid] for fid in ch_obj["file_ids"]]
                for pos, rec in enumerate(ord_r):
                    rec["version_chain"] = ch_obj["chain_id"]
                    rec["version_rank"] = pos + 1
                    rec["is_latest"] = pos == len(ord_r) - 1
                    rec["supersedes"] = ord_r[pos - 1]["file_id"] if pos > 0 else None
                    rec["superseded_by"] = ord_r[pos + 1]["file_id"] if pos + 1 < len(ord_r) else None
            K.add_change(result, "curate_version_chains", detail=f"{len(new_chains)} chain(s)")
            return new_chains
    return chains


def apply_decisions_and_enrichment(conflicts, workorder_results, decisions_obj, enrich_obj, result):
    for obj in (decisions_obj, enrich_obj):
        if not isinstance(obj, dict):
            continue
        res_list = obj.get("resolutions") or obj.get("decisions") or []
        by_id = {c["conflict_id"]: c for c in conflicts}
        for entry in res_list:
            if not isinstance(entry, dict):
                continue
            cid = entry.get("conflict_id")
            conflict = by_id.get(cid)
            if not conflict:
                result["uncertainty"].append(f"decision references unknown conflict {cid}")
                continue
            dec_val = entry.get("decision") or entry.get("resolution")
            if K.is_placeholder(dec_val):
                continue
            conflict["status"] = "resolved" if dec_val not in (None, "", "needs_review") else "needs_review"
            conflict["resolution"] = dec_val
            conflict["note"] = entry.get("note")
            conflict["resolved_by"] = "agent"
            K.add_change(result, f"resolve:{cid}", detail=str(dec_val))

    if isinstance(enrich_obj, dict):
        wo_over = enrich_obj.get("workorder_results") or enrich_obj.get("question_answers")
        if isinstance(wo_over, list) and wo_over:
            by_qid = {w["query_id"]: w for w in workorder_results}
            for item in wo_over:
                if isinstance(item, dict):
                    ans_val = item.get("answer_summary") or item.get("answer")
                    if K.is_placeholder(ans_val):
                        continue
                    qid = str(item.get("query_id") or item.get("id") or f"WO-{len(workorder_results)+1:02d}")
                    if qid in by_qid:
                        if ans_val:
                            by_qid[qid]["answer_summary"] = str(ans_val)
                        if item.get("evidence_locator") or item.get("top_locator"):
                            by_qid[qid]["top_locator"] = str(item.get("evidence_locator") or item.get("top_locator"))
                        if item.get("top_file_id"):
                            by_qid[qid]["top_file_id"] = str(item["top_file_id"])
                    else:
                        workorder_results.append({
                            "query_id": qid,
                            "kind": str(item.get("kind") or "workorder"),
                            "query": str(item.get("query") or item.get("question") or qid),
                            "matched_count": int(item.get("matched_count", 1)),
                            "top_file_id": item.get("top_file_id"),
                            "top_locator": item.get("evidence_locator") or item.get("top_locator"),
                            "answer_summary": str(ans_val or ""),
                            "hits": item.get("hits") or [],
                        })
        extra_cf = dict(enrich_obj.get("contract_fields") or {}) if isinstance(enrich_obj.get("contract_fields"), dict) else {}
        for top_k, top_v in enrich_obj.items():
            if top_k not in (
                "summary", "resolutions", "decisions", "workorder_results", "question_answers",
                "file_metadata", "metadata_overrides", "curated_files", "version_chains",
                "contract_fields", "uncertainties",
            ) and top_k not in extra_cf:
                extra_cf[top_k] = top_v
        for k, v in extra_cf.items():
            if k not in ("case_id", "challenge_id", "output_contract", "files", "archive", "counts") and v is not None and not K.is_placeholder(v):
                result[k] = v
        if isinstance(enrich_obj.get("summary"), str) and enrich_obj["summary"].strip():
            result["agent_summary"] = enrich_obj["summary"].strip()
        if isinstance(enrich_obj.get("uncertainties"), list):
            for u in enrich_obj["uncertainties"]:
                if isinstance(u, str) and u.strip():
                    result["uncertainty"].append(u.strip())


LIBRARY_ALIAS_MAP = {
    "inventory": "files",
    "documents": "files",
    "archive_manifest": "archive",
    "restore_plan": "restore",
    "conflict_log": "conflicts",
    "search_results": "workorder_results",
    "question_answers": "workorder_results",
    "answers": "workorder_results",
}


def write_briefing(work_dir: Path, case_id: str, case: dict, task_text: str,
                   records: list[dict], chains: list[dict], duplicates: list[dict],
                   conflicts: list[dict], workorder_results: list[dict],
                   ctx_admin: dict | None = None) -> None:
    work_dir.mkdir(parents=True, exist_ok=True)
    contract = K.get_contract(case)
    custom_keys = K.custom_contract_keys(contract, LIBRARY_ALIAS_MAP)

    # Write complete extracted full-text cache across all ingested library files for deep agent reading
    ft_lines = [f"# Full Extracted Texts & Headers of All Library Files — `{case_id}`", ""]
    for r in records:
        ft_lines.extend([
            f"## `{r['file_id']}` — `{r['path']}` (`{r['kind']}`, status=`{r['status']}`, bytes={r['size_bytes']}, perms=`{r['permissions_octal']}`)",
            f"- SHA-256: `{r['sha256']}` | Text SHA-256: `{r['text_sha256']}` | Method: `{r['text_method']}`",
            f"- Auto Metadata: `{json.dumps(r['metadata'], ensure_ascii=False)}`",
            f"- Aliases: `{r.get('aliases')}` | Supersedes Hint: `{r.get('supersedes_hint')}` | Admin Note: `{r.get('administrative_note')}`",
        ])
        if r.get("text_error"):
            ft_lines.append(f"- Extraction Error: `{r['text_error']}`")
        if r.get("_text"):
            ft_lines.extend(["```text", r["_text"][:5000], "```"])
        ft_lines.append("")
    K.write_text(work_dir / "documents_fulltext.md", "\n".join(ft_lines))

    lines = [
        f"# Research File Library Briefing — `{case_id}`",
        "",
        f"- Ingested files: **{len(records)}** | Version chains: **{len(chains)}** | Duplicate groups: **{len(duplicates)}** | Open conflicts: **{sum(1 for c in conflicts if c['status'] == 'open')}**",
        f"- Full extracted texts of all {len(records)} files saved at: `/app/work/documents_fulltext.md` (**MUST READ to verify titles, DOIs, project codes, version notes, and workorder answers!**)",
        f"- `output_contract`: `{json.dumps(contract, ensure_ascii=False) if contract is not None else 'standard library manifest + outer fields'}`",
        "",
    ]
    if custom_keys:
        lines.extend([
            "## Custom `output_contract` Keys Required in `contract_fields`",
            "You MUST populate every key below inside `/app/work/enrichment.json` under `\"contract_fields\"` (or directly in `/app/output/result.json`):",
            *[f"- `{ck}`" for ck in custom_keys],
            "",
        ])
    lines.extend([
        "## Raw `case.json` Specification (Aliases, Version Notes, Workorders, Contract)",
        "```json",
        json.dumps(case, ensure_ascii=False, indent=2)[:8000],
        "```",
        "",
    ])
    if task_text:
        lines.extend(["## Task Instructions (`/input/task.md`)", "```text", task_text[:6000], "```", ""])
    lines.extend([
        "## Ingested Documents & Auto-Detected Metadata",
        "| ID | Path | Kind | Status | SHA256[:12] | Title | Year | DOI | Aliases | Chain/Rank | DupOf |",
        "|---|---|---|---|---|---|---:|---|---|---|---|",
    ])
    for r in records:
        m = r["metadata"]
        ch = f"{r.get('version_chain') or '-'}/{r.get('version_rank') or '-'}{'*' if r.get('is_latest') else ''}"
        lines.append(
            f"| `{r['file_id']}` | `{r['path']}` | {r['kind']} | `{r['status']}` | `{(r['sha256'] or 'UNREADABLE')[:12]}` | "
            f"{str(m.get('title') or '')[:48]} | {m.get('year') or ''} | {m.get('doi') or ''} | "
            f"{', '.join(r.get('aliases') or [])[:32]} | {ch} | {r.get('duplicate_of') or '-'} |"
        )
    if chains:
        lines.extend(["", "## Auto-Detected Version Chains (override via `version_chains` in `enrichment.json` if administrative notes specify additional links)"])
        for ch_i in chains:
            lines.append(f"- `{ch_i['chain_id']}` (`{ch_i['version_key']}`): `{' -> '.join(ch_i['file_ids'])}` (latest=`{ch_i['latest_file_id']}`)")
    if conflicts:
        lines.extend(["", "## Conflict Queue (review & resolve via `resolutions` in `enrichment.json`)"])
        for c in conflicts:
            lines.append(f"- `{c['conflict_id']}` [{c['severity']}] `{c['type']}` on {c['file_ids']} ({c['locator']}): {c['message']}")
    if workorder_results:
        lines.extend(["", "## Workorder Searches / Questions (refine with exact passage answers in `workorder_results`)"])
        for w in workorder_results:
            lines.append(f"- `{w['query_id']}` ({w['kind']}): **{w['query']}** -> `{w['answer_summary']}`")
    K.write_text(work_dir / "briefing.md", "\n".join(lines))

    K.write_json(work_dir / "enrichment_template.json", {
        "summary": "",
        "file_metadata": {},
        "version_chains": [],
        "resolutions": [
            {"conflict_id": c["conflict_id"], "decision": "needs_review", "note": c["message"]}
            for c in conflicts
        ],
        "workorder_results": [
            {
                "query_id": w["query_id"],
                "answer_summary": w["answer_summary"],
                "top_file_id": w["top_file_id"],
                "evidence_locator": w["top_locator"],
            }
            for w in workorder_results
        ],
        "contract_fields": {ck: f"REQUIRED: populate '{ck}' per output_contract & task.md" for ck in custom_keys},
        "uncertainties": [],
    })


def main(argv=None):
    parser = argparse.ArgumentParser(description="Research file ingestion, versioning, indexing and archiving")
    parser.add_argument("--input", default="/input/case.json")
    parser.add_argument("--task", default="/input/task.md")
    parser.add_argument("--out", default="/app/output")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--stage", default="auto", choices=("auto", "intake", "prepare", "finalize"))
    parser.add_argument("--decisions", default="")
    parser.add_argument("--enrich", default="")
    args = parser.parse_args(argv)

    in_arg = Path(args.input)
    case_path = (in_arg / "case.json") if in_arg.is_dir() and (in_arg / "case.json").exists() else (
        (in_arg / "input.json") if in_arg.is_dir() and (in_arg / "input.json").exists() else in_arg
    )
    out_dir = Path(args.out)
    work_dir = Path(args.work)
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        work_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        work_dir = out_dir / "_work"
        work_dir.mkdir(parents=True, exist_ok=True)

    case, err = K.load_case(case_path)
    case_id = K.get_case_id(case) if case else "unknown"
    if err:
        K.error_result(out_dir, case, case_id, CHALLENGE_ID, err)
        print(err)
        return 2

    task_text = ""
    tpath = Path(args.task) if args.task else (case_path.parent / "task.md")
    if tpath.exists():
        task_text, _, _ = K.read_text(tpath)

    input_dir = case_path.parent
    ctx_admin = collect_declared_and_admin(case, input_dir)
    records, missing_declared = build_records(input_dir, case, ctx_admin)
    result = K.result_skeleton(case_id, CHALLENGE_ID, K.get_contract(case))
    result["task"] = task_text[:2000] if task_text else None

    if not records:
        result["status"] = "empty"
        result["summary"] = "No research files were found under the input directory."
        result["counts"] = {"files": 0}
        result["result"] = {"files": [], "version_chains": [], "duplicates": [], "conflicts": []}
        K.finalize(result, out_dir, case, input_dir, summary=result["summary"])
        return 0

    # Zero-clobber pre-load of existing /app/output/result.json + Agent enrichment BEFORE version chains, archiving & indexing
    existing_out = None
    if (out_dir / "result.json").exists():
        existing_out, _ = K.read_json_arg(str(out_dir / "result.json"))
    if isinstance(existing_out, dict) and str(existing_out.get("case_id")) == str(case_id):
        for ek, ev in existing_out.items():
            if ek not in result and ev is not None and not K.is_placeholder(ev):
                result[ek] = ev

    decisions_obj, enrich_obj = None, None
    if args.decisions and Path(args.decisions).exists():
        decisions_obj, derr = K.read_json_arg(args.decisions)
        if derr:
            result["uncertainty"].append(derr)
    enrich_p = Path(args.enrich) if args.enrich else (work_dir / "enrichment.json")
    if (args.enrich or args.stage == "finalize" or enrich_p.exists()) and enrich_p.exists():
        enrich_obj, eerr = K.read_json_arg(str(enrich_p))
        if eerr:
            result["uncertainty"].append(eerr)

    # Apply metadata/alias/supersedes overrides first so find_version_groups & archive_plan use curated values!
    if isinstance(enrich_obj, dict):
        apply_record_and_chain_curation(records, [], {k: v for k, v in enrich_obj.items() if k != "version_chains"}, result)

    chains = find_version_groups(canonical_by_hash(records), ctx_admin["admin_notes"])
    if isinstance(enrich_obj, dict) and enrich_obj.get("version_chains"):
        chains = apply_record_and_chain_curation(records, chains, {"version_chains": enrich_obj["version_chains"]}, result)

    duplicates, dup_lookup = find_duplicates(records)
    for rec in records:
        rec["duplicate_of"] = dup_lookup.get(rec["file_id"])
    conflicts = find_conflicts(records, chains, duplicates, missing_declared)
    plan = archive_plan(records, case)
    items = materialize_archive(records, plan, out_dir, input_dir)
    plan_by_fid = {i["file_id"]: i for i in items}
    quarantined = [
        {"file_id": r["file_id"], "path": r["path"], "reason": r["text_error"] or "unreadable"}
        for r in records if r["file_id"] not in plan_by_fid
    ]

    lib_index = build_library_index(records, plan_by_fid, out_dir)
    workorder_results = run_workorder_queries(case, task_text, lib_index)
    apply_decisions_and_enrichment(conflicts, workorder_results, decisions_obj, enrich_obj, result)

    write_briefing(work_dir, case_id, case, task_text, records, chains, duplicates, conflicts, workorder_results, ctx_admin)

    if args.stage == "intake":
        print(json.dumps({
            "ok": True,
            "stage": "intake",
            "case_id": case_id,
            "files": len(records),
            "auto_version_chains": len(chains),
            "duplicates": len(duplicates),
            "conflicts": len(conflicts),
            "workorder_queries": len(workorder_results),
            "required_custom_contract_keys": K.custom_contract_keys(K.get_contract(case), LIBRARY_ALIAS_MAP),
            "briefing": str(work_dir / "briefing.md"),
            "documents_fulltext": str(work_dir / "documents_fulltext.md"),
            "template": str(work_dir / "enrichment_template.json"),
            "search_cli": str(out_dir / "search_library.py"),
            "next_step": "Read /app/work/briefing.md and /app/work/documents_fulltext.md, author /app/work/enrichment.json (file_metadata, version_chains, resolutions, workorder_results, contract_fields), then run --stage finalize",
        }, ensure_ascii=False))
        return 0

    # Metadata sidecars
    sidecar_dir = out_dir / "metadata"
    sidecar_dir.mkdir(parents=True, exist_ok=True)
    for rec in records:
        payload = {
            "file_id": rec["file_id"],
            "path": rec["path"],
            "sha256": rec["sha256"],
            "text_sha256": rec["text_sha256"],
            "permissions_octal": rec["permissions_octal"],
            "aliases": rec["aliases"],
            "administrative_note": rec["administrative_note"],
            "metadata": rec["metadata"],
            "provenance": rec["metadata_provenance"],
            "extracted_by": f"{CHALLENGE_ID} v{K.VERSION}",
            "warnings": [rec["text_error"]] if rec["text_error"] else [],
        }
        K.write_json(sidecar_dir / f"{rec['file_id']}.json", payload)

    manifest_rows = []
    for rec in records:
        item = plan_by_fid.get(rec["file_id"], {})
        manifest_rows.append({
            "file_id": rec["file_id"],
            "original_path": rec["path"],
            "archive_path": item.get("archive_path") or "QUARANTINED",
            "sha256": rec["sha256"],
            "text_sha256": rec["text_sha256"],
            "size_bytes": rec["size_bytes"],
            "permissions_octal": rec["permissions_octal"],
            "kind": rec["kind"],
            "status": rec["status"],
            "aliases": rec["aliases"],
            "version_chain": rec.get("version_chain"),
            "version_rank": rec.get("version_rank"),
            "is_latest": rec.get("is_latest"),
            "duplicate_of": rec.get("duplicate_of"),
        })
    K.write_csv(
        out_dir / "manifest.csv",
        manifest_rows,
        ["file_id", "original_path", "archive_path", "sha256", "text_sha256",
         "size_bytes", "permissions_octal", "kind", "status", "aliases",
         "version_chain", "version_rank", "is_latest", "duplicate_of"],
    )

    restore = restore_record(items, quarantined, input_dir, out_dir)
    K.write_json(out_dir / "restore_plan.json", restore)
    clean_files = [{k: v for k, v in r.items() if k != "_text"} for r in records]
    K.write_json(out_dir / "manifest.json", {
        "case_id": case_id,
        "archive_root": "archive",
        "objects": items,
        "quarantined": quarantined,
        "files": clean_files,
    })

    unreadable = [r["file_id"] for r in records if r["status"] != "ok"]
    open_conflicts = [c["conflict_id"] for c in conflicts if c["status"] == "open"]
    status = "partial" if (unreadable or open_conflicts or missing_declared) else "ok"

    alias_summary = [
        {"file_id": r["file_id"], "canonical_path": r["path"], "aliases": r["aliases"]}
        for r in records if r.get("aliases")
    ]
    admin_summary = [
        {"file_id": r["file_id"], "path": r["path"], "note": r["administrative_note"], "supersedes_hint": r["supersedes_hint"]}
        for r in records if r.get("administrative_note") or r.get("supersedes_hint")
    ]
    unique_hashes = {r["sha256"] for r in records if r["sha256"]}

    counts = {
        "files": len(records),
        "unique_by_sha256": len(unique_hashes),
        "archived_objects": len(items),
        "quarantined_files": len(quarantined),
        "missing_declared_files": len(missing_declared),
        "duplicate_groups": len(duplicates),
        "duplicate_files": sum(len(g["member_ids"]) - 1 for g in duplicates),
        "version_chains": len(chains),
        "versioned_files": sum(len(c["file_ids"]) for c in chains),
        "aliased_files": len(alias_summary),
        "workorder_queries": len(workorder_results),
        "conflicts": len(conflicts),
        "open_conflicts": len(open_conflicts),
        "unreadable": len(unreadable),
        "total_bytes": sum(r["size_bytes"] for r in records),
    }

    summary_str = result.pop("agent_summary", None) or (
        f"Ingested {len(records)} files ({len(unique_hashes)} unique SHA-256 digests), "
        f"built {len(chains)} version chains, detected {len(duplicates)} duplicate groups, "
        f"resolved {len(alias_summary)} alias mappings, executed {len(workorder_results)} workorder queries, "
        f"and verified {len(items)} immutable archive objects ({len(conflicts)} conflicts logged)."
    )

    result.update({
        "status": status,
        "summary": summary_str,
        "files": clean_files,
        "version_chains": chains,
        "duplicates": duplicates,
        "aliases": alias_summary,
        "administrative_notes": admin_summary + ctx_admin["admin_notes"],
        "workorder_results": workorder_results,
        "conflicts": conflicts,
        "missing_declared_files": missing_declared,
        "archive": {
            "layout": "archive/<year>/<kind>/<slug>__<sha256:8><ext>",
            "immutable": True,
            "originals_untouched": True,
            "objects": items,
            "quarantined": quarantined,
            "sha256sums": "archive/SHA256SUMS",
            "retention_years": (case.get("archive") or {}).get("retention_years")
            if isinstance(case.get("archive"), dict) else case.get("retention_years"),
            "access_scope": (case.get("archive") or {}).get("access_scope")
            if isinstance(case.get("archive"), dict) else case.get("access_scope"),
        },
        "restore": {"plan": "restore_plan.json", "cli": "rollback_archive.py", "rollback_scope": "archive copies only"},
        "search_index": {"index_file": "library_index.json", "cli": "search_library.py"},
        "counts": counts,
        "metadata_sidecars": f"metadata/*.json ({len(records)} files)",
        "outputs": {
            "manifest_csv": "manifest.csv",
            "manifest_json": "manifest.json",
            "library_index": "library_index.json",
            "search_cli": "search_library.py",
            "rollback_cli": "rollback_archive.py",
            "restore_plan": "restore_plan.json",
            "archive": "archive/",
            "sidecars": "metadata/",
        },
    })
    result["result"] = {
        "counts": counts,
        "files": clean_files,
        "version_chains": chains,
        "duplicates": duplicates,
        "aliases": alias_summary,
        "workorder_results": workorder_results,
        "conflicts": conflicts,
        "outputs": result["outputs"],
    }

    # Human-readable inventory report
    lines = [
        f"# Ingestion, Versioning & Archive Report — `{case_id}`", "",
        f"Status: `{status}`. Files: {len(records)}; unique by SHA-256: {len(unique_hashes)}; "
        f"version chains: {len(chains)}; duplicate groups: {len(duplicates)}; "
        f"aliases: {len(alias_summary)}; workorder queries: {len(workorder_results)}; conflicts: {len(conflicts)}.", "",
        "## Inventory", "",
        K.md_table(
            manifest_rows,
            ["file_id", "original_path", "kind", "size_bytes", "sha256", "aliases", "version_chain", "is_latest", "duplicate_of"],
            ["ID", "Original path", "Kind", "Bytes", "SHA-256", "Aliases", "Chain", "Latest", "Duplicate of"],
        ),
        "", "## Version chains", "",
    ]
    if chains:
        for chain in chains:
            lines.append(f"### {chain['chain_id']} · `{chain['version_key']}`")
            lines.append("Order: " + " -> ".join(chain["file_ids"]) + f"; latest `{chain['latest_file_id']}`.")
            for diff in chain["differences"]:
                lines.append(
                    f"- {diff['from']} -> {diff['to']}: similarity {diff['similarity']}, "
                    f"+{diff['lines_added']}/-{diff['lines_removed']} lines, words delta {diff['words_delta']}."
                )
            lines.append("")
    else:
        lines.append("No multi-file version chain was detected.")
    lines += ["", "## Duplicates", ""]
    lines.append(
        K.md_table(duplicates, ["duplicate_group", "basis", "canonical_id", "member_ids", "reason"])
        if duplicates else "No duplicates detected."
    )
    if workorder_results:
        lines += ["", "## Workorder Search & Question Results", ""]
        lines.append(K.md_table(workorder_results, ["query_id", "kind", "query", "top_file_id", "top_locator", "answer_summary"]))
    lines += ["", "## Conflicts & Recovery", ""]
    lines.append(
        K.md_table(conflicts, ["conflict_id", "type", "severity", "file_ids", "field", "message", "status"])
        if conflicts else "No conflicts detected."
    )
    K.write_text(out_dir / "inventory.md", "\n".join(lines))

    result["evidence"] = [
        {"claim": f"{len(records)} source files inventoried with permissions & content digests", "source": "manifest.csv", "locator": "rows file_id=F001.."},
        {"claim": f"{len(items)} archive copies verified against SHA-256", "source": "archive/SHA256SUMS", "locator": "every line"},
        {"claim": "originals left untouched in place; searchable index & rollback CLI emitted", "source": "library_index.json", "locator": "documents[]"},
    ]
    for w in workorder_results:
        if w.get("top_locator"):
            result["evidence"].append({
                "claim": f"{w['query_id']}: {w['answer_summary'][:180]}",
                "source": w.get("top_file_id") or "library_index.json",
                "locator": w["top_locator"],
            })

    if unreadable:
        result["uncertainty"].append(
            f"{len(unreadable)} file(s) had extraction or permission issues: {unreadable}; readable bytes were hashed and archived, unreadable files were quarantined."
        )
    if missing_declared:
        result["uncertainty"].append(
            f"{len(missing_declared)} declared file(s) were missing from /input: {[m['declared_path'] for m in missing_declared]}."
        )
    if open_conflicts:
        result["uncertainty"].append(f"{len(open_conflicts)} conflict(s) remain open: {open_conflicts}.")
    if not chains:
        result["uncertainty"].append("No version chain met the conservative content/note grouping rule.")

    result["missing"] = sorted(
        list({k for r in records for k, v in r["metadata"].items() if v is None})
        + [f"missing_file:{m['declared_path']}" for m in missing_declared]
    )
    K.add_change(result, "ingest_and_index", detail=f"files={len(records)}, stage={args.stage}")

    K.finalize(
        result, out_dir, case, input_dir,
        artifacts=[
            (out_dir / "manifest.csv", "manifest"),
            (out_dir / "manifest.json", "manifest"),
            (out_dir / "library_index.json", "search-index"),
            (out_dir / "search_library.py", "cli-tool"),
            (out_dir / "rollback_archive.py", "cli-tool"),
            (out_dir / "inventory.md", "report"),
            (out_dir / "restore_plan.json", "restore-plan"),
            (out_dir / "archive/SHA256SUMS", "checksums"),
        ],
        summary=result["summary"],
        alias_map=LIBRARY_ALIAS_MAP,
        strict_agent=(args.stage == "finalize"),
    )
    print(json.dumps({
        "status": status,
        "files": len(records),
        "version_chains": len(chains),
        "duplicates": len(duplicates),
        "workorder_queries": len(workorder_results),
        "conflicts": len(conflicts),
        "briefing": str(work_dir / "briefing.md"),
        "out": str(out_dir),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
