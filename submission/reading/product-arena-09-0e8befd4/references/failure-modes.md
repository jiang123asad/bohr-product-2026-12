# Failure modes

## No readable paper

| Situation | Action |
|---|---|
| No PDF/text/JSON paragraphs | `empty`; no assertions |
| Scanned PDF with no text layer | no OCR; `empty`/`partial`; no invented text |
| Encrypted PDF | error/partial; source recorded; no fabricated quotes |
| Only figures/tables | not parsed in v1; no invented caption claims |

## No claims

| Situation | Action |
|---|---|
| Paragraphs exist but no claim cue | `partial`; missing claim sentences |
| Agent file empty | heuristic mode (if paragraphs) |
| All clauses too short | no assertions; `partial` |
| Claims only in a language without cue words | missed; `partial`; use agent assertions |

## Agent-supplied assertion failures

| Problem | Action |
|---|---|
| No quote | rejected, listed |
| Quote not verbatim | rejected, never substituted |
| Paragraph id missing | rejected |
| Subject/object empty | rejected |
| Object not in quote | rejected (`object_not_in_evidence`) |
| Subject not in quote | rejected |
| Numbers differ from quote | rejected (`numeric_mismatch`) |
| Unknown predicate | normalized to `reports`; relationship direction is not trusted |
| Duplicate assertion | `needs_review`, retained |
| Wrong status requested (e.g. verified) | recomputed; the agent cannot force verified |

`accepted_supplied` counts quote-valid items; quality may still reject one.

## Evidence problems

| Situation | Action |
|---|---|
| Quote spans two sentences | accepted only if verbatim in the paragraph raw block |
| Quote > 500 chars | warning; not minimal |
| Quote from a figure caption | treated as text; `evidence_type: text` in v1 |
| Page missing but paragraph present | accepted |
| Page/paragraph both missing | rejected |
| Paragraph id collisions | last/longest raw block used for verification; reviewer should check |

## Entity / relation problems

| Situation | Action |
|---|---|
| Heuristic subject boundary wrong | `needs_review`; agent assertion needed |
| Multi-word object truncated | `needs_review`; check |
| `no effect` with negation | polarity negative; no_effect relation |
| Causal predicate + hedge | warning `causal_overreach`; not upgraded |
| Negated causal | warning `negated_causal` |
| Entity type unknown | allowed; labelled `unknown` |
| Same entity different surface form | separate normalized ids unless identical slug; no cross-paper merge |

## Metadata

| Situation | Action |
|---|---|
| No DOI | warning; `doi: null` |
| No title | warning if DOI also missing |
| Authors absent | null; uncertainty note |
| Year absent | null |
| License absent | null |
| DOI/title supplied in case | used verbatim; not verified externally |

No metadata is invented.

## JSON-LD / schema

| Situation | Action |
|---|---|
| No assertions | no graph nodes; `nanopubs.jsonld` may be absent |
| Graph/node mismatch | validator error |
| Local `rel:` namespace | documented placeholder; no ontology claim |
| External registry requested | not contacted; `urn:nanopub:` local IDs |
| Duplicate `@id` | should not occur; validator catches duplicate assertion ids |

## Status / validation

| Situation | Action |
|---|---|
| Any rejected | `partial` |
| Heuristic only | `partial` |
| All supplied verified | `ok` |
| `ok` with rejected | validator error |
| `ok` with needs_review | invalid; status must be partial |
| Confidence outside [0,1] | validator error |
| Verified with critical flag | validator error |

## Scientific honesty

- A verified assertion means "the quote supports this SPO under the checks", not
  "the claim is true".
- Confidence is not a probability of truth.
- Hedged associations are not rewritten as causation.
- Unsupported subjects/objects are rejected, not filled from common knowledge.
- No external database verification is claimed.
