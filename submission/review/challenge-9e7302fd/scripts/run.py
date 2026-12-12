#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Methods and statistics review of a supplied manuscript.

Inventories design, sample size, randomization, blinding, missing data, tests,
p-values, effect sizes and confidence intervals, checks assumptions and
multiplicity, and returns located issues with severity and recommendations.

Usage:
    python run.py --input /input/case.json --task /input/task.md --out /app/output
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import skillkit as K  # noqa: E402

CHALLENGE_ID = "challenge-9e7302fd"

SEVERITIES = ("high", "medium", "low", "info")
DOMAINS = ("design", "sample_size", "randomization", "blinding", "missing_data",
           "statistics", "multiplicity", "effect_size", "reporting")

TEST_PATTERNS = {
    "t-test": r"\bt[- ]tests?\b",
    "ANOVA": r"\bANOVA\b|\banalysis of variance\b",
    "chi-square": r"chi[- ]square|χ2|χ²",
    "regression": r"\bregression\b|\blinear model\b|\bglm\b|\bmixed[- ]effects? model\b",
    "Mann-Whitney": r"Mann[- ]Whitney|Wilcoxon",
    "correlation": r"\bcorrelation\b|Pearson|Spearman",
    "meta-analysis": r"meta[- ]analysis|random[- ]effects model|fixed[- ]effects model",
}
ASSUMPTION_CUES = re.compile(
    r"normal(ity)?|homogen(eity|eity)|equal variance|independen|assumption|"
    r"shapiro|levene|bartlett|residual diagnost|overdispersion|proportional hazards",
    re.I)
MULTIPLICITY_CUES = re.compile(r"bonferroni|holm|benjamini|hochberg|fdr|false discovery|"
                               r"multiple[- ]comparison|multiplicity|adjusted p", re.I)
EFFECT_CUES = re.compile(r"cohen'?s d|hedges'? g|eta[- ]squared|partial eta|odds ratio|"
                         r"risk ratio|hazard ratio|\bbeta\b|β|"
                         r"R\s*\^?2|effect size|mean difference|standardized mean", re.I)
CI_CUES = re.compile(r"95\s*%\s*(CI|confidence interval)|confidence interval", re.I)
DESIGNS = (
    ("meta_analysis", r"meta[- ]analysis|systematic review"),
    ("randomized_controlled_trial", r"randomi[sz]ed controlled|randomi[sz]ed (field )?(trial|experiment)|RCT"),
    ("cohort", r"\bcohort\b|longitudinal"),
    ("case_control", r"case[- ]control"),
    ("cross_sectional", r"cross[- ]sectional|survey"),
    ("field_experiment", r"field (experiment|trial)"),
    ("laboratory_experiment", r"laboratory (experiment|incubation)|in vitro|incubation"),
    ("simulation", r"simulation|model experiment"),
    ("qualitative", r"qualitative|interview|focus group"),
)


def load_manuscript(case, input_dir):
    manuscript = case.get("manuscript") or case.get("paper") or case.get("document") or {}
    text = ""
    path = None
    title = ""
    if isinstance(manuscript, dict):
        title = str(K.first_value(manuscript, ("title", "paper_title")) or "")
        text = str(K.first_value(manuscript, ("text", "fulltext", "full_text", "body", "content")) or "")
        sections = manuscript.get("sections")
        if not text and isinstance(sections, dict):
            text = "\n\n".join(f"# {k}\n{v}" for k, v in sections.items())
        elif not text and isinstance(sections, list):
            text = "\n\n".join(
                f"# {s.get('title') or s.get('heading') or ''}\n{s.get('text') or ''}"
                if isinstance(s, dict) else str(s) for s in sections)
        path = manuscript.get("path") or manuscript.get("file")
    else:
        text = str(manuscript or "")
    if path:
        candidate = Path(str(path))
        if not candidate.is_absolute():
            candidate = input_dir / str(path).replace("\\", "/")
        if candidate.exists():
            info = K.extract_text(candidate)
            if info.get("text"):
                text = info["text"]
                path = K.relative_posix(candidate, input_dir)
    blocks = K.segment_document(text, "manuscript", title) if text else []
    units = []
    for block in blocks:
        base = block["locator"].rsplit("/s", 1)[0]
        for i, (_, _, sentence) in enumerate(K.sentence_split(block["text"]), start=1):
            units.append({"text": sentence, "locator": f"{base}/s{i}"})
    return {"title": title, "text": text, "path": path, "blocks": blocks, "units": units}


