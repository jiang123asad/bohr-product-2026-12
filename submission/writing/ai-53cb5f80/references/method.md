# Method and Contextual Rubric (`ai-53cb5f80` v2.0)

## Core Principle

A script flag or surface pattern (`首先/其次/最后`, `并非…而是…`, `not X but Y`, sentence-initial transition, coordinated triad) is **never** automatically an editing error. Every candidate is judged **in context** with a **strict binary verdict** (`应修改` / `revise` vs `应保留` / `keep`).

## Anchor Discovery Priority (1-to-1 Coverage, Zero Expansion)

1. Explicit script candidate list in `case.json` / `input.json` / companion JSON or CSV (`candidates`, `script_candidates`, `candidate_list`), preserving exact candidate IDs (`C01-1..C01-8`, `C02-1..C02-8`, `C03-1..C03-12`, `P01-*`) and aligning each span to its Word `.docx` paragraph & highlight anchor.
2. Word `.docx` XML highlight/bookmark/comment anchors (`<w:highlight w:val="yellow"/>`, yellow `<w:shd>`, `<w:bookmarkStart>`, `<w:commentRangeStart>`) parsed from `word/document.xml` and `word/comments.xml` with contiguous run coalescing and section-heading tracking.
3. Inline bracketed candidate IDs (`[C01-1]`, `【C01-1】`).
4. Fallback surface detection only when neither an explicit list nor document anchors exist.

## Protected Functions (`应保留` / `keep` — Severe-Injury Prevention)

- `formal_definition` (`P1`): Formal definitions and concept scope boundaries.
- `method_order` (`P2`): Ordered experimental, sampling, or statistical steps.
- `condition_scope` (`P3`): Clinical eligibility, environmental range, subgroup or applicability prerequisites.
- `evidence_limitation` (`P4`): Observational/cross-sectional limits, sample constraints, negative results, genuine epistemic uncertainty.
- `conclusion_boundary` / `measurement_cross_validation` (`P5`): Bounding claims to tested conditions; multi-indicator cross-validation (`测量互证`).
- `locked_or_quoted` (`P6`): Author-locked spans and verbatim quotations.
- `negation_scope` (`P7`): Contrastive negations distinguishing tested claims from rejected alternatives.
- `ethical_or_proposition_boundary` (`P8`): Core research propositions, IRB/informed-consent/anonymization boundaries.
- `logical_contrast_or_inference` (`P9`): Transitions marking real inter-sentence contrast or causal inference.

## Genuine Editing Problems (`应修改` / `revise`)

- `over_extrapolated_prescription` (`M1`): Mandatory policy/management prescriptions or universal causal assertions extrapolated from observational/local findings, or unsupported promotional inflation.
- `empty_packaging` (`M2`): Content-free meta-discourse openings/closings (`值得注意的是，`, `众所周知，`).
- `mechanical_enumeration` (`M3`): Abstract buzzword triads with no corresponding measured dimensions.
- `redundant_double_hedging` (`M4`): Stacked modals on a single predicate (`may potentially`) or paragraph-level dash clutter.

For every `应修改` row, `handling_direction` states **(1) what redundant or over-extrapolated element to trim/calibrate** and **(2) what core proposition, condition, number, or boundary must remain intact (`不可丢失信息`)** — never rewriting the sentence.
