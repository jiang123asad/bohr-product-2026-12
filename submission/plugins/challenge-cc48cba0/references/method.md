# Bib Hygiene — method and decision rules

This document is the reference for `plugin/bibhygiene.py`. It states the actual
rules, thresholds and boundary cases. If code and document disagree, the code is
the implementation and the disagreement is a bug.

## 1. Pipeline

```
case.json
  -> host adapter resolves workspace and file paths
  -> sandbox reads one .bib (+ one .tex)
  -> BibTeX parser
  -> entry metadata (DOI, arXiv, title, year, first author)
  -> exact duplicate clustering
  -> field and key audit
  -> canonical selection + field merge
  -> conservative key repair + key_map
  -> citation extraction + manuscript patch
  -> status, uncertainty, evidence, artifacts
  -> independent validator
```

The plugin never calls a network service. DOI, arXiv and year values are
normalised with local string rules only.

## 2. Parsing rules

Supported syntax:

- `@article{key, field = {value}, ...}` and `@article(key, ...)`.
- Quoted values `"value"`, numeric/bare values `2020`, concatenation `a # b`.
- Nested braces: `{The {DNA} study}` keeps the inner braces.
- `@comment{...}`, `@preamble{...}`, `@string{name = "..."}` are recognised.
- `%`-comment lines before an `@` are skipped.

Not supported:

- `@string` macro expansion (`month = jan` is normalised only when it is one of
  the standard three-letter month names; custom macros stay literal).
- `crossref` inheritance.
- `@include` or multi-file BibTeX.
- Byte-level preservation of the original formatting; output is canonical.

Malformed entry handling:

| Situation | Result |
|---|---|
| unclosed entry at EOF | `parse_error`, line of `@`; parsing stops |
| header without `{`/`(` | `parse_error`; parser advances one character |
| field without `=` | `parse_warning`; skip to next comma |
| unbalanced value braces | `parse_warning`; value kept as read |
| duplicate field name | last value wins, `parse_warning` |
| no key | synthetic `__missing_key_N`, `missing_citation_key` critical |

If the file contains zero parsed entries and at least one parse error, status is
`error`. If it contains zero entries and no parse error, status is `empty`.

## 3. Normalisation

### DOI

1. Strip `https://doi.org/`, `http://dx.doi.org/`, `doi:` prefixes (case-insensitive).
2. Remove whitespace and outer braces.
3. Match `10.\d{4,9}/[^\s"<>]+`; trim trailing `.,;`.
4. Valid if the normalised string fully matches `10.\d{4,9}/\S+`.

If `doi` is absent, a DOI is extracted from `url` only when the URL contains a
DOI-like string. Otherwise the entry is `missing_doi` (info), never backfilled.

### Year

The first four-digit year in `1600–2199` found in `year` or `date`. A missing year
is `medium`; a year outside `1600–2100` is `suspicious_year`.

### Title

- Remove LaTeX commands but keep their brace content (`\emph{DNA}` -> `DNA`).
- Remove braces, `~`, convert `---`/`--` to `-`, `&` to `and`.
- NFKD-normalise and drop combining marks for key/title comparison.
- Lowercase; keep ASCII letters, digits, CJK characters and spaces.
- Collapse whitespace.

### Pages

A range written `123-456` becomes `123--456` (BibTeX en-dash). A range already
using `--` is unchanged. The change is reported as `pages_normalized` (low,
auto-fixed).

### Month

`jan` … `dec` (case-insensitive) become full English month names. Unknown values
are left untouched.

### Authors

First-author surname: split on ` and `, take the first author; if it contains a
comma, take the part before the comma, otherwise the last whitespace token.
Braces are removed, accents are folded to ASCII, non-alphanumerics removed.
If the surname is empty (e.g. a CJK name with no ASCII), key generation falls back
to `entry<year>`.

## 4. Duplicate clustering

### Exact merge keys

Two entries are unioned when either:

- both have the same non-empty normalised DOI; or
- both have the same normalised title (length >= 15), the same year, and the same
  first-author surname.

Union-find is used, so a chain of exact matches becomes one group. The group's
`basis` is `doi` if all members share a DOI, otherwise `title_author_year`.

### Canonical selection

Deterministic `max` over:

1. has a DOI (0/1);
2. is not an arXiv preprint (0/1);
3. has a journal or booktitle (0/1);
4. has pages (0/1);
5. number of non-empty fields;
6. earlier input order (negative order).

The canonical key is kept if portable and unique. Otherwise the first portable,
unused member key is used; otherwise a generated key.

### Field merge

- Missing canonical fields are filled from members.
- Existing canonical fields win.
- If both values are non-empty and differ after normalisation, a `field_conflict`
  is recorded with the kept and discarded excerpts (each truncated to 160 chars).
- `strip_fields` are removed before serialization.

### Probable duplicates

Within blocks of `(year, first author)`, pairs whose normalised titles have
`difflib.SequenceMatcher.ratio() >= 0.92` are reported as
`probable_duplicate`. They are **not** merged. The total comparison count is
capped at 200,000 pairs; if the cap is hit, the result still reports what was
compared but does not claim exhaustive comparison.

### Duplicate keys

A key that appears more than once in the input is a `duplicate_key_input`
critical issue. If the occurrences are the same work, they merge. If they are
different works:

