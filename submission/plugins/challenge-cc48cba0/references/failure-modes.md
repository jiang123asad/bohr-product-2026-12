# Bib Hygiene — failure modes

Every row states what the plugin does, what the caller sees, and what a human
must do next. The rule is: never invent data, never silently drop a row, never
hide a permission failure.

## Input and workspace

| Situation | Plugin behaviour | Caller sees | Human action |
|---|---|---|---|
| `case.json` missing/invalid | host writes an error result before invoking the plugin | `status: error`, `error.code: invalid_case`, path and reason | fix the task input path |
| `workspace.root` missing | no read attempted | `status: error`, `workspace_missing` | create the workspace or correct the path |
| `workspace.root` is a file | no read attempted | `status: error`, `workspace_missing` | correct the path |
| `bib_file` missing | stop before parsing | `status: error`, `file_missing`, no artifacts | export the `.bib` or correct `bib_file` |
| `manuscript_file` missing | continue with library repair | `status: ok/partial`, `missing[]` entry, no patched `.tex`, uncertainty says citation checks were skipped | supply the manuscript if citation checks matter |
| `.bib` not UTF-8 | stop before parsing | `status: error`, `file_not_utf8` | re-export as UTF-8 |
| file > 2 MB | stop before reading | `status: error`, `file_too_large` | split the library or raise the documented limit |
| more than 5,000 entries | stop adding entries | `status: partial`, `entry_limit` parse error | split the library |
| zero entries | no repair | `status: empty`, no artifacts, explicit summary | confirm the export is not empty |
| all entries malformed | no repair | `status: error`, parse errors with line numbers | fix the BibTeX syntax |
| one entry malformed | repair the rest | `status: partial`, `parse_error` for that entry | fix the entry |
| duplicate keys, same work | merge | `duplicates`, `key_map` | none |
| duplicate keys, different works | rename later work, map citations to first | `critical duplicate_key_input`, ambiguity note | decide which work each citation meant |
| missing year/DOI/venue | keep entry, report | `medium`/`info` issue, `missing[]` | add the value manually; the plugin will not look it up |
| `et al.` in author | keep, report | `medium author_et_al` | expand the author list |
| invalid DOI syntax | keep original, report | `high invalid_doi` | correct the DOI |
| DOI valid but wrong | not detected | no issue | verify against the publisher |
| private `file`/`annote` | strip from clean copy | `medium private_field_stripped`, auto-fixed | confirm the clean copy is the one you share |
| absolute path in another field | report | `medium absolute_path_in_field` | remove the path |
| credential-like string | redact; drop field if only redaction remains | `critical secret_redacted`, auto-fixed | rotate the credential; review the original library |
| `@string` macro | keep literal, report | `low parse_warning` or literal value | expand manually if the macro matters |
| `crossref` inheritance | not resolved | entry may show missing fields | add inherited fields or use a BibTeX processor |

## Citations

| Situation | Plugin behaviour | Caller sees | Human action |
|---|---|---|---|
| cited key missing from library | keep citation, report | `high unresolved_citation`, `citations.unresolved` | add the reference or fix the key |
| library key never cited | report | `info uncited_entry` | confirm whether it belongs |
| `\nocite{*}` | disable uncited check | `citations.wildcard_nocite: true` | none |
| citation inside `%` comment | ignored | not in `occurrences` | none |
| `\cites{a}{b}` | only first group read | possible undercount | split into separate `\cite` commands or check manually |
| key renamed | patch the copy | `key_map`, patched `.tex` | review key_map before adopting |
| two works share a key | map to first, report ambiguity | `critical duplicate_key_input` | disambiguate by hand |
| manuscript uses `\include` | included file not read | possibly unresolved/uncited drift | run per chapter or concatenate |

## Permissions and dry-run

| Situation | Plugin behaviour | Caller sees | Human action |
|---|---|---|---|
| `../outside.bib` | refuse before opening | `status: error`, `permission_denied`, path in `permissions.denied` | keep inputs inside the declared workspace |
| absolute path | refuse | `status: error`, `permission_denied` | use a path relative to `workspace.root` |
| symlink to a file | refuse | `status: error`, `permission_denied` | copy the real file into the workspace |
| `.env`/`id_rsa`/`credentials.json` | refuse by name | `status: error`, `permission_denied` | never put credentials in a bibliography workspace |
| write outside `output/` | refuse | `PermissionDenied`, write action `denied` | use the declared output directory |
| write during dry-run | refuse | `PermissionDenied`, no write, `files.write` absent from `used` | rerun with `--no-dry-run` only if workspace writes are wanted |
| network attempt | impossible: no network code | `permissions.network: false` | none |
| artifact content missing | host records `skipped`, no file | artifact `written: false` | rerun with content emission enabled |

## Output and contract

| Situation | Plugin behaviour | Caller sees | Human action |
|---|---|---|---|
| `output_contract` present | echo verbatim | `contract_compliance.preserved: true` | none |
| contract key unknown | set to `null` | `unmapped` list, `values[key]: null` | map it in the host if it matters |
| contract is not an object | echo it verbatim | `contract_compliance.note` | inspect manually |
| artifact hash mismatch | host marks validation false | `validation.errors` names the artifact | rerun; do not ship the artifact |
| result missing required field | validator exits 1 | `validation.errors` | fix the host adapter |
| status `partial` | artifacts still produced | review issues | decide which findings to fix |
| status `error` | no fabricated artifacts | error code and message | fix input/permission, rerun |
| timeout | host records `plugin_failed` | `status: error`, stdout/stderr tail | raise timeout or reduce library size |

## Recovery rules

1. Never edit `result.json` to make validation pass; fix the input or the plugin.
2. Never delete a failing row to silence an issue; mark it and explain.
3. Keep the original `.bib` and `.tex`; the plugin writes copies only.
4. After changing a key in the clean library, update any external notes or
   collaborators that used the old key.
5. If a probable duplicate is a false positive, leave both entries and record the
   decision outside the clean library.
