#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end self-test for the classification/naming/dedup Skill."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "scripts" / "run.py"
VALIDATE = ROOT / "scripts" / "validate.py"
CASE = ROOT / "examples" / "mini_case.json"
FIXTURES = ROOT / "examples" / "fixtures"


def run(cmd):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env)
    return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    failures = []
    tmp = Path(tempfile.mkdtemp(prefix="classify-selftest-"))
    input_dir = tmp / "input"
    shutil.copytree(FIXTURES, input_dir)
    shutil.copy2(CASE, input_dir / "case.json")

    def execute(out_name):
        code, stdout, stderr = run([sys.executable, str(RUN), "--input",
                                    str(input_dir / "case.json"), "--out", str(tmp / out_name)])
        if code != 0:
            failures.append(f"run.py failed ({out_name}): {stderr or stdout}")
            return None
        return load(tmp / out_name / "result.json")

    result = execute("out1")
    if result is None:
        print_report(failures)
        return 1

    if result["case_id"] != "SYN-CLASSIFY-001":
        failures.append(f"case_id not preserved: {result['case_id']}")
    rows = {r["record_id"]: r for r in result["records"]}
    if len(rows) != 10:
        failures.append(f"expected 10 records, got {len(rows)}")
    checks = {
        "R001": ("article", "published", "soil-carbon"),
        "R002": ("preprint", "preprint", None),
        "R004": ("review", None, "reviews"),
        "R005": ("dataset", None, None),
    }
    for rid, (type_value, status_value, topic) in checks.items():
        row = rows.get(rid)
        if not row:
            failures.append(f"missing {rid}")
            continue
        if row["type"] != type_value:
            failures.append(f"{rid}: type {row['type']} != {type_value}")
        if status_value and row["status"] != status_value:
            failures.append(f"{rid}: status {row['status']} != {status_value}")
        if topic and topic not in row["topics"]:
            failures.append(f"{rid}: topic {topic} not in {row['topics']}")
    if "machine-learning" not in rows["R001"]["topics"] or "soil-carbon" not in rows["R001"]["topics"]:
        failures.append(f"R001 should carry both topics: {rows['R001']['topics']}")
    if rows["R001"]["topics"][:1] != ["machine-learning"]:
        failures.append(f"R001 primary topic unexpected: {rows['R001']['topics']}")
    if not rows["R005"]["proposed_name"].startswith("undated_anon"):
        failures.append(f"R005 name should use fallbacks: {rows['R005']['proposed_name']}")
    if "陈林" not in rows["R006"]["proposed_name"]:
        failures.append(f"R006 CJK author lost in name: {rows['R006']['proposed_name']}")

    group = next((g for g in result["duplicate_groups"]
                  if set(g["member_ids"]) == {"R001", "R002", "R003", "R010"}), None)
    if not group:
        failures.append(f"R001/R002/R003/R010 not grouped: {result['duplicate_groups']}")
    elif group["canonical_id"] != "R001":
        failures.append(f"canonical should be the published R001, got {group['canonical_id']}")
    names = [r["proposed_name"] for r in result["records"]]
    if len(names) != len(set(n.lower() for n in names)):
        failures.append("proposed names are not unique")
    if len(result["renames"]) != 10:
        failures.append("rename map does not cover 10 records")
    if result["output_contract"] != load(CASE)["output_contract"]:
        failures.append("output_contract not preserved verbatim")
    if result["contract_compliance"]["unmapped"] != ["reviewer_notes"]:
        failures.append(f"unexpected unmapped keys: {result['contract_compliance']}")

    code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input",
                                str(input_dir / "case.json"), "--result",
                                str(tmp / "out1" / "result.json"),
                                "--report", str(tmp / "out1" / "validation.json")])
    if code != 0:
        failures.append(f"validate.py failed: {stderr or stdout}")

    result2 = execute("out2")
    if result2 is None:
        failures.append("second run failed")
    else:
        if [(r["record_id"], r["proposed_name"]) for r in result["records"]] != \
           [(r["record_id"], r["proposed_name"]) for r in result2["records"]]:
            failures.append("names are not deterministic across runs")
        if result["duplicate_groups"] != result2["duplicate_groups"]:
            failures.append("duplicate groups differ across runs")

    # Agent judgment override on an unknown-type record.
    judgments = tmp / "judgments.json"
    judgments.write_text(json.dumps({"judgments": [
        {"record_id": "R006", "type": "note",
         "note": "The supplied item is a lab note, not a journal article."}
    ]}, ensure_ascii=False), encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input",
                                str(input_dir / "case.json"), "--out", str(tmp / "out3"),
                                "--stage", "finalize", "--judgments", str(judgments)])
    if code != 0:
        failures.append(f"judgment run failed: {stderr or stdout}")
    else:
        rows3 = {r["record_id"]: r for r in load(tmp / "out3" / "result.json")["records"]}
        if rows3["R006"]["type"] != "note":
            failures.append("agent judgment did not override R006 type")
        code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input",
                                    str(input_dir / "case.json"), "--result",
                                    str(tmp / "out3" / "result.json")])
        if code != 0:
            failures.append(f"validate after judgments failed: {stderr or stdout}")

    # Empty and missing input.
    empty = tmp / "empty"
    empty.mkdir()
    (empty / "case.json").write_text('{"case_id": "SYN-EMPTY", "records": []}', encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(empty / "case.json"),
                                "--out", str(tmp / "empty_out")])
    if code != 0 or load(tmp / "empty_out" / "result.json")["status"] != "empty":
        failures.append("empty input did not produce status=empty")

    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(tmp / "missing.json"),
                                "--out", str(tmp / "error_out")])
    if code == 0 or load(tmp / "error_out" / "result.json")["status"] != "error":
        failures.append("missing case did not produce status=error")

    print_report(failures)
    return 0 if not failures else 1


def print_report(failures):
    if failures:
        print("SELF-TEST FAIL")
        for item in failures:
            print(f"- {item}")
    else:
        print("SELF-TEST PASS")


if __name__ == "__main__":
    raise SystemExit(main())

