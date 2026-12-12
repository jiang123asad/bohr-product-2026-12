# Writing-track submission packages

Eight Bohr Product 2026-12 writing-track Skill packages, built under
`submission/writing/`. Every package is self-contained and reads
`/input/case.json`, `/input/task.md` and `/input/materials/` at runtime. No
package contains a prepared answer for a formal case.

## Packages

| Challenge | Skill | What `run.py` does | Main artifacts | Self-test |
|---|---|---|---|---|
| `challenge-308a6fdc` | `evidence-grounded-manuscript` | Extracts material units, classifies them by role, assigns sections, composes a Markdown manuscript from supplied sentences only, builds a claim ledger and checks numbers/citations | `manuscript.md`, `claim_ledger.csv/json`, `evidence_map.md`, `material_index.csv` | `SELF-TEST PASS` |
| `product-arena-07-865de7e4` | `latex-authoring-compilation` | Repairs or generates LaTeX, records a diff, statically checks braces/environments/math/refs/labels/bib keys/graphics, detects TeX engines and compiles only when one exists | `main.tex`, `preamble.json`, `compile_report.json/md`, `changes.diff`, runtime `main.pdf` on success | `SELF-TEST PASS` |
| `ai-e194e609` | `ai-feature-faithful-editor` | Detects AI-like features as spans, applies minimal rewrites, preserves numbers/citations/hedges and writes a before/after ledger | `edited_manuscript.md`, `before_manuscript.md`, `feature_ledger.csv/json`, `edit_diff.patch`, `fidelity_report.json` | `SELF-TEST PASS` |
| `ai-53cb5f80` | `ai-feature-context-triage` | Classifies each candidate as `must_fix`, `optional` or `preserve`, with a protected-function code, reason and binary verdict; never rewrites | `decision_table.csv/md`, `decisions.json` | `SELF-TEST PASS` |
| `challenge-b54a152b` | `defensive-free-discussion-drafter` | Separates reported findings, limitations, future work and unverified questions; lints each sentence before entry and drafts a clean discussion body | `discussion.md`, `discussion_annotated.md`, `claim_map.json`, `lint_report.csv`, `checklist.md/json` | `SELF-TEST PASS` |
| `challenge-44dab433` | `defensive-language-editor` | Keeps necessary limitations, removes redundant caveats/repeated disclaimers, rewrites overgeneralized claims, blocks edits that would lose a number or citation, and records per-span rationale | `revised.md`, `original.md`, `diff.patch`, `rationale.csv/json`, `fidelity_report.json` | `SELF-TEST PASS` |
| `challenge-7817b701` | `defensive-editor-router` | Routes each turn by action/object/version/scope; triggers cleanup or drafting, declines translation/quotation/reviewer/legal/judge-only requests, splits mixed turns and asks for clarification when the target is not unique | `routing.json`, `decisions.csv/md`, `actions.json/md` | `SELF-TEST PASS` |
| `challenge-4ca18f1d` | `bilingual-terminology-builder` | Extracts only attested zh-en pairs, merges duplicates, flags same-domain conflicts, leaves missing targets pending, and records source locators and evidence | `terms.csv/json`, `pending.json`, `sources.json`, `evidence.json`, `changes.json`, `run-log.json`, `summary.md` | `SELF-TEST PASS` |

## Verification

Each package contains `scripts/selftest.py`. The final run produced:

```text
challenge-308a6fdc       SELF-TEST PASS
product-arena-07-865de7e4 SELF-TEST PASS
ai-e194e609              SELF-TEST PASS
ai-53cb5f80              SELF-TEST PASS
challenge-b54a152b       SELF-TEST PASS
challenge-44dab433       SELF-TEST PASS
challenge-7817b701       SELF-TEST PASS
challenge-4ca18f1d       SELF-TEST PASS
```

Every self-test runs the synthetic example end to end and also calls the
package's `validate.py`. The validators re-read the input rather than trusting
`result.json`.

## Constraints checked

- UTF-8 text only; no PDF, DOCX, PPTX, PNG or other binary file in any package.
- Each package has 14–16 files, largest file about 41 KB, total about 105–124 KB.
- No credentials, tokens, cookies or API keys.
- `GITHUB_URL.txt` first line is `TBD` in every package.
- `output_contract` is copied verbatim; unknown keys become `null` and are listed
  in `contract_compliance.unmapped`.
- All examples are labelled `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`.

## Known limitations

- **LaTeX:** this environment has no `latexmk`, `pdflatex`, `xelatex` or
  `lualatex`. The package therefore reports `not_attempted_no_engine` and does
  static validation only; it does not claim a PDF or proof of compilability.
- **AI-feature and defensive-language rules:** detection is lexical and
  span-level. Irony, field-specific rhetoric and long-range argument structure
  are not fully modelled. Ambiguous cases are flagged or preserved, not guessed.
- **Discussion drafting:** prose is composed from supplied record sentences to
  preserve traceability; it may need author smoothing. The Skill does not add
  literature or invent limitations.
- **Routing:** cue-based classification can miss very indirect requests; those
  become `clarify`. It does not machine-translate: a translation is returned
  only when a translation text is supplied. A trigger with no target text is
  routed but not executed.
- **Terminology:** offline only. It does not verify terms against external
  standards or resolve a genuine conflict; conflicting attested targets are
  presented as pending candidates.
- **Paper drafting:** does not search the web, verify a DOI or read a scanned
  PDF without a text layer. Unsupported citations remain explicit placeholders.
- No official score, benchmark gain or human review is claimed anywhere.

## Repository link

`submission/writing/<challenge-id>/GITHUB_URL.txt` contains `TBD` until the
repository is published. Replace the first line with the public URL before
submission.
