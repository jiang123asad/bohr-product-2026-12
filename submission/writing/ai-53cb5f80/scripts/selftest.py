#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end test for the contextual AI-feature triage Skill."""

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
TASK = ROOT / "examples" / "none.md"


def call(cmd):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=env)
    return p.returncode, p.stdout or "", p.stderr or ""


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def main():
    failures = []
    tmp = Path(tempfile.mkdtemp(prefix="ai-triage-selftest-"))
    out1 = tmp / "run1"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(CASE),
                                 "--task", str(TASK), "--out", str(out1),
                                 "--work", str(tmp / "work1")])
    if code != 0:
        failures.append(f"run.py failed: {stderr[-800:] or stdout[-800:]}")
        return finish(failures, tmp)
    result = load(out1 / "result.json")
    if result.get("status") != "ok":
        failures.append(f"expected status ok, got {result.get('status')}")
    counts = result.get("counts", {})
    if (counts.get("must_fix"), counts.get("optional"), counts.get("preserve")) != (7, 1, 4):
        failures.append(f"unexpected counts: {counts}")
    by_id = {d["candidate_id"]: d for d in result.get("decisions", [])}
    expectations = {
        "C01": "must_fix", "C02": "must_fix", "C03": "must_fix",
        "C04": "preserve", "C05": "must_fix", "C06": "must_fix",
        "C07": "must_fix", "C08": "preserve", "C09": "preserve",
        "C10": "optional", "C11": "preserve", "C12": "must_fix",
    }
    for cid, decision in expectations.items():
        row = by_id.get(cid)
        if not row:
            failures.append(f"missing decision for {cid}")
        elif row["decision"] != decision:
            failures.append(f"{cid}: {row['decision']} != {decision}")
        elif row["binary_verdict"] != {"must_fix": "revise", "optional": "author_choice",
                                       "preserve": "keep"}[decision]:
            failures.append(f"{cid}: binary verdict mismatch")
    if len(result.get("candidates", [])) != 12:
        failures.append("candidate coverage is not 12")
    if (out1 / "edited_manuscript.md").exists():
        failures.append("the triage Skill must not produce a rewritten manuscript")
    if not (out1 / "decision_table.md").exists():
        failures.append("decision_table.md missing")
    if not (out1 / "decision_table.csv").exists():
        failures.append("decision_table.csv missing")

    code, stdout, stderr = call([sys.executable, str(VALIDATE), "--input", str(CASE),
                                 "--result", str(out1 / "result.json"),
                                 "--report", str(out1 / "validation.json")])
    if code != 0:
        failures.append(f"validate.py failed: {stdout[-800:] or stderr[-800:]}")

    # determinism
    out2 = tmp / "run2"
    call([sys.executable, str(RUN), "--input", str(CASE), "--task", str(TASK),
          "--out", str(out2), "--work", str(tmp / "work2")])
    a = [(d["candidate_id"], d["decision"]) for d in load(out1 / "result.json")["decisions"]]
    b = [(d["candidate_id"], d["decision"]) for d in load(out2 / "result.json")["decisions"]]
    if a != b:
        failures.append("decisions are not deterministic")

    # empty candidates
    empty_case = json.loads(CASE.read_text(encoding="utf-8"))
    empty_case["case_id"] = "synthetic-triage-empty-001"
    empty_case["candidates"] = []
    empty_path = tmp / "empty" / "case.json"
    empty_path.parent.mkdir(parents=True, exist_ok=True)
    empty_path.write_text(json.dumps(empty_case, ensure_ascii=False), encoding="utf-8")
    out3 = tmp / "empty_out"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(empty_path),
                                 "--task", str(TASK), "--out", str(out3),
                                 "--work", str(tmp / "work3")])
    if code != 0:
        failures.append("empty candidates crashed")
    elif load(out3 / "result.json").get("status") != "empty":
        failures.append("empty candidates status is not empty")

    # missing input
    out4 = tmp / "missing"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(tmp / "nope.json"),
                                 "--task", str(TASK), "--out", str(out4),
                                 "--work", str(tmp / "work4")])
    if code != 0:
        failures.append("missing input crashed")
    elif load(out4 / "result.json").get("status") != "error":
        failures.append("missing input status is not error")

    return finish(failures, tmp)


def finish(failures, tmp):
    print("SELF-TEST", "PASS" if not failures else "FAIL")
    for item in failures:
        print(" -", item)
    print("artifacts:", tmp)
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
