# Method: claim splitting, evidence binding and quality

## 1. Paragraphs and locators

| Source | Paragraph id | Locator |
|---|---|---|
| PDF | `pNNN-bNNN` | page, bbox, sentence char span |
| text/Markdown | `pNNN` | page 1, sentence char span |
| JSON with `paragraphs` | supplied or `json-pNNN` | page/bbox if supplied |

Each assertion keeps the quote, source id, page, paragraph id, bbox and char
span. A quote without a locator is rejected.

## 2. Claim splitting

Heuristic mode:

- Sentences are split into clauses at `;` and `, and|while|whereas|but`.
- A clause is a candidate if it contains a claim cue:
  increase/decrease/higher/lower/improve/reduce/promote/inhibit/associate/
  correlate/cause/lead/result/no significant/unchanged/no effect/suggest/show/
  found/observe/report/enhance/suppress/measured as/defined as.
- Minimum 20 chars; maximum 40 candidates.
- The assertion text is the clause verbatim. No summarization, no added numbers.

Agent mode: if at least one supplied assertion passes quote/paragraph
verification, heuristic candidates are not mixed in. Rejected supplied items are
listed separately.

## 3. SPO construction

Relation cues are ordered longest-first:

| Relation | Cues |
|---|---|
| increases | increase(s/d), higher, improve(s/d), promote(s/d), enhance(s/d) |
| decreases | decrease(s/d), lower(s/ed), reduce(s/d), inhibit(s/ed), suppress(es/ed) |
| associated_with | associated/correlated/related/linked with/to |
| causes | cause(s/d), leads/led to, results/resulted in |
| no_effect | no significant, not significant, no change, unchanged, no effect, comparable |
| measured_as | measured/quantified/expressed/defined as |
| part_of | part/component of, belongs to |
| reports | reports/reported, shows/showed, found, observed |

Subject = text before the relation phrase (trimmed of `we/this study/it`);
object = text after (trimmed of leading prepositions/articles). Long labels are
truncated to 8/18 words. No relation phrase -> subject `study`, predicate
`reports`, object first 120 chars.

Entity type: keyword-based `material`, `outcome`, `process`, `organism`, or
`unknown`. Normalized id: `entity:<slug>`. Relation id: `rel:<relation>`;
`relation_uri` is `null` because no external ontology is asserted.

## 4. Conditions and polarity

- Polarity `negative` if the clause has no/not/never/none/neither/nor/without/
  failed to/did not/does not; otherwise `positive`.
- Condition: first `at|under|in|for|with` phrase containing a number + `%`,
  `°C`, `mg/L`, `mM`, `min`, `h`, `s`, or `pH N`.

## 5. Evidence binding

For each assertion:

1. Paragraph id must exist.
2. Normalized quote must be a substring of the paragraph text or its raw block.
3. Quote must be non-empty.
4. Page or paragraph id must exist.

Failure -> `rejected`. An agent quote is never replaced with a nearby sentence.

## 6. Quality checks

| Code | Severity | Test |
|---|---|---|
| missing_evidence | critical | no quote |
| unknown_paragraph | critical | paragraph id absent |
| quote_not_found | critical | quote not verbatim |
| missing_subject_or_object | critical | empty label |
| subject_not_in_evidence | critical | no subject token (3+ letters) in quote |
| object_not_in_evidence | critical | no object token in quote |
| numeric_mismatch | critical | numeric multiset differs from quote |
| missing_locator | critical | no page/paragraph |
| evidence_too_long | warning | quote > 500 chars |
| overbroad_claim | warning | all/every/always/never/none/universally/completely/entirely |
| causal_overreach | warning | causal/directional predicate + may/might/could/suggest/appear/likely/possibly/associated/correlated |
| negated_causal | warning | negated sentence + causal predicate |
| missing_source_metadata | warning | no DOI and no title |
| condition_missing | warning | overbroad assertion with no condition |
| duplicate_assertion | warning | same subject/predicate/object/quote |

Status precedence:

1. any critical -> `rejected`;
2. any warning -> `needs_review`;
3. agent-supplied and no flags -> `verified`;
4. heuristic -> `needs_review`.

Confidence: 0.9 agent-supplied verified, 0.5 heuristic. It is a quality/
provenance score, not P(claim true).

## 7. JSON-LD

```json
{"@context": {"npx": "http://www.nanopub.org/nschema#",
              "rel": "https://example.org/relation/",
              "prov": "http://www.w3.org/ns/prov#",
              "dct": "http://purl.org/dc/terms/"},
 "@graph": [{"@id": "urn:nanopub:np-0001", "@type": "npx:Nanopublication",
             "assertion": {"subject": {...}, "predicate": {...}, "object": {...},
                            "polarity": "positive", "conditions": "pH 7", "text": "..."},
             "provenance": {"evidence": {...}, "source": {...},
                             "attribution": {...}, "confidence": 0.9},
             "pubinfo": {"status": "verified", "quality": []}}]}
```

`npx` is the real Nanobublication namespace. `rel:` is a local placeholder for
this Skill; no registered ontology is implied. IDs are run-local `urn:nanopub:`
values. No signing/registry call.

## 8. Status

| Condition | Status |
|---|---|
| no paragraphs | `empty` |
| paragraphs, no claims | `partial` |
| rejected assertion(s) | `partial` |
| heuristic only | `partial` |
| all supplied assertions verified | `ok` |

`ok` means evidence binding passed, not that the scientific claim is true.

## 9. Boundary cases

- **One sentence, several claims:** split at `;` / `, and`; if the split loses a
  subject, the assertion becomes `needs_review`.
- **Cross-sentence evidence:** a quote spanning two sentences is accepted only if
  it is verbatim in the paragraph raw block; otherwise rejected.
- **Figure/table caption:** treated as a paragraph; `evidence_type` is `text` in
  v1 (no figure parser).
- **No DOI/title:** warning; metadata remains null, never invented.
- **Author list in PDF metadata:** split on `;`/`,`; not verified against a
  publisher record.
- **Same SPO in two papers:** separate assertions; no cross-paper merge.
- **Negated association:** polarity negative; causal predicates get a warning.
- **Quote > 500 chars:** warning, not rejected; reviewer should minimize.
