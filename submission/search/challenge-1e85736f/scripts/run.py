#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Incremental literature tracking: snapshots, version chains, alerts.

Reads ``/input/case.json`` with a subscription configuration, a previous and a
current snapshot (or a single windowed snapshot), computes new / updated /
retracted / unchanged / absent works, builds version chains, applies alert
suppression, and writes a replayable ``/app/output/result.json``.

Standard library only.  No network calls, no credentials, no invented records.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

VERSION = "1.1.0"
CHALLENGE_ID = "challenge-1e85736f"

TITLE_KEYS = ("title", "article_title", "paper_title", "document_title", "display_name")
ABSTRACT_KEYS = ("abstract", "summary", "abstract_text", "description")
YEAR_KEYS = ("year", "publication_year", "published_year", "pub_year")
DOI_KEYS = ("doi", "DOI", "paper_doi")
ARXIV_KEYS = ("arxiv_id", "arxiv", "arxivId", "eprint", "eprint_id")
PMID_KEYS = ("pmid", "pubmed_id", "PMID")
VENUE_KEYS = ("venue", "journal", "journal_name", "journal_title", "container_title",
              "source_title", "publication")
AUTHOR_KEYS = ("authors", "author", "creators", "author_list", "byline", "authorString")
TYPE_KEYS = ("publication_type", "article_type", "type", "document_type", "doc_type")
STATUS_KEYS = ("status", "publication_status", "record_status", "update_type", "notice_type")
VERSION_KEYS = ("version", "version_number", "revision", "edition", "version_label")
ID_KEYS = ("record_id", "id", "paper_id", "item_id", "uid", "_map_id")

ENTRY_DATE_KEYS = ("added_at", "added_date", "indexed_date", "indexed_at", "created_at",
                   "created_date", "entry_date", "first_seen", "date_added", "import_date")
UPDATE_DATE_KEYS = ("updated_at", "update_date", "last_updated", "modified_at", "revised_at")
PUB_DATE_KEYS = ("publication_date", "published", "issued", "print_date", "pub_date", "date",
                 "year")
RELATION_KEYS = ("is_version_of", "version_of", "predecessor", "predecessor_doi",
                 "predecessor_id", "updates", "supersedes", "superseded_by",
                 "related", "relations", "relation", "same_as")

SNAPSHOT_LIST_KEYS = ("records", "items", "results", "papers", "data", "entries", "documents")

RETRACT_CUES = ("retracted", "retraction", "withdrawn", "withdrawal", "撤稿")
CORRECTION_CUES = ("correction", "erratum", "corrigendum", "更正", "勘误")
CONCERN_CUES = ("expression of concern", "concern")
PREPRINT_CUES = ("preprint", "biorxiv", "medrxiv", "chemrxiv", "arxiv", "research square", "ssrn")
PREPRINT_DOI_PREFIXES = ("10.1101/", "10.21203/", "10.48550/", "10.2139/")

SEVERITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3}
ROLE_RANK = {"preprint": 0, "published": 1, "correction": 2, "retraction": 3, "other": 4}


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


def flatten_refs(value):
    if value is None:
        return []
    if isinstance(value, str):
        return [norm_space(value)] if norm_space(value) else []
    if isinstance(value, list):
        out = []
        for item in value:
            out.extend(flatten_refs(item))
        return out
    if isinstance(value, dict):
        out = []
        for key in ("doi", "id", "identifier", "arxiv", "pmid", "url", "value"):
            if key in value:
                out.extend(flatten_refs(value[key]))
        return out
    return [norm_space(value)]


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


def norm_type(raw) -> str:
    text = norm_space(raw).lower()
    if not text:
        return "unknown"
    if "preprint" in text or "posted-content" in text or "working paper" in text:
        return "preprint"
    if "systematic review" in text or "meta-analysis" in text:
        return "systematic_review"
    if "review" in text:
        return "review"
    if "randomized" in text or "randomised" in text or "clinical trial" in text:
        return "rct"
    if "conference" in text or "proceedings" in text:
        return "conference_paper"
    if "editorial" in text or "erratum" in text or "correction" in text or "retraction" in text:
        return "editorial"
    if "journal" in text or "article" in text or "research" in text:
        return "journal_article"
    return "other"


def norm_status(raw, raw_rec: dict) -> str:
    text = norm_space(raw).lower()
    blob = f"{text} {norm_space(pick(raw_rec, ('title', 'abstract', 'notes'))[0]).lower()}"
    if raw_rec.get("is_retracted") or raw_rec.get("retracted") is True:
        return "retracted"
    if any(cue in text for cue in RETRACT_CUES) or (("retract" in blob or "撤稿" in blob)):
        return "retracted"
    if any(cue in text for cue in CORRECTION_CUES):
        return "correction"
    if any(cue in text for cue in CONCERN_CUES):
        return "expression_of_concern"
    if text in ("preprint", "posted"):
        return "preprint"
    if text in ("published", "active", "valid", "current"):
        return "published"
    if text in ("", "unknown"):
        return "unknown"
    return "published"


def title_similarity(a: str, b: str) -> float:
    import difflib
    a, b = norm_title(a), norm_title(b)
    if not a or not b:
        return 0.0
    seq = difflib.SequenceMatcher(None, a, b).ratio()
    ta = set(re.findall(r"[A-Za-z][A-Za-z0-9\-]{1,}|[\u4e00-\u9fff]{2,}", a))
    tb = set(re.findall(r"[A-Za-z][A-Za-z0-9\-]{1,}|[\u4e00-\u9fff]{2,}", b))
    jac = len(ta & tb) / len(ta | tb) if (ta | tb) else 0.0
    return round(max(seq, jac), 4)


# ---------------------------------------------------------------------------
# Dates and timezone
# ---------------------------------------------------------------------------

def load_tz(name: str):
    name = norm_space(name) or "UTC"
    try:
        return ZoneInfo(name), name, ""
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        try:
            return ZoneInfo("UTC"), "UTC", f"timezone {name!r} is unavailable; UTC was used"
        except Exception:  # pragma: no cover - zoneinfo always has UTC
            return timezone.utc, "UTC", f"timezone {name!r} is unavailable; fixed UTC offset was used"


def parse_dt(value, tz):
    """Return (aware datetime or None, precision)."""
    if value in (None, "", [], {}):
        return None, ""
    if isinstance(value, (int, float)):
        year = int(value)
        if 1800 <= year <= 2100:
            return datetime(year, 1, 1, tzinfo=tz), "year"
        return None, ""
    if isinstance(value, (list, tuple)) and value and all(isinstance(x, (int, float)) for x in value):
        parts = [int(x) for x in value]
        while len(parts) < 3:
            parts.append(1)
        try:
            precision = "year" if len(value) == 1 else ("date" if len(value) == 2 else "datetime")
            return datetime(parts[0], parts[1], parts[2], tzinfo=tz), precision
        except ValueError:
            return None, ""
    text = norm_space(value)
    text = re.sub(r"(\d{4})\u5e74(\d{1,2})\u6708(\d{1,2})\u65e5", r"\1-\2-\3", text)
    text = re.sub(r"(\d{4})\u5e74(\d{1,2})\u6708", r"\1-\2-01", text)
    precision = "datetime" if re.search(r"\d{1,2}:\d{2}", text) else ("date" if re.search(r"\d{4}[-/]\d{1,2}[-/]\d{1,2}", text) else "year")
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        dt = None
        for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%m/%d/%Y", "%Y-%m-%d %H:%M:%S",
                    "%Y-%m-%dT%H:%M:%S", "%Y-%m", "%Y"):
            try:
                dt = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
        if dt is None:
            year = parse_year(text)
            if year:
                return datetime(year, 1, 1, tzinfo=tz), "year"
            return None, ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    return dt.astimezone(tz), precision


