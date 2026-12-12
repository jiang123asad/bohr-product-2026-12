---
name: source-linked-library-qa
description: Answer questions over a finite research library with sentence-level provenance — every answer sentence carries a source_id plus a page/section/paragraph/sentence locator and a verbatim quote, answers are built only from supplied documents, superseded versions are handled explicitly, conflicts are shown rather than resolved silently, and absent evidence yields not_in_library instead of a guess. Use for knowledge-base QA, evidence tracing, document-version-aware retrieval and citation-grounded literature questions. Triggers include 科研知识库问答, 带来源引用的问答, 证据回链, 段落定位, 版本引用, not_in_library, source-linked QA, grounded QA, citation locator.
---

# Source-linked QA over a research library

A deterministic, extractive QA pass. The answer sentence **is** a sentence from
the library, paired with its `source_id`, locator and verbatim quote. If no
sentence covers the question, the answer is `not_in_library` with the missing
terms and the closest documents — never a plausible guess.

Evaluator entry points: `/skills/weekly-skill/scripts/run.py`, `/skills/weekly-skill/scripts/validate.py`, and `/skills/weekly-skill/scripts/selftest.py`.

## When to use

Use when the task provides a set of documents (or document records) and questions
and asks for:

- answers whose claims can be traced to a file, version and paragraph;
- explicit `not_in_library` when the library has no support;
- citation-grounded literature or protocol Q&A;
- version-aware answers (use the latest protocol, or an explicitly requested vN);
- a conflict report when two supplied documents disagree.

Do not use for: live web search, open-domain questions, summarising a whole
library, or deciding which of two conflicting studies is scientifically correct.
This Skill reports the conflict; it does not adjudicate it.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | `case_id`, `documents[]` or `files[]`, `questions[]`, optional `output_contract` |
| `/input/task.md` | no | instructions |
| files under `/input/**` | yes/optional | document text (`md`, `txt`, `csv`, `json`, `pdf` with optional `pypdf`, `docx`) |

Document record fields: `document_id`/`id`, `path`, `title`, `version`, inline
`text`/`content`, `authors`, `year`, `doi`. If no `documents` container exists,
every readable file under `/input` becomes a document with a generated id.

Question records: a string or `{id, question}`. Output ids are the supplied `id`
or `Q001`, `Q002`, ... in input order.

Schema variability is handled in `load_documents` and the question loader; a
missing field stays `null`.

## Outputs

| File | Purpose |
|---|---|
| `result.json` | answers, per-sentence citations, conflicts, documents, version groups, counts, uncertainty, contract echo |
| `answers.md` | human-readable Q&A with quoted evidence and locators |
| `evidence.csv` | one row per cited sentence: question, source, locator, quote, support, confidence |
| `index.json` | document text, hashes, block counts, version groups, top postings |

Every answer sentence in `result.json` has:

```json
{"text": "...", "source_id": "D001",
 "locator": "D001#p2/§Results/¶3/s1",
 "quote": "verbatim sentence from the source",
 "evidence_id": "Q1-E001", "support": "direct", "confidence": 0.82}
```

## Workflow

```bash
SKILL_DIR=/skills/weekly-skill
```

### 1. Build the index and baseline answers

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json --task /input/task.md \
  --out /app/output --stage prepare
```

The baseline is extractive and deterministic: retrieve, threshold, quote, cite.
It writes a complete `result.json` even if no agent step is possible.

### 2. Review the answers and conflicts

Read `/app/output/answers.md`. For each question check:

- does the quoted sentence actually answer the question?
- is it from the right document version?
- are two sources in conflict, and is that shown?

If a better extract is needed, write `/app/work/answers.json`:

```json
{"answers": [
  {"question_id": "Q6",
   "answer_sentences": [
     {"text": "CO2 was measured with a LI-870 analyzer.",
      "source_id": "results",
      "locator": "results#p1/§Results/¶2/s1",
      "quote": "CO2 was measured with a LI-870 analyzer."}]}
]}
```

The agent may only quote existing text at an existing locator. The validator in
`run.py` re-checks `source_id`, locator and verbatim quote before accepting; a
bad sentence rejects the whole answer and keeps the baseline.

### 3. Finalize

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json --task /input/task.md \
  --out /app/output --stage finalize --answers /app/work/answers.json
```

### 4. Validate independently

```bash
python /skills/weekly-skill/scripts/validate.py \
  --input /input/case.json --result /app/output/result.json \
  --report /app/output/validation.json
```

The validator re-segments `index.json` text, resolves every locator, checks every
quote is verbatim, checks `evidence.csv` mirrors the answer sentences, and checks
that `not_in_library` answers carry no citation.

### 5. Self-test

```bash
python /skills/weekly-skill/scripts/selftest.py
```

## Method and rubric

### Indexing and locators

- Each document is split into blocks at page markers, headings, blank-line
  paragraphs and sentence boundaries.
- Locator format: `<document_id>#p<page>/§<section>/¶<paragraph>/s<sentence>`.
  `page` starts at 1; a form feed or `[[page N]]` / `--- page N ---` marker
  advances it; headings set the section; paragraphs are counted within a
  section; sentences within a paragraph.
