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
    expected_counts = {"turns": 12, "sub_decisions": 13, "trigger": 4,
                       "no_trigger": 7, "clarify": 2, "split_turns": 1}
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
        "T11": ("clarify", "clarify", "full"),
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
