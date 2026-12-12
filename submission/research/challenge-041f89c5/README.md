# Scoped topic and novelty assessment — Skill package

`challenge-041f89c5`, Bohr Product 2026-12, Deep research track.

## What it does

Given a proposal and a finite prior-work corpus, the Skill:

1. decomposes the proposal into claims (supplied or cue-extracted);
2. types each claim (method/validation/performance/application);
3. compares each claim with every prior work using coverage and Jaccard;
4. labels the relation (identical/overlapping/related/distinct);
5. returns a claim verdict (`novel`, `incremental`, `not_novel`, `unclear`)
   with confidence, closest prior and shared terms;
6. returns a project verdict and lists missing evidence.

Novelty is scoped to the supplied corpus; `global_novelty_claim` and
`live_search` are always false.

## Quick start

```bash
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output
python scripts/validate.py --input /input/case.json --result /app/output/result.json
python scripts/selftest.py
```

Evaluator path: `/skills/weekly-skill/scripts/...`.

## Inputs

- `proposal` with title/abstract/claims/methods/data/context/evidence
- `prior_work[]` with title/abstract/claims/method/outcome/data/context
- optional `output_contract`

## Outputs

`result.json`, `novelty.md`, `claims.csv`, `comparisons.csv`, `prior_work.csv`,
`verdict.json`; `validation.json` after validation.

## Dependencies

Python 3.10+, standard library. No network, no semantic model, no embeddings.

## Limits

- Finite corpus; absence is not global novelty.
- Lexical coverage/Jaccard, not semantic entailment.
- Abstract-level only; full-text overlap may be missed.
- No patent/legal novelty, quality, feasibility or ethics assessment.
- Shallow English/Chinese stemming; other languages need case-specific terms.
- No official score.

## Maintenance

- Rules: `references/method.md`.
- Schema: `references/output-contract.md`.
- Failures: `references/failure-modes.md`.
- Run `scripts/selftest.py` after changing thresholds, typing cues or verdict
  rules.

## Synthetic example

`examples/mini_case.json` is invented: one proposal, 7 prior works. It is **not**
a formal case answer. See `examples/expected.md`.

Version 1.0.0.
