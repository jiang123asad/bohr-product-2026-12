#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end test for the defensive-language editor."""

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
    tmp = Path(tempfile.mkdtemp(prefix="defensive-edit-selftest-"))
    out1 = tmp / "run1"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(CASE),
                                 "--task", str(TASK), "--out", str(out1),
                                 "--work", str(tmp / "work1")])
    if code != 0:
        failures.append(f"run.py failed: {stderr[-800:] or stdout[-800:]}")
        return finish(failures, tmp)
    result = load(out1 / "result.json")
    revised = (out1 / "revised.md").read_text(encoding="utf-8")
    if result.get("status") != "ok":
        failures.append(f"expected status ok, got {result.get('status')}")
    for phrase in ("38%", "82%", "10 mg/L", "single synthetic feed", "may reduce"):
        if phrase not in revised:
            failures.append(f"needed content missing: {phrase}")
    for phrase in ("It is important to note", "Several unmeasured factors",
                   "should be interpreted with caution", "Further research is needed",
                   "may potentially", "also means that natural surface water"):
        if phrase in revised:
            failures.append(f"redundant content survived: {phrase}")
    if "may reduce" in revised and "may potentially" in revised:
        failures.append("double hedge not collapsed")
    counts = result.get("counts", {})
    if counts.get("keep") != 1 or counts.get("rewrite") != 1:
        failures.append(f"unexpected counts: {counts}")
    if len(result.get("rationale", [])) != 7:
        failures.append(f"rationale has {len(result.get('rationale', []))} rows, expected 7")
    if not result.get("fidelity", {}).get("ok"):
        failures.append("fidelity report is not ok")
    if result.get("fidelity", {}).get("necessary_limitations", {}).get("retained") != 1:
        failures.append("necessary limitation was not retained")

    code, stdout, stderr = call([sys.executable, str(VALIDATE), "--input", str(CASE),
                                 "--result", str(out1 / "result.json"),
                                 "--report", str(out1 / "validation.json")])
    if code != 0:
        failures.append(f"validate.py failed: {stdout[-800:] or stderr[-800:]}")

    # fidelity guard: a caveat containing a number must not be deleted
    blocked_case = json.loads(CASE.read_text(encoding="utf-8"))
    blocked_case["case_id"] = "synthetic-defensive-blocked-001"
    blocked_case["manuscript"] = ("Several factors in 3 batches may have contributed to the decline. "
                                  "The experiment used a single synthetic feed.")
    blocked_case["materials"] = []
    blocked_path = tmp / "blocked" / "case.json"
    blocked_path.parent.mkdir(parents=True, exist_ok=True)
    blocked_path.write_text(json.dumps(blocked_case, ensure_ascii=False), encoding="utf-8")
    out2 = tmp / "blocked_out"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(blocked_path),
                                 "--task", str(TASK), "--out", str(out2),
                                 "--work", str(tmp / "work2")])
    if code != 0:
        failures.append("blocked case crashed")
    else:
        r2 = load(out2 / "result.json")
        text2 = (out2 / "revised.md").read_text(encoding="utf-8")
        if "3 batches" not in text2:
            failures.append("number-bearing caveat was deleted instead of blocked")
        if r2.get("status") != "partial":
            failures.append("blocked edit did not set status partial")
        if r2.get("counts", {}).get("blocked") != 1:
            failures.append("blocked count is not 1")

    # empty manuscript
    empty_case = json.loads(CASE.read_text(encoding="utf-8"))
    empty_case["case_id"] = "synthetic-defensive-edit-empty-001"
    empty_case["manuscript"] = ""
    empty_path = tmp / "empty" / "case.json"
    empty_path.parent.mkdir(parents=True, exist_ok=True)
    empty_path.write_text(json.dumps(empty_case, ensure_ascii=False), encoding="utf-8")
    out3 = tmp / "empty_out"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(empty_path),
                                 "--task", str(TASK), "--out", str(out3),
                                 "--work", str(tmp / "work3")])
    if code != 0:
        failures.append("empty manuscript crashed")
    elif load(out3 / "result.json").get("status") != "empty":
        failures.append("empty manuscript status is not empty")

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
