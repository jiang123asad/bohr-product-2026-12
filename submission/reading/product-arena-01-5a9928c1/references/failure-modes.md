# Failure modes

## No source

| Situation | Result |
|---|---|
| No PDF/text and no `case.text` | `status: "empty"`, no segments, `missing` names the source |
| Case path wrong | basename search; if still absent, `empty` with the path recorded |
| PDF scanned, no text layer | `partial`/`error`; no OCR text invented; agent must supply `text` or a transcript |
| Encrypted PDF | backend error recorded; `partial`; no fabricated source |

## No translation file

This is the normal prepare state.

- `status: "partial"`.
- All translatable segments have `target: null`, `status: "untranslated"`, and a
  critical `untranslated` QA entry.
- `coverage: 0`, `untranslated.md` lists every segment.
- The worksheet and `segments.json` are still complete.
- `summary` says no target text was supplied.

## Malformed translation file

| Problem | Action |
|---|---|
| Invalid JSON | treated as absent; `partial`; uncertainty says the file could not be parsed |
| List without `id` | ignored; unknown ids list records nothing |
| Target not a string | segment stays untranslated; warning |
| Unknown id | recorded in `unknown_translation_ids`; never applied elsewhere |
| Duplicate id in a list | last occurrence wins; warning |
| `translations` nested under another key | top-level `translations` is used if present, otherwise the dict itself |

## Missing or bad targets

| Problem | Code | Status |
|---|---|---|
| One segment has no target | `untranslated` | `partial` |
| Target is whitespace | `empty_translation` | `partial` |
| Target drops a number | `number_missing` (+ `number_added` if changed) | `partial` |
| Target drops a unit | `unit_missing` | `partial` |
| Target changes `[12]` to superscript/author-year | `citation_missing` | `partial` |
| Target changes `p = 0.03` | `equation_missing` / `number_missing` | `partial` |
| Target turns "may" into "证明" | `strength_upgrade` | `partial` |
| Target turns "no significant" into "significant" | `negation_lost` | `partial` |
| Target uses a different term | `glossary_term_missing` | warning |
| Multiple targets for one term | `terminology_inconsistent` | `partial` |
| Target much shorter than source | `target_very_short` | warning |

The Skill never rewrites a failing target. It records the issue and keeps the
text for human/agent correction.

## Garbled source

| Situation | Action |
|---|---|
| Replacement characters / control chars | segment still emitted; uncertainty notes the source quality |
| Mixed languages | detected majority language; segments may be mixed; no silent splitting |
| Broken hyphenation (`informa- tion`) | normalized by whitespace only; not repaired by guessing |
| References not under a heading | treated as body; QA still applies, but the reviewer should mark them |

## Glossary conflicts

| Situation | Action |
|---|---|
| Case and translator disagree | translator value overwrites, origin recorded |
| Term has several candidate translations | keep one consistent target; list candidates in `ambiguous_terms` |
| Term target is empty | not enforced; listed in `missing` |
| Term appears only in references | references are not translated; no enforcement |

## Target-language edge cases

| Situation | Action |
|---|---|
| Source and target identical | allowed; uncertainty says translation may be a no-op |
| Target language unsupported | defaults to the opposite of the source; uncertainty note |
| Task contains both Chinese and English instructions | case `target_language` wins; task regex is fallback |

## Contract / validation

| Situation | Action |
|---|---|
| Unknown contract key | `null` + `contract_compliance.unmapped` |
| Contract expects a flat target string | not produced; `segments` is the canonical structure; unknown key stays `null` |
| Validator reports duplicate ids | fix segmentation; never renumber after translation |
| Validator warns about dropped numbers | inspect `qa.json`; either fix the target or record the intentional exception |

## Status matrix

| Source | Translation | Critical QA | Status |
|---|---|---|---|
| yes | complete | 0 | `ok` |
| yes | complete | >0 | `partial` |
| yes | partial | any | `partial` |
| yes | none | — | `partial` |
| no | — | — | `empty` |
