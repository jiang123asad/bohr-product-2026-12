# Method — deep research evidence synthesis

## 1. Paper model

| Field | Aliases | Use |
|---|---|---|
| `paper_id` | id, study_id, doi | evidence key |
| `title` | paper_title, name | claim subject |
| `year` | publication_year | recency / design ordering |
| `doi` | DOI | provenance check |
| `design` | study_design, type | confidence weight |
| `text` | abstract, summary, content | quote verification |
| `path` | file, full_text, source_path | read actual file |
| `findings[]` | — | explicit quoted findings |

A paper with `findings` does not also get abstract extraction; the supplied
findings are authoritative (and may be rejected if their quote is not verbatim).

## 2. Sub-question decomposition

If `case.sub_questions` exists:

- string item → `SQ{n}`, question = string;
- object → preserve `sub_question_id`/`id`, `question`/`text`, `depends_on`;
- empty questions are dropped.

Otherwise five template questions:

| ID | Template |
|---|---|
| SQ1 | What is the reported effect or answer for: `<question>`? |
| SQ2 | Which populations, systems or contexts are covered? |
| SQ3 | Which methods and study designs support the answer? |
| SQ4 | Do the findings agree, or are there contradictory results? |
| SQ5 | What remains unresolved about: `<question>`? |

`decomposition.json.source` records `case` or `template`.

## 3. Evidence verification

For each finding:

1. Normalise the quote (whitespace only).
2. If a locator is supplied, look it up; otherwise search blocks for the quote.
3. If not found verbatim, mark `verified: false`, record `reason`, and exclude
   from claims. The item remains in `evidence.csv` for audit.
4. If found, store the real locator, `quote_sha`-equivalent via the quote itself,
   direction and mapping.

Abstract fallback uses sentences with result cues; it caps at one extracted
sentence per paper so a paper cannot dominate the evidence table.

## 4. Direction classification

Order matters:

1. null cue → `no_effect` (`no significant`, `no effect`, `no change`, `did not`,
   `无显著`, `没有显著`, `无变化`);
2. mixed cue → `mixed` (`mixed`, `inconsistent`, `varies`, `heterogen`, `不一致`);
3. positive only → `increase`;
4. negative only → `decrease`;
5. both positive and negative → `mixed`;
6. otherwise `unclear`.

An explicit `direction` wins over the classifier. The direction is a property of
the quoted sentence, not of the whole paper.

## 5. Mapping to sub-questions

- Explicit id that exists → `mapping: explicit`.
- Otherwise, for each sub-question compute
  `coverage = |terms(SQ) ∩ terms(quote + title)| / |terms(SQ)|`.
- Best coverage >= 0.16 → assign, `mapping: lexical:<score>`.
- Otherwise `unmapped`.

The 0.16 threshold is deliberately low because sub-question wording is broad; the
resulting mapping is visible in `evidence.csv` and can be corrected by supplying
`sub_question_id` in the input findings.

## 6. Claims

### Finding

One claim per paper among the strongest three evidence items for a sub-question.
Ordering: design weight (meta-analysis/systematic review/RCT 0.9, cohort/field
0.75, experiment 0.7, review 0.6, incubation 0.55, in vitro 0.45, model 0.4,
unknown 0.5), then year descending, then evidence id.

### Inference

One per sub-question. It counts the directions of all mapped verified evidence
and states whether the snapshot is consistent. It never says "the literature
shows"; it says "across N papers in this snapshot". This is the explicit
boundary between finding and inference.

### Gap

One per sub-question with zero verified evidence. Text always includes "the
supplied snapshot contains no verified evidence" and "this is a corpus gap, not
proof that no research exists".

### Contradiction

One per detected pair, with both evidence ids and paper ids.

## 7. Confidence formula

| Type | Formula | Cap |
|---|---|---|
| finding | `0.35 + 0.10 × min(n_SQ,4) + 0.10 if design ∈ {SR, MA, RCT}` | 0.90 |
| inference | `0.30 + 0.06 × min(n,6) + 0.10 if all directions equal` | 0.85 |
| gap | 0.20 | 0.20 |
| contradiction | 0.85 | 0.85 |

`n_SQ` is the number of verified evidence items mapped to the claim's
sub-question; `n` is the number cited by the inference. Every claim carries a
`confidence_basis` list naming these inputs. Confidence is not a probability of
truth and does not generalise beyond the snapshot.

## 8. Contradiction rule

Requirements:

1. different papers;
2. same sub-question;
3. if both declare an `outcome`, the normalised outcomes are equal;
4. direction pair is one of `{increase, decrease}`, `{increase, no_effect}`,
   `{decrease, no_effect}`.

The pair is reported with term Jaccard overlap. No recency, venue, sample-size or
citation tie-break is applied. A different outcome (e.g. SOC vs DOC leaching) is
not a contradiction.

## 9. Determinism

Papers follow input order; evidence follows paper order and finding order; claim
ids are assigned deterministically; coverage, contradictions and confidence are
deterministic. Only `change_records[].at` varies. The self-test runs twice and
compares claim signatures.
