# Research file ingestion, versioning and archiving — Skill package

`challenge-2bfd9194`, Bohr Product 2026-12, Library track.

## What it does

Given `/input/case.json` and the actual files under `/input`, the Skill:

1. inventories every regular file and computes SHA-256 over the raw bytes;
2. extracts metadata from case declarations, sidecars, document front matter and
   filenames, keeping a locator for every field;
3. rebuilds version chains from content similarity and declared timestamps;
4. detects byte-identical, normalised-text and conservative near duplicates;
5. reports conflicts (hash mismatch, metadata divergence, version ambiguity)
   instead of silently overwriting;
6. copies byte-identical archive objects to a content-addressed layout and
   verifies each copy;
7. writes a manifest, per-file metadata sidecars, a restore/rollback plan and a
   human-readable inventory.

Originals are never moved, renamed or deleted.

## Quick start

```bash
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output
python scripts/validate.py --input /input/case.json --result /app/output/result.json
python scripts/selftest.py
```

The evaluator installs the package at `/skills/weekly-skill`; use
`/skills/weekly-skill/scripts/run.py` there.

## Inputs

- `case.json`: `case_id`, optional `files[]` (`path`, `title`, `authors`,
  `year`, `doi`, `project`, `instrument`, `version`, `modified_at`, `sha256`),
  optional `archive` (`retention_years`, `access_scope`), optional
  `output_contract`.
- `task.md`: optional.
- Any files under `/input`: text, CSV, JSON, Markdown, TeX, HTML, PDF (optional
  `pypdf`), DOCX, images and raw instrument exports. Binary files are hashed and
  archived; text extraction is reported per file.

## Outputs

`/app/output/result.json`, `manifest.csv`, `manifest.json`, `metadata/*.json`,
`archive/` with `SHA256SUMS`, `restore_plan.json`, `inventory.md` and
`validation.json` (after validation).

## Dependencies

Python 3.10+. Standard library only. `pypdf` is optional for PDF text; without
it PDFs remain hashed and archived, with an explicit extraction error.

## Limits

- Finite snapshot, no live sync or upload.
- Rule-based metadata; missing stays `null`.
- Near-duplicate detection is text-based and conservative; scans without a text
  layer cannot be compared this way.
- No scientific-content judgment, retention policy enforcement, or legal access
  review.

## Maintenance

- Rules: `references/method.md`.
- Output schema: `references/output-contract.md`.
- Failure behaviour: `references/failure-modes.md`.
- Change the challenge id and alias map together if the package is reused.
- Run `scripts/selftest.py` after any rule change; it covers duplicate,
  version, hash-mismatch, unreadable, empty and missing-input paths.

## Synthetic example

`examples/mini_case.json` + `examples/fixtures/` are invented for testing. They
are **not** a formal case answer. See `examples/expected.md`.

## License / provenance

No third-party data, no credentials. Package text and code are original to this
submission. Version 1.0.0.
