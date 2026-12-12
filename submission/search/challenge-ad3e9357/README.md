# Patent and technical-literature search Skill

`challenge-ad3e9357` — 专利与技术文献检索 / Patent and Technical Literature
Search.

Normalises patent publication numbers, groups publications into families,
selects a canonical member, parses claims, records legal status with explicit
caveats, and scores lexical technical relevance to the supplied problem. It
distinguishes family members from independent inventions and never gives legal
advice.

## Quick start

```bash
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output
python scripts/validate.py --input /input/case.json \
  --result /app/output/result.json --report /app/output/validation.json
python scripts/selftest.py
```

Synthetic example:

```bash
python scripts/run.py --input examples/mini_case.json --task examples/none.md --out /tmp/patent_mini
python scripts/validate.py --input examples/mini_case.json --result /tmp/patent_mini/result.json
```

## Outputs

| File | Content |
|---|---|
| `result.json` | families, members, canonical member, priority, claims, legal status, relevance, search summary, counts, contract echo |
| `families.csv` | one row per family |
| `claims.csv` | one row per claim |
| `report.md` | family table, independent-family checks, legal caveats, limits |
| `validation.json` | optional validator report |

## Guarantees

- **Publication numbers** normalised to country + body + kind; raw preserved.
- **Family grouping** by explicit id, shared priority, shared application, or a
  conservative title+assignee+priority rule; every union has a recorded rule.
- **Canonical member** prefers reported granted status, grant date, grant-type
  kind code, claims, earliest publication; reason emitted.
- **Priority** is the earliest member date; all dates/numbers listed; conflicts
  flagged.
- **Claims** split into independent/dependent with dependencies and type; no
  claims means `claims_available=false`, never invented text.
- **Legal status** is `reported`, `reported_unmapped`, `inferred_kind_code` or
  `unknown`; every family carries an as-of caveat and `not_legal_advice=true`.
- **Relevance** is transparent lexical coverage of title/abstract/claims with
  field weights and a separate independent-claim score.
- **Independent inventions**: similar titles are not merged without a shared
  family/priority/application; pairs are reported with reasons.
- **Search coverage**: queries, sources, failed sources and unmatched hits are
  retained; a failed source is never zero results.

## Dependencies

Python 3.10+, standard library only (`argparse`, `csv`, `difflib`, `hashlib`,
`json`, `re`, `unicodedata`, `datetime`, `pathlib`). No network, no credentials,
no official patent database.

## Limits

- Family grouping depends on supplied identifiers; official family definitions
  can differ.
- Under-merging is preferred to inventing a family relationship.
- Claim parsing is regex-based; unusual claim formats may be misparsed.
- Legal status is only as good as the supplied value/date; kind-code inference
  is not a register lookup.
- Technical relevance is lexical, not semantic, and is not claim scope,
  patentability, infringement or freedom-to-operate analysis.
- This package does not give legal advice.

## Tests

`scripts/selftest.py` covers an eight-record, five-family synthetic case:
three-member granted family, two-member granted family, pending method family,
independent near-identical-title family, and an incomplete family with no
claims/status; one source times out. It checks canonical selection, priority,
claims, relevance, independent relations, search alignment, legal caveats,
`validate.py`, determinism, empty/missing input. Current status:
`SELF-TEST PASS`.

## Maintenance

- Bump `VERSION` when rules change.
- Keep `references/method.md` and `references/output-contract.md` normative.
- Run `selftest.py` before submission.
- The package is self-contained and imports nothing from other challenges.
- Never add credentials, live endpoints or legal conclusions.