def iso(dt) -> str:
    return dt.isoformat() if dt else ""


# ---------------------------------------------------------------------------
# Snapshot adapter
# ---------------------------------------------------------------------------

def looks_like_records(value) -> bool:
    if not isinstance(value, list) or not value:
        return False
    dicts = [x for x in value if isinstance(x, dict)]
    if len(dicts) < max(1, int(0.6 * len(value))):
        return False
    return any(any(k in d for k in TITLE_KEYS + DOI_KEYS + ARXIV_KEYS) for d in dicts)


def dict_of_records(value) -> bool:
    if not isinstance(value, dict) or not value:
        return False
    vals = list(value.values())
    return all(isinstance(v, dict) for v in vals) and any(
        any(k in v for k in TITLE_KEYS + DOI_KEYS + ARXIV_KEYS) for v in vals
    )


def snapshot_records(value):
    """Return (records, meta) for a snapshot in any common shape."""
    if value is None:
        return [], {}
    if isinstance(value, list):
        if looks_like_records(value):
            return [dict(x) for x in value if isinstance(x, dict)], {}
        if len(value) == 2 and all(looks_like_records(x) for x in value):
            return [dict(x) for x in value[0] + value[1] if isinstance(x, dict)], {}
        return [], {}
    if not isinstance(value, dict):
        return [], {}
    for key in SNAPSHOT_LIST_KEYS:
        item = value.get(key)
        if looks_like_records(item):
            meta = {k: v for k, v in value.items() if k != key}
            return [dict(x) for x in item if isinstance(x, dict)], meta
        if dict_of_records(item):
            meta = {k: v for k, v in value.items() if k != key}
            records = []
            for map_id, rec in item.items():
                out = dict(rec)
                out.setdefault("_map_id", str(map_id))
                records.append(out)
            return records, meta
        if isinstance(item, list) and not item:
            meta = {k: v for k, v in value.items() if k != key}
            return [], meta
    if dict_of_records(value):
        records = []
        for map_id, rec in value.items():
            out = dict(rec)
            out.setdefault("_map_id", str(map_id))
            records.append(out)
        return records, {}
    if any(k in value for k in TITLE_KEYS + DOI_KEYS + ARXIV_KEYS):
        return [dict(value)], {}
    return [], {}


def extract_snapshots(case):
    """Return records/metadata plus source and explicit snapshot-presence tags.

    Presence is deliberately independent of record count: an explicitly empty
    current snapshot is a successful empty retrieval, whereas a missing current
    snapshot is a retrieval failure and must not produce ``status=ok``.
    """
    prev, cur, prev_meta, cur_meta = [], [], {}, {}
    tags = {"source": "", "previous_present": False, "current_present": False}
    if isinstance(case, dict):
        snap = case.get("snapshots") or case.get("snapshot_pair") or case.get("incremental")
        if isinstance(snap, dict):
            prev, prev_meta = snapshot_records(snap.get("previous") or snap.get("prev") or snap.get("before"))
            cur, cur_meta = snapshot_records(snap.get("current") or snap.get("curr") or snap.get("after"))
            tags["source"] = "snapshots"
            tags["previous_present"] = any(k in snap and snap.get(k) is not None for k in ("previous", "prev", "before"))
            tags["current_present"] = any(k in snap and snap.get(k) is not None for k in ("current", "curr", "after"))
        elif isinstance(snap, list) and len(snap) >= 2:
            prev, prev_meta = snapshot_records(snap[0])
            cur, cur_meta = snapshot_records(snap[1])
            tags["source"] = "snapshots-list"
            tags["previous_present"] = snap[0] is not None
            tags["current_present"] = snap[1] is not None
        if not prev and not cur:
            for key in ("previous_snapshot", "previous_records", "snapshot_previous", "previous"):
                if key in case:
                    prev, prev_meta = snapshot_records(case.get(key))
                    tags["previous_present"] = case.get(key) is not None
                    tags["source"] = key
                    break
            for key in ("current_snapshot", "current_records", "snapshot_current", "current"):
                if key in case:
                    cur, cur_meta = snapshot_records(case.get(key))
                    tags["current_present"] = case.get(key) is not None
                    tags["source"] = (tags["source"] + "+" + key).strip("+")
                    break
        if not prev and not cur:
            # records tagged by a snapshot field
            raw, _ = snapshot_records(case.get("records") or case.get("items"))
            tagged = [r for r in raw if norm_space(pick(r, ("snapshot", "snapshot_role", "batch"))[0]).lower() in ("previous", "prev", "before", "current", "curr", "after")]
            if tagged:
                for r in tagged:
                    role = norm_space(pick(r, ("snapshot", "snapshot_role", "batch"))[0]).lower()
                    if role in ("previous", "prev", "before"):
                        prev.append(r)
                        tags["previous_present"] = True
                    else:
                        cur.append(r)
                        tags["current_present"] = True
                tags["source"] = "snapshot-tagged-records"
            elif raw or any(k in case and case.get(k) is not None for k in ("records", "items")):
                cur = raw
                tags["current_present"] = True
                tags["source"] = "single-snapshot"
    elif isinstance(case, list):
        if len(case) == 2 and all(looks_like_records(x) for x in case):
            prev, _ = snapshot_records(case[0])
            cur, _ = snapshot_records(case[1])
            tags["source"] = "two-lists"
            tags["previous_present"] = True
            tags["current_present"] = True
        else:
            cur, _ = snapshot_records(case)
            tags["source"] = "list"
            tags["current_present"] = True
    return prev, prev_meta, cur, cur_meta, tags


def extract_window(case):
    window, timezone_name = {}, "UTC"
    if isinstance(case, dict):
        sub = case.get("subscription") if isinstance(case.get("subscription"), dict) else {}
        for candidate in (case.get("window"), case.get("time_window"), case.get("date_range"),
                          sub.get("window"), sub.get("time_window")):
            if isinstance(candidate, dict):
                window = candidate
                break
            if isinstance(candidate, list) and len(candidate) == 2:
                window = {"start": candidate[0], "end": candidate[1]}
                break
        start = (window.get("start") or window.get("from") or window.get("begin")
                 or case.get("window_start") or case.get("start_date"))
        end = (window.get("end") or window.get("to") or window.get("until")
               or case.get("window_end") or case.get("end_date"))
        timezone_name = (window.get("timezone") or window.get("tz") or case.get("timezone")
                         or case.get("time_zone") or sub.get("timezone") or sub.get("tz") or "UTC")
        label = window.get("label") or case.get("window_label") or ""
    elif isinstance(case, list):
        start = end = None
        label = ""
    else:
        start = end = None
        label = ""
    tz, tz_name, tz_warning = load_tz(norm_space(timezone_name))
    if isinstance(start, dict):
        start = start.get("value") or start.get("date") or start.get("start")
    if isinstance(end, dict):
        end = end.get("value") or end.get("date") or end.get("end")
    start_dt, start_precision = parse_dt(start, tz) if start is not None else (None, "")
    end_dt, end_precision = parse_dt(end, tz) if end is not None else (None, "")
    start = start if start is not None else None
    end = end if end is not None else None
    return {
        "label": norm_space(label),
        "start_raw": start,
        "end_raw": end,
        "start": iso(start_dt),
        "end": iso(end_dt),
        "start_dt": start_dt,
        "end_dt": end_dt,
        "timezone": tz_name,
        "timezone_requested": norm_space(timezone_name),
        "timezone_warning": tz_warning,
        "boundary_rule": "[start, end)",
        "start_precision": start_precision,
        "end_precision": end_precision,
        "provided": start_dt is not None or end_dt is not None,
        "valid": not (start_dt and end_dt and end_dt <= start_dt),
        "tz": tz,
    }


