#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end self-test for the frontier/trend package."""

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
    tmp = Path(tempfile.mkdtemp(prefix="trend-selftest-"))
    input_dir = tmp / "input"
    input_dir.mkdir()
    shutil.copy2(CASE, input_dir / "case.json")

    def execute(name):
        code, stdout, stderr = run([sys.executable, str(RUN), "--input",
                                    str(input_dir / "case.json"), "--out", str(tmp / name)])
        if code != 0:
            failures.append(f"run.py failed ({name}): {stderr or stdout}")
            return None
        return load(tmp / name / "result.json")

    result = execute("out1")
    if result is None:
        print_report(failures)
        return 1

    if result["counts"]["papers"] != 12:
        failures.append(f"expected 12 papers, got {result['counts'].get('papers')}")
    themes = {t["theme_id"]: t for t in result["themes"]}
    expected = {
        "soil-carbon": (6, "stable"),
        "machine-learning": (4, "emerging"),
        "isotope": (2, "declining"),
    }
    for tid, (n, status) in expected.items():
        if tid not in themes:
            failures.append(f"missing theme {tid}")
        elif themes[tid]["papers"] != n or themes[tid]["status"] != status:
            failures.append(f"{tid}: {themes[tid]['papers']}/{themes[tid]['status']} != {n}/{status}")
    if result["themes"][0]["theme_id"] != "soil-carbon":
        failures.append("theme order changed")
    if len(result["theme_year_counts"]) != 8:
        failures.append("expected 8 distinct years")
    if sum(row["total"] for row in result["theme_year_counts"]) != 12:
        failures.append("year table does not sum to 12")
    for row in result["theme_year_counts"]:
        if sum(int(row.get(t) or 0) for t in themes) != row["total"]:
            failures.append(f"year {row['year']} theme columns do not sum")
    ml = next((m for m in result["methods"] if m["method"] == "ml_model"), None)
    if ml is None or ml["early_count"] != 0 or ml["late_count"] != 4:
        failures.append(f"ml_model method shift wrong: {ml}")
    gap_claims = [c for c in result["claims"] if c["kind"] == "corpus_gap"]
    if not gap_claims or any("isotope" not in c["text"].lower() for c in gap_claims):
        failures.append("declining isotope theme did not produce a corpus-gap claim")
    if any(c["field_wide"] is not False for c in result["claims"]):
        failures.append("a claim is marked field-wide")
    if any("supplied corpus" not in c["scope"] for c in result["claims"]):
        failures.append("a claim lacks the supplied-corpus scope")
    if len(result["representatives"]) != 7:
        failures.append(f"expected 7 representatives, got {len(result['representatives'])}")
    if not any("earliest_in_theme" in r["criterion"] and "most_cited_in_theme" in r["criterion"]
               for r in result["representatives"]):
        failures.append("a paper serving two representative criteria was not labelled with both")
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

    result2 = execute("out2")
    if result2 is None:
        failures.append("second run failed")
    else:
        sig1 = [(t["theme_id"], t["papers"], t["status"]) for t in result["themes"]]
        sig2 = [(t["theme_id"], t["papers"], t["status"]) for t in result2["themes"]]
        if sig1 != sig2:
            failures.append("theme counts are not deterministic")
        if [c["claim_id"] for c in result["claims"]] != [c["claim_id"] for c in result2["claims"]]:
            failures.append("claim ids are not deterministic")

    empty = tmp / "empty"
    empty.mkdir()
    (empty / "case.json").write_text('{"case_id": "SYN-EMPTY", "papers": []}', encoding="utf-8")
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
