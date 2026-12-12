---
name: bib-hygiene
description: Audit and repair a personal BibTeX library against a manuscript, catching duplicate works, unsafe or colliding citation keys, missing required fields, invalid DOIs, unresolved citations, private export fields and credential-like text; use when a task supplies a .bib file and optionally a .tex manuscript and asks for reference hygiene, duplicate cleanup, citation-key repair, pre-submission checking or a cleaned bibliography. Triggers include BibTeX 清理, 文献库去重, 引用键检查, 投稿前参考文献核查, bibliography cleanup, citation key check, duplicate references.
---

# Bib Hygiene — personal bibliography audit and repair

A local, deterministic plugin for the last mile between a reference manager and a
manuscript. It does not search the web, resolve DOIs, read a Zotero database or
rewrite a paper's prose. It reads one declared `.bib` file and one `.tex` file,
repairs the mechanical defects it can prove, and reports the rest with locators.

## When to use

Use when the task provides:

- a BibTeX file with at least one entry, and
- usually a LaTeX manuscript that cites it, and
- a request such as "clean this bibliography", "why does BibTeX warn about
  duplicate entries", "find citations with no reference", "normalise these keys",
  "remove private paths before I share the .bib", or "check the references before
  submission".

Do not use it for:

- live literature search, DOI resolution, retraction checking or metadata
  enrichment from the internet;
- full-text reference verification (the plugin never opens the PDF);
- Zotero/EndNote database surgery (export a `.bib` first);
- rewriting citations into a different style, or editing the author's claims.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | case id, `workspace` block, optional `options`, optional `output_contract` |
| `/input/task.md` | no | task-specific instructions; read if present |
| `<workspace>/<bib_file>` | yes | one UTF-8 `.bib` file, default `library.bib` |
| `<workspace>/<manuscript_file>` | no | one UTF-8 `.tex` file, default `manuscript.tex` |

`case.json` shape used by the host adapter:

```json
{
  "case_id": "case-001",
  "workspace": {
    "root": "/input/workspace",
    "bib_file": "library.bib",
    "manuscript_file": "manuscript.tex",
    "output_dir": "output"
  },
  "options": {
    "strip_fields": ["file", "annote"],
    "prune_uncited": false,
    "write_artifacts": true
  },
  "output_contract": {"required": ["entries_out", "duplicates"]}
}
```

The adapter also accepts `workspace` as a string, `workspace_root`, `input_dir`,
`bib_file`/`bib_path`/`library_file` and `manuscript_file`/`tex_path` at the top
level. A relative workspace root is resolved against the directory containing
`case.json`. Missing optional fields do not stop the run; missing required files
produce a structured error.

## Outputs

All outputs are UTF-8 and go under `/app/output`:

| File | Purpose |
|---|---|
| `result.json` | contract result: case id, status, plugin id/version, permissions, actions, artifacts, evidence, issues, duplicates, key map, citations, uncertainty, validation |
| `plugin_report.json` | full request/response of the installed plugin, for debugging |
| `artifacts/library.clean.bib` | repaired library, canonical field order, merged exact duplicates |
| `artifacts/manuscript.patched.tex` | copy of the manuscript with remapped citation keys; the original is untouched |
| `artifacts/key_map.json` | old key -> new key for every changed citation key |
| `artifacts/hygiene_report.md` | human report: issues, duplicate groups, key changes, citation resolution, privacy |
| `artifacts/hygiene_report.json` | machine-readable copy of the report |

When no manuscript is supplied, `manuscript.patched.tex` is omitted and the
result says that citation checks were skipped. When the library is empty,
`status` is `empty` and no library artifacts are invented.

## Workflow

The evaluator installs this package as `/skills/bib-hygiene`; substitute the real
install path if different.

```bash
SKILL_DIR=/skills/bib-hygiene
```

### 1. Run the audit in dry-run mode

```bash
python "$SKILL_DIR/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --dry-run
```

Dry-run is the default. It reads only the declared `.bib`/`.tex`, computes all
repairs in memory, and writes only the host's `/app/output` sandbox. It refuses
workspace writes and records `permissions.used = ["files.read"]`.

