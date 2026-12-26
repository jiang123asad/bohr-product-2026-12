---
name: scientific-figure-interpreter
description: "Interpret a supplied scientific figure image (PNG/JPEG/TIFF or PDF page) and all original tables across the paper: measure panels, plot frames, axes, units, scales, legends, and colour series (with optional Tesseract TSV bounding-box OCR and agent visual transcription), bind caption statistics, reconcile mismatched domain/chart-type labels against actual materials, explicitly register unprovided-pixel figure mentions as gaps without fabricating data, and separate visible, reported, and inferred claims. Triggers: 科研图表解析, 读图, 坐标轴与单位, 图例与系列, 多子图, 曲线数字化, 原表提取, figure interpretation, chart digitisation."
---

# Scientific figure and original-table interpreter

Reads the **actual supplied figure image(s)** and **all original tables** across the supplied paper/files, measures panel & plot-frame geometry and colour series, runs optional Tesseract TSV bounding-box OCR, binds verbatim caption statistics, reconciles domain/chart-type labels against actual materials, and enforces strict epistemic separation:

- **`visible`** — directly measured or read from supplied image pixels (panel bboxes, plot frames, colour series, OCR/visually verified axis titles, tick marks, units, panel letters, scale bars).
- **`reported_in_caption`** — verbatim facts from the bound figure caption or extracted original tables (`n`, `p`, `mean ± SD`, statistical tests, table cells).
- **`inferred`** — agent-reviewed trends or calibrated pixel-to-data traces (`calibration`), never conflated with raw author tables.
- **`unprovided_figures` (Explicit Gap Registry)** — any other `Figure N` mentioned in the paper/captions whose pixel image file is **not** supplied in `/input/` is recorded explicitly as a material gap (`pixel_supplied: false`) and **never constructed or guessed**.

## Inputs & Outputs

- **Inputs**: `/input/case.json`, `/input/task.md`, the supplied original figure image (`*.png|jpg|jpeg|tif|tiff|webp`), source `.pdf` paper (optional), and all original tables (`*.csv|tsv|xlsx|json|md` + tables on all pages of any supplied `.pdf`).
- **Outputs** (under `/app/output`):
  - `result.json` (unified outer fields `case_id`, `result`, `evidence`, `status`, `uncertainties` + `label_reconciliation`, `figures`, `tables`, `unprovided_figures`, `statistics`, `observations`, `visible_observations`, `reported_observations`, `inferred_observations`, and 100% of `output_contract` fields)
  - `figures.json`, `observations.json`, `panels.csv`, `tables.csv`, `figure-report.md`, `validation.json`

## Mandatory 3-Step Execution Workflow

### Step 1 — Image Measurement, Full-Paper Table Extraction & Gap Inventory

```bash
SKILL_DIR=/skills/weekly-skill
python -B "$SKILL_DIR/scripts/run.py" \
  --input /input \
  --task /input/task.md \
  --out /app/output \
  --work /app/work \
  --stage prepare
```

This measures image dimensions/panels/frames/colour series, runs `tesseract --psm 11 tsv` if installed, extracts **all** original tables across CSV/TSV/XLSX/JSON/MD and **every page** of any supplied PDF, reconciles domain/chart-type labels against actual materials, identifies unprovided-pixel figure captions as gaps, writes `/app/output/result.json`, and generates `/app/work/briefing.md`.

### Step 2 — Visual/Caption Inspection, `figure_notes.json` & Contract Enrichment

Read `/app/work/briefing.md` (and inspect the supplied image / PDF text / extracted tables).
1. Write `/app/work/figure_notes.json` to supply verified axis labels, units (`mV` vs `V`, `log` vs `linear`), tick ranges, legend entries, and anchored visual observations (every item MUST carry a `bbox`, `page`, `region`, or `char_span` locator; only include `calibration` when exact axis tick pixel limits `plot_bbox`, `xlim`, `ylim` are verified!):
   ```json
   {
     "axes": [
       {"panel": 1, "axis": "x", "label": "Time", "unit": "s", "scale": "linear", "evidence_type": "visible", "bbox": [120, 520, 740, 560]},
       {"panel": 1, "axis": "y", "label": "Potential", "unit": "mV", "scale": "linear", "evidence_type": "visible", "bbox": [40, 60, 115, 515]}
     ],
     "legend": [
       {"panel": 1, "entry": "Control", "color": "#1f77b4", "evidence_type": "visible", "bbox": [560, 60, 730, 130]}
     ],
     "observations": [
       {"panel": 1, "statement": "Treated series (#d62728) decreases monotonically relative to control (#1f77b4).", "evidence_type": "visible", "bbox": [120, 60, 740, 515]}
     ]
   }
   ```
2. Write `/app/work/enrichment.json` to populate `scientific_interpretation` and any case-specific `output_contract` fields (keeping unprovided-pixel figures explicitly listed as gaps, never inventing values!):
   ```json
   {
     "scientific_interpretation": {},
     "contract_fields": {},
     "uncertainties": []
   }
   ```
3. Finalize and merge:
   ```bash
   python -B "$SKILL_DIR/scripts/run.py" \
     --input /input \
     --task /input/task.md \
     --out /app/output \
     --work /app/work \
     --notes /app/work/figure_notes.json \
     --enrich /app/work/enrichment.json \
     --stage finalize
   ```

### Step 3 — Independent Validation

```bash
python -B "$SKILL_DIR/scripts/validate.py" \
  --input /input \
  --result /app/output/result.json \
  --report /app/output/validation.json
```

## Non-Negotiable Honesty Rules

- **Actual Materials Win Over Wrong Labels**: If `case.json` carries a stale/wrong domain or chart-type tag, reconcile it from the actual supplied image, original tables, and paper text (`label_reconciliation`).
- **Mandatory Scope = 1 Supplied Image + All Original Tables**: Never construct or guess data for other figures mentioned in the text whose pixel files were not provided; list them in `unprovided_figures` / `missing`.
- **No Uncalibrated Data Points**: Numerical curve coordinates are emitted only from supplied original tables or an explicit `calibration` (`plot_bbox`, `xlim`, `ylim`).
