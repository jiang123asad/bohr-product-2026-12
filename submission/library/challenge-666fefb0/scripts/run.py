#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Classify, name and deduplicate a finite set of research materials.

Reads ``/input/case.json`` and any referenced files, applies a documented
taxonomy, generates deterministic filenames, groups duplicates by content hash,
identifier and title/author/year, and preserves a complete rename map.

Usage:
    python run.py --input /input/case.json --task /input/task.md --out /app/output
    python run.py ... --judgments /app/work/judgments.json --stage finalize
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import skillkit as K  # noqa: E402

CHALLENGE_ID = "challenge-666fefb0"
PKG = Path(__file__).resolve().parent.parent

TITLE_KEYS = ("title", "paper_title", "article_title", "document_title", "name")
AUTHOR_KEYS = ("authors", "author", "creators", "creator", "byline")
YEAR_KEYS = ("year", "publication_year", "published_year", "date")
DOI_KEYS = ("doi", "DOI")
ARXIV_KEYS = ("arxiv_id", "arxiv", "eprint", "eprint_id")
PMID_KEYS = ("pmid", "pubmed_id")
VENUE_KEYS = ("venue", "journal", "journal_name", "publication", "conference",
              "booktitle", "publisher")
TYPE_KEYS = ("publication_type", "article_type", "type", "document_type",
             "genre", "study_design")
STATUS_KEYS = ("status", "publication_status", "state", "stage")
TOPIC_KEYS = ("topic", "topics", "subject", "subjects", "keywords", "tags")
ABSTRACT_KEYS = ("abstract", "summary", "description", "snippet")
PATH_KEYS = ("path", "file", "filepath", "source_path", "filename", "name")
ID_KEYS = ("record_id", "id", "paper_id", "document_id", "item_id", "doi",
           "arxiv_id", "pmid")


# --------------------------------------------------------------------------
# Taxonomy
# --------------------------------------------------------------------------
def load_taxonomy(case: dict):
    base = {}
    path = PKG / "assets" / "taxonomy.json"
    if path.exists():
        try:
            base = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            base = {}
    supplied = case.get("taxonomy")
    if isinstance(supplied, dict):
        if isinstance(supplied.get("dimensions"), dict):
            base.setdefault("dimensions", {}).update(supplied["dimensions"])
        for key in ("type", "topic", "status"):
            if isinstance(supplied.get(key), list):
                base.setdefault("dimensions", {})[key] = supplied[key]
        for key in ("topic_definitions", "topics", "type_synonyms", "status_synonyms", "naming"):
            if key in supplied:
                base[key] = supplied[key]
    if isinstance(case.get("topics"), list):
        base["topic_definitions"] = case["topics"]
    dims = base.setdefault("dimensions", {})
    dims.setdefault("type", ["article", "preprint", "review", "conference",
                             "thesis", "dataset", "supplement", "protocol",
                             "code", "presentation", "note", "unknown"])
    dims.setdefault("status", ["published", "preprint", "in_press", "draft", "unknown"])
    dims.setdefault("topic", [])
    defs = base.get("topic_definitions") or [
        {"id": t, "label": t, "keywords": []} for t in dims.get("topic", [])
    ]
    used = {d.get("id") for d in defs if isinstance(d, dict)}
    for topic in dims.get("topic", []):
        if topic not in used:
            defs.append({"id": topic, "label": topic, "keywords": []})
            used.add(topic)
    base["topic_definitions"] = [d for d in defs if isinstance(d, dict) and d.get("id")]
    base.setdefault("type_synonyms", {})
    base.setdefault("status_synonyms", {})
    base.setdefault("naming", {})
    for key, default in (("template", "{year}_{first_author}_{short_title}"),
                         ("max_length", 120), ("missing_year", "undated"),
                         ("missing_author", "anon"), ("missing_title", "untitled")):
        base["naming"].setdefault(key, default)
    return base


def norm_choice(value, allowed, synonyms):
    if value is None:
        return None
    raw = K.norm_key(str(value)).replace("_", " ").replace("-", " ")
    raw = re.sub(r"\s+", " ", raw)
    for candidate in allowed:
        if raw == K.norm_key(candidate):
            return candidate
    for alias, target in synonyms.items():
        if raw == K.norm_key(alias) and target in allowed:
            return target
    return None


