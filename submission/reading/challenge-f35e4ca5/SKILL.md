---
name: scientific-figure-interpreter
description: "Interpret a supplied scientific figure image (PNG/JPEG/TIFF or PDF page) and all original tables across the paper: measure panels, plot frames, axes, units, scales, legends, and colour series (with optional Tesseract TSV bounding-box OCR and agent visual transcription), bind caption statistics, reconcile mismatched domain/chart-type labels against actual materials, explicitly register unprovided-pixel figure mentions as gaps without fabricating data, and separate visible, reported, and inferred claims. Triggers: 科研图表解析, 读图, 坐标轴与单位, 图例与系列, 多子图, 曲线数字化, 原表提取, figure interpretation, chart digitisation."
---

# Scientific Figure & Original-Table Interpreter (v3.0 Zero-Clobber)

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

## Mandatory 3-Step Zero-Clobber Execution Workflow

### Step 1 — Non-Destructive Image Measurement, Full-Paper Table Extraction & Gap Inventory (`--stage intake`)

Run `--stage intake` first. It measures image dimensions, panels, plot frames, and colour series, crops per-panel PNGs into `/app/work/panels/`, runs 2x upscaled + rotated-Y-axis Tesseract TSV OCR (when installed), extracts **all** original tables across CSV/TSV/XLSX/JSON/MD and **every page** of any supplied PDF (including three-line `booktabs` tables), collects all Results/Discussion figure/table paragraphs and unprovided-pixel figure gaps, and writes `/app/work/briefing.md` + `/app/work/enrichment_template.json` **without prematurely writing `/app/output/result.json`**:

```bash
SKILL_DIR=/skills/weekly-skill
python -B "$SKILL_DIR/scripts/run.py" \
  --input /input \
  --task /input/task.md \
  --out /app/output \
  --work /app/work \
  --stage intake
```

### Step 2 — Visual/Caption/Table Inspection & Unified `enrichment.json` Authoring

1. Read `/app/work/briefing.md` completely (and inspect the supplied image / `/app/work/panels/*.png` / PDF text / extracted original tables).
2. Author `/app/work/enrichment.json` (starting from `/app/work/enrichment_template.json`) supplying:
   - Verified per-panel `panel_label`, `chart_type`, `x_title`, `x_unit` (`mV` vs `V`, `%`, `μm`), `scale_x` (`linear` vs `log10`), `y_title`, `y_unit`, `scale_y`, `legend_entries`, and directly observed `visual_trends`;
   - Anchored `observations` separating `visible`, `reported_in_caption`, and `inferred` (every item in `observations` MUST carry a `bbox`, `page`, `region`, or `char_span` locator; only include `calibration` when exact axis tick pixel limits `plot_bbox`, `xlim`, `ylim` are verified!);
   - `table_comparisons` reconciling visible figure trends with the extracted original tables and Results paragraphs;
   - `scientific_interpretation` and 100% of custom `output_contract` fields in `contract_fields` (keeping unprovided-pixel figures explicitly listed as gaps, never inventing values!):
   ```json
   {
     "summary": "Parsed 2-panel figure, verified axes/units/legend and caption statistics, extracted all original tables, and logged unprovided Figure 2/3 pixel gaps without fabrication.",
     "panels": [
       {
         "panel": 1,
         "panel_label": "a",
         "chart_type": "line_curve",
         "x_title": "Time",
         "x_unit": "s",
         "scale_x": "linear",
         "y_title": "Potential",
         "y_unit": "mV",
         "scale_y": "linear",
         "legend_entries": ["Control (#1f77b4)", "Treated (#d62728)"],
         "visual_trends": ["Treated curve (#d62728) decays below Control (#1f77b4) after t = 2 s."]
       }
     ],
     "observations": [
       {"panel": 1, "statement": "Caption reports n = 12, mean ± SD, p = 0.02 (Mann–Whitney test).", "evidence_type": "reported_in_caption", "page": 3, "region": "figure_caption"}
     ],
     "table_comparisons": [
       {"table_id": "table-01", "comparison": "Table 1 mean peak values (1.02 vs 0.61 mV) corroborate Panel 1 & 2 visual reduction."}
     ],
     "scientific_interpretation": {
       "main_finding": "Treated group shows a statistically significant reduction (0.61 vs 1.02 mV, p = 0.02) consistent across Figure 1 and Table 1.",
       "limitations_and_gaps": "Other figures cited in text without supplied image files remain registered as unprovided-pixel gaps."
     },
     "contract_fields": {},
     "uncertainties": []
   }
   ```
3. Finalize and build all synchronized deliverables (`/app/output/result.json`, `figures.json`, `observations.json`, `panels.csv`, `tables.csv`, `figure-report.md`):
   ```bash
   python -B "$SKILL_DIR/scripts/run.py" \
     --input /input \
     --task /input/task.md \
     --out /app/output \
     --work /app/work \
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
