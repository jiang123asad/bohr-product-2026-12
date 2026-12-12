#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for classification, naming and deduplication."""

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

CONTAINERS = ("records", "papers", "items", "documents", "materials", "files",
              "library", "candidates")
NAME_BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def title_norm(value):
    text = unicodedata.normalize("NFKC", str(value or "")).lower()
    text = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def norm_doi(value):
    if not value:
        return None
    doi = str(value).strip().lower()
    doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi)
    return doi.rstrip(".") or None


def norm_arxiv(value):
    if not value:
        return None
    return re.sub(r"v\d+$", "", re.sub(r"^arxiv:\s*", "", str(value).strip().lower())) or None


def first_author(value):
    if isinstance(value, list):
        value = value[0] if value else None
    if not value:
        return ""
    text = re.split(r"[;；]", str(value))[0]
    if "," in text:
        text = text.split(",")[0]
    else:
        text = text.split()[-1] if text.split() else ""
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]", "", text.lower())


def record_title(rec):
    for key in ("title", "paper_title", "article_title", "name"):
        if rec.get(key):
            return str(rec[key])
    return ""


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="/input/case.json")
    parser.add_argument("--result", default="/app/output/result.json")
    parser.add_argument("--report", default="")
    args = parser.parse_args(argv)

    errors, warnings = [], []
    result_path = Path(args.result)
    if not result_path.exists():
        print(json.dumps({"ok": False, "errors": ["result.json missing"], "warnings": []}))
        return 1
    result = json.loads(result_path.read_text(encoding="utf-8"))
    case_path = Path(args.input)
    if not case_path.exists():
        errors.append("case.json missing; coverage cannot be verified")
        case = {}
    else:
        case, err = K.load_case(case_path)
        if err:
            errors.append(err)
            case = {}
    out_dir = result_path.parent

    if result.get("status") not in ("ok", "partial", "empty", "error"):
        errors.append(f"invalid status: {result.get('status')}")
    if str(result.get("case_id")) != str(K.get_case_id(case)):
        errors.append("case_id mismatch")
    if result.get("challenge_id") != "challenge-666fefb0":
        errors.append("challenge_id mismatch")
    if K.get_contract(case) is not None and result.get("output_contract") != K.get_contract(case):
        errors.append("output_contract not preserved verbatim")

    rows = result.get("records") or []
    ids = [str(r.get("record_id")) for r in rows]
    if len(ids) != len(set(ids)):
        errors.append("duplicate record_id in result")

    # Coverage: one result row per input record.
    raw = K.as_records(case, CONTAINERS)
    expected = []
    seen = Counter()
    for i, rec in enumerate(raw):
        rid = str(K.first_value(rec, ("record_id", "id", "paper_id", "doi", "arxiv_id", "pmid"))
                  or f"R{i + 1:03d}")
        seen[rid] += 1
        expected.append(rid if seen[rid] == 1 else f"{rid}#{seen[rid]}")
    if expected and sorted(expected) != sorted(ids):
        errors.append(f"coverage mismatch: missing={sorted(set(expected) - set(ids))[:8]} "
                      f"extra={sorted(set(ids) - set(expected))[:8]}")
    if not expected and result.get("status") not in ("empty", "error"):
        warnings.append("no record container found in case.json; coverage only checked against result")

    taxonomy = result.get("taxonomy") or {}
    dims = taxonomy.get("dimensions") or {}
    allowed_type = set(dims.get("type") or [])
    allowed_status = set(dims.get("status") or [])
    allowed_topic = {d["id"] for d in taxonomy.get("topic_definitions") or [] if d.get("id")}
    allowed_topic.add("unclassified")
    if not allowed_type or not allowed_status:
        errors.append("result does not include the effective taxonomy dimensions")

    names = set()
    for rec in rows:
        rid = rec.get("record_id")
        if allowed_type and rec.get("type") not in allowed_type:
            errors.append(f"{rid}: type not in taxonomy: {rec.get('type')}")
        if allowed_status and rec.get("status") not in allowed_status:
            errors.append(f"{rid}: status not in taxonomy: {rec.get('status')}")
        for topic in rec.get("topics") or []:
            if allowed_topic and topic not in allowed_topic:
                errors.append(f"{rid}: topic not in taxonomy: {topic}")
        if not rec.get("topics"):
            errors.append(f"{rid}: no topic assigned")
        name = str(rec.get("proposed_name") or "")
        if not name:
            errors.append(f"{rid}: no proposed_name")
            continue
        if NAME_BAD.search(name):
            errors.append(f"{rid}: proposed_name contains a path/reserved character")
        if len(name) > 140:
            errors.append(f"{rid}: proposed_name too long ({len(name)})")
        if name.lower() in names:
            errors.append(f"{rid}: proposed_name is not unique: {name}")
        names.add(name.lower())

    rename = result.get("renames") or []
    by_id = {str(r.get("record_id")): r for r in rows}
    rename_ids = [str(r.get("record_id")) for r in rename]
    if sorted(rename_ids) != sorted(by_id):
        errors.append("rename map does not cover every record exactly once")
    old_paths = [str(r.get("old_path")) for r in rename if r.get("old_path")]
    if len(old_paths) != len(set(old_paths)):
        errors.append("rename map has duplicate old_path values")
    for entry in rename:
        rid = str(entry.get("record_id"))
        if rid in by_id and entry.get("new_name") != by_id[rid].get("proposed_name"):
            errors.append(f"{rid}: rename_map new_name differs from record proposed_name")
        if entry.get("action") not in ("keep", "keep_primary", "archive_duplicate"):
            errors.append(f"{rid}: invalid rename action {entry.get('action')}")

    groups = result.get("duplicate_groups") or []
    grouped = set()
    for group in groups:
        gid = group.get("duplicate_group")
        members = [str(x) for x in group.get("member_ids") or []]
        canonical = str(group.get("canonical_id"))
        if canonical not in members:
            errors.append(f"{gid}: canonical_id not in member_ids")
        if len(members) < 2:
            errors.append(f"{gid}: fewer than two members")
        for member in members:
            if member not in by_id:
                errors.append(f"{gid}: unknown member {member}")
            if member in grouped:
                errors.append(f"{member}: appears in more than one duplicate group")
            grouped.add(member)
            expected_link = None if member == canonical else canonical
            if by_id.get(member, {}).get("duplicate_of") != expected_link:
                errors.append(f"{member}: duplicate_of should be {expected_link}")
        # Semantic re-check: identifier or title/author/year evidence.
        recs = [by_id.get(m, {}) for m in members]
        shared_doi = len({norm_doi(r.get("doi")) for r in recs if norm_doi(r.get("doi"))}) == 1 and any(norm_doi(r.get("doi")) for r in recs)
        shared_arxiv = len({norm_arxiv(r.get("arxiv_id")) for r in recs if norm_arxiv(r.get("arxiv_id"))}) == 1 and any(norm_arxiv(r.get("arxiv_id")) for r in recs)
        titles = [title_norm(r.get("title")) for r in recs]
        sims = [difflib.SequenceMatcher(None, titles[i], titles[j]).ratio()
                for i in range(len(titles)) for j in range(i + 1, len(titles))
                if titles[i] and titles[j]]
        title_ok = bool(sims) and min(sims) >= 0.90
        if not (shared_doi or shared_arxiv or title_ok):
            errors.append(f"{gid}: members share neither identifier nor sufficiently similar titles")
        if group.get("basis") and not isinstance(group.get("basis"), list):
            errors.append(f"{gid}: basis must be a list")

    # Non-canonical records must belong to a group.
    for rec in rows:
        if rec.get("duplicate_of") and rec.get("record_id") not in grouped:
            errors.append(f"{rec.get('record_id')}: duplicate_of set but not in a duplicate group")

    counts = result.get("counts") or {}
    expected_counts = {
        "records": len(rows),
        "duplicate_groups": len(groups),
        "renamed": len(rename),
        "unclassified": sum(1 for r in rows if r.get("topic_primary") == "unclassified"),
        "missing_title": sum(1 for r in rows if not r.get("title")),
        "missing_year": sum(1 for r in rows if r.get("year") is None),
    }
    for key, value in expected_counts.items():
        if counts.get(key) != value:
            errors.append(f"counts.{key}={counts.get(key)} != {value}")
    if result.get("status") == "ok" and any(r.get("type") == "unknown" for r in rows):
        errors.append("status ok but unknown types remain")
    if result.get("status") == "empty" and rows:
        errors.append("status empty but records exist")

    report = {"ok": not errors, "errors": errors, "warnings": warnings,
              "checked": {"records": len(rows), "duplicate_groups": len(groups),
                          "rename_entries": len(rename)}}
    if errors:
        result["validation"] = {"ok": False, "errors": errors}
        K.write_json(result_path, result)
    if args.report:
        K.write_json(Path(args.report), report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
