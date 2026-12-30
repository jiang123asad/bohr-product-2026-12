# Failure modes — semantic figure builder

| Failure | Detection | Response | Never done |
|---|---|---|---|
| No table | discovery empty | `status: empty`; searched paths recorded | draw an empty figure |
| No numeric y | extraction leaves no rows | `status: partial`; attempted plan + error in `chart_spec.json` | plot a categorical column as y |
| Requested pie | chart switch check | reject with reason in `chart_switch_reason`; draw bar or stacked bar | silently draw pie |
| Comparison chart without a group column | render check | reuse the categorical x column as the group (`mapping.group`) | draw an empty panel |
| Missing unit | unit resolution | axis/caption use the column label; no unit is invented | invent a unit |
| n=1 | group size | point only, zero-width interval, per-group `n=1` shown | fabricate a spread |
| All values identical | SD=0 | plotted as supplied with zero-width intervals | fabricate variation |
| All missing y | extraction | `status: partial`; no chart; error recorded | interpolate |
| Non-finite values | `inf`/`nan` | excluded like missing; counted in `missing` | plot as zero |
| Many categories | >8 colour levels | sequential palette with legend labels; disclosed | rely on colour alone |
| Palette fails | ΔE/luminance check | keep the explicit palette and failed check in `palette_check.json`; report in `uncertainty` | hide the failed check |
| Matplotlib missing | ImportError | `chart_spec.json` + caption + `result.json` (`partial`); capability gap stated | claim a rendered figure |
| SVG contains raster | validator `<image>` check | warning from `validate.py`; heatmaps use vector `pcolormesh` | ship an uneditable SVG |
| Caption lacks n/encoding/source | validator | fail validation | publish an unlabeled figure |
| Truncated bar baseline | `zero` check | bar y-limits include 0, error bars and all observations | clip an outlier |
| Contract loss | input contract | copy verbatim; unknown keys null | invent fields |

## Escalation

- If the requested chart is the only acceptable output for the journal and the
  data do not support it, keep the rejection reason and a defensible
  alternative; do not draw a misleading chart.
- If the unit cannot be resolved, keep the figure with the column label and put
  the ambiguity in `result.json` `uncertainty`.
- If the palette fails, keep the measured ΔE/luminance values and report them
  rather than claiming the palette passed.

## Validation failures

`validate.py` exits 1 when:

- the SVG has no `<text>`;
- `data_used.csv` row count differs from the plotted rows or `counts.rows_used`;
- the caption lacks `n=`, an error definition, or the `Source:` line;
- `palette_check.json` fails without a `palette_override_reason`;
- a plotted y value is not found in the named source column;
- the output contract changed, or an artifact is missing / hash mismatch.
