# Failure modes — novelty assessment

## Input

| Situation | Behaviour |
|---|---|
| `case.json` missing/invalid | `status: error`, exit 2 |
| No title/abstract | `status: empty` |
| No explicit claims | extract cue sentences; fallback to first sentences |
| No prior work | every claim `unclear`, `partial`, explicit uncertainty |
| Prior work has only a title | title-only comparison; missing note |
| Duplicate prior ids | both compared; validator coverage mismatch |
| DOI not in input | validator error |
| Missing proposal methods/data | missing-evidence notes; comparison still runs |
| Missing evaluation plan | performance claim stays `unclear` |

## Comparison

| Situation | Behaviour |
|---|---|
| Claim < 4 content terms | verdict `unclear`, confidence <= 0.35 |
| Claim 4–5 terms and closest prior distinct | `novel` only if >= 5 terms |
| Prior very long, claim short | Jaccard low, coverage may still be high; both reported |
| Synonym not matched | relation may be `related`; this is a lexical limitation, not proof |
| Different method family | cannot be `identical`; at most `overlapping` |
| Same method family but low coverage | `related`/`distinct`, not `not_novel` |
| Structured fields missing | difference lists are sparse; no invention |

## Verdict

| Situation | Behaviour |
|---|---|
| Identical prior | `not_novel`, confidence 0.80 |
| Overlapping prior | `incremental`; differences list what may be new |
| Related only, specific claim | `novel` relative to corpus |
| Numeric performance claim, no evidence | `unclear`, `asserted_without_evidence` |
| Numeric performance claim, prior same benchmark | `unclear` at abstract level |
| No prior | `unclear`; never "novel" |
| All unclear | project `unclear`, partial |

Do not change a verdict by deleting the closest prior or shortening the claim.
Do not rewrite `novel` as "world-first".

## Project

- Mixed claim verdicts → `incremental`.
- Confidence caps: 0.55 with any unclear; 0.40 with < 3 prior works.
- A project verdict is not a funding recommendation and not a quality judgement.

## Contract and validation

`validate.py` fails on:

- claim/prior coverage mismatch;
- a comparison set that is not the full prior corpus;
- `closest_prior` not being the max-coverage work;
- a relation inconsistent with thresholds;
- an identical prior not producing `not_novel`;
- an overlapping prior not producing `incremental`;
- an unsupported performance claim not `unclear`;
- `global_novelty_claim` not false or `live_search` not false;
- scope without "supplied prior-work corpus";
- a DOI not present in the input;
- invalid confidence or missing basis;
- contract not preserved verbatim.

## What is never done

- No live prior-art or patent search.
- No global novelty claim from a finite corpus.
- No invented prior work, DOI, year or claim.
- No semantic entailment claim from lexical overlap alone.
- No judgement of scientific quality, feasibility, ethics or fundability.
- No official score or baseline claim.

## Permissions and APIs

There are no network or API calls. If an input path cannot be read (permission
denied, removed, or unreadable), the file is recorded as unreadable or missing,
the result is `partial`, and the Skill does not retry, request credentials, or
invent content.