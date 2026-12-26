---
name: literature-increment-tracking
description: "Run reproducible incremental literature discovery and subscription tracking over organizer-local incremental import states, Crossref/EuropePMC/publisher responses, retained reference graphs, and local scientific documents. Diff previous vs current snapshots in a timezone-safe [start, end) window, classify new/updated/retracted/unchanged/absent works, link preprint -> published -> correction chains, rank and screen candidates with evidence, and emit deduplicated, idempotent alerts without claiming live remote coverage or global novelty."
---

# Latest Literature Discovery & Incremental Tracking

A one-off topic query is not a literature tracking pipeline. This Skill executes the complete, replayable incremental loop:
**subscription & query scope → timezone-safe `[start, end)` window → organizer-local baseline/incremental state diff (including native Crossref, EuropePMC, publisher, and companion snapshot responses) → stable identity & version-chain linking → candidate relevance screening & retained reference-graph analysis → false-new / cooldown / budget / idempotent alert suppression → record-level provenance & independent validation**.

## 1. Scope & Non-Fabrication Boundary

- **Organizer-local incremental import states only**: All incremental states, diffs, reference graphs, and candidate lists reflect strictly the supplied snapshots, API response payloads (Crossref, EuropePMC, publisher JSONs), and local scientific documents under `/input`.
- **Zero prohibited claims**: Never claim live remote API querying, global database coverage, global novelty / "latest in the world" completeness, unread full-text findings, or fabricated citation/retraction statuses. A record disappearing between snapshots is `absent`, **never** `retracted`.

## 2. Inputs Supported

| Path / Flag | Required | Supported Shapes |
|---|---|---|
| `/input/case.json` (or `/input` dir) | yes | `subscription`, `window`, `previous_snapshot` / `current_snapshot`, `snapshots`, `local_import_states` / `import_states`, `responses` / `api_responses`, `reference_graph`, `delivery_state`, `output_contract`, plus companion response/document files under `/input/` |
| `/input/task.md` | optional | Task scope and screening requirements (hashed into `task_sha256`; never used to invent literature records) |
| `--state PATH` | optional | Read-only prior `result.json` or `delivery_state.json` for idempotent rerun alert suppression |
| `--enrich PATH` | optional | Guarded agent enrichment (`/app/work/enrichment.json`) for query-iteration notes and candidate screening rationales |

Native provider envelopes parsed directly without pre-conversion:
- **Crossref** (`{"message": {"items": [...]}}` or single work): `DOI`, `title`, `author`, `container-title`, `type`, `indexed` / `created` / `deposited` / `published-online` / `issued` (`date-time` & `date-parts`), `relation` (`is-preprint-of`, `has-preprint`, `is-version-of`), `update-to` (`retraction`, `correction`), and `reference` arrays.
- **EuropePMC** (`{"resultList": {"result": [...]}}`): `pmid`, `doi`, `title`, `authorList.author`, `journalInfo.journal.title`, `pubTypeList.pubType`, `firstIndexDate`, `firstPublicationDate`, `abstractText`.
- **Publisher / flat / file-referenced JSON snapshots** and local `.pdf` / `.md` / `.txt` scientific documents (inventoried with SHA-256 and header/DOI metadata).

## 3. Outputs (`/app/output`)

| File | Purpose |
|---|---|
| `/app/output/result.json` | Complete structured output containing unified outer fields (`case_id`, `result`, `evidence`, `status`, `uncertainties`), verbatim `output_contract`, `subscription`, `window`, `local_import_state`, `snapshots`, `counts`, `changes`, `candidates`, `query_workflow`, `reference_graph`, `local_documents`, `version_chains`, `duplicates`, `alerts`, `uncertainty`, `missing`, `sources`, `artifacts`, `change_records`, and `validation` |
| `/app/output/changes.csv` | One row per work cluster (`work_key`, `change_type`, `change_subtype`, `event_date`, `in_window`, `changed_fields`, `alert_id`) |
| `/app/output/candidates.csv` | Ranked candidate screening ledger (`rank`, `work_key`, `screening_decision`, `relevance_score`, `metadata_quality`, `screening_rationale`) |
| `/app/output/digest.md` | Human-readable incremental tracking digest, alert table, suppression audit, and scope caveats |
| `/app/output/validation.json` | Independent structural and provenance report from `scripts/validate.py` |

## 4. Recommended Execution Workflow

```bash
SKILL_DIR=/skills/weekly-skill

# 1. Run deterministic incremental tracking, provider response unwrapping,
#    reference-graph extraction, candidate screening, and /app/work/briefing.md
python -B "$SKILL_DIR/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --work /app/work

# 2. Inspect /app/work/briefing.md and /app/output/digest.md.
#    Optionally refine query-iteration notes or per-candidate screening rationales
#    in /app/work/enrichment.json (never hand-edit validated record counts/evidence):
#    {"query_workflow_notes": ["..."], "candidate_rationales": {"doi:...": "..."}}
python -B "$SKILL_DIR/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --work /app/work \
  --enrich /app/work/enrichment.json

# 3. Independent validation (record coverage, exact raw/parsed date provenance,
#    absence-vs-retraction separation, window rules, contract echo, SHA-256 hashes)
python -B "$SKILL_DIR/scripts/validate.py" \
  --input /input/case.json \
  --result /app/output/result.json \
  --report /app/output/validation.json
```

For idempotent replay against a prior delivery state:
```bash
python -B "$SKILL_DIR/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --work /app/work \
  --state /app/work/delivery_state.json
```

## 5. Core Method & Verification Rules

1. **Stable Work Identity**: `arxiv:<root>` (when preprint root exists, surviving `preprint -> published` DOI assignment) > earliest `doi:<doi>` > `pmid:<id>` > `title:<sha256>`. Same-snapshot records never merge on fuzzy title alone; conflicting persistent identifiers block title-fallback merging; title-valued relations link only when unambiguous.
2. **Change Classification**: Content signature hashes normalized title, DOI, arXiv, PMID, version, status, abstract hash, venue, and publication type (excluding re-index timestamps). Works classify into `new` (`new_publication` vs `newly_indexed_old`), `updated` (`preprint_to_published`, `new_version`, `correction_or_erratum`, `metadata_update`), `retracted` (`retraction`), `unchanged`, or `absent`.
3. **Strict Late-Index Filtering (`newly_indexed_old`)**: Requires `publication_date < window.start` **and** actual entry/index/import timestamp inside `[start, end)`. Future publications and `updated_at` timestamps never masquerade as old indexed literature. Suppressed by default unless `include_newly_indexed_old=true`.
4. **Ordered Alert Suppression**: `missing_event_date` → `outside_window` → `newly_indexed_old_literature` → `already_delivered` → `insufficient_metadata` → `version_updates_disabled` → `cooldown` (overridden by `critical` retractions and `high` corrections) → `budget_exceeded`.
5. **Honest Statuses**: `ok` (both snapshots provided, valid window, no undated changes, no timezone fallback), `partial` (missing baseline or missing current snapshot, missing/invalid window, undated change, or UTC timezone fallback), `empty` (zero records in both snapshots), `error` (`case.json` missing/unparseable).

## 6. Synthetic Self-Test

```bash
python -B "$SKILL_DIR/scripts/selftest.py"
```

Exercises the 5-previous / 11-current synthetic fixture (`examples/mini_case.json`), Asia/Shanghai half-open window boundaries, preprint→published chains, retraction vs absence, Crossref + EuropePMC envelopes (`date-parts`, `relation`, `update-to`, `reference` graph, local document inventory, zero-null `output_contract`), cooldown/budget/replay idempotency, and `validate.py`.
