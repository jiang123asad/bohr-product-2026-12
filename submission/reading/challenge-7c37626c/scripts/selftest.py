#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end test for equation extraction and verification.

Creates JATS/MathML formulas, a text paragraph defining symbols, a PDF with one
display line, dimensional/numeric/limit checks and one deliberately wrong check.
Also tests the no-formula branch required by the challenge.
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

XML = """<?xml version="1.0" encoding="UTF-8"?>
<article xmlns:mml="http://www.w3.org/1998/Math/MathML">
  <p>where F is force in N, m is mass in kg, a is acceleration in m/s^2, E is energy in J,
     c is speed in m/s, v is velocity in m/s, d is distance in m, and t is time in s.</p>
  <disp-formula id="eq-F"><label>(1)</label>
    <mml:math><mml:mi>F</mml:mi><mml:mo>=</mml:mo><mml:mi>m</mml:mi><mml:mo>&#x00B7;</mml:mo><mml:mi>a</mml:mi></mml:math>
  </disp-formula>
  <disp-formula id="eq-E"><label>(2)</label>
    <mml:math><mml:mi>E</mml:mi><mml:mo>=</mml:mo><mml:mi>m</mml:mi><mml:msup><mml:mi>c</mml:mi><mml:mn>2</mml:mn></mml:msup></mml:math>
  </disp-formula>
  <disp-formula id="eq-v"><label>(3)</label>
    <mml:math><mml:mi>v</mml:mi><mml:mo>=</mml:mo><mml:mfrac><mml:mi>d</mml:mi><mml:mi>t</mml:mi></mml:mfrac></mml:math>
  </disp-formula>
</article>
"""

