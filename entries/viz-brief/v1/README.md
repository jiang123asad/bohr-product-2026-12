# semantic-figure-builder

A figure Skill that chooses the encoding from the data's semantics and produces
an editable, colour-blind-checked figure with a traceable caption. A separate
audit re-checks the written artifacts against the source rows, the
`output_contract` fields and the export metadata, and lists outliers, exclusions
and uncertainty apart from hard errors.

## Run

```bash
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output
python scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output
python scripts/audit.py --input /input/case.json --out /app/output
```

Optional brief: `--brief /app/work/figure_brief.json` or `--stage finalize
--work /app/work`. Python 3.10+; `matplotlib` and `numpy` are required for
drawing (`scipy` is optional and only sharpens the t-based CI). If matplotlib is
missing or rendering/export fails, the Skill still writes `chart_spec.json`, a
caption that says the figure was not rendered, `degraded` and `status: partial`,
and the audit documents the gap with warnings.

## Outputs

`figure.svg` (editable, vector), `figure.png` (300 dpi, `pHYs` checked),
`figure.pdf` (vector, Type 42 fonts), `caption.md`, `chart_spec.json`,
`data_used.csv`, `palette_check.json`, `audit.json`, `result.json`.

## Reproduce the synthetic example

```bash
python -X utf8 scripts/run.py --input examples/mini_case.json --out /tmp/viz_demo
python -X utf8 scripts/validate.py --input examples/mini_case.json --result /tmp/viz_demo/result.json --out /tmp/viz_demo
python -X utf8 scripts/audit.py --input examples/mini_case.json --out /tmp/viz_demo
python -X utf8 scripts/selftest.py
```

The self-test prints one `PASS`/`FAIL` line per expectation and ends with
`SELF-TEST PASS`. The fixtures are synthetic engineering data, not formal case
answers.

## Files

| File | Role |
|---|---|
| `SKILL.md` | interface, workflow, method, limits |
| `scripts/run.py` | chart selection, drawing, outlier flags, palette checks, caption, audit call |
| `scripts/validate.py` | SVG/data/caption/PNG-dpi checks |
| `scripts/audit.py` | pure check functions + CLI: contract checklist, per-panel evidence locators, numeric/unit re-check, export metadata, anomaly split |
| `scripts/selftest.py` | synthetic end-to-end test plus unit checks of the audit helpers |
| `scripts/common.py` | readers and shared utilities |
| `references/method.md` | encoding rules, statistics, palette math, audit rules |
| `references/output-contract.md` | artifact schema (including `audit.json`, `anomalies`) |
| `references/failure-modes.md` | failure handling and validation failures |
| `examples/` | synthetic fixtures and expected result |

## Related public work

The export-metadata checks (PNG dpi, SVG raster/script scan, PDF font embedding)
and the "inspect the delivered files, do not trust plotting defaults" guardrail
were informed by the public skill
[K-Dense-AI/scientific-agent-skills — scientific-visualization](https://github.com/K-Dense-AI/scientific-agent-skills/blob/main/skills/scientific-visualization/SKILL.md)
(MIT). No code was copied; this package implements its own standard-library
checks.

## Boundaries

Descriptive error bars only unless a method is stated; no significance brackets;
no interactive output; no causal claim from a pattern; colour simulation covers
deuteranopia, not every visual condition; outliers are flagged, never removed;
`svg.fonttype="none"` does not embed fonts.
