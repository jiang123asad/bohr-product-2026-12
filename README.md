# Bohr Product 2026-12 — 57 challenge Skill packages

This repository contains 57 self-contained Skill packages for the Bohr Product
December 2026 edition, one per challenge across 11 tracks.

- Full package index: [`submission/INDEX.md`](submission/INDEX.md)
- Shared design, verification and submission notes: [`submission/README.md`](submission/README.md)
- Suite status and integrity hashes: [`submission/SUITE_STATUS.md`](submission/SUITE_STATUS.md), [`submission/suite_manifest.json`](submission/suite_manifest.json)
- Publishing steps: [`PUBLISHING.md`](PUBLISHING.md)

## Status

All 57 packages pass their local synthetic self-test (`SELF-TEST PASS`), have
valid `SKILL.md` YAML frontmatter, and stay within the 50-file / 500 KB-per-file
/ 2 MB-per-package limits. No official case has been run and no official score is
claimed; the platform generates its own fixed cases and comparison.

## Flagship

[`submission/search/challenge-2dd1f64c/`](submission/search/challenge-2dd1f64c/)
implements literature screening and intelligent ranking: keep/maybe/exclude and
direct/indirect/irrelevant labels, five relevance facets, version/duplicate
merging, reason codes, verbatim evidence, deterministic ranking with tie groups,
and an independent validator.

## Quick start

Each package is installed as the single Skill for its challenge:

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output
```

Read the package's `SKILL.md` for its exact workflow, rubric and limits.

## GitHub link

`GITHUB_URL.txt` in every package currently contains `TBD` because no GitHub
credential was available in the build environment. After publishing, run:

```bash
python set_github_urls.py --base https://github.com/<owner>/<repo>/tree/main
```

and commit the updated files. See [`PUBLISHING.md`](PUBLISHING.md).
