#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end test for LaTeX Authoring & Compilation Skill (v2.0)."""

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
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=env)
    return p.returncode, p.stdout or "", p.stderr or ""


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def main():
    failures = []
    with tempfile.TemporaryDirectory(prefix="latex-skill-selftest-") as td:
        tmp = Path(td)
        out1 = tmp / "run1"
        code, stdout, stderr = call([
            sys.executable, "-B", str(RUN),
            "--input", str(CASE), "--task", str(TASK),
            "--out", str(out1), "--work", str(tmp / "work1"),
        ])
        if code != 0:
            failures.append(f"run.py failed: {stderr[-800:] or stdout[-800:]}")
            return finish(failures)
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
        comp = result.get("compilation", {})
        if comp.get("status") not in ("success", "not_attempted_no_engine"):
            failures.append(f"unexpected compilation status: {comp.get('status')}")

        code, stdout, stderr = call([
            sys.executable, "-B", str(VALIDATE),
            "--input", str(CASE), "--result", str(out1 / "result.json"),
            "--report", str(out1 / "validation.json"),
        ])
        if code != 0:
            failures.append(f"validate.py failed: {stdout[-800:] or stderr[-800:]}")

        # Test Agent --tex authoring + --enrich contract completion mode
        work_rev = tmp / "work_rev"
        work_rev.mkdir()
        rev_tex = work_rev / "candidate_main.tex"
        rev_tex.write_text(
            "\\documentclass[11pt]{article}\n\\usepackage{amsmath,booktabs}\n"
            "\\title{Synthetic Revised Study}\n\\author{Test Author}\n\\begin{document}\n\\maketitle\n"
            "\\section{Introduction}\\label{sec:intro}\nObserved 3 samples ($E = mc^2$) in Table~\\ref{tab:t1}.\n"
            "\\begin{table}[h]\\centering\\caption{Data}\\label{tab:t1}\\begin{tabular}{lr}\\toprule A & B\\\\\\midrule x & 3\\\\\\bottomrule\\end{tabular}\\end{table}\n"
            "\\end{document}\n",
            encoding="utf-8",
        )
        enrich_p = work_rev / "enrichment.json"
        enrich_p.write_text(json.dumps({
            "fact_source_mapping": [{"claim": "3 samples", "source": "case.json", "locator": "sec:intro"}],
            "contract_fields": {"custom_deliverable": "verified"},
        }), encoding="utf-8")
        case_rev = tmp / "rev_case" / "case.json"
        case_rev.parent.mkdir()
        case_rev.write_text(json.dumps({
            "case_id": "SYN-LATEX-REV",
            "manuscript": "Observed 3 samples.",
            "output_contract": ["case_id", "main_tex", "custom_deliverable", "fact_mapping"],
        }), encoding="utf-8")
        out_rev = tmp / "out_rev"
        # Verify --stage intake stages project and writes briefing.md WITHOUT prematurely writing result.json
        rc_in, o_in, e_in = call([
            sys.executable, "-B", str(RUN),
            "--input", str(case_rev), "--task", str(TASK),
            "--out", str(out_rev), "--work", str(work_rev), "--stage", "intake",
        ])
        if rc_in != 0 or (out_rev / "result.json").exists() or not (work_rev / "briefing.md").exists():
            failures.append(f"intake stage failed or prematurely wrote result.json: rc={rc_in}")
        # Also verify editing out_rev/main.tex in place without --tex flag is preserved by --stage finalize!
        (out_rev / "main.tex").write_text(rev_tex.read_text(encoding="utf-8"), encoding="utf-8")
        rc_r, o_r, e_r = call([
            sys.executable, "-B", str(RUN),
            "--input", str(case_rev), "--task", str(TASK),
            "--out", str(out_rev), "--work", str(work_rev),
            "--enrich", str(enrich_p), "--stage", "finalize",
        ])
        if rc_r != 0:
            failures.append(f"agent revision mode failed: {e_r or o_r}")
        else:
            rr = load(out_rev / "result.json")
            if rr.get("custom_deliverable") != "verified" or rr.get("fact_mapping") is None:
                failures.append(f"contract fields not populated: {rr.get('contract_compliance')}")
            vrc, vo, ve = call([
                sys.executable, "-B", str(VALIDATE),
                "--input", str(case_rev), "--result", str(out_rev / "result.json"),
            ])
            if vrc != 0:
                failures.append(f"agent revision validate failed: {vo or ve}")

        # Markdown with pipe table generation
        md_case = {
            "_label": "SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER",
            "case_id": "synthetic-latex-generate-001",
            "title": "Generated synthetic note",
            "manuscript": "# Introduction\n\nThis synthetic note has 3 samples.\n\n## Results\n\n| Group | Value |\n|---|---|\n| Control | 12.4 |",
            "output_contract": {"fields": ["case_id", "main_tex", "status"]},
        }
        md_path = tmp / "gen" / "case.json"
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(json.dumps(md_case, ensure_ascii=False), encoding="utf-8")
        out3 = tmp / "generated"
        code, _, _ = call([
            sys.executable, "-B", str(RUN),
            "--input", str(md_path), "--task", str(TASK),
            "--out", str(out3), "--work", str(tmp / "work3"),
        ])
        if code != 0:
            failures.append("Markdown generation crashed")
        else:
            tex3 = (out3 / "main.tex").read_text(encoding="utf-8")
            if "\\toprule" not in tex3 or "12.4" not in tex3:
                failures.append("Markdown pipe table was not converted to booktabs tabular")

        # Missing input
        out4 = tmp / "missing"
        call([sys.executable, "-B", str(RUN), "--input", str(tmp / "nope.json"),
              "--task", str(TASK), "--out", str(out4), "--work", str(tmp / "work4")])
        if load(out4 / "result.json").get("status") != "error":
            failures.append("missing input did not produce status=error")

    return finish(failures)


def finish(failures):
    print("SELF-TEST", "PASS" if not failures else "FAIL")
    for item in failures:
        print(" -", item)
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
