---
name: citation-fact-check
description: Check every cited claim in a manuscript against the supplied reference set, requiring a verbatim passage with a real locator for supported/contradicted/partially_supported results. Reports dangling citations, uncited references, duplicate references and retractions, and never treats a title as support. Use for citation auditing, fact checking and reference integrity checks. Triggers include 引文核查, 事实核查, 引用是否支持, 参考文献完整性, 悬空引用, 重复引用, citation check, fact check, reference integrity, supporting quote.
---

# Citation and fact check

Checks a manuscript's cited claims against **the supplied reference set**. A
claim is supported only by a verbatim passage from the cited source, with a real
locator. Titles never support a claim.

> **Boundary statement.** This is not peer review and not a live literature
> search. `not_found` means no supporting passage was found in the supplied
> source, not that the claim is false. `unverifiable` is an honest outcome when
> text is missing, the reference is retracted, or the marker is dangling.

Evaluator entry points: `/skills/weekly-skill/scripts/run.py`, `/skills/weekly-skill/scripts/validate.py`, and `/skills/weekly-skill/scripts/selftest.py`.

## When to use

Use when the task supplies:

- a manuscript with citations (`[1]`, `(Author, 2020)`, `[@key]`);
- a reference list with abstracts and/or full texts;
- a request to verify that each citation supports its claim, and to audit the
  reference list.

Typical requests: "check whether the citations support the claims", "find
dangling citations", "which references are never cited", "flag retracted or
duplicate references".

Not for: live search for missing citations, plagiarism detection, peer review,
or judging whether the underlying study is scientifically valid.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | `manuscript`, `references[]`, optional `output_contract` |
| `/input/task.md` | no | instructions |
| files under `/input/**` | optional | manuscript/reference full texts |

Manuscript: `title`, `text` or `sections` or `path`, optional `claims[]`
(`{claim_id, text, citations, locator}`).

Reference: `ref_id`, `index` (numeric citation number), `title`, `abstract`,
`fulltext` or `path`, `year`, `doi`, `authors`, `venue`, `retracted`,
`retraction_note`.

If no claims are supplied, sentences containing citation markers are extracted
from the manuscript.

## Outputs

| File | Purpose |
|---|---|
| `result.json` | claims, checks, references, integrity, counts, uncertainty |
| `citation_report.md` | readable report with verbatim passages |
| `claims.csv` | one row per claim-citation check |
| `references.csv` | reference metadata, text type, used count |
| `summary.json` | counts + integrity |
| `validation.json` | after validation |

## Workflow

```bash
SKILL_DIR=/skills/weekly-skill
```

### 1. Check

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json --task /input/task.md \
  --out /app/output --stage prepare
```

### 2. Read the statuses

Open `citation_report.md` and `claims.csv`:

- `supported`: verbatim passage covers the claim (coverage >= 0.55);
- `partially_supported`: a real passage but scope/coverage is incomplete;
- `contradicted`: direction or number conflicts with the cited passage;
- `not_found`: the source was read but no passage supports the claim;
- `unverifiable`: no text, retracted, dangling marker, or no citation.

Check `integrity` for dangling/uncited/duplicate/retracted references.

### 3. Validate

```bash
python /skills/weekly-skill/scripts/validate.py \
  --input /input/case.json --result /app/output/result.json \
  --report /app/output/validation.json