CHECKS = [
    {"id": "dim-F", "type": "dimension", "equation_id": "eq-F", "lhs": "F", "rhs": "m*a",
     "symbol_units": {"F": "N", "m": "kg", "a": "m/s^2"}},
    {"id": "dim-E", "type": "dimension", "equation_id": "eq-E", "lhs": "E", "rhs": "m*c^2",
     "symbol_units": {"E": "J", "m": "kg", "c": "m/s"}},
    {"id": "num-F", "type": "numeric", "equation_id": "eq-F", "expression": "m*a",
     "values": {"m": 2, "a": 5}, "expected": 10, "tolerance": 1e-9},
    {"id": "lim-sinc", "type": "limit", "expression": "sin(x)/x", "symbol": "x", "point": 0, "expected": 1},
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
    tmp = Path(tempfile.mkdtemp(prefix="equations-selftest-"))
    inp, out, work = tmp / "input", tmp / "output", tmp / "work"
    (inp / "artifacts").mkdir(parents=True); work.mkdir()
    (inp / "artifacts" / "source-formulas.xml").write_text(XML, encoding="utf-8")
    case = {"case_id": "synthetic-equations-001", "checks": CHECKS,
            "output_contract": {"equations": "list", "symbols": "object", "checks": "object"},
            "equations": []}
    (inp / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    (inp / "task.md").write_text("SYNTHETIC EXAMPLE - NOT A FORMAL CASE ANSWER\nExtract formulas, ground symbols, run consistency checks.\n", encoding="utf-8")

    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp), "--out", str(out), "--work", str(work)])
    if code != 0:
        failures.append(f"run failed: {stderr or stdout}")
        print("SELF-TEST FAIL")
        for f in failures:
            print(" -", f)
        return 1
    result = load(out / "result.json")
    if len(result.get("equations") or []) != 3:
        failures.append(f"equations={len(result.get('equations') or [])} != 3")
    ids = {e["equation_id"] for e in result.get("equations") or []}
    if not {"eq-F", "eq-E", "eq-v"} <= ids:
        failures.append(f"equation ids {ids} missing expected")
    latex = {e["equation_id"]: e["latex"] for e in result.get("equations") or []}
    if "\\frac{d}{t}" not in latex.get("eq-v", ""):
        failures.append(f"fraction not rendered: {latex.get('eq-v')}")
    if "^{2}" not in latex.get("eq-E", ""):
        failures.append(f"superscript not rendered: {latex.get('eq-E')}")
    syms = result.get("symbols") or {}
    if not {"F", "m", "a", "E", "c", "v", "d", "t"} <= set(syms):
        failures.append(f"symbols missing: {set(syms)}")
    if syms.get("F", {}).get("origin") != "explicit":
        failures.append("F definition not explicit")
    if syms.get("F", {}).get("unit") != "N":
        failures.append(f"F unit {syms.get('F', {}).get('unit')} != N")
    ver = result.get("verification") or {}
    statuses = {c["check_id"]: c["status"] for c in ver.get("checks") or []}
    for cid in ("dim-F", "dim-E", "num-F", "lim-sinc"):
        if statuses.get(cid) != "pass":
            failures.append(f"{cid} status {statuses.get(cid)} != pass")
    if ver.get("proof_claimed") is not False:
        failures.append("proof was claimed")
    if result.get("status") != "ok":
        failures.append(f"good status {result.get('status')} != ok")

    # deliberately wrong numeric check
    bad = dict(case); bad["checks"] = CHECKS + [
        {"id": "bad-num", "type": "numeric", "equation_id": "eq-F", "expression": "m*a",
         "values": {"m": 2, "a": 5}, "expected": 11, "tolerance": 1e-9}]
    (inp / "case.json").write_text(json.dumps(bad, ensure_ascii=False, indent=2), encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp), "--out", str(out), "--work", str(work)])
    if code != 0:
        failures.append(f"bad-check run failed: {stderr or stdout}")
    else:
        br = load(out / "result.json")
        bs = {c["check_id"]: c["status"] for c in (br.get("verification") or {}).get("checks") or []}
        if bs.get("bad-num") != "fail":
            failures.append(f"bad-num status {bs.get('bad-num')} != fail")
        if br.get("status") != "partial":
            failures.append(f"bad-check status {br.get('status')} != partial")

    # restore good, validate
    (inp / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp), "--out", str(out), "--work", str(work)])
    if code != 0:
        failures.append(f"restore run failed: {stderr or stdout}")
    code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input", str(inp), "--result", str(out / "result.json")])
    if code != 0:
        failures.append(f"validate failed: {stdout or stderr}")

    # PDF reconstruction
    try:
        import pymupdf
        pinp, pout = tmp / "pdf", tmp / "pdf_out"
        pinp.mkdir()
        doc = pymupdf.open(); page = doc.new_page(); page.insert_text((180, 300), "F = m a", fontsize=16)
        doc.save(pinp / "paper.pdf"); doc.close()
        (pinp / "case.json").write_text(json.dumps({"case_id": "synthetic-pdf-eq"}), encoding="utf-8")
        code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(pinp), "--out", str(pout), "--work", str(work)])
        if code != 0:
            failures.append(f"pdf run failed: {stderr or stdout}")
        else:
            pr = load(pout / "result.json")
            if not pr.get("equations"):
                failures.append("PDF equation not detected")
            elif pr["equations"][0]["origin"] != "pdf_text_reconstruction":
                failures.append("PDF equation origin mismatch")
    except Exception as exc:
        failures.append(f"PDF branch setup failed: {exc}")

    # no formula representation
    ninp, nout = tmp / "none", tmp / "none_out"
    ninp.mkdir()
    (ninp / "case.json").write_text(json.dumps({"case_id": "synthetic-no-formula"}), encoding="utf-8")
    (ninp / "paper.txt").write_text("We report a metric without any equation representation.\n", encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(ninp), "--out", str(nout), "--work", str(work)])
    if code != 0:
        failures.append(f"no-formula run failed: {stderr or stdout}")
    else:
        nr = load(nout / "result.json")
        if nr.get("status") != "partial":
            failures.append(f"no-formula status {nr.get('status')} != partial")
        if not nr.get("insufficient_evidence"):
            failures.append("no-formula insufficient_evidence not set")

    print("SELF-TEST", "PASS" if not failures else "FAIL")
    for f in failures:
        print(" -", f)
    print("artifacts:", tmp)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
