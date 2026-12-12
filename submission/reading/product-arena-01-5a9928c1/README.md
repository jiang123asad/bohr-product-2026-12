# Source-aligned paper translator

A bilingual translation Skill for research papers. It segments the source into
stable ids with page/paragraph anchors, locks a glossary, and audits the agent's
translation for coverage, numbers, units, equations, citations, negation and
claim strength. It does not machine-translate.

Submission for `product-arena-01-5a9928c1` (Bohr Product 2026-12, Reading 03).

## Quick start

Requirements: Python 3.10+. Optional: PyMuPDF, pypdf or Poppler `pdftotext` for
PDF input. Standard library handles text input and all QA.

```bash
# 1. segments + worksheet
python scripts/run.py --input /input --task /input/task.md --out /app/output --work /app/work --stage prepare

# 2. translate /app/work/translations.json (see SKILL.md for the schema)

# 3. merge + audit
python scripts/run.py --input /input --task /input/task.md --out /app/output --work /app/work --stage finalize

# 4. independent validation
python scripts/validate.py --input /input --result /app/output/result.json --report /app/output/validation.json
```

Without a translation file, `run.py` still writes a complete `partial` result
with every segment marked untranslated. It never invents target text.

## What it does

1. Resolves the source PDF/text and the target language from the case and task.
2. Extracts headings, captions, body sentences and reference entries in reading
   order, with page/bbox/char-span locators.
3. Assigns stable segment ids (`h0002`, `p0003`, `c0015`, `r0018`).
4. Builds a glossary from the case, translator confirmations, abbreviations and
   repeated noun phrases.
5. Writes a compact worksheet and `segments.json`.
6. Loads `translations.json` (dict, list or case field), merges targets, records
   unknown ids.
7. Audits every segment:
   - numeric multiset equality;
   - unit preservation next to numbers;
   - citation/equation exactness;
   - glossary target presence and consistency;
   - negation and claim-strength direction;
   - coverage and target-length sanity.
8. Writes `bilingual.md/csv`, `qa.json`, `glossary.csv`, `untranslated.md` and
   `result.json`.

## Files

| Path | Role |
|---|---|
| `SKILL.md` | triggers, inputs/outputs, workflow, rubric, failure handling |
| `scripts/run.py` | segmentation, glossary, merge, QA, artifacts |
| `scripts/validate.py` | independent coverage/anchor/contract/hash checks |
| `scripts/selftest.py` | synthetic prepare/bad/fixed/empty test |
| `scripts/reading_common.py` | shared IO/PDF/validation helpers |
| `references/method.md` | segmentation, glossary and QA rules in detail |
| `references/output-contract.md` | fields and invariants |
| `references/failure-modes.md` | missing translation, garbled source, conflicts |
| `examples/mini_case.json` | synthetic input |
| `examples/mini_translations.json` | synthetic targets for the example |
| `examples/expected.md` | expected synthetic output |

## Self-check

```bash
python scripts/selftest.py
```

Expected: `SELF-TEST PASS`. The test prepares 17 segments, runs a deliberately
bad translation (dropped number/unit, strengthened hedge) and checks that QA
catches all three, then runs a corrected translation, validates it, and checks
the empty-source branch.

## Scope and limits

- No machine translation: target text must be supplied by an agent or human.
- QA is lexical; it cannot judge fluency or every nuanced paraphrase.
- Units must stay verbatim; localizing `mg/L` to `毫克/升` is flagged.
- Numbers written out as words instead of numerals are flagged.
- Reference entries, equations and numeric table cells are preserved, not
  translated.
- Claim-strength lexicons are finite; subtle hedges outside the list are missed.
- No claim of benchmark accuracy.

## Maintenance

- Version 1.0.0.
- Add a hedge/strong term in `HEDGES_EN`, `HEDGES_ZH`, `STRONG_EN`, `STRONG_ZH`;
  rerun `selftest.py`.
- Add a unit in `UNIT_RE`; keep the "unit follows a number" rule.
- Change segmentation in `build_segments` and update `references/method.md`.
- Keep the package under 50 UTF-8 files, 500 KB each, 2 MB total, no symlinks.

## License

Text and code are provided for this challenge submission. Add a project-level
license before public redistribution if required.
