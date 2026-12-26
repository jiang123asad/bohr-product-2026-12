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

VERSION = "2.0.0"
CHALLENGE_ID = "challenge-1e85736f"

TITLE_KEYS = ("title", "article_title", "paper_title", "document_title", "display_name")
ABSTRACT_KEYS = ("abstract", "abstractText", "summary", "abstract_text", "description", "jats_abstract")
YEAR_KEYS = ("year", "publication_year", "published_year", "pub_year", "pubYear")
DOI_KEYS = ("doi", "DOI", "paper_doi", "prism:doi")
ARXIV_KEYS = ("arxiv_id", "arxiv", "arxivId", "eprint", "eprint_id")
PMID_KEYS = ("pmid", "pubmed_id", "PMID")
VENUE_KEYS = ("venue", "journal", "journal_name", "journal_title", "journalTitle",
              "container-title", "container_title", "short-container-title",
              "journalInfo", "source_title", "publication", "publisher")
AUTHOR_KEYS = ("authors", "author", "authorList", "creators", "author_list", "byline", "authorString")
TYPE_KEYS = ("publication_type", "article_type", "pubType", "pubTypeList", "type",
             "document_type", "doc_type", "subtype")
STATUS_KEYS = ("status", "publication_status", "record_status", "update_type", "notice_type")
VERSION_KEYS = ("version", "version_number", "revision", "edition", "version_label")
ID_KEYS = ("record_id", "id", "paper_id", "item_id", "uid", "_map_id", "DOI", "doi", "pmid")

ENTRY_DATE_KEYS = ("local_import_at", "local_import_date", "imported_at", "import_at",
                   "import_date", "ingested_at", "ingest_date", "added_at", "added_date",
                   "firstIndexDate", "indexed_date", "indexed_at", "indexed",
                   "created_at", "created_date", "created", "entry_date",
                   "first_seen", "date_added", "captured_at")
UPDATE_DATE_KEYS = ("updated_at", "update_date", "last_updated", "modified_at",
                    "revised_at", "date_revised", "deposited", "updated")
PUB_DATE_KEYS = ("publication_date", "published-online", "published-print", "published",
                 "firstPublicationDate", "electronicPublicationDate", "issued",
                 "coverDate", "prism:coverDate", "print_date", "pub_date", "date",
                 "pubYear", "year")
RELATION_KEYS = ("is_version_of", "version_of", "predecessor", "predecessor_doi",
                 "predecessor_id", "updates", "update-to", "update_to", "supersedes",
                 "superseded_by", "related", "relations", "relation", "same_as")

SNAPSHOT_LIST_KEYS = ("records", "items", "results", "result", "papers", "data",
                      "entries", "documents", "works", "articles", "docs")

ORGANIZER_SCOPE_DISCLAIMER = (
    "Incremental states represent organizer-local incremental import states and supplied "
    "Crossref/EuropePMC/publisher/document files only; no live remote database coverage, "
    "global novelty, latest-publication completeness, unread full-text claim, or external "
    "citation/retraction status is claimed."
)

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
        direct_keys = ("doi", "DOI", "id", "identifier", "arxiv", "pmid", "url", "value", "target_doi")
        matched_direct = False
        for key in direct_keys:
            if key in value:
                matched_direct = True
                out.extend(flatten_refs(value[key]))
        if not matched_direct:
            # Crossref relation dicts: {"is-preprint-of": [{"id-type": "doi", "id": "..."}], ...}
            for rel_key, rel_val in value.items():
                if isinstance(rel_val, (list, dict)):
                    out.extend(flatten_refs(rel_val))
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
        if "author" in value and isinstance(value["author"], list):
            return parse_authors(value["author"])
        name = norm_space(pick(value, ("name", "display_name", "full_name", "fullName"))[0])
        if name:
            return [name]
        given = norm_space(pick(value, ("given", "first", "given_name", "firstName"))[0])
        family = norm_space(pick(value, ("family", "last", "family_name", "lastName", "surname"))[0])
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
    if isinstance(raw, dict):
        for k in ("pubType", "type", "value", "name"):
            if k in raw:
                raw = raw[k]
                break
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
    if raw_rec.get("is_retracted") or raw_rec.get("retracted") is True:
        return "retracted"
    updates = raw_rec.get("update-to") or raw_rec.get("update_to")
    if isinstance(updates, list):
        for u in updates:
            if isinstance(u, dict):
                ut = norm_space(u.get("type") or u.get("label")).lower()
                if any(c in ut for c in RETRACT_CUES):
                    return "retracted"
                if any(c in ut for c in CORRECTION_CUES):
                    return "correction"
                if any(c in ut for c in CONCERN_CUES):
                    return "expression_of_concern"
    title_notes = f"{norm_space(pick(raw_rec, ('title', 'notes'))[0]).lower()}"
    abstract_low = norm_space(pick(raw_rec, ("abstract", "abstractText"))[0]).lower()
    if any(cue in text for cue in RETRACT_CUES):
        return "retracted"
    if ("撤稿" in title_notes or "撤稿" in abstract_low
            or re.search(r"\b(?:retracted\s*:|\[retracted\]|retraction\s+(?:notice|of)|has\s+been\s+retracted|article\s+retracted|withdrawn\s*:)\b",
                         f"{title_notes} {abstract_low}")):
        return "retracted"
    if any(cue in text for cue in CORRECTION_CUES) or re.search(
            r"^(?:author\s+correction|publisher\s+correction|correction\s*:|erratum\s*:|corrigendum\s*:)", title_notes):
        return "correction"
    if any(cue in text for cue in CONCERN_CUES) or "expression of concern" in title_notes:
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
    """Return (aware datetime or None, precision), including Crossref date-parts dicts."""
    if value in (None, "", [], {}):
        return None, ""
    if isinstance(value, dict):
        for iso_key in ("date-time", "dateTime", "iso", "timestamp_iso", "value", "date"):
            if value.get(iso_key) not in (None, "", [], {}):
                dt, prec = parse_dt(value[iso_key], tz)
                if dt is not None:
                    return dt, prec
        dp = value.get("date-parts") or value.get("date_parts")
        if isinstance(dp, list) and dp:
            first = dp[0] if isinstance(dp[0], (list, tuple)) else dp
            if first and all(isinstance(x, (int, float)) or str(x).isdigit() for x in first):
                return parse_dt([int(x) for x in first], tz)
        if value.get("year"):
            parts = [int(value["year"])]
            if value.get("month"):
                parts.append(int(value["month"]))
                if value.get("day"):
                    parts.append(int(value["day"]))
            return parse_dt(parts, tz)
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


