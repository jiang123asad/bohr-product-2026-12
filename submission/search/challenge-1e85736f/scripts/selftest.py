#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end self-test for the latest-literature tracking Skill.

All records are synthetic. Checks change classification, timezone-safe window
boundaries, version chains, retraction vs absence, newly-indexed-old handling,
alert suppression (missing date, outside window, cooldown, budget, delivered),
determinism, state replay and the validator.
"""

from __future__ import annotations

import copy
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


def run(cmd):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env)
    return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    failures = []
    tmp = Path(tempfile.mkdtemp(prefix="tracking-selftest-"))
    out1, out2 = tmp / "run1", tmp / "run2"

    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(CASE),
                                "--task", str(tmp / "none.md"), "--out", str(out1)])
    if code != 0:
        print("SELF-TEST FAIL")
        print(" - run.py failed:", stderr or stdout)
        return 1
    result = load(out1 / "result.json")
    if result.get("status") != "partial":
        failures.append(f"status {result.get('status')} != partial (one undated change)")
    counts = result.get("counts", {})
    expected_counts = {"previous_records": 5, "current_records": 11, "new": 6,
                       "updated": 2, "retracted": 1, "unchanged": 1, "absent": 1}
    for key, value in expected_counts.items():
        if counts.get(key) != value:
            failures.append(f"counts.{key}={counts.get(key)} != {value}")

    changes = {c["work_key"]: c for c in result.get("changes", [])}
    c1 = changes.get("doi:10.1000/track.2025.001")
    if not c1 or c1["change_type"] != "updated" or c1["change_subtype"] != "new_version":
        failures.append("c1 was not classified as updated/new_version")
    pre = changes.get("arxiv:2401.00001")
    if not pre or pre["change_type"] != "updated" or pre["change_subtype"] != "preprint_to_published":
        failures.append("preprint -> published was not classified correctly")
    ret = changes.get("doi:10.1000/track.2025.003")
    if not ret or ret["change_type"] != "retracted":
        failures.append("retraction was not detected")
    absent = changes.get("doi:10.1000/track.2025.005")
    if not absent or absent["change_type"] != "absent":
        failures.append("previous-only work was not classified as absent")
    if absent and absent["change_type"] == "retracted":
        failures.append("absence was incorrectly reported as retraction")

    c8 = changes.get("doi:10.1000/track.2026.014")
    if not c8 or c8["in_window"] is not True:
        failures.append("2026-02-28T16:30Z was not converted into the 2026-03 window (Asia/Shanghai)")
    if c8 and c8["event_date"] != "2026-03-01T00:30:00+08:00":
        failures.append(f"c8 event date {c8.get('event_date')} is not the expected +08:00 instant")
    c7 = changes.get("doi:10.1000/track.2026.013")
    if not c7 or c7["in_window"] is not False:
        failures.append("record exactly at the exclusive window end was not excluded")
    old = changes.get("doi:10.1000/track.2025.020")
    if not old or old["change_subtype"] != "newly_indexed_old":
        failures.append("late-indexed old paper was not marked newly_indexed_old")

    chains = {c["work_key"]: c for c in result.get("version_chains", [])}
    if "arxiv:2401.00001" not in chains:
        failures.append("preprint -> published version chain missing")
    else:
        types = [t["type"] for t in chains["arxiv:2401.00001"]["transitions"]]
        if "preprint_to_published" not in types:
            failures.append("version chain lacks preprint_to_published transition")

    alerts = result.get("alerts", {})
    if len(alerts.get("to_send", [])) != 5:
        failures.append(f"alerts to send {len(alerts.get('to_send', []))} != 5")
    if not alerts.get("to_send") or alerts["to_send"][0]["severity"] != "critical":
        failures.append("retraction alert is not first / not critical")
    reasons = {s["reason"] for s in alerts.get("suppressed", [])}
    for reason in ("outside_window", "missing_event_date", "newly_indexed_old_literature"):
        if reason not in reasons:
            failures.append(f"suppression reason {reason} missing")

    if result.get("window", {}).get("boundary_rule") != "[start, end)":
        failures.append("window boundary rule is not half-open")
    if result.get("window", {}).get("timezone") != "Asia/Shanghai":
        failures.append("window timezone was not preserved")
    contract = load(CASE).get("output_contract")
    if result.get("output_contract") != contract:
        failures.append("output_contract was not preserved verbatim")
    if result.get("notes") != result.get("summary"):
        failures.append("contract alias 'notes' was not filled")

    code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input", str(CASE),
                                "--result", str(out1 / "result.json")])
    if code != 0:
        failures.append(f"validate.py failed: {stderr or stdout}")
    else:
        report = json.loads(stdout)
        if report.get("errors"):
            failures.append(f"validator errors: {report['errors']}")

    # Determinism
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(CASE),
                                "--task", str(tmp / "none.md"), "--out", str(out2)])
    if code != 0:
        failures.append(f"second run failed: {stderr or stdout}")
    else:
        result2 = load(out2 / "result.json")
        sig1 = [(c["work_key"], c["change_type"], c.get("alert_id")) for c in result["changes"]]
        sig2 = [(c["work_key"], c["change_type"], c.get("alert_id")) for c in result2["changes"]]
        if sig1 != sig2:
            failures.append("change/alert ids are not deterministic across runs")

    # Delivery state: a replay with the previous result must suppress every alert.
    out3 = tmp / "replay"
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(CASE),
                                "--task", str(tmp / "none.md"), "--out", str(out3),
                                "--state", str(out1 / "result.json")])
    if code != 0:
        failures.append(f"state replay failed: {stderr or stdout}")
    else:
        replay = load(out3 / "result.json")
        if replay["alerts"]["to_send"]:
            failures.append("state replay re-sent already delivered alerts")
        if not any(s["reason"] == "already_delivered" for s in replay["alerts"]["suppressed"]):
            failures.append("state replay did not record already_delivered")

    # Budget suppression
    budget_case = copy.deepcopy(load(CASE))
    budget_case["subscription"]["max_alerts_per_window"] = 2
    budget_case["case_id"] = "synthetic-tracking-budget"
    budget_path = tmp / "budget.json"
    budget_path.write_text(json.dumps(budget_case, ensure_ascii=False), encoding="utf-8")
    out4 = tmp / "budget"
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(budget_path),
                                "--task", str(tmp / "none.md"), "--out", str(out4)])
    if code != 0:
        failures.append(f"budget run failed: {stderr or stdout}")
    else:
        budget = load(out4 / "result.json")
        if len(budget["alerts"]["to_send"]) != 2:
            failures.append("max_alerts_per_window was not enforced")
        if not any(s["reason"] == "budget_exceeded" for s in budget["alerts"]["suppressed"]):
            failures.append("budget_exceeded suppression was not recorded")

    # Cooldown suppression
    cool_case = copy.deepcopy(load(CASE))
    cool_case["case_id"] = "synthetic-tracking-cooldown"
    cool_case["delivery_state"] = {
        "recent_alerts": [{
            "alert_id": "synthetic-prior-alert",
            "work_key": "doi:10.1000/track.2026.014",
            "at": "2026-02-28T12:00:00+08:00",
        }]
    }
    cool_path = tmp / "cooldown.json"
    cool_path.write_text(json.dumps(cool_case, ensure_ascii=False), encoding="utf-8")
    out5 = tmp / "cooldown"
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(cool_path),
                                "--task", str(tmp / "none.md"), "--out", str(out5)])
    if code != 0:
        failures.append(f"cooldown run failed: {stderr or stdout}")
    else:
        cool = load(out5 / "result.json")
        if not any(s["work_key"] == "doi:10.1000/track.2026.014" and s["reason"] == "cooldown"
                   for s in cool["alerts"]["suppressed"]):
            failures.append("cooldown suppression was not applied")

    # Empty and missing cases
    empty_path = tmp / "empty.json"
    empty_path.write_text(json.dumps({
        "case_id": "synthetic-tracking-empty",
        "window": {"start": "2026-03-01T00:00:00Z", "end": "2026-04-01T00:00:00Z"},
        "previous_snapshot": [], "current_snapshot": [],
    }), encoding="utf-8")
    out6 = tmp / "empty"
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(empty_path),
                                "--task", str(tmp / "none.md"), "--out", str(out6)])
    if code != 0:
        failures.append(f"empty run failed: {stderr or stdout}")
    else:
        if load(out6 / "result.json")["status"] != "empty":
            failures.append("empty snapshots did not produce status empty")

    out7 = tmp / "missing"
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(tmp / "absent.json"),
                                "--task", str(tmp / "none.md"), "--out", str(out7)])
    if code != 0:
        failures.append(f"missing-case run failed: {stderr or stdout}")
    else:
        if load(out7 / "result.json")["status"] != "error":
            failures.append("missing case did not produce status error")

    print("SELF-TEST", "PASS" if not failures else "FAIL")
    for item in failures:
        print(" -", item)
    print("artifacts:", tmp)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
