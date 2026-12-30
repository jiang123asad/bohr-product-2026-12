# Failure modes — semantic figure builder

| Failure | Detection | Response | Never done |
|---|---|---|---|
| No table | discovery empty | `status: empty`; searched paths | draw an empty figure |
| No numeric y | role detection fails | table inventory + `partial`; no fake chart | plot a categorical column as y |
| Requested pie for comparison | chart semantics check | reject with reason; draw dot/bar | silently draw pie |
| Requested line for unordered categories | x type check | reject; draw dot/bar | imply an order |
| Missing unit | unit resolution | label `unit unknown`; caption says so | invent a unit |
| n=1 | group size | point only; no error bar; caption says n=1 | draw a zero-length CI |
| Zero variance | SD=0 | strip/dot plot; caption says zero variance | draw invisible error bars |
| All missing y | extraction | `partial`; data_used empty; no chart | interpolate |
| Non-finite values | `inf`/`nan` | drop with count; list exclusions | plot as zero |
| Too many categories | >12 levels | aggregate/heatmap; disclose | unreadable legend |
| Palette fails | ΔE/luminance check | fallback palette + shapes; keep failure record | use red/green only |
| Matplotlib missing | ImportError | spec + caption + `missing_capability`; no PNG/SVG | claim a rendered figure |
| SVG contains raster | validator `<image>` | fail validation and rewrite | ship a non-editable SVG |
| Caption lacks n/unit | validator | fail validation | publish an unlabeled figure |
| Dual y-axis requested | check | require explicit justification; otherwise reject | imply a shared scale |
| Truncated bar baseline | check | reject for mean bars | exaggerate differences |
| Contract loss | input contract | copy verbatim; unknown keys null | invent fields |

## Escalation

- If the requested chart is the only acceptable output for the journal and the
  data do not support it, return `partial` with the rejection reason and a
  defensible alternative; do not draw a misleading chart.
- If the unit cannot be resolved, keep the figure but label it `unit unknown`
  and put the ambiguity in the caption and `result.json`.
- If the palette fails all fallbacks, use black/gray + shapes and report it.

## Validation failures

`validate.py` exits 1 when:

- the SVG has no `<text>` or has `<image>`;
- `data_used.csv` row count differs from the plotted rows;
- the caption lacks n or unit;
- `palette_check.json` says failed but the figure uses the failed palette;
- a requested pie/line rejection is not disclosed;
- the output contract changed.
