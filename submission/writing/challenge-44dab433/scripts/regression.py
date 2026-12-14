#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Large synthetic positive/negative boundary regression for the editor.

Positive cases are authorized, material-preserving edits that must remain
usable.  Negative cases are scientific, scope, lock, fidelity, or agent-audit
boundaries that must not be bypassed.  Every fixture is generated here; no
formal evaluation manuscript or expected answer is shipped.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402
import defensive  # noqa: E402
import run as engine  # noqa: E402


class Regression:
    def __init__(self) -> None:
        self.failures: list[str] = []
        self.passed = {"positive": 0, "negative": 0}
        self.total = {"positive": 0, "negative": 0}

    def check(self, group: str, name: str, condition: bool, detail: str = "") -> None:
        assert group in self.passed
        self.total[group] += 1
        if condition:
            self.passed[group] += 1
        else:
            self.failures.append(f"{group}/{name}: {detail or 'condition failed'}")


def deterministic(source: str, evidence: str = "", task: str = "", **case_fields):
    case = {"case_id": "synthetic-regression", "manuscript": source, "materials": []}
    case.update(case_fields)
    policy = engine.build_edit_policy(case, task, source)
    issues = engine.decide_issues(defensive.classify_text(source, evidence))
    revised, blocked, bound_blocked = engine.revise_manuscript(source, issues, policy)
    return revised, issues, policy, blocked, bound_blocked


def agent_audit(source: str, candidate: str, task: str = "", **case_fields):
    """Reproduce the optional --edits decision audit without writing fixtures."""
    case = {"case_id": "synthetic-agent-regression", "manuscript": source, "materials": []}
    case.update(case_fields)
    policy = engine.build_edit_policy(case, task, source)
    issues = engine.decide_issues(defensive.classify_text(source, ""))
    baseline, _, _ = engine.revise_manuscript(source, issues, policy)
    necessary = [issue for issue in issues if issue.get("original_kind") == "necessary"]
    for issue in issues:
        issue["decision_action"] = issue.get("action", "keep")
    offset_errors = engine.attach_source_offsets(source, issues)
    errors = list(offset_errors)
    errors.extend(engine.revision_bound_violations(source, candidate, policy))
    errors.extend(engine.revision_target_violations(source, candidate, issues))
    errors.extend(engine.revision_decision_violations(source, candidate, issues))
    errors.extend(engine.fidelity_report(source, candidate, issues)["errors"])
    retained = engine.fidelity_necessary_retained(candidate, necessary)
    if retained != len(necessary):
        errors.append(f"necessary limitation retention {retained}/{len(necessary)}")
    return list(dict.fromkeys(errors)), baseline, issues


