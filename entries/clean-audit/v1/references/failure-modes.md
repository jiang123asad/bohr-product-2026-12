# Failure modes — data cleaning

| Failure | Detection | Response | What is never done |
|---|---|---|---|
| No table | discovery returns no file | `status: empty`; list searched paths | fabricate rows/columns |
| Unreadable file | reader exception | record file + exception; continue other tables; `partial` | silently skip |
| Missing dictionary | no dictionary key/file | profile types and units from headers; mark `to_confirm` | assume a unit |
| Header/dictionary unit conflict | two units for one column | keep raw value; record both; block conversion | pick the "more likely" unit |
| Mixed units in one column | distinct unit suffixes/values | split by unit or flag `unit_ambiguous`; do not pool | convert without a rule |
| Unknown unit | not in unit table | `unit_unsupported`; keep original | guess a factor |
| Sentinel misread as data | `-999` in numeric range | classify sentinel, null value, log | treat as real measurement |
| Censored value zeroed | `<LOD` | keep null + bound + censoring | replace with 0 |
| Silent imputation | null replaced with mean/median | forbidden by default; only explicit rule with source | fill "for convenience" |
| Duplicate over-deletion | key conflict or differing values | keep both until rule resolves; `key_conflict` stays blocking unresolved even when `duplicate_action=drop` | drop the second conflict row without `drop_key_conflicts=true` |
| Near-duplicate false positive | text distance below threshold | flag for review, keep both unless rule says merge | merge on title/name alone |
| Outlier auto-deletion | robust z/IQR | flag only; log the value and summarize per column in unresolved | delete without a rule |
| Physical bound violation | dictionary/rule bound | log; set missing only if rule says so | clamp silently |
| Schema loss | rename/merge | before/after schema; `validate.py` compares columns | drop a column silently |
| Contract loss | input `output_contract` | copy verbatim; alias recognized keys; per-field checklist checks presence/type | invent contract fields |
| Contract field wrong type | checklist expected vs actual type | `contract_checklist.json` entry fails, audit exits 1 | silently coerce or omit |
| Report count mismatch | recount from CSV artifacts | `audit_report.json` check fails with expected/actual | report numbers from memory |
| Changed cell not logged | before_after vs transform_map comparison | `unlogged_change` blocking unresolved item | leave the change untraceable |
| Unknown work-order field | merge_work_order whitelist | not applied; listed in unresolved and uncertainty | guess what the field meant |
| Output directory inside input | discovery excludes out_dir | repeated runs do not ingest previous outputs | treat old cleaned.csv as raw input |
| Wrong row count | validate row conservation + row_trace | fail validation; list missing/extra | report success |
| Unit conversion double-applied | transform map already has target unit | detect and skip; warn | multiply twice |
| Locale decimal comma | `1,23` vs `1,234` | parse only documented formats; flag ambiguity | guess locale |
| Duplicate column names | reader dedupes with `__2` | log; require mapping | silently use first |

## Escalation rules

- A unit conflict or a `key_conflict` is a review item, not an automatic fix.
- Rows are dropped only by an explicit work-order rule (`drop_rows` or
  `duplicate_action=drop`); every dropped row carries a rule and reason in
  `dropped_rows.csv`, and key conflicts remain kept unless
  `drop_key_conflicts=true`. Without an explicit rule nothing is dropped.
- If a censored column is entirely censored, keep it and report
  `all_censored_column` in `unresolved_items.csv`; do not model or impute it.

## Validation failures

`validate.py` and `audit.py` exit 1 with a JSON list of errors. Common causes:

- a cleaned row has no source row id;
- a dropped row has no rule;
- a transformed value has no `transform_map` row;
- a transform record has no matching `before_after.csv` row;
- row_trace row count differs from `input_rows`, or kept/dropped counts differ;
- units in the cleaned header disagree with `schema_after.json`;
- contract fields changed, are missing, or have the wrong type;
- recount checks disagree with the CSV artifacts (missing, censored, duplicate,
  outlier, boundary, unit, date, text, trace or unresolved counts).
