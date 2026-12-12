# Evidence-bound nanopublications

Split claims into single subject-predicate-object assertions, bind each to an
exact quote with page/paragraph/char-span and source metadata, run quality
checks, and export JSON-LD plus a flat table. Fabricated quotes are rejected,
not repaired.

Submission for `product-arena-09-0e8befd4` (Bohr Product 2026-12, nanopublications).

## Quick start

```bash
python scripts/run.py --input /input --task /input/task.md --out /app/output --work /app/work
python scripts/validate.py --input /input --result /app/output/result.json --report /app/output/validation.json
```

Requirements: Python 3.10+; optional PyMuPDF/pypdf/poppler for PDF text.

## What it does

1. Reads PDF/text/JSON paragraphs, preserving page, paragraph id, bbox and
   sentence char span.
2. Without agent assertions, extracts claim sentences and splits compounds at
   `;` / `, and|while|whereas|but`; each candidate is literal text.
3. With `/app/work/assertions.json`, accepts only assertions whose quote is
   verbatim in the declared paragraph.
4. Builds subject/predicate/object with a local controlled relation vocabulary
   (`increases`, `decreases`, `associated_with`, `causes`, `no_effect`,
   `measured_as`, `part_of`, `reports`).
5. Runs quality checks: missing/unknown evidence, quote mismatch, subject/object
   not in evidence, numeric mismatch, overbroad, causal overreach, negation,
   missing metadata, duplicates.
6. Exports `nanopubs.jsonld` (`@graph` of assertion/provenance/pubinfo),
   `assertions.csv`, `quality.json`, `quality-report.md`, `result.json`.

## Status rules

- `empty`: no readable text.
- `partial`: no assertions, heuristic-only, or any rejected assertion.
- `ok`: agent-supplied assertions, all verified, no rejections.
- Confidence is a provenance/quality score, not truth probability.

## Files

| Path | Role |
|---|---|
| `SKILL.md` | triggers, schema, workflow, method, limits |
| `scripts/run.py` | paragraphs, claims, SPO, evidence, quality, JSON-LD |
| `scripts/validate.py` | assertion/evidence/JSON-LD integrity |
| `scripts/selftest.py` | heuristic + bad + good + empty test |
| `scripts/reading_common.py` | shared IO/PDF/validation helpers |
| `references/method.md` | splitting/SPO/quality rules |
| `references/output-contract.md` | schema |
| `references/failure-modes.md` | fabricated quote, missing metadata, duplicates |
| `examples/mini_case.json` | synthetic case |
| `examples/mini_paper.txt` | synthetic paper |
| `examples/mini_assertions.json` | synthetic agent assertions |
| `examples/expected.md` | expected synthetic output |

## Self-check

```bash
python scripts/selftest.py
```

Expected: `SELF-TEST PASS`. The synthetic text has five sentences. Heuristic mode
returns at least three candidates with exact quotes and `partial`. A supplied
file with two good assertions, one fabricated quote and one object absent from
the evidence accepts three quotes, rejects one, and stays `partial`. A corrected
file gives two verified assertions, `status: ok`, a two-node JSON-LD graph and
validator exit 0. The empty branch returns `empty`.

## Limits

- Heuristic SPO boundaries are not semantic parsing; review them.
- Local relation vocabulary; no external ontology alignment.
- No external verification or registry publication.
- No OCR.
- JSON-LD `rel:` namespace is a documented placeholder.
- Only supplied text is covered.

## Maintenance

Version 1.0.0. Add relation cues in `RELATIONS`, quality checks in `assess`,
metadata fields in `source_metadata`; rerun `selftest.py`.

No credentials, no network, no author-specific files.
