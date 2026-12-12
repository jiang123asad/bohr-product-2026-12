---
name: evidence-grounded-manuscript
description: >-
  Draft an IMRaD-style manuscript from supplied research materials, assigning every factual sentence to a material unit and refusing to invent citations, numbers or results. Use when a task supplies research notes, findings or an outline and asks for a manuscript, a section draft, an evidence-to-section map or a claim ledger. Triggers include manuscript drafting, write the paper from these materials, evidence map, claim ledger, 论文初稿, 从材料写论文, 证据映射.
---

# Evidence-grounded manuscript drafting

A Skill for turning research materials into a traceable draft. Every factual sentence keeps a source locator; an unsupported citation or number is left as an explicit placeholder, never filled by guesswork.

## When to use

- The case supplies research records, findings, notes, an outline or a fact sheet, and asks for a manuscript or a section draft.
- The author wants an evidence-to-section map, a claim ledger, or a check that every claim is supported.
- The requested output is editable prose in Markdown, not a compiled PDF or a literature review.

Do not use when:

- The task is copy-editing an existing manuscript, removing AI-like prose or cleaning defensive language; those need a span-level editor.
- The task asks for a literature search, a new experiment or citations that are not in the supplied materials.
- The task requires LaTeX compilation or a PDF; use the LaTeX package.

## Inputs

| Path | Content |
|---|---|
| `/input/case.json` | case id, research materials, outline, sections, audience, style, citation style, optional output_contract |
| `/input/task.md` | task-specific section and word-range instructions; optional |
| `/input/materials/` | optional txt, md, json or docx source files; docx text is read through zipfile and XML |

The schema varies. The script reads common aliases and nested keys, and never
invents a missing field. If `/input/task.md` conflicts with `case.json`, the
task file wins for scope and the case wins for facts; the conflict is recorded.

## Outputs

| File | Purpose |
|---|---|
| `manuscript.md` | editable Markdown draft; each sourced sentence has an invisible `<!-- src:... -->` marker |
| `claim_ledger.csv` | one row per manuscript sentence: claim, material id, quote, locator, support status |
| `claim_ledger.json` | the same ledger in machine-readable form |
| `evidence_map.md` | section to material to claim map for review |
| `material_index.csv` | supplied material units and where each was used |
| `result.json` | contract-preserving result with status, artifacts, evidence, uncertainty, missing and change records |

All paths are under `/app/output`. `result.json` always contains `case_id`,
`challenge_id`, `status`, `output_contract`, `summary`, `artifacts`, `evidence`,
`uncertainty`, `missing`, `sources`, `change_records` and `validation`.

## Workflow

```bash
SKILL_DIR=/skills/weekly-skill
python "$SKILL_DIR/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --work /app/work

python "$SKILL_DIR/scripts/validate.py" \
  --input /input/case.json \
  --result /app/output/result.json \
  --report /app/output/validation.json

python "$SKILL_DIR/scripts/selftest.py"
```

`run.py` writes a complete baseline before any optional agent pass. If time is
short, the baseline is still a usable deliverable. `validate.py` exits 1 on a
structural error and prints a JSON report. `selftest.py` uses only the synthetic
example in `examples/`.

## Method / rubric

1. Read every supplied material and split it into stable units: `M01` for a document, `P01` for a paragraph and `S01` for a sentence. The same id is used everywhere.
2. Classify each unit as result, method, background, limitation, interpretation, conclusion or reference metadata. Classification uses cue words and the material's declared type; a unit with no cue becomes background rather than a result.
3. Assign units to the requested sections using the outline first, then section aliases and unit type. A unit is used once; the same sentence is not copied into two sections.
4. Compose only from supplied sentences. Do not add a transition, interpretation, number or citation that is not in the materials. A missing section becomes `[AUTHOR INPUT NEEDED: ...]`.
5. Write a ledger row for every factual sentence. The row carries the material id, a verbatim quote, the locator and `supported`, `placeholder` or `unsupported` status.
6. Check numbers and citations independently. Every number in the draft must occur in the materials; every citation must be present in the materials or be marked `[CITATION NEEDED: ...]`.
7. When the author supplies an edited manuscript with `--edits`, re-run the ledger and number/citation checks against it instead of replacing the evidence trail silently.

Thresholds and status rules:

| Rule | Value |
|---|---|
| Unit ids | M01/P01/S01, stable across the run |
| Claim support | verbatim overlap with a material unit; no paraphrase-only support |
| Number check | set difference, not multiset subtraction, so repeated numbers are not double-counted |
| Status ok | all sections present, all claims supported, no missing number or citation |
| Status partial | placeholder or unsupported item exists, or the agent draft is only partly traceable |

## Failure handling

- No materials: write `status: empty`, keep `manuscript.md` empty, list `materials` in `missing`, and do not invent a draft.
- Unreadable docx or PDF: record the file in `sources` with `status: unreadable`; continue with the readable materials and mark `status: partial`.
- Outline names a section with no material: write a visible `[AUTHOR INPUT NEEDED: section]` placeholder and list it in `missing`.
- Citation key is named but no reference record exists: write `[CITATION NEEDED: key]`, never fabricate a DOI, year or author.
- Agent-supplied `--edits` adds an unsupported number: keep the text but mark that sentence `unsupported`; `validate.py` exits 1.

## Limits

- Does not search the web, resolve citations against external databases, or verify a DOI.
- Does not paraphrase freely; fluent rewriting would break the one-sentence-to-one-material audit trail.
- Does not compile LaTeX or produce a PDF.
- Cannot recover text from a scanned PDF without an optional text layer or pypdf.

## Minimal example

`examples/mini_case.json` is a synthetic ultrafiltration study with seven material units. The expected draft has Abstract, Introduction, Methods, Results, Discussion and Conclusion, a claim ledger with one row per draft sentence, and no invented citation or number. `validate.py` checks claim coverage, quote/locator provenance and the number subset.

The example is labelled `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`. It is a
test fixture, not a prepared answer for any fixed case.
