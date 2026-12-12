# semantic-figure-builder

A figure Skill that chooses the encoding from the data's semantics and produces
an editable, colour-blind-checked figure with a traceable caption.

## Run

```bash
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output
python scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output
```

Optional brief: `--brief /app/work/figure_brief.json` or `--stage finalize
--work /app/work`. Python 3.10+; `matplotlib` and `numpy` are required for
drawing. If matplotlib is missing, the Skill writes the specification and
caption and states that no figure was rendered.

## Outputs

`figure.svg` (editable), `figure.png` (300 dpi), `figure.pdf`, `caption.md`,
`chart_spec.json`, `data_used.csv`, `palette_check.json`, `result.json`.

## Files

| File | Role |
|---|---|
| `SKILL.md` | interface, workflow, method, limits |
| `scripts/run.py` | chart selection, drawing, palette checks |
| `scripts/validate.py` | SVG/data/caption checks |
| `scripts/selftest.py` | synthetic end-to-end test |
| `scripts/common.py` | readers and shared utilities |
| `references/method.md` | encoding rules, statistics, palette math |
| `references/output-contract.md` | artifact schema |
| `references/failure-modes.md` | failure handling |
| `examples/` | synthetic fixtures and expected result |

## Boundaries

Descriptive error bars only unless a method is stated; no interactive output; no
causal claim from a pattern; colour simulation covers deuteranopia, not every
visual condition.
