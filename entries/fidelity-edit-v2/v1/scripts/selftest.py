#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end test for the AI-like prose editor."""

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
    tmp = Path(tempfile.mkdtemp(prefix="ai-edit-selftest-"))
    out1 = tmp / "run1"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(CASE),
                                 "--task", str(TASK), "--out", str(out1),
                                 "--work", str(tmp / "work1")])
    if code != 0:
        failures.append(f"run.py failed: {stderr[-800:] or stdout[-800:]}")
        return finish(failures, tmp)
    result = load(out1 / "result.json")
    edited = (out1 / "edited_manuscript.md").read_text(encoding="utf-8")
    if result.get("status") != "partial":
        failures.append(f"expected partial (one flagged triad), got {result.get('status')}")
    for phrase in ("Moreover,", "In recent years,", "It is important to note that", "may potentially"):
        if phrase in edited:
            failures.append(f"unrewritten phrase remains: {phrase}")
    for phrase in ("may recover 82%", "rather than pressure drift", "clarifies membrane fouling"):
        if phrase not in edited:
            failures.append(f"expected rewrite missing: {phrase}")
    if "for for" in edited:
        failures.append("duplicated preposition after rewrite")
    rows = result.get("feature_ledger", [])
    if len(rows) < 10:
        failures.append(f"too few features detected: {len(rows)}")
    ids = [r["feature_id"] for r in rows]
    if len(ids) != len(set(ids)):
        failures.append("feature ids are not unique")
    actions = {r["action"] for r in rows}
    if not {"rewrite", "delete", "flag"} <= actions:
        failures.append(f"missing action kinds: {actions}")
    if result.get("coverage", {}).get("features") != len(rows):
        failures.append("coverage does not match ledger")
    if result.get("fidelity", {}).get("numbers", {}).get("before") != 3:
        failures.append("number count changed in fidelity report")
    if not (out1 / "edit_diff.patch").exists():
        failures.append("edit_diff.patch missing")
    if not result.get("diff_text"):
        failures.append("diff_text is empty")

    code, stdout, stderr = call([sys.executable, str(VALIDATE), "--input", str(CASE),
                                 "--result", str(out1 / "result.json"),
                                 "--report", str(out1 / "validation.json")])
    if code != 0:
        failures.append(f"validate.py failed: {stdout[-800:] or stderr[-800:]}")

    # agent override: preserve the flagged triad -> no author decision remains
    edits = {"features": {"F0004": {"action": "keep", "note": "author keeps the triad"}}}
    edits_path = tmp / "edits.json"
    edits_path.write_text(json.dumps(edits, ensure_ascii=False), encoding="utf-8")
    out2 = tmp / "run2"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(CASE),
                                 "--task", str(TASK), "--out", str(out2),
                                 "--work", str(tmp / "work2"), "--edits", str(edits_path)])
    if code != 0:
        failures.append("override run failed")
    else:
        r2 = load(out2 / "result.json")
        if r2.get("status") != "ok":
            failures.append(f"override run status {r2.get('status')} != ok")
        kept = [r for r in r2.get("feature_ledger", []) if r["feature_id"] == "F0004"]
        if not kept or kept[0]["action"] != "keep":
            failures.append("agent keep override was not applied")

    # empty input
    empty_case = json.loads(CASE.read_text(encoding="utf-8"))
    empty_case["case_id"] = "synthetic-ai-empty-001"
    empty_case["manuscript"] = ""
    empty_case["targets"] = []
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

    # synthetic docx: numbered E-labels + yellow highlight + read-only context
    docx_case = tmp / "docx_case"
    docx_case.mkdir(parents=True, exist_ok=True)
    write_docx(docx_case / "synthetic.docx", [
        [("E01 Moreover, this system plays a crucial role in improving efficiency by 25%.", False)],
        [("E02 The approach ", False), ("may potentially", True), (" reduce cost.", False)],
        [("Context paragraph outside the edit scope must stay verbatim.", False)],
        [("In recent years, the method has been used widely.", True)],
    ])
    (docx_case / "case.json").write_text(json.dumps(
        {"case_id": "synthetic-docx-001", "language": "en"}, ensure_ascii=False),
        encoding="utf-8")
    out5 = tmp / "docx_out"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(docx_case / "case.json"),
                                 "--task", str(TASK), "--out", str(out5),
                                 "--work", str(tmp / "work5")])
    if code != 0:
        failures.append(f"docx case crashed: {stderr[-500:] or stdout[-500:]}")
    else:
        r5 = load(out5 / "result.json")
        ids5 = [t["id"] for t in r5.get("targets", [])]
        sources5 = [t["source"] for t in r5.get("targets", [])]
        if ids5 != ["E01", "E02", "E03"]:
            failures.append(f"docx target ids {ids5} != ['E01', 'E02', 'E03']")
        if sources5 != ["docx_label", "docx_label", "docx_highlight"]:
            failures.append(f"docx target sources {sources5}")
        edited5 = (out5 / "edited_manuscript.md").read_text(encoding="utf-8")
        if "E01 This system contributes to improving efficiency by 25%." not in edited5:
            failures.append("docx E01 label prefix or rewrite lost")
        if "E02 The approach may reduce cost." not in edited5:
            failures.append("docx E02 whole-paragraph rewrite missing")
        if "Context paragraph outside the edit scope must stay verbatim." not in edited5:
            failures.append("docx read-only context paragraph changed")
        if not r5.get("scope_check", {}).get("locked_scope_ok"):
            failures.append("docx scope check not ok")
        code, stdout, stderr = call([sys.executable, str(VALIDATE),
                                     "--input", str(docx_case / "case.json"),
                                     "--result", str(out5 / "result.json")])
        if code != 0:
            failures.append(f"docx validate failed: {stdout[-500:] or stderr[-500:]}")
        # locked target from config is preserved verbatim
        locked_dir = tmp / "docx_locked"
        locked_dir.mkdir(parents=True, exist_ok=True)
        write_docx(locked_dir / "synthetic.docx", [
            [("E01 Moreover, this system plays a crucial role in improving efficiency by 25%.", False)],
            [("E02 The approach ", False), ("may potentially", True), (" reduce cost.", False)],
        ])
        (locked_dir / "case.json").write_text(json.dumps(
            {"case_id": "synthetic-docx-locked-001",
             "config": {"locked_targets": ["E01"], "author_requirements": ["keep E01"]}},
            ensure_ascii=False), encoding="utf-8")
        out6 = tmp / "docx_locked_out"
        code, stdout, stderr = call([sys.executable, str(RUN),
                                     "--input", str(locked_dir / "case.json"),
                                     "--task", str(TASK), "--out", str(out6),
                                     "--work", str(tmp / "work6")])
        if code != 0:
            failures.append("docx locked case crashed")
        else:
            r6 = load(out6 / "result.json")
            edited6 = (out6 / "edited_manuscript.md").read_text(encoding="utf-8")
            if "E01 Moreover, this system plays a crucial role in improving efficiency by 25%." not in edited6:
                failures.append("locked docx E01 was changed")
            if not r6.get("targets", [{}])[0].get("locked"):
                failures.append("docx locked target flag missing")
            if r6.get("config_used", {}).get("locked_scope") != ["E01"]:
                failures.append("config_used does not record the locked target")

    return finish(failures, tmp)


def write_docx(path, paragraphs):
    """Write a minimal docx with text runs and optional yellow highlights."""
    import zipfile
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = []
    for runs in paragraphs:
        chunks = []
        for text, highlighted in runs:
            safe = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            rpr = '<w:rPr><w:highlight w:val="yellow"/></w:rPr>' if highlighted else ""
            chunks.append(f'<w:r>{rpr}<w:t xml:space="preserve">{safe}</w:t></w:r>')
        body.append("<w:p>" + "".join(chunks) + "</w:p>")
    xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           f'<w:document xmlns:w="{ns}"><w:body>' + "".join(body) + "</w:body></w:document>")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", xml)


def finish(failures, tmp):
    print("SELF-TEST", "PASS" if not failures else "FAIL")
    for item in failures:
        print(" -", item)
    print("artifacts:", tmp)
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
