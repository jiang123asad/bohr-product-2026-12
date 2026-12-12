---
name: evidence-bound-nanopublications
description: >-
  Split research claims into single subject-predicate-object assertions, bind
  each to an exact quote with page/paragraph/char-span and source metadata, and
  export JSON-LD plus a documented flat schema. Use for 纳米出版物, 断言拆解,
  证据绑定, 来源追溯, JSON-LD, claim extraction, evidence alignment,
  nanopublication generation.
---

# Evidence-bound nanopublications

Turns paper sentences or agent-supplied claims into independent assertions. Each
assertion has subject/predicate/object, polarity, conditions, exact evidence
quote, locator, source metadata, confidence and quality flags. The export is
JSON-LD and a flat CSV/JSON schema.

## When to use

- A paper/text supplies claims and the task asks for assertions or
  nanopublications.
- You need each claim tied to a minimal evidence span and source.
- You need a machine-readable export with quality checks.
- You need to reject unsupported or fabricated claims rather than fill them in.

Do not use for: full ontology population, cross-paper entity resolution, or
claim verification against external databases. No external registry is
contacted.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | usually | case id, source metadata (`doi`, `title`, `authors`, `year`, `license`, `version`), optional `assertions`, `output_contract` |
| `/input/*.pdf` | yes unless text/JSON | paper with text layer |
| `/input/*.txt`/`*.md` | alternative | paper text |
| `/input/*.json` | alternative | `{paragraphs: [...]}` corpus record |
| `/app/work/assertions.json` | optional | agent assertions to verify |

Agent assertion schema:

```json
{"assertions": [
  {"assertion": "Activated carbon increased removal efficiency from 60% to 85% at pH 7.",
   "subject": "Activated carbon", "predicate": "increases", "object": "removal efficiency",
   "quote": "Activated carbon increased removal efficiency from 60% to 85% at pH 7.",
   "paragraph_id": "p001", "conditions": "pH 7"}
]}
```

`quote` + `paragraph_id` are mandatory. A quote not found verbatim is rejected;
it is never replaced or paraphrased into the evidence field.

## Outputs

| File | Purpose |
|---|---|
| `result.json` | assertions, source, quality, counts, evidence, status |
| `nanopubs.jsonld` | JSON-LD `@graph` of nanopublications (assertion/provenance/pubinfo) |
| `assertions.csv` | flattened assertion table |
| `quality.json` | per-assertion quality flags + summary |
| `quality-report.md` | readable quality report |

## Workflow

```bash
SKILL_DIR=/skills/weekly-skill

python "$SKILL_DIR/scripts/run.py" --input /input --task /input/task.md \
  --out /app/output --work /app/work

# optional: inspect candidates, then write /app/work/assertions.json and rerun

python "$SKILL_DIR/scripts/run.py" --input /input --task /input/task.md \
  --out /app/output --work /app/work

python "$SKILL_DIR/scripts/validate.py" --input /input \
  --result /app/output/result.json --report /app/output/validation.json
```

Without agent assertions, heuristic candidates are emitted with
`status: needs_review` and overall `partial`. With verified agent assertions and
no rejections, overall `ok`.

## Method

### 1. Paragraphs and locators

- PDF: text blocks in reading order; paragraph id `pNNN-bNNN`, page, bbox,
  sentence char span.
- Text/Markdown: paragraphs and sentence spans; page 1.
- JSON: supplied `paragraphs`/`paragraph_id` preserved.
- Every assertion keeps `source_id`, quote, page, paragraph_id, bbox and
  char_span where available.

### 2. Claim splitting

Heuristic mode:

- sentences are split at `;`, `, and/while/whereas/but`;
- a clause is kept if it has a claim cue (increase/decrease/improve/reduce/
  promote/inhibit/associate/correlate/cause/lead/result/no significant/
  unchanged/suggest/show/found/observe/report/enhance/suppress/measured as/
  defined as);
- max 40 candidates; each is literal text, never synthesized.

Agent mode: supplied assertions are used directly, but only after quote and
paragraph verification. If at least one supplied assertion is valid, heuristic
candidates are not mixed in.

### 3. Subject-predicate-object

Relation vocabulary (local, explicit):

| Relation | Cues |
|---|---|
| `increases` | increase, higher, improve, promote, enhance |
| `decreases` | decrease, lower, reduce, inhibit, suppress |
| `associated_with` | associated/correlated/related/linked with/to |
| `causes` | cause, lead to, result in |
| `no_effect` | no significant, not significant, no change, unchanged |
| `measured_as` | measured/quantified/expressed/defined as |
| `part_of` | part/component of, belongs to |
| `reports` | reports, shows, found, observed |

Entity labels come from the clause before/after the relation phrase. Entity type
is a keyword-based `material`, `outcome`, `process`, `organism` or `unknown`.
Normalized id is `entity:<slug>`. `relation_id` is `rel:<relation>`; no external
ontology IRI is invented (`relation_uri: null`).

