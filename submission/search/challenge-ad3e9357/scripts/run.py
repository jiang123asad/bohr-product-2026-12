#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Patent and technical-literature search result builder.

Groups patent publications into families, selects a canonical member, parses
claims, records legal status with explicit caveats, and scores technical
relevance to the supplied problem using only lexical evidence.  It never
invents a patent number, a legal status, a claim, or legal advice.

Standard library only.  No network calls, no credentials.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
import unicodedata
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path

VERSION = "1.0.0"
CHALLENGE_ID = "challenge-ad3e9357"

RECORD_CONTAINER_KEYS = ("patents", "records", "publications", "documents", "results", "patent_records")
FAMILY_CONTAINER_KEYS = ("families", "patent_families", "family_groups")
TITLE_KEYS = ("title", "invention_title", "patent_title", "name")
ABSTRACT_KEYS = ("abstract", "summary", "abstract_text")
CLAIMS_KEYS = ("claims", "claim_set", "claim_text")
PUB_KEYS = ("publication_number", "publication_no", "pub_number", "pubno", "document_number", "patent_number")
APP_KEYS = ("application_number", "application_no", "app_number", "appno")
FAMILY_KEYS = ("family_id", "simple_family_id", "patent_family_id", "family", "family_key")
PRIORITY_KEYS = ("priority_number", "priority_application", "priority", "priority_numbers", "earliest_priority")
PRIORITY_DATE_KEYS = ("priority_date", "earliest_priority_date", "priority_date_earliest")
FILING_KEYS = ("filing_date", "application_date", "filed_date")
PUB_DATE_KEYS = ("publication_date", "pub_date", "published_date")
GRANT_KEYS = ("grant_date", "granted_date", "issue_date")
ASSIGNEE_KEYS = ("assignee", "applicant", "applicants", "assignees", "owner", "patent_assignee")
INVENTOR_KEYS = ("inventor", "inventors")
STATUS_KEYS = ("legal_status", "status", "patent_status", "legal_status_raw", "status_raw")
STATUS_DATE_KEYS = ("legal_status_date", "status_date", "as_of", "legal_status_as_of")
JURISDICTION_KEYS = ("jurisdiction", "country", "country_code", "office")
KIND_KEYS = ("kind_code", "kind", "doc_kind")
ID_KEYS = ("patent_id", "record_id", "id", "document_id", "_map_id")

DATE_FIELDS = ("priority_date", "filing_date", "publication_date", "grant_date")
STATUS_LABELS = ("granted", "granted_inferred", "pending", "expired", "lapsed", "revoked",
                 "abandoned", "published", "unknown")
RELEVANCE_LEVELS = ("high", "medium", "low", "none", "unknown")

STOPWORDS = set("""
a an and are as at be by for from has have in into is it its of on or that the their
this to was were with without using used method methods device system apparatus
patent invention disclosure claim claims embodiment present provides provided
""".split())

FAILURE_STATUSES = {"timeout", "timed_out", "error", "failed", "failure", "unavailable",
                    "permission_denied", "forbidden", "rate_limited", "quota_exceeded"}

STATUS_MAP = (
    ("granted", ("granted", "active", "in force", "in-force", "issued", "registered", "maintained")),
    ("pending", ("pending", "under examination", "under review", "application published",
                 "published application", "awaiting examination", "not granted")),
    ("expired", ("expired",)),
    ("lapsed", ("lapsed", "ceased", "not in force")),
    ("revoked", ("revoked", "invalidated", "cancelled")),
    ("abandoned", ("abandoned", "withdrawn", "refused")),
    ("published", ("published", "publication")),
)


# ---------------------------------------------------------------------------
# Helpers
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


