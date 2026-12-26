# Scientific Figure & Original-Table Interpreter (`challenge-f35e4ca5`)

Interprets supplied scientific figure images and extracts all original tables across CSV/TSV/XLSX/JSON/Markdown and all pages of supplied PDFs. Reconciles domain/chart-type labels from actual materials, explicitly logs unprovided-pixel figure mentions as gaps, and separates `visible`, `reported_in_caption`, and `inferred` statements with strict locators.

## Quick Start

```bash
python -B scripts/run.py --input /input --task /input/task.md --out /app/output --work /app/work --stage prepare
python -B scripts/run.py --input /input --task /input/task.md --out /app/output --work /app/work --notes /app/work/figure_notes.json --enrich /app/work/enrichment.json --stage finalize
python -B scripts/validate.py --input /input --result /app/output/result.json --report /app/output/validation.json
python -B scripts/selftest.py
```
