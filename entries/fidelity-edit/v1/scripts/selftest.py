#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end test for the AI-like prose editor."""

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


def call(cmd):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=env)
    return p.returncode, p.stdout or "", p.stderr or ""


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def main():
    failures = []
    tmp = Path(tempfile.mkdtemp(prefix="ai-edit-selftest-"))
    out1 = tmp / "run1"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(CASE),
                                 "--task", str(TASK), "--out", str(out1),
                                 "--work", str(tmp / "work1")])
    if code != 0:
        failures.append(f"run.py failed: {stderr[-800:] or stdout[-800:]}")
        return finish(failures, tmp)
    result = load(out1 / "result.json")
    edited = (out1 / "edited_manuscript.md").read_text(encoding="utf-8")
    if result.get("status") != "partial":
        failures.append(f"expected partial (one flagged triad), got {result.get('status')}")
    for phrase in ("Moreover,", "In recent years,", "It is important to note that", "may potentially"):
        if phrase in edited:
            failures.append(f"unrewritten phrase remains: {phrase}")
    for phrase in ("may recover 82%", "rather than pressure drift", "clarifies membrane fouling"):
        if phrase not in edited:
            failures.append(f"expected rewrite missing: {phrase}")
    if "for for" in edited:
        failures.append("duplicated preposition after rewrite")
    rows = result.get("feature_ledger", [])
    if len(rows) < 10:
        failures.append(f"too few features detected: {len(rows)}")
    ids = [r["feature_id"] for r in rows]
    if len(ids) != len(set(ids)):
        failures.append("feature ids are not unique")
    actions = {r["action"] for r in rows}
    if not {"rewrite", "delete", "flag"} <= actions:
        failures.append(f"missing action kinds: {actions}")
    if result.get("coverage", {}).get("features") != len(rows):
        failures.append("coverage does not match ledger")
    if result.get("fidelity", {}).get("numbers", {}).get("before") != 3:
        failures.append("number count changed in fidelity report")
    if not (out1 / "edit_diff.patch").exists():
        failures.append("edit_diff.patch missing")
    if not result.get("diff_text"):
        failures.append("diff_text is empty")

    code, stdout, stderr = call([sys.executable, str(VALIDATE), "--input", str(CASE),
                                 "--result", str(out1 / "result.json"),
                                 "--report", str(out1 / "validation.json")])
    if code != 0:
        failures.append(f"validate.py failed: {stdout[-800:] or stderr[-800:]}")

    # new artifacts and checklist / scope / contract fields
    for name in ("fidelity_checklist.md", "fidelity_checklist.csv", "replacements.md",
                 "sentence_changes.md", "stats.json", "ai_feature_checklist.json"):
        if not (out1 / name).exists():
            failures.append(f"{name} missing")
    checklist = result.get("fidelity_checklist", [])
    if [r["target_id"] for r in checklist] != [t["id"] for t in result.get("targets", [])]:
        failures.append("fidelity_checklist does not cover all targets in order")
    statuses = {r["target_id"]: r["status"] for r in checklist}
    if statuses.get("E03") != "flagged":
        failures.append(f"E03 checklist status {statuses.get('E03')} != flagged")
    if statuses.get("E01") != "ok":
        failures.append(f"E01 checklist status {statuses.get('E01')} != ok")
    if len(result.get("replacements", [])) != 6:
        failures.append("replacements count != 6")
    if not result.get("sentence_changes"):
        failures.append("sentence_changes is empty")
    if not result.get("scope_check", {}).get("locked_scope_ok"):
        failures.append("locked scope check is not ok")
    if not result.get("contract_selfcheck", {}).get("ok"):
        failures.append(f"contract selfcheck not ok: {result.get('contract_selfcheck')}")
    stats = result.get("stats", {}).get("global", {})
    if stats.get("features_before_total", 0) <= stats.get("features_after_total", 0):
        failures.append("stats do not show a feature reduction")

    # agent override: preserve the flagged triad -> no author decision remains
    edits = {"features": {"F0004": {"action": "keep", "note": "author keeps the triad"}}}
    edits_path = tmp / "edits.json"
    edits_path.write_text(json.dumps(edits, ensure_ascii=False), encoding="utf-8")
    out2 = tmp / "run2"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(CASE),
                                 "--task", str(TASK), "--out", str(out2),
                                 "--work", str(tmp / "work2"), "--edits", str(edits_path)])
    if code != 0:
        failures.append("override run failed")
    else:
        r2 = load(out2 / "result.json")
        if r2.get("status") != "ok":
            failures.append(f"override run status {r2.get('status')} != ok")
        kept = [r for r in r2.get("feature_ledger", []) if r["feature_id"] == "F0004"]
        if not kept or kept[0]["action"] != "keep":
            failures.append("agent keep override was not applied")

    # empty input
    empty_case = json.loads(CASE.read_text(encoding="utf-8"))
    empty_case["case_id"] = "synthetic-ai-empty-001"
    empty_case["manuscript"] = ""
    empty_case["targets"] = []
    empty_path = tmp / "empty" / "case.json"
    empty_path.parent.mkdir(parents=True, exist_ok=True)
    empty_path.write_text(json.dumps(empty_case, ensure_ascii=False), encoding="utf-8")
    out3 = tmp / "empty_out"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(empty_path),
                                 "--task", str(TASK), "--out", str(out3),
                                 "--work", str(tmp / "work3")])
    if code != 0:
        failures.append("empty case crashed")
    elif load(out3 / "result.json").get("status") != "empty":
        failures.append("empty case status is not empty")

    # missing input
    out4 = tmp / "missing"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(tmp / "nope.json"),
                                 "--task", str(TASK), "--out", str(out4),
                                 "--work", str(tmp / "work4")])
    if code != 0:
        failures.append("missing input crashed")
    elif load(out4 / "result.json").get("status") != "error":
        failures.append("missing input status is not error")

    # locked target from config is preserved verbatim
    locked_case = json.loads(CASE.read_text(encoding="utf-8"))
    locked_case["case_id"] = "synthetic-ai-locked-001"
    locked_case["config"] = {"locked_targets": ["E06"], "genre": "synthetic",
                             "author_requirements": ["keep the closing sentence"]}
    locked_path = tmp / "locked" / "case.json"
    locked_path.parent.mkdir(parents=True, exist_ok=True)
    locked_path.write_text(json.dumps(locked_case, ensure_ascii=False), encoding="utf-8")
    out5 = tmp / "locked_out"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(locked_path),
                                 "--task", str(TASK), "--out", str(out5),
                                 "--work", str(tmp / "work5")])
    if code != 0:
        failures.append("locked case crashed")
    else:
        r5 = load(out5 / "result.json")
        row6 = [r for r in r5.get("fidelity_checklist", []) if r["target_id"] == "E06"]
        if not row6 or row6[0]["status"] != "locked" or row6[0]["changed"]:
            failures.append("locked target E06 was not preserved")
        if r5.get("config_used", {}).get("locked_scope") != ["E06"]:
            failures.append("config_used does not record the locked target")

    # pure-function fidelity checks on synthetic strings
    failures.extend(fidelity_unit_checks())
    return finish(failures, tmp)