def canonical_json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def norm_space(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        value = " ".join(str(x) for x in value)
    return re.sub(r"\s+", " ", str(value)).strip()


def unique_keep_order(items):
    seen, out = set(), []
    for item in items:
        key = canonical_json(item) if isinstance(item, (dict, list)) else str(item)
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def pick(raw, keys):
    if not isinstance(raw, dict):
        return None, None
    for key in keys:
        if key in raw:
            value = raw[key]
            if value not in (None, "", [], {}):
                return value, key
    return None, None


def tokenize(text: str):
    out = []
    for tok in re.findall(r"[A-Za-z][A-Za-z0-9\-]{1,}|[\u4e00-\u9fff]{2,}", norm_space(text).lower()):
        if tok in STOPWORDS or len(tok) < 3:
            continue
        if len(tok) > 3 and tok.endswith("ies"):
            tok = tok[:-3] + "y"
        elif len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
            tok = tok[:-1]
        out.append(tok)
    return unique_keep_order(out)


def term_present(term: str, text: str) -> bool:
    term = norm_space(term).lower()
    if not term:
        return False
    if term in text.lower():
        return True
    tt = set(tokenize(term))
    return bool(tt) and tt <= set(tokenize(text))


def similarity(a: str, b: str) -> float:
    a, b = norm_space(a).lower(), norm_space(b).lower()
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return round(SequenceMatcher(None, a, b).ratio(), 4)


def parse_date(value):
    """Return (YYYY-MM-DD or YYYY-MM or YYYY, precision), or (None, None)."""
    text = norm_space(value)
    if not text:
        return None, None
    match = re.search(r"\b(1[89]\d{2}|20\d{2}|21\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})", text)
    if match:
        year, month, day = int(match.group(1)), int(match.group(2)), int(match.group(3))
        if 1 <= month <= 12 and 1 <= day <= 31:
            return f"{year:04d}-{month:02d}-{day:02d}", "day"
    match = re.search(r"\b(1[89]\d{2}|20\d{2}|21\d{2})[-/.年](\d{1,2})\b", text)
    if match:
        year, month = int(match.group(1)), int(match.group(2))
        if 1 <= month <= 12:
            return f"{year:04d}-{month:02d}", "month"
    match = re.search(r"\b(1[89]\d{2}|20\d{2}|21\d{2})\b", text)
    if match:
        return match.group(1), "year"
    return None, None


def date_key(value):
    text = norm_space(value)
    if not text:
        return "9999-99-99"
    if re.match(r"^\d{4}$", text):
        return text + "-99-99"
    if re.match(r"^\d{4}-\d{2}$", text):
        return text + "-99"
    return text


# ---------------------------------------------------------------------------
# Patent number and status normalisation
# ---------------------------------------------------------------------------

def normalize_pubnum(value):
    raw = norm_space(value)
    if not raw:
        return {"raw": "", "canonical": "", "country": "", "body": "", "kind": "", "parsed": False}
    text = unicodedata.normalize("NFKC", raw).upper()
    text = text.replace("－", "-").replace("—", "-").replace("–", "-")
    compact = re.sub(r"[^A-Z0-9]", "", text)
    match = re.match(r"^([A-Z]{2})([0-9]{4,})([A-Z][0-9]?)?$", compact)
    if not match:
        return {"raw": raw, "canonical": compact or raw, "country": "", "body": "",
                "kind": "", "parsed": False}
    country, body, kind = match.group(1), match.group(2), match.group(3) or ""
    return {"raw": raw, "canonical": f"{country}{body}{kind}", "country": country,
            "body": body, "kind": kind, "parsed": True}


def normalize_number(value):
    text = unicodedata.normalize("NFKC", norm_space(value)).upper()
    return re.sub(r"[^A-Z0-9]", "", text)


def normalize_assignees(value):
    if value is None:
        return []
    if isinstance(value, str):
        parts = [p for p in re.split(r"[;,]", value) if norm_space(p)]
        return [norm_space(p) for p in parts] or [norm_space(value)]
    if isinstance(value, list):
        out = []
        for item in value:
            if isinstance(item, dict):
                out.append(norm_space(item.get("name") or item.get("assignee") or item.get("applicant")))
            else:
                out.append(norm_space(item))
        return [x for x in unique_keep_order(out) if x]
    if isinstance(value, dict):
        name = norm_space(value.get("name") or value.get("assignee") or value.get("applicant"))
        return [name] if name else []
    return [norm_space(value)]


def normalize_status(raw, kind_code):
    value, source_key = pick(raw, STATUS_KEYS)
    as_of_value, as_of_key = pick(raw, STATUS_DATE_KEYS)
    as_of, precision = (parse_date(as_of_value)[0], parse_date(as_of_value)[1]) if as_of_value else (None, None)
    events = raw.get("legal_status_events") or raw.get("status_events") if isinstance(raw, dict) else None
    status_source = "reported" if value else "not_supplied"
    raw_status = ""
    label = "unknown"
    if isinstance(value, dict):
        raw_status = norm_space(value.get("status") or value.get("label") or value.get("value"))
        as_of = as_of or parse_date(value.get("as_of") or value.get("date"))[0]
        events = events or value.get("events")
        status_source = norm_space(value.get("source")) or status_source
    elif value is not None:
        raw_status = norm_space(value)

    if raw_status:
        low = raw_status.lower()
        for mapped, cues in STATUS_MAP:
            if any(cue in low for cue in cues):
                label = mapped
                break
        if label == "unknown":
            status_source = "reported_unmapped"
    if label == "unknown" and kind_code[:1] in ("B", "C", "U"):
        label = "granted_inferred"
        status_source = "inferred_kind_code"

    confidence = {"reported": "reported", "reported_unmapped": "reported_unmapped",
                  "inferred_kind_code": "inferred_kind_code", "not_supplied": "unknown"}.get(status_source, "unknown")
    caveat = ("Legal status is shown as reported or inferred from the kind code, as of the supplied date; "
              "it is not a legal conclusion. Verify against the official patent register before relying on it. "
              "This output is not legal advice.")
    if not as_of:
        caveat = ("No legal-status as-of date was supplied. " + caveat)
    return {
        "label": label,
        "raw": raw_status,
        "as_of": as_of,
        "as_of_precision": precision,
        "source": status_source,
        "source_field": source_key or "",
        "as_of_field": as_of_key or "",
        "confidence": confidence,
        "events": events if isinstance(events, list) else [],
        "caveat": caveat,
    }


# ---------------------------------------------------------------------------
# Claims
# ---------------------------------------------------------------------------

def claim_type(text):
    low = text.lower()
    if re.search(r"\b(method|process|method of|process for)\b", low):
        return "method"
    if re.search(r"\b(device|apparatus|system|kit|assembly)\b", low):
        return "apparatus"
    if re.search(r"\b(composition|compound|formulation|mixture|material|electrolyte|membrane|slurry|paste)\b", low):
        return "composition"
    if re.search(r"\b(use of|for use)\b", low):
        return "use"
    if re.search(r"\b(computer|processor|memory|non-transitory)\b", low):
        return "computer"
    return "other"


def dependencies_of(text):
    deps = []
    for match in re.finditer(r"\bclaims?\s+(\d{1,3})(?:\s*(?:-|to|through|and|or|,)\s*(\d{1,3}))?", text, re.I):
        start = int(match.group(1))
        end = int(match.group(2)) if match.group(2) else start
        if end < start or end - start > 50:
            end = start
        deps.extend(range(start, end + 1))
    return sorted(set(deps))


def make_claim(number, text, independent=None, dependencies=None):
    text = norm_space(text)
    deps = sorted(set(dependencies or dependencies_of(text)))
    if independent is None:
        independent = not deps and not re.search(r"\b(according to|as claimed in|of claim|as in claim)\b", text, re.I)
    return {
        "number": int(number),
        "text": text,
        "independent": bool(independent),
        "dependencies": deps,
        "type": claim_type(text),
    }


def parse_claims(raw):
    value, source_key = pick(raw, CLAIMS_KEYS)
    if value is None:
        return {"available": False, "claims": [], "source_field": "", "note": "claims not supplied"}
    if isinstance(value, dict):
        value = value.get("claims") or value.get("items") or value.get("claim_set") or []
    if isinstance(value, str):
        parts = re.split(r"(?m)^\s*(\d{1,3})[.)]\s+", value)
        claims = []
        if len(parts) >= 3:
            for i in range(1, len(parts) - 1, 2):
                claims.append(make_claim(int(parts[i]), parts[i + 1]))
        elif value.strip():
            claims.append(make_claim(1, value))
        return {"available": bool(claims), "claims": claims, "source_field": source_key or "",
                "note": "" if claims else "claims text was empty"}
    if isinstance(value, list):
        claims = []
        for i, item in enumerate(value):
            if isinstance(item, dict):
                number = item.get("number") or item.get("claim_number") or item.get("no") or i + 1
                text = item.get("text") or item.get("claim_text") or item.get("body") or ""
                deps = item.get("dependencies") or item.get("depends_on") or item.get("depends")
                if isinstance(deps, str):
                    deps = [int(x) for x in re.findall(r"\d+", deps)]
                claims.append(make_claim(number, text, item.get("independent"), deps))
            else:
                claims.append(make_claim(i + 1, item))
        return {"available": bool(claims), "claims": claims, "source_field": source_key or "",
                "note": "" if claims else "claims list was empty"}
    return {"available": False, "claims": [], "source_field": source_key or "",
            "note": "claims in an unsupported shape"}


# ---------------------------------------------------------------------------
# Record extraction and normalisation
# ---------------------------------------------------------------------------

def looks_like_records(value):
    if not isinstance(value, list) or not value:
        return False
    dicts = [x for x in value if isinstance(x, dict)]
    if len(dicts) < max(1, int(0.6 * len(value))):
        return False
    return any(any(k in d for k in PUB_KEYS + TITLE_KEYS + CLAIMS_KEYS) for d in dicts)


def extract_records(case):
    raw_records = []
    if isinstance(case, list):
        raw_records = [dict(x) for x in case if isinstance(x, dict)]
    elif isinstance(case, dict):
        families, _ = pick(case, FAMILY_CONTAINER_KEYS)
        if isinstance(families, dict):
            families = [dict(v, family_id=(v.get("family_id") or k)) for k, v in families.items() if isinstance(v, dict)]
        if isinstance(families, list):
            for fam in families:
                if not isinstance(fam, dict):
                    continue
                hint = norm_space(fam.get("family_id") or fam.get("id") or fam.get("family_key"))
                members, _ = pick(fam, ("members", "patents", "publications", "records", "items"))
                if isinstance(members, list) and members:
                    for member in members:
                        if isinstance(member, dict):
                            item = dict(member)
                            if hint:
                                item["_family_hint"] = hint
                            raw_records.append(item)
                else:
                    item = dict(fam)
                    if hint:
                        item["_family_hint"] = hint
                    raw_records.append(item)
        records, _ = pick(case, RECORD_CONTAINER_KEYS)
        if isinstance(records, dict):
            for key, value in records.items():
                if isinstance(value, dict):
                    item = dict(value)
                    item.setdefault("_map_id", str(key))
                    raw_records.append(item)
        elif isinstance(records, list):
            raw_records.extend([dict(x) for x in records if isinstance(x, dict)])
        if not raw_records and isinstance(case.get("patents"), dict):
            for key, value in case["patents"].items():
                if isinstance(value, dict):
                    item = dict(value)
                    item.setdefault("_map_id", str(key))
                    raw_records.append(item)
    # De-duplicate identical publication numbers; keep first and merge missing fields.
    out, seen = [], {}
    for rec in raw_records:
        pub = normalize_pubnum(pick(rec, PUB_KEYS)[0])["canonical"]
        if pub and pub in seen:
            existing = seen[pub]
            for key, value in rec.items():
                if key not in existing or existing[key] in (None, "", [], {}):
                    existing[key] = value
                elif key == "_family_hint" and value != existing.get(key):
                    existing.setdefault("_family_hints", []).append(value)
            continue
        if pub:
            seen[pub] = rec
        out.append(rec)
    return out


def normalize_record(raw, index):
    pub_info = normalize_pubnum(pick(raw, PUB_KEYS)[0])
    title = norm_space(pick(raw, TITLE_KEYS)[0])
    abstract = norm_space(pick(raw, ABSTRACT_KEYS)[0])
    claims_info = parse_claims(raw)
    assignees = normalize_assignees(pick(raw, ASSIGNEE_KEYS)[0])
    priority_raw, priority_key = pick(raw, PRIORITY_KEYS)
    priority_numbers = []
    if isinstance(priority_raw, list):
        priority_numbers = [normalize_number(x) for x in priority_raw if norm_space(x)]
    elif priority_raw is not None:
        priority_numbers = [normalize_number(priority_raw)] if normalize_number(priority_raw) else []
    priority_date_raw, priority_date_key = pick(raw, PRIORITY_DATE_KEYS)
    priority_date, priority_precision = parse_date(priority_date_raw)
    filing_date = parse_date(pick(raw, FILING_KEYS)[0])[0]
    publication_date = parse_date(pick(raw, PUB_DATE_KEYS)[0])[0]
    grant_date = parse_date(pick(raw, GRANT_KEYS)[0])[0]
    jurisdiction = norm_space(pick(raw, JURISDICTION_KEYS)[0]) or pub_info["country"]
    kind = norm_space(pick(raw, KIND_KEYS)[0]) or pub_info["kind"]
    family_hint = norm_space(raw.get("_family_hint")) if isinstance(raw, dict) else ""
    family_field = norm_space(pick(raw, FAMILY_KEYS)[0])
    if family_field:
        family_hint = family_field
    legal_status = normalize_status(raw, kind)
    if priority_date and not legal_status.get("as_of"):
        legal_status["as_of"] = legal_status.get("as_of") or None
    return {
        "record_key": norm_space(pick(raw, ID_KEYS)[0]) or f"R{index + 1:03d}",
        "publication_number": pub_info["canonical"],
        "publication_number_raw": pub_info["raw"],
        "publication_number_parsed": pub_info["parsed"],
        "country": pub_info["country"] or jurisdiction,
        "jurisdiction": jurisdiction,
        "kind_code": kind,
        "title": title,
        "abstract": abstract,
        "claims": claims_info["claims"],
        "claims_available": claims_info["available"],
        "claims_source_field": claims_info["source_field"],
        "claims_note": claims_info["note"],
        "assignees": assignees,
        "inventors": normalize_assignees(pick(raw, INVENTOR_KEYS)[0]),
        "priority_numbers": unique_keep_order(priority_numbers),
        "priority_date": priority_date,
        "priority_date_raw": norm_space(priority_date_raw),
        "priority_precision": priority_precision,
        "priority_field": priority_date_key or "",
        "filing_date": filing_date,
        "publication_date": publication_date,
        "grant_date": grant_date,
        "family_hint": family_hint,
        "legal_status": legal_status,
        "technical_field": norm_space(raw.get("technical_field") or raw.get("field") or ""),
        "source": norm_space(raw.get("source") or raw.get("database") or ""),
        "source_index": index,
        "_raw": raw,
    }


# ---------------------------------------------------------------------------
# Family grouping
# ---------------------------------------------------------------------------

class UnionFind:
    def __init__(self, n):
        self.parent = list(range(n))
        self.rank = [0] * n

    def find(self, x):
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return False
        if self.rank[ra] < self.rank[rb]:
            ra, rb = rb, ra
        self.parent[rb] = ra
        if self.rank[ra] == self.rank[rb]:
            self.rank[ra] += 1
        return True


def group_families(records):
    n = len(records)
    uf = UnionFind(n)
    key_owner = {}
    rules = []

    def add_key(key, idx, rule):
        if not key:
            return
        if key in key_owner:
            if uf.union(key_owner[key], idx):
                rules.append({"rule": rule, "key": key, "a": key_owner[key], "b": idx})
        else:
            key_owner[key] = idx

    for i, rec in enumerate(records):
        if rec.get("family_hint"):
            add_key("fh:" + normalize_number(rec["family_hint"]), i, "explicit_family_id")
        for num in rec.get("priority_numbers", []):
            if num:
                add_key("pri:" + num, i, "shared_priority_number")
        raw = rec.get("_raw") or {}
        app = normalize_number(pick(raw, APP_KEYS)[0])
        if app:
            add_key("app:" + app, i, "shared_application_number")

    # Conservative fuzzy merge: same title, same first assignee, same priority date.
    for i in range(n):
        for j in range(i + 1, n):
            a, b = records[i], records[j]
            if uf.find(i) == uf.find(j):
                continue
            if a.get("family_hint") and b.get("family_hint") and normalize_number(a["family_hint"]) != normalize_number(b["family_hint"]):
                continue
            sim = similarity(a.get("title", ""), b.get("title", ""))
            if sim < 0.97:
                continue
            a_ass = a["assignees"][0].lower() if a["assignees"] else ""
            b_ass = b["assignees"][0].lower() if b["assignees"] else ""
            if not a_ass or a_ass != b_ass:
                continue
            if not a.get("priority_date") or a.get("priority_date") != b.get("priority_date"):
                continue
            if uf.union(i, j):
                rules.append({"rule": "fuzzy_title_assignee_priority", "key": f"{a_ass}|{a['priority_date']}",
                              "a": i, "b": j, "similarity": sim})

    groups = {}
    for i in range(n):
        groups.setdefault(uf.find(i), []).append(i)
    return list(groups.values()), rules


def family_priority(members):
    dates = [m["priority_date"] for m in members if m.get("priority_date")]
    return min(dates, key=date_key) if dates else None


def canonical_member(members):
    def score(member):
        status = member["legal_status"]["label"]
        value = 0
        reasons = []
        if status == "granted":
            value += 100
            reasons.append("reported granted")
        if member.get("grant_date"):
            value += 60
            reasons.append("grant date present")
        if member.get("kind_code", "")[:1] in ("B", "C"):
            value += 30
            reasons.append("grant-type kind code (inferred)")
        if member.get("claims_available"):
            value += 10
            reasons.append("claims available")
        return value, reasons

    ranked = []
    for member in members:
        value, reasons = score(member)
        ranked.append((value, date_key(member.get("publication_date")), member.get("publication_number") or "", member, reasons))
    ranked.sort(key=lambda x: (-x[0], x[1], x[2]))
    value, _date, _pub, member, reasons = ranked[0]
    return member, reasons, value


def family_id_for(members, explicit_hints):
    hints = sorted({normalize_number(h) for h in explicit_hints if h})
    if len(hints) == 1:
        return explicit_hints[0]
    return ""


# ---------------------------------------------------------------------------
# Relevance
# ---------------------------------------------------------------------------

def extract_query_features(case):
    if not isinstance(case, dict):
        return []
    features = []
    for key in ("query_features", "technical_features", "features", "keywords", "search_terms"):
        value = case.get(key)
        if isinstance(value, str):
            features.extend([p for p in re.split(r"[;,]", value) if norm_space(p)])
        elif isinstance(value, list):
            features.extend([norm_space(v) for v in value if norm_space(v)])
    if not features:
        problem = norm_space(case.get("technical_problem") or case.get("query") or case.get("search_question") or case.get("topic"))
        features.extend(tokenize(problem))
    return unique_keep_order([f for f in features if len(norm_space(f)) >= 2])[:40]


def find_quote(text, cue):
    if not text or not cue:
        return None
    pattern = r"\b" + re.escape(cue) + r"\b"
    match = re.search(pattern, text, re.I)
    if not match:
        return None
    start, end = match.start(), match.end()
    left, right = max(0, start - 120), min(len(text), end + 180)
    window = text[left:right]
    starts = [m.end() for m in re.finditer(r"[.!?\u3002\uff01\uff1f]\s+|\n+", window)]
    begin = 0
    for pos in starts:
        if pos <= start - left:
            begin = pos
    ends = [m.start() for m in re.finditer(r"[.!?\u3002\uff01\uff1f]\s+", window)]
    finish = len(window)
    for pos in ends:
        if pos >= end - left:
            finish = pos + 1
            break
    quote = window[begin:finish].strip()
    if len(quote) > 300:
        quote = quote[:297].rstrip() + "..."
    offset = text.find(quote, max(0, left + begin - 5))
    return {"quote": quote, "offset": offset if offset >= 0 else start, "section": "text"}


def appraise_relevance(family, features):
    title = family.get("title", "")
    abstract = family.get("abstract", "")
    claims = "\n".join(c["text"] for c in family.get("claims", []))
    independent = "\n".join(c["text"] for c in family.get("claims", []) if c["independent"])
    matched, missing = [], []
    total = 0.0
    for feature in features:
        fields = []
        weight = 0.0
        if term_present(feature, title):
            fields.append("title")
            weight = max(weight, 1.0)
        if term_present(feature, abstract):
            fields.append("abstract")
            weight = max(weight, 0.7)
        if term_present(feature, claims):
            fields.append("claims")
            weight = max(weight, 0.9)
        if fields:
            total += weight
            matched.append({"feature": feature, "fields": fields, "weight": weight})
        else:
            missing.append(feature)
    score = round(total / len(features), 4) if features else None
    if score is None:
        level = "unknown"
    elif score >= 0.65:
        level = "high"
    elif score >= 0.35:
        level = "medium"
    elif score > 0:
        level = "low"
    else:
        level = "none"

    claim_matched = [f for f in features if term_present(f, independent)]
    claim_score = round(len(claim_matched) / len(features), 4) if features else None
    if claim_score is None:
        claim_level = "unknown"
    elif claim_score >= 0.6:
        claim_level = "high"
    elif claim_score >= 0.3:
        claim_level = "medium"
    elif claim_score > 0:
        claim_level = "low"
    else:
        claim_level = "none"

    evidence = []
    for item in matched[:4]:
        quote = find_quote(family.get("title", "") + "\n" + family.get("abstract", "") + "\n" + claims, item["feature"])
        if quote:
            evidence.append({"feature": item["feature"], "fields": item["fields"], **quote})
    return {
        "features_total": len(features),
        "matched": matched,
        "missing": missing,
        "score": score,
        "level": level,
        "claim_matched": claim_matched,
        "claim_score": claim_score,
        "claim_level": claim_level,
        "evidence": evidence,
        "scope_note": ("Technical relevance is lexical proximity between the supplied problem terms and the title, "
                       "abstract and claims. It is not a claim-scope, patentability, infringement or freedom-to-operate "
                       "analysis, and it is not legal advice."),
    }


# ---------------------------------------------------------------------------
# Families
# ---------------------------------------------------------------------------

def build_family(members, explicit_hints, features):
    canonical, reasons, canonical_score = canonical_member(members)
    priority = family_priority(members)
    priority_numbers = unique_keep_order([n for m in members for n in m.get("priority_numbers", [])])
    assignees = unique_keep_order([a for m in members for a in m.get("assignees", [])])
    jurisdictions = sorted({m.get("jurisdiction") or m.get("country") or "unknown" for m in members})
    titles = [m.get("title") for m in members if m.get("title")]
    abstracts = [m.get("abstract") for m in members if m.get("abstract")]
    claims = canonical.get("claims", [])
    claims_available = canonical.get("claims_available", False)
    if not claims_available:
        for member in sorted(members, key=lambda m: (-len(m.get("claims", [])), m.get("publication_number") or "")):
            if member.get("claims_available"):
                claims = member["claims"]
                claims_available = True
                canonical_claims_source = member.get("publication_number")
                break
    else:
        canonical_claims_source = canonical.get("publication_number")

    independent = [c for c in claims if c.get("independent")]
    dependent = [c for c in claims if not c.get("independent")]
    legal = canonical.get("legal_status", {})
    family = {
        "family_id": "",
        "family_hint": explicit_hints[0] if len(set(explicit_hints)) == 1 else "",
        "title": canonical.get("title") or (titles[0] if titles else ""),
        "abstract": canonical.get("abstract") or (abstracts[0] if abstracts else ""),
        "member_count": len(members),
        "publication_numbers": [m.get("publication_number") for m in members if m.get("publication_number")],
        "jurisdictions": jurisdictions,
        "assignees": assignees,
        "inventors": unique_keep_order([i for m in members for i in m.get("inventors", [])]),
        "priority_date": priority,
        "priority_dates": sorted({m["priority_date"] for m in members if m.get("priority_date")}, key=date_key),
        "priority_numbers": priority_numbers,
        "filing_date": min([m["filing_date"] for m in members if m.get("filing_date")], key=date_key, default=None),
        "publication_date": min([m["publication_date"] for m in members if m.get("publication_date")], key=date_key, default=None),
        "grant_date": min([m["grant_date"] for m in members if m.get("grant_date")], key=date_key, default=None),
        "canonical_publication_number": canonical.get("publication_number"),
        "canonical_record_key": canonical.get("record_key"),
        "canonical_reason": reasons,
        "canonical_score": canonical_score,
        "claims_available": claims_available,
        "claims_source_publication": canonical_claims_source if claims_available else "",
        "claims": claims,
        "independent_claim_numbers": [c["number"] for c in independent],
        "independent_claim_count": len(independent),
        "dependent_claim_count": len(dependent),
        "claim_count": len(claims),
        "legal_status": legal,
        "conflicts": [],
        "needs_review": False,
        "family_confidence": "moderate",
        "members": [{
            "record_key": m.get("record_key"),
            "publication_number": m.get("publication_number"),
            "publication_number_raw": m.get("publication_number_raw"),
            "jurisdiction": m.get("jurisdiction"),
            "kind_code": m.get("kind_code"),
            "title": m.get("title"),
            "assignees": m.get("assignees"),
            "priority_date": m.get("priority_date"),
            "filing_date": m.get("filing_date"),
            "publication_date": m.get("publication_date"),
            "grant_date": m.get("grant_date"),
            "legal_status": m.get("legal_status"),
            "claims_available": m.get("claims_available"),
            "independent_claim_count": sum(1 for c in m.get("claims", []) if c.get("independent")),
            "source_index": m.get("source_index"),
        } for m in sorted(members, key=lambda m: (date_key(m.get("publication_date")), m.get("publication_number") or ""))],
    }
    dates = [d for d in family["priority_dates"] if d]
    if len(set(dates)) > 1:
        family["conflicts"].append({
            "type": "priority_date_conflict",
            "values": dates,
            "detail": "members in the same family report different priority dates",
        })
    hints = sorted({m.get("family_hint") for m in members if m.get("family_hint")})
    if len(hints) > 1:
        family["conflicts"].append({
            "type": "family_id_conflict",
            "values": hints,
            "detail": "records were linked by priority/application but carry different family identifiers",
        })
    if not claims_available:
        family["conflicts"].append({"type": "claims_unavailable", "detail": "no member supplied claims"})
    if legal.get("label") in ("unknown", "granted_inferred"):
        family["conflicts"].append({
            "type": "legal_status_uncertain",
            "detail": f"legal status is {legal.get('label')} ({legal.get('confidence')})",
        })
    family["needs_review"] = bool(family["conflicts"])
    family["family_confidence"] = (
        "high" if claims_available and legal.get("confidence") == "reported" and family["priority_date"] and not family["conflicts"]
        else "moderate" if family["priority_date"] and (claims_available or legal.get("confidence") == "reported")
        else "low"
    )
    family["technical_relevance"] = appraise_relevance(family, features)
    return family


def assign_family_ids(families):
    used = set()
    for family in families:
        hint = family.get("family_hint") or ""
        if hint and hint not in used:
            family["family_id"] = hint
            used.add(hint)
    counter = 1
    for family in sorted(families, key=lambda f: (date_key(f.get("priority_date")), f.get("canonical_publication_number") or "")):
        if family.get("family_id"):
            continue
        candidate = f"F{counter:03d}"
        counter += 1
        while candidate in used:
            candidate = f"F{counter:03d}"
            counter += 1
        family["family_id"] = candidate
        used.add(candidate)


def independent_relations(families):
    pairs = []
    for i in range(len(families)):
        for j in range(i + 1, len(families)):
            a, b = families[i], families[j]
            sim = similarity(a.get("title", ""), b.get("title", ""))
            features_a = {x["feature"] for x in a.get("technical_relevance", {}).get("matched", [])}
            features_b = {x["feature"] for x in b.get("technical_relevance", {}).get("matched", [])}
            shared = features_a & features_b
            if sim < 0.75 and len(shared) < 2:
                continue
            same_priority = set(a.get("priority_numbers", [])) & set(b.get("priority_numbers", []))
            same_assignee = set(x.lower() for x in a.get("assignees", [])) & set(x.lower() for x in b.get("assignees", []))
            if same_priority:
                relation = "possible_same_invention"
                reason = "shared priority number despite separate family grouping"
            elif sim >= 0.75 and same_assignee and a.get("priority_date") != b.get("priority_date"):
                relation = "independent"
                reason = "similar title and assignee but different priority dates"
            elif sim >= 0.75 and not same_assignee:
                relation = "independent"
                reason = "similar title but different assignee and priority"
            elif sim >= 0.75:
                relation = "needs_review"
                reason = "similar title without shared priority; verify whether these are the same invention"
            else:
                relation = "independent"
                reason = "shared technical terms but different priority/assignee"
            pairs.append({
                "family_a": a["family_id"],
                "family_b": b["family_id"],
                "title_similarity": sim,
                "shared_features": sorted(shared),
                "same_priority_numbers": sorted(same_priority),
                "shared_assignees": sorted(same_assignee),
                "relation": relation,
                "reason": reason,
            })
    pairs.sort(key=lambda p: (-p["title_similarity"], p["family_a"], p["family_b"]))
    return pairs


# ---------------------------------------------------------------------------
# Search log
# ---------------------------------------------------------------------------

def normalize_sources(case):
    if not isinstance(case, dict):
        return []
    raw = case.get("source_status") or case.get("sources") or case.get("databases") or {}
    rows = []
    if isinstance(raw, dict):
        for name, value in raw.items():
            if isinstance(value, dict):
                status = norm_space(value.get("status") or value.get("state") or "unknown")
                detail = norm_space(value.get("detail") or value.get("message") or "")
            else:
                status = norm_space(value) or "unknown"
                detail = ""
            rows.append({"source": str(name), "status": status.lower(), "detail": detail})
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict):
                rows.append({
                    "source": norm_space(item.get("name") or item.get("source") or item.get("database")),
                    "status": norm_space(item.get("status") or item.get("state") or "unknown").lower(),
                    "detail": norm_space(item.get("detail") or item.get("message") or ""),
                })
            else:
                rows.append({"source": norm_space(item), "status": "unknown", "detail": ""})
    return [r for r in rows if r["source"]]


