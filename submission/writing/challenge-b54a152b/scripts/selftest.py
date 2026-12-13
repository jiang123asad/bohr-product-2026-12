#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end test for the discussion-drafting Skill."""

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
import defensive  # noqa: E402


def call(cmd):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=env)
    return p.returncode, p.stdout or "", p.stderr or ""


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def main():
    failures = []
    tmp = Path(tempfile.mkdtemp(prefix="defensive-draft-selftest-"))
    out1 = tmp / "run1"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(CASE),
                                 "--task", str(TASK), "--out", str(out1),
                                 "--work", str(tmp / "work1")])
    if code != 0:
        failures.append(f"run.py failed: {stderr[-800:] or stdout[-800:]}")
        return finish(failures, tmp)
    result = load(out1 / "result.json")
    draft = (out1 / "discussion.md").read_text(encoding="utf-8")
    if result.get("status") != "ok":
        failures.append(f"expected status ok, got {result.get('status')}")
    for phrase in ("38%", "82%", "single synthetic feed", "Future work should test"):
        if phrase not in draft:
            failures.append(f"needed content missing: {phrase}")
    for phrase in ("unmeasured factors", "remains to be verified"):
        if phrase in draft:
            failures.append(f"redundant/unverified content entered the draft: {phrase}")
    if len(result.get("claim_map", [])) != 5:
        failures.append(f"claim map size {len(result.get('claim_map', []))} != 5")
    if len(result.get("evidence", [])) != 5:
        failures.append(f"evidence size {len(result.get('evidence', []))} != 5")
    if result.get("language") != "en":
        failures.append(f"explicit output language not preserved: {result.get('language')!r}")
    if any(not row.get("quote") or not row.get("claim_id") for row in result.get("evidence", [])):
        failures.append("evidence rows lack a direct quote or claim id")
    if len(result.get("suppressed", [])) != 3:
        failures.append(f"suppressed size {len(result.get('suppressed', []))} != 3")
    checks = {c["id"]: c["status"] for c in result.get("checklist", [])}
    if any(status != "pass" for status in checks.values()):
        failures.append(f"checklist not all pass: {checks}")
    if len(checks) != 8:
        failures.append("checklist does not have D1-D8")

    code, stdout, stderr = call([sys.executable, str(VALIDATE), "--input", str(CASE),
                                 "--result", str(out1 / "result.json"),
                                 "--report", str(out1 / "validation.json")])
    if code != 0:
        failures.append(f"validate.py failed: {stdout[-800:] or stderr[-800:]}")

    # An agent draft that reintroduces an unsourced caveat is rejected before
    # entry; the safe deterministic baseline remains the clean deliverable.
    bad = "## Principal findings\n\nThe flux declined by 38% within 6 h. Several factors may have contributed to this decline.\n"
    edits = tmp / "bad_draft.md"
    edits.write_text(bad, encoding="utf-8")
    out2 = tmp / "run2"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(CASE),
                                 "--task", str(TASK), "--out", str(out2),
                                 "--work", str(tmp / "work2"), "--edits", str(edits)])
    if code != 0:
        failures.append("agent-draft run failed")
    else:
        r2 = load(out2 / "result.json")
        safe2 = (out2 / "discussion.md").read_text(encoding="utf-8")
        if r2.get("status") != "partial":
            failures.append(f"rejected agent draft status {r2.get('status')} != partial")
        if (r2.get("edit_gate") or {}).get("status") != "rejected":
            failures.append("unsafe agent draft was not rejected by the pre-entry gate")
        if "Several factors may have contributed" in safe2 or "38%" not in safe2:
            failures.append("rejected agent draft contaminated or replaced the safe baseline")
        if any(c["status"] == "fail" for c in r2.get("checklist", [])):
            failures.append("safe fallback manuscript fails its own checklist")
        if not any(row.get("action") == "blocked_before_entry" for row in r2.get("lint_report", [])):
            failures.append("rejected agent edit lacks a blocked_before_entry audit row")
        code, stdout, stderr = call([sys.executable, str(VALIDATE), "--input", str(CASE),
                                     "--result", str(out2 / "result.json"),
                                     "--report", str(out2 / "validation.json")])
        if code != 0:
            failures.append(f"safe fallback validation failed: {stdout[-800:] or stderr[-800:]}")

    # A structure-preserving, sentence-supported agent pass remains usable.
    out2_ok = tmp / "run2_ok"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(CASE),
                                 "--task", str(TASK), "--out", str(out2_ok),
                                 "--work", str(tmp / "work2_ok"),
                                 "--edits", str(out1 / "discussion.md")])
    if code != 0:
        failures.append("supported agent-draft run failed")
    else:
        r2_ok = load(out2_ok / "result.json")
        if r2_ok.get("status") != "ok" or (r2_ok.get("edit_gate") or {}).get("status") != "accepted":
            failures.append("supported agent draft was not accepted by the pre-entry gate")
        if len(r2_ok.get("claim_map", [])) != 5 or len(r2_ok.get("evidence", [])) != 5:
            failures.append("accepted agent draft lost claim/evidence mappings")
        code, stdout, stderr = call([sys.executable, str(VALIDATE), "--input", str(CASE),
                                     "--result", str(out2_ok / "result.json"),
                                     "--report", str(out2_ok / "validation.json")])
        if code != 0:
            failures.append(f"accepted agent draft validation failed: {stdout[-800:] or stderr[-800:]}")

    # Clause-level prevention keeps the supported numeric finding, while a
    # standalone numeric caveat is preserved and escalated instead of erased.
    mixed = "Flux declined by 38%, although several factors may have contributed."
    mixed_issues = defensive.classify_text(mixed, "")
    mixed_clean = defensive.apply_issues(mixed, mixed_issues)
    if mixed_clean != "Flux declined by 38%.":
        failures.append(f"clause-level cleanup damaged the supported finding: {mixed_clean!r}")
    numeric = "Several factors may have contributed at 10 mg/L."
    numeric_issues = defensive.classify_text(numeric, "")
    numeric_clean = defensive.apply_issues(numeric, numeric_issues)
    if numeric_clean != numeric or "10 mg/L" not in numeric_clean:
        failures.append("numeric caveat was silently deleted instead of preserved for review")
    if not any(i.get("kind") == "needs_review" for i in numeric_issues):
        failures.append("numeric preservation safeguard did not leave a needs_review audit decision")
    constraint = "Due to limited resources, only 10 samples were tested."
    unsupported_constraint = defensive.classify_text(constraint, "")
    supported_constraint = defensive.classify_text(constraint, constraint)
    if not any(i["category"] == "resource_disclaimer" and i["kind"] == "redundant"
               for i in unsupported_constraint):
        failures.append("unsupported resource disclaimer was not detected")
    if not any(i["category"] == "resource_disclaimer" and i["kind"] == "necessary"
               for i in supported_constraint):
        failures.append("reported resource constraint did not receive its necessary-limitation exception")

    # Chinese rules use the same decisions as English rules; recorded necessary
    # caution and a named future gap survive, generic/unsourced text does not.
    zh_case = {
        "case_id": "synthetic-defensive-zh-001",
        "language": "zh",
        "materials": [
            {"id": "Z01", "type": "finding", "status": "reported", "text": "通量下降了38%。"},
            {"id": "Z02", "type": "limitation", "status": "reported",
             "text": "结果应谨慎解读，因为研究仅纳入10例患者。"},
            {"id": "Z03", "type": "future", "status": "future", "text": "需要进一步研究天然水体。"},
            {"id": "Z04", "type": "future", "status": "future", "text": "需要进一步研究。"},
            {"id": "Z05", "type": "reported", "status": "reported", "text": "可能存在其他因素。"},
        ],
        "outline": [{"id": "ZO01", "status": "unverified", "text": "待核实其他机制。"}],
        "output_contract": {"fields": ["case_id", "manuscript", "evidence", "status"],
                            "language": "zh"},
    }
    zh_path = tmp / "zh" / "case.json"
    zh_path.parent.mkdir(parents=True, exist_ok=True)
    zh_path.write_text(json.dumps(zh_case, ensure_ascii=False), encoding="utf-8")
    out_zh = tmp / "zh_out"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(zh_path),
                                 "--task", str(TASK), "--out", str(out_zh),
                                 "--work", str(tmp / "work_zh")])
    if code != 0:
        failures.append(f"Chinese regression run failed: {stderr[-800:] or stdout[-800:]}")
    else:
        rz = load(out_zh / "result.json")
        ztext = (out_zh / "discussion.md").read_text(encoding="utf-8")
        for phrase in ("## 主要发现", "## 局限性", "## 未来研究方向",
                       "38%", "仅纳入10例患者", "需要进一步研究天然水体"):
            if phrase not in ztext:
                failures.append(f"Chinese necessary content/structure missing: {phrase}")
        for phrase in ("需要进一步研究。", "可能存在其他因素", "待核实其他机制"):
            if phrase in ztext:
                failures.append(f"Chinese redundant/unverified content entered draft: {phrase}")
        if rz.get("status") != "ok" or len(rz.get("claim_map", [])) != 3:
            failures.append(f"Chinese regression status/claims wrong: {rz.get('status')}, {len(rz.get('claim_map', []))}")
        if rz.get("language") != "zh" or len(rz.get("evidence", [])) != 3:
            failures.append("Chinese output contract/evidence mapping not preserved")
        code, stdout, stderr = call([sys.executable, str(VALIDATE), "--input", str(zh_path),
                                     "--result", str(out_zh / "result.json"),
                                     "--report", str(out_zh / "validation.json")])
        if code != 0:
            failures.append(f"Chinese regression validation failed: {stdout[-800:] or stderr[-800:]}")

    # empty records
    empty_case = json.loads(CASE.read_text(encoding="utf-8"))
    empty_case["case_id"] = "synthetic-defensive-empty-001"
    empty_case["materials"] = []
    empty_case["outline"] = []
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
    else:
        code, stdout, stderr = call([sys.executable, str(VALIDATE), "--input", str(empty_path),
                                     "--result", str(out3 / "result.json"),
                                     "--report", str(out3 / "validation.json")])
        if code != 0:
            failures.append(f"empty result should validate without a manuscript: {stdout[-500:]}")

    # missing input
    out4 = tmp / "missing"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(tmp / "nope.json"),
                                 "--task", str(TASK), "--out", str(out4),
                                 "--work", str(tmp / "work4")])
    if code != 0:
        failures.append("missing input crashed")
    elif load(out4 / "result.json").get("status") != "error":
        failures.append("missing input status is not error")
    else:
        code, stdout, stderr = call([sys.executable, str(VALIDATE),
                                     "--input", str(tmp / "nope.json"),
                                     "--result", str(out4 / "result.json"),
                                     "--report", str(out4 / "validation.json")])
        if code != 0:
            failures.append(f"error result should validate without a manuscript: {stdout[-500:]}")

    return finish(failures, tmp)


def finish(failures, tmp):
    print("SELF-TEST", "PASS" if not failures else "FAIL")
    for item in failures:
        print(" -", item)
    print("artifacts:", tmp)
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
