# design-based-statistics

A conservative statistical analysis Skill: design first, exact p-values, effect
sizes with confidence intervals, stated multiplicity, and confirmatory vs
exploratory labels.

## Run

```bash
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --stage prepare
# edit /app/work/stats_plan.json
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --stage finalize --work /app/work
python scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output
```

Python 3.10+ is required. `numpy`/`scipy` are optional: if scipy is missing, the
Skill reports that exact p-values are unavailable rather than inventing them.

## Supported designs

- independent two-group (t / Welch / Mann-Whitney);
- independent multi-group (ANOVA / Welch ANOVA / Kruskal-Wallis + Dunn);
- paired pre/post (paired t / Wilcoxon);
- categorical association (chi-square / Fisher, Cramér's V, OR);
- trend (Pearson / Spearman with CI);
- repeated measures only when the dependency structure is stated; otherwise a
  subject-level summary and an explicit limitation.

## Files

| File | Role |
|---|---|
| `SKILL.md` | interface, workflow, method, limits |
| `scripts/run.py` | analysis engine |
| `scripts/validate.py` | independent checks |
| `scripts/selftest.py` | synthetic end-to-end test |
| `scripts/common.py` | readers/parsers/shared statistics |
| `references/method.md` | test-selection and formula details |
| `references/output-contract.md` | artifact schema |
| `references/failure-modes.md` | failure handling |
| `examples/` | synthetic fixtures and expected result |

## Boundaries

No causal claim, no imputation, no p-hacking, no automatic promotion of
exploratory comparisons. The Skill does not replace a pre-registered analysis
plan or expert review.
