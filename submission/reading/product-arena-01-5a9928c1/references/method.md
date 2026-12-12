# Method: segmentation, terminology and verification

## 1. Source extraction

| Input | Backend | Locator |
|---|---|---|
| PDF, text layer | PyMuPDF -> pypdf -> `pdftotext -layout` | page + bbox per block |
| `.txt`/`.md` | UTF-8 reader | page 1 + char span in line |
| `case.json.text` | virtual source | page 1, no bbox |

PDF blocks are ordered with the shared band/column heuristic. Short blocks in
the top 7.5% or bottom 7% of a page (headers, footers, page numbers) are
dropped. Blocks remain in reading order across pages.

## 2. Segment construction

| Block | Segment type | ID prefix | Translatable |
|---|---|---|---|
| known/numbered heading | `heading` | `h` | yes |
| caption starting `Figure/Fig./Table/Scheme N` | `caption` (one per sentence) | `c` | yes |
| body paragraph | `body` (one per sentence) | `p` | yes |
| numeric-heavy body line | `numeric_block` | `p` | yes (but usually preserved) |
| reference entry after References heading | `reference` | `r` | no |
| table header (when supplied as a segment) | `table_header` | `t` | yes |

Each segment stores:

```json
{"id": "p0003", "type": "body", "text": "...", "translatable": true,
 "page": 2, "bbox": [72, 140, 300, 180], "section": "2 Methods",
 "source": "/input/paper.pdf", "char_span": [0, 84], "sentence_index": 0,
 "protected_tokens": [...]}
```

IDs are assigned in reading order, so the same input yields the same ids. Do
not renumber after translation; the id is the join key.

## 3. Target language

1. Case keys `target_language`, `target`, `language`, `translate_to`,
   `output_language`; values `zh`/`chinese`/`中文`/`汉语` or `en`/`english`/`英文`.
2. Task regex `翻译(为|成|至)?(中文|汉语|英文|英语)` or
   `translate ... into (Chinese|English)`.
3. Default: `zh` for English source, `en` for Chinese source.

Source language: at least 20 CJK characters and CJK > 20% of letters -> `zh`,
otherwise `en`. A mixed document uses the majority signal and the uncertainty
note records it.

## 4. Glossary construction

Priority:

1. `case.json.glossary` / `terminology` — dict `{source: target}` or list of
   `{source,target,status,note}`. Status defaults to `confirmed`.
2. `translations.json.glossary` — agent-confirmed entries override/add.
3. Abbreviation pattern `Full Name (ABC)` -> entry `Full Name`, abbreviation
   stored.
4. Repeated 2–4 word phrases: frequency >= 2, 8+ characters, no stopword,
   top 45 by frequency then length. Overlaps with existing entries are skipped.

Extracted terms start `target: null`; they are questions for the translator,
not automatic translations. A term with no target is listed in `missing` but
does not fail QA (there is nothing to enforce).

Enforcement: if a source segment contains the term (word-boundary for Latin,
substring for CJK), the target must contain the chosen target (word-boundary for
Latin, substring for CJK).

## 5. Translation file

Accepted shapes:

```json
{"translations": {"p0001": "译文", "p0002": {"target": "译文"}},
 "glossary": {"widget": {"target": "部件"}},
 "ambiguous_terms": [{"term": "relaxation", "candidates": ["弛豫","松弛"], "chosen": "弛豫"}]}
```

```json
{"p0001": "译文", "p0002": "译文"}
```

```json
[{"id": "p0001", "target": "译文"}]
```

Unknown ids are kept in `unknown_translation_ids`; they are never applied to a
different segment. Missing ids remain untranslated.

## 6. QA rules in detail

### Numbers

Normalize NFKC, unify minus signs, remove thousands separators. Extract every
numeric token (decimals, exponents, `×10^n`). Compare multisets.

- missing source number -> `number_missing` (critical)
- extra target number -> `number_added` (critical)

Rationale: a changed or dropped number is a factual change, not a style choice.

### Units

A unit is recognized only when it follows a number:

```
12 mg/L, 25 °C, 30 min, 5 mM, 10 s, 50 %, 3 K
```

The matched unit (not the number) must appear verbatim in the target. `mg/L`
localized to `毫克/升` is flagged, because the task requires exact preservation.
The "follows a number" rule prevents the article "A" from being read as ampere.

### Citations and equations

- Citation markers `[12]`, `[3-5]`, `(Smith et al., 2020)` must appear verbatim.
- Inline equations of the form `x = <number>` (including arithmetic chains) must
  appear verbatim. Full display equations are preserved as source segments when
  recognized; they are not reconstructed.

### Glossary and terminology

For each glossary term with a target, every source segment containing the term
must contain the target form. The run also builds `term_usage` per term. If a
translator supplies different target forms for the same term in different
segments, `terminology_inconsistent` is raised.

### Negation

Source negation (`not, no, none, never, neither, nor, without, failed to,
did not`) requires a target negation marker (`不, 无, 未, 没有, 非, 并非, 不能,
未见, 缺乏`). Missing -> `negation_lost` (critical).

### Claim strength

English hedges and Chinese strong words are compared per segment:

- source hedge + target strong with no hedge -> `strength_upgrade` (critical);
- source strong + target hedge -> `strength_downgrade` (warning).

Word-boundary matching prevents `prove` from matching inside `improve`.

Examples:

| Source | Bad target | Why |
|---|---|---|
| `may improve` | `证明改善` | hedge removed, strong assertion added |
| `no significant difference` | `有显著差异` | negation lost |
| `was associated with` | `导致了` | association turned into causation |

The checker flags; it does not rewrite the target. A human/agent must fix it.

### Length

If the target has CJK characters and is shorter than 18% of the source
character count, `target_very_short` warns. This catches accidental omissions
that happen to preserve numbers.

## 7. Coverage and status

```
coverage = translated_translatable / translatable
```

| Condition | Status |
|---|---|
| 1.0 and no critical | `ok` |
| < 1.0 | `partial` |
| any critical | `partial` |
| no translation file | `partial` |
| no source | `empty` |

`qa_summary.by_code` gives counts per rule; `qa_violations` gives one object per
issue with `segment_id`, `code`, `severity`, `detail`.

## 8. Boundary cases

- **Cross-page paragraph:** PDF blocks are per page; a paragraph split across
  pages becomes two segments with adjacent ids and different page anchors. The
  translation should continue the sentence; both targets are retained.
- **Caption split into sentences:** each sentence gets its own id; `Figure 1.`
  alone is a prefix segment. Merge the prefix and the caption in the target if
  the target language requires it, but keep both ids.
- **Reference entries:** never translated. If a reference appears outside a
  reference section, it is treated as body; the reviewer must catch it.
- **Table rows:** numeric blocks may be translated, but QA enforces numbers and
  units; the preferred behavior is to preserve the row.
- **Source and target same language:** uncertainty note; a no-op translation is
  allowed but not presented as a translation gain.
