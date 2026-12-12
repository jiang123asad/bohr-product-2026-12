---
name: source-aligned-paper-translator
description: >-
  Translate a research paper into a source-aligned bilingual output with stable
  segment ids, page/paragraph anchors, a locked glossary, and automated checks
  for numbers, units, equations, citations, negation and claim strength. Use
  when a task supplies a paper PDF/text and asks for Chinese-English (or
  English-Chinese) translation, paragraph alignment, terminology consistency,
  long-document segmentation, or a bilingual review artifact. Triggers:
  文献翻译, 双语对照, 术语一致性, 分段翻译, 译文核验, 数字单位保留,
  claim strength preservation, source-aligned translation.
---

# Source-aligned paper translator

Produces a bilingual, segment-aligned translation that can be checked line by
line. The script extracts and protects the source, enforces a glossary, and
audits the agent's translation. It does not machine-translate: without a
translation file it returns an honest worksheet with every segment marked
untranslated.

## When to use

Use when the input contains a paper PDF or text and the request is one of:

- "translate this paper into Chinese/English";
- "give me a paragraph-aligned bilingual version";
- "keep terminology consistent across title, abstract, body, captions";
- "check that numbers, units, equations and citations survived translation";
- "flag places where the translation overstates the claim".

Do not use for: machine translation without an agent/translator, interpreting
the science, or translating reference-list entries (they must stay verbatim).

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | usually | case id, `pdf`/`document`/`source` path or `text`, optional `glossary`, `target_language`, `output_contract` |
| `/input/task.md` | optional | target language and special instructions |
| `/input/*.pdf` | yes, unless text is supplied | the paper |
| `/app/work/translations.json` | for finalize | the agent's translations, keyed by segment id |

Case fields are adapted: `pdf`, `document`, `documents`, `paper`, `source`,
`sources`, `files`, `materials`, `inputs`; a string, list or `{path}` object.
If no path is declared, all PDFs under `/input` are used; if none, text files.
`text`/`source_text`/`content`/`full_text` can supply the source directly.

Target language resolution:

1. `target_language`, `target`, `language`, `translate_to`, `output_language`;
2. task text `翻译为中文` / `翻译成英文` / `translate ... into Chinese`;
3. default: Chinese for English source, English for Chinese source.

Source language is detected from the CJK character ratio (>= 20 CJK chars and
> 20% of letters).

## Outputs

| File | Purpose |
|---|---|
| `result.json` | segments with source/target/locators/QA, glossary, coverage, QA summary and violations, missing, evidence, sources, contract |
| `bilingual.md` | readable block-by-block source/target with ids and page anchors |
| `bilingual.csv` | one row per segment: id, type, page, section, source, target, status, QA count |
| `segments.json` | segment model with protected tokens and glossary |
| `translation-worksheet.md` | prepare-stage worksheet for the agent |
| `glossary.csv` | source term, target, status, origin, occurrences, segment ids |
| `qa.json` | checks, counts and every violation |
| `untranslated.md` | every translatable segment without a target |

## Workflow

```bash
SKILL_DIR=/skills/weekly-skill
```

### 1. Prepare segments and the worksheet

```bash
python "$SKILL_DIR/scripts/run.py" \
  --input /input \
  --task /input/task.md \
  --out /app/output \
  --work /app/work \
  --stage prepare
```

This writes a complete `result.json` with `status: partial` and no targets. It
also writes `translation-worksheet.md`, `segments.json` and `glossary.csv`.

### 2. Translate into `/app/work/translations.json`

Read the worksheet. For every segment id, write:

```json
{
  "target_language": "zh",
  "translations": {
    "h0002": {"target": "摘要", "status": "translated"},
    "p0003": {"target": "退火后部件的弛豫时间可能改善。", "status": "translated"},
    "p0004": {"target": "我们在 25 °C、5 mg/L 条件下测量了 12 个样品。", "status": "translated"}
  },
  "glossary": {
    "widget": {"target": "部件", "status": "confirmed"}
  },
  "ambiguous_terms": [
    {"term": "relaxation", "candidates": ["弛豫", "松弛"], "chosen": "弛豫", "reason": "physical relaxation"}
  ]
}
```

A flat `{id: "target"}` mapping and a list `[{id, target}]` are also accepted.

Translation rules:

1. Keep every number, unit, equation and citation marker exactly as printed
   (`12.4`, `mg/L`, `p = 0.03`, `[12]`, `(Smith et al., 2020)`).
