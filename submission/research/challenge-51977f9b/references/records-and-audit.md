# Companion Artifact Schemas & Replay Guide (v4.0)

Always prioritize the exact filenames and top-level keys required by `/input/case.json` (`output_contract`) and `/input/task.md`.
Use these auditable companion formats alongside `/app/output/result.json`:

| Artifact | Purpose & Required Fields |
|---|---|
| `result.json` | Exact `case_id`, every `output_contract` field with matching JSON type, honest `status`, `sources`, `uncertainty`, `change_records` |
| `operations.jsonl` | Automatic forensic extraction & verification audit trail copied from `/app/work/operations.jsonl` |
| `audit_report.json` | Independent audit result (`ok: true`, `zero_warnings: true`) produced by `toolkit.py audit` |
| `evidence.jsonl` | `evidence_id`, `file_id`, `rel_path`, 1-based `page`, `line_start`, `line_end`, `section`, verbatim `quote` |
| `claims.jsonl` | `claim_id`, `kind` (`observed`/`inferred`/`insufficient`/`proposed`), `statement`, `evidence_ids`, `scope`, `confidence_basis` |