- the first work keeps the key;
- the later work gets a generated key;
- `key_map` maps the old key to the first work's key;
- citations to the old key are ambiguous and the result says so;
- the plugin does not guess which work the author meant.

## 5. Key policy

Portable key regex:

```
^[A-Za-z][A-Za-z0-9_.:-]{0,63}$
```

Policy:

1. Keep a portable, unique key exactly as the author wrote it.
2. If the canonical key is unsafe or already used by an unrelated work, try each
   member key in order.
3. If no member key qualifies, generate:
   `surname + year + first significant title word`, ASCII, lowercase, max 40
   characters; prefix `entry` if empty; prefix `k` if it would start with a digit.
4. Resolve collisions with `a`, `b`, ... suffixes (case-insensitive comparison).
5. Every old->new mapping goes into `key_map.json`.

The plugin deliberately does **not** rename a whole library to a house style.
Stable keys are more valuable than aesthetic keys, and mass renaming breaks
external references, notes and co-author manuscripts.

## 6. Citation extraction and patching

Recognised command family:

```
\cite, \citep, \citet, \citealp, \citeauthor, \citeyear,
\parencite, \textcite, \autocite, \footcite, \nocite, ...
```

The regex is `\\[A-Za-z]*cite[A-Za-z]*` plus optional `*`, up to two optional
`[...]` arguments, then `{keys}`. Keys are split on commas.

- `%` comments are blanked before extraction, preserving line numbers.
- `\nocite{*}` disables the uncited-entry check because it cites everything.
- `\cites{a}{b}` (multi-argument biblatex) is not fully supported; only the first
  brace group is read. This is a declared limit.
- Patching replaces only the key tokens, preserving the command name, optional
  arguments and surrounding whitespace.
- The patched file is a new artifact; the input `.tex` is never modified.

Resolution:

- `resolved_by_key_map` = occurrences whose key was renamed.
- `unresolved` = keys in the patched manuscript with no clean-library entry.
- `uncited` = clean keys absent from the patched manuscript (empty if
  `\nocite{*}`).
- Unresolved citations are `high`; uncited entries are `info`.

## 7. Field audit

Required fields by entry type (high = core identity, medium = venue/publisher):

| Type | Required |
|---|---|
| `article` | author (high), title (high), journal (medium), year (high) |
| `book` | author or editor, title, publisher (medium), year |
| `inproceedings` / `conference` | author, title, booktitle, year |
| `incollection` | author, title, booktitle, publisher, year |
| `phdthesis` / `mastersthesis` | author, title, school, year |
| `techreport` | author, title, institution, year |
| `misc` / `online` | title (online also url) |
| unknown type | title |

`author` and `editor` are alternatives for edited books.

Additional checks:

- `doi` present but not DOI-shaped -> `invalid_doi` high.
- no DOI -> `missing_doi` info.
- `et al.` in author -> `author_et_al` medium (BibTeX should list all authors).
- `file`, `annote`, `owner`, `timestamp`, `mendeley-groups` present ->
  `private_field_stripped`, auto-fixed in the clean copy.
- non-stripped field containing an absolute user path -> `absolute_path_in_field`
  medium.
- credential-like text -> `secret_redacted` critical; value is redacted, and a
  field that becomes only `[REDACTED]` is dropped.
- empty values are dropped from the clean library.

## 8. Status and severity

Severity order: `critical` > `high` > `medium` > `low` > `info`.

Status:

- `error`: required input or workspace failure, permission denied, or no entry
  parses.
- `empty`: zero entries and no parse error.
- `partial`: any critical/high issue, or any unresolved citation.
- `ok`: otherwise.

A `partial` status does not mean the plugin failed; it means a human must review
the listed items. Artifacts are still produced.

## 9. Determinism and idempotency

- Issue IDs are assigned in a deterministic order; `strip_fields` is iterated
  sorted; entries preserve input order; keys break ties by `(severity, code,
  locator)`.
- No wall-clock timestamp is generated. `run_at` comes from the case and may be
  `null`.
- `result.json` is byte-identical for identical inputs and `run_at`.
- Repairing `library.clean.bib` with `manuscript.patched.tex` again yields
  byte-identical artifacts and an empty `key_map`.

## 10. Boundary cases

| Case | Decision |
|---|---|
| Two different works share a DOI | Merged as one work; the field conflict and `member_keys` are shown. DOI is treated as an identifier, not a guess. |
| Same title/year/author but genuinely different papers | Merged by exact title rule; this is a known false-merge risk. Review `duplicates`. |
| Preprint and published version with different titles | Not merged (title differs); both kept. Report a `probable_duplicate` only if similarity >= 0.92. |
| Missing abstract | Irrelevant; the plugin does not use abstracts. |
| Missing DOI | Info only; the plugin never looks one up. |
| Missing year | Medium; not a reason to delete the entry. |
| Key looks ugly but is portable and unique | Kept. |
| Key starts with a digit | Renamed; citations patched. |
| `\nocite{*}` | Uncited check disabled. |
| No manuscript | Library repaired; citation checks skipped and stated. |
| Output contract has unknown key | Echoed; value `null`; listed in `contract_compliance.unmapped`. |
