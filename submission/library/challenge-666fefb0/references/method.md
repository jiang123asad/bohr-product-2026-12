# Method — classification, naming, deduplication

Normative rules behind `scripts/run.py`. The effective taxonomy is always
written to `taxonomy.json`; a case override is not hidden in code.

## 1. Taxonomy resolution

1. Start from `assets/taxonomy.json`.
2. If `case.json.taxonomy` is an object:
   - `dimensions.type|topic|status` replace the corresponding list;
   - `topic_definitions` / `topics` replace the topic vocabulary;
   - `type_synonyms` / `status_synonyms` replace the synonym table;
   - `naming` overrides the naming defaults.
3. If `case.json.topics` is a list, it becomes `topic_definitions`.
4. Every topic id referenced by `dimensions.topic` but missing a definition gets
   an empty-keyword definition.
5. `unclassified` is always an allowed **result**, but it is not a taxonomy
   topic and is reported as an unresolved item.

### Type cue order

| Order | Cue | Result |
|---|---|---|
| 1 | explicit type / synonym | mapped value |
| 2 | arXiv id, `10.48550/` DOI, preprint venue | preprint |
| 3 | `systematic review`, `meta-analysis`, `scoping review`, `literature review` | review |
| 4 | `supplement`, `supporting information` in the first 300 chars | supplement |
| 5 | conference/proceedings/symposium/workshop in venue | conference |
| 6 | thesis/dissertation in the first 500 chars | thesis |
| 7 | data extension (`.csv`, `.tsv`, `.xlsx`, `.xls`, `.parquet`, `.json`) | dataset |
| 8 | protocol/SOP phrase | protocol |
| 9 | code extension (`.py`, `.r`, `.m`, `.ipynb`, `.sh`) | code |
| 10 | DOI + venue | article |
| 11 | none | unknown |

### Status cue order

1. explicit status / synonym (`in press` → `in_press`, `accepted` → `in_press`,
   `unpublished` → `draft`);
2. type `preprint` → `preprint`;
3. DOI + venue → `published`;
4. otherwise `unknown`.

No inference from the current calendar year: an old DOI-less record is not
labelled `draft` just because it lacks a venue.

### Topic scoring

For each topic definition and each keyword phrase:

```
score = 2 × occurrences_in_title + occurrences_in_abstract_and_keywords
```

- `occurrences` is a case-insensitive substring count after whitespace collapse.
- Keep topics with `score >= max(2, 0.5 × top_score)`, maximum 3.
- Sort by score descending, then by the topic's order in `topic_definitions`.
- If no score >= 2: `["unclassified"]`.
- Confidence: `0.55 + 0.40 × (top − second) / top`, capped 0.95; 0.30 for
  unclassified.
- A `review` type moves `reviews` to the front of the topic list.

The lexical method is deliberately transparent. It cannot know that "global
warming potential" is a soil-carbon concept unless the case supplies that
keyword; the result then honestly reports `unclassified`.

## 2. Names

### Template

Default: `{year}_{first_author}_{short_title}`. Case override:
`naming.template`. Supported fields:

| Field | Value |
|---|---|
| `year` | 4-digit year or `naming.missing_year` (`undated`) |
| `first_author` | surname slug or `naming.missing_author` (`anon`) |
| `short_title` | significant title words, max 70 chars, or `untitled` |
| `type` | taxonomy type |
| `topic` | primary topic or `unclassified` |
| `record_id` | stable input id |
| `doi` | normalised DOI with `/` → `-`, max 40 chars |

### Author extraction

- List input: first element.
- `Last, First` → `Last`.
- `First Middle Last` → `Last`.
- Multiple authors separated by `;`/`；` → first segment.
- CJK names are kept as-is.
- Result is Unicode NFKC, lower-cased for Latin, and slugified.

### Title shortening

- If the title contains at least four CJK characters, slug the whole title.
- Otherwise keep the first eight Latin alphanumeric tokens that are not in the
  stopword list, lower-case, joined with `-`; fall back to all tokens if the
  stopword filter empties the list.
- Truncate to 70 characters at a token boundary.

### Sanitisation and collisions

- Replace whitespace and `/\\:*?"<>|` with `-`; remove control characters;
  collapse repeated `-`; strip leading/trailing `-._`.
- Preserve a safe original extension (`.md`, `.pdf`, `.csv`, ...); maximum 8
  characters, lowercase alphanumeric.
- If the lower-cased name is already used: append `-<record_id>`; if still used,
  append `-2`, `-3`, ... in record order.
- Duplicate members: strip a trailing `-R###`, then append `-dup-<record_id>`.
  The canonical record keeps the plain name.

## 3. Deduplication

### Union-find edges

| Basis | Exact test | Confidence |
|---|---|---|
| `sha256:<hash>` | identical 64-hex digest | 0.99 |
| `doi:<doi>` | normalised DOI equality | 0.99 |
| `arxiv:<id>` | prefix/version stripped equality | 0.99 |
| `pmid:<id>` | digit equality | 0.99 |
| `title_author_year:<sim>` | sim >= 0.92, years within 1 or one missing, first-author surname equal; if either surname missing, sim >= 0.97 | 0.80 + 0.18×sim |
| `near_title:<sim>` | sim >= 0.985, years within 1 | 0.80 |

Title normalisation: NFKC, lower-case, punctuation → space, collapse whitespace.
CJK characters are kept.

### Canonical selection

Sort members by:

1. status score: published 3, in_press 2, preprint 1, other 0;
2. type score: article/conference/review 2, other 0;
3. metadata completeness count over title, authors, year, DOI, venue, abstract;
4. earlier record order.

The first is canonical. This prefers the published version over its preprint and
a complete record over a sparse one.

### Version roles

| Role | Condition |
|---|---|
| `canonical` | selected canonical |
| `exact_duplicate` | an edge with basis `sha256` |
| `preprint_version` | member type preprint, canonical type not preprint |
| `duplicate` | all other grouped members |

`duplicate_of` always points to the canonical id, never to another duplicate.
A record appears in at most one group.

## 4. Status and unresolved items

`status: partial` when any of:

- a record has no title;
- a record's type is `unknown`;
- a record's primary topic is `unclassified`;
- a record has an explicit value outside the taxonomy that could not be mapped.

`unresolved_items` lists the record id, a reason (`missing_title`,
`unknown_type`, `unclassified_topic`) and `action: needs_review`. These are not
errors; they are the human queue.

## 5. Determinism

Record order follows the input list. Names, collision suffixes, duplicate
groups, canonical ids and CSV row order are deterministic. Only
`change_records[].at` varies by run time. `selftest.py` runs the pipeline twice
and compares names and groups.