def in_window(dt, window):
    if dt is None:
        return None
    if not window["provided"]:
        return True
    if window["start_dt"] and dt < window["start_dt"]:
        return False
    if window["end_dt"] and dt >= window["end_dt"]:
        return False
    return True


# ---------------------------------------------------------------------------
# Record normalisation
# ---------------------------------------------------------------------------

def normalize_record(raw: dict, snapshot: str, index: int, tz) -> dict:
    ids = raw.get("ids") or raw.get("identifiers") or raw.get("external_ids") or raw.get("externalIds")
    if not isinstance(ids, dict):
        ids = {}

    title, _ = pick(raw, TITLE_KEYS)
    abstract, _ = pick(raw, ABSTRACT_KEYS)
    authors = parse_authors(pick(raw, AUTHOR_KEYS)[0])
    venue, _ = pick(raw, VENUE_KEYS)
    ptype_raw, _ = pick(raw, TYPE_KEYS)

    doi_raw, _ = pick(raw, DOI_KEYS)
    if not doi_raw:
        doi_raw, _ = pick(ids, ("doi", "DOI"))
    arxiv_raw, _ = pick(raw, ARXIV_KEYS)
    if not arxiv_raw:
        arxiv_raw, _ = pick(ids, ("arxiv", "arxiv_id", "ArXiv"))
    pmid_raw, _ = pick(raw, PMID_KEYS)
    if not pmid_raw:
        pmid_raw, _ = pick(ids, ("pmid", "pubmed", "PMID"))

    doi, arxiv, pmid = norm_doi(doi_raw), norm_arxiv(arxiv_raw), norm_pmid(pmid_raw)
    pub_type = norm_type(ptype_raw)
    if pub_type == "unknown" and doi and any(doi.startswith(p) for p in PREPRINT_DOI_PREFIXES):
        pub_type = "preprint"
    status_raw, status_key = pick(raw, STATUS_KEYS)
    status = norm_status(status_raw, raw)
    if status == "unknown":
        status = "preprint" if pub_type == "preprint" else "published"

    source_raw, source_key = pick(raw, ("source", "source_name", "database", "provider"))
    if isinstance(source_raw, dict):
        source_name = norm_space(pick(source_raw, ("name", "display_name", "id"))[0])
    else:
        source_name = norm_space(source_raw)
    url_raw, url_key = pick(raw, ("source_url", "landing_page", "url", "link"))
    if isinstance(url_raw, dict):
        url_raw = pick(url_raw, ("href", "url", "value"))[0]
    source_url = norm_space(url_raw)

    entry_raw, entry_key = pick(raw, ENTRY_DATE_KEYS)
    update_raw, update_key = pick(raw, UPDATE_DATE_KEYS)
    pub_raw, pub_key = pick(raw, PUB_DATE_KEYS)
    entry_dt, entry_prec = parse_dt(entry_raw, tz)
    update_dt, update_prec = parse_dt(update_raw, tz)
    pub_dt, pub_prec = parse_dt(pub_raw, tz)

    event_dt = update_dt or entry_dt or pub_dt
    if update_dt:
        event_source = f"update:{update_key}"
        event_prec = update_prec
    elif entry_dt:
        event_source = f"entry:{entry_key}"
        event_prec = entry_prec
    elif pub_dt:
        event_source = f"publication:{pub_key}"
        event_prec = pub_prec
    else:
        event_source = ""
        event_prec = ""

    version, _ = pick(raw, VERSION_KEYS)
    relations = []
    for key in RELATION_KEYS:
        if key in raw:
            relations.extend(flatten_refs(raw[key]))

    raw_id, _ = pick(raw, ID_KEYS)
    rid = norm_space(raw_id) or f"{snapshot[0]}-{index + 1:04d}"
    record = {
        "id": f"{snapshot[0]}:{rid}",
        "input_id": rid,
        "snapshot": snapshot,
        "snapshot_index": index,
        "title": strip_html(norm_space(title)),
        "title_key": norm_title(title),
        "abstract": strip_html(norm_space(abstract)),
        "abstract_sha": sha256_text(norm_title(abstract)) if abstract else "",
        "authors": authors,
        "first_author": first_author_key(authors),
        "year": parse_year(pick(raw, YEAR_KEYS)[0]) or parse_year(pub_raw),
        "doi": doi,
        "arxiv_id": arxiv,
        "pmid": pmid,
        "venue": norm_space(venue),
        "publication_type": pub_type,
        "publication_type_raw": norm_space(ptype_raw),
        "status": status,
        "status_raw": norm_space(status_raw),
        "status_field": status_key or "",
        "source_name": source_name,
        "source_field": source_key or "",
        "source_url": source_url,
        "source_url_field": url_key or "",
        "version": norm_space(version),
        "entry_date": entry_dt,
        "entry_date_raw": entry_raw,
        "entry_field": entry_key or "",
        "update_date": update_dt,
        "update_date_raw": update_raw,
        "update_field": update_key or "",
        "publication_date": pub_dt,
        "publication_date_raw": pub_raw,
        "publication_field": pub_key or "",
        "event_date": event_dt,
        "event_field": event_source,
        "event_precision": event_prec,
        "relations": unique_keep_order(relations),
        "metadata_missing": [f for f, v in (("title", title), ("authors", authors), ("year", parse_year(pick(raw, YEAR_KEYS)[0])),
                                              ("doi", doi), ("venue", venue), ("date", event_dt)) if not v],
    }
    return record


def record_evidence(rec: dict) -> dict:
    """Replayable, non-invented provenance for one normalized input record."""
    return {
        "record_id": rec["id"],
        "snapshot": rec["snapshot"],
        "snapshot_index": rec["snapshot_index"],
        "title": rec.get("title", ""),
        "source": rec.get("source_name", ""),
        "source_field": rec.get("source_field", ""),
        "url": rec.get("source_url", ""),
        "identifiers": {
            "doi": rec.get("doi", ""),
            "arxiv_id": rec.get("arxiv_id", ""),
            "pmid": rec.get("pmid", ""),
        },
        "dates": {
            role: {
                "field": rec.get(f"{role}_field", ""),
                "raw": rec.get(f"{role}_date_raw"),
                "parsed": iso(rec.get(f"{role}_date")),
            }
            for role in ("entry", "update", "publication")
        },
        "status": {
            "field": rec.get("status_field", ""),
            "raw": rec.get("status_raw", ""),
            "normalized": rec.get("status", ""),
        },
    }


def assign_unique_ids(records):
    seen = {}
    for rec in records:
        rid = rec["id"]
        if rid in seen:
            seen[rid] += 1
            rec["id"] = f"{rid}#{seen[rid]}"
        else:
            seen[rid] = 0


