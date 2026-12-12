#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end test for the LaTeX Skill."""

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
    tmp = Path(tempfile.mkdtemp(prefix="latex-skill-selftest-"))
    out1 = tmp / "run1"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(CASE),
                                 "--task", str(TASK), "--out", str(out1),
                                 "--work", str(tmp / "work1")])
    if code != 0:
        failures.append(f"run.py failed: {stderr[-800:] or stdout[-800:]}")
        return finish(failures, tmp)
    result = load(out1 / "result.json")
    if result.get("status") != "ok":
        failures.append(f"expected status ok, got {result.get('status')}")
    if not (out1 / "main.tex").exists():
        failures.append("main.tex missing")
    tex = (out1 / "main.tex").read_text(encoding="utf-8")
    if "\\end{itemize}" not in tex:
        failures.append("missing itemize end was not repaired")
    if "Results \\&" not in tex:
        failures.append("unescaped & was not repaired")
    if "duplicate label removed" not in tex:
        failures.append("duplicate label was not handled")
    if "\\usepackage{booktabs}" not in tex:
        failures.append("booktabs was not declared for \\toprule")
    if result.get("content_preserved") is not True:
        failures.append("content_preserved is not true")
    kinds = {c.get("kind") for c in result.get("changes", [])}
    for expected in ("insert_end", "escape_ampersand", "duplicate_label", "add_package"):
        if expected not in kinds:
            failures.append(f"repair not recorded: {expected}")
    comp = result.get("compilation", {})
    if comp.get("status") not in ("success", "not_attempted_no_engine"):
        failures.append(f"unexpected compilation status: {comp.get('status')}")
    if comp.get("status") == "success":
        if not (out1 / "main.pdf").exists():
            failures.append("success claimed without main.pdf")
    elif (out1 / "main.pdf").exists():
        failures.append("PDF exists without a successful compilation")

    code, stdout, stderr = call([sys.executable, str(VALIDATE), "--input", str(CASE),
                                 "--result", str(out1 / "result.json"),
                                 "--report", str(out1 / "validation.json")])
    if code != 0:
        failures.append(f"validate.py failed: {stdout[-800:] or stderr[-800:]}")

    # determinism
    out2 = tmp / "run2"
    call([sys.executable, str(RUN), "--input", str(CASE), "--task", str(TASK),
          "--out", str(out2), "--work", str(tmp / "work2")])
    if (out1 / "main.tex").read_text(encoding="utf-8") != (out2 / "main.tex").read_text(encoding="utf-8"):
        failures.append("main.tex is not deterministic")

    # generated from Markdown
    md_case = {
        "_label": "SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER",
        "case_id": "synthetic-latex-generate-001",
        "title": "Generated synthetic note",
        "manuscript": "# Introduction\n\nThis synthetic note has one paragraph with 3 samples.\n\n## Methods\n\nWe used a routine procedure.",
        "output_contract": {"fields": ["case_id", "main_tex", "status"]},
    }
    md_path = tmp / "gen" / "case.json"
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(json.dumps(md_case, ensure_ascii=False), encoding="utf-8")
    out3 = tmp / "generated"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(md_path),
                                 "--task", str(TASK), "--out", str(out3),
                                 "--work", str(tmp / "work3")])
    if code != 0:
        failures.append("Markdown generation crashed")
    else:
        r3 = load(out3 / "result.json")
        tex3 = (out3 / "main.tex").read_text(encoding="utf-8") if (out3 / "main.tex").exists() else ""
        if r3.get("source_mode") != "generated_from_manuscript":
            failures.append("source_mode is not generated_from_manuscript")
        if "\\section{Introduction}" not in tex3 or "\\subsection{Methods}" not in tex3:
            failures.append("Markdown headings were not converted")
        if "3 samples" not in tex3:
            failures.append("generated LaTeX lost body content")
        if r3.get("status") != "ok":
            failures.append(f"generated case status: {r3.get('status')}")

    # missing input
    out4 = tmp / "missing"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(tmp / "nope.json"),
                                 "--task", str(TASK), "--out", str(out4),
                                 "--work", str(tmp / "work4")])
    if code != 0:
        failures.append("missing input crashed run.py")
    else:
        if load(out4 / "result.json").get("status") != "error":
            failures.append("missing input did not produce status=error")

    return finish(failures, tmp)


def finish(failures, tmp):
    print("SELF-TEST", "PASS" if not failures else "FAIL")
    for item in failures:
        print(" -", item)
    print("artifacts:", tmp)
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
