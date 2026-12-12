#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end test for the discussion-drafting Skill."""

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
    tmp = Path(tempfile.mkdtemp(prefix="defensive-draft-selftest-"))
    out1 = tmp / "run1"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(CASE),
                                 "--task", str(TASK), "--out", str(out1),
                                 "--work", str(tmp / "work1")])
    if code != 0:
        failures.append(f"run.py failed: {stderr[-800:] or stdout[-800:]}")
        return finish(failures, tmp)
    result = load(out1 / "result.json")
    draft = (out1 / "discussion.md").read_text(encoding="utf-8")
    if result.get("status") != "ok":
        failures.append(f"expected status ok, got {result.get('status')}")
    for phrase in ("38%", "82%", "single synthetic feed", "Future work should test"):
        if phrase not in draft:
            failures.append(f"needed content missing: {phrase}")
    for phrase in ("unmeasured factors", "remains to be verified"):
        if phrase in draft:
            failures.append(f"redundant/unverified content entered the draft: {phrase}")
    if len(result.get("claim_map", [])) != 5:
        failures.append(f"claim map size {len(result.get('claim_map', []))} != 5")
    if len(result.get("suppressed", [])) != 3:
        failures.append(f"suppressed size {len(result.get('suppressed', []))} != 3")
    checks = {c["id"]: c["status"] for c in result.get("checklist", [])}
    if any(status != "pass" for status in checks.values()):
        failures.append(f"checklist not all pass: {checks}")
    if len(checks) != 8:
        failures.append("checklist does not have D1-D8")

    code, stdout, stderr = call([sys.executable, str(VALIDATE), "--input", str(CASE),
                                 "--result", str(out1 / "result.json"),
                                 "--report", str(out1 / "validation.json")])
    if code != 0:
        failures.append(f"validate.py failed: {stdout[-800:] or stderr[-800:]}")

    # an agent draft that reintroduces an unsourced caveat must fail D1/D4
    bad = "## Principal findings\n\nThe flux declined by 38% within 6 h. Several factors may have contributed to this decline.\n"
    edits = tmp / "bad_draft.md"
    edits.write_text(bad, encoding="utf-8")
    out2 = tmp / "run2"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(CASE),
                                 "--task", str(TASK), "--out", str(out2),
                                 "--work", str(tmp / "work2"), "--edits", str(edits)])
    if code != 0:
        failures.append("agent-draft run failed")
    else:
        r2 = load(out2 / "result.json")
        if r2.get("status") != "partial":
            failures.append(f"unsourced agent draft status {r2.get('status')} != partial")
        failed = [c["id"] for c in r2.get("checklist", []) if c["status"] == "fail"]
        if not failed:
            failures.append("unsourced agent draft did not fail any checklist item")

    # empty records
    empty_case = json.loads(CASE.read_text(encoding="utf-8"))
    empty_case["case_id"] = "synthetic-defensive-empty-001"
    empty_case["materials"] = []
    empty_case["outline"] = []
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
