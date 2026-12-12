#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Federated multi-database search: normalise, deduplicate, merge, and trace.

Reads ``/input/case.json`` (and ``/input/task.md`` when present), merges the
per-database responses into one non-redundant record set, keeps field-level
provenance, and reports per-source status plus a field coverage matrix.

Standard library only.  No network calls, no credentials, no invented metadata.
Every value written to the output is copied from the input or derived from it by
a rule documented in ``references/method.md``.
"""

from __future__ import annotations

import argparse
import csv
import difflib
import hashlib
import json
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote

VERSION = "1.0.0"
CHALLENGE_ID = "challenge-5c918ff0"

FIELDS = (
    "title", "authors", "year", "doi", "pmid", "arxiv_id", "venue",
    "abstract", "publication_type", "url",
)

TITLE_KEYS = ("title", "article_title", "paper_title", "document_title", "display_name")
ABSTRACT_KEYS = ("abstract", "summary", "abstract_text", "description", "snippet")
YEAR_KEYS = ("year", "publication_year", "published_year", "pub_year", "publication_date",
             "published", "issued", "date", "print_date")
DOI_KEYS = ("doi", "DOI", "paper_doi", "doi_url")
ARXIV_KEYS = ("arxiv_id", "arxiv", "arxivId", "eprint", "eprint_id")
PMID_KEYS = ("pmid", "pubmed_id", "PMID", "pubmed")
VENUE_KEYS = ("venue", "journal", "journal_name", "journal_title", "container_title",
              "source_title", "publication", "conference", "booktitle")
AUTHOR_KEYS = ("authors", "author", "creators", "author_list", "byline", "authorString")
TYPE_KEYS = ("publication_type", "article_type", "type", "document_type", "doc_type", "genre")
URL_KEYS = ("url", "link", "landing_page", "pdf_url", "fulltext_url", "href")
ID_KEYS = ("record_id", "id", "paper_id", "candidate_id", "doc_id", "uid", "_map_id")
SOURCE_KEYS = ("source_db", "database", "db", "source", "provider", "index", "origin")
QUERY_KEYS = ("query", "query_text", "search_query", "query_id", "query_name", "request")
REQUEST_KEYS = ("request", "request_id", "query_id", "query_name", "search_id")

CONTAINER_KEYS = (
    "databases", "sources", "responses", "database_responses", "results_by_source",
    "federated_results", "search_results", "providers", "source_responses",
    "source_results", "db_results", "search_responses", "query_results", "queries",
)
RECORD_LIST_KEYS = (
    "records", "results", "items", "hits", "documents", "papers", "entries",
    "data", "response", "docs", "publications",
)
NAME_KEYS = ("source_db", "database", "db", "source", "provider", "index", "name", "id")
STATUS_KEYS = ("status", "state", "outcome", "result_status")

DEFAULT_PRIORITY = [
    "crossref", "pubmed", "europepmc", "openalex", "semantic_scholar",
    "publisher", "scopus", "web_of_science", "arxiv", "google_scholar",
]

FIELD_PRIORITY = {
    "doi": ["crossref", "pubmed", "europepmc", "openalex", "semantic_scholar", "publisher"],
    "pmid": ["pubmed", "europepmc", "openalex", "semantic_scholar"],
    "abstract": ["publisher", "pubmed", "europepmc", "semantic_scholar", "openalex", "crossref"],
    "authors": ["crossref", "pubmed", "europepmc", "openalex", "semantic_scholar"],
    "venue": ["crossref", "pubmed", "europepmc", "openalex", "semantic_scholar"],
    "publication_type": ["crossref", "pubmed", "europepmc", "openalex", "semantic_scholar"],
}

FAIL_STATUSES = {
    "error", "failed", "failure", "exception", "timeout", "timed_out", "rate_limited",
    "throttled", "permission_denied", "unauthorized", "forbidden", "unavailable",
    "connection_error", "http_error",
}
STATUS_MAP = {
    "ok": "ok", "success": "ok", "succeeded": "ok", "complete": "ok", "completed": "ok",
    "partial": "partial", "incomplete": "partial",
    "empty": "empty", "no_results": "empty", "zero_results": "empty", "none": "empty",
    "timeout": "timeout", "timed_out": "timeout", "timedout": "timeout",
    "rate_limited": "rate_limited", "throttled": "rate_limited", "429": "rate_limited",
    "permission_denied": "permission_denied", "unauthorized": "permission_denied",
    "forbidden": "permission_denied", "403": "permission_denied",
    "error": "error", "failed": "error", "failure": "error", "exception": "error",
    "unavailable": "error", "connection_error": "error",
}
OK_STATUSES = ("ok", "partial", "empty")

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$", re.I)
TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9\-]{1,}|[\u4e00-\u9fff]{2,}|\b(?:19|20)\d{2}\b")


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_text(path: Path) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return path.read_text(encoding=enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return path.read_text(encoding="utf-8", errors="replace")


def load_json(path: Path):
    return json.loads(read_text(path))


def dump_json(obj, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_sha256(path: Path) -> str:
    return sha256_bytes(path.read_bytes()) if path.exists() else ""


def norm_space(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        value = " ".join(str(x) for x in value)
    return re.sub(r"\s+", " ", str(value)).strip()


def strip_html(text: str) -> str:
    text = re.sub(r"<script.*?</script>", " ", text, flags=re.I | re.S)
    text = re.sub(r"<style.*?</style>", " ", text, flags=re.I | re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    return norm_space(text)


def unique_keep_order(items):
    seen, out = set(), []
    for item in items:
        key = json.dumps(item, sort_keys=True, ensure_ascii=False) if isinstance(item, (dict, list)) else str(item)
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def pick(raw: dict, keys):
    """Return (value, actual_key) for the first non-empty alias."""
    if not isinstance(raw, dict):
        return None, None
    for key in keys:
        if key in raw:
            value = raw.get(key)
            if value not in (None, "", [], {}):
                return value, key
    return None, None


def display_value(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return norm_space(value)[:600]
    if isinstance(value, (int, float, bool)):
        return str(value)
    if isinstance(value, list):
        return "; ".join(display_value(v) for v in value if display_value(v))[:600]
    if isinstance(value, dict):
        try:
            return json.dumps(value, ensure_ascii=False, sort_keys=True)[:600]
        except (TypeError, ValueError):
            return norm_space(value)[:600]
    return norm_space(value)[:600]


def parse_year(value):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        year = int(value)
        return year if 1800 <= year <= 2100 else None
    match = re.search(r"\b(18\d{2}|19\d{2}|20\d{2}|21\d{2})\b", str(value))
    return int(match.group(1)) if match else None


def norm_doi(value) -> str:
    text = norm_space(value).lower()
    text = re.sub(r"^(https?://(dx\.)?doi\.org/|doi\s*:\s*)", "", text)
    text = unquote(text)
    return text.strip().rstrip(".,;)")


def norm_arxiv(value) -> str:
    text = norm_space(value).lower()
    text = re.sub(r"^arxiv\s*:\s*", "", text)
    text = re.sub(r"v\d+$", "", text)
    return text.strip()


def norm_pmid(value) -> str:
    if isinstance(value, (int, float)):
        return str(int(value))
    match = re.search(r"\d{4,}", norm_space(value))
    return match.group(0) if match else ""


def norm_title(value) -> str:
    text = unicodedata.normalize("NFKC", norm_space(value)).lower()
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"\b(arxiv|biorxiv|medrxiv|chemrxiv|ssrn|preprint|preprints?)\b", " ", text)
    text = re.sub(r"(\u9884\u5370\u672c|\u9884\u5370|\u624b\u7a3f|\u6b63\u5f0f\u7248)", " ", text)
    text = re.sub(r"\bv\d+(?:\.\d+)?\b", " ", text)
    text = re.sub(r"[^\w\u4e00-\u9fff]+", " ", text, flags=re.UNICODE)
    return re.sub(r"\s+", " ", text).strip()


def parse_authors(value):
    if not value:
        return []
    if isinstance(value, str):
        text = norm_space(value)
        if ";" in text:
            parts = text.split(";")
        elif " and " in text.lower():
            parts = re.split(r"\s+and\s+", text, flags=re.I)
        else:
            parts = [text]
        return [norm_space(p) for p in parts if norm_space(p)]
    if isinstance(value, dict):
        name = norm_space(pick(value, ("name", "display_name", "full_name"))[0])
        if name:
            return [name]
        given = norm_space(pick(value, ("given", "first", "given_name"))[0])
        family = norm_space(pick(value, ("family", "last", "family_name", "surname"))[0])
        return [norm_space(f"{given} {family}")] if (given or family) else []
    if isinstance(value, list):
        out = []
        for item in value:
            out.extend(parse_authors(item))
        return unique_keep_order([a for a in out if a])
    return []


def last_names(authors) -> set:
    out = set()
    for name in authors or []:
        text = norm_space(name)
        if not text:
            continue
        if "," in text:
            part = text.split(",")[0]
        else:
            parts = text.split()
            part = parts[-1] if len(parts) > 1 else parts[0]
        key = norm_title(part)
        if key:
            out.add(key)
    return out


def first_author_key(authors) -> str:
    if not authors:
        return ""
    names = sorted(last_names([authors[0]]))
    return names[0] if names else ""


def norm_type(raw) -> str:
    text = norm_space(raw).lower()
    if not text:
        return "unknown"
    mapping = (
        (("randomized", "randomised", "rct", "clinical trial"), "rct"),
        (("systematic review", "meta-analysis", "meta analysis"), "systematic_review"),
        (("review",), "review"),
        (("preprint", "posted-content", "working paper"), "preprint"),
        (("editorial", "comment", "letter", "erratum", "retraction"), "editorial"),
        (("conference", "proceedings", "poster"), "conference_paper"),
        (("dataset", "data set"), "dataset"),
        (("thesis", "dissertation"), "thesis"),
        (("book chapter", "chapter"), "book_chapter"),
        (("book",), "book"),
        (("journal-article", "journal article", "article", "original", "research"), "journal_article"),
    )
    for cues, label in mapping:
        if any(cue in text for cue in cues):
            return label
    return "other"


def norm_status(raw_status, has_records: bool, error: str = "") -> str:
    text = norm_space(raw_status).lower().replace(" ", "_").replace("-", "_")
    if text in STATUS_MAP:
        return STATUS_MAP[text]
    if error:
        low = error.lower()
        if "timeout" in low or "timed out" in low:
            return "timeout"
        if "rate" in low and "limit" in low:
            return "rate_limited"
        if "401" in low or "403" in low or "permission" in low or "auth" in low:
            return "permission_denied"
        return "error"
    return "ok" if has_records else "empty"


def token_set(text: str) -> set:
    return set(TOKEN_RE.findall(norm_title(text)))


def title_similarity(a: str, b: str) -> float:
    a, b = norm_title(a), norm_title(b)
    if not a or not b:
        return 0.0
    seq = difflib.SequenceMatcher(None, a, b).ratio()
    ta, tb = token_set(a), token_set(b)
    jac = len(ta & tb) / len(ta | tb) if (ta | tb) else 0.0
    return round(max(seq, jac), 4)


def safe_name(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", norm_space(text).lower())


# ---------------------------------------------------------------------------
# Case adapter: locate database response blocks
# ---------------------------------------------------------------------------

def looks_like_records(value) -> bool:
    if not isinstance(value, list) or not value:
        return False
    dicts = [x for x in value if isinstance(x, dict)]
    if len(dicts) < max(1, int(0.6 * len(value))):
        return False
    return any(any(k in d for k in TITLE_KEYS + DOI_KEYS + PMID_KEYS) for d in dicts)


def dict_of_records(value) -> bool:
    if not isinstance(value, dict) or not value:
        return False
    vals = list(value.values())
    return all(isinstance(v, dict) for v in vals) and any(
        any(k in v for k in TITLE_KEYS + DOI_KEYS) for v in vals
    )


def block_from(item, default_name: str):
    """Return {'meta':..., 'records':[...]} or None."""
    if isinstance(item, list):
        if looks_like_records(item):
            return {"meta": {}, "records": [dict(x) for x in item if isinstance(x, dict)]}
        return None
    if not isinstance(item, dict):
        return None

    for key in RECORD_LIST_KEYS:
        value = item.get(key)
        if looks_like_records(value):
            meta = {k: v for k, v in item.items() if k != key}
            return {"meta": meta, "records": [dict(x) for x in value if isinstance(x, dict)]}
        if dict_of_records(value):
            meta = {k: v for k, v in item.items() if k != key}
            records = []
            for map_id, rec in value.items():
                out = dict(rec)
                out.setdefault("_map_id", str(map_id))
                records.append(out)
            return {"meta": meta, "records": records}
        if isinstance(value, list) and not value and any(nk in item for nk in NAME_KEYS + STATUS_KEYS):
            meta = {k: v for k, v in item.items() if k != key}
            return {"meta": meta, "records": []}
        if isinstance(value, dict):
            nested = block_from(value, default_name)
            if nested:
                meta = {k: v for k, v in item.items() if k != key}
                meta.update(nested["meta"])
                return {"meta": meta, "records": nested["records"]}

    if any(k in item for k in TITLE_KEYS + DOI_KEYS):
        return {"meta": {}, "records": [dict(item)]}

    if dict_of_records(item):
        records = []
        for map_id, rec in item.items():
            out = dict(rec)
            out.setdefault("_map_id", str(map_id))
            records.append(out)
        return {"meta": {}, "records": records}
    return None


def parse_container(value):
    blocks = []
    if isinstance(value, dict):
        single = block_from(value, "input")
        if single and any(k in value for k in NAME_KEYS + STATUS_KEYS):
            blocks.append(single)
        elif single and len(single["records"]) > 1:
            blocks.append(single)
        else:
            for name, item in value.items():
                parsed = block_from(item, str(name))
                if parsed:
                    parsed["meta"].setdefault("_container_name", str(name))
                    blocks.append(parsed)
    elif isinstance(value, list):
        if looks_like_records(value):
            return group_flat([dict(x) for x in value if isinstance(x, dict)])
        for i, item in enumerate(value):
            parsed = block_from(item, f"source-{i + 1}")
            if parsed:
                blocks.append(parsed)
    return blocks


def block_name(meta: dict, default: str) -> str:
    name, _ = pick(meta, NAME_KEYS)
    if name:
        return norm_space(name)
    if meta.get("_container_name"):
        return norm_space(meta["_container_name"])
    return default


def collect_record_dicts(obj, path=(), seen=None, out=None):
    """Fallback: collect record-like dicts anywhere in the case."""
    if seen is None:
        seen = set()
    if out is None:
        out = []
    if isinstance(obj, dict):
        if any(k in obj for k in TITLE_KEYS + DOI_KEYS) and any(k in obj for k in ID_KEYS + TITLE_KEYS):
            out.append(obj)
            return out
        for key, value in obj.items():
            if key in ("output_contract", "queries", "query_log"):
                continue
            collect_record_dicts(value, path + (str(key),), seen, out)
    elif isinstance(obj, list):
        marker = id(obj)
        if marker in seen:
            return out
        seen.add(marker)
        if looks_like_records(obj):
            out.extend([x for x in obj if isinstance(x, dict)])
        else:
            for i, value in enumerate(obj):
                collect_record_dicts(value, path + (str(i),), seen, out)
    return out


def group_flat(records):
    groups = {}
    for i, raw in enumerate(records):
        source, _ = pick(raw, SOURCE_KEYS)
        name = norm_space(source) or "unspecified"
        groups.setdefault(name, []).append(raw)
    blocks = []
    for name, recs in groups.items():
        query, _ = pick(recs[0], QUERY_KEYS) if recs else (None, None)
        blocks.append({"meta": {"source": name, **({"query": query} if query else {})}, "records": recs})
    return blocks


def extract_blocks(case):
    if isinstance(case, list):
        return group_flat([dict(x) for x in case if isinstance(x, dict)])
    if not isinstance(case, dict):
        return []
    for key in CONTAINER_KEYS:
        value = case.get(key)
        if value in (None, "", [], {}):
            continue
        blocks = parse_container(value)
        if blocks:
            return blocks
    single = block_from(case, "input")
    if single and len(single["records"]) > 1:
        if any(pick(r, SOURCE_KEYS)[0] for r in single["records"]):
            return group_flat(single["records"])
        return [single]
    flat = collect_record_dicts(case)
    if flat:
        return group_flat(flat)
    return []


def normalize_block(block) -> dict:
    meta = block.get("meta") or {}
    name = block_name(meta, "unspecified")
    status_raw, _ = pick(meta, STATUS_KEYS)
    error = norm_space(pick(meta, ("error", "error_message", "message", "detail"))[0])
    ok_flag = meta.get("ok")
    if ok_flag is False and not error:
        error = "source reported ok=false"
        status_raw = status_raw or "error"
    records = [dict(r) for r in block.get("records", []) if isinstance(r, dict)]
    if not status_raw and isinstance(meta.get("success"), bool):
        status_raw = "ok" if meta["success"] else "error"
    status = norm_status(status_raw, bool(records), error)
    query, _ = pick(meta, ("query", "query_text", "search_query", "q"))
    query_id, _ = pick(meta, ("query_id", "request_id", "search_id"))
    request, _ = pick(meta, ("request", "request_id", "endpoint", "url"))
    return {
        "source_db": name,
        "source_key": safe_name(name),
        "status": status,
        "status_raw": norm_space(status_raw),
        "error": error,
        "records": records,
        "query": norm_space(query),
        "query_id": norm_space(query_id),
        "request": norm_space(request),
        "meta": {k: v for k, v in meta.items() if k not in RECORD_LIST_KEYS},
    }


# ---------------------------------------------------------------------------
# Record normalisation with field provenance
# ---------------------------------------------------------------------------

def normalize_record(raw: dict, source_db: str, block: dict, index: int) -> dict:
    request = norm_space(pick(raw, REQUEST_KEYS)[0]) or block.get("request") or block.get("query_id") or ""
    query = norm_space(pick(raw, ("query", "query_text", "search_query"))[0]) or block.get("query", "")

    rec = {
        "id": "",
        "raw_index": index,
        "source_db": source_db,
        "source_key": safe_name(source_db),
        "request": request,
        "query": query,
        "provenance": {},
        "field_present": {},
    }

    def add(field, value, raw_value, key):
        if value in (None, "", [], {}) or not key:
            return
        rec["field_present"][field] = True
        rec["provenance"].setdefault(field, []).append({
            "field": field,
            "source_db": source_db,
            "source_field": key,
            "raw_value": display_value(raw_value),
            "normalized_value": value,
            "request": request,
            "query": query,
            "record_id": rec["id"],
        })

    ids = raw.get("ids") or raw.get("identifiers") or raw.get("external_ids") or raw.get("externalIds")
    if not isinstance(ids, dict):
        ids = {}

    def pick_with_ids(keys, id_keys):
        value, key = pick(raw, keys)
        if value not in (None, "", [], {}):
            return value, key
        value, key = pick(ids, id_keys)
        return value, (f"ids.{key}" if key else None)

    title, title_key = pick(raw, TITLE_KEYS)
    add("title", strip_html(norm_space(title)), title, title_key)

    abstract, abstract_key = pick(raw, ABSTRACT_KEYS)
    add("abstract", strip_html(norm_space(abstract)), abstract, abstract_key)

    authors_raw, authors_key = pick(raw, AUTHOR_KEYS)
    authors = parse_authors(authors_raw)
    add("authors", authors, authors_raw, authors_key)

    year_raw, year_key = pick(raw, YEAR_KEYS)
    year = parse_year(year_raw)
    add("year", year, year_raw, year_key)

    doi_raw, doi_key = pick_with_ids(DOI_KEYS, ("doi", "DOI"))
    doi = norm_doi(doi_raw)
    add("doi", doi, doi_raw, doi_key)

    pmid_raw, pmid_key = pick_with_ids(PMID_KEYS, ("pmid", "pubmed", "PMID"))
    pmid = norm_pmid(pmid_raw)
    add("pmid", pmid, pmid_raw, pmid_key)

    arxiv_raw, arxiv_key = pick_with_ids(ARXIV_KEYS, ("arxiv", "arxiv_id", "ArXiv"))
    arxiv = norm_arxiv(arxiv_raw)
    add("arxiv_id", arxiv, arxiv_raw, arxiv_key)

    venue, venue_key = pick(raw, VENUE_KEYS)
    add("venue", norm_space(venue), venue, venue_key)

    ptype, ptype_key = pick(raw, TYPE_KEYS)
    add("publication_type", norm_type(ptype), ptype, ptype_key)

    url, url_key = pick(raw, URL_KEYS)
    add("url", norm_space(url), url, url_key)

    raw_id, id_key = pick(raw, ID_KEYS)
    record_id = norm_space(raw_id)
    if not record_id:
        seed = norm_title(title) if title else display_value(raw)[:120]
        record_id = f"{rec['source_key'] or 'rec'}-{index + 1:04d}"
        if seed:
            record_id += "-" + hashlib.sha1(seed.encode("utf-8")).hexdigest()[:6]
    rec["id"] = record_id
    rec["input_id"] = record_id
    # Back-fill record_id into provenance entries created before the id existed.
    for entries in rec["provenance"].values():
        for entry in entries:
            entry["record_id"] = record_id

    rec["title"] = next((e["normalized_value"] for e in rec["provenance"].get("title", [])), "")
    rec["title_key"] = norm_title(rec["title"])
    rec["authors"] = authors
    rec["year"] = year
    rec["doi"] = doi
    rec["pmid"] = pmid
    rec["arxiv_id"] = arxiv
    rec["venue"] = norm_space(venue)
    rec["abstract"] = strip_html(norm_space(abstract))
    rec["publication_type"] = norm_type(ptype)
    rec["url"] = norm_space(url)
    rec["completeness"] = round(sum(bool(rec.get(f)) for f in FIELDS) / float(len(FIELDS)), 4)
    return rec


def unique_ids(records):
    seen = {}
    for rec in records:
        rid = rec["id"]
        if rid in seen:
            seen[rid] += 1
            rec["input_id"] = rid
            rec["id"] = f"{rid}#{seen[rid]}"
            for entries in rec["provenance"].values():
                for entry in entries:
                    entry["record_id"] = rec["id"]
        else:
            seen[rid] = 0
            rec["input_id"] = rid


# ---------------------------------------------------------------------------
# Deduplication
# ---------------------------------------------------------------------------

class UnionFind:
    def __init__(self, n: int):
        self.parent = list(range(n))
        self.rank = [0] * n

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        if self.rank[ra] < self.rank[rb]:
            ra, rb = rb, ra
        self.parent[rb] = ra
        if self.rank[ra] == self.rank[rb]:
            self.rank[ra] += 1


def pair_signals(a: dict, b: dict) -> dict:
    ta, tb = a.get("title_key", ""), b.get("title_key", "")
    sim = title_similarity(ta, tb)
    fa, fb = first_author_key(a.get("authors")), first_author_key(b.get("authors"))
    la, lb = last_names(a.get("authors")), last_names(b.get("authors"))
    author_overlap = (len(la & lb) / len(la | lb)) if (la | lb) else None
    ya, yb = a.get("year"), b.get("year")
    year_delta = abs(ya - yb) if (ya and yb) else None
    return {
        "title_similarity": sim,
        "first_author_equal": bool(fa and fb and fa == fb),
        "author_overlap": None if author_overlap is None else round(author_overlap, 4),
        "year_delta": year_delta,
        "same_year": bool(ya and yb and ya == yb),
        "doi_equal": bool(a.get("doi") and a.get("doi") == b.get("doi")),
    }


def pair_decision(a: dict, b: dict) -> dict:
    s = pair_signals(a, b)
    sim = s["title_similarity"]
    reasons = []
    merge = False
    rule = ""
    confidence = 0.0
    needs_review = False

    if s["doi_equal"]:
        merge, rule, confidence = True, "exact_doi", 0.995
        reasons.append("identical normalised DOI")
    elif a.get("pmid") and a.get("pmid") == b.get("pmid"):
        merge, rule, confidence = True, "exact_pmid", 0.99
        reasons.append("identical PMID")
    elif a.get("arxiv_id") and a.get("arxiv_id") == b.get("arxiv_id"):
        merge, rule, confidence = True, "exact_arxiv", 0.99
        reasons.append("identical arXiv id")
    elif not s["title_similarity"]:
        return {"decision": "kept_separate", "rule": "no_title", "signals": s,
                "confidence": 0.0, "rationale": "at least one record has no title", "needs_review": False}
    else:
        if a.get("pmid") and b.get("pmid") and a["pmid"] != b["pmid"]:
            return {"decision": "kept_separate", "rule": "distinct_pmid", "signals": s,
                    "confidence": 0.9, "rationale": "distinct PubMed identifiers", "needs_review": False}
        if sim >= 0.92 and s["first_author_equal"] and (s["year_delta"] is None or s["year_delta"] <= 2):
            merge, rule, confidence = True, "fuzzy_title_author_year", min(0.97, 0.80 + sim * 0.17)
            reasons.append(f"title similarity {sim:.3f}, same first author, year delta {s['year_delta']}")
        elif sim >= 0.97 and (s["first_author_equal"] or (s["author_overlap"] or 0) >= 0.34):
            merge, rule, confidence = True, "fuzzy_title_author", min(0.95, 0.78 + sim * 0.16)
            reasons.append(f"near-identical title ({sim:.3f}) with author overlap")
        elif sim >= 0.995 and s["same_year"] and (not a.get("authors") or not b.get("authors")):
            merge, rule, confidence, needs_review = True, "fuzzy_title_year_missing_author", 0.70, True
            reasons.append("identical title and year, author list missing on one side; flagged for review")
        elif sim >= 0.80:
            reasons.append(f"title similarity {sim:.3f} below merge threshold or author/year mismatch")

    if merge:
        return {
            "decision": "merged", "rule": rule, "signals": s,
            "confidence": round(confidence, 4), "rationale": "; ".join(reasons),
            "needs_review": needs_review,
        }
    return {
        "decision": "kept_separate", "rule": "fuzzy_below_threshold", "signals": s,
        "confidence": round(max(0.0, 1.0 - sim), 4),
        "rationale": "; ".join(reasons) or "different title/author/year profile",
        "needs_review": sim >= 0.90,
    }


def deduplicate(records):
    uf = UnionFind(len(records))
    exact_map = {}
    decisions = []

    for i, rec in enumerate(records):
        for kind, value in (("doi", rec.get("doi")), ("pmid", rec.get("pmid")), ("arxiv", rec.get("arxiv_id"))):
            if not value:
                continue
            key = (kind, value)
            if key in exact_map:
                j = exact_map[key]
                if uf.find(i) != uf.find(j):
                    uf.union(i, j)
                    decisions.append({"left": records[j]["id"], "right": records[i]["id"],
                                      **pair_decision(records[j], records[i])})
            else:
                exact_map[key] = i

    near_misses = []
    for i in range(len(records)):
        for j in range(i + 1, len(records)):
            if uf.find(i) == uf.find(j):
                continue
            if not records[i].get("title_key") or not records[j].get("title_key"):
                continue
            decision = pair_decision(records[i], records[j])
            if decision["decision"] == "merged":
                uf.union(i, j)
                decisions.append({"left": records[i]["id"], "right": records[j]["id"], **decision})
            elif decision["signals"]["title_similarity"] >= 0.80:
                near_misses.append({"left": records[i]["id"], "right": records[j]["id"], **decision})

    groups = {}
    for i in range(len(records)):
        groups.setdefault(uf.find(i), []).append(i)
    ordered = sorted(groups.values(), key=lambda idxs: min(records[i]["raw_index"] for i in idxs))

    out_groups = []
    for n, idxs in enumerate(ordered, start=1):
        members = [records[i] for i in idxs]
        members_sorted = sorted(members, key=lambda r: r["raw_index"])
        out_groups.append({"group_id": f"W{n:04d}", "members": members_sorted, "pair_decisions": [
            d for d in decisions
            if d["left"] in {m["id"] for m in members} and d["right"] in {m["id"] for m in members}
        ]})
    return out_groups, decisions, sorted(near_misses, key=lambda d: (-d["signals"]["title_similarity"], d["left"], d["right"]))


# ---------------------------------------------------------------------------
# Merge and conflict resolution
# ---------------------------------------------------------------------------

def priority_map(case) -> tuple:
    global_priority = DEFAULT_PRIORITY
    field_priority = dict(FIELD_PRIORITY)
    if isinstance(case, dict):
        candidate = case.get("source_priority") or case.get("database_priority")
        if isinstance(candidate, list) and candidate:
            global_priority = [safe_name(str(x)) for x in candidate if str(x).strip()]
        candidate = case.get("field_priority")
        if isinstance(candidate, dict):
            for field, values in candidate.items():
                if isinstance(values, list) and values:
                    field_priority[field] = [safe_name(str(x)) for x in values if str(x).strip()]
    return [safe_name(x) for x in global_priority], field_priority


def priority_rank(source_key: str, field: str, global_priority, field_priority) -> int:
    chain = field_priority.get(field) or global_priority
    for i, name in enumerate(chain):
        if name and (name in source_key or source_key in name):
            return i
    for i, name in enumerate(global_priority):
        if name and (name in source_key or source_key in name):
            return len(chain) + i
    return len(chain) + len(global_priority) + 1


def entries_for(members, field):
    out = []
    for rec in members:
        for entry in rec["provenance"].get(field, []):
            out.append(entry)
    return out


def distinct_norm(entries):
    values = []
    for e in entries:
        value = e.get("normalized_value")
        if value in (None, "", [], {}):
            continue
        if isinstance(value, list):
            key = tuple(value)
        else:
            key = value
        values.append(key)
    return unique_keep_order(values)


def pick_entry(entries, score_fn):
    best = None
    for order, entry in enumerate(entries):
        score = score_fn(entry, order)
        if best is None or score > best[0]:
            best = (score, entry)
    return best[1] if best else None


def merge_group(group, case, global_priority, field_priority):
    members = group["members"]
    provenance = {}
    conflicts = []
    merged = {"work_id": group["group_id"]}

    for field in FIELDS:
        entries = entries_for(members, field)
        provenance[field] = entries

    def rank(entry):
        return priority_rank(safe_name(entry["source_db"]), entry["field"], global_priority, field_priority)

    # title: longest cleaned title, penalise all-caps and markup debris
    title_entries = [e for e in provenance["title"] if e.get("normalized_value")]
    if title_entries:
        def title_score(e, order):
            text = e["normalized_value"]
            bad = 1 if (text.isupper() and len(text) > 20) else 0
            return (1 - bad, min(len(norm_title(text)), 400), -rank(e), -order)
        chosen = pick_entry(title_entries, title_score)
        merged["title"] = chosen["normalized_value"]
    else:
        merged["title"] = ""

    # abstract: longest
    abstract_entries = [e for e in provenance["abstract"] if e.get("normalized_value")]
    if abstract_entries:
        merged["abstract"] = pick_entry(
            abstract_entries,
            lambda e, o: (len(e["normalized_value"]), -rank(e), -o),
        )["normalized_value"]
    else:
        merged["abstract"] = ""

    # authors: most complete list
    author_entries = [e for e in provenance["authors"] if e.get("normalized_value")]
    if author_entries:
        merged["authors"] = pick_entry(
            author_entries,
            lambda e, o: (len(e["normalized_value"]), -rank(e), -o),
        )["normalized_value"]
    else:
        merged["authors"] = []

    # year: majority, then source priority
    year_entries = [e for e in provenance["year"] if e.get("normalized_value") is not None]
    if year_entries:
        counts = {}
        for e in year_entries:
            counts[e["normalized_value"]] = counts.get(e["normalized_value"], 0) + 1
        merged["year"] = pick_entry(
            year_entries,
            lambda e, o: (counts[e["normalized_value"]], -rank(e), -o),
        )["normalized_value"]
    else:
        merged["year"] = None

    # DOI: valid format first, then published (non-preprint), then priority
    doi_entries = [e for e in provenance["doi"] if e.get("normalized_value")]
    if doi_entries:
        def doi_score(e, o):
            value = e["normalized_value"]
            valid = 1 if DOI_RE.match(value) else 0
            rec = next((m for m in members if m["id"] == e["record_id"]), None)
            published = 1 if rec and rec.get("publication_type") != "preprint" else 0
            return (valid, published, -rank(e), -o)
        merged["doi"] = pick_entry(doi_entries, doi_score)["normalized_value"]
    else:
        merged["doi"] = ""

    for field in ("pmid", "arxiv_id"):
        entries = [e for e in provenance[field] if e.get("normalized_value")]
        merged[field] = pick_entry(entries, lambda e, o: (-rank(e), -o))["normalized_value"] if entries else ""

    # venue: priority, prefer non-preprint venue when the group has both
    venue_entries = [e for e in provenance["venue"] if e.get("normalized_value")]
    if venue_entries:
        def venue_score(e, o):
            rec = next((m for m in members if m["id"] == e["record_id"]), None)
            preprint = 1 if rec and rec.get("publication_type") == "preprint" else 0
            return (1 - preprint, -rank(e), -o)
        merged["venue"] = pick_entry(venue_entries, venue_score)["normalized_value"]
    else:
        merged["venue"] = ""

    # type: published beats preprint when both exist
    type_entries = [e for e in provenance["publication_type"] if e.get("normalized_value") and e["normalized_value"] != "unknown"]
    if type_entries:
        def type_score(e, o):
            value = e["normalized_value"]
            pref = 0 if value == "preprint" else 1
            return (pref, -rank(e), -o)
        merged["publication_type"] = pick_entry(type_entries, type_score)["normalized_value"]
    else:
        merged["publication_type"] = "unknown"

    url_entries = [e for e in provenance["url"] if e.get("normalized_value")]
    merged["url"] = pick_entry(url_entries, lambda e, o: (-rank(e), -o))["normalized_value"] if url_entries else ""

    # Field status and conflicts
    field_status = {}
    for field in FIELDS:
        entries = provenance[field]
        if not entries:
            field_status[field] = "missing"
            continue
        values = distinct_norm(entries)
        if field in ("title", "venue", "publication_type"):
            normed = {norm_title(v) if field == "title" else norm_title(str(v)) for v in values}
            is_conflict = len(normed) > 1
        elif field == "abstract":
            is_conflict = False
        elif field == "authors":
            is_conflict = False
            if len(values) > 1:
                sets = [last_names(v) for v in values if isinstance(v, list)]
                for i in range(len(sets)):
                    for j in range(i + 1, len(sets)):
                        union = sets[i] | sets[j]
                        if union and len(sets[i] & sets[j]) / len(union) < 0.5:
                            is_conflict = True
        else:
            is_conflict = len(values) > 1
        if is_conflict:
            field_status[field] = "conflict"
            conflicts.append({
                "work_id": group["group_id"],
                "field": field,
                "values": [
                    {"value": e["normalized_value"], "source_db": e["source_db"],
                     "record_id": e["record_id"], "raw_value": e["raw_value"]}
                    for e in entries
                ],
                "selected": merged.get(field),
                "selected_source": next(
                    (e["source_db"] for e in entries if e["normalized_value"] == merged.get(field)), ""
                ),
                "resolution": "explicit field priority + validity/majority rule",
                "severity": "high" if field in ("doi", "year", "pmid", "arxiv_id") else "medium",
                "needs_review": field in ("doi", "year", "pmid", "arxiv_id"),
            })
        else:
            field_status[field] = "present"

    merged.update({
        "authors": merged["authors"],
        "record_ids": [m["id"] for m in members],
        "source_dbs": sorted({m["source_db"] for m in members}, key=lambda x: (safe_name(x), x)),
        "field_provenance": provenance,
        "field_status": field_status,
        "conflicts": conflicts,
        "completeness": round(sum(bool(merged.get(f)) for f in FIELDS) / float(len(FIELDS)), 4),
        "preprint_and_published": bool(
            {"preprint"} & {m.get("publication_type") for m in members}
            and ({"journal_article", "review", "systematic_review", "rct"} & {m.get("publication_type") for m in members})
        ),
        "needs_review": any(c["needs_review"] for c in conflicts),
    })
    for entry_list in merged["field_provenance"].values():
        for entry in entry_list:
            entry["selected"] = bool(entry["normalized_value"] == merged.get(entry["field"]))
    return merged


# ---------------------------------------------------------------------------
# Coverage and source status
# ---------------------------------------------------------------------------

def build_coverage(blocks, records, works, global_priority, field_priority):
    by_source = {}
    for block in blocks:
        by_source.setdefault(block["source_db"], {"block": block, "records": []})
    for rec in records:
        by_source.setdefault(rec["source_db"], {"block": None, "records": []})["records"].append(rec)

    work_by_record = {}
    for work in works:
        for rid in work["record_ids"]:
            work_by_record[rid] = work

    source_rows = []
    for name in sorted(by_source, key=lambda x: (priority_rank(safe_name(x), "title", global_priority, field_priority), x)):
        entry = by_source[name]
        recs = entry["records"]
        block = entry["block"] or {}
        unique_works = sorted({
            work_by_record[r["id"]]["work_id"]
            for r in recs if r["id"] in work_by_record
            and len(work_by_record[r["id"]]["source_dbs"]) == 1
        })
        present = {field: sum(1 for r in recs if r.get(field) not in (None, "", [], {})) for field in FIELDS}
        row = {
            "source_db": name,
            "status": block.get("status", "ok" if recs else "empty"),
            "status_raw": block.get("status_raw", ""),
            "error": block.get("error", ""),
            "query": block.get("query", ""),
            "query_id": block.get("query_id", ""),
            "records_returned": len(recs),
            "fields_present": present,
            "fields_missing": {f: len(recs) - present[f] for f in FIELDS},
            "unique_works_only_here": unique_works,
            "unique_work_count": len(unique_works),
        }
        source_rows.append(row)

    active = [r for r in source_rows if r["status"] in OK_STATUSES]
    by_field = {}
    for field in FIELDS:
        present_sources = [r["source_db"] for r in source_rows if r["fields_present"].get(field, 0) > 0]
        missing_sources = [r["source_db"] for r in source_rows if r["fields_present"].get(field, 0) == 0]
        by_field[field] = {
            "sources_with_field": present_sources,
            "sources_without_field": missing_sources,
            "coverage_ratio_all_sources": round(len(present_sources) / len(source_rows), 4) if source_rows else None,
            "coverage_ratio_active_sources": round(
                len([s for s in present_sources if s in {r["source_db"] for r in active}]) / len(active), 4
            ) if active else None,
        }

    failed = [r for r in source_rows if r["status"] not in OK_STATUSES]
    return {
        "sources": source_rows,
        "by_field": by_field,
        "active_sources": [r["source_db"] for r in active],
        "failed_sources": [{"source_db": r["source_db"], "status": r["status"], "error": r["error"]} for r in failed],
        "single_source_works": sorted({
            w["work_id"] for w in works if len(w["source_dbs"]) == 1
        }),
    }


def build_queries(case, blocks):
    out = []
    raw_queries = []
    if isinstance(case, dict):
        for key in ("queries", "search_queries", "query_log", "query_inputs"):
            if isinstance(case.get(key), list):
                raw_queries.extend(case[key])
    for block in blocks:
        if block.get("query") or block.get("query_id"):
            raw_queries.append({"query_id": block.get("query_id"), "query": block.get("query"),
                                "source_db": block.get("source_db")})
    for i, raw in enumerate(raw_queries):
        if not isinstance(raw, dict):
            if isinstance(raw, str):
                raw = {"query": raw}
            else:
                continue
        qid = norm_space(pick(raw, ("query_id", "id", "request_id"))[0]) or f"q{i + 1}"
        text = norm_space(pick(raw, ("query", "query_text", "search_query", "q", "text"))[0])
        if not text and not raw.get("query_id"):
            continue
        out.append({
            "query_id": qid,
            "query": text,
            "source_db": norm_space(pick(raw, SOURCE_KEYS)[0]),
            "filters": raw.get("filters") or raw.get("date_range") or raw.get("field"),
            "raw": raw,
        })
    return sorted(unique_keep_order(out), key=lambda q: (q["query_id"], q["query"]))


# ---------------------------------------------------------------------------
# Contract adapter
# ---------------------------------------------------------------------------

ALIAS_PATTERNS = [
    (r"case(_id)?$", "case_id"),
    (r"status|state$", "status"),
    (r"merged|combined|unified|federated", "merged_records"),
    (r"dedup|duplicat|cluster", "duplicates"),
    (r"provenance|trace|lineage|field_source", "field_provenance"),
    (r"coverage|matrix|gap", "coverage_matrix"),
    (r"source|database|provider", "sources"),
    (r"conflict|disagree", "conflicts"),
    (r"missing|absent", "missing"),
    (r"evidence|reason|justif", "evidence"),
    (r"uncertain|caveat|limitation", "uncertainty"),
    (r"count|stat", "counts"),
    (r"quer|request", "queries"),
    (r"note|summary|comment", "summary"),
]


def apply_contract(contract, result):
    if contract is None:
        return None, {"present": False, "filled": {}, "unmapped": []}
    if not isinstance(contract, dict):
        return contract, {"present": True, "filled": {}, "unmapped": [], "note": "non-object contract echoed"}
    filled, unmapped = {}, []
    keys = [k for k in contract.keys() if k not in ("required_fields", "fields", "properties", "required")]
    for container in ("required_fields", "fields", "properties", "required"):
        value = contract.get(container)
        if isinstance(value, list):
            keys.extend([x for x in value if isinstance(x, str)])
        elif isinstance(value, dict):
            keys.extend([x for x in value.keys() if isinstance(x, str)])
    for key in unique_keep_order(keys):
        if key in result:
            filled[key] = key
            continue
        low = key.lower()
        target = None
        for pattern, candidate in ALIAS_PATTERNS:
            if re.search(pattern, low):
                target = candidate
                break
        if target and target in result:
            result[key] = result[target]
            filled[key] = target
        else:
            result[key] = None
            unmapped.append(key)
    return contract, {"present": True, "filled": filled, "unmapped": unmapped}


# ---------------------------------------------------------------------------
# Self-check
# ---------------------------------------------------------------------------

def self_check(result, records, blocks):
    errors, warnings = [], []
    if result.get("status") not in ("ok", "partial", "empty", "error"):
        errors.append("invalid status")
    work_ids = set()
    seen_records = []
    for work in result.get("merged_records", []):
        work_ids.add(work["work_id"])
        seen_records.extend(work["record_ids"])
        for field, entries in (work.get("field_provenance") or {}).items():
            for entry in entries:
                if not entry.get("source_db") or not entry.get("source_field"):
                    errors.append(f"{work['work_id']}: provenance entry without source")
    if len(seen_records) != len(set(seen_records)):
        errors.append("a record appears in more than one merged work")
    if set(seen_records) != {r["id"] for r in records}:
        errors.append("merged works do not cover every input record exactly once")
    if result["counts"].get("unique_works") != len(work_ids):
        errors.append("counts.unique_works mismatch")
    if result["counts"].get("input_records") != len(records):
        errors.append("counts.input_records mismatch")
    source_names = {b["source_db"] for b in blocks}
    reported = {s["source_db"] for s in result.get("source_status", [])}
    if source_names - reported:
        errors.append(f"source status missing for {sorted(source_names - reported)}")
    for work in result.get("merged_records", []):
        for field in ("title", "doi"):
            value = work.get(field)
            if value:
                raw_values = [e.get("raw_value", "") for e in work["field_provenance"].get(field, [])]
                if not any(value.lower() in rv.lower() or rv.lower() in value.lower() for rv in raw_values):
                    errors.append(f"{work['work_id']}: {field} not traceable to a raw value")
    return {"ok": not errors, "errors": errors, "warnings": warnings, "checked_at": now_iso()}


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------

def run(case_path: Path, task_path: Path, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    task_text = read_text(task_path) if task_path.exists() else ""
    case = {}
    case_exists = case_path.exists()
    case_error = ""
    if case_exists:
        try:
            case = load_json(case_path)
        except Exception as exc:  # noqa: BLE001 - report any parse failure honestly
            case_error = f"case.json could not be parsed: {exc}"
            case = {}
    else:
        case_error = f"case.json not found: {case_path}"

    case_id = "unknown-case"
    if isinstance(case, dict):
        case_id = norm_space(pick(case, ("case_id", "caseId", "id", "name"))[0]) or "unknown-case"

    blocks = [] if case_error else [normalize_block(b) for b in extract_blocks(case)]
    records = []
    for block in blocks:
        for raw in block["records"]:
            records.append(normalize_record(raw, block["source_db"], block, len(records)))
    unique_ids(records)
    global_priority, field_priority = priority_map(case if isinstance(case, dict) else {})

    groups, decisions, near_misses = deduplicate(records)
    works = [merge_group(g, case, global_priority, field_priority) for g in groups]

    coverage = build_coverage(blocks, records, works, global_priority, field_priority)
    queries = build_queries(case if isinstance(case, dict) else {}, blocks)
    all_conflicts = [c for w in works for c in w.get("conflicts", [])]
    missing_fields = {}
    for w in works:
        for field in FIELDS:
            if not w.get(field):
                missing_fields[field] = missing_fields.get(field, 0) + 1

    source_status = coverage["sources"]
    failed = coverage["failed_sources"]
    if case_error:
        status = "error"
    elif not records:
        status = "error" if blocks and all(s["status"] not in OK_STATUSES for s in source_status) else "empty"
    elif failed or all_conflicts:
        status = "partial"
    else:
        status = "ok"

    evidence = []
    for src in source_status:
        evidence.append({
            "claim": f"source {src['source_db']} returned {src['records_returned']} record(s); status={src['status']}",
            "source": str(case_path),
            "locator": f"databases/{src['source_db']}",
        })
    for work in works:
        evidence.append({
            "claim": f"{work['work_id']} merges {len(work['record_ids'])} record(s) from {', '.join(work['source_dbs'])}",
            "source": str(case_path),
            "locator": "records:" + ",".join(work["record_ids"]),
        })
    for conflict in all_conflicts[:100]:
        evidence.append({
            "claim": f"{conflict['work_id']} field {conflict['field']} has {len(conflict['values'])} distinct values; selected {conflict['selected']}",
            "source": str(case_path),
            "locator": f"{conflict['work_id']}/{conflict['field']}",
        })

    uncertainty = []
    if failed:
        uncertainty.append(
            "Some sources did not return usable results: " +
            "; ".join(f"{f['source_db']}={f['status']}" for f in failed) +
            ". Their silence is not evidence of no matching records."
        )
    if any(w["needs_review"] for w in works):
        uncertainty.append("At least one merged record has a high-severity field conflict and is flagged needs_review.")
    if any(w.get("preprint_and_published") for w in works):
        uncertainty.append("Preprint and published records were merged as one work; the two DOIs are kept in provenance.")
    if not queries:
        uncertainty.append("No query log was supplied; request-level provenance is limited to source blocks.")
    uncertainty.append("Coverage is measured only over the supplied database responses, not over live database indexes.")

    missing = []
    for field, count in sorted(missing_fields.items()):
        missing.append(f"{field}: missing in {count}/{len(works)} merged works")
    for f in failed:
        missing.append(f"source unavailable: {f['source_db']} ({f['status']})")

    counts = {
        "input_records": len(records),
        "unique_works": len(works),
        "duplicate_records_merged": len(records) - len(works),
        "duplicate_groups": sum(1 for g in groups if len(g["members"]) > 1),
        "sources_total": len(source_status),
        "sources_ok": sum(1 for s in source_status if s["status"] in ("ok", "empty")),
        "sources_partial": sum(1 for s in source_status if s["status"] == "partial"),
        "sources_failed": len(failed),
        "works_with_conflicts": sum(1 for w in works if w["conflicts"]),
        "single_source_works": len(coverage["single_source_works"]),
    }

    result = {
        "case_id": case_id,
        "challenge_id": CHALLENGE_ID,
        "skill_version": VERSION,
        "status": status,
        "output_contract": None,
        "research_question": norm_space(pick(case, ("research_question", "question", "topic", "objective"))[0])
        if isinstance(case, dict) else "",
        "summary": "",
        "queries": queries,
        "counts": counts,
        "source_status": source_status,
        "sources": [{
            "path": str(case_path),
            "sha256": file_sha256(case_path),
            "status": "ok" if case_exists and not case_error else "missing",
            "bytes": case_path.stat().st_size if case_path.exists() else 0,
        }],
        "merged_records": works,
        "records": works,
        "dedup_groups": [
            {
                "group_id": g["group_id"],
                "members": [m["id"] for m in g["members"]],
                "canonical_id": g["members"][0]["id"],
                "pair_decisions": g["pair_decisions"],
                "rule": g["pair_decisions"][0]["rule"] if g["pair_decisions"] else "singleton",
                "confidence": max([d["confidence"] for d in g["pair_decisions"]], default=1.0),
            }
            for g in groups
        ],
        "duplicates": [
            {
                "group_id": g["group_id"],
                "canonical_id": g["members"][0]["id"],
                "member_ids": [m["id"] for m in g["members"]],
                "reason": g["pair_decisions"][0]["rationale"] if g["pair_decisions"] else "",
                "rule": g["pair_decisions"][0]["rule"] if g["pair_decisions"] else "",
                "confidence": max([d["confidence"] for d in g["pair_decisions"]], default=1.0),
            }
            for g in groups if len(g["members"]) > 1
        ],
        "dedup_decisions": decisions,
        "near_miss_pairs": near_misses[:50],
        "field_provenance": {w["work_id"]: w["field_provenance"] for w in works},
        "coverage_matrix": coverage,
        "conflicts": all_conflicts,
        "missing": missing,
        "evidence": evidence,
        "uncertainty": uncertainty,
        "task_brief": norm_space(task_text)[:800],
        "task_sha256": file_sha256(task_path) if task_path.exists() else "",
        "parameters": {
            "fields": list(FIELDS),
            "source_priority_default": DEFAULT_PRIORITY,
            "field_priority": field_priority,
            "fuzzy_merge_threshold": 0.92,
            "fuzzy_merge_threshold_author_only": 0.97,
            "year_tolerance": 2,
        },
        "notes": "",
        "change_records": [
            {"at": now_iso(), "action": "run", "version": VERSION,
             "detail": f"read {len(records)} records from {len(blocks)} source block(s)"},
        ],
        "artifacts": [],
        "contract_compliance": {},
        "validation": {},
    }

    if case_error:
        result["uncertainty"].insert(0, case_error)
        result["missing"].insert(0, "case.json")
        result["summary"] = "No result: the input case could not be read."

    # Human-review artifacts
    artifacts = []
    csv_path = out_dir / "merged_records.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["work_id", "title", "year", "doi", "venue", "authors", "source_dbs",
                         "record_ids", "completeness", "conflict_fields"])
        for w in works:
            writer.writerow([
                w["work_id"], w["title"], w["year"] or "", w["doi"], w["venue"],
                "; ".join(w["authors"]), "; ".join(w["source_dbs"]), "; ".join(w["record_ids"]),
                f"{w['completeness']:.2f}",
                "; ".join(sorted({c["field"] for c in w["conflicts"]})),
            ])
    artifacts.append({"path": str(csv_path), "kind": "text/csv", "sha256": file_sha256(csv_path)})

    cov_path = out_dir / "coverage_matrix.csv"
    with cov_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["source_db", "status", "records_returned", "unique_works_only_here", "error"] + list(FIELDS))
        for s in source_status:
            writer.writerow([s["source_db"], s["status"], s["records_returned"], s["unique_work_count"], s["error"]] +
                            [s["fields_present"].get(f, 0) for f in FIELDS])
    artifacts.append({"path": str(cov_path), "kind": "text/csv", "sha256": file_sha256(cov_path)})

    review_path = out_dir / "review.md"
    lines = [
        "# Federated search review",
        "",
        f"Case: `{case_id}`  |  Status: `{status}`  |  Works: {len(works)} from {len(records)} records",
        "",
        "## Source status",
        "",
        "| Source | Status | Records | Unique works only here | Error |",
        "|---|---|---:|---:|---|",
    ]
    for s in source_status:
        lines.append(f"| {s['source_db']} | {s['status']} | {s['records_returned']} | {s['unique_work_count']} | {s['error'][:80]} |")
    lines += ["", "## Field coverage (sources with at least one non-empty value)", "",
              "| Field | Sources with field | Sources without field | Active-source ratio |",
              "|---|---|---|---:|"]
    for field in FIELDS:
        row = coverage["by_field"][field]
        lines.append(f"| {field} | {', '.join(row['sources_with_field']) or '-'} | "
                     f"{', '.join(row['sources_without_field']) or '-'} | {row['coverage_ratio_active_sources']} |")
    lines += ["", "## Conflicts", ""]
    if all_conflicts:
        lines += ["| Work | Field | Values | Selected | Severity |", "|---|---|---|---|---|"]
        for c in all_conflicts:
            vals = " / ".join(f"{v['value']} ({v['source_db']})" for v in c["values"])
            lines.append(f"| {c['work_id']} | {c['field']} | {vals} | {c['selected']} | {c['severity']} |")
    else:
        lines.append("No field conflicts detected.")
    lines += ["", "## Limits", ""]
    lines += [f"- {u}" for u in uncertainty]
    review_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    artifacts.append({"path": str(review_path), "kind": "text/markdown", "sha256": file_sha256(review_path)})

    result["artifacts"] = artifacts
    contract = case.get("output_contract") if isinstance(case, dict) else None
    result["output_contract"], result["contract_compliance"] = apply_contract(contract, result)
    result["notes"] = (
        f"Merged {len(records)} records from {len(blocks)} source block(s) into {len(works)} unique works; "
        f"{counts['duplicate_records_merged']} duplicate record(s) merged; {len(failed)} source(s) failed. "
        "No metadata was invented."
    )
    result["summary"] = result["notes"]
    result["validation"] = self_check(result, records, blocks)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description="Merge federated database responses with provenance.")
    parser.add_argument("--input", default="/input/case.json")
    parser.add_argument("--task", default="/input/task.md")
    parser.add_argument("--out", default="/app/output")
    args = parser.parse_args(argv)

    out_dir = Path(args.out)
    result = run(Path(args.input), Path(args.task), out_dir)
    dump_json(result, out_dir / "result.json")
    print(json.dumps({
        "status": result["status"],
        "case_id": result["case_id"],
        "records": result["counts"].get("input_records", 0),
        "works": result["counts"].get("unique_works", 0),
        "out": str(out_dir / "result.json"),
        "validation_ok": result.get("validation", {}).get("ok"),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
