# Research File Ingestion, Versioning, Indexing & Archiving (`challenge-2bfd9194`)

Ingests and repairs a finite research document library (PDF, DOCX, XLSX, CSV/TSV, JSON/YAML/BibTeX, Markdown/LaTeX/text, and raw instrument files), resolves aliases and administrative version notes, rebuilds content-verified version chains, detects duplicates, executes library search/QA workorders, and produces an immutable SHA-256-verified archive with standalone search and rollback CLIs.

## Requirements

- Python 3.10+ (standard library core; automatically uses `PyMuPDF`/`fitz`, `pdftotext`, or `pypdf` when available for PDFs).

## Quick Start

```bash
python -B scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --work /app/work --stage prepare
python -B scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --work /app/work --enrich /app/work/enrichment.json --stage finalize
python -B scripts/validate.py --input /input/case.json --result /app/output/result.json --report /app/output/validation.json
python -B /app/output/rollback_archive.py --out /app/output --verify
python -B scripts/selftest.py
```