def _resolve_snapshot_file(ref: str, base_dir: Path | None) -> Path | None:
    if not base_dir or not isinstance(ref, str):
        return None
    raw = ref.strip()
    if not raw or not raw.lower().endswith((".json", ".jsonl")):
        return None
    p = Path(raw)
    cands = [p] if p.is_absolute() else [base_dir / raw, base_dir / "materials" / p.name, base_dir / "snapshots" / p.name]
    for c in cands:
        try:
            if c.is_file():
                return c.resolve()
        except OSError:
            continue
    return None


def _tag_provider_records(items: list, default_source: str = "") -> list[dict]:
    out = []
    for x in items:
        if not isinstance(x, dict):
            continue
        rec = dict(x)
        if default_source and not any(k in rec and rec[k] for k in ("source", "source_name", "database", "provider")):
            rec["source"] = default_source
        out.append(rec)
    return out


def snapshot_records(value, base_dir: Path | None = None):
    """Return (records, meta) for flat, Crossref, EuropePMC, publisher, or file-backed snapshots."""
    if value is None:
        return [], {}
    if isinstance(value, str):
        fp = _resolve_snapshot_file(value, base_dir)
        if fp is not None:
            try:
                loaded = load_json(fp)
                recs, meta = snapshot_records(loaded, fp.parent)
                meta = dict(meta)
                meta.setdefault("file", str(fp))
                return recs, meta
            except Exception:
                return [], {"file": str(fp), "error": "unparseable"}
        return [], {}
    if isinstance(value, list):
        if value and all(isinstance(x, str) for x in value) and base_dir is not None:
            merged, files = [], []
            for item in value:
                r_sub, m_sub = snapshot_records(item, base_dir)
                merged.extend(r_sub)
                if m_sub.get("file"):
                    files.append(m_sub["file"])
            if merged or files:
                return merged, {"files": files}
        if looks_like_records(value):
            return [dict(x) for x in value if isinstance(x, dict)], {}
        if len(value) == 2 and all(looks_like_records(x) for x in value):
            return [dict(x) for x in value[0] + value[1] if isinstance(x, dict)], {}
        # List of API response envelopes (e.g. [crossref_resp, europepmc_resp])
        merged_envelopes = []
        for elem in value:
            if isinstance(elem, dict) and not any(k in elem for k in TITLE_KEYS + DOI_KEYS + ARXIV_KEYS):
                r_sub, _ = snapshot_records(elem, base_dir)
                merged_envelopes.extend(r_sub)
        if merged_envelopes:
            return merged_envelopes, {"envelope_count": len(value)}
        return [], {}
    if not isinstance(value, dict):
        return [], {}

    # Crossref work-list / single-work response envelope: {"status": "ok", "message": {"items": [...]}}
    msg = value.get("message")
    if isinstance(msg, dict):
        if isinstance(msg.get("items"), list):
            meta = {k: v for k, v in value.items() if k != "message"}
            return _tag_provider_records(msg["items"], "Crossref"), meta
        if any(k in msg for k in TITLE_KEYS + DOI_KEYS + ARXIV_KEYS):
            meta = {k: v for k, v in value.items() if k != "message"}
            return _tag_provider_records([msg], "Crossref"), meta

    # EuropePMC response envelope: {"resultList": {"result": [...]}}
    rlist = value.get("resultList")
    if isinstance(rlist, dict) and isinstance(rlist.get("result"), list):
        meta = {k: v for k, v in value.items() if k != "resultList"}
        return _tag_provider_records(rlist["result"], "EuropePMC"), meta

    # Nested response/payload wrapper (e.g. publisher / PubMed / OpenAlex)
    for wrap_key in ("response", "payload", "body"):
        inner = value.get(wrap_key)
        if isinstance(inner, dict):
            recs, inner_meta = snapshot_records(inner, base_dir)
            if recs:
                meta = {k: v for k, v in value.items() if k != wrap_key}
                meta.update(inner_meta)
                return recs, meta

    provider_hint = norm_space(pick(value, ("source", "provider", "database"))[0])
    for key in SNAPSHOT_LIST_KEYS:
        item = value.get(key)
        if isinstance(item, str) and base_dir is not None:
            recs, fmeta = snapshot_records(item, base_dir)
            if recs or fmeta:
                meta = {k: v for k, v in value.items() if k != key}
                meta.update(fmeta)
                return _tag_provider_records(recs, provider_hint), meta
        if looks_like_records(item):
            meta = {k: v for k, v in value.items() if k != key}
            return _tag_provider_records(item, provider_hint), meta
        if dict_of_records(item):
            meta = {k: v for k, v in value.items() if k != key}
            records = []
            for map_id, rec in item.items():
                out = dict(rec)
                out.setdefault("_map_id", str(map_id))
                records.append(out)
            return _tag_provider_records(records, provider_hint), meta
        if isinstance(item, list) and not item:
            meta = {k: v for k, v in value.items() if k != key}
            return [], meta
        if isinstance(item, list) and item and all(isinstance(x, dict) for x in item):
            # Nested response envelopes inside snapshot.responses / snapshot.data
            sub_merged = []
            for sub_env in item:
                sr, _ = snapshot_records(sub_env, base_dir)
                sub_merged.extend(sr)
            if sub_merged:
                meta = {k: v for k, v in value.items() if k != key}
                return _tag_provider_records(sub_merged, provider_hint), meta
    for resp_key in ("responses", "api_responses", "provider_responses", "sources_data"):
        if resp_key in value and isinstance(value[resp_key], (list, dict)):
            if isinstance(value[resp_key], dict):
                merged_p = []
                for pname, pval in value[resp_key].items():
                    sr, _ = snapshot_records(pval, base_dir)
                    merged_p.extend(_tag_provider_records(sr, str(pname)))
                if merged_p:
                    return merged_p, {k: v for k, v in value.items() if k != resp_key}
            else:
                sr, _ = snapshot_records(value[resp_key], base_dir)
                if sr:
                    return sr, {k: v for k, v in value.items() if k != resp_key}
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


