# Output contract

`result.json` is the single machine-readable deliverable. It always contains the
fields below. Extra fields are allowed; missing fields are not silently dropped.

## Top level

| Field | Type | Meaning |
|---|---|---|
| `case_id` | string | Copied from `case.json` (`case_id`, `id` or `name`); `unknown-case` if absent |
| `challenge_id` | string | `challenge-2dd1f64c` |
| `skill_version` | string | `1.0.0` |
| `status` | `ok` / `partial` / `empty` / `error` | See status rules |
| `research_question` | string | The question used for screening |
| `screening_scope` | object | Criteria text, year range, wants_* flags, language, mode |
| `counts` | object | Input records, unique works, keep/maybe/exclude, duplicates, missing fields, conflicts |
| `judgment_input` | object | Judgment path/status, case-id verification, load errors and untouched-template ids |
| `metrics` | object | Coverage, keep/maybe rate, review_k, top_k_ids, tie groups; precision/nDCG null without gold labels |
| `candidates` | array | Every input record exactly once, ranked |
| `ranked_candidates` | array | Alias of `candidates`, for contracts that use this name |
| `screening` | array | Compact per-record decisions |
| `kept` | array of ids | `label == keep` |
| `maybe` | array of ids | `label == maybe` |
| `excluded` | array of ids | `label == exclude` |
| `duplicates` | array | Version groups, canonical id, members, reason |
| `conflicts` | array | Annotation/metadata conflicts |
| `missing` | object | Ids with missing title/abstract/year/DOI and unjudged ids |
| `evidence_log` | array | Per-record reason codes, evidence, judged_by, confidence |
| `uncertainty` | array of strings | Honest limits |
| `notes` | string | Free-text summary for contracts that ask for `notes` |
| `sources` | array | Input file path, sha256, bytes, status |
| `queries` | array | Query inputs found in the case |
| `change_records` | array | Timestamp, action, version, judgment source, weights, tie-break |
| `parameters` | object | Weights, k, tie-break |
| `output_contract` | any | Verbatim copy of `case.json.output_contract` |
| `contract_compliance` | object | Which contract keys were filled, which were unmapped |
| `validation` | object | Self-check result (the independent `validation.json` is stronger) |

## Candidate record

| Field | Type | Meaning |
|---|---|---|
| `id` | string | Stable id; duplicate input ids get `#1`, `#2` suffixes |
| `input_id` | string | Original id before suffixing |
| `rank` | int | 1..N, a permutation |
| `label` | `keep` / `maybe` / `exclude` | Decision |
| `sublabel` | enum | Core evidence, method reference, background, duplicate, out of scope, insufficient, conflict, non-research |
| `relevance` | `direct` / `indirect` / `irrelevant` | Relevance tier |
| `score` | float 0–100 | Priority score; see `scoring.md` |
| `score_parts` | object | Component values before weighting |
| `confidence` | float 0–1 | Judgment confidence, not a probability |
| `reason_codes` | array | `R0`–`R11` |
| `reason` | string | Human-readable reason, with evidence quote |
| `evidence` | array | `{field, quote}`; quote is verbatim from title/abstract. A version-transferred quote also has `source_id` naming its donor record |
| `judged_by` | `agent` / `heuristic` / `version_transfer` | Source of the judgment |
| `notes` | string | Residual doubt or resolution note |
| `title`, `authors`, `year`, `venue`, `doi`, `arxiv_id`, `pmid`, `url`, `source`, `query_id` | copied | Metadata; missing values are `null`/`""`, never invented |
| `publication_type` | enum | Normalized type |
| `is_preprint`, `is_review` | bool | Flags used in scoring |
| `version_group` | string | `VG...` |
| `duplicate_of` | string/null | Canonical id for a duplicate row |
| `version_role` | `canonical` / `preprint` / `duplicate` | Role in the version group |
| `metadata_missing` | array | Missing field names |
| `metadata_completeness` | float 0–1 | Fraction of six key fields present |
| `tie_group` | string/null | `T01`... when the label+score tie with another row |

## Status rules

| Status | Condition |
|---|---|
| `ok` | All records have verified agent judgments, no missing title/abstract, no conflict, non-empty |
| `partial` | Non-empty, but some records are heuristic-only or case-unverified, some titles/abstracts are missing, or conflicts remain |
| `empty` | The candidate list is empty; no relevance judgment is possible |
| `error` | The input file is missing/unreadable; no records are fabricated |

## Invariants checked by `validate.py`

1. `case_id` matches the case.
2. The output id set equals the input id set (after duplicate-id suffixing).
3. `rank` is a permutation of 1..N.
4. Labels and relevance values are in the allowed sets.
5. Scores are within 0–100.
6. `duplicate_of` points to an existing id.
7. Evidence quotes are verbatim in the title/abstract (warning if not); a
   `source_id` selects the donor record for transferred evidence.
8. Every output DOI exists in the input.
9. `keep` requires confidence >= 0.60.
10. `output_contract` is preserved verbatim.
11. `counts` match the rows.
12. Each label+score tie has one consistent, disclosed `tie_group`.

## Contract adapter

If `case.json` has an `output_contract`, the Skill:

1. copies it verbatim to `result.output_contract`;
2. also writes recognized contract keys at top level (`case_id`, `status`,
   `ranked_candidates`, `excluded`, `duplicates`, `notes`, `metrics`, etc.), so a
   verifier looking for those names finds them;
3. handles nested `required_fields`, `fields`, `properties` and `required` lists;
4. sets unknown keys to `null` and lists them in `contract_compliance.unmapped`;
5. never invents a value to satisfy a contract.

This means a contract is never silently ignored, and a missing field is visible
to the reviewer.
