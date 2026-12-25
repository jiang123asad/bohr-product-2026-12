#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Multi-Carrier Annotation Extractor, Structured Note Distiller & Indexer (challenge-c050aaed)."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import intake as INTAKE  # noqa: E402
import query_annotations as QA  # noqa: E402

CHALLENGE_ID = "challenge-c050aaed"
VERSION = "2.0.0"

TYPE_SYNONYMS = {
    "highlight": "highlight", "高亮": "highlight", "highlighted": "highlight",
    "underline": "underline", "划线": "underline", "squiggly": "underline", "strikeout": "underline",
    "margin_note": "margin_note", "页边批注": "margin_note", "批注": "margin_note", "text": "margin_note", "freetext": "margin_note", "comment": "margin_note",
    "handwritten": "handwritten", "手写": "handwritten", "手写标记": "handwritten", "ink": "handwritten",
    "note": "note", "笔记": "note",
    "image": "image", "截图": "image",
}

TAG_SYNONYMS = {
    "ml": "machine-learning", "machine learning": "machine-learning", "机器学习": "machine-learning",
    "dl": "deep-learning", "deep learning": "deep-learning", "深度学习": "deep-learning",
    "soc": "soil-carbon", "soil organic carbon": "soil-carbon", "土壤有机碳": "soil-carbon",
    "stats": "statistics", "statistics": "statistics", "统计": "statistics",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def norm_tag(raw, extra_syn: dict | None = None) -> str:
    if isinstance(raw, dict):
        raw = raw.get("tag") or raw.get("name") or ""
    s = unicodedata.normalize("NFKC", str(raw or "")).strip().lower().lstrip("#")
    syn = {**TAG_SYNONYMS, **(extra_syn or {})}
    if s in syn:
        return syn[s]
    s = re.sub(r"[\s_/]+", "-", s)
    s = re.sub(r"[^0-9a-z\u4e00-\u9fff-]+", "", s)
    s = re.sub(r"-{2,}", "-", s).strip("-")
    if s in syn:
        return syn[s]
    return s


def norm_type(raw) -> str:
    s = unicodedata.normalize("NFKC", str(raw or "")).strip().lower()
    return TYPE_SYNONYMS.get(s, "unknown" if s else "unknown")


def parse_page(raw_page, raw_pos) -> tuple[int | None, str | None, str]:
    page_label = str(raw_page).strip() if raw_page not in (None, "") else None
    if raw_page not in (None, ""):
        m = re.search(r"(\d+)", str(raw_page))
        if m:
            return int(m.group(1)), page_label, "located"
    if isinstance(raw_pos, str):
        try:
            raw_pos = json.loads(raw_pos)
        except Exception:
            raw_pos = None
    if isinstance(raw_pos, dict) and raw_pos.get("pageIndex") is not None:
        try:
            return int(raw_pos["pageIndex"]) + 1, page_label, "page_from_index"
        except Exception:
            pass
    return None, page_label, "unlocated"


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


def load_page_texts(inventory: dict) -> tuple[dict[str, dict[int, str]], dict[str, str]]:
    by_page: dict[str, dict[int, str]] = {}
    by_full: dict[str, str] = {}
    for f in inventory.get("files", []):
        cpath = f.get("cache_path")
        if not cpath or not Path(cpath).exists():
            continue
        pbuf: dict[int, list[str]] = defaultdict(list)
        all_lines = []
        for ln in Path(cpath).read_text(encoding="utf-8").splitlines():
            m = re.match(r"^\[P(\d+):L\d+\]\s?(.*)$", ln)
            pno = int(m.group(1)) if m else 1
            body = m.group(2) if m else ln
            pbuf[pno].append(body)
            all_lines.append(body)
        pmap = {p: norm_ws(" ".join(ls)).lower() for p, ls in pbuf.items()}
        ftxt = norm_ws(" ".join(all_lines)).lower()
        for key in (f["file_id"], f["rel_path"], f["filename"]):
            by_page[key] = pmap
            by_full[key] = ftxt
    return by_page, by_full


def load_raw_annotations(input_dir: Path, work_dir: Path, case: dict) -> list[dict]:
    raw = []
    # 1. Inline case.json annotations
    for k in ("annotations", "highlights", "notes", "items", "records"):
        if isinstance(case.get(k), list) and case[k]:
            raw.extend(x for x in case[k] if isinstance(x, dict))
            break
    # 2. External annotations.json / .csv in /input
    for fname in ("annotations.json", "highlights.json", "zotero_annotations.json"):
        p = input_dir / fname
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8-sig"))
                if isinstance(data, list):
                    raw.extend(x for x in data if isinstance(x, dict))
                elif isinstance(data, dict) and isinstance(data.get("annotations"), list):
                    raw.extend(x for x in data["annotations"] if isinstance(x, dict))
            except Exception:
                pass
    for fname in ("annotations.csv", "highlights.csv"):
        p = input_dir / fname
        if p.exists():
            try:
                with open(p, encoding="utf-8-sig", newline="") as fh:
                    raw.extend(dict(r) for r in csv.DictReader(fh))
            except Exception:
                pass
    # 3. Embedded PDF/DOCX annotations extracted by intake.py
    ext_p = work_dir / "extracted_annotations.json"
    if ext_p.exists():
        try:
            ext_data = json.loads(ext_p.read_text(encoding="utf-8"))
            if isinstance(ext_data, list):
                raw.extend(ext_data)
        except Exception:
            pass
    return raw


def process_annotations(input_dir: Path, work_dir: Path, case: dict, inventory: dict):
    # Build 6-dim document map + canonical copy map by SHA-256
    inv_files = [f for f in inventory.get("files", []) if f["rel_path"] not in ("case.json", "task.md")]
    docs = []
    doc_by_key: dict[str, dict] = {}
    doc_conflicts = []

    for d in (case.get("documents") or case.get("files") or []):
        if not isinstance(d, dict):
            continue
        did = str(d.get("document_id") or d.get("id") or "")
        rel = str(d.get("path") or d.get("rel_path") or "").replace("\\", "/").lstrip("./")
        inv_f = next((f for f in inv_files if f["rel_path"] == rel or f["filename"] == Path(rel).name), None) if rel else None
        entry = {
            "document_id": did or (inv_f["file_id"] if inv_f else f"DOC{len(docs)+1:03d}"),
            "file_id": inv_f["file_id"] if inv_f else None,
            "rel_path": inv_f["rel_path"] if inv_f else rel,
            "file_type": inv_f["ext"] if inv_f else Path(rel).suffix.lower(),
            "title": d.get("title") or (inv_f["filename"] if inv_f else did),
            "version": str(d.get("version") or "v1"),
            "sha256": (inv_f["sha256"] if inv_f else d.get("sha256")),
            "permissions_octal": inv_f["permissions_octal"] if inv_f else None,
            "readable": inv_f["readable"] if inv_f else True,
            "extraction_method": inv_f["extraction_method"] if inv_f else "metadata_only",
            "source_origin": d.get("source") or "case_json",
            "canonical_document_id": None,
        }
        if entry["document_id"] in doc_by_key:
            doc_conflicts.append({"document_id": entry["document_id"], "detail": "Repeated document_id declaration in input; distinct versions should use distinct IDs."})
        docs.append(entry)
        doc_by_key[entry["document_id"]] = entry
        if entry["file_id"]:
            doc_by_key[entry["file_id"]] = entry
        if entry["rel_path"]:
            doc_by_key[entry["rel_path"]] = entry

    for f in inv_files:
        if f["file_id"] not in doc_by_key and f["rel_path"] not in doc_by_key:
            entry = {
                "document_id": f["file_id"],
                "file_id": f["file_id"],
                "rel_path": f["rel_path"],
                "file_type": f["ext"],
                "title": f.get("preview_line") or f["filename"],
                "version": "v1",
                "sha256": f["sha256"],
                "permissions_octal": f["permissions_octal"],
                "readable": f["readable"],
                "extraction_method": f["extraction_method"],
                "source_origin": "input_filesystem",
                "canonical_document_id": None,
            }
            docs.append(entry)
            doc_by_key[entry["document_id"]] = entry
            doc_by_key[entry["rel_path"]] = entry

    # Canonicalize byte-identical duplicate downloads ONLY (same SHA-256)
    sha_groups = defaultdict(list)
    for d in docs:
        if d.get("sha256"):
            sha_groups[d["sha256"]].append(d)
    for sha, grp in sha_groups.items():
        canon = sorted(grp, key=lambda x: (len(x["document_id"]), x["document_id"]))[0]
        for d in grp:
            d["canonical_document_id"] = canon["document_id"]
    for d in docs:
        if not d["canonical_document_id"]:
            d["canonical_document_id"] = d["document_id"]

    by_page, by_full = load_page_texts(inventory)
    extra_syn = case.get("tag_synonyms") if isinstance(case.get("tag_synonyms"), dict) else {}
    raw_anns = load_raw_annotations(input_dir, work_dir, case)

    normalized = []
    tag_map_rows = []
    seen_ids = Counter()

    for idx, item in enumerate(raw_anns, 1):
        # Support Zotero/Pyzotero API wrapper {"key": ..., "data": {...}}
        src = dict(item.get("data")) if isinstance(item.get("data"), dict) else dict(item)
        if "key" in item and "key" not in src:
            src["key"] = item["key"]
        if "file_id" in item and "file_id" not in src:
            src["file_id"] = item["file_id"]
        if "rel_path" in item and "rel_path" not in src:
            src["rel_path"] = item["rel_path"]

        base_id = str(src.get("annotation_id") or src.get("id") or src.get("key") or f"A{idx:03d}")
        seen_ids[base_id] += 1
        aid = base_id if seen_ids[base_id] == 1 else f"{base_id}#{seen_ids[base_id]}"

        doc_ref = str(src.get("document_id") or src.get("document") or src.get("file_id") or src.get("rel_path") or src.get("parentItem") or src.get("file") or "unknown")
        doc_obj = doc_by_key.get(doc_ref) or doc_by_key.get(doc_ref.replace("\\", "/").lstrip("./"))
        canon_doc_id = doc_obj["canonical_document_id"] if doc_obj else doc_ref
        doc_ver = doc_obj["version"] if doc_obj else str(src.get("version") or "unknown")

        raw_page = src.get("page") if src.get("page") not in (None, "") else src.get("annotationPageLabel")
        page_num, page_label, anchor_status = parse_page(raw_page, src.get("annotationPosition") or src.get("position"))

        quote = str(src.get("quote") or src.get("text") or src.get("highlight") or src.get("annotationText") or "")
        note = str(src.get("note") or src.get("comment") or src.get("annotationComment") or "")
        atype = norm_type(src.get("type") or src.get("kind") or src.get("annotationType"))
        color = src.get("color") or src.get("annotationColor")
        bbox = src.get("bbox")

        raw_tags = src.get("tags") or []
        if isinstance(raw_tags, str):
            raw_tags = [x.strip() for x in re.split(r"[,;，；]", raw_tags) if x.strip()]
        norm_tags = []
        for rt in raw_tags:
            nt = norm_tag(rt, extra_syn)
            raw_str = rt.get("tag") if isinstance(rt, dict) else str(rt)
            tag_map_rows.append({"annotation_id": aid, "raw_tag": raw_str, "normalized_tag": nt})
            if nt and nt not in norm_tags:
                norm_tags.append(nt)

        # Verify quote anchor against extracted source text (without mutating supplied page!)
        ev_status = "no_quote_to_verify"
        matched_page = None
        if quote.strip():
            q_cmp = norm_ws(quote).lower()
            lookup_keys = [k for k in (doc_obj["file_id"] if doc_obj else None, doc_obj["rel_path"] if doc_obj else None, doc_ref) if k]
            pmap = next((by_page[k] for k in lookup_keys if k in by_page), None)
            ftxt = next((by_full[k] for k in lookup_keys if k in by_full), None)
            if pmap is None and ftxt is None:
                ev_status = "source_unavailable"
            elif page_num is not None and pmap and page_num in pmap and q_cmp in pmap[page_num]:
                ev_status = "ocr_verified_caveat" if (doc_obj and doc_obj.get("extraction_method") == "ocr_tesseract") else "verified_same_page"
                matched_page = page_num
            elif pmap:
                hit_p = next((p for p, txt in pmap.items() if q_cmp in txt), None)
                if hit_p is not None:
                    ev_status = "page_quote_mismatch" if page_num is not None else "matched_unlocated_page"
                    matched_page = hit_p
                else:
                    ev_status = "quote_not_found"
            elif ftxt and q_cmp in ftxt:
                ev_status = "verified_doc_level"
            else:
                ev_status = "quote_not_found"

        flags = []
        if page_num is None:
            flags.append("page_missing")
        if not quote.strip() and not note.strip():
            flags.append("empty_content")
        if ev_status in ("page_quote_mismatch", "quote_not_found", "source_unavailable", "ocr_verified_caveat"):
            flags.append(ev_status)

        normalized.append({
            "annotation_id": aid,
            "document_id": doc_ref,
            "canonical_document_id": canon_doc_id,
            "file_id": doc_obj["file_id"] if doc_obj else None,
            "document_version": doc_ver,
            "page": page_num,
            "page_label": page_label,
            "matched_source_page": matched_page,
            "anchor_status": anchor_status,
            "evidence_status": ev_status,
            "type": atype,
            "color": color,
            "bbox": bbox,
            "sort_index": src.get("annotationSortIndex") or src.get("sort_index"),
            "quote": quote,
            "note": note,
            "tags": norm_tags[:12],
            "author": src.get("author") or "",
            "created_at": src.get("created_at") or "",
            "source_carrier": src.get("source") or "export",
            "flags": flags,
            "duplicate_of": None,
        })

    # Conservative deduplication: same canonical copy + same non-null page + same type + non-empty content hash
    buckets = defaultdict(list)
    for a in normalized:
        if a["page"] is None or "empty_content" in a["flags"]:
            continue
        content_sig = norm_ws(a["quote"] or a["note"]).lower()
        key = (a["canonical_document_id"], a["document_version"], a["page"], a["type"], hashlib.sha256(content_sig.encode("utf-8")).hexdigest()[:16])
        buckets[key].append(a)

    dup_groups = []
    gseq = 0
    for key, grp in buckets.items():
        if len(grp) <= 1:
            continue
        gseq += 1
        gid = f"AG{gseq:03d}"
        grp_sorted = sorted(grp, key=lambda x: x["annotation_id"])
        canon = grp_sorted[0]
        # Union tags onto canonical record
        merged_tags = list(canon["tags"])
        for dup in grp_sorted[1:]:
            dup["duplicate_of"] = canon["annotation_id"]
            for t in dup["tags"]:
                if t not in merged_tags:
                    merged_tags.append(t)
        canon["tags"] = merged_tags[:12]
        dup_groups.append({
            "group_id": gid,
            "canonical_id": canon["annotation_id"],
            "member_ids": [x["annotation_id"] for x in grp_sorted],
            "document_id": canon["canonical_document_id"],
            "page": canon["page"],
            "type": canon["type"],
        })

    return docs, doc_conflicts, normalized, dup_groups, tag_map_rows


def build_concepts(canonical_anns: list[dict]) -> list[dict]:
    tag_docs = defaultdict(set)
    for a in canonical_anns:
        for t in a.get("tags") or []:
            tag_docs[t].add(a["annotation_id"])
    tags = sorted(tag_docs.keys())
    adj = defaultdict(list)
    edges = []
    for i in range(len(tags)):
        for j in range(i + 1, len(tags)):
            t1, t2 = tags[i], tags[j]
            inter = tag_docs[t1] & tag_docs[t2]
            if not inter:
                continue
            jacc = len(inter) / len(tag_docs[t1] | tag_docs[t2])
            if jacc >= 0.34:
                adj[t1].append(t2)
                adj[t2].append(t1)
                edges.append({"tag_a": t1, "tag_b": t2, "cooccurrence": len(inter), "jaccard": round(jacc, 3)})

    visited = set()
    concepts = []
    cseq = 0
    for t in tags:
        if t in visited:
            continue
        comp = []
        q = [t]
        visited.add(t)
        while q:
            cur = q.pop()
            comp.append(cur)
            for nb in adj[cur]:
                if nb not in visited:
                    visited.add(nb)
                    q.append(nb)
        cseq += 1
        comp_sorted = sorted(comp, key=lambda x: (-len(tag_docs[x]), x))
        ann_ids = sorted(set().union(*(tag_docs[x] for x in comp_sorted)))
        concepts.append({
            "concept_id": f"C{cseq:03d}",
            "label": comp_sorted[0],
            "tags": comp_sorted,
            "annotation_ids": ann_ids,
            "relation_basis": [e for e in edges if e["tag_a"] in comp_sorted and e["tag_b"] in comp_sorted],
        })
    return concepts


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Annotation extraction, distillation, linking and retrieval")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--stage", default="finalize", choices=("extract", "prepare", "finalize"))
    ap.add_argument("--notes-plan", default=None)
    ap.add_argument("--task", default=None)
    args = ap.parse_args(argv)

    in_arg = Path(args.input)
    input_dir = in_arg.parent if in_arg.is_file() else in_arg
    work_dir = Path(args.work)
    out_dir = Path(args.out)
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    inv_path = work_dir / "inventory.json"
    if not inv_path.exists():
        INTAKE.run_intake(input_dir, work_dir, out_dir, CHALLENGE_ID)
    inventory = json.loads(inv_path.read_text(encoding="utf-8"))
    case_path = input_dir / "case.json"
    case = json.loads(case_path.read_text(encoding="utf-8-sig")) if case_path.exists() else {}
    case_id = inventory.get("case_id", "unknown")
    contract = inventory.get("output_contract", {"raw": None, "fields": {}})

    docs, doc_conflicts, annotations, dup_groups, tag_map_rows = process_annotations(input_dir, work_dir, case, inventory)
    canonical_anns = [a for a in annotations if not a.get("duplicate_of")]
    concepts = build_concepts(canonical_anns)

    INTAKE.atomic_write_json(work_dir / "extracted_summary.json", {
        "case_id": case_id,
        "documents": docs,
        "document_conflicts": doc_conflicts,
        "total_annotations": len(annotations),
        "canonical_annotations": len(canonical_anns),
        "duplicate_groups": dup_groups,
        "annotations": annotations,
    })
    shutil.copy2(Path(__file__).resolve().parent / "query_annotations.py", out_dir / "query_annotations.py")

    if args.stage == "extract":
        print(json.dumps({"ok": True, "stage": "extract", "total_annotations": len(annotations), "canonical": len(canonical_anns), "duplicate_groups": len(dup_groups)}, ensure_ascii=False, indent=2))
        return 0

    plan_path = Path(args.notes_plan) if args.notes_plan else (work_dir / "notes_plan.json")
    notes_plan = json.loads(plan_path.read_text(encoding="utf-8")) if plan_path.exists() else {}
    used_agent_plan = bool(notes_plan)

    structured_notes = notes_plan.get("structured_notes") if isinstance(notes_plan.get("structured_notes"), list) else []
    if not structured_notes:
        # Deterministic fallback structured notes from canonical annotations
        for idx, a in enumerate(canonical_anns, 1):
            structured_notes.append({
                "note_id": f"N{idx:03d}",
                "category": "open_doubt" if "?" in (a.get("note") or "") else "reusable_takeaway",
                "title": (a.get("note") or a.get("quote") or a["annotation_id"])[:72],
                "claim": a.get("note") or a.get("quote") or "",
                "annotation_ids": [a["annotation_id"]],
                "document_id": a["canonical_document_id"],
                "document_version": a["document_version"],
                "evidence": [{"file_id": a.get("file_id"), "page": a.get("page"), "quote": a.get("quote") or ""}] if a.get("quote") else [],
                "tags": a.get("tags") or [],
                "entities": [],
                "confidence": 0.65,
            })

    knowledge_links = notes_plan.get("knowledge_links") if isinstance(notes_plan.get("knowledge_links"), list) else []

    index_obj = {
        "schema": "annotation-knowledge-index/v2",
        "generated_at": now_iso(),
        "canonical_annotations": canonical_anns,
        "structured_notes": structured_notes,
        "concepts": concepts,
        "knowledge_links": knowledge_links,
    }
    INTAKE.atomic_write_json(out_dir / "annotation_index.json", index_obj)
    INTAKE.atomic_write_json(out_dir / "annotations_normalized.json", annotations)
    INTAKE.atomic_write_json(out_dir / "structured_notes.json", structured_notes)
    INTAKE.atomic_write_json(out_dir / "knowledge_graph.json", {"concepts": concepts, "links": knowledge_links})

    # Execute supplied queries deterministically via QA.query_store
    raw_queries = case.get("queries") or case.get("questions") or []
    query_results = []
    retrieval_csv_rows = []
    for idx, q in enumerate(raw_queries, 1):
        if isinstance(q, str):
            qid, qtext, qtags, qdoc, qtype, qpage = f"Q{idx:03d}", q, [], None, None, None
        elif isinstance(q, dict):
            qid = str(q.get("id") or q.get("query_id") or f"Q{idx:03d}")
            qtext = str(q.get("query") or q.get("text") or q.get("question") or "")
            qtags = q.get("tags") if isinstance(q.get("tags"), list) else ([q["tag"]] if q.get("tag") else [])
            qdoc = q.get("document_id")
            qtype = q.get("type")
            qpage = q.get("page")
        else:
            continue
        qres = QA.query_store(index_obj, text=qtext, tags=qtags, document_id=qdoc, ann_type=qtype, page=qpage)
        qres["query_id"] = qid
        query_results.append(qres)
        if qres["no_match"]:
            retrieval_csv_rows.append({"query_id": qid, "hit_id": "", "kind": "no_match", "score": 0, "document_id": "", "page": "", "quote": "", "note": qres["no_match_reason"]})
        else:
            for h in qres["annotation_hits"]:
                retrieval_csv_rows.append({"query_id": qid, "hit_id": h["id"], "kind": "annotation", "score": h["score"], "document_id": h["document_id"], "page": h["page"], "quote": h["quote"], "note": h["note"]})
            for h in qres["note_hits"]:
                retrieval_csv_rows.append({"query_id": qid, "hit_id": h["id"], "kind": "structured_note", "score": h["score"], "document_id": h["document_id"], "page": "", "quote": "", "note": h["claim"]})

    write_csv(out_dir / "manifest_6dim.csv", docs, ["document_id", "file_id", "rel_path", "file_type", "title", "version", "canonical_document_id", "permissions_octal", "readable", "extraction_method", "source_origin", "sha256"])
    write_csv(out_dir / "tag_map.csv", tag_map_rows, ["annotation_id", "raw_tag", "normalized_tag"])
    write_csv(out_dir / "dedup.csv", dup_groups, ["group_id", "canonical_id", "member_ids", "document_id", "page", "type"])
    write_csv(out_dir / "retrieval.csv", retrieval_csv_rows, ["query_id", "hit_id", "kind", "score", "document_id", "page", "quote", "note"])

    flagged_count = sum(1 for a in annotations if a["flags"])
    status_val = "empty" if not annotations else ("ok" if (used_agent_plan and not doc_conflicts and flagged_count == 0) else "partial")
    uncertainty = list(notes_plan.get("uncertainty") or [])
    for dc in doc_conflicts:
        uncertainty.append({"kind": "document_id_conflict", "detail": dc["detail"]})
    if flagged_count:
        uncertainty.append({"kind": "anchor_or_source_flags", "detail": f"{flagged_count} annotation(s) have page_missing, page_quote_mismatch, quote_not_found, or source_unavailable flags."})

    result = {
        "case_id": case_id,
        "challenge_id": CHALLENGE_ID,
        "skill_version": VERSION,
        "status": status_val,
        "summary": (
            f"Extracted {len(annotations)} annotations ({len(canonical_anns)} canonical, {len(dup_groups)} duplicate group(s)) "
            f"across {len(docs)} documents; distilled {len(structured_notes)} structured note(s), {len(concepts)} concept cluster(s), "
            f"{len(knowledge_links)} explainable link(s), and executed {len(query_results)} retrieval query/queries with query_annotations.py CLI."
        ),
        "counts": {
            "documents": len(docs),
            "annotations_total": len(annotations),
            "canonical_annotations": len(canonical_anns),
            "duplicate_groups": len(dup_groups),
            "flagged_annotations": flagged_count,
            "structured_notes": len(structured_notes),
            "concepts": len(concepts),
            "knowledge_links": len(knowledge_links),
            "queries": len(query_results),
        },
        "manifest_6dim": docs,
        "document_conflicts": doc_conflicts,
        "annotations": annotations,
        "duplicate_groups": dup_groups,
        "structured_notes": structured_notes,
        "knowledge_graph": {"concepts": concepts, "links": knowledge_links},
        "queries": query_results,
        "retrieval_cli": "query_annotations.py",
        "operations_log": "operations.jsonl",
        "sources": inventory.get("files", []),
        "uncertainty": uncertainty,
        "change_records": [{"timestamp": now_iso(), "action": "finalize_annotations_and_notes", "used_agent_plan": used_agent_plan}],
        "output_contract": contract.get("raw"),
    }

    overrides = notes_plan.get("contract_overrides") or {}
    if isinstance(overrides, dict):
        for k, v in overrides.items():
            result[k] = v
    for fk, fmeta in (contract.get("fields") or {}).items():
        if fk not in result:
            result[fk] = INTAKE.default_value_for_type(fmeta.get("type"))

    INTAKE.atomic_write_json(out_dir / "result.json", result)

    md = [
        f"# Annotation Distillation & Retrieval Report — `{case_id}`",
        "",
        f"- **Status**: `{status_val}` | **Annotations**: {len(annotations)} ({len(canonical_anns)} canonical) | **Structured Notes**: {len(structured_notes)} | **Queries**: {len(query_results)}",
        "- **Standalone Retrieval CLI**: `python3 query_annotations.py --index annotation_index.json --text \"<terms>\"`",
        "",
        "## Structured Research Notes",
    ]
    for n in structured_notes:
        md.append(f"- **`{n.get('note_id')}` [{n.get('category')}]** {n.get('title')}: {n.get('claim')} (annotations: `{', '.join(n.get('annotation_ids') or [])}`)")
    if query_results:
        md.extend(["", "## Query Retrieval Results"])
        for qr in query_results:
            md.append(f"- **`{qr['query_id']}`**: `no_match={qr['no_match']}` | annotation_hits={len(qr['annotation_hits'])} | note_hits={len(qr['note_hits'])}")
    INTAKE.atomic_write_text(out_dir / "retrieval.md", "\n".join(md))

    print(json.dumps({"ok": True, "case_id": case_id, "status": status_val, "counts": result["counts"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
