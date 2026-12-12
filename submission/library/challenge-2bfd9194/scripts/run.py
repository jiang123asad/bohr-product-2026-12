#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Ingest a finite research file collection, rebuild version chains, detect
duplicates and write an immutable content-addressed archive plus manifests.

Reads ``/input/case.json`` (and ``/input/task.md`` when present) and the actual
files under ``/input``.  Never moves, deletes or rewrites an original.

Usage:
    python run.py --input /input/case.json --task /input/task.md --out /app/output
    python run.py ... --decisions /app/work/decisions.json --stage finalize
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import skillkit as K  # noqa: E402

CHALLENGE_ID = "challenge-2bfd9194"
META_FIELDS = ("title", "authors", "year", "doi", "venue", "project",
               "instrument", "version_label", "status", "tags")

TITLE_KEYS = ("title", "paper_title", "document_title", "name")
AUTHOR_KEYS = ("authors", "author", "creator", "byline")
YEAR_KEYS = ("year", "publication_year", "published_year", "date")
DOI_KEYS = ("doi", "DOI")
PROJECT_KEYS = ("project", "project_id", "study", "dataset")
INSTRUMENT_KEYS = ("instrument", "device", "equipment", "model")
VERSION_KEYS = ("version", "version_label", "revision", "rev")
ID_KEYS = ("file_id", "id", "document_id", "doc_id")


def clean_year(value):
    if value is None:
        return None
    m = re.search(r"(19|20)\d{2}", str(value))
    return int(m.group(0)) if m else None


def as_authors(value):
    if value is None:
        return None
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    text = str(value)
    if re.search(r"[;；]", text):
        parts = re.split(r"[;；]", text)
    else:
        parts = re.split(r",| and ", text)
    return [p.strip() for p in parts if p.strip()]


def norm_doi(value):
    if not value:
        return None
    doi = str(value).strip().lower()
    doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi)
    return doi or None


def strip_version_markers(name: str) -> str:
    stem = Path(name).stem
    s = K.norm_key(stem)
    s = re.sub(r"\s*[\(\[]\s*\d+\s*[\)\]]\s*$", "", s)
    s = re.sub(r"\s*[-_ ]?(copy|副本|拷贝)\s*$", "", s)
    s = re.sub(r"\s*[-_ ]?v(?:er(?:sion)?)?\s*\d+(?:\.\d+)*$", "", s)
    s = re.sub(r"\s*[-_ ]?(final|draft|revised|修订|终稿|修改稿)\s*$", "", s)
    s = re.sub(r"\s*[-_ ]?(19|20)\d{2}[-_.]?\d{2}[-_.]?\d{2}\s*$", "", s)
    s = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", s)
    return s


def filename_metadata(path: Path):
    stem = path.stem
    out = {}
    m = re.search(r"(?<!\d)((?:19|20)\d{2})(?!\d)", stem)
    if m:
        out["year"] = int(m.group(1))
    m = re.search(r"\b(10\.\d{4,9}/[^\s,;]+)", stem, re.I)
    if m:
        out["doi"] = norm_doi(m.group(1))
    m = re.search(r"[_\- ]v(?:er)?\s*(\d+(?:\.\d+)*)", stem, re.I)
    if m:
        out["version_label"] = m.group(1)
    if re.search(r"补充|supplement|supp", stem, re.I):
        out["kind_hint"] = "supplement"
    return out


def content_metadata(text: str):
    out = {}
    head = "\n".join(text.split("\n")[:40])
    if head.startswith("---"):
        end = head.find("\n---", 3)
        if end != -1:
            for line in head[3:end].split("\n"):
                if ":" in line:
                    key, val = line.split(":", 1)
                    key = key.strip().lower()
                    val = val.strip().strip('"').strip("'")
                    if key in ("title", "year", "authors", "author", "doi",
                               "journal", "venue", "project"):
                        out[key] = val
    m = re.search(r"^\s*#\s+(.+)$", head, re.M)
    if m and "title" not in out:
        out["title"] = m.group(1).strip()
    if "year" not in out:
        m = re.search(r"(?<!\d)((?:19|20)\d{2})(?!\d)", head)
        if m:
            out["year"] = int(m.group(1))
    if "doi" not in out:
        m = re.search(r"\b(10\.\d{4,9}/[^\s,;]+)", head, re.I)
        if m:
            out["doi"] = norm_doi(m.group(1))
    return out


