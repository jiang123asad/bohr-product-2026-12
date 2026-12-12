#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end test for the two-paper knowledge graph.

Two independent synthetic papers with distinct DOIs/authors, JATS paragraph ids,
shared metric concept and a conflicting abbreviation expansion. Checks per-paper
nodes/edges, null PDF pages, merge/do-not-merge records, five executed queries
and the validator.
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

MANIFEST = {
    "documents": [
        {"source_id": "paper-1", "doi": "10.1000/synthetic.p1", "title": "Synthetic adsorption paper",
         "authors": ["Alice A"], "year": 2024, "license": "CC-BY-4.0"},
        {"source_id": "paper-2", "doi": "10.1000/synthetic.p2", "title": "Synthetic photocatalysis paper",
         "authors": ["Bob B"], "year": 2025, "license": "CC-BY-4.0"},
    ]
}
MATERIAL = {
    "documents": [
        {"source_id": "paper-1", "paragraphs": [
            {"paragraph_id": "p-001", "text": "Activated carbon (AC) was used to remove methylene blue by adsorption."},
            {"paragraph_id": "p-002", "text": "Activated carbon removal efficiency increased from 60% to 85% at pH 7."},
        ]},
        {"source_id": "paper-2", "paragraphs": [
            {"paragraph_id": "p-001", "text": "Aerogel carbon (AC) was used to degrade rhodamine b by photocatalysis."},
            {"paragraph_id": "p-002", "text": "TiO2 removal efficiency decreased from 85% to 60% at pH 7."},
        ]},
    ]
}


def run(cmd):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    failures = []
    tmp = Path(tempfile.mkdtemp(prefix="kg-selftest-"))
    inp, out, work = tmp / "input", tmp / "output", tmp / "work"
    inp.mkdir(); work.mkdir()
    (inp / "corpus-manifest.json").write_text(json.dumps(MANIFEST, ensure_ascii=False, indent=2), encoding="utf-8")
    (inp / "material.json").write_text(json.dumps(MATERIAL, ensure_ascii=False, indent=2), encoding="utf-8")
    (inp / "case.json").write_text(json.dumps({"case_id": "synthetic-kg-001",
                                                "output_contract": {"graph": "object", "queries": "list"}},
                                               ensure_ascii=False), encoding="utf-8")
    (inp / "task.md").write_text("SYNTHETIC EXAMPLE - NOT A FORMAL CASE ANSWER\nBuild a two-paper evidence-bound graph and run at least three queries.\n", encoding="utf-8")

    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp), "--out", str(out), "--work", str(work)])
    if code != 0:
        failures.append(f"run failed: {stderr or stdout}")
        print("SELF-TEST FAIL")
        for f in failures:
            print(" -", f)
        return 1
    result = load(out / "result.json")
    if result.get("status") != "ok":
        failures.append(f"status {result.get('status')} != ok: {result.get('summary')}")
    if len(result.get("documents") or []) != 2:
        failures.append("documents != 2")
    docs = {d["source_id"]: d for d in result.get("documents") or []}
    if docs.get("paper-1", {}).get("doi") == docs.get("paper-2", {}).get("doi"):
        failures.append("second paper inherited the first DOI")
    if docs.get("paper-1", {}).get("title") == docs.get("paper-2", {}).get("title"):
        failures.append("second paper inherited the first title")
    nodes = result.get("nodes") or {}
    types = {n.get("type") for n in nodes.values()}
    if not {"paper", "material", "method", "metric", "conclusion"} <= types:
        failures.append(f"node types missing: {types}")
    if not any(n.get("type") == "researcher" for n in nodes.values()):
        failures.append("no researcher node")
    edges = result.get("edges") or []
    rels = {e.get("relation") for e in edges}
    if "uses_method" not in rels or "measures" not in rels:
        failures.append(f"edge relations missing: {rels}")
    for n in nodes.values():
        for e in n.get("evidence") or []:
            if e.get("page") is not None:
                failures.append(f"{n['node_id']}: non-null page")
                break
    for e in edges:
        if e.get("page") is not None:
            failures.append(f"{e.get('edge_id')}: non-null page")
            break
    if not result.get("inferred_edges"):
        failures.append("no inferred concept edges")
    if not result.get("do_not_merge"):
        failures.append("AC expansion conflict not recorded")
    if result.get("counts", {}).get("queries", 0) < 3:
        failures.append("fewer than 3 queries")
    for q in result.get("queries") or []:
        if not q.get("executed"):
            failures.append(f"{q.get('query_id')} not executed")
    if not result.get("merge_log"):
        failures.append("merge_log empty")

    code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input", str(inp), "--result", str(out / "result.json")])
    if code != 0:
        failures.append(f"validate failed: {stdout or stderr}")

    # one-paper branch
    inp2, out2 = tmp / "single", tmp / "single_out"
    inp2.mkdir()
    (inp2 / "corpus-manifest.json").write_text(json.dumps({"documents": [MANIFEST["documents"][0]]}), encoding="utf-8")
    (inp2 / "material.json").write_text(json.dumps({"documents": [MATERIAL["documents"][0]]}), encoding="utf-8")
    (inp2 / "case.json").write_text(json.dumps({"case_id": "synthetic-kg-single"}), encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp2), "--out", str(out2), "--work", str(work)])
    if code != 0:
        failures.append(f"single run failed: {stderr or stdout}")
    elif load(out2 / "result.json").get("status") != "partial":
        failures.append("single-paper status != partial")

    # empty
    inp3, out3 = tmp / "empty", tmp / "empty_out"
    inp3.mkdir()
    (inp3 / "case.json").write_text(json.dumps({"case_id": "empty-kg"}), encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp3), "--out", str(out3), "--work", str(work)])
    if code != 0:
        failures.append(f"empty run failed: {stderr or stdout}")
    elif load(out3 / "result.json").get("status") != "partial":
        failures.append("empty KG status != partial")

    print("SELF-TEST", "PASS" if not failures else "FAIL")
    for f in failures:
        print(" -", f)
    print("artifacts:", tmp)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
