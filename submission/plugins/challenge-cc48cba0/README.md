# Bib Hygiene

A self-contained plugin and Skill that audits a personal BibTeX library against
a LaTeX manuscript: duplicate works, unsafe or colliding keys, missing required
fields, invalid DOIs, unresolved citations, private export fields and
credential-like text. It produces a clean `.bib`, a patched manuscript copy, a
key map and a reviewable report.

Submission for `challenge-cc48cba0` (Personal Research Plugins), Bohr Product
2026-12. The example data is synthetic.

## Quick start

Requirements: Python 3.10+ (tested on 3.11.2), standard library only. No network,
no account, no credential.

```bash
# 1. dry-run audit of the shipped synthetic case
python scripts/run.py \
  --input examples/mini_case.json \
  --task examples/none.md \
  --out /tmp/bibhygiene-demo \
  --dry-run

# 2. independent structural validation
python scripts/validate.py \
  --input examples/mini_case.json \
  --result /tmp/bibhygiene-demo/result.json

# 3. full synthetic self-test
python scripts/selftest.py
```

Expected last line: `SELF-TEST PASS`.

For a real task, replace `examples/mini_case.json` with `/input/case.json` and
`/tmp/bibhygiene-demo` with `/app/output`.

## What it does

1. **Constrains the run** — a `Sandbox` resolves every path against the declared
   workspace, refuses `..`/absolute/symlink reads, refuses credential-like files,
   and refuses all writes in dry-run.
2. **Parses BibTeX** — braced/quoted/numeric values, nested braces, `#`
   concatenation, `@string`/`@comment`/`@preamble` handling, line anchors.
3. **Merges exact duplicates** — same DOI, or same normalised title + year +
   first-author surname. Canonical choice is deterministic. Every removed row is
   listed in `duplicates[].merged_from` with field conflicts.
4. **Repairs keys conservatively** — keeps portable unique keys; regenerates only
   unsafe/colliding keys; writes a complete `key_map`; patches the manuscript
   copy, not the original.
5. **Audits fields** — type-specific required fields, DOI syntax, year sanity,
   page ranges, `et al.` authors, private fields, absolute paths, credentials.
6. **Resolves citations** — extracts `\cite`, `\citep`, `\citet`, `\parencite`,
   `\textcite`, `\autocite`, `\nocite`; reports unresolved and uncited keys.
7. **Reports honestly** — `ok`/`partial`/`empty`/`error`, per-issue severity and
   locator, uncertainty, missing values, validation checks, artifact hashes.
8. **Stays deterministic and idempotent** — same input gives byte-identical
   `result.json`; repairing the cleaned output is a fixed point.

## Installation

The installable plugin is in `plugin/`:

```bash
cd plugin
python entrypoint.py --self-check
```

Copy that directory into the client's local-plugin root under `bib-hygiene`. The
manifest declares the entrypoint and the two permissions. See
`plugin/README.md` for the protocol and the client-compatibility limitation.

The Skill entry point is `SKILL.md`; the evaluator installs the whole package as
`/skills/bib-hygiene`.

## Files

| Path | Role |
|---|---|
| `SKILL.md` | agent-facing entry: triggers, workflow, rubric, permissions, limits |
| `SUBMISSION.md` | 好任务 / 好作品 / 好效果, honest self-test results |
| `plugin/manifest.json` | install contract |
| `plugin/entrypoint.py` | stdio JSON protocol and `--self-check` |
| `plugin/bibhygiene.py` | parser, sandbox, repair engine, reports |
| `plugin/README.md` | plugin install and protocol |
| `scripts/run.py` | host adapter: case.json -> plugin -> `/app/output` |
| `scripts/validate.py` | independent validator |
| `scripts/selftest.py` | synthetic end-to-end test |
| `references/method.md` | decision rules and thresholds |
| `references/output-contract.md` | field-by-field output contract |
| `references/failure-modes.md` | empty/conflict/missing/permission handling |
| `examples/mini_case.json` | synthetic case |
| `examples/workspace/` | synthetic `.bib` and `.tex` with deliberate defects |
| `examples/expected.md` | synthetic expected output |

## Scope and limits

- One `.bib` and one `.tex` per run; no directory crawl, PDF, DOCX or Zotero DB.
- `@string` macros are not expanded; `crossref` inheritance is not resolved.
- `\cites{a}{b}` multi-argument commands and `\include`-ed chapters are not fully
  traversed; see `SKILL.md`.
- DOI syntax is checked locally; DOIs are never resolved online.
- Probable duplicates (title similarity >= 0.92 without an exact identifier) are
  reported, not merged. A human must review them.
- Duplicate keys across different works are ambiguous; the plugin maps citations
  to the first work and reports the ambiguity rather than guessing.
- No claim of BibTeX compilation success or publication readiness.
- No official score, benchmark win or real-user study is claimed.

## Tested environment

- Python 3.11.2, Windows 11, PowerShell.
- The synthetic self-test passes 59 checks.
- The Science Space desktop client (target 2026.12) was **not available** in this
  environment. Client installation is unverified; the plugin was tested through
  its stdio protocol and the host adapter. See `SUBMISSION.md`.

## Maintenance

- Version: 1.0.0.
- To add a field alias or required-field rule, edit `REQUIRED_FIELDS` /
  `FIELD_ORDER` in `plugin/bibhygiene.py`, update `references/method.md`, then run
  `scripts/selftest.py`.
- To change the duplicate threshold, edit `build_works` (0.92) and update the
  method reference; re-run the self-test and inspect false merges.
- To change stripped fields, edit `DEFAULT_STRIP_FIELDS` and the manifest note.
- Keep the package under 50 UTF-8 text files, 500 KB per file and 2 MB total; no
  binaries, no symlinks, no credentials.

## License

Text and code are provided for the challenge submission. Add a project-level
license before public redistribution if required by the host repository.
