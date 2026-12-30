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

    # New checks: contract field self-check, exact source/draft spans, and
    # the before/after rewrite audit with unchanged/rejected items.
    contract_check = result.get("contract_check") or {}
    if not contract_check.get("ok") or not contract_check.get("verbatim_preserved"):
        failures.append("contract_check did not pass on the synthetic example")
    if (contract_check.get("counts") or {}).get("fields") != 7:
        failures.append(f"contract_check field count wrong: {contract_check.get('counts')}")
    if (contract_check.get("counts") or {}).get("ok") != 7:
        failures.append(f"contract_check did not mark all 7 fields ok: {contract_check.get('counts')}")
    contract_file = out1 / "contract_checklist.json"
    if not contract_file.exists():
        failures.append("contract_checklist.json was not written")
    elif load(contract_file).get("counts") != contract_check.get("counts"):
        failures.append("contract_checklist.json differs from result.contract_check")
    audit_path = out1 / "rewrite_audit.json"
    audit_csv = out1 / "rewrite_audit.csv"
    if not audit_path.exists() or not audit_csv.exists():
        failures.append("rewrite_audit.json/csv were not written")
    else:
        audit_doc = load(audit_path)
        if len(audit_doc.get("rows", [])) != 7:
            failures.append("rewrite_audit.json does not contain the seven input sentences")
    rewrite_summary = result.get("rewrite_summary") or {}
    if (rewrite_summary.get("total") != 7 or rewrite_summary.get("unchanged") != 5
            or rewrite_summary.get("suppressed_unverified") != 1
            or rewrite_summary.get("suppressed_redundant") != 1
            or rewrite_summary.get("meaning_check_fail") != 0):
        failures.append(f"rewrite_summary unexpected: {rewrite_summary}")
    if len(result.get("unchanged_items", [])) != 5:
        failures.append("unchanged_items does not list the five unchanged sentences")
    rejected_keys = {(r.get("record_id"), r.get("locator"))
                     for r in result.get("rejected_items", [])}
    for key in (("M06", "M06¶1§1.1"), ("M07", "M07¶1§1.1"), ("O03", "outline")):
        if key not in rejected_keys:
            failures.append(f"rejected_items misses {key}")
    audit_rows = {r.get("locator"): r for r in result.get("rewrite_audit", [])}
    if (audit_rows.get("M01¶1§1.1") or {}).get("action") != "unchanged":
        failures.append("M01 rewrite audit row is not marked unchanged")
    if (audit_rows.get("M06¶1§1.1") or {}).get("action") != "suppressed_unverified":
        failures.append("M06 rewrite audit row is not marked suppressed_unverified")
    if (audit_rows.get("M07¶1§1.1") or {}).get("action") != "suppressed_redundant":
        failures.append("M07 rewrite audit row is not marked suppressed_redundant")
    ev0 = (result.get("evidence") or [{}])[0]
    qspan = ev0.get("quote_span") or {}
    dspan = ev0.get("draft_span") or {}
    if (qspan.get("start"), qspan.get("end")) != (0, len(ev0.get("quote", ""))):
        failures.append(f"evidence quote_span wrong: {qspan}")
    if draft[dspan.get("start", 0):dspan.get("end", 0)] != ev0.get("claim"):
        failures.append("evidence draft_span does not locate the claim sentence in discussion.md")
    for claim in result.get("claim_map", []):
        cspan = claim.get("draft_span") or {}
        if draft[cspan.get("start", 0):cspan.get("end", 0)] != claim.get("sentence"):
            failures.append("claim draft_span does not locate its sentence in discussion.md")
            break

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
        blocked_audit = [row for row in r2.get("rewrite_audit", [])
                         if row.get("action") == "blocked_before_entry"]
        if not blocked_audit:
            failures.append("rejected agent draft lacks blocked_before_entry rewrite audit rows")
        if (r2.get("rewrite_summary") or {}).get("blocked_before_entry") != len(blocked_audit):
            failures.append("blocked_before_entry count disagrees with rewrite_summary")
        if not any(r.get("source") == "agent_draft" for r in r2.get("rejected_items", [])):
            failures.append("rejected agent draft lacks rejected_items entries")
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
        if (r2_ok.get("rewrite_summary") or {}).get("blocked_before_entry") != 0:
            failures.append("accepted agent draft unexpectedly has blocked rewrite rows")
        code, stdout, stderr = call([sys.executable, str(VALIDATE), "--input", str(CASE),
                                     "--result", str(out2_ok / "result.json"),
                                     "--report", str(out2_ok / "validation.json")])
        if code != 0:
            failures.append(f"accepted agent draft validation failed: {stdout[-800:] or stderr[-800:]}")

    # End-to-end rewrite audit: a mixed finding/caveat sentence is cleaned
    # before entry, its numbers are preserved, and an unknown contract key is
    # reported as a warning rather than silently dropped.
    mixed_case = {
        "case_id": "synthetic-defensive-mixed-001",
        "language": "en",
        "materials": [
            {"id": "X01", "type": "finding", "status": "reported",
             "text": "Flux declined by 38%, although several factors may have contributed."},
            {"id": "X02", "type": "finding", "status": "reported",
             "text": "Backwashing recovered 82% of the initial flux."},
        ],
        "outline": [],
        "output_contract": {
            "fields": [
                {"name": "case_id", "type": "string"},
                {"name": "manuscript", "type": "string", "required": True},
                {"name": "claim_map", "type": "array"},
                {"name": "unknown_extra", "type": "string"},
            ],
            "language": "en",
        },
    }
    mixed_path = tmp / "mixed" / "case.json"
    mixed_path.parent.mkdir(parents=True, exist_ok=True)
    mixed_path.write_text(json.dumps(mixed_case, ensure_ascii=False), encoding="utf-8")
    out_mixed = tmp / "mixed_out"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(mixed_path),
                                 "--task", str(TASK), "--out", str(out_mixed),
                                 "--work", str(tmp / "work_mixed")])
    if code != 0:
        failures.append(f"mixed rewrite case crashed: {stderr[-800:] or stdout[-800:]}")
    else:
        rm = load(out_mixed / "result.json")
        mtext = (out_mixed / "discussion.md").read_text(encoding="utf-8")
        if "Flux declined by 38%." not in mtext or "several factors" in mtext:
            failures.append("mixed finding/caveat sentence was not cleaned before entry")
        if "82%" not in mtext:
            failures.append("unchanged numeric finding was lost in mixed case")
        msum = rm.get("rewrite_summary") or {}
        if msum.get("cleaned") != 1 or msum.get("unchanged") != 1:
            failures.append(f"mixed rewrite_summary unexpected: {msum}")
        if msum.get("meaning_check_fail") != 0:
            failures.append("mixed cleanup failed its meaning-preservation check")
        cleaned_row = next((row for row in rm.get("rewrite_audit", [])
                            if row.get("action") == "cleaned"), None)
        if not cleaned_row:
            failures.append("mixed case lacks a cleaned rewrite audit row")
        else:
            pres = cleaned_row.get("preservation") or {}
            if not pres.get("numbers_preserved") or pres.get("meaning_check") != "pass":
                failures.append("cleaned rewrite row did not verify number/meaning preservation")
            if cleaned_row.get("after") != "Flux declined by 38%.":
                failures.append(f"cleaned rewrite row after is wrong: {cleaned_row.get('after')!r}")
        mcc = rm.get("contract_check") or {}
        if not mcc.get("ok"):
            failures.append("mixed contract self-check should stay ok with one warning")
        if (mcc.get("counts") or {}).get("warn") != 1 or "unknown_extra" not in (mcc.get("unmapped") or []):
            failures.append(f"unknown contract key was not reported as a warning: {mcc.get('counts')}")
        code, stdout, stderr = call([sys.executable, str(VALIDATE), "--input", str(mixed_path),
                                     "--result", str(out_mixed / "result.json"),
                                     "--report", str(out_mixed / "validation.json")])
        if code != 0:
            failures.append(f"mixed case validation failed: {stdout[-800:] or stderr[-800:]}")

    # A contract field with the wrong declared type fails its self-check.
    bad_contract_case = {
        "case_id": "synthetic-defensive-bad-contract-001",
        "materials": [{"id": "Y01", "type": "finding", "status": "reported",
                       "text": "Flux declined by 38%."}],
        "outline": [],
        "output_contract": {"fields": [{"name": "manuscript", "type": "array"}]},
    }
    bad_contract_path = tmp / "bad_contract" / "case.json"
    bad_contract_path.parent.mkdir(parents=True, exist_ok=True)
    bad_contract_path.write_text(json.dumps(bad_contract_case, ensure_ascii=False), encoding="utf-8")
    out_bad_contract = tmp / "bad_contract_out"
    code, stdout, stderr = call([sys.executable, str(RUN), "--input", str(bad_contract_path),
                                 "--task", str(TASK), "--out", str(out_bad_contract),
                                 "--work", str(tmp / "work_bad_contract")])
    if code != 0:
        failures.append("bad-contract case crashed")
    else:
        rbc = load(out_bad_contract / "result.json")
        if (rbc.get("contract_check") or {}).get("ok"):
            failures.append("bad contract type was not caught by contract_check")
        code, stdout, stderr = call([sys.executable, str(VALIDATE),
                                     "--input", str(bad_contract_path),
                                     "--result", str(out_bad_contract / "result.json"),
                                     "--report", str(out_bad_contract / "validation.json")])
        if code == 0:
            failures.append("validator accepted a result with a contract type mismatch")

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
