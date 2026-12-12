---
name: literature-quality-appraisal
description: Evidence-anchored appraisal of research studies with design-specific risk-of-bias domains, reporting completeness, directness, precision and applicability, keeping not_reported separate from high risk and never inventing a quality score or impact factor.
---

# Literature quality appraisal

## When to use

Use this Skill when the task supplies one or more research studies (full text,
sectioned text, or abstract) and asks for a structured quality appraisal,
risk-of-bias assessment, critical appraisal, or evidence-confidence judgment.
Typical inputs are a review's included studies, a set of candidate papers, or a
single manuscript. The output is an appraisal per study, not a literature
summary and not a clinical recommendation.

Do not use it to rank journals, compute impact factors, or produce a single
opaque "quality score". The package deliberately refuses to invent either.

## Inputs

| Input | Required | Notes |
|---|---|---|
| `/input/case.json` | yes | Case object with `studies`/`documents`/`papers`/`records`; each record needs `title` and text (`full_text`, `sections`, or `abstract`) |
| `/input/task.md` | no | Human brief; missing file is treated as empty, never invented |
| `output_contract` | no | Echoed verbatim; keys are mapped by name/alias |
| `pico` | no | `{population, intervention, comparator, outcome, setting}` for facet-level directness |
| `research_question` | no | Used when PICO is absent |
| `--judgments PATH` | no | JSON with agent overrides; every non-`not_reported` override needs a verbatim quote |

Study text may be a plain string, a `sections` object keyed by heading, a list of
`{heading, text}`, a `.txt`/`.md` path, or a `.pdf` path. PDF text extraction is
optional and requires `pypdf`; without it the study is marked abstract-only or
unreadable, with a warning. No text is fabricated.

## Outputs

| File | Content |
|---|---|
| `result.json` | Per-study design, domain judgments, evidence quotes, reporting, directness, precision, applicability, overall confidence, counts, contract echo |
| `appraisal.csv` | Long table: study, item type, item, judgment/status, section, quote |
| `appraisal.md` | Human-readable per-study tables and limits |
| `validation.json` | Optional validator report (`--report`) |

`result.json` always contains `case_id`, `status`, `output_contract`, `studies`,
`counts`, `not_reported`, `high_risk`, `evidence`, `uncertainty`, `missing`,
`sources`, `artifacts`, `change_records`, `validation`.

## Workflow

```bash
# Installed path: /skills/weekly-skill
# The commands below use the installed path directly.
python "/skills/weekly-skill/scripts/run.py" \
  --input /input/case.json --task /input/task.md --out /app/output
python "/skills/weekly-skill/scripts/validate.py" \
  --input /input/case.json --result /app/output/result.json \
  --report /app/output/validation.json
```

1. **Read the case and task.** If `case.json` is missing, write a complete
   `status=error` result with the path in `missing`; do not invent studies.
2. **Extract text.** Prefer `full_text`, then `sections`, then `abstract`, then
   a readable `.txt`/`.md`/`.pdf` path. Record `text_source` and
   `full_text_available`. Only an abstract caps appraisal confidence at low.
3. **Detect the design.** Use an explicit `study_type`/`design` field first,
   then title/abstract cues (RCT, cohort, case-control, cross-sectional,
   diagnostic, systematic review, preclinical animal, in vitro, qualitative,
   modelling, case report, protocol). Record the label, source and confidence.
4. **Appraise design-specific domains.** Each domain gets exactly one judgment:
   - `low` — explicit methodological detail supports low risk;
   - `some_concerns` — partial or conflicting detail;
   - `high` — explicit negative evidence in the text;
   - `not_reported` — the text does not report the domain;
   - `not_applicable` — the design does not require it.
   Every `low`, `some_concerns` and `high` judgment carries a verbatim quote,
   section and character offset. `not_reported` carries no quote and is never
   converted into `high`.
5. **Score reporting descriptively.** Checklist items (objective, design,
   setting, participants, eligibility, intervention, comparator, outcomes,
   sample size, statistics, effect estimates, adverse events, limitations,
   funding/COI, registration, data availability, plus design-specific items)
   are `reported` or `not_reported`. `reporting_completeness` is a coverage
   ratio, not a quality score.
6. **Judge directness.** With PICO, compare each facet's terms against the
   text: `match`/`partial`/`mismatch`/`unknown`. Without PICO, compare question
   terms and say so. Directness is `direct`/`partial`/`indirect`/`unknown`.
