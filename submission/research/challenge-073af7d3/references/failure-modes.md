# Failure modes — trend analysis

## Input

| Situation | Behaviour |
|---|---|
| `case.json` missing/invalid | `status: error`, exit 2 |
| No papers | `status: empty` |
| No `topic` | documented fallback; corpus still analysed |
| No themes | derive up to six from frequent terms |
| Paper matches no theme | `unclassified`, uncertainty, `partial` |
| Duplicate paper ids | both kept; validator flags coverage mismatch |
| Missing year | excluded from year/period counts; uncertainty |
| Missing venue/method | `not_reported` category |
| Citations as strings | most-cited selection skips them; no coercion |
| One year only | `partial`; no emergence/decline inference |

## Themes

| Situation | Behaviour |
|---|---|
| Two themes score equally | earlier theme in supplied order wins; `themes_all` records the tie |
| Empty keyword list | theme cannot match; if all themes empty, papers become unclassified |
| Overlapping keywords | title weight 2 vs abstract weight 1; ties by order |
| A paper is genuinely multi-theme | primary theme used for counts; `themes_all` preserves the tie |
| New theme not in definitions | unclassified, not silently forced |

## Trends

| Situation | Behaviour |
|---|---|
| early = 0, late > 0 | `emerging` |
| late = 0 | `declining` |
| late < half early | `declining` |
| late > 1.5 x early | `growing` |
| otherwise | `stable` |
| Low n | confidence <= 0.6; no significance language |
| Non-monotonic counts | still summarised by the rule; not called a trend test |

Do not turn `emerging` into "the field is moving to X". The correct reading is
"within this corpus, the theme's late-period count is above zero while the early
count is zero".

## Representatives

- A paper can serve multiple criteria; criteria are joined, never duplicated as
  two rows.
- If citations are absent, only earliest + latest are selected.
- Representatives are not a quality ranking and not "the most important papers".

## Claims

Validator rejects:

- `field_wide` not false;
- scope without "supplied corpus";
- unknown paper id;
- missing/out-of-range confidence;
- overclaiming text such as "the literature shows", "globally", "all studies",
  "proves";
- invalid claim kind.

Do not fix a rejected claim by deleting the caveat; either scope it to the corpus
or remove the unsupported generalisation.

## Counts

- Theme counts must equal the paper assignments.
- Year totals must equal dated paper counts.
- Year x theme cells must recompute.
- Venue/method counts must recompute.
- A mismatch is a validator error, not something to patch in the CSV.

## What is never done

- No field-wide prevalence or "hot topic" claim from a finite corpus.
- No live search, citation database, or external denominator.
- No forecast, causal explanation, or significance test.
- No invented paper, venue, citation count or theme.
- No official score or baseline claim.

## Permissions and APIs

There are no network or API calls. If an input path cannot be read (permission
denied, removed, or unreadable), the file is recorded as unreadable or missing,
the result is `partial`, and the Skill does not retry, request credentials, or
invent content.