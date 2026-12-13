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
MULTIPLICITY_CORRECTION_CUES = re.compile(
    r"bonferroni|holm|benjamini|hochberg|\bfdr\b|false discovery|"
    r"(?<!un)adjusted\s+p(?:[- ]values?|\b)|"
    r"multiplicity\s+(?:correction|adjustment)|"
    r"correction\s+for\s+multiple[- ]comparisons", re.I)
MULTIPLICITY_NEGATION_CUES = re.compile(
    r"\b(?:no|without)\b[^.;]{0,80}\b(?:bonferroni|holm|benjamini|hochberg|fdr|"
    r"false discovery|multiplicity|multiple[- ]comparison)\b|"
    r"\bno\s+(?:multiplicity\s+)?(?:correction|adjustment)\b|"
    r"\bunadjusted\s+p(?:[- ]values?|\b)|"
    r"\bp(?:[- ]values?)?\s+(?:were|was|are|is)?\s*(?:not\s+adjusted|unadjusted)\b", re.I)
MULTIPLICITY_SIGNAL_CUES = re.compile(
    r"multiple[- ]comparisons|five outcomes|5 outcomes|three outcomes|four outcomes|"
    r"several outcomes|secondary outcomes", re.I)
MISSING_DATA_CUES = re.compile(
    r"missing data|missing values|dropout|dropped|lost to follow|excluded|complete data|"
    r"no missing|withdr[ae]w", re.I)
MISSING_HANDLING_CUES = re.compile(
    r"multiple[- ]imput|multiple imputation|\bimput(?:ed|ation|ing)\b|"
    r"complete[- ]case|last observation carried forward|\blocf\b", re.I)
MISSING_HANDLING_NEGATION = re.compile(
    r"\b(?:no|not|without)\b[^.;]{0,60}\b(?:multiple[- ]imput|imput(?:ed|ation|ing)|"
    r"complete[- ]case)\b", re.I)
CURRENT_STUDY_CUES = re.compile(
    r"\bwe\s+(?:conducted|performed|used|undertook|carried out|adopted)\b|"
    r"\bthis\s+(?:study|analysis|survey|experiment|trial)\b|"
    r"\bthe\s+present\s+study\b", re.I)
METHOD_SECTIONS = {"method", "methods", "materials and methods", "methodology",
                   "study design"}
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
    """Compatibility wrapper around the shared locator implementation."""
    return K.load_manuscript(case, input_dir)


def find_sentence(units, pattern):
    rx = re.compile(pattern, re.I) if isinstance(pattern, str) else pattern
    for unit in units:
        if rx.search(unit["text"]):
            return unit
    return None


def _unit_design(unit):
    for name, pattern in DESIGNS:
        if re.search(pattern, unit["text"], re.I):
            return name
    return None


def _is_methods_unit(unit):
    return K.norm_key(unit.get("section", "")).rstrip(":.") in METHOD_SECTIONS


def select_design(text, units=None):
    """Prefer current-study Methods statements over background design mentions."""
    if units is None:
        units = [dict(block) for block in K.segment_document(text or "", "manuscript")]
    candidates = []
    for index, unit in enumerate(units):
        design = _unit_design(unit)
        if not design:
            continue
        methods = _is_methods_unit(unit)
        current = bool(CURRENT_STUDY_CUES.search(unit["text"]))
        rank = 0 if methods and current else 1 if current else 2 if methods else 3
        candidates.append((rank, index, design, unit))
    if not candidates:
        return "not_reported", None
    _, _, design, unit = min(candidates, key=lambda item: (item[0], item[1]))
    return design, unit


def detect_design(text, units=None):
    return select_design(text, units)[0]


SAMPLE_UNIT_WORDS = (
    r"plots?|participants?|patients?|samples?|studies|sites|subjects?|animals?|"
    r"fields?|replicates?"
)
SAMPLE_SIZE_PATTERN = (
    rf"(?:\b[nN]\s*=\s*(?P<n_value>\d+)|"
    rf"\b(?P<count_value>\d+)\s+"
    rf"(?:(?P<sample_modifier>technical|analytical|biological|independent)\s+)?"
    rf"(?P<sample_unit>{SAMPLE_UNIT_WORDS})\b)"
)
SAMPLE_SIZE_RX = re.compile(SAMPLE_SIZE_PATTERN, re.I)


