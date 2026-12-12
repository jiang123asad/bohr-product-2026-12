#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end self-test for the cross-section consistency package."""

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
EXAMPLES = ROOT / "examples"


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
    tmp = Path(tempfile.mkdtemp(prefix="consistency-selftest-"))
    input_dir = tmp / "input"
    shutil.copytree(EXAMPLES, input_dir)

    def execute(name):
        code, stdout, stderr = run([sys.executable, str(RUN), "--input",
                                    str(input_dir / "mini_case.json"), "--out", str(tmp / name)])
        if code != 0:
            failures.append(f"run.py failed ({name}): {stderr or stdout}")
            return None
        return load(tmp / name / "result.json")

    result = execute("out1")
    if result is None:
        print_report(failures)
        return 1

    if result["counts"] != {"sections_present": 5, "sections_missing": 0,
                            "claims": 8, "issues": 10, "high": 7,
                            "medium": 3, "low": 0, "checks": 4}:
        failures.append(f"counts wrong: {result['counts']}")
    if result["overall"] != "high" or result["status"] != "partial":
        failures.append(f"overall/status {result['overall']}/{result['status']}")
    if sorted(result["missing_sections"]):
        failures.append("no section should be missing")
    types = [i["type"] for i in result["issues"]]
    expected_types = {"inconsistent_number": 1, "number_not_in_results": 1,
                      "scope_contradiction": 1, "overgeneralization": 1,
                      "policy_overreach": 1, "certainty_overclaim": 1,
                      "causal_language": 2, "unmeasured_outcome": 2}
    for itype, count in expected_types.items():
        if types.count(itype) != count:
            failures.append(f"{itype}: {types.count(itype)} != {count}")
    first = result["issues"][0]
    if first["type"] != "inconsistent_number" or "18%" not in first["quotes"][0]["text"] \
            or "15%" not in first["quotes"][1]["text"]:
        failures.append("first issue is not the 18% vs 15% inconsistency")
    checks = {c["check"]: c["status"] for c in result["checks"]}
    if checks.get("abstract_results_numbers") != "fail":
        failures.append("abstract/results number check should fail")
    if checks.get("section_presence") != "pass":
        failures.append("section presence check should pass")
    if result["output_contract"] != load(input_dir / "mini_case.json")["output_contract"]:
        failures.append("output_contract not preserved verbatim")
    if result["contract_compliance"]["unmapped"] != ["reviewer_notes"]:
        failures.append(f"unexpected unmapped keys: {result['contract_compliance']}")

    code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input",
                                str(input_dir / "mini_case.json"), "--result",
                                str(tmp / "out1" / "result.json"),
                                "--report", str(tmp / "out1" / "validation.json")])
    if code != 0:
        failures.append(f"validate.py failed: {stderr or stdout}")

    result2 = execute("out2")
    if result2 is None:
        failures.append("second run failed")
    else:
        sig1 = [(i["issue_id"], i["type"], i["severity"], i["quotes"][0]["locator"] if i["quotes"] else None)
                for i in result["issues"]]
        sig2 = [(i["issue_id"], i["type"], i["severity"], i["quotes"][0]["locator"] if i["quotes"] else None)
                for i in result2["issues"]]
        if sig1 != sig2:
            failures.append("issues are not deterministic")

    empty = tmp / "empty"
    empty.mkdir()
    (empty / "case.json").write_text('{"case_id": "SYN-EMPTY", "manuscript": {"text": ""}}',
                                     encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(empty / "case.json"),
                                "--out", str(tmp / "empty_out")])
    if code != 0 or load(tmp / "empty_out" / "result.json")["status"] != "empty":
        failures.append("empty manuscript did not produce status=empty")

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
