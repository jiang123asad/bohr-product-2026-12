# Bib Hygiene plugin package

`bib-hygiene` is a local-task plugin that audits and repairs one BibTeX library
against one LaTeX manuscript. It is implemented in Python 3.10+ with the standard
library only. There is no network code, no credential and no external service.

This directory is the installable unit. The manifest is the install contract; the
entry point is a small stdio JSON server; the core module contains the parser,
sandbox, duplicate clustering, key repair and report generation.

## Files

| File | Role |
|---|---|
| `manifest.json` | id, version, entrypoint, permissions, scopes, limits, dry-run contract |
| `entrypoint.py` | request/response adapter, `--self-check` |
| `bibhygiene.py` | core implementation |
| `README.md` | this file |

## Install

1. Create a plugin directory inside the local-task plugin root, for example:

   ```text
   <local-plugin-root>/bib-hygiene/
   ```

2. Copy `manifest.json`, `entrypoint.py`, `bibhygiene.py` and `README.md` into it.
   Do not copy `scripts/`, `examples/` or `references/` into the runtime plugin
   directory; those belong to the Skill package, not to the installed plugin.

3. Verify:

   ```bash
   cd <local-plugin-root>/bib-hygiene
   python entrypoint.py --self-check
   ```

   Expected JSON contains `"ok": true` and `"merged_groups": 1`.

4. Register the directory with the host's local-plugin loader, or invoke the
   entry point directly with a request file. The host must pass an **absolute**
   `workspace.root`; all other paths are relative to it.

There is no package manager, no `pip install`, no compiled extension and no
post-install script. Uninstalling is deleting the directory.

## Protocol

The entry point speaks `stdio-json-v1`: one JSON request in, one JSON response
out. Diagnostics go to stderr; stdout is reserved for JSON.

```bash
python entrypoint.py --request request.json
python entrypoint.py --stdin < request.json
python entrypoint.py --request request.json --response response.json
```

Request:

```json
{
  "protocol": "bohrium.plugin.request/v1",
  "case_id": "case-001",
  "dry_run": true,
  "workspace": {
    "root": "C:\\research\\paper",
    "bib_file": "library.bib",
    "manuscript_file": "manuscript.tex",
    "output_dir": "output"
  },
  "options": {
    "strip_fields": ["file", "annote"],
    "prune_uncited": false,
    "write_artifacts": true
  },
  "run_at": "2026-12-01T00:00:00Z"
}
```

Response fields:

| Field | Meaning |
|---|---|
| `status` | `ok`, `partial`, `empty` or `error` |
| `summary` | one-paragraph human summary |
| `permissions` | declared, used, denied, network flag, scope |
| `actions` | ordered actions with permission and dry-run flag |
| `artifacts` | path, kind, SHA-256, bytes, content, workspace-write flag |
| `issues` | severity, code, message, source, locator, entry keys, auto-fix flag |
| `duplicates` | canonical key, merged members, basis, confidence, field conflicts |
| `key_map` | old key -> new key |
| `citations` | occurrences, unique keys, unresolved, uncited, wildcard `\nocite{*}` |
| `privacy` | stripped fields, redacted secrets, path leakage count |
| `input_integrity` | before/after hashes and dry-run write count |
| `validation` | plugin-computed checks; the independent validator is in `scripts/validate.py` |

Exit code is 0 whenever a structured response was produced, including
`status: error`. Exit code 2 means the invocation or request JSON was malformed.
This prevents an expected plugin-level failure from being mistaken for a crash.

## Permissions

`manifest.json` declares exactly two permissions:

```json
[
  {"name": "files.read", "scope": ["${workspace}/**/*.bib", "${workspace}/**/*.tex"]},
  {"name": "files.write", "scope": ["${workspace}/output/**"]}
]
```

Enforcement is in `bibhygiene.Sandbox`, not only in documentation:

- reads require a relative path whose resolved location stays under
  `workspace.root`;
- absolute paths, `..`, symlinks and non-`.bib`/`.tex` suffixes are refused;
- `.env`, `.git-credentials`, `id_rsa`, `credentials.json`, `secrets.json`,
  `cookies.txt`, `*.pem`, `*.key`, `*.p12`, `*.pfx` are refused by name;
- writes are refused in dry-run and confined to `<workspace>/<output_dir>`;
- input files are hashed before and after; an input change is a validation error.

The plugin declares no network permission and imports no network module. DOI
values are normalised with local string rules, never looked up.

## Dry-run

Dry-run is the default (`--dry-run` on the host adapter, `dry_run: true` in the
protocol). In dry-run:

- the workspace is not modified;
- artifact contents are computed and returned, so the host can materialise them
  in its own `/app/output` sandbox if it wants;
- `permissions.used` contains `files.read` only;
- `input_integrity.dry_run_workspace_writes` is 0.

`--no-dry-run` on `scripts/run.py` is the only way to write
`<workspace>/output/`; the plugin still never overwrites `library.bib` or
`manuscript.tex`.

## Tests

The package-level self-test is:

```bash
python ../scripts/selftest.py
```

The plugin-level smoke test is:

```bash
python entrypoint.py --self-check
```

## Compatibility and known limitation

Target surface: Bohr Science Space 2026.12 desktop, local task, as described by
the challenge's plugin protocol. The package was developed and tested on Python
3.11.2 / Windows 11. It has **not** been installed inside a Science Space desktop
client build in this environment, and the client's internal DSH bundle format
(`package.json` + `cordis.patch.yml`) is not reproduced here. The manifest is the
portable install contract used by `scripts/run.py`; a client-side DSH wrapper
would still need to be generated against the client's published compatibility
list and re-tested on a second machine. This limitation is stated in
`SUBMISSION.md` and is not hidden behind a "client-tested" claim.

## Version

1.0.0. MIT license for the submission; add a project-level license before public
redistribution if required by the host repository.