2. Do not translate reference-list entries; their segments are marked
   `translatable: false` and preserved.
3. Use the glossary target for every occurrence. If a term is genuinely
   ambiguous, list it in `ambiguous_terms` and use one consistent choice.
4. Preserve negation and hedging. `may` is not `证明`; `no significant
   difference` must keep the negation.
5. Do not add claims, numbers, units or citations that are not in the source.
6. If a segment cannot be translated (garbled source, unknown language), set
   `status: "untranslated"` and give a reason instead of guessing.

### 3. Finalize and audit

```bash
python "$SKILL_DIR/scripts/run.py" \
  --input /input \
  --task /input/task.md \
  --out /app/output \
  --work /app/work \
  --stage finalize
```

This merges the targets, runs the QA, writes `bilingual.md/csv`, `qa.json`,
`glossary.csv`, `untranslated.md` and rewrites `result.json`.

### 4. Validate

```bash
python "$SKILL_DIR/scripts/validate.py" \
  --input /input \
  --result /app/output/result.json \
  --report /app/output/validation.json
```

Exit 0 = no structural errors. Warnings about dropped numbers/citations are
review prompts; the run's `qa.json` lists them as critical or warning.

### 5. Self-test

```bash
python "$SKILL_DIR/scripts/selftest.py"
```

Synthetic English source with numbers, units, citations, an equation, a hedge
and references; expects `SELF-TEST PASS`.

## Method and rubric

### Segmentation

- PDF text is read page by page with PyMuPDF/pypdf/pdftotext, ordered by the
  shared column/band heuristic, and short repeated header/footer blocks are
  dropped.
- Headings: known section names, or `1 Introduction`-style numbered headings
  (<= 120 chars, <= 4 digits).
- Captions: blocks starting with `Figure|Fig.|Table|Scheme` + number are split
  into sentences and tagged `caption`.
- Body paragraphs are split into sentences with offsets. Segment ids are
  sequential (`h0002`, `p0003`, `c0015`, `r0018`) and stable for the same input.
- References: after a `References`/`Bibliography`/`参考文献` heading, blocks are
  tagged `reference`, `translatable: false`, and preserved verbatim.
- Every segment stores `page`, `bbox` (if available), `section`, `source` and
  `char_span`.

### Glossary

Sources, in priority order:

1. `case.json.glossary` / `terminology` (dict or list);
2. `translations.json.glossary` (agent-confirmed);
3. abbreviations `Full Name (ABC)` in the source;
4. repeated 2–4 word noun phrases (frequency >= 2, stopword-filtered, top 45).

Extracted candidates start with `target: null`, `status: needs_translation`.
They are prompts, not translations. A glossary target is enforced: if the
source segment contains the term, the target must contain the chosen target.

### QA checks

| Check | Rule | Severity |
|---|---|---|
| coverage | every translatable segment has a non-empty target | critical |
| number | multiset of numeric tokens identical (commas/full-width normalized) | critical |
| unit | every unit attached to a number appears verbatim in the target | critical |
| citation | every `[n]` / `(Author, year)` appears verbatim | critical |
| equation | every `x = <number>` expression appears verbatim | critical |
| glossary | term present in source implies its target present in target | warning |
| negation | source negation implies a target negation marker | critical |
| strength | source hedge + target strong assertion without hedge | critical |
| strength | source strong claim weakened | warning |
| terminology | one glossary target per term across all segments | critical |
| length | target shorter than 18% of source length | warning |

Number normalization: NFKC, `−` -> `-`, thousands separators removed. Years and
numbers inside citations are still counted; a translation must keep them.

Unit detection is deliberately conservative: a unit must follow a number
(`12 mg/L`, `25 °C`), so the article "A" is not mistaken for ampere.

Claim strength uses a bilingual lexicon:

- English hedges: may, might, could, suggest(s), appear(s), likely, possibly,
  potential(ly), associated with, correlated, trend toward, not necessarily,
  remains unclear, further studies, we speculate, consistent with.
- Chinese hedges: 可能, 或许, 也许, 提示, 疑似, 倾向于, 相关, 尚不清楚, 尚不明确,
  有待, 推测, 未必, 不一定, 未见显著, 无显著.
- English strong: demonstrate(s), prove(s), establish(es), confirm(s), cause(d),
  leads to, led to, shows that, significant increase/decrease, must, always,
  never.
