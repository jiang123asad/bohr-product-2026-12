#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end self-test for the methods/statistics review package."""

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
    tmp = Path(tempfile.mkdtemp(prefix="methods-selftest-"))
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

    if result["design"] != "randomized_controlled_trial":
        failures.append(f"design {result['design']} != randomized_controlled_trial")
    if result["sample_sizes"] != [2, 24]:
        failures.append(f"sample sizes {result['sample_sizes']} != [2, 24]")
    if result["tests"] != ["t-test"]:
        failures.append(f"tests {result['tests']} != ['t-test']")
    if result["counts"] != {"issues": 7, "high": 2, "medium": 4, "low": 1, "info": 0,
                            "domains_with_concerns": 7, "stats_rows": 3}:
        failures.append(f"counts wrong: {result['counts']}")
    if result["overall"] != "high" or result["status"] != "partial":
        failures.append(f"overall/status {result['overall']}/{result['status']}")
    issues = {i["issue_id"]: i for i in result["issues"]}
    expected_domains = {
        "M001": ("sample_size", "high"),
        "M002": ("blinding", "medium"),
        "M003": ("missing_data", "medium"),
        "M004": ("statistics", "low"),
        "M005": ("reporting", "high"),
        "M006": ("effect_size", "medium"),
        "M007": ("multiplicity", "medium"),
    }
    for iid, (domain, severity) in expected_domains.items():
        if iid not in issues:
            failures.append(f"missing issue {iid}")
        elif issues[iid]["domain"] != domain or issues[iid]["severity"] != severity:
            failures.append(f"{iid}: {issues[iid]['domain']}/{issues[iid]['severity']} != {domain}/{severity}")
    if "n = 2" not in issues.get("M001", {}).get("quote", ""):
        failures.append("M001 does not point at the n=2 sentence")
    if "0.000" not in issues.get("M005", {}).get("quote", ""):
        failures.append("M005 does not point at the impossible p-value")
    if "t-tests" not in issues.get("M004", {}).get("quote", ""):
        failures.append("M004 does not point at the test sentence")
    domains = {c["domain"]: c["status"] for c in result["checklist"]}
    if len(domains) != 9:
        failures.append(f"checklist has {len(domains)} domains")
    if domains.get("randomization") != "pass" or domains.get("design") != "pass":
        failures.append("design/randomization should pass")
    if domains.get("blinding") != "not_reported":
        failures.append("blinding should be not_reported")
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
        sig1 = [(i["issue_id"], i["domain"], i["severity"], i["locator"]) for i in result["issues"]]
        sig2 = [(i["issue_id"], i["domain"], i["severity"], i["locator"]) for i in result2["issues"]]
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
