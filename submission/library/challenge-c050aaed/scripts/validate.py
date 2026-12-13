#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for annotation organisation and retrieval."""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import skillkit as K  # noqa: E402

TAG_RE = re.compile(r"^[0-9a-z\u4e00-\u9fff-]+$")


def _expected_record(record):
    if isinstance(record, dict) and isinstance(record.get("data"), dict):
        outer = {k: v for k, v in record.items() if k not in ("data", "version")}
        outer.update(record["data"])
        return outer
    return record


def load_annotations(case, input_dir):
    value = case.get("annotations")
    if isinstance(value, list):
        return [_expected_record(r) for r in value if isinstance(r, dict)]
    for name in ("annotations.json", "annotations.csv"):
        path = input_dir / name
        if not path.exists():
            continue
        if name.endswith(".json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8-sig"))
                if isinstance(data, list):
                    return [_expected_record(r) for r in data if isinstance(r, dict)]
                if isinstance(data, dict) and isinstance(data.get("annotations"), list):
                    return [_expected_record(r) for r in data["annotations"] if isinstance(r, dict)]
            except (json.JSONDecodeError, UnicodeDecodeError):
                return []
        else:
            import csv
            with open(path, encoding="utf-8-sig", newline="") as fh:
                return list(csv.DictReader(fh))
    return []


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
    input_dir = case_path.parent
    out_dir = result_path.parent

    if result.get("status") not in ("ok", "partial", "empty", "error"):
        errors.append(f"invalid status: {result.get('status')}")
    if str(result.get("case_id")) != str(K.get_case_id(case)):
        errors.append("case_id mismatch")
    if result.get("challenge_id") != "challenge-c050aaed":
        errors.append("challenge_id mismatch")
    if K.get_contract(case) is not None and result.get("output_contract") != K.get_contract(case):
        errors.append("output_contract not preserved verbatim")

    annotations = result.get("annotations") or []
    ids = [a.get("annotation_id") for a in annotations]
    if len(ids) != len(set(ids)):
        errors.append("duplicate annotation_id")
    expected = load_annotations(case, input_dir)
    expected_ids = []
    expected_by_id = {}
    seen = Counter()
    for i, rec in enumerate(expected):
        aid = str(K.first_value(rec, ("annotation_id", "id", "aid", "key")) or f"A{i + 1:03d}")
        seen[aid] += 1
        unique_aid = aid if seen[aid] == 1 else f"{aid}#{seen[aid]}"
        expected_ids.append(unique_aid)
        expected_by_id[unique_aid] = rec
    if expected_ids and sorted(expected_ids) != sorted(str(x) for x in ids):
        errors.append(f"annotation coverage mismatch: missing={sorted(set(expected_ids) - set(map(str, ids)))[:8]} "
                      f"extra={sorted(set(map(str, ids)) - set(expected_ids))[:8]}")

    by_id = {a["annotation_id"]: a for a in annotations}
    for aid, raw in expected_by_id.items():
        ann = by_id.get(aid)
        if not ann:
            continue
        for field, aliases in (
                ("quote_original", ("quote", "text", "highlight", "selected_text", "excerpt", "content", "annotationText")),
                ("note_original", ("note", "comment", "annotation", "body", "remark", "annotationComment"))):
            value = K.first_value(raw, aliases)
            expected_original = "" if value is None else str(value)
            if ann.get(field) != expected_original:
                errors.append(f"{aid}: {field} does not preserve the input verbatim")
    for ann in annotations:
        aid = ann.get("annotation_id")
        page = ann.get("page")
        locator = str(ann.get("locator") or "")
        if page is None:
            if ann.get("anchor_status") != "unlocated":
                errors.append(f"{aid}: page is null but anchor_status is not unlocated")
            if "page_missing" not in (ann.get("flags") or []):
                errors.append(f"{aid}: missing page flag")
        else:
            if not locator.startswith(f"{ann.get('canonical_document_id')}#p{page}/"):
                errors.append(f"{aid}: locator does not encode page {page}")
            if ann.get("anchor_status") != "page":
                errors.append(f"{aid}: anchor_status should be page")
        for tag in ann.get("tags") or []:
            if not TAG_RE.fullmatch(str(tag)):
                errors.append(f"{aid}: tag is not normalised: {tag}")
        if ann.get("quote") and K.sha256_text(ann["quote"]) != ann.get("quote_sha256"):
            errors.append(f"{aid}: quote hash mismatch")
        if not ann.get("quote") and not ann.get("note") and "empty_content" not in (ann.get("flags") or []):
            errors.append(f"{aid}: empty quote and note must be flagged")
        evidence = ann.get("evidence")
        if not isinstance(evidence, dict):
            errors.append(f"{aid}: evidence object missing")
        else:
            if evidence.get("supplied_quote") != ann.get("quote_original"):
                errors.append(f"{aid}: evidence supplied_quote differs from quote_original")
            if evidence.get("status") in ("matched_document", "matched_page", "matched_document_page_mismatch"):
                excerpt = evidence.get("source_excerpt")
                if not excerpt or K.norm_key(excerpt) != K.norm_key(ann.get("quote_original") or ""):
                    errors.append(f"{aid}: matched source_excerpt is not the supplied evidence (whitespace/case excepted)")

    groups = result.get("duplicate_groups") or []
    grouped = set()
    for group in groups:
        members = [str(x) for x in group.get("member_ids") or []]
        canonical = str(group.get("canonical_id"))
        if canonical not in members:
            errors.append(f"{group.get('annotation_group')}: canonical not a member")
        if len(members) < 2:
            errors.append(f"{group.get('annotation_group')}: fewer than two members")
        for member in members:
            if member not in by_id:
                errors.append(f"unknown duplicate member {member}")
                continue
            if member in grouped:
                errors.append(f"{member}: in more than one duplicate group")
            grouped.add(member)
            expected_link = None if member == canonical else canonical
            if by_id[member].get("duplicate_of") != expected_link:
                errors.append(f"{member}: duplicate_of should be {expected_link}")
        # Every edge must have page/type/document evidence.  Near-text groups
        # are allowed only when their >=0.97 edges connect the whole component.
        recs = [by_id[m] for m in members if m in by_id]
        if recs:
            identity_keys = {(r.get("canonical_document_id"), r.get("page"), r.get("type"))
                             for r in recs}
            if len(identity_keys) != 1:
                errors.append(f"{group.get('annotation_group')}: members differ in doc/page/type")
            if any(r.get("page") is None for r in recs):
                errors.append(f"{group.get('annotation_group')}: unlocated annotations must not merge")
            if any(not (r.get("quote") or r.get("note")) for r in recs):
                errors.append(f"{group.get('annotation_group')}: empty annotations must not merge")
            text_keys = {r.get("quote_sha256") if r.get("quote") else K.sha256_text(r.get("note") or "")
                         for r in recs}
            if len(text_keys) != 1:
                basis = set(group.get("basis") or [])
                if "near_text" not in basis:
                    errors.append(f"{group.get('annotation_group')}: text differs without near_text evidence")
                else:
                    adjacency = {r["annotation_id"]: set() for r in recs}
                    for i, left in enumerate(recs):
                        for right in recs[i + 1:]:
                            a = left.get("quote") or left.get("note") or ""
                            b = right.get("quote") or right.get("note") or ""
                            similar = difflib.SequenceMatcher(None, K.norm_key(a), K.norm_key(b)).ratio() >= 0.97
                            if similar:
                                adjacency[left["annotation_id"]].add(right["annotation_id"])
                                adjacency[right["annotation_id"]].add(left["annotation_id"])
                    reached = set()
                    pending = [recs[0]["annotation_id"]]
                    while pending:
                        current = pending.pop()
                        if current in reached:
                            continue
                        reached.add(current)
                        pending.extend(adjacency[current] - reached)
                    if len(reached) != len(recs):
                        errors.append(f"{group.get('annotation_group')}: near_text edges do not connect all members")

    # Index consistency and complete machine-readable empty states.
    if result.get("status") in ("ok", "partial", "empty"):
        for name in ("annotations.normalized.json", "index.json", "tag-map.csv",
                     "dedup.csv", "retrieval.csv", "retrieval.md"):
            if not (out_dir / name).is_file():
                errors.append(f"required artifact missing: {name}")
    index_path = out_dir / "index.json"
    if not index_path.exists():
        errors.append("index.json missing")
        index = {}
    else:
        index = json.loads(index_path.read_text(encoding="utf-8"))
    by_doc = index.get("by_document") or {}
    canon_ids = {a["annotation_id"] for a in annotations if not a.get("duplicate_of")}
    indexed = {aid for ids_ in by_doc.values() for aid in ids_}
    if indexed != canon_ids:
        errors.append(f"by_document does not cover canonical annotations: missing={sorted(canon_ids - indexed)[:6]} "
                      f"extra={sorted(indexed - canon_ids)[:6]}")
    for tag, tag_ids in (index.get("by_tag") or {}).items():
        for aid in tag_ids:
            if aid not in by_id:
                errors.append(f"by_tag[{tag}] references unknown {aid}")
            elif tag not in (by_id[aid].get("tags") or []):
                errors.append(f"by_tag[{tag}] but {aid} lacks the tag")
    for page_key, page_ids in (index.get("by_page") or {}).items():
        for aid in page_ids:
            ann = by_id.get(aid)
            if not ann:
                errors.append(f"by_page references unknown {aid}")
            elif not ann.get("locator", "").startswith(page_key + "/"):
                errors.append(f"by_page key {page_key} does not match {aid} locator")
    for concept in index.get("concepts") or []:
        for aid in concept.get("annotation_ids") or []:
            if aid not in by_id:
                errors.append(f"concept {concept.get('concept_id')} references unknown {aid}")
        concept_tags = set(concept.get("tags") or [])
        relations = concept.get("relation_basis") or []
        if not relations:
            errors.append(f"concept {concept.get('concept_id')} lacks relation evidence")
        for relation in relations:
            pair = relation.get("tags") or []
            if len(pair) != 2 or not set(pair).issubset(concept_tags) or \
                    relation.get("cooccurrence", 0) < 1 or not 0 <= relation.get("jaccard", -1) <= 1:
                errors.append(f"concept {concept.get('concept_id')} has invalid relation_basis")

    # Query coverage and hit validity.
    queries = result.get("queries") or []
    expected_q = []
    case_queries = case.get("queries") or case.get("retrieval_queries") or []
    for i, q in enumerate(case_queries):
        if isinstance(q, dict):
            expected_q.append(str(q.get("query_id") or q.get("id") or f"Q{i + 1:03d}"))
        else:
            expected_q.append(f"Q{i + 1:03d}")
    if expected_q and sorted(expected_q) != sorted(str(q.get("query_id")) for q in queries):
        errors.append("query coverage mismatch")
    actual_qids = [str(q.get("query_id")) for q in queries]
    if len(actual_qids) != len(set(actual_qids)):
        errors.append("duplicate query_id")
    for query in queries:
        hits = query.get("hits") or []
        if query.get("no_match") and hits:
            errors.append(f"{query.get('query_id')}: no_match but hits exist")
        if not query.get("no_match") and not hits:
            errors.append(f"{query.get('query_id')}: no hits but no_match is false")
        if query.get("hit_count") != len(hits):
            errors.append(f"{query.get('query_id')}: hit_count mismatch")
        if query.get("no_match") and not query.get("no_match_reason"):
            errors.append(f"{query.get('query_id')}: no_match reason missing")
        for hit in hits:
            aid = hit.get("annotation_id")
            ann = by_id.get(aid)
            if not ann:
                errors.append(f"{query.get('query_id')}: hit unknown annotation {aid}")
                continue
            if hit.get("locator") != ann.get("locator"):
                errors.append(f"{query.get('query_id')}: hit locator changed for {aid}")
            if hit.get("page") != ann.get("page"):
                errors.append(f"{query.get('query_id')}: hit page changed for {aid}")
            if ann.get("duplicate_of"):
                errors.append(f"{query.get('query_id')}: hit duplicate annotation {aid}")
            if hit.get("quote_original") != ann.get("quote_original") or hit.get("evidence") != ann.get("evidence"):
                errors.append(f"{query.get('query_id')}: hit original evidence changed for {aid}")
            required_tags = set(query.get("required_tags") or [])
            if not required_tags.issubset(set(ann.get("tags") or [])):
                errors.append(f"{query.get('query_id')}: hit {aid} violates AND tag filters")

    counts = result.get("counts") or {}
    expected_counts = {
        "annotations": len(annotations),
        "duplicate_groups": len(groups),
        "duplicate_annotations": sum(len(g["member_ids"]) - 1 for g in groups),
        "queries": len(queries),
        "no_match": sum(1 for q in queries if q.get("no_match")),
        "page_missing": sum(1 for a in annotations if a.get("page") is None),
        "document_conflicts": len(result.get("document_conflicts") or []),
    }
    for key, value in expected_counts.items():
        if counts.get(key) != value:
            errors.append(f"counts.{key}={counts.get(key)} != {value}")
    if result.get("status") == "ok" and expected_counts["page_missing"]:
        errors.append("status ok but page anchors are missing")
    if result.get("status") == "empty" and annotations:
        errors.append("status empty but annotations are present")
    if result.get("status") == "empty" and expected:
        errors.append("status empty despite supplied annotations")
    if result.get("status") == "ok" and result.get("document_conflicts"):
        errors.append("status ok but repeated document_id conflicts are present")
    if result.get("status") == "ok" and any(
            "quote_not_found" in (a.get("flags") or []) or "page_quote_mismatch" in (a.get("flags") or [])
            for a in annotations):
        errors.append("status ok but quote evidence issues are present")

    report = {"ok": not errors, "errors": errors, "warnings": warnings,
              "checked": {"annotations": len(annotations), "duplicate_groups": len(groups),
                          "queries": len(queries), "index_tags": len(index.get("by_tag") or {})}}
    if errors:
        result["validation"] = {"ok": False, "errors": errors}
        K.write_json(result_path, result)
    if args.report:
        K.write_json(Path(args.report), report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
