# Expected output for the synthetic cleaning example

**SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER.**

`mini_extraction.csv` has 8 rows:

1. S1, activated carbon, removal efficiency 60%;
2. S1, same key, 55% (conflict);
3. S2, activated charcoal, `NA`;
4. S3, activated carbon, `<5%`;
5. S4, uptake 500 µg/mL;
6. S4, same key, 0.5 g/L (same canonical value);
7. S5, uptake 7 furlong (unknown unit);
8. exact duplicate of row 1.

Actual local output:

| Field | Value |
|---|---|
| `status` | `partial` |
| rows | 8 (none deleted) |
| changes | 2 (`S-001` synonym, `U-001` 0.5 g/L -> 500 mg/L) |
| `500 µg/mL` | 500 mg/L (unchanged factor 1) |
| `0.5 g/L` | 500 mg/L (factor 1000, formula logged) |
| `NA` | `value=null`, `missing_value`, no imputation |
| `<5` | `value=null`, `value_upper=5`, below_detection |
| `furlong` | `conversion_status=unknown_unit`, `needs_review=true` |
| duplicates | 3: one exact, one duplicate key, one key conflict |
| `imputed_count` | 0 |
| `validate.py` | exit 0, `ok: true`, 0 errors |

Why `partial`: an unknown unit and a key conflict remain; both are explicitly
listed for human review. The table is still complete and no row is dropped.

The key conflict (60% vs 55% for the same source/material/metric/condition) is
not averaged, not resolved by unit conversion, and not silently merged.

Run:

```bash
python scripts/run.py --input examples/mini_case.json --out /tmp/mini_clean --work /tmp/mini_clean_work
python scripts/validate.py --input examples/mini_case.json --result /tmp/mini_clean/result.json
```

Expected console: `PARTIAL -> ... (8 rows, 2 changes)`.