def fidelity_unit_checks():
    from fidelity import check_target, expected_deltas, sentence_comparison

    bad = []

    def expect_error(name, before, after):
        r = check_target(before, after)
        if r["ok"] or not r["errors"]:
            bad.append(f"fidelity did not reject: {name}")

    def expect_ok(name, before, after, expected=None):
        r = check_target(before, after, expected=expected)
        if not r["ok"]:
            bad.append(f"fidelity rejected valid rewrite ({name}): {r['errors']}")

    expect_error("number lost", "The yield was 82% after 6 h [12].",
                 "The yield was 82% after several hours [12].")
    expect_error("citation changed", "The result was reported earlier [12].",
                 "The result was reported earlier [13].")
    expect_error("quote changed", 'The author wrote "the first result" in [4].',
                 'The author wrote "a first result" in [4].')
    expect_error("plan turned into completed research",
                 "The validation will be tested in 2026.",
                 "The validation was tested in 2026.")
    expect_error("negation added", "The decline was caused by drift.",
                 "The decline was not caused by drift.")
    expect_error("condition lost", "Samples were included only when pH was 7.",
                 "Samples were included at pH 7.")
    expect_error("boundary lost", "In this study, the effect was small.",
                 "The effect was small.")
    expect_error("causal wording added", "The two variables were correlated.",
                 "The two variables were correlated, so X causes Y.")
    expect_ok("neutral rewrite keeps numbers",
              "It plays a crucial role in raising the yield from 40% to 52%.",
              "It contributes to raising the yield from 40% to 52%.")
    before = "The decline was not caused by pressure drift but by cake formation."
    after = "The decline was caused by cake formation rather than pressure drift."
    action = {"action": "rewrite", "before": "not caused by pressure drift but by cake formation",
              "replacement": "caused by cake formation rather than pressure drift"}
    expect_ok("contrast rewrite negation explained", before, after, expected_deltas([action]))
    hedge_action = {"action": "rewrite", "before": "may potentially", "replacement": "may"}
    expect_ok("double hedge collapse explained",
              "Backwashing may potentially recover 82% of the flux.",
              "Backwashing may recover 82% of the flux.",
              expected_deltas([hedge_action]))
    review = check_target("Backwashing may recover 82% of the flux.",
                          "Backwashing may possibly recover 82% of the flux.")
    if review["ok"] or not review["review"]:
        bad.append("added hedge was not flagged for review")
    rows = sentence_comparison(before, after, [dict(action, rationale="state positively",
                                                      feature={"sentence_text": before})])
    if not rows or rows[0]["action"] != "revised" or "state positively" not in rows[0]["reason"]:
        bad.append("sentence_comparison did not produce original/revised/reason")
    return bad


def finish(failures, tmp):
    print("SELF-TEST", "PASS" if not failures else "FAIL")
    for item in failures:
        print(" -", item)
    print("artifacts:", tmp)
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
