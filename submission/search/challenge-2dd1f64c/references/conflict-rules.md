# Conflict and duplicate rules

Every rule below is implemented in `scripts/screen.py`; the output field that
records the decision is named so that a reviewer can find it.

## 1. Precedence

When rules conflict, apply them in this order:

1. **Retraction / non-research** — a retracted paper is not evidence, even if its
   topic matches.
2. **Duplicate/version** — a duplicate row is accounted for under its canonical
   work; it does not get a second vote.
3. **Hard exclusion** — an explicit exclusion criterion (wrong object, wrong
   population, outside a hard year range, excluded publication type).
4. **Relevance** — direct / indirect / irrelevant.
5. **Soft preference** — recency, design strength, metadata completeness.

The order is visible in the reason codes: `R8` (non-research) beats `R7`
(duplicate), which beats `R1`/`R2`/`R3`/`R4`.

## 2. Duplicate and version detection

| Signal | Merge? | Canonical choice |
|---|---|---|
| Same normalized DOI | yes | Published version; then most complete; then newest |
| Same arXiv id (version suffix stripped) | yes | Published version if one exists |
| Same PMID | yes | Published version |
| Near-identical title + same first author + year within 2 | yes | Published version; then most complete |
| One title is a prefix of the other (>=10 CJK chars or >=18 Latin chars) + compatible author/year | yes | The longer, more complete record |
| Same title/author but both years present and more than 2 years apart | no | Keep conflict-separated groups with distinct group ids |
| Same title/author but different DOIs on ordinary records | no | Do not let title evidence override identifiers |
| Explicit preprint + published version with different repository/journal DOIs, near-identical title/author and compatible years | yes | Published version; this preserves the mini-case cross-version behavior |
| Same title, different authors | no | Keep both; note possible related work |
| Same topic, different study | no | Keep both; do not merge on topic alone |

Normalization:

- DOI: lowercase, strip `https://doi.org/`, `doi:`, URL-decode `%2F`, strip
  trailing punctuation.
- Title: Unicode NFKC, lowercase, remove URLs, remove `arxiv`/`biorxiv`/`medrxiv`/
  `preprint`/`预印本`/`手稿` markers and version suffixes, collapse punctuation.
- arXiv: strip `arXiv:` and `vN`. An arXiv id on a formal journal article is a
  cross-version identifier, not by itself a preprint flag; explicit preprint
  type/venue/DOI still controls.

The output records one `duplicates` group per unique work:

```json
{
  "group_id": "VG9684a1d9",
  "canonical_id": "p1",
  "member_ids": ["p1", "p2"],
  "reason": "same DOI (10.1000/...); near-identical title/author/year"
}
```

Every non-canonical row keeps its own id and gets:

```json
{
  "label": "exclude",
  "sublabel": "duplicate_version",
  "duplicate_of": "p1",
  "version_role": "preprint" | "duplicate",
  "reason_codes": ["R7"]
}
```

If a canonical record inherits a judgment from another version, each inherited
evidence object includes `source_id: "<donor id>"`. The validator checks that
quote against the donor, not against unrelated canonical wording. Without this
field, a cross-version quote must not be presented as canonical-record evidence.

## 3. Same study, multiple reports

Do **not** merge a primary-outcome paper with a long-term follow-up, a secondary
analysis, or a protocol just because the trial name or author list matches. Merge
only on an identifier or a near-identical title/author/year. If the relationship
is plausible but not proven, keep both and add a note; an over-merge loses
evidence and is worse than a duplicate.

## 4. Conflicting annotations

Input annotations can be explicit fixtures (for example, two annotators disagree).
The Skill:

1. collects all labels per record from `annotations`, `annotator_labels`,
   `labels`, `votes`, `screening_votes` or `decisions`;
2. normalizes them to keep/maybe/exclude or direct/indirect/irrelevant;
3. if they differ, records a `conflicts` entry and sets `maybe/conflict` with
   `R9`, unless the agent has already resolved the record with evidence;
4. never averages the labels or silently picks one.

The agent can resolve a conflict by citing a sentence that establishes the
object, population or design. The resolution is visible in `judged_by: agent`
and the `notes` field.

## 5. Missing metadata

| Missing field | Effect | Output |
|---|---|---|
| Title | Keep `title` empty, mark insufficient, and never substitute an abstract prefix | `missing.missing_title_ids`, `R6` |
| Abstract | Judge from title; `maybe/insufficient_info` unless clearly out of scope | `missing.missing_abstract_ids`, confidence <= 0.45 |
| Year | `time: unknown`; do not exclude solely for this | `missing.missing_year_ids` |
| DOI | No effect on relevance; lowers metadata score | `missing.missing_doi_ids` |
| Venue/authors | No effect on relevance; lowers metadata score | `metadata_missing` per row |

Never fill a missing DOI, year or author from memory or from a different record.

## 6. Empty, unreadable and partial cases

| Case | Status | Behavior |
|---|---|---|
| `candidates: []` | `empty` | Empty result, no fabricated records, explicit note |
| `case.json` missing | `error` | Error result with the path, no records |
| Some records unjudged | `partial` | Heuristic fallback, `judged_by: heuristic`, unjudged ids listed |
| Unmodified heuristic template | `partial` | Fingerprint/prefill marker prevents false `agent` provenance |
| Malformed judgments or object-form `case_id` mismatch/missing | `partial` | Reject the judgment input, disclose `judgment_input.error`, use heuristics |
| Legacy bare judgment list | `partial` | Decisions remain readable, but no top-level case id can be verified |
| Some abstracts missing | `partial` | Lower confidence and `R6`; do not drop the rows |
| Contract names unknown fields | `ok`/`partial` | Echo the contract, fill known keys, list unmapped keys |

## 7. Permission and interface failures

This Skill reads a local case file and does not call a database. A permission
failure therefore means the input file or output directory is unreadable. In that
case:

- do not retry with a different source or fabricate a candidate list;
- write an error result if the output directory is writable;
- otherwise report the exact path and error in the final message.

If a future variant adds a live source, the source envelope must record
`status: ok|failed|rate_limited`, the HTTP status if any, and the hit count. A
`no_evidence_confirmed` conclusion is legal only when every source is reachable
and all return zero hits; otherwise the status is `degraded` and the missing
source is named.

## 8. Output-contract conflicts

If `output_contract` names a field the Skill does not know:

1. preserve the contract verbatim under `output_contract`;
2. fill recognized keys at top level through the alias map;
3. set unknown keys to `null` (do not invent a shape);
4. list them in `contract_compliance.unmapped`.

This is an honest partial contract, not a silent omission.
