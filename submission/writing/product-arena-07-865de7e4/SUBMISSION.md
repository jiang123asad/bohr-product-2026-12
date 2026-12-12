# SUBMISSION

## 好任务

The Skill is for authors who already have LaTeX content and need it to compile, or who need a Markdown draft turned into a clean LaTeX project. The input is a `.tex` entry point plus support files; the output is a repaired source, a preamble report, a change diff and a compile report. It explicitly does not rewrite the scientific argument, invent references, or submit a binary PDF.

Why this is worth doing: LaTeX failures are often small structural defects that are hard to see and easy to hide behind a false claim that compilation succeeded. Recording the exact repair and the exact engine state makes the result reproducible.

## 好作品

`SKILL.md` defines the repair and compilation contract. `scripts/run.py` discovers the project, copies support files, statically checks and repairs, records the diff, detects engines and compiles. `scripts/validate.py` compares the content projection, re-runs static checks and verifies that PDF state matches the compile report. `scripts/selftest.py` exercises repair, Markdown-to-LaTeX generation, missing input and determinism.

The entry point is `SKILL.md`; the runtime contract is in
`references/output-contract.md`; the decision rules are in
`references/method.md`; failure behaviour is in `references/failure-modes.md`.

## 好效果

On the synthetic broken project, `selftest.py` prints `SELF-TEST PASS`: the missing environment end is added, the ampersand is escaped, the duplicate label is commented, `booktabs` is declared, four repairs are recorded, and the compile report says `not_attempted_no_engine` because this environment has no TeX engine. No PDF is produced or claimed. These are synthetic checks only.

Limitations that remain: Cannot guarantee visual layout, font availability or page count without a local engine. Does not install TeX Live or download packages. Does not rewrite scientific content or resolve missing references. The development environment has no TeX engine; the self-test verifies the honest no-engine path.

No official score, benchmark gain or human review is claimed. The only evidence
reported here is the synthetic self-test that ships with the package.