# --------------------------------------------------------------------------
# Record normalisation
# --------------------------------------------------------------------------
def unique_records(case: dict):
    raw = K.as_records(case, ("records", "papers", "items", "documents",
                              "materials", "files", "library", "candidates"))
    out = []
    for i, item in enumerate(raw):
        rid = K.first_value(item, ID_KEYS)
        rid = str(rid).strip() if rid not in (None, "") else f"R{i + 1:03d}"
        out.append((rid, item))
    # Disambiguate duplicate ids without losing a row.
    seen = Counter()
    final = []
    for rid, item in out:
        seen[rid] += 1
        if seen[rid] > 1:
            rid = f"{rid}#{seen[rid]}"
        final.append((rid, item))
    return final


def read_record_file(input_dir: Path, path_value):
    if not path_value:
        return None, None
    candidate = Path(str(path_value))
    if not candidate.is_absolute():
        candidate = input_dir / str(path_value).replace("\\", "/")
    if not candidate.exists() or not candidate.is_file():
        return None, None
    info = K.extract_text(candidate)
    return info.get("text") or "", K.relative_posix(candidate, input_dir)


def enrich(record: dict, input_dir: Path):
    """Read the actual file when a path is supplied; never invent content."""
    text, rel = read_record_file(input_dir, K.first_value(record, PATH_KEYS))
    record = dict(record)
    if text:
        record["_text"] = text
        record.setdefault("_resolved_path", rel)
        if not K.first_value(record, TITLE_KEYS):
            m = re.search(r"^\s*#\s+(.+)$", text[:5000], re.M)
            if m:
                record["title"] = m.group(1).strip()
        if not K.first_value(record, ABSTRACT_KEYS):
            m = re.search(r"##\s*Abstract\s*\n+(.+?)(?:\n##|\Z)", text, re.I | re.S)
            if m:
                record["abstract"] = K.norm_ws(m.group(1))[:2000]
    return record


def clean_year(value):
    if value is None:
        return None
    m = re.search(r"(?:19|20)\d{2}", str(value))
    return int(m.group(0)) if m else None


def norm_doi(value):
    if not value:
        return None
    doi = str(value).strip().lower()
    doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi)
    doi = re.sub(r"^doi:\s*", "", doi)
    return doi.rstrip(".") or None


def norm_arxiv(value):
    if not value:
        return None
    arx = str(value).strip().lower()
    arx = re.sub(r"^arxiv:\s*", "", arx)
    arx = re.sub(r"v\d+$", "", arx)
    return arx or None


def norm_pmid(value):
    if not value:
        return None
    m = re.search(r"\d+", str(value))
    return m.group(0) if m else None


def title_norm(title):
    if not title:
        return ""
    text = unicodedata.normalize("NFKC", str(title)).lower()
    text = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def first_author(record: dict):
    raw = K.first_value(record, AUTHOR_KEYS)
    if raw is None:
        return None
    if isinstance(raw, list):
        raw = raw[0] if raw else None
    if not raw:
        return None
    text = str(raw).strip()
    text = re.split(r"[;；]", text)[0].strip()
    if "," in text:
        return text.split(",")[0].strip()
    parts = text.split()
    return parts[-1].strip() if parts else None


def first_author_key(record: dict):
    author = first_author(record)
    if not author:
        return ""
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]", "", author.lower())


def metadata_completeness(record: dict) -> int:
    return sum(1 for keys in (TITLE_KEYS, AUTHOR_KEYS, YEAR_KEYS, DOI_KEYS,
                              VENUE_KEYS, ABSTRACT_KEYS)
               if K.first_value(record, keys) not in (None, "", []))