### 2. Read the report and decide what needs a human

Open `/app/output/artifacts/hygiene_report.md`. Review:

- `critical` issues (duplicate keys, credentials, parse errors);
- `high` issues (invalid DOI, missing required field, unresolved citation);
- `duplicates` (exact merges are automatic; `probable_duplicate` is not);
- `key_map` (every changed key, so a human can veto a rename).

If a key rename is unacceptable, keep the original `.bib` and edit only the
specific entry; the plugin never modifies inputs.

### 3. Produce workspace artifacts (optional)

```bash
python "$SKILL_DIR/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --no-dry-run
```

This writes the same artifacts under `<workspace>/<output_dir>/` and reports
`files.write` as used. It still never writes to `library.bib` or
`manuscript.tex`.

### 4. Validate independently

```bash
python "$SKILL_DIR/scripts/validate.py" \
  --input /input/case.json \
  --result /app/output/result.json \
  --report /app/output/validation.json
```

Exit 0 means no structural errors. The validator re-reads the input with its own
scanner, checks entry accounting, duplicate provenance, citation resolution,
artifact hashes, contract preservation, permission use and privacy. Warnings
about absolute paths or uncited-count drift require a human look; do not silence
them by deleting evidence.

### 5. Self-test

```bash
python "$SKILL_DIR/scripts/selftest.py"
```

Expected last line: `SELF-TEST PASS`. The test uses synthetic fixtures only and
covers dry-run, real mode, determinism, idempotency, traversal refusal,
sensitive-file refusal, empty/malformed libraries, duplicate keys, missing
manuscript and pruning.

## Plugin architecture

```
plugin/
  manifest.json      install contract: id, version, entrypoint, permissions, scopes, limits
  entrypoint.py      stdio JSON protocol; --self-check; --request / --stdin
  bibhygiene.py      parser, sandbox, duplicate clustering, key repair, citation patcher, reports
scripts/
  run.py             host adapter: case.json -> plugin request -> /app/output
  validate.py        independent structural validator
  selftest.py        synthetic end-to-end test
```

`run.py` is the only component that knows about `/input` and `/app/output`. The
installed plugin is portable: it receives an absolute `workspace.root` and
relative file names, and returns artifact *content* plus metadata. This separation
lets the same plugin run inside the Science Space local task, from a terminal, or
inside a CI check.

Protocol request (one JSON object):

```json
{
  "protocol": "bohrium.plugin.request/v1",
  "case_id": "case-001",
  "dry_run": true,
  "workspace": {
    "root": "/absolute/workspace",
    "bib_file": "library.bib",
    "manuscript_file": "manuscript.tex",
    "output_dir": "output"
  },
  "options": {"strip_fields": ["file", "annote"]},
  "run_at": "2026-12-01T00:00:00Z"
}
```

Protocol response: one JSON object with `status`, `summary`, `plugin`,
`permissions`, `actions`, `artifacts` (content included), `evidence`,
`uncertainty`, `missing`, `sources`, `metrics`, `duplicates`, `key_map`,
`issues`, `citations`, `privacy`, `input_integrity`, `validation`.

## Installation

1. Copy the `plugin/` directory into the client's local plugin directory under
   the name `bib-hygiene`, or point the client's local-plugin installer at it.
2. Verify the install without a workspace:

   ```bash
   python plugin/entrypoint.py --self-check
   ```

   Expected: `"ok": true`, one parsed sample entry pair merged into one work.

3. Run one synthetic case:

   ```bash
   python scripts/run.py \
     --input examples/mini_case.json \
     --task examples/none.md \
     --out /tmp/bibhygiene-demo \
     --dry-run
   ```

4. In the Science Space desktop client, invoke the Skill from a local task with
   `/input/case.json` prepared by the task. The package targets the 2026.12
   desktop local-task surface; it has **not** been installed inside a client
   build in this development environment. See `plugin/README.md` for the DSH
   packaging note and the exact limitation.

No dependency beyond Python 3.10+ standard library. No credential, account,
network or external service is required.

## Permissions

