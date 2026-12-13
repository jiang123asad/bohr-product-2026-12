# Input schema map

The case schema is not fixed across organizers. `scripts/screen.py` reads the
actual file and maps common aliases; it never assumes that a field is present
because a label says so.

## Case-level fields

| Concept | Accepted keys (first non-empty wins) |
|---|---|
| Case id | `case_id`, `caseId`, `id`, `name` |
| Research question | `research_question`, `question`, `research_problem`, `problem`, `objective`, `aim`, `topic`, `query`, `task`, `title` |
| Inclusion criteria | `inclusion_criteria`, `include`, `criteria`, `eligibility`, `scope`, `constraints`, `pico`, `population`, `intervention`, `comparator`, `outcome`, `outcomes`, `time_range`, `date_range`, `study_design`, `publication_types`, `language` |
| Exclusion criteria | `exclusion_criteria`, `exclude`, or clauses containing "exclude"/"排除" |
| Literal exclusion terms | `exclusion_terms`, `exclusion_term`, `exclude_terms`; complete terms/phrases are matched by the heuristic with `R10` |
| Candidate records | `candidates`, `papers`, `records`, `items`, `results`, `documents`, `corpus`, `candidate_papers`, `retrieved`, `retrieved_papers`, `search_results`, `hits`, `entries` |
| Queries | `queries`, `search_queries`, `query_log`, `query_inputs` |
| Annotations | `annotations`, `annotator_labels`, `labels`, `votes`, `screening_votes`, `decisions` |
| Output contract | `output_contract` |
| Provenance | `source`, `sources`, `database`, `provider` |

`criteria` may be a string, a list, or a dict. A dict is flattened as
`key: value | key: value`.

## Candidate-level fields

| Concept | Accepted keys |
|---|---|
| Id | `paper_id`, `candidate_id`, `record_id`, `id`, `doi`, `arxiv_id`, `pmid`, `openalex_id`, `corpus_id`; dict key when records are keyed by id |
| Title | `title`, `paper_title`, `article_title`, `document_title`, `display_name`, `name`, `heading` |
| Abstract | `abstract`, `summary`, `description`, `snippet`, `tldr`, `text`, `abstract_text`, `summary_text` |
| Year | `year`, `publication_year`, `published_year`, `pub_year`, `date`, `publication_date`, `published`, `issued` |
| DOI | `doi`, `DOI`, `dois`, `paper_doi`; nested `ids.doi`, `identifiers.doi`, `external_ids.doi` |
| arXiv | `arxiv_id`, `arxiv`, `arxivId`, `eprint`, `eprint_id`; nested ids |
| PMID | `pmid`, `pubmed_id`, `PMID`; nested ids |
| Authors | `authors`, `author`, `creators`, `author_list`, `byline`; strings, lists, or `{name}` / `{given, family}` dicts |
| Venue | `venue`, `journal`, `journal_name`, `publication`, `container_title`, `source_title`, `conference`, `booktitle`, `publisher` |
| Type | `publication_type`, `article_type`, `type`, `study_design`, `design`, `document_type`, `genre` |
| URL | `url`, `link`, `landing_page`, `pdf_url`, `fulltext_url` |
| Source | `source`, `database`, `provider`, `origin`, `index` |
| Query | `query`, `query_text`, `search_query`, `query_id`, `query_name`; inherited from a parent query object |

## Supported container shapes

### 1. Flat list

```json
{"candidates": [{"id": "p1", "title": "..."}]}
```

### 2. Dict keyed by id

```json
{"papers": {"p1": {"title": "..."}, "p2": {"title": "..."}}}
```

The dict key becomes `id` (stored as `_map_id` internally) even if the record has
a DOI.

### 3. Nested queries

```json
{
  "queries": [
    {"query": "q1 text", "results": [{"title": "..."}]},
    {"query": "q2 text", "results": [{"title": "..."}]}
  ]
}
```

The parent query is copied to `query_id` for each record unless the record
already has one.

### 4. Recursive fallback

If no known container key matches, the script walks the JSON tree and chooses
lists of dicts that look like records (at least 60% have a title or id field).
This handles wrappers such as `{"data": {"search": {"items": [...]}}}`.

## Type normalization

| Raw cue | Normalized |
|---|---|
| meta-analysis, systematic review, scoping review | `systematic_review` |
| review, 综述 | `review` |
| randomized, randomised, RCT, clinical trial, 随机对照 | `rct` |
| cohort, case-control, cross-sectional, observational | `observational` |
| editorial, comment, letter, erratum, retraction, news | `editorial` |
| protocol, registered report | `protocol` |
| preprint, bioRxiv, medRxiv, arXiv, SSRN | `preprint` |
| conference, abstract, poster | `conference_abstract` |
| journal article, research article, article, original | `primary` |
| anything else | `unknown` |

A record with an explicit preprint type, preprint venue or DOI prefix
`10.1101/`, `10.21203/` or `10.48550/` is flagged `is_preprint`. An arXiv id
alone does **not** make a formal journal article a preprint: formal type,
ordinary venue, or non-preprint DOI takes precedence unless explicit preprint
metadata says otherwise.

## Extending the map

Add a new alias to the tuple at the top of `scripts/screen.py`; keep the
normalization rules unchanged. Add a domain synonym to `assets/synonyms.json`
only for the heuristic pre-screen, and document it. Do not add a synonym that
changes a hard criterion (for example, do not map "mouse" to "human").

## What is deliberately not mapped

- Citation counts, impact factors, Altmetric scores, acceptance rates: not in the
  input, not invented, not used.
- Full-text sections, figures, tables: not read by this Skill.
- Author reputation or institutional prestige: not used.
- Retraction databases: only the input's `is_retracted` flag or explicit text is
  used.
