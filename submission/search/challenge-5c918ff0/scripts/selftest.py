#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end self-test for the federated-search Skill.

All records in ``examples/mini_case.json`` are **synthetic**. The test checks
merge counts, duplicate decisions, source-failure reporting, field coverage,
contract preservation, determinism, empty/error handling and the validator.
"""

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
    tmp = Path(tempfile.mkdtemp(prefix="federated-selftest-"))
    out1, out2 = tmp / "run1", tmp / "run2"

    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(CASE),
                                "--task", str(tmp / "none.md"), "--out", str(out1)])
    if code != 0:
        print("SELF-TEST FAIL")
        print(" - run.py failed:", stderr or stdout)
        return 1
    result = load(out1 / "result.json")

    if result.get("status") != "partial":
        failures.append(f"status {result.get('status')} != partial (one source failed, one conflicted year)")
    counts = result.get("counts", {})
    if counts.get("input_records") != 6:
        failures.append(f"input_records {counts.get('input_records')} != 6")
    if counts.get("unique_works") != 4:
        failures.append(f"unique_works {counts.get('unique_works')} != 4")
    if counts.get("duplicate_records_merged") != 2:
        failures.append(f"duplicate_records_merged {counts.get('duplicate_records_merged')} != 2")

    works = result.get("merged_records", [])
    by_members = {frozenset(w.get("record_ids", [])): w for w in works}
    g1 = next((w for k, w in by_members.items() if {"cr-1", "pm-4"} <= k), None)
    g2 = next((w for k, w in by_members.items() if {"cr-3", "oa-6"} <= k), None)
    if not g1:
        failures.append("cr-1 and pm-4 were not merged")
    else:
        if g1.get("doi") != "10.1000/syn.2024.001":
            failures.append(f"merged DOI {g1.get('doi')} != crossref DOI")
        if g1.get("venue") != "Journal of Synthetic Information Science":
            failures.append("crossref venue did not win the field priority")
        if not any(e.get("request") or e.get("query") for e in g1["field_provenance"].get("doi", [])):
            failures.append("DOI provenance lacks request/query")
    if not g2:
        failures.append("cr-3 and oa-6 were not merged by fuzzy title/author/year")

    conflict_fields = {c["field"] for c in result.get("conflicts", [])}
    if "year" not in conflict_fields:
        failures.append("2022/2023 year conflict was not reported")

    status_by_source = {s["source_db"]: s["status"] for s in result.get("source_status", [])}
    if status_by_source.get("arxiv") != "timeout":
        failures.append(f"arxiv status {status_by_source.get('arxiv')} != timeout")
    if status_by_source.get("semantic_scholar") != "permission_denied":
        failures.append(f"semantic_scholar status {status_by_source.get('semantic_scholar')} != permission_denied")
    if len(result.get("source_status", [])) != 5:
        failures.append("not all five sources are reported")

    title_cov = result.get("coverage_matrix", {}).get("by_field", {}).get("title", {})
    for failed_source in ("arxiv", "semantic_scholar"):
        if failed_source not in title_cov.get("sources_without_field", []):
            failures.append(f"coverage matrix does not mark {failed_source} as missing the title field")
    if "crossref" not in title_cov.get("sources_with_field", []):
        failures.append("coverage matrix does not credit crossref for titles")

    contract = load(CASE).get("output_contract")
    if result.get("output_contract") != contract:
        failures.append("output_contract was not preserved verbatim")
    if result.get("notes") != result.get("summary"):
        failures.append("contract alias 'notes' was not filled from the summary")

    code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input", str(CASE),
                                "--result", str(out1 / "result.json")])
    if code != 0:
        failures.append(f"validate.py failed: {stderr or stdout}")
    else:
        report = json.loads(stdout)
        if report.get("errors"):
            failures.append(f"validator errors: {report['errors']}")

    # Determinism: work order and membership must be identical.
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(CASE),
                                "--task", str(tmp / "none.md"), "--out", str(out2)])
    if code != 0:
        failures.append(f"second run failed: {stderr or stdout}")
    else:
        result2 = load(out2 / "result.json")
        sig1 = [(w["work_id"], tuple(w["record_ids"]), w.get("doi")) for w in result["merged_records"]]
        sig2 = [(w["work_id"], tuple(w["record_ids"]), w.get("doi")) for w in result2["merged_records"]]
        if sig1 != sig2:
            failures.append("merge output is not deterministic across runs")

    # Flat records with a per-record `source` field must still be grouped by source.
    flat_case = tmp / "flat.json"
    flat_case.write_text(json.dumps({
        "case_id": "synthetic-flat",
        "records": [
            {"id": "f1", "title": "Alpha study of search", "source": "db_a", "year": 2020,
             "doi": "10.1000/flat.1", "authors": ["A One"]},
            {"id": "f2", "title": "Alpha study of search", "source": "db_b", "year": 2020,
             "doi": "10.1000/flat.1", "authors": ["A One"]},
            {"id": "f3", "title": "Beta study of ranking", "source": "db_b", "year": 2021,
             "doi": "10.1000/flat.2", "authors": ["B Two"]},
        ],
    }), encoding="utf-8")
    out3 = tmp / "flat"
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(flat_case),
                                "--task", str(tmp / "none.md"), "--out", str(out3)])
    if code != 0:
        failures.append(f"flat-case run failed: {stderr or stdout}")
    else:
        flat = load(out3 / "result.json")
        if flat["counts"]["unique_works"] != 2:
            failures.append("flat records were not merged across sources")
        if {s["source_db"] for s in flat["source_status"]} != {"db_a", "db_b"}:
            failures.append("flat records were not grouped by source")

    empty_case = tmp / "empty.json"
    empty_case.write_text(json.dumps({"case_id": "synthetic-empty",
                                      "databases": [{"name": "db", "status": "ok", "records": []}]}),
                          encoding="utf-8")
    out4 = tmp / "empty"
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(empty_case),
                                "--task", str(tmp / "none.md"), "--out", str(out4)])
    if code != 0:
        failures.append(f"empty-case run failed: {stderr or stdout}")
    else:
        empty = load(out4 / "result.json")
        if empty["status"] != "empty":
            failures.append(f"empty case status {empty['status']} != empty")

    out5 = tmp / "missing"
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(tmp / "absent.json"),
                                "--task", str(tmp / "none.md"), "--out", str(out5)])
    if code != 0:
        failures.append(f"missing-case run failed: {stderr or stdout}")
    else:
        missing = load(out5 / "result.json")
        if missing["status"] != "error":
            failures.append(f"missing case status {missing['status']} != error")

    print("SELF-TEST", "PASS" if not failures else "FAIL")
    for item in failures:
        print(" -", item)
    print("artifacts:", tmp)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