| Permission | Scope | Enforcement |
|---|---|---|
| `files.read` | `${workspace}/**/*.bib`, `${workspace}/**/*.tex` | absolute paths, `..`, symlinks, non-`.bib`/`.tex` suffixes and credential-like names (`.env`, `id_rsa`, `credentials.json`, `*.pem`, `*.key`) are refused before opening |
| `files.write` | `${workspace}/output/**` | only `.bib`, `.tex`, `.json`, `.md`, `.csv`, `.txt`; refused in dry-run; never writes an input path |
| `network` | none | no network module is imported or called; no DNS, HTTP or socket code |

The host adapter additionally writes `/app/output` and `/app/output/artifacts`.
That is host-level output, recorded as `host.files.write`, not a plugin
permission. `result.json` separates `permissions.used` (plugin) from
`permissions.host_used` (adapter).

## Method and decision rules

### Parsing

- Supports `@type{key, field = {value}}`, `@type(key, ...)`, quoted values,
  numeric values, `#` concatenation and balanced nested braces.
- `@comment` and `@preamble` are skipped and reported. `@string` macros are
  collected but not expanded; standard three-letter month macros are normalised.
- A malformed entry produces a `parse_error` with a line number. If no entry
  parses, `status` is `error`, not `empty`.
- Field names are lowercased; duplicate field names keep the last value and emit
  a `parse_warning`.

### Duplicate works

Two entries are merged automatically only when one of these is true:

1. the normalised DOI is identical and non-empty;
2. the normalised title (>= 15 characters), year and first-author surname are
   identical.

The canonical entry is chosen deterministically by: has DOI, is not an arXiv
preprint, has a venue, has pages, has more non-empty fields, earlier input order.
Missing fields are copied from the merged member; conflicting field values keep
the canonical value and are listed in `duplicates[].field_conflicts`.

A pair with the same year and first author and title similarity at or above
**0.92** but no exact identifier is reported as `probable_duplicate` and is
**not** merged. Similarity uses `difflib.SequenceMatcher` on normalised titles
within `(year, first author)` blocks; comparisons are capped at 200,000 pairs.

### Citation keys

- A portable key matches `^[A-Za-z][A-Za-z0-9_.:-]{0,63}$`.
- Existing keys are preserved when they are portable and unique. The plugin does
  not churn a library into a new naming scheme.
- A key is regenerated only when it is unsafe, empty, or collides with another
  work. Generated keys use `surname + year + first title word`, lowercased,
  with `a`, `b`, ... suffixes.
- Every rename is written to `key_map.json` and to `key_map` in `result.json`.
- A key shared by two different works is a `duplicate_key_input` critical issue.
  Citations to that key are ambiguous; the plugin maps them to the first work
  and asks a human to disambiguate. It never guesses which work was meant.
- Key changes are applied to the manuscript with a copy, preserving command
  names, optional arguments and whitespace around keys.

### Field checks

| Check | Severity | Auto-fix |
|---|---|---|
| unclosed entry / malformed header | critical | no |
| duplicate key across different works | critical | partial (rename + report) |
| credential-like text in a field | critical | redact |
| invalid DOI syntax | high | no |
| missing required author/title/year | high | no |
| missing required venue/school/institution | medium | no |
| missing year, suspicious year, `et al.` in author list | medium | no |
| private `file`/`annote`/`owner`/`timestamp` field | medium | strip from clean copy |
| single-hyphen page range | low | normalise to `--` |
| missing DOI | info | no (never inferred) |
| uncited clean entry | info | no |

Required fields are type-specific (`article`, `book`, `inproceedings`,
`phdthesis`, `techreport`, `misc`, ...). `author` and `editor` are alternatives
for edited books.

### Status

| Status | Condition |
|---|---|
| `ok` | no critical/high issue remains and no unresolved citation |
| `partial` | any critical/high issue or unresolved citation remains; artifacts are still produced |
| `empty` | the `.bib` contains no entry |
| `error` | required input missing/unreadable, workspace invalid, permission denied, or no entry parses |

`partial` is a truthful review state, not a failure to produce output.

### Idempotency

