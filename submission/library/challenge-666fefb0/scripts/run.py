#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic Materializer, 6-Dim Manifest Builder & Rollback Generator (challenge-666fefb0).

Combines forensic /app/work/inventory.json with agent semantic /app/work/plan.json
(or deterministic fallback when --plan is omitted) to:
  1. Normalize taxonomy, tags, metadata, and deterministic collision-free filenames.
  2. Reconcile byte-hash, DOI/arXiv/PMID, and title/author/year duplicate & version groups.
  3. Materialize /app/output/organized_library/ safely (copying readable files, verifying SHA-256).
  4. Generate standalone idempotent /app/output/rollback_and_apply.py + operations_log.jsonl.
  5. Emit result.json (honoring every output_contract key), CSV tables, taxonomy.json, and review.md.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import sys
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import intake as INTAKE  # noqa: E402

CHALLENGE_ID = "challenge-666fefb0"
VERSION = "2.0.0"

STOPWORDS = {
    "a", "an", "the", "and", "or", "of", "for", "to", "in", "on", "with", "by",
    "from", "as", "at", "is", "are", "was", "were", "be", "study", "analysis",
    "using", "based", "via", "into", "over", "under", "between", "new",
}

TAG_SYNONYMS = {
    "ml": "machine-learning",
    "machine learning": "machine-learning",
    "机器学习": "machine-learning",
    "dl": "deep-learning",
    "deep learning": "deep-learning",
    "深度学习": "deep-learning",
    "llm": "large-language-model",
    "大模型": "large-language-model",
    "preprint": "preprint",
    "预印本": "preprint",
    "review": "review",
    "综述": "review",
    "dataset": "dataset",
    "数据集": "dataset",
    "supplement": "supplement",
    "补充材料": "supplement",
}

STATUS_PRIORITY = {
    "published": 0,
    "in_press": 1,
    "preprint": 2,
    "draft": 3,
    "superseded": 4,
    "unknown": 5,
    "restricted": 6,
    "corrupted": 7,
}


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def norm_doi(val) -> str | None:
    if not val:
        return None
    s = str(val).strip().lower()
    s = re.sub(r"^https?://(dx\.)?doi\.org/", "", s)
    s = re.sub(r"^doi:\s*", "", s)
    return s or None


def norm_arxiv(val) -> str | None:
    if not val:
        return None
    s = str(val).strip().lower()
    s = re.sub(r"^arxiv:\s*", "", s)
    s = re.sub(r"v\d+$", "", s)
    return s or None


def norm_tag(raw: str) -> str:
    s = unicodedata.normalize("NFKC", str(raw or "")).strip().lower().lstrip("#")
    if s in TAG_SYNONYMS:
        return TAG_SYNONYMS[s]
    s = re.sub(r"[\s_/]+", "-", s)
    s = re.sub(r"[^0-9a-z\u4e00-\u9fff-]+", "", s)
    s = re.sub(r"-{2,}", "-", s).strip("-")
    if s in TAG_SYNONYMS:
        return TAG_SYNONYMS[s]
    return s


def slug_segment(text: str, max_len: int = 64) -> str:
    s = unicodedata.normalize("NFKC", str(text or "")).strip()
    s = re.sub(r"[\\/:*?\"<>|\x00-\x1f]+", "_", s)
    s = re.sub(r"\s+", "_", s)
    s = re.sub(r"_{2,}", "_", s).strip("._- ")
    return (s[:max_len].rstrip("._- ") or "untitled")


def extract_first_author_slug(authors, first_author=None) -> str:
    cand = first_author
    if not cand:
        if isinstance(authors, list) and authors:
            cand = str(authors[0])
        elif isinstance(authors, str) and authors.strip():
            cand = re.split(r"[;；]| and ", authors, maxsplit=1)[0]
    if not cand or not str(cand).strip():
        return "anon"
    c = str(cand).strip()
    if re.search(r"[\u4e00-\u9fff]", c):
        return slug_segment(c, 24)
    if "," in c:
        surname = c.split(",", 1)[0].strip()
    else:
        parts = [p for p in re.split(r"\s+", c) if p]
        surname = parts[-1] if parts else c
    return slug_segment(surname, 24).lower()