def signature(rec: dict) -> str:
    payload = {
        "title": rec.get("title_key", ""),
        "doi": rec.get("doi", ""),
        "arxiv": rec.get("arxiv_id", ""),
        "pmid": rec.get("pmid", ""),
        "version": rec.get("version", ""),
        "status": rec.get("status", ""),
        "abstract": rec.get("abstract_sha", ""),
        "venue": norm_title(rec.get("venue", "")),
        "type": rec.get("publication_type", ""),
    }
    return sha256_text(canonical_json(payload))[:20]


def record_keys(rec: dict):
    keys = []
    if rec.get("doi"):
        keys.append("doi:" + rec["doi"])
    if rec.get("arxiv_id"):
        keys.append("arxiv:" + rec["arxiv_id"])
    if rec.get("pmid"):
        keys.append("pmid:" + rec["pmid"])
    if rec.get("title_key") and rec.get("first_author"):
        keys.append(f"title:{rec['title_key']}|{rec['first_author']}|{rec.get('year') or ''}")
    return keys


def work_key_for(cluster, records_by_id):
    members = [records_by_id[r] for r in cluster["members"]]
    arxiv = [m for m in members if m.get("arxiv_id")]
    preprints = [m for m in members if m.get("publication_type") == "preprint" or m.get("status") == "preprint"]
    if arxiv and preprints:
        return "arxiv:" + sorted(arxiv, key=lambda r: (r.get("event_date") or datetime.max.replace(tzinfo=timezone.utc), r["id"]))[0]["arxiv_id"]
    if arxiv and not any(m.get("doi") for m in members):
        return "arxiv:" + arxiv[0]["arxiv_id"]
    dois = [m for m in members if m.get("doi")]
    if dois:
        earliest = sorted(dois, key=lambda r: (r.get("event_date") or datetime.max.replace(tzinfo=timezone.utc), r["id"]))[0]
        return "doi:" + earliest["doi"]
    pmids = [m for m in members if m.get("pmid")]
    if pmids:
        return "pmid:" + pmids[0]["pmid"]
    first = sorted(members, key=lambda r: (r.get("event_date") or datetime.max.replace(tzinfo=timezone.utc), r["id"]))[0]
    seed = f"{first.get('title_key','')}|{first.get('first_author','')}|{first.get('year') or ''}"
    return "title:" + sha256_text(seed)[:16]


def role_of(rec: dict) -> str:
    status = rec.get("status")
    if status == "retracted":
        return "retraction"
    if status in ("correction", "expression_of_concern"):
        return "correction"
    if rec.get("publication_type") == "preprint" or status == "preprint":
        return "preprint"
    if status == "published":
        return "published"
    return "other"


def best_record(records):
    """Representative record for one side of a work."""
    if not records:
        return None
    status_rank = {"retracted": 0, "correction": 1, "expression_of_concern": 2,
                   "published": 3, "preprint": 4, "unknown": 5}
    type_rank = {"preprint": 1, "journal_article": 0, "review": 0, "systematic_review": 0}
    return sorted(records, key=lambda r: (
        status_rank.get(r.get("status"), 9),
        type_rank.get(r.get("publication_type"), 0),
        -(r.get("event_date").timestamp() if r.get("event_date") else 0),
        -sum(1 for f in ("title", "doi", "authors", "venue", "abstract") if r.get(f)),
        r["id"],
    ))[0]


# ---------------------------------------------------------------------------
# Clustering (stable identity across snapshots and versions)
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


def cluster_records(records):
    uf = UnionFind(len(records))
    key_map = {}
    title_map = {}
    for i, rec in enumerate(records):
        if rec.get("title_key"):
            title_map.setdefault(rec["title_key"], []).append(i)
        for key in record_keys(rec):
            if key in key_map:
                other = key_map[key]
                # A normalized title fallback may collapse exact duplicates,
                # but it must never override conflicting persistent identifiers
                # on two records from the same snapshot.
                other_rec = records[other]
                title_id_conflict = (
                    key.startswith("title:") and rec["snapshot"] == other_rec["snapshot"]
                    and any(rec.get(field) and other_rec.get(field) and rec[field] != other_rec[field]
                            for field in ("doi", "arxiv_id", "pmid"))
                )
                if not title_id_conflict:
                    uf.union(i, other)
            else:
                key_map[key] = i

    # explicit version relations
    for i, rec in enumerate(records):
        for ref in rec.get("relations", []):
            matches = []
            low = ref.lower()
            doi = norm_doi(low) if "10." in low else ""
            arxiv = norm_arxiv(low) if ("arxiv" in low or re.match(r"^\d{4}\.\d{4,5}", low)) else ""
            pmid = norm_pmid(low) if low.isdigit() else ""
            if doi:
                matches.append("doi:" + doi)
            if arxiv:
                matches.append("arxiv:" + arxiv)
            if pmid:
                matches.append("pmid:" + pmid)
            matches.append("title:" + norm_title(low))
            for key in matches:
                if key in key_map and key_map[key] != i:
                    uf.union(i, key_map[key])
            # Title-valued relations are explicit evidence, but an ambiguous
            # title shared by multiple work clusters must not merge them all.
            title = norm_title(ref)
            candidates = [j for j in title_map.get(title, []) if uf.find(j) != uf.find(i)] if title else []
            candidate_roots = {uf.find(j) for j in candidates}
            if len(candidate_roots) == 1:
                uf.union(i, candidates[0])

    # fuzzy cross-snapshot matching (preprint -> published, title variants)
    prev_idx = [i for i, r in enumerate(records) if r["snapshot"] == "previous"]
    cur_idx = [i for i, r in enumerate(records) if r["snapshot"] == "current"]
    for i in prev_idx:
        for j in cur_idx:
            if uf.find(i) == uf.find(j):
                continue
            a, b = records[i], records[j]
            if not a["title_key"] or not b["title_key"]:
                continue
            if a.get("first_author") and b.get("first_author") and a["first_author"] != b["first_author"]:
                continue
            if a.get("year") and b.get("year") and abs(a["year"] - b["year"]) > 2:
                continue
            sim = title_similarity(a["title"], b["title"])
            if sim >= 0.95:
                uf.union(i, j)

    groups = {}
    for i in range(len(records)):
        groups.setdefault(uf.find(i), []).append(i)
    clusters = []
    for idxs in sorted(groups.values(), key=lambda g: min(records[i]["snapshot_index"] for i in g)):
        clusters.append({"members": [records[i]["id"] for i in idxs], "indices": idxs})
    return clusters


def build_version_chain(members):
    ordered = sorted(members, key=lambda r: (
        ROLES_ORDER.get(role_of(r), 9),
        r.get("event_date").timestamp() if r.get("event_date") else 0,
        r["id"],
    ))
    entries = []
    for r in ordered:
        entries.append({
            "record_id": r["id"],
            "snapshot": r["snapshot"],
            "role": role_of(r),
            "status": r.get("status"),
            "doi": r.get("doi", ""),
            "arxiv_id": r.get("arxiv_id", ""),
            "version": r.get("version", ""),
            "date": iso(r.get("event_date")),
        })
    transitions = []
    for a, b in zip(entries, entries[1:]):
        if a["role"] == b["role"] and a["doi"] == b["doi"] and a["version"] == b["version"]:
            continue
        if a["role"] == "preprint" and b["role"] == "published":
            kind = "preprint_to_published"
        elif b["role"] == "retraction":
            kind = "retraction"
        elif b["role"] == "correction":
            kind = "correction_or_erratum"
        elif a["role"] == "published" and b["role"] == "published":
            kind = "new_version"
        else:
            kind = f"{a['role']}_to_{b['role']}"
        transitions.append({"from": a["record_id"], "to": b["record_id"], "type": kind})
    return entries, transitions