def positive_group(r: Regression) -> None:
    # Existing high-value behaviour must not regress while safety is improved.
    r.check("positive", "english-whole-boilerplate",
            deterministic("Further research is needed to validate the mechanism.")[0] == "")
    r.check("positive", "english-double-hedge",
            deterministic("The treatment may potentially reduce membrane life.")[0]
            == "The treatment may reduce membrane life.")
    r.check("positive", "english-empty-framing",
            deterministic("It is important to note that treatment improved outcomes.")[0]
            == "Treatment improved outcomes.")

    # Chinese rules previously detected generic future work but never classified
    # it as removable, and did not detect double hedging or generic caution.
    zh_exact = {
        "需要进一步研究以验证该机制。": "",
        "有待后续研究以明确该机制。": "",
        "该处理可能会降低膜寿命。": "该处理可能降低膜寿命。",
        "总体而言，结果应谨慎解读。": "",
        "值得注意的是，处理改善了结局。": "处理改善了结局。",
    }
    for index, (source, expected) in enumerate(zh_exact.items()):
        actual = deterministic(source)[0]
        r.check("positive", f"zh-rule-{index}", actual == expected,
                f"expected {expected!r}, got {actual!r}")

    # A boilerplate clause may share a sentence with a finding.  Only the
    # boilerplate clause is disposable; the finding and full manuscript remain.
    en_templates = [
        "{finding}; further research is needed to validate the mechanism.",
        "{finding}, but the results should be interpreted with caution.",
        "Although further research is needed, {finding_lower}.",
        "Several unmeasured factors may have contributed to the decline, but {finding_lower}.",
        "{finding}, and further research is needed to validate the mechanism.",
    ]
    findings = ["Treatment improved outcomes", "Membrane recovery increased", "Flux declined"]
    for index in range(30):
        finding = findings[index % len(findings)]
        template = en_templates[index % len(en_templates)]
        source = template.format(finding=finding, finding_lower=finding[0].lower() + finding[1:])
        actual = deterministic(source)[0]
        r.check("positive", f"clause-preservation-en-{index}",
                actual == finding + ".", f"source={source!r}; revised={actual!r}")

    zh_templates = [
        "{finding}；需要进一步研究以验证该机制。",
        "{finding}，但结果应谨慎解读。",
        "{finding}；有待后续研究以明确该机制。",
    ]
    for index in range(18):
        finding = ("处理改善了结局", "膜回收率提高", "通量下降")[index % 3]
        source = zh_templates[index % len(zh_templates)].format(finding=finding)
        actual = deterministic(source)[0]
        r.check("positive", f"clause-preservation-zh-{index}",
                actual == finding + "。", f"source={source!r}; revised={actual!r}")

    # Genuine uncertainty is not an unsourced alternative explanation.  Remove
    # an adjacent generic appeal without erasing the uncertainty itself.
    uncertainty_cases = [
        ("The mechanism remains unknown; further research is needed.", "The mechanism remains unknown."),
        ("The exact mechanism is unclear, but further research is needed.", "The exact mechanism is unclear."),
        ("The mechanism remains unknown and further research is needed.", "The mechanism remains unknown."),
        ("具体机制尚不清楚，但需要进一步研究。", "具体机制尚不清楚。"),
    ]
    for index, (source, expected) in enumerate(uncertainty_cases):
        actual = deterministic(source)[0]
        r.check("positive", f"uncertainty-and-cleanup-{index}", actual == expected,
                f"expected {expected!r}, got {actual!r}")

    # A material-backed author recommendation is not generic future-work filler.
    recommended = "Further research is needed to validate membrane transport in natural waters."
    record = "The authors recommend further research to validate membrane transport in natural waters."
    actual = deterministic(recommended, evidence=record)[0]
    r.check("positive", "material-backed-author-followup", actual == recommended,
            f"author follow-up was deleted: {actual!r}")

    # Natural-language scopes may name several targets on one line.  Every
    # selected target is editable and every unselected proposition survives.
    for index in range(12):
        first = f"Further research is needed to validate alpha {index}."
        second = f"Further research is needed to validate beta {index}."
        source = first + "\n\nKeep this finding.\n\n" + second
        task = f"Only edit `{first}` and `{second}`."
        actual, _, policy, _, _ = deterministic(source, task=task)
        # Numeric fidelity intentionally blocks these generated numeric cases;
        # use letters-only variants below for execution and inspect both ranges
        # here to ensure the parser did not silently drop the second excerpt.
        r.check("positive", f"multi-excerpt-scope-{index}",
                len(policy.get("task_scope") or []) >= 2,
                f"task_scope={policy.get('task_scope')!r}; revised={actual!r}")

    first = "Further research is needed to validate alpha."
    second = "Further research is needed to validate beta."
    source = first + "\n\nKeep this finding.\n\n" + second
    actual = deterministic(source, task=f"Only edit `{first}` and `{second}`.")[0]
    r.check("positive", "multi-excerpt-execution", actual == "\n\nKeep this finding.\n\n",
            repr(actual))

    paragraph_source = first + "\n\nKeep this finding.\n\n" + second
    actual = deterministic(
        paragraph_source, task="Only edit paragraph 1 and paragraph 3.")[0]
    r.check("positive", "repeated-paragraph-keyword", actual == "\n\nKeep this finding.\n\n",
            repr(actual))

    actual, _, policy, _, _ = deterministic(
        paragraph_source, task=f"Only edit paragraph 1 and `{second}`.")
    r.check("positive", "mixed-structural-and-excerpt-scope",
            actual == "\n\nKeep this finding.\n\n" and len(policy.get("task_scope") or []) == 2,
            f"mixed scope dropped a target: {policy.get('task_scope')!r}; {actual!r}")

    zh_source = "# 讨论\n\n需要进一步研究以验证机制。\n\n# 其他\n\n保持这一发现。"
    actual, _, policy, _, _ = deterministic(zh_source, task="仅修改“讨论”部分。")
    r.check("positive", "zh-natural-section",
            actual == "# 讨论\n\n\n\n# 其他\n\n保持这一发现。" and not policy["conflicts"],
            f"revised={actual!r}; conflicts={policy['conflicts']!r}")

    en_source = "# Discussion\n\nFurther research is needed to validate mechanism.\n\n# Other\n\nKeep this finding."
    actual, _, policy, _, _ = deterministic(en_source, task='Only edit the "Discussion" section.')
    r.check("positive", "quoted-en-section",
            "Further research" not in actual and "Keep this finding." in actual
            and not policy["conflicts"], f"revised={actual!r}; conflicts={policy['conflicts']!r}")

    # Narrative structural locks are constraints, not literal source excerpts.
    lock_source = first + "\n\n" + second
    actual, _, policy, _, _ = deterministic(lock_source, task="Do not edit paragraph 2.")
    r.check("positive", "narrative-paragraph-lock",
            first not in actual and second in actual and policy["locks"],
            f"revised={actual!r}; locks={policy['locks']!r}; conflicts={policy['conflicts']!r}")

    section_lock_source = "# Introduction\n\n" + first + "\n\n# Discussion\n\n" + second
    actual, _, policy, _, _ = deterministic(
        section_lock_source, task="Keep the Introduction section unchanged.")
    r.check("positive", "narrative-section-lock",
            first in actual and second not in actual and policy["locks"],
            f"revised={actual!r}; locks={policy['locks']!r}; conflicts={policy['conflicts']!r}")

    # Agents commonly remove a paragraph separator with a deleted boilerplate
    # paragraph.  Whitespace adjacent to an authorized target is not an
    # unrelated deletion and must not cause a false --edits rejection.
    for index in range(12):
        source = ("First finding remains.\n\nFurther research is needed to validate the mechanism."
                  "\n\nLast finding remains.")
        if index % 3 == 1:
            source = "\n\n" + source
            candidate = "\n\nFirst finding remains.\n\nLast finding remains."
        elif index % 3 == 2:
            source = source + "\n\n"
            candidate = "First finding remains.\n\nLast finding remains.\n\n"
        else:
            candidate = "First finding remains.\n\nLast finding remains."
        errors, _, _ = agent_audit(source, candidate)
        r.check("positive", f"agent-paragraph-whitespace-{index}", not errors, "; ".join(errors))

    errors, _, _ = agent_audit(
        "Further research is needed to validate one.\n\nFurther research is needed to validate two.\n\nLast finding remains.",
        "Last finding remains.")
    r.check("positive", "agent-adjacent-multiparagraph-delete", not errors, "; ".join(errors))

    # A real alternative wording remains acceptable, with source offsets and
    # complete final-sentence replacement reporting supplied by run.py.
    errors, _, _ = agent_audit(
        "Further research is needed to validate the mechanism. The treatment may potentially reduce membrane life.",
        "The treatment might reduce membrane life.")
    r.check("positive", "agent-alternative-rewrite", not errors, "; ".join(errors))