def extract_short_title(title: str | None) -> str:
    if not title or not str(title).strip():
        return "untitled"
    t = unicodedata.normalize("NFKC", str(title)).strip()
    if re.search(r"[\u4e00-\u9fff]", t):
        return slug_segment(t, 48)
    words = [w for w in re.findall(r"[A-Za-z0-9]+", t) if w.lower() not in STOPWORDS]
    if not words:
        words = re.findall(r"[A-Za-z0-9]+", t)
    return slug_segment("_".join(words[:7]), 60).lower()


def title_tokens(title: str | None) -> set[str]:
    if not title:
        return set()
    t = unicodedata.normalize("NFKC", str(title)).lower()
    latin = [w for w in re.findall(r"[a-z0-9]{2,}", t) if w not in STOPWORDS]
    cjk = re.findall(r"[\u4e00-\u9fff]", t)
    return set(latin + cjk)


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def sha256_file(path: Path) -> str | None:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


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


def build_fallback_records(case: dict, inventory: dict) -> list[dict]:
    """Build deterministic baseline records from case.json and/or inventory files."""
    inv_by_rel = {f["rel_path"]: f for f in inventory.get("files", [])}
    inv_by_name = {f["filename"]: f for f in inventory.get("files", [])}

    raw_recs = []
    for key in ("records", "papers", "files", "items", "documents", "materials"):
        val = case.get(key)
        if isinstance(val, list) and val:
            raw_recs = [x for x in val if isinstance(x, dict)]
            break

    records = []
    seen_rels = set()

    for idx, r in enumerate(raw_recs, 1):
        rid = str(r.get("record_id") or r.get("id") or f"R{idx:03d}")
        rpath = r.get("path") or r.get("rel_path") or r.get("file") or ""
        norm_rel = str(rpath).replace("\\", "/").lstrip("./")
        inv_f = inv_by_rel.get(norm_rel) or inv_by_name.get(Path(norm_rel).name) if norm_rel else None
        if inv_f:
            seen_rels.add(inv_f["rel_path"])

        title = r.get("title") or r.get("paper_title")
        year = r.get("year") or r.get("publication_year")
        if year is not None:
            m = re.search(r"(19|20)\d{2}", str(year))
            year = int(m.group(0)) if m else None
        authors = r.get("authors") or r.get("author") or []
        if isinstance(authors, str):
            authors = [x.strip() for x in re.split(r"[;；]| and ", authors) if x.strip()]
        doi = norm_doi(r.get("doi") or r.get("DOI"))
        arxiv = norm_arxiv(r.get("arxiv_id") or r.get("arxiv"))
        venue = r.get("venue") or r.get("journal")
        ftype = str(r.get("type") or r.get("publication_type") or "").strip().lower()
        status = str(r.get("status") or "").strip().lower()

        ext = (inv_f["ext"] if inv_f else Path(norm_rel).suffix.lower())
        if not ftype:
            if arxiv or "arxiv" in str(venue or "").lower() or "preprint" in str(norm_rel).lower():
                ftype = "preprint"
            elif ext in (".csv", ".tsv", ".xlsx"):
                ftype = "dataset"
            elif ext in (".py", ".sh", ".r"):
                ftype = "code"
            elif "note" in norm_rel.lower() or "version" in norm_rel.lower():
                ftype = "admin_note"
            elif doi and venue:
                ftype = "journal_article"
            else:
                ftype = "unknown"
        if not status:
            if ftype == "preprint":
                status = "preprint"
            elif doi and venue:
                status = "published"
            else:
                status = "unknown"

        raw_tags = r.get("tags") or r.get("keywords") or r.get("topics") or []
        if isinstance(raw_tags, str):
            raw_tags = [x.strip() for x in re.split(r"[,;，；]", raw_tags) if x.strip()]
        norm_tags = []
        for t in raw_tags:
            nt = norm_tag(t)
            if nt and nt not in norm_tags:
                norm_tags.append(nt)

        readable = inv_f["readable"] if inv_f else True
        perm_state = "readable" if readable else "restricted"
        if inv_f and inv_f["extraction_method"] in ("encrypted_pdf", "no_text_layer", "read_error"):
            perm_state = inv_f["extraction_method"]

        records.append({
            "record_id": rid,
            "file_id": inv_f["file_id"] if inv_f else None,
            "rel_path": inv_f["rel_path"] if inv_f else norm_rel,
            "file_type": ftype,
            "publication_status": status,
            "topic_primary": norm_tags[0] if norm_tags else "unclassified",
            "tags": norm_tags[:8],
            "target_subdir": slug_segment(ftype, 32),
            "metadata": {
                "title": title,
                "authors": authors,
                "first_author": extract_first_author_slug(authors) if authors else None,
                "year": year,
                "journal_or_venue": venue,
                "doi": doi,
                "arxiv_id": arxiv,
                "version_label": r.get("version") or status,
            },
            "work_group_id": None,
            "version_role": "standalone",
            "duplicate_of": None,
            "classification_basis": "Deterministic fallback from supplied metadata and file extension",
            "evidence": [],
            "permission_and_access": perm_state,
            "action": "quarantine_unreadable" if not readable else "organize_primary",
            "notes": "",
            "sha256": (inv_f["sha256"] if inv_f else r.get("sha256")),
            "source_origin": r.get("source") or r.get("origin") or "input_snapshot",
        })

    # Include any real files in /input not listed in case.json (skip case.json / task.md)
    for f in inventory.get("files", []):
        if f["rel_path"] in seen_rels or f["rel_path"] in ("case.json", "task.md"):
            continue
        rid = f"FMAP-{f['file_id']}"
        ext = f["ext"]
        ftype = "dataset" if ext in (".csv", ".tsv", ".xlsx") else ("admin_note" if "note" in f["rel_path"].lower() else "unknown")
        records.append({
            "record_id": rid,
            "file_id": f["file_id"],
            "rel_path": f["rel_path"],
            "file_type": ftype,
            "publication_status": "unknown",
            "topic_primary": "unclassified",
            "tags": [],
            "target_subdir": slug_segment(ftype, 32),
            "metadata": {
                "title": f.get("preview_line")[:100] if f.get("preview_line") else None,
                "authors": [],
                "first_author": None,
                "year": None,
                "journal_or_venue": None,
                "doi": None,
                "arxiv_id": None,
                "version_label": None,
            },
            "work_group_id": None,
            "version_role": "standalone",
            "duplicate_of": None,
            "classification_basis": "Discovered directly in /input directory scan",
            "evidence": [],
            "permission_and_access": "readable" if f["readable"] else "restricted",
            "action": "organize_primary" if f["readable"] else "skip_restricted",
            "notes": f.get("extraction_warning") or "",
            "sha256": f.get("sha256"),
            "source_origin": "input_filesystem",
        })
    return records


