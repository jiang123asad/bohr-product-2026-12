#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the latest-literature tracking result.

Re-reads the case, rebuilds the snapshot record ids, and checks: coverage of
every input record exactly once, change counts, change-type vocabulary,
absence-vs-retraction, alert references and budgets, window presence, contract
echo, and source/artifact hashes.

Exit 0 = no errors (warnings allowed); 1 = at least one structural error.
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
    parser = argparse.ArgumentParser(description="Validate a literature-tracking result.")
    parser.add_argument("--input", default="/input/case.json")
    parser.add_argument("--result", default="/app/output/result.json")
    parser.add_argument("--report", default="")
    args = parser.parse_args(argv)

    case_path, result_path = Path(args.input), Path(args.result)
    if case_path.is_dir():
        case_path = (case_path / "case.json") if (case_path / "case.json").exists() else (case_path / "input.json")
    errors, warnings = [], []
    if not result_path.exists():
        print(json.dumps({"ok": False, "errors": ["result.json missing"], "warnings": []}))
        return 1
    result = load(result_path)
    case = load(case_path) if case_path.exists() else {}

    if result.get("status") not in ("ok", "partial", "empty", "error"):
        errors.append(f"invalid status: {result.get('status')}")
    for req_field in ("result", "evidence", "uncertainties", "candidates", "reference_graph", "local_import_state"):
        if req_field not in result:
            errors.append(f"missing top-level field: {req_field}")

    case_id = "unknown-case"
    if isinstance(case, dict):
        case_id = run.norm_space(run.pick(case, ("case_id", "caseId", "id", "name"))[0]) or "unknown-case"
    if str(result.get("case_id")) != case_id:
        errors.append(f"case_id mismatch: result={result.get('case_id')} case={case_id}")

    window = run.extract_window(case if isinstance(case, dict) else {})
    tz = window["tz"]
    base_dir = case_path.parent if case_path.exists() else None
    prev_raw, _prev_meta, cur_raw, _cur_meta, snapshot_tags = run.extract_snapshots(
        case if isinstance(case, dict) else case, base_dir=base_dir
    )
    records = []
    for i, raw in enumerate(prev_raw):
        records.append(run.normalize_record(raw, "previous", i, tz))
    for i, raw in enumerate(cur_raw):
        records.append(run.normalize_record(raw, "current", i, tz))
    run.assign_unique_ids(records)
    input_ids = {r["id"] for r in records}
    records_by_id = {r["id"]: r for r in records}

    changes = result.get("changes") or []
    if not isinstance(changes, list):
        errors.append("changes is not a list")
        changes = []

    seen = []
    work_keys = set()
    for change in changes:
        wk = change.get("work_key")
        if wk in work_keys:
            errors.append(f"duplicate work_key {wk}")
        work_keys.add(wk)
        if change.get("change_type") not in ("new", "updated", "retracted", "unchanged", "absent"):
            errors.append(f"{wk}: invalid change_type {change.get('change_type')}")
        if change.get("change_type") == "absent" and change.get("change_subtype") == "retraction":
            errors.append(f"{wk}: absence was reported as retraction")
        if not change.get("previous_record_ids") and not change.get("current_record_ids"):
            errors.append(f"{wk}: change has no member records")
        seen.extend(change.get("previous_record_ids") or [])
        seen.extend(change.get("current_record_ids") or [])

    if len(seen) != len(set(seen)):
        errors.append("a record appears in more than one change")
    missing = sorted(input_ids - set(seen))
    extra = sorted(set(seen) - input_ids)
    if missing:
        errors.append(f"input records not covered: {missing[:10]}")
    if extra:
        errors.append(f"unknown record ids in output: {extra[:10]}")

    counts = result.get("counts") or {}
    if counts.get("previous_records") not in (None, len(prev_raw)):
        errors.append("counts.previous_records mismatch")
    if counts.get("current_records") not in (None, len(cur_raw)):
        errors.append("counts.current_records mismatch")
    total = sum(counts.get(k, 0) for k in ("new", "updated", "retracted", "unchanged", "absent"))
    if total != len(changes):
        errors.append(f"change counts sum to {total}, changes list has {len(changes)}")
    for change_type in ("new", "updated", "retracted", "unchanged", "absent"):
        actual = sum(1 for c in changes if c.get("change_type") == change_type)
        if counts.get(change_type) != actual:
            errors.append(f"counts.{change_type}={counts.get(change_type)} but rows={actual}")

    # Absence is not retraction: a work missing from current must not be in retracted_records.
    retracted_keys = set(result.get("retracted_records") or [])
    absent_keys = set(result.get("absent_records") or [])
    if retracted_keys & absent_keys:
        errors.append("a work is listed as both retracted and absent")
    for change in changes:
        if change.get("change_type") == "retracted" and not change.get("current_record_ids"):
            errors.append(f"{change.get('work_key')}: retraction without a current record")
    if prev_raw and not snapshot_tags.get("current_present") and result.get("status") == "ok":
        errors.append("missing current snapshot was reported as a successful run")

    # Alerts
    alerts = result.get("alerts") or {}
    to_send = alerts.get("to_send") or []
    suppressed = alerts.get("suppressed") or []
    alert_ids = [a.get("alert_id") for a in to_send]
    if len(alert_ids) != len(set(alert_ids)):
        errors.append("duplicate alert ids")
    max_alerts = (result.get("subscription") or {}).get("max_alerts_per_window", 50)
    if len(to_send) > max_alerts:
        errors.append("more alerts than max_alerts_per_window")
    for alert in to_send:
        if alert.get("work_key") not in work_keys:
            errors.append(f"alert {alert.get('alert_id')} points to unknown work {alert.get('work_key')}")
        if alert.get("change_type") not in ("new", "updated", "retracted"):
            errors.append(f"alert {alert.get('alert_id')} has non-alertable change type")
    for item in suppressed:
        if not item.get("reason"):
            errors.append("suppressed alert without a reason")
    if len(to_send) + len(suppressed) < counts.get("alerts_to_send", 0):
        errors.append("alert counts are inconsistent")

    # Version chains must point to real works
    for chain in result.get("version_chains") or []:
        if chain.get("work_key") not in work_keys:
            errors.append(f"version chain for unknown work {chain.get('work_key')}")
        if len(chain.get("records") or []) < 2:
            warnings.append(f"version chain {chain.get('work_key')} has fewer than two records")

    # Replay evidence: every change must expose exactly its input members and
    # preserve their normalized identifiers and raw/parsed date provenance.
    evidence_items = result.get("evidence") or []
    if not isinstance(evidence_items, list):
        errors.append("evidence is not a list")
        evidence_items = []
    change_evidence = {}
    for item in evidence_items:
        if not isinstance(item, dict) or item.get("kind") != "change":
            continue
        wk = item.get("work_key")
        if wk not in work_keys:
            errors.append(f"change evidence points to unknown work {wk}")
            continue
        if wk in change_evidence:
            errors.append(f"duplicate change evidence for {wk}")
            continue
        evidence_records = item.get("records") or []
        change_evidence[wk] = evidence_records
        for evidence_rec in evidence_records:
            if not isinstance(evidence_rec, dict):
                errors.append(f"{wk}: malformed record evidence")
                continue
            rid = evidence_rec.get("record_id")
            source_rec = records_by_id.get(rid)
            if source_rec is None:
                errors.append(f"{wk}: evidence points to unknown record {rid}")
                continue
            if evidence_rec.get("snapshot") != source_rec["snapshot"] or evidence_rec.get("snapshot_index") != source_rec["snapshot_index"]:
                errors.append(f"{wk}: evidence locator mismatch for {rid}")
            identifiers = evidence_rec.get("identifiers") or {}
            for field in ("doi", "arxiv_id", "pmid"):
                if identifiers.get(field, "") != source_rec.get(field, ""):
                    errors.append(f"{wk}: evidence {field} mismatch for {rid}")
            dates = evidence_rec.get("dates") or {}
            for role in ("entry", "update", "publication"):
                date_evidence = dates.get(role) or {}
                if (date_evidence.get("raw") != source_rec.get(f"{role}_date_raw")
                        or date_evidence.get("parsed", "") != run.iso(source_rec.get(f"{role}_date"))
                        or date_evidence.get("field", "") != source_rec.get(f"{role}_field", "")):
                    errors.append(f"{wk}: evidence {role} date mismatch for {rid}")
    for change in changes:
        wk = change.get("work_key")
        expected_members = set((change.get("previous_record_ids") or []) + (change.get("current_record_ids") or []))
        if wk not in change_evidence:
            errors.append(f"{wk}: change has no replay evidence")
            continue
        actual_members = {r.get("record_id") for r in change_evidence[wk] if isinstance(r, dict)}
        if actual_members != expected_members:
            errors.append(f"{wk}: replay evidence does not cover exactly the change members")

    # Window: a malformed input window is a partial result, not a structural
    # output error. It must nevertheless be echoed as invalid and send no alerts.
    if window["provided"]:
        if not result.get("window"):
            errors.append("window missing from result")
        elif not window["valid"]:
            if result["window"].get("valid") is not False:
                errors.append("invalid input window was not echoed as invalid")
            if to_send:
                errors.append("alerts were sent for an invalid input window")
        elif (result["window"].get("timezone") or "UTC") != window["timezone"]:
            errors.append("window timezone was not preserved")
        if (result.get("window") or {}).get("boundary_rule") != "[start, end)":
            errors.append("window boundary rule is not half-open")

    # No invented DOI: every change DOI must exist in the input records.
    input_dois = {r.get("doi") for r in records if r.get("doi")}
    for change in changes:
        doi = change.get("doi")
        if doi and doi not in input_dois:
            errors.append(f"{change.get('work_key')}: DOI not present in input: {doi}")

    # Contract verbatim
    contract = case.get("output_contract") if isinstance(case, dict) else None
    if contract is not None and result.get("output_contract") != contract:
        errors.append("output_contract was not preserved verbatim")

    # Hashes
    for src in result.get("sources") or []:
        path = Path(src.get("path", ""))
        if path.exists():
            if src.get("sha256") and run.file_sha256(path) != src["sha256"]:
                errors.append(f"source hash mismatch: {path}")
        elif src.get("status") != "missing":
            warnings.append(f"source file unavailable at validation time: {path}")
    for art in result.get("artifacts") or []:
        path = Path(art.get("path", ""))
        if not path.exists():
            errors.append(f"artifact missing: {path}")
        elif run.file_sha256(path) != art.get("sha256"):
            errors.append(f"artifact hash mismatch: {path}")

    if not records and result.get("status") == "ok":
        errors.append("status ok with zero records")

    report = {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "checked": {
            "case_id": result.get("case_id"),
            "previous_records": len(prev_raw),
            "current_records": len(cur_raw),
            "changes": len(changes),
            "alerts": len(to_send),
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
