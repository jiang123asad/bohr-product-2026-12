---
name: numerical-method-reproduction
description: "Execute candidate numerical implementations in isolated environments, extract paper reference metrics and parameters from PDF/Markdown/CSV materials, align paper vs code parameters (explicitly separating paper-stated, trial-configured, and code-inferred values), compare outputs under pre-declared tolerances, and attribute deviations without fabricating missing repositories or datasets."
---

# Numerical Method Execution, Tolerance Verification & Deviation Attribution

Executes supplied candidate numerical implementations in freshly recreated isolated run directories with timeouts and deterministic single-thread/hash-seed defaults (`PYTHONHASHSEED=0`, `OMP_NUM_THREADS=1`, `MKL_NUM_THREADS=1`), extracts reference metrics and declared hyperparameters from supplied PDF/Markdown/CSV paper materials, builds an AST-backed **paper-vs-code `parameter_alignment` table** and 4-pillar **`reproduction_checklist`**, compares observed metrics under pre-declared tolerances, and attributes deviations with verifiable evidence locators.

## 1. Scope & Non-Fabrication Boundary

- **Organizer trials vs. original research**: Candidate scripts supplied in `/input` are organizer/synthetic verification trials, **not** claimed as the original authors' repository/commit, physical experiments, or a full PMLB benchmark reproduction.
- **Missing stays missing**: Missing original repositories, commits, lockfiles, or full datasets (e.g., PMLB) are explicitly retained in `missing` and `reproduction_checklist`, never simulated or imputed.
- **Pre-declared tolerances**: Tolerances (`relative`, `absolute`, or `percent`) are fixed before execution and never widened post hoc to turn a failure into a pass. Metrics emitted by a crashed/timed-out process remain diagnostic in `run-log.txt` and never count as a pass.

## 2. Inputs & Outputs

### Inputs (`/input`)
- `/input/case.json` (or `/input` directory): `case_id`, `candidates` / `implementations` / `methods`, `reference_values` / `references`, `default_tolerance`, `tolerance_type`, `output_contract`.
- Candidate scripts: `.py`, `.R`, `.jl` (referenced by `candidates[*].path` / inline `code`, or auto-discovered under `/input`, up to 6 candidates).
- Paper & reference materials: `.pdf` (parsed natively via `PyMuPDF` → `pypdf` → `pdftotext` without requiring a pre-extracted answer layer), `.md`, `.txt`, `.tex`, and `.csv` (`reference-values.csv`).

### Outputs (`/app/output`)

| File | Content |
|---|---|
| `result.json` | Complete structured output with unified outer fields (`case_id`, `result`, `evidence`, `status`, `uncertainties`), verbatim zero-null `output_contract` compliance, `reference_values`, `candidates`, `comparison`, `parameter_alignment`, `reproduction_checklist`, `environment`, `reproducibility`, `counts`, `missing`, `sources`, `artifacts`, and persisted `validation` |
| `reproduction-plan.json` | Auditable plan linking sources, references, parameter alignment, checklist, environment, and comparisons |
| `parameter-alignment.csv` | Paper vs. candidate AST/config parameter table (`paper_explicit`, `trial_configured`, `code_inferred`, alignment status) |
| `comparison.csv` / `results.csv` | Candidate × metric observed values, `abs_error`, `rel_error`, pre-declared `limit`, `within_tolerance`, and `pass`/`fail`/`not_reported` |
| `environment.json` | Python version/executable, OS/CPU, effective child env vars, and installed scientific package versions via `importlib.metadata` |
| `run-log.txt` | Exact command, parameters, effective env, exit code, duration, stdout, and stderr per candidate |
| `attribution.md` & `report.md` | Human-readable attribution analysis and full reproduction report |

## 3. Recommended Execution Workflow

```bash
SKILL_DIR=/skills/weekly-skill

# 1. Execute candidate scripts, parse PDF/text paper materials, align AST parameters,
#    compare metrics against pre-declared tolerances, and generate /app/work/briefing.md
python -B "$SKILL_DIR/scripts/run.py" \
  --input /input \
  --task /input/task.md \
  --out /app/output \
  --work /app/work \
  --timeout 120

# 2. Read /app/work/briefing.md, /app/output/report.md, and actual paper/code files.
#    Optionally enrich paper findings & causal attribution notes via /app/work/enrichment.json
#    (measured metrics, errors, limits, and pass/fail statuses are strictly immutable):
#    {"paper_findings_summary": "...", "parameter_alignment_notes": ["..."],
#     "attribution_notes": {"B": "..."}}
python -B "$SKILL_DIR/scripts/run.py" \
  --input /input \
  --task /input/task.md \
  --out /app/output \
  --work /app/work \
  --timeout 120 \
  --enrich /app/work/enrichment.json

# 3. Independent validation (recomputes abs_error/rel_error/limit, verifies counts,
#    classification <-> status invariants, SHA-256 hashes, and persists validation report)
python -B "$SKILL_DIR/scripts/validate.py" \
  --input /input \
  --result /app/output/result.json \
  --report /app/output/validation.json
```

## 4. Core Verification Rules

1. **Metric Extraction & Disambiguation**: Parses finite numeric metrics from stdout (`key=value` / `key: value`, first occurrence wins), run-directory JSON (flattened), and CSV (`metric,value`). Matches exact keys or unique suffixes—ambiguous pairs like `train_rmse` + `test_rmse` remain `not_reported` rather than guessed.
2. **Candidate-Scoped Reference Resolution**: Candidate-level `reference` overrides matching global metrics and scopes that candidate to its declared targets (retaining additional global metrics only when `inherit_global_references=true` or the candidate actually emits them), preventing false `not_reported` failures on disjoint multi-candidate benchmarks.
3. **Tolerance & Zero-Reference Semantics**:
   - `relative`: `limit = tolerance * |reference|`
   - `percent`: `limit = tolerance * |reference| / 100`
   - `absolute`: `limit = tolerance`
   - At `reference == 0`, `rel_error` is `null` (`relative_error_defined: false`) and relative/percent `limit` is `0.0` (only exact `0.0` passes).
4. **Paper-vs-Code Parameter Alignment & Attribution**: AST analysis extracts literal constants, loop step counts, and function defaults from candidate scripts and aligns them against paper-stated parameters (`paper_explicit` vs `trial_configured` vs `code_inferred`), feeding exact parameter mismatches directly into `implementation_or_parameter_difference` attribution.
5. **Reproducibility Grading**: `reproduced` (`status: ok` iff every comparison passes and every candidate ran cleanly), `partially_reproduced` (`status: partial`), `not_reproduced` (`status: partial`), or `not_attempted` (`status: partial`).

## 5. Synthetic Self-Test

```bash
python -B "$SKILL_DIR/scripts/selftest.py"
```

Verifies the 2-candidate Euler fixture (`examples/mini_case.json`), A-only `reproduced`/`ok`, missing-code `not_attempted`, CSV ingestion, fresh run-dir isolation, crashed-process rejection, ambiguous metric protection, zero-reference relative error semantics, disjoint candidate-scoped references, AST parameter alignment, zero-null `output_contract` alias copying, and tamper rejection in `validate.py`.
