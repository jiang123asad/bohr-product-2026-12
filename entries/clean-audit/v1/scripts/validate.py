#!/usr/bin/env python3
"""Independent validator for research-data-cleaning outputs.

Re-reads the input case and the produced artifacts. Exits 1 on structural errors;
warnings never fail the run but are written to the report.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import audit as A  # noqa: E402

CHALLENGE_ID = "challenge-a0e888fa"


def _csv_rows(path: Path):
    if not path.exists():
        return None
    with open(path, "r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--report", default=None)
    args = ap.parse_args(argv)

    errors: list[str] = []
    warnings: list[str] = []
    checks: list[dict] = []

    def check(name: str, ok: bool, detail: str = "", warning_only: bool = False) -> None:
        checks.append({"check": name, "ok": bool(ok), "detail": detail})
        if not ok:
            (warnings if warning_only else errors).append(f"{name}: {detail}")

    case, err = C.load_case(args.input)
    check("case-readable", not err, err)
    result_path = Path(args.result)
    check("result-exists", result_path.exists(), str(result_path))
    result = {}
    if result_path.exists():
        try:
            result = C.read_json(result_path)
        except Exception as exc:
            check("result-readable", False, str(exc))
    if not result:
        report = {"ok": False, "errors": errors, "warnings": warnings, "checks": checks}
        C.write_json(args.report or Path(args.out) / "validation.json", report)
        print(json.dumps(report, indent=2))
        return 1

    check("case-id", str(result.get("case_id")) == str(case.get("case_id") or case.get("id") or "unknown"),
          f"result={result.get('case_id')} case={case.get('case_id')}")
    check("challenge-id", result.get("challenge_id") == CHALLENGE_ID, str(result.get("challenge_id")))
    check("status", result.get("status") in {"ok", "partial", "empty", "error"}, str(result.get("status")))
    if "output_contract" in case:
        check("contract-preserved", result.get("output_contract") == case.get("output_contract"),
              "output_contract differs from input")
    else:
        check("contract-preserved", result.get("output_contract") is None, "contract should be null when absent")

    out_dir = Path(args.out)
    for art in result.get("artifacts") or []:
        p = out_dir / art["path"]
        check(f"artifact-exists:{art['path']}", p.exists(), str(p))
        if p.exists() and art.get("sha256"):
            check(f"artifact-hash:{art['path']}", C.sha256_file(p) == art["sha256"], "sha256 mismatch")
    input_dir = Path(args.input).resolve().parent
    for src in result.get("sources") or []:
        p = Path(src["path"])
        if not p.is_absolute():
            p = input_dir / src["path"]
        check(f"source-exists:{src['path']}", p.exists(), str(p), warning_only=True)
        if p.exists() and src.get("sha256"):
            check(f"source-hash:{src['path']}", C.sha256_file(p) == src["sha256"], "sha256 mismatch")

    counts = result.get("counts") or {}
    if result.get("status") not in {"empty", "error"}:
        check("counts-present", bool(counts), "counts missing")
        if counts:
            check("row-reconciliation",
                  int(counts.get("input_rows", -1)) == int(counts.get("output_rows", -2)) + int(counts.get("dropped_rows", -3)),
                  f"{counts.get('input_rows')} != {counts.get('output_rows')} + {counts.get('dropped_rows')}")
            check("imputation-not-silent",
                  int(counts.get("imputed_cells") or 0) == 0 or bool(result.get("imputation_records")),
                  "imputed_cells > 0 but no imputation_records")

        # cleaned row counts
        candidates = sorted(out_dir.glob("cleaned__*.csv"))
        if not candidates and (out_dir / "cleaned.csv").exists():
            candidates = [out_dir / "cleaned.csv"]
        total = 0
        seen_tables = set()
        for p in candidates:
            with open(p, "r", encoding="utf-8", newline="") as fh:
                n = sum(1 for _ in fh) - 1
            total += n
            seen_tables.add(p.stem)
            check(f"cleaned-nonempty:{p.name}", n >= 0, f"{n} rows")
        if candidates:
            check("cleaned-row-count", total == int(counts.get("output_rows", -1)),
                  f"csv rows={total} counts.output_rows={counts.get('output_rows')}")

        # schema coverage
        schema_before = result.get("schema_before") or {}
        schema_after = result.get("schema_after") or {}
        before_cols = {f"{t.get('table')}::{c.get('name')}" for t in schema_before.get("tables", []) for c in t.get("columns", [])}
        after_cols = {f"{t.get('table')}::{c.get('source_name')}" for t in schema_after.get("tables", []) for c in t.get("columns", [])}
        check("schema-before-nonempty", bool(before_cols), "no columns recorded")
        check("schema-after-subset", after_cols.issubset(before_cols) or not before_cols,
              f"unknown source columns: {sorted(after_cols - before_cols)[:5]}")

        # cleaning log structure
        logs = result.get("cleaning_log") or []
        check("cleaning-log-present", bool(logs) or int(counts.get("input_rows", 0)) == 0, "no cleaning log")
        bad = [l for l in logs if not l.get("rule") or not l.get("action") or l.get("rows") is None]
        check("cleaning-log-fields", not bad, f"{len(bad)} entries lack rule/action/rows")
        check("cleaning-log-row-sum", all(int(l.get("rows", 0)) >= 0 for l in logs), "negative row counts")

        # duplicate ids must exist somewhere
        known_ids = set()
        for p in candidates:
            with open(p, "r", encoding="utf-8", newline="") as fh:
                for row in csv.DictReader(fh):
                    known_ids.add(row.get("__record_id"))
        dropped_path = out_dir / "dropped_rows.csv"
        if dropped_path.exists():
            with open(dropped_path, "r", encoding="utf-8", newline="") as fh:
                for row in csv.DictReader(fh):
                    known_ids.add(row.get("record_id"))
        unknown = [rid for g in (result.get("duplicates") or []) for rid in g.get("record_ids", []) if rid not in known_ids]
        check("duplicate-ids-resolve", not unknown, f"unknown ids: {unknown[:5]}")

        # before/after trace, row trace, unresolved list and audit artifacts
        for name in ("before_after.csv", "row_trace.csv", "unresolved_items.csv",
                     "contract_checklist.json", "audit_report.json"):
            check(f"artifact-present:{name}", (out_dir / name).exists(), str(out_dir / name))

        before_after = _csv_rows(out_dir / "before_after.csv") or []
        row_trace = _csv_rows(out_dir / "row_trace.csv") or []
        transforms = _csv_rows(out_dir / "transform_map.csv") or []
        censored_rows = _csv_rows(out_dir / "censored_values.csv") or []
        duplicate_rows = _csv_rows(out_dir / "duplicates.csv") or []
        dropped_rows = _csv_rows(out_dir / "dropped_rows.csv") or []
        unresolved_rows = _csv_rows(out_dir / "unresolved_items.csv") or []

        trace_dropped = sum(1 for r in row_trace if r.get("row_status") == "dropped")
        check("row-trace-covers-input", len(row_trace) == int(counts.get("input_rows", -1)),
              f"row_trace={len(row_trace)} input_rows={counts.get('input_rows')}")
        check("row-trace-dropped", trace_dropped == int(counts.get("dropped_rows", -2)),
              f"trace dropped={trace_dropped} dropped_rows={counts.get('dropped_rows')}")
        ba_changed = {(r.get("record_id"), r.get("source_column")) for r in before_after if r.get("changed") == "yes"}
        missing_transforms = [(t.get("record_id"), t.get("column")) for t in transforms
                              if (t.get("record_id"), t.get("column")) not in ba_changed]
        check("before-after-covers-transforms", not missing_transforms,
              f"{len(missing_transforms)} transform records lack a before_after row: {missing_transforms[:3]}")
        bad_unresolved = [u for u in unresolved_rows
                          if not u.get("needed_confirmation") or u.get("blocking") not in {"yes", "no"}]
        check("unresolved-fields", not bad_unresolved and len(unresolved_rows) == int(counts.get("unresolved_items", len(unresolved_rows))),
              f"rows={len(unresolved_rows)} counts={counts.get('unresolved_items')} bad={len(bad_unresolved)}")

        payload = {
            "contract": result.get("output_contract"), "result": result,
            "logs": logs, "transforms": transforms, "before_after": before_after,
            "censored": censored_rows, "duplicates": duplicate_rows, "dropped": dropped_rows,
            "row_trace": row_trace, "unresolved": unresolved_rows,
        }
        audit = A.run(payload)
        check("audit-recount-ok", audit["recount"]["ok"],
              "failed checks: " + ", ".join(audit["recount"]["failed"]))
        check("audit-contract-ok", audit["contract_checklist"]["summary"]["ok"],
              "failed fields: " + ", ".join(audit["contract_checklist"]["summary"]["failed_fields"]))
        stored_checklist = out_dir / "contract_checklist.json"
        if stored_checklist.exists():
            try:
                stored = C.read_json(stored_checklist)
                check("contract-checklist-matches",
                      (stored.get("summary") or {}).get("ok") == audit["contract_checklist"]["summary"]["ok"]
                      and (stored.get("summary") or {}).get("total") == audit["contract_checklist"]["summary"]["total"],
                      "contract_checklist.json differs from the recomputed checklist")
            except Exception as exc:
                check("contract-checklist-readable", False, str(exc))

        report = out_dir / "quality_report.md"
        check("quality-report", report.exists(), str(report), warning_only=True)

    ok = not errors
    payload = {"ok": ok, "challenge_id": CHALLENGE_ID, "checks": checks,
               "errors": errors, "warnings": warnings,
               "validated_at": C.utc_now()}
    C.write_json(args.report or out_dir / "validation.json", payload)
    print(json.dumps({"ok": ok, "errors": errors, "warnings": warnings}, indent=2, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