def declared_record_map(case: dict):
    """Map normalised relative path -> declared record from case.json."""
    records = K.as_records(case, ("files", "documents", "items", "materials",
                                  "library", "file_manifest"))
    mapping = {}
    for i, rec in enumerate(records):
        raw = K.first_value(rec, ("path", "file", "filepath", "source_path", "name"))
        if not raw:
            continue
        key = str(raw).replace("\\", "/").lstrip("./")
        mapping[key] = (i, rec)
    return mapping


def read_sidecars(input_dir: Path):
    """Read metadata.json / *.meta.json sidecars.  Sidecars are not inventoried."""
    sidecars = {}
    for path in sorted(input_dir.glob("*.meta.json")):
        try:
            sidecars[path.name[:-10]] = json.loads(path.read_text(encoding="utf-8-sig"))
        except (json.JSONDecodeError, UnicodeDecodeError, OSError):
            continue
    root_meta = input_dir / "metadata.json"
    if root_meta.exists():
        try:
            data = json.loads(root_meta.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict):
                for key, val in data.items():
                    if isinstance(val, dict):
                        sidecars.setdefault(str(key), val)
        except (json.JSONDecodeError, UnicodeDecodeError, OSError):
            pass
    return sidecars


def merge_metadata(path: Path, rel: str, declared: dict, sidecar: dict,
                   text: str):
    """Return metadata dict + per-field provenance.  Missing stays null."""
    meta = {k: None for k in META_FIELDS}
    prov = {}
    fname = filename_metadata(path)
    content = content_metadata(text) if text else {}

    sources = [
        ("declared", declared or {}),
        ("sidecar", sidecar or {}),
        ("content", content),
        ("filename", fname),
    ]
    key_map = {
        "title": TITLE_KEYS, "authors": AUTHOR_KEYS, "year": YEAR_KEYS,
        "doi": DOI_KEYS, "project": PROJECT_KEYS, "instrument": INSTRUMENT_KEYS,
        "version_label": VERSION_KEYS, "venue": ("venue", "journal", "publication"),
        "status": ("status", "publication_status", "state"),
        "tags": ("tags", "keywords", "labels"),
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
                value = value if isinstance(value, list) else [
                    t.strip() for t in re.split(r"[;,，；]", str(value)) if t.strip()]
            if value in (None, "", []):
                continue
            meta[field] = value
            locator = (f"case.json.files[{declared.get('_index')}].{keys[0]}"
                       if source_name == "declared" else
                       f"sidecar:{rel}.meta.json" if source_name == "sidecar" else
                       f"content:{rel}:first40lines" if source_name == "content" else
                       f"filename:{rel}")
            prov[field] = {"source": source_name, "locator": locator}
            break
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
    if ext in ("pdf",):
        low = (meta.get("title") or "").lower()
        if re.search(r"supplement|supporting", low):
            return "supplement"
        return "pdf"
    if ext in ("md", "txt", "tex", "docx", "rtf"):
        if re.search(r"protocol|sop|method", (meta.get("title") or ""), re.I):
            return "protocol"
        return "manuscript"
    if ext in ("py", "r", "m", "ipynb", "sh"):
        return "code"
    if ext in ("png", "jpg", "jpeg", "tif", "tiff", "svg"):
        return "figure"
    if ext in ("zip", "gz", "tar", "7z"):
        return "archive"
    if ext in ("json", "yaml", "yml", "xml"):
        return "metadata"
    return "other"


def similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a[:200000], b[:200000]).ratio()


def profile_text(text: str) -> dict:
    return {
        "chars": len(text),
        "words": K.count_words(text),
        "lines": len(text.split("\n")) if text else 0,
    }


