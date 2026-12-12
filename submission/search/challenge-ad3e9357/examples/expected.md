# Expected result — synthetic patent/technical-literature example

> **SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER.** All eight patent numbers,
> five assignees, claims, priority dates and legal statuses in `mini_case.json`
> are invented. The numbers below are this package's output on that synthetic
> file, not an official result and not a statement about any real patent.

```bash
python scripts/run.py \
  --input examples/mini_case.json --task examples/none.md --out /tmp/patent_mini
python scripts/validate.py \
  --input examples/mini_case.json --result /tmp/patent_mini/result.json
```

## Expected summary

| Item | Value |
|---|---|
| `status` | `partial` (J-PlatPat timeout, F5 missing claims/status) |
| records | 8 |
| families | 5 |
| members | 8 |
| granted / pending / unknown | 3 / 1 / 1 |
| families with claims / without | 4 / 1 |
| claim totals | 10 claims; 4 independent, 6 dependent |
| independent-family relations | 1 (`F1` vs `F4`) |
| failed sources | 1 (`J-PlatPat`, timeout) |
| families without a query hit | `F3`, `F5` |

## Expected families

| Family | Members | Canonical | Priority | Legal status | Claims (ind./dep.) | Relevance |
|---|---:|---|---|---|---|---|
| `F1` | 3 (`US10000001B2`, `EP3000001A1`, `WO2019000001A1`) | `US10000001B2` | 2018-01-01 | granted (reported) | 1 / 2 | high, 0.78 |
| `F2` | 2 (`CN110000001A`, `US10000002B2`) | `US10000002B2` | 2019-05-01 | granted (reported) | 1 / 2 | low, 0.20 |
| `F3` | 1 (`JP2020000001A`) | `JP2020000001A` | 2020-02-01 | pending | 1 / 1 | none, 0.00 |
| `F4` | 1 (`US10000003B2`) | `US10000003B2` | 2018-06-01 | granted (reported) | 1 / 1 | high, 0.78 |
| `F5` | 1 (`KR1020200000001A`) | `KR1020200000001A` | 2020-03-01 | unknown | 0 / 0 | low, 0.14 |

### F1 — three-member family

- All three publications share priority `US20180100001` and family id `F1`.
- Canonical is `US10000001B2`: reported granted, grant date 2021-06-01, grant
  kind code B2, claims available.
- Claims: claim 1 independent; claim 2 depends on 1; claim 3 depends on 1 and 2.
- Relevance high: title/claims match "solid-state electrolyte", "lithium
  battery", "ceramic filler" and "polymer matrix"; "high ionic conductivity" is
  missing.

### F2 — two-member family

- `CN110000001A` and `US10000002B2` share priority `CN20190100001` and family id
  `F2`.
- Canonical is the granted US member.
- Relevance low (0.20): the title says "composite electrolyte", not
  "solid-state electrolyte", and it does not use "ceramic filler" or "polymer
  matrix" verbatim.

### F3 — pending method family

- Japanese method claim; legal status pending.
- Relevance none: "sulfide solid electrolyte" does not contain the queried
  phrase "solid-state electrolyte", and no other feature matches.

### F4 — independent invention with a near-identical title

- Title is identical to F1, abstract is nearly identical, and the technical
  features overlap.
- Priority is 2018-06-01 (not 2018-01-01), assignee is Delta Battery LLC (not
  Alpha Energy Inc.), and there is no shared priority or application number.
- Therefore `F4` is a separate family and the pair is reported as:

```json
{
  "family_a": "F1",
  "family_b": "F4",
  "title_similarity": 1.0,
  "shared_features": ["ceramic filler", "lithium battery", "polymer matrix", "solid-state electrolyte"],
  "same_priority_numbers": [],
  "shared_assignees": [],
  "relation": "independent",
  "reason": "similar title but different assignee and priority"
}
```

This is the key behaviour: similar titles are not merged without a shared
family/priority/application.

### F5 — incomplete record

- No claims and no legal status; kind code A, so status is `unknown`, not
  `granted_inferred`.
- `needs_review=true`; `conflicts` lists `claims_unavailable` and
  `legal_status_uncertain`.
- Relevance low (0.14) because only "lithium battery" matches.

## Expected search summary

| Query | Source | Hits | Matched families |
|---|---|---:|---|
| `Q1` | PatentsView | 3 | `F1`, `F4` |
| `Q2` | Espacenet | 2 | `F2` |
| `Q3` | J-PlatPat | 0 | none |

- `failed_sources`: `J-PlatPat` with status `timeout`.
- `families_with_query_hit`: `F1`, `F2`, `F4`.
- `families_without_query_hit`: `F3`, `F5`.
- `priority_date_range`: 2018-01-01 to 2020-03-01.

## Legal status and disclaimer

- Every family carries a caveat that status is reported/inferred as of the
  supplied date, must be verified with the official register, and is not legal
  advice.
- `not_legal_advice=true`.
- No validity, infringement, enforceability or freedom-to-operate conclusion is
  produced.

## Other checks

- `validate.py`: `ok: true`, 0 errors, 0 warnings.
- Every family member is an input publication number; no number is invented.
- Canonical members are members; priority is the earliest member date.
- Claim counts match the claims arrays; independent/dependent flags are
  consistent.
- Relevance scores recompute from title/abstract/claims; quotes are verbatim.
- Two runs produce identical family arrays and counts.
- Empty input → `status=empty`; missing case → `status=error` with the path in
  `missing`.
- `output_contract` is echoed verbatim.

## Limits shown by this example

- F1 and F4 are independent by priority/assignee; a real family service could
  group them differently, which is why the relation is reported, not hidden.
- F3's lexical relevance is `none` even though it is a solid electrolyte; this
  is the cost of transparent lexical matching, not a claim about technical
  value.
- F5 cannot be assessed for claims or legal status; both are marked, not filled.
- Status is only as of the supplied dates; no live register was queried.
