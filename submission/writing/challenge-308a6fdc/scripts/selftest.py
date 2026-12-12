#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end test for the paper-writing Skill.

All inputs are synthetic and clearly labelled.  The test covers the happy path,
determinism, the independent validator, a missing input and an empty material
set.  It prints ``SELF-TEST PASS`` only when every check succeeds.
"""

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
TASK = ROOT / "examples" / "none.md"


def call(cmd: list[str]) -> tuple[int, str, str]:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env)
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def main() -> int:
    failures: list[str] = []
    tmp = Path(tempfile.mkdtemp(prefix="paper-skill-selftest-"))
    try:
        out1, out2 = tmp / "run1", tmp / "run2"
        code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(CASE),
                                     "--task", str(TASK), "--out", str(out1),
                                     "--work", str(tmp / "work1")])
        if code != 0:
            failures.append(f"run.py failed: {stderr[-800:] or stdout[-800:]}")
            return finish(failures, tmp)
        result = load(out1 / "result.json")
        if result.get("case_id") != "synthetic-paper-001":
            failures.append("case_id was not preserved")
        if result.get("status") != "ok":
            failures.append(f"expected status ok, got {result.get('status')}")
        if not (out1 / "manuscript.md").exists():
            failures.append("manuscript.md missing")
        manuscript = (out1 / "manuscript.md").read_text(encoding="utf-8")
        for section in ("Abstract", "Introduction", "Methods", "Results",
                        "Discussion", "Conclusion"):
            if f"## {section}" not in manuscript:
                failures.append(f"section missing: {section}")
        rows = result.get("claim_ledger", [])
        if len(rows) < 15:
            failures.append(f"claim ledger too small: {len(rows)}")
        if any(r["support_status"] != "supported" for r in rows):
            failures.append("synthetic happy path should have only supported claims")
        if not result.get("number_check", {}).get("ok"):
            failures.append(f"number check failed: {result.get('number_check')}")
        if result.get("claim_counts", {}).get("supported", 0) != len(rows):
            failures.append("claim_counts do not match the ledger")
        contract = result.get("output_contract", {})
        if contract.get("language") != "en":
            failures.append("output_contract was not preserved verbatim")
        if result.get("contract_compliance", {}).get("unmapped") != ["language"]:
            failures.append(f"unexpected contract compliance: {result.get('contract_compliance')}")

        code, stdout, stderr = call([sys.executable, str(VALIDATE), "--input", str(CASE),
                                     "--result", str(out1 / "result.json"),
                                     "--report", str(out1 / "validation.json")])
        if code != 0:
            failures.append(f"validate.py failed: {stdout[-800:] or stderr[-800:]}")

        code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(CASE),
                                     "--task", str(TASK), "--out", str(out2),
                                     "--work", str(tmp / "work2")])
        if code != 0:
            failures.append("second run failed")
        else:
            m1 = (out1 / "manuscript.md").read_text(encoding="utf-8")
            m2 = (out2 / "manuscript.md").read_text(encoding="utf-8")
            if m1 != m2:
                failures.append("manuscript is not deterministic across runs")

        # missing input -> honest error, never a fabricated manuscript
        out3 = tmp / "missing"
        code, stdout, stderr = call([sys.executable, str(RUN),
                                     "--input", str(tmp / "does-not-exist.json"),
                                     "--task", str(TASK), "--out", str(out3),
                                     "--work", str(tmp / "work3")])
        if code != 0:
            failures.append("missing input should not crash run.py")
        else:
            r3 = load(out3 / "result.json")
            if r3.get("status") != "error":
                failures.append(f"missing input status {r3.get('status')} != error")

        # empty materials -> empty status, no invented content
        empty_case = json.loads(CASE.read_text(encoding="utf-8"))
        empty_case["case_id"] = "synthetic-empty-001"
        empty_case["materials"] = []
        empty_path = tmp / "empty_case.json"
        empty_path.write_text(json.dumps(empty_case, ensure_ascii=False), encoding="utf-8")
        out4 = tmp / "empty"
        code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(empty_path),
                                     "--task", str(TASK), "--out", str(out4),
                                     "--work", str(tmp / "work4")])
        if code != 0:
            failures.append("empty case crashed")
        else:
            r4 = load(out4 / "result.json")
            if r4.get("status") != "empty":
                failures.append(f"empty materials status {r4.get('status')} != empty")
    finally:
        pass
    return finish(failures, tmp)


def finish(failures: list[str], tmp: Path) -> int:
    print("SELF-TEST", "PASS" if not failures else "FAIL")
    for item in failures:
        print(" -", item)
    print("artifacts:", tmp)
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
