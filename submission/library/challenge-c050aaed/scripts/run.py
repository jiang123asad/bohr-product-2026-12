#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Organise reading annotations: parse, normalise tags, deduplicate, index and
retrieve by tag, text, concept or page while preserving page anchors.

Reads ``/input/case.json`` plus any supplied annotation CSV/JSON.  Writes
``/app/output/result.json`` and queryable artifacts.

Usage:
    python run.py --input /input/case.json --task /input/task.md --out /app/output
"""

from __future__ import annotations

import argparse
import csv
import difflib
import json
import math
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import skillkit as K  # noqa: E402

CHALLENGE_ID = "challenge-c050aaed"
PKG = Path(__file__).resolve().parent.parent

QUOTE_KEYS = ("quote", "text", "highlight", "selected_text", "excerpt", "content",
              "annotationText")
NOTE_KEYS = ("note", "comment", "annotation", "body", "remark", "annotationComment")
TAG_KEYS = ("tags", "tag", "labels", "keywords")
TYPE_KEYS = ("type", "annotation_type", "kind", "style", "annotationType")
PAGE_KEYS = ("page", "page_number", "pageno", "p", "annotationPageLabel", "pageLabel")
DOC_KEYS = ("document_id", "document", "doc_id", "file", "source", "paper_id",
            "parentItem", "parent_item", "attachment_id")
ID_KEYS = ("annotation_id", "id", "aid", "key")
COLOR_KEYS = ("color", "colour", "highlight_color", "annotationColor")


def load_synonyms():
    path = PKG / "assets" / "tag-synonyms.json"
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data.get("synonyms", {}), data.get("type_synonyms", {})
        except json.JSONDecodeError:
            pass
    return {}, {}


def _clean_tag(raw):
    """Mechanical tag cleanup without applying semantic mappings."""
    if raw is None:
        return None
    text = unicodedata.normalize("NFKC", str(raw)).strip().lower()
    text = re.sub(r"^#+", "", text)
    text = re.sub(r"[\s_/]+", "-", text)
    text = re.sub(r"[^0-9a-z\u4e00-\u9fff\-]", "", text)
    text = re.sub(r"-{2,}", "-", text).strip("-")
    return text or None


def normalize_tag(raw, synonyms):
    text = _clean_tag(raw)
    if not text:
        return None
    # Look up the complete form first: singularising ``statistics`` before the
    # lookup would incorrectly bypass an explicit ``statistics`` mapping.
    for candidate in (text, text.replace("-", " ")):
        if candidate in synonyms:
            return _clean_tag(synonyms[candidate])
    singular = text[:-1] if text.endswith("s") and not text.endswith("ss") \
        and len(text) > 3 else text
    for candidate in (singular, singular.replace("-", " ")):
        if candidate in synonyms:
            return _clean_tag(synonyms[candidate])
    return singular


def normalize_tags(value, synonyms):
    if value is None:
        return [], []
    if isinstance(value, (list, tuple)):
        raw_values = list(value)
    else:
        raw_values = [p.strip() for p in re.split(r"[;,，；|]", str(value)) if p.strip()]
    raw_out, norm_out = [], []
    for item in raw_values:
        # Zotero API tags are objects ({"tag": "..."}), not plain strings.
        if isinstance(item, dict):
            item = K.first_value(item, ("tag", "name", "label", "value"))
        if item is None:
            continue
        raw = str(item)
        norm = normalize_tag(raw, synonyms)
        if norm:
            raw_out.append(raw)
            if norm not in norm_out:
                norm_out.append(norm)
    return raw_out, norm_out[:12]


def _annotation_record(record):
    """Unwrap a Pyzotero/Zotero API item while retaining its stable key."""
    if not isinstance(record, dict) or not isinstance(record.get("data"), dict):
        return record
    merged = {k: v for k, v in record.items() if k not in ("data", "version")}
    merged.update(record["data"])
    if "version" in record:
        merged["api_version"] = record["version"]
    return merged


def load_annotations(case, input_dir):
    records = []
    value = case.get("annotations")
    if isinstance(value, list):
        records = [r for r in value if isinstance(r, dict)]
    elif isinstance(value, dict):
        records = [dict(v, id=k) for k, v in value.items() if isinstance(v, dict)]
    if not records:
        # Try a supplied annotations.json / annotations.csv.
        for name in ("annotations.json", "annotations.csv"):
            path = input_dir / name
            if not path.exists():
                continue
            if name.endswith(".json"):
                try:
                    data = json.loads(path.read_text(encoding="utf-8-sig"))
                    if isinstance(data, list):
                        records = [r for r in data if isinstance(r, dict)]
                    elif isinstance(data, dict):
                        inner = data.get("annotations") or data.get("records")
                        if isinstance(inner, list):
                            records = [r for r in inner if isinstance(r, dict)]
                except (json.JSONDecodeError, UnicodeDecodeError):
                    pass
            else:
                with open(path, encoding="utf-8-sig", newline="") as fh:
                    records = [dict(row) for row in csv.DictReader(fh)]
            if records:
                break
    return [_annotation_record(r) for r in records]


def load_documents(case, input_dir, annotations):
    docs = {}
    conflicts = []
    records = K.as_records(case, ("documents", "papers", "sources", "files", "library"))
    for i, rec in enumerate(records):
        doc_id = str(K.first_value(rec, ("document_id", "doc_id", "id", "paper_id"))
                     or f"DOC{i + 1:03d}")
        path_value = K.first_value(rec, ("path", "file", "source_path"))
        text = K.first_value(rec, ("text", "content"))
        text_method = "inline" if text else None
        text_error = None
        sha = K.first_value(rec, ("sha256", "hash", "content_hash"))
        resolved = None
        if path_value:
            candidate = Path(str(path_value))
            if not candidate.is_absolute():
                relative = str(path_value).replace("\\", "/")
                candidate = input_dir / relative
                fixture_candidate = input_dir / "fixtures" / relative
                if not candidate.exists() and fixture_candidate.exists():
                    candidate = fixture_candidate
            if candidate.exists():
                resolved = K.relative_posix(candidate, input_dir)
                extracted = K.extract_text(candidate)
                text = extracted["text"]
                text_method = extracted["method"]
                text_error = extracted["error"]
                sha = sha or K.sha256_bytes(candidate.read_bytes())
        document = {
            "document_id": doc_id,
            "title": K.first_value(rec, ("title", "name", "document_title")) or doc_id,
            "path": resolved or (str(path_value) if path_value else None),
            "version": K.first_value(rec, ("version", "version_label", "revision")),
            "sha256": str(sha) if sha else (K.sha256_text(text) if text else None),
            "declared": True,
            "text": text or "",
            "text_method": text_method,
            "text_error": text_error,
        }
        if doc_id in docs:
            previous = docs[doc_id]
            conflicts.append({
                "document_id": doc_id,
                "reason": "repeated document_id cannot encode multiple versions unambiguously",
                "overridden_declaration": {k: previous.get(k) for k in ("title", "path", "version", "sha256")},
                "kept_declaration": {k: document.get(k) for k in ("title", "path", "version", "sha256")},
                "recovery": "assign a distinct document_id to each version and re-run",
            })
        docs[doc_id] = document
    # Documents referenced only by annotations.
    for rec in annotations:
        doc_id = str(K.first_value(rec, DOC_KEYS) or "unknown-document")
        if doc_id not in docs:
            path_value = K.first_value(rec, ("document_path", "file_path"))
            docs[doc_id] = {
                "document_id": doc_id, "title": doc_id,
                "path": path_value, "version": K.first_value(rec, ("version", "document_version")),
                "sha256": None, "declared": False, "text": "",
            }
    # Version groups per document_id.
    groups = {}
    for doc in docs.values():
        groups.setdefault(doc["document_id"], []).append(doc)
    for key, members in groups.items():
        if len(members) < 2:
            continue
        ordered = sorted(members, key=lambda d: (str(d.get("version") or ""), d["document_id"]))
        for idx, doc in enumerate(ordered):
            doc["version_rank"] = idx + 1
            doc["is_latest"] = idx == len(ordered) - 1
    # Canonical physical copy: identical bytes are the same downloaded document.
    by_sha = {}
    for doc in docs.values():
        if doc.get("sha256"):
            by_sha.setdefault(doc["sha256"], []).append(doc)
    for members in by_sha.values():
        members.sort(key=lambda d: (len(d.get("path") or ""), d.get("path") or "", d["document_id"]))
        canonical = members[0]["document_id"]
        for doc in members:
            doc["canonical_copy_id"] = canonical
    # Same logical document + version without a hash: use the declared identity.
    by_copy = {}
    for doc in docs.values():
        if doc.get("canonical_copy_id"):
            continue
        key = (doc["document_id"], str(doc.get("version")), doc.get("sha256"))
        by_copy.setdefault(key, []).append(doc)
    for members in by_copy.values():
        members.sort(key=lambda d: (len(d.get("path") or ""), d.get("path") or "", d["document_id"]))
        canonical = members[0]["document_id"]
        for doc in members:
            doc["canonical_copy_id"] = canonical
    return docs, conflicts


def page_number(value):
    if value is None:
        return None
    m = re.search(r"\d+", str(value))
    return int(m.group(0)) if m else None


def _position_value(value):
    if isinstance(value, str):
        try:
            return json.loads(value), None
        except json.JSONDecodeError:
            return value, "position_not_json"
    return value, None


def _page_index(raw, position):
    value = K.first_value(raw, ("page_index", "pageIndex"))
    if value is None and isinstance(position, dict):
        value = position.get("pageIndex")
    try:
        index = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return index if index >= 0 and str(value).strip() == str(index) else None


def _matching_excerpt(text, quote):
    """Return the actual source substring, allowing whitespace/case differences only."""
    if not quote:
        return None
    if quote in text:
        return quote
    parts = re.split(r"\s+", quote.strip())
    if not parts:
        return None
    match = re.search(r"\s+".join(re.escape(p) for p in parts), text, flags=re.I)
    return match.group(0) if match else None


def _source_evidence(doc, quote_original, quote, page):
    evidence = {
        "status": "no_quote",
        "supplied_quote": quote_original,
        "source_excerpt": None,
        "source_path": doc.get("path"),
        "source_sha256": doc.get("sha256"),
        "page_check": "not_available",
    }
    if not quote:
        return evidence
    text = doc.get("text") or ""
    if not text:
        evidence["status"] = "source_unavailable"
        return evidence
    excerpt = _matching_excerpt(text, quote)
    if excerpt is None:
        evidence["status"] = "not_found"
        return evidence
    evidence["source_excerpt"] = excerpt
    evidence["status"] = "matched_document"
    has_page_map = "\f" in text or any(
        pat.match(line) for line in K.normalize_newlines(text).split("\n")
        for pat in K.PAGE_PATTERNS)
    if page is not None and has_page_map:
        blocks = K.segment_document(text, doc.get("document_id", "document"))
        page_text = " ".join(b["text"] for b in blocks if b.get("page") == page)
        if K.norm_key(quote) in K.norm_key(page_text):
            evidence["status"] = "matched_page"
            evidence["page_check"] = "matched"
        else:
            evidence["status"] = "matched_document_page_mismatch"
            evidence["page_check"] = "mismatch"
    return evidence


def parse_annotation(raw, idx, docs, synonyms, type_synonyms):
    aid = str(K.first_value(raw, ID_KEYS) or f"A{idx + 1:03d}")
    doc_raw = K.first_value(raw, DOC_KEYS)
    doc_id = str(doc_raw) if doc_raw not in (None, "") else "unknown-document"
    # A path may be supplied instead of an id.
    if doc_id not in docs:
        for candidate in docs.values():
            if candidate.get("path") and str(doc_raw) == candidate["path"]:
                doc_id = candidate["document_id"]
                break
    doc = docs.get(doc_id, {"document_id": doc_id, "canonical_copy_id": doc_id,
                            "version": None, "title": doc_id, "declared": False})
    page_raw = K.first_value(raw, PAGE_KEYS)
    position, position_error = _position_value(K.first_value(
        raw, ("annotationPosition", "position")))
    page_index = _page_index(raw, position)
    page = page_number(page_raw)
    page_basis = "page_label" if page is not None else None
    flags = []
    if page is None and page_index is not None:
        # Zotero pageIndex is zero-based; this conversion is deterministic and
        # keeps the display label separate instead of guessing from the quote.
        page = page_index + 1
        page_basis = "page_index+1"
        flags.append("page_from_index")
    if page is None:
        flags.append("page_missing")
    if position_error:
        flags.append(position_error)
    quote_value = K.first_value(raw, QUOTE_KEYS)
    note_value = K.first_value(raw, NOTE_KEYS)
    quote_original = "" if quote_value is None else str(quote_value)
    note_original = "" if note_value is None else str(note_value)
    quote = K.norm_ws(quote_original)
    note = K.norm_ws(note_original)
    if not quote and not note:
        flags.append("empty_content")
    raw_tags, tags = normalize_tags(K.first_value(raw, TAG_KEYS), synonyms)
    type_raw = unicodedata.normalize("NFKC", str(K.first_value(raw, TYPE_KEYS) or "unknown")).strip().lower()
    type_value = type_synonyms.get(type_raw)
    if not type_value:
        type_value = type_raw.replace(" ", "_") if type_raw else "unknown"
    if type_value not in ("highlight", "underline", "margin_note", "handwritten",
                          "note", "image", "unknown"):
        type_value = "unknown"
    evidence = _source_evidence(doc, quote_original, quote, page)
    if evidence["status"] == "not_found":
        flags.append("quote_not_found")
    elif evidence["status"] == "matched_document_page_mismatch":
        flags.append("page_quote_mismatch")
    canonical_id = doc.get("canonical_copy_id", doc_id)
    return {
        "annotation_id": aid,
        "document_id": doc_id,
        "canonical_document_id": canonical_id,
        "document_version": doc.get("version"),
        "document_title": doc.get("title"),
        "page": page,
        "page_label": page_raw,
        "page_basis": page_basis,
        "anchor": {
            "page": page,
            "page_label": page_raw,
            "page_index": page_index,
            "paragraph": K.first_value(raw, ("paragraph", "para", "block")),
            "char_start": K.first_value(raw, ("char_start", "offset", "start")),
            "bbox": K.first_value(raw, ("bbox", "rect", "coordinates")),
            "position": position,
            "sort_index": K.first_value(raw, ("annotationSortIndex", "sortIndex", "sort_index")),
        },
        "anchor_status": "page" if page is not None else "unlocated",
        "quote": quote,
        "quote_original": quote_original,
        "note": note,
        "note_original": note_original,
        "evidence": evidence,
        "source_uri": K.first_value(raw, ("source_uri", "uri", "zotero_uri", "deep_link", "url")),
        "tags": tags,
        "tags_raw": raw_tags,
        "type": type_value,
        "type_raw": type_raw,
        "color": K.first_value(raw, COLOR_KEYS),
        "created_at": K.first_value(raw, ("created_at", "date", "time", "dateAdded")),
        "author": K.first_value(raw, ("author", "user", "annotator", "annotationAuthorName")),
        "orig_id": K.first_value(raw, ID_KEYS),
        "quote_sha256": K.sha256_text(quote) if quote else None,
        "locator": f"{canonical_id}#p{page}/a{aid}" if page is not None
        else f"{canonical_id}#p?/a{aid}",
        "flags": flags,
    }


class UnionFind:
    def __init__(self, ids):
        self.parent = {i: i for i in ids}
        self.edges = defaultdict(list)

    def find(self, x):
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b, basis):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra
        self.edges[a].append({"other": b, "basis": basis})
        self.edges[b].append({"other": a, "basis": basis})


def deduplicate(annotations):
    by_id = {a["annotation_id"]: a for a in annotations}
    uf = UnionFind(list(by_id))
    groups = defaultdict(list)
    for ann in annotations:
        # Without a page or content there is no defensible identity evidence.
        if ann["page"] is None or not (ann["quote"] or ann["note"]):
            continue
        key = (ann["canonical_document_id"], ann["page"], ann["type"],
               ann["quote_sha256"] if ann["quote"] else K.sha256_text(ann["note"]))
        groups[key].append(ann["annotation_id"])
    for ids in groups.values():
        if len(ids) > 1:
            for other in ids[1:]:
                uf.union(ids[0], other, "exact:doc+page+type+text")
    # Near duplicates within the same doc/page/type.
    ordered = [a for a in annotations if a["page"] is not None and (a["quote"] or a["note"])]
    for i in range(len(ordered)):
        for j in range(i + 1, len(ordered)):
            a, b = ordered[i], ordered[j]
            if a["canonical_document_id"] != b["canonical_document_id"]:
                continue
            if a["page"] != b["page"] or a["type"] != b["type"]:
                continue
            if uf.find(a["annotation_id"]) == uf.find(b["annotation_id"]):
                continue
            ta = a["quote"] or a["note"]
            tb = b["quote"] or b["note"]
            if not ta or not tb:
                continue
            ratio = difflib.SequenceMatcher(None, K.norm_key(ta), K.norm_key(tb)).ratio()
            if ratio >= 0.97:
                uf.union(a["annotation_id"], b["annotation_id"], f"near_text:{ratio:.3f}")
    components = defaultdict(list)
    for aid in by_id:
        components[uf.find(aid)].append(aid)
    out_groups = []
    for members in components.values():
        if len(members) < 2:
            continue
        members = sorted(members)
        gid = f"AG{len(out_groups) + 1:03d}"
        canonical = members[0]
        out_groups.append({
            "annotation_group": gid,
            "canonical_id": canonical,
            "member_ids": members,
            "basis": sorted({e["basis"].split(":")[0] for m in members
                             for e in uf.edges.get(m, []) if e["other"] in members}),
            "reason": "same document copy, page, type and text (or >= 0.97 similarity)",
        })
        for member in members:
            by_id[member]["annotation_group"] = gid
            by_id[member]["duplicate_of"] = None if member == canonical else canonical
            by_id[member]["dedup_basis"] = "canonical" if member == canonical else \
                next((e["basis"] for e in uf.edges.get(member, [])
                      if e["other"] in members), "duplicate")
    for ann in annotations:
        ann.setdefault("annotation_group", None)
        ann.setdefault("duplicate_of", None)
        ann.setdefault("dedup_basis", None)
    return out_groups


def build_index(annotations, docs):
    canon = [a for a in annotations if not a.get("duplicate_of")]
    by_tag, by_doc, by_page, by_type = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list)
    tokens = defaultdict(set)
    for ann in canon:
        for tag in ann["tags"]:
            by_tag[tag].append(ann["annotation_id"])
        by_doc[ann["canonical_document_id"]].append(ann["annotation_id"])
        if ann["page"] is not None:
            by_page[f"{ann['canonical_document_id']}#p{ann['page']}"].append(ann["annotation_id"])
        by_type[ann["type"]].append(ann["annotation_id"])
        for token in set(K.tokenize(ann["quote"] + " " + ann["note"])):
            tokens[token].add(ann["annotation_id"])

    # Concept clusters from tag co-occurrence on the same annotation.
    tag_counts = Counter(t for a in canon for t in a["tags"])
    co = defaultdict(int)
    for ann in canon:
        tags = sorted(set(ann["tags"]))
        for i in range(len(tags)):
            for j in range(i + 1, len(tags)):
                co[(tags[i], tags[j])] += 1
    parent = {t: t for t in tag_counts}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for (a, b), count in co.items():
        union_size = tag_counts[a] + tag_counts[b] - count
        jaccard = count / union_size if union_size else 0
        if count >= 1 and jaccard >= 0.34:
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[rb] = ra
    comps = defaultdict(list)
    for tag in tag_counts:
        comps[find(tag)].append(tag)
    concepts = []
    for tags in comps.values():
        if len(tags) < 2:
            continue
        tags = sorted(tags, key=lambda t: (-tag_counts[t], t))
        relations = []
        for i, left in enumerate(tags):
            for right in tags[i + 1:]:
                pair = tuple(sorted((left, right)))
                count = co.get(pair, 0)
                if not count:
                    continue
                union_size = tag_counts[left] + tag_counts[right] - count
                jaccard = count / union_size if union_size else 0
                if jaccard >= 0.34:
                    relations.append({"tags": list(pair), "cooccurrence": count,
                                      "jaccard": round(jaccard, 3)})
        concepts.append({
            "concept_id": f"C{len(concepts) + 1:03d}",
            "label": tags[0],
            "tags": tags,
            "annotation_ids": sorted({aid for tag in tags for aid in by_tag.get(tag, [])}),
            "relation_basis": sorted(relations, key=lambda r: r["tags"]),
            "reason": "connected component of tag pairs with cooccurrence >= 1 and Jaccard >= 0.34",
        })
    return {
        "by_tag": {k: sorted(v) for k, v in sorted(by_tag.items())},
        "by_document": {k: sorted(v) for k, v in sorted(by_doc.items())},
        "by_page": {k: sorted(v) for k, v in sorted(by_page.items())},
        "by_type": {k: sorted(v) for k, v in sorted(by_type.items())},
        "tokens": {k: sorted(v) for k, v in sorted(tokens.items())},
        "concepts": concepts,
        "tag_counts": dict(sorted(tag_counts.items(), key=lambda kv: (-kv[1], kv[0]))),
    }


def query_terms(text):
    return set(K.tokenize(text))


def search(query, annotations, index, synonyms, top_k=10, type_synonyms=None):
    if isinstance(query, str):
        record = {"query": query}
    else:
        record = dict(query)
    qid = str(K.first_value(record, ("query_id", "id", "qid")) or "")
    text = str(K.first_value(record, ("query", "text", "q", "question")) or "")
    mode = str(record.get("mode") or "hybrid").lower()
    filters = record.get("filters") if isinstance(record.get("filters"), dict) else {}
    doc_filter = filters.get("document_id") or record.get("document_id")
    raw_page_filter = filters.get("page") if filters.get("page") is not None else record.get("page")
    page_filter = page_number(raw_page_filter)
    type_filter = filters.get("type") or record.get("type")
    type_synonyms = type_synonyms or {}
    if type_filter:
        type_key = unicodedata.normalize("NFKC", str(type_filter)).strip().lower()
        type_filter = type_synonyms.get(type_key, type_key.replace(" ", "_"))
    tag_values = []
    for value in (filters.get("tag"), filters.get("tags"), record.get("tag"), record.get("tags")):
        if value not in (None, ""):
            tag_values.extend(value if isinstance(value, (list, tuple)) else [value])
    _, required_tags = normalize_tags(tag_values, synonyms)
    q_terms = query_terms(text)
    q_norm = normalize_tag(text, synonyms) if text else None
    concept_tags = set()
    if mode in ("concept", "hybrid") and q_norm:
        concept_tags.add(q_norm)
        for concept in index["concepts"]:
            if q_norm == concept["label"] or q_norm in concept["tags"]:
                concept_tags.update(concept["tags"])
    hits = []
    by_id = {a["annotation_id"]: a for a in annotations}
    canon = [a for a in annotations if not a.get("duplicate_of")]
    for ann in canon:
        if doc_filter and str(doc_filter) not in (ann["canonical_document_id"], ann["document_id"]):
            continue
        if page_filter is not None and ann["page"] != page_filter:
            continue
        if type_filter and ann["type"] != type_filter:
            continue
        if required_tags and not set(required_tags).issubset(set(ann["tags"])):
            continue
        score = 0.0
        reasons = []
        if mode in ("tag", "hybrid"):
            if q_norm and q_norm in ann["tags"]:
                score += 3.0
                reasons.append(f"tag:{q_norm}")
            else:
                for tag in ann["tags"]:
                    if q_norm and (q_norm in tag or tag in q_norm):
                        score += 1.5
                        reasons.append(f"tag_partial:{tag}")
                        break
        if mode in ("concept", "hybrid") and concept_tags:
            matched = concept_tags & set(ann["tags"])
            if matched:
                score += 2.5
                reasons.append("concept:" + ",".join(sorted(matched)))
        if mode in ("text", "hybrid") and q_terms:
            body = set(K.tokenize(ann["quote"] + " " + ann["note"]))
            matched = q_terms & body
            coverage = len(matched) / len(q_terms) if q_terms else 0
            if matched:
                score += (0.8 + 1.8 * coverage) * (1 + 0.15 * len(matched))
                reasons.append("text:" + ",".join(sorted(matched)))
                # Exact adjacent evidence outranks scattered co-occurrence when
                # both candidates otherwise cover the same query terms.
                phrase = K.norm_key(text)
                if len(q_terms) >= 2 and phrase and phrase in K.norm_key(ann["quote"] + " " + ann["note"]):
                    score += 1.5
                    reasons.append("phrase:exact")
        if score > 0:
            hits.append((round(score, 3), ann, reasons))
    hits.sort(key=lambda x: (-x[0], x[1]["annotation_id"]))
    top_k = max(1, int(top_k))
    hits = hits[:top_k]
    results = [{
        "annotation_id": ann["annotation_id"],
        "document_id": ann["document_id"],
        "canonical_document_id": ann["canonical_document_id"],
        "document_version": ann["document_version"],
        "page": ann["page"],
        "page_label": ann.get("page_label"),
        "locator": ann["locator"],
        "anchor": ann["anchor"],
        "quote": ann["quote"],
        "quote_original": ann["quote_original"],
        "note": ann["note"],
        "note_original": ann["note_original"],
        "evidence": ann["evidence"],
        "source_uri": ann.get("source_uri"),
        "tags": ann["tags"],
        "type": ann["type"],
        "score": score,
        "match_reason": reasons,
    } for score, ann, reasons in hits]
    matched_terms = sorted(q_terms & set(index["tokens"])) if q_terms else []
    has_filters = bool(doc_filter or raw_page_filter is not None or type_filter or required_tags)
    if results:
        no_match_reason = None
    elif not text:
        no_match_reason = "Empty query."
    elif mode not in ("tag", "text", "concept", "hybrid"):
        no_match_reason = f"Unsupported retrieval mode: {mode}."
    elif has_filters:
        no_match_reason = "No canonical annotation satisfies all query terms and filters; tag lists use AND."
    else:
        no_match_reason = "No annotation carries the requested tag/concept or shares a query term."
    return {
        "query_id": qid,
        "query": text,
        "mode": mode,
        "filters": filters,
        "required_tags": required_tags,
        "query_terms": sorted(q_terms),
        "matched_terms": matched_terms,
        "hits": results,
        "hit_count": len(results),
        "no_match": len(results) == 0,
        "no_match_reason": no_match_reason,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Organise and retrieve reading annotations")
    parser.add_argument("--input", default="/input/case.json")
    parser.add_argument("--task", default="/input/task.md")
    parser.add_argument("--out", default="/app/output")
    parser.add_argument("--stage", default="prepare", choices=("prepare", "finalize"))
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
    input_dir = case_path.parent
    synonyms, type_synonyms = load_synonyms()
    if isinstance(case.get("tag_synonyms"), dict):
        synonyms = {K.norm_key(k): v for k, v in case["tag_synonyms"].items()}
    raw_annotations = load_annotations(case, input_dir)
    result = K.result_skeleton(case_id, CHALLENGE_ID, K.get_contract(case))

    docs, document_conflicts = load_documents(case, input_dir, raw_annotations)
    annotations = [parse_annotation(raw, i, docs, synonyms, type_synonyms)
                   for i, raw in enumerate(raw_annotations)]
    # Disambiguate duplicate ids.
    seen = Counter()
    for ann in annotations:
        seen[ann["annotation_id"]] += 1
        if seen[ann["annotation_id"]] > 1:
            ann["annotation_id"] = f"{ann['annotation_id']}#{seen[ann['annotation_id']]}"
            ann["locator"] = ann["locator"].replace(f"/a{ann['orig_id']}",
                                                    f"/a{ann['annotation_id']}")
    groups = deduplicate(annotations)
    index = build_index(annotations, docs)

    queries = case.get("queries") or case.get("retrieval_queries") or []
    if not isinstance(queries, list):
        queries = []
    results = []
    for i, query in enumerate(queries):
        item = search(query, annotations, index, synonyms,
                      int(case.get("retrieval_top_k") or 10), type_synonyms)
        if not item["query_id"]:
            item["query_id"] = f"Q{i + 1:03d}"
        results.append(item)
    index["queries"] = [{k: v for k, v in r.items() if k != "hits"} for r in results]

    # Tag map: every raw tag occurrence -> normalized tag.
    tag_rows = []
    for ann in annotations:
        for raw in ann["tags_raw"]:
            norm = normalize_tag(raw, synonyms)
            if not norm:
                continue
            tag_rows.append({"annotation_id": ann["annotation_id"], "raw_tag": raw,
                             "normalized_tag": norm,
                             "basis": "synonym" if str(raw).lower().strip() != norm else "normalized"})
    tag_counts = Counter(r["normalized_tag"] for r in tag_rows)
    tag_rows.sort(key=lambda r: (-tag_counts[r["normalized_tag"]], r["normalized_tag"], r["annotation_id"]))
    K.write_csv(out_dir / "tag-map.csv", tag_rows,
                ["annotation_id", "raw_tag", "normalized_tag", "basis"])

    dedup_rows = []
    for group in groups:
        dedup_rows.append({
            "annotation_group": group["annotation_group"],
            "canonical_id": group["canonical_id"],
            "member_ids": group["member_ids"],
            "basis": group["basis"],
            "reason": group["reason"],
        })
    K.write_csv(out_dir / "dedup.csv", dedup_rows,
                ["annotation_group", "canonical_id", "member_ids", "basis", "reason"])

    K.write_json(out_dir / "annotations.normalized.json", {
        "case_id": case_id,
        "annotations": annotations,
        "documents": list(docs.values()),
        "document_conflicts": document_conflicts,
        "duplicate_groups": groups,
    })
    K.write_json(out_dir / "index.json", index)

    retrieval_rows = []
    for res in results:
        if not res["hits"]:
            retrieval_rows.append({
                "query_id": res["query_id"], "query": res["query"], "mode": res["mode"],
                "annotation_id": None, "document_id": None, "page": None,
                "locator": None, "quote": None, "tags": None, "score": 0,
                "match_reason": "no_match", "no_match": True,
            })
        for hit in res["hits"]:
            retrieval_rows.append({
                "query_id": res["query_id"], "query": res["query"], "mode": res["mode"],
                "annotation_id": hit["annotation_id"],
                "document_id": hit["canonical_document_id"],
                "page": hit["page"], "locator": hit["locator"],
                "quote": hit["quote"], "quote_original": hit["quote_original"],
                "source_excerpt": hit["evidence"].get("source_excerpt"),
                "evidence_status": hit["evidence"].get("status"),
                "source_uri": hit.get("source_uri"),
                "tags": hit["tags"], "score": hit["score"],
                "match_reason": "; ".join(hit["match_reason"]), "no_match": False,
            })
    K.write_csv(out_dir / "retrieval.csv", retrieval_rows,
                ["query_id", "query", "mode", "annotation_id", "document_id", "page",
                 "locator", "quote", "quote_original", "source_excerpt", "evidence_status",
                 "source_uri", "tags", "score", "match_reason", "no_match"])

    lines = [f"# Annotation index and retrieval — {case_id}", "",
             f"Annotations: {len(annotations)}; duplicate groups: {len(groups)}; "
             f"tags: {len(tag_counts)}; concepts: {len(index['concepts'])}.", "",
             "## Queries", ""]
    for res in results:
        lines.append(f"### {res['query_id']} · {res['query']} (`{res['mode']}`)")
        if res["no_match"]:
            lines.append("")
            lines.append("`no_match` — " + res["no_match_reason"])
            lines.append("")
            continue
        lines.append("")
        lines.append(K.md_table(res["hits"],
                                ["annotation_id", "canonical_document_id", "page",
                                 "locator", "quote_original", "match_reason", "score"],
                                ["ID", "Document", "Page", "Locator", "Original quote",
                                 "Match reason", "Score"]))
        lines.append("")
    lines += ["## Tag map (top 30)", "",
              K.md_table(tag_rows[:30], ["normalized_tag", "raw_tag", "annotation_id"],
                         ["Normalised", "Raw", "Annotation"]), "",
              "## Limits", "",
              "- Page anchors come from supplied metadata; a missing page is flagged, not guessed.",
              "- Duplicate detection uses document copy + page + type + text; different pages are never merged.",
              "- Concept clusters are tag co-occurrence, not a semantic ontology.",
              "- Retrieval is lexical + tag matching; no embeddings or external service."]
    K.write_text(out_dir / "retrieval.md", "\n".join(lines))

    page_missing = [a["annotation_id"] for a in annotations if a["page"] is None]
    unknown_docs = sorted({a["document_id"] for a in annotations
                           if not docs.get(a["document_id"], {}).get("declared", False)})
    no_match = [r["query_id"] for r in results if r["no_match"]]
    evidence_issues = [a["annotation_id"] for a in annotations
                       if a["evidence"]["status"] in ("not_found", "matched_document_page_mismatch")]
    empty_content = [a["annotation_id"] for a in annotations if "empty_content" in a["flags"]]
    status = "empty" if not raw_annotations else "ok"
    if raw_annotations and (page_missing or unknown_docs or no_match or evidence_issues or document_conflicts):
        status = "partial"

    counts = {
        "annotations": len(annotations),
        "unique_annotations": len(annotations) - sum(len(g["member_ids"]) - 1 for g in groups),
        "duplicate_groups": len(groups),
        "duplicate_annotations": sum(len(g["member_ids"]) - 1 for g in groups),
        "documents": len(docs),
        "document_conflicts": len(document_conflicts),
        "tags": len(tag_counts),
        "concepts": len(index["concepts"]),
        "queries": len(results),
        "queries_with_hits": sum(1 for r in results if not r["no_match"]),
        "no_match": len(no_match),
        "page_missing": len(page_missing),
        "unknown_documents": len(unknown_docs),
        "evidence_matched": sum(1 for a in annotations
                                if a["evidence"]["status"] in ("matched_document", "matched_page")),
        "evidence_issues": len(evidence_issues),
        "empty_content": len(empty_content),
    }
    result.update({
        "status": status,
        "annotations": annotations,
        "documents": list(docs.values()),
        "document_conflicts": document_conflicts,
        "duplicate_groups": groups,
        "index": {
            "by_tag": index["by_tag"], "by_document": index["by_document"],
            "by_page": index["by_page"], "by_type": index["by_type"],
            "concepts": index["concepts"], "tag_counts": index["tag_counts"],
            "token_count": len(index["tokens"]),
        },
        "queries": results,
        "tag_map": tag_rows,
        "counts": counts,
        "missing": (["annotations"] if not raw_annotations else []) +
                   [f"page:{aid}" for aid in page_missing],
        "outputs": {"annotations": "annotations.normalized.json",
                    "index": "index.json", "retrieval": "retrieval.csv",
                    "tag_map": "tag-map.csv", "dedup": "dedup.csv"},
    })
    result["evidence"] = [
        {"claim": f"{len(annotations)} annotations parsed", "source": "annotations.normalized.json",
         "locator": "annotations[].annotation_id"},
        {"claim": f"{len(groups)} duplicate groups", "source": "dedup.csv",
         "locator": "each annotation_group row"},
        {"claim": "retrieval hits preserve page anchors", "source": "retrieval.csv",
         "locator": "rows locator/page"},
    ]
    if not raw_annotations:
        result["uncertainty"].append(
            "No annotation records were supplied; all indexes are empty and every query is no_match.")
    if page_missing:
        result["uncertainty"].append(f"{len(page_missing)} annotation(s) have no page anchor: {page_missing}")
    if unknown_docs:
        result["uncertainty"].append(f"Annotations reference document ids not declared in case.json: {unknown_docs}")
    if document_conflicts:
        result["uncertainty"].append(
            f"{len(document_conflicts)} repeated document_id declaration(s) need distinct version ids; "
            "the last declaration was retained and earlier metadata is in document_conflicts.")
    if evidence_issues:
        result["uncertainty"].append(
            f"{len(evidence_issues)} quote(s) were not verified at the supplied source/page: {evidence_issues}")
    if empty_content:
        result["uncertainty"].append(f"Annotations with empty quote and note: {empty_content}")
    if no_match:
        result["uncertainty"].append(f"{len(no_match)} query/queries returned no match: {no_match}")
    result["summary"] = (
        "No annotation records were supplied; empty indexes and explicit no_match responses were written."
        if not raw_annotations else
        f"Parsed {len(annotations)} annotations across {len(docs)} documents; normalised "
        f"{len(tag_counts)} tags, found {len(groups)} duplicate groups, built a tag/text/"
        f"concept index and ran {len(results)} queries ({len(no_match)} no-match).")
    if args.stage == "finalize":
        K.add_change(result, "finalize")

    K.finalize(result, out_dir, case, input_dir,
               artifacts=[(out_dir / "annotations.normalized.json", "annotations"),
                          (out_dir / "index.json", "index"),
                          (out_dir / "retrieval.csv", "retrieval"),
                          (out_dir / "tag-map.csv", "tag-map"),
                          (out_dir / "dedup.csv", "dedup"),
                          (out_dir / "retrieval.md", "report")],
               summary=result["summary"],
               alias_map={"annotations": "annotations", "index": "index",
                          "retrieval": "queries", "tag_map": "tag_map",
                          "duplicate_groups": "duplicate_groups"})
    print(json.dumps({"status": status, "annotations": len(annotations),
                      "queries": len(results), "no_match": len(no_match),
                      "out": str(out_dir)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