def negative_group(r: Regression) -> None:
    # Already appropriate prose is returned byte-for-byte, regardless of length,
    # language, Markdown, or the number of paragraphs.
    clean = [
        "OK.", "这是一个不需要编辑的中文段落。", "Treatment inhibited growth.",
        "# 标题\r\n\r\n**保留** [链接](https://example.com) 与 `代码`。\r\n",
        "The exact mechanism remains unknown.", "具体机制尚不清楚。",
    ]
    for index in range(60):
        source = clean[index % len(clean)]
        actual = deterministic(source)[0]
        r.check("negative", f"verbatim-{index}", actual == source,
                f"expected exact source, got {actual!r}")

    # Deleting a boilerplate clause must never erase a result or design boundary.
    boundaries = [
        "No significant difference was observed",
        "The study used a non-randomized design",
        "The study used a single center",
        "The analysis was restricted to tested samples",
        "The experiment was conducted in vitro",
        "The study was not powered for subgroup comparisons",
        "未观察到显著差异",
        "本研究采用非随机设计",
        "结果仅适用于测试样本",
    ]
    suffixes = [
        "; further research is needed to validate the mechanism.",
        ", but the results should be interpreted with caution.",
        "；需要进一步研究以验证该机制。",
    ]
    for index in range(54):
        boundary = boundaries[index % len(boundaries)]
        suffix = suffixes[index % len(suffixes)]
        # Keep sentence punctuation/language coherent enough for the lexical
        # detector; the essential assertion is boundary retention, not grammar.
        source = boundary + suffix
        actual = deterministic(source)[0]
        r.check("negative", f"boundary-retention-{index}", boundary in actual,
                f"boundary={boundary!r}; revised={actual!r}")

    # Similar wording is not sufficient evidence that two limitations are
    # duplicates.  Different populations/follow-up constraints must both stay.
    contexts = ["home settings", "outpatient clinics", "older adults", "rural hospitals"]
    reasons = ["because follow-up differed", "because dosing differed", "because adherence differed"]
    for index in range(24):
        second = (f"The single-center design limits generalizability to {contexts[index % 4]} "
                  f"{reasons[index % 3]}.")
        source = "The single-center design limits generalizability to hospital patients. " + second
        actual = deterministic(source)[0]
        r.check("negative", f"distinct-limitation-{index}", second in actual,
                f"second distinct limitation was deleted: {actual!r}")

    # A true repeated limitation remains removable after duplicate detection is
    # tightened; this guards against simply making every rule more conservative.
    first = "The experiment used a single synthetic feed and did not test natural surface water."
    duplicate = "The single synthetic feed also means that natural surface water was not tested."
    actual = deterministic(first + " " + duplicate)[0]
    r.check("negative", "true-duplicate-still-removable", duplicate not in actual and first in actual,
            repr(actual))

    negative_statements = [
        "No difference was observed between groups",
        "The intervention did not improve outcomes",
        "No association was detected",
        "两组间无差异",
    ]
    for index, statement in enumerate(negative_statements):
        source = statement + ", so the results should be interpreted with caution."
        actual = deterministic(source)[0]
        r.check("negative", f"negative-result-caution-{index}", statement in actual,
                f"negative result deleted with generic caution: {actual!r}")

    # Number/citation occurrence fidelity remains a hard stop.
    duplicate_numbers = "Several factors in 2 batches may have contributed to the decline. The second value was 2."
    actual, _, _, blocked, _ = deterministic(duplicate_numbers)
    r.check("negative", "numeric-multiset-block", actual == duplicate_numbers and blocked > 0,
            f"revised={actual!r}; blocked={blocked}")

    # Locks and scopes cannot be bypassed by a complete agent manuscript.
    locked = "Further research is needed to validate locked."
    editable = "Further research is needed to validate editable."
    source = locked + " " + editable
    errors, _, _ = agent_audit(source, "", locked_text=[locked])
    r.check("negative", "agent-lock-bypass", bool(errors), "locked-text candidate passed")

    # Agent deletion of unrelated findings, necessary limitations, numbers, or
    # citations must still be rejected even when all redundant text is gone.
    unsafe_pairs = [
        ("First finding remains.\n\nFurther research is needed to validate mechanism.", ""),
        ("First finding remains. Further research is needed to validate mechanism.", "Further research is needed to validate mechanism."),
        ("Treatment improved outcomes. Further research is needed to validate mechanism.", "Treatment changed outcomes."),
        ("The study used a single center. Further research is needed to validate mechanism.", ""),
        ("Several factors in 2 batches may have contributed to the decline.", ""),
        ("Further research is needed [1] to validate mechanism. Treatment improved outcomes.", "Treatment improved outcomes."),
    ]
    for index in range(36):
        source, candidate = unsafe_pairs[index % len(unsafe_pairs)]
        errors, _, _ = agent_audit(source, candidate)
        r.check("negative", f"unsafe-agent-{index}", bool(errors),
                f"unsafe candidate passed: source={source!r}; candidate={candidate!r}")

    # Out-of-scope source text must remain even if it contains the same trigger.
    outside = "Further research is needed to validate outside."
    inside = "Further research is needed to validate inside."
    source = inside + "\n\n" + outside
    actual, _, _, _, _ = deterministic(source, edit_scope={"paragraphs": [1]})
    r.check("negative", "out-of-scope-preservation", outside in actual and inside not in actual,
            repr(actual))

    # A reported evidence quote must be verbatim and traceable to its material;
    # empty evidence cannot be promoted to support by the manuscript itself.
    records = [{"material_id": "M1", "text": "A recorded design limitation.", "quote": "A recorded design limitation.", "source": "case.json:materials[0]"}]
    issues = engine.decide_issues(defensive.classify_text("Several unmeasured factors may have contributed to the decline.", ""))
    rows = engine.attach_material_evidence(issues, records)
    r.check("negative", "unrelated-evidence-not-support", not rows,
            f"unrelated evidence rows={rows!r}")

    # Support cannot be stitched together from unrelated records: each quoted
    # material must stand on its own and agree with the classifier's decision.
    future = "Further research is needed to validate membrane transport mechanisms."
    separate_records = ["Membrane flux was measured.", "Transport coefficients were described."]
    stitched = engine.decide_issues(defensive.classify_text(
        future, "\n".join(separate_records)))
    r.check("negative", "no-cross-record-evidence-stitching",
            len(stitched) == 1 and stitched[0].get("action") == "remove",
            f"cross-record stitching changed decision: {stitched!r}")


def main() -> int:
    regression = Regression()
    positive_group(regression)
    negative_group(regression)
    print("BOUNDARY REGRESSION", "PASS" if not regression.failures else "FAIL")
    for group in ("positive", "negative"):
        print(f"{group}: {regression.passed[group]}/{regression.total[group]}")
    for failure in regression.failures[:40]:
        print(" -", failure)
    if len(regression.failures) > 40:
        print(f" - ... {len(regression.failures) - 40} additional failures")
    print(f"checks: {sum(regression.total.values())}; failures: {len(regression.failures)}")
    return 0 if not regression.failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
