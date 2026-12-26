---
name: latex-authoring-compilation
description: "Author, adapt to journal/conference/thesis templates, repair, and multi-pass compile scientific LaTeX projects (pdflatex/xelatex/lualatex/latexmk + bibtex/biber) with line-exact log diagnostics, amsmath/booktabs/citation/cross-reference convergence, rendered PDF/PNG page previews, and source-fact fidelity auditing. Never fabricates data, missing citations, or unrun compilation claims. Triggers: LaTeX 写作与编译, 编译 LaTeX, 修复 tex, 模板适配, 公式与三线表, BibTeX 引用收敛, LaTeX repair, compile paper, fix .tex."
---

# Scientific LaTeX Authoring, Template Migration, Repair & Multi-Pass Build (v3.0 Zero-Clobber)

Delivers complete, maintainable, template-compliant scientific `.tex` manuscripts and verified multi-pass builds (`TeX -> BibTeX/Biber -> TeX -> TeX`). Every numeric fact, unit, table cell, equation symbol, and citation key is grounded in the supplied materials; `changes.diff` records all source modifications; and `main.pdf` + `preview/page-*.png` are emitted **only** when a real TeX compiler exits `0` with zero fatal errors.

## When to use

- Migrating a draft/Markdown/Word/LaTeX manuscript into a required journal, conference, or thesis `.cls`/`.sty` template with mandatory frontmatter macros (`\title`, `\author`, `\affiliation`, `\abstract`, `\keywords`).
- Authoring or repairing multi-line math (`amsmath`, `mathtools`, `\eqref`), `booktabs` three-line / `tabularx` / `longtable` tables (avoiding illegal overflow or crude `\resizebox` distortion), `.bib` + `\cite` convergence, `\label`/`\ref` cross-references, and CJK (`xelatex`/`ctex`) documents.
- Diagnosing and eliminating cascading TeX / BibTeX / Biber compiler errors down to exact `{file, line, message}` root causes.
- Do **not** use to invent experimental data, fabricate missing `.bib` references, or claim PDF compilation when no TeX engine is available.

## Inputs & Outputs

| Direction | Path | Purpose |
|---|---|---|
| Input | `/input/case.json`, `/input/task.md`, `/input/**` | Task instructions, `output_contract`, `.tex`, `.bib`, `.cls`, `.sty`, `.bst`, figures, `.md`/`.csv`/`.pdf` source materials |
| Work | `/app/work/briefing.md` | Full source excerpts, `.bib` citation key inventory, template inventory, and initial compiler diagnostics |
| Output | `/app/output/main.tex` (+ staged `.bib`/`.cls`/`.sty`/figures) | Self-contained, clean, editable LaTeX project |
| Output | `/app/output/main.pdf`, `/app/output/preview/page-*.png` | Compiled PDF and rendered page previews (emitted **only** on real `compilation.status == "success"`) |
| Output | `/app/output/compile_report.json`, `compile_report.md`, `preamble.json`, `changes.diff` | Multi-pass compiler log diagnostics, package audit, and unified source diff |
| Output | `/app/output/result.json`, `validation.json` | Unified outer fields (`case_id`, `result`, `evidence`, `status`, `uncertainties`), `fact_source_mapping`, `fidelity_audit`, and 100% of `output_contract` fields |

## Mandatory 3-Step Zero-Clobber Execution Loop

### Step 1 — Project Staging & Diagnostic Intake (`--stage intake`)

Run `--stage intake` first. It stages all `.bib`/`.cls`/`.sty`/`.bst`/graphics into `/app/output/`, creates an initial `/app/output/main.tex`, runs an initial diagnostic build, and writes `/app/work/briefing.md` **without writing a premature `/app/output/result.json`**:

```bash
SKILL_DIR=/skills/weekly-skill
python -B "$SKILL_DIR/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --work /app/work \
  --stage intake
```

### Step 2 — Genuine Task-Specific LaTeX Authoring, Template Adaptation & Convergent Build

