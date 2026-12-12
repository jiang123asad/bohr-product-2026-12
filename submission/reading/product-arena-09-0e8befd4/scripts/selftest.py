#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end test for nanopublication extraction.

Builds a five-sentence synthetic paper, runs heuristic extraction, then supplies
three agent assertions (two valid, one with a fabricated quote, one with an
object absent from the evidence), and finally a corrected file. Checks quote
binding, rejection, JSON-LD export, quality flags and the validator.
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

TEXT = """Activated carbon increased removal efficiency from 60% to 85% at pH 7.
The increase was associated with surface area (p = 0.02).
No significant change was observed for TiO2.
We suggest that porosity may enhance adsorption.
The sample was prepared at 25 C.
"""

GOOD = [
    {"assertion": "Activated carbon increased removal efficiency from 60% to 85% at pH 7.",
     "subject": "Activated carbon", "predicate": "increases", "object": "removal efficiency",
     "quote": "Activated carbon increased removal efficiency from 60% to 85% at pH 7.",
     "paragraph_id": "p001"},
    {"assertion": "The increase was associated with surface area (p = 0.02).",
     "subject": "increase", "predicate": "associated_with", "object": "surface area",
     "quote": "The increase was associated with surface area (p = 0.02).",
     "paragraph_id": "p001"},
]
BAD = GOOD + [
    {"assertion": "A fabricated claim.",
     "subject": "Activated carbon", "predicate": "increases", "object": "removal efficiency",
     "quote": "This sentence is not in the paper.", "paragraph_id": "p001"},
    {"assertion": "Activated carbon increased TiO2.",
     "subject": "Activated carbon", "predicate": "increases", "object": "TiO2",
     "quote": "Activated carbon increased removal efficiency from 60% to 85% at pH 7.",
     "paragraph_id": "p001"},
]


def run(cmd):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    failures = []
    tmp = Path(tempfile.mkdtemp(prefix="nanopub-selftest-"))
    inp, out, work = tmp / "input", tmp / "output", tmp / "work"
    inp.mkdir(); work.mkdir()
    (inp / "paper.txt").write_text(TEXT, encoding="utf-8")
    case = {"case_id": "synthetic-nanopub-001", "source_id": "S1", "doi": "10.1000/synthetic.np",
            "title": "Synthetic nanopublication paper", "authors": ["A. Example"], "year": 2024,
            "output_contract": {"nanopublications": "list", "quality": "object"}}
    (inp / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    (inp / "task.md").write_text("SYNTHETIC EXAMPLE - NOT A FORMAL CASE ANSWER\nSplit claims, bind evidence, export JSON-LD.\n", encoding="utf-8")

    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp), "--out", str(out), "--work", str(work)])
    if code != 0:
        failures.append(f"heuristic run failed: {stderr or stdout}")
        print("SELF-TEST FAIL")
        for f in failures:
            print(" -", f)
        return 1
    auto = load(out / "result.json")
    if auto.get("status") != "partial":
        failures.append(f"heuristic status {auto.get('status')} != partial")
    if len(auto.get("assertions") or []) < 3:
        failures.append(f"heuristic assertions {len(auto.get('assertions') or [])} < 3")
    for a in auto.get("assertions") or []:
        if not a.get("evidence", {}).get("quote"):
            failures.append(f"heuristic {a.get('assertion_id')} has no quote")
            break
    if not (out / "nanopubs.jsonld").exists():
        failures.append("nanopubs.jsonld missing")

    # bad supplied file
    (work / "assertions.json").write_text(json.dumps({"assertions": BAD}, ensure_ascii=False, indent=2), encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp), "--out", str(out), "--work", str(work)])
    if code != 0:
        failures.append(f"bad supplied run failed: {stderr or stdout}")
    else:
        bad = load(out / "result.json")
        if bad.get("status") != "partial":
            failures.append(f"bad supplied status {bad.get('status')} != partial")
        if bad.get("quality", {}).get("accepted_supplied") != 3:
            failures.append(f"accepted supplied {bad.get('quality', {}).get('accepted_supplied')} != 3")
        if not bad.get("quality", {}).get("rejected_supplied"):
            failures.append("fabricated quote was not rejected")
        rej = [a for a in bad.get("assertions") or [] if a.get("status") == "rejected"]
        if not rej:
            failures.append("rejected assertion not marked")

    # good supplied file
    (work / "assertions.json").write_text(json.dumps({"assertions": GOOD}, ensure_ascii=False, indent=2), encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp), "--out", str(out), "--work", str(work)])
    if code != 0:
        failures.append(f"good supplied run failed: {stderr or stdout}")
    else:
        good = load(out / "result.json")
        if good.get("status") != "ok":
            failures.append(f"good supplied status {good.get('status')} != ok: {good.get('summary')}")
        if good.get("counts", {}).get("verified") != 2:
            failures.append(f"verified {good.get('counts', {}).get('verified')} != 2")
        ld = load(out / "nanopubs.jsonld")
        if len(ld.get("@graph") or []) != 2:
            failures.append("JSON-LD graph count != 2")
        code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input", str(inp), "--result", str(out / "result.json")])
        if code != 0:
            failures.append(f"validate failed: {stdout or stderr}")

    # empty
    inp2, out2 = tmp / "empty", tmp / "empty_out"
    inp2.mkdir()
    (inp2 / "case.json").write_text(json.dumps({"case_id": "empty-np"}), encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp2), "--out", str(out2), "--work", str(work)])
    if code != 0:
        failures.append(f"empty run failed: {stderr or stdout}")
    else:
        if load(out2 / "result.json").get("status") != "empty":
            failures.append("empty input did not produce status=empty")

    print("SELF-TEST", "PASS" if not failures else "FAIL")
    for f in failures:
        print(" -", f)
    print("artifacts:", tmp)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
