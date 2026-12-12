---
name: reproducible-multistep-analysis
description: Run a complete, reproducible analysis chain from a supplied table (ingest, clean, analyse, test, visualise, report), with a declared dependency DAG, fixed seed, intermediate artifacts, a claim ledger, and a stop rule that withholds any claim the artifacts cannot support. Use when a task asks for an end-to-end analysis, a multi-step pipeline, a reproducible report, a claim-to-evidence audit, or a workflow that must degrade honestly when a step cannot run.
---

# Reproducible multistep analysis

This Skill runs a small analysis pipeline as a DAG, not as a single prompt. Each
node writes an intermediate artifact; each report sentence is a claim with a
locator into those artifacts; a claim that cannot be resolved is withheld. If a
step cannot run (no group column, no scipy, no matplotlib), the pipeline stops
that branch and says so instead of filling the gap with prose.

## When to use

Use when the input contains:

- a table (CSV/XLSX/SQLite/JSON) and a request for an end-to-end analysis;
- an expected sequence such as ingest → clean → describe/test → figure → report;
- a need for reproducibility, intermediate outputs, a run manifest, or a
  claim-to-evidence ledger.

Typical triggers: `end-to-end analysis`, `multistep`, `pipeline`, `reproducible
analysis`, `claim ledger`, `audit trail`, `analysis workflow`, `可复现分析`,
`多步分析`, `证据链`.

Do not use for: a single known test (use the statistics Skill), data cleaning
only, or slide/report design.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | data path, optional `analysis_plan` (`outcome`, `group`, `subject`, `design`), `seed`, contract |
| `/input/task.md` | no | analysis question and requested steps |
| supplied data | yes | tabular file(s) |

## Outputs

| File | Purpose |
|---|---|
| `report.md` | narrative with `[Cxxx]` claim ids on every result sentence |
| `pipeline.json` | DAG nodes, status, duration, inputs, outputs, error |
| `claim_ledger.json` | every claim, its locator, value, support status |
| `run_manifest.json` | seed, versions, input hashes, timestamps, command |
| `intermediate/00_ingest.json` | file/table inventory, schema, row count |
| `intermediate/01_cleaned.csv` | cleaned analysis table with source row ids |
| `intermediate/02_clean_summary.json` | duplicate/missing/outlier decisions |
| `intermediate/03_analysis.json` | descriptives and group summaries |
| `intermediate/04_test.json` | test, statistic, p, effect size, CI |
| `intermediate/05_figure_spec.json` | figure specification |
| `figure.svg` / `figure.png` | figure when matplotlib is available |
| `result.json` | case id, status, contract fields, counts, evidence, uncertainty |

## Workflow

### 1. Plan the DAG

The Skill declares the nodes and edges before running:

```
ingest -> clean -> analyse (descriptives + test) -> visualise -> report
```

Each node has a status: `completed`, `skipped`, `blocked`, `failed` or
`partial`. A skipped node is not silently treated as successful.

### 2. Run

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --seed 20261212
```

The default seed is recorded in `run_manifest.json`. The pipeline writes
intermediates as it goes, so a partial run is still inspectable.

### 3. Inspect the ledger

Read `claim_ledger.json` and `report.md`. Every claim has:

- `id` (`C001`...), `text`, `value`, `artifact`, `locator`, `status`
  (`supported`, `unsupported`, `withheld`).

A claim with no resolvable locator is moved to `unsupported` and removed from
the report. It is not reworded to sound supported.

### 4. Stop or repair

If a node is `blocked`:

- missing group column → `analyse/test` skipped; report says no group comparison
  was possible;
- missing scipy → test reported as `missing_capability`, no p-value;
- missing matplotlib → figure skipped, specification still written;
- too few rows → analysis descriptive only, no test.

Do not add a result that the intermediate artifacts do not contain. Re-run after
fixing the input or the plan; the manifest records the new run.

### 5. Validate

```bash
python /skills/weekly-skill/scripts/validate.py \
  --input /input/case.json \
  --result /app/output/result.json \
  --out /app/output
```

`validate.py` checks DAG acyclicity, node/artifact consistency, claim locators,
seed determinism, row conservation and contract preservation.

## Method and rubric

1. **Ingest.** Discover the table, record path/hash/sheet/rows/columns, detect
   types. Unknown files are listed, not guessed.
2. **Clean.** Exact duplicates removed and counted; missing values kept; a
   complete-case analysis column set is declared; no imputation.
3. **Analyse.** Per-group n, mean, SD, median, IQR; missing counts. If no group,
   overall descriptives only.
4. **Test.** Design-appropriate test (Welch t, Mann-Whitney, ANOVA/Kruskal,
   paired, correlation), exact p, effect size, 95% CI. If the design is
   ambiguous, the conservative test is used and labelled.
5. **Visualise.** A semantic figure (bar/line/box/scatter) with units and n; if
   matplotlib is missing, the specification is still written.
6. **Report.** Every result sentence carries a claim id. The claim ledger maps
   `id -> artifact -> locator -> value`. Unsupported claims are withheld.
7. **Determinism.** Fixed seed; sorted group order; no timestamp inside data
   artifacts. Re-running the same input produces identical cleaned data and
   claims.
8. **Stop rule.** If a prerequisite is missing, the dependent node is `skipped`
   or `blocked`; the report explains what could not be computed. A partial
   result is acceptable; an invented result is not.

### Quality bar

- The DAG is acyclic and every edge points to an existing node.
- Every intermediate file referenced in `pipeline.json` exists.
- Every `[Cxxx]` in the report exists in the ledger and is `supported`.
- Every supported claim's locator resolves to a value equal to the claim value.
- The run manifest records the seed, input hashes, Python/library versions and
  command.

## Failure handling

| Situation | Action |
|---|---|
| No table | `status: empty`; pipeline node `blocked` at ingest |
| Unreadable table | `status: error`; manifest records exception |
| No numeric outcome | analyse/test skipped; no fabricated outcome |
| No group column | analyse/test skipped; report explicitly says no group comparison |
| n<2 per group | test skipped; descriptives only |
| scipy missing | test `missing_capability`; no p-value |
| matplotlib missing | visualise skipped; `05_figure_spec.json` still written |
| Claim locator missing | claim `unsupported`, withheld from report |
| Duplicate rows | removed and counted; no silent row loss |
| Seed changed | manifest records it; determinism check is for the same seed |

## Limits

- The pipeline is deliberately small: one table, one primary outcome, one
  design. It does not replace a full analysis plan.
- It does not impute missing data or fit complex mixed models.
- The figure is descriptive; no causal annotation.
- Claim verification checks numeric/string locators, not scientific validity.
- A supported claim can still be scientifically wrong if the design is wrong;
  the ledger makes it traceable, not automatically correct.

## Minimal synthetic example

`examples/mini_case.json` + `examples/mini_step.csv`:

- 31 input rows, 30 after exact dedup, 28 complete cases;
- 5/5 steps completed;
- all report claims supported;
- cleaned data and claim ledger deterministic across two runs.

`examples/mini_nogroup_case.json` + `examples/mini_nogroup.csv` exercise the
stop rule: no group column → analyse/test skipped, status `partial`, report
explains why. See `examples/expected.md`.
