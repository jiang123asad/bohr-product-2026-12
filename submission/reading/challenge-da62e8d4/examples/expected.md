# Expected output for the synthetic numerical example

**SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER.**

`mini_case.json` declares `y_final = 0.348678` with absolute tolerance `0.01`.
Two synthetic Euler candidates solve `dy/dt = -y`, `y(0)=1`:

- A: `dt=0.1`, 10 steps -> `0.348678`;
- B: `dt=0.2`, 5 steps -> `0.32768`.

Actual local output:

| Field | Value |
|---|---|
| `status` | `partial` |
| candidates | 2, both `ran` |
| A comparison | `pass`, observed `0.348678`, abs error `0.0` |
| B comparison | `fail`, observed `0.32768`, abs error `0.020998` |
| B attribution | `deviation_beyond_tolerance` + `implementation_or_parameter_difference` |
| classification | `partially_reproduced` |
| `environment` | Python/platform/CPU/packages recorded |
| `validate.py` | exit 0, `ok: true`, 0 errors |

Why `partial`: one candidate matches the declared tolerance and one does not.
The Skill does not average the two, does not widen the tolerance, and does not
claim the paper is wrong. The deviation is attributed to a parameter/implementation
difference with a confidence and a note that it is a hypothesis.

A second branch runs A only: classification `reproduced`, `status: ok`. A third
branch supplies no candidates: classification `not_attempted`, `status: partial`,
and `missing` records the absent implementation. `scripts/selftest.py` also
exercises CSV absolute tolerances, candidate-scoped references, candidate
timeout/env, clean reuse of a work directory, crashed processes, duplicate and
ambiguous metric names, and validator tamper detection. These additional cases
do not change the demo values above.

Run:

```bash
python scripts/run.py --input examples/mini_case.json --out /tmp/mini_num --work /tmp/mini_num_work
python scripts/validate.py --input examples/mini_case.json --result /tmp/mini_num/result.json
```

Expected console: `PARTIAL -> ... (2 candidates, partially_reproduced)`.
