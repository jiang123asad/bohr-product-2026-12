#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end test for the AI-like prose editor."""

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
    tmp = Path(tempfile.mkdtemp(prefix="ai-edit-selftest-"))
    out1 = tmp / "run1"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(CASE),
                                 "--task", str(TASK), "--out", str(out1),
                                 "--work", str(tmp / "work1")])
    if code != 0:
        failures.append(f"run.py failed: {stderr[-800:] or stdout[-800:]}")
        return finish(failures, tmp)
    result = load(out1 / "result.json")
    edited = (out1 / "edited_manuscript.md").read_text(encoding="utf-8")
    if result.get("status") != "partial":
        failures.append(f"expected partial (one flagged triad), got {result.get('status')}")
    for phrase in ("Moreover,", "In recent years,", "It is important to note that", "may potentially"):
        if phrase in edited:
            failures.append(f"unrewritten phrase remains: {phrase}")
    for phrase in ("may recover 82%", "rather than pressure drift", "clarifies membrane fouling"):
        if phrase not in edited:
            failures.append(f"expected rewrite missing: {phrase}")
    if "for for" in edited:
        failures.append("duplicated preposition after rewrite")
    rows = result.get("feature_ledger", [])
    if len(rows) < 10:
        failures.append(f"too few features detected: {len(rows)}")
    ids = [r["feature_id"] for r in rows]
    if len(ids) != len(set(ids)):
        failures.append("feature ids are not unique")
    actions = {r["action"] for r in rows}
    if not {"rewrite", "delete", "flag"} <= actions:
        failures.append(f"missing action kinds: {actions}")
    if result.get("coverage", {}).get("features") != len(rows):
        failures.append("coverage does not match ledger")
    if result.get("fidelity", {}).get("numbers", {}).get("before") != 3:
        failures.append("number count changed in fidelity report")
    if not (out1 / "edit_diff.patch").exists():
        failures.append("edit_diff.patch missing")
    if not result.get("diff_text"):
        failures.append("diff_text is empty")

    code, stdout, stderr = call([sys.executable, str(VALIDATE), "--input", str(CASE),
                                 "--result", str(out1 / "result.json"),
                                 "--report", str(out1 / "validation.json")])
    if code != 0:
        failures.append(f"validate.py failed: {stdout[-800:] or stderr[-800:]}")

    # agent override: preserve the flagged triad -> no author decision remains
    edits = {"features": {"F0004": {"action": "keep", "note": "author keeps the triad"}}}
    edits_path = tmp / "edits.json"
    edits_path.write_text(json.dumps(edits, ensure_ascii=False), encoding="utf-8")
    out2 = tmp / "run2"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(CASE),
                                 "--task", str(TASK), "--out", str(out2),
                                 "--work", str(tmp / "work2"), "--edits", str(edits_path)])
    if code != 0:
        failures.append("override run failed")
    else:
        r2 = load(out2 / "result.json")
        if r2.get("status") != "ok":
            failures.append(f"override run status {r2.get('status')} != ok")
        kept = [r for r in r2.get("feature_ledger", []) if r["feature_id"] == "F0004"]
        if not kept or kept[0]["action"] != "keep":
            failures.append("agent keep override was not applied")

    # empty input
    empty_case = json.loads(CASE.read_text(encoding="utf-8"))
    empty_case["case_id"] = "synthetic-ai-empty-001"
    empty_case["manuscript"] = ""
    empty_case["targets"] = []
    empty_path = tmp / "empty" / "case.json"
    empty_path.parent.mkdir(parents=True, exist_ok=True)
    empty_path.write_text(json.dumps(empty_case, ensure_ascii=False), encoding="utf-8")
    out3 = tmp / "empty_out"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(empty_path),
                                 "--task", str(TASK), "--out", str(out3),
                                 "--work", str(tmp / "work3")])
    if code != 0:
        failures.append("empty case crashed")
    elif load(out3 / "result.json").get("status") != "empty":
        failures.append("empty case status is not empty")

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
