# Failure Modes, Edge Cases & Recovery Matrix (v5.0)

| Condition | Required Behavior |
|---|---|
| Missing/malformed `case.json` | Report `status: "error"` with exact path and error; never fabricate records |
| Empty input corpus / zero annotations | Emit valid `status: "empty"` result with empty collections and explicit `no_match` |
| Encrypted / corrupted PDF | Log exact `encrypted_pdf` / read error in `uncertainty`; never guess contents |
| Scanned PDF without text layer | Automatic `pdftoppm` + `tesseract` OCR fallback; flag `ocr_tesseract` caveat and verify numbers |
| Permission-restricted file | Detected via `os.lstat` / `os.access` and metadata flags; logged explicitly without silent skip |
| Page/quote drift (`page_quote_mismatch`) | Preserve original supplied page; report matched source page separately for review |
| Conflicting sources / labels | Quote BOTH sides verbatim with locators and `CF###` ID; never silently pick one side |
| Unmatched verbatim quote in `audit` | Replace with exact verbatim substring from `toolkit.py find` / `read` or mark `verified: false` |
