#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the federated-search result.

Re-reads the input case and the produced ``result.json`` and checks the
invariants a reviewer would check: id coverage, count consistency, source
status completeness, provenance traceability, contract echo, artifact hashes.

Exit code 0 = no errors (warnings allowed); 1 = at least one structural error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run  # noqa: E402


def load(path: Path):
    return json.loads(run.read_text(path))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Validate a federated-search result.")
    parser.add_argument("--input", default="/input/case.json")
    parser.add_argument("--result", default="/app/output/result.json")
    parser.add_argument("--report", default="")
    args = parser.parse_args(argv)

    case_path, result_path = Path(args.input), Path(args.result)
    errors, warnings = [], []

    if not result_path.exists():
        print(json.dumps({"ok": False, "errors": ["result.json missing"], "warnings": []}))
        return 1
    result = load(result_path)
    case = load(case_path) if case_path.exists() else {}

    if result.get("status") not in ("ok", "partial", "empty", "error"):
        errors.append(f"invalid status: {result.get('status')}")

    case_id = "unknown-case"
    if isinstance(case, dict):
        case_id = run.norm_space(run.pick(case, ("case_id", "caseId", "id", "name"))[0]) or "unknown-case"
    if str(result.get("case_id")) != case_id:
        errors.append(f"case_id mismatch: result={result.get('case_id')} case={case_id}")

    # Recompute the input records with the same deterministic adapter.
    blocks = [run.normalize_block(b) for b in run.extract_blocks(case)] if isinstance(case, dict) else []
    records = []
    for block in blocks:
        for raw in block["records"]:
            records.append(run.normalize_record(raw, block["source_db"], block, len(records)))
    run.unique_ids(records)
    input_ids = {r["id"] for r in records}

    works = result.get("merged_records") or []
    if not isinstance(works, list):
        errors.append("merged_records is not a list")
        works = []

    work_ids = set()
    seen = []
    for work in works:
        wid = work.get("work_id")
        if wid in work_ids:
            errors.append(f"duplicate work_id {wid}")
        work_ids.add(wid)
        ids = work.get("record_ids") or []
        seen.extend(ids)
        if not ids:
            errors.append(f"{wid}: no record_ids")
        if not work.get("field_provenance"):
            errors.append(f"{wid}: missing field_provenance")
        for field, entries in (work.get("field_provenance") or {}).items():
            for entry in entries:
                if entry.get("record_id") not in ids:
                    errors.append(f"{wid}: provenance record {entry.get('record_id')} not a member")
                if not entry.get("source_db") or not entry.get("source_field"):
                    errors.append(f"{wid}/{field}: provenance entry lacks source_db/source_field")
                if not entry.get("request") and not entry.get("query"):
                    warnings.append(f"{wid}/{field}: provenance lacks request and query")

    if len(seen) != len(set(seen)):
        errors.append("a record id appears in more than one merged work")
    missing = sorted(input_ids - set(seen))
    extra = sorted(set(seen) - input_ids)
    if missing:
        errors.append(f"input records not covered: {missing[:10]}")
    if extra:
        errors.append(f"unknown record ids in output: {extra[:10]}")

    # Source status must account for every input block, including failures.
    input_sources = [b["source_db"] for b in blocks]
    status_rows = result.get("source_status") or []
    reported = [s.get("source_db") for s in status_rows]
    for name in input_sources:
        if name not in reported:
            errors.append(f"source {name} has no status row")
    for block in blocks:
        if block["status"] not in ("ok", "partial", "empty"):
            row = next((s for s in status_rows if s["source_db"] == block["source_db"]), None)
            if row and row.get("status") == "ok":
                errors.append(f"failed source {block['source_db']} reported as ok")
    if result.get("status") == "ok" and any(b["status"] not in ("ok", "empty") for b in blocks):
        errors.append("overall status ok although a source failed")

    # Counts
    counts = result.get("counts") or {}
    if counts.get("input_records") != len(records):
        errors.append(f"counts.input_records={counts.get('input_records')} but input has {len(records)}")
    if counts.get("unique_works") != len(works):
        errors.append(f"counts.unique_works={counts.get('unique_works')} but merged_records has {len(works)}")
    if counts.get("duplicate_records_merged") not in (None, len(records) - len(works)):
        errors.append("counts.duplicate_records_merged mismatch")
    if counts.get("sources_total") not in (None, len(blocks)):
        errors.append("counts.sources_total mismatch")

    # DOI traceability: no invented DOI, every selected DOI appears in raw provenance
    raw_dois = set()
    for rec in records:
        for entry in rec["provenance"].get("doi", []):
            raw_dois.add(entry["normalized_value"])
    for work in works:
        doi = work.get("doi")
        if doi and doi not in raw_dois:
            errors.append(f"{work.get('work_id')}: DOI not present in input provenance: {doi}")

    # Provenance source_field must exist on the member record
    by_id = {r["id"]: r for r in records}
    for work in works:
        for field, entries in (work.get("field_provenance") or {}).items():
            for entry in entries:
                rec = by_id.get(entry.get("record_id"))
                if rec is None:
                    continue
                key = entry.get("source_field", "")
                base = key.split(".")[-1]
                if not any(e.get("source_field") == key for e in rec["provenance"].get(field, [])):
                    errors.append(f"{work.get('work_id')}/{field}: source_field {key} not found on {rec['id']}")

    # Coverage matrix consistency
    cov = result.get("coverage_matrix") or {}
    cov_sources = cov.get("sources") or []
    if len(cov_sources) != len(status_rows):
        warnings.append("coverage_matrix source count differs from source_status")
    for row in cov_sources:
        total = row.get("records_returned", 0)
        for field in run.FIELDS:
            present = (row.get("fields_present") or {}).get(field, 0)
            if present > total:
                errors.append(f"coverage {row.get('source_db')}/{field}: present > returned")

    # Contract verbatim
    contract = case.get("output_contract") if isinstance(case, dict) else None
    if contract is not None and result.get("output_contract") != contract:
        errors.append("output_contract was not preserved verbatim")

    # Sources and artifacts: hashes must match the files on disk
    for src in result.get("sources") or []:
        path = Path(src.get("path", ""))
        if path.exists():
            if src.get("sha256") and run.file_sha256(path) != src["sha256"]:
                errors.append(f"source hash mismatch: {path}")
        elif src.get("status") != "missing":
            warnings.append(f"source file not available at validation time: {path}")
    for art in result.get("artifacts") or []:
        path = Path(art.get("path", ""))
        if not path.exists():
            errors.append(f"artifact missing: {path}")
        elif run.file_sha256(path) != art.get("sha256"):
            errors.append(f"artifact hash mismatch: {path}")

    # Empty / error honesty
    if not records and result.get("status") == "ok":
        errors.append("status ok with zero input records")

    report = {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "checked": {
            "case_id": result.get("case_id"),
            "input_records": len(records),
            "merged_works": len(works),
            "sources": len(blocks),
            "status": result.get("status"),
            "contract_present": contract is not None,
        },
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.report:
        run.dump_json(report, Path(args.report))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
