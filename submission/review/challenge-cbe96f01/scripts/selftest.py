#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end self-test for the citation/fact-check package."""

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
    tmp = Path(tempfile.mkdtemp(prefix="factcheck-selftest-"))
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

    if result["counts"] != {"claims": 8, "citations": 8, "references": 8,
                            "supported": 2, "partially_supported": 1,
                            "contradicted": 1, "not_found": 1, "unverifiable": 3,
                            "dangling_citations": 1, "uncited_references": 2,
                            "duplicate_reference_groups": 1, "retracted_references": 1}:
        failures.append(f"counts wrong: {result['counts']}")
    checks = {c["claim_id"]: c for c in result["checks"]}
    expected = {
        "K1": ("supported", "R1", "1.0"),
        "K2": ("contradicted", "R2", None),
        "K3": ("supported", "R3", None),
        "K4": ("unverifiable", "R4", None),
        "K5": ("not_found", "R5", None),
        "K6": ("unverifiable", None, None),
        "K7": ("unverifiable", "R7", None),
        "K8": ("partially_supported", "R1", None),
    }
    for cid, (status, ref, _) in expected.items():
        if cid not in checks:
            failures.append(f"missing check {cid}")
            continue
        if checks[cid]["status"] != status or (checks[cid].get("ref_id") != ref):
            failures.append(f"{cid}: {checks[cid]['status']}/{checks[cid].get('ref_id')} != {status}/{ref}")
    if checks.get("K1", {}).get("quote") != "Biochar increased soil organic carbon by 18% in a temperate field trial (p = 0.02).":
        failures.append("K1 quote is not the verbatim passage")
    if checks.get("K3", {}).get("basis") != "abstract":
        failures.append("K3 should be supported from the abstract")
    if checks.get("K6", {}).get("reason") != "reference_missing":
        failures.append("K6 should be a dangling citation")
    if checks.get("K7", {}).get("reason") != "retracted_reference":
        failures.append("K7 should be unverifiable because the reference is retracted")
    if checks.get("K5", {}).get("reason") != "outcome_mismatch":
        failures.append("K5 should be not_found via outcome mismatch")
    if checks.get("K8", {}).get("reason") != "scope_overreach":
        failures.append("K8 should be partially supported via scope overreach")
    integrity = result["integrity"]
    if integrity["uncited_references"] != ["R6", "R1b"]:
        failures.append(f"uncited refs wrong: {integrity['uncited_references']}")
    if len(integrity["dangling_citations"]) != 1:
        failures.append("dangling citation count wrong")
    if [g["member_ids"] for g in integrity["duplicate_reference_groups"]] != [["R1", "R1b"]]:
        failures.append("duplicate DOI group wrong")
    if result["status"] != "partial":
        failures.append(f"status should be partial, got {result['status']}")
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
        sig1 = [(c["claim_id"], c["status"], c.get("ref_id")) for c in result["checks"]]
        sig2 = [(c["claim_id"], c["status"], c.get("ref_id")) for c in result2["checks"]]
        if sig1 != sig2:
            failures.append("checks are not deterministic")

    empty = tmp / "empty"
    empty.mkdir()
    (empty / "case.json").write_text(
        '{"case_id": "SYN-EMPTY", "manuscript": {"text": "No citations here."}, "references": []}',
        encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(empty / "case.json"),
                                "--out", str(tmp / "empty_out")])
    if code != 0 or load(tmp / "empty_out" / "result.json")["status"] != "empty":
        failures.append("uncited manuscript did not produce status=empty")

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
