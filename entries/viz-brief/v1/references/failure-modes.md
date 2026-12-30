# Failure modes — semantic figure builder

| Failure | Detection | Response | Never done |
|---|---|---|---|
| No table | discovery empty | `status: empty`; searched paths | draw an empty figure |
| No numeric y | role detection fails | table inventory + `partial`; no fake chart | plot a categorical column as y |
| Requested pie for comparison | chart semantics check | reject with reason in `chart_spec.json`; draw bar/stacked-bar | silently draw pie |
| Requested line for unordered categories | x type check | reject; draw dot/bar | imply an order |
| Missing unit | unit resolution | label `unit unknown`; caption says so | invent a unit |
| n=1 | group size | point only; no error bar; caption says n=1 | draw a zero-length CI |
| Zero variance | SD=0 | strip/dot plot; caption says zero variance | draw invisible error bars |
| All missing y | extraction | `partial`; data_used empty; no chart | interpolate |
| Non-finite values | `inf`/`nan` | exclude with reason `column:non_finite` in `anomalies` | plot as zero |
| Missing / censored cells | `missing_kind` from `parse_cell` | exclude, count in caption, list `source_rows` in `anomalies` | impute or delete silently |
| Outlier candidate | Tukey 1.5×IQR within group (n≥4, IQR>0) | keep plotted, list in `anomalies` + `uncertainty`, ask to confirm | drop it to tidy the figure |
| Duplicate rows | exact match across columns | count in `anomalies`, keep as supplied, ask to confirm | deduplicate silently |
| Too many categories | >12 levels | aggregate/heatmap; disclose | unreadable legend |
| Palette fails | ΔE/luminance check | fallback palette + shapes; keep failure record | use red/green only |
| Heatmap rasterised | validator/audit `<image>` in SVG | use `pcolormesh`, `cbar.solids.set_rasterized(False)` | ship a non-editable SVG |
| Matplotlib missing | ImportError | `chart_spec.json` + caption saying "not rendered" + `degraded` + `missing`; `partial` | claim a rendered figure |
| Rendering raises | exception in panel loop | same degraded path with the exception text | leave no caption |
| Export fails (svg/png/pdf) | exception in `savefig` | keep files written, record `degraded.stage: export`, `partial` | assume the file exists |
| Permission denied on output | OSError during write | exception is recorded (degraded/uncertainty); rerun with a writable `--out` | claim success |
| Font missing | font manager list | fall back to DejaVu Sans; record `font_family` and uncertainty | silent substitution |
| Caption lacks n/unit | validator/audit | fail validation/audit | publish an unlabeled figure |
| Dual y-axis requested | check | require explicit justification; otherwise reject | imply a shared scale |
| Truncated bar baseline | check | reject for mean bars; bar limits include 0 and all points | exaggerate differences |
| Contract loss | input contract | copy verbatim; unknown keys null; checklist in `audit.json` | invent fields |
| Audit reports an error | `audit.py` exit 1 | fix the cause, rerun, re-audit | hand-edit hashes or drop rows |

## Escalation

- If the requested chart is the only acceptable output for the journal and the
  data do not support it, return `partial` with the rejection reason and a
  defensible alternative; do not draw a misleading chart.
- If the unit cannot be resolved, keep the figure but label it `unit unknown`
  and put the ambiguity in the caption and `result.json`.
- If the palette fails all fallbacks, use black/gray + shapes and report it.
- If rendering or export is impossible, keep `chart_spec.json`, the caption, the
  `degraded` record and `result.json` (`partial`); state exactly which files are
  missing and what a reader would need to regenerate them.
- Outliers are never removed automatically; the figure, `data_used.csv` and
  `anomalies` keep them and `uncertainty` asks for a decision.

## Validation failures

`validate.py` exits 1 when:

- the SVG has no `<text>` or has `<image>`, or a multi-panel letter is missing;
- the PNG `pHYs` dpi is below 295;
- `data_used.csv` row count differs from the plotted rows, or a row does not
  match its `source_row` value;
- the caption lacks n, the error definition, the source, or contains
  mis-decoded characters;
- `palette_check.json` says failed but the figure uses the failed palette;
- a requested pie/line rejection is not disclosed;
- the output contract changed;
- `status: partial` has no matching `chart_spec.json` + `caption.md` or no
  explanation.

`audit.py` exits 1 on any `errors` entry in `audit.json` (contract checklist,
artifact hashes, recomputed summaries, source-row match, unit consistency, panel
labels, export metadata, or a flagged outlier missing from `data_used.csv`).
Warnings, anomalies and uncertainty are listed separately and do not fail it.