```

The validator re-reads the reference files, checks every quote is verbatim,
checks basis vs text type, resolves numeric markers, recomputes integrity counts,
and rejects title-only support.

### 4. Self-test

```bash
python /skills/weekly-skill/scripts/selftest.py
```

## Method and rubric

### Reference loading

- Text sources: inline `fulltext`/`text`/`body`, or `path` resolved against the
  input directory (PDF via optional `pypdf`, DOCX via zip XML).
- `text_type`: `full_text` if a file or inline fulltext exists; `abstract` if
  only an abstract exists; `title_only` otherwise.
- `index` is the numeric citation number; if absent, list position.
- `doi` is lower-cased for duplicate detection.
- `retracted: true` blocks support.

### Marker resolution

| Marker | Resolution |
|---|---|
| `[1]`, `[1,3]`, `[2-4]` | reference with matching `index` |
| `[@key]` | reference id/key |
| `(Author, 2020)` | first author + year |
| `Author et al. (2020)` | first author + year |

A marker that resolves to nothing is a dangling citation with
`status: unverifiable`, `reason: reference_missing`.

### Passage search

For each cited source:

1. segment into paragraphs and sentences with real locators;
2. compute content-term coverage of the claim by each sentence;
3. prefer numeric match; penalise numeric conflict;
4. pick the highest-scoring sentence.

Term coverage uses stemmed content terms; numbers are kept as tokens.

### Status rules

| Condition | Status |
|---|---|
| reference missing | `unverifiable` / `reference_missing` |
| retracted | `unverifiable` / `retracted_reference` |
| no text / title only | `unverifiable` / `no_text_available` |
| best sentence has a different declared outcome (SOC vs DOC leaching) | `not_found` / `outcome_mismatch` |
| direction conflict at coverage >= 0.35 | `contradicted` / `direction_conflict` |
| number conflict at coverage >= 0.50 | `contradicted` / `numeric_conflict` |
| universal claim ("all", "always") beyond a single study | `partially_supported` / `scope_overreach` |
| coverage >= 0.55 | `supported` |
| coverage >= 0.30 | `partially_supported` / `partial_term_coverage` |
| otherwise | `not_found` / `no_supporting_passage` |

Every `supported`/`partially_supported`/`contradicted` result carries the exact
sentence as `quote` and a locator such as
`R1#p1/§Results/¶1/s1`. Abstract-level support is labelled `basis: abstract`; it
is weaker than full text and is visible in the output.

### Integrity

- **Dangling**: marker with no reference.
- **Uncited**: reference never used by a claim.
- **Duplicate**: same DOI, or same normalised title when DOI is absent.
- **Retracted**: `retracted: true`; flagged, never silently used as support.

### Counts

`claims`, `citations`, `references`, `supported`, `partially_supported`,
`contradicted`, `not_found`, `unverifiable`, `dangling_citations`,
`uncited_references`, `duplicate_reference_groups`, `retracted_references`.

## Failure handling

| Situation | Behaviour |
|---|---|
| `case.json` missing/invalid | `status: error`, exit 2 |
| no cited claims | `status: empty` |
| no references | all checks `unverifiable`; `partial` |
| reference title only | `unverifiable`, never supported |
| retracted reference | `unverifiable`, flagged |
| duplicate reference | grouped; both preserved |
| uncited reference | listed; not deleted |
| marker unresolved | dangling; `unverifiable` |
| quote not found | `not_found`, no invented quote |
| contract unknown key | null placeholder + `unmapped` |

## Limits

- Only the supplied manuscript and references; no live search.
- Lexical coverage and cue-based direction, not semantic entailment.
- Abstract-level checks cannot see full-text caveats.
- No plagiarism, image, or statistical-integrity check.
- Retraction flags depend on supplied metadata.
- English/Chinese cues; other languages need case-specific terms.
- No official score.

## Minimal example (synthetic — not a formal case answer)

`examples/mini_case.json` and `examples/fixtures/` contain an invented manuscript
and 8 references.

| Claim | Ref | Status | Reason |
|---|---|---|---|
| K1 18% increase | R1 | supported | verbatim full-text passage |
| K2 consistently increases | R2 | contradicted | direction conflict (no significant change) |
| K3 meta-analysis 12% | R3 | supported | abstract-level passage |
| K4 20% in all soils | R4 | unverifiable | title only |
| K5 reduces SOC | R5 | not_found | outcome mismatch (DOC leaching) |
| K6 well established | [6] | unverifiable | dangling citation |
| K7 universal | R7 | unverifiable | retracted |
| K8 all soil types | R1 | partially_supported | scope overreach |

Integrity: 1 dangling, 2 uncited (R6, R1b), 1 duplicate DOI group, 1 retracted.
See `examples/expected.md`.

## Files

```
SKILL.md
scripts/run.py
scripts/validate.py
scripts/selftest.py
scripts/skillkit.py
references/method.md
references/output-contract.md
references/failure-modes.md
examples/mini_case.json
examples/fixtures/manuscript.md
examples/fixtures/references/*.md
examples/expected.md
```

Version 1.0.0. Python 3.10+; standard library only (`pypdf` optional for PDFs).