7. **Extract precision.** Report sample size, effect estimate, 95% CI and
   p-value only if they occur verbatim. Judge `adequate`/`limited`/
   `very_limited`/`not_reported`. Do not compute power, convert p-values, or
   infer a confidence interval.
8. **Judge applicability.** Map directness and setting to
   `high`/`moderate`/`low`/`unknown`, with a rationale.
9. **Derive overall confidence.** Apply the published rule in
   `references/method.md`; output the rule trace in `confidence_rationale`.
   `overall_confidence` means confidence in this appraisal given the available
   text, not a GRADE certainty rating.
10. **Keep the two lists disjoint.** `not_reported` contains unassessed items;
    `high_risk` contains only domains with explicit negative evidence. A domain
    cannot appear in both.
11. **Optionally apply agent judgments.** Write a JSON file:
    ```json
    {"studies": {"s1": {"domains": {
      "randomization_process": {
        "judgment": "low",
        "quote": "randomly assigned using a computer-generated sequence",
        "section": "Methods",
        "rationale": "explicit sequence generation"
      }}}}}
    ```
    Rerun with `--judgments`. Quotes are verified verbatim; invalid or missing
    quotes are rejected with a warning and the heuristic judgment is kept.
12. **Validate.** `validate.py` re-reads every study's text, verifies quotes,
    checks low/high evidence, list disjointness, counts, reporting arithmetic,
    contract and hashes. Exit 1 means a structural error.

## Task rubric

| Dimension | What is checked |
|---|---|
| Design identification | Correct label and evidence, or explicit `unknown` with confidence 0 |
| Risk-of-bias domains | Design-appropriate domains; explicit rule per judgment |
| `not_reported` vs `high` | Absence never treated as high risk; both lists disjoint |
| Evidence anchors | Verbatim quote + section + offset for every non-NR judgment |
| Reporting | Checklist status per item; descriptive completeness only |
| Directness | PICO facet status or documented question-term fallback |
| Precision | Only reported sample size/effect/CI/p; no power calculation |
| Applicability | Rationale tied to directness and setting |
| Overall confidence | Deterministic rule trace from domains/directness/precision/reporting |
| Honesty | No numeric quality score, no impact factor, no invented study data |
| Contract | `output_contract` echoed verbatim; unknown keys null + listed |

## Failure handling

| Situation | Behaviour |
|---|---|
| Missing `case.json` | `status=error`, path in `missing`, complete result |
| No studies | `status=empty`, counts zero, no appraisal claims |
| Abstract only | `full_text_available=false`, confidence capped at low, warning |
| Unreadable PDF | Warning; abstract used if present; otherwise no text and domains NR |
| Unknown design | `design=unknown`; generic rubric; `overall_confidence=low` |
| No PICO | `pico_available=false`; question-term directness; uncertainty states it |
| Domain not mentioned | `not_reported`, not `high` |
| Conflicting positive and negative evidence | `some_concerns`, both quotes retained |
| Agent quote not found | Override rejected, warning, heuristic kept |
| Invalid judgment value | Rejected, warning |
| `output_contract` absent | `null`; `contract_compliance.present=false` |
| Output directory missing | Created |
| Validator failure | Do not hand-edit `result.json`; fix the rule or input and rerun |

## Limits

- The heuristic reads explicit cues; it cannot understand implicit methods or
  resolve contradictions that require domain expertise.
- `not_reported` is not proof of low risk; it is an evidence gap.
- The appraisal is only as good as the supplied text. An abstract cannot
  support a full risk-of-bias assessment.
- PICO term matching is lexical; synonyms and translations may be missed.
- The package does not perform GRADE, meta-analysis, or clinical
  recommendations.
- No journal impact factor, citation count, or composite quality score is
  computed or inferred.
- No network access, no credentials, no live database.

## Synthetic example

`examples/mini_case.json` contains four invented studies: a well-reported RCT,
a cohort with explicit 30% missing data and no pre-registration, an
abstract-only RCT, and a systematic review. `examples/mini_judgments.json`
exercises the optional agent override. `examples/expected.md` lists the exact
expected labels. Run:

```bash
python /skills/weekly-skill/scripts/run.py --input examples/mini_case.json --task examples/none.md --out /tmp/quality_mini
python /skills/weekly-skill/scripts/validate.py --input examples/mini_case.json --result /tmp/quality_mini/result.json
python /skills/weekly-skill/scripts/selftest.py
```

All example content is marked **SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER**.
