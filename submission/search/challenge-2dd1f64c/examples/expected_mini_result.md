# Expected mini result (synthetic example)

> **Example only.** The records in `examples/mini_case.json` and the judgments in
> `examples/mini_judgments.json` are synthetic. They exist to exercise the
> pipeline. This file is not a formal case answer and must not be submitted as
> one.

Command:

```bash
python scripts/screen.py \
  --input examples/mini_case.json \
  --task examples/none.md \
  --out /tmp/mini_out \
  --judgments examples/mini_judgments.json
```

Expected ranking:

| Rank | id | Label | Sublabel | Relevance | Score | Duplicate of | Why |
|---:|---|---|---|---|---:|---|---|
| 1 | p1 | keep | core_evidence | direct | 100.00 | | Randomized trial in adults with hypertension; reports the target blood-pressure outcome |
| 2 | p3 | maybe | background | indirect | 65.95 | | Systematic review; useful synthesis, not a primary trial |
| 3 | p4 | exclude | out_of_scope | irrelevant | 41.45 | | Rat study; population mismatch |
| 4 | p5 | exclude | out_of_scope | irrelevant | 31.55 | | Breast-cancer genomics; the title contains "hypertension" but the object is different |
| 5 | p2 | exclude | duplicate_version | irrelevant | 46.70 | p1 | Preprint of p1; merged into the published version |

Counts: `input_records=5`, `unique_works=4`, `keep=1`, `maybe=1`, `exclude=3`,
`duplicates_merged=1`.

Checks:

- Every input id appears once: `p1`, `p2`, `p3`, `p4`, `p5`.
- `p2` points to `p1` and is ranked after the retained and pending records.
- `validate.py` returns `ok: true` with no errors.
- A second run produces the same order.
- A run without judgments produces a complete `partial` result with
  `judged_by: heuristic`; it does not crash and does not fabricate an agent
  judgment.

The score for `p2` (46.70) is higher than `p4`/`p5`, but it is last because the
label group and the `duplicate_version` sublabel take precedence. This is the
intended behavior: a duplicate never competes with a unique work for attention.