def build_records(input_dir: Path, case: dict):
    declared_map = declared_record_map(case)
    sidecars = read_sidecars(input_dir)
    paths = K.discover_input_files(input_dir)
    # Additional declared paths that are outside the discovered tree.
    extra = []
    for rel, (idx, rec) in declared_map.items():
        candidate = (input_dir / rel)
        if candidate.exists() and candidate.is_file() and candidate not in paths:
            if "__pycache__" not in str(candidate):
                extra.append(candidate)
    paths = sorted(set(paths + extra), key=lambda p: K.relative_posix(p, input_dir).lower())

    records = []
    for i, path in enumerate(paths):
        rel = K.relative_posix(path, input_dir)
        if Path(rel).name in ("case.json", "task.md"):
            continue
        if Path(rel).name.endswith(".meta.json") or Path(rel).name == "metadata.json":
            continue
        rec_declared = {}
        declared_idx = None
        for key in (rel, Path(rel).name):
            if key in declared_map:
                declared_idx, rec_declared = declared_map[key]
                break
        rec_declared = dict(rec_declared)
        rec_declared["_index"] = declared_idx
        sidecar = {}
        for key in (rel, Path(rel).name, Path(rel).stem):
            if key in sidecars:
                sidecar = sidecars[key]
                break
        ext = path.suffix.lower()
        info = K.extract_text(path)
        if rec_declared.get("unreadable"):
            info = {"text": "", "method": "declared_unreadable",
                    "error": rec_declared.get("unreadable_reason")
                    or "Marked unreadable in the input manifest.",
                    "pages": None, "kind": ext.lstrip(".")}
        raw_sha = K.sha256_file(path)
        text_sha = K.sha256_text(info["text"]) if info["text"] else None
        meta, prov = merge_metadata(path, rel, rec_declared, sidecar, info["text"])
        kind = classify_kind(path, meta, info["text"])
        status = "ok"
        if info.get("error"):
            status = "partial" if info["text"] else "unreadable"
        records.append({
            "file_id": f"F{i + 1:03d}",
            "path": rel,
            "source_path": str(path),
            "name": path.name,
            "ext": ext.lstrip("."),
            "kind": kind,
            "size_bytes": path.stat().st_size,
            "sha256": raw_sha,
            "text_sha256": text_sha,
            "text_method": info.get("method"),
            "text_error": info.get("error"),
            "status": status,
            "metadata": meta,
            "metadata_provenance": prov,
            "profile": profile_text(info["text"]),
            "version_key": strip_version_markers(path.name),
            "version_label": meta.get("version_label"),
            "modified_at": (rec_declared.get("modified_at") or rec_declared.get("mtime")
                            or None),
            "declared_sha256": norm_doi(rec_declared.get("sha256"))
            if rec_declared.get("sha256") else None,
            "_text": info["text"],
        })
    for idx, rec in enumerate(records):
        rec["file_id"] = f"F{idx + 1:03d}"
    return records


def canonical_by_hash(records):
    """One representative per byte-identical group, for version-chain building.

    Exact copies are duplicate records, not separate versions; the duplicate
    table still keeps every copy.  The representative prefers a record with an
    explicit version label or timestamp, then the shortest path.
    """
    best = {}
    for rec in records:
        key = rec["sha256"]
        score = (1 if rec.get("version_label") else 0,
                 1 if rec.get("modified_at") else 0,
                 -len(rec["path"]))
        if key not in best or score > best[key][0]:
            best[key] = (score, rec)
    return sorted((rec for _, rec in best.values()), key=lambda r: r["path"].lower())


