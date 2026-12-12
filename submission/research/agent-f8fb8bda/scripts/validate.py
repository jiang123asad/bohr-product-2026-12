#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for deep research synthesis."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import skillkit as K  # noqa: E402


def paper_texts(case, input_dir):
    texts = {}
    for i, rec in enumerate(K.as_records(case, ("papers", "evidence", "records",
                                                "studies", "documents", "corpus"))):
        pid = str(K.first_value(rec, ("paper_id", "id", "study_id", "doi")) or f"P{i + 1:03d}")
        text = K.first_value(rec, ("text", "abstract", "summary", "content")) or ""
        path = K.first_value(rec, ("path", "file", "full_text", "source_path"))
        if path:
            candidate = Path(str(path))
            if not candidate.is_absolute():
                candidate = input_dir / str(path).replace("\\", "/")
            if candidate.exists():
                info = K.extract_text(candidate)
                text = info.get("text") or text
        texts[pid] = text
    return texts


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
        errors.append("case.json missing")
        case = {}
    else:
        case, err = K.load_case(case_path)
        if err:
            errors.append(err)
            case = {}
    input_dir = case_path.parent

    if result.get("status") not in ("ok", "partial", "empty", "error"):
        errors.append(f"invalid status: {result.get('status')}")
    if str(result.get("case_id")) != str(K.get_case_id(case)):
        errors.append("case_id mismatch")
    if result.get("challenge_id") != "agent-f8fb8bda":
        errors.append("challenge_id mismatch")
    if K.get_contract(case) is not None and result.get("output_contract") != K.get_contract(case):
        errors.append("output_contract not preserved verbatim")

    papers = result.get("papers") or []
    pids = [p.get("paper_id") for p in papers]
    if len(pids) != len(set(pids)):
        errors.append("duplicate paper_id")
    texts = paper_texts(case, input_dir)
    blocks = {pid: K.segment_document(text, pid, pid) for pid, text in texts.items() if text}
    locators = {pid: {b["locator"]: b for b in bl} for pid, bl in blocks.items()}

    input_dois = {str(K.first_value(r, ("doi", "DOI"))).lower()
                  for r in K.as_records(case, ("papers", "evidence", "records", "studies",
                                               "documents", "corpus"))
                  if K.first_value(r, ("doi", "DOI"))}
    for paper in papers:
        doi = paper.get("doi")
        if doi and str(doi).lower() not in input_dois:
            errors.append(f"{paper.get('paper_id')}: DOI not present in input")

    sq_ids = [s.get("sub_question_id") for s in result.get("sub_questions") or []]
    if len(sq_ids) != len(set(sq_ids)):
        errors.append("duplicate sub_question_id")
    if not sq_ids:
        errors.append("no sub-questions produced")

    evidence = result.get("evidence_items") or []
    eids = [e.get("evidence_id") for e in evidence]
    if len(eids) != len(set(eids)):
        errors.append("duplicate evidence_id")
    verified = 0
    for ev in evidence:
        eid = ev.get("evidence_id")
        pid = ev.get("paper_id")
        if pid not in pids:
            errors.append(f"{eid}: unknown paper {pid}")
            continue
        if ev.get("sub_question_id") and ev["sub_question_id"] not in sq_ids:
            errors.append(f"{eid}: unknown sub_question {ev['sub_question_id']}")
        if not ev.get("verified"):
            continue
        verified += 1
        quote = K.norm_ws(ev.get("quote") or "")
        loc = ev.get("locator")
        block = locators.get(pid, {}).get(loc)
        text = K.norm_ws(texts.get(pid, ""))
        if not quote:
            errors.append(f"{eid}: verified evidence has no quote")
        elif quote not in text:
            errors.append(f"{eid}: quote is not verbatim in the paper text")
        if not block:
            errors.append(f"{eid}: locator does not resolve ({loc})")
        elif quote and quote not in K.norm_ws(block["text"]):
            errors.append(f"{eid}: quote is not in the cited block")
        if ev.get("direction") not in ("increase", "decrease", "no_effect", "mixed", "unclear"):
            errors.append(f"{eid}: invalid direction")
    if verified == 0 and result.get("status") not in ("empty", "error"):
        errors.append("no verified evidence")
    if result.get("counts", {}).get("verified_evidence") != verified:
        errors.append("counts.verified_evidence mismatch")

    claims = result.get("claims") or []
    covered_sq = set()
    for claim in claims:
        cid = claim.get("claim_id")
        if claim.get("type") not in ("finding", "inference", "gap", "contradiction"):
            errors.append(f"{cid}: invalid claim type")
        if claim.get("sub_question_id") not in sq_ids:
            errors.append(f"{cid}: unknown sub_question")
        covered_sq.add(claim.get("sub_question_id"))
        conf = claim.get("confidence")
        if not isinstance(conf, (int, float)) or not 0 <= conf <= 1:
            errors.append(f"{cid}: confidence out of range")
        if not claim.get("confidence_basis"):
            errors.append(f"{cid}: no confidence_basis")
        if not isinstance(claim.get("evidence_ids"), list):
            errors.append(f"{cid}: evidence_ids is not a list")
            continue
        for eid in claim.get("evidence_ids") or []:
            if eid not in eids:
                errors.append(f"{cid}: unknown evidence {eid}")
        if claim.get("type") == "gap" and claim.get("evidence_ids"):
            errors.append(f"{cid}: gap claim must not cite evidence")
        if claim.get("type") in ("finding", "inference") and not claim.get("evidence_ids"):
            errors.append(f"{cid}: {claim.get('type')} claim has no evidence")
        for ev in claim.get("evidence") or []:
            if ev.get("evidence_id") not in eids:
                errors.append(f"{cid}: nested evidence id unknown")
    missing_sq = [sid for sid in sq_ids if sid not in covered_sq]
    if missing_sq:
        errors.append(f"sub-questions without a claim: {missing_sq}")

    for ct in result.get("contradictions") or []:
        for eid in ct.get("evidence_ids") or []:
            if eid not in eids:
                errors.append(f"{ct.get('contradiction_id')}: unknown evidence {eid}")
        dirs = ct.get("directions") or []
        if len(dirs) != 2 or {dirs[0], dirs[1]} not in ({"increase", "decrease"},
                                                        {"increase", "no_effect"},
                                                        {"decrease", "no_effect"}):
            errors.append(f"{ct.get('contradiction_id')}: directions are not opposite")
        if ct.get("resolution") not in ("unresolved", "resolved"):
            errors.append(f"{ct.get('contradiction_id')}: invalid resolution")

    # Coverage must match evidence counts.
    for row in result.get("coverage") or []:
        sq = row.get("sub_question_id")
        items = [e for e in evidence if e.get("sub_question_id") == sq and e.get("verified")]
        if row.get("evidence_items") != len(items):
            errors.append(f"coverage {sq}: evidence_items mismatch")
        if row.get("papers") != len({e["paper_id"] for e in items}):
            errors.append(f"coverage {sq}: paper count mismatch")
        if row.get("status") == "gap" and items:
            errors.append(f"coverage {sq}: gap but evidence exists")

    counts = result.get("counts") or {}
    expected = {
        "papers": len(papers),
        "sub_questions": len(sq_ids),
        "evidence_items": len(evidence),
        "claims": len(claims),
        "gaps": sum(1 for row in result.get("coverage") or [] if row.get("status") == "gap"),
        "contradictions": len(result.get("contradictions") or []),
    }
    for key, value in expected.items():
        if counts.get(key) != value:
            errors.append(f"counts.{key}={counts.get(key)} != {value}")
    if result.get("status") == "ok" and expected["gaps"]:
        errors.append("status ok but corpus gaps exist")
    if result.get("status") == "empty" and papers:
        errors.append("status empty but papers exist")

    report = {"ok": not errors, "errors": errors, "warnings": warnings,
              "checked": {"papers": len(papers), "evidence": len(evidence),
                          "verified": verified, "claims": len(claims),
                          "sub_questions": len(sq_ids)}}
    if errors:
        result["validation"] = {"ok": False, "errors": errors}
        K.write_json(result_path, result)
    if args.report:
        K.write_json(Path(args.report), report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
