# Expected result — synthetic feasibility fixtures

Engineering tests only; the contracts are prospective, not real quotes, bookings
or approvals. These fixtures are synthetic and are not answers to any formal
case.

## Reproduce

Run from the package root:

```bash
python -X utf8 -B scripts/run.py --input examples/mini_case.json --out /tmp/core
python -X utf8 -B scripts/validate.py --input examples/mini_case.json --result /tmp/core/result.json --out /tmp/core

python -X utf8 -B scripts/run.py --input examples/mini_case_quantity.json --out /tmp/qty
python -X utf8 -B scripts/validate.py --input examples/mini_case_quantity.json --result /tmp/qty/result.json --out /tmp/qty

python -X utf8 -B scripts/test_rules.py
python -X utf8 -B scripts/selftest.py
```

On Windows use `%TEMP%\core` / `%TEMP%\qty` or any writable directory. Each
`validate.py` run should print `{"ok": true, "errors": [], "warnings": []}` and
exit 0.

## Fixture 1: `examples/mini_case.json`

3 plans + 6 contract rows. `output_contract` requests 5 fields; checklist 5/5 ok.

- **V1**: minimum, vehicle/randomised controls, no positive control, ethics
  pending (30 d), 30/group, 5 d, budget 3000; risk registration is name-only.
- **V2**: confirmatory, vehicle + positive + randomised/blocked, 60/group,
  7 d, budget 6000, ethics approved; 4 complete risk modes.
- **V3**: high-information, LC-MS, 120/group, 12 d, temperature 90 °C (range
  20–80), budget 8000; 4 name-only risk modes.
- Contract: plate reader available, LC-MS missing, compound X procure (14 d,
  5 vials), vehicle available (10 mL), samples 80, ethics approved.

| Plan | Score | Decision | Known cost | Start → finish | Risk complete | Critical |
|---|---:|---|---:|---|---:|---:|
| V1 | 77.5 | `conditionally_feasible` | 53.5 | 30 → 35 | 0 | 0 |
| V2 | 100.0 | `feasible`, recommended | 53.5 | 14 → 21 | 4 | 0 |
| V3 | 60.0 | `not_feasible` | 6.0 | 14 → 26 | 0 | 4 |

Other expectations:

- exactly one `recommended=true` (V2); `recommendation.provisional=false`;
- every plan has 7/7 categories; every category has a non-empty locator;
- LC-MS status `missing`, not `available`;
- V3 sample shortfall is 40 (required 120, contract 80), reported in
  `resource_status.csv`, `blockers.csv` and `gaps.csv`;
- V1 risk category `conditional` (name-only risks); V2 `pass`; V3 `conditional`;
- finish = start + duration for each plan; start = max(start_drivers);
- known cost equals the sum of known line items; V3 `within_budget` is empty
  (unknown price items);
- review states "not an approval", "not a vendor quote" and "does not authorise
  execution";
- `result.json` has 12 gaps, 7 uncertainties, 9 risk rows, 13 blockers (4
  critical); all CSV row counts match the result lists;
- validator `ok: true`.

## Fixture 2: `examples/mini_case_quantity.json`

3 plans + 4 contract rows; isolates unit conversion, throughput, sample total,
negation-aware controls/ethics, finite parameter domains, risk grading and
`output_contract` aliases (9/9 fields ok).

- **P1 (over-capacity)**: shaker 60 runs (contract 100 runs, 20/day), buffer 2 L
  (contract 500 mL), 5/group × 4 groups × 3 replicates = 60 samples (contract
  50), temperature 25 C within 20–80 C, three complete risks, no ethics trigger.
- **P2 (within-capacity)**: shaker 30 runs (needs 2 days ≤ 2), buffer 0.4 L
  (400 mL ≤ 500 mL), 5/group × 4 × 2 = 40 samples, "positive control is not
  included" (conditional), dose 10 uM in [5, 10, 20], pH 7.4 in 6.8–7.6,
  approved + no hazardous reagents, three complete risks.
- **P3 (risk-incomplete)**: same resources/samples as P2, name-only risks,
  human serum with ethics pending and 10 d lead time.

| Plan | Score | Decision | Known cost | Start → finish | Risk complete | Critical |
|---|---:|---|---:|---|---:|---:|
| P1 | 77.5 | `not_feasible` | 2020.0 | 0 → 2 | 3 | 3 |
| P2 | 92.5 | `conditionally_feasible`, recommended | 420.0 | 0 → 2 | 3 | 0 |
| P3 | 85.0 | `conditionally_feasible` | 420.0 | 10 → 12 | 0 | 0 |

Checks:

- P1 shaker `partial` with `days_needed=3` (60/20 > 2 days);
- P1 buffer `missing` with `shortfall_qty=1500` (2 L → 2000 mL vs 500 mL);
- P1 samples `missing` with `required_qty=60`, `shortfall_qty=10`;
- P1 known cost 2020.0 (shaker 2 days × 10 = 20; buffer 2000 mL × 1 = 2000);
- P2 controls `conditional` (suffix negation), risk `pass`, cost 420.0;
- P2/P3 resources available, samples 40 ≤ 50, buffer 400 mL ≤ 500 mL;
- P3 risk `conditional`; ethics `pending`; start 10 (ethics lead), finish 12;
- P1 ethics `pass` via explicit no-trigger statement;
- alias contract checklist 9/9 ok; validator `ok: true`.

## No-contract case

One plan, empty contract (covered by `selftest.py`):

- `status: partial`;
- no plan `feasible`;
- all resources `unknown`;
- uncertainty says availability is entirely unknown.

## Expected files

`review.md`, `review.json`, `feasibility_matrix.csv`, `resource_status.csv`,
`budget.csv`, `blockers.csv`, `scorecard.csv`, `risk_register.csv`, `gaps.csv`,
`uncertainty.csv`, `contract_checklist.json`, `result.json` (plus
`validation.json` after `validate.py`).
