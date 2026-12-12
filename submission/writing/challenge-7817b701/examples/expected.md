> SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER

# Synthetic expected output

Input: `examples/mini_case.json` (twelve invented requests).

Expected `result.json`:

- `status: ok`
- `counts.turns: 12`, `sub_decisions: 13`, `trigger: 4`, `no_trigger: 7`,
  `clarify: 2`, `split_turns: 1`
- T01, T07/S1, T09 and T12 trigger; T02 translation, T03 reviewer quote,
  T04 judge-only, T05 generic edit, T06 all-limitations refusal, T08 medical
  disclaimer and T10 methods are no-trigger; T11 is a version conflict.
- T07 is split into an edit sub-decision and a reviewer-quote sub-decision.
- No `revised.md` or `diff.patch` is produced.

Expected artifacts: `routing.json`, `decisions.csv`, `decisions.md`, `actions.json`, `actions.md`.

`python scripts/selftest.py` must print `SELF-TEST PASS`. This is a synthetic
example, not a formal case answer.