def find_version_groups(records):
    groups = {}
    for rec in records:
        key = rec["version_key"]
        if len(key) < 4:
            continue
        groups.setdefault(key, []).append(rec)
    chains = []
    for key, members in sorted(groups.items()):
        if len(members) < 2:
            continue
        # Require textual similarity or a shared extension, otherwise keep apart.
        base = members[0]
        kept = [base]
        for rec in members[1:]:
            sim = similarity(base["_text"], rec["_text"]) if base["_text"] and rec["_text"] else 0.0
            same_text = base["text_sha256"] and base["text_sha256"] == rec["text_sha256"]
            if sim >= 0.55 or same_text or base["ext"] == rec["ext"]:
                kept.append(rec)
        if len(kept) < 2:
            continue
        labelled = all(re.search(r"\d", str(r.get("version_label") or "")) for r in kept)
        def sort_key(r):
            nums = [int(x) for x in re.findall(r"\d+", str(r.get("version_label") or ""))]
            if labelled:
                return (nums, r.get("modified_at") or "", r["path"].lower())
            return (r.get("modified_at") or "", nums, r["path"].lower())
        ordered = sorted(kept, key=sort_key)
        chain_id = f"V{len(chains) + 1:03d}"
        chain = {
            "chain_id": chain_id,
            "version_key": key,
            "file_ids": [r["file_id"] for r in ordered],
            "latest_file_id": ordered[-1]["file_id"],
            "ordering_basis": "declared modified_at, version label, then path",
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
                "from": prev["file_id"], "to": cur["file_id"],
                "similarity": round(ratio, 4) if ratio is not None else None,
                "lines_added": added, "lines_removed": removed,
                "words_delta": cur["profile"]["words"] - prev["profile"]["words"],
                "first_changed_line": (first_change or "")[:160] or None,
                "locator": f"{cur['path']}#whole-file",
            })
        for idx, rec in enumerate(ordered):
            rec["version_chain"] = chain_id
            rec["version_rank"] = idx + 1
            rec["is_latest"] = idx == len(ordered) - 1
            rec["supersedes"] = ordered[idx - 1]["file_id"] if idx > 0 else None
            rec["superseded_by"] = ordered[idx + 1]["file_id"] if idx + 1 < len(ordered) else None
        chains.append(chain)
    return chains


def find_duplicates(records):
    groups = []
    by_hash = {}
    for rec in records:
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
    by_text = {}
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
    # Near duplicates: conservative threshold.
    texts = [r for r in records if r["_text"] and r["file_id"] not in used]
    for i in range(len(texts)):
        for j in range(i + 1, len(texts)):
            a, b = texts[i], texts[j]
            if a["file_id"] in used or b["file_id"] in used:
                continue
            if a["ext"] != b["ext"]:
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


def find_conflicts(records, chains, duplicates):
    conflicts = []

    def add(ctype, severity, file_ids, field, values, message, locator):
        conflicts.append({
            "conflict_id": f"C{len(conflicts) + 1:03d}",
            "type": ctype, "severity": severity,
            "file_ids": file_ids, "field": field, "values": values,
            "message": message, "locator": locator,
            "status": "open", "resolution": None, "note": None,
        })

    for rec in records:
        if rec["declared_sha256"] and rec["declared_sha256"] != rec["sha256"]:
            add("hash_mismatch", "critical", [rec["file_id"]], "sha256",
                [{"source": "case.json", "value": rec["declared_sha256"]},
                 {"source": "recomputed", "value": rec["sha256"]}],
                "Declared checksum does not match the file content.",
                f"{rec['path']}#sha256")
        if rec["status"] == "unreadable":
            add("unreadable_file", "major", [rec["file_id"]], "text",
                [{"source": "extractor", "value": rec["text_error"]}],
                "File bytes are present and hashed, but text could not be read.",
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
                [{"source": m["file_id"], "value": {"doi": m["metadata"].get("doi"),
                                                    "year": m["metadata"].get("year")}}
                 for m in members],
                "Duplicate content carries divergent metadata; keep both records but resolve the canonical metadata.",
                f"duplicate_group:{group['duplicate_group']}")
    return conflicts


