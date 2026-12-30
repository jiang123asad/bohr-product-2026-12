#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end test for the bilingual terminology database."""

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
GLOSSARY = ROOT / "examples" / "glossary.md"
PROV_DIR = ROOT / "examples" / "provenance_case"
PROV_INPUT = PROV_DIR / "input.json"
PROV_TASK = PROV_DIR / "task.md"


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
    tmp = Path(tempfile.mkdtemp(prefix="terminology-selftest-"))
    out1 = tmp / "run1"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(CASE),
                                 "--task", str(TASK), "--out", str(out1),
                                 "--work", str(tmp / "work1")])
    if code != 0:
        failures.append(f"run.py failed: {stderr[-800:] or stdout[-800:]}")
        return finish(failures, tmp)
    result = load(out1 / "result.json")
    if result.get("status") != "partial":
        failures.append(f"expected status partial, got {result.get('status')}")
    stats = result.get("stats", {})
    expected = {"terms": 9, "pending": 2, "conflict_groups": 1,
                "no_attested_target": 1, "definition_missing": 1}
    for key, value in expected.items():
        if stats.get(key) != value:
            failures.append(f"stats.{key}={stats.get(key)}, expected {value}")
    terms = result.get("terms", [])
    membrane = [t for t in terms if t["source_term"] == "membrane fouling"]
    if {t["target_term"] for t in membrane} != {"膜污染", "膜结垢"}:
        failures.append(f"conflict targets wrong: {[t['target_term'] for t in membrane]}")
    if not all(t["status"] == "conflict" for t in membrane):
        failures.append("membrane fouling rows are not all flagged conflict")
    alginate = [t for t in terms if t["source_term"] == "alginate"]
    if not alginate or alginate[0]["target_term"] != "" or alginate[0]["status"] != "pending":
        failures.append("alginate should remain pending without a target")
    pending = {(p["source_term"], p["reason"]) for p in result.get("pending", [])}
    if ("alginate", "no_attested_target") not in pending:
        failures.append("alginate is not in pending.json as no_attested_target")
    if ("membrane fouling", "conflict") not in pending:
        failures.append("membrane fouling conflict is not pending")
    if "膜污染" not in (out1 / "terms.csv").read_text(encoding="utf-8"):
        failures.append("terms.csv does not contain the attested Chinese target")
    for name in ("terms.csv", "terms.json", "pending.json", "sources.json",
                 "evidence.json", "changes.json", "run-log.json", "summary.md"):
        if not (out1 / name).exists():
            failures.append(f"{name} missing")

    code, stdout, stderr = call([sys.executable, str(VALIDATE), "--input", str(CASE),
                                 "--result", str(out1 / "result.json"),
                                 "--report", str(out1 / "validation.json")])
    if code != 0:
        failures.append(f"validate.py failed: {stdout[-800:] or stderr[-800:]}")

    # input.json directory + source cards + explicit evidence + abbreviations
    out_prov = tmp / "provenance_out"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(PROV_DIR),
                                 "--task", str(PROV_TASK), "--out", str(out_prov),
                                 "--work", str(tmp / "work_prov")])
    if code != 0:
        failures.append(f"provenance case crashed: {stderr[-800:] or stdout[-800:]}")
    else:
        rp = load(out_prov / "result.json")
        sp = rp.get("stats", {})
        if sp.get("terms") != 4:
            failures.append(f"provenance terms {sp.get('terms')} != 4")
        if sp.get("pending") != 1:
            failures.append(f"provenance pending {sp.get('pending')} != 1")
        if sp.get("abbreviation_terms") != 2:
            failures.append(f"provenance abbreviation_terms {sp.get('abbreviation_terms')} != 2")
        if sp.get("source_records") != 2:
            failures.append(f"provenance source_records {sp.get('source_records')} != 2")
        if sp.get("evidence_missing") != 0:
            failures.append(f"provenance evidence_missing {sp.get('evidence_missing')} != 0")
        by_term = {t["source_term"]: t for t in rp.get("terms", [])}
        for source, abbr, full in (
                ("hydraulic retention time", "HRT", "hydraulic retention time"),
                ("transmembrane pressure", "TMP", "transmembrane pressure")):
            term = by_term.get(source, {})
            if term.get("abbreviation") != abbr or term.get("full_form") != full:
                failures.append(f"abbreviation/full form wrong for {source}: "
                                f"{term.get('abbreviation')!r}/{term.get('full_form')!r}")
            if abbr not in str(term.get("aliases", "")):
                failures.append(f"{abbr} is not listed in aliases for {source}")
        if by_term.get("alginate", {}).get("target_term") != "":
            failures.append("provenance alginate should remain without a target")
        if not all(t.get("quote_status") == "verified_source" for t in rp.get("terms", [])):
            failures.append("provenance terms do not all carry a verified source quote")
        if rp.get("coverage", {}).get("with_verified_quote") != 4:
            failures.append("provenance coverage.with_verified_quote != 4")
        for s in rp.get("literature_sources", []):
            if not s.get("local_file") or s.get("status") != "ok":
                failures.append(f"source card not linked for {s.get('source_id')}")
        for name in ("terms.csv", "terms.json", "pending.json", "sources.json",
                     "evidence.json", "changes.json", "run-log.json", "summary.md"):
            if not (out_prov / name).exists():
                failures.append(f"provenance {name} missing")
        code, stdout, stderr = call([sys.executable, str(VALIDATE), "--input", str(PROV_DIR),
                                     "--result", str(out_prov / "result.json"),
                                     "--report", str(out_prov / "validation.json")])
        if code != 0:
            failures.append(f"provenance validate.py failed: {stdout[-800:] or stderr[-800:]}")

    # document-only input: the glossary table is parsed without explicit records
    doc_dir = tmp / "doconly"
    doc_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(GLOSSARY, doc_dir / "glossary.md")
    doc_case = json.loads(CASE.read_text(encoding="utf-8"))
    doc_case.pop("terms", None)
    doc_case["case_id"] = "synthetic-terminology-doconly-001"
    (doc_dir / "case.json").write_text(json.dumps(doc_case, ensure_ascii=False), encoding="utf-8")
    out2 = tmp / "doconly_out"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(doc_dir / "case.json"),
                                 "--task", str(doc_dir / "none.md"), "--out", str(out2),
                                 "--work", str(tmp / "work2")])
    if code != 0:
        failures.append("document-only case crashed")
    else:
        r2 = load(out2 / "result.json")
        if r2.get("stats", {}).get("terms") != 3:
            failures.append(f"document-only terms {r2.get('stats', {}).get('terms')} != 3")
        if r2.get("status") not in ("ok", "partial"):
            failures.append(f"document-only status {r2.get('status')}")

    # no terms at all
    empty_dir = tmp / "empty"
    empty_dir.mkdir(parents=True, exist_ok=True)
    empty_case = json.loads(CASE.read_text(encoding="utf-8"))
    empty_case["case_id"] = "synthetic-terminology-empty-001"
    empty_case["terms"] = []
    (empty_dir / "case.json").write_text(json.dumps(empty_case, ensure_ascii=False), encoding="utf-8")
    out3 = tmp / "empty_out"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(empty_dir / "case.json"),
                                 "--task", str(empty_dir / "none.md"), "--out", str(out3),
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
