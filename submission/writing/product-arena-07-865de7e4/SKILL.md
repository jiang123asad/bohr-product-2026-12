---
name: latex-authoring-compilation
description: "Author, adapt to templates, repair, and multi-pass compile scientific LaTeX projects (pdflatex/xelatex/lualatex/latexmk + bibtex/biber) with line-exact log diagnostics, math/table/citation/reference verification, rendered PDF/PNG page previews, and source-fact fidelity auditing. Never fabricates data, missing citations, or unrun compilation claims. Triggers: LaTeX 写作与编译, 编译 LaTeX, 修复 tex, 模板适配, 公式与三线表, BibTeX 引用收敛, LaTeX repair, compile paper, fix .tex."
---

# LaTeX authoring, template adaptation, repair and multi-pass compilation

Handles scientific LaTeX authoring, journal/conference/thesis template adaptation, math/table/bibliography formatting, and convergent multi-pass compilation (`TeX -> BibTeX/Biber -> TeX -> TeX`). Every numeric fact and citation is audited against supplied materials, every edit is captured in `changes.diff`, and `main.pdf` (plus `preview/page-*.png`) is emitted **only** when a real TeX engine compiles cleanly with exit code `0`.

## When to use

- A `.tex` project (with `.bib`, `.cls`, `.sty`, figures, or sub-files) or a scientific manuscript/draft that must be authored, adapted into a LaTeX template, or repaired to compile cleanly.
- Tasks involving multi-line equations (`amsmath`/`mathtools`), `booktabs` three-line/wide tables, `\cite` + `.bib` convergence, `\label`/`\ref` cross-references, CJK/`xelatex` typesetting, or multi-error compiler diagnosis.

Do not use when: no LaTeX deliverable is requested, or when asked to invent experimental results or missing references.

## Inputs & Outputs

- **Inputs**: `/input/case.json`, `/input/task.md`, and project materials under `/input/` (`.tex`, `.bib`, `.cls`, `.sty`, `.bst`, `.md`, `.csv`, figures).
- **Outputs** (under `/app/output`):
  - `main.tex` (plus staged `.bib`/`.cls`/`.sty`/graphics so `/app/output` is self-contained and reproducible)
  - `main.pdf` & `preview/page-*.png` (present **only** when real TeX compilation succeeds)
  - `compile_report.json` / `compile_report.md` (engine, BibTeX/Biber pass log, line-exact errors/warnings)
  - `preamble.json`, `changes.diff`, `validation.json`
  - `result.json` (unified outer fields `case_id`, `result`, `evidence`, `status`, `uncertainties` + `main_tex`, `compilation`, `static_checks`, `fidelity_audit`, and 100% of `output_contract` fields)

## Mandatory Closed-Loop Execution Workflow

### Step 1 — Project Intake, Structural Baseline & Initial Multi-Pass Build

```bash
SKILL_DIR=/skills/weekly-skill
python -B "$SKILL_DIR/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --work /app/work \
  --stage prepare
```

This discovers all `.tex`/`.bib`/`.cls`/`.sty`/graphics/manuscript files, selects a CJK-aware engine (`xelatex` for CJK/`ctex`/`fontspec`, else `pdflatex`/`latexmk`), runs structural checks + multi-pass build, writes a baseline `/app/output/result.json`, and generates `/app/work/briefing.md`.

### Step 2 — Task-Specific LaTeX Authoring / Template Adaptation / Error Resolution

Read `/app/work/briefing.md` (and `/input/task.md` + source materials).
- **If `task.md` / `case.json` requests authoring, revising, formatting formulas/tables/citations, migrating into a `.cls` template, OR if `compile_report.json` has any remaining compiler error or undefined `\cite`/`\ref` warning**:
  1. Copy `/app/output/main.tex` to `/app/work/candidate_main.tex` and perform the exact LaTeX edits required by `task.md` (preserving 100% of source facts, numbers, units, and valid `.bib` keys; never inventing citations or missing figure files).
  2. Write `/app/work/enrichment.json` documenting `fact_source_mapping`, `uncertainties` (items needing author confirmation or missing `.bib`/figure assets), and any custom `output_contract` keys:
     ```json
     {
       "fact_source_mapping": [
         {"claim": "Table 1 metrics & Eq. (2)", "source": "manuscript.md", "locator": "Section 3"}
       ],
       "contract_fields": {},
       "uncertainties": []
     }
     ```
  3. Re-compile and verify via `--stage finalize`:
     ```bash
     python -B "$SKILL_DIR/scripts/run.py" \
       --input /input/case.json \
       --task /input/task.md \
       --out /app/output \
       --work /app/work \
       --tex /app/work/candidate_main.tex \
       --enrich /app/work/enrichment.json \
       --stage finalize
     ```
  *(If `compile_report.json` still reports a line error, fix that line in `/app/work/candidate_main.tex` and re-run Step 2 once until `compilation.status == "success"` and 0 undefined references/citations remain!)*

*(Note: If the task is purely minimal structural repair on a supplied `.tex` and Step 1 already achieved `status: "ok"` and `compilation.status == "success"` with all task requirements satisfied, only pass `--enrich /app/work/enrichment.json` without modifying body prose.)*

### Step 3 — Independent Validation

```bash
python -B "$SKILL_DIR/scripts/validate.py" \
  --input /input/case.json \
  --result /app/output/result.json \
  --report /app/output/validation.json
```

## Engineering Safeguards & Failure Handling

- **Honest Compilation State**: When no TeX engine is installed, `compilation.status` is `not_attempted_no_engine` and `main.pdf` is omitted. When compilation fails, exact `{file, line, message}` errors are reported, `status` is `partial`, and stale/corrupt PDFs are deleted.
- **Multi-Pass Convergence**: Runs `engine -> bibtex/biber -> engine -> engine` automatically so bibliography and `\ref`/`\eqref` numbers converge.
- **No Fabricated Assets**: Missing `.bib` keys or missing graphics files are reported in `missing` and `uncertainties`, never replaced with invented citations or fake placeholder images.
