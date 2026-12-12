#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for source-linked QA."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import skillkit as K  # noqa: E402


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
    if result.get("challenge_id") != "challenge-80dd5ddc":
        errors.append("challenge_id mismatch")
    if K.get_contract(case) is not None and result.get("output_contract") != K.get_contract(case):
        errors.append("output_contract not preserved verbatim")

    index_path = out_dir / "index.json"
    if not index_path.exists():
        errors.append("index.json missing")
        index = {"documents": []}
    else:
        index = json.loads(index_path.read_text(encoding="utf-8"))
    docs = {d.get("document_id"): d for d in index.get("documents") or []}
    if not docs and result.get("status") not in ("empty", "error"):
        errors.append("index has no documents")

    blocks_by_locator = {}
    for doc_id, doc in docs.items():
        text = doc.get("text") or ""
        if doc.get("sha256") and K.sha256_text(text) != doc.get("sha256"):
            errors.append(f"{doc_id}: index text hash mismatch")
        path = doc.get("path")
        if path:
            source = input_dir / path
            if source.exists():
                info = K.extract_text(source)
                if K.sha256_text(info.get("text") or "") != doc.get("sha256"):
                    errors.append(f"{doc_id}: index text differs from the source file")
            else:
                warnings.append(f"{doc_id}: source path no longer present ({path})")
        for block in K.segment_document(text, doc_id, doc.get("title") or ""):
            blocks_by_locator[block["locator"]] = block
        doc["_blocks"] = sum(1 for b in blocks_by_locator if b.startswith(doc_id + "#"))
        if doc.get("blocks") and doc["_blocks"] != doc["blocks"]:
            errors.append(f"{doc_id}: block count {doc.get('blocks')} != {doc['_blocks']}")

    questions = result.get("questions") or result.get("answers") or []
    q_ids = [str(q.get("question_id")) for q in questions]
    if len(q_ids) != len(set(q_ids)):
        errors.append("duplicate question_id")

    case_questions = []
    for key in ("questions", "queries", "qa", "asks", "tasks"):
        if isinstance(case.get(key), list):
            case_questions = case[key]
            break
    expected_q = []
    for i, q in enumerate(case_questions):
        if isinstance(q, dict):
            expected_q.append(str(q.get("question_id") or q.get("id") or f"Q{i + 1:03d}"))
        else:
            expected_q.append(f"Q{i + 1:03d}")
    if expected_q and sorted(expected_q) != sorted(q_ids):
        errors.append(f"question coverage mismatch: expected={expected_q} got={q_ids}")

    all_evidence = {}
    for answer in questions:
        qid = answer.get("question_id")
        sentences = answer.get("answer_sentences") or []
        if answer.get("not_in_library"):
            if sentences:
                errors.append(f"{qid}: not_in_library but answer sentences exist")
            if not answer.get("missing_statement"):
                errors.append(f"{qid}: not_in_library without a missing_statement")
            if answer.get("confidence") not in (0, 0.0):
                errors.append(f"{qid}: not_in_library confidence must be 0")
            continue
        if not sentences:
            errors.append(f"{qid}: answered but has no answer sentence")
            continue
        for sentence in sentences:
            source_id = str(sentence.get("source_id") or "")
            locator = str(sentence.get("locator") or "")
            quote = str(sentence.get("quote") or "")
            text = str(sentence.get("text") or "")
            if source_id not in docs:
                errors.append(f"{qid}: unknown source_id {source_id}")
                continue
            if not locator.startswith(source_id + "#"):
                errors.append(f"{qid}: locator {locator} is outside {source_id}")
            block = blocks_by_locator.get(locator)
            if not block:
                errors.append(f"{qid}: locator does not resolve: {locator}")
                continue
            if not quote:
                errors.append(f"{qid}: empty quote at {locator}")
            elif K.norm_ws(quote) not in K.norm_ws(block["text"]):
                errors.append(f"{qid}: quote is not verbatim at {locator}")
            if not text:
                errors.append(f"{qid}: empty answer sentence")
            if sentence.get("support") not in ("direct", "partial"):
                errors.append(f"{qid}: invalid support value")
            conf = sentence.get("confidence")
            if not isinstance(conf, (int, float)) or not 0 <= conf <= 1:
                errors.append(f"{qid}: confidence out of range")
            eid = str(sentence.get("evidence_id") or "")
            if not eid:
                errors.append(f"{qid}: evidence_id missing")
            elif eid in all_evidence:
                errors.append(f"{qid}: duplicate evidence_id {eid}")
            all_evidence[eid] = sentence

    for conflict in result.get("evidence_conflicts") or []:
        for eid in conflict.get("evidence_ids") or []:
            if eid not in all_evidence:
                errors.append(f"{conflict.get('conflict_id')}: unknown evidence {eid}")
        if conflict.get("resolution") not in ("unresolved", "resolved"):
            errors.append(f"{conflict.get('conflict_id')}: invalid resolution")
        if len(conflict.get("source_ids") or []) < 2:
            errors.append(f"{conflict.get('conflict_id')}: conflict needs two sources")

    # evidence.csv must mirror the answer sentences.
    ev_path = out_dir / "evidence.csv"
    if ev_path.exists():
        import csv
        with open(ev_path, encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        if len(rows) != len(all_evidence):
            errors.append(f"evidence.csv rows {len(rows)} != evidence sentences {len(all_evidence)}")
        for row in rows:
            eid = row.get("evidence_id")
            if eid not in all_evidence:
                errors.append(f"evidence.csv unknown evidence_id {eid}")
            elif row.get("locator") != all_evidence[eid].get("locator"):
                errors.append(f"evidence.csv locator mismatch for {eid}")
    elif result.get("status") not in ("empty", "error"):
        errors.append("evidence.csv missing")

    counts = result.get("counts") or {}
    expected = {
        "questions": len(questions),
        "answered": sum(1 for q in questions if not q.get("not_in_library")),
        "not_in_library": sum(1 for q in questions if q.get("not_in_library")),
        "conflicting": sum(1 for q in questions if q.get("evidence_conflicts")),
        "documents": len(docs),
    }
    for key, value in expected.items():
        if counts.get(key) != value:
            errors.append(f"counts.{key}={counts.get(key)} != {value}")
    if result.get("status") == "ok" and expected["not_in_library"]:
        errors.append("status ok but not_in_library answers exist")
    if result.get("status") == "ok" and expected["conflicting"]:
        errors.append("status ok but evidence conflicts exist")

    report = {"ok": not errors, "errors": errors, "warnings": warnings,
              "checked": {"questions": len(questions), "documents": len(docs),
                          "evidence_sentences": len(all_evidence),
                          "conflicts": len(result.get("evidence_conflicts") or [])}}
    if errors:
        result["validation"] = {"ok": False, "errors": errors}
        K.write_json(result_path, result)
    if args.report:
        K.write_json(Path(args.report), report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
