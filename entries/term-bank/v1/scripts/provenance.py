#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Provenance, evidence and abbreviation helpers for the terminology Skill.

The module is deliberately read-only with respect to the input material.  It
never invents a quote, translation, source id or reading scope.  When a fact is
absent the corresponding field stays empty and the gap is reported by
``run.py`` / ``validate.py``.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import core  # noqa: E402


# ---------------------------------------------------------------------------
# key normalisation and tolerant access
# ---------------------------------------------------------------------------

META_NAMES = {
    "sources", "references", "bibliography", "evidence", "existing-evidence",
    "existing_evidence", "brief", "provenance", "change-requests",
    "change_requests", "manifest", "licenses", "readme", "task",
    "input", "case", "output-contract", "set",
}
TERM_LIST_KEYS = {
    "terms", "termpairs", "glossary", "terminology", "lexicon", "entries",
    "records", "items", "library", "existinglibrary", "termlist",
    "termcandidates", "candidateterms", "existingterms", "table",
    "concepts", "conceptthemes", "targetterms", "targetconcepts",
    "requiredterms", "keyterms",
}
SOURCE_CONTAINER_KEYS = {
    "sources", "references", "literature", "bibliography", "sourcelist",
}
EVIDENCE_CONTAINER_KEYS = {
    "evidence", "evidencelog", "existingevidence", "evidencerecords",
    "evidenceitems", "evidencelist", "peritemevidence", "citations",
}
CHANGE_CONTAINER_KEYS = {
    "changerequests", "requests", "maintenancerequests", "changes",
    "updates", "changeitems",
}
STOPWORDS = {
    "a", "an", "the", "of", "and", "or", "for", "in", "on", "to", "by",
    "with", "from", "at", "as", "into", "using", "used", "via", "versus",
    "vs", "between", "within", "is", "are", "be",
}
CONTENT_ROLES = {"content", "card"}


def key_norm(value) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return re.sub(r"[\s_\-/]+", "", text)


def pick(node: dict, keys) -> object:
    if not isinstance(node, dict):
        return ""
    lookup = {key_norm(k): v for k, v in node.items()}
    for key in keys:
        value = lookup.get(key_norm(key))
        if value is not None and value != "" and value != [] and value != {}:
            return value
    return ""


def pick_str(node: dict, keys, default: str = "") -> str:
    value = pick(node, keys)
    if isinstance(value, list):
        value = "; ".join(str(v).strip() for v in value if str(v).strip())
    if value is None:
        return default
    text = str(value).strip()
    return text or default


def as_list(value) -> list:
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    return [value]


def split_list(value) -> list[str]:
    if isinstance(value, list):
        items = [str(v).strip() for v in value]
    else:
        text = str(value or "").strip()
        items = re.split(r"[;；|]", text) if text else []
    out, seen = [], set()
    for item in items:
        item = item.strip()
        if item and item.casefold() not in seen:
            seen.add(item.casefold())
            out.append(item)
    return out


def walk(obj, parent: str = "", depth: int = 0):
    """Yield (dict, parent_key) for every dictionary in a JSON-like value."""
    if depth > 10:
        return
    if isinstance(obj, dict):
        yield obj, parent
        for key, value in obj.items():
            yield from walk(value, str(key), depth + 1)
    elif isinstance(obj, list):
        for item in obj[:2000]:
            yield from walk(item, parent, depth + 1)


