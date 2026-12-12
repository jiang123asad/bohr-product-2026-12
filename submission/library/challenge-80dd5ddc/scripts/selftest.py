#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end self-test for source-linked QA."""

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
    tmp = Path(tempfile.mkdtemp(prefix="qa-selftest-"))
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

    answers = {a["question_id"]: a for a in result["answers"]}
    if len(answers) != 6:
        failures.append(f"expected 6 answers, got {len(answers)}")
    if "Sixteen" not in answers["Q1"]["answer"]:
        failures.append("Q1 should answer 16 jars from the final protocol")
    if answers["Q1"]["answer_sentences"][0]["source_id"] != "protocol_v2":
        failures.append("Q1 should cite protocol_v2, not the superseded protocol_v1")
    if not answers["Q2"]["evidence_conflicts"]:
        failures.append("Q2 should report the conflicting results/summary evidence")
    if not answers["Q4"]["not_in_library"]:
        failures.append("Q4 (nitrogen rate) must be not_in_library")
    if answers["Q4"]["answer_sentences"]:
        failures.append("not_in_library answer must not carry citations")
    if "Twelve" not in answers["Q5"]["answer"]:
        failures.append("Q5 should answer 12 jars from protocol v1")
    if answers["Q5"]["answer_sentences"][0]["source_id"] != "protocol_v1":
        failures.append("Q5 should cite protocol_v1")
    if answers["Q6"]["answer_sentences"][0]["source_id"] != "results":
        failures.append("Q6 should cite the results document")

    # Every answer sentence must carry quote + locator.
    for qid, answer in answers.items():
        for sentence in answer["answer_sentences"]:
            if not sentence.get("quote") or not sentence.get("locator") or not sentence.get("source_id"):
                failures.append(f"{qid}: incomplete evidence link")
    if result["output_contract"] != load(CASE)["output_contract"]:
        failures.append("output_contract not preserved verbatim")
    if "reviewer_notes" not in result["contract_compliance"]["unmapped"]:
        failures.append("unknown contract key was not reported")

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
        sig1 = [(a["question_id"], [s["locator"] for s in a["answer_sentences"]])
                for a in result["answers"]]
        sig2 = [(a["question_id"], [s["locator"] for s in a["answer_sentences"]])
                for a in result2["answers"]]
        if sig1 != sig2:
            failures.append("answer citations are not deterministic across runs")

    # Validated agent extract for Q6.
    good = answers["Q6"]["answer_sentences"][0]
    agent = tmp / "answers.json"
    agent.write_text(json.dumps({"answers": [{
        "question_id": "Q6",
        "answer_sentences": [{
            "text": "CO2 was measured with a LI-870 analyzer.",
            "source_id": good["source_id"],
            "locator": good["locator"],
            "quote": good["quote"],
        }],
    }]}, ensure_ascii=False), encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input",
                                str(input_dir / "case.json"), "--out", str(tmp / "out3"),
                                "--stage", "finalize", "--answers", str(agent)])
    if code != 0:
        failures.append(f"agent-answer run failed: {stderr or stdout}")
    else:
        answers3 = {a["question_id"]: a for a in load(tmp / "out3" / "result.json")["answers"]}
        if answers3["Q6"].get("judged_by") != "agent":
            failures.append("validated agent answer was not applied")

    # Invalid agent extract must be rejected, not silently used.
    bad = tmp / "bad_answers.json"
    bad.write_text(json.dumps({"answers": [{
        "question_id": "Q5",
        "answer_sentences": [{
            "text": "Twelve jars.",
            "source_id": "protocol_v1",
            "locator": good["locator"].replace("results", "protocol_v1"),
            "quote": "This sentence is not in the protocol.",
        }],
    }]}, ensure_ascii=False), encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input",
                                str(input_dir / "case.json"), "--out", str(tmp / "out4"),
                                "--stage", "finalize", "--answers", str(bad)])
    if code != 0:
        failures.append(f"invalid-agent-answer run crashed: {stderr or stdout}")
    else:
        answers4 = {a["question_id"]: a for a in load(tmp / "out4" / "result.json")["answers"]}
        if answers4["Q5"].get("judged_by") == "agent":
            failures.append("invalid agent quote was accepted")

    # Empty question list.
    empty = tmp / "empty"
    empty.mkdir()
    (empty / "case.json").write_text(json.dumps({
        "case_id": "SYN-EMPTY",
        "questions": [],
        "documents": [{"document_id": "d1", "text": "# Note\n\nOne sentence."}],
    }), encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(empty / "case.json"),
                                "--out", str(tmp / "empty_out")])
    if code != 0 or load(tmp / "empty_out" / "result.json")["status"] != "partial":
        failures.append("empty question list did not produce an honest partial result")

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