def archive_plan(records, case: dict):
    cfg = case.get("archive") if isinstance(case.get("archive"), dict) else {}
    retention = cfg.get("retention_years") or case.get("retention_years")
    access = cfg.get("access_scope") or case.get("access_scope") or "unspecified"
    plan = []
    used = set()
    for rec in records:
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
    (root / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    write_archive_readme(root)
    return items


def write_archive_readme(root: Path):
    content = """# Immutable archive

This directory is a write-once copy of the ingested files.  No original file was
moved, renamed or deleted.

- Paths are content-addressed by a truncated SHA-256 suffix.
- `SHA256SUMS` lists every archived object; verify with `sha256sum -c SHA256SUMS`
  (or the restore plan in `restore_plan.json`).
- The archive is additive.  Re-running the Skill rebuilds it from the input
  snapshot; it never edits an archived object in place.
- Restore/rollback steps are in `../restore_plan.json`.
"""
    (root / "README.md").write_text(content, encoding="utf-8", newline="\n")


def restore_record(items, input_dir: Path, out_dir: Path):
    entries = []
    for item in items:
        entries.append({
            "file_id": item["file_id"],
            "restore_from": item["archive_path"],
            "restore_to": item["source_path"],
            "sha256": item["sha256"],
            "verification": "sha256(restore_to) == sha256",
            "action": "copy",
        })
    return {
        "principle": "Originals were never moved or deleted. Restore is an additive copy.",
        "source_root": str(input_dir),
        "archive_root": str(out_dir / "archive"),
        "items": entries,
        "restore_order": [e["file_id"] for e in sorted(entries, key=lambda e: e["restore_from"])],
        "verification_steps": [
            "Recompute SHA-256 of each restored file.",
            "Compare with the manifest value; a mismatch means the archive object is corrupt.",
            "Compare file count and total bytes with archive/SHA256SUMS.",
        ],
        "rollback": {
            "scope": "archive copies only; never the originals",
            "steps": [
                "Delete the generated archive/ directory.",
                "Leave every original path untouched; originals are read-only inputs.",
                "Re-run the Skill from the same input snapshot to reproduce the archive.",
            ],
        },
    }


def apply_decisions(conflicts, decisions, result):
    if not isinstance(decisions, dict):
        return
    res_list = decisions.get("resolutions") or decisions.get("decisions") or []
    by_id = {c["conflict_id"]: c for c in conflicts}
    for entry in res_list:
        if not isinstance(entry, dict):
            continue
        cid = entry.get("conflict_id")
        conflict = by_id.get(cid)
        if not conflict:
            result["uncertainty"].append(f"decision references unknown conflict {cid}")
            continue
        conflict["status"] = "resolved" if entry.get("decision") not in (None, "", "needs_review") else "needs_review"
        conflict["resolution"] = entry.get("decision")
        conflict["note"] = entry.get("note")
        conflict["resolved_by"] = "agent"
        K.add_change(result, f"resolve:{cid}", detail=str(entry.get("decision")))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Research file ingestion, versioning and archiving")
    parser.add_argument("--input", default="/input/case.json")
    parser.add_argument("--task", default="/input/task.md")
    parser.add_argument("--out", default="/app/output")
    parser.add_argument("--stage", default="prepare", choices=("prepare", "finalize"))
    parser.add_argument("--decisions", default="")
    args = parser.parse_args(argv)

    case_path = Path(args.input)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    case, err = K.load_case(case_path)
    case_id = K.get_case_id(case) if case else "unknown"

    if err:
        K.error_result(out_dir, case, case_id, CHALLENGE_ID, err)
        print(err)
        return 2
    task_text = ""
    if Path(args.task).exists():
        task_text, _, _ = K.read_text(Path(args.task))

    input_dir = case_path.parent
    records = build_records(input_dir, case)
    result = K.result_skeleton(case_id, CHALLENGE_ID, K.get_contract(case))
    result["task"] = task_text[:2000] if task_text else None

    if not records:
        result["status"] = "empty"
        result["summary"] = "No research files were found under the input directory."
        result["counts"] = {"files": 0}
        K.finalize(result, out_dir, case, input_dir, summary=result["summary"])
        return 0

    chains = find_version_groups(canonical_by_hash(records))
    duplicates, dup_lookup = find_duplicates(records)
    for rec in records:
        rec["duplicate_of"] = dup_lookup.get(rec["file_id"])
    conflicts = find_conflicts(records, chains, duplicates)
    plan = archive_plan(records, case)
    items = materialize_archive(records, plan, out_dir, input_dir)

    # Metadata sidecars: one per file, preserving provenance.
    sidecar_dir = out_dir / "metadata"
    sidecar_dir.mkdir(parents=True, exist_ok=True)
    for rec in records:
        payload = {
            "file_id": rec["file_id"], "path": rec["path"],
            "sha256": rec["sha256"], "text_sha256": rec["text_sha256"],
            "metadata": rec["metadata"],
            "provenance": rec["metadata_provenance"],
            "extracted_by": f"{CHALLENGE_ID} v{K.VERSION}",
            "warnings": [rec["text_error"]] if rec["text_error"] else [],
        }
        K.write_json(sidecar_dir / f"{rec['file_id']}.json", payload)

    # Manifest
    manifest_rows = []
    for rec in records:
        item = next(i for i in items if i["file_id"] == rec["file_id"])
        manifest_rows.append({
            "file_id": rec["file_id"], "original_path": rec["path"],
            "archive_path": item["archive_path"], "sha256": rec["sha256"],
            "text_sha256": rec["text_sha256"], "size_bytes": rec["size_bytes"],
            "kind": rec["kind"], "status": rec["status"],
            "version_chain": rec.get("version_chain"),
            "version_rank": rec.get("version_rank"),
            "is_latest": rec.get("is_latest"),
            "duplicate_of": rec.get("duplicate_of"),
        })
    K.write_csv(out_dir / "manifest.csv", manifest_rows,
                ["file_id", "original_path", "archive_path", "sha256", "text_sha256",
                 "size_bytes", "kind", "status", "version_chain", "version_rank",
                 "is_latest", "duplicate_of"])

    restore = restore_record(items, input_dir, out_dir)
    K.write_json(out_dir / "restore_plan.json", restore)
    K.write_json(out_dir / "manifest.json", {
        "case_id": case_id,
        "archive_root": "archive",
        "objects": items,
        "files": [{k: v for k, v in r.items() if k != "_text"} for r in records],
    })

    if args.decisions and Path(args.decisions).exists():
        decisions, derr = K.read_json_arg(args.decisions)
        if derr:
            result["uncertainty"].append(derr)
        else:
            apply_decisions(conflicts, decisions, result)

    unreadable = [r["file_id"] for r in records if r["status"] != "ok"]
    open_conflicts = [c["conflict_id"] for c in conflicts if c["status"] == "open"]
    status = "ok"
    if unreadable or open_conflicts:
        status = "partial"

    result.update({
        "status": status,
        "files": [{k: v for k, v in r.items() if k != "_text"} for r in records],
        "version_chains": chains,
        "duplicates": duplicates,
        "conflicts": conflicts,
        "archive": {
            "layout": "archive/<year>/<kind>/<slug>__<sha256:8><ext>",
            "immutable": True,
            "originals_untouched": True,
            "objects": items,
            "sha256sums": "archive/SHA256SUMS",
            "retention_years": (case.get("archive") or {}).get("retention_years")
            if isinstance(case.get("archive"), dict) else case.get("retention_years"),
            "access_scope": (case.get("archive") or {}).get("access_scope")
            if isinstance(case.get("archive"), dict) else case.get("access_scope"),
        },
        "restore": {"plan": "restore_plan.json", "rollback_scope": "archive copies only"},
        "counts": {
            "files": len(records),
            "unique_by_sha256": len({r["sha256"] for r in records}),
            "duplicate_groups": len(duplicates),
            "duplicate_files": sum(len(g["member_ids"]) - 1 for g in duplicates),
            "version_chains": len(chains),
            "versioned_files": sum(len(c["file_ids"]) for c in chains),
            "conflicts": len(conflicts),
            "open_conflicts": len(open_conflicts),
            "unreadable": len(unreadable),
            "total_bytes": sum(r["size_bytes"] for r in records),
        },
        "metadata_sidecars": f"metadata/*.json ({len(records)} files)",
        "outputs": {
            "manifest_csv": "manifest.csv",
            "manifest_json": "manifest.json",
            "restore_plan": "restore_plan.json",
            "archive": "archive/",
            "sidecars": "metadata/",
        },
    })

    # Human-readable inventory.
    lines = [f"# Ingestion report — {case_id}", "",
             f"Status: `{status}`. Files: {len(records)}; unique by SHA-256: "
             f"{len({r['sha256'] for r in records})}; version chains: {len(chains)}; "
             f"duplicate groups: {len(duplicates)}; conflicts: {len(conflicts)}.", "",
             "## Inventory", "",
             K.md_table(manifest_rows, ["file_id", "original_path", "kind", "size_bytes",
                                        "sha256", "version_chain", "is_latest",
                                        "duplicate_of"], ["ID", "Original path", "Kind",
                                                           "Bytes", "SHA-256", "Chain",
                                                           "Latest", "Duplicate of"]),
             "", "## Version chains", ""]
    if chains:
        for chain in chains:
            lines.append(f"### {chain['chain_id']} · `{chain['version_key']}`")
            lines.append("Order: " + " -> ".join(chain["file_ids"]) +
                         f"; latest `{chain['latest_file_id']}`.")
            for diff in chain["differences"]:
                lines.append(f"- {diff['from']} -> {diff['to']}: similarity "
                             f"{diff['similarity']}, +{diff['lines_added']}/"
                             f"-{diff['lines_removed']} lines, words delta "
                             f"{diff['words_delta']}.")
            lines.append("")
    else:
        lines.append("No multi-file version chain was detected.")
    lines += ["", "## Duplicates", ""]
    if duplicates:
        lines.append(K.md_table(duplicates, ["duplicate_group", "basis", "canonical_id",
                                             "member_ids", "reason"]))
    else:
        lines.append("No duplicates detected.")
    lines += ["", "## Conflicts", ""]
    if conflicts:
        lines.append(K.md_table(conflicts, ["conflict_id", "type", "severity", "file_ids",
                                            "field", "message", "status"]))
    else:
        lines.append("No conflicts detected.")
    lines += ["", "## Archive", "",
              "Originals were not moved or deleted. Each file was copied to a "
              "content-addressed path and verified against its SHA-256.",
              "", "See `manifest.csv`, `manifest.json`, `restore_plan.json` and "
              "`archive/SHA256SUMS`."]
    K.write_text(out_dir / "inventory.md", "\n".join(lines))

    result["summary"] = (f"Ingested {len(records)} files ({len({r['sha256'] for r in records})} "
                         f"unique by content), built {len(chains)} version chains, found "
                         f"{len(duplicates)} duplicate groups and {len(conflicts)} conflicts; "
                         f"archived verified copies without touching originals.")
    result["evidence"] = [
        {"claim": f"{len(records)} source files hashed", "source": "manifest.csv",
         "locator": "rows file_id=F001.."},
        {"claim": "archive copies verified", "source": "archive/SHA256SUMS",
         "locator": "every line"},
        {"claim": "originals untouched", "source": "manifest.json",
         "locator": "files[].source_path + sha256"},
    ]
    if unreadable:
        result["uncertainty"].append(
            f"{len(unreadable)} file(s) could not be text-extracted: {unreadable}; bytes were still hashed and archived.")
    if open_conflicts:
        result["uncertainty"].append(
            f"{len(open_conflicts)} conflict(s) remain open: {open_conflicts}.")
    if not chains:
        result["uncertainty"].append("No version chain met the conservative grouping rule.")
    result["missing"] = sorted({k for r in records for k, v in r["metadata"].items()
                                if v is None})
    if args.stage == "finalize":
        K.add_change(result, "finalize with decisions" if args.decisions else "finalize")

    K.finalize(result, out_dir, case, input_dir,
               artifacts=[(out_dir / "manifest.csv", "manifest"),
                          (out_dir / "manifest.json", "manifest"),
                          (out_dir / "inventory.md", "report"),
                          (out_dir / "restore_plan.json", "restore-plan"),
                          (out_dir / "archive/SHA256SUMS", "checksums")],
               summary=result["summary"],
               alias_map={"inventory": "files", "archive_manifest": "archive",
                          "restore_plan": "restore", "conflict_log": "conflicts"})
    print(json.dumps({"status": status, "files": len(records),
                      "version_chains": len(chains), "duplicates": len(duplicates),
                      "conflicts": len(conflicts), "out": str(out_dir)},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
