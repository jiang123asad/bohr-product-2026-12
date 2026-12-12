#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end self-test for the systematic review package."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "scripts" / "run.py"
VALIDATE = ROOT / "scripts" / "validate.py"
CASE = ROOT / "examples" / "mini_case.json"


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
    tmp = Path(tempfile.mkdtemp(prefix="sr-selftest-"))
    input_dir = tmp / "input"
    input_dir.mkdir()
    import shutil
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

    p = result["prisma"]
    expected = {
        "identified": 10, "duplicates_removed": 1, "screened": 9,
        "excluded_title_abstract": 4, "fulltext_assessed": 5,
        "excluded_fulltext": 1, "included": 4,
    }
    for key, value in expected.items():
        if p.get(key) != value:
            failures.append(f"prisma.{key}={p.get(key)} != {value}")
    for key in ("identified", "screened", "fulltext_assessed"):
        if p["reconciliation"].get(key) != p.get(key):
            failures.append(f"prisma reconciliation failed for {key}")
    by_id = {r["record_id"]: r for r in result["screening"]}
    if by_id["R009"]["ta_decision"] != "duplicate":
        failures.append("R009 duplicate was not removed")
    if by_id["R007"]["ft_reason_code"] != "fulltext_not_available":
        failures.append("R007 should be excluded for missing full text")
    if by_id["R003"]["ta_reason_code"] != "E1":
        failures.append("R003 should be excluded by incubation criterion")
    if by_id["R008"]["ta_reason_code"] != "I5_not_met":
        failures.append("R008 should fail the year criterion")
    included = sorted(result["included"])
    if included != ["R001", "R002", "R004", "R010"]:
        failures.append(f"included set wrong: {included}")
    if len(result["extraction"]) != 4 or len(result["risk_of_bias"]) != 4:
        failures.append("extraction/risk-of-bias rows do not cover 4 included studies")
    if result["live_search"] is not False or result["dual_human_screening"] is not False \
            or result["snapshot_only"] is not True:
        failures.append("snapshot/live-search/dual-screening flags are wrong")
    if not result["claims"]:
        failures.append("no synthesis claim")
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
        sig1 = [(r["record_id"], r["final_decision"], r["ta_reason_code"]) for r in result["screening"]]
        sig2 = [(r["record_id"], r["final_decision"], r["ta_reason_code"]) for r in result2["screening"]]
        if sig1 != sig2:
            failures.append("screening is not deterministic")

    # Empty input.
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
