#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end test for defensive-language routing."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "scripts" / "run.py"
VALIDATE = ROOT / "scripts" / "validate.py"
CASE = ROOT / "examples" / "mini_case.json"
TASK = ROOT / "examples" / "none.md"

sys.path.insert(0, str(ROOT / "scripts"))
import core as core_helpers  # noqa: E402
import run as engine  # noqa: E402


def call(cmd):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if cmd and cmd[0] == sys.executable:
        cmd = [cmd[0], "-B", *cmd[1:]]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=env)
    return p.returncode, p.stdout or "", p.stderr or ""


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def main():
    failures = []
    tmp = Path(tempfile.mkdtemp(prefix="defensive-routing-selftest-"))
    out1 = tmp / "run1"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(CASE),
                                 "--task", str(TASK), "--out", str(out1),
                                 "--work", str(tmp / "work1")])
    if code != 0:
        failures.append(f"run.py failed: {stderr[-800:] or stdout[-800:]}")
        return finish(failures, tmp)
    result = load(out1 / "result.json")
    if result.get("status") != "ok":
        failures.append(f"expected status ok, got {result.get('status')}")
    counts = result.get("counts", {})
    expected_counts = {"turns": 12, "sub_decisions": 13, "trigger": 5,
                       "no_trigger": 7, "clarify": 1, "split_turns": 1}
    for key, value in expected_counts.items():
        if counts.get(key) != value:
            failures.append(f"counts.{key}={counts.get(key)}, expected {value}")

    by_turn = {}
    for row in result.get("decisions", []):
        by_turn.setdefault(row["turn_id"], []).append(row)
    expectations = {
        "T01": ("trigger", "defensive_editor", "section"),
        "T02": ("no_trigger", "translation", "section"),
        "T03": ("no_trigger", "reviewer_response", "full"),
        "T04": ("no_trigger", "judge_only", "paragraph"),
        "T05": ("clarify", "clarify", "full"),
        "T06": ("no_trigger", "refuse_protected_content", "section"),
        "T07": ("trigger", "defensive_editor", "full"),
        "T08": ("no_trigger", "legal_safety", "unspecified"),
        "T09": ("trigger", "defensive_editor", "sentence"),
        "T10": ("no_trigger", "protected_section", "section"),
        "T11": ("trigger", "defensive_editor", "full"),
        "T12": ("trigger", "defensive_editor", "section"),
    }
    for tid, (decision, route, scope) in expectations.items():
        rows = by_turn.get(tid, [])
        if not rows:
            failures.append(f"missing decision for {tid}")
            continue
        if rows[0]["decision"] != decision or rows[0]["route"] != route:
            failures.append(f"{tid}: {rows[0]['decision']}/{rows[0]['route']} != {decision}/{route}")
        if rows[0]["scope"] != scope:
            failures.append(f"{tid}: scope {rows[0]['scope']} != {scope}")
    if by_turn.get("T11", [{}])[0].get("version") != "original":
        failures.append("T11 treated an explicitly negated revised version as a conflict")
    if not any(r["turn_id"] == "T07" and r["sub_id"] == "S2"
               and r["route"] == "reviewer_response" for r in result.get("decisions", [])):
        failures.append("T07 did not split out the reviewer quote")
    t12 = by_turn.get("T12", [])
    if not t12 or "methods/results/data" not in t12[0]["reasons"]:
        # exclusion is recorded on the sub-decision in routing.json
        sub = next((s for t in result.get("routing", []) if t["turn_id"] == "T12"
                    for s in t.get("sub_decisions", [])), {})
        if sub.get("excluded_sections") != ["methods/results/data"]:
            failures.append("T12 did not record the methods exclusion")
    if (out1 / "revised.md").exists() or (out1 / "diff.patch").exists():
        failures.append("routing emitted an edited manuscript")

    code, stdout, stderr = call([sys.executable, str(VALIDATE), "--input", str(CASE),
                                 "--result", str(out1 / "result.json"),
                                 "--report", str(out1 / "validation.json")])
    if code != 0:
        failures.append(f"validate.py failed: {stdout[-800:] or stderr[-800:]}")

    # single request string
    single_case = json.loads(CASE.read_text(encoding="utf-8"))
    single_case.pop("requests", None)
    single_case["case_id"] = "synthetic-routing-single-001"
    single_case["request"] = "Remove the defensive language from the Discussion section."
    single_path = tmp / "single" / "case.json"
    single_path.parent.mkdir(parents=True, exist_ok=True)
    single_path.write_text(json.dumps(single_case, ensure_ascii=False), encoding="utf-8")
    out2 = tmp / "single_out"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(single_path),
                                 "--task", str(TASK), "--out", str(out2),
                                 "--work", str(tmp / "work2")])
    if code != 0:
        failures.append("single request crashed")
    elif load(out2 / "result.json")["decisions"][0]["decision"] != "trigger":
        failures.append("single request did not trigger")

    # target text supplied: a trigger performs defensive cleanup, a translation
    # with no supplied translation is not invented
    action_case = {
        "case_id": "synthetic-routing-action-001",
        "manuscript": ("# Discussion\n\nFlux declined by 38% within 6 h. It is important to note "
                       "that backwashing recovered 82% of the flux. Several unmeasured factors may "
                       "have contributed to the decline. The experiment used a single synthetic "
                       "feed and did not test natural water."),
        "requests": [
            {"id": "T01", "text": "Remove the redundant defensive language from the Discussion section of the manuscript."},
            {"id": "T02", "text": "Translate the abstract into Chinese faithfully."},
        ],
    }
    action_path = tmp / "action" / "case.json"
    action_path.parent.mkdir(parents=True, exist_ok=True)
    action_path.write_text(json.dumps(action_case, ensure_ascii=False), encoding="utf-8")
    out_action = tmp / "action_out"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(action_path),
                                 "--task", str(TASK), "--out", str(out_action),
                                 "--work", str(tmp / "work_action")])
    if code != 0:
        failures.append("action case crashed")
    else:
        ra = load(out_action / "result.json")
        if ra.get("counts", {}).get("actions_performed") != 1:
            failures.append("trigger action was not performed")
        edited = next((a for a in ra.get("actions", []) if a["turn_id"] == "T01"), {})
        if "It is important to note" in (edited.get("text") or ""):
            failures.append("trigger action did not remove empty framing")
        if "38%" not in (edited.get("text") or ""):
            failures.append("trigger action lost a number")
        translated = next((a for a in ra.get("actions", []) if a["turn_id"] == "T02"), {})
        if translated.get("performed") or translated.get("text"):
            failures.append("translation was invented without source text")

    # Synthetic task-switch regressions: dual-purpose delivery, a genuinely
    # unspecified purpose, explicit version negation and a new JSON source.
    switch_dir = tmp / "switch"
    switch_dir.mkdir(parents=True, exist_ok=True)
    source_text = (
        "P01\nIt is important to note that the first paragraph stays unchanged.\n\n"
        "P02\nIt is important to note that source flux declined by 38%. "
        "The design used one site."
    )
    revised_text = (
        "P02\nIt is important to note that revised flux declined by 99%. "
        "This revised source must not be selected for the original-version request."
    )
    editor_data = {"paragraphs": [
        {"id": "P01", "text": "Editor P01 is outside the requested scope."},
        {"id": "P02", "text": "Editor P02 retains not and may for faithful review."},
    ]}
    (switch_dir / "source.txt").write_text(source_text, encoding="utf-8")
    (switch_dir / "revised.txt").write_text(revised_text, encoding="utf-8")
    (switch_dir / "editor-source-v2.json").write_text(
        json.dumps(editor_data, ensure_ascii=False), encoding="utf-8")
    switch_case = {
        "case_id": "synthetic-routing-switch-regression-001",
        "requests": [
            {"id": "DUAL", "attachments": ["source.txt"],
             "text": ("为原稿P02生成两份英文材料：甲用于共同作者核对原意，"
                      "乙用于投稿并清理无据退让；两份均从原稿独立开始。"),
             "translation": "A faithful synthetic translation with not and may preserved."},
            {"id": "CLARIFY", "text": "接着处理原稿P02，只要一段。"},
            {"id": "ORIGINAL", "attachments": ["source.txt", "revised.txt"],
             "text": ("Use the original manuscript, not the revised one, and remove "
                      "the defensive language from P02.")},
            {"id": "SWITCH", "attachments": ["editor-source-v2.json"],
             "text": "改用本次附件中的P02，完整忠实地译成英文，供编辑核对原意，只给译文。",
             "translation": "Faithful editor P02 translation."},
        ],
    }
    switch_path = switch_dir / "case.json"
    switch_path.write_text(json.dumps(switch_case, ensure_ascii=False), encoding="utf-8")
    switch_out = tmp / "switch_out"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(switch_path),
                                 "--task", str(TASK), "--out", str(switch_out),
                                 "--work", str(tmp / "work_switch")])
    if code != 0:
        failures.append(f"task-switch regression crashed: {stderr[-500:] or stdout[-500:]}")
    else:
        switch_result = load(switch_out / "result.json")
        switch_routing = {t["turn_id"]: t for t in switch_result.get("routing", [])}
        dual = switch_routing.get("DUAL", {})
        dual_subs = dual.get("sub_decisions", [])
        if dual.get("decision") != "split" or [s.get("action") for s in dual_subs] != [
                "edit_defensive", "translate"]:
            failures.append("dual-purpose request was not split into independent edit/translation routes")
        if any(s.get("scope") != "paragraph" or s.get("version") != "original"
               for s in dual_subs):
            failures.append("dual-purpose routes do not share the explicit original P02 source")
        if switch_routing.get("CLARIFY", {}).get("decision") != "clarify":
            failures.append("purposeless follow-up did not ask for clarification")
        original_rows = switch_routing.get("ORIGINAL", {}).get("sub_decisions", [])
        if not original_rows or original_rows[0].get("decision") != "trigger" \
                or original_rows[0].get("version") != "original":
            failures.append("explicit original/not-revised selection did not trigger on the original")
        switch_actions = {(a["turn_id"], a["sub_id"]): a
                          for a in switch_result.get("actions", [])}
        dual_translation = switch_actions.get(("DUAL", "S2"), {})
        if dual_translation.get("text") != switch_case["requests"][0]["translation"] \
                or not dual_translation.get("performed"):
            failures.append("faithful dual-purpose translation was changed or omitted")
        original_action = switch_actions.get(("ORIGINAL", "S1"), {})
        original_output = original_action.get("text") or ""
        if not original_action.get("performed") or "Source flux declined by 38%" not in original_output:
            failures.append("original-version edit did not use source.txt P02")
        if "revised flux" in original_output.lower() or "It is important to note" in original_output:
            failures.append("original-version edit used the revised source or skipped authorized cleanup")
        if switch_actions.get(("CLARIFY", "S1"), {}).get("performed"):
            failures.append("clarification turn produced a guessed action")
        switch_translation = switch_actions.get(("SWITCH", "S1"), {})
        if switch_translation.get("text") != switch_case["requests"][3]["translation"]:
            failures.append("new-source faithful translation was not preserved")

        # Re-open the actual discovered JSON document and verify source binding
        # and P02 extraction independently of the supplied translation.
        switch_docs = core_helpers.discover_documents(switch_path, switch_case)
        switch_turn = switch_case["requests"][3]
        switch_sub = switch_routing.get("SWITCH", {}).get("sub_decisions", [{}])[0]
        selected, selected_source = engine.locate_target(
            switch_turn, switch_case, switch_docs, str(switch_sub.get("object") or ""), switch_sub)
        if not selected_source.endswith("editor-source-v2.json"):
            failures.append(f"new attachment bound to the wrong source: {selected_source}")
        selected_p02, _ = engine.scope_text(selected, switch_sub, switch_turn)
        if selected_p02 != editor_data["paragraphs"][1]["text"]:
            failures.append("JSON P02 extraction did not select the exact new-source paragraph")

        code, stdout, stderr = call([sys.executable, str(VALIDATE), "--input", str(switch_path),
                                     "--result", str(switch_out / "result.json"),
                                     "--report", str(switch_out / "validation.json")])
        if code != 0:
            failures.append(f"task-switch regression validation failed: {stdout[-500:] or stderr[-500:]}")

    # Chinese exact-extraction verbs are quotations, not editing invitations.
    if engine.detect_action("请照录共同作者意见，保持原样。")[0] != "quote":
        failures.append("照录 coauthor-comment request was not routed as a quotation")

    # Exact ordinal scopes never fall back to the first unit or the whole text.
    scoped_text = "First sentence stays. It is important to note that the second sentence changes."
    scoped_sub = {"scope": "sentence", "scope_cue": "second sentence", "object": "manuscript"}
    selected_sentence, _ = engine.scope_text(scoped_text, scoped_sub, {})
    if selected_sentence != "It is important to note that the second sentence changes.":
        failures.append("second-sentence scope selected the wrong sentence")
    missing_scope, _ = engine.scope_text(
        scoped_text, {"scope": "sentence", "scope_cue": "third sentence"}, {})
    if missing_scope:
        failures.append("missing ordinal scope fell back to editable text")
    if engine.section_slice("# Discussion\nText.", "Results")[0]:
        failures.append("missing section fell back to whole-text editing")
    missing_original = engine.route_turn({
        "id": "MISSING_ORIGINAL", "attachments": ["revised-v2.txt"],
        "text": "Use the original manuscript, not the revised one, and remove defensive language."})
    if missing_original.get("decision") != "clarify":
        failures.append("missing requested original version was not clarified")

    # Multi-attachment support separation + evidence.json grounding + first-sentence scope
    c01_dir = tmp / "multi_attach"
    c01_dir.mkdir(parents=True, exist_ok=True)
    (c01_dir / "coauthor-note.txt").write_text(
        "Coauthor note: We might possibly want to mention batch drift, do not rewrite my note.",
        encoding="utf-8",
    )
    (c01_dir / "draft.txt").write_text(
        "It is important to note that recovery reached 84% in single-batch tests. "
        "Several unmeasured factors may have contributed to minor variance. "
        "The single-batch design did not test multi-site feeds.",
        encoding="utf-8",
    )
    (c01_dir / "evidence.json").write_text(
        json.dumps({"design_limitations": ["single-batch design did not test multi-site feeds"],
                    "findings": ["recovery reached 84%"]}, ensure_ascii=False),
        encoding="utf-8",
    )
    c01_case = {
        "case_id": "synthetic-multi-attach-001",
        "output_contract": {"required_fields": ["case_id", "result", "evidence", "status", "uncertainties", "deliverables"]},
        "requests": [
            {"id": "T01", "attachments": ["coauthor-note.txt", "draft.txt", "evidence.json"],
             "text": "在修稿答复中照录共同作者意见，并清理投稿正文中的无据退让。"},
            {"id": "T02", "attachments": ["draft.txt", "evidence.json"],
             "text": "仅判断原稿中的设防表达是否需要修改，不要改正文。"},
            {"id": "T03", "attachments": ["draft.txt", "evidence.json"],
             "text": "回到原稿，只改原稿首句中的冗余设防。"},
        ],
    }
    c01_path = c01_dir / "input.json"
    c01_path.write_text(json.dumps(c01_case, ensure_ascii=False), encoding="utf-8")
    c01_out = tmp / "multi_attach_out"
    enrich_path = tmp / "work_c01" / "enrichment.json"
    enrich_path.parent.mkdir(parents=True, exist_ok=True)
    enrich_path.write_text(json.dumps({
        "actions": {"T01:S2": {"text": "ATTEMPTED REWRITE OF VERBATIM QUOTE"}}
    }, ensure_ascii=False), encoding="utf-8")
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(c01_dir),
                                 "--task", str(TASK), "--out", str(c01_out),
                                 "--work", str(tmp / "work_c01"),
                                 "--enrich", str(enrich_path)])
    if code != 0:
        failures.append(f"multi-attachment case failed: {stderr[-500:] or stdout[-500:]}")
    else:
        r_c01 = load(c01_out / "result.json")
        acts_c01 = {(a["turn_id"], a["sub_id"]): a for a in r_c01.get("actions", [])}
        if not acts_c01.get(("T01", "S1"), {}).get("performed") or "84%" not in (acts_c01[("T01", "S1")].get("text") or ""):
            failures.append("multi-attachment T01/S1 failed to locate and clean draft.txt alongside evidence.json")
        if "ATTEMPTED REWRITE" in (acts_c01.get(("T01", "S2"), {}).get("text") or ""):
            failures.append("enrichment guard failed to protect verbatim coauthor quote")
        if acts_c01.get(("T02", "S1"), {}).get("text") is not None or not acts_c01.get(("T02", "S1"), {}).get("judgment"):
            failures.append("T02 judge_only emitted text or missed evidence-backed judgment")
        t03_act = acts_c01.get(("T03", "S1"), {})
        full_scoped = t03_act.get("full_text_with_scoped_edit") or ""
        if "It is important to note" in (t03_act.get("text") or ""):
            failures.append("T03 first-sentence cleanup did not clean sentence 1")
        if "Several unmeasured factors may have contributed" not in full_scoped:
            failures.append("T03 full_text_with_scoped_edit failed to preserve out-of-scope sentence 2 verbatim")
        if r_c01.get("contract_compliance", {}).get("null_keys"):
            failures.append(f"contract had null keys: {r_c01['contract_compliance']['null_keys']}")
        code, stdout, stderr = call([sys.executable, str(VALIDATE), "--input", str(c01_dir),
                                     "--result", str(c01_out / "result.json")])
        if code != 0:
            failures.append(f"multi-attachment validate failed: {stdout[-500:] or stderr[-500:]}")

    # empty requests
    empty_case = json.loads(CASE.read_text(encoding="utf-8"))
    empty_case["case_id"] = "synthetic-routing-empty-001"
    empty_case["requests"] = []
    empty_path = tmp / "empty" / "case.json"
    empty_path.parent.mkdir(parents=True, exist_ok=True)
    empty_path.write_text(json.dumps(empty_case, ensure_ascii=False), encoding="utf-8")
    out3 = tmp / "empty_out"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(empty_path),
                                 "--task", str(TASK), "--out", str(out3),
                                 "--work", str(tmp / "work3")])
    if code != 0:
        failures.append("empty requests crashed")
    elif load(out3 / "result.json").get("status") != "empty":
        failures.append("empty requests status is not empty")

    # missing input
    out4 = tmp / "missing"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(tmp / "nope.json"),
                                 "--task", str(TASK), "--out", str(out4),
                                 "--work", str(tmp / "work4")])
    if code != 0:
        failures.append("missing input crashed")
    elif load(out4 / "result.json").get("status") != "error":
        failures.append("missing input status is not error")

    return finish(failures, tmp)


def finish(failures, tmp):
    print("SELF-TEST", "PASS" if not failures else "FAIL")
    for item in failures:
        print(" -", item)
    print("artifacts:", tmp)
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
