# Failure modes — annotations

## Empty / missing

| Situation | Behaviour |
|---|---|
| `case.json` missing/invalid | `status: error`, exit 2 |
| No annotations inline or in `annotations.json`/`.csv` | `status: empty`, all six artifacts with empty indexes; supplied queries get `no_match` |
| Empty CSV | `status: empty`, complete empty artifacts |
| Annotation file unreadable | `status: empty`; no annotation content is invented and available inputs remain in `sources` |

## Anchors

| Situation | Behaviour |
|---|---|
| `page` missing but zero-based `pageIndex` present | deterministic `pageIndex + 1`, original `page_label` retained, `page_from_index` flag |
| `page` and page index missing | `page: null`, `anchor_status: unlocated`, `page_missing` flag, status `partial` |
| `page: "p. 12"` | parsed to 12; original `page_label` retained |
| Quote differs only by whitespace/case | actual source substring in `evidence.source_excerpt`; original string also retained |
| Quote absent from supplied document | `quote_not_found`, status `partial`; no substitute evidence |
| PDF/binary text unavailable | `source_unavailable`; never decode arbitrary binary bytes as evidence or flag a false quote mismatch |
| Quote found on another explicitly mapped page | `page_quote_mismatch`; supplied page is retained for manual review |
| `page: 0` | kept as 0; flagged only if the source treats 0 as invalid — the Skill does not assume page numbering |
| Two unlocated annotations with the same quote | never merged |
| Two empty-content annotations on the same page | never merged; both flagged `empty_content` |
| Two annotations on different pages with the same quote | never merged |
| Duplicate download (same SHA-256) | re-anchored to canonical copy; page unchanged |
| Revised version (different SHA-256) | separate anchor; version preserved |
| `bbox` malformed | preserved as supplied; not interpreted; warning in `flags` if not numeric |

Anchors are never reconstructed from the quote text. Reconstructing a page from
phrase matching would be a guess, so it is not done.

## Tags and types

| Situation | Behaviour |
|---|---|
| Tag absent from the synonym table | mechanically normalised (lower-case, hyphen, singular), kept |
| Zotero tag objects / `Statistics` | read `{"tag": ...}`; explicit complete-form synonym lookup precedes singularisation |
| Tag is only punctuation | dropped |
| More than 12 tags | first 12 kept, order preserved |
| Unknown annotation type | `type: "unknown"`; not merged with highlights |
| Same quote, different type | not merged; both retained |
| Chinese tag (`统计`, `土壤碳`) | mapped through the synonym table or kept as CJK text |
| `tags` supplied as a comma string | split on `,`/`，`/`;`/`|` |

## Duplicates

| Situation | Behaviour |
|---|---|
| Exact quote + same doc copy/page/type | merged; canonical lowest id |
| Identical note, no quote | merged |
| Same quote, different page | kept separate |
| Same quote, highlight vs margin note | kept separate |
| Similar quote (>= 0.97) but different type | kept separate |
| Transitive chain A~B, B~C | union-find puts all in one group |
| Duplicate annotation id | suffix `#2`, both retained |
| Repeated document id | last declaration retained; overridden/kept metadata and distinct-version-id recovery recorded in `document_conflicts`; status `partial` |
| Duplicate annotation is retrieved | excluded from index; only canonical hits |

## Retrieval

| Situation | Behaviour |
|---|---|
| Query tag not present | `no_match` with reason; no nearest-tag fallback |
| Query text token absent | `no_match` |
| Filter `page` matches nothing | `no_match` with filter-aware reason |
| Multiple `tags` filters | all must match after normalisation (AND); no partial-filter hit |
| Same terms in different order/adjacency | both may match, but exact multi-term phrase receives an explicit 1.5 boost |
| Id-less queries | unique `Q001`, `Q002`, ... in input order |
| Concept query with no cluster | falls back to exact tag; otherwise `no_match` |
| Empty query | `no_match`, reason `Empty query.` |
| Duplicated query id | result keeps both; validator flags |
| Hit annotation has no page | hit still returned with `page: null` and `locator` `p?`; it is not given a fake page |

## Contract and validation

- Unknown contract keys: null placeholder + `unmapped`.
- `validate.py` fails on coverage mismatch, non-normalised tags, a duplicate
  group whose members differ in doc/page/type/text, an index entry pointing to a
  missing annotation, a hit that changed page/locator, a duplicate annotation
  returned as a hit, or count mismatch.
- Do not fix a validation failure by deleting an annotation; fix the grouping or
  report it as unresolved.

## What is never done

- No extraction from raw PDF annotation objects.
- No page number invented for an unlocated highlight.
- No merge across pages or across annotation types.
- No semantic embedding retrieval or external vocabulary service.
- No deletion of duplicate annotations; they are linked.
- No credentials, network or official score claim.

## Permissions and APIs

There are no network or API calls. If an input path cannot be read (permission
denied, removed, or unreadable), the file is recorded as unreadable or missing,
the result is `partial`, and the Skill does not retry, request credentials, or
invent content.