def loose_norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", str(text or "")).casefold()
    text = re.sub(r"[\s\-_/—–]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def loose_contains(needle: str, haystack: str) -> bool:
    needle, haystack = loose_norm(needle), loose_norm(haystack)
    return bool(needle) and needle in haystack


# ---------------------------------------------------------------------------
# document roles, frontmatter and source cards
# ---------------------------------------------------------------------------

def read_frontmatter(text: str) -> dict:
    """Read simple ``key: value`` YAML frontmatter without third-party deps."""
    if not text or not text.startswith("---"):
        return {}
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    out = {}
    for line in lines[1:]:
        if line.strip() == "---":
            break
        m = re.match(r"^([A-Za-z0-9_\-\u4e00-\u9fff]+)\s*:\s*(.*)$", line.strip())
        if not m:
            continue
        value = m.group(2).strip().strip('"').strip("'")
        if value.startswith("[") and value.endswith("]"):
            value = [v.strip().strip('"').strip("'") for v in value[1:-1].split(",") if v.strip()]
        out[key_norm(m.group(1))] = value
    return out


def doc_role(doc: core.Doc) -> str:
    name = (doc.name or "").lower()
    stem = Path(name).stem
    parent = ""
    if doc.path:
        parent = Path(doc.path).parent.name.lower()
    if "source-card" in parent or "source_card" in parent or stem.startswith(("s0", "s1", "card-")):
        return "card"
    if stem in {"sources", "existing-evidence", "existing_evidence", "evidence",
                "brief", "provenance", "change-requests", "change_requests",
                "output-contract", "manifest", "licenses"}:
        return "metadata"
    if stem in {"existing-library", "existing_library", "library"}:
        return "library"
    if doc.kind == "json" and stem in {"input", "case", "task"}:
        return "metadata"
    return "content"


def enrich_doc_meta(doc: core.Doc) -> dict:
    if doc.meta.get("_frontmatter") is not None:
        return doc.meta["_frontmatter"]
    front = read_frontmatter(doc.text or "")
    doc.meta["_frontmatter"] = front
    doc.meta["role"] = doc.meta.get("role") or doc_role(doc)
    return front


def role_of(doc: core.Doc) -> str:
    enrich_doc_meta(doc)
    return doc.meta.get("role") or doc_role(doc)


# ---------------------------------------------------------------------------
# source records
# ---------------------------------------------------------------------------

SOURCE_ID_KEYS = ("source_id", "id", "sid", "source_key", "key", "编号", "来源编号")
TITLE_KEYS = ("title", "名称", "题名", "文献标题", "文献")
AUTHORS_KEYS = ("authors", "author", "作者")
YEAR_KEYS = ("year", "date", "published", "publication_year", "年份", "出版年")
VENUE_KEYS = ("venue", "journal", "container", "publisher", "期刊", "来源", "出处")
DOI_KEYS = ("doi",)
URL_KEYS = ("url", "link", "href", "链接")
CARD_KEYS = ("card", "card_path", "source_card", "local_path", "file", "path",
             "filename", "file_path", "来源卡", "本地路径")
KIND_KEYS = ("type", "kind", "material_type", "source_type", "类型", "文献类型")
READ_SCOPE_KEYS = ("read_scope", "actual_read_scope", "reading_scope", "scope",
                   "read", "实际阅读范围", "阅读范围")
ACCESS_KEYS = ("access", "access_status", "availability", "fulltext_status",
               "access_state", "访问状态", "全文状态")
STATUS_KEYS = ("status", "state", "状态")
SAME_PAPER_KEYS = ("same_paper_as", "same_as", "duplicate_of", "alias_of",
                   "same_entry_as", "同论文", "同文")


def is_source_item(node: dict) -> bool:
    if not isinstance(node, dict):
        return False
    if pick(node, SOURCE_ID_KEYS) or pick(node, TITLE_KEYS) or pick(node, DOI_KEYS):
        if pick(node, URL_KEYS) or pick(node, TITLE_KEYS) or pick(node, AUTHORS_KEYS) or pick(node, CARD_KEYS):
            return True
    return False


def _doc_id(doc) -> str:
    return doc.doc_id if isinstance(doc, core.Doc) else "case"


def _doc_obj(doc):
    return doc if isinstance(doc, core.Doc) else None


def normalise_source(item, fallback_id: str, doc: core.Doc | None = None) -> dict:
    if isinstance(item, str):
        item = {"title": item}
    if not isinstance(item, dict):
        return {}
    front = enrich_doc_meta(doc) if isinstance(doc, core.Doc) else {}
    source_id = pick_str(item, SOURCE_ID_KEYS) or str(front.get("sourceid", "") or "")
    source_id = source_id or fallback_id
    record = {
        "source_id": source_id,
        "title": pick_str(item, TITLE_KEYS) or str(front.get("title", "") or ""),
        "authors": pick(item, AUTHORS_KEYS) or front.get("authors", ""),
        "year": pick_str(item, YEAR_KEYS) or str(front.get("year", "") or ""),
        "venue": pick_str(item, VENUE_KEYS) or str(front.get("venue", "") or ""),
        "doi": pick_str(item, DOI_KEYS) or str(front.get("doi", "") or ""),
        "url": pick_str(item, URL_KEYS) or str(front.get("url", "") or ""),
        "kind": pick_str(item, KIND_KEYS) or str(front.get("type", "") or ""),
        "access": pick_str(item, ACCESS_KEYS),
        "status": pick_str(item, STATUS_KEYS),
        "read_scope": pick_str(item, READ_SCOPE_KEYS) or str(front.get("readscope", "") or ""),
        "card_ref": pick_str(item, CARD_KEYS) or str(front.get("card", "") or ""),
        "same_paper_as": pick_str(item, SAME_PAPER_KEYS),
        "notes": pick_str(item, ("notes", "note", "说明", "备注")),
        "provided_fields": sorted(str(k) for k in item.keys()),
    }
    return record


def _match_card(doc: core.Doc, source_id: str, card_ref: str) -> bool:
    front = enrich_doc_meta(doc)
    if str(front.get("sourceid", "") or "") == source_id:
        return True
    if card_ref:
        ref_name = Path(card_ref.replace("\\", "/")).name.lower()
        if (doc.name or "").lower() == ref_name or (doc.path or "").replace("\\", "/").lower().endswith("/" + ref_name):
            return True
    if doc.doc_id == source_id:
        return True
    return False


def extract_source_records(case: dict, docs: list[core.Doc]) -> list[dict]:
    """Collect literature metadata from sources.json / references / cards.

    A source card and its structured record are one source; cards are matched
    to records by source id, card path or frontmatter and never counted twice.
    """
    raw_records: list[dict] = []
    containers = [(case, "case")] + [(d.structured, d) for d in docs
                                     if isinstance(d.structured, (dict, list))]
    for obj, doc in containers:
        if obj is None:
            continue
        if isinstance(obj, list) and isinstance(doc, core.Doc) and doc_role(doc) == "metadata":
            # A bare list in sources.json / references.json.
            stem = Path(doc.name).stem.lower()
            if any(k in stem for k in ("source", "reference", "bibliograph")):
                for i, item in enumerate(obj):
                    if isinstance(item, (dict, str)):
                        raw_records.append(normalise_source(
                            item, f"{doc.doc_id}-{i + 1:02d}", doc))
        for node, parent in walk(obj):
            if not isinstance(node, dict):
                continue
            pnorm = key_norm(parent)
            if pnorm in SOURCE_CONTAINER_KEYS:
                for i, item in enumerate(as_list(node.get(parent))):
                    if isinstance(item, (dict, str)):
                        raw_records.append(normalise_source(
                            item, f"{_doc_id(doc)}-{i + 1:02d}", _doc_obj(doc)))
            for key, value in node.items():
                if key_norm(key) not in SOURCE_CONTAINER_KEYS:
                    continue
                if isinstance(value, list):
                    for i, item in enumerate(value):
                        if isinstance(item, (dict, str)):
                            raw_records.append(normalise_source(
                                item, f"{_doc_id(doc)}-{i + 1:02d}", _doc_obj(doc)))
                elif isinstance(value, dict):
                    for sid, item in value.items():
                        if isinstance(item, dict):
                            rec = normalise_source(item, str(sid), _doc_obj(doc))
                            if rec and not rec.get("source_id"):
                                rec["source_id"] = str(sid)
                            raw_records.append(rec)

    # Merge duplicate records for the same source id.
    merged: dict[str, dict] = {}
    order: list[str] = []
    for rec in raw_records:
        if not rec:
            continue
        sid = rec["source_id"]
        if sid not in merged:
            merged[sid] = rec
            order.append(sid)
        else:
            for k, v in rec.items():
                if k == "provided_fields":
                    merged[sid]["provided_fields"] = sorted(set(
                        merged[sid].get("provided_fields", []) + v))
                elif v and not merged[sid].get(k):
                    merged[sid][k] = v
    records = [merged[sid] for sid in order]

    cards = [d for d in docs if role_of(d) == "card"]
    linked_cards: set[str] = set()
    for rec in records:
        for card in cards:
            if _match_card(card, rec["source_id"], rec.get("card_ref", "")):
                rec["local_file"] = card.path or ""
                rec["card_file"] = card.name
                rec["sha256"] = card.sha256
                rec["chars"] = len(card.text or "")
                linked_cards.add(card.path or card.name)
                front = enrich_doc_meta(card)
                if not rec.get("read_scope"):
                    rec["read_scope"] = str(front.get("readscope", "") or "source_card")
                break
        if not rec.get("status"):
            if rec.get("local_file"):
                rec["status"] = "ok"
            elif rec.get("access") in {"access_failed", "failed", "unavailable", "restricted"}:
                rec["status"] = "access_failed"
            elif rec.get("access") in {"unread", "not_read"}:
                rec["status"] = "unread"
            else:
                rec["status"] = "missing"
        if not rec.get("read_scope"):
            rec["read_scope"] = "not_recorded"

    # Cards that had no structured record still count once.
    for card in cards:
        if (card.path or card.name) in linked_cards:
            continue
        front = enrich_doc_meta(card)
        sid = str(front.get("sourceid", "") or card.doc_id)
        if any(r["source_id"] == sid for r in records):
            continue
        records.append({
            "source_id": sid,
            "title": str(front.get("title", "") or card.name),
            "authors": front.get("authors", ""),
            "year": str(front.get("year", "") or ""),
            "venue": str(front.get("venue", "") or ""),
            "doi": str(front.get("doi", "") or ""),
            "url": str(front.get("url", "") or ""),
            "kind": str(front.get("type", "") or "source_card"),
            "access": "",
            "status": "ok",
            "read_scope": str(front.get("readscope", "") or "source_card"),
            "card_ref": card.name,
            "same_paper_as": str(front.get("samepaperas", "") or ""),
            "notes": "",
            "provided_fields": ["frontmatter"],
            "local_file": card.path or "",
            "card_file": card.name,
            "sha256": card.sha256,
            "chars": len(card.text or ""),
        })

    # If no structured source list was supplied, list content files as sources.
    if not records:
        for doc in docs:
            if role_of(doc) not in CONTENT_ROLES:
                continue
            records.append({
                "source_id": doc.doc_id, "title": doc.name, "authors": "",
                "year": "", "venue": "", "doi": "", "url": "", "kind": doc.kind,
                "access": "", "status": "ok", "read_scope": "full_file",
                "card_ref": doc.name, "same_paper_as": "", "notes": "",
                "provided_fields": ["file"],
                "local_file": doc.path or "", "card_file": doc.name,
                "sha256": doc.sha256, "chars": len(doc.text or ""),
            })
    return records


def source_for_doc(doc: core.Doc, source_records: list[dict]) -> dict:
    for rec in source_records:
        if rec.get("local_file") and doc.path and Path(rec["local_file"]) == Path(doc.path):
            return rec
        if rec.get("card_file") == doc.name:
            return rec
    front = enrich_doc_meta(doc)
    sid = front.get("sourceid")
    if sid:
        for rec in source_records:
            if rec.get("source_id") == sid:
                return rec
    return {}


# ---------------------------------------------------------------------------
# evidence records supplied by the case
# ---------------------------------------------------------------------------

EVIDENCE_ID_KEYS = ("evidence_id", "id", "eid", "证据id", "证据编号")
EVIDENCE_TERM_KEYS = ("term_id", "term_ids", "entry_id", "entry_ids", "term",
                      "术语id", "条目id")
EVIDENCE_SOURCE_KEYS = ("source_id", "source", "sid", "来源编号", "文献id")
EVIDENCE_QUOTE_KEYS = ("quote", "excerpt", "short_quote", "text", "passage",
                       "原文短引文", "原文", "引文")
EVIDENCE_LOCATOR_KEYS = ("locator", "location", "position", "page", "pages",
                         "section", "paragraph", "line", "span", "具体位置",
                         "位置", "页码")
EVIDENCE_RELATION_KEYS = ("relation", "relationship", "supports", "claim",
                          "concept_match", "match", "对应关系")


def normalise_evidence(item: dict, fallback_id: str, doc_id: str = "") -> dict:
    term_ids = split_list(pick(item, EVIDENCE_TERM_KEYS))
    quote = pick_str(item, EVIDENCE_QUOTE_KEYS)
    locator = pick_str(item, EVIDENCE_LOCATOR_KEYS)
    rec = {
        "evidence_id": pick_str(item, EVIDENCE_ID_KEYS) or fallback_id,
        "term_ids": term_ids,
        "source_term": pick_str(item, ("source_term", "en", "english", "英文术语")),
        "target_term": pick_str(item, ("target_term", "zh", "chinese", "中文术语")),
        "source_id": pick_str(item, EVIDENCE_SOURCE_KEYS),
        "quote": quote,
        "locator": locator,
        "read_scope": pick_str(item, READ_SCOPE_KEYS),
        "relation": pick(item, EVIDENCE_RELATION_KEYS),
        "status": pick_str(item, ("status", "evidence_status", "verification")),
        "notes": pick_str(item, ("notes", "note", "说明", "备注")),
        "provided_in": doc_id,
    }
    return rec


def extract_evidence_records(case: dict, docs: list[core.Doc]) -> list[dict]:
    raw: list[dict] = []
    containers = [(case, "case")] + [(d.structured, d) for d in docs
                                     if isinstance(d.structured, (dict, list))]
    for obj, doc in containers:
        if obj is None:
            continue
        doc_id = _doc_id(doc)
        if isinstance(obj, list) and isinstance(doc, core.Doc):
            stem = Path(doc.name).stem.lower()
            if "evidence" in stem:
                for i, item in enumerate(obj):
                    if isinstance(item, dict):
                        raw.append(normalise_evidence(item, f"EV-{doc.doc_id}-{i + 1:02d}", doc_id))
        for node, parent in walk(obj):
            if not isinstance(node, dict):
                continue
            if key_norm(parent) in EVIDENCE_CONTAINER_KEYS:
                for i, item in enumerate(as_list(node.get(parent))):
                    if isinstance(item, dict):
                        raw.append(normalise_evidence(
                            item, f"EV-{doc_id}-{i + 1:02d}", doc_id))
            for key, value in node.items():
                if key_norm(key) not in EVIDENCE_CONTAINER_KEYS:
                    continue
                if isinstance(value, list):
                    for i, item in enumerate(value):
                        if isinstance(item, dict):
                            raw.append(normalise_evidence(
                                item, f"EV-{doc_id}-{i + 1:02d}", doc_id))
                elif isinstance(value, dict):
                    for eid, item in value.items():
                        if isinstance(item, dict):
                            rec = normalise_evidence(item, str(eid), doc_id)
                            if not pick(item, EVIDENCE_ID_KEYS):
                                rec["evidence_id"] = str(eid)
                            raw.append(rec)

    out, seen = [], set()
    for rec in raw:
        if not (rec.get("quote") or rec.get("locator") or rec.get("source_id")):
            continue
        key = (rec.get("evidence_id"), rec.get("quote"), rec.get("locator"))
        if key in seen:
            continue
        seen.add(key)
        out.append(rec)
    return out


def extract_change_requests(case: dict, docs: list[core.Doc]) -> list[dict]:
    requests: list[dict] = []
    containers = [(case, "case")] + [(d.structured, d) for d in docs
                                     if isinstance(d.structured, (dict, list))]
    for obj, doc in containers:
        if obj is None:
            continue
        doc_id = _doc_id(doc)
        if isinstance(obj, list) and isinstance(doc, core.Doc) and "change-request" in doc.name.lower():
            for i, item in enumerate(obj):
                if isinstance(item, dict):
                    requests.append(normalise_request(item, f"CR-{i + 1:02d}", doc_id))
        for node, parent in walk(obj):
            if not isinstance(node, dict):
                continue
            if key_norm(parent) in CHANGE_CONTAINER_KEYS:
                for i, item in enumerate(as_list(node.get(parent))):
                    if isinstance(item, dict):
                        requests.append(normalise_request(
                            item, f"CR-{len(requests) + 1:02d}", doc_id))
            for key, value in node.items():
                if key_norm(key) not in CHANGE_CONTAINER_KEYS or not isinstance(value, list):
                    continue
                for i, item in enumerate(value):
                    if isinstance(item, dict):
                        requests.append(normalise_request(
                            item, f"CR-{len(requests) + 1:02d}", doc_id))
    out, seen = [], set()
    for rec in requests:
        if rec["request_id"] in seen:
            continue
        seen.add(rec["request_id"])
        out.append(rec)
    return out


def normalise_request(item: dict, fallback_id: str, doc_id: str) -> dict:
    return {
        "request_id": pick_str(item, ("request_id", "id", "change_id", "编号")) or fallback_id,
        "action": pick_str(item, ("action", "type", "operation", "动作", "类型")),
        "request": pick_str(item, ("request", "text", "description", "detail",
                                   "instruction", "问题", "请求", "说明")),
        "targets": split_list(pick(item, ("targets", "term_ids", "terms", "target",
                                          "条目", "对象"))),
        "expected": pick(item, ("expected", "expectation", "预期")),
        "status": pick_str(item, ("status", "状态")),
        "provided_in": doc_id,
    }


# ---------------------------------------------------------------------------
# abbreviation / full-form pairing
# ---------------------------------------------------------------------------

FULL_ABBR_RE = re.compile(
    r"(?<![A-Za-z0-9])([A-Za-z][A-Za-z0-9'\-]*(?:[ \t]+[A-Za-z0-9][A-Za-z0-9'\-]*){0,6})"
    r"[ \t]*[（(][ \t]*([A-Z][A-Za-z0-9\-]{1,9})[ \t]*[）)]"
)
ABBR_FULL_RE = re.compile(
    r"(?<![A-Za-z0-9])([A-Z][A-Za-z0-9\-]{1,9})"
    r"[ \t]*[（(][ \t]*([A-Za-z][A-Za-z0-9'\-]*(?:[ \t]+[A-Za-z0-9][A-Za-z0-9'\-]*){0,6})[ \t]*[）)]"
)
ZH_ABBR_RE = re.compile(
    r"([\u4e00-\u9fff][\u4e00-\u9fffA-Za-z0-9\-/、]{1,18})"
    r"\s*[（(]\s*(?:([A-Za-z][A-Za-z0-9'\-]*(?:\s+[A-Za-z0-9][A-Za-z0-9'\-]*){0,5})"
    r"\s*[,，;；]\s*)?([A-Z][A-Za-z0-9\-]{1,9})\s*[）)]"
)
EN_ZH_ABBR_RE = re.compile(
    r"([A-Za-z][A-Za-z0-9'\-]*(?:\s+[A-Za-z0-9][A-Za-z0-9'\-]*){0,5})"
    r"\s*[（(]\s*([\u4e00-\u9fff][\u4e00-\u9fffA-Za-z0-9\-/、]{0,18}?)"
    r"(?:\s*[,，;；]\s*([A-Z][A-Za-z0-9\-]{1,9}))?\s*[）)]"
)
EN_ZH_ONLY_RE = re.compile(
    r"([A-Za-z][A-Za-z0-9'\-]*(?:\s+[A-Za-z0-9][A-Za-z0-9'\-]*){0,5})"
    r"\s*[（(]\s*([\u4e00-\u9fff][\u4e00-\u9fffA-Za-z0-9\-/、]{0,18})\s*[）)]"
)


def _initials_match(full_form: str, abbr: str) -> bool:
    tokens = [t for t in re.split(r"[\s\-/]+", full_form.strip()) if t]
    if not tokens:
        return False
    letters_all = "".join(t[0].lower() for t in tokens if t and t[0].isalnum())
    letters_sig = "".join(t[0].lower() for t in tokens
                          if t and t[0].isalnum() and t.lower() not in STOPWORDS)
    a = abbr.lower()
    if len(a) < 2:
        return False
    if a in (letters_all, letters_sig) or letters_all.startswith(a) or letters_sig.startswith(a):
        return True
    # Acronyms may take letters from inside a word (transmembrane -> T, M in TMP).
    compact = "".join(ch for ch in full_form.lower() if ch.isalnum())
    it = iter(compact)
    return all(ch in it for ch in a)


def _trim_full(full_form: str, abbr: str) -> str:
    tokens = full_form.strip().split()
    for i in range(len(tokens)):
        cand = " ".join(tokens[i:])
        # strip leading stopwords for display
        parts = cand.split()
        while len(parts) > 1 and parts[0].lower().strip(".,;:") in STOPWORDS:
            parts = parts[1:]
        cand = " ".join(parts)
        if len(cand) >= 2 and _initials_match(cand, abbr):
            return cand
    return ""


def _sentence_at(text: str, pos: int) -> tuple[int, int, str]:
    for start, end, seg in core.split_sentences(text):
        if start <= pos <= end:
            return start, end, seg
    return 0, min(len(text), 300), text[:300]


def _line_at(text: str, pos: int) -> int:
    return text.count("\n", 0, max(0, pos)) + 1


def _line_quote_at(text: str, pos: int, limit: int = 280) -> str:
    line_no = _line_at(text, pos)
    lines = text.splitlines()
    if 1 <= line_no <= len(lines):
        line = lines[line_no - 1].strip()
        if len(line) <= limit:
            return line
        offset = pos - (text.rfind("\n", 0, pos) + 1)
        lo = max(0, offset - 100)
        return line[lo:lo + limit].strip()
    return text[:limit].strip()


def abbreviation_pairs(docs: list[core.Doc]) -> list[dict]:
    """Find full-form/abbreviation pairs attested in content documents."""
    pairs: list[dict] = []
    seen = set()

    def add(full_form: str, abbr: str, zh_full: str, doc: core.Doc,
            pos: int, quote: str):
        full_form = _trim_full(full_form, abbr) if full_form else ""
        if abbr and full_form and (not _initials_match(full_form, abbr)):
            full_form = ""
        abbr = abbr.strip()
        if not abbr and not full_form:
            return
        key = (loose_norm(full_form), abbr.casefold(), loose_norm(zh_full))
        if key in seen:
            return
        seen.add(key)
        line = _line_at(doc.text or "", pos)
        pairs.append({
            "full_form": full_form,
            "abbreviation": abbr,
            "zh_full": zh_full.strip(),
            "source_id": doc.doc_id,
            "locator": f"{doc.doc_id}:line {line}",
            "line": line,
            "quote": quote.strip(),
            "verified": bool(quote and quote.strip() in (doc.text or "")),
        })

    for doc in docs:
        if role_of(doc) not in CONTENT_ROLES:
            continue
        text = doc.text or ""
        for m in FULL_ABBR_RE.finditer(text):
            full, abbr = m.group(1), m.group(2)
            if full.strip().lower() == abbr.strip().lower():
                continue
            add(full, abbr, "", doc, m.start(), _line_quote_at(text, m.start()))
        for m in ABBR_FULL_RE.finditer(text):
            abbr, full = m.group(1), m.group(2)
            if full.strip().lower() == abbr.strip().lower():
                continue
            add(full, abbr, "", doc, m.start(), _line_quote_at(text, m.start()))
        for m in ZH_ABBR_RE.finditer(text):
            zh, en_full, abbr = m.group(1), m.group(2) or "", m.group(3)
            add(en_full, abbr, zh, doc, m.start(), _line_quote_at(text, m.start()))
        for m in EN_ZH_ABBR_RE.finditer(text):
            full, zh, abbr = m.group(1), m.group(2), m.group(3) or ""
            add(full, abbr, zh, doc, m.start(), _line_quote_at(text, m.start()))
        for m in EN_ZH_ONLY_RE.finditer(text):
            full, zh = m.group(1), m.group(2)
            add(full, "", zh, doc, m.start(), _line_quote_at(text, m.start()))
    return pairs


def build_pair_index(pairs: list[dict]) -> dict:
    idx = {"full": {}, "abbr": {}, "zh": {}}
    for pair in pairs:
        if pair["full_form"]:
            idx["full"].setdefault(loose_norm(pair["full_form"]), pair)
        if pair["abbreviation"]:
            idx["abbr"].setdefault(pair["abbreviation"].casefold(), pair)
        if pair["zh_full"]:
            idx["zh"].setdefault(loose_norm(pair["zh_full"]), pair)
    return idx


# ---------------------------------------------------------------------------
# quote discovery and evidence enrichment
# ---------------------------------------------------------------------------

def _short_quote(sentence: str, needles: list[str], limit: int = 280) -> str:
    sentence = sentence.strip()
    if len(sentence) <= limit:
        return sentence
    positions = []
    low = sentence.casefold()
    for needle in needles:
        if not needle:
            continue
        pos = low.find(needle.casefold())
        if pos >= 0:
            positions.append(pos)
    if not positions:
        return sentence[:limit].rstrip()
    lo = max(0, min(positions) - 80)
    hi = min(len(sentence), max(positions) + 160)
    if hi - lo > limit:
        hi = lo + limit
    return sentence[lo:hi].strip()


def _content_docs(docs: list[core.Doc]) -> list[core.Doc]:
    return [d for d in docs if role_of(d) in CONTENT_ROLES]


def find_term_evidence(term: dict, docs: list[core.Doc],
                       source_records: list[dict], limit: int = 2) -> list[dict]:
    source = str(term.get("source_term") or "").strip()
    target = str(term.get("target_term") or "").strip()
    if not source:
        return []
    needles = [source] + [a for a in split_list(term.get("aliases")) if len(str(a)) >= 3]
    if target:
        needles.append(target)
    both, source_only = [], []
    for doc in _content_docs(docs):
        rec = source_for_doc(doc, source_records)
        text = doc.text or ""
        units = []
        all_lines = text.splitlines()
        fm_end = 0
        if all_lines and all_lines[0].strip() == "---":
            for idx in range(1, len(all_lines)):
                if all_lines[idx].strip() == "---":
                    fm_end = idx + 1
                    break
        lines = [(i, line.strip()) for i, line in enumerate(all_lines, 1)
                 if i > fm_end and line.strip()
                 and not line.strip().startswith(("#", "---"))]
        table_like = sum(1 for _, line in lines if "|" in line) >= 2
        if doc.kind in {"csv", "tsv"} or table_like:
            units = lines
        else:
            body_lines = []
            for line in all_lines[fm_end:]:
                body_lines.append("" if line.strip().startswith("#") else line)
            body = "\n".join(body_lines)
            for start, end, seg in core.split_sentences(body):
                line_no = _line_at(body, start) + fm_end
                units.append((line_no, seg))
                if len(units) >= 200:
                    break
            if not units:
                units = lines
        for line_no, unit in units:
            has_source = any(loose_contains(n, unit) for n in [source])
            has_target = bool(target and loose_contains(target, unit))
            if not has_source and not has_target:
                continue
            if has_source and has_target:
                pos = unit.casefold().find(source.casefold())
                if pos < 0:
                    pos = unit.casefold().find(target.casefold())
                quote = _short_quote(unit, needles)
                both.append({
                    "source_term": source,
                    "target_term": target,
                    "source_id": rec.get("source_id", doc.doc_id),
                    "doc_id": doc.doc_id,
                    "title": rec.get("title", ""),
                    "locator": f"{doc.doc_id}:line {line_no}",
                    "quote": quote,
                    "quote_verified": quote in text,
                    "match": "source_and_target",
                    "read_scope": rec.get("read_scope", "source_card"),
                })
            elif has_source:
                quote = _short_quote(unit, needles)
                source_only.append({
                    "source_term": source,
                    "target_term": target,
                    "source_id": rec.get("source_id", doc.doc_id),
                    "doc_id": doc.doc_id,
                    "title": rec.get("title", ""),
                    "locator": f"{doc.doc_id}:line {line_no}",
                    "quote": quote,
                    "quote_verified": quote in text,
                    "match": "source_only",
                    "read_scope": rec.get("read_scope", "source_card"),
                })
    return (both + source_only)[:limit]


def _term_matches_record(term: dict, rec: dict) -> bool:
    ids = set(str(x) for x in split_list(rec.get("term_ids")))
    if term.get("term_id") and term["term_id"] in ids:
        return True
    if term.get("input_term_id") and term["input_term_id"] in ids:
        return True
    for eid in split_list(term.get("_input_evidence_ids")):
        if term.get("input_term_id") == eid:
            return True
    if rec.get("source_term") and loose_norm(rec["source_term"]) == loose_norm(term.get("source_term")):
        return True
    if rec.get("target_term") and term.get("target_term") and \
            loose_norm(rec["target_term"]) == loose_norm(term.get("target_term")):
        return True
    return False


def _verify_quote(quote: str, docs: list[core.Doc]) -> bool:
    if not quote:
        return False
    for doc in _content_docs(docs):
        if quote in (doc.text or ""):
            return True
    return False


def enrich_terms(terms: list[dict], pending: list[dict], docs: list[core.Doc],
                 source_records: list[dict], explicit_evidence: list[dict],
                 pair_data: list[dict] | None = None
                 ) -> tuple[list[dict], list[dict]]:
    """Attach abbreviations, verified quotes and confidence to each term.

    Returns ``(evidence_rows, change_rows)``.  Terms and pending rows are
    modified in place with provenance fields; no target or quote is invented.
    """
    pair_data = pair_data if pair_data is not None else abbreviation_pairs(docs)
    pair_index = build_pair_index(pair_data)
    source_by_id = {r["source_id"]: r for r in source_records}
    evidence_rows: list[dict] = []
    changes: list[dict] = []
    used_eids: set[str] = set()
    generated_no = 0
    abbr_changes: set[tuple] = set()

    def next_id(prefix: str = "E") -> str:
        nonlocal generated_no
        while True:
            generated_no += 1
            cand = f"{prefix}{generated_no:04d}"
            if cand not in used_eids:
                used_eids.add(cand)
                return cand

    def add_evidence(rec: dict) -> dict:
        eid = str(rec.get("evidence_id") or "").strip()
        if not eid or eid in used_eids:
            eid = next_id()
        used_eids.add(eid)
        rec["evidence_id"] = eid
        evidence_rows.append(rec)
        return rec

    for term in terms:
        # 1. aliases and abbreviation pairing
        aliases = split_list(term.get("aliases"))
        abbreviation = str(term.get("abbreviation") or "").strip()
        full_form = str(term.get("full_form") or "").strip()
        src_key = loose_norm(term.get("source_term"))
        tgt_key = loose_norm(term.get("target_term"))
        pair = None
        if src_key in pair_index["full"]:
            pair = pair_index["full"][src_key]
        elif src_key in pair_index["abbr"]:
            pair = pair_index["abbr"][src_key]
        elif tgt_key and tgt_key in pair_index["zh"]:
            pair = pair_index["zh"][tgt_key]
        if pair:
            if pair.get("abbreviation") and (not abbreviation or abbreviation == pair["abbreviation"]):
                abbreviation = pair["abbreviation"]
                if src_key in pair_index["full"]:
                    aliases.append(pair["abbreviation"])
            if pair.get("full_form") and not full_form and src_key in pair_index["abbr"]:
                full_form = pair["full_form"]
                aliases.append(pair["full_form"])
            if pair.get("zh_full") and tgt_key in pair_index["zh"]:
                if pair.get("abbreviation"):
                    abbreviation = abbreviation or pair["abbreviation"]
                aliases.append(pair["zh_full"])
            if abbreviation and src_key in pair_index["full"] and full_form == "":
                # source is the full form; keep full_form for display.
                full_form = pair.get("full_form") or term.get("source_term", "")
            pair_key = (term.get("term_id"), abbreviation, full_form, pair.get("locator"))
            if abbreviation and pair_key not in abbr_changes:
                abbr_changes.add(pair_key)
                changes.append({
                    "action": "link_abbreviation",
                    "term_id": term.get("term_id"),
                    "source_term": term.get("source_term"),
                    "target_term": term.get("target_term"),
                    "abbreviation": abbreviation,
                    "full_form": full_form,
                    "source_id": pair.get("source_id", ""),
                    "locator": pair.get("locator", ""),
                    "quote": pair.get("quote", ""),
                    "reason": "full form and abbreviation co-occur in the supplied material",
                })
        if abbrevitation := abbreviation:
            aliases = [a for a in aliases if loose_norm(a) != loose_norm(term.get("source_term"))]
            if loose_norm(abbrevitation) not in {loose_norm(a) for a in aliases} and \
                    loose_norm(abbrevitation) != src_key:
                aliases.append(abbrevitation)
        if full_form and loose_norm(full_form) != src_key and \
                loose_norm(full_form) not in {loose_norm(a) for a in aliases}:
            aliases.append(full_form)
        term["abbreviation"] = abbreviation
        term["full_form"] = full_form
        term["aliases"] = "; ".join(dict.fromkeys(aliases))

        # 2. explicit evidence records linked by term id or term text
        linked_explicit = [r for r in explicit_evidence if _term_matches_record(term, r)]
        input_eids = split_list(term.get("_input_evidence_ids"))
        by_id = {str(r.get("evidence_id")): r for r in explicit_evidence}
        for eid in input_eids:
            if eid in by_id and by_id[eid] not in linked_explicit:
                linked_explicit.append(by_id[eid])

        term_evidence: list[dict] = []
        for rec in linked_explicit:
            ev = {
                "evidence_id": rec.get("evidence_id"),
                "term_id": term.get("term_id"),
                "term_ids": [term.get("term_id")],
                "source_term": term.get("source_term"),
                "target_term": term.get("target_term"),
                "source_id": rec.get("source_id") or "",
                "title": source_by_id.get(rec.get("source_id", ""), {}).get("title", ""),
                "locator": rec.get("locator") or "",
                "quote": rec.get("quote") or "",
                "quote_verified": _verify_quote(rec.get("quote", ""), docs),
                "verification": "verified_source" if _verify_quote(rec.get("quote", ""), docs)
                                else ("provided_unverified" if rec.get("quote") else "missing_quote"),
                "read_scope": rec.get("read_scope") or source_by_id.get(
                    rec.get("source_id", ""), {}).get("read_scope", ""),
                "relation": rec.get("relation") or "",
                "match": "explicit_evidence_record",
                "status": rec.get("status") or "provided",
                "notes": rec.get("notes") or "",
            }
            term_evidence.append(add_evidence(ev))

        # 3. generated quotes from content documents (only when no verified quote yet)
        has_verified = any(e.get("quote_verified") for e in term_evidence)
        if not has_verified:
            for gen in find_term_evidence(term, docs, source_records):
                gen = dict(gen)
                gen.update({
                    "term_id": term.get("term_id"),
                    "term_ids": [term.get("term_id")],
                    "verification": "verified_source" if gen.get("quote_verified") else "missing_quote",
                    "title": source_by_id.get(gen.get("source_id", ""), {}).get("title", ""),
                })
                term_evidence.append(add_evidence(gen))

        # 4. an evidence id supplied by the input but absent from the evidence file
        known_input = {str(e.get("evidence_id")) for e in term_evidence}
        for eid in input_eids:
            if eid in known_input:
                continue
            term_evidence.append(add_evidence({
                "evidence_id": eid,
                "term_id": term.get("term_id"),
                "term_ids": [term.get("term_id")],
                "source_term": term.get("source_term"),
                "target_term": term.get("target_term"),
                "source_id": "",
                "locator": term.get("source_locator") or "",
                "quote": "",
                "quote_verified": False,
                "verification": "unresolved_reference",
                "read_scope": "",
                "match": "input_reference_only",
                "status": "unresolved",
                "notes": "evidence id was listed in the library but no evidence record was supplied",
            }))

        # 5. fall back to the input record's locator/quote, marked unverified
        if not term_evidence:
            input_quote = term.get("_input_quote") or ""
            term_evidence.append(add_evidence({
                "evidence_id": next_id(),
                "term_id": term.get("term_id"),
                "term_ids": [term.get("term_id")],
                "source_term": term.get("source_term"),
                "target_term": term.get("target_term"),
                "source_id": term.get("source_id") or "",
                "title": "",
                "locator": term.get("source_locator") or "",
                "quote": input_quote,
                "quote_verified": bool(input_quote and _verify_quote(input_quote, docs)),
                "verification": "provided_unverified" if input_quote else "missing_quote",
                "read_scope": term.get("read_scope") or "",
                "match": "input_record_only",
                "status": "unverified",
                "notes": "no source-card sentence or explicit evidence record was found",
            }))

        # 6. choose locator, quote, evidence level and review status
        locators = [e.get("locator") for e in term_evidence if e.get("locator")]
        verified = [e for e in term_evidence if e.get("quote_verified")]
        explicit = [e for e in term_evidence if e.get("match") == "explicit_evidence_record"]
        if verified:
            source_text = term.get("source_term", "")
            target_text = term.get("target_term", "")

            def quote_has_both(ev: dict) -> bool:
                quote = ev.get("quote", "")
                return bool(target_text) and loose_contains(source_text, quote) and \
                    loose_contains(target_text, quote)

            both = [e for e in verified
                    if e.get("match") == "source_and_target" or quote_has_both(e)]
            best = (both or verified)[0]
            term["source_locator"] = best.get("locator") or term.get("source_locator", "")
            term["quote"] = best.get("quote", "")
            term["quote_status"] = "verified_source"
            term["evidence_level"] = "A" if both else "B"
            term["confidence_basis"] = (
                "verified quote in supplied source contains both the English and Chinese expressions"
                if both
                else "verified quote in supplied source (term-level or source-only match)"
            )
        elif explicit:
            best = explicit[0]
            term["source_locator"] = best.get("locator") or term.get("source_locator", "")
            term["quote"] = best.get("quote", "")
            term["quote_status"] = "explicit_record_unverified"
            term["evidence_level"] = "C"
            term["confidence_basis"] = "explicit evidence record supplied; quote not re-found in a content file"
        else:
            term["quote"] = term_evidence[0].get("quote", "") if term_evidence else ""
            term["quote_status"] = "missing"
            term["evidence_level"] = "D"
            term["confidence_basis"] = "input record only; no verifiable source quote"
        term["evidence_ids"] = "; ".join(e["evidence_id"] for e in term_evidence)
        term["evidence_count"] = len(term_evidence)
        if term.get("status") in {"conflict", "pending"}:
            term["review_status"] = term["status"]
        elif not verified and not explicit:
            term["review_status"] = "needs_evidence"
        elif not term.get("definition") or not term.get("usage_boundary"):
            term["review_status"] = "needs_boundary_or_definition"
        else:
            term["review_status"] = "ready"
        term["collection_status"] = term.get("collection_status") or "collected"

        if term["evidence_level"] == "D":
            changes.append({
                "action": "mark_evidence_gap",
                "term_id": term.get("term_id"),
                "source_term": term.get("source_term"),
                "reason": "no verified quote or explicit evidence record; term retained and flagged, not deleted",
            })
        if term.get("quote_status") == "verified_source":
            changes.append({
                "action": "attach_evidence",
                "term_id": term.get("term_id"),
                "source_term": term.get("source_term"),
                "source_id": term_evidence[0].get("source_id", ""),
                "locator": term.get("source_locator", ""),
                "quote": term.get("quote", ""),
                "reason": f"evidence level {term.get('evidence_level')}; quote found in supplied material",
            })

    # pending rows inherit evidence ids / locators from related term rows
    by_source = defaultdict(list)
    for t in terms:
        by_source[(loose_norm(t.get("source_term")), loose_norm(t.get("domain")))].append(t)
    for p in pending:
        related = by_source.get((loose_norm(p.get("source_term")), loose_norm(p.get("domain"))), [])
        if not related:
            related = [t for t in terms
                       if loose_norm(t.get("source_term")) == loose_norm(p.get("source_term"))]
        p["related_term_ids"] = [t["term_id"] for t in related]
        eids = []
        locs = []
        for t in related:
            eids.extend(split_list(t.get("evidence_ids")))
            if t.get("source_locator"):
                locs.append(t["source_locator"])
        if eids:
            p["evidence_ids"] = "; ".join(dict.fromkeys(eids))
        if locs:
            p["locator"] = sorted(set(locs))[0]
        if p.get("reason") == "conflict":
            p.setdefault("resolution", "requires_domain_expert_choice")
    return evidence_rows, changes


# ---------------------------------------------------------------------------
# file manifest and summaries
# ---------------------------------------------------------------------------

def read_scope_of(doc: core.Doc) -> str:
    role = role_of(doc)
    if role == "card":
        return "source_card"
    if doc.kind == "json":
        return "structured_metadata"
    if role == "library":
        return "existing_library_table"
    return "full_text"


def build_file_manifest(docs: list[core.Doc], extra_paths=(), base: Path | None = None) -> list[dict]:
    rows: list[dict] = []
    seen = set()
    base = Path(base) if base else None

    def rel(path: str | None) -> str:
        if not path:
            return ""
        p = Path(path)
        if base:
            try:
                return p.resolve().relative_to(base.resolve()).as_posix()
            except Exception:
                pass
        return p.name

    for doc in docs:
        if doc.path and str(Path(doc.path).resolve()) in seen:
            continue
        if doc.path:
            seen.add(str(Path(doc.path).resolve()))
        status = "ok"
        if doc.error:
            status = "access_failed"
        elif not (doc.text or "").strip():
            status = "unread"
        rows.append({
            "doc_id": doc.doc_id,
            "path": doc.path or f"inline:{doc.doc_id}",
            "relative_path": rel(doc.path),
            "name": doc.name,
            "kind": doc.kind,
            "role": role_of(doc),
            "chars": len(doc.text or ""),
            "sha256": doc.sha256,
            "status": status,
            "read_scope": read_scope_of(doc),
            "note": doc.error or "",
        })
    for path in extra_paths:
        p = Path(path) if path else None
        if not p or not p.exists():
            continue
        key = str(p.resolve())
        if key in seen:
            continue
        seen.add(key)
        text, _ = core.read_text(p)
        rows.append({
            "doc_id": core.slug(p.stem, "input"),
            "path": str(p),
            "relative_path": rel(str(p)),
            "name": p.name,
            "kind": p.suffix.lower().lstrip("."),
            "role": "case" if p.suffix.lower() == ".json" else "task",
            "chars": len(text or ""),
            "sha256": core.sha256_file(p),
            "status": "ok" if (text or "").strip() else "unread",
            "read_scope": "full_text",
            "note": "",
        })
    return rows


def source_summary(source_records: list[dict]) -> dict:
    status = Counter(r.get("status", "unknown") for r in source_records)
    scopes = Counter(r.get("read_scope", "not_recorded") for r in source_records)
    return {
        "sources": len(source_records),
        "status": dict(status),
        "read_scope": dict(scopes),
        "with_local_file": sum(1 for r in source_records if r.get("local_file")),
        "same_paper_links": [r["source_id"] for r in source_records if r.get("same_paper_as")],
    }
