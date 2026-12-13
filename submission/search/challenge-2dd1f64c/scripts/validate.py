#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the literature screening result.

Run after ``screen.py``.  It re-reads the original case and the produced
``result.json`` and checks the invariants that a reviewer would check by hand:
record coverage, rank permutation, label vocabulary, evidence verbatim-ness,
metadata provenance, contract echo and count consistency.

Exit code 0 = no errors (warnings allowed); 1 = at least one error.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import screen  # noqa: E402


def load(path: Path):
    return json.loads(screen.read_text(path))


def norm_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Validate a screening result against its case.")
    parser.add_argument("--input", default="/input/case.json")
    parser.add_argument("--result", default="/app/output/result.json")
    parser.add_argument("--report", default="")
    args = parser.parse_args(argv)

    case_path = Path(args.input)
    result_path = Path(args.result)
    errors, warnings = [], []

    if not result_path.exists():
        print(json.dumps({"ok": False, "errors": ["result.json missing"], "warnings": []}, ensure_ascii=False))
        return 1
    result = load(result_path)
    if not case_path.exists():
        errors.append("case.json missing; cannot verify coverage")
        case = {}
    else:
        case = load(case_path)

    # 1. Status and case id
    if result.get("status") not in ("ok", "partial", "empty", "error"):
        errors.append(f"invalid status: {result.get('status')}")
    expected_case_id = screen.Context(case).case_id
    if str(result.get("case_id")) != str(expected_case_id):
        errors.append(f"case_id mismatch: result={result.get('case_id')} case={expected_case_id}")

    rows = result.get("candidates") or []
    if not isinstance(rows, list):
        errors.append("candidates is not a list")
        rows = []

    # 2. Coverage: every input candidate appears exactly once
    records = [screen.normalize_record(raw, i) for i, raw in enumerate(screen.extract_candidates(case))]
    input_ids = [r["id"] for r in records]
    # Input ids may have been de-duplicated with #2 suffixes by screen.py.
    seen = {}
    expected_ids = []
    seen_records = {}
    for rec in records:
        rid = rec["id"]
        if rid in seen:
            seen[rid] += 1
            rid = f"{rid}#{seen[rid]}"
        else:
            seen[rid] = 0
        expected_ids.append(rid)
        seen_records[rid] = rec
    out_ids = [str(r.get("id")) for r in rows]
    if sorted(expected_ids) != sorted(out_ids):
        missing = sorted(set(expected_ids) - set(out_ids))
        extra = sorted(set(out_ids) - set(expected_ids))
        errors.append(f"coverage mismatch: missing={missing[:10]} extra={extra[:10]}")

    # 3. Rank permutation
    ranks = [r.get("rank") for r in rows]
    if sorted(ranks) != list(range(1, len(rows) + 1)):
        errors.append("rank is not a permutation of 1..N")

    # 4. Vocabulary and score range
    for row in rows:
        rid = row.get("id")
        if row.get("label") not in screen.LABELS:
            errors.append(f"{rid}: invalid label {row.get('label')}")
        if row.get("relevance") not in screen.RELEVANCE:
            errors.append(f"{rid}: invalid relevance {row.get('relevance')}")
        if row.get("label") == "keep" and float(row.get("confidence", 0.0)) < 0.60:
            errors.append(f"{rid}: keep requires confidence >= 0.60")
        score = row.get("score")
        if not isinstance(score, (int, float)) or not 0 <= score <= 100:
            errors.append(f"{rid}: score out of range {score}")
        if row.get("duplicate_of") and row["duplicate_of"] not in out_ids:
            errors.append(f"{rid}: duplicate_of points to unknown id {row['duplicate_of']}")

    # 5. Evidence must be verbatim (warning if paraphrased).  A transferred
    # quote may come from another version, but only with an explicit source_id.
    for row in rows:
        source = seen_records.get(str(row.get("id")))
        for ev in row.get("evidence") or []:
            evidence_source = source
            source_id = ev.get("source_id")
            if source_id:
                evidence_source = seen_records.get(str(source_id))
                if evidence_source is None:
                    errors.append(f"{row.get('id')}: evidence source_id is unknown: {source_id}")
                    continue
            haystack = norm_text(
                f"{evidence_source['title']} {evidence_source['abstract']}" if evidence_source
                else f"{row.get('title','')}"
            )
            quote = norm_text(ev.get("quote"))
            if not quote:
                continue
            if len(quote) < 8:
                warnings.append(f"{row.get('id')}: evidence quote is very short")
            elif quote not in haystack:
                warnings.append(f"{row.get('id')}: evidence quote not found verbatim in title/abstract")

    # 6. Metadata provenance: no DOI that was not in the input
    input_dois = {r["doi"] for r in records if r["doi"]}
    for row in rows:
        doi = row.get("doi")
        if doi and doi not in input_dois:
            errors.append(f"{row.get('id')}: DOI not present in input: {doi}")

    # 7. Output contract echo
    contract = case.get("output_contract") if isinstance(case, dict) else None
    if contract is not None and result.get("output_contract") != contract:
        errors.append("output_contract was not preserved verbatim")

    # 8. Counts
    counts = result.get("counts") or {}
    if counts.get("input_records") != len(rows):
        errors.append("counts.input_records != number of candidates")
    for label in ("keep", "maybe", "exclude"):
        actual = sum(1 for r in rows if r.get("label") == label)
        if counts.get(label) != actual:
            errors.append(f"counts.{label}={counts.get(label)} but rows={actual}")
    if counts.get("unique_works") is not None and counts["unique_works"] > len(rows):
        errors.append("unique_works > input records")

    # 9. Tie groups disclosed
    groups = {}
    for row in rows:
        groups.setdefault((row.get("label"), row.get("score")), []).append(row)
    for (label, score), members in groups.items():
        if len(members) > 1 and not all(m.get("tie_group") for m in members):
            errors.append(f"tie group not disclosed for label={label} score={score}")
        if len(members) > 1 and len({m.get("tie_group") for m in members}) != 1:
            errors.append(f"tie group id is inconsistent for label={label} score={score}")

    report = {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "checked": {
            "case_id": result.get("case_id"),
            "records": len(rows),
            "status": result.get("status"),
            "contract_present": contract is not None,
        },
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.report:
        screen.dump_json(report, Path(args.report))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
