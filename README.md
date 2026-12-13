# Bohr Product 2026-12 — 57 challenge Skill packages

This repository contains 57 self-contained Skill packages for the Bohr Product
December 2026 edition, one per challenge across 11 tracks.

- Full package index: [`submission/INDEX.md`](submission/INDEX.md)
- Shared design, verification and submission notes: [`submission/README.md`](submission/README.md)
- Suite status and integrity hashes: [`submission/SUITE_STATUS.md`](submission/SUITE_STATUS.md), [`submission/suite_manifest.json`](submission/suite_manifest.json)
- Award-priority portfolio: [`submission/AWARD_PORTFOLIO.md`](submission/AWARD_PORTFOLIO.md)
- Top-10 GitHub reference and optimization review: [`submission/TOP10_GITHUB_OPTIMIZATION.md`](submission/TOP10_GITHUB_OPTIMIZATION.md)
- Score/rank snapshot: [`submission/SCORE_RANK_REPORT.md`](submission/SCORE_RANK_REPORT.md)
- Publishing steps: [`PUBLISHING.md`](PUBLISHING.md)

## Status

All 57 packages pass their local synthetic self-test (`SELF-TEST PASS`), have
valid `SKILL.md` YAML frontmatter, and stay within the 50-file / 500 KB-per-file
/ 2 MB-per-package limits. As of 2026-12-13, 49 of 57 challenges have a platform
public display score; the snapshot and per-challenge ranks are in
`submission/SCORE_RANK_REPORT.md`. These are automatic platform scores, not an
official human review or a base-agent benchmark gain.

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

The suite is public at
<https://github.com/jiang123asad/bohr-product-2026-12>. Each package's
`GITHUB_URL.txt` points to its own directory; all 57 links were checked
anonymously after publication. See [`PUBLISHING.md`](PUBLISHING.md) for the
record and for how to update links if the repository moves.
