---
name: versioned-kb-qa-engine
description: Build a 6-dimension audited research knowledge base (file types, metadata, directory hierarchy, byte/content duplicates, version lineage & administrative notes, POSIX permissions & provenance), generate a paragraph-and-line indexed search store plus a standalone runnable search_kb.py CLI, answer multi-file research questions with sentence-level verbatim quotes and exact file/version/page/section/paragraph/line back-links, enforce strict version routing (canonical latest vs explicit historical version), surface conflicts transparently without silent adjudication, and abstain honestly with not_in_library when evidence is absent or access-restricted. Triggers include 科研知识库问答, 带来源引用的问答, 证据回链, 段落定位, 版本引用, 不确定性提示, not_in_library, versioned KB QA, source-linked QA, grounded QA, citation locator.
---

# Versioned & Paragraph-Cited Research Knowledge Base QA Engine

An agent-assisted, forensic-grounded QA Skill over finite multi-document research libraries. It combines **one-shot forensic intake across all 6 library governance dimensions**, a **standalone runnable `search_kb.py` CLI** (delivered directly in `/app/output/search_kb.py` alongside `kb_index.json`), **DeepSeek semantic reading & synthesis strictly anchored to verbatim passage quotes**, **explicit version & conflict governance**, and **independent verbatim-quote auditing**.

## Core Execution Workflow (Follow in Exact Order)

```bash
SKILL_DIR=/skills/weekly-skill
```

### Step 1: One-Shot Forensic Intake & Paragraph/Version Index Build

```bash
python3 "$SKILL_DIR/scripts/intake.py" \
  --input /input --work /app/work --out /app/output \
  --challenge-id challenge-80dd5ddc intake

python3 "$SKILL_DIR/scripts/run.py" \
  --input /input --work /app/work --out /app/output --stage index
```

This single sequence:
1. Scans EVERY file under `/input/` (PDF via PyMuPDF/pdftotext/pypdf + OCR fallback, DOCX/XLSX, MD/TXT/CSV/JSON), hashing SHA-256, checking POSIX permissions/readability, detecting byte-duplicates, and extracting `[P###:L####]` numbered text.
2. Parses `case.json` + `task.md` + `output_contract` and writes `/app/work/briefing.md`.
3. Segments every readable document into **page / section / paragraph / sentence blocks**, detects version chains (`v1`/`v2`/superseded notes), writes `/app/output/kb_index.json` and `/app/output/manifest_6dim.json`, and installs the standalone runnable **`/app/output/search_kb.py`** CLI!

### Step 2: Inspect the Briefing, Questions & Retrieve Evidence via `search_kb.py`

Read `/app/work/briefing.md` and `/input/case.json` (and `/input/task.md` if present). For small libraries (<= 15 files), inspect all text directly in one turn:
```bash
python3 "$SKILL_DIR/scripts/intake.py" --work /app/work dump --max-chars 5000
```
And run targeted version-aware queries using the generated CLI:
```bash
python3 /app/output/search_kb.py --index /app/output/kb_index.json --query "<question terms>" --top-k 8
python3 /app/output/search_kb.py --index /app/output/kb_index.json --query "<v1 question>" --version v1 --include-superseded
```

### Step 3: Write Verbatim-Anchored Semantic Answers (`/app/work/qa_plan.json`)

Write `/app/work/qa_plan.json` with a complete, auditable entry for EVERY question in the case:

