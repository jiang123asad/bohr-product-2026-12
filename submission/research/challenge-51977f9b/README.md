# 系统性文献综述 Skill (`challenge-51977f9b` v4.0)

Self-contained, zero-clobber Harbor Skill package combining one-shot forensic intake (`scripts/toolkit.py`), efficient batch reading (`read-batch`), domain-specific deterministic verification, reusable rubrics/schemas (`references/`, `assets/`), and zero-warning independent verbatim auditing.

## Quick Start

```bash
python3 scripts/toolkit.py --input /input --work /app/work intake
python3 scripts/toolkit.py --work /app/work read-batch F001 F002 --max-lines 90
python3 scripts/toolkit.py --input /input --work /app/work --out /app/output audit
python3 -B scripts/selftest.py
```

## Key Properties

- Python 3.9+ standard library only (gracefully uses PyMuPDF/`pdftotext`/`pypdf`/`tesseract` when installed in Harbor).
- Zero credentials, zero network calls, zero clobbering of `/app/output/result.json`.
- See `SKILL.md` for full workflow and `references/` for rubrics, companion record formats, and failure recovery.