def _is_technical_replicate(text, match):
    modifier = (match.group("sample_modifier") or "").lower()
    unit_name = (match.group("sample_unit") or "").lower()
    if unit_name.startswith("replicate"):
        return modifier not in ("biological", "independent")
    if match.group("n_value") is None:
        return modifier in ("technical", "analytical")
    tail = text[match.end():match.end() + 60]
    if re.match(
            r"^\s*(?:,?\s*(?:measured|analysed|analyzed|run|performed))?\s*"
            r"(?:in\s+)?(?:(?:technical|analytical)\s+)?"
            r"(?:replicates?|duplicate|triplicate)\b", tail, re.I):
        return True
    prefix = text[max(0, match.start() - 50):match.start()]
    return bool(re.search(
        r"(?:technical\s+replicates?|analytical\s+replicates?|duplicate|triplicate)"
        r"\s*\([^()]*$", prefix, re.I))


def sample_size_mentions(units):
    """Collect sizes and their exact units using one shared regular expression."""
    mentions = []
    for unit in units:
        for match in SAMPLE_SIZE_RX.finditer(unit["text"]):
            raw = match.group("n_value") or match.group("count_value")
            mentions.append({
                "value": int(raw),
                "unit": unit,
                "technical": _is_technical_replicate(unit["text"], match),
                "match": match.group(0),
            })
    return mentions


def find_sample_sizes(text):
    units = [dict(block) for block in K.segment_document(text or "", "manuscript")]
    return [mention["value"] for mention in sample_size_mentions(units)]


def stats_inventory(units):
    rows = []
    for unit in units:
        p_values = K.p_value_strings(unit["text"])
        tests = [name for name, pattern in TEST_PATTERNS.items()
                 if re.search(pattern, unit["text"], re.I)]
        effect = bool(EFFECT_CUES.search(unit["text"]))
        ci = bool(CI_CUES.search(unit["text"]))
        if p_values or tests or effect or ci:
            rows.append({
                "locator": unit["locator"],
                "quote": unit["text"],
                "tests": tests,
                "p_values": p_values,
                "effect_size": effect,
                "confidence_interval": ci,
                "assumption_checked": bool(ASSUMPTION_CUES.search(unit["text"])),
            })
    return rows


