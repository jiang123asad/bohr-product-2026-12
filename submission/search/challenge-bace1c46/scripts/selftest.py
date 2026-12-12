#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end self-test for the research-quality appraisal package.

SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER.  All studies, quotes and ids are
invented.  The test checks appraisal logic, evidence anchors, the separation of
``not_reported`` from ``high`` risk, optional agent overrides, validation and
determinism.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
EXAMPLE = PKG / "examples" / "mini_case.json"
JUDGMENTS = PKG / "examples" / "mini_judgments.json"
NONE = PKG / "examples" / "none.md"
RUN = HERE / "run.py"
VALIDATE = HERE / "validate.py"

sys.path.insert(0, str(HERE))
import run  # noqa: E402

FAILS = []


def check(cond, message):
    if not cond:
        FAILS.append(message)


def invoke(args):
    return subprocess.run(
        [sys.executable] + args,
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )


def main():
    if not EXAMPLE.exists():
        print("SELF-TEST FAIL: missing synthetic example")
        return 1

    with tempfile.TemporaryDirectory(prefix="quality-selftest-") as tmp:
        tmp = Path(tmp)
        out = tmp / "out"
        proc = invoke([str(RUN), "--input", str(EXAMPLE), "--task", str(NONE), "--out", str(out)])
        check(proc.returncode == 0, f"run.py exit {proc.returncode}: {proc.stderr[:400]}")
        result_path = out / "result.json"
        check(result_path.exists(), "result.json not written")
        if not result_path.exists():
            print("SELF-TEST FAIL")
            for f in FAILS:
                print(" -", f)
            return 1
        result = json.loads(run.read_text(result_path))
        case = json.loads(run.read_text(EXAMPLE))
        studies = {s["study_id"]: s for s in result.get("studies", [])}

        check(result["status"] == "partial", "status should be partial because s3 is abstract-only")
        check(result["case_id"] == "synthetic-quality-001", "case_id")
        check(result["counts"]["studies"] == 4, "four studies expected")
        check(result["counts"]["designs"].get("rct") == 2, "two RCTs expected")
        check(result["counts"]["designs"].get("cohort") == 1, "one cohort expected")
        check(result["counts"]["designs"].get("systematic_review") == 1, "one review expected")
        check(result["counts"]["abstract_only_studies"] == 1, "one abstract-only study expected")
        check(result["counts"]["high_risk_studies"] == 1, "one high-risk study expected")
        check(result["counts"]["agent_judgments_applied"] == 0, "no agent judgments by default")

        # --- s1: well-reported RCT -----------------------------------------
        s1 = studies.get("s1", {})
        check(s1.get("design", {}).get("label") == "rct", "s1 design rct")
        check(s1.get("overall_confidence") == "high", "s1 overall confidence high")
        check(not s1.get("high_risk_domains"), "s1 should have no high-risk domain")
        check(s1.get("precision", {}).get("precision_judgment") == "adequate", "s1 precision adequate")
        check(s1.get("directness", {}).get("overall") == "direct", "s1 direct")
        check((s1.get("reporting", {}).get("reporting_completeness") or 0) >= 0.8, "s1 reporting >=0.8")
        check("deviations_from_intervention" in s1.get("not_reported_domains", []), "s1 ITT not reported")

        # --- s2: explicit negative evidence, not absence --------------------
        s2 = studies.get("s2", {})
        check(s2.get("design", {}).get("label") == "cohort", "s2 design cohort")
        check("missing_data" in s2.get("high_risk_domains", []), "s2 missing data high risk")
        check("selective_reporting" in s2.get("high_risk_domains", []), "s2 not pre-registered high risk")
        check(s2.get("overall_confidence") == "very_low", "s2 overall confidence very_low")
        check("selection" in s2.get("not_reported_domains", []), "s2 selection not reported")
        check("domain:missing_data" in s2.get("high_risk", []), "s2 high_risk list contains missing_data")
        check("domain:selection" in s2.get("not_reported", []), "s2 not_reported list contains selection")

        # --- s3: abstract only; absence is not high risk --------------------
        s3 = studies.get("s3", {})
        check(s3.get("design", {}).get("label") == "rct", "s3 design rct")
        check(s3.get("full_text_available") is False, "s3 abstract only")
        check(s3.get("text_source") == "abstract", "s3 text source abstract")
        check(not s3.get("high_risk_domains"), "s3 must not turn not_reported into high risk")
        check(len(s3.get("not_reported_domains", [])) >= 3, "s3 has >=3 not_reported domains")
        check(s3.get("overall_confidence") == "low", "s3 overall confidence low")
        check(s3.get("precision", {}).get("precision_judgment") == "very_limited", "s3 precision very_limited")
        check("A randomized trial" in run.read_text(EXAMPLE), "s3 quote anchor exists in example")

        # --- s4: systematic review -----------------------------------------
        s4 = studies.get("s4", {})
        check(s4.get("design", {}).get("label") == "systematic_review", "s4 design systematic_review")
        check(all(d["judgment"] == "low" for d in s4.get("domains", [])), "s4 all domains low")
        check(s4.get("directness", {}).get("overall") == "direct", "s4 direct")
        check(s4.get("overall_confidence") == "moderate", "s4 moderate due to limited precision")

        # --- evidence anchors ----------------------------------------------
        texts = {}
        for i, raw in enumerate(run.extract_studies(case)):
            sid = run.norm_space(run.pick(raw, run.ID_KEYS)[0]) or f"S{i + 1:03d}"
            text, _sec, _full, _src, _warn, _abs = run.build_text(raw, EXAMPLE.parent)
            texts[sid] = text
        for study in result["studies"]:
            sid = study["study_id"]
            for domain in study["domains"]:
                if domain["judgment"] in ("low", "high", "some_concerns"):
                    check(bool(domain["evidence"]), f"{sid}/{domain['domain']} lacks evidence")
                for ev in domain["evidence"]:
                    check(run.evidence_verbatim(texts.get(sid, ""), ev.get("quote", ""), ev.get("offset")),
                          f"{sid}/{domain['domain']} quote not verbatim")
            check(not (set(study.get("not_reported_domains", [])) & set(study.get("high_risk_domains", []))),
                  f"{sid}: not_reported and high risk overlap")

        # --- no invented metrics -------------------------------------------
        check(result["scoring"]["numeric_quality_score"] is None, "no numeric quality score")
        check(result["scoring"]["impact_factor"] is None, "no impact factor")
        check(result["output_contract"] == case["output_contract"], "contract echoed verbatim")
        check(result["contract_compliance"].get("present") is True, "contract compliance present")

        # --- independent validation ----------------------------------------
        proc = invoke([str(VALIDATE), "--input", str(EXAMPLE), "--result", str(result_path)])
        check(proc.returncode == 0, f"validate.py failed: {proc.stdout[:600]} {proc.stderr[:300]}")
        report = json.loads(proc.stdout) if proc.stdout.strip().startswith("{") else {"ok": False}
        check(report.get("ok") is True, "validator reports ok")
        check(report.get("errors") == [], "validator reports no errors")

        # --- optional agent judgment path ----------------------------------
        out2 = tmp / "out_judged"
        proc = invoke([str(RUN), "--input", str(EXAMPLE), "--task", str(NONE),
                       "--out", str(out2), "--judgments", str(JUDGMENTS)])
        check(proc.returncode == 0, "judged run exit")
        judged = json.loads(run.read_text(out2 / "result.json"))
        js3 = next(s for s in judged["studies"] if s["study_id"] == "s3")
        rd = next(d for d in js3["domains"] if d["domain"] == "randomization_process")
        check(rd["judgment"] == "low" and rd["rule_id"] == "AGENT", "agent override applied")
        check(judged["counts"]["agent_judgments_applied"] == 1, "one agent judgment applied")
        check(js3["appraisal_mode"] == "mixed", "agent override marks mixed mode")
        check(any("agent" in u.lower() for u in judged["uncertainty"]), "agent override disclosed")

        # invalid quote is rejected, not silently accepted
        bad = tmp / "bad_judgments.json"
        bad.write_text(json.dumps({
            "studies": {"s3": {"domains": {"measurement_of_outcome": {
                "judgment": "low", "quote": "this sentence is not in the abstract"
            }}}}
        }), encoding="utf-8")
        out3 = tmp / "out_bad"
        proc = invoke([str(RUN), "--input", str(EXAMPLE), "--task", str(NONE),
                       "--out", str(out3), "--judgments", str(bad)])
        checked = json.loads(run.read_text(out3 / "result.json"))
        bs3 = next(s for s in checked["studies"] if s["study_id"] == "s3")
        bd = next(d for d in bs3["domains"] if d["domain"] == "measurement_of_outcome")
        check(bd["judgment"] == "not_reported", "invalid-quote override rejected")
        check(checked["counts"]["agent_judgments_applied"] == 0, "invalid override not counted")
        check(any("not found verbatim" in w for w in checked["validation"].get("warnings", []) + checked.get("uncertainty", [])),
              "invalid quote warning present")

        # --- determinism ----------------------------------------------------
        out4 = tmp / "out_again"
        invoke([str(RUN), "--input", str(EXAMPLE), "--task", str(NONE), "--out", str(out4)])
        again = json.loads(run.read_text(out4 / "result.json"))
        check(json.dumps(again["studies"], sort_keys=True, ensure_ascii=False) ==
              json.dumps(result["studies"], sort_keys=True, ensure_ascii=False), "studies deterministic")
        check(again["counts"] == result["counts"], "counts deterministic")

        # --- empty / missing -------------------------------------------------
        empty_case = tmp / "empty.json"
        empty_case.write_text(json.dumps({"case_id": "empty-quality", "studies": []}), encoding="utf-8")
        out5 = tmp / "out_empty"
        invoke([str(RUN), "--input", str(empty_case), "--task", str(NONE), "--out", str(out5)])
        empty = json.loads(run.read_text(out5 / "result.json"))
        check(empty["status"] == "empty", "empty case status")
        check(empty["counts"]["studies"] == 0, "empty case count")
        proc = invoke([str(VALIDATE), "--input", str(empty_case), "--result", str(out5 / "result.json")])
        check(proc.returncode == 0, "empty case validates")

        out6 = tmp / "out_missing"
        invoke([str(RUN), "--input", str(tmp / "does_not_exist.json"), "--task", str(NONE), "--out", str(out6)])
        missing = json.loads(run.read_text(out6 / "result.json"))
        check(missing["status"] == "error", "missing case status error")
        check(any("not found" in m for m in missing["missing"]), "missing case records path")

        check((out / "appraisal.csv").exists(), "appraisal.csv written")
        check((out / "appraisal.md").exists(), "appraisal.md written")

        if FAILS:
            print("SELF-TEST FAIL")
            for f in FAILS:
                print(" -", f)
            return 1
        print("SELF-TEST PASS")
        print("artifacts:", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
