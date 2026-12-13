# Bohr Product December 2026 — 57 challenge submissions

This repository contains one self-contained Skill package for each of the 57
challenges in the Bohr Product December 2026 edition (11 tracks). The flagship
package is `submission/search/challenge-2dd1f64c/` (文献筛选与智能排序).

## Status

| Check | Result |
|---|---|
| Challenge packages | 57 / 57 |
| Tracks | 11 / 11 |
| `scripts/selftest.py` | 57 / 57 `SELF-TEST PASS` |
| YAML frontmatter | 57 / 57 valid `name` + `description` |
| Package limits (50 files, 500 KB/file, 2 MB) | 57 / 57 within limits |
| Binary files in packages | 0 |
| Symlinks | 0 |
| Credentials / API keys | 0 |
| Platform public scores | 49 / 57 challenges scored as of 2026-12-13; see `SCORE_RANK_REPORT.md` |
| Award-priority roadshows | 5 packages with `ROADSHOW.md` + `scripts/demo.py`; see `AWARD_PORTFOLIO.md` |

See `submission/INDEX.md` for the full challenge-to-package map, and
`submission/SUITE_STATUS.md` / `submission/suite_manifest.json` for the
per-package file counts, sizes and integrity hashes.

## Award-priority packages

The five packages below have one-command synthetic demos, roadshow scripts and
regression-tested code improvements. The separate `TOP10_GITHUB_OPTIMIZATION.md`
records the latest ten-package reference review, code changes and submissions.
Public scores below are the best final scores before the latest Top-10 round.

- `graphics/challenge-0000dcf9` — local editing/version protection (97.0, 12/31)
- `review/challenge-9e7302fd` — methods/statistics review (85.0, 5/50)
- `writing/challenge-44dab433` — defensive-language editor (81.8, 3/31)
- `search/challenge-0467f5db` — search coverage/omission audit (80.0, 4/47)
- `search/challenge-2dd1f64c` — literature screening/ranking (70.0, 12/52)

See `AWARD_PORTFOLIO.md` for the recommended roadshow order and the honest
scope of the award claims.

## Track coverage

| Track | Count | Directory |
|---|---:|---|
| Literature Search | 6 | `submission/search/` |
| Literature Reading | 9 | `submission/reading/` |
| Academic Writing | 8 | `submission/writing/` |
| Research Information Management | 4 | `submission/library/` |
| Deep Research & Literature Reviews | 4 | `submission/research/` |
| Academic Review | 3 | `submission/review/` |
| Research Data Analysis | 4 | `submission/analysis/` |
| Scientific Graphics | 10 | `submission/graphics/` |
| Academic Presentations | 3 | `submission/slides/` |
| Experimental Design | 4 | `submission/experiment/` |
| Research Software Plugins & Automation | 2 | `submission/plugins/` |

## How a package is used

Each package is installed as the single Skill for its challenge:

```bash
# The evaluator installs the package at /skills/weekly-skill
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output
python /skills/weekly-skill/scripts/validate.py \
  --input /input/case.json \
  --result /app/output/result.json \
  --report /app/output/validation.json
```

Read the package's `SKILL.md` first: it states the task-specific workflow,
decision rubric, output artifacts, failure handling and limits. Some packages
also require the host agent to make one semantic judgment pass (for example,
`submission/search/challenge-2dd1f64c` writes a `judgment_template.json` that the
agent fills before the finalize run); the `SKILL.md` gives the exact commands.

Every package writes `/app/output/result.json` with at least:

- `case_id` and `status` (`ok` / `partial` / `empty` / `error`);
- the original `output_contract` (verbatim) and recognized top-level aliases;
- task-specific results and artifacts with SHA-256;
- evidence with locators, uncertainty, missing items, sources and change records;
- a validation block. `validate.py` re-reads the input and exits 1 on structural
  errors.

## Design rules shared across packages

1. **Read the actual input.** No package assumes a field because a label says so;
   each adapts to common aliases and reports unmapped contract fields.
2. **Do not fabricate.** Missing metadata, unreadable pages, absent code/data and
   failed sources are reported as `missing` / `uncertainty`, not filled from
   memory.
3. **Keep provenance.** Every decision or claim has a record id, page, section,
   query, figure/table or character span where the task allows one.
4. **Separate observation from inference.** Reviews and syntheses label what the
   source says versus what the Skill concludes.
5. **Fail honestly.** Empty input, missing files, conflicting annotations,
   permission errors and partial runs produce an honest status instead of a
   silent empty answer.
6. **No live services, no credentials.** The packages are offline and read local
   files; any optional renderer or library is declared and degrades honestly.

## Verification (local, synthetic)

Run the whole suite:

```bash
python run_all_tests.py        # 57/57 PASS
python check_suite.py          # file counts, sizes, UTF-8, frontmatter
python audit_meta.py           # YAML frontmatter and credential scan
```

The self-tests use synthetic fixtures created for engineering validation. They
are **not** official case answers and do not predict platform scores. No package
claims a human review that was not performed, a base-agent comparison, or an
official contest award. The platform public display scores are reported as a
dated snapshot in `SCORE_RANK_REPORT.md`.

## GitHub link (5 bonus points)

The suite is published at
<https://github.com/jiang123asad/bohr-product-2026-12>. Every package's
`GITHUB_URL.txt` points to its own public directory, for example
`https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/search/challenge-2dd1f64c`.
All 57 links were checked with an anonymous HTTP request (200) after publication.

If the repository is moved or renamed, update the links with:

```bash
python set_github_urls.py --base https://github.com/<owner>/<repo>/tree/main
```

An invalid or missing link scores 0 for that item; the rest of the package is
unaffected.

## Repository layout

```
submission/
  INDEX.md                  all 57 challenges and package paths
  search/                   6 packages
  reading/                  9
  writing/                  8
  library/                  4
  research/                 4
  review/                   3
  analysis/                 4
  graphics/                 10
  slides/                   3
  experiment/               4
  plugins/                  2
run_all_tests.py            suite-level self-test runner
check_suite.py              package audit
audit_meta.py               frontmatter/credential audit
FACTORY_BRIEF.md            build standard used for the packages
```

## Scope and limits

- The platform's official cases are hidden; these packages are built to adapt to
  the documented input contract, not to a specific answer key.
- Self-tests are synthetic engineering checks. They verify that a package runs,
  covers its input, preserves the contract and reports uncertainty; they do not
  establish scientific correctness on the official cases.
- Several packages are deterministic baselines plus an agent judgment step. On a
  new schema, a package may need an alias or a rubric adjustment; `SKILL.md`
  documents where.
- The graphics/slides packages may require optional renderers (`PyMuPDF`,
  `Pillow`, `matplotlib`, `python-pptx`, LibreOffice). Missing renderers are
  reported, not faked.
