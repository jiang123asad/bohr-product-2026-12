#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic literature screening and ranking engine.

This script is the executable core of the ``literature-screening-ranking``
Skill.  It reads a case file (default ``/input/case.json``), normalises the
candidate records, clusters versions of the same work, asks the host agent for
per-record relevance judgments (optional), then writes a traceable ranking to
``/app/output/result.json`` plus human-review tables.

Only the Python standard library is used.  The script never invents metadata:
every value written to the output is either copied from the input or derived
from it by a documented rule.
"""

from __future__ import annotations

import argparse
import copy
import csv
import difflib
import hashlib
import json
import re
import sys
import unicodedata
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

VERSION = "1.1.0"
LABELS = ("keep", "maybe", "exclude")
RELEVANCE = ("direct", "indirect", "irrelevant")
SUBLABELS = (
    "core_evidence",
    "method_reference",
    "background",
    "duplicate_version",
    "out_of_scope",
    "insufficient_info",
    "conflict",
    "non_research",
)

LABEL_ORDER = {"keep": 0, "maybe": 1, "exclude": 2}
RELEVANCE_ORDER = {"direct": 0, "indirect": 1, "irrelevant": 2}
EXCLUDE_ORDER = {
    "out_of_scope": 0,
    "non_research": 1,
    "insufficient_info": 2,
    "conflict": 3,
    "duplicate_version": 9,
}

WEIGHTS = {
    "relevance": 0.50,
    "design": 0.15,
    "method": 0.15,
    "recency": 0.08,
    "evidence": 0.07,
    "metadata": 0.05,
}

TITLE_KEYS = (
    "title", "paper_title", "article_title", "document_title", "display_name",
    "name", "heading",
)
ABSTRACT_KEYS = (
    "abstract", "summary", "description", "snippet", "tldr", "text",
    "abstract_text", "summary_text",
)
YEAR_KEYS = (
    "year", "publication_year", "published_year", "pub_year", "date",
    "publication_date", "published", "issued",
)
DOI_KEYS = ("doi", "DOI", "dois", "paper_doi")
ARXIV_KEYS = ("arxiv_id", "arxiv", "arxivId", "eprint", "eprint_id")
PMID_KEYS = ("pmid", "pubmed_id", "PMID")
VENUE_KEYS = (
    "venue", "journal", "journal_name", "publication", "container_title",
    "source_title", "conference", "booktitle", "publisher",
)
AUTHOR_KEYS = ("authors", "author", "creators", "author_list", "byline")
TYPE_KEYS = (
    "publication_type", "article_type", "type", "study_design", "design",
    "document_type", "genre",
)
ID_KEYS = (
    "paper_id", "candidate_id", "record_id", "id", "doi", "arxiv_id", "pmid",
    "openalex_id", "corpus_id",
)
URL_KEYS = ("url", "link", "landing_page", "pdf_url", "fulltext_url")
SOURCE_KEYS = ("source", "database", "provider", "origin", "index")
QUERY_KEYS = ("query", "query_text", "search_query", "query_id", "query_name")

CANDIDATE_CONTAINER_KEYS = (
    "candidates", "papers", "records", "items", "results", "documents",
    "corpus", "candidate_papers", "retrieved", "retrieved_papers",
    "search_results", "hits", "entries",
)

QUESTION_KEYS = (
    "research_question", "question", "research_problem", "problem",
    "objective", "aim", "topic", "query", "task", "title",
)
CRITERIA_KEYS = (
    "inclusion_criteria", "exclusion_criteria", "exclusion_terms",
    "exclusion_term", "exclude_terms", "criteria", "eligibility",
    "eligibility_criteria", "scope", "constraints", "pico", "population",
    "intervention", "comparator", "outcome", "outcomes", "time_range",
    "date_range", "study_design", "publication_types", "language",
    "include", "exclude", "notes",
)

STOPWORDS = set("""
a an the and or of for to in on with without by from as at is are was were be been
being this that these those it its their our we you they he she them his her not no
do does did can could may might should would will shall than then there here which who
whom whose what when where why how all any both each few more most other some such
only own same so too very just about into over under between among during before after
above below up down out off again further once also however therefore thus while whereas
study studies paper papers article articles result results method methods approach
using used use based analysis data show shows showed found find findings suggest suggests
compared comparison versus vs group groups patient patients case cases effect effects
new novel high low increase decrease significant significantly associated association
research question review systematic literature search candidate candidates record records
inclusion exclusion criteria include exclude included excluded eligible eligibility
published publication between language english chinese article articles primary secondary
unrelated
""".split())

REVIEW_CUES = (
    "systematic review", "meta-analysis", "meta analysis", "scoping review",
    "narrative review", "literature review", "review of", "overview of",
    "综述", "系统评价", "荟萃分析", "meta分析", "研究进展",
)
PREPRINT_CUES = (
    "arxiv", "biorxiv", "medrxiv", "ssrn", "research square", "preprints.org",
    "chemrxiv", "techrxiv", "preprint",
)
NON_RESEARCH_CUES = (
    "editorial", "erratum", "correction", "retraction", "comment on",
    "letters to the editor", "book review", "news", "perspective",
    "社论", "勘误", "撤稿", "评论",
)
RCT_CUES = (
    "randomized", "randomised", "randomized controlled", "rct", "clinical trial",
    "随机对照", "随机分组", "临床试验",
)
ANIMAL_CUES = (
    "animal", "animals", "mice", "mouse", "murine", "rat", "rats", "rabbit", "zebrafish", "pig",
    "canine", "animal model", "in vivo animal", "小鼠", "大鼠", "动物模型", "兔",
)
HUMAN_CUES = (
    "patient", "patients", "adult", "adults", "human", "clinical", "cohort",
    "participants", "volunteers", "患者", "成人", "临床", "受试者", "人群",
)
IN_VITRO_CUES = ("in vitro", "cell line", "cell culture", "organoid", "体外", "细胞系")
QUANT_RE = re.compile(
    r"(\d+(?:\.\d+)?\s*(?:%|mg|g|kg|ml|mmhg|mm|cm|nm|µm|um|hz|khz|mhz|"
    r"years?|months?|days?|hours?|fold|times?)\b|"
    r"\b(?:p|P)\s*[<>=]\s*0?\.\d+|\b(?:95%\s*)?(?:CI|HR|OR|RR|AUC)\b)",
    re.IGNORECASE,
)

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9\-]{1,}|[\u4e00-\u9fff]{2,}|\b(?:19|20)\d{2}\b")


# ---------------------------------------------------------------------------
# Generic utilities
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


def norm_space(text) -> str:
    if text is None:
        return ""
    if isinstance(text, (list, tuple)):
        text = " ".join(str(x) for x in text)
    return re.sub(r"\s+", " ", str(text)).strip()


def strip_html(text: str) -> str:
    text = re.sub(r"<script.*?</script>", " ", text, flags=re.I | re.S)
    text = re.sub(r"<style.*?</style>", " ", text, flags=re.I | re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    return norm_space(text)


def first_value(obj: dict, keys) -> object:
    for key in keys:
        if isinstance(obj, dict) and key in obj and obj[key] not in (None, "", [], {}):
            return obj[key]
    return None


def first_str(obj: dict, keys) -> str:
    value = first_value(obj, keys)
    if isinstance(value, (dict, list)):
        return norm_space(value)
    return norm_space(value)


def flatten_text(value, depth: int = 0) -> str:
    if value is None or depth > 4:
        return ""
    if isinstance(value, str):
        return norm_space(value)
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return " | ".join(x for x in (flatten_text(v, depth + 1) for v in value) if x)
    if isinstance(value, dict):
        parts = []
        for k, v in value.items():
            t = flatten_text(v, depth + 1)
            if t:
                parts.append(f"{k}: {t}")
        return " | ".join(parts)
    return ""


def unique_keep_order(items):
    seen = set()
    out = []
    for item in items:
        key = item if not isinstance(item, (dict, list)) else json.dumps(item, sort_keys=True, ensure_ascii=False)
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def clamp(value: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, value))


def detect_lang(text: str) -> str:
    if not text:
        return "en"
    cjk = len(CJK_RE.findall(text))
    return "zh" if cjk >= max(4, len(text) * 0.08) else "en"


def sentences(text: str):
    text = norm_space(text)
    if not text:
        return []
    parts = re.split(r"(?<=[.!?。！？])\s+", text)
    return [p.strip() for p in parts if len(p.strip()) >= 15]


# ---------------------------------------------------------------------------
# Normalisation
# ---------------------------------------------------------------------------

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
    text = urllib.parse.unquote(text)
    return text.strip().rstrip(".,;)")


def norm_title(value) -> str:
    text = unicodedata.normalize("NFKC", norm_space(value)).lower()
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"\b(arxiv|biorxiv|medrxiv|chemrxiv|ssrn|preprint|preprints?)\b", " ", text)
    text = re.sub(r"(预印本|预印|作者手稿|手稿|正式发表版|正式版|网络首发)", " ", text)
    text = re.sub(r"\bv\d+(?:\.\d+)?\b", " ", text)
    text = re.sub(r"[^\w\u4e00-\u9fff]+", " ", text, flags=re.UNICODE)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def norm_arxiv(value) -> str:
    text = norm_space(value).lower()
    text = re.sub(r"^arxiv\s*:\s*", "", text)
    text = re.sub(r"v\d+$", "", text)
    return text.strip()


def norm_pmid(value) -> str:
    match = re.search(r"\d{4,}", norm_space(value))
    return match.group(0) if match else ""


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
        name = first_str(value, ("name", "display_name", "full_name"))
        if name:
            return [name]
        given = first_str(value, ("given", "first", "given_name"))
        family = first_str(value, ("family", "last", "family_name", "surname"))
        return [norm_space(f"{given} {family}")] if (given or family) else []
    if isinstance(value, list):
        out = []
        for item in value:
            out.extend(parse_authors(item))
        return unique_keep_order(out)
    return []


def first_author_key(authors) -> str:
    if not authors:
        return ""
    name = norm_space(authors[0])
    if not name:
        return ""
    if "," in name:
        return norm_title(name.split(",")[0])
    parts = name.split()
    return norm_title(parts[-1] if len(parts) > 1 else name)


def norm_type(raw: str) -> str:
    text = norm_space(raw).lower()
    if not text:
        return "unknown"
    if any(cue in text for cue in ("meta-analysis", "meta analysis", "systematic review", "scoping review")):
        return "systematic_review"
    if "review" in text or "综述" in text:
        return "review"
    if any(cue in text for cue in ("randomized", "randomised", "rct", "clinical trial")):
        return "rct"
    if any(cue in text for cue in ("cohort", "case-control", "case control", "cross-sectional", "observational")):
        return "observational"
    if any(cue in text for cue in ("editorial", "comment", "letter", "erratum", "retraction", "news")):
        return "editorial"
    if any(cue in text for cue in ("protocol", "registered report")):
        return "protocol"
    if any(cue in text for cue in ("preprint",)):
        return "preprint"
    if any(cue in text for cue in ("conference", "abstract", "poster")):
        return "conference_abstract"
    if any(cue in text for cue in ("journal article", "research article", "article", "original")):
        return "primary"
    return "unknown"


def normalize_record(raw: dict, index: int):
    # A missing title stays missing.  In particular, never manufacture a title
    # by truncating the abstract: downstream missing-metadata reports rely on
    # this distinction.
    title = strip_html(first_str(raw, TITLE_KEYS))
    abstract = strip_html(first_str(raw, ABSTRACT_KEYS))

    year = parse_year(first_value(raw, YEAR_KEYS))
    doi = norm_doi(first_value(raw, DOI_KEYS))
    arxiv = norm_arxiv(first_value(raw, ARXIV_KEYS))
    pmid = norm_pmid(first_value(raw, PMID_KEYS))

    ids = raw.get("ids") or raw.get("identifiers") or raw.get("external_ids")
    if isinstance(ids, dict):
        doi = doi or norm_doi(first_value(ids, DOI_KEYS))
        arxiv = arxiv or norm_arxiv(first_value(ids, ARXIV_KEYS))
        pmid = pmid or norm_pmid(first_value(ids, PMID_KEYS))

    authors = parse_authors(first_value(raw, AUTHOR_KEYS))
    venue = first_str(raw, VENUE_KEYS)
    pub_type_raw = first_str(raw, TYPE_KEYS)
    pub_type = norm_type(pub_type_raw)
    url = first_str(raw, URL_KEYS)
    source = first_str(raw, SOURCE_KEYS)

    text = f"{title} {abstract}".lower()
    venue_l = venue.lower()
    preprint_venue = any(cue in venue_l for cue in PREPRINT_CUES)
    preprint_doi = (
        doi.startswith("10.1101/")
        or doi.startswith("10.21203/")
        or doi.startswith("10.48550/")
    )
    # An arXiv identifier is a cross-version identifier, not proof that the
    # present record is a preprint.  Explicit preprint metadata wins; otherwise
    # a formal publication type, ordinary journal venue, or non-preprint DOI
    # keeps a formally published record published even when it has an arXiv id.
    formal_type = pub_type in {
        "primary", "rct", "observational", "review", "systematic_review",
        "conference_abstract", "protocol", "editorial",
    }
    formal_publication = formal_type or bool(venue and not preprint_venue) or bool(doi and not preprint_doi)
    is_preprint = (
        pub_type == "preprint"
        or preprint_venue
        or preprint_doi
        or (not formal_publication and (any(cue in text for cue in PREPRINT_CUES) or bool(arxiv)))
    )
    is_review = pub_type in ("review", "systematic_review") or any(cue in text for cue in REVIEW_CUES)
    is_non_research = pub_type == "editorial" or any(cue in text for cue in NON_RESEARCH_CUES)
    is_retracted = bool(raw.get("is_retracted") or raw.get("retracted")) or "retracted" in text or "撤稿" in text

    raw_id = raw.get("_map_id") or first_value(raw, ID_KEYS)
    if raw_id is None:
        seed = norm_title(title) or abstract[:80] or f"record-{index}"
        raw_id = "auto-" + hashlib.sha1(seed.encode("utf-8")).hexdigest()[:10]
    record_id = norm_space(raw_id)
    if not record_id:
        record_id = f"C{index:04d}"

    query_id = first_str(raw, QUERY_KEYS) or norm_space(raw.get("_query_context"))

    record = {
        "id": record_id,
        "raw_index": index,
        "title": title,
        "abstract": abstract,
        "year": year,
        "doi": doi,
        "arxiv_id": arxiv,
        "pmid": pmid,
        "authors": authors,
        "first_author_key": first_author_key(authors),
        "venue": venue,
        "publication_type": pub_type,
        "publication_type_raw": pub_type_raw,
        "url": url,
        "source": source,
        "query_id": query_id,
        "is_preprint": bool(is_preprint),
        "is_review": bool(is_review),
        "is_non_research": bool(is_non_research),
        "is_retracted": bool(is_retracted),
        "raw": raw,
    }
    record["title_key"] = norm_title(title)
    record["metadata_missing"] = [
        field for field, value in (
            ("title", title), ("abstract", abstract), ("year", year),
            ("doi", doi), ("venue", venue), ("authors", authors),
        ) if not value
    ]
    record["metadata_completeness"] = round(1 - len(record["metadata_missing"]) / 6.0, 4)
    return record


# ---------------------------------------------------------------------------
# Case adapter
# ---------------------------------------------------------------------------

def _looks_like_record_list(value) -> bool:
    if not isinstance(value, list) or not value:
        return False
    hits = 0
    for item in value:
        if not isinstance(item, dict):
            continue
        if any(k in item for k in TITLE_KEYS + ID_KEYS):
            hits += 1
    return hits >= max(1, int(0.6 * len(value)))


def _collect_record_lists(obj, path=(), inherited_query=None, seen=None, out=None):
    if seen is None:
        seen = set()
    if out is None:
        out = []
    if isinstance(obj, dict):
        query = None
        for key in QUERY_KEYS:
            value = obj.get(key)
            if isinstance(value, str) and value.strip():
                query = norm_space(value)
                break
        query = query or inherited_query
        for key, value in obj.items():
            if key in ("raw",):
                continue
            _collect_record_lists(value, path + (str(key),), query, seen, out)
    elif isinstance(obj, list):
        marker = id(obj)
        if marker in seen:
            return
        seen.add(marker)
        if _looks_like_record_list(obj):
            for item in obj:
                if isinstance(item, dict):
                    record = dict(item)
                    if inherited_query and not any(k in record for k in QUERY_KEYS):
                        record["_query_context"] = inherited_query
                    out.append(record)
        else:
            for i, value in enumerate(obj):
                _collect_record_lists(value, path + (str(i),), inherited_query, seen, out)
    return out


def extract_candidates(case):
    if isinstance(case, list):
        return [x for x in case if isinstance(x, dict)]
    if not isinstance(case, dict):
        return []

    for key in CANDIDATE_CONTAINER_KEYS:
        value = case.get(key)
        if _looks_like_record_list(value):
            return [dict(x) for x in value if isinstance(x, dict)]
        if isinstance(value, dict):
            values = list(value.values())
            if values and all(isinstance(v, dict) for v in values) and any(
                any(k in v for k in TITLE_KEYS + ID_KEYS) for v in values
            ):
                out = []
                for map_key, item in value.items():
                    rec = dict(item)
                    rec["_map_id"] = str(map_key)
                    if not any(k in rec for k in ID_KEYS):
                        rec["id"] = str(map_key)
                    out.append(rec)
                return out
            nested = _collect_record_lists(value, (key,))
            if nested:
                return nested

    records = _collect_record_lists(case, ("case",))
    # Drop tiny accidental lists such as a single reference.
    if len(records) <= 1:
        return records
    return records


def collect_criteria(case: dict) -> str:
    parts = []
    for key in CRITERIA_KEYS:
        if key not in case:
            continue
        value = case[key]
        if value in (None, "", [], {}):
            continue
        text = flatten_text(value)
        if text:
            parts.append(f"{key}: {text}")
    for key in ("annotations", "annotator_labels", "labels", "votes", "screening_votes"):
        if key in case:
            parts.append(f"{key}: {flatten_text(case[key])}")
    return "\n".join(unique_keep_order(parts))


def collect_queries(case: dict):
    out = []
    if not isinstance(case, dict):
        return out
    for key in ("queries", "search_queries", "query_log", "query_inputs"):
        value = case.get(key)
        if isinstance(value, list):
            for item in value:
                if isinstance(item, str):
                    out.append({"query": norm_space(item)})
                elif isinstance(item, dict):
                    out.append(item)
        elif isinstance(value, str):
            out.append({"query": norm_space(value)})
    return out


class Context:
    def __init__(self, case, task_text=""):
        self.case = case if isinstance(case, dict) else {}
        self.case_id = norm_space(
            first_value(self.case, ("case_id", "caseId", "id", "name"))
        ) or "unknown-case"
        self.question = first_str(self.case, QUESTION_KEYS)
        self.criteria_text = collect_criteria(self.case)
        self.task_text = task_text or ""
        combined = "\n".join([self.question, self.criteria_text, self.task_text])
        self.combined = combined
        self.lang = detect_lang(combined)

        question_terms = extract_terms(self.question)
        inclusion_text = "\n".join(
            line for line in self.criteria_text.splitlines()
            if not any(cue in line.lower() for cue in ("exclude", "exclusion", "not include", "排除", "不纳入"))
        )
        inclusion_terms = extract_terms(inclusion_text)
        if not question_terms and inclusion_terms:
            question_terms = inclusion_terms[:20]
        self.qterms_core = unique_keep_order(question_terms)
        self.qterms_extra = unique_keep_order([t for t in inclusion_terms if t not in self.qterms_core])
        self.qterms = unique_keep_order(self.qterms_core + self.qterms_extra[:30])

        self.inclusion_terms = []
        self.exclusion_terms = []
        self.exclusion_clauses = []
        self.explicit_exclusion_terms = []
        self._split_inclusion_exclusion()

        text_l = combined.lower()
        positive_parts = [self.question]
        for line in self.criteria_text.splitlines():
            low = line.lower()
            if any(cue in low for cue in ("exclude", "exclusion", "not include", "排除", "不纳入")):
                continue
            positive_parts.append(line)
        positive = "\n".join(positive_parts).lower() or text_l
        self.wants_review = any(cue in positive for cue in ("systematic review", "meta-analysis", "evidence synthesis", "综述", "系统评价", "荟萃"))
        self.wants_rct = any(cue in positive for cue in ("randomized", "randomised", "rct", "trial", "随机"))
        self.wants_human = any(cue in positive for cue in ("patient", "adult", "human", "clinical", "患者", "成人", "临床", "人群"))
        self.wants_animal = any(cue in positive for cue in ("mice", "mouse", "rat", "animal", "小鼠", "大鼠", "动物"))
        self.wants_primary = not self.wants_review

        exclusion_text = "\n".join(self.exclusion_clauses + self.explicit_exclusion_terms).lower()
        self.excludes_review = (
            bool(re.search(r"\breviews?\b|\bmeta[ -]analys(?:is|es)\b", exclusion_text))
            or any(cue in exclusion_text for cue in ("综述", "系统评价", "荟萃"))
            or any(cue in text_l for cue in ("exclude review", "no review", "排除综述", "不纳入综述"))
        )
        self.excludes_animal = (
            any(term_present(cue, exclusion_text) for cue in ANIMAL_CUES)
            or any(cue in text_l for cue in ("exclude animal", "no animal", "排除动物", "不纳入动物"))
        )
        self.excludes_in_vitro = any(term_present(cue, exclusion_text) for cue in IN_VITRO_CUES)
        self.excludes_preprint = any(
            any(cue in clause.lower() for cue in PREPRINT_CUES)
            and not any(cue in clause.lower() for cue in ("duplicat", "published version", "正式版", "重复版本"))
            for clause in self.exclusion_clauses + self.explicit_exclusion_terms
        )

        years = [int(y) for y in re.findall(r"\b(19\d{2}|20\d{2})\b", combined)]
        self.year_min = min(years) if len(years) >= 2 else None
        self.year_max = max(years) if len(years) >= 2 else None
        if self.year_min and self.year_max and self.year_max - self.year_min > 150:
            self.year_min = self.year_max = None

    @staticmethod
    def _criterion_values(line: str):
        """Split flattened criterion lists without mixing them into one phrase."""
        value = line.split(":", 1)[1] if ":" in line else line
        values = re.split(r"\s*\|\s*|[;；]", value)
        return [norm_space(v) for v in values if norm_space(v)]

    def _split_inclusion_exclusion(self):
        for line in self.criteria_text.splitlines():
            low = line.lower()
            if any(cue in low for cue in ("exclusion_terms", "exclusion_term", "exclude_terms")):
                values = self._criterion_values(line)
                self.explicit_exclusion_terms = unique_keep_order(self.explicit_exclusion_terms + values)
                self.exclusion_clauses = unique_keep_order(self.exclusion_clauses + values)
                self.exclusion_terms = unique_keep_order(self.exclusion_terms + extract_terms(line))
                continue
            if any(cue in low for cue in ("exclusion_criteria", "exclusion criteria", "exclude:", "排除标准", "排除条件")):
                self.exclusion_clauses = unique_keep_order(self.exclusion_clauses + self._criterion_values(line))
                self.exclusion_terms = unique_keep_order(self.exclusion_terms + extract_terms(line))
                continue
            if any(cue in low for cue in ("inclusion_criteria", "inclusion criteria", "include:", "纳入标准", "纳入条件")):
                self.inclusion_terms = unique_keep_order(self.inclusion_terms + extract_terms(line))
                continue
            for clause in re.split(r"[;；]", line):
                terms = extract_terms(clause)
                if any(cue in clause.lower() for cue in ("exclude", "exclusion", "not include", "排除", "不纳入")):
                    self.exclusion_clauses = unique_keep_order(self.exclusion_clauses + self._criterion_values(clause))
                    self.exclusion_terms = unique_keep_order(self.exclusion_terms + terms)
                elif any(cue in clause.lower() for cue in ("include", "inclusion", "eligible", "纳入", "符合")):
                    self.inclusion_terms = unique_keep_order(self.inclusion_terms + terms)

    def coverage_text(self, text: str) -> float:
        core = coverage(self.qterms_core, text)
        extra = coverage(self.qterms_extra, text)
        if not self.qterms_extra:
            return core
        if not self.qterms_core:
            return extra
        return 0.72 * core + 0.28 * extra


# ---------------------------------------------------------------------------
# Terms, facets and heuristic judgment
# ---------------------------------------------------------------------------

def load_synonyms() -> dict:
    path = Path(__file__).resolve().parent.parent / "assets" / "synonyms.json"
    if not path.exists():
        return {}
    try:
        data = json.loads(read_text(path))
    except Exception:
        return {}
    mapping = {}
    for group in data.get("groups", []):
        canonical = norm_space(group.get("canonical", "")).lower()
        variants = [norm_space(x).lower() for x in group.get("variants", []) if norm_space(x)]
        if not canonical:
            continue
        for term in [canonical] + variants:
            mapping.setdefault(term, set()).update([canonical] + variants)
    return mapping


SYNONYMS = load_synonyms()


def extract_terms(text: str):
    text = norm_space(text).lower()
    out = []
    for token in TOKEN_RE.findall(text):
        token = token.strip("-")
        if not token or token in STOPWORDS:
            continue
        if token.isdigit():
            continue
        out.append(token)
        if len(token) >= 4 and CJK_RE.search(token):
            out.extend(token[i:i + 2] for i in range(len(token) - 1))
    return unique_keep_order(out)


def term_present(term: str, text: str) -> bool:
    if not term or not text:
        return False
    text = text.lower()
    if term.isascii():
        pattern = r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])"
        return re.search(pattern, text) is not None
    return term in text


def term_variants(term: str):
    variants = {term}
    variants.update(SYNONYMS.get(term, set()))
    return variants


def coverage(terms, text: str) -> float:
    if not terms or not text:
        return 0.0
    hits = 0.0
    for term in terms:
        if any(term_present(v, text) for v in term_variants(term)):
            hits += 1.0
    return hits / len(terms)


def best_sentence(text: str, terms) -> str:
    candidates = sentences(text)
    if not candidates:
        return ""
    scored = []
    for sent in candidates:
        score = coverage(terms, sent)
        # Prefer sentences with a quantitative finding when coverage ties.
        if QUANT_RE.search(sent):
            score += 0.05
        scored.append((score, len(sent), sent))
    scored.sort(key=lambda x: (-x[0], -x[1]))
    return scored[0][2] if scored and scored[0][0] > 0 else candidates[0]


def cue_present(text: str, cues) -> bool:
    """Return True when a cue occurs outside a local negation window."""
    text = text.lower()
    for cue in cues:
        start = 0
        while True:
            idx = text.find(cue, start)
            if idx < 0:
                break
            prefix = text[max(0, idx - 30):idx]
            if not re.search(r"(?:\bno|\bnot|\bwithout|\babsence of|\bnon-|未|无|非)\s*$", prefix):
                return True
            start = idx + len(cue)
    return False


def explicit_exclusion_match(rec: dict, ctx: Context) -> str:
    """Return the explicit exclusion term found in this record, if any.

    Unlike exclusion *criteria* (which need interpretation), exclusion_terms
    are literal screening terms supplied by the caller.  Match complete ASCII
    words/phrases (including a simple plural ``s``) or CJK substrings.
    """
    text = " ".join([
        rec["title"], rec["abstract"], rec.get("publication_type_raw", ""),
        rec.get("venue", ""),
    ]).lower()
    for phrase in ctx.explicit_exclusion_terms:
        phrase = norm_space(phrase).lower()
        phrase = re.sub(r"^(?:exclusion_terms?|exclude_terms?)\s*:\s*", "", phrase)
        if len(phrase) < 2:
            continue
        for variant in term_variants(phrase):
            if term_present(variant, text):
                return phrase
            if variant.isascii() and re.fullmatch(r"[a-z][a-z0-9-]+", variant):
                if re.search(r"(?<![a-z0-9])" + re.escape(variant) + r"s?(?![a-z0-9])", text):
                    return phrase
    return ""


def infer_flags(rec: dict):
    text = f"{rec['title']} {rec['abstract']}".lower()
    return {
        "review": rec["is_review"] or cue_present(text, REVIEW_CUES),
        "preprint": rec["is_preprint"],
        "non_research": rec["is_non_research"],
        "retracted": rec["is_retracted"],
        "rct": cue_present(text, RCT_CUES),
        "animal": cue_present(text, ANIMAL_CUES),
        "human": cue_present(text, HUMAN_CUES),
        "in_vitro": cue_present(text, IN_VITRO_CUES),
        "quant": bool(QUANT_RE.search(rec["abstract"])),
    }


def heuristic_judgment(rec: dict, ctx: Context) -> dict:
    flags = infer_flags(rec)
    title = rec["title"].lower()
    abstract = rec["abstract"].lower()
    text = f"{title} {abstract}"
    cov_title = ctx.coverage_text(title)
    cov_abstract = ctx.coverage_text(abstract)
    cov = 0.35 * cov_title + 0.65 * cov_abstract
    if not abstract:
        cov = cov_title * 0.8

    reasons = []
    facets = {"object": "unknown", "population": "unknown", "method": "unknown", "outcome": "unknown", "time": "unknown"}

    # Object / scope
    if not rec["title"] and not rec["abstract"]:
        reasons.append("R6")
        return _judgment(rec, "irrelevant", "exclude", "insufficient_info", 0.2, facets, reasons, "", "no title or abstract")

    if flags["retracted"]:
        reasons.append("R8")
        return _judgment(rec, "irrelevant", "exclude", "non_research", 0.9, facets, reasons, "", "retracted record")

    if flags["non_research"] and not flags["review"]:
        reasons.append("R8")
        return _judgment(rec, "irrelevant", "exclude", "non_research", 0.75, facets, reasons, "", "editorial/comment/erratum")

    # Explicit exclusions are hard decisions, not merely negative query terms.
    # Evaluate them before lexical relevance so a keyword-rich excluded record
    # cannot be retained just because it overlaps the research question.
    exclusion_term = explicit_exclusion_match(rec, ctx)
    exclusion_note = ""
    if exclusion_term:
        exclusion_note = f"matches explicit exclusion term: {exclusion_term}"
    elif flags["review"] and ctx.excludes_review:
        exclusion_note = "review excluded by the stated criteria"
        facets["method"] = "mismatch"
    elif flags["animal"] and ctx.excludes_animal:
        exclusion_note = "animal study excluded by the stated criteria"
        facets["population"] = "mismatch"
    elif flags["in_vitro"] and ctx.excludes_in_vitro:
        exclusion_note = "in vitro study excluded by the stated criteria"
        facets["population"] = "mismatch"
    elif flags["preprint"] and ctx.excludes_preprint:
        exclusion_note = "preprint excluded by the stated criteria"
    if exclusion_note:
        reasons.append("R10")
        evidence_terms = [exclusion_term] if exclusion_term else ctx.qterms
        evidence = best_sentence(rec["abstract"] or rec["title"], evidence_terms)
        return _judgment(rec, "irrelevant", "exclude", "out_of_scope", 0.88, facets, reasons, evidence, exclusion_note)

    if not rec["title"]:
        reasons.append("R6")
        evidence = best_sentence(rec["abstract"], ctx.qterms)
        return _judgment(
            rec, "indirect", "maybe", "insufficient_info", 0.25, facets,
            reasons, evidence, "title missing; abstract was not substituted as a title",
        )

    object_match = cov >= 0.12
    facets["object"] = "match" if cov >= 0.3 else ("partial" if object_match else "mismatch")
    if not object_match:
        reasons.append("R1")
        return _judgment(rec, "irrelevant", "exclude", "out_of_scope", 0.6, facets, reasons, best_sentence(rec["abstract"] or rec["title"], ctx.qterms), "question terms largely absent")

    # Population
    population_mismatch = False
    if ctx.wants_human and flags["animal"] and not flags["human"]:
        population_mismatch = True
        facets["population"] = "mismatch"
        reasons.append("R2")
    elif ctx.wants_human and flags["in_vitro"] and not flags["human"]:
        population_mismatch = True
        facets["population"] = "mismatch"
        reasons.append("R2")
    elif ctx.wants_animal and flags["human"] and not flags["animal"]:
        population_mismatch = True
        facets["population"] = "mismatch"
        reasons.append("R2")
    elif ctx.wants_human and flags["human"]:
        facets["population"] = "match"
    elif ctx.wants_animal and flags["animal"]:
        facets["population"] = "match"

    # Method / design
    method_mismatch = False
    if ctx.wants_rct and not ctx.wants_review:
        if flags["rct"]:
            facets["method"] = "match"
        elif flags["review"]:
            facets["method"] = "partial"
            reasons.append("R5")
        else:
            method_mismatch = True
            facets["method"] = "mismatch"
            reasons.append("R3")
    elif flags["review"]:
        facets["method"] = "match" if ctx.wants_review else "partial"

    # Time
    year = rec["year"]
    if ctx.year_min and ctx.year_max and year:
        if ctx.year_min <= year <= ctx.year_max:
            facets["time"] = "match"
        else:
            facets["time"] = "mismatch"
            reasons.append("R4")
    elif year:
        facets["time"] = "match" if year >= datetime.now().year - 10 else "partial"

    # Outcome
    if cov_abstract >= 0.25:
        facets["outcome"] = "match" if flags["quant"] else "partial"

    # Final heuristic relevance
    if flags["review"] and getattr(ctx, "excludes_review", False):
        reasons.append("R10")
        return _judgment(rec, "irrelevant", "exclude", "out_of_scope", 0.7, facets, reasons, best_sentence(rec["abstract"] or rec["title"], ctx.qterms), "review excluded by the stated criteria")
    if flags["review"] and not ctx.wants_review:
        relevance = "indirect" if cov >= 0.18 else "irrelevant"
        sublabel = "background" if relevance == "indirect" else "out_of_scope"
        if relevance == "irrelevant":
            reasons.append("R1")
    elif population_mismatch:
        relevance = "indirect" if cov >= 0.3 else "irrelevant"
        sublabel = "method_reference" if relevance == "indirect" else "out_of_scope"
    elif method_mismatch:
        relevance = "indirect" if cov >= 0.28 else "irrelevant"
        sublabel = "method_reference" if relevance == "indirect" else "out_of_scope"
    elif "R4" in reasons:
        relevance = "indirect" if cov >= 0.3 else "irrelevant"
        sublabel = "background" if relevance == "indirect" else "out_of_scope"
    elif cov >= 0.33:
        relevance = "direct"
        sublabel = "core_evidence"
        reasons.append("R0")
    elif cov >= 0.14:
        relevance = "indirect"
        sublabel = "method_reference"
        reasons.append("R11")
    else:
        relevance = "irrelevant"
        sublabel = "out_of_scope"
        reasons.append("R11")

    confidence = clamp(0.34 + 0.30 * min(cov, 1.0) + (0.05 if flags["quant"] else 0.0) - (0.12 if not abstract else 0.0), 0.2, 0.62)
    label = {"direct": "keep", "indirect": "maybe", "irrelevant": "exclude"}[relevance]
    if not abstract and label == "keep":
        label = "maybe"
        sublabel = "insufficient_info"
        reasons.append("R6")
    evidence = best_sentence(rec["abstract"] or rec["title"], ctx.qterms)
    return _judgment(rec, relevance, label, sublabel, confidence, facets, unique_keep_order(reasons), evidence, "heuristic pre-screen")


def enforce_confidence_gate(judgment: dict) -> dict:
    """A low-confidence direct judgment may enter review, never ``keep``."""
    if judgment.get("label") == "keep" and float(judgment.get("confidence", 0.0)) < 0.60:
        judgment["label"] = "maybe"
        judgment["sublabel"] = "insufficient_info"
        judgment["reason_codes"] = unique_keep_order((judgment.get("reason_codes") or []) + ["R6"])
        note = "confidence < 0.60; downgraded from keep for review"
        judgment["notes"] = (judgment.get("notes", "") + " | " if judgment.get("notes") else "") + note
    return judgment


def _judgment(rec, relevance, label, sublabel, confidence, facets, reason_codes, evidence, notes):
    judgment = {
        "id": rec["id"],
        "relevance": relevance,
        "label": label,
        "sublabel": sublabel,
        "confidence": round(clamp(float(confidence)), 4),
        "facets": facets,
        "reason_codes": reason_codes,
        "evidence": [{"field": "abstract" if rec.get("abstract") else "title", "quote": norm_space(evidence)}] if evidence else [],
        "notes": notes,
        "judged_by": "heuristic",
    }
    return enforce_confidence_gate(judgment)


# ---------------------------------------------------------------------------
# Deduplication / version clustering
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
            return
        if self.rank[ra] < self.rank[rb]:
            ra, rb = rb, ra
        self.parent[rb] = ra
        if self.rank[ra] == self.rank[rb]:
            self.rank[ra] += 1


def _title_pair_compatible(records, i, j) -> bool:
    """Title evidence cannot override contradictory publication metadata."""
    a, b = records[i], records[j]
    if a["doi"] and b["doi"] and a["doi"] != b["doi"]:
        # A repository preprint and its formally published version commonly
        # have different DOIs.  Permit that explicit cross-version pair (the
        # bundled mini case exercises it), but never merge two ordinary records
        # with contradictory DOIs on title evidence alone.
        if not (a["is_preprint"] != b["is_preprint"]):
            return False
    if a["year"] and b["year"] and abs(a["year"] - b["year"]) > 2:
        return False
    return True


def _title_cluster_compatible(uf, records, i, j) -> bool:
    """Prevent an id-less record from bridging two conflicting DOI/year groups."""
    ri, rj = uf.find(i), uf.find(j)
    if ri == rj:
        return True
    left = [k for k in range(len(records)) if uf.find(k) == ri]
    right = [k for k in range(len(records)) if uf.find(k) == rj]
    return all(_title_pair_compatible(records, a, b) for a in left for b in right)


def cluster_versions(records):
    n = len(records)
    uf = UnionFind(n)
    id_buckets = {}
    title_buckets = {}

    def add(buckets, key, idx):
        if not key:
            return
        buckets.setdefault(key, []).append(idx)

    for i, rec in enumerate(records):
        if rec["doi"]:
            add(id_buckets, "doi:" + rec["doi"], i)
        if rec["arxiv_id"]:
            add(id_buckets, "arxiv:" + rec["arxiv_id"], i)
        if rec["pmid"]:
            add(id_buckets, "pmid:" + rec["pmid"], i)
        if rec["title_key"] and len(rec["title_key"]) >= 18:
            add(title_buckets, "title:" + rec["title_key"] + "|" + rec["first_author_key"], i)

    # Shared identifiers are decisive.  Title-based evidence is handled
    # separately so that conflicting DOIs or clearly incompatible years remain
    # distinct works.
    for idxs in id_buckets.values():
        for j in idxs[1:]:
            uf.union(idxs[0], j)

    for idxs in title_buckets.values():
        for offset, i in enumerate(idxs):
            for j in idxs[offset + 1:]:
                if uf.find(i) != uf.find(j) and _title_cluster_compatible(uf, records, i, j):
                    uf.union(i, j)

    # Conservative fuzzy title matching when author + year also agree.
    if n <= 400:
        for i in range(n):
            for j in range(i + 1, n):
                if uf.find(i) == uf.find(j) or not _title_pair_compatible(records, i, j):
                    continue
                ti, tj = records[i]["title_key"], records[j]["title_key"]
                if min(len(ti), len(tj)) < 10:
                    continue
                ai, aj = records[i]["first_author_key"], records[j]["first_author_key"]
                if ai and aj and ai != aj:
                    continue
                ratio = difflib.SequenceMatcher(None, ti, tj).ratio()
                min_len = min(len(ti), len(tj))
                prefix_threshold = 10 if (CJK_RE.search(ti) or CJK_RE.search(tj)) else 18
                prefix = (ti.startswith(tj) or tj.startswith(ti)) and min_len >= prefix_threshold
                if (ratio >= 0.94 or prefix) and _title_cluster_compatible(uf, records, i, j):
                    uf.union(i, j)

    groups = {}
    for i in range(n):
        groups.setdefault(uf.find(i), []).append(i)

    clusters = []
    for members in groups.values():
        members_sorted = sorted(
            members,
            key=lambda i: (
                0 if records[i]["is_preprint"] else 1,
                records[i]["metadata_completeness"],
                records[i]["year"] or 0,
                -records[i]["raw_index"],
            ),
            reverse=True,
        )
        canonical_idx = members_sorted[0]
        canonical = records[canonical_idx]
        group_seed = canonical["doi"] or canonical["title_key"] or canonical["id"]
        # Distinct conflict-separated clusters may share a title or DOI-less
        # canonical key.  Member ids keep their public group ids unique and
        # deterministic instead of accidentally re-joining them downstream.
        member_key = "|".join(sorted(records[i]["id"] for i in members))
        group_id = "VG" + hashlib.sha1(
            (group_seed + "|" + member_key).encode("utf-8")
        ).hexdigest()[:8]
        for i in members:
            records[i]["version_group"] = group_id
            records[i]["duplicate_of"] = None if i == canonical_idx else canonical["id"]
            records[i]["version_role"] = "canonical" if i == canonical_idx else (
                "preprint" if records[i]["is_preprint"] and not canonical["is_preprint"] else "duplicate"
            )
        clusters.append({
            "group_id": group_id,
            "canonical_id": canonical["id"],
            "member_ids": [records[i]["id"] for i in members],
            "reason": _cluster_reason(records, members, canonical_idx),
        })
    return clusters


def _cluster_reason(records, members, canonical_idx):
    canonical = records[canonical_idx]
    reasons = []
    for i in members:
        if i == canonical_idx:
            continue
        rec = records[i]
        if canonical["doi"] and rec["doi"] and canonical["doi"] == rec["doi"]:
            reasons.append(f"same DOI ({rec['doi']})")
        elif canonical["arxiv_id"] and rec["arxiv_id"] and canonical["arxiv_id"] == rec["arxiv_id"]:
            reasons.append(f"same arXiv id ({rec['arxiv_id']})")
        elif canonical["pmid"] and rec["pmid"] and canonical["pmid"] == rec["pmid"]:
            reasons.append(f"same PMID ({rec['pmid']})")
        else:
            reasons.append("near-identical title/author/year")
    return "; ".join(unique_keep_order(reasons)) or "single record"


# ---------------------------------------------------------------------------
# Judgments
# ---------------------------------------------------------------------------

def normalize_label(value):
    text = norm_space(value).lower()
    mapping = {
        "keep": "keep", "include": "keep", "included": "keep", "retain": "keep",
        "保留": "keep", "纳入": "keep", "核心": "keep",
        "maybe": "maybe", "uncertain": "maybe", "pending": "maybe", "review": "maybe",
        "待定": "maybe", "不确定": "maybe", "人工复核": "maybe",
        "exclude": "exclude", "excluded": "exclude", "drop": "exclude", "reject": "exclude",
        "排除": "exclude", "不纳入": "exclude",
    }
    return mapping.get(text, "")


def normalize_relevance(value):
    text = norm_space(value).lower()
    mapping = {
        "direct": "direct", "directly relevant": "direct", "直接相关": "direct", "直接": "direct",
        "indirect": "indirect", "partially relevant": "indirect", "间接相关": "indirect", "间接": "indirect",
        "irrelevant": "irrelevant", "not relevant": "irrelevant", "不相关": "irrelevant",
    }
    return mapping.get(text, "")


def normalize_sublabel(value, label):
    text = norm_space(value).lower()
    aliases = {
        "core": "core_evidence", "core_evidence": "core_evidence", "核心证据": "core_evidence",
        "method": "method_reference", "method_reference": "method_reference", "方法参考": "method_reference",
        "background": "background", "背景": "background",
        "duplicate": "duplicate_version", "duplicate_version": "duplicate_version", "重复版本": "duplicate_version",
        "out_of_scope": "out_of_scope", "out of scope": "out_of_scope", "范围外": "out_of_scope",
        "insufficient_info": "insufficient_info", "insufficient": "insufficient_info", "信息不足": "insufficient_info",
        "conflict": "conflict", "冲突": "conflict",
        "non_research": "non_research", "非研究": "non_research",
    }
    if text in aliases:
        return aliases[text]
    defaults = {"keep": "core_evidence", "maybe": "background", "exclude": "out_of_scope"}
    return defaults.get(label, "out_of_scope")


def load_judgments(path: Path, expected_case_id=None, return_report=False):
    """Load judgments without turning bad input into a crash or a false ``ok``.

    The original one-argument API still returns an id mapping.  The pipeline
    asks for ``return_report`` so malformed JSON and case-id failures can be
    disclosed in the result.  Top-level arrays remain accepted for backwards
    compatibility, but cannot provide case-id verification.
    """
    report = {
        "path": str(path) if path else "",
        "attempted": bool(path),
        "status": "missing",
        "case_id": "",
        "case_id_verified": False,
        "loaded": 0,
        "error": "",
    }

    def done(out):
        return (out, report) if return_report else out

    if not path or not path.exists():
        report["error"] = "judgments file not found" if path else "no judgments file supplied"
        return done({})
    try:
        data = load_json(path)
    except Exception as exc:
        report["status"] = "error"
        report["error"] = f"could not read judgments JSON: {type(exc).__name__}: {exc}"
        return done({})

    if isinstance(data, dict):
        judgment_case_id = norm_space(first_value(data, ("case_id", "caseId")))
        report["case_id"] = judgment_case_id
        if expected_case_id is not None:
            if not judgment_case_id:
                report["status"] = "rejected"
                report["error"] = "judgments.case_id is required and must match the input case"
                return done({})
            if str(judgment_case_id) != str(expected_case_id):
                report["status"] = "rejected"
                report["error"] = (
                    f"judgments.case_id mismatch: {judgment_case_id!r} != {str(expected_case_id)!r}"
                )
                return done({})
            report["case_id_verified"] = True
        items = data.get("judgments") or data.get("decisions") or data.get("items") or []
        if isinstance(items, dict):
            mapped = []
            for key, value in items.items():
                if isinstance(value, dict):
                    mapped.append(dict(value, id=key))
            items = mapped
    elif isinstance(data, list):
        # Legacy public input shape: a bare list has no top-level case_id.
        items = data
        report["case_id_verified"] = False
    else:
        report["status"] = "error"
        report["error"] = "judgments JSON must be an object or a list"
        return done({})

    if not isinstance(items, list):
        report["status"] = "error"
        report["error"] = "judgments/items/decisions must be a list or id mapping"
        return done({})

    out = {}
    invalid_items = 0
    for item in items:
        if not isinstance(item, dict):
            invalid_items += 1
            continue
        rec_id = norm_space(first_value(item, ("id", "paper_id", "candidate_id", "record_id")))
        if not rec_id:
            invalid_items += 1
            continue
        out[rec_id] = item
    report["loaded"] = len(out)
    report["invalid_items"] = invalid_items
    report["status"] = "ok"
    return done(out)


def heuristic_judgment_fingerprint(raw: dict) -> str:
    fields = (
        "id", "relevance", "label", "sublabel", "confidence", "facets",
        "reason_codes", "evidence", "notes",
    )
    payload = {key: raw.get(key) for key in fields}
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256_bytes(encoded.encode("utf-8"))


def is_unmodified_heuristic_judgment(raw: dict) -> bool:
    """Recognize an unconfirmed prepare template, including legacy templates."""
    # Changing labels while leaving the prefill note is not explicit reviewer
    # confirmation either.  Replacing that note is the documented confirmation
    # step; the fingerprint additionally recognizes a byte-for-byte template.
    if norm_space(raw.get("notes")).startswith("PREFILLED BY HEURISTIC"):
        return True
    fingerprint = norm_space(raw.get("_heuristic_fingerprint"))
    return bool(fingerprint and fingerprint == heuristic_judgment_fingerprint(raw))


def merge_judgment(rec, raw, ctx):
    if not raw:
        return heuristic_judgment(rec, ctx)
    label = normalize_label(first_value(raw, ("label", "decision", "screening")))
    relevance = normalize_relevance(first_value(raw, ("relevance", "relevance_level", "tier")))
    if not label and relevance:
        label = {"direct": "keep", "indirect": "maybe", "irrelevant": "exclude"}[relevance]
    if not relevance and label:
        relevance = {"keep": "direct", "maybe": "indirect", "exclude": "irrelevant"}[label]
    if not label:
        return heuristic_judgment(rec, ctx)
    if not relevance:
        relevance = {"keep": "direct", "maybe": "indirect", "exclude": "irrelevant"}[label]
    sublabel = normalize_sublabel(raw.get("sublabel"), label)
    try:
        confidence = float(raw.get("confidence", 0.5))
    except (TypeError, ValueError):
        confidence = 0.5
    facets = raw.get("facets") if isinstance(raw.get("facets"), dict) else {}
    facets = {k: norm_space(v) or "unknown" for k, v in {
        "object": facets.get("object", "unknown"),
        "population": facets.get("population", "unknown"),
        "method": facets.get("method", "unknown"),
        "outcome": facets.get("outcome", "unknown"),
        "time": facets.get("time", "unknown"),
    }.items()}
    codes = raw.get("reason_codes") or raw.get("reasons") or []
    if isinstance(codes, str):
        codes = re.findall(r"R\d{1,2}", codes)
    codes = [norm_space(c) for c in codes if norm_space(c)]
    evidence = raw.get("evidence") or []
    if isinstance(evidence, str):
        evidence = [{"field": "abstract", "quote": evidence}]
    clean_evidence = []
    for item in evidence:
        if isinstance(item, str):
            quote = norm_space(item)
            field = "abstract" if rec["abstract"] else "title"
        elif isinstance(item, dict):
            quote = norm_space(item.get("quote") or item.get("text") or item.get("snippet"))
            field = norm_space(item.get("field")) or ("abstract" if rec["abstract"] else "title")
        else:
            continue
        if quote:
            clean_evidence.append({"field": field, "quote": quote})
    if not clean_evidence:
        quote = best_sentence(rec["abstract"] or rec["title"], ctx.qterms)
        if quote:
            clean_evidence = [{"field": "abstract" if rec["abstract"] else "title", "quote": quote}]
    judgment = {
        "id": rec["id"],
        "relevance": relevance,
        "label": label,
        "sublabel": sublabel,
        "confidence": round(clamp(confidence), 4),
        "facets": facets,
        "reason_codes": unique_keep_order(codes),
        "evidence": clean_evidence,
        "notes": norm_space(raw.get("notes") or raw.get("note")),
        "judged_by": "agent",
    }
    return enforce_confidence_gate(judgment)


# ---------------------------------------------------------------------------
# Scoring and ranking
# ---------------------------------------------------------------------------

def design_score(rec, ctx):
    ptype = rec["publication_type"]
    if ptype == "systematic_review":
        return 0.90 if ctx.wants_review else 0.68
    if ptype == "review":
        return 0.85 if ctx.wants_review else 0.48
    if ptype == "rct":
        return 1.0
    if ptype == "observational":
        return 0.85
    if ptype == "primary":
        return 0.88
    if ptype == "conference_abstract":
        return 0.55
    if ptype == "protocol":
        return 0.40
    if ptype == "editorial":
        return 0.15
    if ptype == "preprint":
        return 0.78
    if rec["abstract"]:
        return 0.65
    return 0.45


def method_score(judgment, rec, ctx=None):
    facet = judgment["facets"].get("method", "unknown")
    mapping = {"match": 1.0, "partial": 0.55, "mismatch": 0.10, "unknown": 0.5}
    score = mapping.get(facet, 0.5)
    if ctx is not None:
        wants_review = ctx.wants_review
    else:
        # Preserve the original two-argument public helper behaviour.
        wants_review = bool(judgment.get("context_wants_review", False))
    if rec["is_review"] and not wants_review:
        score = min(score, 0.6)
    return score


def recency_score(rec, ctx):
    year = rec["year"]
    if not year:
        return 0.5
    if ctx.year_min and ctx.year_max:
        return 1.0 if ctx.year_min <= year <= ctx.year_max else 0.2
    current = datetime.now().year
    age = current - year
    if age <= 5:
        return 1.0
    if age <= 10:
        return 0.8
    if age <= 20:
        return 0.6
    return 0.4


def evidence_score(rec):
    abstract = rec["abstract"]
    if not abstract:
        return 0.25
    if QUANT_RE.search(abstract):
        return 1.0
    if len(abstract) >= 200:
        return 0.75
    return 0.55


def compute_score(rec, judgment, ctx):
    rel = {"direct": 1.0, "indirect": 0.55, "irrelevant": 0.0}[judgment["relevance"]]
    parts = {
        "relevance": rel,
        "design": design_score(rec, ctx),
        "method": method_score(judgment, rec, ctx),
        "recency": recency_score(rec, ctx),
        "evidence": evidence_score(rec),
        "metadata": rec["metadata_completeness"],
    }
    score = sum(parts[k] * WEIGHTS[k] for k in WEIGHTS) * 100
    if judgment["label"] == "exclude":
        # Keep excluded records ordered by the same evidence, but cap them below
        # any retained record; label group is the primary sort key anyway.
        score = min(score, 59.0)
    return round(score, 2), {k: round(v, 4) for k, v in parts.items()}


def assign_tie_groups(rows):
    """Assign one stable id per (label, score), even if rows are non-adjacent."""
    counts = {}
    for row in rows:
        key = (row["label"], row["score"])
        counts[key] = counts.get(key, 0) + 1
    assigned = {}
    for row in rows:
        key = (row["label"], row["score"])
        if counts[key] <= 1:
            row["tie_group"] = None
            continue
        if key not in assigned:
            assigned[key] = f"T{len(assigned) + 1:02d}"
        row["tie_group"] = assigned[key]
    return rows


def reason_text(judgment, rec, ctx):
    code_text = {
        "R0": ("直接相关：研究对象、方法与问题匹配", "direct match on object, method and question"),
        "R1": ("研究对象或主题不匹配", "object/topic mismatch"),
        "R2": ("人群或实验对象不匹配", "population/species mismatch"),
        "R3": ("研究设计或方法与纳排条件不匹配", "design/method mismatch"),
        "R4": ("发表年份不在时间范围内", "outside the stated time range"),
        "R5": ("综述/背景资料，非原始证据", "review/background rather than primary evidence"),
        "R6": ("摘要或元数据不足，无法充分判断", "insufficient abstract/metadata"),
        "R7": ("与另一条记录为同一论文的重复版本", "duplicate/version of another record"),
        "R8": ("撤稿、社论、勘误等非研究记录", "retracted or non-research record"),
        "R9": ("标注意见冲突，升级人工复核", "conflicting annotations; escalated"),
        "R10": ("命中显式排除条件", "matches an explicit exclusion criterion"),
        "R11": ("相关性较弱", "weak relevance"),
    }
    zh = ctx.lang == "zh"
    label_zh = {"keep": "保留", "maybe": "待定", "exclude": "排除"}[judgment["label"]]
    sub_zh = {
        "core_evidence": "核心证据", "method_reference": "方法参考", "background": "背景资料",
        "duplicate_version": "重复版本", "out_of_scope": "范围外", "insufficient_info": "信息不足",
        "conflict": "冲突待核", "non_research": "非研究记录",
    }[judgment["sublabel"]]
    parts = []
    for code in judgment["reason_codes"]:
        if code in code_text:
            parts.append(code_text[code][0 if zh else 1])
    if not parts:
        parts.append("按相关性分层规则判定" if zh else "decided by the relevance rubric")
    evidence = judgment["evidence"][0]["quote"] if judgment["evidence"] else ""
    if len(evidence) > 180:
        evidence = evidence[:177].rsplit(" ", 1)[0] + "..."
    if zh:
        text = f"{label_zh}（{sub_zh}）：" + "；".join(parts)
        if evidence:
            text += f"。依据：\"{evidence}\""
        text += f"。置信度 {judgment['confidence']:.2f}。"
    else:
        text = f"{judgment['label'].upper()} ({judgment['sublabel']}): " + "; ".join(parts)
        if evidence:
            text += f". Evidence: \"{evidence}\""
        text += f". Confidence {judgment['confidence']:.2f}."
    return text


# ---------------------------------------------------------------------------
# Output contract adapter
# ---------------------------------------------------------------------------

def _fill_contract(contract, result):
    compliance = {}
    if contract is None:
        return None, {"present": False, "filled": {}, "unmapped": []}
    if not isinstance(contract, dict):
        result["output_contract_value"] = contract
        return contract, {"present": True, "filled": {}, "unmapped": [], "note": "non-object contract echoed"}

    filled = {}
    unmapped = []
    alias_patterns = [
        (r"case(_id)?$", "case_id"),
        (r"status|state$", "status"),
        (r"rank|order|priorit", "ranked_candidates"),
        (r"screen|label|decision|judg", "screening"),
        (r"keep|includ|retain", "kept"),
        (r"exclud|reject|drop", "excluded"),
        (r"maybe|uncertain|pending|review", "maybe"),
        (r"duplicat|version|dedup", "duplicates"),
        (r"count|stat|summary", "counts"),
        (r"metric|precision|ndcg|coverage", "metrics"),
        (r"evidence|reason|justif|explain", "evidence_log"),
        (r"missing|omission|gap", "missing"),
        (r"uncertain|limitation|caveat", "uncertainty"),
        (r"note|comment|remark", "notes"),
        (r"source|provenance|trace", "sources"),
        (r"change|run(_info)?|meta", "change_records"),
        (r"question|query|scope", "research_question"),
        (r"candidate|paper|record|result", "candidates"),
    ]
    keys = [k for k in contract.keys() if k not in ("required_fields", "fields", "properties", "required")]
    for container in ("required_fields", "fields", "properties", "required"):
        value = contract.get(container)
        if isinstance(value, list):
            keys.extend([x for x in value if isinstance(x, str)])
        elif isinstance(value, dict):
            keys.extend([x for x in value.keys() if isinstance(x, str)])
    keys = unique_keep_order(keys)

    for key in keys:
        if key in result:
            filled[key] = key
            continue
        low = key.lower()
        target = None
        for pattern, candidate_key in alias_patterns:
            if re.search(pattern, low):
                target = candidate_key
                break
        if target and target in result:
            result[key] = result[target]
            filled[key] = target
        else:
            # Preserve the declared shape as null rather than inventing a value.
            result[key] = None
            unmapped.append(key)
    return contract, {"present": True, "filled": filled, "unmapped": unmapped}


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

def build_case_context(case_path: Path, task_path: Path | None):
    raw_bytes = case_path.read_bytes() if case_path.exists() else b""
    case = load_json(case_path) if case_path.exists() else {}
    task_text = read_text(task_path) if task_path and task_path.exists() else ""
    ctx = Context(case, task_text)
    records = [normalize_record(raw, i) for i, raw in enumerate(extract_candidates(case))]

    # Make duplicate input ids unique without losing the original id.
    seen = {}
    for rec in records:
        rid = rec["id"]
        if rid in seen:
            seen[rid] += 1
            rec["input_id"] = rid
            rec["id"] = f"{rid}#{seen[rid]}"
        else:
            seen[rid] = 0
            rec["input_id"] = rid
    return case, ctx, records, raw_bytes, task_text


def run(case_path: Path, out_dir: Path, task_path: Path | None, judgments_path: Path | None, stage: str):
    case, ctx, records, raw_bytes, task_text = build_case_context(case_path, task_path)
    out_dir.mkdir(parents=True, exist_ok=True)

    clusters = cluster_versions(records) if records else []
    # Prepare is always a fresh heuristic baseline.  Reading the default work
    # path here would silently resurrect stale judgments from an earlier case.
    effective_judgments_path = None if stage == "prepare" else judgments_path
    raw_judgments, judgment_report = load_judgments(
        effective_judgments_path, expected_case_id=ctx.case_id, return_report=True
    )
    judgment_report["requested_path"] = str(judgments_path) if judgments_path else ""
    judgment_report["ignored_for_prepare"] = bool(stage == "prepare" and judgments_path)

    judgments = {}
    unjudged = []
    unmodified_template = []
    for rec in records:
        raw = raw_judgments.get(rec["id"]) or raw_judgments.get(rec.get("input_id"))
        if raw and is_unmodified_heuristic_judgment(raw):
            unmodified_template.append(rec["id"])
            raw = None
        if raw:
            judgments[rec["id"]] = merge_judgment(rec, raw, ctx)
            # Invalid/incomplete agent rows still count as heuristic-only.
            if judgments[rec["id"]]["judged_by"] == "heuristic":
                unjudged.append(rec["id"])
        else:
            unjudged.append(rec["id"])
            judgments[rec["id"]] = heuristic_judgment(rec, ctx)
    judgment_report["unmodified_template_ids"] = unmodified_template

    # Version-level judgment transfer: a canonical record inherits the best
    # judgment available in its version group when it has none of its own.
    for cluster in clusters:
        members = [r for r in records if r["version_group"] == cluster["group_id"]]
        canonical = next((r for r in members if r["id"] == cluster["canonical_id"]), members[0])
        if canonical["id"] in unjudged:
            donors = [r for r in members if r["id"] not in unjudged]
            if donors:
                donor = max(donors, key=lambda r: (
                    RELEVANCE_ORDER[judgments[r["id"]]["relevance"]] * -1,
                    judgments[r["id"]]["confidence"],
                ))
                transferred = copy.deepcopy(judgments[donor["id"]])
                transferred["id"] = canonical["id"]
                transferred["judged_by"] = "version_transfer"
                for evidence in transferred.get("evidence", []):
                    # A donor quote may not occur verbatim in the canonical
                    # version.  Keep its provenance explicit rather than
                    # presenting it as a quote from the canonical record.
                    evidence["source_id"] = donor["id"]
                transferred["notes"] = f"transferred from {donor['id']} in the same version group; evidence source_id={donor['id']}"
                judgments[canonical["id"]] = transferred

    # Duplicate members are excluded as separate works but keep their own row.
    for rec in records:
        if rec["duplicate_of"]:
            j = judgments[rec["id"]]
            j["label"] = "exclude"
            j["sublabel"] = "duplicate_version"
            j["relevance"] = "irrelevant"
            keep_codes = [c for c in j["reason_codes"] if c not in ("R0", "R11")]
            j["reason_codes"] = unique_keep_order(["R7"] + keep_codes)
            j["confidence"] = max(j["confidence"], 0.85)
            j["notes"] = (j["notes"] + " | " if j["notes"] else "") + f"merged into {rec['duplicate_of']}"

    # Input-side annotation conflicts (explicit fixtures in some cases).
    conflicts = collect_annotation_conflicts(case, records)
    conflict_ids = {c["id"] for c in conflicts}
    for rec in records:
        if (rec["id"] in conflict_ids or rec.get("input_id") in conflict_ids) and not rec["duplicate_of"] and judgments[rec["id"]]["judged_by"] == "heuristic":
            j = judgments[rec["id"]]
            j["label"] = "maybe"
            j["sublabel"] = "conflict"
            j["reason_codes"] = unique_keep_order(j["reason_codes"] + ["R9"])
            j["confidence"] = min(j["confidence"], 0.45)

    # Score and rank.
    rows = []
    for rec in records:
        j = judgments[rec["id"]]
        score, parts = compute_score(rec, j, ctx)
        rows.append({
            "id": rec["id"],
            "input_id": rec.get("input_id", rec["id"]),
            "rank": None,
            "label": j["label"],
            "sublabel": j["sublabel"],
            "relevance": j["relevance"],
            "score": score,
            "score_parts": parts,
            "confidence": j["confidence"],
            "reason_codes": j["reason_codes"],
            "reason": reason_text(j, rec, ctx),
            "evidence": j["evidence"],
            "judged_by": j["judged_by"],
            "notes": j["notes"],
            "title": rec["title"],
            "has_abstract": bool(rec["abstract"]),
            "authors": rec["authors"],
            "year": rec["year"],
            "venue": rec["venue"],
            "doi": rec["doi"],
            "arxiv_id": rec["arxiv_id"],
            "pmid": rec["pmid"],
            "url": rec["url"],
            "source": rec["source"],
            "query_id": rec["query_id"],
            "publication_type": rec["publication_type"],
            "is_preprint": rec["is_preprint"],
            "is_review": rec["is_review"],
            "version_group": rec["version_group"],
            "duplicate_of": rec["duplicate_of"],
            "version_role": rec["version_role"],
            "metadata_missing": rec["metadata_missing"],
            "metadata_completeness": rec["metadata_completeness"],
            "_title_key": rec["title_key"],
        })

    rows.sort(key=lambda r: (
        LABEL_ORDER[r["label"]],
        EXCLUDE_ORDER.get(r["sublabel"], 5) if r["label"] == "exclude" else 0,
        -r["score"],
        -(r["year"] or 0),
        r["_title_key"],
        r["id"],
    ))
    for i, row in enumerate(rows, 1):
        row["rank"] = i

    # Tie groups within the same label and identical score.  The sort also uses
    # exclusion sublabel, so equal scores need not be adjacent.
    assign_tie_groups(rows)

    for row in rows:
        row.pop("_title_key", None)

    counts = {
        "input_records": len(records),
        "unique_works": len(clusters),
        "keep": sum(1 for r in rows if r["label"] == "keep"),
        "maybe": sum(1 for r in rows if r["label"] == "maybe"),
        "exclude": sum(1 for r in rows if r["label"] == "exclude"),
        "duplicates_merged": len(records) - len(clusters),
        "missing_title": sum(1 for r in rows if not r["title"]),
        "missing_abstract": sum(1 for r in rows if not r["has_abstract"]),
        "missing_year": sum(1 for r in rows if not r["year"]),
        "missing_doi": sum(1 for r in rows if not r["doi"]),
        "conflicts": len(conflicts),
        "unjudged_by_agent": len(unjudged),
    }

    missing = {
        "missing_title_ids": [r["id"] for r in rows if not r["title"]],
        "missing_abstract_ids": [r["id"] for r in rows if not r["has_abstract"]],
        "missing_year_ids": [r["id"] for r in rows if not r["year"]],
        "missing_doi_ids": [r["id"] for r in rows if not r["doi"]],
        "unjudged_ids": unjudged,
        "out_of_scope_ids": [r["id"] for r in rows if r["sublabel"] == "out_of_scope"],
    }

    uncertainty = []
    if not records:
        uncertainty.append("候选集为空：未做任何相关性判断，也未补造文献。")
    if counts["missing_abstract"]:
        uncertainty.append(f"{counts['missing_abstract']} 条记录缺少可引用的摘要证据，相关判断置信度较低。")
    if counts["missing_title"]:
        uncertainty.append(f"{counts['missing_title']} 条记录缺少标题；标题保持 missing，未使用摘要截断冒充。")
    if counts["missing_year"]:
        uncertainty.append(f"{counts['missing_year']} 条记录缺少年份，时间范围判断无法执行。")
    if counts["duplicates_merged"]:
        uncertainty.append(f"{counts['duplicates_merged']} 条重复/版本记录已归并；归并依据见 duplicates。")
    if conflicts:
        uncertainty.append(f"{len(conflicts)} 条记录存在输入标注冲突，已升级人工复核。")
    if judgment_report["status"] in ("error", "rejected"):
        uncertainty.append(
            f"Judgments were not used ({judgment_report['error']}); heuristic fallback is marked partial."
        )
    if unmodified_template:
        uncertainty.append(
            f"{len(unmodified_template)} 条未修改的 heuristic judgment_template 未计为 agent 判断。"
        )
    judgment_case_unverified = bool(
        judgment_report["attempted"] and judgment_report["status"] == "ok"
        and judgment_report["loaded"] and not judgment_report["case_id_verified"]
    )
    if judgment_case_unverified:
        uncertainty.append("Legacy judgment list has no judgments.case_id; decisions are retained but status is partial.")
    if unjudged:
        uncertainty.append(f"{len(unjudged)} 条记录未获得 agent 判断，使用启发式预筛结果，已标记 judged_by=heuristic。")
    if not ctx.question:
        uncertainty.append("输入未提供明确研究问题；判断仅依据 criteria 文本，可靠性有限。")
    if ctx.year_min is None and re.search(r"\b(19|20)\d{2}\b", ctx.combined):
        uncertainty.append("文本中出现年份但未形成明确时间范围，未按年份排除记录。")

    status = "ok"
    if not records:
        status = "empty"
    elif unjudged or counts["missing_abstract"] or counts["missing_title"] or conflicts or judgment_case_unverified:
        status = "partial"

    notes_text = " | ".join(uncertainty) if uncertainty else (
        "全部候选记录均已逐条判断；无缺失摘要、年份或标注冲突。"
        if ctx.lang == "zh" else
        "All candidate records were screened; no missing abstract, year or annotation conflict was detected."
    )

    k = min(10, len(rows))
    metrics = {
        "coverage": 1.0 if records else 0.0,
        "screened_records": len(rows),
        "unique_works": len(clusters),
        "keep_rate": round(counts["keep"] / len(rows), 4) if rows else 0.0,
        "maybe_rate": round(counts["maybe"] / len(rows), 4) if rows else 0.0,
        "review_k": k,
        "top_k_ids": [r["id"] for r in rows[:k]],
        "precision_at_k": None,
        "ndcg_at_k": None,
        "k_note": "No gold labels are present in the case input, so precision@k and nDCG@k are not computed. review_k is a triage window, not a ground-truth metric.",
        "tie_groups": len({r["tie_group"] for r in rows if r["tie_group"]}),
        "deterministic_tie_break": True,
    }

    result = {
        "case_id": ctx.case_id,
        "challenge_id": "challenge-2dd1f64c",
        "skill_version": VERSION,
        "status": status,
        "research_question": ctx.question,
        "screening_scope": {
            "criteria_text": ctx.criteria_text,
            "year_min": ctx.year_min,
            "year_max": ctx.year_max,
            "wants_review": ctx.wants_review,
            "wants_rct": ctx.wants_rct,
            "wants_human": ctx.wants_human,
            "wants_animal": ctx.wants_animal,
            "language": ctx.lang,
            "mode": "finite candidate-set screening; no live database retrieval",
        },
        "counts": counts,
        "judgment_input": judgment_report,
        "metrics": metrics,
        "candidates": rows,
        "ranked_candidates": rows,
        "screening": [
            {
                "id": r["id"], "rank": r["rank"], "label": r["label"],
                "sublabel": r["sublabel"], "relevance": r["relevance"],
                "score": r["score"], "confidence": r["confidence"],
                "reason_codes": r["reason_codes"], "reason": r["reason"],
                "evidence": r["evidence"], "duplicate_of": r["duplicate_of"],
            }
            for r in rows
        ],
        "kept": [r["id"] for r in rows if r["label"] == "keep"],
        "maybe": [r["id"] for r in rows if r["label"] == "maybe"],
        "excluded": [r["id"] for r in rows if r["label"] == "exclude"],
        "included": [r["id"] for r in rows if r["label"] == "keep"],
        "uncertain": [r["id"] for r in rows if r["label"] == "maybe"],
        "decisions": {r["id"]: r["label"] for r in rows},
        "ranked_ids": [r["id"] for r in rows],
        "duplicates": clusters,
        "duplicate_groups": clusters,
        "conflicts": conflicts,
        "missing": missing,
        "evidence_log": [
            {
                "id": r["id"], "rank": r["rank"], "label": r["label"],
                "reason_codes": r["reason_codes"], "evidence": r["evidence"],
                "judged_by": r["judged_by"], "confidence": r["confidence"],
            }
            for r in rows
        ],
        "uncertainty": uncertainty,
        "notes": notes_text,
        "sources": [
            {
                "kind": "input_case",
                "path": str(case_path),
                "sha256": sha256_bytes(raw_bytes),
                "bytes": len(raw_bytes),
                "status": "ok" if case_path.exists() else "missing",
            }
        ],
        "queries": collect_queries(case),
        "change_records": [
            {
                "at": now_iso(),
                "action": "screen_and_rank",
                "skill_version": VERSION,
                "judgment_source": (
                    str(effective_judgments_path)
                    if any(j["judged_by"] == "agent" for j in judgments.values())
                    else "heuristic_only"
                ),
                "judgment_status": judgment_report["status"],
                "stage": stage,
                "record_count": len(records),
                "weights": WEIGHTS,
                "tie_break": "label_group, score desc, year desc, normalized title, id",
            }
        ],
        "parameters": {
            "weights": WEIGHTS,
            "k": None,
            "k_note": "k is not fixed; all records are ranked. Precision@k can be computed from this file once labels exist.",
            "tie_break": ["label_group", "score desc", "year desc", "normalized_title", "id"],
        },
        "validation": {},
    }

    contract, compliance = _fill_contract(case.get("output_contract") if isinstance(case, dict) else None, result)
    result["output_contract"] = contract
    result["contract_compliance"] = compliance

    result["validation"] = self_check(result, records, case)

    dump_json(result, out_dir / "result.json")
    write_review_csv(rows, out_dir / "review.csv")
    write_review_md(ctx, result, out_dir / "review.md")
    write_worklist(case, ctx, records, judgments, out_dir / "worklist.md")
    write_judgment_template(ctx, records, judgments, out_dir / "judgment_template.json")
    dump_json({
        "case_id": ctx.case_id,
        "generated_at": now_iso(),
        "weights": WEIGHTS,
        "records": [
            {
                "id": r["id"], "title": r["title"], "year": r["year"],
                "doi": r["doi"], "heuristic_label": judgments[r["id"]]["label"],
                "heuristic_relevance": judgments[r["id"]]["relevance"],
                "needs_review": needs_review(judgments[r["id"]], r),
            }
            for r in records
        ],
    }, out_dir / "worklist.json")
    return result


def needs_review(judgment, rec):
    return (
        judgment["judged_by"] == "heuristic"
        or judgment["label"] == "maybe"
        or judgment["confidence"] < 0.6
        or not rec["abstract"]
        or rec["is_review"]
    )


def collect_annotation_conflicts(case, records):
    if not isinstance(case, dict):
        return []
    by_id = {}
    for key in ("annotations", "annotator_labels", "labels", "votes", "screening_votes", "decisions"):
        value = case.get(key)
        if not value:
            continue
        if isinstance(value, dict):
            for rid, labels in value.items():
                if isinstance(labels, dict):
                    labels = list(labels.values())
                if isinstance(labels, str):
                    labels = [labels]
                if isinstance(labels, list):
                    by_id.setdefault(str(rid), []).extend([norm_space(x) for x in labels])
        elif isinstance(value, list):
            for item in value:
                if not isinstance(item, dict):
                    continue
                rid = norm_space(first_value(item, ("id", "paper_id", "candidate_id")))
                lab = first_value(item, ("label", "decision", "vote", "relevance"))
                if rid and lab:
                    by_id.setdefault(rid, []).append(norm_space(lab))
    conflicts = []
    for rid, labels in by_id.items():
        normalized = {normalize_label(x) or normalize_relevance(x) or x.lower() for x in labels if norm_space(x)}
        if len(normalized) > 1:
            conflicts.append({"id": rid, "labels": labels, "issue": "annotator_disagreement"})
    return conflicts


def self_check(result, records, case):
    errors = []
    ids_in = [r["id"] for r in records]
    ids_out = [r["id"] for r in result["candidates"]]
    if sorted(ids_in) != sorted(ids_out):
        errors.append("candidate id set mismatch")
    ranks = sorted(r["rank"] for r in result["candidates"])
    if ranks != list(range(1, len(records) + 1)):
        errors.append("rank is not a permutation of 1..N")
    if result["counts"]["input_records"] != len(records):
        errors.append("input_records count mismatch")
    for row in result["candidates"]:
        if row["label"] not in LABELS:
            errors.append(f"invalid label {row['label']} for {row['id']}")
        if row["relevance"] not in RELEVANCE:
            errors.append(f"invalid relevance {row['relevance']} for {row['id']}")
        if not 0 <= row["score"] <= 100:
            errors.append(f"score out of range for {row['id']}")
    return {"ok": not errors, "errors": errors, "checked_at": now_iso()}


# ---------------------------------------------------------------------------
# Human-readable outputs
# ---------------------------------------------------------------------------

def write_review_csv(rows, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    columns = [
        "rank", "id", "label", "sublabel", "relevance", "score", "confidence",
        "year", "title", "doi", "venue", "reason_codes", "reason", "evidence",
        "duplicate_of", "judged_by",
    ]
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({
                "rank": row["rank"],
                "id": row["id"],
                "label": row["label"],
                "sublabel": row["sublabel"],
                "relevance": row["relevance"],
                "score": row["score"],
                "confidence": row["confidence"],
                "year": row["year"] or "",
                "title": row["title"],
                "doi": row["doi"],
                "venue": row["venue"],
                "reason_codes": ";".join(row["reason_codes"]),
                "reason": row["reason"],
                "evidence": row["evidence"][0]["quote"] if row["evidence"] else "",
                "duplicate_of": row["duplicate_of"] or "",
                "judged_by": row["judged_by"],
            })


def write_review_md(ctx, result, path: Path):
    zh = ctx.lang == "zh"
    lines = []
    lines.append("# 文献筛选与排序复核表" if zh else "# Literature screening and ranking review")
    lines.append("")
    lines.append(f"- case_id: `{result['case_id']}`")
    lines.append(f"- status: `{result['status']}`")
    lines.append(f"- records: {result['counts']['input_records']} | unique works: {result['counts']['unique_works']} | keep: {result['counts']['keep']} | maybe: {result['counts']['maybe']} | exclude: {result['counts']['exclude']}")
    lines.append("")
    if result["research_question"]:
        lines.append(("## 研究问题" if zh else "## Research question"))
        lines.append("")
        lines.append(result["research_question"])
        lines.append("")
    lines.append(("## 排序结果" if zh else "## Ranked results"))
    lines.append("")
    lines.append("| rank | id | label | score | year | title | reason |")
    lines.append("|---:|---|---|---:|---:|---|---|")
    for row in result["candidates"]:
        title = (row["title"] or "").replace("|", "\\|")
        if len(title) > 90:
            title = title[:87] + "..."
        reason = row["reason"].replace("|", "\\|")
        lines.append(f"| {row['rank']} | {row['id']} | {row['label']} | {row['score']:.2f} | {row['year'] or ''} | {title} | {reason} |")
    lines.append("")
    if result["duplicates"]:
        lines.append(("## 重复/版本归并" if zh else "## Duplicate/version groups"))
        lines.append("")
        for group in result["duplicates"]:
            if len(group["member_ids"]) > 1:
                lines.append(f"- `{group['group_id']}` canonical=`{group['canonical_id']}` members={group['member_ids']} ({group['reason']})")
        lines.append("")
    if result["uncertainty"]:
        lines.append(("## 不确定性与限制" if zh else "## Uncertainty and limits"))
        lines.append("")
        for item in result["uncertainty"]:
            lines.append(f"- {item}")
        lines.append("")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_worklist(case, ctx, records, judgments, path: Path):
    zh = ctx.lang == "zh"
    lines = []
    lines.append("# 筛选工作单 / Screening worklist" if zh else "# Screening worklist")
    lines.append("")
    lines.append(f"- case_id: `{ctx.case_id}`")
    lines.append(f"- question: {ctx.question or '(missing)'}")
    lines.append(f"- criteria: {ctx.criteria_text or '(none)'}")
    lines.append(f"- year range: {ctx.year_min or '?'}–{ctx.year_max or '?'}")
    lines.append(f"- candidates: {len(records)}")
    lines.append("")
    lines.append("## 判定规则 / Decision rubric" if zh else "## Decision rubric")
    lines.append("")
    lines.append("- `keep`: 直接相关，研究对象、人群、方法与问题匹配，可作为核心证据。")
    lines.append("- `maybe`: 间接相关（方法参考、背景综述、人群/时间不完全匹配）或信息不足，需要人工复核。")
    lines.append("- `exclude`: 不相关、范围外、撤稿/非研究记录，或同一论文的重复版本。")
    lines.append("- 不要因为标题出现关键词就判为相关；必须核对研究对象、研究设计、人群和时间范围。")
    lines.append("- 每条判断必须引用标题或摘要中的原文作为证据；摘要缺失时明确写 `insufficient_info`。")
    lines.append("")
    for rec in records:
        j = judgments[rec["id"]]
        lines.append(f"## {rec['id']} — {rec['title'] or '(no title)'}")
        lines.append("")
        lines.append(f"- year: {rec['year'] or 'unknown'} | venue: {rec['venue'] or 'unknown'} | type: {rec['publication_type']}")
        lines.append(f"- doi: {rec['doi'] or 'missing'} | source: {rec['source'] or 'unknown'} | query: {rec['query_id'] or 'unknown'}")
        lines.append(f"- flags: review={rec['is_review']} preprint={rec['is_preprint']} retracted={rec['is_retracted']}")
        lines.append(f"- heuristic: {j['label']} / {j['relevance']} / confidence={j['confidence']:.2f}")
        if rec["abstract"]:
            abstract = rec["abstract"]
            if len(abstract) > 1400:
                abstract = abstract[:1397] + "..."
            lines.append(f"- abstract: {abstract}")
        else:
            lines.append("- abstract: MISSING — judge from title only and mark insufficient_info.")
        lines.append("")
        lines.append("判断 JSON 模板见 `judgment_template.json`；将填写后的文件保存为 `/app/work/judgments.json`，再运行 `--stage finalize`。")
        lines.append("")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_judgment_template(ctx, records, judgments, path: Path):
    items = []
    for rec in records:
        j = judgments[rec["id"]]
        item = {
            "id": rec["id"],
            "relevance": j["relevance"],
            "label": j["label"],
            "sublabel": j["sublabel"],
            "confidence": j["confidence"],
            "facets": j["facets"],
            "reason_codes": j["reason_codes"],
            "evidence": j["evidence"],
            "notes": "PREFILLED BY HEURISTIC — verify against the abstract and correct if needed.",
        }
        item["_heuristic_fingerprint"] = heuristic_judgment_fingerprint(item)
        items.append(item)
    dump_json({
        "case_id": ctx.case_id,
        "instructions": [
            "Review every candidate against the research question and criteria; keep case_id unchanged.",
            "Replace the PREFILLED BY HEURISTIC note after review. Untouched fingerprinted rows remain heuristic/partial.",
            "Do not rely on title keywords; check object, population, method, outcome and time range.",
            "Quote a verbatim sentence from the title/abstract in evidence[0].quote.",
            "Allowed label: keep | maybe | exclude. Allowed relevance: direct | indirect | irrelevant.",
            "If the abstract is missing, use maybe/insufficient_info unless the title is clearly out of scope.",
        ],
        "judgments": items,
    }, path)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(description="Screen and rank a finite literature candidate set.")
    parser.add_argument("--input", default="/input/case.json", help="case JSON path")
    parser.add_argument("--task", default="/input/task.md", help="optional task.md path")
    parser.add_argument("--out", default="/app/output", help="output directory")
    parser.add_argument("--judgments", default="/app/work/judgments.json", help="optional agent judgments JSON")
    parser.add_argument("--stage", default="auto", choices=("auto", "prepare", "finalize"),
                        help="auto=run with judgments if present; prepare=baseline + worklist; finalize=merge judgments")
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    args = parser.parse_args(argv)

    case_path = Path(args.input)
    task_path = Path(args.task) if args.task else None
    out_dir = Path(args.out)
    judgments_path = Path(args.judgments) if args.judgments else None

    if not case_path.exists():
        # Write an honest error result instead of crashing.
        out_dir.mkdir(parents=True, exist_ok=True)
        result = {
            "case_id": "unknown-case",
            "challenge_id": "challenge-2dd1f64c",
            "status": "error",
            "error": f"case file not found: {case_path}",
            "counts": {"input_records": 0, "unique_works": 0, "keep": 0, "maybe": 0, "exclude": 0},
            "candidates": [],
            "uncertainty": ["Input case.json was not available; no literature was screened or fabricated."],
            "change_records": [{"at": now_iso(), "action": "error", "skill_version": VERSION}],
        }
        dump_json(result, out_dir / "result.json")
        print(f"[screen] ERROR: {case_path} not found; wrote honest error result.", file=sys.stderr)
        return 2

    if args.stage == "prepare" and judgments_path and judgments_path.exists():
        # Keep an existing agent file; prepare should not overwrite it.
        pass

    result = run(case_path, out_dir, task_path, judgments_path, args.stage)
    print(json.dumps({
        "status": result["status"],
        "case_id": result["case_id"],
        "counts": result["counts"],
        "output": str(out_dir / "result.json"),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