def extract_snapshots(case, base_dir: Path | None = None):
    """Return records/metadata plus source and explicit snapshot-presence tags.

    Supports inline snapshots, organizer-local incremental import states,
    Crossref/EuropePMC/publisher API response envelopes, and file-referenced
    snapshots under ``base_dir``.
    """
    prev, cur, prev_meta, cur_meta = [], [], {}, {}
    tags = {"source": "", "previous_present": False, "current_present": False}
    if isinstance(case, dict):
        snap = (case.get("snapshots") or case.get("snapshot_pair") or case.get("incremental")
                or case.get("import_states") or case.get("local_import_states")
                or case.get("incremental_import_states") or case.get("incremental_states"))
        if isinstance(snap, dict):
            prev_keys = ("previous", "prev", "before", "baseline", "initial", "t0", "state_0", "v1")
            cur_keys = ("current", "curr", "after", "incremental", "latest", "t1", "state_1", "v2")
            pk = next((k for k in prev_keys if k in snap and snap.get(k) is not None), None)
            ck = next((k for k in cur_keys if k in snap and snap.get(k) is not None), None)
            if pk is not None:
                prev, prev_meta = snapshot_records(snap.get(pk), base_dir)
                tags["previous_present"] = True
            if ck is not None:
                cur, cur_meta = snapshot_records(snap.get(ck), base_dir)
                tags["current_present"] = True
            tags["source"] = "snapshots"
        elif isinstance(snap, list) and len(snap) >= 2:
            if len(snap) == 2:
                prev, prev_meta = snapshot_records(snap[0], base_dir)
                cur, cur_meta = snapshot_records(snap[1], base_dir)
                tags["previous_present"] = snap[0] is not None
                tags["current_present"] = snap[1] is not None
            else:
                for earlier in snap[:-1]:
                    pr, _ = snapshot_records(earlier, base_dir)
                    prev.extend(pr)
                cur, cur_meta = snapshot_records(snap[-1], base_dir)
                tags["previous_present"] = any(x is not None for x in snap[:-1])
                tags["current_present"] = snap[-1] is not None
            tags["source"] = "snapshots-list"
        if not prev and not cur and not tags["previous_present"] and not tags["current_present"]:
            for key in ("previous_snapshot", "previous_records", "snapshot_previous", "previous",
                        "baseline_snapshot", "prior_import_state", "previous_import_state"):
                if key in case:
                    prev, prev_meta = snapshot_records(case.get(key), base_dir)
                    tags["previous_present"] = case.get(key) is not None
                    tags["source"] = key
                    break
            for key in ("current_snapshot", "current_records", "snapshot_current", "current",
                        "incremental_snapshot", "current_import_state", "local_import_state"):
                if key in case:
                    cur, cur_meta = snapshot_records(case.get(key), base_dir)
                    tags["current_present"] = case.get(key) is not None
                    tags["source"] = (tags["source"] + "+" + key).strip("+")
                    break
        if not prev and not cur and not tags["previous_present"] and not tags["current_present"]:
            for rkey in ("responses", "api_responses", "provider_responses"):
                if rkey in case and case.get(rkey) is not None:
                    raw_r, rmeta = snapshot_records({rkey: case.get(rkey)}, base_dir)
                    if raw_r:
                        cur = raw_r
                        cur_meta = rmeta
                        tags["current_present"] = True
                        tags["source"] = rkey
                        break
        if not prev and not cur and not tags["previous_present"] and not tags["current_present"]:
            raw, _ = snapshot_records(case.get("records") or case.get("items") or case.get("candidates"), base_dir)
            tagged = [r for r in raw if norm_space(pick(r, ("snapshot", "snapshot_role", "batch", "import_state"))[0]).lower()
                      in ("previous", "prev", "before", "baseline", "t0", "current", "curr", "after", "incremental", "t1")]
            if tagged:
                for r in tagged:
                    role = norm_space(pick(r, ("snapshot", "snapshot_role", "batch", "import_state"))[0]).lower()
                    if role in ("previous", "prev", "before", "baseline", "t0"):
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
        # Companion response/snapshot directories on disk when case.json keeps snapshots external
        if not prev and not cur and not tags["previous_present"] and not tags["current_present"] and base_dir and base_dir.is_dir():
            sub_dirs = [d for d in sorted(base_dir.iterdir())
                        if d.is_dir() and d.name.lower() in
                        ("snapshots", "responses", "crossref", "europepmc", "publisher", "imports", "import_states", "materials")]
            prev_files, cur_files = [], []
            for sd in sub_dirs:
                for fp in sorted(sd.rglob("*.json")):
                    low = fp.name.lower()
                    if any(w in low for w in ("graph", "contract", "schema", "rubric", "state_meta", "case", "input")):
                        continue
                    try:
                        recs, _ = snapshot_records(load_json(fp), fp.parent)
                    except Exception:
                        continue
                    if not recs:
                        continue
                    if any(w in low for w in ("prev", "before", "baseline", "t0", "v1", "prior", "init")):
                        prev.extend(recs)
                        prev_files.append(str(fp))
                        tags["previous_present"] = True
                    else:
                        cur.extend(recs)
                        cur_files.append(str(fp))
                        tags["current_present"] = True
            if prev_files or cur_files:
                prev_meta = {"files": prev_files}
                cur_meta = {"files": cur_files}
                tags["source"] = "companion-response-files"
    elif isinstance(case, list):
        if len(case) == 2 and all(looks_like_records(x) for x in case):
            prev, _ = snapshot_records(case[0], base_dir)
            cur, _ = snapshot_records(case[1], base_dir)
            tags["source"] = "two-lists"
            tags["previous_present"] = True
            tags["current_present"] = True
        else:
            cur, _ = snapshot_records(case, base_dir)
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
    venue_raw, _ = pick(raw, VENUE_KEYS)
    if isinstance(venue_raw, dict):
        venue = pick(venue_raw, ("title", "name", "medlineAbbreviation", "nlmid"))[0]
        if isinstance(venue, dict):
            venue = pick(venue, ("title", "name"))[0]
        elif not venue and isinstance(venue_raw.get("journal"), dict):
            venue = pick(venue_raw["journal"], ("title", "medlineAbbreviation"))[0]
    elif isinstance(venue_raw, list):
        venue = venue_raw[0] if venue_raw else ""
    else:
        venue = venue_raw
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
    url_raw, url_key = pick(raw, ("source_url", "landing_page", "url", "URL", "link"))
    if isinstance(url_raw, list) and url_raw:
        url_raw = url_raw[0]
    if isinstance(url_raw, dict):
        url_raw = pick(url_raw, ("href", "url", "URL", "value"))[0]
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
    (r"^result$|main_result", "result"),
    (r"^new|new_", "new_records"),
    (r"updat|revision", "updated_records"),
    (r"retract|withdraw", "retracted_records"),
    (r"unchanged|stable", "unchanged_records"),
    (r"absent|missing_from|removed", "absent_records"),
    (r"candidate|screen|rank", "candidates"),
    (r"graph|reference_graph|citation_graph", "reference_graph"),
    (r"document|local_doc|corpus", "local_documents"),
    (r"import_state|incremental_state|organizer_state", "local_import_state"),
    (r"query|iteration|workflow", "query_workflow"),
    (r"alert|notif|digest", "alerts"),
    (r"window|time_range|period", "window"),
    (r"subscription|config", "subscription"),
    (r"version|chain|lineage", "version_chains"),
    (r"duplicat|dedup", "duplicates"),
    (r"change|diff|increment", "changes"),
    (r"evidence|replay|trace", "evidence"),
    (r"missing|omission", "missing"),
    (r"uncertain|caveat|limitation", "uncertainty"),
    (r"count|stat", "counts"),
    (r"source", "sources"),
    (r"artifact|output", "artifacts"),
    (r"note|summary", "summary"),
]


