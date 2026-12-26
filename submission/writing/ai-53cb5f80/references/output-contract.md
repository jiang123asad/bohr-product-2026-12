# Output Contract (`ai-53cb5f80` v2.0)

## Unified Outer Fields (`/app/output/result.json`)

- `case_id`: Fixed case identifier (`C01`, `C02`, `C03`, `P01`, or input `case_id`).
- `result`: Structured main deliverable containing `genre`, `candidate_source`, `strict_binary_only: true`, `no_manuscript_rewrite: true`, `no_candidate_expansion: true`, `counts`, and per-candidate `candidates` judgments.
- `evidence`: Per-candidate traceable locators (`locator`, `section`, `candidate_quote`, `context_quote`, `basis`).
- `status`: `ok`, `partial`, `empty`, or `error`.
- `uncertainties`: Array of explicit boundaries, lock overrides, or missing-context notes.
- Additional compatibility & audit fields: `decisions`, `decision_table`, `candidates`, `counts`, `scope`, `sources`, `artifacts`, `reproducibility_record`, `output_contract` (verbatim), `contract_compliance` (zero unmapped null keys).

## Per-Candidate Decision Schema

Each assigned candidate produces **exactly one** decision object:

- `candidate_id` / `id`: Exact input candidate ID.
- `verdict` / `judgment`: `"应修改"` or `"应保留"`.
- `binary_verdict`: `"revise"` or `"keep"`.
- `observed_features` / `observed_feature`: Plain-language description of surface patterns.
- `context_function`: Functional role in the local paragraph and manuscript genre.
- `locator` / `paragraph_id` / `section`: Exact source location.
- `evidence` / `traceable_evidence`: Verbatim quote and contextual evidence from the manuscript.
- `protected_elements`: Definitions, conditions, method steps, negations, data, or boundaries that must not be lost.
- `handling_direction`: Actionable editorial guidance without rewriting manuscript prose.