- Chinese strong: 证明, 证实, 确立, 确认, 导致, 引起, 显著增加, 显著降低,
  显著升高, 必须, 总是, 从不, 毫无疑问.

The check flags; it does not rewrite. A flagged segment stays in the output with
its QA record so a human can fix it.

### Coverage and status

`coverage = translated_translatable / translatable`.

| Condition | Status |
|---|---|
| coverage 1.0 and no critical QA | `ok` |
| any untranslated segment | `partial` |
| any critical QA (number/unit/citation/equation/negation/strength) | `partial` |
| no translation file | `partial` (worksheet only) |
| no source | `empty` |
| unreadable source/backend | `error`/`partial` |

Warnings alone do not block `ok`.

### Contract handling

`output_contract` is preserved verbatim. Recognized keys map to `segments`,
`glossary`, `untranslated`, `qa_summary`, `source_language`, `target_language`,
`coverage`. Unknown keys become `null` and are listed in
`contract_compliance.unmapped`.

## Failure handling

| Situation | Action |
|---|---|
| No source | `empty`, no fabricated segments |
| Encrypted/scanned PDF with no text | `partial`/`error`; no invented source text |
| No translations file | `partial`; worksheet + all segments marked untranslated |
| Translation file malformed | treated as absent; `partial`; reason recorded |
| Unknown segment ids in translation file | listed in `unknown_translation_ids`; ignored |
| Missing target for one segment | critical `untranslated`; `untranslated.md` lists it |
| Number/unit/citation dropped | critical QA; status partial; never silently "fix" the target |
| Glossary term missing | warning; target remains as written |
| Conflicting glossary targets | term entry keeps the last confirmed value; `terminology_inconsistent` if usage differs |
| Source and target language identical | uncertainty note; translation may be a no-op |
| Contract unknown keys | `null` + `unmapped` |

## Limits

- No machine translation. The agent must supply the target text.
- QA is lexical/rule-based: it cannot judge fluency, style, or whether a
  correct paraphrase preserved every nuance.
- Number matching can over-flag if a translator legitimately spells out a number
  in words; the preferred behavior is to keep the numeral.
- Unit matching is strict: localizing `mg/L` to `毫克/升` is flagged even if
  scientifically equivalent, because the task requires exact preservation.
- Citation matching expects the printed marker; converting `[12]` to superscript
  or author-year is flagged.
- Claim-strength lexicons are finite; subtle hedges outside the list are missed.
- Glossary candidates are heuristic and may include multiword phrases that are
  not true terms.
- References, equations and numeric table cells are intentionally not
  translated; they are preserved as source.

## Minimal example (synthetic, not a formal case result)

`examples/mini_case.json` is labelled **SYNTHETIC EXAMPLE — NOT A FORMAL CASE
ANSWER**. It contains a two-sentence abstract with `12 samples`, `25 °C`,
`5 mg/L`, `[3]` and `p = 0.03`, a glossary (`widget` → `部件`), and a reference
entry. Run prepare, write the translations, run finalize:

```bash
python "$SKILL_DIR/scripts/run.py" --input "$SKILL_DIR/examples/mini_case.json" \
  --out /tmp/mini_tr --work /tmp/mini_tr_work --stage prepare
# edit /tmp/mini_tr_work/translations.json (see examples/expected.md)
python "$SKILL_DIR/scripts/run.py" --input "$SKILL_DIR/examples/mini_case.json" \
  --out /tmp/mini_tr --work /tmp/mini_tr_work --stage finalize
```

Expected after a correct translation: 4 segments, coverage 1.0, `status: ok`,
no critical QA; the reference segment stays source-only. See
`examples/expected.md`.

## Files

```
SKILL.md
scripts/run.py                 segmentation, glossary, QA, artifacts
scripts/validate.py            independent coverage/anchor/number/citation checks
scripts/selftest.py            synthetic prepare/bad/fixed/empty test
scripts/reading_common.py      shared IO/PDF/validation helpers
references/method.md           segmentation, glossary and QA rules
references/output-contract.md  field-by-field schema
references/failure-modes.md    missing translation/garbled source handling
examples/mini_case.json        synthetic input
examples/expected.md           expected synthetic output, clearly marked
```

Version 1.0.0. Python 3.10+. Optional: PyMuPDF, pypdf or Poppler `pdftotext`
for PDFs. Standard library handles text input and all QA.
