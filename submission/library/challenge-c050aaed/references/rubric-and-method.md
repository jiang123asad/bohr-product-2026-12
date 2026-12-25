# Annotation Extraction, Distillation & Retrieval Method Reference (v5.0)

1. **Multi-Carrier Extraction**: `toolkit.py extract-annots` unifies Zotero/Pyzotero JSON/CSV exports (`item.data` wrappers, `annotationPageLabel`, `annotationPosition`, `annotationColor`, `tags` objects), native PDF annotations (`PyMuPDF`/`pypdf`), DOCX `word/comments.xml`, and OCR fallback for scanned pages.
2. **Anchor & Type Preservation**: Keep `highlight`, `underline`, `margin_note`, `handwritten`, `note`, `image`, `unknown` separate; preserve original `page_label`, 1-based `page`, `bbox`, and `color`. Flag `page_quote_mismatch` or `unlocated` without silently overwriting page anchors.
3. **Conservative Deduplication & Version Separation**: Only merge annotations sharing identical canonical document copy (SHA-256), identical non-null page, identical type, and matching non-empty text. Keep distinct versions (v1 vs v2) separate.
4. **Structured Notes & Bounded Graph**: Distill into `problem / method / finding / reusable_takeaway / open_doubt` with verbatim back-links; link only on explicit shared methodology/dataset/contrast evidence, never single generic keyword overlap.
5. **Reproducible Retrieval CLI**: Ship `/app/output/query_annotations.py` supporting `--text`, `--tag` (AND), `--entity`, `--document`, `--type`, `--color`, `--page`, `--category`, plus explicit `no_match` diagnostics.