# --------------------------------------------------------------------------
# Classification
# --------------------------------------------------------------------------
def classify_type(record, taxonomy):
    allowed = taxonomy["dimensions"]["type"]
    explicit = K.first_value(record, TYPE_KEYS)
    mapped = norm_choice(explicit, allowed, taxonomy.get("type_synonyms", {}))
    if mapped:
        return mapped, [{"field": "type", "value": str(explicit), "rule": "explicit/synonym",
                         "locator": "record.type"}]
    text = " ".join(str(K.first_value(record, k) or "") for k in
                    (TITLE_KEYS, VENUE_KEYS, ABSTRACT_KEYS)).lower()
    arxiv = K.first_value(record, ARXIV_KEYS)
    doi = norm_doi(K.first_value(record, DOI_KEYS))
    venue = str(K.first_value(record, VENUE_KEYS) or "").lower()
    path = str(K.first_value(record, PATH_KEYS) or "").lower()
    if arxiv or (doi and doi.startswith("10.48550/")) or re.search(
            r"arxiv|biorxiv|medrxiv|ssrn|research square|preprint", venue + " " + text[:300]):
        return "preprint", [{"field": "identifier/venue", "value": arxiv or doi or venue,
                             "rule": "preprint cue", "locator": "record.identifier"}]
    if re.search(r"systematic review|meta-analysis|scoping review|literature review", text):
        return "review", [{"field": "title/abstract", "value": "review cue",
                           "rule": "review cue", "locator": "record.title"}]
    if re.search(r"supplement|supporting information", text[:300]):
        return "supplement", [{"field": "title", "value": "supplement cue",
                               "rule": "supplement cue", "locator": "record.title"}]
    if re.search(r"conference|proceedings|symposium|workshop", venue):
        return "conference", [{"field": "venue", "value": venue, "rule": "venue cue",
                               "locator": "record.venue"}]
    if re.search(r"thesis|dissertation", text[:500]):
        return "thesis", [{"field": "title/type", "value": "thesis cue",
                           "rule": "thesis cue", "locator": "record.title"}]
    if path.endswith((".csv", ".tsv", ".xlsx", ".xls", ".parquet", ".json")):
        return "dataset", [{"field": "path", "value": path, "rule": "data extension",
                            "locator": "record.path"}]
    if re.search(r"protocol|sop\b|standard operating", text[:500]):
        return "protocol", [{"field": "title", "value": "protocol cue",
                             "rule": "protocol cue", "locator": "record.title"}]
    if path.endswith((".py", ".r", ".m", ".ipynb", ".sh")):
        return "code", [{"field": "path", "value": path, "rule": "code extension",
                         "locator": "record.path"}]
    if doi and venue:
        return "article", [{"field": "doi+venue", "value": f"{doi} | {venue}",
                            "rule": "published article cue", "locator": "record.doi"}]
    return "unknown", [{"field": "all", "value": None, "rule": "no type cue",
                        "locator": "record"}]


def classify_status(record, type_value, taxonomy):
    allowed = taxonomy["dimensions"]["status"]
    explicit = K.first_value(record, STATUS_KEYS)
    mapped = norm_choice(explicit, allowed, taxonomy.get("status_synonyms", {}))
    if mapped:
        return mapped, [{"field": "status", "value": str(explicit), "rule": "explicit/synonym",
                         "locator": "record.status"}]
    doi = norm_doi(K.first_value(record, DOI_KEYS))
    venue = K.first_value(record, VENUE_KEYS)
    if type_value == "preprint":
        return "preprint", [{"field": "type", "value": "preprint", "rule": "preprint type",
                             "locator": "record.type"}]
    if doi and venue:
        return "published", [{"field": "doi+venue", "value": f"{doi} | {venue}",
                              "rule": "DOI + venue", "locator": "record.doi"}]
    return "unknown", [{"field": "status", "value": None, "rule": "no status evidence",
                        "locator": "record"}]


def classify_topics(record, taxonomy):
    allowed = taxonomy["dimensions"].get("topic", [])
    defs = taxonomy.get("topic_definitions", [])
    explicit = K.first_value(record, TOPIC_KEYS)
    explicit_list = []
    if isinstance(explicit, list):
        explicit_list = [str(x) for x in explicit]
    elif explicit:
        explicit_list = [p.strip() for p in re.split(r"[;,，；]", str(explicit)) if p.strip()]
    by_lower = {K.norm_key(d["id"]): d["id"] for d in defs}
    chosen = []
    for value in explicit_list:
        key = K.norm_key(value).replace("_", " ")
        match = next((tid for k, tid in by_lower.items()
                      if key == k.replace("_", " ")), None)
        if match:
            chosen.append(match)
    if chosen:
        return chosen[:3], [{"field": "topics", "value": explicit_list,
                             "rule": "explicit taxonomy id", "locator": "record.topics"}]

    title = K.norm_ws(str(K.first_value(record, TITLE_KEYS) or "")).lower()
    body = " ".join(str(K.first_value(record, k) or "") for k in
                    (ABSTRACT_KEYS, TOPIC_KEYS)).lower()
    scores = []
    for definition in defs:
        score = 0
        hits = []
        for keyword in definition.get("keywords", []):
            kw = str(keyword).lower().strip()
            if not kw:
                continue
            title_hits = title.count(kw)
            body_hits = body.count(kw)
            if title_hits or body_hits:
                score += 2 * title_hits + body_hits
                hits.append(keyword)
        if score:
            scores.append((score, definition["id"], hits))
    if not scores:
        return ["unclassified"], [{"field": "title/abstract", "value": None,
                                   "rule": "no topic keyword above threshold",
                                   "locator": "record.title"}]
    scores.sort(key=lambda x: (-x[0], [d["id"] for d in defs].index(x[1])))
    top = scores[0][0]
    if top < 2:
        return ["unclassified"], [{"field": "title/abstract", "value": None,
                                   "rule": "topic score below 2",
                                   "locator": "record.title"}]
    selected = [(s, tid, hits) for s, tid, hits in scores if s >= max(2, top * 0.5)][:3]
    topics = [tid for _, tid, _ in selected]
    evidence = [{"field": "title/abstract", "value": hits, "score": s,
                 "rule": "keyword score (title x2 + body)", "locator": "record.title"}
                for s, _, hits in selected]
    return topics, evidence


