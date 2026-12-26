#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Standalone full-text, metadata, alias, and version-aware search CLI for an ingested library."""

from __future__ import annotations

import argparse
import json
import re
import unicodedata
from pathlib import Path


def _tokens(text: str) -> list[str]:
    t = unicodedata.normalize("NFKC", text or "").lower()
    lat = re.findall(r"[a-z0-9][a-z0-9._\-]{1,}", t)
    cjk = re.findall(r"[\u4e00-\u9fff]+", t)
    out = list(lat)
    for r in cjk:
        out.extend([r] if len(r) == 1 else [r[i:i + 2] for i in range(len(r) - 1)])
    return out


def search_index(index_data: dict, query: str, latest_only: bool = False, limit: int = 10) -> list[dict]:
    q_norm = unicodedata.normalize("NFKC", query or "").lower().strip()
    q_toks = set(_tokens(query))
    docs = index_data.get("documents") or []
    hits = []
    for d in docs:
        if latest_only and (d.get("duplicate_of") or d.get("is_latest") is False):
            continue
        meta = d.get("metadata") or {}
        aliases = " ".join(str(x) for x in (d.get("aliases") or []))
        admin_note = str(d.get("administrative_note") or "")
        header_blob = " ".join([
            str(d.get("file_id") or ""),
            str(d.get("path") or ""),
            aliases,
            admin_note,
            str(meta.get("title") or ""),
            " ".join(meta.get("authors") or []) if isinstance(meta.get("authors"), list) else str(meta.get("authors") or ""),
            str(meta.get("year") or ""),
            str(meta.get("doi") or ""),
            str(meta.get("project") or ""),
            str(meta.get("instrument") or ""),
            " ".join(meta.get("tags") or []) if isinstance(meta.get("tags"), list) else "",
        ]).lower()
        body_snippets = d.get("snippets") or []
        body_blob = " ".join(s.get("text", "") for s in body_snippets).lower()

        score = 0.0
        matched_snippet = None
        if q_norm and q_norm in header_blob:
            score += 6.0
        if q_norm and q_norm in body_blob:
            score += 4.0
        if q_toks:
            h_toks = set(_tokens(header_blob))
            b_toks = set(_tokens(body_blob))
            score += 3.0 * (len(q_toks & h_toks) / len(q_toks))
            score += 2.0 * (len(q_toks & b_toks) / len(q_toks))
        if d.get("is_latest") is not False and not d.get("duplicate_of"):
            score += 0.25

        for sn in body_snippets:
            st = sn.get("text", "")
            st_low = st.lower()
            if (q_norm and q_norm in st_low) or (q_toks and (q_toks & set(_tokens(st_low)))):
                matched_snippet = sn
                break
        if matched_snippet is None and body_snippets:
            matched_snippet = body_snippets[0]

        if score >= 0.45:
            hits.append({
                "file_id": d["file_id"],
                "path": d["path"],
                "archive_path": d.get("archive_path"),
                "sha256": d.get("sha256"),
                "score": round(score, 4),
                "title": meta.get("title"),
                "year": meta.get("year"),
                "doi": meta.get("doi"),
                "aliases": d.get("aliases") or [],
                "version_chain": d.get("version_chain"),
                "version_rank": d.get("version_rank"),
                "is_latest": d.get("is_latest"),
                "superseded_by": d.get("superseded_by"),
                "duplicate_of": d.get("duplicate_of"),
                "locator": matched_snippet["locator"] if matched_snippet else f"{d['path']}#metadata",
                "excerpt": matched_snippet["text"][:280] if matched_snippet else admin_note[:280],
            })
    hits.sort(key=lambda x: (-x["score"], x["file_id"]))
    return hits[:limit]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Search ingested research library index")
    ap.add_argument("--index", default="library_index.json")
    ap.add_argument("--query", required=True)
    ap.add_argument("--latest-only", action="store_true")
    ap.add_argument("--limit", type=int, default=10)
    args = ap.parse_args(argv)
    idx_path = Path(args.index)
    data = json.loads(idx_path.read_text(encoding="utf-8"))
    hits = search_index(data, args.query, latest_only=args.latest_only, limit=args.limit)
    print(json.dumps({"query": args.query, "latest_only": args.latest_only, "count": len(hits), "results": hits},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
