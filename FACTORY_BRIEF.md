# Factory brief: one Skill package per challenge

This brief is for building the remaining Bohr Product (2026-12) challenge
submissions. The flagship package `submission/search/challenge-2dd1f64c/` is the
quality reference; read it before starting.

## Non-negotiable rules

1. **No prepared answers.** Do not write a fixed answer for a formal case. The
   package must read `/input/case.json` and `/input/task.md` at runtime and
   produce its output from those files.
2. **No fabricated data.** Never invent a paper, DOI, year, author, figure,
   measurement, score, or software state. Missing values stay missing/`null` and
   are listed in `uncertainty` or `missing`.
3. **Synthetic examples only.** Any example input/output must be clearly labelled
   `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`.
4. **Text files only.** The submission package accepts `.md`, `.txt`, `.json`,
   `.yaml`, `.csv`, `.tex`, `.py`, `.sh`, `.js`, `.html`, `.css`, `.svg` and a
   license file. No PDF/DOCX/PPTX/PNG in the package. Runtime artifacts may be
   binary, but they are produced by the Skill at evaluation time, not submitted.
5. **File limits.** At most 50 UTF-8 text files, 500 KB each, 2 MB total, no
   symlinks.
6. **No credentials.** No account, token, API key, cookie or password anywhere.

## Required package layout

```
submission/<track>/<challenge-id>/
  SKILL.md                 # required, valid YAML frontmatter
  SUBMISSION.md            # 好任务 / 好作品 / 好效果, honest
  GITHUB_URL.txt           # first line TBD until the repo is published
  README.md                # human usage, dependencies, limits, maintenance
  scripts/
    run.py                 # main entry, reads /input, writes /app/output
    validate.py            # independent checks
    selftest.py            # synthetic end-to-end test
  references/
    method.md              # rubric/decision rules
    output-contract.md     # fields and invariants
    failure-modes.md       # empty/conflict/missing/permission handling
  examples/
    mini_case.json         # synthetic input
    expected.md            # synthetic expected output, clearly marked
```

A package may have fewer files if the task does not need them, but `SKILL.md`,
`SUBMISSION.md`, `scripts/run.py`, and a synthetic example are mandatory.

## SKILL.md requirements

YAML frontmatter:

```yaml
---
name: lowercase-hyphen-name
description: One or two sentences. State what the Skill does, when to use it, and the trigger phrases. Mention the challenge's concrete task, not generic "academic writing".
---
```

Body sections:

1. **When to use** — task triggers and non-triggers.
2. **Inputs** — `/input/case.json`, `/input/task.md`, any PDFs/images/data files;
   schema variability and how the script adapts.
3. **Outputs** — `/app/output/result.json` plus task-specific artifacts.
4. **Workflow** — numbered commands the agent can run, with absolute
   `/skills/weekly-skill/scripts/...` paths.
5. **Method / rubric** — the actual decision rules, thresholds, and boundary
   cases. This is the core; do not replace it with "use your judgment".
6. **Failure handling** — empty input, missing field, conflicting evidence,
   unreadable file, permission/API failure, partial result.
7. **Limits** — what the Skill does not do; no hidden benchmark claims.
8. **Minimal example** — synthetic, clearly marked.

## `result.json` minimum

Every challenge writes `/app/output/result.json` with:

```json
{
  "case_id": "<from case.json>",
  "challenge_id": "<this challenge>",
  "status": "ok | partial | empty | error",
  "output_contract": "<verbatim copy of case.json.output_contract, or null>",
  "summary": "<what was produced>",
  "artifacts": [{"path": "...", "kind": "...", "sha256": "..."}],
  "evidence": [{"claim": "...", "source": "...", "locator": "..."}],
  "uncertainty": ["..."],
  "missing": ["..."],
  "sources": [{"path": "...", "sha256": "...", "status": "ok|missing"}],
  "change_records": [{"at": "...", "action": "...", "version": "..."}],
  "validation": {"ok": true, "errors": []}
}
```

Add task-specific fields at the top level and inside `output_contract` aliases.
Never leave `case_id` or `status` out. If the input has an `output_contract`, copy
it verbatim and fill its recognized keys; unknown keys become `null` with a
`contract_compliance.unmapped` list.

## Script requirements

- Python 3.10+, standard library preferred. If a third-party library is genuinely
  required (e.g. `python-pptx`, `Pillow`, `pypdf`), declare it in README and
  SKILL.md, and degrade honestly if it is missing.
- Read the actual files; do not assume a field exists because the challenge label
  says so.
- Write partial results early; do not crash on a missing optional field.
- Deterministic: same input -> same output order/bytes where feasible.
- No network calls, no credentials.
- `validate.py` must re-read the input and check coverage, counts, required
  fields, hashes, and contract preservation. Exit 1 on structural errors.
- `selftest.py` must run a synthetic case end-to-end and print `SELF-TEST PASS`.

## Quality bar

- Every output item is traceable to an input file/field or a documented
  transformation.
- Every decision has a reason and a locator (page, figure, table, sentence,
  query id, record id).
- Ambiguity is escalated (`maybe`, `needs_review`, `uncertainty`), not hidden.
- The Skill states what it cannot do and what failed.
- No claim of an official score, a benchmark win, or a human review that did not
  happen.

## Efficiency

The evaluator has 64 model requests and 900 seconds per case. Keep the agent's
workflow short: one prepare command, one focused judgment/edit step, one finalize
command, one validate command. Do not require dozens of LLM calls. Prefer a
deterministic script plus one agent pass over a long multi-agent pipeline.

## Track-specific notes

- **Search**: reuse the Q1 engine's normalization/dedup/provenance ideas. Each
  challenge needs its own output: federated field provenance, incremental
  snapshots, coverage matrix, quality appraisal, or patent family/lifecycle.
- **Reading**: PDF text extraction, figure/table interpretation, translation,
  multi-document synthesis, formula checks, reproduction, data cleaning,
  nanopublications, knowledge graphs. Preserve page/paragraph anchors.
- **Writing**: manuscript drafting/editing, LaTeX, AI-like features, defensive
  language, terminology database. Preserve the author's claims and evidence
  strength; never invent citations or data.
- **Library**: ingestion/versioning, classification/dedup, source-linked QA,
  annotation retrieval. Use stable ids and provenance.
- **Research**: deep research, systematic review, frontier/trend, novelty.
  Separate retrieved evidence from inference; state coverage limits.
- **Review**: citation/fact checking, methods/statistics, argument consistency.
  Use severity levels and page/section locators.
- **Analysis**: cleaning, statistics, visualization, multi-step analysis. Report
  units, missingness, test assumptions, and reproducibility.
- **Graphics**: figure series consistency, arrow/layout repair, local edits,
  bilingual typesetting, XRD/battery/fluorescence/sample-count/image
  reconstruction/export validation. Scripts must edit the actual files and
  render a preview.
- **Slides**: paper-to-deck, generation/editing, template adaptation. Use
  `python-pptx` if available; render a PDF/PNG preview for inspection.
- **Experiment**: protocol generation, feasibility, parameter optimization,
  anomaly interpretation. Separate measured facts from proposed actions; include
  safety and resource constraints.
- **Plugins**: personal/group research workflow plugins. Provide a real,
  installable plugin structure and a dry-run example; no credentials.

## Delivery report

When finished, report:

- packages created, with paths;
- what each package's `run.py` actually does;
- which self-tests pass;
- known limitations and unimplemented parts;
- any challenge where the input schema is too uncertain to build a reliable
  handler.
