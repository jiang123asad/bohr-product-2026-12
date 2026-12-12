# Cross-section consistency review — Skill package

`challenge-16d4414d`, Bohr Product 2026-12, Academic review track.

## What it does

Given a multi-section manuscript, the Skill:

1. maps abstract, methods, results, discussion and conclusion;
2. inventories claims, numbers, direction, universal/causal/certainty language;
3. compares abstract/discussion numbers with results;
4. detects universal claims beyond limited evidence, certainty escalation, causal
   language without mechanism evidence, unmeasured outcomes and policy overreach;
5. returns located issues with all involved quotes, a correction and severity;
6. reports an overall severity and section map.

## Quick start

```bash
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output
python scripts/validate.py --input /input/case.json --result /app/output/result.json
python scripts/selftest.py
```

Evaluator path: `/skills/weekly-skill/scripts/...`.

## Inputs

- `manuscript` with text/fulltext/sections/path
- optional `output_contract`

## Outputs

`result.json`, `consistency_report.md`, `issues.csv`, `sections.csv`,
`claims.csv`; `validation.json` after validation.

## Dependencies

Python 3.10+, standard library. `pypdf` optional for PDFs.

## Limits

- Internal consistency only; no external fact/citation check.
- Cue-based, not formal argumentation mining.
- Missing sections may be formatting choices; flagged, not assumed.
- No statistical re-analysis, no causal inference, no novelty judgement.
- No official score.

## Maintenance

- Rules: `references/method.md`.
- Schema: `references/output-contract.md`.
- Failures: `references/failure-modes.md`.
- Run `scripts/selftest.py` after changing cues, issue types or severity.

## Synthetic example

`examples/mini_case.json` + `examples/fixtures/manuscript.md` are invented. They
are **not** a formal case answer. See `examples/expected.md`.

Version 1.0.0.