def normalize_queries(case):
    if not isinstance(case, dict):
        return []
    raw = case.get("search_log") or case.get("queries") or case.get("searches") or []
    if isinstance(raw, dict):
        raw = [dict(v, query_id=k) for k, v in raw.items() if isinstance(v, dict)]
    out = []
    if isinstance(raw, list):
        for i, item in enumerate(raw):
            if not isinstance(item, dict):
                continue
            hits = item.get("hits") or item.get("results") or item.get("records") or []
            hit_ids = []
            if isinstance(hits, list):
                for hit in hits:
                    if isinstance(hit, dict):
                        pub = pick(hit, PUB_KEYS)[0]
                    else:
                        pub = hit
                    norm = normalize_pubnum(pub)["canonical"]
                    if norm:
                        hit_ids.append(norm)
                hit_count = len(hits)
            elif isinstance(hits, int):
                hit_count = hits
            elif isinstance(hits, str):
                norm = normalize_pubnum(hits)["canonical"]
                hit_ids = [norm] if norm else []
                hit_count = 1 if norm else 0
            else:
                hit_count = 0
            out.append({
                "query_id": norm_space(item.get("query_id") or item.get("id") or f"Q{i + 1:03d}"),
                "source": norm_space(item.get("source") or item.get("database") or ""),
                "query": norm_space(item.get("query") or item.get("text") or ""),
                "jurisdiction": norm_space(item.get("jurisdiction") or item.get("country") or ""),
                "date": parse_date(item.get("date") or item.get("run_date"))[0],
                "status": norm_space(item.get("status") or "reported").lower(),
                "hit_count": hit_count,
                "hit_ids": unique_keep_order(hit_ids),
            })
    return out


