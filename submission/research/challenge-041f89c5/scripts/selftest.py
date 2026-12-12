#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end self-test for the topic/novelty package."""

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
    tmp = Path(tempfile.mkdtemp(prefix="novelty-selftest-"))
    input_dir = tmp / "input"
    input_dir.mkdir()
    shutil.copy2(CASE, input_dir / "case.json")

    def execute(case_path, name):
        code, stdout, stderr = run([sys.executable, str(RUN), "--input",
                                    str(case_path), "--out", str(tmp / name)])
        if code != 0:
            failures.append(f"run.py failed ({name}): {stderr or stdout}")
            return None
        return load(tmp / name / "result.json")

    result = execute(input_dir / "case.json", "out1")
    if result is None:
        print_report(failures)
        return 1

    assessments = {a["claim_id"]: a for a in result["assessments"]}
    if set(assessments) != {"C1", "C2", "C3"}:
        failures.append(f"claim ids wrong: {sorted(assessments)}")
    else:
        if assessments["C1"]["verdict"] != "incremental" or assessments["C1"]["closest_prior"] != "W3":
            failures.append(f"C1: {assessments['C1']['verdict']}/{assessments['C1']['closest_prior']}")
        if assessments["C2"]["verdict"] != "incremental":
            failures.append(f"C2 should be incremental, got {assessments['C2']['verdict']}")
        if assessments["C3"]["verdict"] != "unclear":
            failures.append(f"C3 should be unclear, got {assessments['C3']['verdict']}")
        if assessments["C3"]["support_status"] != "asserted_without_evidence":
            failures.append("C3 numeric claim should be flagged as asserted without evidence")
    if result["project_verdict"] != "incremental":
        failures.append(f"project verdict {result['project_verdict']} != incremental")
    if result["counts"] != {"prior_works": 7, "claims": 3, "novel": 0,
                            "incremental": 2, "not_novel": 0, "unclear": 1,
                            "comparisons": 21, "missing_evidence": 2}:
        failures.append(f"counts wrong: {result['counts']}")
    if result["global_novelty_claim"] is not False or result["live_search"] is not False:
        failures.append("global/live flags are wrong")
    if "supplied prior-work corpus" not in result["scope"]:
        failures.append("scope does not name the supplied corpus")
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

    result2 = execute(input_dir / "case.json", "out2")
    if result2 is None:
        failures.append("second run failed")
    else:
        sig1 = [(a["claim_id"], a["verdict"], a["closest_prior"]) for a in result["assessments"]]
        sig2 = [(a["claim_id"], a["verdict"], a["closest_prior"]) for a in result2["assessments"]]
        if sig1 != sig2:
            failures.append("assessment is not deterministic")

    empty = tmp / "empty"
    empty.mkdir()
    (empty / "case.json").write_text(
        '{"case_id": "SYN-EMPTY", "proposal": {"title": "", "abstract": ""}}', encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(empty / "case.json"),
                                "--out", str(tmp / "empty_out")])
    if code != 0 or load(tmp / "empty_out" / "result.json")["status"] != "empty":
        failures.append("empty proposal did not produce status=empty")

    no_prior = tmp / "no_prior"
    no_prior.mkdir()
    (no_prior / "case.json").write_text(json.dumps({
        "case_id": "SYN-NOPRIOR",
        "proposal": {"title": "A new soil model", "abstract": "We propose a new soil model.",
                      "claims": [{"claim_id": "C1", "text": "We propose a new soil model for carbon prediction."}]},
        "prior_work": [],
    }, ensure_ascii=False), encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(no_prior / "case.json"),
                                "--out", str(tmp / "no_prior_out")])
    if code != 0:
        failures.append("no-prior case failed to run")
    else:
        r = load(tmp / "no_prior_out" / "result.json")
        if r["status"] != "partial" or r["assessments"][0]["verdict"] != "unclear":
            failures.append("no-prior case should be partial/unclear")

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
