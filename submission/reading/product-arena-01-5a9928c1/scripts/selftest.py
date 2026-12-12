#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end test for the translation Skill.

Builds an English source with numbers, units, citations, an equation, a hedge
and a reference list; runs prepare without translations; then runs finalize with
(a) deliberately bad targets that drop a number/unit and strengthen a hedge, and
(b) corrected targets.  All content is synthetic.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "scripts" / "run.py"
VALIDATE = ROOT / "scripts" / "validate.py"

SOURCE = """A Synthetic Study of Widget Relaxation
Abstract
Widget relaxation time may improve after annealing. We measured 12 samples at 25 C and 5 mg/L. The effect was p = 0.03 in a t-test [12].
1 Introduction
Widgets are model materials. Previous work reported a relaxation time of 10 s (Smith et al., 2020).
2 Methods
Samples were annealed at 120 C for 30 min. The baseline model is t = 0 at the start.
3 Results
Relaxation time decreased from 12.4 s to 8.1 s. This may reduce the response.
Figure 1. Relaxation time versus treatment. n = 12; p = 0.03.
References
[1] Example A. A synthetic reference. J. Fixtures 2024;1:1-2.
"""

NUM_RE = re.compile(r"(?<![\w.])[-+\u2212]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?")
CIT_RE = re.compile(r"\[\d+(?:\s*[-,–]\s*\d+)*\]|\([A-Z][A-Za-z\-]+(?:\s+et al\.,?)?\s+(?:19|20)\d{2}[a-z]?\)")
EQ_RE = re.compile(r"\b[A-Za-z]\s*=\s*\d+(?:\.\d+)?")
UNIT_RE = re.compile(r"\d+(?:\.\d+)?\s*(%|\u00b0C|C|mg/L|mg|s|min)")


def run(cmd):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def make_target(text):
    spans = []
    for pat in (CIT_RE, EQ_RE):
        spans += [(m.start(), m.end()) for m in pat.finditer(text)]
    spans.sort()
    kept = []
    pos = 0
    for a, b in spans:
        if a > pos:
            kept.append(text[pos:a])
        pos = max(pos, b)
    kept.append(text[pos:])
    rest = " ".join(kept)
    nums = NUM_RE.findall(rest)
    units = [m.group(1) for m in UNIT_RE.finditer(rest)]
    cites = [m.group(0) for m in CIT_RE.finditer(text)]
    eqs = [m.group(0).strip() for m in EQ_RE.finditer(text)]
    tokens = nums + units + cites + eqs
    seen, ordered = set(), []
    for t in tokens:
        if t not in seen:
            seen.add(t); ordered.append(t)
    base = "合成译文"
    if "widget" in text.lower():
        base += "，部件"
    if "relaxation time" in text.lower():
        base += "，弛豫时间"
    if re.search(r"\bmay\b", text):
        base += "，可能"
    if ordered:
        base += "：" + "，".join(ordered)
    return base + "。"


def main():
    failures = []
    tmp = Path(tempfile.mkdtemp(prefix="translation-selftest-"))
    inp, out, work = tmp / "input", tmp / "output", tmp / "work"
    inp.mkdir(); work.mkdir()
    (inp / "paper.txt").write_text(SOURCE, encoding="utf-8")
    case = {"case_id": "synthetic-translation-001", "source": "paper.txt",
            "glossary": {"widget": "部件", "relaxation time": "弛豫时间"},
            "output_contract": {"translation": "list", "glossary": "list", "untranslated": "list", "qa": "object"}}
    (inp / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    (inp / "task.md").write_text("SYNTHETIC EXAMPLE - NOT A FORMAL CASE ANSWER\nTranslate into Chinese; preserve numbers, units, equations and citations.\n", encoding="utf-8")

    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp), "--out", str(out), "--work", str(work), "--stage", "prepare"])
    if code != 0:
        failures.append(f"prepare failed: {stderr or stdout}")
        print("SELF-TEST FAIL")
        for f in failures:
            print(" -", f)
        return 1
    prepared = load(out / "result.json")
    segs = prepared.get("segments") or []
    if len(segs) < 8:
        failures.append(f"only {len(segs)} segments")
    if prepared.get("status") != "partial":
        failures.append(f"prepare status {prepared.get('status')} != partial")
    if not prepared.get("glossary"):
        failures.append("glossary is empty")
    if not (out / "translation-worksheet.md").exists():
        failures.append("worksheet missing")

    translatable = [s for s in segs if s.get("translatable")]
    bad = {}
    for s in translatable:
        t = s["text"]
        target = make_target(t)
        if "p = 0.03" in t:
            target = target.replace("0.03", "")
        if "5 mg/L" in t:
            target = target.replace("mg/L", "")
        if "This may reduce" in t:
            target = target.replace("可能", "证明")
        bad[s["id"]] = target
    (work / "translations.json").write_text(json.dumps({"translations": bad}, ensure_ascii=False, indent=2), encoding="utf-8")

    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp), "--out", str(out), "--work", str(work), "--stage", "finalize"])
    if code != 0:
        failures.append(f"bad finalize failed: {stderr or stdout}")
    badr = load(out / "result.json")
    codes = {q.get("code") for q in badr.get("qa_violations") or []}
    for expected in ("number_missing", "unit_missing", "strength_upgrade"):
        if expected not in codes:
            failures.append(f"QA did not detect {expected}; got {sorted(codes)}")
    if badr.get("status") != "partial":
        failures.append(f"bad translation status {badr.get('status')} != partial")

    # corrected targets
    good = {s["id"]: make_target(s["text"]) for s in translatable}
    (work / "translations.json").write_text(json.dumps({"translations": good}, ensure_ascii=False, indent=2), encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp), "--out", str(out), "--work", str(work), "--stage", "finalize"])
    if code != 0:
        failures.append(f"good finalize failed: {stderr or stdout}")
    goodr = load(out / "result.json")
    if goodr.get("status") != "ok":
        failures.append(f"good translation status {goodr.get('status')} != ok: {goodr.get('summary')}")
    if (goodr.get("coverage") or 0) < 1.0:
        failures.append(f"coverage {goodr.get('coverage')} < 1")
    if not (out / "bilingual.md").exists():
        failures.append("bilingual.md missing")
    if "untranslated" in " ".join(goodr.get("missing") or []).lower():
        failures.append("good run still reports missing translations")

    code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input", str(inp), "--result", str(out / "result.json")])
    if code != 0:
        failures.append(f"validate.py failed: {stdout or stderr}")

    # empty source
    inp2, out2 = tmp / "empty", tmp / "empty_out"
    inp2.mkdir()
    (inp2 / "case.json").write_text(json.dumps({"case_id": "synthetic-empty"}), encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp2), "--out", str(out2), "--work", str(work)])
    if code != 0:
        failures.append(f"empty run failed: {stderr or stdout}")
    else:
        if load(out2 / "result.json").get("status") != "empty":
            failures.append("empty source did not produce status=empty")

    print("SELF-TEST", "PASS" if not failures else "FAIL")
    for f in failures:
        print(" -", f)
    print("artifacts:", tmp)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