def build_search_summary(case, records, families, queries, sources):
    source_names = {s["source"] for s in sources}
    for query in queries:
        if query["source"] and query["source"] not in source_names:
            sources.append({"source": query["source"], "status": "reported", "detail": "source named in search log"})
            source_names.add(query["source"])
    failed = [s for s in sources if s["status"] in FAILURE_STATUSES or
              any(word in s["status"] for word in ("fail", "timeout", "denied", "error"))]
    jurisdictions = {}
    for rec in records:
        key = rec.get("jurisdiction") or rec.get("country") or "unknown"
        jurisdictions[key] = jurisdictions.get(key, 0) + 1
    family_by_jur = {}
    for family in families:
        for jur in family.get("jurisdictions") or ["unknown"]:
            family_by_jur[jur] = family_by_jur.get(jur, 0) + 1
    query_alignment = []
    known = {f["family_id"]: f for f in families}
    pub_to_family = {}
    for family in families:
        for pub in family.get("publication_numbers", []):
            pub_to_family[pub] = family["family_id"]
    for query in queries:
        matched = [pub_to_family[pub] for pub in query["hit_ids"] if pub in pub_to_family]
        unmatched = [pub for pub in query["hit_ids"] if pub not in pub_to_family]
        query_alignment.append({
            "query_id": query["query_id"],
            "source": query["source"],
            "hit_count": query["hit_count"],
            "matched_family_ids": unique_keep_order(matched),
            "unmatched_hit_ids": unmatched,
        })
    dates = [d for f in families for d in [f.get("priority_date")] if d]
    covered = {fid for q in query_alignment for fid in q["matched_family_ids"]}
    uncovered = [f["family_id"] for f in families if f["family_id"] not in covered]
    return {
        "log_available": bool(queries),
        "query_count": len(queries),
        "queries": queries,
        "sources": sources,
        "failed_sources": failed,
        "record_count": len(records),
        "family_count": len(families),
        "jurisdictions": jurisdictions,
        "families_by_jurisdiction": family_by_jur,
        "families_with_query_hit": sorted(covered),
        "families_without_query_hit": uncovered,
        "priority_date_range": {"earliest": min(dates, key=date_key) if dates else None,
                                "latest": max(dates, key=date_key) if dates else None},
        "query_alignment": query_alignment,
    }


