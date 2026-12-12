# Deep research evidence synthesis — Skill package

`agent-f8fb8bda`, Bohr Product 2026-12, Deep research track.

## What it does

Given a research question and a finite paper/evidence snapshot, the Skill:

1. uses supplied sub-questions or generates a five-part decomposition;
2. verifies every supplied quote against the actual paper text;
3. maps evidence to sub-questions (explicit id or lexical coverage);
4. writes findings, explicitly labelled inferences, gaps and contradictions;
5. reports coverage per sub-question (papers, not quotes);
6. attaches a confidence and a confidence basis to every claim;
7. never invents a citation, DOI or study.

## Quick start

```bash
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output
python scripts/validate.py --input /input/case.json --result /app/output/result.json
python scripts/selftest.py
```

Evaluator path: `/skills/weekly-skill/scripts/...`.

## Inputs

- `research_question`
- `papers[]` with `paper_id`, `title`, `abstract`/`text` or `path`, `year`,
  `doi`, `design`, and optional `findings[]`
- optional `sub_questions[]`
- optional `output_contract`

A finding is `{quote, locator?, sub_question_id?, direction?, outcome?, kind?}`.
Quotes are verified; unverified quotes are never cited.

## Outputs

`result.json`, `synthesis.md`, `evidence.csv`, `claims.csv`, `coverage.csv`,
`decomposition.json`; `validation.json` after validation.

## Dependencies

Python 3.10+, standard library. PDF text requires optional `pypdf`; without it
the paper can still be used from supplied abstract/findings, but full-text
quotes cannot be verified.

## Limits

- Finite snapshot, no live search.
- Template decomposition when sub-questions are not supplied.
- Sentence-level extraction; no tables/figures.
- Shallow design labels, not a risk-of-bias appraisal.
- Gap = absent from this snapshot, not from the literature.
- Confidence is a heuristic, not a probability of truth.

## Maintenance

- Rules: `references/method.md`.
- Schema: `references/output-contract.md`.
- Failures: `references/failure-modes.md`.
- Run `scripts/selftest.py` after changing decomposition, mapping thresholds,
  direction cues or confidence formulas.

## Synthetic example

`examples/mini_case.json` and `examples/fixtures/papers/` are invented. They are
**not** a formal case answer. See `examples/expected.md`.

Version 1.0.0.
