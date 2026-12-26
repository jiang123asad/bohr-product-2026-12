# Source-Grounded Bounded Experiment Parameter Optimization (`challenge-ec02b694`)

Builds constraint-verified experimental parameter designs over finite domains, evaluates prospective organizer resource/price/booking contracts with exact arithmetic, compares 3 versioned candidate plans (`V1`, `V2`, `V3`), and fits a bounded quadratic response model (NumPy + stdlib fallback) only when measured response data are supplied.

## Quick Start

```bash
python -B scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --work /app/work --stage prepare
python -B scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --work /app/work --enrich /app/work/enrichment.json --stage finalize
python -B scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output --report /app/output/validation.json
python -B scripts/selftest.py
```
