# Reproducible Companion Records & Audit Contract (v3.0)

Always keep the exact filenames and top-level fields required by `/input/case.json` (`output_contract`) and `/input/task.md`.
Where companion records are helpful or open, use these compact, UTF-8, auditable artifacts:

| File | Purpose |
|---|---|
| `result.json` | Primary machine-readable deliverable matching `case_id` and every `output_contract` key/type |
| `operations.jsonl` | Automatic forensic extraction and materialization audit trail copied from `/app/work/operations.jsonl` |
| `audit_report.json` | Independent verification report produced by `toolkit.py audit` |
| `evidence.jsonl` | One JSON object per line with `evidence_id`, `file_id`, `rel_path`, 1-based `page`, `line_start`, `line_end`, verbatim `quote` |
| `claims.jsonl` | One JSON object per line with `claim_id`, `kind` (`observed`/`inferred`/`insufficient`/`proposed`), `statement`, `evidence_ids`, `scope`, `confidence_basis` |

## Toolkit Quick Reference

```bash
python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work intake
python3 /skills/weekly-skill/scripts/toolkit.py --work /app/work read F001 --start 1 --end 140
python3 /skills/weekly-skill/scripts/toolkit.py --work /app/work find "exact phrase" --limit 15
python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work --out /app/output audit
```
