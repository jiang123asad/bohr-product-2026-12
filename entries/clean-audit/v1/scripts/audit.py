#!/usr/bin/env python3
"""Pure-function audit checks for research-data-cleaning outputs.

The check functions do no file IO; the CLI wrapper at the bottom reads the
artifacts and writes audit_report.json. run.py calls the same functions before
writing result.json, and validate.py calls them again for an independent pass.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

CHALLENGE_ID = "challenge-a0e888fa"
TEXT_KINDS = {"text_trimmed", "encoding_repair", "numeric_format_normalized"}

CONTRACT_TYPES = {
    "object": "dict", "dict": "dict", "map": "dict", "mapping": "dict", "json": "dict",
    "array": "list", "list": "list", "table": "list", "rows": "list", "records": "list",
    "string": "str", "text": "str", "markdown": "str", "path": "str", "file": "str",
    "number": "number", "float": "number", "integer": "int", "int": "int",
    "boolean": "bool", "bool": "bool", "any": "any",
}

ARTIFACT_HINTS = {
    "profile": "profile.json",
    "cleaning_log": "cleaning_log.csv",
    "counts": "result.json#counts",
    "schema_before": "schema_before.json",
    "schema_after": "schema_after.json",
    "cleaned_data": "cleaned.csv",
    "cleaned": "cleaned.csv",
    "before_after": "before_after.csv",
    "row_trace": "row_trace.csv",
    "unresolved_items": "unresolved_items.csv",
    "unresolved": "unresolved_items.csv",
    "duplicates": "duplicates.csv",
    "outliers": "cleaning_log.csv",
    "missing": "result.json#missingness",
    "contract_checklist": "contract_checklist.json",
    "audit_report": "audit_report.json",
    "quality_report": "quality_report.md",
    "uncertainty": "result.json#uncertainty",
    "artifacts": "result.json#artifacts",
}

UNRESOLVED_CODES = {
    "UNIT_INCOMPATIBLE": ("left_blank_pending_unit_review", "confirm the unit and re-convert; raw value is kept in before_after.csv", "yes"),
    "UNIT_MISSING": ("kept_numeric_without_unit", "confirm the column unit in work_order.columns.<col>.target_unit", "no"),
    "DATE_UNPARSED": ("kept_raw_text", "confirm the date string or supply work_order.global.date_order", "yes"),
    "DATE_AMBIGUOUS": ("parsed_with_assumed_order", "confirm day-first vs month-first via work_order.global.date_order", "no"),
    "NON_NUMERIC": ("kept_text_in_numeric_column", "confirm the value or add it to missing_codes", "yes"),
    "PHYSICAL_BOUND": ("flagged_and_kept", "confirm whether a true extreme or an entry error; rule R-OUT-02", "no"),
    "NEGATIVE_VALUE": ("flagged_and_kept", "confirm negative measurement or entry error; rule R-OUT-03", "no"),
    "OUTLIER": ("flagged_and_kept", "review the robust-z / IQR flag; no row or value was deleted", "no"),
    "MISSING_SENTINEL": ("treated_as_missing_assumed", "confirm the sentinel is a missing code and not a real measurement", "no"),
    "UNLOGGED_CHANGE": ("changed_without_transform_record", "inspect before_after.csv and cleaning_log.csv; add an explicit rule", "yes"),
}

def _norm_key(key: str) -> str:
    return "".join(ch if ch.isalnum() else "_" for ch in str(key).lower()).strip("_")


def _expected_type(spec) -> str:
    if spec is None:
        return "any"
    if isinstance(spec, dict):
        spec = spec.get("type") or spec.get("kind") or spec.get("format")
        if spec is None:
            return "any"
    if isinstance(spec, list):
        return "list"
    if isinstance(spec, dict):
        return "dict"
    if isinstance(spec, str):
        return CONTRACT_TYPES.get(spec.strip().lower(), "any")
    return "any"


def _type_name(value) -> str:
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, dict):
        return "dict"
    if isinstance(value, list):
        return "list"
    if isinstance(value, str):
        return "str"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "number"
    if value is None:
        return "null"
    return type(value).__name__


def check_contract(contract, result: dict) -> dict:
    """Check every output_contract field against result.json."""
    result = result or {}
    if contract is None:
        keys: list = []
    elif isinstance(contract, dict):
        keys = list(contract.keys())
    elif isinstance(contract, list):
        keys = [str(k) for k in contract]
    elif isinstance(contract, str):
        keys = [contract]
    else:
        keys = []
    compliance = result.get("contract_compliance") or {}
    mapped_map = compliance.get("mapped") or {}
    entries: list[dict] = []
    for key in keys:
        spec = contract.get(key) if isinstance(contract, dict) else None
        expected = _expected_type(spec)
        key_s = str(key)
        mapped = key_s if key_s in result else mapped_map.get(key_s)
        if mapped is None:
            nk = _norm_key(key_s)
            for rk in result:
                if _norm_key(rk) == nk:
                    mapped = rk
                    break
        value = result.get(mapped) if mapped is not None and mapped in result else None
        present = mapped is not None and mapped in result and value is not None
        actual = _type_name(value) if present else "missing"
        type_ok = expected == "any" or actual == expected
        empty = bool(present and value in ([], {}, ""))
        ok = bool(present and type_ok)
        note = ""
        if not present:
            note = "missing from result.json"
        elif not type_ok:
            note = f"expected {expected}, got {actual}"
        elif empty:
            note = "present but empty"
        entries.append({
            "field": key_s,
            "expected_type": expected,
            "mapped_to": mapped,
            "present": bool(present),
            "actual_type": actual,
            "empty": bool(empty),
            "ok": ok,
            "artifact": ARTIFACT_HINTS.get(_norm_key(key_s), ""),
            "note": note,
        })
    failed = [e for e in entries if not e["ok"]]
    summary = {
        "total": len(entries),
        "ok": len(entries) - len(failed),
        "failed": len(failed),
        "empty": sum(1 for e in entries if e["empty"]),
        "unmapped": sum(1 for e in entries if e["mapped_to"] is None),
        "failed_fields": [e["field"] for e in failed],
        "contract_type": type(contract).__name__ if contract is not None else "none",
    }
    return {"entries": entries, "summary": summary}


def _ids(rec: dict) -> list[str]:
    v = rec.get("record_ids")
    if isinstance(v, list):
        return [str(x) for x in v]
    if v is None:
        return []
    return [x for x in str(v).split(";") if x]


def _int(value, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def build_unresolved(issues, duplicates=(), profiles=(), global_rules=None,
                     unknown_fields=(), max_items: int = 500) -> list[dict]:
    """Build the unresolved / uncertain item list from cleaning facts (pure)."""
    global_rules = global_rules or {}
    rows: list[dict] = []
    total = 0

    def add(kind: str, table: str, column: str, record_id: str, detail: str,
            state: str, needed: str, blocking: str, rule: str) -> None:
        nonlocal total
        total += 1
        if len(rows) >= max_items:
            return
        rows.append({
            "kind": kind, "table": table or "", "column": column or "",
            "record_id": record_id or "", "detail": detail or "",
            "current_state": state, "needed_confirmation": needed,
            "blocking": blocking, "rule": rule or "",
        })

    outlier_by_col: dict[tuple[str, str], int] = {}
    for it in issues or []:
        code = str(it.get("code") or "").upper()
        if code == "OUTLIER":
            key = (str(it.get("table") or ""), str(it.get("column") or ""))
            outlier_by_col[key] = outlier_by_col.get(key, 0) + 1
            continue
        if code not in UNRESOLVED_CODES:
            continue
        detail = str(it.get("detail") or "")
        if code == "MISSING_SENTINEL" and "declared=True" in detail:
            continue
        state, needed, blocking = UNRESOLVED_CODES[code]
        add(code.lower(), it.get("table", ""), it.get("column") or "", it.get("record_id") or "",
            detail, state, needed, blocking, it.get("rule") or "")
    for (table, column), n in sorted(outlier_by_col.items()):
        add("outlier_flagged", table, column, "",
            f"{n} cells flagged by robust z / IQR; values kept", "flagged_and_kept",
            "review flagged cells in cleaning_log.csv and result.json#outliers; no deletion applied",
            "no", "R-OUT-01")

    dup_action = str(global_rules.get("duplicate_action") or "flag")
    drop_conflicts = bool(global_rules.get("drop_key_conflicts"))
    for g in duplicates or []:
        kind = str(g.get("kind") or "")
        ids = _ids(g)
        rec = ";".join(ids)
        table = g.get("table", "")
        gid = g.get("group_id", "")
        if kind == "key_conflict":
            if drop_conflicts:
                add("key_conflict", table, "", rec,
                    f"group {gid}; conflicting columns: {';'.join(g.get('conflicting_columns') or [])}",
                    "dropped_by_explicit_drop_key_conflicts", "confirm the conflict resolution; kept by default otherwise",
                    "no", g.get("rule") or "R-DUP-02")
            else:
                add("key_conflict", table, "", rec,
                    f"group {gid}; conflicting columns: {';'.join(g.get('conflicting_columns') or [])}",
                    "all_rows_kept_pending_key_decision",
                    "resolve the conflicting columns and confirm which row to keep", "yes",
                    g.get("rule") or "R-DUP-02")
        elif dup_action == "drop":
            continue
        else:
            add(kind or "duplicate", table, "", rec,
                f"group {gid}; rule {g.get('rule') or ''}",
                "all_rows_kept_flagged", "confirm keep or drop (work_order.global.duplicate_action)",
                "no", g.get("rule") or "R-DUP-01")

    for p in profiles or []:
        for c in p.get("columns") or []:
            if _int(c.get("censored")) > 0 and _int(c.get("numeric")) == 0 and _int(c.get("unique")) == 0:
                add("all_censored_column", p.get("table", ""), c.get("name", ""), "",
                    f"{_int(c.get('censored'))} censored values and no numeric observations",
                    "kept_blank_all_censored", "report as a censored summary; do not impute", "no", "R-MISS-03")

    if global_rules.get("impute"):
        add("imputation_requested_not_applied", "", "", "",
            f"work order requested impute with method={global_rules.get('impute_method')!r}",
            "not_applied", "confirm an explicit method and source before enabling; default is no imputation",
            "yes", "R-MISS-05")

    for uf in unknown_fields or []:
        add("unknown_work_order_field", "", "", "",
            f"scope={uf.get('scope', '')}; field={uf.get('field', '')}",
            "not_applied", "confirm the field name; unknown work-order fields are not guessed",
            "yes", "R-GEN-02")

    truncated = total - len(rows)
    rows.sort(key=lambda r: (r["kind"], r["table"], r["column"], r["record_id"], r["detail"]))
    if truncated > 0:
        rows.append({
            "kind": "truncated", "table": "", "column": "", "record_id": "",
            "detail": f"{truncated} additional items omitted; see cleaning_log.csv and before_after.csv",
            "current_state": "see_artifact", "needed_confirmation": "inspect full logs",
            "blocking": "no", "rule": "",
        })
    for i, row in enumerate(rows, start=1):
        row["item_id"] = f"U{i:04d}"
    ordered = ["item_id", "kind", "table", "column", "record_id", "detail",
               "current_state", "needed_confirmation", "blocking", "rule"]
    return [{k: row.get(k, "") for k in ordered} for row in rows]


def recount(counts: dict, logs, transforms, before_after, censored, duplicates,
            dropped, row_trace=None, unresolved=None, checklist=None) -> dict:
    """Recompute reported counts from the artifact rows (pure)."""
    counts = counts or {}
    checks: list[dict] = []

    def chk(name: str, expected, actual, detail: str = "") -> None:
        checks.append({"check": name, "expected": expected, "actual": actual,
                       "ok": str(expected) == str(actual), "detail": detail})

    logs = logs or []
    transforms = transforms or []
    censored = censored or []
    duplicates = duplicates or []
    dropped = dropped or []

    if "input_rows" in counts or "output_rows" in counts or "dropped_rows" in counts:
        chk("row-reconciliation",
            _int(counts.get("input_rows")),
            _int(counts.get("output_rows")) + _int(counts.get("dropped_rows")),
            "input_rows = output_rows + dropped_rows")
    if "dropped_rows" in counts:
        chk("dropped-rows-file", _int(counts.get("dropped_rows")), len(dropped), "dropped_rows.csv row count")
    if "censored_cells" in counts:
        chk("censored-file", _int(counts.get("censored_cells")), len(censored), "censored_values.csv row count")
    if "duplicate_groups" in counts:
        chk("duplicate-file", _int(counts.get("duplicate_groups")), len(duplicates), "duplicates.csv row count")
    if "duplicate_extra_rows" in counts:
        extra = sum(max(0, len(_ids(g)) - 1) for g in duplicates)
        chk("duplicate-extra-rows", _int(counts.get("duplicate_extra_rows")), extra, "sum(len(record_ids)-1)")
    if "key_conflicts" in counts:
        chk("key-conflict-file", _int(counts.get("key_conflicts")),
            sum(1 for g in duplicates if str(g.get("kind")) == "key_conflict"), "duplicates.csv key_conflict rows")
    if "transform_records" in counts:
        chk("transform-file", _int(counts.get("transform_records")), len(transforms), "transform_map.csv row count")
    if "unit_conversions" in counts:
        chk("unit-conversions", _int(counts.get("unit_conversions")),
            sum(1 for t in transforms if str(t.get("kind")) == "unit_conversion"), "transform kind=unit_conversion")
    if "date_normalized" in counts:
        chk("date-normalized", _int(counts.get("date_normalized")),
            sum(1 for t in transforms if str(t.get("kind")) == "date_normalized"), "transform kind=date_normalized")
    if "text_normalized" in counts:
        chk("text-normalized", _int(counts.get("text_normalized")),
            sum(1 for t in transforms if str(t.get("kind")) in TEXT_KINDS), "transform kinds text_trimmed/encoding_repair/numeric_format_normalized")
    if "missing_cells" in counts:
        chk("missing-log-sum", _int(counts.get("missing_cells")),
            sum(_int(l.get("rows")) for l in logs if str(l.get("issue") or "").startswith("missing")),
            "cleaning_log rows summed over issue=missing_*")
    if "outlier_cells" in counts:
        chk("outlier-log-sum", _int(counts.get("outlier_cells")),
            sum(_int(l.get("rows")) for l in logs if str(l.get("issue")) == "outlier"),
            "cleaning_log rows summed over issue=outlier")
    if "physical_bound_cells" in counts:
        chk("physical-bound-log-sum", _int(counts.get("physical_bound_cells")),
            sum(_int(l.get("rows")) for l in logs if str(l.get("issue")) == "physical_bound"),
            "cleaning_log rows summed over issue=physical_bound")
    if "unit_incompatible" in counts:
        chk("unit-incompatible-log-sum", _int(counts.get("unit_incompatible")),
            sum(_int(l.get("rows")) for l in logs if str(l.get("issue")) == "unit_incompatible"),
            "cleaning_log rows summed over issue=unit_incompatible")
    if "unit_missing_cells" in counts:
        chk("unit-missing-log-sum", _int(counts.get("unit_missing_cells")),
            sum(_int(l.get("rows")) for l in logs if str(l.get("issue")) == "unit_missing"),
            "cleaning_log rows summed over issue=unit_missing")
    if "non_numeric_cells" in counts:
        chk("non-numeric-log-sum", _int(counts.get("non_numeric_cells")),
            sum(_int(l.get("rows")) for l in logs if str(l.get("issue")) == "non_numeric"),
            "cleaning_log rows summed over issue=non_numeric")
    if before_after is not None and "before_after_rows" in counts:
        chk("before-after-rows", _int(counts.get("before_after_rows")), len(before_after), "before_after.csv row count")
    if row_trace is not None:
        if "row_trace_rows" in counts:
            chk("row-trace-rows", _int(counts.get("row_trace_rows")), len(row_trace), "row_trace.csv row count")
        if "input_rows" in counts:
            chk("row-trace-input-rows", _int(counts.get("input_rows")), len(row_trace),
                "one trace row per input row")
    if unresolved is not None and "unresolved_items" in counts:
        chk("unresolved-rows", _int(counts.get("unresolved_items")), len(unresolved), "unresolved_items.csv row count")
    if checklist is not None:
        sm = checklist.get("summary") or {}
        if "contract_fields" in counts:
            chk("contract-fields", _int(counts.get("contract_fields")), sm.get("total"), "contract fields checked")
        if "contract_fields_ok" in counts:
            chk("contract-fields-ok", _int(counts.get("contract_fields_ok")), sm.get("ok"), "contract fields present with expected type")
    ok = all(c["ok"] for c in checks)
    return {"checks": checks, "ok": ok,
            "failed": [c["check"] for c in checks if not c["ok"]]}


def run(payload: dict) -> dict:
    """Run all audit checks on one in-memory payload (pure)."""
    result = payload.get("result") or {}
    contract = payload.get("contract") if "contract" in payload else result.get("output_contract")
    unresolved = payload.get("unresolved")
    if unresolved is None:
        unresolved = build_unresolved(
            payload.get("issues") or [],
            payload.get("duplicates") or [],
            payload.get("profiles") or result.get("profile") or [],
            payload.get("global_rules") or {},
            payload.get("unknown_fields") or [],
        )
    checklist = check_contract(contract, result)
    counts = result.get("counts") or {}
    count_block = recount(
        counts,
        payload.get("logs") or [],
        payload.get("transforms") or [],
        payload.get("before_after"),
        payload.get("censored") or [],
        payload.get("duplicates") or [],
        payload.get("dropped") or [],
        payload.get("row_trace"),
        unresolved,
        checklist,
    )
    blocking = sum(1 for u in unresolved if str(u.get("blocking")) == "yes")
    kinds: dict[str, int] = {}
    for u in unresolved:
        kinds[str(u.get("kind"))] = kinds.get(str(u.get("kind")), 0) + 1
    unresolved_summary = {"total": len(unresolved), "blocking": blocking, "by_kind": kinds}
    contract_ok = int(checklist["summary"].get("failed") or 0) == 0
    recount_ok = bool(count_block["ok"])
    summary = {
        "ok": bool(contract_ok and recount_ok),
        "contract_ok": contract_ok,
        "recount_ok": recount_ok,
        "contract_fields": checklist["summary"]["total"],
        "contract_fields_ok": checklist["summary"]["ok"],
        "unresolved_total": len(unresolved),
        "unresolved_blocking": blocking,
        "challenge_id": CHALLENGE_ID,
    }
    errors: list[str] = []
    warnings: list[str] = []
    if not contract_ok:
        errors.append("contract checklist failed: " + ", ".join(checklist["summary"]["failed_fields"]))
    if not recount_ok:
        errors.append("recount failed: " + ", ".join(count_block["failed"]))
    for e in checklist["entries"]:
        if e["ok"] and e["empty"]:
            warnings.append(f"contract field {e['field']} is present but empty")
    inp = _int(counts.get("input_rows"))
    drop = _int(counts.get("dropped_rows"))
    if inp > 0 and drop / inp > 0.2:
        warnings.append(f"dropped {drop}/{inp} rows ({drop / inp:.0%}); review the drop rules before publication")
    cells = inp * max(1, _int(counts.get("columns")))
    if cells > 0 and _int(counts.get("outlier_cells")) / cells > 0.1:
        warnings.append("outlier flags cover more than 10% of cells; confirm per-column thresholds and whether true extremes")
    if _int(counts.get("unit_incompatible")) > 0:
        warnings.append(f"{_int(counts.get('unit_incompatible'))} cells had incompatible units and were left blank")
    return {
        "challenge_id": CHALLENGE_ID,
        "contract_checklist": checklist,
        "unresolved_summary": unresolved_summary,
        "unresolved_items": unresolved,
        "recount": count_block,
        "summary": summary,
        "errors": errors,
        "warnings": warnings,
    }


def _read_csv(path: Path):
    if not path.exists():
        return None
    with open(path, "r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Independent audit of cleaning outputs")
    ap.add_argument("--input", default=None, help="accepted for CLI parity; contract is read from result.json")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--out", default=None)
    ap.add_argument("--report", default=None)
    args = ap.parse_args(argv)
    result_path = Path(args.result)
    out_dir = Path(args.out) if args.out else result_path.parent
    if not result_path.exists():
        print(json.dumps({"ok": False, "errors": [f"result not found: {result_path}"]}, indent=2))
        return 1
    result = C.read_json(result_path)
    payload = {
        "contract": result.get("output_contract"),
        "result": result,
        "logs": _read_csv(out_dir / "cleaning_log.csv") or [],
        "transforms": _read_csv(out_dir / "transform_map.csv") or [],
        "before_after": _read_csv(out_dir / "before_after.csv") or [],
        "censored": _read_csv(out_dir / "censored_values.csv") or [],
        "duplicates": _read_csv(out_dir / "duplicates.csv") or [],
        "dropped": _read_csv(out_dir / "dropped_rows.csv") or [],
        "row_trace": _read_csv(out_dir / "row_trace.csv") or [],
        "unresolved": _read_csv(out_dir / "unresolved_items.csv") or [],
    }
    report = run(payload)
    C.write_json(args.report or out_dir / "audit_report.json", report)
    print(json.dumps({"ok": report["summary"]["ok"], "summary": report["summary"],
                      "errors": report["errors"]}, indent=2, ensure_ascii=False))
    return 0 if report["summary"]["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
