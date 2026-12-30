"""Pure-function regression tests for audit.py using synthetic data only."""
import copy

from audit import build_unresolved, check_contract, run

CONTRACT = {
    "cleaned_data": "array",
    "profile": "object",
    "counts": "object",
    "cleaning_log": "array",
}

RESULT = {
    "case_id": "SYNTH-AUDIT-001",
    "output_contract": CONTRACT,
    "contract_compliance": {
        "mapped": {"cleaned_data": "tables", "profile": "profile",
                   "counts": "counts", "cleaning_log": "cleaning_log"},
        "unmapped": [],
    },
    "tables": [{"name": "t", "rows_in": 3, "rows_out": 2}],
    "profile": {"tables": []},
    "counts": {
        "input_rows": 3, "output_rows": 2, "dropped_rows": 1,
        "missing_cells": 1, "censored_cells": 1, "duplicate_groups": 1,
        "duplicate_extra_rows": 1, "key_conflicts": 0, "transform_records": 3,
        "unit_conversions": 1, "unit_incompatible": 0, "unit_missing_cells": 0,
        "outlier_cells": 1, "physical_bound_cells": 1, "non_numeric_cells": 0,
        "date_normalized": 1, "text_normalized": 1,
        "before_after_rows": 4, "row_trace_rows": 3,
        "unresolved_items": 2, "unresolved_blocking": 1,
        "contract_fields": 4, "contract_fields_ok": 4,
    },
    "cleaning_log": [{"log_id": "CL0001"}],
}

LOGS = [
    {"log_id": "CL0001", "issue": "missing_empty", "rows": "1", "action": "set_null_keep_row", "rule": "R-MISS-01"},
    {"log_id": "CL0002", "issue": "outlier", "rows": "1", "action": "flag_keep", "rule": "R-OUT-01"},
    {"log_id": "CL0003", "issue": "physical_bound", "rows": "1", "action": "flag_keep", "rule": "R-OUT-02"},
]

TRANSFORMS = [
    {"record_id": "t-R000001", "column": "nitrate", "kind": "unit_conversion", "rule": "R-UNIT-01"},
    {"record_id": "t-R000001", "column": "date", "kind": "date_normalized", "rule": "R-DATE-01"},
    {"record_id": "t-R000002", "column": "sample_id", "kind": "text_trimmed", "rule": "R-FMT-01"},
]

BEFORE_AFTER = [
    {"record_id": "t-R000001", "column": "nitrate", "source_column": "nitrate", "changed": "yes", "kind": "unit_conversion"},
    {"record_id": "t-R000001", "column": "date", "source_column": "date", "changed": "yes", "kind": "date_normalized"},
    {"record_id": "t-R000002", "column": "sample_id", "source_column": "sample_id", "changed": "yes", "kind": "text_trimmed"},
    {"record_id": "t-R000003", "column": "sample_id", "source_column": "sample_id", "changed": "no", "kind": ""},
]

CENSORED = [{"record_id": "t-R000002", "column": "nitrate", "raw": "<0.5"}]

DUPLICATES = [
    {"group_id": "D001", "table": "t", "kind": "key_duplicate", "record_ids": ["t-R000002", "t-R000003"],
     "conflicting_columns": [], "rule": "R-DUP-03"},
]

DROPPED = [{"record_id": "t-R000003", "table": "t", "reason": "duplicate group D001 (kept t-R000002; kind=key_duplicate)"}]

ROW_TRACE = [
    {"record_id": "t-R000001", "row_status": "kept"},
    {"record_id": "t-R000002", "row_status": "kept"},
    {"record_id": "t-R000003", "row_status": "dropped"},
]

UNRESOLVED = [
    {"item_id": "U0001", "kind": "unit_incompatible", "table": "t", "column": "x",
     "record_id": "t-R000001", "detail": "mg/L -> K", "current_state": "left_blank_pending_unit_review",
     "needed_confirmation": "confirm unit", "blocking": "yes", "rule": "R-UNIT-02"},
    {"item_id": "U0002", "kind": "physical_bound", "table": "t", "column": "x",
     "record_id": "t-R000002", "detail": "25 > 14", "current_state": "flagged_and_kept",
     "needed_confirmation": "confirm value", "blocking": "no", "rule": "R-OUT-02"},
]


def payload():
    return {
        "contract": CONTRACT,
        "result": copy.deepcopy(RESULT),
        "logs": LOGS,
        "transforms": TRANSFORMS,
        "before_after": BEFORE_AFTER,
        "censored": CENSORED,
        "duplicates": DUPLICATES,
        "dropped": DROPPED,
        "row_trace": ROW_TRACE,
        "unresolved": UNRESOLVED,
    }


r = run(payload())
assert r["summary"]["ok"] is True, r["errors"]
assert r["summary"]["contract_ok"] is True
assert r["summary"]["recount_ok"] is True
assert r["summary"]["contract_fields"] == 4 and r["summary"]["contract_fields_ok"] == 4
assert all(e["ok"] for e in r["contract_checklist"]["entries"])
assert all(c["ok"] for c in r["recount"]["checks"]), r["recount"]["failed"]
assert r["unresolved_summary"] == {"total": 2, "blocking": 1,
                                   "by_kind": {"unit_incompatible": 1, "physical_bound": 1}}

