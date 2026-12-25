# Failure Modes, Edge Cases & Recovery Matrix (v5.0)

| Condition | Required Behavior |
|---|---|
| Missing/malformed `case.json` | Report `status: "error"` with exact path and error; never fabricate records |
| Empty input corpus / zero records | Emit valid `status: "empty"` result with empty collections and clear note |
| Encrypted / corrupted PDF | Log exact `encrypted_pdf` / read error in `uncertainty`; never guess contents |
| Scanned PDF without text layer | Automatic `pdftoppm` + `tesseract` OCR fallback; flag `ocr_tesseract` caveat and verify exact numbers |
| Permission-restricted file | Detected via `os.lstat` / `os.access` and metadata flags; logged explicitly without silent skip |
| Conflicting sources / reviewer opinions | Quote BOTH sides verbatim with locators and `CF###` ID; classify direct contradiction vs heterogeneity; never silently pick one side |
| Absent evidence in snapshot | Explicit `not_in_library` / `insufficient` / `corpus_gap`; zero fabricated citations; state exact tested bounds |
| Unmatched verbatim quote in `audit` | Copy exact contiguous substring from `toolkit.py find` / `read` (no `...` ellipses inside `quote`) or mark `verified: false` |
| Budget discipline (64 turns / 900s) | Use `intake` + `summary-all` + `read-batch` in Turns 1–3; write valid `result.json` early; audit until `zero_warnings: true` |