def confidence_for(topic_scores):
    if not topic_scores:
        return 0.30
    top = topic_scores[0]
    second = topic_scores[1] if len(topic_scores) > 1 else 0
    if top <= 0:
        return 0.30
    margin = (top - second) / top
    return round(min(0.95, 0.55 + 0.4 * margin), 2)


# --------------------------------------------------------------------------
# Naming
# --------------------------------------------------------------------------
def short_title(title: str, max_tokens=8, max_chars=70):
    if not title:
        return ""
    if len(re.findall(r"[\u4e00-\u9fff]", title)) >= 4:
        return K.slugify(title, max_chars)
    words = re.findall(r"[A-Za-z0-9]+", title.lower())
    kept = [w for w in words if w not in K.STOPWORDS and len(w) > 1]
    if not kept:
        kept = words
    return "-".join(kept[:max_tokens])[:max_chars].strip("-")


def author_slug(record, fallback="anon"):
    author = first_author(record)
    if not author:
        return fallback
    slug = K.slugify(author, 30, ascii_only=False).lower()
    return slug or fallback


def build_name(record, type_value, topics, taxonomy, record_id):
    naming = taxonomy["naming"]
    year = clean_year(K.first_value(record, YEAR_KEYS))
    values = {
        "year": str(year) if year else naming["missing_year"],
        "first_author": author_slug(record, naming["missing_author"]),
        "short_title": short_title(str(K.first_value(record, TITLE_KEYS) or "")),
        "type": type_value,
        "topic": topics[0] if topics else "unclassified",
        "record_id": record_id,
        "doi": (norm_doi(K.first_value(record, DOI_KEYS)) or "").replace("/", "-")[:40],
    }
    if not values["short_title"]:
        values["short_title"] = naming["missing_title"]
    template = str(naming.get("template") or "{year}_{first_author}_{short_title}")
    try:
        base = template.format(**values)
    except (KeyError, IndexError):
        base = "{year}_{first_author}_{short_title}".format(**values)
    base = K.slugify(base, int(naming.get("max_length") or 120), ascii_only=False)
    path = K.first_value(record, PATH_KEYS)
    ext = Path(str(path)).suffix.lower() if path else ""
    if ext and len(ext) <= 8 and re.fullmatch(r"\.[a-z0-9]+", ext):
        return base + ext
    return base


# --------------------------------------------------------------------------
# Deduplication
# --------------------------------------------------------------------------
class UnionFind:
    def __init__(self, ids):
        self.parent = {i: i for i in ids}
        self.edges = {i: [] for i in ids}

    def find(self, x):
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b, basis, confidence):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra
        self.edges[a].append({"other": b, "basis": basis, "confidence": confidence})
        self.edges[b].append({"other": a, "basis": basis, "confidence": confidence})


