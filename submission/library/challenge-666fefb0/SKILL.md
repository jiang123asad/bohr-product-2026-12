---
name: research-material-classifier-namer
description: Classify a finite set of research materials by type, topic and publication status using a documented, inspectable taxonomy; generate deterministic filenames from metadata with explicit fallbacks; deduplicate and separate versions by content hash, DOI/arXiv/PMID and title/author/year; and preserve a complete rename map without touching the originals. Use for literature-library cleanup, batch renaming plans, preprint-versus-published reconciliation and tag normalisation. Triggers include 文献自动分类, 批量重命名, 命名模板, 去重, 预印本与正式版, 标签归一, 文献归档, classify papers, deterministic filenames, rename map, duplicate detection, preprint version.
---

# Research material classification, naming and deduplication

Turns a messy finite batch of research materials into a reviewable plan:
each item gets a taxonomy-backed type/topic/status, a deterministic proposed
filename, a duplicate/version relationship, and a row in a rename map. The
originals are never renamed, moved or deleted by this Skill.

Evaluator entry points: `/skills/weekly-skill/scripts/run.py`, `/skills/weekly-skill/scripts/validate.py`, and `/skills/weekly-skill/scripts/selftest.py`.

## When to use

Use when the task supplies records and/or files and asks to:

- put literature, datasets, supplements and notes into a documented scheme;
- generate consistent names from author/year/title instead of ad-hoc filenames;
- find duplicate downloads and distinguish a preprint from the published version;
- normalise free-text tags/topics to a controlled vocabulary;
- produce a rollback-able rename plan for a batch.

Do not use for: reading a paper's scientific content, judging whether a result is
correct, live library sync, or applying renames to the user's files. This Skill
writes a plan and a machine-readable map; applying it is a separate, explicit
operation.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | `case_id`, records under `records`/`papers`/`files`/`items`, optional `taxonomy`/`topics`, optional `naming`, optional `output_contract` |
| `/input/task.md` | no | task instructions |
| files under `/input/**` | optional | if a record has a `path`, the actual file is read to fill a missing title/abstract |

Supported record fields: `id`, `path`, `title`, `authors`, `year`, `doi`,
`arxiv_id`, `pmid`, `venue`, `type`/`publication_type`, `status`, `abstract`,
`keywords`/`topics`, `sha256`. Aliases are resolved in `scripts/run.py`; a
missing value stays `null`, never guessed.

A case-level `taxonomy` may replace `dimensions.type`/`topic`/`status` and
`topic_definitions`; a `topics` list is accepted as the topic vocabulary. The
effective taxonomy is written to `/app/output/taxonomy.json`.

## Outputs

| File | Purpose |
|---|---|
| `result.json` | records, classification evidence, names, duplicate groups, counts, sources, uncertainty, contract echo |
| `classification.csv` | one row per record: type, status, topics, confidence, name, duplicate link |
| `rename_map.csv` | `old_path -> new_name`, action, collision reason |
| `duplicates.csv` | duplicate group, canonical id, members, basis, confidence, roles |
| `taxonomy.json` | the exact taxonomy used (including case overrides) |
| `review.md` | human-readable tables and limits |

`result.json` keeps `case_id`, `status`, `output_contract` verbatim and the
standard `sources`/`change_records`/`validation` fields.

## Workflow

```bash
SKILL_DIR=/skills/weekly-skill
```

### 1. Prepare the classification and naming plan

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json --task /input/task.md \
  --out /app/output --stage prepare
```

The deterministic baseline always writes a complete result. It classifies every
record, assigns a name, groups duplicates and writes the tables.

### 2. Review ambiguous records

Read `/app/output/review.md` and `result.json.unresolved_items`. Typical
ambiguities: an explicit type outside the taxonomy, a topic with no keyword
above threshold, a missing title/year, or two records whose titles are similar
but whose authors/years disagree.

Write optional judgments to `/app/work/judgments.json`:

```json
{"judgments": [
  {"record_id": "R006", "type": "note", "topic_primary": "soil-carbon",
   "note": "Lab notebook, not a journal article; topic from the incubation note."}
]}
```

Only `type`, `status` and `topic_primary` can be overridden, and only with a
value present in the effective taxonomy. Names and hashes are not overridable.

### 3. Finalize

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json --task /input/task.md \
  --out /app/output --stage finalize --judgments /app/work/judgments.json
```

This reclassifies with the judgments, then regenerates names, duplicate groups
and tables. A judgment change is recorded in `change_records`.

### 4. Validate

```bash
python /skills/weekly-skill/scripts/validate.py \
  --input /input/case.json --result /app/output/result.json \
  --report /app/output/validation.json
```

Exit 0 means no structural error. The validator checks record coverage, taxonomy
vocabulary, name uniqueness/safety, rename-map bijection, duplicate semantics and
counts independently of `run.py`.

### 5. Self-test

```bash
python /skills/weekly-skill/scripts/selftest.py
```

Synthetic fixtures only; see `examples/expected.md`.

## Method and rubric

### Taxonomy

Three dimensions, all documented in `assets/taxonomy.json`:

- **type**: article, preprint, review, conference, thesis, dataset, supplement,
  protocol, code, presentation, note, unknown.
- **status**: published, preprint, in_press, draft, unknown.
- **topic**: a controlled list. The default has soil-carbon, machine-learning,
  methods, reviews, other; a case may supply its own `topics`.

Rules:

