#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Search coverage and omission analysis against a frozen reference set.

Reads ``/input/case.json`` with a known-reference set and the retrieved records
from one or more queries/sources, matches each reference by identifier then by
title+author+year, computes coverage with a denominator that comes **only** from
the frozen reference set, classifies every miss against a specific query, field,
source or time window, and measures the marginal gain of supplemental searches.

Standard library only.  No network calls, no credentials, no invented records.
"""

from __future__ import annotations

import argparse
import csv
import difflib
import hashlib
import json
import math
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote

VERSION = "1.2.1"
CHALLENGE_ID = "challenge-0467f5db"

TITLE_KEYS = ("title", "article_title", "paper_title", "document_title", "display_name")
ABSTRACT_KEYS = ("abstract", "summary", "abstract_text", "description")
YEAR_KEYS = ("year", "publication_year", "published_year", "pub_year", "pubYear",
             "publicationYear", "publication_date", "published", "issued",
             "published_print", "published_online")
DOI_KEYS = ("doi", "DOI", "paper_doi")
ARXIV_KEYS = ("arxiv_id", "arxiv", "arxivId", "eprint", "eprint_id")
PMID_KEYS = ("pmid", "pubmed_id", "PMID")
VENUE_KEYS = ("venue", "journal", "journal_name", "journal_title", "container_title",
              "source_title", "publication")
AUTHOR_KEYS = ("authors", "author", "creators", "author_list", "byline", "authorString")
ID_KEYS = ("ref_id", "reference_id", "record_id", "study_id", "id", "item_id", "_map_id")
SOURCE_KEYS = ("source_db", "database", "db", "index", "indexed_in", "provider")
FIELD_KEYS = ("field", "fields", "search_field", "field_restriction", "in")
DATE_RANGE_KEYS = ("date_range", "year_range", "years", "time_window", "window", "period")
QUERY_KEYS = ("query", "query_text", "search_query", "q", "text")
QUERY_ID_KEYS = ("query_id", "request_id", "search_id", "id", "name")
STATUS_KEYS = ("status", "state", "outcome", "ok", "success")

REFERENCE_CONTAINER_KEYS = ("reference_set", "references", "known_references", "gold_set",
                            "included_studies", "seed_studies", "citation_set", "included_papers")
RETRIEVAL_CONTAINER_KEYS = ("retrieval", "search", "retrieval_log", "search_log",
                            "retrieval_runs", "queries", "sources", "databases",
                            "search_results", "searches")
SUPPLEMENTAL_CONTAINER_KEYS = ("supplemental_queries", "supplemental_search",
                               "supplemental_rounds", "supplemental_search_log",
                               "supplemental", "rounds")
RECORD_LIST_KEYS = ("records", "results", "items", "hits", "documents", "papers",
                    "entries", "data", "response", "retrieved", "publications")

FAIL_STATUSES = {"error", "failed", "failure", "exception", "timeout", "timed_out",
                 "rate_limited", "throttled", "permission_denied", "unauthorized",
                 "forbidden", "unavailable", "connection_error"}
STATUS_MAP = {
    "ok": "ok", "success": "ok", "succeeded": "ok", "complete": "ok", "completed": "ok",
    "partial": "partial", "incomplete": "partial",
    "empty": "empty", "no_results": "empty", "zero_results": "empty", "none": "empty",
    "timeout": "timeout", "timed_out": "timeout",
    "rate_limited": "rate_limited", "throttled": "rate_limited", "429": "rate_limited",
    "permission_denied": "permission_denied", "unauthorized": "permission_denied",
    "forbidden": "permission_denied", "403": "permission_denied",
    "error": "error", "failed": "error", "failure": "error", "exception": "error",
    "unavailable": "error", "connection_error": "error",
    "unparsed": "unparsed", "parse_error": "unparsed",
}

API_RECORD_PATHS = (
    ("response", "message", "items"),
    ("message", "items"),
    ("response", "resultList", "result"),
    ("resultList", "result"),
)

STOPWORDS = set("""
a an and are as at be by for from has have in into is it its of on or that the their
this to was were with without using used study studies results effect effects
""".split())

TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9\-]{1,}|[\u4e00-\u9fff]{2,}|\b(?:19|20)\d{2}\b")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$", re.I)

MISS_CATEGORIES = (
    "time_window_gap", "source_unavailable", "source_gap", "field_restriction",
    "query_term_gap", "title_variant", "identifier_gap", "unmatchable_reference",
    "not_retrieved_unknown",
)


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


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def file_sha256(path: Path) -> str:
    return sha256_bytes(path.read_bytes()) if path.exists() else ""


def canonical_json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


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
        key = canonical_json(item) if isinstance(item, (dict, list)) else str(item)
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def pick(raw: dict, keys):
    if not isinstance(raw, dict):
        return None, None
    for key in keys:
        if key in raw:
            value = raw[key]
            if value not in (None, "", [], {}):
                return value, key
    return None, None


def parse_year(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, dict):
        for key in ("year", "publication_year", "published_year", "pub_year", "pubYear"):
            if key in value:
                year = parse_year(value[key])
                if year is not None:
                    return year
        for key in ("date-parts", "date_parts", "date"):
            if key in value:
                year = parse_year(value[key])
                if year is not None:
                    return year
        return None
    if isinstance(value, (list, tuple)):
        for item in value:
            year = parse_year(item)
            if year is not None:
                return year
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
    text = re.sub(r"(\u9884\u5370\u672c|\u9884\u5370|\u624b\u7a3f|\u6b63\u5f0f\u7248|\u7f51\u7edc\u9996\u53d1)", " ", text)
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


def first_author_key(authors) -> str:
    if not authors:
        return ""
    name = norm_space(authors[0])
    if "," in name:
        return norm_title(name.split(",")[0])
    parts = name.split()
    return norm_title(parts[-1] if len(parts) > 1 else name)


def last_name_set(authors):
    return {first_author_key([a]) for a in authors or [] if first_author_key([a])}


def explicit_failure(meta, _depth=0) -> bool:
    """Recognise explicit API failure flags, including a response wrapper."""
    if not isinstance(meta, dict):
        return False
    for key in ("success", "ok"):
        if key not in meta:
            continue
        value = meta[key]
        if value is False or (isinstance(value, str) and value.strip().lower() in
                              ("false", "no", "failed", "failure", "0")):
            return True
    response = meta.get("response")
    return _depth < 2 and isinstance(response, dict) and explicit_failure(response, _depth + 1)


def retrieval_error(meta) -> str:
    """Extract errors without treating ordinary API messages as failures.

    Crossref uses an object-valued ``message`` for successful responses, while
    other APIs use strings such as "Success" or "No results".  Only an explicit
    error field, a failed status/flag, or error-like message text is an error.
    """
    if not isinstance(meta, dict):
        return ""
    error = norm_space(pick(meta, ("error", "error_message"))[0])
    message = meta.get("message")
    status_raw = norm_space(pick(meta, STATUS_KEYS)[0]).lower().replace(" ", "_").replace("-", "_")
    failed_status = status_raw in FAIL_STATUSES or STATUS_MAP.get(status_raw) in FAIL_STATUSES
    if not error and isinstance(message, str):
        text = norm_space(message)
        error_like = re.search(
            r"\b(error|failed|failure|exception|timeout|timed out|rate[ _-]?limit|"
            r"permission|unauthori[sz]ed|forbidden|unavailable|connection)\b", text, re.I)
        if explicit_failure(meta) or failed_status or error_like:
            error = text
    response = meta.get("response")
    if isinstance(response, dict):
        nested = norm_space(pick(response, ("error", "error_message"))[0])
        if not nested and explicit_failure(response) and isinstance(response.get("message"), str):
            nested = norm_space(response.get("message"))
        error = error or nested
    return error


def norm_status(raw, has_records: bool, error: str = "") -> str:
    if raw is False:
        return "error"
    text = norm_space(raw).lower().replace(" ", "_").replace("-", "_")
    if text in ("false", "no", "0"):
        return "error"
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


def tokenize(text: str):
    text = norm_space(text).lower()
    tokens = []
    for tok in TOKEN_RE.findall(text):
        tok = tok.lower().strip("-")
        if not tok or tok in STOPWORDS:
            continue
        if len(tok) > 3 and tok.endswith("ies"):
            tok = tok[:-3] + "y"
        elif len(tok) > 3 and tok.endswith("es"):
            tok = tok[:-2]
        elif len(tok) > 3 and tok.endswith("s"):
            tok = tok[:-1]
        tokens.append(tok)
    return unique_keep_order(tokens)


def term_match(token: str, pool: set) -> bool:
    if token in pool:
        return True
    if len(token) >= 5:
        for other in pool:
            if len(other) >= 5 and (token.startswith(other[:5]) or other.startswith(token[:5])):
                return True
    return False


def coverage_fraction(ref_tokens, query_tokens_set) -> float:
    if not ref_tokens:
        return 0.0
    hit = sum(1 for t in ref_tokens if term_match(t, query_tokens_set))
    return round(hit / len(ref_tokens), 4)


def title_similarity(a: str, b: str) -> float:
    a, b = norm_title(a), norm_title(b)
    if not a or not b:
        return 0.0
    seq = difflib.SequenceMatcher(None, a, b).ratio()
    ta, tb = set(tokenize(a)), set(tokenize(b))
    jac = len(ta & tb) / len(ta | tb) if (ta | tb) else 0.0
    return round(max(seq, jac), 4)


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
        any(k in v for k in TITLE_KEYS + DOI_KEYS + PMID_KEYS) for v in vals
    )


# ---------------------------------------------------------------------------
# Reference set
# ---------------------------------------------------------------------------

def reference_rows(value):
    """Keep both object references and bare title strings."""
    if not isinstance(value, list):
        return None
    return [{"title": x} if isinstance(x, str) else dict(x)
            for x in value if isinstance(x, (str, dict))]


def extract_reference_source(case):
    """Return (raw_references, meta)."""
    if not isinstance(case, dict):
        return [], {}
    for key in REFERENCE_CONTAINER_KEYS:
        value = case.get(key)
        if value in (None, "", [], {}):
            continue
        if isinstance(value, list):
            return reference_rows(value), {"container": key}
        if isinstance(value, dict):
            list_keys = ("references", "records", "items", "studies", "papers",
                         "included_studies", "known_references", "gold_set", "results", "data")
            for list_key in list_keys:
                item = value.get(list_key)
                if isinstance(item, list):
                    meta = {k: v for k, v in value.items() if k != list_key}
                    return reference_rows(item), {**meta, "container": key}
                if dict_of_records(item):
                    meta = {k: v for k, v in value.items() if k != list_key}
                    out = []
                    for map_id, rec in item.items():
                        rec = dict(rec)
                        rec.setdefault("_map_id", str(map_id))
                        out.append(rec)
                    return out, {**meta, "container": key}
            if dict_of_records(value):
                out = []
                for map_id, rec in value.items():
                    rec = dict(rec)
                    rec.setdefault("_map_id", str(map_id))
                    out.append(rec)
                return out, {"container": key}
    review = case.get("review") or case.get("guideline") or case.get("systematic_review")
    if isinstance(review, dict):
        for key in REFERENCE_CONTAINER_KEYS:
            value = review.get(key)
            if isinstance(value, list):
                return reference_rows(value), {"container": f"review.{key}",
                                               "review_title": review.get("title") or review.get("name")}
    return [], {}


def normalize_reference(raw, index):
    if isinstance(raw, str):
        raw = {"title": raw}
    title = strip_html(norm_space(pick(raw, TITLE_KEYS)[0]))
    abstract = strip_html(norm_space(pick(raw, ABSTRACT_KEYS)[0]))
    authors = parse_authors(pick(raw, AUTHOR_KEYS)[0])
    year = parse_year(pick(raw, YEAR_KEYS)[0])
    ids = raw.get("ids") or raw.get("identifiers") or raw.get("external_ids")
    if not isinstance(ids, dict):
        ids = {}
    doi, _ = pick(raw, DOI_KEYS)
    if not doi:
        doi, _ = pick(ids, ("doi", "DOI"))
    pmid, _ = pick(raw, PMID_KEYS)
    if not pmid:
        pmid, _ = pick(ids, ("pmid", "pubmed", "PMID"))
    arxiv, _ = pick(raw, ARXIV_KEYS)
    if not arxiv:
        arxiv, _ = pick(ids, ("arxiv", "arxiv_id"))
    doi, pmid, arxiv = norm_doi(doi), norm_pmid(pmid), norm_arxiv(arxiv)

    rid = norm_space(pick(raw, ID_KEYS)[0]) or f"R{index + 1:04d}"
    included = raw.get("included", raw.get("eligible", True))
    if isinstance(included, str):
        included = included.strip().lower() not in ("false", "no", "excluded", "0")
    reason = norm_space(raw.get("exclusion_reason") or raw.get("reason") or "")
    status_raw = norm_space(pick(raw, ("status", "publication_status", "record_status"))[0]).lower()
    retraction_flag = status_raw in ("retracted", "withdrawn") or raw.get("is_retracted") is True
    ineligible = False
    if raw.get("excluded") is True or raw.get("eligible") is False or included is False:
        ineligible = True
        reason = reason or "explicitly excluded by the reference set"
    if status_raw in ("retracted", "withdrawn", "removed"):
        ineligible = True
        reason = reason or f"reference status={status_raw}"
    if raw.get("is_retracted") is True:
        ineligible = True
        reason = reason or "reference is marked retracted"
    source_db = norm_space(pick(raw, SOURCE_KEYS)[0])
    return {
        "ref_id": rid,
        "input_id": rid,
        "title": title,
        "title_key": norm_title(title),
        "abstract": abstract,
        "authors": authors,
        "first_author": first_author_key(authors),
        "year": year,
        "doi": doi,
        "pmid": pmid,
        "arxiv_id": arxiv,
        "venue": norm_space(pick(raw, VENUE_KEYS)[0]),
        "source_db": source_db,
        "ref_source": norm_space(raw.get("ref_source") or raw.get("review") or raw.get("guideline") or ""),
        "keywords": raw.get("keywords") or [],
        "included": not ineligible,
        "ineligible_reason": reason,
        "publication_status": status_raw,
        "is_retracted": retraction_flag,
        "full_text_available": raw.get("full_text_available", None),
        "raw_index": index,
        "matchable": bool(title or doi or pmid or arxiv),
        "status": "ineligible" if ineligible else ("unmatchable" if not (title or doi or pmid or arxiv) else "unmatched"),
        "matched_record_ids": [],
        "match_method": "",
        "match_confidence": 0.0,
        "needs_review": False,
        "miss_category": "",
    }


def metadata_present(value) -> bool:
    return value is not None and value != "" and value != [] and value != {}


def merge_duplicate_metadata(rep, members):
    """Fill missing metadata without overwriting a non-empty representative value."""
    merged_from, variants = {}, []
    scalar_fields = ("title", "abstract", "year", "doi", "pmid", "arxiv_id",
                     "venue", "source_db", "ref_source", "full_text_available")
    for field in scalar_fields:
        entries = [{"ref_id": m["ref_id"], "value": m.get(field)}
                   for m in members if metadata_present(m.get(field))]
        if not entries:
            continue
        distinct = unique_keep_order([entry["value"] for entry in entries])
        if not metadata_present(rep.get(field)):
            value = entries[0]["value"]
            rep[field] = dict(value) if isinstance(value, dict) else value
            merged_from[field] = [entries[0]["ref_id"]]
        if len(distinct) > 1:
            variants.append({"field": field, "values": entries})

    author_entries = [{"ref_id": m["ref_id"], "value": m.get("authors", [])}
                      for m in members if m.get("authors")]
    combined_authors = unique_keep_order(
        [author for m in members for author in m.get("authors", [])]
    )
    if combined_authors != rep.get("authors", []):
        old = set(rep.get("authors", []))
        contributors = [entry["ref_id"] for entry in author_entries
                        if any(author not in old for author in entry["value"])]
        rep["authors"] = combined_authors
        merged_from["authors"] = contributors
    if len({canonical_json(entry["value"]) for entry in author_entries}) > 1:
        variants.append({"field": "authors", "values": author_entries})

    rep["source_dbs"] = unique_keep_order(
        [m["source_db"] for m in members if m.get("source_db")]
    )
    rep["ref_sources"] = unique_keep_order(
        [m["ref_source"] for m in members if m.get("ref_source")]
    )
    rep["metadata_merged_from"] = merged_from
    rep["metadata_variants"] = variants
    rep["title_key"] = norm_title(rep["title"])
    rep["first_author"] = first_author_key(rep["authors"])
    rep["matchable"] = bool(rep["title"] or rep["doi"] or rep["pmid"] or rep["arxiv_id"])
    rep["status"] = ("ineligible" if not rep["included"] else
                     ("unmatchable" if not rep["matchable"] else "unmatched"))
    return {"merged_from": merged_from, "metadata_variants": variants}


def dedup_references(refs):
    n = len(refs)
    parent = list(range(n))
    group_dois = [{r["doi"]} if r["doi"] else set() for r in refs]

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra == rb:
            return
        # A title-only bridge must never combine two different DOI groups.
        if group_dois[ra] and group_dois[rb] and group_dois[ra].isdisjoint(group_dois[rb]):
            return
        parent[rb] = ra
        group_dois[ra].update(group_dois[rb])

    key_map = {}
    for i, ref in enumerate(refs):
        for kind, value in (("doi", ref["doi"]), ("pmid", ref["pmid"]), ("arxiv", ref["arxiv_id"])):
            if value:
                key = (kind, value)
                if key in key_map:
                    union(i, key_map[key])
                else:
                    key_map[key] = i
    for i in range(n):
        for j in range(i + 1, n):
            if find(i) == find(j):
                continue
            a, b = refs[i], refs[j]
            if not a["title_key"] or not b["title_key"]:
                continue
            if a["doi"] and b["doi"] and a["doi"] != b["doi"]:
                continue
            if a["first_author"] and b["first_author"] and a["first_author"] != b["first_author"]:
                continue
            if a["year"] and b["year"] and abs(a["year"] - b["year"]) > 1:
                continue
            if title_similarity(a["title"], b["title"]) >= 0.97:
                union(i, j)

    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    unique_refs, duplicate_groups = [], []
    for idxs in sorted(groups.values(), key=lambda g: min(refs[i]["raw_index"] for i in g)):
        members = [refs[i] for i in idxs]
        eligible_members = [m for m in members if m["included"]]
        rep = (eligible_members or members)[0]
        retracted_ids = [m["ref_id"] for m in members if m.get("is_retracted")]
        merge_info = merge_duplicate_metadata(rep, members)
        rep["is_retracted"] = bool(retracted_ids)
        rep["retracted_member_ids"] = retracted_ids
        rep["source_ids"] = [m["ref_id"] for m in members]
        rep["duplicate_count"] = len(members)
        if len(members) > 1:
            member_flags = [{
                "ref_id": m["ref_id"],
                "publication_status": m.get("publication_status", ""),
                "is_retracted": bool(m.get("is_retracted")),
                "included": m["included"],
                "ineligible_reason": m["ineligible_reason"],
            } for m in members]
            rep["duplicate_member_flags"] = member_flags
            duplicate_groups.append({
                "ref_id": rep["ref_id"],
                "member_ids": [m["ref_id"] for m in members],
                "reason": "same identifier or near-identical title+author+year",
                "retracted": bool(retracted_ids),
                "retracted_member_ids": retracted_ids,
                "member_flags": member_flags,
                **merge_info,
            })
        unique_refs.append(rep)
    return unique_refs, duplicate_groups


# ---------------------------------------------------------------------------
# Retrieval log
# ---------------------------------------------------------------------------

def parse_date_range(value):
    if value in (None, "", [], {}):
        return None
    if isinstance(value, dict):
        start = value.get("start") or value.get("from") or value.get("begin") or value.get("min")
        end = value.get("end") or value.get("to") or value.get("until") or value.get("max")
        return (parse_year(start), parse_year(end))
    if isinstance(value, (list, tuple)) and len(value) >= 2:
        return (parse_year(value[0]), parse_year(value[1]))
    text = norm_space(value)
    years = [int(y) for y in re.findall(r"\b(?:18|19|20|21)\d{2}\b", text)]
    if len(years) >= 2:
        return (min(years), max(years))
    if len(years) == 1:
        return (years[0], years[0])
    return None


def range_excludes(year, rng):
    if not year or not rng:
        return False
    start, end = rng
    if start and year < start:
        return True
    if end and year > end:
        return True
    return False


def norm_field(value) -> str:
    if isinstance(value, (list, tuple)):
        value = ", ".join(str(v) for v in value)
    text = norm_space(value).lower()
    mapping = {"ti": "title", "t": "title", "ab": "abstract", "tiab": "title,abstract",
               "tw": "text words", "all": "all", "all_fields": "all_fields",
               "title": "title", "abstract": "abstract"}
    parts = [p for p in re.split(r"[,;/\s]+", text) if p]
    mapped = [mapping.get(p, p) for p in parts]
    return ",".join(unique_keep_order(mapped))


_MISSING = object()


def nested_path(value, path):
    current = value
    for key in path:
        if not isinstance(current, dict) or key not in current:
            return _MISSING
        current = current[key]
    return current


def payload_records(value):
    """Return normalisable record dictionaries, or None for an opaque payload."""
    if isinstance(value, list):
        if not value:
            return []
        if looks_like_records(value):
            return [dict(x) for x in value if isinstance(x, dict)]
        return None
    if dict_of_records(value):
        records = []
        for map_id, rec in value.items():
            rec = dict(rec)
            rec.setdefault("_map_id", str(map_id))
            records.append(rec)
        return records
    return None


def has_nonempty_payload(meta):
    if not isinstance(meta, dict):
        return False
    if any(key in meta and meta[key] not in (None, "", [], {})
           for key in RECORD_LIST_KEYS + ("resultList",)):
        return True
    # A human-readable message is not an opaque record payload. Object/list
    # messages (notably Crossref's) still require a recognised record path.
    message = meta.get("message")
    return isinstance(message, (dict, list)) and message not in ([], {})


def make_unit(meta, records, phase, inherited_source="", inherited_status="", round_no=None):
    source, _ = pick(meta, ("source_db", "database", "db", "source", "provider", "index"))
    source = norm_space(source) or inherited_source
    qid, _ = pick(meta, QUERY_ID_KEYS)
    query, _ = pick(meta, QUERY_KEYS)
    field, _ = pick(meta, FIELD_KEYS)
    dr, _ = pick(meta, DATE_RANGE_KEYS)
    round_value = meta.get("round") or meta.get("round_id") or meta.get("iteration") or round_no
    try:
        round_value = int(round_value) if round_value not in (None, "") else None
    except (TypeError, ValueError):
        round_value = round_no
    status_raw, _ = pick(meta, STATUS_KEYS)
    error = retrieval_error(meta)
    failed_flag = explicit_failure(meta)
    if failed_flag and norm_status(status_raw or inherited_status, True, "") in ("ok", "empty"):
        status_raw = "error"
        error = error or "retrieval explicitly reported success=false/ok=false"
    records = [dict(r) for r in records if isinstance(r, dict)]
    status = norm_status(status_raw or inherited_status, bool(records), error)
    if failed_flag and status in ("ok", "empty"):
        status = "error"
        error = error or "retrieval explicitly reported success=false/ok=false"
    return {
        "query_id": norm_space(qid) or "",
        "query": norm_space(query) or "",
        "source": source,
        "field": norm_field(field),
        "date_range": dr,
        "date_range_parsed": parse_date_range(dr),
        "status": status,
        "error": error,
        "phase": phase,
        "round": round_value,
        "records": records,
    }


def parse_retrieval(value, phase="main", inherited_source="", inherited_status="", round_no=None):
    units, sources = [], []
    if value is None:
        return {"units": units, "sources": sources}
    if isinstance(value, list):
        if looks_like_records(value):
            units.append(make_unit({}, value, phase, inherited_source, inherited_status, round_no))
            return {"units": units, "sources": sources}
        for item in value:
            parsed = parse_retrieval(item, phase, inherited_source, inherited_status, round_no)
            units.extend(parsed["units"])
            sources.extend(parsed["sources"])
        return {"units": units, "sources": sources}
    if not isinstance(value, dict):
        return {"units": units, "sources": sources}

    name, _ = pick(value, ("source_db", "database", "db", "name", "source", "provider", "index"))
    name = norm_space(name) or inherited_source
    status_raw, _ = pick(value, STATUS_KEYS)
    if status_raw in (None, "") and isinstance(value.get("response"), dict):
        status_raw = pick(value["response"], STATUS_KEYS)[0]
    if inherited_status not in ("", "ok", "empty") and norm_status(status_raw, True, "") in ("ok", "empty"):
        status_raw = inherited_status
    error = retrieval_error(value)
    failed_flag = explicit_failure(value)
    if failed_flag and norm_status(status_raw or inherited_status, True, "") in ("ok", "empty"):
        status_raw = "error"
        error = error or "retrieval explicitly reported success=false/ok=false"
    if failed_flag or status_raw or error or (name and name != inherited_source):
        sources.append({
            "source": name or "unspecified",
            "status": norm_status(status_raw or inherited_status, bool(pick(value, RECORD_LIST_KEYS)[0]), error),
            "status_raw": norm_space(status_raw),
            "error": error,
            "phase": phase,
        })

    # Source wrapper with nested queries
    for key in ("queries", "searches", "query_log", "retrieval_runs"):
        if isinstance(value.get(key), list):
            for item in value[key]:
                parsed = parse_retrieval(item, phase, name, norm_status(status_raw, True, error), round_no)
                units.extend(parsed["units"])
                sources.extend(parsed["sources"])
            if units:
                return {"units": units, "sources": sources}

    # Source wrapper with rounds
    if isinstance(value.get("rounds"), list):
        for i, item in enumerate(value["rounds"]):
            rno = item.get("round") if isinstance(item, dict) else i + 1
            parsed = parse_retrieval(item, "supplemental" if phase == "supplemental" else phase,
                                     name, norm_status(status_raw, True, error), rno)
            units.extend(parsed["units"])
            sources.extend(parsed["sources"])
        if units:
            return {"units": units, "sources": sources}

    # Common API envelopes. Presence of an empty items/result list is a valid
    # empty response; a non-empty opaque payload is explicitly unparsed.
    for path in API_RECORD_PATHS:
        item = nested_path(value, path)
        if item is _MISSING:
            continue
        records = payload_records(item)
        if records is None and item in (None, "", [], {}):
            records = []
        if records is not None:
            units.append(make_unit(value, records, phase, name,
                                   norm_status(status_raw, bool(records), error), round_no))
        else:
            unit = make_unit(value, [], phase, name,
                             norm_status(status_raw, False, error), round_no)
            if unit["status"] in ("ok", "empty"):
                unit["status"] = "unparsed"
            unit["error"] = unit["error"] or (
                f"non-empty API payload at {'.'.join(path)} could not be parsed as records"
            )
            units.append(unit)
        return {"units": units, "sources": sources}

    # Direct record list
    for key in RECORD_LIST_KEYS:
        item = value.get(key)
        if looks_like_records(item):
            units.append(make_unit(value, item, phase, name, norm_status(status_raw, True, error), round_no))
            return {"units": units, "sources": sources}
        if dict_of_records(item):
            records = []
            for map_id, rec in item.items():
                rec = dict(rec)
                rec.setdefault("_map_id", str(map_id))
                records.append(rec)
            units.append(make_unit(value, records, phase, name, norm_status(status_raw, True, error), round_no))
            return {"units": units, "sources": sources}

    # A query block with zero results is still a query: keep it for attribution.
    # A non-empty payload that no adapter understood must not masquerade as zero.
    opaque_payload = has_nonempty_payload(value)
    if ((any(k in value for k in QUERY_KEYS + QUERY_ID_KEYS) or opaque_payload)
            and not any(k in value for k in TITLE_KEYS + DOI_KEYS + PMID_KEYS)):
        unit = make_unit(value, [], phase, name, norm_status(status_raw, False, error), round_no)
        if opaque_payload and unit["status"] in ("ok", "empty"):
            unit["status"] = "unparsed"
            unit["error"] = "non-empty retrieval response could not be parsed as records"
        units.append(unit)
        return {"units": units, "sources": sources}

    # Dict of source blocks
    if dict_of_records(value):
        records = []
        for map_id, rec in value.items():
            rec = dict(rec)
            rec.setdefault("_map_id", str(map_id))
            records.append(rec)
        units.append(make_unit({}, records, phase, name, norm_status(status_raw, True, error), round_no))
        return {"units": units, "sources": sources}

    # Recurse into known sub-containers
    for key in ("sources", "databases", "providers", "retrieval", "results_by_source", "query_results"):
        if key in value:
            parsed = parse_retrieval(value[key], phase, name, norm_status(status_raw, True, error), round_no)
            units.extend(parsed["units"])
            sources.extend(parsed["sources"])
    if units:
        return {"units": units, "sources": sources}

    if any(k in value for k in TITLE_KEYS + DOI_KEYS + PMID_KEYS):
        units.append(make_unit(value, [value], phase, name, norm_status(status_raw, True, error), round_no))
    return {"units": units, "sources": sources}


def extract_retrieval(case):
    units, sources = [], []
    if isinstance(case, dict):
        for key in RETRIEVAL_CONTAINER_KEYS:
            value = case.get(key)
            if value in (None, "", [], {}):
                continue
            parsed = parse_retrieval(value, "main")
            if parsed["units"] or parsed["sources"]:
                units += parsed["units"]
                sources += parsed["sources"]
                break
        for key in SUPPLEMENTAL_CONTAINER_KEYS:
            value = case.get(key)
            if value in (None, "", [], {}):
                continue
            parsed = parse_retrieval(value, "supplemental")
            units += parsed["units"]
            sources += parsed["sources"]
        if not units:
            for key in ("retrieved_records", "retrieved", "records", "candidates"):
                value = case.get(key)
                if looks_like_records(value):
                    units.append(make_unit({}, value, "main"))
                    break
                if dict_of_records(value):
                    records = [dict(v, _map_id=str(k)) for k, v in value.items()]
                    units.append(make_unit({}, records, "main"))
                    break
    elif isinstance(case, list):
        if looks_like_records(case):
            units.append(make_unit({}, case, "main"))
    # Fill source names from records if missing
    for unit in units:
        if not unit["source"]:
            names = {norm_space(pick(r, SOURCE_KEYS)[0]) for r in unit["records"] if pick(r, SOURCE_KEYS)[0]}
            unit["source"] = ", ".join(sorted(names)) if names else "unspecified"
    return units, sources


def source_status_rows(units, sources):
    priority = {"ok": 0, "empty": 0, "partial": 1, "unparsed": 1, "timeout": 2,
                "rate_limited": 2, "permission_denied": 2, "error": 3}
    rows = {}
    for src in sources:
        key = src["source"] or "unspecified"
        row = rows.setdefault(key, {"source": key, "status": "ok", "status_raw": "", "error": "",
                                    "records": 0, "queries": []})
        if priority.get(src["status"], 0) >= priority.get(row["status"], 0):
            row["status"] = src["status"]
            row["status_raw"] = src.get("status_raw", "")
            row["error"] = src.get("error", "") or row["error"]
    for unit in units:
        key = unit["source"] or "unspecified"
        row = rows.setdefault(key, {"source": key, "status": "ok", "status_raw": "", "error": "",
                                    "records": 0, "queries": []})
        row["records"] += len(unit["records"])
        if unit["query_id"] and unit["query_id"] not in row["queries"]:
            row["queries"].append(unit["query_id"])
        if unit["status"] not in ("ok", "empty") and (
                priority.get(unit["status"], 0) >= priority.get(row["status"], 0)):
            row["status"] = unit["status"]
            row["status_raw"] = unit["status"]
            row["error"] = unit["error"] or row["error"]
    return sorted(rows.values(), key=lambda r: r["source"])


# ---------------------------------------------------------------------------
# Retrieval record normalisation
# ---------------------------------------------------------------------------

def normalize_retrieved(raw, unit, index, unit_index=0, used_ids=None):
    ids = raw.get("ids") or raw.get("identifiers") or raw.get("external_ids")
    if not isinstance(ids, dict):
        ids = {}
    title = strip_html(norm_space(pick(raw, TITLE_KEYS)[0]))
    abstract = strip_html(norm_space(pick(raw, ABSTRACT_KEYS)[0]))
    authors = parse_authors(pick(raw, AUTHOR_KEYS)[0])
    doi, _ = pick(raw, DOI_KEYS)
    if not doi:
        doi, _ = pick(ids, ("doi", "DOI"))
    pmid, _ = pick(raw, PMID_KEYS)
    if not pmid:
        pmid, _ = pick(ids, ("pmid", "pubmed", "PMID"))
    arxiv, _ = pick(raw, ARXIV_KEYS)
    if not arxiv:
        arxiv, _ = pick(ids, ("arxiv", "arxiv_id"))
    rid = norm_space(pick(raw, ("record_id", "id", "paper_id", "uid", "_map_id"))[0])
    rid = rid or f"{unit['phase'][0]}-{len(unit['records'])}-{index + 1:04d}"
    record_id = f"{unit['phase'][0]}:{rid}"
    if used_ids is not None and record_id in used_ids:
        scoped = f"{unit['phase'][0]}:u{unit_index + 1:04d}:r{index + 1:04d}:{rid}"
        record_id = scoped
        suffix = 2
        while record_id in used_ids:
            record_id = f"{scoped}:{suffix}"
            suffix += 1
    if used_ids is not None:
        used_ids.add(record_id)
    return {
        "record_id": record_id,
        "input_id": rid,
        "title": title,
        "title_key": norm_title(title),
        "abstract": abstract,
        "authors": authors,
        "first_author": first_author_key(authors),
        "year": parse_year(pick(raw, YEAR_KEYS)[0]),
        "doi": norm_doi(doi),
        "pmid": norm_pmid(pmid),
        "arxiv_id": norm_arxiv(arxiv),
        "venue": norm_space(pick(raw, VENUE_KEYS)[0]),
        "source": unit["source"],
        "query_id": unit["query_id"],
        "query": unit["query"],
        "field": unit["field"],
        "phase": unit["phase"],
        "round": unit["round"],
        "raw_index": index,
    }


def build_retrieval_records(units):
    records = []
    used_ids = set()
    for unit_index, unit in enumerate(units):
        unit["record_ids"] = []
        for i, raw in enumerate(unit["records"]):
            rec = normalize_retrieved(raw, unit, i, unit_index, used_ids)
            records.append(rec)
            unit["record_ids"].append(rec["record_id"])
    return records


# ---------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------

def author_year_ok(ref, rec, require_author=True):
    if require_author and ref["first_author"] and rec["first_author"] and ref["first_author"] != rec["first_author"]:
        return False
    if ref["year"] and rec["year"] and abs(ref["year"] - rec["year"]) > 1:
        return False
    return True


def complete_author_year(ref, rec) -> bool:
    return bool(ref["first_author"] and rec["first_author"] and ref["year"] and rec["year"])


def metadata_conflicts(ref, rec):
    """Return explicit field conflicts; absence of metadata is not a conflict."""
    conflicts = []
    for field in ("doi", "pmid", "arxiv_id"):
        if ref.get(field) and rec.get(field) and ref[field] != rec[field]:
            conflicts.append(field)
    if ref.get("title_key") and rec.get("title_key") and ref["title_key"] != rec["title_key"]:
        conflicts.append("title")
    if (ref.get("first_author") and rec.get("first_author")
            and ref["first_author"] != rec["first_author"]):
        conflicts.append("first_author")
    if ref.get("year") and rec.get("year") and abs(ref["year"] - rec["year"]) > 1:
        conflicts.append("year")
    return conflicts


def hard_match_conflict(ref, rec) -> bool:
    """Conflict filter for title matching, not for an equal persistent ID.

    Equal DOI/PMID/arXiv identifiers remain actionable hits even when another
    field conflicts; the conflict is surfaced for review instead of turning a
    known record into a miss.  Title-only evidence never overrides a different
    non-empty identifier or an author/year conflict.
    """
    if any(field in metadata_conflicts(ref, rec) for field in ("doi", "pmid", "arxiv_id")):
        return True
    return not author_year_ok(ref, rec, require_author=True)


def record_sort_key(rec):
    return (rec["phase"] != "main", rec["raw_index"], rec["query_id"], rec["record_id"])


def match_ref(ref, units, records_by_id):
    """Return status/match evidence/closest candidate without hiding conflicts."""
    all_candidates = []
    for unit in units:
        for rid in unit["record_ids"]:
            if rid in records_by_id:
                all_candidates.append(records_by_id[rid])

    # Persistent identifiers are stronger than possibly stale weak metadata.
    # Keep the legacy hit semantics, but expose every conflicting field and send
    # the hit to review instead of silently accepting or rejecting it.
    for kind, value, method in (("doi", ref["doi"], "exact_doi"),
                                ("pmid", ref["pmid"], "exact_pmid"),
                                ("arxiv_id", ref["arxiv_id"], "exact_arxiv")):
        if not value:
            continue
        matches = sorted([r for r in all_candidates if r.get(kind) == value], key=record_sort_key)
        if matches:
            best = matches[0]
            conflict_rows = [{"record_id": r["record_id"], "fields": metadata_conflicts(ref, r)}
                             for r in matches if metadata_conflicts(ref, r)]
            return "hit", {
                "match_method": method,
                "matched_record_ids": [r["record_id"] for r in matches[:5]],
                "match_confidence": 0.99,
                "needs_review": bool(conflict_rows),
                "metadata_conflicts": conflict_rows,
                "matched_source": best["source"],
                "matched_query_id": best["query_id"],
            }, None

    candidates = [r for r in all_candidates if not hard_match_conflict(ref, r)]
    scored = []
    if ref["title_key"]:
        for rec in candidates:
            if rec["title_key"]:
                scored.append((title_similarity(ref["title"], rec["title"]), rec))

        # High-confidence title matches require evidence for BOTH author and year.
        exact = sorted([r for r in candidates
                        if r["title_key"] == ref["title_key"] and complete_author_year(ref, r)],
                       key=record_sort_key)
        if exact:
            best = exact[0]
            return "hit", {
                "match_method": "title_author_year_exact",
                "matched_record_ids": [r["record_id"] for r in exact[:5]],
                "match_confidence": 0.95,
                "needs_review": False,
                "matched_source": best["source"],
                "matched_query_id": best["query_id"],
            }, None

        # Select the best qualified fuzzy match from all candidates, rather than
        # allowing a higher-similarity incomplete/conflicting record to block it.
        strong = [(sim, rec) for sim, rec in scored
                  if sim >= 0.92 and complete_author_year(ref, rec)]
        if strong:
            sim, rec = max(strong, key=lambda x: (x[0], x[1]["phase"] == "main",
                                                  -x[1]["raw_index"], x[1]["record_id"]))
            return "hit", {
                "match_method": "title_author_year_fuzzy",
                "matched_record_ids": [rec["record_id"]],
                "match_confidence": round(min(0.96, 0.80 + (sim - 0.92) * 2.0), 4),
                "needs_review": sim < 0.95,
                "matched_source": rec["source"],
                "matched_query_id": rec["query_id"],
            }, None

        # Missing metadata can only produce a review-level title-only match.
        title_only = [(sim, rec) for sim, rec in scored if sim >= 0.96]
        if title_only:
            sim, rec = max(title_only, key=lambda x: (x[0], x[1]["phase"] == "main",
                                                      -x[1]["raw_index"], x[1]["record_id"]))
            return "hit", {
                "match_method": "title_only_needs_review",
                "matched_record_ids": [rec["record_id"]],
                "match_confidence": 0.70,
                "needs_review": True,
                "matched_source": rec["source"],
                "matched_query_id": rec["query_id"],
            }, None

    best_candidate = None
    if scored:
        sim, rec = max(scored, key=lambda x: (x[0], x[1]["phase"] == "main",
                                              -x[1]["raw_index"], x[1]["record_id"]))
        best_candidate = {
            "record_id": rec["record_id"],
            "title": rec["title"],
            "title_similarity": sim,
            "author_match": bool(ref["first_author"] and rec["first_author"] and ref["first_author"] == rec["first_author"]),
            "year_delta": abs(ref["year"] - rec["year"]) if (ref["year"] and rec["year"]) else None,
            "source": rec["source"],
            "query_id": rec["query_id"],
        }
    else:
        # Preserve a rejected near-title candidate as diagnostic evidence. It is
        # explicitly marked so attribution cannot mislabel a hard ID conflict as
        # an ordinary title variant.
        rejected = [(title_similarity(ref["title"], r["title"]), r)
                    for r in all_candidates if ref["title_key"] and r["title_key"]]
        if rejected:
            sim, rec = max(rejected, key=lambda x: (x[0], x[1]["phase"] == "main",
                                                   -x[1]["raw_index"], x[1]["record_id"]))
            if sim < 0.80:
                return "missed", {}, None
            best_candidate = {
                "record_id": rec["record_id"],
                "title": rec["title"],
                "title_similarity": sim,
                "author_match": bool(ref["first_author"] and rec["first_author"] and ref["first_author"] == rec["first_author"]),
                "year_delta": abs(ref["year"] - rec["year"]) if (ref["year"] and rec["year"]) else None,
                "source": rec["source"],
                "query_id": rec["query_id"],
                "conflict_filtered": True,
                "metadata_conflicts": metadata_conflicts(ref, rec),
            }
    return "missed", {}, best_candidate


# ---------------------------------------------------------------------------
# Miss attribution
# ---------------------------------------------------------------------------

def unit_stats(unit, ref):
    q_tokens = set(tokenize(unit["query"]))
    title_tokens = tokenize(ref["title"])
    abstract_tokens = tokenize(ref["abstract"])
    tc = coverage_fraction(title_tokens, q_tokens) if q_tokens else 0.0
    ac = coverage_fraction(abstract_tokens, q_tokens) if q_tokens else 0.0
    query_in_abstract = coverage_fraction(sorted(q_tokens), set(abstract_tokens)) if q_tokens else 0.0
    query_in_title = coverage_fraction(sorted(q_tokens), set(title_tokens)) if q_tokens else 0.0
    field = unit["field"]
    if "title" in field and "abstract" not in field and field not in ("all", "all_fields", ""):
        score = 2 * tc + 0.3 * ac
    elif "abstract" in field and "title" not in field and field not in ("all", "all_fields", ""):
        score = tc + 2 * ac
    else:
        score = 2 * tc + ac
    return {
        "unit": unit,
        "title_coverage": tc,
        "abstract_coverage": ac,
        "query_in_abstract": query_in_abstract,
        "query_in_title": query_in_title,
        "score": round(score, 4),
        "query_tokens": q_tokens,
        "title_tokens": title_tokens,
    }


def missing_terms(stats, ref):
    covered = stats["query_tokens"]
    return [t for t in tokenize(ref["title"]) if not term_match(t, covered)][:12]


def unmatchable_miss(ref):
    """An eligible metadata gap is an omission, not a silently dropped row."""
    return {
        "ref_id": ref["ref_id"],
        "title": ref["title"],
        "year": ref["year"],
        "doi": ref["doi"],
        "category": "unmatchable_reference",
        "confidence": 1.0,
        "query_id": "",
        "query": "",
        "field": "title,doi,pmid,arxiv_id",
        "source": "reference_set",
        "time_window": None,
        "missing_terms": [],
        "title_coverage": 0.0,
        "abstract_coverage": 0.0,
        "evidence": "eligible reference has no title and no DOI/PMID/arXiv id; it remains in the eligible denominator and omission list",
        "suggested_fix": "supply a title or persistent identifier, then rerun matching; do not treat the missing metadata as irrelevant",
        "best_candidate": None,
        "omission_scope": "eligible_unmatchable",
    }


def attribute_miss(ref, units, source_rows, best_candidate):
    stats = [unit_stats(u, ref) for u in units if u["query"]]
    if not stats:
        # Source failure is independently attributable even when the failed
        # request has no query text (or no query id at all).
        failed = {s["source"] for s in source_rows if s["status"] not in ("ok", "empty")}
        if ref["source_db"] and ref["source_db"] in failed:
            failed_units = [u for u in units if u["source"] == ref["source_db"]]
            if failed_units:
                source_stats = unit_stats(failed_units[0], ref)
            else:
                row = next(s for s in source_rows if s["source"] == ref["source_db"])
                dummy = make_unit({"source": row["source"], "status": row["status"],
                                   "error": row.get("error", "")}, [], "main")
                source_stats = unit_stats(dummy, ref)
            return miss_record(ref, "source_unavailable", units, source_stats, best_candidate, 0.9,
                               f"reference is indexed in {ref['source_db']}, which failed in this run; "
                               "no query text is required for this source-level attribution",
                               f"retry {ref['source_db']} and merge its records", source=ref["source_db"])
        return {
            "ref_id": ref["ref_id"],
            "title": ref["title"],
            "year": ref["year"],
            "doi": ref["doi"],
            "category": "not_retrieved_unknown",
            "confidence": 0.2,
            "query_id": "", "query": "", "field": "", "source": "unspecified",
            "time_window": None,
            "missing_terms": [],
            "evidence": "no query log with query text is available, so no query-level cause can be attributed",
            "suggested_fix": "run a documented query and record query text, field and date range",
            "best_candidate": best_candidate,
        }
    best = max(stats, key=lambda s: (s["score"], s["title_coverage"]))
    unit = best["unit"]

    # 1. Time window
    if ref["year"] and unit["date_range_parsed"] and range_excludes(ref["year"], unit["date_range_parsed"]) and best["title_coverage"] >= 0.5:
        return miss_record(ref, "time_window_gap", units, best, best_candidate, 0.9,
                           f"query {unit['query_id'] or '(unnamed)'} restricts the window to "
                           f"{unit['date_range']}, which excludes year {ref['year']}",
                           f"extend the window of query {unit['query_id'] or '(unnamed)'} to include {ref['year']}",
                           time_window=unit["date_range"])

    # 2. Source unavailable or not searched
    if ref["source_db"]:
        failed = {s["source"] for s in source_rows if s["status"] not in ("ok", "empty")}
        available = {s["source"] for s in source_rows} | {u["source"] for u in units}
        if ref["source_db"] in failed:
            return miss_record(ref, "source_unavailable", units, best, best_candidate, 0.9,
                               f"reference is indexed in {ref['source_db']}, which failed in this run",
                               f"retry {ref['source_db']} and merge its records", source=ref["source_db"])
        if available and not any(ref["source_db"].lower() in s.lower() or s.lower() in ref["source_db"].lower()
                                 for s in available if s):
            return miss_record(ref, "source_gap", units, best, best_candidate, 0.8,
                               f"reference is indexed in {ref['source_db']}, which was not searched; searched sources: {sorted(available)}",
                               f"add {ref['source_db']} to the source list", source=ref["source_db"])

    # 3. Field restriction: term is in the abstract but the query searched title only
    field_units = [s for s in stats if ("title" in s["unit"]["field"] and "abstract" not in s["unit"]["field"]
                                        and s["unit"]["field"] not in ("all", "all_fields", ""))
                   and s["query_in_abstract"] >= 0.8 and s["query_in_title"] <= 0.4]
    if field_units:
        fs = max(field_units, key=lambda s: (s["query_in_abstract"], -s["query_in_title"]))
        return miss_record(ref, "field_restriction", units, fs, best_candidate, 0.8,
                           f"query {fs['unit']['query_id'] or '(unnamed)'} searched field={fs['unit']['field']}; "
                           f"the query terms occur in the abstract but query_in_title is only {fs['query_in_title']:.2f}",
                           f"search title+abstract for query {fs['unit']['query_id'] or '(unnamed)'}",
                           field=fs["unit"]["field"])

    # 4. Query term gap
    if best["title_coverage"] < 0.6:
        missing = missing_terms(best, ref)
        return miss_record(ref, "query_term_gap", units, best, best_candidate, 0.75,
                           f"best query {unit['query_id'] or '(unnamed)'} covers only "
                           f"{best['title_coverage']:.0%} of the title terms; missing: {', '.join(missing) or 'n/a'}",
                           f"add synonyms/title terms to query {unit['query_id'] or '(unnamed)'}: {', '.join(missing)}",
                           missing_terms=missing)

    # 5. Title variant
    if best_candidate and not best_candidate.get("conflict_filtered") and best_candidate["title_similarity"] >= 0.80 and (
            best_candidate["author_match"] or (best_candidate["year_delta"] is not None and best_candidate["year_delta"] <= 1)):
        return miss_record(ref, "title_variant", units, best, best_candidate, 0.6,
                           f"closest retrieved record has title similarity {best_candidate['title_similarity']:.2f} "
                           f"but did not meet the 0.92 match threshold",
                           "check whether the closest record is the same work; if so, add an identifier or accept the variant",
                           )

    # 6. Identifier gap
    if (not (ref["doi"] or ref["pmid"] or ref["arxiv_id"]) and best_candidate
            and not best_candidate.get("conflict_filtered") and best_candidate["author_match"]):
        return miss_record(ref, "identifier_gap", units, best, best_candidate, 0.5,
                           "reference has no DOI/PMID/arXiv id and no title-exact match; identifier-based retrieval cannot find it",
                           "add a persistent identifier to the reference or search its title variant")

    if best_candidate and best_candidate.get("conflict_filtered"):
        return miss_record(
            ref, "not_retrieved_unknown", units, best, best_candidate, 0.3,
            "the closest candidate was not accepted because of explicit metadata conflicts: "
            + ", ".join(best_candidate.get("metadata_conflicts") or []) +
            "; no automatic cause beyond that conflict is claimed",
            "resolve the conflicting identifiers/authors/year manually; do not force a title-only match")
    return miss_record(ref, "not_retrieved_unknown", units, best, best_candidate, 0.3,
                       "the query terms appear to cover the title, but no retrieved record matches; cause is not attributable from the supplied log",
                       "inspect the source index and the exact title; consider a manual check")


def miss_record(ref, category, units, stats, best_candidate, confidence, evidence, fix,
                field=None, source=None, time_window=None, missing_terms=None):
    unit = stats["unit"]
    return {
        "ref_id": ref["ref_id"],
        "title": ref["title"],
        "year": ref["year"],
        "doi": ref["doi"],
        "category": category,
        "confidence": confidence,
        "query_id": unit["query_id"],
        "query": unit["query"],
        "field": field if field is not None else unit["field"],
        "source": source if source is not None else unit["source"],
        "time_window": time_window if time_window is not None else unit["date_range"],
        "missing_terms": missing_terms or [],
        "title_coverage": stats["title_coverage"],
        "abstract_coverage": stats["abstract_coverage"],
        "evidence": evidence,
        "suggested_fix": fix,
        "best_candidate": best_candidate,
    }


# ---------------------------------------------------------------------------
# Supplemental search
# ---------------------------------------------------------------------------

def evaluate_supplemental(refs, units, baseline_hits, records_by_id):
    sup_units = [u for u in units if u["phase"] == "supplemental"]
    if not sup_units:
        return {
            "performed": False,
            "note": "no supplemental queries were supplied; marginal gain cannot be measured and is not claimed",
            "marginal_gain": None,
            "denominator_fixed": True,
        }

    # The legacy/top-level gain remains a full-log measurement. A separate
    # at-stop view applies the saturation rule without discarding later evidence.
    hit_ids = set(baseline_hits)
    per_query, per_round = [], {}
    for unit in sup_units:
        unit_records = list(unit.get("record_ids", []))
        unit_index = {rid: records_by_id[rid] for rid in unit_records if rid in records_by_id}
        new_hits = []
        for ref in refs:
            if not ref["included"] or not ref["matchable"] or ref["ref_id"] in hit_ids:
                continue
            status, info, _best = match_ref(ref, [unit], unit_index)
            if status == "hit":
                new_hits.append(ref["ref_id"])
                hit_ids.add(ref["ref_id"])
        rno = unit["round"] if unit["round"] is not None else 1
        entry = {
            "query_id": unit["query_id"],
            "query": unit["query"],
            "source": unit["source"],
            "field": unit["field"],
            "date_range": unit["date_range"],
            "round": rno,
            "status": unit["status"],
            "new_hit_count": len(new_hits),
            "new_hits": new_hits,
            "cumulative_hits": len(hit_ids),
        }
        per_query.append(entry)
        round_row = per_round.setdefault(rno, {
            "round": rno, "new_hit_count": 0, "new_hits": [], "queries": [], "statuses": [],
        })
        round_row["new_hit_count"] += len(new_hits)
        round_row["new_hits"].extend(new_hits)
        round_row["queries"].append(unit["query_id"])
        round_row["statuses"].append(unit["status"])

    denominator = sum(1 for r in refs if r["included"] and r["matchable"])
    baseline_count = len(set(baseline_hits))
    before = baseline_count / denominator if denominator else None
    after = len(hit_ids) / denominator if denominator else None
    rounds = [per_round[k] for k in sorted(per_round)]
    for row in rounds:
        row["marginal_gain"] = (round(row["new_hit_count"] / denominator, 4)
                                if denominator else None)
        row["stop_evaluable"] = bool(denominator) and all(
            status in ("ok", "empty") for status in row["statuses"]
        )
        row["status"] = "ok" if all(status in ("ok", "empty") for status in row["statuses"]) else "partial"

    min_gain = 0.01
    stop_index = len(rounds) - 1
    stop = {
        "decision": "end_of_log",
        "at_round": rounds[-1]["round"] if rounds else None,
        "reason": "all supplied supplemental rounds were evaluated",
        "min_gain": min_gain,
        "gain_unit": "coverage_fraction",
        "gain_range": [0, 1],
        "stop_condition_met": False,
        "saturated": None,
        "saturation_status": "not_established_from_supplied_log",
    }
    for index, row in enumerate(rounds):
        if not row["stop_evaluable"]:
            continue
        gain = row["marginal_gain"]
        if gain == 0:
            stop_index = index
            stop.update({"decision": "stop", "at_round": row["round"],
                         "reason": "no_new_hits", "stop_condition_met": True})
            break
    # Preserve the best-scoring implementation's threshold semantics: after no
    # zero-gain stop, below_threshold is evaluated on total full-log gain, not
    # on an isolated early round. Failed rounds cannot establish either stop.
    if (stop["decision"] == "end_of_log" and before is not None and after is not None
            and after - before < min_gain and rounds
            and all(row["stop_evaluable"] for row in rounds)):
        stop_index = len(rounds) - 1
        stop.update({"decision": "stop", "at_round": rounds[-1]["round"],
                     "reason": "below_threshold", "stop_condition_met": True})
    if stop["decision"] == "end_of_log":
        if not denominator:
            stop["reason"] = "empty_denominator; saturation gain is undefined"
        elif not any(row["stop_evaluable"] for row in rounds):
            stop["reason"] = "no successful round was evaluable; failed rounds are not saturation"
        elif any(not row["stop_evaluable"] for row in rounds):
            stop["reason"] = "all supplied rounds evaluated; failed rounds were not treated as saturation"

    included_rounds = {row["round"] for row in rounds[:stop_index + 1]}
    queries_at_stop = [q for q in per_query if q["round"] in included_rounds]
    hits_at_stop = set(baseline_hits)
    for query in queries_at_stop:
        hits_at_stop.update(query["new_hits"])
    at_stop = len(hits_at_stop) / denominator if denominator else None
    absolute_at_stop = at_stop - before if at_stop is not None and before is not None else None
    relative_at_stop = (absolute_at_stop / (1 - before)
                        if absolute_at_stop is not None and before is not None and before < 1 else None)
    stop["evaluated_rounds"] = [row["round"] for row in rounds[:stop_index + 1]]
    stop["ignored_failed_rounds"] = [row["round"] for row in rounds if not row["stop_evaluable"]]

    absolute_gain = after - before if after is not None and before is not None else None
    relative_gain = (absolute_gain / (1 - before)
                     if absolute_gain is not None and before is not None and before < 1 else None)
    full_log = {
        "hits_after": len(hit_ids),
        "new_hits": sorted(hit_ids - set(baseline_hits)),
        "new_hit_count": len(hit_ids) - baseline_count,
        "coverage_before": round(before, 4) if before is not None else None,
        "coverage_after": round(after, 4) if after is not None else None,
        "absolute_gain": round(absolute_gain, 4) if absolute_gain is not None else None,
        "relative_gain": round(relative_gain, 4) if relative_gain is not None else None,
        "per_query": per_query,
        "per_round": rounds,
    }
    return {
        "performed": True,
        "per_query": per_query,
        "per_round": rounds,
        "new_hits": sorted(hit_ids - set(baseline_hits)),
        "new_hit_count": len(hit_ids) - baseline_count,
        "coverage_before": round(before, 4) if before is not None else None,
        "coverage_after": round(after, 4) if after is not None else None,
        "coverage_after_scope": "full_log",
        "absolute_gain": round(absolute_gain, 4) if absolute_gain is not None else None,
        "relative_gain": round(relative_gain, 4) if relative_gain is not None else None,
        "coverage_at_stop": round(at_stop, 4) if at_stop is not None else None,
        "hits_at_stop": len(hits_at_stop),
        "new_hits_at_stop": sorted(hits_at_stop - set(baseline_hits)),
        "new_hit_count_at_stop": len(hits_at_stop) - baseline_count,
        "absolute_gain_at_stop": round(absolute_at_stop, 4) if absolute_at_stop is not None else None,
        "relative_gain_at_stop": round(relative_at_stop, 4) if relative_at_stop is not None else None,
        "per_query_at_stop": queries_at_stop,
        "per_round_at_stop": rounds[:stop_index + 1],
        "full_log": full_log,
        "denominator_fixed": True,
        "denominator": denominator,
        "stop_rule": stop,
    }


_RECORD_BY_ID = {}


# ---------------------------------------------------------------------------
# Contract adapter
# ---------------------------------------------------------------------------

CONTRACT_CONTAINERS = ("required_fields", "fields", "properties", "required")
CONTRACT_ALIASES = {
    "caseid": "case_id",
    "records": "retrieval.records_index",
    "retrievedrecords": "retrieval.records_index",
    "retrievalrecords": "retrieval.records_index",
    "recordsindex": "retrieval.records_index",
    "recordcount": "retrieval.records",
    "match": "references",
    "matches": "references",
    "matching": "references",
    "matchresults": "references",
    "referencematches": "references",
    "perreferencematches": "references",
    "matchedreferences": "hits",
    "missedreferences": "missed",
    "omittedreferences": "eligible_missed",
    "omissions": "eligible_missed",
    "omissionanalysis": "miss_analysis",
    "unmatchablereferences": "unmatchable",
    "knownreferences": "reference_set",
    "querylog": "retrieval.queries",
    "searchlog": "retrieval.queries",
    "sourcestatus": "retrieval.source_status",
    "referencecount": "counts.reference_unique",
    "coverageratio": "coverage.coverage_matchable",
    "matchablecoverage": "coverage.coverage_matchable",
    "baselinecoverage": "coverage.baseline_coverage_matchable",
    "absolutegain": "coverage.absolute_gain",
}

ALIAS_PATTERNS = [
    (r"(?:^|_)case(?:_id)?$", "case_id"),
    (r"(?:^|_)(?:status|state)$", "status"),
    (r"categor|taxonom", "miss_categories"),
    (r"denominator|reference_set|(?<![a-z])known(?![a-z])", "reference_set"),
    (r"supplement|补检|(?<![a-z])rounds?(?![a-z])", "supplemental_search"),
    (r"quer|request|search_log", "retrieval.queries"),
    (r"(?<![a-z])(?:miss(?:ed|es|ing)?|omissions?|gaps?)(?![a-z])|漏", "miss_analysis"),
    (r"(?<![a-z])(?:hits?|match(?:ed|es|ing)?|found)(?![a-z])", "references"),
    (r"coverage|recall|percent", "coverage"),
    (r"(?<![a-z])(?:sources?|databases?)(?![a-z])", "sources"),
    (r"evidence|reason|justif", "evidence"),
    (r"uncertain|caveat|limitation", "uncertainty"),
    (r"count|stat", "counts"),
    (r"note|summary", "summary"),
]


def contract_fields(contract):
    """Yield requested fields without treating JSON Schema keywords as fields."""
    if not isinstance(contract, dict):
        return []
    rows = []
    schema_mode = "properties" in contract or "required" in contract
    if schema_mode:
        # Root title/description/$schema/additionalProperties/etc. describe the
        # schema; only properties and required name requested output members.
        properties = contract.get("properties")
        if isinstance(properties, dict):
            rows.extend((key, spec) for key, spec in properties.items() if isinstance(key, str))
        required = contract.get("required")
        if isinstance(required, list):
            rows.extend((key, None) for key in required if isinstance(key, str))
        elif isinstance(required, dict):  # legacy non-standard mapping
            rows.extend((key, spec) for key, spec in required.items() if isinstance(key, str))
    else:
        for key, spec in contract.items():
            if key in CONTRACT_CONTAINERS or key == "$schema":
                continue
            rows.append((key, spec))
        for container in ("required_fields", "fields"):
            value = contract.get(container)
            if isinstance(value, list):
                rows.extend((key, None) for key in value if isinstance(key, str))
            elif isinstance(value, dict):
                rows.extend((key, spec) for key, spec in value.items() if isinstance(key, str))
    seen, out = set(), []
    for key, spec in rows:
        if key not in seen:
            seen.add(key)
            out.append((key, spec))
    return out


def required_contract_fields(contract):
    if not isinstance(contract, dict):
        return []
    value = contract.get("required") if ("properties" in contract or "required" in contract) \
        else contract.get("required_fields")
    if isinstance(value, (list, dict)):
        return [key for key in value if isinstance(key, str)]
    return []


def contract_declared_type(spec) -> str:
    value = spec.get("type") if isinstance(spec, dict) else spec
    if isinstance(value, list):
        value = next((item for item in value if item != "null"), "")
    text = norm_space(value).lower().replace("-", "_")
    aliases = {"str": "string", "text": "string", "list": "array",
               "dict": "object", "mapping": "object", "int": "integer",
               "float": "number", "bool": "boolean"}
    first = text.split(None, 1)[0] if text else ""
    if first in aliases or first in ("string", "array", "object", "integer", "number", "boolean"):
        return aliases.get(first, first)
    return ""


def contract_type_matches(value, expected) -> bool:
    if not expected:
        return True
    if expected == "string":
        return isinstance(value, str)
    if expected == "array":
        return isinstance(value, list)
    if expected == "object":
        return isinstance(value, dict)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return (isinstance(value, (int, float)) and not isinstance(value, bool)
                and math.isfinite(value))
    if expected == "boolean":
        return isinstance(value, bool)
    return True


def coerce_contract_type(value, expected):
    """Conservative JSON-type adaptation; never hide an incompatible value."""
    if contract_type_matches(value, expected):
        return value, True
    try:
        if expected == "array" and isinstance(value, (tuple, set)):
            return list(value), True
        if expected == "object" and isinstance(value, list) and all(isinstance(v, dict) for v in value):
            id_key = next((key for key in ("record_id", "ref_id", "query_id")
                           if all(metadata_present(v.get(key)) for v in value)), None)
            if id_key:
                return {str(v[id_key]): v for v in value}, True
        if expected == "string" and isinstance(value, (str, int, float, bool)):
            return norm_space(value), True
        if expected == "integer" and not isinstance(value, bool):
            numeric = float(value)
            if math.isfinite(numeric) and numeric.is_integer():
                return int(numeric), True
        if expected == "number" and not isinstance(value, bool):
            converted = float(value)
            if math.isfinite(converted):
                return converted, True
        if expected == "boolean" and isinstance(value, (str, int)):
            text = norm_space(value).lower()
            if text in ("true", "yes", "1"):
                return True, True
            if text in ("false", "no", "0"):
                return False, True
    except (TypeError, ValueError, OverflowError):
        pass
    return value, False


def result_path(result, path):
    value = result
    for part in path.split("."):
        if not isinstance(value, dict) or part not in value:
            return None
        value = value[part]
    return value


def contract_target(key, result):
    if key in result:
        return key
    normalised = re.sub(r"[^a-z0-9]+", "", key.lower())
    if normalised in CONTRACT_ALIASES:
        return CONTRACT_ALIASES[normalised]
    low = key.lower()
    for pattern, candidate in ALIAS_PATTERNS:
        if re.search(pattern, low):
            return candidate
    return None


def apply_contract(contract, result):
    if contract is None:
        return None, {"present": False, "filled": {}, "unmapped": [], "required_unmapped": [],
                      "types": {}, "type_errors": []}
    if not isinstance(contract, dict):
        return contract, {"present": True, "filled": {}, "unmapped": [], "required_unmapped": [],
                          "types": {}, "type_errors": [], "note": "non-object contract echoed"}
    filled, unmapped, types, type_errors = {}, [], {}, []
    for key, spec in contract_fields(contract):
        target = contract_target(key, result)
        if target is None:
            result[key] = None
            unmapped.append(key)
            continue
        expected = contract_declared_type(spec)
        value, type_ok = coerce_contract_type(result_path(result, target), expected)
        result[key] = value
        filled[key] = target
        types[key] = {"declared": expected or "unspecified", "ok": type_ok}
        if not type_ok:
            type_errors.append({"key": key, "target": target, "expected": expected})
    required_unmapped = [key for key in required_contract_fields(contract) if key in unmapped]
    return contract, {"present": True, "filled": filled, "unmapped": unmapped,
                      "required_unmapped": required_unmapped,
                      "types": types, "type_errors": type_errors}


# ---------------------------------------------------------------------------
# Self-check
# ---------------------------------------------------------------------------

def self_check(result, refs, records):
    errors, warnings = [], []
    covered = [r["ref_id"] for r in refs]
    if len(covered) != len(set(covered)):
        errors.append("duplicate ref_id in the frozen set")
    hits = [r for r in refs if r["status"] == "hit"]
    if result["coverage"]["numerator"] != len(hits):
        errors.append("coverage numerator != number of hit references")
    denom = result["coverage"]["denominator_matchable"]
    if denom != sum(1 for r in refs if r["included"] and r["matchable"]):
        errors.append("coverage denominator is not derived from the frozen reference set")
    if result["coverage"]["numerator"] > denom:
        errors.append("coverage numerator exceeds denominator")
    expected_missed = {r["ref_id"] for r in refs
                       if r["included"] and r["matchable"] and r["status"] == "missed"}
    if set(result.get("missed") or []) != expected_missed:
        errors.append("missed differs from eligible matchable non-hits (legacy scope)")
    expected_eligible_missed = {r["ref_id"] for r in refs
                                if r["included"] and r["status"] in ("missed", "unmatchable")}
    if set(result.get("eligible_missed") or []) != expected_eligible_missed:
        errors.append("eligible_missed does not contain every eligible non-hit, including unmatchable")
    expected_baseline = {r["ref_id"] for r in refs
                         if r.get("baseline_status") == "missed"}
    if set(result.get("baseline_missed") or []) != expected_baseline:
        errors.append("baseline_missed differs from eligible matchable baseline non-hits (legacy scope)")
    expected_baseline_eligible = {r["ref_id"] for r in refs
                                  if r.get("baseline_status") in ("missed", "unmatchable")}
    if set(result.get("baseline_eligible_missed") or []) != expected_baseline_eligible:
        errors.append("baseline_eligible_missed does not contain every eligible baseline non-hit")
    if set(result.get("unmatchable") or []) != {
            r["ref_id"] for r in refs if r["included"] and not r["matchable"]}:
        errors.append("unmatchable list differs from eligible references without match metadata")
    expected_ratio = round(len(hits) / denom, 4) if denom else None
    if result["coverage"].get("coverage_matchable") != expected_ratio:
        errors.append("coverage_matchable does not equal numerator / denominator")
    for ref in refs:
        if ref["status"] == "hit" and not ref.get("matched_record_ids"):
            errors.append(f"{ref['ref_id']}: hit without matched_record_ids")
        if ref["status"] in ("missed", "unmatchable") and ref.get("miss_category") not in MISS_CATEGORIES:
            errors.append(f"{ref['ref_id']}: invalid miss category")
        if ref["status"] == "unmatchable" and ref.get("miss_category") != "unmatchable_reference":
            errors.append(f"{ref['ref_id']}: unmatchable eligible reference missing explicit omission")
    if result["counts"].get("reference_unique") != len(refs):
        errors.append("counts.reference_unique mismatch")
    if result["counts"].get("retrieved_records") != len(records):
        errors.append("counts.retrieved_records mismatch")
    for issue in (result.get("contract_compliance") or {}).get("type_errors", []):
        errors.append(f"contract field {issue.get('key')} is not {issue.get('expected')}")
    return {"ok": not errors, "errors": errors, "warnings": warnings, "checked_at": now_iso()}


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------

def run(case_path: Path, task_path: Path, out_dir: Path) -> dict:
    global _RECORD_BY_ID
    out_dir.mkdir(parents=True, exist_ok=True)
    task_text = read_text(task_path) if task_path.exists() else ""
    case, case_error = {}, ""
    if case_path.exists():
        try:
            case = load_json(case_path)
        except Exception as exc:  # noqa: BLE001
            case_error = f"case.json could not be parsed: {exc}"
    else:
        case_error = f"case.json not found: {case_path}"

    case_id = "unknown-case"
    if isinstance(case, dict):
        case_id = norm_space(pick(case, ("case_id", "caseId", "id", "name"))[0]) or "unknown-case"

    raw_refs, ref_meta = extract_reference_source(case if isinstance(case, dict) else {})
    refs = [normalize_reference(raw, i) for i, raw in enumerate(raw_refs)]
    refs, duplicate_groups = dedup_references(refs) if refs else ([], [])
    reference_hash = sha256_text(canonical_json(raw_refs))

    units, sources = extract_retrieval(case if isinstance(case, dict) else case)
    records = build_retrieval_records(units)
    _RECORD_BY_ID = {r["record_id"]: r for r in records}
    source_rows = source_status_rows(units, sources)

    # Baseline matching against main units only.
    main_units = [u for u in units if u["phase"] == "main"]
    baseline_hits = []
    for ref in refs:
        if ref["status"] == "ineligible":
            ref["baseline_status"] = "ineligible"
            continue
        if ref["status"] == "unmatchable":
            ref["baseline_status"] = "unmatchable"
            continue
        status, info, best_candidate = match_ref(ref, main_units, _RECORD_BY_ID)
        ref["status"] = status
        ref["baseline_status"] = status
        ref["matched_record_ids"] = info.get("matched_record_ids", [])
        ref["match_method"] = info.get("match_method", "")
        ref["match_confidence"] = info.get("match_confidence", 0.0)
        ref["needs_review"] = info.get("needs_review", False)
        ref["matched_source"] = info.get("matched_source", "")
        ref["matched_query_id"] = info.get("matched_query_id", "")
        ref["best_candidate"] = best_candidate
        if status == "hit":
            baseline_hits.append(ref["ref_id"])

    # Attribute every baseline miss before supplemental search, so the omission
    # analysis is not erased when a later round fills the gap.
    # Baseline attribution must not inherit a failure that occurred only in a
    # later supplemental phase (or a supplemental failure for an otherwise
    # successful main-phase source of the same name).
    main_raw_sources = [s for s in sources if s.get("phase", "main") == "main"]
    main_source_rows = source_status_rows(main_units, main_raw_sources)
    baseline_matchable_misses = [ref for ref in refs if ref.get("baseline_status") == "missed"]
    baseline_unmatchable = [ref for ref in refs if ref.get("baseline_status") == "unmatchable"]
    baseline_misses = [ref for ref in refs
                       if ref.get("baseline_status") in ("missed", "unmatchable")]
    miss_analysis = []
    for ref in baseline_misses:
        miss = (unmatchable_miss(ref) if ref.get("baseline_status") == "unmatchable"
                else attribute_miss(ref, main_units, main_source_rows, ref.get("best_candidate")))
        miss["resolved_by_supplemental"] = False
        miss["resolved_by_query_id"] = ""
        miss_analysis.append(miss)
        ref["miss_category"] = miss["category"]
        ref["miss_evidence"] = miss["evidence"]
        ref["miss_query_id"] = miss["query_id"]
    miss_by_ref = {m["ref_id"]: m for m in miss_analysis}

    supplemental = evaluate_supplemental(refs, units, baseline_hits, _RECORD_BY_ID)

    # Re-match any reference hit only by supplemental records.
    resolved = []
    if supplemental.get("performed"):
        for ref in refs:
            if ref["status"] == "hit":
                continue
            if ref["status"] in ("ineligible", "unmatchable"):
                continue
            status, info, best_candidate = match_ref(ref, units, _RECORD_BY_ID)
            if status == "hit":
                ref["status"] = "hit"
                ref["matched_record_ids"] = info.get("matched_record_ids", [])
                ref["match_method"] = info.get("match_method", "")
                ref["match_confidence"] = info.get("match_confidence", 0.0)
                ref["needs_review"] = info.get("needs_review", False)
                ref["matched_source"] = info.get("matched_source", "")
                ref["matched_query_id"] = info.get("matched_query_id", "")
                ref["via_supplemental"] = True
                resolved.append(ref["ref_id"])
                if ref["ref_id"] in miss_by_ref:
                    miss_by_ref[ref["ref_id"]]["resolved_by_supplemental"] = True
                    miss_by_ref[ref["ref_id"]]["resolved_by_query_id"] = info.get("matched_query_id", "")

    refs.sort(key=lambda r: r["raw_index"])

    total_unique = len(refs)
    ineligible = [r for r in refs if r["status"] == "ineligible"]
    eligible = [r for r in refs if r["status"] != "ineligible"]
    unmatchable = [r for r in eligible if not r["matchable"]]
    matchable = [r for r in eligible if r["matchable"]]
    hits = [r for r in matchable if r["status"] == "hit"]
    matchable_missed = [r for r in matchable if r["status"] == "missed"]
    # Legacy top-level missed lists/counts remain matchable-only. The explicit
    # eligible_* extensions additionally retain every unmatchable omission.
    missed = matchable_missed
    eligible_missed = [r for r in eligible if r["status"] in ("missed", "unmatchable")]
    denom = len(matchable)
    denom_eligible = len(eligible)
    coverage = {
        "numerator": len(hits),
        "baseline_numerator": len(baseline_hits),
        "denominator_matchable": denom,
        "denominator_eligible": denom_eligible,
        "denominator_total": total_unique,
        "coverage_matchable": round(len(hits) / denom, 4) if denom else None,
        "baseline_coverage_matchable": round(len(baseline_hits) / denom, 4) if denom else None,
        "coverage_eligible": round(len(hits) / denom_eligible, 4) if denom_eligible else None,
        "coverage_all": round(len(hits) / total_unique, 4) if total_unique else None,
        "absolute_gain": round((len(hits) - len(baseline_hits)) / denom, 4) if denom else None,
        "missed_count": len(missed),
        "matchable_missed_count": len(matchable_missed),
        "eligible_missed_count": len(eligible_missed),
        "baseline_missed_count": len(baseline_matchable_misses),
        "baseline_matchable_missed_count": len(baseline_matchable_misses),
        "baseline_eligible_missed_count": len(baseline_misses),
        "resolved_by_supplemental": len(resolved),
        "unmatchable_count": len(unmatchable),
        "ineligible_count": len(ineligible),
        "missed_scope": "eligible matchable references (legacy top-level missed)",
        "omission_scope": "all eligible references, including unmatchable",
        "denominator_origin": "frozen reference set supplied in case.json",
        "denominator_retrieval_dependent": False,
        "reference_set_sha256": reference_hash,
    }
    miss_counts = {category: sum(1 for m in miss_analysis if m["category"] == category) for category in MISS_CATEGORIES}
    miss_counts = {k: v for k, v in miss_counts.items() if v}

    failed_sources = [s for s in source_rows if s["status"] not in ("ok", "empty")]
    if case_error:
        status = "error"
    elif not refs:
        status = "partial" if records or any(
            s["status"] not in ("ok", "empty") for s in source_rows
        ) else "empty"
    elif not units:
        status = "partial"
    elif failed_sources or unmatchable:
        status = "partial"
    else:
        status = "ok"

    counts = {
        "reference_total_raw": len(raw_refs),
        "reference_unique": total_unique,
        "reference_duplicates": len(raw_refs) - total_unique,
        "reference_ineligible": len(ineligible),
        "reference_eligible": denom_eligible,
        "reference_unmatchable": len(unmatchable),
        "reference_matchable": denom,
        "reference_hits": len(hits),
        "reference_missed": len(missed),
        "reference_matchable_missed": len(matchable_missed),
        "reference_eligible_missed": len(eligible_missed),
        "reference_missed_baseline": len(baseline_matchable_misses),
        "reference_matchable_missed_baseline": len(baseline_matchable_misses),
        "reference_eligible_missed_baseline": len(baseline_misses),
        "reference_resolved_by_supplemental": len(resolved),
        "retrieved_records": len(records),
        "retrieval_units": len(units),
        "retrieval_unparsed": sum(1 for u in units if u["status"] == "unparsed"),
        "queries": len({u["query_id"] for u in units if u["query_id"]}),
        "sources": len(source_rows),
        "sources_failed": len(failed_sources),
        "supplemental_queries": sum(1 for u in units if u["phase"] == "supplemental"),
        "supplemental_new_hits": supplemental.get("new_hit_count", 0),
    }

    evidence = []
    for miss in miss_analysis:
        suffix = f"; resolved by {miss['resolved_by_query_id']}" if miss.get("resolved_by_supplemental") else ""
        evidence.append({
            "claim": f"{miss['ref_id']} baseline miss: {miss['category']}{suffix}",
            "source": str(case_path),
            "locator": f"query={miss['query_id'] or '-'} field={miss['field'] or '-'} source={miss['source'] or '-'}",
        })
    for ref in refs:
        if ref["status"] == "hit":
            evidence.append({
                "claim": f"{ref['ref_id']} hit by {ref['match_method']} ({ref['match_confidence']:.2f})",
                "source": str(case_path),
                "locator": "reference:" + ref["ref_id"] + " records:" + ",".join(ref["matched_record_ids"]),
            })
        elif ref["status"] == "missed":
            evidence.append({
                "claim": f"{ref['ref_id']} missed: {ref['miss_category']}",
                "source": str(case_path),
                "locator": f"query={ref.get('miss_query_id') or '-'} field={ref.get('miss_category')}",
            })
    for src in failed_sources:
        evidence.append({
            "claim": f"source {src['source']} status={src['status']}: {src['error']}",
            "source": str(case_path),
            "locator": f"retrieval/sources/{src['source']}",
        })
    if supplemental.get("performed"):
        for q in supplemental["per_query"]:
            evidence.append({
                "claim": f"supplemental query {q['query_id']} added {q['new_hit_count']} reference(s)",
                "source": str(case_path),
                "locator": f"supplemental/{q['query_id']}",
            })

    missing = []
    if not refs:
        missing.append("reference_set: no frozen reference set supplied; coverage denominator unavailable")
    if not units:
        missing.append("retrieval: no retrieved records or query log supplied")
    for ref in unmatchable:
        missing.append(f"{ref['ref_id']}: no title and no DOI/PMID/arXiv id; cannot be matched")
    for field in ("year", "doi"):
        n = sum(1 for r in refs if not r.get(field))
        if n:
            missing.append(f"reference {field}: missing on {n}/{len(refs)} reference(s)")
    for src in failed_sources:
        missing.append(f"source unavailable: {src['source']} ({src['status']})")

    uncertainty = []
    if refs:
        uncertainty.append(
            "Coverage uses the frozen reference set as the denominator; it is not derived from the retrieval results."
        )
        uncertainty.append(
            f"Primary coverage is {len(hits)}/{denom} over matchable eligible references; "
            f"conservative coverage over all eligible references is {len(hits)}/{denom_eligible}."
        )
    if unmatchable:
        uncertainty.append(f"{len(unmatchable)} eligible reference(s) lack a title and identifiers and cannot be matched by any rule.")
    if failed_sources:
        uncertainty.append("At least one retrieval source failed; its missing records are not evidence that the references do not exist.")
    if not supplemental.get("performed"):
        uncertainty.append("No supplemental search was supplied; no marginal-gain improvement is claimed.")
    else:
        uncertainty.append("Supplemental marginal gain is measured against the same fixed denominator, not a new one.")
        uncertainty.append("Supplemental coverage_after is the full supplied log; coverage_at_stop applies the stop rule. Failed rounds cannot stop as saturation, and a zero/low-gain stopping rule never proves exhaustive saturation.")
    if any(ref["needs_review"] for ref in refs):
        uncertainty.append("Some matches rely on fuzzy title/author/year evidence and are marked needs_review.")
    uncertainty.append("Matching is lexical; translated titles, severe abbreviations and semantic paraphrases may be missed.")
    uncertainty.append("This is not a global recall estimate: it measures coverage of the supplied reference set by the supplied retrieval log.")

    if not refs and not records:
        uncertainty = ["No reference set and no retrieved records were supplied; no coverage can be computed."]

    result = {
        "case_id": case_id,
        "challenge_id": CHALLENGE_ID,
        "skill_version": VERSION,
        "status": status,
        "output_contract": None,
        "summary": "",
        "research_question": norm_space(pick(case, ("research_question", "question", "topic", "objective"))[0])
        if isinstance(case, dict) else "",
        "reference_set": {
            "source": ref_meta.get("review_title") or ref_meta.get("source") or ref_meta.get("container", ""),
            "frozen_at": ref_meta.get("frozen_at") or ref_meta.get("as_of") or "",
            "sha256": reference_hash,
            "total_raw": len(raw_refs),
            "unique": total_unique,
            "duplicates": len(raw_refs) - total_unique,
            "duplicate_groups": duplicate_groups,
            "ineligible": [{"ref_id": r["ref_id"], "reason": r["ineligible_reason"]} for r in ineligible],
            "eligible": denom_eligible,
            "unmatchable": [r["ref_id"] for r in unmatchable],
            "matchable": denom,
            "denominator": {
                "matchable": denom,
                "eligible": denom_eligible,
                "total": total_unique,
                "origin": "frozen reference set supplied in case.json",
                "retrieval_dependent": False,
            },
        },
        "counts": counts,
        "coverage": coverage,
        "miss_categories": miss_counts,
        "miss_analysis": miss_analysis,
        "references": refs,
        "hits": [r["ref_id"] for r in hits],
        "missed": [r["ref_id"] for r in missed],
        "eligible_missed": [r["ref_id"] for r in eligible_missed],
        "baseline_missed": [r["ref_id"] for r in baseline_matchable_misses],
        "baseline_eligible_missed": [r["ref_id"] for r in baseline_misses],
        "resolved_by_supplemental": resolved,
        "unmatchable": [r["ref_id"] for r in unmatchable],
        "ineligible": [r["ref_id"] for r in ineligible],
        "retrieval": {
            "records_raw": sum(len(u["records"]) for u in units),
            "records": len(records),
            "units": [{
                "query_id": u["query_id"], "query": u["query"], "source": u["source"],
                "field": u["field"], "date_range": u["date_range"], "phase": u["phase"],
                "round": u["round"], "status": u["status"], "records": len(u["records"]),
                "error": u["error"],
            } for u in units],
            "queries": [q for q in unique_keep_order([{
                "query_id": u["query_id"], "query": u["query"], "source": u["source"],
                "field": u["field"], "date_range": u["date_range"], "phase": u["phase"],
            } for u in units])],
            "source_status": source_rows,
            "records_index": [{
                "record_id": r["record_id"], "title": r["title"], "doi": r["doi"],
                "pmid": r["pmid"], "arxiv_id": r["arxiv_id"], "year": r["year"],
                "source": r["source"], "query_id": r["query_id"], "phase": r["phase"],
            } for r in records],
        },
        "supplemental_search": supplemental,
        "evidence": evidence,
        "uncertainty": unique_keep_order(uncertainty),
        "missing": missing,
        "sources": [{
            "path": str(case_path),
            "sha256": file_sha256(case_path),
            "status": ("error" if case_error and case_path.exists() else
                       ("ok" if case_path.exists() else "missing")),
            "bytes": case_path.stat().st_size if case_path.exists() else 0,
        }],
        "task_brief": norm_space(task_text)[:800],
        "task_sha256": file_sha256(task_path) if task_path.exists() else "",
        "parameters": {
            "match_order": ["exact_doi", "exact_pmid", "exact_arxiv", "title_author_year_exact",
                            "title_author_year_fuzzy", "title_only_needs_review"],
            "title_fuzzy_threshold": 0.92,
            "year_tolerance": 1,
            "supplemental_min_gain": 0.01,
            "denominator_fixed": True,
        },
        "notes": "",
        "change_records": [{
            "at": now_iso(), "action": "run", "version": VERSION,
            "detail": f"references={len(refs)} eligible={denom_eligible} hits={len(hits)} records={len(records)}",
        }],
        "artifacts": [],
        "contract_compliance": {},
        "validation": {},
    }

    if case_error:
        result["uncertainty"].insert(0, case_error)
        result["missing"].insert(0, "case.json")

    # Artifacts
    artifacts = []
    matrix_path = out_dir / "coverage_matrix.csv"
    with matrix_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["ref_id", "title", "year", "doi", "status", "match_method", "matched_record_ids",
                         "miss_category", "miss_query_id", "match_confidence", "needs_review"])
        for r in refs:
            writer.writerow([r["ref_id"], r["title"], r["year"] or "", r["doi"], r["status"],
                             r["match_method"], "; ".join(r["matched_record_ids"]),
                             r["miss_category"], r.get("miss_query_id", ""),
                             f"{r['match_confidence']:.2f}", r["needs_review"]])
    artifacts.append({"path": str(matrix_path), "kind": "text/csv", "sha256": file_sha256(matrix_path)})

    miss_path = out_dir / "misses.md"
    lines = [
        "# Coverage and omission report",
        "",
        f"Case: `{case_id}`  |  Status: `{status}`",
        "",
        f"Coverage: **{coverage['numerator']}/{coverage['denominator_matchable']}** "
        f"({(coverage['coverage_matchable'] or 0):.1%}) over matchable eligible references; "
        f"{coverage['numerator']}/{coverage['denominator_eligible']} over all eligible references. "
        f"Denominator: frozen reference set ({coverage['reference_set_sha256'][:12]}…), never the retrieval results.",
        "",
        "## Miss categories",
        "",
        "| Category | Count |",
        "|---|---:|",
    ]
    for category in MISS_CATEGORIES:
        if miss_counts.get(category):
            lines.append(f"| {category} | {miss_counts[category]} |")
    if not miss_counts:
        lines.append("| — | 0 |")
    lines += ["", "## Missed references", "",
              "| Reference | Year | Category | Query | Field | Source | Window | Evidence |",
              "|---|---:|---|---|---|---|---|---|"]
    for m in miss_analysis:
        lines.append(f"| {m['ref_id']} | {m['year'] or '-'} | {m['category']} | {m['query_id'] or '-'} | "
                     f"{m['field'] or '-'} | {m['source'] or '-'} | {m['time_window'] or '-'} | {m['evidence'][:100]} |")
    lines += ["", "## Supplemental search", ""]
    if supplemental.get("performed"):
        lines += ["| Query | Round | New hits | Cumulative |", "|---|---:|---:|---:|"]
        for q in supplemental["per_query"]:
            lines.append(f"| {q['query_id']} | {q['round']} | {q['new_hit_count']} | {q['cumulative_hits']} |")
        def pct(value):
            return f"{value:.1%}" if value is not None else "n/a (empty denominator)"

        lines += ["", f"Coverage before: {pct(supplemental['coverage_before'])}; "
                      f"at stop: {pct(supplemental['coverage_at_stop'])}; "
                      f"full log: {pct(supplemental['coverage_after'])}; "
                      f"full-log absolute gain: {pct(supplemental['absolute_gain'])}. "
                      f"Stop rule: {supplemental['stop_rule']['reason']}."]
    else:
        lines.append("No supplemental queries supplied; no marginal gain is claimed.")
    lines += ["", "## Limits", ""] + [f"- {u}" for u in result["uncertainty"]]
    miss_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    artifacts.append({"path": str(miss_path), "kind": "text/markdown", "sha256": file_sha256(miss_path)})

    result["artifacts"] = artifacts
    contract = case.get("output_contract") if isinstance(case, dict) else None
    result["output_contract"], result["contract_compliance"] = apply_contract(contract, result)
    result["notes"] = (
        f"Frozen reference set: {total_unique} unique ({denom_eligible} eligible, {denom} matchable). "
        f"Coverage {len(hits)}/{denom} = {coverage['coverage_matchable']}. "
        f"{len(missed)} matchable missed; {len(eligible_missed)} eligible omissions "
        f"across {len(miss_counts)} categor(ies); "
        f"supplemental gain: {supplemental.get('absolute_gain') if supplemental.get('performed') else 'not measured'}."
    )
    result["summary"] = result["notes"]
    result["validation"] = self_check(result, refs, records)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description="Coverage and omission analysis against a frozen reference set.")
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
        "references": result["counts"].get("reference_unique", 0),
        "hits": result["coverage"].get("numerator", 0),
        "denominator": result["coverage"].get("denominator_matchable", 0),
        "coverage": result["coverage"].get("coverage_matchable"),
        "missed": result["coverage"].get("missed_count", 0),
        "out": str(out_dir / "result.json"),
        "validation_ok": result.get("validation", {}).get("ok"),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
