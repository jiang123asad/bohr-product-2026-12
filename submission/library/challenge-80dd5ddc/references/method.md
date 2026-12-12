# Method — source-linked QA

Normative behaviour of `scripts/run.py`.

## 1. Document model

| Field | Source | Fallback |
|---|---|---|
| `document_id` | `document_id`, `doc_id`, `source_id`, `id` | `D001`, `D002`, ... |
| `title` | `title`, `name`, `label` | document id |
| `path` | `path`, `file`, `source_path`, `filename` | `null` |
| `version` | `version`, `version_label`, `revision` | `null` |
| `text` | inline `text`/`content`, else file extraction | empty + error |
| `sha256` | SHA-256 of normalised text | `null` |

If no document container is supplied, every readable file under `/input` (except
`case.json`/`task.md`) becomes a document. Duplicate document ids get a `#2`
suffix so no row is lost.

## 2. Segmentation

A document is split by:

1. **Page markers** — `[[page 3]]`, `--- page 3 ---`, `<!-- page 3 -->`,
   `{{page 3}}`, `[page 3]`; form feeds also advance the page.
2. **Headings** — Markdown `#`/`##`, numbered `1. Introduction`, or a line that
   is exactly a known section name (`Abstract`, `Methods`, `Results`, ...).
3. **Paragraphs** — blank lines. Paragraph numbers restart in each section.
4. **Sentences** — `.!?。！？` followed by whitespace or a CJK character.

Locator:

```
<document_id>#p<page>/§<section-slug>/¶<paragraph>/s<sentence>
```

The section slug is NFKC, non-alphanumeric/CJK replaced with `-`, truncated to 40
characters. A document with no headings uses its title as the section, or `body`.

Locators are deterministic for the same text and document id. The validator
re-segments `index.json` and requires every cited locator to resolve to a block.

## 3. Retrieval scoring

```
q = stemmed content tokens of the question (numbers kept)
coverage(block) = |q ∩ block_terms| / |q|
score(block) = Σ_{t ∈ q ∩ block} (1 + ln tf(t,block)) × ln(1 + N/(1+df(t)))
               × (0.5 + coverage)
```

- `N` = number of documents in scope.
- `df(t)` = number of blocks containing `t`.
- An exact substring match of the whole question adds 2.0.
- Ties break by doc id, page, paragraph, sentence.
- Answerability: `coverage >= 0.45` and (`coverage >= 0.75` or at least two
  matched terms).

Stemming is deliberately small: `-ing`, `-ed`, `-ies`, `-es`, plural `-s`.
Irregular forms are not conflated; a missed form can produce `not_in_library`.

## 4. Version scope

- Documents with a numeric `version` are grouped by `document_id` after stripping
  trailing digits/`#n`; members are ordered by version.
- `latest` is the highest numeric version; every other member is
  `is_latest: false`.
- Question contains `vN` or `version N` → only that version is searched. If the
  requested version does not exist, the scope falls back to latest and
  `scope` says so.
- Without an explicit version, superseded documents are excluded from retrieval.
  This prevents a v1 protocol from answering a question about the current
  protocol.
- If a question explicitly asks for v1, citing v1 is correct, and `version_note`
  records that the source is superseded.

## 5. Answer construction

1. Retrieve blocks in scope.
2. If not answerable → `not_in_library`.
3. Otherwise take up to three blocks with coverage ≥ 0.45 and score ≥ 45% of the
   top score, de-duplicated by text.
4. Build `answer_sentences` from each block: the sentence text is the quote, the
   locator is the block locator, `support: direct`.
5. Detect conflicts among these sentences.
6. If a conflict exists, keep the conflicting sentences and any sentence at the
   top coverage; drop lower-coverage extras. This prevents an unrelated sentence
   from being bundled into a conflict answer.
7. `answer` is a citation-decorated concatenation of the quotes.

The output never paraphrases inside `quote`; `text` is also the quote for
deterministic answers. An agent may provide a paraphrased `text` only with a
verbatim `quote` and a resolvable locator; `run.py` validates it before use.

## 6. Confidence

| Situation | Confidence |
|---|---|
| extractive answer | `0.45 + 0.5 × top_coverage`, capped 0.95 |
| each sentence | `0.35 + 0.55 × coverage`, capped 0.95 |
| conflicting evidence | 0.35 |
| not_in_library | 0.0 |

Confidence is retrieval confidence. It does not mean the proposition is true.

## 7. Conflict record

```json
{"conflict_id": "CF001", "question_id": "Q2",
 "evidence_ids": ["Q2-E001", "Q2-E002"],
 "source_ids": ["results", "summary"],
 "reason": "opposite polarity",
 "resolution": "unresolved",
 "note": "Both passages are reported; no source is preferred without external evidence."}
```

The Skill never chooses a winner based on document order, title, or recency. A
human or a separate evidence-appraisal task must resolve it.

## 8. Agent answer gate

An agent answer is accepted only when every sentence passes:

1. `source_id` exists in the index;
2. `locator` starts with that source id and resolves to a real block;
3. `quote` is a substring of the block text after whitespace normalisation;
4. `text` is non-empty.

If any sentence fails, the whole answer is rejected, the baseline is retained,
and `uncertainty` records the reason. This prevents a prepared answer from being
injected without evidence.

## 9. Determinism

Document order, block order, retrieval order, locator strings, evidence ids
(`<question_id>-E###`) and conflict ids are deterministic. Only
`change_records[].at` varies. `selftest.py` compares citations across two runs.