```json
{
  "case_id": "<exact case_id from /input/case.json>",
  "version_overrides": [
    {"file_id": "F002", "work_id": "protocol", "version": "v1", "status": "superseded", "superseded_by": "F003", "basis": "Admin version note states v2 replaces v1"}
  ],
  "answers": [
    {
      "question_id": "Q1",
      "question": "<exact question text>",
      "answer_status": "answered_verified | partial_or_restricted | conflicting_evidence | not_in_library",
      "answer_summary": "<concise synthesized answer strictly supported by cited sentences>",
      "version_scope": "latest_canonical | explicit_historical(v1) | multi_version_comparison",
      "version_note": "<explicit note if a superseded version was excluded or explicitly queried>",
      "citations": [
        {
          "evidence_id": "Q1-E1",
          "file_id": "F003",
          "rel_path": "docs/protocol_v2.md",
          "version": "v2",
          "page": 1,
          "section": "Methods",
          "paragraph": 2,
          "line_start": 14,
          "line_end": 16,
          "locator": "F003#v2/p1/§Methods/¶2/L14-L16",
          "quote": "<EXACT verbatim substring from text_cache>",
          "support_role": "direct_support | conflicting_side_a | conflicting_side_b | access_note"
        }
      ],
      "conflicts": [
        {
          "conflict_id": "CF001",
          "description": "<exact numerical or polarity disagreement between two sources>",
          "evidence_ids": ["Q1-E1", "Q1-E2"],
          "resolution": "unresolved_reported_both_sides"
        }
      ],
      "missing_or_restricted": "<what evidence is missing or permission-blocked; required when not_in_library or partial_or_restricted>",
      "confidence": 0.88,
      "confidence_basis": ["Exact match in canonical v2 protocol with verified verbatim quote"]
    }
  ],
  "contract_overrides": {
    "<any extra top-level key required by output_contract>": "<exact typed value>"
  },
  "uncertainty": []
}
```

**Mandatory QA & Evidence Rules:**
1. **Zero Hallucination / Strict Abstention**: If the knowledge base truly lacks evidence to answer a question, set `answer_status: "not_in_library"`, `citations: []`, `confidence: 0.0`, and explicitly list what concepts/data are absent and which files/versions were checked. NEVER invent plausible facts from general knowledge!
2. **Every Claim Anchored Verbatim**: Every factual assertion in `answer_summary` MUST map to a `citations[]` item whose `quote` appears **verbatim** in `/app/work/text_cache/<file_id>.txt` with accurate `file_id`, `version`, `page`, `section`, `paragraph`, and `line_start..line_end`.
3. **Version Discipline**: Default to the latest canonical version (explicitly noting excluded superseded versions in `version_note`). Only cite a superseded version when the question explicitly asks for that historical version or a version comparison, and clearly label it as superseded.
4. **Conflict Transparency**: When two credible sources disagree (e.g., incompatible numbers or opposite findings), set `answer_status: "conflicting_evidence"`, quote BOTH sides verbatim with locators, record a `CF###` conflict entry, and NEVER silently pick one side.
5. **Permission & Unreadable Source Disclosure**: If a relevant file is permission-restricted, encrypted, or has no text layer, set `answer_status: "partial_or_restricted"` (or `not_in_library`), explain the exact access failure, and never pretend the file was read.
6. **100% `output_contract` Compliance**: Populate every key declared in `/input/case.json`'s `output_contract` via `contract_overrides` or standard fields.

### Step 4: Finalize Deliverables & Independent Audit

```bash
python3 "$SKILL_DIR/scripts/run.py" \
  --input /input --work /app/work --out /app/output \
  --stage finalize --qa-plan /app/work/qa_plan.json

python3 "$SKILL_DIR/scripts/validate.py" \
  --input /input --work /app/work --out /app/output
```

Outputs under `/app/output/`:
- `result.json` (all `output_contract` keys + `answers`, `manifest_6dim`, `version_groups`, `conflicts`, `counts`, `uncertainty`, `sources`)
- `manifest_6dim.json` & `manifest_6dim.csv` (all 6 required governance dimensions)
- `kb_index.json` & standalone runnable **`search_kb.py`** CLI
- `answers.md` (readable Q&A with inline `[locator]` citations, conflict callouts, and uncertainty tiers)
- `evidence.csv` (flat auditable citation table)
- `operations.jsonl` & `audit_report.json`

Fix any errors or quote mismatches flagged by `validate.py` and re-run until `ok: true` with 0 errors.

## Self-Test (Synthetic Fixtures Only)

```bash
python3 -B "$SKILL_DIR/scripts/selftest.py"
```
