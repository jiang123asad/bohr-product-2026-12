# Expected Synthetic Output (`examples/mini_case.json`)

**SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER**

Running `python -B scripts/run.py --input examples/mini_case.json --task examples/none.md --out /tmp/out --work /tmp/work` produces:

- `status`: `"ok"`
- `counts.candidates`: `12`, `counts.decisions`: `12` (strict 1-to-1 candidate coverage, 0 `optional`)
- Every row carries strict binary `verdict` (`应修改` or `应保留`) and `binary_verdict` (`revise` or `keep`), `observed_feature`, `context_function`, `evidence`, `protected_elements`, and `handling_direction` (`rewritten_text: null`).
- Protected candidates (formal definition, method-order sequence, applicability condition, negation scope, contrastive connective) are marked `应保留` (`keep`); empty framing, unsupported novelty inflation, abstract triad without measurement, and double hedging are marked `应修改` (`revise`).
- `python -B scripts/selftest.py` prints `SELF-TEST PASS`.
