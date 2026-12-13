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
    env["PYTHONDONTWRITEBYTECODE"] = "1"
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
    if any(not c.get("relation_basis") for c in result["index"]["concepts"]):
        failures.append("concept cluster lacks auditable co-occurrence/Jaccard evidence")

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

    # Regression: Zotero/Pyzotero shapes, verbatim evidence, safe dedup,
    # deterministic ids for id-less queries, phrase ranking and AND tag filters.
    regression = tmp / "regression_input"
    regression.mkdir()
    regression_case = {
        "case_id": "SYN-ANNOT-REGRESSION",
        "documents": [{
            "document_id": "d",
            "title": "Synthetic paged source",
            "text": ("[[page 1]]\nAlpha unrelated beta is scattered. Alpha beta is exact evidence.\n"
                     "[[page 2]]\nOther source line."),
        }, {"document_id": "binary", "path": "dummy.pdf"}],
        "annotations": [
            {"id": "U1", "document_id": "d", "page": None, "quote": "same missing",
             "type": "highlight", "tags": [{"tag": "statistics"}]},
            {"id": "U2", "document_id": "d", "page": None, "quote": "same missing",
             "type": "highlight", "tags": [{"tag": "statistics"}]},
            {"id": "E1", "document_id": "d", "page": 1, "quote": "", "note": "",
             "type": "highlight"},
            {"id": "E2", "document_id": "d", "page": 1, "quote": "", "note": "",
             "type": "highlight"},
            {"id": "B001", "document_id": "d", "page": 1,
             "quote": "Alpha unrelated beta", "type": "highlight"},
            {"id": "Z001", "document_id": "d", "page": 1,
             "quote": "Alpha beta", "type": "highlight", "tags": ["ML"]},
            {"id": "N1", "document_id": "d", "page": 2,
             "quote": "Other source line.", "type": "margin_note"},
            {"id": "N2", "document_id": "d", "page": 2,
             "quote": "Other source lines.", "type": "margin_note"},
            {"key": "ZOTKEY", "version": 42, "data": {
                "itemType": "annotation", "annotationType": "highlight",
                "annotationText": "Alpha beta\n  is exact evidence.",
                "annotationComment": " original\ncomment ",
                "annotationPageLabel": "1",
                "annotationPosition": "{\"pageIndex\":0,\"rects\":[[1,2,3,4]]}",
                "annotationSortIndex": "00000|000001|00002",
                "tags": [{"tag": "Statistics"}, {"tag": "ML"}],
                "parentItem": "d",
                "url": "zotero://open-pdf/library/items/d?page=1&annotation=ZOTKEY",
            }},
            {"id": "PAGEIDX", "document_id": "d", "annotationPageLabel": "ii",
             "annotationPosition": {"pageIndex": 1, "rects": [[0, 0, 2, 2]]},
             "quote": "Other source line.", "type": "underline", "tags": ["ML"]},
            {"id": "BIN", "document_id": "binary", "page": 1,
             "quote": "not readable", "type": "highlight"},
        ],
        "queries": [
            {"query": "alpha beta", "mode": "text"},
            {"query": "ML", "mode": "tag",
             "filters": {"tags": ["Statistics", "machine learning"]}},
        ],
    }
    (regression / "dummy.pdf").write_bytes(b"%PDF-1.4\n% deliberately invalid synthetic fixture")
    (regression / "case.json").write_text(
        json.dumps(regression_case, ensure_ascii=False), encoding="utf-8")
    reg = execute(regression / "case.json", "out_regression")
    if reg is None:
        failures.append("synthetic regression run failed")
    else:
        reg_by_id = {a["annotation_id"]: a for a in reg["annotations"]}
        if len(reg_by_id) != 11 or len(reg["duplicate_groups"]) != 1:
            failures.append("unexpected regression annotation/duplicate-group count")
        if reg_by_id.get("N2", {}).get("duplicate_of") != "N1" or \
                "near_text" not in reg["duplicate_groups"][0].get("basis", []):
            failures.append("near-duplicate regression was not grouped with explicit evidence")
        for aid in ("U1", "U2"):
            if reg_by_id[aid].get("duplicate_of") or "page_missing" not in reg_by_id[aid]["flags"]:
                failures.append(f"unsafe unlocated merge or missing flag: {aid}")
        for aid in ("E1", "E2"):
            if reg_by_id[aid].get("duplicate_of") or "empty_content" not in reg_by_id[aid]["flags"]:
                failures.append(f"empty annotation merge/flag regression: {aid}")
        zot = reg_by_id.get("ZOTKEY", {})
        if zot.get("tags") != ["statistics", "machine-learning"]:
            failures.append(f"Zotero tag objects/raw-first synonyms failed: {zot.get('tags')}")
        if zot.get("quote_original") != "Alpha beta\n  is exact evidence." or \
                zot.get("note_original") != " original\ncomment ":
            failures.append("original quote/note whitespace was not preserved")
        if zot.get("anchor", {}).get("page_index") != 0 or \
                zot.get("anchor", {}).get("sort_index") != "00000|000001|00002":
            failures.append("Zotero position/sortIndex anchor was lost")
        if zot.get("evidence", {}).get("status") != "matched_page" or \
                zot.get("evidence", {}).get("source_excerpt") != "Alpha beta is exact evidence.":
            failures.append(f"source evidence was not verified verbatim: {zot.get('evidence')}")
        pidx = reg_by_id.get("PAGEIDX", {})
        if (pidx.get("page"), pidx.get("page_label"), pidx.get("page_basis")) != (2, "ii", "page_index+1"):
            failures.append(f"zero-based pageIndex fallback failed: {pidx}")
        binary = reg_by_id.get("BIN", {})
        if binary.get("evidence", {}).get("status") != "source_unavailable" or \
                "quote_not_found" in binary.get("flags", []):
            failures.append("unreadable PDF bytes were misreported as a quote mismatch")
        reg_q = {q["query_id"]: q for q in reg["queries"]}
        if sorted(reg_q) != ["Q001", "Q002"]:
            failures.append(f"id-less queries were not numbered uniquely: {sorted(reg_q)}")
        elif not reg_q["Q001"]["hits"] or reg_q["Q001"]["hits"][0]["annotation_id"] != "Z001" or \
                "phrase:exact" not in reg_q["Q001"]["hits"][0]["match_reason"]:
            failures.append("exact phrase did not outrank scattered term overlap")
        if "Q002" in reg_q and [h["annotation_id"] for h in reg_q["Q002"]["hits"]] != ["ZOTKEY"]:
            failures.append("multi-tag AND filter returned incorrect hits")
        code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input",
                                    str(regression / "case.json"), "--result",
                                    str(tmp / "out_regression" / "result.json"),
                                    "--report", str(tmp / "out_regression" / "validation.json")])
        if code != 0:
            failures.append(f"regression validate.py failed: {stderr or stdout}")

    # Repeated document ids are an explicit recoverable conflict, not a silent merge.
    conflict = tmp / "conflict_input"
    conflict.mkdir()
    conflict_case = {
        "case_id": "SYN-DOC-CONFLICT",
        "documents": [
            {"document_id": "same", "version": 1, "text": "old version"},
            {"document_id": "same", "version": 2, "text": "new version"},
        ],
        "annotations": [{"id": "C1", "document_id": "same", "page": 1,
                         "quote": "new version", "type": "highlight"}],
    }
    (conflict / "case.json").write_text(json.dumps(conflict_case), encoding="utf-8")
    conflict_result = execute(conflict / "case.json", "out_conflict")
    if conflict_result is None or conflict_result["status"] != "partial" or \
            len(conflict_result.get("document_conflicts", [])) != 1:
        failures.append("repeated document_id was not reported as a conflict")
    elif conflict_result["document_conflicts"][0]["kept_declaration"].get("version") != 2:
        failures.append("document conflict did not identify the retained declaration")
    else:
        code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input",
                                    str(conflict / "case.json"), "--result",
                                    str(tmp / "out_conflict" / "result.json"),
                                    "--report", str(tmp / "out_conflict" / "validation.json")])
        if code != 0:
            failures.append(f"document-conflict validate.py failed: {stderr or stdout}")

    # Empty input still emits every artifact and explicit per-query no_match rows.
    empty = tmp / "empty"
    empty.mkdir()
    (empty / "case.json").write_text(
        '{"case_id": "SYN-EMPTY", "annotations": [], "queries": [{"query": "nothing", "mode": "tag"}]}',
        encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(empty / "case.json"),
                                "--out", str(tmp / "empty_out")])
    empty_result = load(tmp / "empty_out" / "result.json")
    if code != 0 or empty_result["status"] != "empty":
        failures.append("empty input did not produce status=empty")
    else:
        for name in ("annotations.normalized.json", "index.json", "tag-map.csv",
                     "dedup.csv", "retrieval.csv", "retrieval.md"):
            if not (tmp / "empty_out" / name).is_file():
                failures.append(f"empty input did not emit {name}")
        if empty_result.get("queries", [{}])[0].get("query_id") != "Q001" or \
                not empty_result.get("queries", [{}])[0].get("no_match"):
            failures.append("empty input did not preserve its query as explicit no_match")
        code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input",
                                    str(empty / "case.json"), "--result",
                                    str(tmp / "empty_out" / "result.json"),
                                    "--report", str(tmp / "empty_out" / "validation.json")])
        if code != 0:
            failures.append(f"empty-state validate.py failed: {stderr or stdout}")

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
