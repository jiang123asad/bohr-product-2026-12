#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end self-test for annotation organisation and retrieval."""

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
    tmp = Path(tempfile.mkdtemp(prefix="annot-selftest-"))
    input_dir = tmp / "input"
    shutil.copytree(FIXTURES, input_dir)
    shutil.copy2(CASE, input_dir / "case.json")

    def execute(case_path, out_name):
        code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(case_path),
                                    "--out", str(tmp / out_name)])
        if code != 0:
            failures.append(f"run.py failed ({out_name}): {stderr or stdout}")
            return None
        return load(tmp / out_name / "result.json")

    result = execute(input_dir / "case.json", "out1")
    if result is None:
        print_report(failures)
        return 1

    by_id = {a["annotation_id"]: a for a in result["annotations"]}
    if len(by_id) != 10:
        failures.append(f"expected 10 annotations, got {len(by_id)}")
    if by_id["A001"]["tags"] != ["soil-carbon", "machine-learning"]:
        failures.append(f"A001 tags not normalised: {by_id['A001']['tags']}")
    if by_id["A002"].get("duplicate_of") != "A001":
        failures.append("A002 (duplicate download copy) was not merged into A001")
    if by_id["A007"].get("duplicate_of") != "A006":
        failures.append("A007 note duplicate was not merged into A006")
    if by_id["A008"]["page"] is not None or "page_missing" not in by_id["A008"]["flags"]:
        failures.append("A008 missing page was not flagged")
    if len(result["duplicate_groups"]) != 2:
        failures.append(f"expected 2 duplicate groups, got {len(result['duplicate_groups'])}")

    queries = {q["query_id"]: q for q in result["queries"]}
    if [h["annotation_id"] for h in queries["Q1"]["hits"]] != ["A001", "A003"]:
        failures.append(f"Q1 tag retrieval wrong: {[h['annotation_id'] for h in queries['Q1']['hits']]}")
    if "A003" not in [h["annotation_id"] for h in queries["Q2"]["hits"]]:
        failures.append("Q2 text retrieval missed A003")
    if "A001" not in [h["annotation_id"] for h in queries["Q3"]["hits"]]:
        failures.append("Q3 concept retrieval missed the ML annotation")
    if not queries["Q4"]["no_match"] or queries["Q4"]["hits"]:
        failures.append("Q4 should be an honest no_match")
    if [h["annotation_id"] for h in queries["Q5"]["hits"]] != ["A005", "A006"]:
        failures.append(f"Q5 page-filtered retrieval wrong: {[h['annotation_id'] for h in queries['Q5']['hits']]}")
    for query in queries.values():
        for hit in query["hits"]:
            if hit["page"] != by_id[hit["annotation_id"]]["page"]:
                failures.append(f"{query['query_id']}: page anchor changed")
            if hit["locator"] != by_id[hit["annotation_id"]]["locator"]:
                failures.append(f"{query['query_id']}: locator changed")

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

    result2 = execute(input_dir / "case.json", "out2")
    if result2 is None:
        failures.append("second run failed")
    else:
        sig1 = [(q["query_id"], [h["annotation_id"] for h in q["hits"]]) for q in result["queries"]]
        sig2 = [(q["query_id"], [h["annotation_id"] for h in q["hits"]]) for q in result2["queries"]]
        if sig1 != sig2:
            failures.append("retrieval order is not deterministic")

    # CSV input path: same annotations, no inline list.
    csv_input = tmp / "csv_input"
    shutil.copytree(FIXTURES, csv_input)
    case2 = {
        "case_id": "SYN-ANNOT-CSV",
        "documents": [
            {"document_id": "paper1", "path": "papers/paper1.md", "version": 1},
            {"document_id": "paper1_copy", "path": "papers/paper1.md", "version": 1},
            {"document_id": "paper1_v2", "path": "papers/paper1_v2.md", "version": 2},
        ],
        "queries": [{"id": "Q1", "query": "ML", "mode": "tag"}],
    }
    (csv_input / "case.json").write_text(json.dumps(case2, ensure_ascii=False), encoding="utf-8")
    result_csv = execute(csv_input / "case.json", "out_csv")
    if result_csv is None:
        failures.append("CSV input run failed")
    elif len(result_csv["annotations"]) != 10 or len(result_csv["duplicate_groups"]) != 2:
        failures.append("CSV annotation input was not parsed equivalently")

    # Empty input.
    empty = tmp / "empty"
    empty.mkdir()
    (empty / "case.json").write_text('{"case_id": "SYN-EMPTY", "annotations": []}', encoding="utf-8")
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
