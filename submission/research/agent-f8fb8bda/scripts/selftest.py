#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end self-test for deep research synthesis."""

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
    tmp = Path(tempfile.mkdtemp(prefix="synth-selftest-"))
    input_dir = tmp / "input"
    shutil.copytree(FIXTURES, input_dir)
    shutil.copy2(CASE, input_dir / "case.json")

    def execute(out_name, extra=None):
        cmd = [sys.executable, str(RUN), "--input", str(input_dir / "case.json"),
               "--out", str(tmp / out_name)]
        if extra:
            cmd.extend(extra)
        code, stdout, stderr = run(cmd)
        if code != 0:
            failures.append(f"run.py failed ({out_name}): {stderr or stdout}")
            return None
        return load(tmp / out_name / "result.json")

    result = execute("out1")
    if result is None:
        print_report(failures)
        return 1

    if result["counts"]["papers"] != 6:
        failures.append(f"expected 6 papers, got {result['counts']['papers']}")
    if result["counts"]["sub_questions"] != 5:
        failures.append("sub-question decomposition changed")
    if result["counts"]["verified_evidence"] != 9:
        failures.append(f"expected 9 verified evidence items, got {result['counts']['verified_evidence']}")
    if result["counts"]["unverified_evidence"] != 0:
        failures.append("synthetic quotes should all verify")
    if "SQ4" not in result["gaps"]:
        failures.append("SQ4 (long-term persistence) should be a corpus gap")
    if len(result["contradictions"]) < 2:
        failures.append("expected at least two contradictions on the SOC outcome")
    types = {c["type"] for c in result["claims"]}
    if not {"finding", "inference", "gap"}.issubset(types):
        failures.append(f"claim types missing: {types}")
    for claim in result["claims"]:
        if not claim.get("confidence_basis"):
            failures.append(f"{claim['claim_id']}: missing confidence basis")
        if claim["type"] != "gap" and not claim.get("evidence_ids"):
            failures.append(f"{claim['claim_id']}: claim without evidence")
    if result["output_contract"] != load(CASE)["output_contract"]:
        failures.append("output_contract not preserved verbatim")
    if "reviewer_notes" not in result["contract_compliance"]["unmapped"]:
        failures.append("unknown contract key not reported")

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
        sig1 = [(c["claim_id"], c["type"], c["sub_question_id"], c["confidence"]) for c in result["claims"]]
        sig2 = [(c["claim_id"], c["type"], c["sub_question_id"], c["confidence"]) for c in result2["claims"]]
        if sig1 != sig2:
            failures.append("claims are not deterministic across runs")

    # Valid agent claim for SQ1, with real evidence.
    ev = [e for e in result["evidence_items"] if e["sub_question_id"] == "SQ1"][:2]
    agent = tmp / "agent_claims.json"
    agent.write_text(json.dumps({"claims": [{
        "claim_id": "AC001", "sub_question_id": "SQ1", "type": "inference",
        "text": "Across the two strongest field reports, biochar is associated with higher SOC.",
        "evidence_ids": [e["evidence_id"] for e in ev],
        "confidence": 0.7,
        "confidence_basis": ["two field reports", "explicitly an inference"],
    }]}, ensure_ascii=False), encoding="utf-8")
    result3 = execute("out3", ["--stage", "finalize", "--claims", str(agent)])
    if result3 is None:
        failures.append("agent-claim run failed")
    else:
        if not any(c.get("judged_by") == "agent" for c in result3["claims"]):
            failures.append("valid agent claim was not applied")
        code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input",
                                    str(input_dir / "case.json"), "--result",
                                    str(tmp / "out3" / "result.json")])
        if code != 0:
            failures.append(f"validate after agent claims failed: {stderr or stdout}")

    # Invalid agent claim must be rejected.
    bad = tmp / "bad_claims.json"
    bad.write_text(json.dumps({"claims": [{
        "claim_id": "AC999", "sub_question_id": "SQ1", "type": "finding",
        "text": "A fabricated claim.", "evidence_ids": ["EV999"],
        "confidence": 0.9, "confidence_basis": ["invented"],
    }]}, ensure_ascii=False), encoding="utf-8")
    result4 = execute("out4", ["--stage", "finalize", "--claims", str(bad)])
    if result4 is not None and any(c.get("judged_by") == "agent" for c in result4["claims"]):
        failures.append("invalid agent claim was accepted")

    # Empty input.
    empty = tmp / "empty"
    empty.mkdir()
    (empty / "case.json").write_text('{"case_id": "SYN-EMPTY"}', encoding="utf-8")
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
