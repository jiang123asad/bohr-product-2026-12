# Federated search merge Skill

`challenge-5c918ff0` — 多数据库联合检索 / Federated search across multiple databases.

The Skill reads the per-database responses in `/input/case.json`, normalises
bibliographic fields, resolves duplicate records with explainable decisions,
merges conflicting values under an explicit priority, and writes one auditable
record set. Every selected field keeps its `source_db`, `source_field`,
`raw_value`, `request` and `query`. Every source — including a source that timed
out or returned 403 — keeps a status row and appears in the coverage matrix.

## Quick start

```bash
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output
python scripts/validate.py --input /input/case.json --result /app/output/result.json \
  --report /app/output/validation.json
python scripts/selftest.py
```

For the synthetic example:

```bash
python scripts/run.py --input examples/mini_case.json --task examples/none.md --out /tmp/federated_mini
python scripts/validate.py --input examples/mini_case.json --result /tmp/federated_mini/result.json
```

## Outputs

| File | Content |
|---|---|
| `result.json` | full result, provenance, duplicate decisions, source status, coverage matrix, conflicts, evidence, uncertainty, contract echo |
| `merged_records.csv` | one row per unique work |
| `coverage_matrix.csv` | source × field presence, failed sources included |
| `review.md` | human-readable source status, coverage and conflicts |
| `validation.json` | independent validator report (optional `--report`) |

## Dependencies

- Python 3.10 or newer.
- Standard library only (`argparse`, `csv`, `difflib`, `hashlib`, `json`, `re`,
  `unicodedata`, `pathlib`, `datetime`).
- No network access, no API keys, no credentials, no third-party packages.

## What it does not do

- It does not query Crossref, PubMed, OpenAlex, arXiv or any live service.
- It does not screen for relevance or decide inclusion/exclusion.
- It does not measure global recall; it only reports field presence across the
  responses supplied in the case.
- It does not prove a merged identity is correct; ambiguous pairs are flagged in
  `near_miss_pairs` or `conflicts` for human review.

## Input variability

The adapter accepts list-of-block, dict-of-block, single-block, nested
`response.results`, dict-of-record-id and flat-record inputs. It recognises
common field aliases and nested identifier objects (`ids`, `identifiers`,
`external_ids`). If the real case uses a container name that is not in
`CONTAINER_KEYS`, add it to that tuple; no other code change is required.

`case.json.source_priority` and `case.json.field_priority` override the default
priority. The effective values are echoed in `result.parameters`.

## Tests

`scripts/selftest.py` runs four scenarios: the synthetic five-source case, a
flat record list grouped by `source`, an empty case, and a missing case. It also
runs `validate.py` and checks determinism. Current status: `SELF-TEST PASS`.

## Maintenance

- Bump `VERSION` in `scripts/run.py` on rule changes.
- Keep `references/method.md` and `references/output-contract.md` in sync with
  the code; both are normative.
- Run `selftest.py` before every submission.
- The package is self-contained; it imports nothing from other challenge
  directories.
- Do not add credentials, cookies or private endpoints to the package.
