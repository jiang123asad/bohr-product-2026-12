# LaTeX Authoring, Template Adaptation & Multi-Pass Compilation (`product-arena-07-865de7e4`)

Authors, adapts, repairs, and compiles scientific LaTeX projects using a CJK-aware multi-pass build (`TeX -> BibTeX/Biber -> TeX -> TeX`), line-exact `.log` error parsing, rendered PDF/PNG page previews, and source-fact fidelity auditing.

## Quick Start

```bash
python -B scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --work /app/work --stage prepare
python -B scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --work /app/work --tex /app/work/candidate_main.tex --enrich /app/work/enrichment.json --stage finalize
python -B scripts/validate.py --input /input/case.json --result /app/output/result.json --report /app/output/validation.json
python -B scripts/selftest.py
```