def find_sentence(units, pattern):
    rx = re.compile(pattern, re.I)
    for unit in units:
        if rx.search(unit["text"]):
            return unit
    return None


def detect_design(text):
    low = (text or "").lower()
    for name, pattern in DESIGNS:
        if re.search(pattern, low, re.I):
            return name
    return "not_reported"


def find_sample_sizes(text):
    values = []
    for match in re.finditer(r"\b[nN]\s*=\s*(\d+)", text or ""):
        values.append(int(match.group(1)))
    for match in re.finditer(r"\b(\d+)\s+(plots?|participants?|patients?|samples?|"
                             r"studies|sites|subjects?|animals?|fields?)\b", text or "", re.I):
        values.append(int(match.group(1)))
    return values


def stats_inventory(units):
    rows = []
    for unit in units:
        p_values = re.findall(r"\bp\s*([=<>])\s*(-?\d+(?:\.\d+)?)", unit["text"], re.I)
        tests = [name for name, pattern in TEST_PATTERNS.items()
                 if re.search(pattern, unit["text"], re.I)]
        effect = bool(EFFECT_CUES.search(unit["text"]))
        ci = bool(CI_CUES.search(unit["text"]))
        if p_values or tests or effect or ci:
            rows.append({
                "locator": unit["locator"],
                "quote": unit["text"],
                "tests": tests,
                "p_values": [f"{op}{value}" for op, value in p_values],
                "effect_size": effect,
                "confidence_interval": ci,
                "assumption_checked": bool(ASSUMPTION_CUES.search(unit["text"])),
            })
    return rows


def add_issue(issues, domain, severity, locator, quote, finding, recommendation,
              confidence=0.8, basis=None):
    issues.append({
        "issue_id": f"M{len(issues) + 1:03d}",
        "domain": domain,
        "severity": severity,
        "locator": locator,
        "quote": quote,
        "finding": finding,
        "recommendation": recommendation,
        "confidence": confidence,
        "confidence_basis": basis or ["explicit manuscript sentence"],
    })