def dedup(records, order):
    uf = UnionFind(order)
    by_doi, by_arxiv, by_pmid, by_sha = {}, {}, {}, {}
    for rid, rec in records.items():
        doi = norm_doi(K.first_value(rec, DOI_KEYS))
        arx = norm_arxiv(K.first_value(rec, ARXIV_KEYS))
        pmid = norm_pmid(K.first_value(rec, PMID_KEYS))
        sha = str(rec.get("sha256") or rec.get("file_sha256") or "").lower() or None
        if doi:
            by_doi.setdefault(doi, []).append(rid)
        if arx:
            by_arxiv.setdefault(arx, []).append(rid)
        if pmid:
            by_pmid.setdefault(pmid, []).append(rid)
        if sha and re.fullmatch(r"[0-9a-f]{64}", sha):
            by_sha.setdefault(sha, []).append(rid)
    for bucket, basis in ((by_doi, "doi"), (by_arxiv, "arxiv"), (by_pmid, "pmid"),
                          (by_sha, "sha256")):
        for value, ids in bucket.items():
            if len(ids) > 1:
                for other in ids[1:]:
                    uf.union(ids[0], other, f"{basis}:{value}", 0.99)

    ids = list(order)
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            a, b = ids[i], ids[j]
            if uf.find(a) == uf.find(b):
                continue
            ra, rb = records[a], records[b]
            ta = title_norm(K.first_value(ra, TITLE_KEYS))
            tb = title_norm(K.first_value(rb, TITLE_KEYS))
            if not ta or not tb:
                continue
            ratio = difflib.SequenceMatcher(None, ta, tb).ratio()
            year_a = clean_year(K.first_value(ra, YEAR_KEYS))
            year_b = clean_year(K.first_value(rb, YEAR_KEYS))
            author_a = first_author_key(ra)
            author_b = first_author_key(rb)
            author_match = bool(author_a and author_b and author_a == author_b)
            author_unknown = not author_a or not author_b
            year_close = (year_a is None or year_b is None or abs(year_a - year_b) <= 1)
            if ratio >= 0.92 and year_close and (author_match or (author_unknown and ratio >= 0.97)):
                uf.union(a, b, f"title_author_year:{ratio:.3f}", round(min(0.98, 0.80 + ratio * 0.18), 2))
            elif ratio >= 0.985 and year_close:
                uf.union(a, b, f"near_title:{ratio:.3f}", 0.80)
    return uf


def canonical_score(rid, rec):
    type_value = rec.get("type", "unknown")
    status = rec.get("status", "unknown")
    status_score = {"published": 3, "in_press": 2, "preprint": 1}.get(status, 0)
    type_score = {"article": 2, "conference": 2, "review": 2}.get(type_value, 0)
    return (status_score, type_score, metadata_completeness(rec),
            -order_index(rid))


def order_index(rid):
    m = re.search(r"(\d+)", rid)
    return int(m.group(1)) if m else 0


def build_duplicate_groups(records, order, uf):
    groups = {}
    for rid in order:
        groups.setdefault(uf.find(rid), []).append(rid)
    out = []
    counter = 0
    for root, members in groups.items():
        if len(members) < 2:
            continue
        counter += 1
        gid = f"DG{counter:03d}"
        canonical = sorted(members, key=lambda r: canonical_score(r, records[r]), reverse=True)[0]
        bases = []
        for member in members:
            if member == canonical:
                continue
            for edge in uf.edges.get(member, []):
                if edge["other"] in members:
                    bases.append(edge["basis"])
        basis = sorted({b.split(":")[0] for b in bases}) or ["unknown"]
        confidence = max((edge["confidence"] for member in members
                          for edge in uf.edges.get(member, [])
                          if edge["other"] in members), default=0.80)
        details = []
        for member in members:
            if member == canonical:
                continue
            rec = records[member]
            role = "exact_duplicate" if any(
                e["basis"].startswith("sha256") for e in uf.edges.get(member, [])) else (
                "preprint_version" if rec.get("type") == "preprint" and
                records[canonical].get("type") != "preprint" else "duplicate")
            details.append({"record_id": member, "version_role": role,
                            "basis": [e["basis"] for e in uf.edges.get(member, [])
                                      if e["other"] in members]})
        out.append({
            "duplicate_group": gid,
            "canonical_id": canonical,
            "member_ids": members,
            "basis": basis,
            "confidence": round(min(0.99, confidence), 2),
            "members": details,
        })
    return out


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def apply_judgments(records, groups, judgments, taxonomy, result):
    if not isinstance(judgments, dict):
        return
    entries = judgments.get("judgments") or judgments.get("records") or []
    if not isinstance(entries, list):
        result["uncertainty"].append("judgments file has no list under 'judgments'")
        return
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        rid = str(entry.get("record_id") or entry.get("id") or "")
        if rid not in records:
            result["uncertainty"].append(f"judgment for unknown record {rid}")
            continue
        rec = records[rid]
        for field in ("type", "status", "topic_primary"):
            value = entry.get(field)
            if value is None:
                continue
            allowed_key = {"type": "type", "status": "status", "topic_primary": "topic"}[field]
            allowed = taxonomy["dimensions"][allowed_key]
            if value not in allowed:
                result["uncertainty"].append(f"{rid}: judgment {field}={value} not in taxonomy")
                continue
            if field == "topic_primary":
                rec["topics"] = [value] + [t for t in rec.get("topics", []) if t != value]
                rec["topic_primary"] = value
            else:
                rec[field] = value
            rec.setdefault("judgment_provenance", {})[field] = "agent"
        if entry.get("note"):
            rec["judgment_note"] = str(entry["note"])