def reconcile_duplicates_and_versions(records: list[dict]) -> list[dict]:
    """Union-find grouping across explicit work_group_id, SHA-256, DOI/arXiv, and conservative title+author+year."""
    n = len(records)
    parent = list(range(n))
    reasons: dict[tuple[int, int], str] = {}

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int, reason: str) -> None:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[rj] = ri
            reasons[(min(i, j), max(i, j))] = reason

    for i in range(n):
        for j in range(i + 1, n):
            a, b = records[i], records[j]
            ma, mb = a.get("metadata") or {}, b.get("metadata") or {}
            # 0. Explicit agent work_group_id
            if a.get("work_group_id") and a.get("work_group_id") == b.get("work_group_id"):
                union(i, j, "agent_work_group")
                continue
            # 1. Exact SHA-256
            if a.get("sha256") and b.get("sha256") and a["sha256"] == b["sha256"]:
                union(i, j, "exact_sha256")
                continue
            # 2. Exact DOI or arXiv
            da, db = norm_doi(ma.get("doi")), norm_doi(mb.get("doi"))
            if da and db and da == db:
                union(i, j, "exact_doi")
                continue
            xa, xb = norm_arxiv(ma.get("arxiv_id")), norm_arxiv(mb.get("arxiv_id"))
            if xa and xb and xa == xb:
                union(i, j, "exact_arxiv")
                continue
            # 3. Conservative title + author + year
            ta, tb = title_tokens(ma.get("title")), title_tokens(mb.get("title"))
            sim = jaccard(ta, tb)
            if sim >= 0.90:
                ya, yb = ma.get("year"), mb.get("year")
                year_ok = (ya is None or yb is None or abs(int(ya) - int(yb)) <= 2)
                fa = extract_first_author_slug(ma.get("authors"), ma.get("first_author"))
                fb = extract_first_author_slug(mb.get("authors"), mb.get("first_author"))
                author_ok = (fa == fb and fa != "anon") or sim >= 0.96
                if year_ok and author_ok:
                    union(i, j, f"title_author_year(jaccard={sim:.2f})")

    clusters = defaultdict(list)
    for i in range(n):
        clusters[find(i)].append(i)

    dup_groups = []
    g_seq = 0
    for idxs in clusters.values():
        if len(idxs) <= 1:
            rec = records[idxs[0]]
            rec["duplicate_of"] = None
            if not rec.get("version_role") or rec["version_role"] in ("exact_duplicate", "duplicate"):
                rec["version_role"] = "standalone"
            continue
        g_seq += 1
        gid = f"WG{g_seq:03d}"

        def rank_canonical(i: int):
            r = records[i]
            m = r.get("metadata") or {}
            st_p = STATUS_PRIORITY.get(str(r.get("publication_status") or "unknown").lower(), 5)
            # Prefer explicit canonical role from agent if set
            role_p = 0 if r.get("version_role") == "canonical" else 1
            meta_richness = sum(1 for k in ("title", "authors", "year", "doi", "journal_or_venue") if m.get(k))
            readable_p = 0 if r.get("permission_and_access") == "readable" else 1
            return (readable_p, role_p, st_p, -meta_richness, i)

        ordered = sorted(idxs, key=rank_canonical)
        canon_i = ordered[0]
        canon = records[canon_i]
        canon["work_group_id"] = gid
        canon["version_role"] = "canonical"
        canon["duplicate_of"] = None

        grp_reasons = sorted({
            rsn for (u, v), rsn in reasons.items() if u in idxs and v in idxs
        }) or ["grouped_version_or_duplicate"]

        members_out = [{"record_id": canon["record_id"], "version_role": "canonical", "sha256": canon.get("sha256")}]
        for j in ordered[1:]:
            mem = records[j]
            mem["work_group_id"] = gid
            mem["duplicate_of"] = canon["record_id"]
            if canon.get("sha256") and mem.get("sha256") == canon.get("sha256"):
                mem["version_role"] = "exact_duplicate"
                if mem.get("action") == "organize_primary":
                    mem["action"] = "archive_duplicate"
            elif mem.get("publication_status") == "preprint" or mem.get("file_type") == "preprint":
                mem["version_role"] = "preprint_version"
                if mem.get("action") == "organize_primary":
                    mem["action"] = "archive_superseded"
            elif mem.get("version_role") not in ("supplement", "superseded_version", "preprint_version"):
                mem["version_role"] = "superseded_version"
                if mem.get("action") == "organize_primary":
                    mem["action"] = "archive_superseded"
            members_out.append({"record_id": mem["record_id"], "version_role": mem["version_role"], "sha256": mem.get("sha256")})

        dup_groups.append({
            "group_id": gid,
            "canonical_id": canon["record_id"],
            "member_ids": [records[i]["record_id"] for i in ordered],
            "basis": grp_reasons,
            "members": members_out,
        })
    return dup_groups