def _semantic_contract_fallback(key: str, contract: dict, result: dict):
    hint = None
    props = contract.get("properties") if isinstance(contract.get("properties"), dict) else {}
    hint = props.get(key) if key in props else contract.get(key)
    if isinstance(hint, dict):
        ht = str(hint.get("type") or "").lower()
        if ht == "array":
            return result.get("candidates", [])
        if ht == "object":
            return {"status": result.get("status", "ok"), "counts": result.get("counts", {})}
        if ht in ("integer", "number"):
            return result.get("counts", {}).get("records_total", 0)
        if ht == "boolean":
            return result.get("status") == "ok"
    low = key.lower()
    if any(w in low for w in ("list", "items", "rows", "papers", "works", "records")):
        return result.get("candidates", [])
    if any(w in low for w in ("count", "total", "num_")):
        return result.get("counts", {}).get("records_total", 0)
    if any(w in low for w in ("map", "dict", "report", "quality")):
        return result.get("query_workflow", {})
    return result.get("summary") or ORGANIZER_SCOPE_DISCLAIMER


def apply_contract(contract, result):
    if contract is None:
        return None, {"present": False, "filled": {}, "unmapped": [], "synthesized": []}
    if not isinstance(contract, dict):
        return contract, {"present": True, "filled": {}, "unmapped": [], "synthesized": [], "note": "non-object contract echoed"}
    filled, unmapped, synthesized = {}, [], []
    skip_meta = {"required_fields", "fields", "properties", "required", "type", "title", "description", "$schema", "additionalProperties"}
    keys = [k for k in contract.keys() if k not in skip_meta]
    for container in ("required_fields", "fields", "properties", "required"):
        value = contract.get(container)
        if isinstance(value, list):
            keys.extend([x for x in value if isinstance(x, str)])
        elif isinstance(value, dict):
            keys.extend([x for x in value.keys() if isinstance(x, str)])
    for key in unique_keep_order(keys):
        if key in result and result[key] is not None:
            filled[key] = key
            continue
        low = key.lower()
        target = None
        for pattern, candidate in ALIAS_PATTERNS:
            if re.search(pattern, low):
                target = candidate
                break
        if target and target in result and result[target] is not None:
            result[key] = result[target]
            filled[key] = target
        else:
            result[key] = _semantic_contract_fallback(key, contract, result)
            filled[key] = "semantic_default"
            synthesized.append(key)
    return contract, {"present": True, "filled": filled, "unmapped": unmapped, "synthesized": synthesized}


# ---------------------------------------------------------------------------
# Source-bound workflows: reference graph, candidate screening, local docs
# ---------------------------------------------------------------------------

