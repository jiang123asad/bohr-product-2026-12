#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Standalone Runnable Version-Aware Research KB Search CLI.

Delivered into /app/output/search_kb.py alongside /app/output/kb_index.json so
both the Agent and any human reviewer can deterministically reproduce searches.

Usage:
  python3 search_kb.py --index kb_index.json --query "CO2 analyzer" --top-k 5
  python3 search_kb.py --index kb_index.json --query "jars" --version v1 --include-superseded
  python3 search_kb.py --index kb_index.json --self-check
"""

from __future__ import annotations

import argparse
import json
import math
import re
import unicodedata
from collections import Counter
from pathlib import Path

STOPWORDS = {
    "a", "an", "the", "and", "or", "of", "for", "to", "in", "on", "with", "by",
    "from", "as", "at", "is", "are", "was", "were", "be", "what", "which", "how",
    "why", "when", "where", "does", "do", "did", "this", "that", "these", "those",
}


def tokenize(text: str) -> list[str]:
    t = unicodedata.normalize("NFKC", text or "").lower()
    latin = [w for w in re.findall(r"[a-z0-9][a-z0-9.\-]*", t) if w not in STOPWORDS and len(w) > 1]
    cjk_runs = re.findall(r"[\u4e00-\u9fff]+", t)
    toks = list(latin)
    for run in cjk_runs:
        if len(run) == 1:
            toks.append(run)
        else:
            toks.extend(run[i : i + 2] for i in range(len(run) - 1))
    return toks


def search_index(index: dict, query: str, top_k: int = 8, version: str | None = None, include_superseded: bool = False) -> dict:
    q_toks = tokenize(query)
    if not q_toks:
        return {"query": query, "hits": [], "note": "empty_query_tokens"}

    blocks = index.get("blocks") or []
    # Filter by version policy
    eligible = []
    for b in blocks:
        if version:
            if str(b.get("version") or "").lower() != version.lower():
                continue
        elif not include_superseded and b.get("version_status") == "superseded":
            continue
        eligible.append(b)

    if not eligible:
        return {"query": query, "hits": [], "note": "no_eligible_blocks_for_version_filter"}

    # Compute BM25-like TF-IDF + coverage + exact phrase bonus
    N = len(eligible)
    df = Counter()
    doc_toks_list = []
    avg_dl = 0.0
    for b in eligible:
        bt = tokenize(b.get("text", ""))
        doc_toks_list.append(bt)
        avg_dl += len(bt)
        for tok in set(bt):
            df[tok] += 1
    avg_dl = max(avg_dl / N, 1.0)

    q_set = set(q_toks)
    q_phrase = re.sub(r"\s+", " ", query or "").strip().lower()
    scored = []
    for b, bt in zip(eligible, doc_toks_list):
        if not bt:
            continue
        tf = Counter(bt)
        dl = len(bt)
        matched = [t for t in q_set if tf[t] > 0]
        if not matched:
            continue
        bm25 = 0.0
        k1, b_param = 1.2, 0.75
        for t in matched:
            idf = math.log(1.0 + (N - df[t] + 0.5) / (df[t] + 0.5))
            f = tf[t]
            bm25 += idf * (f * (k1 + 1)) / (f + k1 * (1 - b_param + b_param * dl / avg_dl))
        coverage = len(matched) / len(q_set)
        phrase_bonus = 2.0 if (len(q_phrase) >= 4 and q_phrase in b.get("text", "").lower()) else 0.0
        score = round(bm25 * (0.5 + coverage) + phrase_bonus, 4)
        scored.append({
            "score": score,
            "coverage": round(coverage, 3),
            "matched_terms": sorted(matched),
            "file_id": b.get("file_id"),
            "rel_path": b.get("rel_path"),
            "version": b.get("version"),
            "version_status": b.get("version_status"),
            "page": b.get("page"),
            "section": b.get("section"),
            "paragraph": b.get("paragraph"),
            "line_start": b.get("line_start"),
            "line_end": b.get("line_end"),
            "locator": b.get("locator"),
            "text": b.get("text"),
        })

    scored.sort(key=lambda x: (-x["score"], -x["coverage"], str(x.get("locator"))))
    return {
        "query": query,
        "version_filter": version,
        "include_superseded": include_superseded,
        "total_eligible_blocks": N,
        "hits": scored[:top_k],
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Versioned Research KB Search CLI")
    ap.add_argument("--index", default=str(Path(__file__).resolve().parent / "kb_index.json"))
    ap.add_argument("--query", default="")
    ap.add_argument("--top-k", type=int, default=8)
    ap.add_argument("--version", default=None)
    ap.add_argument("--include-superseded", action="store_true")
    ap.add_argument("--self-check", action="store_true")
    args = ap.parse_args(argv)

    idx_path = Path(args.index)
    if not idx_path.exists():
        print(json.dumps({"ok": False, "error": f"index not found: {idx_path}"}))
        return 1
    index = json.loads(idx_path.read_text(encoding="utf-8"))
    if args.self_check:
        print(json.dumps({
            "ok": True,
            "documents": len(index.get("documents") or []),
            "blocks": len(index.get("blocks") or []),
            "version_groups": len(index.get("version_groups") or []),
        }, ensure_ascii=False, indent=2))
        return 0
    res = search_index(index, args.query, args.top_k, args.version, args.include_superseded)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