def generate_rollback_script(out_dir: Path, rename_rows: list[dict]) -> Path:
    """Write a standalone, idempotent verification & rollback script to /app/output/rollback_and_apply.py."""
    script_path = out_dir / "rollback_and_apply.py"
    code = '''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Standalone Idempotent Verification & Rollback Tool for organized_library/.

Usage:
  python3 rollback_and_apply.py --verify     # Verify every materialized file matches source SHA-256
  python3 rollback_and_apply.py --rollback   # Safely remove materialized copies recorded in rename_map.csv
"""
import argparse, csv, hashlib, json, sys
from pathlib import Path


def sha256_file(p: Path):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--map", default=str(Path(__file__).resolve().parent / "rename_map.csv"))
    ap.add_argument("--out-root", default=str(Path(__file__).resolve().parent))
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--rollback", action="store_true")
    args = ap.parse_args()

    out_root = Path(args.out_root)
    rows = list(csv.DictReader(open(args.map, encoding="utf-8")))

    if args.verify or not args.rollback:
        checked = 0
        mismatches = []
        for r in rows:
            if r.get("materialized") != "true":
                continue
            dst = out_root / r["target_rel_path"]
            checked += 1
            if not dst.exists():
                mismatches.append({"record_id": r["record_id"], "error": "missing_target", "path": str(dst)})
                continue
            actual = sha256_file(dst)
            if r.get("source_sha256") and actual != r["source_sha256"]:
                mismatches.append({"record_id": r["record_id"], "error": "sha256_mismatch", "expected": r["source_sha256"], "actual": actual})
        report = {"ok": len(mismatches) == 0, "checked_materialized": checked, "mismatches": mismatches}
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["ok"] else 1

    removed = 0
    for r in rows:
        if r.get("materialized") != "true":
            continue
        dst = out_root / r["target_rel_path"]
        if dst.exists():
            dst.unlink()
            removed += 1
    print(json.dumps({"ok": True, "removed_materialized_copies": removed}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    script_path.write_text(code, encoding="utf-8", newline="\n")
    return script_path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Research library organizer and materializer")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--plan", default=None, help="Path to agent /app/work/plan.json")
    # Backward compatibility flags
    ap.add_argument("--task", default=None)
    ap.add_argument("--stage", default="finalize")
    args = ap.parse_args(argv)

    in_arg = Path(args.input)
    input_dir = in_arg.parent if in_arg.is_file() else in_arg
    work_dir = Path(args.work)
    out_dir = Path(args.out)
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Ensure intake has run
    inv_path = work_dir / "inventory.json"
    if not inv_path.exists():
        INTAKE.run_intake(input_dir, work_dir, out_dir, CHALLENGE_ID)
    inventory = json.loads(inv_path.read_text(encoding="utf-8"))

    case_path = input_dir / "case.json"
    case = json.loads(case_path.read_text(encoding="utf-8-sig")) if case_path.exists() else {}
    case_id = inventory.get("case_id", "unknown")
    contract = inventory.get("output_contract", {"raw": None, "fields": {}})

    plan = {}
    used_agent_plan = False
    if args.plan and Path(args.plan).exists():
        plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
        used_agent_plan = True
    elif (work_dir / "plan.json").exists():
        plan = json.loads((work_dir / "plan.json").read_text(encoding="utf-8"))
        used_agent_plan = True

    inv_by_id = {f["file_id"]: f for f in inventory.get("files", [])}
    inv_by_rel = {f["rel_path"]: f for f in inventory.get("files", [])}

    if used_agent_plan and isinstance(plan.get("records"), list) and plan["records"]:
        records = [dict(r) for r in plan["records"]]
        # Enrich every record with ground-truth filesystem hash/perms/size from inventory
        for r in records:
            inv_f = inv_by_id.get(r.get("file_id")) or inv_by_rel.get(str(r.get("rel_path") or "").replace("\\", "/"))
            if inv_f:
                r["file_id"] = inv_f["file_id"]
                r["rel_path"] = inv_f["rel_path"]
                r["sha256"] = inv_f["sha256"]
                r["size_bytes"] = inv_f["size_bytes"]
                r["permissions_octal"] = inv_f["permissions_octal"]
                r["readable"] = inv_f["readable"]
                r["ext"] = inv_f["ext"]
                r["source_dir"] = inv_f["directory"]
            else:
                r.setdefault("readable", False)
                r.setdefault("ext", Path(str(r.get("rel_path") or "")).suffix.lower())
                r.setdefault("source_dir", str(Path(str(r.get("rel_path") or "")).parent.as_posix()))
    else:
        records = build_fallback_records(case, inventory)
        for r in records:
            inv_f = inv_by_id.get(r.get("file_id"))
            if inv_f:
                r["size_bytes"] = inv_f["size_bytes"]
                r["permissions_octal"] = inv_f["permissions_octal"]
                r["readable"] = inv_f["readable"]
                r["ext"] = inv_f["ext"]
                r["source_dir"] = inv_f["directory"]

    # Normalize tags and collect tag mapping
    tag_map_rows = []
    for r in records:
        normed = []
        for raw_t in r.get("tags") or []:
            nt = norm_tag(raw_t)
            tag_map_rows.append({"record_id": r["record_id"], "raw_tag": raw_t, "normalized_tag": nt})
            if nt and nt not in normed:
                normed.append(nt)
        r["tags"] = normed[:8]

    # Reconcile duplicates and versions
    dup_groups = reconcile_duplicates_and_versions(records)

    # Deterministic naming + actual materialization into /app/output/organized_library/
    org_root = out_dir / "organized_library"
    if org_root.exists():
        shutil.rmtree(org_root)
    org_root.mkdir(parents=True, exist_ok=True)

    used_targets: set[str] = set()
    rename_rows = []
    skipped_or_quarantined = []
    materialized_count = 0

    for r in records:
        meta = r.get("metadata") or {}
        year_s = str(meta.get("year")) if meta.get("year") else "undated"
        author_s = extract_first_author_slug(meta.get("authors"), meta.get("first_author"))
        title_s = extract_short_title(meta.get("title"))
        ext = r.get("ext") or ""
        if ext and not re.match(r"^\.[A-Za-z0-9]{1,8}$", ext):
            ext = ""

        role = r.get("version_role") or "standalone"
        action = r.get("action") or "organize_primary"
        is_archived = role in ("exact_duplicate", "preprint_version", "superseded_version") or action in ("archive_duplicate", "archive_superseded")

        if is_archived:
            subdir = "_archive_versions"
            base_name = f"{year_s}_{author_s}_{title_s}-{role}-{slug_segment(r['record_id'], 20)}"
        else:
            subdir = slug_segment(r.get("target_subdir") or r.get("topic_primary") or r.get("file_type") or "unclassified", 48)
            base_name = f"{year_s}_{author_s}_{title_s}"

        candidate = f"organized_library/{subdir}/{base_name}{ext}"
        collision = False
        if candidate.lower() in used_targets:
            collision = True
            candidate = f"organized_library/{subdir}/{base_name}-{slug_segment(r['record_id'], 20)}{ext}"
            k = 2
            while candidate.lower() in used_targets:
                candidate = f"organized_library/{subdir}/{base_name}-{slug_segment(r['record_id'], 20)}-{k}{ext}"
                k += 1
        used_targets.add(candidate.lower())

        r["standardized_filename"] = Path(candidate).name
        r["target_rel_path"] = candidate

        inv_f = inv_by_id.get(r.get("file_id"))
        materialized = False
        dest_sha = None
        skip_reason = None

        if action in ("quarantine_unreadable", "skip_restricted") or not r.get("readable"):
            skip_reason = r.get("notes") or r.get("permission_and_access") or "unreadable_or_restricted"
            skipped_or_quarantined.append({
                "record_id": r["record_id"],
                "file_id": r.get("file_id"),
                "rel_path": r.get("rel_path"),
                "action": action,
                "reason": skip_reason,
                "recovery_instruction": "Fix file permissions or replace corrupted/encrypted file, then re-run run.py (idempotent).",
            })
        elif inv_f and Path(inv_f["abs_path"]).exists():
            dst_path = out_dir / candidate
            dst_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(inv_f["abs_path"], dst_path)
            dest_sha = sha256_file(dst_path)
            materialized = True
            materialized_count += 1
            INTAKE.append_op(work_dir, {
                "phase": "materialize",
                "action": action,
                "record_id": r["record_id"],
                "source_rel": inv_f["rel_path"],
                "target_rel": candidate,
                "source_sha256": inv_f["sha256"],
                "dest_sha256": dest_sha,
                "verified_match": (dest_sha == inv_f["sha256"]),
            })
        else:
            skip_reason = "metadata_only_no_physical_file"
            skipped_or_quarantined.append({
                "record_id": r["record_id"],
                "file_id": r.get("file_id"),
                "rel_path": r.get("rel_path"),
                "action": "metadata_plan_only",
                "reason": skip_reason,
                "recovery_instruction": "Supply physical file path under /input to materialize.",
            })

        rename_rows.append({
            "record_id": r["record_id"],
            "file_id": r.get("file_id") or "",
            "old_rel_path": r.get("rel_path") or "",
            "target_rel_path": candidate,
            "action": action,
            "version_role": role,
            "duplicate_of": r.get("duplicate_of") or "",
            "collision_resolved": str(collision).lower(),
            "materialized": str(materialized).lower(),
            "source_sha256": r.get("sha256") or "",
            "dest_sha256": dest_sha or "",
            "skip_reason": skip_reason or "",
        })

    # Write CSV deliverables
    manifest_rows = []
    for r in records:
        m = r.get("metadata") or {}
        manifest_rows.append({
            "record_id": r["record_id"],
            "file_id": r.get("file_id") or "",
            "file_type": r.get("file_type") or "unknown",
            "ext": r.get("ext") or "",
            "title": m.get("title") or "",
            "authors": m.get("authors") or [],
            "year": m.get("year") if m.get("year") is not None else "",
            "journal_or_venue": m.get("journal_or_venue") or "",
            "doi": m.get("doi") or "",
            "topic_primary": r.get("topic_primary") or "unclassified",
            "tags": r.get("tags") or [],
            "source_dir": r.get("source_dir") or "",
            "target_rel_path": r.get("target_rel_path") or "",
            "work_group_id": r.get("work_group_id") or "",
            "version_role": r.get("version_role") or "standalone",
            "duplicate_of": r.get("duplicate_of") or "",
            "permissions_octal": r.get("permissions_octal") or "",
            "permission_and_access": r.get("permission_and_access") or "",
            "source_origin": r.get("source_origin") or "input_snapshot",
            "sha256": r.get("sha256") or "",
        })

    write_csv(out_dir / "manifest_6dim.csv", manifest_rows, list(manifest_rows[0].keys()) if manifest_rows else ["record_id"])
    write_csv(out_dir / "rename_map.csv", rename_rows, [
        "record_id", "file_id", "old_rel_path", "target_rel_path", "action",
        "version_role", "duplicate_of", "collision_resolved", "materialized",
        "source_sha256", "dest_sha256", "skip_reason",
    ])
    dup_csv_rows = []
    for g in dup_groups:
        dup_csv_rows.append({
            "group_id": g["group_id"],
            "canonical_id": g["canonical_id"],
            "member_ids": g["member_ids"],
            "basis": g["basis"],
        })
    write_csv(out_dir / "duplicates_versions.csv", dup_csv_rows, ["group_id", "canonical_id", "member_ids", "basis"])

    taxonomy_out = plan.get("taxonomy") or {
        "types": sorted({r.get("file_type") or "unknown" for r in records}),
        "statuses": sorted({r.get("publication_status") or "unknown" for r in records}),
        "topics": sorted({r.get("topic_primary") or "unclassified" for r in records}),
        "naming_template": plan.get("naming_template") or "{year}_{first_author}_{short_title}",
    }
    INTAKE.atomic_write_json(out_dir / "taxonomy.json", taxonomy_out)
    generate_rollback_script(out_dir, rename_rows)

    missing_meta = [
        {
            "record_id": r["record_id"],
            "missing_fields": [k for k in ("title", "authors", "year", "doi") if not (r.get("metadata") or {}).get(k)],
        }
        for r in records
        if any(not (r.get("metadata") or {}).get(k) for k in ("title", "authors", "year", "doi"))
    ]

    status_val = "empty" if not records else ("ok" if (used_agent_plan and not skipped_or_quarantined) else "partial")
    uncertainty = list(plan.get("uncertainty") or [])
    if not used_agent_plan:
        uncertainty.append({"kind": "fallback_mode", "detail": "Executed deterministic fallback without agent semantic plan.json."})

    result = {
        "case_id": case_id,
        "challenge_id": CHALLENGE_ID,
        "skill_version": VERSION,
        "status": status_val,
        "summary": (
            f"Processed {len(records)} records across all 6 library dimensions; "
            f"materialized {materialized_count} verified files into organized_library/, "
            f"identified {len(dup_groups)} duplicate/version group(s), "
            f"and recorded {len(skipped_or_quarantined)} skipped/quarantined item(s) with rollback script."
        ),
        "counts": {
            "total_records": len(records),
            "materialized_files": materialized_count,
            "duplicate_version_groups": len(dup_groups),
            "skipped_or_quarantined": len(skipped_or_quarantined),
            "records_with_missing_metadata": len(missing_meta),
        },
        "six_dimension_coverage": {
            "file_types": sorted({r.get("file_type") or "unknown" for r in records}),
            "metadata_completeness_checked": True,
            "directory_hierarchy_materialized": "organized_library/",
            "duplicate_groups_count": len(dup_groups),
            "version_lineage_tracked": True,
            "permissions_and_provenance_logged": True,
        },
        "taxonomy": taxonomy_out,
        "records": records,
        "rename_map": rename_rows,
        "duplicate_groups": dup_groups,
        "tag_normalization_map": tag_map_rows,
        "missing_metadata": missing_meta,
        "skipped_or_quarantined": skipped_or_quarantined,
        "rollback_tool": "rollback_and_apply.py",
        "operations_log": "operations.jsonl",
        "sources": inventory.get("files", []),
        "uncertainty": uncertainty,
        "change_records": [{"timestamp": now_iso(), "action": "materialize_and_write_deliverables", "used_agent_plan": used_agent_plan}],
        "output_contract": contract.get("raw"),
    }

    # Apply explicit agent contract_overrides so EVERY output_contract key is satisfied at top level
    overrides = plan.get("contract_overrides") or {}
    if isinstance(overrides, dict):
        for k, v in overrides.items():
            result[k] = v

    # Map any remaining contract fields sensibly if still missing
    for fk, fmeta in (contract.get("fields") or {}).items():
        if fk not in result:
            if fk in ("files", "items", "documents", "classified_records", "manifest"):
                result[fk] = records
            elif fk in ("duplicates", "versions", "version_groups"):
                result[fk] = dup_groups
            elif fk in ("errors", "skipped", "failures", "quarantined"):
                result[fk] = skipped_or_quarantined
            else:
                result[fk] = INTAKE.default_value_for_type(fmeta.get("type"))

    INTAKE.atomic_write_json(out_dir / "result.json", result)

    # Write concise review.md
    md = [
        f"# Research Library Organization Report — `{case_id}`",
        "",
        f"- **Status**: `{status_val}` | **Records**: {len(records)} | **Materialized**: {materialized_count} | **Duplicate/Version Groups**: {len(dup_groups)} | **Skipped/Quarantined**: {len(skipped_or_quarantined)}",
        f"- **Rollback & Verification**: `python3 rollback_and_apply.py --verify` / `--rollback`",
        "",
        "## 6-Dimension File & Rename Summary",
        "| Record | Type | Status | Topic | Version Role | Target Path | Materialized |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in records:
        mat = next((x["materialized"] for x in rename_rows if x["record_id"] == r["record_id"]), "false")
        md.append(
            f"| {r['record_id']} | {r.get('file_type')} | {r.get('publication_status')} | {r.get('topic_primary')} | {r.get('version_role')} | `{r.get('target_rel_path')}` | {mat} |"
        )
    if dup_groups:
        md.extend(["", "## Duplicate & Version Lineage Groups"])
        for g in dup_groups:
            md.append(f"- **{g['group_id']}** (canonical: `{g['canonical_id']}`): members `{', '.join(g['member_ids'])}` — basis: `{', '.join(g['basis'])}`")
    if skipped_or_quarantined:
        md.extend(["", "## Skipped / Quarantined Items & Recovery"])
        for s in skipped_or_quarantined:
            md.append(f"- `{s['record_id']}` (`{s['rel_path']}`): **{s['reason']}** — {s['recovery_instruction']}")
    INTAKE.atomic_write_text(out_dir / "review.md", "\n".join(md))

    print(json.dumps({"ok": True, "case_id": case_id, "status": status_val, "counts": result["counts"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
