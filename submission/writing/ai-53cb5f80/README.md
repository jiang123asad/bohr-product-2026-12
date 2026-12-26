# Contextual Triage of Script-Flagged AI-like Features (`ai-53cb5f80`)

Separates formal script-pattern hits from genuine editing problems in scientific manuscripts (Word `.docx` yellow-highlighted anchors or explicit candidate lists). Emits strict binary verdicts (`应修改` / `revise` vs `应保留` / `keep`), observed surface features, contextual academic functions, traceable manuscript evidence, protected elements, and handling directions — without rewriting prose or expanding beyond the assigned candidates.

## Requirements

- Python 3.10+ (standard library only; `.docx` OOXML parsed directly via `zipfile` + `xml.etree.ElementTree`).

## Quick Start

```bash
python -B scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --work /app/work --stage prepare
# Optional contextual enrichment pass after reviewing /app/work/briefing.md:
python -B scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --work /app/work --enrich /app/work/enrichment.json --stage finalize
python -B scripts/validate.py --input /input/case.json --result /app/output/result.json --report /app/output/validation.json
python -B scripts/selftest.py
```

## Package Layout

- `SKILL.md` — agent entry point and 3-step execution workflow
- `SUBMISSION.md` — task scope, architecture, and verified synthetic results
- `GITHUB_URL.txt` — public GitHub directory URL
- `scripts/docx_forensics.py` — OOXML `.docx` highlight/comment/bookmark/section extractor
- `scripts/features.py` — surface AI-like feature detector
- `scripts/run.py` — strict-binary triage engine, briefing generator, and guarded enrichment merger
- `scripts/validate.py` — independent binary, 1-to-1 coverage, lock, and contract validator
- `scripts/core.py` — shared document, hashing, and I/O helpers
- `scripts/selftest.py` — synthetic JSON + `.docx` highlight + adversarial guard test suite
- `references/` — method rubric, output contract specification, and failure modes
- `examples/` — synthetic `mini_case.json`, `expected.md`, and `p01_dev_m02_record.json`