Running repair on `library.clean.bib` + `manuscript.patched.tex` again must
produce byte-identical `library.clean.bib` and `manuscript.patched.tex` and an
empty `key_map`. The self-test asserts this fixed point.

### Determinism

Given the same inputs and `run_at`, `result.json` is byte-identical across runs.
Issue ordering is `(severity, code, locator)`; `strip_fields` is iterated in
sorted order; no timestamps are generated by the plugin.

## Failure handling

| Situation | Action |
|---|---|
| `case.json` missing or invalid | write `status: "error"`, include the path and reason, no fabricated fields |
| workspace root missing | `status: "error"`, `workspace_missing`; no reads attempted |
| `.bib` missing | `status: "error"`, `file_missing`; no artifact |
| `.tex` missing | continue with library repair; `status` can still be `ok/partial`; list the file in `missing`; omit the patched manuscript; state that citation checks were skipped |
| empty `.bib` | `status: "empty"`, no entries, no invented records |
| all entries malformed | `status: "error"`, parse errors with line numbers |
| one malformed entry among valid ones | `status: "partial"`, report the entry, keep valid entries |
| duplicate key across different works | `status: "partial"`, rename one, `duplicate_key_input` critical |
| path outside workspace / symlink | `status: "error"`, `permission_denied`, path is not opened |
| credential-like file requested | `status: "error"`, `permission_denied`, content is never read |
| dry-run attempts a write | `PermissionDenied`, no write, `status: "error"` if it was required |
| output contract has unknown keys | echo the contract verbatim; unknown keys are `null` in `contract_compliance.values` and listed in `unmapped` |
| agent/plugin timeout | host adapter writes `status: "error"` with `plugin_failed`; it does not reuse a previous answer |

## Limits

- One `.bib` and one `.tex` per run. No directory crawl, no archive, no PDF,
  DOCX, Zotero SQLite or CSL-JSON.
- `@string` macros are not expanded; `crossref` inheritance is not resolved.
- `\cites{a}{b}` multi-argument biblatex commands and `\import`-ed chapters are
  not fully traversed; the main `\cite`/`\citep`/`\citet`/`\parencite`/
  `\textcite`/`\autocite` family is supported.
- DOI syntax is checked locally; DOIs are never resolved, so a syntactically
  valid but wrong DOI is not detected.
- Duplicate detection is identifier/title based. Two genuinely different works
  with the same title, year and first author could be merged; review
  `duplicates[].member_keys` before accepting the clean library.
- The plugin cannot know whether a citation key meant the first or second of two
  different works sharing a key. It reports the ambiguity and maps to the first.
- No claim about BibTeX/BibLaTeX compilation success; the output is syntactically
  canonical, not compiled against the user's style file.
- No official score, benchmark result or real-user study is claimed.

## Minimal example (synthetic, not a formal case answer)

```bash
python "$SKILL_DIR/scripts/run.py" \
  --input "$SKILL_DIR/examples/mini_case.json" \
  --task "$SKILL_DIR/examples/none.md" \
  --out /tmp/bibhygiene-mini \
  --dry-run
```

Expected shape from the shipped synthetic fixture: 7 input entries -> 6 clean
entries; `Smith2021` merged into `smith2021green`; `2020wang` renamed to
`wang2020aira`; `missing2024` remains unresolved; the private `file`/`annote`
fields and a synthetic `sk-...` string are removed/redacted; status `partial`
because the unresolved citation and an invalid DOI need a human. See
`examples/expected.md`. The fixture is synthetic and exists only to exercise the
pipeline.

## Files

```
SKILL.md
SUBMISSION.md
README.md
GITHUB_URL.txt
plugin/manifest.json
plugin/entrypoint.py
plugin/bibhygiene.py
plugin/README.md
scripts/run.py
scripts/validate.py
scripts/selftest.py
references/method.md
references/output-contract.md
references/failure-modes.md
examples/mini_case.json
examples/expected.md
examples/none.md
examples/workspace/library.bib
examples/workspace/manuscript.tex
```

Version 1.0.0. Python 3.10+ standard library only. No network, no credentials.