def main(argv=None):
    parser = argparse.ArgumentParser(description="Classify, name and deduplicate research materials")
    parser.add_argument("--input", default="/input/case.json")
    parser.add_argument("--task", default="/input/task.md")
    parser.add_argument("--out", default="/app/output")
    parser.add_argument("--stage", default="prepare", choices=("prepare", "finalize"))
    parser.add_argument("--judgments", default="")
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
    taxonomy = load_taxonomy(case)
    raw_records = unique_records(case)
    if not raw_records and not K.discover_input_files(input_dir):
        result = K.result_skeleton(case_id, CHALLENGE_ID, K.get_contract(case))
        result["status"] = "empty"
        result["summary"] = "No records or files were supplied; nothing to classify."
        result["counts"] = {"records": 0}
        K.finalize(result, out_dir, case, input_dir, summary=result["summary"])
        return 0

    records = {}
    order = []
    for rid, raw in raw_records:
        rec = enrich(raw, input_dir)
        rec["_record_id"] = rid
        rec["title"] = K.first_value(rec, TITLE_KEYS)
        rec["authors"] = K.first_value(rec, AUTHOR_KEYS)
        rec["year"] = clean_year(K.first_value(rec, YEAR_KEYS))
        rec["doi"] = norm_doi(K.first_value(rec, DOI_KEYS))
        rec["arxiv_id"] = norm_arxiv(K.first_value(rec, ARXIV_KEYS))
        rec["pmid"] = norm_pmid(K.first_value(rec, PMID_KEYS))
        rec["venue"] = K.first_value(rec, VENUE_KEYS)
        rec["path"] = K.first_value(rec, PATH_KEYS)
        rec["abstract"] = K.first_value(rec, ABSTRACT_KEYS)
        type_value, type_evidence = classify_type(rec, taxonomy)
        status_value, status_evidence = classify_status(rec, type_value, taxonomy)
        topics, topic_evidence = classify_topics(rec, taxonomy)
        if type_value == "review" and "reviews" in topics:
            topics = ["reviews"] + [t for t in topics if t != "reviews"]
        rec["type"] = type_value
        rec["status"] = status_value
        rec["topics"] = topics
        rec["topic_primary"] = topics[0]
        rec["classification"] = {
            "type": type_value, "status": status_value, "topics": topics,
            "evidence": type_evidence + status_evidence + topic_evidence,
        }
        score_values = []
        for ev in topic_evidence:
            if "score" in ev:
                score_values.append(ev["score"])
        rec["topic_confidence"] = confidence_for(score_values)
        records[rid] = rec
        order.append(rid)

    # Optional agent judgments override classifications (never names/hashes).
    judgments = None
    if args.judgments:
        judgments, jerr = K.read_json_arg(args.judgments)
        if jerr:
            case.setdefault("_warnings", []).append(jerr)
    result = K.result_skeleton(case_id, CHALLENGE_ID, K.get_contract(case))
    if judgments:
        apply_judgments(records, [], judgments, taxonomy, result)

    used_names = set()
    for rid in order:
        rec = records[rid]
        base = build_name(rec, rec["type"], rec["topics"], taxonomy, rid)
        ext = Path(base).suffix
        stem = base[:-len(ext)] if ext else base
        name = base
        collision = None
        if name.lower() in used_names:
            name = f"{stem}-{K.slugify(rid, 12)}{ext}"
            collision = "record_id_suffix"
        counter = 2
        while name.lower() in used_names:
            name = f"{stem}-{K.slugify(rid, 12)}-{counter}{ext}"
            collision = "record_id_suffix"
            counter += 1
        used_names.add(name.lower())
        rec["proposed_name"] = name
        rec["name_collision"] = collision

    uf = dedup(records, order)
    groups = build_duplicate_groups(records, order, uf)
    group_of = {}
    for group in groups:
        for member in group["member_ids"]:
            group_of[member] = group
    for rid in order:
        rec = records[rid]
        group = group_of.get(rid)
        if group:
            rec["duplicate_group"] = group["duplicate_group"]
            if rid != group["canonical_id"]:
                rec["duplicate_of"] = group["canonical_id"]
                rec["version_role"] = next(
                    (m["version_role"] for m in group["members"] if m["record_id"] == rid),
                    "duplicate")
                stem = Path(rec["proposed_name"]).stem
                stem = re.sub(r"-[Rr]\d{3}$", "", stem)
                rec["proposed_name"] = f"{stem}-dup-{K.slugify(rid, 10)}{Path(rec['proposed_name']).suffix}"
                rec["rename_action"] = "archive_duplicate"
            else:
                rec["duplicate_of"] = None
                rec["version_role"] = "canonical"
                rec["rename_action"] = "keep_primary"
        else:
            rec["duplicate_group"] = None
            rec["duplicate_of"] = None
            rec["version_role"] = None
            rec["rename_action"] = "keep"

    # Final uniqueness check after duplicate suffixes.
    used = set()
    for rid in order:
        rec = records[rid]
        name = rec["proposed_name"]
        stem, ext = (name.rsplit(".", 1) + [""])[:2] if "." in name else (name, "")
        ext = "." + ext if ext else ""
        counter = 2
        candidate = name
        while candidate.lower() in used:
            candidate = f"{stem}-{counter}{ext}"
            counter += 1
        if candidate != name:
            rec["name_collision"] = rec.get("name_collision") or "uniqueness_suffix"
            rec["proposed_name"] = candidate
        used.add(candidate.lower())

    rows = []
    for rid in order:
        rec = records[rid]
        rows.append({
            "record_id": rid,
            "source_path": rec.get("path") or rec.get("_resolved_path"),
            "title": rec.get("title"),
            "authors": rec.get("authors") if isinstance(rec.get("authors"), str)
            else "; ".join(rec.get("authors") or []) if rec.get("authors") else None,
            "year": rec.get("year"),
            "doi": rec.get("doi"),
            "type": rec["type"],
            "status": rec["status"],
            "topics": rec["topics"],
            "topic_primary": rec["topic_primary"],
            "confidence": rec["topic_confidence"],
            "proposed_name": rec["proposed_name"],
            "duplicate_group": rec.get("duplicate_group"),
            "duplicate_of": rec.get("duplicate_of"),
            "version_role": rec.get("version_role"),
            "rename_action": rec.get("rename_action"),
        })

    rename_rows = []
    for rid in order:
        rec = records[rid]
        old = rec.get("path") or rec.get("_resolved_path")
        rename_rows.append({
            "record_id": rid,
            "old_path": old,
            "new_name": rec["proposed_name"],
            "action": rec.get("rename_action"),
            "collision": rec.get("name_collision") or "",
            "reason": f"template={taxonomy['naming']['template']}; type={rec['type']}; "
                      f"topic={rec['topic_primary']}",
            "duplicate_of": rec.get("duplicate_of") or "",
        })

    dup_rows = []
    for group in groups:
        dup_rows.append({
            "duplicate_group": group["duplicate_group"],
            "canonical_id": group["canonical_id"],
            "member_ids": group["member_ids"],
            "basis": group["basis"],
            "confidence": group["confidence"],
            "roles": "; ".join(f"{m['record_id']}={m['version_role']}" for m in group["members"]),
        })

    K.write_csv(out_dir / "classification.csv", rows,
                ["record_id", "source_path", "title", "authors", "year", "doi",
                 "type", "status", "topics", "topic_primary", "confidence",
                 "proposed_name", "duplicate_group", "duplicate_of", "version_role",
                 "rename_action"])
    K.write_csv(out_dir / "rename_map.csv", rename_rows,
                ["record_id", "old_path", "new_name", "action", "collision", "reason",
                 "duplicate_of"])
    K.write_csv(out_dir / "duplicates.csv", dup_rows,
                ["duplicate_group", "canonical_id", "member_ids", "basis", "confidence",
                 "roles"])
    K.write_json(out_dir / "taxonomy.json", taxonomy)

    counts_by_type = Counter(r["type"] for r in records.values())
    counts_by_status = Counter(r["status"] for r in records.values())
    topic_counts = Counter(t for r in records.values() for t in r["topics"])
    unclassified = [rid for rid, r in records.items() if r["topic_primary"] == "unclassified"]
    missing_title = [rid for rid, r in records.items() if not r.get("title")]
    missing_year = [rid for rid, r in records.items() if r.get("year") is None]

    status = "ok"
    if unclassified or missing_title or any(r["type"] == "unknown" for r in records.values()):
        status = "partial"

    lines = [f"# Classification and naming report — {case_id}", "",
             f"Status: `{status}`. Records: {len(rows)}; duplicate groups: {len(groups)}; "
             f"renames: {len(rename_rows)}; unclassified topic: {len(unclassified)}.", "",
             "## Taxonomy", "",
             f"- type: {', '.join(taxonomy['dimensions']['type'])}",
             f"- status: {', '.join(taxonomy['dimensions']['status'])}",
             f"- topic: {', '.join(d['id'] for d in taxonomy['topic_definitions'])}", "",
             "## Classification", "",
             K.md_table(rows, ["record_id", "year", "type", "status", "topics",
                               "confidence", "proposed_name"],
                        ["ID", "Year", "Type", "Status", "Topics", "Topic conf.",
                         "Proposed name"]), "",
             "## Duplicate groups", ""]
    lines.append(K.md_table(dup_rows, ["duplicate_group", "canonical_id", "member_ids",
                                       "basis", "confidence", "roles"])
                 if dup_rows else "No duplicate group passed the conservative rules.")
    lines += ["", "## Rename map", "",
              K.md_table(rename_rows, ["record_id", "old_path", "new_name", "action",
                                       "collision"], ["ID", "Old path", "New name",
                                                      "Action", "Collision"]),
              "", "## Limits", "",
              "- Classification is rule-based over supplied metadata; `unknown` and "
              "`unclassified` mean the snapshot did not contain enough evidence.",
              "- Proposed names are not applied to the originals; this report is a plan.",
              "- Duplicate detection does not merge two different studies that share a topic."]
    K.write_text(out_dir / "review.md", "\n".join(lines))

    result.update({
        "status": status,
        "material_type": "research_materials",
        "taxonomy": taxonomy,
        "records": rows,
        "renames": rename_rows,
        "duplicate_groups": groups,
        "unresolved_items": [
            {"record_id": rid,
             "reason": "missing_title" if rid in missing_title else
                       "unknown_type" if records[rid]["type"] == "unknown" else
                       "unclassified_topic",
             "action": "needs_review"}
            for rid in order
            if rid in missing_title or records[rid]["type"] == "unknown"
            or records[rid]["topic_primary"] == "unclassified"
        ],
        "counts": {
            "records": len(rows),
            "by_type": dict(sorted(counts_by_type.items())),
            "by_status": dict(sorted(counts_by_status.items())),
            "by_topic": dict(sorted(topic_counts.items())),
            "duplicate_groups": len(groups),
            "duplicate_records": sum(len(g["member_ids"]) - 1 for g in groups),
            "renamed": len(rename_rows),
            "collisions": sum(1 for r in rename_rows if r["collision"]),
            "unclassified": len(unclassified),
            "missing_title": len(missing_title),
            "missing_year": len(missing_year),
        },
        "missing": [f"title:{rid}" for rid in missing_title] + [f"year:{rid}" for rid in missing_year],
        "outputs": {"classification": "classification.csv", "rename_map": "rename_map.csv",
                    "duplicates": "duplicates.csv", "taxonomy": "taxonomy.json"},
    })
    result["evidence"] = [
        {"claim": f"{len(rows)} records classified", "source": "classification.csv",
         "locator": "rows record_id=R001.."},
        {"claim": f"{len(groups)} duplicate groups", "source": "duplicates.csv",
         "locator": "each duplicate_group row"},
        {"claim": "every proposed name is unique", "source": "rename_map.csv",
         "locator": "new_name column"},
    ]
    if unclassified:
        result["uncertainty"].append(f"{len(unclassified)} record(s) have no topic keyword above threshold: {unclassified}")
    if missing_title:
        result["uncertainty"].append(f"{len(missing_title)} record(s) have no title; names use 'untitled' or the record id")
    if missing_year:
        result["uncertainty"].append(f"{len(missing_year)} record(s) have no year; names use 'undated'")
    result["summary"] = (f"Classified {len(rows)} records by type/topic/status, generated "
                         f"{len(rename_rows)} deterministic names with {len(groups)} duplicate "
                         f"groups; {len(unclassified)} topic-unclassified and "
                         f"{len(missing_title)} title-missing records are flagged.")
    if args.stage == "finalize":
        K.add_change(result, "finalize with judgments" if judgments else "finalize")

    result["output_contract"] = K.get_contract(case)
    K.finalize(result, out_dir, case, input_dir,
               artifacts=[(out_dir / "classification.csv", "table"),
                          (out_dir / "rename_map.csv", "rename-map"),
                          (out_dir / "duplicates.csv", "table"),
                          (out_dir / "review.md", "report"),
                          (out_dir / "taxonomy.json", "taxonomy")],
               summary=result["summary"],
               alias_map={"classification": "records", "rename_map": "renames",
                          "dedup": "duplicate_groups", "duplicates": "duplicate_groups"})
    print(json.dumps({"status": status, "records": len(rows),
                      "duplicates": len(groups), "renames": len(rename_rows),
                      "out": str(out_dir)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