# a count that does not match the artifact must fail the recount
bad = payload()
bad["result"]["counts"]["output_rows"] = 3
r_bad = run(bad)
assert r_bad["summary"]["ok"] is False
assert "row-reconciliation" in r_bad["recount"]["failed"], r_bad["recount"]["failed"]
assert "dropped-rows-file" not in r_bad["recount"]["failed"]

# a wrong contract type must fail the contract checklist
bad2 = payload()
bad2["result"]["profile"] = []
r_bad2 = run(bad2)
assert r_bad2["summary"]["contract_ok"] is False
entry = {e["field"]: e for e in r_bad2["contract_checklist"]["entries"]}["profile"]
assert entry["expected_type"] == "dict" and entry["actual_type"] == "list" and entry["ok"] is False

# an unknown contract key must be reported as unmapped and fail
bad3 = payload()
bad3["contract"] = dict(CONTRACT, extra_field="object")
r_bad3 = run(bad3)
assert r_bad3["contract_checklist"]["summary"]["unmapped"] == 1
assert r_bad3["contract_checklist"]["summary"]["failed_fields"] == ["extra_field"]

# contract keys as a list are accepted
bad4 = payload()
bad4["contract"] = ["cleaned_data", "counts"]
bad4["result"]["output_contract"] = bad4["contract"]
r_bad4 = run(bad4)
assert r_bad4["contract_checklist"]["summary"]["total"] == 2
assert r_bad4["contract_checklist"]["summary"]["ok"] == 2

# per-field check helper
cc = check_contract({"x": {"type": "number"}, "y": None}, {"x": 1.5, "y": "text"})
by_field = {e["field"]: e for e in cc["entries"]}
assert by_field["x"]["ok"] is True and by_field["x"]["expected_type"] == "number"
assert by_field["y"]["ok"] is True and by_field["y"]["expected_type"] == "any"

# unresolved builder: blocking vs review items, key conflicts, all-censored, unknown fields
issues = [
    {"code": "UNIT_INCOMPATIBLE", "table": "t", "column": "x", "record_id": "R1", "detail": "mg/L -> K", "rule": "R-UNIT-02"},
    {"code": "DATE_UNPARSED", "table": "t", "column": "date", "record_id": "R2", "detail": "bad", "rule": "R-DATE-02"},
    {"code": "PHYSICAL_BOUND", "table": "t", "column": "pH", "record_id": "R3", "detail": "15 > 14", "rule": "R-OUT-02"},
    {"code": "OUTLIER", "table": "t", "column": "pH", "record_id": "R3", "detail": "IQR", "rule": "R-OUT-01"},
    {"code": "OUTLIER", "table": "t", "column": "pH", "record_id": "R4", "detail": "IQR", "rule": "R-OUT-01"},
    {"code": "MISSING_SENTINEL", "table": "t", "column": "x", "record_id": "R5", "detail": "sentinel '-999' (declared=True)", "rule": "R-MISS-02"},
    {"code": "MISSING_SENTINEL", "table": "t", "column": "x", "record_id": "R6", "detail": "sentinel '-999' (declared=False)", "rule": "R-MISS-02"},
]
dups = [
    {"group_id": "D001", "table": "t", "kind": "key_conflict", "record_ids": ["R1", "R2"],
     "conflicting_columns": ["value"], "rule": "R-DUP-02"},
    {"group_id": "D002", "table": "t", "kind": "exact", "record_ids": ["R7", "R8"],
     "conflicting_columns": [], "rule": "R-DUP-01"},
]
profiles = [
    {"table": "t", "columns": [
        {"name": "all_cens", "censored": 5, "numeric": 0, "unique": 0},
        {"name": "mixed", "censored": 2, "numeric": 3, "unique": 8},
    ]},
]
items = build_unresolved(issues, dups, profiles,
                         {"duplicate_action": "flag", "impute": True, "impute_method": None},
                         [{"scope": "global", "field": "mystery_knob"}])
kinds = [i["kind"] for i in items]
assert kinds.count("outlier_flagged") == 1, kinds
assert kinds.count("unit_incompatible") == 1 and kinds.count("date_unparsed") == 1
assert kinds.count("physical_bound") == 1
assert kinds.count("missing_sentinel") == 1, kinds
assert kinds.count("key_conflict") == 1 and kinds.count("exact") == 1
assert kinds.count("all_censored_column") == 1
assert kinds.count("imputation_requested_not_applied") == 1
assert kinds.count("unknown_work_order_field") == 1
by_kind = {i["kind"]: i for i in items}
assert by_kind["unit_incompatible"]["blocking"] == "yes"
assert by_kind["key_conflict"]["blocking"] == "yes"
assert by_kind["all_censored_column"]["blocking"] == "no"
assert all(i["needed_confirmation"] for i in items)
assert all(i["item_id"].startswith("U") for i in items)
assert [i["item_id"] for i in items] == [f"U{n:04d}" for n in range(1, len(items) + 1)]

# with drop_key_conflicts, the key conflict is dropped but still listed
items2 = build_unresolved([], dups[:1], [],
                          {"duplicate_action": "drop", "drop_key_conflicts": True})
assert len(items2) == 1 and items2[0]["current_state"] == "dropped_by_explicit_drop_key_conflicts"

# with duplicate_action=drop, ordinary duplicate groups are handled by dropped_rows.csv
items3 = build_unresolved([], dups[1:], [], {"duplicate_action": "drop"})
assert items3 == []

print("PASS audit")