This is a heuristic, not a semantic parser. Heuristic assertions are marked
`needs_review`; agent assertions get `verified` only if they pass all checks.

### 4. Quality checks

| Code | Severity | Trigger |
|---|---|---|
| `missing_evidence` | critical | no quote |
| `unknown_paragraph` | critical | paragraph id absent |
| `quote_not_found` | critical | quote not verbatim in paragraph/block |
| `missing_subject_or_object` | critical | empty subject/object |
| `subject_not_in_evidence` | critical | no subject token in quote |
| `object_not_in_evidence` | critical | no object token in quote |
| `numeric_mismatch` | critical | numbers in assertion differ from quote |
| `missing_locator` | critical | no page/paragraph |
| `evidence_too_long` | warning | quote > 500 chars |
| `overbroad_claim` | warning | all/every/always/never/none without scope |
| `causal_overreach` | warning | causal/directional predicate + hedge (may/suggest/...) |
| `negated_causal` | warning | negated sentence + causal predicate |
| `missing_source_metadata` | warning | no DOI/title |
| `condition_missing` | warning | broad claim with no extracted condition |
| `duplicate_assertion` | warning | same SPO + quote |

Status:

- any critical -> `rejected`;
- any warning -> `needs_review`;
- no flags and agent-supplied -> `verified`;
- heuristic -> `needs_review` by default.

Confidence is a provenance/quality score (0.9 agent verified, 0.5 heuristic), not
a probability that the claim is true.

### 5. JSON-LD / schema

`nanopubs.jsonld` uses:

```json
{"@context": {"npx": "http://www.nanopub.org/nschema#", "rel": "https://example.org/relation/", ...},
 "@graph": [{"@id": "urn:nanopub:np-0001", "@type": "npx:Nanopublication",
             "assertion": {"subject": ..., "predicate": ..., "object": ..., "polarity": ...},
             "provenance": {"evidence": ..., "source": ..., "attribution": ...},
             "pubinfo": {"status": "verified", "quality": [...]}}]}
```

The `rel:` namespace is a local placeholder, documented as such; no real ontology
claim is made. `assertions.csv` and `result.json` provide the documented flat
schema.

## Status

| Condition | Status |
|---|---|
| no readable text | `empty` |
| no claims/assertions | `partial` |
| any rejected | `partial` |
| heuristic only | `partial` |
| all agent assertions verified | `ok` |

## Failure handling

| Situation | Action |
|---|---|
| No text layer / scanned PDF | no OCR; `empty`/`partial`; no invented paragraphs |
| No claim cues | `partial`; missing claim sentences |
| Agent quote not found | rejected; listed; never used as evidence |
| Agent paragraph missing | rejected |
| Empty subject/object | rejected |
| Object not supported by quote | rejected (`object_not_in_evidence`) |
| Numbers differ | rejected (`numeric_mismatch`) |
| Duplicate assertion | `needs_review`, not silently dropped |
| Missing DOI/title | warning; source metadata null; no invented metadata |
| Causal claim with hedge | `needs_review`; do not upgrade to causation |
| External registry unavailable | not contacted; local `urn:nanopub:` IDs |

## Limits

- Heuristic entity extraction is not a semantic parser; boundaries can be wrong.
- Relation vocabulary is finite and local; no ontology alignment.
- Only supplied text is covered; no external verification.
- No OCR.
- Confidence is not truth probability.
- JSON-LD uses a local `rel:` namespace; it is not a registered ontology.
- Nanopublication IDs are run-local; no signing/registry publication.

## Minimal example

`examples/mini_case.json` + `mini_paper.txt` + `mini_assertions.json` are labelled
**SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER**. Two assertions (increases;
associated_with) are bound to exact sentences and source metadata.

Expected: 2 assertions, 2 verified, `status: ok`, JSON-LD graph 2, validator exit
0. See `examples/expected.md`.

```bash
python "$SKILL_DIR/scripts/run.py" --input "$SKILL_DIR/examples/mini_case.json" \
  --out /tmp/mini_np --work /tmp/mini_np_work
# copy examples/mini_assertions.json to /tmp/mini_np_work/assertions.json first
python "$SKILL_DIR/scripts/validate.py" --input "$SKILL_DIR/examples/mini_case.json" \
  --result /tmp/mini_np/result.json
```

## Files

```
SKILL.md
scripts/run.py                 paragraphs, claims, SPO, evidence, quality, JSON-LD
scripts/validate.py            assertion/evidence/JSON-LD integrity
scripts/selftest.py            heuristic + bad + good + empty test
scripts/reading_common.py      shared IO/PDF/validation helpers
references/method.md           splitting, SPO, quality, JSON-LD rules
references/output-contract.md  schema and invariants
references/failure-modes.md    fabricated quote, missing metadata, duplicates
examples/mini_case.json        synthetic case
examples/mini_paper.txt        synthetic paper
examples/mini_assertions.json  synthetic agent assertions
examples/expected.md           expected synthetic output
```

Version 1.0.0. Python 3.10+; optional PyMuPDF/pypdf/poppler for PDFs.
