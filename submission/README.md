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
| Official case results / scores | Not run; the platform generates them |

See `submission/INDEX.md` for the full challenge-to-package map, and
`submission/SUITE_STATUS.md` / `submission/suite_manifest.json` for the
per-package file counts, sizes and integrity hashes.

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
claims an official score, a base-agent comparison, or a human review that was not
performed.

## GitHub link (required for the 5 bonus points)

Every package contains `GITHUB_URL.txt` with `TBD`. There was no GitHub
credential in the build environment, so the repository was not published. Before
submitting:

1. Push this repository to a public GitHub repository.
2. Replace each `GITHUB_URL.txt` first line with the public URL of that package's
   directory, for example
   `https://github.com/<owner>/<repo>/tree/main/submission/search/challenge-2dd1f64c`.
3. Open the URL in a logged-out browser and confirm it is visible.
4. Submit the package directory (with the updated `GITHUB_URL.txt`) to the
   corresponding challenge.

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