def p_value_error(value):
    """Return an error only when the operator and bound are impossible."""
    match = re.match(r"^(<=|>=|≤|≥|=|<|>)(.+)$", value)
    if not match:
        return None
    operator, raw = match.groups()
    try:
        number = float(raw)
    except ValueError:
        return None
    impossible = number < 0
    if operator == "=":
        impossible = impossible or number <= 0 or number > 1
    elif operator in ("<", "<=", "≤"):
        # p < 1.2 is weak but not an impossible reported probability.
        impossible = impossible or number <= 0
    elif operator in (">", ">=", "≥"):
        impossible = (impossible or number > 1 or
                      (operator == ">" and number == 1))
    if not impossible:
        return None
    if operator == "=" and number == 0:
        return (f"p = {raw} is reported, which is not a valid probability.",
                "Report p < 0.001 instead of p = 0.000.")
    return (f"Impossible p-value reported: p{value}.",
            "Correct the p-value or its comparison operator to report a valid probability.")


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

    design, design_unit = select_design(text, units)
    if design != "not_reported":
        checklist["design"] = {"domain": "design", "status": "pass", "evidence": design,
                               "locator": design_unit["locator"] if design_unit else None}
    else:
        add_issue(issues, "design", "medium", units[0]["locator"] if units else None,
                  units[0]["text"] if units else "",
                  "Study design is not stated.",
                  "State the design (RCT, cohort, field experiment, meta-analysis, etc.).", 0.8)

    mentions = sample_size_mentions(units)
    sizes = [mention["value"] for mention in mentions]
    n_unit = mentions[0]["unit"] if mentions else None
    independent_mentions = [mention for mention in mentions if not mention["technical"]]
    if not mentions:
        add_issue(issues, "sample_size", "medium", None, "",
                  "Sample size is not reported.",
                  "Report the analysed sample size per group and the unit of analysis.", 0.8)
        checklist["sample_size"] = {"domain": "sample_size", "status": "concern",
                                    "evidence": "not reported", "locator": None}
    elif not independent_mentions:
        technical_unit = mentions[0]["unit"]
        add_issue(issues, "sample_size", "medium", technical_unit["locator"],
                  technical_unit["text"],
                  "Only technical/analytical replicate counts were found; the independent sample size is unclear.",
                  "Report the independent unit of analysis separately from technical replicates.", 0.8)
        checklist["sample_size"] = {"domain": "sample_size", "status": "concern",
                                    "evidence": "independent sample size not reported",
                                    "locator": technical_unit["locator"]}
    else:
        small_mention = min(independent_mentions, key=lambda mention: mention["value"])
        small = small_mention["value"]
        if small < 3:
            small_unit = small_mention["unit"]
            add_issue(issues, "sample_size", "high", small_unit["locator"], small_unit["text"],
                      f"A reported sample size is {small}, which is too small for the stated test.",
                      "Report and justify the sample size; avoid significance testing at n < 3.", 0.8)
            checklist["sample_size"] = {"domain": "sample_size", "status": "concern",
                                        "evidence": f"minimum independent n={small}",
                                        "locator": small_unit["locator"]}
        else:
            checklist["sample_size"] = {"domain": "sample_size", "status": "pass",
                                        "evidence": f"n={sizes}",
                                        "locator": n_unit["locator"]}

    random_unit = (find_sentence(units, r"randomly (assigned|allocated)|random allocation|"
                                        r"randomi[sz]ation") or
                   find_sentence(units, r"randomi[sz]ed"))
    nonrandom_unit = find_sentence(units, r"not randomi[sz]ed|non[- ]random")
    if nonrandom_unit:
        add_issue(issues, "randomization", "high", nonrandom_unit["locator"],
                  nonrandom_unit["text"], "Allocation is explicitly non-random.",
                  "Use random allocation or state the quasi-experimental design and its confounding risk.",
                  0.8)
        checklist["randomization"] = {"domain": "randomization", "status": "concern",
                                      "evidence": "non-random",
                                      "locator": nonrandom_unit["locator"]}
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

    missing_unit = find_sentence(units, MISSING_DATA_CUES)
    handling_unit = next(
        (unit for unit in units
         if MISSING_HANDLING_CUES.search(unit["text"]) and
         not MISSING_HANDLING_NEGATION.search(unit["text"])), None)
    if missing_unit and re.search(r"no missing|complete data", missing_unit["text"], re.I):
        checklist["missing_data"] = {"domain": "missing_data", "status": "pass",
                                     "evidence": "no missing data reported",
                                     "locator": missing_unit["locator"]}
    elif handling_unit:
        evidence_unit = missing_unit or handling_unit
        checklist["missing_data"] = {"domain": "missing_data", "status": "pass",
                                     "evidence": "missing-data handling reported",
                                     "locator": evidence_unit["locator"]}
    elif not missing_unit:
        add_issue(issues, "missing_data", "medium", None, "",
                  "Missing data and exclusions are not reported.",
                  "Report the number of missing/excluded observations and the handling method.", 0.7)
        checklist["missing_data"] = {"domain": "missing_data", "status": "not_reported",
                                     "evidence": None, "locator": None}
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
    assumption_units = [unit for unit in units if ASSUMPTION_CUES.search(unit["text"])]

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
        if tests and not assumption_units:
            test_row = next((row for row in inventory if row["tests"]), inventory[0])
            add_issue(issues, "statistics", "low", test_row["locator"], test_row["quote"],
                      f"Tests are named ({', '.join(tests)}) but assumption checks are not reported.",
                      "Report normality/homogeneity/independence checks or use a robust alternative.", 0.7)
        statistics_issues = [issue for issue in issues if issue["domain"] == "statistics"]
        checklist["statistics"] = {
            "domain": "statistics",
            "status": "concern" if statistics_issues else "pass",
            "evidence": f"tests={tests}",
            "locator": next((row["locator"] for row in inventory if row["tests"]),
                            inventory[0]["locator"]),
        }

        # Invalid p-values: interpret the operator instead of comparing every
        # bound as though it were an equality (p < 1.2 is not p = 1.2).
        for row in p_rows:
            for value in row["p_values"]:
                error = p_value_error(value)
                if error:
                    finding, recommendation = error
                    add_issue(issues, "reporting", "high", row["locator"], row["quote"],
                              finding, recommendation, 0.9)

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

    # Multiplicity.  Merely mentioning multiple comparisons, "No Bonferroni",
    # or unadjusted p-values is not evidence that a correction was performed.
    multi_unit = find_sentence(units, MULTIPLICITY_SIGNAL_CUES)
    negative_multi_unit = find_sentence(units, MULTIPLICITY_NEGATION_CUES)
    correction_unit = next(
        (unit for unit in units
         if MULTIPLICITY_CORRECTION_CUES.search(unit["text"]) and
         not MULTIPLICITY_NEGATION_CUES.search(unit["text"])), None)
    multi_signal = bool(multi_unit or negative_multi_unit)
    if multi_signal and not correction_unit:
        evidence_unit = negative_multi_unit or multi_unit
        add_issue(issues, "multiplicity", "medium", evidence_unit["locator"],
                  evidence_unit["text"],
                  "Multiple outcomes/comparisons are tested without a multiplicity correction.",
                  "Pre-specify a primary outcome or apply and report a correction (Bonferroni, Holm, FDR).",
                  0.75)
        checklist["multiplicity"] = {"domain": "multiplicity", "status": "concern",
                                     "evidence": "multiple outcomes, no correction",
                                     "locator": evidence_unit["locator"]}
    elif multi_signal:
        checklist["multiplicity"] = {"domain": "multiplicity", "status": "pass",
                                     "evidence": "correction reported",
                                     "locator": correction_unit["locator"]}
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

    # Reconcile late design-specific rules and enforce the checklist invariant:
    # concern <=> at least one issue in that same domain.  Other domains' issues
    # do not make reporting concerning.
    for domain in DOMAINS:
        domain_issues = [issue for issue in issues if issue["domain"] == domain]
        if domain == "reporting":
            checklist[domain] = {
                "domain": domain,
                "status": "concern" if domain_issues else "pass",
                "evidence": (f"{len(domain_issues)} reporting issue(s) found"
                             if domain_issues else "no reporting-domain issue found"),
                "locator": domain_issues[0]["locator"] if domain_issues else None,
            }
        elif domain_issues and checklist[domain]["status"] == "pass":
            checklist[domain]["status"] = "concern"
            checklist[domain]["evidence"] = domain_issues[0]["finding"]
            checklist[domain]["locator"] = domain_issues[0]["locator"]
        elif checklist[domain]["status"] == "concern" and not domain_issues:
            checklist[domain]["status"] = "pass"

    severity_counts = {s: sum(1 for i in issues if i["severity"] == s) for s in SEVERITIES}
    overall = K.overall_severity(issues, bool(units))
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