# ---------------------------------------------------------------------------
# Contract
# ---------------------------------------------------------------------------

ALIAS_PATTERNS = [
    (r"case(_id)?$", "case_id"),
    (r"status|state$", "status"),
    (r"family|families", "families"),
    (r"patent|record|publication", "families"),
    (r"claim", "claims"),
    (r"legal|status", "legal_status"),
    (r"relevan|technical", "relevance"),
    (r"search|query|coverage", "search_summary"),
    (r"source", "sources"),
    (r"count|stat", "counts"),
    (r"uncertain|caveat|limitation", "uncertainty"),
    (r"missing|gap", "missing"),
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

def self_check(result, records, families):
    errors, warnings = [], []
    seen = {}
    for family in families:
        for member in family.get("members", []):
            key = member.get("publication_number") or member.get("record_key")
            if not key:
                errors.append(f"{family['family_id']}: member without publication number or record key")
            elif key in seen:
                errors.append(f"record {key} appears in two families")
            seen[key] = family["family_id"]
        member_keys = [m.get("publication_number") or m.get("record_key") for m in family.get("members", [])]
        canonical_key = family.get("canonical_publication_number") or family.get("canonical_record_key")
        if canonical_key not in member_keys:
            errors.append(f"{family['family_id']}: canonical member is not in members")
        if family.get("independent_claim_count") != sum(1 for c in family.get("claims", []) if c.get("independent")):
            errors.append(f"{family['family_id']}: independent claim count mismatch")
        if family.get("dependent_claim_count") != sum(1 for c in family.get("claims", []) if not c.get("independent")):
            errors.append(f"{family['family_id']}: dependent claim count mismatch")
        rel = family.get("technical_relevance", {})
        if rel.get("score") is not None and not 0 <= rel["score"] <= 1:
            errors.append(f"{family['family_id']}: relevance score out of range")
        if rel.get("level") not in RELEVANCE_LEVELS:
            errors.append(f"{family['family_id']}: invalid relevance level")
        legal = family.get("legal_status", {})
        if legal.get("label") not in STATUS_LABELS:
            errors.append(f"{family['family_id']}: invalid legal status label")
        if not legal.get("caveat"):
            errors.append(f"{family['family_id']}: legal status without caveat")
    if result.get("not_legal_advice") is not True:
        errors.append("not_legal_advice must be true")
    if result.get("counts", {}).get("families") != len(families):
        errors.append("counts.families mismatch")
    if result.get("counts", {}).get("records") != len(records):
        errors.append("counts.records mismatch")
    return {"ok": not errors, "errors": errors, "warnings": warnings, "checked_at": now_iso()}


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------

def run(case_path: Path, task_path: Path, out_dir: Path) -> dict:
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

    raw_records = extract_records(case)
    records = [normalize_record(raw, i) for i, raw in enumerate(raw_records)]
    groups, grouping_rules = group_families(records) if records else ([], [])
    features = extract_query_features(case)

    families = []
    for group in groups:
        members = [records[i] for i in group]
        hints = unique_keep_order([m.get("family_hint") for m in members if m.get("family_hint")])
        families.append(build_family(members, hints, features))
    assign_family_ids(families)
    families.sort(key=lambda f: (date_key(f.get("priority_date")), f.get("canonical_publication_number") or "", f["family_id"]))
    relations = independent_relations(families) if len(families) > 1 else []

    queries = normalize_queries(case)
    sources = normalize_sources(case)
    search = build_search_summary(case, records, families, queries, sources)

    counts = {
        "records": len(records),
        "families": len(families),
        "members": sum(f["member_count"] for f in families),
        "granted_families": sum(1 for f in families if f["legal_status"].get("label") == "granted"),
        "pending_families": sum(1 for f in families if f["legal_status"].get("label") == "pending"),
        "unknown_status_families": sum(1 for f in families if f["legal_status"].get("label") in ("unknown", "granted_inferred")),
        "families_with_claims": sum(1 for f in families if f["claims_available"]),
        "families_without_claims": sum(1 for f in families if not f["claims_available"]),
        "independent_relations": sum(1 for r in relations if r["relation"] == "independent"),
        "needs_review_families": sum(1 for f in families if f["needs_review"]),
        "failed_sources": len(search["failed_sources"]),
    }

    if case_error:
        status = "error"
    elif not records:
        status = "empty"
    elif search["failed_sources"] or not search["log_available"] or any(f["needs_review"] for f in families) or not features:
        status = "partial"
    else:
        status = "ok"

    missing = []
    if case_error:
        missing.append(case_error)
    if not records:
        missing.append("records: no patent publications supplied")
    if not features:
        missing.append("query_features: no technical problem or keywords supplied; relevance is unknown")
    if not search["log_available"]:
        missing.append("search_log: no queries supplied; search coverage is not demonstrated")
    for family in families:
        if not family["claims_available"]:
            missing.append(f"{family['family_id']}: claims not supplied")
        if family["legal_status"].get("label") in ("unknown", "granted_inferred"):
            missing.append(f"{family['family_id']}: legal status is {family['legal_status'].get('label')} ({family['legal_status'].get('confidence')})")
        if family["priority_date"] is None:
            missing.append(f"{family['family_id']}: priority date not supplied")
        for conflict in family["conflicts"]:
            missing.append(f"{family['family_id']}: {conflict['type']} — {conflict['detail']}")

    uncertainty = []
    if case_error:
        uncertainty.append(case_error)
    uncertainty.append("Patent family grouping is only as good as the supplied family ids, priority numbers and application numbers; verify against an official family service.")
    uncertainty.append("Legal status is as reported or inferred from the kind code, as of the supplied date; it is not a legal conclusion and this output is not legal advice.")
    uncertainty.append("Technical relevance is lexical proximity between the supplied problem terms and the text; it is not claim scope, patentability, infringement or freedom-to-operate analysis.")
    if not search["log_available"]:
        uncertainty.append("No search log was supplied, so search coverage and recall cannot be demonstrated.")
    if search["failed_sources"]:
        uncertainty.append("At least one source failed; its absence is retained in source status and is not treated as zero results.")
    if not features:
        uncertainty.append("No technical problem or query features were supplied, so relevance is unknown for every family.")
    if any(not f["claims_available"] for f in families):
        uncertainty.append("At least one family has no claims; claim scope is not assessed for it.")
    if any(f["legal_status"].get("label") == "granted_inferred" for f in families):
        uncertainty.append("At least one legal status is inferred from a grant-type kind code, not from a register; verify it.")
    if relations:
        uncertainty.append(f"{len(relations)} near-duplicate family pair(s) are reported; similar titles are not merged without a shared priority/application or explicit family id.")
    uncertainty.append("No patent number, claim, priority date, assignee or legal status was invented; missing values stay null/empty.")

    evidence = []
    for family in families:
        for ev in family["technical_relevance"].get("evidence", []):
            evidence.append({
                "claim": f"{family['family_id']} relevance feature '{ev['feature']}' found in {', '.join(ev['fields'])}",
                "source": str(case_path),
                "locator": f"{family['family_id']}/{ev['feature']}@{ev['section']}+{ev['offset']}",
                "quote": ev["quote"],
            })

    result = {
        "case_id": case_id,
        "challenge_id": CHALLENGE_ID,
        "skill_version": VERSION,
        "status": status,
        "output_contract": None,
        "summary": "",
        "technical_problem": norm_space(pick(case, ("technical_problem", "query", "search_question", "topic"))[0]) if isinstance(case, dict) else "",
        "query_features": features,
        "counts": counts,
        "families": families,
        "family_summary": [{ 
            "family_id": f["family_id"],
            "canonical_publication_number": f["canonical_publication_number"],
            "member_count": f["member_count"],
            "priority_date": f["priority_date"],
            "assignees": f["assignees"],
            "jurisdictions": f["jurisdictions"],
            "legal_status": f["legal_status"].get("label"),
            "relevance_level": f["technical_relevance"].get("level"),
            "relevance_score": f["technical_relevance"].get("score"),
            "independent_claim_count": f["independent_claim_count"],
            "needs_review": f["needs_review"],
        } for f in families],
        "claims": [{
            "family_id": f["family_id"],
            "publication_number": f["claims_source_publication"],
            "claim_number": c["number"],
            "independent": c["independent"],
            "dependencies": c["dependencies"],
            "type": c["type"],
            "text": c["text"],
        } for f in families for c in f.get("claims", [])],
        "claims_summary": {
            "claims_total": sum(f["claim_count"] for f in families),
            "independent_total": sum(f["independent_claim_count"] for f in families),
            "dependent_total": sum(f["dependent_claim_count"] for f in families),
            "families_without_claims": [f["family_id"] for f in families if not f["claims_available"]],
        },
        "legal_status_summary": {label: sum(1 for f in families if f["legal_status"].get("label") == label) for label in STATUS_LABELS},
        "relevance_summary": {level: sum(1 for f in families if f["technical_relevance"].get("level") == level) for level in RELEVANCE_LEVELS},
        "independent_relations": relations,
        "grouping_rules": grouping_rules,
        "search_summary": search,
        "not_legal_advice": True,
        "legal_caveat": ("This is a technical search result, not legal advice. Patent family membership, claim scope and legal status must be verified against official registers and, where needed, a qualified patent professional."),
        "evidence": evidence,
        "uncertainty": unique_keep_order(uncertainty),
        "missing": unique_keep_order(missing),
        "sources": [{
            "path": str(case_path),
            "sha256": file_sha256(case_path),
            "status": "ok" if case_path.exists() and not case_error else "missing",
            "bytes": case_path.stat().st_size if case_path.exists() else 0,
        }],
        "task_brief": norm_space(task_text)[:800],
        "task_sha256": file_sha256(task_path) if task_path.exists() else "",
        "parameters": {
            "relevance_levels": list(RELEVANCE_LEVELS),
            "status_labels": list(STATUS_LABELS),
            "family_grouping": ["explicit_family_id", "shared_priority_number", "shared_application_number", "fuzzy_title_assignee_priority"],
            "legal_status_is_not_legal_advice": True,
        },
        "notes": "",
        "change_records": [{
            "at": now_iso(), "action": "run", "version": VERSION,
            "detail": f"records={len(records)} families={len(families)} status={status}",
        }],
        "artifacts": [],
        "contract_compliance": {},
        "validation": {},
    }

    # Artifacts
    fam_csv = out_dir / "families.csv"
    with fam_csv.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["family_id", "canonical_publication_number", "member_count", "priority_date",
                         "assignees", "jurisdictions", "legal_status", "legal_status_confidence",
                         "relevance_level", "relevance_score", "independent_claim_count",
                         "dependent_claim_count", "needs_review"])
        for f in families:
            writer.writerow([f["family_id"], f["canonical_publication_number"], f["member_count"],
                             f["priority_date"] or "", " | ".join(f["assignees"]),
                             " | ".join(f["jurisdictions"]), f["legal_status"].get("label"),
                             f["legal_status"].get("confidence"), f["technical_relevance"].get("level"),
                             f["technical_relevance"].get("score"), f["independent_claim_count"],
                             f["dependent_claim_count"], str(f["needs_review"]).lower()])
    artifacts = [{"path": str(fam_csv), "kind": "text/csv", "sha256": file_sha256(fam_csv)}]

    claims_csv = out_dir / "claims.csv"
    with claims_csv.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["family_id", "publication_number", "claim_number", "independent",
                         "dependencies", "type", "text"])
        for f in families:
            for claim in f.get("claims", []):
                writer.writerow([f["family_id"], f["claims_source_publication"], claim["number"],
                                 str(claim["independent"]).lower(),
                                 " ".join(str(d) for d in claim["dependencies"]),
                                 claim["type"], claim["text"][:5000]])
    artifacts.append({"path": str(claims_csv), "kind": "text/csv", "sha256": file_sha256(claims_csv)})

    report = out_dir / "report.md"
    lines = [
        "# Patent and technical-literature search report",
        "",
        f"Case: `{case_id}`  |  Status: `{status}`  |  Records: {len(records)}  |  Families: {len(families)}",
        "",
        "> This is a technical search result, not legal advice. Family membership, claim scope and legal status "
        "must be verified against official registers and, where needed, a qualified patent professional.",
        "",
        "## Search summary",
        "",
        f"- Queries: {search['query_count']}; sources: {len(search['sources'])}; failed sources: {len(search['failed_sources'])}",
        f"- Jurisdictions: {', '.join(f'{k}={v}' for k, v in sorted(search['jurisdictions'].items())) or 'none'}",
        f"- Priority-date range: {search['priority_date_range']['earliest'] or 'unknown'} to {search['priority_date_range']['latest'] or 'unknown'}",
        "",
        "## Families",
        "",
        "| Family | Canonical publication | Members | Priority | Assignees | Legal status | Relevance | Claims (ind./dep.) | Review |",
        "|---|---|---:|---|---|---|---|---|---|",
    ]
    for f in families:
        lines.append(f"| {f['family_id']} | {f['canonical_publication_number'] or '—'} | {f['member_count']} | "
                     f"{f['priority_date'] or '—'} | {'; '.join(f['assignees']) or '—'} | "
                     f"{f['legal_status'].get('label')} ({f['legal_status'].get('confidence')}) | "
                     f"{f['technical_relevance'].get('level')} ({f['technical_relevance'].get('score')}) | "
                     f"{f['independent_claim_count']}/{f['dependent_claim_count']} | {'yes' if f['needs_review'] else 'no'} |")
    lines += ["", "## Independent-family checks", ""]
    if relations:
        for rel in relations:
            lines.append(f"- `{rel['family_a']}` vs `{rel['family_b']}`: **{rel['relation']}** — {rel['reason']} "
                         f"(title similarity {rel['title_similarity']:.2f}; shared features: {', '.join(rel['shared_features']) or 'none'})")
    else:
        lines.append("- No near-duplicate family pair met the reporting threshold.")
    lines += ["", "## Legal-status caveats", ""]
    for f in families:
        lines.append(f"- `{f['family_id']}`: {f['legal_status'].get('caveat')}")
    lines += ["", "## Claims", ""]
    for f in families:
        if not f["claims_available"]:
            lines.append(f"- `{f['family_id']}`: no claims supplied; claim scope not assessed.")
        else:
            lines.append(f"- `{f['family_id']}`: {f['claim_count']} claims ({f['independent_claim_count']} independent, "
                         f"{f['dependent_claim_count']} dependent); source {f['claims_source_publication']}.")
    lines += ["", "## Limits", ""] + [f"- {u}" for u in result["uncertainty"]]
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    artifacts.append({"path": str(report), "kind": "text/markdown", "sha256": file_sha256(report)})

    result["artifacts"] = artifacts
    contract = case.get("output_contract") if isinstance(case, dict) else None
    result["output_contract"], result["contract_compliance"] = apply_contract(contract, result)
    result["notes"] = (
        f"{len(records)} publications grouped into {len(families)} families; "
        f"{counts['families_with_claims']} with claims, {counts['unknown_status_families']} with unknown/inferred status, "
        f"{counts['needs_review_families']} flagged for review; {len(search['failed_sources'])} failed source(s). "
        "Technical relevance is lexical, not legal advice."
    )
    result["summary"] = result["notes"]
    result["validation"] = self_check(result, records, families)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description="Patent family and technical-relevance search result builder.")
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
        "records": result["counts"].get("records", 0),
        "families": result["counts"].get("families", 0),
        "needs_review": result["counts"].get("needs_review_families", 0),
        "out": str(out_dir / "result.json"),
        "validation_ok": result.get("validation", {}).get("ok"),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
