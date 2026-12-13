# SUBMISSION

## 60 秒演示

```bash
python scripts/demo.py
```

一条命令跑通编辑与独立校验：合成 7 个 defensive span 得到 1 kept / 5 removed / 1 rewritten，1/1 条必要限制保留，validation 0 errors / 0 warnings。完整中文路演脚本见 `ROADSHOW.md`。

## 好任务

The Skill is for a discussion that is already written but has accumulated cautious filler. The input is the manuscript plus research records and edit requirements; the output is a complete revised draft, a diff and a per-span rationale. It does not draft from scratch, judge whether a request should trigger editing, translate, or touch protected text.

Why this is worth doing: The failure mode is asymmetric: deleting a real design boundary can reverse the paper's meaning, while leaving a vague caveat only costs clarity. The Skill therefore makes the keep decision first and requires evidence before any removal.

## 好作品

`SKILL.md` defines the taxonomy and the keep-first rule. `scripts/defensive.py` contains the shared detector and sentence-wise editor. `scripts/run.py` locates the text and material evidence, decides each span, enforces task/case locks and ranges, applies edits with multiset number/citation guards, audits optional `--edits` against absolute source offsets, and writes the full text, diff, final-action rationale and material quotes. `scripts/validate.py` independently re-reads the original, checks every complete-response alias, counts, occurrence fidelity, scope/lock compliance, defensive targets and decision coverage; it rejects no-op removal claims rather than reclassifying against empty evidence. `scripts/selftest.py` covers the mini case plus verbatim short/Chinese/Markdown input, whole-sentence residue, protected results/boundaries/resource limits, universal quantifiers, task/case constraints, duplicate occurrences, agent no-op/truncation/valid rewrites, validator tampering, empty input and missing input.

The entry point is `SKILL.md`; the runtime contract is in
`references/output-contract.md`; the decision rules are in
`references/method.md`; failure behaviour is in `references/failure-modes.md`.

## 好效果

On the synthetic eight-sentence case, `selftest.py` prints `SELF-TEST PASS`: seven spans are decided (five removals, one rewrite, one retained limitation), all 38%, 82%, 10 mg/L and 30 min values survive, and the targeted redundant phrases are absent. Additional counterexamples verify exact no-edit returns, constraint enforcement and retained protected statements. A deletion that would remove one of two identical `2` tokens is blocked rather than hidden by a set comparison, and the case becomes `partial`. These are synthetic checks only.

Limitations that remain: Does not verify whether a limitation is scientifically complete; it checks whether the manuscript's claim is supported by the supplied records. Lexical detection can miss implicit hedging and field-specific cautious phrasing. Does not rewrite the scientific argument or add new limitations. A blocked edit leaves a redundant span in place; this is intentional when removing it would lose a number or citation.

The platform's current best public display score reported for this optimization
round is **81.8** (attempt **159170**, 2026-12-13). This is an automatic platform
score, not an official human review or a benchmark gain over a baseline agent.
The synthetic self-test that ships with the package is the only local evidence
reported here.
