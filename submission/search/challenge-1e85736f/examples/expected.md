# Expected result — synthetic literature-tracking example

> **SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER.** All records, DOIs, arXiv ids
> and venues in `mini_case.json` are invented. The numbers below are this
> package's output on that synthetic file, not an official result.

Command:

```bash
python scripts/run.py \
  --input examples/mini_case.json \
  --task examples/none.md \
  --out /tmp/tracking_mini
python scripts/validate.py \
  --input examples/mini_case.json \
  --result /tmp/tracking_mini/result.json
```

## Expected summary

| Item | Value |
|---|---|
| `status` | `partial` (one undated change) |
| `counts.previous_records` | 5 |
| `counts.current_records` | 11 |
| `counts.new` | 6 |
| `counts.updated` | 2 |
| `counts.retracted` | 1 |
| `counts.unchanged` | 1 |
| `counts.absent` | 1 |
| `counts.alerts_to_send` | 5 |
| `counts.alerts_suppressed` | 4 |
| `counts.version_chains` | 3 |

## Expected changes

| Work key | Type | Subtype | Why |
|---|---|---|---|
| `doi:10.1000/track.2025.001` | `updated` | `new_version` | Version 1 → 2 and revised abstract; 2026-03-05 |
| `arxiv:2401.00001` | `updated` | `preprint_to_published` | Preprint becomes a journal article with a new DOI; arXiv root keeps the work key stable |
| `doi:10.1000/track.2025.003` | `retracted` | `retraction` | Explicit retraction status; 2026-03-20 |
| `doi:10.1000/track.2025.004` | `unchanged` | — | Same record in both snapshots |
| `doi:10.1000/track.2025.005` | `absent` | — | Previous-only; **not** a retraction and not alerted |
| `doi:10.1000/track.2026.010` | `new` | `new_publication` | Two current records (`c3`, `c9`) merge into one work |
| `doi:10.1000/track.2026.011` | `new` | `new_publication` | Indexed 2026-02-28, before the window; suppressed `outside_window` |
| `doi:10.1000/track.2026.012` | `new` | `new_publication` | No date; suppressed `missing_event_date` |
| `doi:10.1000/track.2026.013` | `new` | `new_publication` | `2026-03-31T16:00Z` = exactly `2026-04-01T00:00+08:00`, the exclusive end |
| `doi:10.1000/track.2026.014` | `new` | `new_publication` | `2026-02-28T16:30Z` = `2026-03-01T00:30+08:00`, inside the window |
| `doi:10.1000/track.2025.020` | `new` | `newly_indexed_old` | Published 2025-12-01, indexed 2026-03-18; suppressed as old literature |

## Expected alerts

| Severity | Work | Reason |
|---|---|---|
| `critical` | `doi:10.1000/track.2025.003` | retraction |
| `medium` | `doi:10.1000/track.2026.010` | new work (2026-03-16) |
| `medium` | `arxiv:2401.00001` | preprint → published (2026-03-10) |
| `medium` | `doi:10.1000/track.2025.001` | new version (2026-03-05) |
| `medium` | `doi:10.1000/track.2026.014` | new work (2026-03-01) |

Suppressed (4): `missing_event_date` (1), `newly_indexed_old_literature` (1),
`outside_window` (2).

## Expected version chains

| Work | Roles | Transition |
|---|---|---|
| `arxiv:2401.00001` | preprint, published | `preprint_to_published` |
| `doi:10.1000/track.2025.001` | published, published | `new_version` |
| `doi:10.1000/track.2025.003` | published, retraction | `retraction` |

## Boundary checks

- Window is `[2026-03-01T00:00:00+08:00, 2026-04-01T00:00:00+08:00)`.
- `2026-02-28T16:30Z` converts to `2026-03-01T00:30+08:00` → **inside**.
- `2026-03-31T16:00Z` converts to `2026-04-01T00:00+08:00` → **outside**.
- Naive `2026-03-10 12:00:00` is interpreted as Asia/Shanghai → inside.

## Other checks

- `validate.py`: `ok: true`, 0 errors, 0 warnings.
- Two runs produce identical change rows and alert ids.
- `--state` with the first result suppresses all 5 alerts as `already_delivered`.
- `max_alerts_per_window=2` yields 2 alerts and 3 `budget_exceeded` suppressions.
- A recent alert for the same work within 7 days yields `cooldown`.
- Empty snapshots → `status: empty`; missing case → `status: error`.
- `output_contract` echoed verbatim; `notes` filled from `summary`.
