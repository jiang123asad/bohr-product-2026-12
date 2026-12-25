# 带版本和段落引用的科研知识库问答 Skill (`challenge-80dd5ddc` v5.0)

Self-contained, zero-clobber Harbor Skill package combining one-shot forensic intake (`scripts/toolkit.py`), compact corpus overview (`summary-all`), batch reading (`read-batch`), domain-specific deterministic verification helpers, reusable rubrics (`references/`, `assets/`), and zero-warning verbatim auditing.

## Quick Start

```bash
python3 scripts/toolkit.py --input /input --work /app/work intake
python3 scripts/toolkit.py --work /app/work summary-all --lines 20
python3 scripts/toolkit.py --input /input --work /app/work --out /app/output audit
python3 -B scripts/selftest.py
```