ROLES_ORDER = {"preprint": 0, "published": 1, "correction": 2, "retraction": 3, "other": 4}


# ---------------------------------------------------------------------------
# Subscription and alert state
# ---------------------------------------------------------------------------

def normalize_subscription(case):
    sub = case.get("subscription") if isinstance(case, dict) and isinstance(case.get("subscription"), dict) else {}
    if not sub and isinstance(case, dict):
        sub = {}
    queries = sub.get("queries") or (case.get("queries") if isinstance(case, dict) else []) or []
    normalized_queries = []
    for i, q in enumerate(queries if isinstance(queries, list) else [queries]):
        if isinstance(q, str):
            normalized_queries.append({"query_id": f"q{i + 1}", "query": norm_space(q)})
        elif isinstance(q, dict):
            normalized_queries.append({
                "query_id": norm_space(pick(q, ("query_id", "id", "name"))[0]) or f"q{i + 1}",
                "query": norm_space(pick(q, ("query", "query_text", "q", "text"))[0]),
                "sources": q.get("sources") or sub.get("sources") or [],
            })
    max_alerts = sub.get("max_alerts_per_window", sub.get("max_alerts", case.get("max_alerts", 50) if isinstance(case, dict) else 50))
    try:
        max_alerts = int(max_alerts)
    except (TypeError, ValueError):
        max_alerts = 50
    cooldown = sub.get("cooldown_days", case.get("cooldown_days", 7) if isinstance(case, dict) else 7)
    try:
        cooldown = int(cooldown)
    except (TypeError, ValueError):
        cooldown = 7
    return {
        "name": norm_space(sub.get("name") or sub.get("title")) or "untitled-subscription",
        "topic": norm_space(sub.get("topic") or sub.get("research_question")
                            or (case.get("research_question") if isinstance(case, dict) else "")),
        "queries": normalized_queries,
        "sources": sub.get("sources") or (case.get("sources") if isinstance(case, dict) else []) or [],
        "schedule": sub.get("schedule") or "",
        "timezone": norm_space(sub.get("timezone") or "UTC"),
        "max_alerts_per_window": max_alerts,
        "cooldown_days": cooldown,
        "include_newly_indexed_old": bool(sub.get("include_newly_indexed_old", False)),
        "notify_version_updates": bool(sub.get("notify_version_updates", True)),
        "alert_rules": sub.get("alert_rules") or {},
    }


def collect_delivery_state(case, state_path: Path | None):
    delivered, recent = set(), []
    if isinstance(case, dict):
        state = case.get("delivery_state") or case.get("alert_state") or {}
        if isinstance(state, dict):
            for item in state.get("delivered_alert_ids") or []:
                delivered.add(str(item))
            for item in state.get("recent_alerts") or []:
                if isinstance(item, dict):
                    recent.append(item)
                elif isinstance(item, str):
                    recent.append({"alert_id": item})
        for item in case.get("previous_alerts") or []:
            if isinstance(item, dict):
                if item.get("alert_id"):
                    delivered.add(str(item["alert_id"]))
                recent.append(item)
            elif isinstance(item, str):
                delivered.add(item)
    if state_path and state_path.exists():
        try:
            state = load_json(state_path)
        except Exception:
            state = {}
        if isinstance(state, dict):
            alerts = state.get("alerts") if isinstance(state.get("alerts"), dict) else {}
            for item in state.get("delivered_alert_ids") or []:
                delivered.add(str(item))
            for item in alerts.get("to_send") or []:
                if isinstance(item, dict) and item.get("alert_id"):
                    delivered.add(str(item["alert_id"]))
            for item in state.get("recent_alerts") or []:
                if isinstance(item, dict):
                    recent.append(item)
    return {"delivered_alert_ids": sorted(delivered), "recent_alerts": recent}


# ---------------------------------------------------------------------------
# Change detection
# ---------------------------------------------------------------------------

def compare_fields(prev: dict, cur: dict):
    fields = {
        "title": ("title_key", "title"),
        "doi": ("doi", "doi"),
        "arxiv_id": ("arxiv_id", "arxiv_id"),
        "pmid": ("pmid", "pmid"),
        "version": ("version", "version"),
        "status": ("status", "status"),
        "abstract": ("abstract_sha", "abstract"),
        "venue": ("venue", "venue"),
        "publication_type": ("publication_type", "publication_type"),
    }
    changed = []
    for label, (key, _display) in fields.items():
        a = prev.get(key)
        b = cur.get(key)
        if label == "venue":
            a, b = norm_title(a or ""), norm_title(b or "")
        if a != b:
            changed.append(label)
    return changed


def change_subtype(prev, cur, change_type, window):
    if change_type == "retracted":
        return "retraction"
    if change_type == "updated":
        if cur.get("status") in ("correction", "expression_of_concern"):
            return "correction_or_erratum"
        if prev and prev.get("publication_type") == "preprint" and cur.get("publication_type") != "preprint":
            return "preprint_to_published"
        if prev and prev.get("version") != cur.get("version"):
            return "new_version"
        return "metadata_update"
    if change_type == "new":
        # Publication, indexing and update timestamps answer different
        # questions. Only publication *before start* plus an actual entry/index
        # event inside the window is late-indexed old literature. In particular,
        # a future publication is not "old", and updated_at cannot impersonate
        # the record's entry date.
        pub_dt = cur.get("publication_date")
        pub_before_start = bool(pub_dt and window.get("start_dt") and pub_dt < window["start_dt"])
        entry_dt = cur.get("entry_date")
        entry_in = in_window(entry_dt, window) if entry_dt else None
        if pub_before_start and entry_in is True:
            return "newly_indexed_old"
        return "new_publication"
    return ""


