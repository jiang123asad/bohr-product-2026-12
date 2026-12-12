# Failure modes — source-linked QA

## Input failures

| Situation | Behaviour |
|---|---|
| `case.json` missing/invalid | `status: error`, exit 2, no fabricated answer |
| No documents, questions present | every answer `not_in_library`, `partial`; `closest_documents` empty |
| No questions, documents present | index built, `status: partial`, no answer claimed |
| Both empty | `status: empty` |
| Document path missing | document row with `error`, excluded from retrieval, `partial` |
| PDF without a text layer | extraction error; document is not citable |
| `pypdf` not installed | explicit error string; no invented PDF text |
| Empty document | unreadable; not cited |

## Answer failures

| Situation | Behaviour |
|---|---|
| No query term matches | `not_in_library`; `missing_terms` lists them |
| One generic term only | `not_in_library` unless coverage ≥ 0.75; avoids confident one-word answers |
| A document covers half the question | `not_in_library` unless at least two terms match and coverage ≥ 0.45 |
| Two documents disagree | both quoted, `CF###`, `resolution: unresolved`, confidence 0.35 |
| Same sentence appears in two docs | duplicate text is de-duplicated from evidence |
| Superseded version would answer | excluded unless the question names that version |
| Question names a nonexistent `vN` | scope falls back to latest; `scope` says so |
| Long answer needs synthesis | only extractive quotes; no paraphrase is presented as fact |

## Agent-answer failures

| Situation | Behaviour |
|---|---|
| Quote not verbatim | whole answer rejected; baseline kept; reason in `uncertainty` |
| Locator not found | rejected |
| `source_id` unknown | rejected |
| Locator belongs to another source | rejected |
| Empty answer text | rejected |
| `answers.json` malformed | baseline kept; parser error in `uncertainty` |
| Agent answer for unknown question | ignored and reported |
| Agent adds a new source | impossible: only indexed source ids are accepted |

The rejection is all-or-nothing per answer. A partially valid set of sentences is
not silently mixed with the baseline, because that would hide which sentence came
from which process.

## Conflict handling

- Conflict detection is conservative: different source, term overlap ≥ 0.25, and
  either opposite polarity or different number sets.
- `different numbers` is a flag, not proof: different units or time points can
  trigger it. The record says `reason: different numbers`; a human decides.
- The Skill never ranks sources by citation count, journal, or recency to resolve
  a conflict.
- `not_in_library` is not used for a conflict: the library does contain evidence,
  it just disagrees.

## Locator failures

- A locator is validated by re-segmenting the indexed text, not by parsing the
  string alone. A syntactically plausible but nonexistent locator fails.
- Page markers that are not recognised remain part of the section/paragraph text;
  the locator still resolves, but the page may be 1. The limitation is documented.
- If the document text changes after indexing, `index.json.sha256` no longer
  matches and validation fails rather than citing the wrong paragraph.

## Contract failures

Unknown contract keys are echoed in `output_contract` but set to `null` at top
level and listed in `contract_compliance.unmapped`. Known keys are filled with
the corresponding arrays (`answers`, `citations` → `evidence`, `not_in_library`,
`evidence_table`, `unresolved`). The contract object itself is never mutated.

## What is never done

- No web search or database lookup.
- No answer without `source_id` + locator.
- No citation to a document that was not supplied.
- No invented page number, section name, quote or statistic.
- No claim that `not_in_library` means the proposition is false.
- No claim of an official score.

## Permissions and APIs

There are no network or API calls. If an input path cannot be read (permission
denied, removed, or unreadable), the file is recorded as unreadable or missing,
the result is `partial`, and the Skill does not retry, request credentials, or
invent content.