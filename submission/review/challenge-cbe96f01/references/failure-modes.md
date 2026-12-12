# Failure modes — citation and fact check

## Input

| Situation | Behaviour |
|---|---|
| `case.json` missing/invalid | `status: error`, exit 2 |
| No cited claims | `status: empty` |
| No references | every check `unverifiable`; `partial` |
| Reference title only | `unverifiable`, never supported |
| Abstract only | support allowed, `basis: abstract` |
| PDF without text layer | `no_text_available`, not support |
| Retracted reference | `unverifiable`, flagged |
| Duplicate DOI/title | grouped; both preserved |
| Uncited reference | listed, not deleted |
| Marker out of range | dangling, `unverifiable` |
| Author-year ambiguous | unresolved/dangling; no guessed match |
| Missing `index` | list position used; notes if numeric mapping is ambiguous |

## Passage search

| Situation | Behaviour |
|---|---|
| Quote not verbatim | not used; `not_found` |
| Only title matches | no support |
| Different outcome (SOC vs DOC) | `outcome_mismatch`, not a contradiction |
| Same outcome, opposite direction | `contradicted` |
| Same outcome, different number | `contradicted` at coverage >= 0.50 |
| Claim says "all"/"always" from one study | `partially_supported`, scope overreach |
| Coverage 0.30–0.55 | `partially_supported` |
| Coverage < 0.30 | `not_found` |
| Empty reference text after extraction | `no_sentence_extracted`, unverifiable |

Do not upgrade `not_found` to `contradicted`: no passage supporting a claim is not
evidence that the claim is false.

## Status integrity

| Situation | Behaviour |
|---|---|
| `supported` without quote | validation error |
| `contradicted` without quote | validation error |
| `unverifiable` with a support quote | validation error |
| basis mismatches reference text type | validation error |
| title-only support | validation error |
| numeric marker resolves to another index | validation error |
| count mismatch | validation error |

## Contract

Unknown keys get a `null` placeholder and appear in `contract_compliance.unmapped`.
Do not silently drop a reviewer key.

## What is never done

- No live search or full-text retrieval.
- No invented quote, locator, reference, DOI or page.
- No support from a title or from "the abstract probably says".
- No retracted source used as support.
- No claim that `not_found` proves falsehood.
- No plagiarism or image-integrity judgement.
- No official score or baseline claim.

## Permissions and APIs

There are no network or API calls. If an input path cannot be read (permission
denied, removed, or unreadable), the file is recorded as unreadable or missing,
the result is `partial`, and the Skill does not retry, request credentials, or
invent content.