def build_changes(clusters, records_by_id, window):
    changes = []
    for cluster in clusters:
        members = [records_by_id[r] for r in cluster["members"]]
        prev = [m for m in members if m["snapshot"] == "previous"]
        cur = [m for m in members if m["snapshot"] == "current"]
        prev_rep, cur_rep = best_record(prev), best_record(cur)
        if cur_rep:
            cur_rep["signature"] = signature(cur_rep)
        if prev_rep:
            prev_rep["signature"] = signature(prev_rep)
        if not prev_rep and cur_rep:
            change_type = "retracted" if cur_rep.get("status") == "retracted" else "new"
        elif prev_rep and not cur_rep:
            change_type = "absent"
        elif prev_rep and cur_rep:
            if cur_rep.get("status") == "retracted" and prev_rep.get("status") != "retracted":
                change_type = "retracted"
            elif prev_rep["signature"] != cur_rep["signature"]:
                change_type = "updated"
            else:
                change_type = "unchanged"
        else:
            continue

        subtype = change_subtype(prev_rep, cur_rep, change_type, window) if cur_rep else ""
        changed_fields = compare_fields(prev_rep, cur_rep) if (prev_rep and cur_rep) else []
        if change_type == "new":
            changed_fields = [f for f in ("title", "doi", "authors", "venue", "abstract") if cur_rep.get(f)]
        if change_type == "retracted" and prev_rep and cur_rep:
            changed_fields = unique_keep_order(changed_fields + ["status"])

        work_key = work_key_for(cluster, records_by_id)
        event_dt = (cur_rep or prev_rep).get("event_date") if (cur_rep or prev_rep) else None
        window_hit = in_window(event_dt, window)
        change = {
            "work_key": work_key,
            "change_type": change_type,
            "change_subtype": subtype,
            "changed_fields": changed_fields,
            "severity": "critical" if change_type == "retracted" else ("high" if subtype == "correction_or_erratum" else "medium"),
            "previous_record_id": prev_rep["id"] if prev_rep else None,
            "current_record_id": cur_rep["id"] if cur_rep else None,
            "previous_record_ids": [r["id"] for r in prev],
            "current_record_ids": [r["id"] for r in cur],
            "title": (cur_rep or prev_rep).get("title", ""),
            "doi": (cur_rep or prev_rep).get("doi", ""),
            "event_date": iso(event_dt),
            "event_field": (cur_rep or prev_rep).get("event_field", ""),
            "in_window": window_hit,
            "date_missing": event_dt is None,
            "key_derivation": {
                "stable_key": work_key,
                "previous_keys": record_keys(prev_rep) if prev_rep else [],
                "current_keys": record_keys(cur_rep) if cur_rep else [],
                "matched_by": "identifier" if (prev_rep and cur_rep and set(record_keys(prev_rep)) & set(record_keys(cur_rep))) else
                              ("version_relation_or_title_author" if (prev_rep and cur_rep) else "presence"),
            },
            "signatures": {
                "previous": prev_rep.get("signature") if prev_rep else None,
                "current": cur_rep.get("signature") if cur_rep else None,
            },
            "snapshot_indices": {
                "previous": [r["snapshot_index"] for r in prev],
                "current": [r["snapshot_index"] for r in cur],
            },
        }
        changes.append(change)
    return sorted(changes, key=lambda c: (c["change_type"], c["work_key"]))


def change_id(change, window):
    payload = "|".join([
        change["work_key"], change["change_type"], change.get("change_subtype", ""),
        str(change["signatures"].get("current")), window.get("start", ""), window.get("end", ""),
    ])
    return sha256_text(payload)[:20]


# ---------------------------------------------------------------------------
# Alerts
# ---------------------------------------------------------------------------

def build_alerts(changes, subscription, window, delivery):
    policy = {
        "max_alerts_per_window": subscription["max_alerts_per_window"],
        "cooldown_days": subscription["cooldown_days"],
        "suppress_unchanged": True,
        "suppress_absent": True,
        "suppress_missing_date": True,
        "suppress_outside_window": True,
        "suppress_newly_indexed_old": not subscription["include_newly_indexed_old"],
        "critical_overrides_cooldown": True,
    }
    candidates, suppressed = [], []
    delivered = set(delivery.get("delivered_alert_ids") or [])
    recent = delivery.get("recent_alerts") or []
    recent_by_key = {}
    for item in recent:
        if isinstance(item, dict) and item.get("work_key"):
            recent_by_key.setdefault(item["work_key"], []).append(item)

    for change in changes:
        if change["change_type"] in ("unchanged", "absent"):
            continue
        aid = change_id(change, window)
        change["alert_id"] = aid
        base = {
            "alert_id": aid,
            "work_key": change["work_key"],
            "change_type": change["change_type"],
            "change_subtype": change["change_subtype"],
            "title": change["title"],
            "event_date": change["event_date"],
        }
        if change["date_missing"]:
            suppressed.append({**base, "reason": "missing_event_date",
                               "detail": "no entry/update/publication date; cannot place the change in a window"})
            continue
        if change["in_window"] is False:
            suppressed.append({**base, "reason": "outside_window",
                               "detail": f"event date {change['event_date']} is outside {window['start']}..{window['end']}"})
            continue
        if change["change_subtype"] == "newly_indexed_old" and not subscription["include_newly_indexed_old"]:
            suppressed.append({**base, "reason": "newly_indexed_old_literature",
                               "detail": "indexed in this window but published before the window; not a new scientific finding"})
            continue
        if aid in delivered:
            suppressed.append({**base, "reason": "already_delivered",
                               "detail": "alert id present in delivery_state"})
            continue
        if not change["title"]:
            suppressed.append({**base, "reason": "insufficient_metadata",
                               "detail": "record has no title"})
            continue
        if change["change_type"] == "updated" and not subscription["notify_version_updates"]:
            suppressed.append({**base, "reason": "version_updates_disabled",
                               "detail": "subscription disables version-update alerts"})
            continue
        severity = change["severity"]
        if severity not in ("critical", "high"):
            cooldown_hit = False
            event_dt = parse_dt(change["event_date"], window["tz"])[0] if change["event_date"] else None
            for item in recent_by_key.get(change["work_key"], []):
                at = parse_dt(item.get("at") or item.get("event_date"), window["tz"])[0] if (item.get("at") or item.get("event_date")) else None
                if at and event_dt and abs((event_dt - at).days) <= subscription["cooldown_days"]:
                    cooldown_hit = True
                    break
                if at is None and item.get("alert_id") in delivered:
                    cooldown_hit = True
                    break
            if cooldown_hit:
                suppressed.append({**base, "reason": "cooldown",
                                   "detail": f"same work alerted within {subscription['cooldown_days']} days"})
                continue
        candidates.append({
            **base,
            "severity": severity,
            "reason": alert_reason(change),
            "doi": change["doi"],
            "evidence_locator": f"{change['current_record_id'] or change['previous_record_id']}@{change['event_date']}",
            "channels": ["digest"],
        })

    # Deterministic order: severity, newest event, work key.
    candidates.sort(key=lambda a: (SEVERITY_RANK.get(a["severity"], 9), a["event_date"] and "" or "",
                                   a["work_key"]))
    candidates.sort(key=lambda a: (SEVERITY_RANK.get(a["severity"], 9),
                                   -(parse_dt(a["event_date"], window["tz"])[0].timestamp() if parse_dt(a["event_date"], window["tz"])[0] else 0),
                                   a["work_key"]))
    max_alerts = subscription["max_alerts_per_window"]
    to_send = candidates[:max_alerts]
    for extra in candidates[max_alerts:]:
        suppressed.append({**{k: extra[k] for k in ("alert_id", "work_key", "change_type", "change_subtype", "title", "event_date")},
                           "reason": "budget_exceeded",
                           "detail": f"max_alerts_per_window={max_alerts}"})
    suppressed.sort(key=lambda a: (a["reason"], a["work_key"]))
    return {
        "policy": policy,
        "to_send": to_send,
        "suppressed": suppressed,
        "counts": {
            "candidates": len(candidates),
            "to_send": len(to_send),
            "suppressed": len(suppressed),
            "by_reason": {reason: sum(1 for s in suppressed if s["reason"] == reason)
                          for reason in sorted({s["reason"] for s in suppressed})},
        },
    }


def alert_reason(change):
    labels = {
        "new": "new work in this window",
        "updated": "existing work changed",
        "retracted": "retraction or withdrawal detected",
    }
    detail = labels.get(change["change_type"], change["change_type"])
    if change["change_subtype"]:
        detail += f" ({change['change_subtype']})"
    if change["changed_fields"]:
        detail += "; fields: " + ", ".join(change["changed_fields"])
    return detail


# ---------------------------------------------------------------------------
# Contract adapter
# ---------------------------------------------------------------------------

