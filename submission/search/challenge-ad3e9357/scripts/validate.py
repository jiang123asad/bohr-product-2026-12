#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the patent/technical-literature result.

Re-reads the input records, checks family coverage, canonical members,
priority dates, claim counts, relevance arithmetic and evidence, legal-status
caveats, source failures, contract equality and artifact hashes.

Exit 0 = no errors (warnings allowed); 1 = at least one structural error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description="Validate a patent search result.")
    parser.add_argument("--input", default="/input/case.json")
    parser.add_argument("--result", default="/app/output/result.json")
    parser.add_argument("--report", default="")
    args = parser.parse_args(argv)

    case_path, result_path = Path(args.input), Path(args.result)
    errors, warnings = [], []
    if not result_path.exists():
        print(json.dumps({"ok": False, "errors": ["result.json missing"], "warnings": []}))
        return 1
    result = json.loads(run.read_text(result_path))
    case = json.loads(run.read_text(case_path)) if case_path.exists() else {}

    if result.get("status") not in ("ok", "partial", "empty", "error"):
        errors.append(f"invalid status: {result.get('status')}")
    case_id = "unknown-case"
    if isinstance(case, dict):
        case_id = run.norm_space(run.pick(case, ("case_id", "caseId", "id", "name"))[0]) or "unknown-case"
    if str(result.get("case_id")) != case_id:
        errors.append(f"case_id mismatch: result={result.get('case_id')} case={case_id}")

    raw_records = run.extract_records(case)
    records = [run.normalize_record(raw, i) for i, raw in enumerate(raw_records)]
    input_keys = {r["publication_number"] or r["record_key"] for r in records}
    families = result.get("families") or []

    seen_pubs = {}
    total_members = 0
    for family in families:
        fid = family.get("family_id")
        members = family.get("members") or []
        total_members += len(members)
        member_keys = [m.get("publication_number") or m.get("record_key") for m in members]
        if len(member_keys) != len(set(member_keys)):
            errors.append(f"{fid}: duplicate member publication number or record key")
        for member in members:
            key = member.get("publication_number") or member.get("record_key")
            if not key:
                errors.append(f"{fid}: member without publication number or record key")
            elif key not in input_keys:
                errors.append(f"{fid}: invented publication number or record key {key}")
            if key in seen_pubs:
                errors.append(f"{key} appears in {seen_pubs[key]} and {fid}")
            seen_pubs[key] = fid
        if family.get("member_count") != len(members):
            errors.append(f"{fid}: member_count mismatch")
        canonical_key = family.get("canonical_publication_number") or family.get("canonical_record_key")
        if canonical_key not in member_keys:
            errors.append(f"{fid}: canonical member not in family")

        member_dates = sorted({m.get("priority_date") for m in members if m.get("priority_date")}, key=run.date_key)
        if family.get("priority_date") != (member_dates[0] if member_dates else None):
            errors.append(f"{fid}: priority_date is not the earliest member priority")
        if family.get("priority_dates") != member_dates:
            errors.append(f"{fid}: priority_dates mismatch")

        claims = family.get("claims") or []
        numbers = [c.get("number") for c in claims]
        if len(numbers) != len(set(numbers)):
            errors.append(f"{fid}: duplicate claim numbers")
        if family.get("claim_count") != len(claims):
            errors.append(f"{fid}: claim_count mismatch")
        if family.get("independent_claim_count") != sum(1 for c in claims if c.get("independent")):
            errors.append(f"{fid}: independent claim count mismatch")
        if family.get("dependent_claim_count") != sum(1 for c in claims if not c.get("independent")):
            errors.append(f"{fid}: dependent claim count mismatch")

        legal = family.get("legal_status") or {}
        if legal.get("label") not in run.STATUS_LABELS:
            errors.append(f"{fid}: invalid legal status label")
        if not legal.get("caveat"):
            errors.append(f"{fid}: missing legal status caveat")
        if legal.get("label") in ("granted", "pending", "expired", "lapsed", "revoked", "abandoned", "published") and legal.get("confidence") not in ("reported", "reported_unmapped"):
            warnings.append(f"{fid}: reported-looking status has confidence {legal.get('confidence')}")

        rel = family.get("technical_relevance") or {}
        if rel.get("score") is not None and not 0 <= rel["score"] <= 1:
            errors.append(f"{fid}: relevance score out of range")
        if rel.get("level") not in run.RELEVANCE_LEVELS:
            errors.append(f"{fid}: invalid relevance level")
        # Recompute lexical relevance and compare.
        title = family.get("title") or ""
        abstract = family.get("abstract") or ""
        claim_text = "\n".join(c.get("text", "") for c in claims)
        independent_text = "\n".join(c.get("text", "") for c in claims if c.get("independent"))
        features = result.get("query_features") or []
        total, matched = 0.0, []
        for feature in features:
            weight = 0.0
            if run.term_present(feature, title):
                weight = max(weight, 1.0)
            if run.term_present(feature, abstract):
                weight = max(weight, 0.7)
            if run.term_present(feature, claim_text):
                weight = max(weight, 0.9)
            if weight > 0:
                total += weight
                matched.append(feature)
        expected_score = round(total / len(features), 4) if features else None
        if expected_score != rel.get("score"):
            errors.append(f"{fid}: relevance score {rel.get('score')} != recomputed {expected_score}")
        for item in rel.get("matched") or []:
            if item.get("feature") not in matched:
                errors.append(f"{fid}: relevance feature '{item.get('feature')}' not found in family text")
        claim_expected = round(sum(1 for f in features if run.term_present(f, independent_text)) / len(features), 4) if features else None
        if claim_expected != rel.get("claim_score"):
            errors.append(f"{fid}: claim relevance score {rel.get('claim_score')} != recomputed {claim_expected}")

        full_text = title + "\n" + abstract + "\n" + claim_text
        for ev in rel.get("evidence") or []:
            quote = ev.get("quote", "")
            if quote.endswith("..."):
                present = quote[:-3].strip() in full_text
            else:
                present = quote in full_text if quote else False
            if quote and not present:
                errors.append(f"{fid}: relevance quote not verbatim in family text")

    if total_members != len(records):
        errors.append(f"member total {total_members} != input records {len(records)}")
    if len(families) != result.get("counts", {}).get("families"):
        errors.append("counts.families mismatch")
    if len(records) != result.get("counts", {}).get("records"):
        errors.append("counts.records mismatch")
    if result.get("not_legal_advice") is not True:
        errors.append("not_legal_advice must be true")

    for rel in result.get("independent_relations") or []:
        if rel.get("relation") not in ("independent", "possible_same_invention", "needs_review"):
            errors.append(f"invalid family relation: {rel.get('relation')}")
        if rel.get("family_a") == rel.get("family_b"):
            errors.append("family relation compares a family with itself")

    failed = {s.get("source") for s in (result.get("search_summary") or {}).get("failed_sources", [])}
    for source in (result.get("search_summary") or {}).get("sources", []):
        status = str(source.get("status", "")).lower()
        if status in run.FAILURE_STATUSES or any(w in status for w in ("fail", "timeout", "denied", "error")):
            if source.get("source") not in failed:
                warnings.append(f"failed source not listed in failed_sources: {source.get('source')}")

    contract = case.get("output_contract") if isinstance(case, dict) else None
    if contract is not None and result.get("output_contract") != contract:
        errors.append("output_contract was not preserved verbatim")

    for src in result.get("sources") or []:
        path = Path(src.get("path", ""))
        if path.exists():
            if src.get("sha256") and run.file_sha256(path) != src["sha256"]:
                errors.append(f"source hash mismatch: {path}")
        elif src.get("status") != "missing":
            warnings.append(f"source unavailable at validation time: {path}")
    for art in result.get("artifacts") or []:
        path = Path(art.get("path", ""))
        if not path.exists():
            errors.append(f"artifact missing: {path}")
        elif run.file_sha256(path) != art.get("sha256"):
            errors.append(f"artifact hash mismatch: {path}")

    if not families and result.get("status") == "ok":
        errors.append("status ok with zero families")

    report = {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "checked": {
            "case_id": result.get("case_id"),
            "records": len(records),
            "families": len(families),
            "members": total_members,
            "status": result.get("status"),
            "contract_present": contract is not None,
            "not_legal_advice": result.get("not_legal_advice"),
        },
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.report:
        run.dump_json(report, Path(args.report))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