def read_task_scope(task_arg, input_dir):
    """Actually read task.md and retain an auditable, bounded scope record."""
    scope = {"review": "methods_and_statistics_reporting",
             "task_status": "not_provided", "task_path": None,
             "task_sha256": None, "task_excerpt": None}
    if not task_arg:
        return scope
    candidate = Path(task_arg)
    if not candidate.is_absolute() and not candidate.exists():
        candidate = input_dir / str(task_arg).replace("\\", "/")
    scope["task_path"] = K.relative_posix(candidate, input_dir)
    if not candidate.is_file():
        scope["task_status"] = "missing"
        return scope
    task_text, _, error = K.read_text(candidate)
    scope["task_status"] = "read"
    scope["task_sha256"] = K.sha256_file(candidate)
    scope["task_excerpt"] = K.norm_ws(task_text)[:1000] or None
    if error:
        scope["task_warning"] = error
    return scope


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
    not_checked = manuscript["not_checked"]
    result["scope"] = read_task_scope(args.task, input_dir)
    result["not_checked"] = not_checked
    result["sources"] = [
        {"path": item["path"], "sha256": None, "status": "not_checked",
         "reason": item["reason"]} for item in not_checked]
    if result["scope"]["task_status"] == "missing":
        result["uncertainty"].append(
            "The optional task file was not found; the built-in methods/statistics review scope was used.")

    if not manuscript["units"]:
        unavailable = bool(not_checked)
        result.update({
            "status": "partial" if unavailable else "empty",
            "manuscript_status": "not_checked" if unavailable else "empty",
            "manuscript_title": manuscript["title"],
            "design": "not_reported",
            "sample_sizes": [],
            "tests": [],
            "issues": [],
            "checklist": [
                {"domain": domain, "status": "not_applicable",
                 "evidence": "manuscript not checked" if unavailable else "no manuscript text",
                 "locator": None} for domain in DOMAINS],
            "stats_inventory": [],
            "severity_counts": {severity: 0 for severity in SEVERITIES},
            "overall": K.overall_severity([], False),
            "counts": {"issues": 0, "high": 0, "medium": 0, "low": 0, "info": 0,
                       "domains_with_concerns": 0, "stats_rows": 0},
            "missing": [item["path"] for item in not_checked] or ["manuscript text"],
        })
        result["summary"] = (
            "A declared manuscript source could not be checked; methods and statistics were not reviewed."
            if unavailable else
            "No manuscript text was supplied; methods and statistics cannot be reviewed.")
        result["uncertainty"].extend(
            f"{item['path']}: {item['reason']}" for item in not_checked)
        K.finalize(result, out_dir, case, input_dir, summary=result["summary"])
        print(json.dumps({"status": result["status"], "design": "not_reported",
                          "issues": 0, "overall": result["overall"],
                          "out": str(out_dir)}, ensure_ascii=False))
        return 0

    review_data = review(manuscript, case)
    issues = review_data["issues"]
    result.update({
        "status": "partial" if issues or not_checked else "ok",
        "manuscript_status": "reviewed",
        "missing": [item["path"] for item in not_checked],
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
    result["uncertainty"].extend(
        f"{item['path']}: {item['reason']}" for item in not_checked)
    result["summary"] = (
        f"Design={review_data['design']}; {len(issues)} issue(s): "
        f"{review_data['severity_counts']['high']} high, "
        f"{review_data['severity_counts']['medium']} medium, "
        f"{review_data['severity_counts']['low']} low; overall={review_data['overall']}."
        + (f" {len(not_checked)} source(s) not checked." if not_checked else ""))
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