1. Read `/app/work/briefing.md`, `/input/task.md`, `/input/case.json`, and `/app/output/main.tex` (plus any `.cls`/`.sty`/`.bib` files).
2. **Edit `/app/output/main.tex` directly** to complete **every** writing, formatting, formula, table, citation, template-adaptation, and error-repair task required by `/input/task.md`:
   - **Template & Preamble**: Honor the requested `\documentclass` and template macros; avoid duplicate/conflicting package loads (`hyperref` loaded late; `xelatex` selected automatically for CJK/`fontspec`/`ctex`).
   - **Formulas**: Use `equation`/`align`/`split`/`cases` (`amsmath`/`mathtools`), `\mathrm` for multi-letter units/operators, balanced `\left...\right`, and unique `\label{eq:...}` + `\eqref{eq:...}`.
   - **Tables**: Format scientific tables cleanly with `booktabs` (`\toprule`, `\midrule`, `\bottomrule`), proper column alignments / `tabularx` widths, `\caption` + `\label{tab:...}`, and exact numbers/units from the source materials.
   - **Citations & Cross-References**: Cite only real keys present in the supplied `.bib` / `\bibitem` entries; resolve every `??` undefined reference or citation.
3. Write `/app/work/enrichment.json` recording fact-to-source traceability, items requiring author confirmation, and any custom `output_contract` fields:
   ```json
   {
     "summary": "Completed full LaTeX template adaptation, booktabs table formatting, equation alignment, and convergent multi-pass compilation with 100% source-number fidelity.",
     "fact_source_mapping": [
       {"claim": "Section 3 quantitative metrics and Table 1 values", "source": "manuscript.md", "locator": "Table 1 & Section 3"}
     ],
     "contract_fields": {},
     "uncertainties": []
   }
   ```
4. Compile `/app/output/main.tex` in place and generate `result.json` + `main.pdf` + `preview/page-*.png`:
   ```bash
   python -B "$SKILL_DIR/scripts/run.py" \
     --input /input/case.json \
     --task /input/task.md \
     --out /app/output \
     --work /app/work \
     --enrich /app/work/enrichment.json \
     --stage finalize
   ```
   **Closed-loop repair**: Inspect `compile_report.json`. If `compilation.status != "success"` or `static_checks` reports any missing citation / undefined `\ref` / brace or math imbalance, fix `/app/output/main.tex` at the reported line and re-run `--stage finalize` until `compilation.status == "success"` and `0` errors remain!

### Step 3 — Independent Validation

```bash
python -B "$SKILL_DIR/scripts/validate.py" \
  --input /input/case.json \
  --result /app/output/result.json \
  --report /app/output/validation.json
```

## Method & Failure-Handling Rubric

| Failure Mode / Edge Case | Handling Rule |
|---|---|
| No `.tex` and no convertible source manuscript | `status: "empty"`, `missing: ["latex_source", "manuscript"]`, zero fabricated content |
| CJK characters or `ctex`/`fontspec` detected | Automatically routes to `xelatex` / `lualatex` instead of failing on 8-bit `pdflatex` |
| Bibliography (`.bib` / `\cite` / `\addbibresource`) | Runs convergent `TeX -> bibtex/biber -> TeX -> TeX` passes so `[?]` citations resolve |
| Missing `.bib` entry or missing figure file | Never invents fake citations or dummy images; logs exact key/path in `missing` and `uncertainties` (`status: "partial"`) |
| Unescaped `&` in prose or duplicate `\label` | Static analyzer flags/repairs prose `&` outside tabular/math and disambiguates duplicate labels |
| TeX compiler unavailable in sandbox | Reports `compilation.status = "not_attempted_no_engine"`, completes static & fidelity audits, omits `main.pdf` |
| Compilation error (`! Undefined control sequence`, etc.) | Extracts `{file, line, message}` from `.log`, deletes stale `main.pdf`, marks `status: "partial"` |

**Limits**: Never invents scientific facts, numbers, references, or figures absent from `/input`; rendered PNG previews require `pymupdf` or `pdftoppm`. Run `python -B "$SKILL_DIR/scripts/selftest.py"` for synthetic verification (`SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`).
