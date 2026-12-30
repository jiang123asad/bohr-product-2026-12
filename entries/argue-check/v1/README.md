# Argument consistency and claim–evidence review — Skill package

`challenge-16d4414d`, Bohr Product 2026-12, Academic review track.

## What it does

Given a multi-section manuscript, the Skill:

1. maps abstract, introduction, methods, results, discussion and conclusion;
2. inventories claims, numbers, other quantities, direction and cue language;
3. builds a conservative **claim–evidence ledger** with a verbatim candidate
   sentence and locator for every summary claim;
4. maps explicit introduction aims to results/discussion delivery;
5. detects cross-section numeric, direction, significance, scope, certainty,
   causal, unmeasured-outcome and sample-size problems;
6. keeps unresolved links in `review_gaps` and fixed limits in `not_checked`;
7. returns located issues with all involved quotes, a correction and severity;
8. preserves `output_contract` verbatim, materialises known aliases and records
   a per-key contract audit.

## Quick start

```bash
python scripts/run.py --input examples/mini_case.json --out /tmp/argue-out
python scripts/validate.py --input examples/mini_case.json --result /tmp/argue-out/result.json
python scripts/run.py --input examples/mini_clean_case.json --out /tmp/argue-clean
python scripts/validate.py --input examples/mini_clean_case.json --result /tmp/argue-clean/result.json
python scripts/selftest.py
```

Evaluator path: `/skills/weekly-skill/scripts/...`. Add `--task /input/task.md`
and `--out /app/output` in the platform harness.

## Inputs

- `manuscript` with text/fulltext/sections/path
- optional `output_contract`
- task instructions in `/input/task.md` (read by the Agent; the script records
  what it did and did not check)

## Outputs

`result.json`, `consistency_report.md`, `issues.csv`, `sections.csv`,
`claims.csv`, `claim_evidence.csv`, `aims.csv`; `validation.json` after
validation.

## Contract and failure handling

- Known contract aliases are real keys in `result.json`; unknown keys stay
  `null` and are listed in `contract_compliance.unmapped`.
- `contract_compliance.checks` records presence, type and non-emptiness per key.
- No text -> `status: empty`; invalid case -> `status: error` (exit 2).
- Missing section -> medium issue; unmatched claim/aim -> `review_gaps`, not an
  issue; explicit hypothesis/prior-work attribution is guarded.
- See `references/failure-modes.md` for the full table.

## Dependencies

Python 3.10+, standard library. `pypdf` optional for PDFs.

## Limits

- Internal consistency and claim mapping only; no external fact/citation check.
- Lexical/bigram matching is a candidate screen, not semantic entailment.
- Missing sections or unmatched aims may be formatting/wording choices.
- No statistical re-analysis, causal inference, novelty or ethics judgement.
- No official score.

## Maintenance

- Rules: `references/method.md`.
- Schema: `references/output-contract.md`.
- Failures: `references/failure-modes.md`.
- Tests: `scripts/selftest.py` (seeded synthetic case, clean control and
  adversarial direction/statistical/contract regression).
- Synthetic fixtures: `examples/mini_case.json`,
  `examples/mini_clean_case.json`; neither is a formal case answer.

Version 1.1.0.
