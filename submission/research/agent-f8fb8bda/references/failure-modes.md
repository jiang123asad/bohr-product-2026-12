# Failure modes — deep research synthesis

## Input

| Situation | Behaviour |
|---|---|
| `case.json` missing/invalid | `status: error`, exit 2 |
| No question, no papers | `status: empty` |
| Question, no papers | every sub-question becomes a gap; `partial`; no evidence fabricated |
| Paper path missing | metadata-only; any findings with quotes cannot be verified and are excluded |
| `findings` not a list | ignored; abstract extraction used |
| Duplicate paper ids | result keeps duplicate ids; validator flags; no silent merge |
| Duplicate evidence locators | second item skipped within the same paper |
| Year malformed | `null`; design ordering falls back to 0 for recency |

## Evidence

| Situation | Behaviour |
|---|---|
| Quote not verbatim | `verified: false`, reason, excluded from claims, listed in uncertainty |
| Locator wrong but quote exists | locator is repaired by searching the paper; `mapping`/verification records the real locator |
| Locator wrong and quote absent | unverified; not cited |
| Abstract has no result sentence | paper contributes no evidence; coverage reflects it |
| A paper has 3 findings | all can be evidence; finding claims cap at 3 per sub-question |
| Unmapped evidence | kept in `evidence.csv`, excluded from claims, uncertainty lists it |
| Direction unclear | `unclear`; not used as an increase/decrease |
| Outcome differs (SOC vs DOC leaching) | not treated as a contradiction |

## Claims

| Situation | Behaviour |
|---|---|
| Sub-question with no evidence | one `gap` claim, confidence 0.2, no citations; text says "corpus gap, not proof" |
| Sub-question with one paper | `partial` coverage; finding + inference; inference says "across 1 paper" |
| Opposite directions | `contradiction` claim; both papers cited; unresolved |
| Agent claim cites unknown evidence | rejected entirely; baseline kept; uncertainty records it |
| Agent claim has no evidence | rejected |
| Agent claim leaves a sub-question uncovered | baseline claims for the other sub-questions are retained; validator still requires every SQ to have a claim |
| Agent claim changes only SQ1 | baseline SQ1 claims replaced; SQ2–SQ5 kept |

## Confidence

- A confidence without `confidence_basis` is a validation error.
- Confidence above 0.90 for a finding or 0.85 for an inference is capped.
- Confidence is not a p-value, not a probability of truth, and not comparable
  across different questions.
- A gap's 0.20 reflects confidence that the snapshot lacks evidence, not that the
  phenomenon is absent.

## Contract and validation

`validate.py` fails on:

- a claim citing a missing evidence id;
- a non-gap claim with no evidence;
- an inference or finding whose quote is not verbatim;
- a locator that does not resolve;
- a confidence outside [0,1] or a missing basis;
- coverage counts that disagree with the evidence table;
- a contradiction whose directions are not opposite;
- a sub-question with no claim;
- a DOI in the output that was not in the input;
- a contract that is not preserved verbatim.

Do not fix a failure by deleting the claim or the paper. Correct the evidence
link or mark the item unverified and explain it.

## What is never done

- No live search, DOI lookup, or citation generation.
- No paper, quote, year, DOI or number is invented.
- No "the literature shows" statement from a finite snapshot.
- No gap promoted to "no one has studied this".
- No silent resolution of contradictory findings.
- No official score or baseline claim.

## Permissions and APIs

There are no network or API calls. If an input path cannot be read (permission
denied, removed, or unreadable), the file is recorded as unreadable or missing,
the result is `partial`, and the Skill does not retry, request credentials, or
invent content.