- A block's `text` is the real sentence (whitespace-normalised), with character
  offsets into the source. The locator is stable for the same document text.
- If a PDF has no text layer, the document is listed with an extraction error and
  cannot be cited; it is not silently replaced by metadata.

### Retrieval

- Query terms: Latin words + CJK bigrams, stopwords removed, simple suffix
  stemming, and numeric tokens kept (so "week 4" and "25 C" matter).
- Block score: sum over matched terms of `(1 + log tf) × idf`, multiplied by
  `(0.5 + coverage)`; an exact question-substring bonus is added.
- `coverage` is the fraction of query terms present in the block.
- A question is answerable only if the best coverage ≥ 0.45 **and** (coverage ≥
  0.75 or at least two terms match). This prevents one generic word from
  producing a confident answer.
- Up to three evidence blocks are kept: coverage ≥ 0.45 and score ≥ 45% of the
  top score.

### Version selection

- Documents with a `version` are grouped by the base document id; the highest
  numeric version is `latest`.
- A question containing `vN` or `version N` restricts retrieval to that version
  if it exists.
- Otherwise only latest versions are searched.
- If an answer cites a superseded version (possible only with an explicit
  version question), `version_note` discloses it.

### Answer shape

- **Extractive answer**: each answer sentence is the quoted source sentence.
  The `answer` field concatenates `[source_id locator] quote` segments.
- **not_in_library**: no answer sentences, confidence 0, `missing_statement`
  names the absent concepts, `closest_documents` lists the nearest documents with
  their best coverage. This is not a claim that the proposition is false.
- **conflicting_evidence**: when two cited passages from different documents
  cover the same terms but have opposite polarity or incompatible numbers, both
  are kept, a `CF###` record is emitted with `resolution: unresolved`, and the
  answer confidence drops to 0.35.
- `confidence` is retrieval confidence, not the probability that the statement is
  true. It is never above 0.95.

### Conflict rule

Two evidence sentences conflict when they come from different sources, their
term Jaccard overlap is ≥ 0.25, and either:

- one contains a negation cue (`no significant`, `not significant`, `no
  difference`, `did not`, `没有显著`, `无显著`, `未发现`) and the other a positive
  cue (`significant`, `increased`, `higher`, `decreased`, `lower`, `显著`,
  `增加`, `降低`); or
- both contain numbers and the number sets differ.

The second rule catches incompatible point estimates but can also fire on
different reporting scales; the conflict is therefore reported, not resolved.

## Failure handling

| Situation | Action |
|---|---|
| `case.json` missing/invalid | `status: error`, exit 2 |
| No documents but questions | every answer `not_in_library`, `partial`; closest list empty |
| No questions, documents present | `partial`, index built, no QA claimed |
| Document path missing | document with `error`, `status: partial`; never cited |
| PDF without text layer / missing `pypdf` | same: indexed as unreadable, not cited |
| Empty document text | unreadable, not cited |
| Question has no matching terms | `not_in_library`, missing terms listed |
| Two documents disagree | both quoted, `CF###`, unresolved |
| Agent answer quote not verbatim | rejected; baseline kept; uncertainty records why |
| Agent cites unknown source/locator | rejected; baseline kept |
| Output contract unknown key | null placeholder + `unmapped` |

## Limits

- Extractive only: it does not paraphrase or synthesise across sentences beyond
  concatenating quoted evidence.
- Retrieval is lexical; synonyms not present in the documents or query can cause
  a false `not_in_library`.
- `not_in_library` is scoped to the supplied snapshot, not to the world.
- It does not verify that a source is scientifically correct, retracted, or the
  latest publisher version unless version metadata is supplied.
- No web access, database, credentials or hidden benchmark score.

## Minimal example (synthetic — not a formal case answer)

`examples/mini_case.json` has five invented documents (protocol v1/v2, results,
an outdated summary, lab notes) and six questions. Expected:

- Q1 (jars in the final protocol) → 16, cites `protocol_v2`;
- Q2 (CO2 increase at week 4) → conflicting `results` (32%, p=0.03) vs `summary`
  (no significant difference, p=0.21), `CF001` unresolved;
- Q3 (field validation) → “not validated in the field”, cites `results`/`notes`;
- Q4 (optimal nitrogen rate) → `not_in_library`;
- Q5 (protocol v1 jars) → 12, cites `protocol_v1`;
- Q6 (instrument) → LI-870, cites `results`.

See `examples/expected.md`.

## Files

```
SKILL.md
scripts/run.py          index, retrieve, answer, conflict, agent-answer check
scripts/validate.py     locator/quote/coverage/evidence-table checks
scripts/selftest.py     synthetic end-to-end test
scripts/skillkit.py     shared hashing/text/result helpers
references/method.md
references/output-contract.md
references/failure-modes.md
examples/mini_case.json
examples/fixtures/library/
examples/expected.md
```

Version 1.0.0. Python 3.10+; standard library (`pypdf` optional for PDFs).