ALIAS_PATTERNS = [
    (r"case(_id)?$", "case_id"),
    (r"status|state$", "status"),
    (r"^new|new_", "new_records"),
    (r"updat|revision", "updated_records"),
    (r"retract|withdraw", "retracted_records"),
    (r"unchanged|stable", "unchanged_records"),
    (r"absent|missing_from|removed", "absent_records"),
    (r"alert|notif|digest", "alerts"),
    (r"window|time_range|period", "window"),
    (r"subscription|config", "subscription"),
    (r"version|chain|lineage", "version_chains"),
    (r"duplicat|dedup", "duplicates"),
    (r"change|diff|increment", "changes"),
    (r"evidence|replay|trace", "evidence"),
    (r"missing", "missing"),
    (r"uncertain|caveat|limitation", "uncertainty"),
    (r"count|stat", "counts"),
    (r"source", "sources"),
    (r"artifact|output", "artifacts"),
    (r"note|summary", "summary"),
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

def self_check(result, changes, records):
    errors, warnings = [], []
    keys = [c["work_key"] for c in changes]
    if len(keys) != len(set(keys)):
        errors.append("work_key is not unique across changes")
    counted = sum(result["counts"].get(k, 0) for k in ("new", "updated", "retracted", "unchanged", "absent"))
    if counted != len(changes):
        errors.append("change counts do not sum to the number of changes")
    for change in changes:
        if change["change_type"] not in ("new", "updated", "retracted", "unchanged", "absent"):
            errors.append(f"{change['work_key']}: invalid change_type")
        if change["change_type"] == "absent" and change["change_subtype"] == "retraction":
            errors.append("absence was reported as retraction")
    alert_ids = [a["alert_id"] for a in result["alerts"]["to_send"]]
    if len(alert_ids) != len(set(alert_ids)):
        errors.append("duplicate alert ids in to_send")
    members = [m for c in changes for m in c["previous_record_ids"] + c["current_record_ids"]]
    if len(members) != len(set(members)):
        errors.append("a record appears in more than one change cluster")
    if set(members) != {r["id"] for r in records}:
        errors.append("change clusters do not cover every input record")
    return {"ok": not errors, "errors": errors, "warnings": warnings, "checked_at": now_iso()}


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------

def run(case_path: Path, task_path: Path, out_dir: Path, state_path: Path | None = None) -> dict:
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

    sub = normalize_subscription(case if isinstance(case, dict) else {})
    window = extract_window(case if isinstance(case, dict) else {})
    tz = window["tz"]
    prev_raw, prev_meta, cur_raw, cur_meta, snapshot_source = extract_snapshots(case if isinstance(case, dict) else case)

    records = []
    for i, raw in enumerate(prev_raw):
        records.append(normalize_record(raw, "previous", i, tz))
    for i, raw in enumerate(cur_raw):
        records.append(normalize_record(raw, "current", i, tz))
    assign_unique_ids(records)
    by_id = {r["id"]: r for r in records}

    clusters = cluster_records(records) if records else []
    changes = build_changes(clusters, by_id, window)

    delivery = collect_delivery_state(case if isinstance(case, dict) else {}, state_path)
    alerts = build_alerts(changes, sub, window, delivery)

    version_chains = []
    for cluster in clusters:
        members = [by_id[r] for r in cluster["members"]]
        if len(members) < 2:
            continue
        entries, transitions = build_version_chain(members)
        if len({e["role"] for e in entries}) < 2 and not any(t["type"] == "new_version" for t in transitions):
            continue
        version_chains.append({
            "work_key": work_key_for(cluster, by_id),
            "records": entries,
            "transitions": transitions,
        })

    counts = {
        "previous_records": len(prev_raw),
        "current_records": len(cur_raw),
        "records_total": len(records),
        "input_records": len(records),
        "unique_works_previous": len({c["work_key"] for c in changes if c["previous_record_ids"]}),
        "unique_works_current": len({c["work_key"] for c in changes if c["current_record_ids"]}),
        "new": sum(1 for c in changes if c["change_type"] == "new"),
        "updated": sum(1 for c in changes if c["change_type"] == "updated"),
        "retracted": sum(1 for c in changes if c["change_type"] == "retracted"),
        "unchanged": sum(1 for c in changes if c["change_type"] == "unchanged"),
        "absent": sum(1 for c in changes if c["change_type"] == "absent"),
        "version_chains": len(version_chains),
        "alerts_to_send": len(alerts["to_send"]),
        "alerts_suppressed": len(alerts["suppressed"]),
        "undated_changes": sum(1 for c in changes if c["date_missing"]),
        "outside_window_changes": sum(1 for c in changes
                                      if c["change_type"] in ("new", "updated", "retracted") and c["in_window"] is False),
    }

    failures = []
    if case_error:
        failures.append(case_error)
    if not window["provided"]:
        failures.append("no explicit window supplied; every dated change is treated as in scope")
    if window["timezone_warning"]:
        failures.append(window["timezone_warning"])
    if not window["valid"]:
        failures.append("window end is not after window start")
    if not prev_raw:
        failures.append("previous snapshot is empty or absent; every current work is reported as new")
    if prev_raw and not snapshot_source.get("current_present"):
        failures.append("current snapshot is absent; previous-only works are reported as absent, not as a successful empty retrieval")
    undated = [c["work_key"] for c in changes if c["date_missing"]]
    if undated:
        failures.append(f"{len(undated)} change(s) have no usable date and are not alerted")

    if case_error:
        status = "error"
    elif not records:
        status = "empty"
    elif failures:
        status = "partial"
    else:
        status = "ok"

    evidence = []
    for change in changes:
        member_ids = change["previous_record_ids"] + change["current_record_ids"]
        evidence.append({
            "kind": "change",
            "work_key": change["work_key"],
            "claim": f"{change['work_key']} -> {change['change_type']} ({change['change_subtype'] or 'n/a'})",
            "source": str(case_path),
            "locator": f"previous={change['snapshot_indices']['previous']} current={change['snapshot_indices']['current']} key={change['key_derivation']['stable_key']}",
            "records": [record_evidence(by_id[rid]) for rid in member_ids],
        })
    for alert in alerts["to_send"]:
        evidence.append({
            "kind": "alert",
            "work_key": alert["work_key"],
            "alert_id": alert["alert_id"],
            "claim": f"alert {alert['alert_id']} sent for {alert['work_key']} ({alert['severity']})",
            "source": "derived:alerts",
            "locator": alert["evidence_locator"],
        })
    for item in alerts["suppressed"]:
        evidence.append({
            "kind": "suppressed_alert",
            "work_key": item["work_key"],
            "alert_id": item["alert_id"],
            "claim": f"alert {item['alert_id']} suppressed: {item['reason']}",
            "source": "derived:alerts",
            "locator": item["work_key"],
        })

    missing = []
    for field in ("doi", "entry_date", "publication_date", "title"):
        n = sum(1 for r in records if not r.get(field))
        if n:
            missing.append(f"{field}: missing on {n}/{len(records)} record(s)")
    if not prev_raw:
        missing.append("previous snapshot")
    if prev_raw and not snapshot_source.get("current_present"):
        missing.append("current snapshot")
    if not window["provided"]:
        missing.append("window start/end")

    uncertainty = list(failures)
    uncertainty.append("Absence from the current snapshot is reported as 'absent', never as retraction.")
    if any(c["change_subtype"] == "newly_indexed_old" for c in changes):
        uncertainty.append("Some records were indexed in this window but published earlier; they are new to the index, not new science.")
    if any(len(c["current_record_ids"]) > 1 for c in changes):
        uncertainty.append("At least one work has multiple current records (preprint/published or duplicate); one representative is used for the change decision.")

    snapshot_hashes = {
        "previous": sha256_text(canonical_json([r for r in prev_raw])) if prev_raw else "",
        "current": sha256_text(canonical_json([r for r in cur_raw])) if cur_raw else "",
    }

    result = {
        "case_id": case_id,
        "challenge_id": CHALLENGE_ID,
        "skill_version": VERSION,
        "status": status,
        "output_contract": None,
        "summary": "",
        "subscription": sub,
        "window": {k: v for k, v in window.items() if k not in ("tz", "start_dt", "end_dt")},
        "snapshots": {
            "source": snapshot_source,
            "previous": {"provided": snapshot_source.get("previous_present", False),
                         "records": len(prev_raw), "sha256": snapshot_hashes["previous"], "meta": prev_meta},
            "current": {"provided": snapshot_source.get("current_present", False),
                        "records": len(cur_raw), "sha256": snapshot_hashes["current"], "meta": cur_meta},
        },
        "counts": counts,
        "changes": changes,
        "new_records": [c["work_key"] for c in changes if c["change_type"] == "new"],
        "updated_records": [c["work_key"] for c in changes if c["change_type"] == "updated"],
        "retracted_records": [c["work_key"] for c in changes if c["change_type"] == "retracted"],
        "unchanged_records": [c["work_key"] for c in changes if c["change_type"] == "unchanged"],
        "absent_records": [c["work_key"] for c in changes if c["change_type"] == "absent"],
        "version_chains": version_chains,
        "duplicates": [
            {"work_key": c["work_key"], "current_record_ids": c["current_record_ids"]}
            for c in changes if len(c["current_record_ids"]) > 1
        ],
        "alerts": alerts,
        "delivery_state": {"delivered_alert_ids": delivery["delivered_alert_ids"],
                           "recent_alert_count": len(delivery["recent_alerts"])},
        "evidence": evidence,
        "uncertainty": unique_keep_order(uncertainty),
        "missing": missing,
        "sources": [{
            "path": str(case_path),
            "sha256": file_sha256(case_path),
            "status": "ok" if case_path.exists() and not case_error else "missing",
            "bytes": case_path.stat().st_size if case_path.exists() else 0,
        }],
        "task_brief": norm_space(task_text)[:800],
        "task_sha256": file_sha256(task_path) if task_path.exists() else "",
        "input_sha256": file_sha256(case_path),
        "idempotency_key": sha256_text(file_sha256(case_path) + "|" + file_sha256(task_path) + "|" + canonical_json(sub))[:32],
        "parameters": {
            "timezone": window["timezone"],
            "boundary_rule": window["boundary_rule"],
            "stable_key_order": ["arxiv (if preprint root)", "doi (earliest)", "pmid", "title+author+year hash"],
            "merge_thresholds": {"exact_identifiers": True, "title_similarity": 0.95, "year_tolerance": 2},
        },
        "notes": "",
        "change_records": [{
            "at": now_iso(),
            "action": "run",
            "version": VERSION,
            "detail": f"previous={len(prev_raw)} current={len(cur_raw)} changes={len(changes)} alerts={len(alerts['to_send'])}",
        }],
        "artifacts": [],
        "contract_compliance": {},
        "validation": {},
    }

    # Artifacts
    artifacts = []
    changes_path = out_dir / "changes.csv"
    with changes_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["work_key", "change_type", "change_subtype", "title", "doi", "event_date",
                         "in_window", "previous_record_id", "current_record_id", "changed_fields", "alert_id"])
        for c in changes:
            writer.writerow([c["work_key"], c["change_type"], c["change_subtype"], c["title"], c["doi"],
                             c["event_date"], c["in_window"], c["previous_record_id"] or "",
                             c["current_record_id"] or "", "; ".join(c["changed_fields"]), c.get("alert_id", "")])
    artifacts.append({"path": str(changes_path), "kind": "text/csv", "sha256": file_sha256(changes_path)})

    digest_path = out_dir / "digest.md"
    lines = [
        "# Literature tracking digest",
        "",
        f"Case: `{case_id}`  |  Status: `{status}`  |  Window: {window['start'] or 'open'} .. {window['end'] or 'open'} ({window['timezone']})",
        "",
        "## Counts",
        "",
        "| New | Updated | Retracted | Unchanged | Absent | Alerts | Suppressed |",
        "|---:|---:|---:|---:|---:|---:|---:|",
        f"| {counts['new']} | {counts['updated']} | {counts['retracted']} | {counts['unchanged']} | {counts['absent']} | {counts['alerts_to_send']} | {counts['alerts_suppressed']} |",
        "",
        "## Changes",
        "",
        "| Work | Type | Subtype | Title | Event date | In window |",
        "|---|---|---|---|---|---|",
    ]
    for c in changes:
        lines.append(f"| `{c['work_key']}` | {c['change_type']} | {c['change_subtype'] or '-'} | {c['title'][:90]} | {c['event_date'] or '-'} | {c['in_window']} |")
    lines += ["", "## Alerts to send", ""]
    if alerts["to_send"]:
        lines += ["| Alert | Severity | Type | Title | Reason |", "|---|---|---|---|---|"]
        for a in alerts["to_send"]:
            lines.append(f"| `{a['alert_id']}` | {a['severity']} | {a['change_type']} | {a['title'][:80]} | {a['reason']} |")
    else:
        lines.append("No alerts.")
    lines += ["", "## Suppressed", ""]
    if alerts["suppressed"]:
        lines += ["| Work | Reason | Detail |", "|---|---|---|"]
        for s in alerts["suppressed"]:
            lines.append(f"| `{s['work_key']}` | {s['reason']} | {s['detail'][:120]} |")
    else:
        lines.append("None.")
    lines += ["", "## Limits", ""] + [f"- {u}" for u in result["uncertainty"]]
    digest_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    artifacts.append({"path": str(digest_path), "kind": "text/markdown", "sha256": file_sha256(digest_path)})

    result["artifacts"] = artifacts
    contract = case.get("output_contract") if isinstance(case, dict) else None
    result["output_contract"], result["contract_compliance"] = apply_contract(contract, result)
    result["notes"] = (
        f"Compared {len(prev_raw)} previous with {len(cur_raw)} current records: "
        f"{counts['new']} new, {counts['updated']} updated, {counts['retracted']} retracted, "
        f"{counts['unchanged']} unchanged, {counts['absent']} absent; "
        f"{counts['alerts_to_send']} alert(s) to send, {counts['alerts_suppressed']} suppressed."
    )
    result["summary"] = result["notes"]
    result["validation"] = self_check(result, changes, records)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description="Incremental literature tracking with snapshots and alerts.")
    parser.add_argument("--input", default="/input/case.json")
    parser.add_argument("--task", default="/input/task.md")
    parser.add_argument("--out", default="/app/output")
    parser.add_argument("--state", default="", help="Optional previous result.json or delivery-state JSON.")
    args = parser.parse_args(argv)

    out_dir = Path(args.out)
    result = run(Path(args.input), Path(args.task), out_dir, Path(args.state) if args.state else None)
    dump_json(result, out_dir / "result.json")
    print(json.dumps({
        "status": result["status"],
        "case_id": result["case_id"],
        "new": result["counts"].get("new", 0),
        "updated": result["counts"].get("updated", 0),
        "retracted": result["counts"].get("retracted", 0),
        "alerts": result["counts"].get("alerts_to_send", 0),
        "out": str(out_dir / "result.json"),
        "validation_ok": result.get("validation", {}).get("ok"),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