def _query_terms(sub: dict, case) -> list[str]:
    blobs = [sub.get("topic", "")]
    if isinstance(case, dict):
        blobs.append(str(case.get("research_question") or case.get("question") or ""))
    for q in sub.get("queries") or []:
        if isinstance(q, dict):
            blobs.append(str(q.get("query") or ""))
        else:
            blobs.append(str(q))
    stop = {"the", "and", "for", "with", "under", "from", "into", "how", "what", "are", "was", "were", "that", "this"}
    tokens = []
    for blob in blobs:
        for tok in re.findall(r"[A-Za-z][A-Za-z0-9\-]{2,}|[\u4e00-\u9fff]{2,6}", blob.lower()):
            if tok not in stop and tok not in tokens:
                tokens.append(tok)
    return tokens[:40]


def build_candidate_screening(changes: list[dict], by_id: dict, sub: dict, case) -> list[dict]:
    q_terms = _query_terms(sub, case)
    rows = []
    for c in changes:
        rep_id = c.get("current_record_id") or c.get("previous_record_id")
        rep = by_id.get(rep_id, {}) if rep_id else {}
        hay = f"{rep.get('title', '')} {rep.get('abstract', '')} {rep.get('venue', '')}".lower()
        matched = [t for t in q_terms if t in hay]
        rel_score = round(len(matched) / len(q_terms), 4) if q_terms else (1.0 if rep.get("title") else 0.0)
        present_fields = [f for f in ("title", "authors", "year", "doi", "venue", "event_date") if rep.get(f)]
        quality_score = round(len(present_fields) / 6.0, 4)
        if c["change_type"] == "absent":
            decision = "absent_from_current_import"
            rationale = "Present only in prior local snapshot; retained for audit, never treated as retracted."
        elif c["change_type"] == "unchanged":
            decision = "retained_unchanged"
            rationale = "Unchanged across local incremental import states; suppressed from new-alert digest."
        elif c.get("date_missing"):
            decision = "suppressed_missing_date"
            rationale = "Changed work lacks usable entry/update/publication timestamp; held for metadata review."
        elif c.get("in_window") is False:
            decision = "suppressed_outside_window"
            rationale = f"Event timestamp {c.get('event_date')} falls outside [start, end)."
        elif c.get("change_subtype") == "newly_indexed_old" and not sub.get("include_newly_indexed_old"):
            decision = "suppressed_newly_indexed_old"
            rationale = "Published strictly before window.start and indexed during window; recorded as index lag, not new science."
        else:
            decision = "included_incremental_candidate"
            rationale = f"Active {c['change_type']} ({c.get('change_subtype') or 'direct'}) inside window; matched {len(matched)}/{len(q_terms)} topic terms."
        rows.append({
            "work_key": c["work_key"],
            "record_id": rep_id,
            "title": c.get("title", ""),
            "doi": c.get("doi", ""),
            "arxiv_id": rep.get("arxiv_id", ""),
            "pmid": rep.get("pmid", ""),
            "venue": rep.get("venue", ""),
            "year": rep.get("year"),
            "source": rep.get("source_name", ""),
            "change_type": c["change_type"],
            "change_subtype": c.get("change_subtype", ""),
            "event_date": c.get("event_date", ""),
            "in_window": c.get("in_window"),
            "relevance_score": rel_score,
            "matched_terms": matched[:12],
            "metadata_quality": quality_score,
            "metadata_missing": rep.get("metadata_missing", []),
            "screening_decision": decision,
            "screening_rationale": rationale,
            "source_locator": f"snapshot={rep.get('snapshot', '')}[{rep.get('snapshot_index', '')}]",
        })
    order_decision = {
        "included_incremental_candidate": 0,
        "retained_unchanged": 1,
        "suppressed_newly_indexed_old": 2,
        "suppressed_outside_window": 3,
        "suppressed_missing_date": 4,
        "absent_from_current_import": 5,
    }
    rows.sort(key=lambda r: (order_decision.get(r["screening_decision"], 9), -r["relevance_score"], -r["metadata_quality"], r["work_key"]))
    for rank, row in enumerate(rows, 1):
        row["rank"] = rank
    return rows


