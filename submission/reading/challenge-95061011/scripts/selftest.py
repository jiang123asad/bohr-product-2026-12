#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end test for the multi-paper comparison Skill.

Builds three synthetic corpus documents in a workorder: two comparable
adsorption papers with opposite directions and one photocatalysis paper with a
different material/pollutant.  Checks the matrix, comparability gating, conflict
retention, inference tagging, the single-paper branch and the validator.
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


def doc(did, title, task, material, pollutant, direction, number):
    text1 = f"We investigate {task} of {pollutant} using {material}."
    text2 = (f"The removal efficiency {direction} from {60 + number}% to {85 - number}% "
             f"(p = 0.0{number}).")
    text3 = f"We used {20 + number} samples of {material} in batch experiments."
    return {
        "source_document_id": did, "title": title, "doi": f"10.1000/synth.{did.lower()}",
        "year": 2024, "full_text": True,
        "paragraphs": [
            {"paragraph_id": "P001", "text": text1, "page": 1},
            {"paragraph_id": "P002", "text": text2, "page": 2},
            {"paragraph_id": "P003", "text": text3, "page": 2},
        ],
    }


def overrides_for(docs):
    out = {}
    for d in docs:
        did = d["source_document_id"]
        out[did] = {
            "task": {"value": "adsorption" if "adsorption" in d["title"].lower() else "photocatalysis",
                     "quote": d["paragraphs"][0]["text"], "paragraph_id": "P001"},
            "material": {"value": "activated carbon" if did != "D3" else "TiO2",
                         "quote": d["paragraphs"][2]["text"], "paragraph_id": "P003"},
            "pollutant": {"value": "methylene blue" if did != "D3" else "RhB",
                          "quote": d["paragraphs"][0]["text"], "paragraph_id": "P001"},
            "metric": {"value": "removal efficiency", "unit": "%",
                       "quote": d["paragraphs"][1]["text"], "paragraph_id": "P002"},
            "units": {"value": "%", "quote": d["paragraphs"][1]["text"], "paragraph_id": "P002"},
            "outcome": {"value": "increase" if "increased" in d["paragraphs"][1]["text"] else "decrease",
                        "quote": d["paragraphs"][1]["text"], "paragraph_id": "P002"},
        }
    return out


def run(cmd):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    failures = []
    tmp = Path(tempfile.mkdtemp(prefix="synthesis-selftest-"))
    inp, out, work = tmp / "input", tmp / "output", tmp / "work"
    inp.mkdir(); work.mkdir()
    docs = [
        doc("D1", "Adsorption of methylene blue on activated carbon", "adsorption", "activated carbon", "methylene blue", "increased", 1),
        doc("D2", "Adsorption of methylene blue on activated carbon: replicate", "adsorption", "activated carbon", "methylene blue", "decreased", 2),
        doc("D3", "Photocatalysis of RhB on TiO2", "photocatalysis", "TiO2", "RhB", "increased", 3),
    ]
    workorder = {"case_id": "synthetic-synthesis-001", "question": "Compare removal performance.",
                 "documents": docs, "fields": ["task", "metric", "units", "material", "pollutant", "outcome"],
                 "matrix_overrides": overrides_for(docs),
                 "output_contract": {"matrix": "object", "comparability": "object",
                                     "agreements": "list", "conflicts": "list", "coverage": "object"}}
    (inp / "comparison-workorder.json").write_text(json.dumps(workorder, ensure_ascii=False, indent=2), encoding="utf-8")
    (inp / "task.md").write_text("SYNTHETIC EXAMPLE - NOT A FORMAL CASE ANSWER\nCompare the supplied papers; do not pool unlike datasets or dyes.\n", encoding="utf-8")

    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp), "--out", str(out), "--work", str(work)])
    if code != 0:
        failures.append(f"run.py failed: {stderr or stdout}")
        print("SELF-TEST FAIL")
        for f in failures:
            print(" -", f)
        return 1
    result = load(out / "result.json")
    if result.get("status") != "ok":
        failures.append(f"status {result.get('status')} != ok: {result.get('summary')}")
    counts = result.get("counts") or {}
    if counts.get("documents") != 3:
        failures.append(f"documents={counts.get('documents')} != 3")
    if len(result.get("fields") or []) < 6:
        failures.append("fields missing")
    comp = result.get("comparability") or {}
    pairs = comp.get("pairs") or []
    if len(pairs) != 3:
        failures.append(f"comparability pairs={len(pairs)} != 3")
    if not any(p.get("comparable") for p in pairs):
        failures.append("D1/D2 should be comparable")
    if not any(not p.get("comparable") for p in pairs):
        failures.append("D1/D3 should not be comparable")
    if comp.get("pooling") != "not_attempted":
        failures.append("unexpected pooling status")
    if not result.get("conflicts"):
        failures.append("direction conflict not detected")
    for inf in result.get("synthesis_inferences") or []:
        if inf.get("inference") is not True or not inf.get("based_on"):
            failures.append("inference not tagged/premised")
    for f in result.get("source_findings") or []:
        if not f.get("quote") or not f.get("paragraph_id"):
            failures.append("source finding without quote/paragraph_id")
            break
    cov = result.get("coverage") or {}
    if cov.get("cell_coverage") is None:
        failures.append("coverage missing")
    if any("pool" in x.lower() and "not attempted" not in x.lower() for x in result.get("uncertainty") or []):
        pass

    code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input", str(inp), "--result", str(out / "result.json")])
    if code != 0:
        failures.append(f"validate.py failed: {stdout or stderr}")

    # single-paper branch
    inp2, out2 = tmp / "single", tmp / "single_out"
    inp2.mkdir()
    single = {"case_id": "synthetic-synthesis-single", "documents": [docs[0]],
              "matrix_overrides": {"D1": overrides_for([docs[0]])["D1"]}}
    (inp2 / "comparison-workorder.json").write_text(json.dumps(single, ensure_ascii=False), encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp2), "--out", str(out2), "--work", str(work)])
    if code != 0:
        failures.append(f"single run failed: {stderr or stdout}")
    else:
        r2 = load(out2 / "result.json")
        if r2.get("status") != "partial":
            failures.append(f"single status {r2.get('status')} != partial")
        if "single" not in (r2.get("summary") or "").lower():
            failures.append("single-paper limitation not stated")

    # empty
    inp3, out3 = tmp / "empty", tmp / "empty_out"
    inp3.mkdir()
    (inp3 / "comparison-workorder.json").write_text(json.dumps({"case_id": "empty"}), encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp3), "--out", str(out3), "--work", str(work)])
    if code != 0:
        failures.append(f"empty run failed: {stderr or stdout}")
    else:
        if load(out3 / "result.json").get("status") != "empty":
            failures.append("empty workorder did not produce status=empty")

    print("SELF-TEST", "PASS" if not failures else "FAIL")
    for f in failures:
        print(" -", f)
    print("artifacts:", tmp)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
