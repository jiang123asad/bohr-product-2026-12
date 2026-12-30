#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end self-test for the cross-section consistency package."""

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
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env)
    return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    failures = []
    tmp = Path(tempfile.mkdtemp(prefix="consistency-selftest-"))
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

    if result["counts"] != {"sections_present": 5, "sections_missing": 0,
                            "claims": 8, "issues": 10, "high": 7,
                            "medium": 3, "low": 0, "checks": 4}:
        failures.append(f"counts wrong: {result['counts']}")
    if result["overall"] != "high" or result["status"] != "partial":
        failures.append(f"overall/status {result['overall']}/{result['status']}")
    if sorted(result["missing_sections"]):
        failures.append("no section should be missing")
    types = [i["type"] for i in result["issues"]]
    expected_types = {"inconsistent_number": 1, "number_not_in_results": 1,
                      "scope_contradiction": 1, "overgeneralization": 1,
                      "policy_overreach": 1, "certainty_overclaim": 1,
                      "causal_language": 2, "unmeasured_outcome": 2}
    for itype, count in expected_types.items():
        if types.count(itype) != count:
            failures.append(f"{itype}: {types.count(itype)} != {count}")
    first = result["issues"][0]
    if first["type"] != "inconsistent_number" or "18%" not in first["quotes"][0]["text"] \
            or "15%" not in first["quotes"][1]["text"]:
        failures.append("first issue is not the 18% vs 15% inconsistency")
    checks = {c["check"]: c["status"] for c in result["checks"]}
    if checks.get("abstract_results_numbers") != "fail":
        failures.append("abstract/results number check should fail")
    if checks.get("section_presence") != "pass":
        failures.append("section presence check should pass")
    if result["output_contract"] != load(input_dir / "mini_case.json")["output_contract"]:
        failures.append("output_contract not preserved verbatim")
    if result["contract_compliance"]["unmapped"] != ["reviewer_notes"]:
        failures.append(f"unexpected unmapped keys: {result['contract_compliance']}")
    if result.get("report") != result.get("issues"):
        failures.append("contract alias 'report' was not materialised with the issue list")
    if len(result.get("claim_evidence") or []) != 5:
        failures.append("synthetic claim-evidence ledger should contain 5 summary links")
    if not result.get("evidence"):
        failures.append("evidence array is empty")

    code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input",
                                str(input_dir / "mini_case.json"), "--result",
                                str(tmp / "out1" / "result.json"),
                                "--report", str(tmp / "out1" / "validation.json")])
    if code != 0:
        failures.append(f"validate.py failed: {stderr or stdout}")
    validated = load(tmp / "out1" / "result.json")
    if not validated.get("validation", {}).get("ok"):
        failures.append("validator did not record validation.ok=true in result.json")

    result2 = execute("out2")
    if result2 is None:
        failures.append("second run failed")
    else:
        sig1 = [(i["issue_id"], i["type"], i["severity"], i["quotes"][0]["locator"] if i["quotes"] else None)
                for i in result["issues"]]
        sig2 = [(i["issue_id"], i["type"], i["severity"], i["quotes"][0]["locator"] if i["quotes"] else None)
                for i in result2["issues"]]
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

    clean_dir = tmp / "clean_input"
    clean_dir.mkdir()
    shutil.copy2(EXAMPLES / "mini_clean_case.json", clean_dir / "mini_clean_case.json")
    shutil.copytree(EXAMPLES / "fixtures", clean_dir / "fixtures")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input",
                                str(clean_dir / "mini_clean_case.json"),
                                "--out", str(tmp / "clean_out")])
    if code != 0:
        failures.append(f"clean control run failed: {stderr or stdout}")
    else:
        clean = load(tmp / "clean_out" / "result.json")
        if clean.get("status") != "ok" or clean.get("issues"):
            failures.append(f"clean control should have status=ok and no issues: {clean.get('status')}")
        if clean.get("overall") != "none" or clean.get("review_gaps"):
            failures.append("clean control should have overall=none and no review gaps")
        if not clean.get("aims") or clean["aims"][0].get("status") != "addressed":
            failures.append("clean control aim was not marked addressed")
        code2, stdout2, stderr2 = run([sys.executable, str(VALIDATE), "--input",
                                       str(clean_dir / "mini_clean_case.json"),
                                       "--result", str(tmp / "clean_out" / "result.json")])
        if code2 != 0:
            failures.append(f"clean control validation failed: {stderr2 or stdout2}")

    adv_dir = tmp / "adv_input"
    adv_dir.mkdir()
    (adv_dir / "manuscript.md").write_text(
        "# Abstract\n\nAmong 120 adults, treatment reduced mortality by 12%. "
        "Treatment significantly increased survival at 30 days. The effect was proven in all patients.\n\n"
        "# Introduction\n\nWe aimed to test whether treatment reduces mortality in adults.\n\n"
        "# Methods\n\nWe conducted a randomized trial and enrolled 120 adults.\n\n"
        "# Results\n\nAmong 100 adults, treatment increased mortality by 8% (p = 0.12). "
        "Survival was higher in the treatment group (p = 0.12).\n\n"
        "# Discussion\n\nThe mortality increase was consistent with prior work. "
        "Treatment drives mortality through an unknown pathway.\n\n"
        "# Conclusion\n\nTreatment should be given to all patients because it universally reduces mortality.\n",
        encoding="utf-8")
    adv_case = {
        "case_id": "SYN-ADV-SELFTEST", "manuscript": {"title": "Synthetic adversarial",
                                                       "path": "manuscript.md"},
        "output_contract": {"report": "report", "findings": "findings", "evidence": "evidence",
                            "custom_note": "unknown key kept as null"},
    }
    (adv_dir / "case.json").write_text(json.dumps(adv_case, ensure_ascii=False), encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(adv_dir / "case.json"),
                                "--out", str(tmp / "adv_out")])
    if code != 0:
        failures.append(f"adversarial run failed: {stderr or stdout}")
    else:
        adv = load(tmp / "adv_out" / "result.json")
        adv_types = {item["type"] for item in adv.get("issues", [])}
        for expected in ("inconsistent_number", "direction_mismatch",
                         "statistical_inconsistency", "sample_size_mismatch",
                         "policy_overreach", "overgeneralization"):
            if expected not in adv_types:
                failures.append(f"adversarial case did not detect {expected}")
        if adv.get("findings") != adv.get("issues") or "custom_note" not in adv:
            failures.append("contract aliases/custom key were not materialised")
        if adv.get("contract_compliance", {}).get("complete") is not True:
            failures.append("contract completeness flag should be true when every key exists")
        code2, stdout2, stderr2 = run([sys.executable, str(VALIDATE), "--input",
                                       str(adv_dir / "case.json"),
                                       "--result", str(tmp / "adv_out" / "result.json")])
        if code2 != 0:
            failures.append(f"adversarial validation failed: {stderr2 or stdout2}")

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
