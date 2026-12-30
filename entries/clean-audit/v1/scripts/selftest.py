#!/usr/bin/env python3
"""Synthetic end-to-end test for the research-data-cleaning Skill.

All data here is synthetic and exists only to exercise the pipeline. It is not a
formal case answer.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent


def run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="clean_selftest_"))
    inp = tmp / "input"
    out = tmp / "output"
    work = tmp / "work"
    inp.mkdir()
    out.mkdir()
    work.mkdir()
    shutil.copy(PKG / "examples" / "mini_data.csv", inp / "mini_data.csv")
    case = json.loads((PKG / "examples" / "mini_case.json").read_text(encoding="utf-8"))
    (inp / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")
    (inp / "task.md").write_text(
        "Clean the table against the data dictionary. Do not impute missing or invalid source values. "
        "Flag duplicates and outliers; do not drop them without review. Convert lead to ug/L.",
        encoding="utf-8")
    failures: list[str] = []

    def expect(name: str, cond: bool, detail: str = "") -> None:
        print(("PASS " if cond else "FAIL ") + name + (f" :: {detail}" if detail and not cond else ""))
        if not cond:
            failures.append(name)

    base = [sys.executable, "-B", str(HERE / "run.py"), "--input", str(inp / "case.json"),
            "--task", str(inp / "task.md"), "--out", str(out), "--work", str(work)]
    p = run(base + ["--stage", "prepare"])
    expect("prepare exit 0", p.returncode == 0, p.stdout + p.stderr)
    if not (out / "result.json").exists():
        print(p.stdout, p.stderr)
        return 1
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    c = res.get("counts", {})
    expect("status ok", res.get("status") == "ok", str(res.get("status")))
    expect("13 input rows", c.get("input_rows") == 13, str(c.get("input_rows")))
    expect("13 output rows (no silent drop)", c.get("output_rows") == 13, str(c.get("output_rows")))
    expect("3 duplicate groups", c.get("duplicate_groups") == 3, str(c.get("duplicate_groups")))
    expect("1 key conflict", c.get("key_conflicts") == 1, str(c.get("key_conflicts")))
    expect("2 censored cells", c.get("censored_cells") == 2, str(c.get("censored_cells")))
    expect("1 unit conversion", c.get("unit_conversions") == 1, str(c.get("unit_conversions")))
    expect("no imputation", c.get("imputed_cells") == 0, str(c.get("imputed_cells")))
    expect("contract mapped", all(k in res for k in case["output_contract"].keys()),
           str(res.get("contract_compliance")))
    expect("cleaned.csv exists", (out / "cleaned.csv").exists())
    expect("transform map exists", (out / "transform_map.csv").exists())
    expect("quality report exists", (out / "quality_report.md").exists())
    expect("before_after exists", (out / "before_after.csv").exists())
    expect("row_trace exists", (out / "row_trace.csv").exists())
    expect("unresolved_items exists", (out / "unresolved_items.csv").exists())
    expect("contract_checklist exists", (out / "contract_checklist.json").exists())
    chk = json.loads((out / "contract_checklist.json").read_text(encoding="utf-8"))
    expect("contract checklist ok", chk.get("summary", {}).get("failed") == 0, str(chk.get("summary")))

    import csv
    with open(out / "cleaned.csv", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    by_id = {r["__record_id"]: r for r in rows}
    s007 = next((r for r in rows if "R000009" in r["__record_id"]), None)
    expect("unit converted 12.5 mg/L -> 12500 ug/L",
           bool(s007) and abs(float(s007["lead_ug_L"]) - 12500.0) < 1e-6,
           s007["lead_ug_L"] if s007 else "row missing")
    s005 = next((r for r in rows if "R000007" in r["__record_id"]), None)
    expect("censored nitrate stays blank", bool(s005) and s005["nitrate_mg_L"] == "",
           s005["nitrate_mg_L"] if s005 else "row missing")
    s006 = next((r for r in rows if "R000008" in r["__record_id"]), None)
    expect("true zero preserved", bool(s006) and abs(float(s006["nitrate_mg_L"])) < 1e-12,
           s006["nitrate_mg_L"] if s006 else "row missing")
    s004 = next((r for r in rows if "R000006" in r["__record_id"]), None)
    expect("physical-bound flag on pH", bool(s004) and "PHYSICAL_BOUND" in s004["__qc_flags"],
           s004["__qc_flags"] if s004 else "row missing")

    with open(out / "before_after.csv", encoding="utf-8", newline="") as fh:
        before_after = list(csv.DictReader(fh))
    with open(out / "row_trace.csv", encoding="utf-8", newline="") as fh:
        row_trace = list(csv.DictReader(fh))
    with open(out / "unresolved_items.csv", encoding="utf-8", newline="") as fh:
        unresolved = list(csv.DictReader(fh))
    expect("row trace covers 13 rows", len(row_trace) == 13, str(len(row_trace)))
    expect("before_after covers every cell", len(before_after) == 104, str(len(before_after)))
    trim = next((r for r in before_after if "R000004" in r["record_id"] and r["column"] == "sample_id"), None)
    expect("whitespace trim logged",
           bool(trim) and trim["raw_value"] == "s 002 " and trim["clean_value"] == "s 002" and trim["kind"] == "text_trimmed",
           str(trim))
    conv = next((r for r in before_after if "R000009" in r["record_id"] and r["column"] == "lead_ug_L"), None)
    expect("before_after unit conversion",
           bool(conv) and conv["raw_value"] == "12.5 mg/L" and abs(float(conv["clean_value"]) - 12500.0) < 1e-6
           and "unit_conversion" in conv["kind"], str(conv))
    expect("unresolved has key conflict", any(u["kind"] == "key_conflict" and u["blocking"] == "yes" for u in unresolved))
    expect("unresolved has date unparsed", any(u["kind"] == "date_unparsed" and u["blocking"] == "yes" for u in unresolved))

    # validator
    v = run([sys.executable, "-B", str(HERE / "validate.py"), "--input", str(inp / "case.json"),
             "--result", str(out / "result.json"), "--out", str(out),
             "--report", str(out / "validation.json")])
    expect("validator exit 0", v.returncode == 0, v.stdout + v.stderr)
    val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
    expect("validator ok", val.get("ok") is True, str(val.get("errors")))

    a = run([sys.executable, "-B", str(HERE / "audit.py"), "--input", str(inp / "case.json"),
             "--result", str(out / "result.json"), "--out", str(out)])
    expect("audit exit 0", a.returncode == 0, a.stdout + a.stderr)
    ar = json.loads((out / "audit_report.json").read_text(encoding="utf-8"))
    expect("audit ok", ar.get("summary", {}).get("ok") is True, str(ar.get("summary")))

    # finalize with an explicit drop-duplicates work order
    (work / "work_order.json").write_text(json.dumps({
        "global": {"duplicate_action": "drop"},
        "columns": {},
        "drop_rows": [],
    }), encoding="utf-8")
    p2 = run(base + ["--stage", "finalize"])
    expect("finalize exit 0", p2.returncode == 0, p2.stdout + p2.stderr)
    res2 = json.loads((out / "result.json").read_text(encoding="utf-8"))
    c2 = res2.get("counts", {})
    expect("finalize drops 2 duplicate rows, keeps key conflict",
           c2.get("output_rows") == 11 and c2.get("dropped_rows") == 2,
           f"{c2.get('output_rows')} / {c2.get('dropped_rows')}")
    expect("finalize reconciliation", c2.get("input_rows") == c2.get("output_rows") + c2.get("dropped_rows"),
           str(c2))
    with open(out / "row_trace.csv", encoding="utf-8", newline="") as fh:
        rt2 = list(csv.DictReader(fh))
    with open(out / "before_after.csv", encoding="utf-8", newline="") as fh:
        ba2 = list(csv.DictReader(fh))
    with open(out / "unresolved_items.csv", encoding="utf-8", newline="") as fh:
        un2 = list(csv.DictReader(fh))
    expect("finalize row trace status", sum(1 for r in rt2 if r["row_status"] == "kept") == 11
           and sum(1 for r in rt2 if r["row_status"] == "dropped") == 2)
    expect("dropped rows stay in before_after", len(ba2) == 104 and any(r["row_status"] == "dropped" for r in ba2))
    expect("key conflict stays unresolved after finalize",
           any(u["kind"] == "key_conflict" and u["blocking"] == "yes" for u in un2))
    v2 = run([sys.executable, "-B", str(HERE / "validate.py"), "--input", str(inp / "case.json"),
              "--result", str(out / "result.json"), "--out", str(out)])
    expect("validator after finalize", v2.returncode == 0, v2.stdout + v2.stderr)
    a2 = run([sys.executable, "-B", str(HERE / "audit.py"), "--result", str(out / "result.json"), "--out", str(out)])
    expect("audit after finalize", a2.returncode == 0, a2.stdout + a2.stderr)

    t = run([sys.executable, "-B", str(HERE / "test_audit.py")])
    expect("audit unit tests", t.returncode == 0, t.stdout + t.stderr)

    shutil.rmtree(tmp, ignore_errors=True)
    if failures:
        print("SELF-TEST FAIL: " + ", ".join(failures))
        return 1
    print("SELF-TEST PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())

