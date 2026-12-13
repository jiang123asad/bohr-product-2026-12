# Methods and statistics review — Skill package

`challenge-9e7302fd`, Bohr Product 2026-12, Academic review track.

## What it does

Given a manuscript, the Skill:

1. detects the design and reported sample sizes;
2. checks randomization, blinding and missing-data handling;
3. inventories tests, p-values, effect sizes, confidence intervals and explicit CI
   levels (including 90%, 95% and 99%);
4. checks each outcome's own effect/CI/assumption reporting, multiplicity and invalid
   p-values, and conservatively reviews a same-estimate 95% CI excluding 0 with p > 0.05;
5. records sample-size-basis and variable-definition coverage facets;
6. returns located issues with severity, quote and recommendation;
7. summarises a nine-domain checklist and an overall severity.

## Quick start

```bash
python scripts/demo.py          # bundled synthetic manuscript, one command
```

For a real case:

```bash
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output
python scripts/validate.py --input /input/case.json --result /app/output/result.json
python scripts/selftest.py
```

Evaluator path: `/skills/weekly-skill/scripts/...`. The 3-minute roadshow
script is in `ROADSHOW.md`.

## Inputs

- `manuscript` with text/fulltext/sections/path
- optional `output_contract` (known aliases are materialised with real values)
- optional `task.md`, read and recorded in `result.json.scope`
- declared missing/unreadable sources are `partial` + `not_checked`, not silently empty

## Outputs

`result.json`, `methods_report.md`, `issues.csv`, `checklist.csv`,
`stats_inventory.csv`; `validation.json` after validation.

## Dependencies

Python 3.10+, standard library. `pypdf` optional for PDFs.

## Limits

- Reporting review only; no raw data, code or re-analysis.
- Cue-based, not a full CONSORT/STROBE/ROBINS-I appraisal.
- No power calculation, p-value recomputation or fraud detection.
- No judgement of novelty, importance or ethics.
- No official score.

## Maintenance

- Rules: `references/method.md`.
- Schema: `references/output-contract.md`.
- Failures: `references/failure-modes.md`.
- Run `scripts/selftest.py` after changing cue patterns, severities or checklist
  logic.

## Synthetic example

`examples/mini_case.json` + `examples/fixtures/manuscript.md` are invented. They
are **not** a formal case answer. See `examples/expected.md`.

Version 1.2.0.