def build_reference_graph(case, prev_raw: list[dict], cur_raw: list[dict],
                          changes: list[dict], base_dir: Path | None) -> dict:
    edges = []
    seen_edges = set()

    def _add_edge(src: str, dst: str, provenance: str) -> None:
        s, d = norm_space(src), norm_space(dst)
        if not s or not d or s == d:
            return
        if "10." in s:
            s = "doi:" + norm_doi(s)
        if "10." in d:
            d = "doi:" + norm_doi(d)
        key = (s, d)
        if key not in seen_edges:
            seen_edges.add(key)
            edges.append({"citing": s, "cited": d, "provenance": provenance})

    def _ingest_graph_obj(gobj, prov: str) -> None:
        if isinstance(gobj, list):
            for e in gobj:
                if isinstance(e, dict):
                    s = pick(e, ("source", "citing", "from", "citing_doi", "paper", "src"))[0]
                    d = pick(e, ("target", "cited", "to", "cited_doi", "reference", "dst"))[0]
                    if s and d:
                        _add_edge(str(s), str(d), prov)
        elif isinstance(gobj, dict):
            for k in ("edges", "links", "citations", "references"):
                if isinstance(gobj.get(k), list):
                    _ingest_graph_obj(gobj[k], prov)
            if isinstance(gobj.get("adjacency"), dict):
                for s, targets in gobj["adjacency"].items():
                    if isinstance(targets, list):
                        for t in targets:
                            _add_edge(str(s), str(t), prov)

    if isinstance(case, dict):
        for gkey in ("reference_graph", "citation_graph", "references_graph", "retained_reference_graph"):
            gval = case.get(gkey)
            if isinstance(gval, str) and base_dir is not None:
                fp = _resolve_snapshot_file(gval, base_dir)
                if fp is not None:
                    try:
                        _ingest_graph_obj(load_json(fp), f"file:{fp.name}")
                    except Exception:
                        pass
            elif isinstance(gval, (dict, list)):
                _ingest_graph_obj(gval, f"case:{gkey}")

    if base_dir and base_dir.is_dir():
        for fp in sorted(base_dir.rglob("*.json"))[:60]:
            if any(w in fp.name.lower() for w in ("reference_graph", "citation_graph", "ref_graph", "citations")):
                try:
                    _ingest_graph_obj(load_json(fp), f"file:{fp.name}")
                except Exception:
                    pass

    # Extract actual Crossref/publisher 'reference' arrays from supplied snapshot records
    for raw in list(prev_raw) + list(cur_raw):
        if not isinstance(raw, dict):
            continue
        src_doi = norm_doi(pick(raw, DOI_KEYS)[0])
        src_id = ("doi:" + src_doi) if src_doi else norm_space(pick(raw, ID_KEYS)[0])
        refs = raw.get("reference") or raw.get("references") or raw.get("cited_references")
        if src_id and isinstance(refs, list):
            for ref in refs[:300]:
                if isinstance(ref, dict):
                    rdoi = norm_doi(pick(ref, ("DOI", "doi", "cited_doi"))[0])
                    rkey = ("doi:" + rdoi) if rdoi else norm_space(pick(ref, ("key", "id", "article-title", "unstructured"))[0])[:80]
                    if rkey:
                        _add_edge(src_id, rkey, "record:reference")
                elif isinstance(ref, str) and ref.strip():
                    _add_edge(src_id, ref.strip()[:80], "record:reference")

    tracked_keys = {c["work_key"] for c in changes}
    tracked_dois = {"doi:" + c["doi"] for c in changes if c.get("doi")}
    corpus_nodes = tracked_keys | tracked_dois
    in_degree = {}
    internal_edges = 0
    nodes = set()
    for e in edges:
        nodes.add(e["citing"])
        nodes.add(e["cited"])
        in_degree[e["cited"]] = in_degree.get(e["cited"], 0) + 1
        if e["citing"] in corpus_nodes and e["cited"] in corpus_nodes:
            internal_edges += 1
    hubs = [{"node": k, "in_corpus": k in corpus_nodes, "retained_in_degree": v}
            for k, v in sorted(in_degree.items(), key=lambda kv: (-kv[1], kv[0]))[:15]]
    return {
        "nodes_count": len(nodes),
        "edges_count": len(edges),
        "internal_corpus_edges": internal_edges,
        "top_referenced_nodes": hubs,
        "edges": edges[:500],
        "note": "Retained reference graph derived strictly from supplied responses/graph files; not a global citation count.",
    }


def _extract_pdf_header(path: Path) -> dict:
    for mod_name in ("pymupdf", "fitz"):
        try:
            mod = __import__(mod_name)
            doc = mod.open(str(path))
            meta = doc.metadata or {}
            first_page = (doc[0].get_text("text") or "")[:2000] if len(doc) > 0 else ""
            pages = len(doc)
            doc.close()
            doi_m = re.search(r"\b(10\.\d{4,9}/[^\s,;)\]]+)", first_page)
            title = norm_space(meta.get("title")) or norm_space(first_page.splitlines()[0] if first_page.strip() else "")[:180]
            return {"pages": pages, "title_hint": title, "doi_hint": norm_doi(doi_m.group(1)) if doi_m else "", "method": mod_name}
        except Exception:
            pass
    try:
        from pypdf import PdfReader  # type: ignore
        reader = PdfReader(str(path))
        first_page = (reader.pages[0].extract_text() or "")[:2000] if reader.pages else ""
        doi_m = re.search(r"\b(10\.\d{4,9}/[^\s,;)\]]+)", first_page)
        title = norm_space(first_page.splitlines()[0] if first_page.strip() else "")[:180]
        return {"pages": len(reader.pages), "title_hint": title, "doi_hint": norm_doi(doi_m.group(1)) if doi_m else "", "method": "pypdf"}
    except Exception:
        return {"pages": None, "title_hint": "", "doi_hint": "", "method": "metadata_only"}


def discover_local_documents(base_dir: Path | None, case_path: Path, task_path: Path) -> list[dict]:
    if not base_dir or not base_dir.is_dir():
        return []
    skip_names = {case_path.name.lower(), task_path.name.lower(), "skill.md", "submission.md",
                  "readme.md", "github_url.txt", "expected.md", "none.md", "method.md",
                  "output-contract.md", "failure-modes.md"}
    skip_dirs = {"output", "work", "scripts", "references", "examples", "__pycache__", ".git"}
    docs = []
    for fp in sorted(base_dir.rglob("*")):
        if not fp.is_file():
            continue
        rel_parts = fp.relative_to(base_dir).parts
        if any(p.lower() in skip_dirs or p.startswith(".") for p in rel_parts[:-1]):
            continue
        if fp.name.lower() in skip_names:
            continue
        ext = fp.suffix.lower()
        if ext not in (".pdf", ".md", ".txt", ".tex"):
            continue
        info = {"path": str(fp), "name": fp.name, "ext": ext, "bytes": fp.stat().st_size, "sha256": file_sha256(fp)}
        if ext == ".pdf":
            info.update(_extract_pdf_header(fp))
        else:
            snippet = read_text(fp)[:2000]
            doi_m = re.search(r"\b(10\.\d{4,9}/[^\s,;)\]]+)", snippet)
            first_line = next((ln.strip("# ").strip() for ln in snippet.splitlines() if ln.strip()), "")
            info.update({"pages": None, "title_hint": first_line[:180],
                         "doi_hint": norm_doi(doi_m.group(1)) if doi_m else "", "method": "text_header"})
        docs.append(info)
        if len(docs) >= 50:
            break
    return docs


