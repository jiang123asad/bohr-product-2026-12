# Output contract

`result.json` is UTF-8 JSON. Segment order and ids are deterministic for the
same input.

## Required top-level fields

| Field | Type | Meaning |
|---|---|---|
| `case_id` | string | from the case; `unknown-case` if absent |
| `challenge_id` | string | `product-arena-01-5a9928c1` |
| `status` | `ok \| partial \| empty \| error` | overall outcome |
| `output_contract` | any | verbatim case contract or `null` |
| `summary` | string | coverage and the main limitation |
| `artifacts` | list | `{path, kind, sha256, bytes, note}` |
| `evidence` | list | `{claim, source, locator, quote, kind}` |
| `uncertainty` | list | disclosed limits |
| `missing` | list | absent translations, glossary targets, source fields |
| `sources` | list | `{path, sha256, status, bytes, note}` |
| `change_records` | list | `{at, action, version}` |
| `validation` | object | `validate.py` report |
| `contract_compliance` | object | `preserved`, `mapped`, `unmapped`, `null_keys` |

## Translation fields

| Field | Type | Invariant |
|---|---|---|
| `source_language` | `en`/`zh` | detected |
| `target_language` | `en`/`zh` | resolved from case/task/default |
| `segments` | list | every source segment exactly once |
| `segment_count` | int | equals `len(segments)` |
| `translatable_count` | int | `sum(translatable)` |
| `translated_count` | int | translatable with non-empty target |
| `coverage` | float | `translated_count / translatable_count` |
| `glossary` | object | source term -> entry |
| `glossary_count` | int | `len(glossary)` |
| `term_usage` | object | term -> segment ids where it occurs |
| `terminology_inconsistent` | object | term -> multiple target forms |
| `qa_summary` | object | critical, warnings, by_code, checks |
| `qa_violations` | list | one object per issue |
| `unknown_translation_ids` | list | ids in the translation file not in source |
| `translation_file` | string/null | path used |
| `worksheet` | string | `translation-worksheet.md` |

## Segment fields

| Field | Invariant |
|---|---|
| `id` | unique, stable, matches `^[hpcrt]\d{4}$` |
| `type` | `heading \| caption \| body \| numeric_block \| reference \| table_header` |
| `text` | non-empty source text, verbatim |
| `translatable` | boolean |
| `page` | 1-based page or virtual page 1 |
| `bbox` | `[x0,y0,x1,y1]` or `null` for text-only |
| `section` | current heading or `null` |
| `source` | input path or case text locator |
| `char_span` | `[start,end]` within the block, or `null` |
| `sentence_index` | 0-based sentence index or `null` |
| `protected_tokens` | list of `{text, kind, count}`: number, unit, citation, equation, identifier, year |
| `target` | translated string or `null` |
| `status` | `translated \| untranslated \| preserved_source` |
| `qa` | list of `{code, severity, detail}` |
| `reason` | why a non-translatable segment is preserved |

## Glossary entry

```json
{"source": "widget", "target": "部件", "status": "confirmed",
 "origin": "case.json", "count": 3, "abbreviation": null, "note": null}
```

- `status`: `confirmed`, `needs_translation`, `ambiguous`, `rejected`.
- `target: null` means the term is a prompt, not an enforced translation.

## QA violation

```json
{"code": "number_missing", "severity": "critical",
 "segment_id": "p0005", "detail": "numbers absent from target: ['0.03']"}
```

Documented codes:

| Code | Severity | Meaning |
|---|---|---|
| `untranslated` | critical | no target for a translatable segment |
| `empty_translation` | critical | target is empty |
| `number_missing` / `number_added` | critical | numeric multiset changed |
| `unit_missing` | critical | unit following a number not preserved |
| `citation_missing` | critical | bracket/author-year marker changed |
| `equation_missing` | critical | inline `x = number` changed |
| `glossary_term_missing` | warning | chosen term not used |
| `negation_lost` | critical | source negation absent from target |
| `strength_upgrade` | critical | hedge became assertion |
| `strength_downgrade` | warning | strong claim weakened |
| `terminology_inconsistent` | critical | one term, several targets |
| `target_very_short` | warning | possible omission |

## Counts and status

- `coverage` is a float in `[0,1]`; `translated_count` counts only translatable
  segments with non-empty target.
- `status: ok` requires coverage 1.0 and zero critical violations.
- `status: partial` covers missing translations and any critical QA.
- `empty`: no source text. `error`: source/backend failure.

## Contract aliases

`translation`/`bilingual`/`segments` -> `segments`; `glossary`/`terminology` ->
`glossary`; `untranslated` -> `untranslated`; `qa`/`quality` -> `qa_summary`;
`source_language`, `target_language`, `coverage` direct.

Unknown keys become `null` and are listed in `contract_compliance.unmapped`.

## Validator invariants

1. Required keys, status vocabulary, case id, contract echo, artifact/source
   hashes.
2. Segment ids unique; source text non-empty; page present; `translatable` set.
3. Translatable segments have `protected_tokens`; targets are strings.
4. Counts/coverage match the arrays.
5. Glossary entries are objects with a status; `glossary_count` matches.
6. `qa_summary.critical` equals the number of critical violations; every
   violation has a code and severity.
7. `status: ok` implies coverage 1.0 and zero critical violations.
8. Warnings (not errors) for dropped numbers/citations, missing bbox on text
   input, or unknown translation ids.
