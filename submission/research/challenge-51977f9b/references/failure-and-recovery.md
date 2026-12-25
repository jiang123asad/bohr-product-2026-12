# Failure Modes, Edge Cases & Recovery Matrix (v4.0)

| Condition | Required Behavior |
|---|---|
| Missing/malformed `case.json` | Report `status: "error"` with exact path and error; never fabricate records |
| Empty input corpus / zero records | Emit valid `status: "empty"` result with empty collections and clear note |
| Encrypted / corrupted PDF | Log exact `encrypted_pdf` / read error in `uncertainty`; never guess contents |
| Scanned PDF without text layer | Automatic `pdftoppm` + `tesseract` OCR fallback; flag `ocr_tesseract` caveat and verify numbers |
| Permission-restricted file | Detected via `os.lstat` / `os.access` and metadata flags; logged explicitly without silent skip |
| Conflicting sources / annotations | Quote BOTH sides verbatim with locators and `CF###` ID; classify direct contradiction vs heterogeneity; never silently pick one side |
| Absent evidence in snapshot | Explicit `not_in_library` / `insufficient` / `corpus_gap`; zero fabricated citations; state exact tested bounds |
| Unmatched verbatim quote in `audit` | Replace with exact verbatim substring from `toolkit.py find` / `read` or mark `verified: false` |
| Tight turn / time budget (64 turns / 900s) | Use `toolkit.py read-batch` to read files in 2–3 turns; write valid checkpoint `result.json` early; audit before exit |