def review(manuscript, case):
    units = manuscript["units"]
    text = manuscript["text"]
    issues = []
    checklist = {d: {"domain": d, "status": "not_reported", "evidence": None,
                     "locator": None} for d in DOMAINS}

    design = detect_design(text)
    design_unit = find_sentence(units, r"randomi|cohort|case[- ]control|cross[- ]sectional|"
                                      r"field (experiment|trial)|meta[- ]analysis|incubation|"
                                      r"simulation|qualitative")
    if design != "not_reported":
        checklist["design"] = {"domain": "design", "status": "pass", "evidence": design,
                               "locator": design_unit["locator"] if design_unit else None}
    else:
        add_issue(issues, "design", "medium", units[0]["locator"] if units else None,
                  units[0]["text"] if units else "",
                  "Study design is not stated.",
                  "State the design (RCT, cohort, field experiment, meta-analysis, etc.).", 0.8)

    sizes = find_sample_sizes(text)
    n_unit = find_sentence(units, r"\b[nN]\s*=\s*\d+|\b\d+\s+(plots?|participants?|patients?|"
                                 r"samples?|studies|sites|subjects?)")
    if not sizes:
        add_issue(issues, "sample_size", "medium", n_unit["locator"] if n_unit else None,
                  n_unit["text"] if n_unit else "",
                  "Sample size is not reported.",
                  "Report the analysed sample size per group and the unit of analysis.", 0.8)
        checklist["sample_size"] = {"domain": "sample_size", "status": "concern",
                                    "evidence": "not reported",
                                    "locator": n_unit["locator"] if n_unit else None}
    elif min(sizes) < 3:
        small = min(sizes)
        small_unit = find_sentence(units, rf"\b[nN]\s*=\s*{small}\b|\b{small}\s+"
                                         rf"(plots?|participants?|patients?|samples?|studies|sites|subjects?)")
        small_unit = small_unit or n_unit
        add_issue(issues, "sample_size", "high", small_unit["locator"], small_unit["text"],
                  f"A reported sample size is {small}, which is too small for the stated test.",
                  "Report and justify the sample size; avoid significance testing at n < 3.", 0.8)
        checklist["sample_size"] = {"domain": "sample_size", "status": "concern",
                                    "evidence": f"minimum n={small}",
                                    "locator": small_unit["locator"]}
    else:
        checklist["sample_size"] = {"domain": "sample_size", "status": "pass",
                                    "evidence": f"n={sizes}", "locator": n_unit["locator"]}

    random_unit = find_sentence(units, r"randomly (assigned|allocated)|random allocation|"
                                      r"randomi[sz]ation|randomized")
    if re.search(r"not randomi[sz]ed|non[- ]random", text, re.I):
        add_issue(issues, "randomization", "high", random_unit["locator"], random_unit["text"],
                  "Allocation is explicitly non-random.",
                  "Use random allocation or state the quasi-experimental design and its confounding risk.",
                  0.8)
        checklist["randomization"] = {"domain": "randomization", "status": "concern",
                                      "evidence": "non-random", "locator": random_unit["locator"]}
    elif random_unit:
        checklist["randomization"] = {"domain": "randomization", "status": "pass",
                                      "evidence": "random allocation reported",
                                      "locator": random_unit["locator"]}
    elif design in ("randomized_controlled_trial", "field_experiment"):
        add_issue(issues, "randomization", "medium", random_unit["locator"] if random_unit else None,
                  random_unit["text"] if random_unit else "",
                  "Randomization is not described for an experimental design.",
                  "Report how units were allocated and whether allocation was concealed.", 0.7)
        checklist["randomization"] = {"domain": "randomization", "status": "not_reported",
                                      "evidence": None, "locator": None}
    else:
        checklist["randomization"] = {"domain": "randomization", "status": "not_applicable",
                                      "evidence": design, "locator": None}

    blind_unit = find_sentence(units, r"blind|masked|sham")
    if blind_unit:
        if re.search(r"not blind|open[- ]label|unblind", blind_unit["text"], re.I):
            add_issue(issues, "blinding", "medium", blind_unit["locator"], blind_unit["text"],
                      "Outcome assessment or participants were not blinded.",
                      "Report who was blinded and how; discuss detection bias.", 0.8)
            checklist["blinding"] = {"domain": "blinding", "status": "concern",
                                     "evidence": "not blinded", "locator": blind_unit["locator"]}
        else:
            checklist["blinding"] = {"domain": "blinding", "status": "pass",
                                     "evidence": "blinding reported",
                                     "locator": blind_unit["locator"]}
    elif design in ("randomized_controlled_trial", "field_experiment", "laboratory_experiment"):
        add_issue(issues, "blinding", "medium", None, "",
                  "Blinding is not reported for an intervention experiment.",
                  "State whether outcome assessors/analysts were blinded; if not, discuss the risk.",
                  0.7, ["design implies blinding is relevant", "no blinding sentence found"])
        checklist["blinding"] = {"domain": "blinding", "status": "not_reported",
                                 "evidence": None, "locator": None}
    else:
        checklist["blinding"] = {"domain": "blinding", "status": "not_applicable",
                                 "evidence": design, "locator": None}

    missing_unit = find_sentence(units, r"missing data|missing values|dropout|dropped|lost to follow|"
                                      r"excluded|complete data|no missing|withdr[ae]w")
    if not missing_unit:
        add_issue(issues, "missing_data", "medium", None, "",
                  "Missing data and exclusions are not reported.",
                  "Report the number of missing/excluded observations and the handling method.", 0.7)
        checklist["missing_data"] = {"domain": "missing_data", "status": "not_reported",
                                     "evidence": None, "locator": None}
    elif re.search(r"no missing|complete data", missing_unit["text"], re.I):
        checklist["missing_data"] = {"domain": "missing_data", "status": "pass",
                                     "evidence": "no missing data reported",
                                     "locator": missing_unit["locator"]}
    else:
        add_issue(issues, "missing_data", "low", missing_unit["locator"], missing_unit["text"],
                  "Missing/excluded observations are mentioned but the handling method is not described.",
                  "Report the amount and mechanism of missingness and the handling method.", 0.6)
        checklist["missing_data"] = {"domain": "missing_data", "status": "concern",
                                     "evidence": "handling not described",
                                     "locator": missing_unit["locator"]}

    inventory = stats_inventory(units)
    tests = sorted({t for row in inventory for t in row["tests"]})
    p_rows = [row for row in inventory if row["p_values"]]
    effect_rows = [row for row in inventory if row["effect_size"]]
    ci_rows = [row for row in inventory if row["confidence_interval"]]
    assumption_rows = [row for row in inventory if row["assumption_checked"]]

    if not tests and not p_rows and not effect_rows:
        add_issue(issues, "statistics", "medium", None, "",
                  "No statistical test, p-value, effect size or interval is reported.",
                  "Report the analysis model and the quantities used to support each claim.", 0.7)
        checklist["statistics"] = {"domain": "statistics", "status": "concern",
                                   "evidence": "none reported", "locator": None}
    else:
        if p_rows and not tests:
            add_issue(issues, "statistics", "medium", p_rows[0]["locator"], p_rows[0]["quote"],
                      "A p-value is reported without naming the statistical test.",
                      "Name the test/model and its assumptions.", 0.8)
        if tests and not assumption_rows:
            test_row = next((row for row in inventory if row["tests"]), inventory[0])
            add_issue(issues, "statistics", "low", test_row["locator"], test_row["quote"],
                      f"Tests are named ({', '.join(tests)}) but assumption checks are not reported.",
                      "Report normality/homogeneity/independence checks or use a robust alternative.", 0.7)
        checklist["statistics"] = {"domain": "statistics", "status": "concern",
                                   "evidence": f"tests={tests}",
                                   "locator": next((row["locator"] for row in inventory if row["tests"]),
                                                   inventory[0]["locator"])}

        # Invalid p-values.
        for row in p_rows:
            for value in row["p_values"]:
                num = re.sub(r"^[=<>]", "", value)
                try:
                    p = float(num)
                except ValueError:
                    continue
                if p <= 0 or p > 1:
                    add_issue(issues, "reporting", "high", row["locator"], row["quote"],
                              f"Impossible p-value reported: p{value}.",
                              "Report a valid p-value; p = 0.000 is not a valid probability.", 0.9)
                elif p == 0:
                    add_issue(issues, "reporting", "high", row["locator"], row["quote"],
                              "p = 0 is reported, which is not a valid probability.",
                              "Report p < 0.001 instead of p = 0.000.", 0.9)

        if p_rows and not effect_rows:
            add_issue(issues, "effect_size", "medium", p_rows[0]["locator"], p_rows[0]["quote"],
                      "Significance is reported without an effect size.",
                      "Report an effect size with its uncertainty, not only a p-value.", 0.8)
            checklist["effect_size"] = {"domain": "effect_size", "status": "concern",
                                        "evidence": "no effect size", "locator": p_rows[0]["locator"]}
        elif effect_rows and not ci_rows:
            add_issue(issues, "effect_size", "low", effect_rows[0]["locator"], effect_rows[0]["quote"],
                      "An effect size is reported without a confidence interval.",
                      "Report a 95% confidence interval around the effect estimate.", 0.7)
            checklist["effect_size"] = {"domain": "effect_size", "status": "concern",
                                        "evidence": "no interval", "locator": effect_rows[0]["locator"]}
        else:
            checklist["effect_size"] = {"domain": "effect_size", "status": "pass",
                                        "evidence": "effect size/interval present",
                                        "locator": effect_rows[0]["locator"] if effect_rows else None}

    # Multiplicity.
    multi_unit = find_sentence(units, r"multiple comparisons|five outcomes|5 outcomes|"
                                      r"three outcomes|four outcomes|several outcomes|"
                                      r"primary outcome|secondary outcomes|outcomes")
    has_multiplicity = bool(MULTIPLICITY_CUES.search(text))
    multi_signal = bool(re.search(r"five outcomes|5 outcomes|multiple comparisons|"
                                  r"three outcomes|four outcomes|several outcomes|secondary outcomes",
                                  text, re.I))
    if multi_signal and not has_multiplicity:
        add_issue(issues, "multiplicity", "medium", multi_unit["locator"], multi_unit["text"],
                  "Multiple outcomes/comparisons are tested without a multiplicity correction.",
                  "Pre-specify a primary outcome or apply and report a correction (Bonferroni, Holm, FDR).",
                  0.75)
        checklist["multiplicity"] = {"domain": "multiplicity", "status": "concern",
                                     "evidence": "multiple outcomes, no correction",
                                     "locator": multi_unit["locator"]}
    elif multi_signal and has_multiplicity:
        checklist["multiplicity"] = {"domain": "multiplicity", "status": "pass",
                                     "evidence": "correction reported",
                                     "locator": multi_unit["locator"]}
    else:
        checklist["multiplicity"] = {"domain": "multiplicity", "status": "not_applicable",
                                     "evidence": "no multiple-comparison signal", "locator": None}

    # Design-specific.
    if design in ("cohort", "case_control", "cross_sectional"):
        confound_unit = find_sentence(units, r"confound|adjusted for|covariat|propensity|"
                                            r"multivariable|multivariate")
        if confound_unit:
            checklist["design"]["status"] = "pass"
        else:
            add_issue(issues, "design", "medium", design_unit["locator"] if design_unit else None,
                      design_unit["text"] if design_unit else "",
                      "Observational design without a confounding-adjustment strategy.",
                      "Report confounders and the adjustment method; avoid causal language.", 0.7)
    if design == "meta_analysis":
        hetero_unit = find_sentence(units, r"heterogeneity|I2|I²|tau|Q statistic|publication bias|"
                                          r"funnel plot|random[- ]effects|fixed[- ]effects")
        if not hetero_unit:
            add_issue(issues, "statistics", "medium", design_unit["locator"] if design_unit else None,
                      design_unit["text"] if design_unit else "",
                      "Meta-analysis without heterogeneity/publication-bias reporting.",
                      "Report the model, heterogeneity (I²/tau²) and small-study/publication bias.", 0.7)

    # Checklist reporting.
    if issues:
        checklist["reporting"] = {"domain": "reporting", "status": "concern",
                                  "evidence": f"{len(issues)} issue(s) found",
                                  "locator": issues[0]["locator"]}
    else:
        checklist["reporting"] = {"domain": "reporting", "status": "pass",
                                  "evidence": "no issue found", "locator": None}

    severity_counts = {s: sum(1 for i in issues if i["severity"] == s) for s in SEVERITIES}
    if severity_counts["high"]:
        overall = "high"
    elif severity_counts["medium"]:
        overall = "medium"
    elif severity_counts["low"]:
        overall = "low"
    elif not units:
        overall = "not_assessable"
    else:
        overall = "low"
    if not units:
        overall = "not_assessable"
    inventory_rows = []
    for row in inventory:
        inventory_rows.append({
            "locator": row["locator"], "quote": row["quote"],
            "tests": "; ".join(row["tests"]), "p_values": "; ".join(row["p_values"]),
            "effect_size": row["effect_size"], "confidence_interval": row["confidence_interval"],
            "assumption_checked": row["assumption_checked"],
        })
    return {
        "design": design,
        "sample_sizes": sorted(set(sizes)),
        "tests": tests,
        "issues": issues,
        "checklist": [checklist[d] for d in DOMAINS],
        "stats_inventory": inventory_rows,
        "severity_counts": severity_counts,
        "overall": overall,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Methods and statistics review")
    parser.add_argument("--input", default="/input/case.json")
    parser.add_argument("--task", default="/input/task.md")
    parser.add_argument("--out", default="/app/output")
    parser.add_argument("--stage", default="prepare", choices=("prepare", "finalize"))
    args = parser.parse_args(argv)

    case_path = Path(args.input)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    case, err = K.load_case(case_path)
    case_id = K.get_case_id(case) if case else "unknown"
    if err:
        K.error_result(out_dir, case, case_id, CHALLENGE_ID, err)
        print(err)
        return 2
    input_dir = case_path.parent
    manuscript = load_manuscript(case, input_dir)
    result = K.result_skeleton(case_id, CHALLENGE_ID, K.get_contract(case))

    if not manuscript["units"]:
        result["status"] = "empty"
        result["summary"] = "No manuscript text was supplied; methods and statistics cannot be reviewed."
        result["counts"] = {"issues": 0}
        K.finalize(result, out_dir, case, input_dir, summary=result["summary"])
        return 0

    review_data = review(manuscript, case)
    issues = review_data["issues"]
    result.update({
        "status": "partial" if issues else "ok",
        "manuscript_title": manuscript["title"],
        "design": review_data["design"],
        "sample_sizes": review_data["sample_sizes"],
        "tests": review_data["tests"],
        "issues": issues,
        "checklist": review_data["checklist"],
        "stats_inventory": review_data["stats_inventory"],
        "severity_counts": review_data["severity_counts"],
        "overall": review_data["overall"],
        "counts": {
            "issues": len(issues),
            "high": review_data["severity_counts"]["high"],
            "medium": review_data["severity_counts"]["medium"],
            "low": review_data["severity_counts"]["low"],
            "info": review_data["severity_counts"]["info"],
            "domains_with_concerns": sum(1 for c in review_data["checklist"]
                                         if c["status"] in ("concern", "not_reported")),
            "stats_rows": len(review_data["stats_inventory"]),
        },
        "outputs": {"report": "methods_report.md", "issues": "issues.csv",
                    "checklist": "checklist.csv", "stats": "stats_inventory.csv"},
    })

    K.write_csv(out_dir / "issues.csv", issues,
                ["issue_id", "domain", "severity", "locator", "quote", "finding",
                 "recommendation", "confidence", "confidence_basis"])
    K.write_csv(out_dir / "checklist.csv", review_data["checklist"],
                ["domain", "status", "evidence", "locator"])
    K.write_csv(out_dir / "stats_inventory.csv", review_data["stats_inventory"],
                ["locator", "quote", "tests", "p_values", "effect_size",
                 "confidence_interval", "assumption_checked"])

    lines = [f"# Methods and statistics review — {case_id}", "",
             f"**Design:** `{review_data['design']}` · **Overall:** `{review_data['overall']}`", "",
             f"Sample sizes found: {review_data['sample_sizes'] or 'none'}. "
             f"Tests found: {review_data['tests'] or 'none'}.", "",
             "## Checklist", "",
             K.md_table(review_data["checklist"], ["domain", "status", "evidence", "locator"],
                        ["Domain", "Status", "Evidence", "Locator"]), "",
             "## Issues", "",
             K.md_table(issues, ["issue_id", "domain", "severity", "finding", "locator"],
                        ["ID", "Domain", "Severity", "Finding", "Locator"]), "",
             "## Statistics inventory", "",
             K.md_table(review_data["stats_inventory"], ["locator", "tests", "p_values",
                                                         "effect_size", "confidence_interval"],
                        ["Locator", "Tests", "p-values", "Effect", "CI"]), "",
             "## Limits", "",
             "- Reviewed only the supplied manuscript text; no data or code was available.",
             "- Cue-based screening, not a re-analysis or a full CONSORT/STROBE appraisal.",
             "- Absence of a statement is not proof that an analysis was not done.",
             "- No p-value was recomputed; reported values are checked for validity only.",
             "- No judgement of scientific importance or novelty."]
    K.write_text(out_dir / "methods_report.md", "\n".join(lines))

    result["evidence"] = [
        {"claim": f"design={review_data['design']}", "source": "methods_report.md",
         "locator": "Design"},
        {"claim": f"{len(issues)} located issues", "source": "issues.csv",
         "locator": "issue_id rows"},
        {"claim": "statistics inventory", "source": "stats_inventory.csv",
         "locator": "locator column"},
    ]
    if not issues:
        result["uncertainty"].append("No issues were detected by the cue-based review; this is not a clean bill of health.")
    if review_data["design"] == "not_reported":
        result["uncertainty"].append("Study design could not be determined from the supplied text.")
    result["uncertainty"].append(
        "Review is limited to the supplied manuscript; absence of reporting is flagged, not assumed to be misconduct.")
    result["summary"] = (
        f"Design={review_data['design']}; {len(issues)} issue(s): "
        f"{review_data['severity_counts']['high']} high, "
        f"{review_data['severity_counts']['medium']} medium, "
        f"{review_data['severity_counts']['low']} low; overall={review_data['overall']}.")
    if args.stage == "finalize":
        K.add_change(result, "finalize")

    K.finalize(result, out_dir, case, input_dir,
               artifacts=[(out_dir / "methods_report.md", "report"),
                          (out_dir / "issues.csv", "issues"),
                          (out_dir / "checklist.csv", "checklist"),
                          (out_dir / "stats_inventory.csv", "statistics")],
               summary=result["summary"],
               alias_map={"report": "issues", "issues": "issues",
                          "checklist": "checklist", "statistics": "stats_inventory"})
    print(json.dumps({"status": result["status"], "design": review_data["design"],
                      "issues": len(issues), "overall": review_data["overall"],
                      "out": str(out_dir)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
