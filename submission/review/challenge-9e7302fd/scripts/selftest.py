#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end self-test for the methods/statistics review package."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "scripts" / "run.py"
VALIDATE = ROOT / "scripts" / "validate.py"
EXAMPLES = ROOT / "examples"


def run(cmd):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env)
    return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    failures = []
    tmp = Path(tempfile.mkdtemp(prefix="methods-selftest-"))
    input_dir = tmp / "input"
    shutil.copytree(EXAMPLES, input_dir)

    def execute(name):
        code, stdout, stderr = run([sys.executable, "-B", str(RUN), "--input",
                                    str(input_dir / "mini_case.json"), "--task",
                                    str(input_dir / "task.md"), "--out", str(tmp / name)])
        if code != 0:
            failures.append(f"run.py failed ({name}): {stderr or stdout}")
            return None
        return load(tmp / name / "result.json")

    def execute_synthetic(name, text=None, manuscript=None):
        case_dir = tmp / name
        case_input = case_dir / "input"
        case_input.mkdir(parents=True)
        task_text = ("Review current-study methods and statistical reporting only; "
                     "do not re-analyse raw data.")
        (case_input / "task.md").write_text(task_text, encoding="utf-8")
        payload = {"case_id": f"SYN-{name.upper()}",
                   "manuscript": manuscript if manuscript is not None else
                   {"title": name, "text": text or ""}}
        (case_input / "case.json").write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        out = case_dir / "out"
        code, stdout, stderr = run([
            sys.executable, "-B", str(RUN), "--input", str(case_input / "case.json"),
            "--task", str(case_input / "task.md"), "--out", str(out)])
        if code != 0:
            failures.append(f"{name}: run failed: {stderr or stdout}")
            return None
        reviewed = load(out / "result.json")
        code, stdout, stderr = run([
            sys.executable, "-B", str(VALIDATE), "--input", str(case_input / "case.json"),
            "--result", str(out / "result.json")])
        if code != 0:
            failures.append(f"{name}: validate failed: {stderr or stdout}")
        if (reviewed.get("scope") or {}).get("task_status") != "read":
            failures.append(f"{name}: task scope was not recorded")
        return reviewed

    result = execute("out1")
    if result is None:
        print_report(failures)
        return 1

    if result["design"] != "randomized_controlled_trial":
        failures.append(f"design {result['design']} != randomized_controlled_trial")
    if result["sample_sizes"] != [2, 24]:
        failures.append(f"sample sizes {result['sample_sizes']} != [2, 24]")
    if result["tests"] != ["t-test"]:
        failures.append(f"tests {result['tests']} != ['t-test']")
    if result["counts"] != {"issues": 7, "high": 2, "medium": 4, "low": 1, "info": 0,
                            "domains_with_concerns": 7, "stats_rows": 3}:
        failures.append(f"counts wrong: {result['counts']}")
    if result["overall"] != "high" or result["status"] != "partial":
        failures.append(f"overall/status {result['overall']}/{result['status']}")
    issues = {i["issue_id"]: i for i in result["issues"]}
    expected_domains = {
        "M001": ("sample_size", "high"),
        "M002": ("blinding", "medium"),
        "M003": ("missing_data", "medium"),
        "M004": ("statistics", "low"),
        "M005": ("reporting", "high"),
        "M006": ("effect_size", "medium"),
        "M007": ("multiplicity", "medium"),
    }
    for iid, (domain, severity) in expected_domains.items():
        if iid not in issues:
            failures.append(f"missing issue {iid}")
        elif issues[iid]["domain"] != domain or issues[iid]["severity"] != severity:
            failures.append(f"{iid}: {issues[iid]['domain']}/{issues[iid]['severity']} != {domain}/{severity}")
    if "n = 2" not in issues.get("M001", {}).get("quote", ""):
        failures.append("M001 does not point at the n=2 sentence")
    if "0.000" not in issues.get("M005", {}).get("quote", ""):
        failures.append("M005 does not point at the impossible p-value")
    if "t-tests" not in issues.get("M004", {}).get("quote", ""):
        failures.append("M004 does not point at the test sentence")
    domains = {c["domain"]: c["status"] for c in result["checklist"]}
    if len(domains) != 9:
        failures.append(f"checklist has {len(domains)} domains")
    if domains.get("randomization") != "pass" or domains.get("design") != "pass":
        failures.append("design/randomization should pass")
    if domains.get("blinding") != "not_reported":
        failures.append("blinding should be not_reported")
    if result["output_contract"] != load(input_dir / "mini_case.json")["output_contract"]:
        failures.append("output_contract not preserved verbatim")
    if result["contract_compliance"]["unmapped"] != ["reviewer_notes"]:
        failures.append(f"unexpected unmapped keys: {result['contract_compliance']}")
    if result.get("report") != result["issues"] or result.get("statistics") != result["stats_inventory"]:
        failures.append("known output_contract aliases were not materialised")
    scope = result.get("scope") or {}
    if scope.get("task_status") != "read" or "current-study" not in (scope.get("task_excerpt") or ""):
        failures.append(f"task.md was not read into scope: {scope}")

    code, stdout, stderr = run([sys.executable, "-B", str(VALIDATE), "--input",
                                str(input_dir / "mini_case.json"), "--result",
                                str(tmp / "out1" / "result.json"),
                                "--report", str(tmp / "out1" / "validation.json")])
    if code != 0:
        failures.append(f"validate.py failed: {stderr or stdout}")

    result2 = execute("out2")
    if result2 is None:
        failures.append("second run failed")
    else:
        sig1 = [(i["issue_id"], i["domain"], i["severity"], i["locator"]) for i in result["issues"]]
        sig2 = [(i["issue_id"], i["domain"], i["severity"], i["locator"]) for i in result2["issues"]]
        if sig1 != sig2:
            failures.append("issues are not deterministic")

    empty = tmp / "empty"
    empty.mkdir()
    (empty / "case.json").write_text('{"case_id": "SYN-EMPTY", "manuscript": {"text": ""}}',
                                     encoding="utf-8")
    code, stdout, stderr = run([sys.executable, "-B", str(RUN), "--input", str(empty / "case.json"),
                                "--out", str(tmp / "empty_out")])
    if code != 0 or load(tmp / "empty_out" / "result.json")["status"] != "empty":
        failures.append("empty manuscript did not produce status=empty")

    code, stdout, stderr = run([sys.executable, "-B", str(RUN), "--input", str(tmp / "missing.json"),
                                "--out", str(tmp / "error_out")])
    if code == 0 or load(tmp / "error_out" / "result.json")["status"] != "error":
        failures.append("missing case did not produce status=error")

    # P0 regressions: shared locators, clean reviews, current-study design,
    # independent versus technical samples, p-value operators and negation.
    clean_methods = (
        "# Methods\n"
        "We conducted a randomized controlled trial with 30 participants. "
        "Participants were randomly assigned to treatment or control, and outcome assessors were blinded. "
        "There were no missing data."
    )
    clean_results = (
        "# Results\n"
        "We used a t-test after checking normality and equal variance, and found a mean difference "
        "of 2.1 (95% CI 0.5 to 3.7; p = 0.03)."
    )
    clean = execute_synthetic("clean-rct", clean_methods + "\n\n" + clean_results)
    if clean:
        clean_domains = {row["domain"]: row for row in clean["checklist"]}
        if clean["issues"] or clean["status"] != "ok" or clean["overall"] != "low":
            failures.append(f"clean RCT not ok/low with zero issues: {clean['summary']}")
        if clean_domains["statistics"]["status"] != "pass" or clean_domains["reporting"]["status"] != "pass":
            failures.append("clean RCT has unsupported statistics/reporting concern")
        clean_facets = {row["facet"]: row["status"] for row in clean.get("reporting_facets", [])}
        if clean_facets != {"sample_size_basis": "not_reported",
                            "variable_definitions": "not_reported"}:
            failures.append(f"clean RCT coverage facets changed unexpectedly: {clean_facets}")
        if not clean_domains["design"]["locator"].endswith("/s1") or \
                not clean_domains["randomization"]["locator"].endswith("/s2") or \
                not clean_domains["missing_data"]["locator"].endswith("/s3"):
            failures.append("same-paragraph sentences do not retain s1/s2/s3 locators")

    background = execute_synthetic(
        "background-design",
        "# Introduction\nPrevious RCTs reported benefits.\n\n"
        "# Methods\nWe conducted a cross-sectional survey with 100 participants. "
        "This study adjusted for confounders using multivariable regression and residual diagnostics.")
    if background:
        if background["design"] != "cross_sectional":
            failures.append(f"background RCT overrode current cross-sectional design: {background['design']}")
        design_row = next(row for row in background["checklist"] if row["domain"] == "design")
        if "§Methods" not in (design_row["locator"] or ""):
            failures.append(f"current design locator is not in Methods: {design_row['locator']}")
        reporting_row = next(row for row in background["checklist"] if row["domain"] == "reporting")
        if background["issues"] and reporting_row["status"] != "pass":
            failures.append("unrelated issues incorrectly made reporting concerning")

    animals = execute_synthetic(
        "animal-field-sample",
        "# Methods\nWe conducted a cross-sectional study with 2 animals and 24 fields. "
        "This study adjusted for confounders using multivariable regression.")
    if animals:
        small = [issue for issue in animals["issues"]
                 if issue["domain"] == "sample_size" and issue["severity"] == "high"]
        if animals["sample_sizes"] != [2, 24] or len(small) != 1 or "2 animals" not in small[0]["quote"]:
            failures.append("2 animals/24 fields was not located with the unified sample-unit rule")

    technical = execute_synthetic(
        "technical-replicates",
        "# Methods\nWe conducted a cross-sectional study across 24 fields. "
        "Each field was assayed with n = 2 technical replicates. "
        "This study adjusted for confounders using multivariable regression.")
    if technical:
        small = [issue for issue in technical["issues"]
                 if issue["domain"] == "sample_size" and issue["severity"] == "high"]
        if small or technical["sample_sizes"] != [2, 24]:
            failures.append("technical n=2 was incorrectly used as the global minimum independent sample")

    operators = execute_synthetic(
        "p-operators",
        clean_methods + "\n\n# Results\n"
        "An exploratory bound was p < 1.2. A second model reported p = 0.000.")
    if operators:
        reporting = [issue for issue in operators["issues"] if issue["domain"] == "reporting"]
        if len(reporting) != 1 or "0.000" not in reporting[0]["quote"] or \
                not reporting[0]["locator"].endswith("/s2"):
            failures.append("p=0.000 was not uniquely located at the second sentence")
        if any("1.2" in issue["finding"] for issue in reporting):
            failures.append("p < 1.2 was incorrectly treated as an impossible equality")
        p_rows = [row["p_values"] for row in operators["stats_inventory"]]
        if "<1.2" not in p_rows or "=0.000" not in p_rows:
            failures.append(f"p-value operators were not preserved: {p_rows}")

    multiplicity = execute_synthetic(
        "multiplicity-negation",
        clean_methods + "\n\n# Results\n"
        "We compared five outcomes using a t-test after checking normality; the mean difference was "
        "2.1 (95% CI 0.5 to 3.7; p = 0.03). "
        "No Bonferroni correction was used; p-values were unadjusted.")
    if multiplicity:
        multi_issues = [issue for issue in multiplicity["issues"] if issue["domain"] == "multiplicity"]
        if len(multi_issues) != 1 or "No Bonferroni" not in multi_issues[0]["quote"]:
            failures.append("No Bonferroni wording was mistaken for a correction")

    unadjusted = execute_synthetic(
        "multiplicity-unadjusted",
        clean_methods + "\n\n# Results\n"
        "We compared three outcomes using a t-test after checking normality; the mean difference was "
        "2.1 (95% CI 0.5 to 3.7; unadjusted p = 0.03).")
    if unadjusted:
        multi_issues = [issue for issue in unadjusted["issues"] if issue["domain"] == "multiplicity"]
        if len(multi_issues) != 1 or "unadjusted" not in multi_issues[0]["quote"]:
            failures.append("unadjusted p-values were mistaken for a multiplicity correction")

    imputation = execute_synthetic(
        "multiple-imputation",
        "# Methods\nWe conducted a randomized controlled trial with 30 participants. "
        "Participants were randomly assigned to treatment or control, and outcome assessors were blinded. "
        "Missing data were handled using multiple imputation.\n\n" + clean_results)
    if imputation:
        missing_issues = [issue for issue in imputation["issues"] if issue["domain"] == "missing_data"]
        missing_row = next(row for row in imputation["checklist"] if row["domain"] == "missing_data")
        if missing_issues or missing_row["status"] != "pass":
            failures.append("multiple imputation was incorrectly flagged as handling not described")

    cross_outcome = execute_synthetic(
        "cross-outcome-local",
        clean_methods + "\n\n# Results\n"
        "Outcome A used a t-test after checking normality and had a mean difference of "
        "2.1 (95% CI 0.5 to 3.7; p = 0.03). "
        "Outcome B used a t-test and had p = 0.04. "
        "Outcome C had a mean difference of 1.8 (99% CI 0.2 to 3.4; p = 0.04). "
        "Outcome D had a mean difference of 2.1 (95% CI 0.5 to 3.7; p = 0.20). "
        "Outcome E used a t-test and had a mean difference of 1.4 (p = 0.04). "
        "Outcome F had a mean difference of 0.9 (90% CI 0.1 to 1.7; p = 0.10).")
    if cross_outcome:
        expected_local = (
            ("statistics", "low", "Outcome B"),
            ("statistics", "low", "Outcome E"),
            ("reporting", "medium", "Outcome D"),
            ("effect_size", "medium", "Outcome B"),
            ("effect_size", "low", "Outcome E"),
        )
        actual_local = [(issue["domain"], issue["severity"], issue["quote"])
                        for issue in cross_outcome["issues"]]
        if len(actual_local) != len(expected_local):
            failures.append(f"cross-outcome review count/order changed unexpectedly: {actual_local}")
        for domain, severity, label in expected_local:
            if not any(issue["domain"] == domain and issue["severity"] == severity and
                       label in (issue["quote"] or "") for issue in cross_outcome["issues"]):
                failures.append(f"missing local {domain}/{severity} issue for {label}")
        if any(any(label in (issue["quote"] or "") for label in ("Outcome A", "Outcome C", "Outcome F"))
               for issue in cross_outcome["issues"]):
            failures.append("a complete 90/95/99% CI outcome was used or flagged incorrectly")
        consistency = [issue for issue in cross_outcome["issues"]
                       if issue["domain"] == "reporting" and "Outcome D" in issue["quote"]]
        if len(consistency) != 1 or "manual consistency review" not in consistency[0]["finding"] or \
                "does not prove" not in consistency[0]["recommendation"]:
            failures.append("95% CI excludes 0 with p=0.20 did not get a conservative review")
        rows = cross_outcome["stats_inventory"]
        row_c = next((row for row in rows if "Outcome C" in row["quote"]), {})
        row_f = next((row for row in rows if "Outcome F" in row["quote"]), {})
        if row_c.get("ci_levels") != [99] or not row_c.get("confidence_interval") or \
                row_f.get("ci_levels") != [90] or not row_f.get("confidence_interval"):
            failures.append(f"90/99% CI levels were not inventoried: {row_c} / {row_f}")

    consistency_only = execute_synthetic(
        "ci-p-consistency-only",
        clean_methods + "\n\n# Results\n"
        "We used a t-test after checking normality and equal variance, and found a mean difference "
        "of 2.1 (95% CI 0.5 to 3.7; p = 0.20).")
    if consistency_only:
        consistency_issues = consistency_only["issues"]
        if len(consistency_issues) != 1 or consistency_issues[0]["domain"] != "reporting" or \
                consistency_issues[0]["severity"] != "medium" or \
                consistency_only["overall"] != "medium" or \
                "manual consistency review" not in consistency_issues[0]["finding"]:
            failures.append(f"standalone CI/p review produced side effects: {consistency_issues}")

    facets = execute_synthetic(
        "reporting-facets",
        "# Methods\nWe conducted a randomized controlled trial with 30 participants. "
        "Participants were randomly assigned to treatment or control, and outcome assessors were blinded. "
        "There were no missing data. The sample size was calculated for 80% power using an "
        "anticipated difference from a pilot study. The primary outcome was defined as change "
        "from baseline and measured using a calibrated scale.\n\n" + clean_results)
    if facets:
        facet_rows = {row["facet"]: row for row in facets.get("reporting_facets", [])}
        if facets["issues"] or set(facet_rows) != {"sample_size_basis", "variable_definitions"} or \
                any(row["status"] != "pass" or not row["locator"] for row in facet_rows.values()):
            failures.append(f"sample-size/variable-definition facets were not located: {facet_rows}")

    missing_pdf = execute_synthetic("missing-pdf", manuscript={"path": "missing.pdf"})
    if missing_pdf:
        source = next((row for row in missing_pdf["sources"] if row["path"] == "missing.pdf"), {})
        if missing_pdf["status"] != "partial" or missing_pdf.get("manuscript_status") != "not_checked" or \
                missing_pdf["overall"] != "not_assessable" or source.get("status") != "not_checked":
            failures.append("missing.pdf was not marked partial/not_checked")

    print_report(failures)
    return 0 if not failures else 1


def print_report(failures):
    if failures:
        print("SELF-TEST FAIL")
        for item in failures:
            print(f"- {item}")
    else:
        print("SELF-TEST PASS")


if __name__ == "__main__":
    raise SystemExit(main())