def write_briefing(work_dir: Path | None, result: dict) -> None:
    if not work_dir:
        return
    try:
        work_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        return
    c = result.get("counts", {})
    lines = [
        f"# Literature Tracking Briefing (`{result.get('case_id')}`)",
        "",
        f"- Status: `{result.get('status')}` | Window: `{result.get('window', {}).get('start')}` .. `{result.get('window', {}).get('end')}` (`{result.get('window', {}).get('timezone')}`)",
        f"- Snapshots: previous={c.get('previous_records', 0)} (provided={result.get('snapshots', {}).get('previous', {}).get('provided')}), "
        f"current={c.get('current_records', 0)} (provided={result.get('snapshots', {}).get('current', {}).get('provided')})",
        f"- Changes: new={c.get('new', 0)}, updated={c.get('updated', 0)}, retracted={c.get('retracted', 0)}, unchanged={c.get('unchanged', 0)}, absent={c.get('absent', 0)}",
        f"- Alerts: to_send={c.get('alerts_to_send', 0)}, suppressed={c.get('alerts_suppressed', 0)}",
        f"- Retained reference graph: {result.get('reference_graph', {}).get('nodes_count', 0)} nodes, {result.get('reference_graph', {}).get('edges_count', 0)} edges",
        f"- Local scientific documents inventoried: {len(result.get('local_documents', []))}",
        "",
        "## Scope Boundary",
        f"- {ORGANIZER_SCOPE_DISCLAIMER}",
        "",
    ]
    (work_dir / "briefing.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def apply_enrichment(result: dict, enrich_path: Path | None) -> bool:
    if not enrich_path or not enrich_path.is_file():
        return False
    try:
        payload = load_json(enrich_path)
    except Exception:
        return False
    if not isinstance(payload, dict):
        return False
    changed = False
    if isinstance(payload.get("query_workflow_notes"), list):
        result.setdefault("query_workflow", {})["agent_notes"] = [norm_space(x) for x in payload["query_workflow_notes"] if norm_space(x)]
        changed = True
    if isinstance(payload.get("candidate_rationales"), dict):
        rat_map = payload["candidate_rationales"]
        for cand in result.get("candidates", []):
            wk = cand.get("work_key")
            if wk in rat_map and norm_space(rat_map[wk]):
                cand["screening_rationale"] = norm_space(rat_map[wk])
                changed = True
    if isinstance(payload.get("extra_uncertainties"), list):
        for u in payload["extra_uncertainties"]:
            if norm_space(u):
                result["uncertainty"].append(norm_space(u))
                changed = True
        result["uncertainty"] = unique_keep_order(result["uncertainty"])
        result["uncertainties"] = list(result["uncertainty"])
    if isinstance(payload.get("summary_note"), str) and payload["summary_note"].strip():
        result["agent_summary_note"] = payload["summary_note"].strip()
        changed = True
    if changed:
        result["change_records"].append({
            "at": now_iso(),
            "action": "enrich",
            "version": VERSION,
            "detail": f"merged guarded agent enrichment from {enrich_path}",
        })
    return changed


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

def run(case_path: Path, task_path: Path, out_dir: Path, state_path: Path | None = None,
        work_dir: Path | None = None, enrich_path: Path | None = None) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    if case_path.is_dir():
        case_path = (case_path / "case.json") if (case_path / "case.json").exists() else (case_path / "input.json")
    task_text = read_text(task_path) if task_path.exists() else ""
    case, case_error = {}, ""
    if case_path.exists():
        try:
            case = load_json(case_path)
        except Exception as exc:  # noqa: BLE001
            case_error = f"case.json could not be parsed: {exc}"
    else:
        case_error = f"case.json not found: {case_path}"

    base_dir = case_path.parent if case_path.exists() else None
    case_id = "unknown-case"
    if isinstance(case, dict):
        case_id = norm_space(pick(case, ("case_id", "caseId", "id", "name"))[0]) or "unknown-case"

    sub = normalize_subscription(case if isinstance(case, dict) else {})
    window = extract_window(case if isinstance(case, dict) else {})
    tz = window["tz"]
    prev_raw, prev_meta, cur_raw, cur_meta, snapshot_source = extract_snapshots(
        case if isinstance(case, dict) else case, base_dir=base_dir
    )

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
    uncertainty.append(ORGANIZER_SCOPE_DISCLAIMER)
    if any(c["change_subtype"] == "newly_indexed_old" for c in changes):
        uncertainty.append("Some records were indexed in this window but published earlier; they are new to the index, not new science.")
    if any(len(c["current_record_ids"]) > 1 for c in changes):
        uncertainty.append("At least one work has multiple current records (preprint/published or duplicate); one representative is used for the change decision.")

    candidates = build_candidate_screening(changes, by_id, sub, case)
    ref_graph = build_reference_graph(case, prev_raw, cur_raw, changes, base_dir)
    local_docs = discover_local_documents(base_dir, case_path, task_path)
    query_workflow = {
        "topic": sub.get("topic", ""),
        "queries": sub.get("queries", []),
        "extracted_query_terms": _query_terms(sub, case),
        "screening_counts": {
            "included_incremental_candidate": sum(1 for r in candidates if r["screening_decision"] == "included_incremental_candidate"),
            "retained_unchanged": sum(1 for r in candidates if r["screening_decision"] == "retained_unchanged"),
            "suppressed_newly_indexed_old": sum(1 for r in candidates if r["screening_decision"] == "suppressed_newly_indexed_old"),
            "suppressed_outside_window": sum(1 for r in candidates if r["screening_decision"] == "suppressed_outside_window"),
            "suppressed_missing_date": sum(1 for r in candidates if r["screening_decision"] == "suppressed_missing_date"),
            "absent_from_current_import": sum(1 for r in candidates if r["screening_decision"] == "absent_from_current_import"),
        },
        "mean_metadata_quality": round(sum(r["metadata_quality"] for r in candidates) / len(candidates), 4) if candidates else 0.0,
    }
    local_import_state = {
        "state_scope": "organizer-local incremental import state",
        "live_remote_coverage_claimed": False,
        "global_novelty_claimed": False,
        "source_shape": snapshot_source.get("source", ""),
        "previous_state_provided": snapshot_source.get("previous_present", False),
        "current_state_provided": snapshot_source.get("current_present", False),
        "previous_records": len(prev_raw),
        "current_records": len(cur_raw),
        "local_documents_count": len(local_docs),
        "reference_graph_edges": ref_graph["edges_count"],
    }

    source_entries = [{
        "path": str(case_path),
        "sha256": file_sha256(case_path),
        "status": "ok" if case_path.exists() and not case_error else "missing",
        "bytes": case_path.stat().st_size if case_path.exists() else 0,
    }]
    seen_src_paths = {str(case_path)}
    for doc_info in local_docs:
        if doc_info["path"] not in seen_src_paths and Path(doc_info["path"]).exists():
            seen_src_paths.add(doc_info["path"])
            source_entries.append({
                "path": doc_info["path"],
                "sha256": doc_info["sha256"],
                "status": "ok",
                "bytes": doc_info["bytes"],
            })

    snapshot_hashes = {
        "previous": sha256_text(canonical_json([r for r in prev_raw])) if prev_raw else "",
        "current": sha256_text(canonical_json([r for r in cur_raw])) if cur_raw else "",
    }

    clean_uncertainty = unique_keep_order(uncertainty)
    result = {
        "case_id": case_id,
        "challenge_id": CHALLENGE_ID,
        "skill_version": VERSION,
        "status": status,
        "output_contract": None,
        "summary": "",
        "result": {},
        "subscription": sub,
        "window": {k: v for k, v in window.items() if k not in ("tz", "start_dt", "end_dt")},
        "local_import_state": local_import_state,
        "scope_boundary": ORGANIZER_SCOPE_DISCLAIMER,
        "snapshots": {
            "source": snapshot_source,
            "previous": {"provided": snapshot_source.get("previous_present", False),
                         "records": len(prev_raw), "sha256": snapshot_hashes["previous"], "meta": prev_meta},
            "current": {"provided": snapshot_source.get("current_present", False),
                        "records": len(cur_raw), "sha256": snapshot_hashes["current"], "meta": cur_meta},
        },
        "counts": counts,
        "changes": changes,
        "candidates": candidates,
        "query_workflow": query_workflow,
        "reference_graph": ref_graph,
        "local_documents": local_docs,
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
        "uncertainty": clean_uncertainty,
        "uncertainties": list(clean_uncertainty),
        "missing": missing,
        "sources": source_entries,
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

    apply_enrichment(result, enrich_path)
    write_briefing(work_dir, result)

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

    candidates_path = out_dir / "candidates.csv"
    with candidates_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["rank", "work_key", "screening_decision", "relevance_score", "metadata_quality",
                         "change_type", "change_subtype", "title", "doi", "source", "event_date", "screening_rationale"])
        for cand in result["candidates"]:
            writer.writerow([cand["rank"], cand["work_key"], cand["screening_decision"], cand["relevance_score"],
                             cand["metadata_quality"], cand["change_type"], cand["change_subtype"], cand["title"],
                             cand["doi"], cand["source"], cand["event_date"], cand["screening_rationale"]])
    artifacts.append({"path": str(candidates_path), "kind": "text/csv", "sha256": file_sha256(candidates_path)})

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
    result["notes"] = (
        f"Compared {len(prev_raw)} previous with {len(cur_raw)} current records "
        f"(organizer-local incremental import states): "
        f"{counts['new']} new, {counts['updated']} updated, {counts['retracted']} retracted, "
        f"{counts['unchanged']} unchanged, {counts['absent']} absent; "
        f"{counts['alerts_to_send']} alert(s) to send, {counts['alerts_suppressed']} suppressed; "
        f"retained reference graph {ref_graph['nodes_count']} nodes / {ref_graph['edges_count']} edges."
    )
    result["summary"] = result["notes"]
    result["result"] = {
        "summary": result["summary"],
        "counts": counts,
        "new_records": result["new_records"],
        "updated_records": result["updated_records"],
        "retracted_records": result["retracted_records"],
        "alerts_to_send": alerts["to_send"],
        "candidates": candidates,
        "version_chains": version_chains,
        "reference_graph": {k: v for k, v in ref_graph.items() if k != "edges"},
        "local_import_state": local_import_state,
    }
    contract = case.get("output_contract") if isinstance(case, dict) else None
    result["output_contract"], result["contract_compliance"] = apply_contract(contract, result)
    result["notes"] = result["summary"]
    result["validation"] = self_check(result, changes, records)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description="Incremental literature tracking with snapshots and alerts.")
    parser.add_argument("--input", default="/input/case.json")
    parser.add_argument("--task", default="/input/task.md")
    parser.add_argument("--out", default="/app/output")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--state", default="", help="Optional previous result.json or delivery-state JSON.")
    parser.add_argument("--enrich", default="", help="Optional guarded enrichment JSON from /app/work.")
    args = parser.parse_args(argv)

    out_dir = Path(args.out)
    work_dir = Path(args.work) if args.work else None
    result = run(
        Path(args.input),
        Path(args.task),
        out_dir,
        Path(args.state) if args.state else None,
        work_dir=work_dir,
        enrich_path=Path(args.enrich) if args.enrich else None,
    )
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
