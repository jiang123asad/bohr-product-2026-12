# Literature increment tracking Skill

`challenge-1e85736f` — 最新文献发现与追踪 / Latest Literature Discovery and Tracking.

Compares a previous and current literature snapshot (or a single windowed
snapshot), classifies each work as new / updated / retracted / unchanged /
absent, links preprint → published → correction versions, filters false “new”
items (late-indexed old papers, undated records, out-of-window records), and
builds a deduplicated alert digest with replayable evidence.

## Quick start

```bash
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output
python scripts/validate.py --input /input/case.json --result /app/output/result.json \
  --report /app/output/validation.json
python scripts/selftest.py
```

Idempotent replay with a previous state:

```bash
python scripts/run.py --input /input/case.json --task /input/task.md \
  --out /app/output --state /app/work/delivery_state.json
```

Synthetic example:

```bash
python scripts/run.py --input examples/mini_case.json --task examples/none.md --out /tmp/tracking_mini
python scripts/validate.py --input examples/mini_case.json --result /tmp/tracking_mini/result.json
```

## Outputs

| File | Content |
|---|---|
| `result.json` | unified outer fields (`case_id`, `result`, `evidence`, `status`, `uncertainties`), changes, candidates, reference graph, local documents, version chains, alerts, suppressed alerts, window, uncertainty, contract echo |
| `changes.csv` | one row per work with change type, subtype, event date, window flag, alert id |
| `candidates.csv` | ranked candidate screening table with relevance score, metadata quality, and screening rationale |
| `digest.md` | counts, change table, alerts to send, suppression table, limits |
| `validation.json` | independent validator report (optional `--report`) |

## Key rules

- **Half-open window** `[start, end)`, timezone-aware; naive timestamps use the
  window timezone; the echo includes offsets.
- **Stable work key**: arXiv root > earliest DOI > PMID > title+author+year hash.
- **Absence is not retraction.** Only an explicit retraction status/flag yields
  `retracted`.
- **Newly indexed old papers** require `publication_date < window.start` and an
  actual entry/index date inside the window; a future publication or an
  `updated_at` timestamp cannot trigger this subtype. They are suppressed by default.
- **Missing current retrieval is not an empty result.** Previous-only records
  are `absent`, `status=partial`, and `missing` names the current snapshot. An
  explicitly empty current snapshot remains a valid observation.
- **Replay evidence is record-level.** Each change links its exact input record
  ids, indices, identifiers, source/url, and raw plus parsed date fields.
- **Alert ids are deterministic**, so reruns do not duplicate alerts even
  without `--state`.
- **Suppression reasons** are machine-readable: `missing_event_date`,
  `outside_window`, `newly_indexed_old_literature`, `already_delivered`,
  `insufficient_metadata`, `version_updates_disabled`, `cooldown`,
  `budget_exceeded`.

## Dependencies

- Python 3.10+.
- Standard library only. `zoneinfo` needs the system tz database; on a minimal
  Windows image install the `tzdata` package or accept the documented UTC
  fallback (`timezone_warning`, `status=partial`).
- No network, no credentials, no third-party packages.

## What it does not do

- It does not query databases or schedule itself; it compares snapshots.
- It does not read full texts or judge scientific importance.
- It does not know the publisher's version of record or a retraction watch list.
- It cannot remove indexing lag; it only makes it visible.
- It does not send email or webhooks.

## Input variability

Snapshots can be `previous_snapshot`/`current_snapshot`, `previous_records`/
`current_records`, `snapshots`, `local_import_states`/`import_states` (dict or list),
two top-level lists, or one list tagged with `snapshot`. Native Crossref
(`message.items`), EuropePMC (`resultList.result`), publisher JSON envelopes,
external snapshot file paths, retained `reference_graph` files, and local
scientific documents (`.pdf`/`.md`/`.txt`) are parsed directly without claiming
live remote coverage.

## Tests

`scripts/selftest.py` covers 5 previous + 11 current synthetic records, timezone
boundary cases, retraction vs absence, preprint → published, newly indexed old,
missing dates, cooldown, alert budget, delivery-state replay, determinism, empty
and missing input. Added regressions cover future publication dates, entry vs
update timestamps, unambiguous and ambiguous title relations, conflicting
identifiers, record-level provenance, missing vs explicitly empty current
snapshots, and invalid-window validation. Current status: `SELF-TEST PASS`.

## Maintenance

- Bump `VERSION` on rule changes.
- Keep `references/method.md` and `references/output-contract.md` normative and
  in sync with `run.py`.
- Run `selftest.py` before submission.
- The package is self-contained and imports nothing from other challenges.
- Never add credentials or real API endpoints.