1. An explicit type/status that matches the taxonomy (or a documented synonym)
   wins, with `evidence: explicit/synonym`.
2. Otherwise type cues are applied in this order: preprint identifier/venue →
   review phrase → supplement phrase → conference venue → thesis phrase → data
   extension → protocol phrase → code extension → DOI+venue article → unknown.
3. Status is explicit first; a preprint type gives `preprint`; DOI+venue gives
   `published`; otherwise `unknown`.
4. Topics are explicit ids first; otherwise keyword scoring over title ×2 and
   abstract/keywords ×1. A topic needs score >= 2. Up to three topics can be
   returned when each reaches 50% of the top score; ties follow taxonomy order.
   No candidate above threshold → `unclassified`, not a guess.
5. A review type promotes the `reviews` topic to primary when present.

`unknown` and `unclassified` are valid, honest outputs. They set the run to
`partial`, not `ok`.

### Deterministic naming

Default template: `{year}_{first_author}_{short_title}`.

- `year`: four-digit year or the configured `undated`.
- `first_author`: surname from `Last, First`, the last token of `First Last`, or
  the full CJK name; slugified. Missing → `anon`.
- `short_title`: first 8 significant Latin words, or the CJK title slug;
  stopwords removed; max 70 chars; missing → `untitled`.
- Template fields available: `year`, `first_author`, `short_title`, `type`,
  `topic`, `record_id`, `doi`.
- The original extension is preserved when the record has a path with a safe
  extension. Unsafe characters `\/:*?"<>|` and control characters are removed.
- Collisions: append `-<record_id>`, then `-2`, `-3`, ... deterministic by record
  order.
- Duplicate records get `-dup-<record_id>` and `action: archive_duplicate`; the
  canonical record keeps `keep_primary`.

The rename map is a **plan**. The Skill never applies it.

### Deduplication hierarchy

1. **Exact content**: identical 64-hex SHA-256.
2. **Identifier**: normalised DOI (URL/`doi:` stripped, lower-case), arXiv id
   (prefix and `vN` stripped), PMID digits.
3. **Title/author/year**: title similarity >= 0.92, years within 1 (or one
   missing), and the first-author surname matches. If either author is missing,
   title similarity must be >= 0.97. A title similarity >= 0.985 with close
   years is also accepted, at lower confidence.

Grouping is transitive (union-find). A record appears in at most one group.
Canonical choice: published > in_press > preprint > other; then the more complete
metadata (title, authors, year, DOI, venue, abstract); then earlier record order.
Non-canonical records keep their id, get `duplicate_of` pointing to the
canonical id (never an intermediate), and a `version_role`:
`preprint_version`, `exact_duplicate`, `duplicate`, or `canonical`.

Two different studies that merely share a topic are not merged. Same study with
different reports is merged only by identifier or the conservative title rule.

### Confidence

- Identifier/hash match: 0.99.
- Title/author/year: 0.80 + 0.18 × similarity, capped at 0.98.
- Topic: 0.55 + 0.40 × (top − second)/top, capped at 0.95; `unclassified` 0.30.

Confidence describes the rule's certainty, not the truth of the paper.

## Failure handling

| Situation | Action |
|---|---|
| `case.json` missing/invalid | `status: error`, exit 2, no records invented |
| No records and no files | `status: empty` |
| Record has no title | name uses `untitled`; listed in `unresolved_items`; `partial` |
| Record has no year | name uses `undated`; listed in `missing` |
| Explicit type/topic outside taxonomy | map via synonyms; otherwise `unknown`/`unclassified` + uncertainty |
| File path missing | metadata-only classification; no invented abstract |
| Unreadable PDF/DOCX | record still classified from metadata; extraction warning recorded |
| Duplicate ids in input | suffix `#2`, both retained |
| Two names collide after sanitisation | deterministic record-id suffix; `collision` recorded |
| Judgment value outside taxonomy | rejected and reported in `uncertainty` |
| Contract unknown key | null placeholder + `unmapped` |

## Limits

- Rule-based over the supplied snapshot; no live metadata lookup, no DOI
  resolution, no web verification.
- Similar titles can still be different works; the conservative rule may leave a
  duplicate unmerged rather than merge two studies.
- Topic scoring is lexical; synonymy beyond the supplied keywords is not
  inferred. `unclassified` is not a failure.
- The rename map is not applied; filesystem changes need an explicit external
  step and a backup.
- It does not judge scientific quality, retraction status, or copyright.
- No network, credentials, or hidden benchmark score.

## Minimal example (synthetic — not a formal case answer)

`examples/mini_case.json` has 10 invented records: a published article, its
preprint, an extended DOI-linked version, an exact hash duplicate, a review, a
CSV dataset without metadata, a Chinese-language paper, a benchmark paper, a
supplement and a lab note.

Expected: 10 classified records; `R001/R002/R003/R010` form one duplicate group
with canonical `R001`; `R002` is `preprint_version`, `R010` is
`exact_duplicate`; the dataset becomes `undated_anon_untitled.csv`; the Chinese
paper keeps `陈林` in its name; 10 unique names; `status: partial` because one
record has no title and one type is unknown. See `examples/expected.md`.

## Files

```
SKILL.md
scripts/run.py
scripts/validate.py
scripts/selftest.py
scripts/skillkit.py
assets/taxonomy.json
references/method.md
references/output-contract.md
references/failure-modes.md
examples/mini_case.json
examples/fixtures/files/
examples/expected.md
```

Version 1.0.0. Python 3.10+; standard library only.
