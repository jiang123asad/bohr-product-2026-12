#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Standalone Runnable Annotation & Structured-Note Retrieval CLI.

Delivered into /app/output/query_annotations.py alongside /app/output/annotation_index.json.

Usage:
  python3 query_annotations.py --index annotation_index.json --text "random forest"
  python3 query_annotations.py --index annotation_index.json --tag machine-learning --type highlight
  python3 query_annotations.py --index annotation_index.json --entity biochar --page 3
  python3 query_annotations.py --index annotation_index.json --self-check
"""

from __future__ import annotations

import argparse
import json
import re
import unicodedata
from pathlib import Path


def norm_tag(s: str) -> str:
    s = unicodedata.normalize("NFKC", str(s or "")).strip().lower().lstrip("#")
    s = re.sub(r"[\s_/]+", "-", s)
    s = re.sub(r"[^0-9a-z\u4e00-\u9fff-]+", "", s)
    return re.sub(r"-{2,}", "-", s).strip("-")


def tokenize(s: str) -> set[str]:
    t = unicodedata.normalize("NFKC", str(s or "")).lower()
    latin = [w for w in re.findall(r"[a-z0-9]{2,}", t)]
    cjk = []
    for run in re.findall(r"[\u4e00-\u9fff]+", t):
        if len(run) == 1:
            cjk.append(run)
        else:
            cjk.extend(run[i : i + 2] for i in range(len(run) - 1))
    return set(latin + cjk)


def query_store(
    index: dict,
    text: str = "",
    tags: list[str] | None = None,
    entity: str | None = None,
    document_id: str | None = None,
    ann_type: str | None = None,
    color: str | None = None,
    page: int | None = None,
    category: str | None = None,
    top_k: int = 10,
) -> dict:
    req_tags = [norm_tag(t) for t in (tags or []) if norm_tag(t)]
    q_toks = tokenize(text)
    q_phrase = re.sub(r"\s+", " ", text or "").strip().lower()
    ent_q = (entity or "").strip().lower()

    # Search canonical annotations
    ann_hits = []
    for a in index.get("canonical_annotations") or []:
        if document_id and document_id not in (a.get("canonical_document_id"), a.get("document_id"), a.get("file_id")):
            continue
        if ann_type and str(a.get("type") or "").lower() != ann_type.lower():
            continue
        if color and str(a.get("color") or "").lower() != color.lower():
            continue
        if page is not None and a.get("page") != page:
            continue
        a_tags = set(a.get("tags") or [])
        if req_tags and not all(t in a_tags for t in req_tags):
            continue

        score = 0.0
        reasons = []
        if req_tags:
            score += 3.0 * len(req_tags)
            reasons.append(f"tags={req_tags}")
        hay = f"{a.get('quote', '')} {a.get('note', '')} {' '.join(a.get('tags') or [])}".lower()
        if ent_q:
            if ent_q in hay:
                score += 2.5
                reasons.append(f"entity={ent_q}")
            else:
                continue
        if q_toks:
            htoks = tokenize(hay)
            matched = q_toks & htoks
            if not matched:
                if not req_tags and not ent_q:
                    continue
            else:
                cov = len(matched) / len(q_toks)
                score += (0.8 + 1.8 * cov) * (1.0 + 0.15 * len(matched))
                if len(q_phrase) >= 4 and q_phrase in re.sub(r"\s+", " ", hay):
                    score += 1.5
                    reasons.append("exact_phrase")
                reasons.append(f"terms={sorted(matched)}")
        elif not req_tags and not ent_q:
            # Pure metadata filter query (e.g., --page 4 or --type highlight)
            score = 1.0
            reasons.append("metadata_filter")

        if score > 0:
            ann_hits.append({
                "kind": "annotation",
                "id": a["annotation_id"],
                "score": round(score, 4),
                "reasons": reasons,
                "document_id": a.get("canonical_document_id") or a.get("document_id"),
                "version": a.get("document_version"),
                "page": a.get("page"),
                "page_label": a.get("page_label"),
                "type": a.get("type"),
                "color": a.get("color"),
                "tags": a.get("tags"),
                "quote": a.get("quote"),
                "note": a.get("note"),
                "anchor_status": a.get("anchor_status"),
            })

    # Also search structured notes
    note_hits = []
    for n in index.get("structured_notes") or []:
        if category and str(n.get("category") or "").lower() != category.lower():
            continue
        if document_id and n.get("document_id") != document_id:
            continue
        n_tags = set(n.get("tags") or [])
        if req_tags and not all(t in n_tags for t in req_tags):
            continue
        hay = f"{n.get('title', '')} {n.get('claim', '')} {' '.join(n.get('entities') or [])} {' '.join(n.get('tags') or [])}".lower()
        score = 0.0
        reasons = []
        if ent_q:
            if ent_q in hay:
                score += 2.5
                reasons.append(f"entity={ent_q}")
            else:
                continue
        if q_toks:
            matched = q_toks & tokenize(hay)
            if matched:
                score += (0.8 + 1.8 * (len(matched) / len(q_toks))) * (1.0 + 0.15 * len(matched))
                reasons.append(f"terms={sorted(matched)}")
        elif req_tags or category:
            score += 2.0
            reasons.append("filter_match")
        if score > 0:
            note_hits.append({
                "kind": "structured_note",
                "id": n.get("note_id"),
                "score": round(score, 4),
                "reasons": reasons,
                "category": n.get("category"),
                "title": n.get("title"),
                "claim": n.get("claim"),
                "annotation_ids": n.get("annotation_ids"),
                "document_id": n.get("document_id"),
            })

    ann_hits.sort(key=lambda x: (-x["score"], str(x["id"])))
    note_hits.sort(key=lambda x: (-x["score"], str(x["id"])))
    combined = (ann_hits[:top_k] if not category else []) + note_hits[:top_k]
    return {
        "query": {"text": text, "tags": req_tags, "entity": entity, "document_id": document_id, "type": ann_type, "color": color, "page": page, "category": category},
        "no_match": len(combined) == 0,
        "no_match_reason": None if combined else "No canonical annotation or structured note matched all specified filters/terms.",
        "annotation_hits": ann_hits[:top_k],
        "note_hits": note_hits[:top_k],
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Annotation & Structured-Note Retrieval CLI")
    ap.add_argument("--index", default=str(Path(__file__).resolve().parent / "annotation_index.json"))
    ap.add_argument("--text", default="")
    ap.add_argument("--tag", action="append", default=[])
    ap.add_argument("--entity", default=None)
    ap.add_argument("--document", default=None)
    ap.add_argument("--type", dest="ann_type", default=None)
    ap.add_argument("--color", default=None)
    ap.add_argument("--page", type=int, default=None)
    ap.add_argument("--category", default=None)
    ap.add_argument("--top-k", type=int, default=10)
    ap.add_argument("--self-check", action="store_true")
    args = ap.parse_args(argv)

    p = Path(args.index)
    if not p.exists():
        print(json.dumps({"ok": False, "error": f"index not found: {p}"}))
        return 1
    idx = json.loads(p.read_text(encoding="utf-8"))
    if args.self_check:
        print(json.dumps({
            "ok": True,
            "canonical_annotations": len(idx.get("canonical_annotations") or []),
            "structured_notes": len(idx.get("structured_notes") or []),
            "concepts": len(idx.get("concepts") or []),
        }, ensure_ascii=False, indent=2))
        return 0
    res = query_store(idx, args.text, args.tag, args.entity, args.document, args.ann_type, args.color, args.page, args.category, args.top_k)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
