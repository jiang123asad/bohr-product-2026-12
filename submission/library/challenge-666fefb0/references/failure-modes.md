# Failure modes — classification, naming, dedup

## Empty and missing

| Situation | Behaviour |
|---|---|
| No records and no files | `status: empty`, empty tables, summary says nothing was supplied |
| `case.json` missing | `status: error`, exit 2, no fabricated record |
| `case.json` invalid | `status: error`, parser message, exit 2 |
| `records` empty but files exist | records are not fabricated from filenames; the run reports `empty` (files alone do not carry bibliographic metadata) |

## Incomplete metadata

| Missing field | Effect | Never done |
|---|---|---|
| title | name uses `untitled`; `unresolved_items` gets `missing_title`; `partial` | inventing a title from a filename and presenting it as bibliographic |
| year | name uses `undated`; `missing` lists `year:<id>` | using the current year |
| first author | name uses `anon`; title duplicate matching still possible at >= 0.97 | filling an author from memory |
| DOI | identifier dedup skipped; title/author/year still used | constructing a DOI |
| venue | status may stay `unknown` | assuming "published" from the title |
| abstract | classification uses title/keywords only; lower topic confidence | inventing an abstract |

## Taxonomy conflicts

- An explicit type outside the taxonomy is mapped through the synonym table. If
  no mapping exists, the type becomes `unknown`, an uncertainty entry is added,
  and status becomes `partial`.
- An explicit topic outside the topic vocabulary is ignored for that record and
  reported. It is never silently coerced to the nearest string.
- A topic score tie is resolved by taxonomy order, and the multi-label list keeps
  both topics when each reaches 50% of the top score.
- No keyword above score 2 → `unclassified`; it is a valid result, not a reason
  to invent a category.

## Naming conflicts

| Situation | Resolution |
|---|---|
| Two records produce the same base name | second gets `-<record_id>`; then `-2`, `-3` |
| A duplicate member's name collides with the canonical | `-dup-<record_id>` suffix |
| Title longer than the limit | truncate at a token boundary, max 70 chars |
| Unicode or CJK title | NFKC + slug; CJK characters preserved |
| Path contains `..` or absolute prefix | only the basename/extension is used; the name never contains a path separator |
| Extension is `.exe`, `.bat` or longer than 8 chars | extension dropped |
| Missing original path | no extension is added |

The rename map is a plan. If a caller applies it, the caller must first back up
the tree; this Skill does not move files.

## Dedup conflicts

| Situation | Resolution |
|---|---|
| Same DOI, different titles | grouped by identifier; the canonical is the published/more complete record; the other is `duplicate` |
| Same title, different first authors | not merged (unless title sim >= 0.985 and years close, low confidence) |
| Same title, years differ by > 1 | not merged |
| Preprint and published version | grouped; published canonical; preprint role `preprint_version` |
| Exact hash but different metadata | grouped; `exact_duplicate`; metadata divergence is left visible, not overwritten |
| Three records in a chain A~B, B~C | union-find puts all three in one group; every non-canonical points to the canonical, not to the middle |
| Two different studies share a topic | not merged; topic similarity is not a duplicate signal |

## Judgment conflicts

- A judgment for an unknown record id is rejected and listed in `uncertainty`.
- A judgment value outside the taxonomy is rejected; the deterministic value
  stays.
- A judgment can change type/status/topic only. It cannot change a name, a hash,
  a duplicate group or a canonical id. This prevents an agent from smuggling in a
  prepared answer.
- The change is recorded in `change_records`; the original classification
  evidence stays in the working object.

## Validation failures

`validate.py` exits 1 on:

- missing/duplicate record coverage;
- a type/status/topic outside the effective taxonomy;
- a duplicate name, unsafe character, or overlong name;
- a rename map that does not cover every record or disagrees with the record;
- a duplicate group with an unknown member, wrong canonical, overlapping groups,
  or no identifier/title evidence;
- count mismatches;
- a contract that was not preserved verbatim.

Do not fix a validation failure by deleting the offending row. Fix the rule or
mark the record unresolved.

## Permissions and APIs

There are no network or API calls. If an input path cannot be read (permission
denied, removed, or unreadable), the file is recorded as unreadable or missing,
the result is `partial`, and the Skill does not retry, request credentials, or
invent content.