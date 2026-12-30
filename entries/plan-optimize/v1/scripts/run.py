#!/usr/bin/env python3
"""Experiment protocol generation and refinement Skill.

Turns an objective and stated constraints into a testable, schedulable protocol:
operational variables, controls, sample-size arithmetic, materials/equipment,
a dependency-aware step list with timing, parameter ranges, stopping rules,
safety/ethics confirmations, and three versioned candidate plans with a
recommended option. Facts, planning assumptions and items needing confirmation
are kept separate; catalogue numbers and prices are never invented.
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import math
import re
import sys
from pathlib import Path
from statistics import NormalDist

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import design as D  # noqa: E402

CHALLENGE_ID = "challenge-cf1995b5"
ND = NormalDist()


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #


def as_list(x):
    if x is None:
        return []
    if isinstance(x, list):
        return x
    if isinstance(x, dict):
        return [x]
    return [x]


def num(x, default=None):
    if isinstance(x, bool):
        return default
    if isinstance(x, (int, float)) and math.isfinite(x):
        return float(x)
    if isinstance(x, str):
        m = re.search(r"-?\d+(?:\.\d+)?", x.replace(",", ""))
        if m:
            try:
                return float(m.group())
            except ValueError:
                return default
    return default


def get(case, *keys, default=None):
    for k in keys:
        v = C.deep_find(case, [k])
        if v is not None:
            return v
    return default


def strict_num(x, default=None):
    """Parse one finite numeric scalar without extracting a number from prose/units."""
    if isinstance(x, bool) or x is None or isinstance(x, (dict, list, tuple)):
        return default
    if isinstance(x, (int, float)):
        return float(x) if math.isfinite(x) else default
    if isinstance(x, str) and re.fullmatch(r"\s*[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?\s*", x):
        try:
            value = float(x)
            return value if math.isfinite(value) else default
        except ValueError:
            return default
    return default


def _valid_design_numbers(alpha, power, tails) -> bool:
    return (alpha is not None and power is not None and 0 < alpha < 1 and 0 < power < 1 and tails in {1, 2})


def z_alpha(alpha, tails=2):
    return ND.inv_cdf(1 - alpha / tails)


def z_beta(power):
    return ND.inv_cdf(power)


def n_two_group(delta, sd, alpha=0.05, power=0.8, tails=2, n_pop=None):
    if (delta is None or sd is None or delta <= 0 or sd <= 0 or
            not _valid_design_numbers(alpha, power, tails)):
        return None
    if n_pop is not None and (n_pop < 2 or int(n_pop) != n_pop):
        return None
    n = 2 * ((z_alpha(alpha, tails) + z_beta(power)) ** 2) * (sd ** 2) / (delta ** 2)
    if not math.isfinite(n):
        return None
    n = math.ceil(n)
    if n_pop is not None:
        n = math.ceil(n / (1 + (n - 1) / n_pop))
    return max(2, n)


def power_two_group(n, delta, sd, alpha=0.05, tails=2):
    if (n is None or n < 1 or delta is None or sd is None or delta <= 0 or sd <= 0 or
            not _valid_design_numbers(alpha, 0.8, tails)):
        return None
    z = math.sqrt(n / 2) * delta / sd
    za = z_alpha(alpha, tails)
    return ND.cdf(z - za) + ND.cdf(-z - za)


def n_proportion(p1, p2, alpha=0.05, power=0.8, tails=2):
    if (p1 is None or p2 is None or not 0 <= p1 <= 1 or not 0 <= p2 <= 1 or p1 == p2 or
            not _valid_design_numbers(alpha, power, tails)):
        return None
    pbar = (p1 + p2) / 2
    null_var = 2 * pbar * (1 - pbar)
    alt_var = p1 * (1 - p1) + p2 * (1 - p2)
    if null_var <= 0 or alt_var <= 0:
        return None
    za, zb = z_alpha(alpha, tails), z_beta(power)
    n = ((za * math.sqrt(null_var) + zb * math.sqrt(alt_var)) ** 2) / ((p1 - p2) ** 2)
    return max(2, math.ceil(n)) if math.isfinite(n) else None


def power_proportion(n, p1, p2, alpha=0.05, tails=2):
    if (n is None or n < 1 or p1 is None or p2 is None or p1 == p2 or
            not _valid_design_numbers(alpha, 0.8, tails)):
        return None
    pbar = (p1 + p2) / 2
    null_sd = math.sqrt(2 * pbar * (1 - pbar))
    alt_sd = math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))
    if null_sd <= 0 or alt_sd <= 0:
        return None
    distance = math.sqrt(n) * abs(p1 - p2)
    return ND.cdf((distance - z_alpha(alpha, tails) * null_sd) / alt_sd) + ND.cdf((-distance - z_alpha(alpha, tails) * null_sd) / alt_sd)


def fmt(x, nd=2):
    if x is None:
        return ""
    if isinstance(x, float):
        return f"{x:.{nd}f}".rstrip("0").rstrip(".")
    return str(x)


def source_ref(path: Path | None, field: str = "") -> str:
    if path is None:
        return "input:case.json" + (f"#{field}" if field else "")
    return f"input:{path.name}" + (f"#{field}" if field else "")


# --------------------------------------------------------------------------- #
# variables and controls
# --------------------------------------------------------------------------- #


def build_variables(case: dict) -> tuple[list[dict], list[dict]]:
    variables, assumptions = [], []
    factors = get(case, "factors", "independent_variables", "variables", "interventions", default=[])
    for f in as_list(factors):
        if not isinstance(f, dict):
            variables.append({"name": str(f), "role": "independent", "operational_definition": "TO CONFIRM",
                              "unit": "TO CONFIRM", "measurement": "TO CONFIRM", "range": "", "levels": "",
                              "status": "to_confirm"})
            assumptions.append({"item": f"definition of {f}", "kind": "to_confirm", "value": "", "source": "input:case.json", "impact": "cannot operationalise"})
            continue
        variables.append({
            "name": f.get("name") or f.get("factor") or "unnamed_factor",
            "role": f.get("role") or "independent",
            "operational_definition": f.get("definition") or f.get("operational_definition") or "TO CONFIRM",
            "unit": f.get("unit") or "TO CONFIRM",
            "measurement": f.get("measurement") or f.get("assay") or "TO CONFIRM",
            "range": f.get("range") or f.get("domain") or "",
            "levels": ", ".join(str(x) for x in (f.get("levels") or [])) or f.get("levels") or "",
            "direction": f.get("direction") or "",
            "target": f.get("target"),
            "source": f.get("source") or "input:factors",
            "status": "defined" if (f.get("definition") or f.get("measurement")) else "to_confirm",
        })
    response = get(case, "response", "primary_response", "outcome", "outcomes", default=None)
    for r in as_list(response):
        if not isinstance(r, dict):
            variables.append({"name": str(r), "role": "dependent", "operational_definition": "TO CONFIRM",
                              "unit": "TO CONFIRM", "measurement": "TO CONFIRM", "range": "", "levels": "",
                              "status": "to_confirm"})
            continue
        variables.append({
            "name": r.get("name") or r.get("outcome") or "primary_response",
            "role": "dependent",
            "operational_definition": r.get("definition") or "TO CONFIRM",
            "unit": r.get("unit") or "TO CONFIRM",
            "measurement": r.get("measurement") or r.get("assay") or "TO CONFIRM",
            "range": r.get("range") or "",
            "levels": ", ".join(str(x) for x in (r.get("levels") or [])) if isinstance(r.get("levels"), list) else (r.get("levels") or ""),
            "direction": r.get("direction") or r.get("mode") or "",
            "target": r.get("target") if r.get("target") is not None else r.get("threshold"),
            "source": r.get("source") or "input:response",
            "status": "defined" if (r.get("definition") or r.get("measurement")) else "to_confirm",
        })
    for c in as_list(get(case, "confounders", default=[])):
        variables.append({"name": c.get("name") if isinstance(c, dict) else str(c), "role": "confounder",
                          "operational_definition": (c.get("definition") if isinstance(c, dict) else "") or "TO CONFIRM",
                          "unit": (c.get("unit") if isinstance(c, dict) else "") or "TO CONFIRM",
                          "measurement": (c.get("measurement") if isinstance(c, dict) else "") or "TO CONFIRM",
                          "range": "", "levels": "", "status": "to_confirm"})
    if not variables:
        variables = [
            {"name": "intervention", "role": "independent", "operational_definition": "TO CONFIRM: no factor supplied",
             "unit": "TO CONFIRM", "measurement": "TO CONFIRM", "range": "", "levels": "", "status": "to_confirm"},
            {"name": "primary_response", "role": "dependent", "operational_definition": "TO CONFIRM: no outcome supplied",
             "unit": "TO CONFIRM", "measurement": "TO CONFIRM", "range": "", "levels": "", "status": "to_confirm"},
        ]
        assumptions.append({"item": "variable definitions", "kind": "to_confirm", "value": "none supplied",
                            "source": "input:case.json", "impact": "protocol cannot be executed until defined"})
    return variables, assumptions


def build_controls(case: dict, total_n: int | None) -> list[dict]:
    arms = [str(a) for a in as_list(get(case, "arms", "groups", default=[]))]
    text = C.text_blob(case).lower()
    controls = []
    has_control = any(re.search(r"control|vehicle|placebo|sham|untreated|wild.?type|对照|溶剂|空白", a, re.I) for a in arms) or \
        re.search(r"control group|vehicle control|placebo|对照组|溶剂对照", text)
    if has_control:
        controls.append({"type": "negative/vehicle", "purpose": "estimates the response without the intervention",
                         "excludes": "time, handling and vehicle effects", "n": total_n // max(1, len(arms)) if total_n and arms else None,
                         "source": "input:arms", "status": "defined"})
    else:
        controls.append({"type": "negative/vehicle", "purpose": "REQUIRED: isolates the intervention from vehicle/handling effects",
                         "excludes": "vehicle, handling, time", "n": None, "source": "to_confirm", "status": "to_confirm"})
    positive = get(case, "positive_control", "reference_control", default=None)
    if positive:
        positive_n = strict_num(positive.get("n_per_group") or positive.get("n")) if isinstance(positive, dict) else None
        controls.append({"type": "positive", "purpose": "checks that the assay can detect a known effect",
                         "excludes": "assay insensitivity / null result ambiguity",
                         "n": int(positive_n) if positive_n is not None and positive_n >= 1 else None,
                         "n_status": "input" if positive_n is not None else "to_confirm",
                         "source": "input:positive_control", "status": "defined"})
    else:
        controls.append({"type": "positive", "purpose": "RECOMMENDED: confirms assay sensitivity with a reference standard",
                         "excludes": "assay failure masked as a negative result", "n": None,
                         "source": "to_confirm", "status": "to_confirm"})

    design_raw = get(case, "design", "design_type", default={}) or {}
    design = design_raw if isinstance(design_raw, dict) else {"type": str(design_raw)}
    design_type = str(design.get("type") or design.get("design_type") or "")
    def design_value(*keys):
        return next((design[key] for key in keys if key in design and design[key] is not None), None)

    randomization = design_value("randomization", "randomisation", "allocation")
    blocking = design_value("blocking", "blocks", "block_by")
    blinding = design_value("blinding", "blind", "masking")
    if randomization is None and re.search(r"randomi[sz]", design_type, re.I):
        randomization = design_type
    if blocking is None and re.search(r"block", design_type, re.I):
        blocking = design_type
    if blinding is None and case.get("blinding") not in (None, ""):
        blinding = case.get("blinding")

    def absent_method(value) -> bool:
        return str(value).strip().lower() in {
            "none", "no", "false", "open", "open-label", "unblinded", "not blinded",
            "not randomized", "not randomised", "nonrandomized", "non-randomized", "无", "未盲", "不随机"
        }

    def add_design_control(kind, value, purpose, excludes, source="input:design"):
        if value in (None, ""):
            controls.append({"type": kind, "purpose": "REQUIRED: " + purpose, "excludes": excludes,
                             "n": None, "source": "to_confirm", "status": "to_confirm", "implementation": None})
        elif absent_method(value) or value is False:
            controls.append({"type": kind, "purpose": "NOT USED; justify the residual bias and use objective measures where possible: " + purpose,
                             "excludes": excludes, "n": None, "source": source,
                             "status": "not_used_requires_justification", "implementation": str(value)})
        else:
            controls.append({"type": kind, "purpose": purpose, "excludes": excludes, "n": None,
                             "source": source, "status": "defined", "implementation": str(value)})

    add_design_control("randomization", randomization,
                       "randomize experimental-unit allocation; retain allocation unit, sequence seed/concealment and log",
                       "selection and allocation bias")
    add_design_control("blocking", blocking,
                       "prespecify batch/day or other scientifically justified blocking strata and analyze them accordingly",
                       "batch/time confounding")
    add_design_control("blinding", blinding,
                       "prespecify which allocation/measurement/analysis roles are blinded and the emergency code-break rule",
                       "measurement and reporting bias", "input:design" if blinding is not None else "to_confirm")
    return controls


# --------------------------------------------------------------------------- #
# sample size
# --------------------------------------------------------------------------- #


def sample_size(case: dict) -> dict:
    raw_ss = get(case, "sample_size", "power", default={}) or {}
    ss = raw_ss if isinstance(raw_ss, dict) else {}
    errors = []
    if not isinstance(raw_ss, dict):
        errors.append("sample_size must be an object")

    def supplied(*keys):
        for key in keys:
            if key in ss and ss[key] not in (None, ""):
                return ss[key], key
        return None, None

    alpha_raw, _ = supplied("alpha")
    power_raw, _ = supplied("power")
    tails_raw, _ = supplied("tails")
    alpha = strict_num(alpha_raw) if alpha_raw is not None else 0.05
    power = strict_num(power_raw) if power_raw is not None else 0.8
    tails_value = strict_num(tails_raw) if tails_raw is not None else 2
    tails = int(tails_value) if tails_value in {1, 2} else tails_value
    for label, value, present in (("alpha", alpha, alpha_raw is not None),
                                  ("power", power, power_raw is not None),
                                  ("tails", tails_value, tails_raw is not None)):
        if present and value is None:
            errors.append(f"{label} must be one finite numeric scalar")
    if alpha is None or not 0 < alpha < 1:
        errors.append("alpha must be strictly between 0 and 1")
    if power is None or not 0 < power < 1:
        errors.append("power must be strictly between 0 and 1")
    if tails not in {1, 2}:
        errors.append("tails must be 1 or 2")
    if alpha_raw is None:
        # The default is a planning convention, not an input fact.
        alpha = 0.05
    if power_raw is None:
        power = 0.8

    n_fixed_raw, n_fixed_key = supplied("n_per_group", "n")
    if n_fixed_raw is None and case.get("n_per_group") not in (None, ""):
        n_fixed_raw, n_fixed_key = case.get("n_per_group"), "n_per_group"
    arms = max(1, len(as_list(get(case, "arms", "groups", default=[]))) or 2)
    out = {"method": None, "alpha": alpha, "power": power, "tails": tails,
           "n_per_group": None, "total_n": None, "formula": None, "inputs": {},
           "assumptions": [], "sensitivity": [], "errors": errors, "status": "to_confirm"}
    if alpha_raw is None:
        out["assumptions"].append("alpha=0.05 is a planning default because alpha was not supplied.")
    if power_raw is None:
        out["assumptions"].append("power=0.8 is a planning default because power was not supplied.")

    if n_fixed_raw is not None:
        n_fixed = strict_num(n_fixed_raw)
        if n_fixed is None or n_fixed < 1 or int(n_fixed) != n_fixed:
            errors.append(f"{n_fixed_key} must be a positive integer")
        else:
            out.update({"method": "fixed_by_input", "n_per_group": int(n_fixed),
                        "total_n": int(n_fixed) * arms,
                        "formula": "n fixed by the input, not estimated", "status": "input",
                        "inputs": {"n_per_group": int(n_fixed), "arms": arms}})
            out["assumptions"].append("n was supplied by the case; no power calculation was substituted.")
        out["status"] = "input_error" if errors else "input"
        return out
    if errors:
        out["status"] = "input_error"
        return out

    delta_raw, delta_key = supplied("effect_size", "delta", "difference")
    sd_raw, sd_key = supplied("sd", "sigma", "standard_deviation")
    cv_raw, cv_key = supplied("cv", "coefficient_of_variation")
    rel_raw, rel_key = supplied("relative_effect", "percent_change")
    p1_raw, _ = supplied("p1")
    p2_raw, _ = supplied("p2")
    pop_raw, pop_key = supplied("population_size", "N")
    parsed = {}
    for label, raw, key in (("delta", delta_raw, delta_key), ("sd", sd_raw, sd_key),
                            ("cv", cv_raw, cv_key), ("relative_effect", rel_raw, rel_key),
                            ("p1", p1_raw, "p1"), ("p2", p2_raw, "p2"),
                            ("population_size", pop_raw, pop_key)):
        value = strict_num(raw)
        parsed[label] = value
        if raw is not None and value is None:
            errors.append(f"{key} must be one finite numeric scalar without an embedded unit")
    delta, sd, cv, rel = parsed["delta"], parsed["sd"], parsed["cv"], parsed["relative_effect"]
    p1, p2, n_pop = parsed["p1"], parsed["p2"], parsed["population_size"]
    for label, raw, counterpart, counterpart_raw in (("delta", delta_raw, "sd", sd_raw), ("sd", sd_raw, "delta", delta_raw),
                                                     ("p1", p1_raw, "p2", p2_raw), ("p2", p2_raw, "p1", p1_raw),
                                                     ("cv", cv_raw, "relative_effect", rel_raw),
                                                     ("relative_effect", rel_raw, "cv", cv_raw)):
        if raw is not None and counterpart_raw is None:
            errors.append(f"{label} was supplied without {counterpart}; incomplete inputs are not a sensitivity grid")
    complete_methods = (int(delta_raw is not None and sd_raw is not None) +
                        int(p1_raw is not None and p2_raw is not None) +
                        int(cv_raw is not None and rel_raw is not None))
    if complete_methods > 1:
        errors.append("multiple sample-size methods were supplied; select one primary estimand/method")
    if delta is not None and delta <= 0:
        errors.append("delta/effect_size must be > 0")
    if sd is not None and sd <= 0:
        errors.append("sd must be > 0")
    if cv is not None and cv <= 0:
        errors.append("cv must be > 0 and expressed as a fraction")
    if rel is not None and rel == 0:
        errors.append("relative_effect must be non-zero")
    for label, value in (("p1", p1), ("p2", p2)):
        if value is not None and not 0 <= value <= 1:
            errors.append(f"{label} must be a proportion in [0, 1], not a percentage")
    if p1 is not None and p2 is not None and p1 == p2:
        errors.append("p1 and p2 must differ")
    if n_pop is not None and (n_pop < 2 or int(n_pop) != n_pop):
        errors.append("population_size must be an integer >= 2")
    if errors:
        out["status"] = "input_error"
        return out

    z_text = "z(1-a)" if tails == 1 else "z(1-a/2)"
    responses = [r for r in as_list(get(case, "response", "primary_response", "outcome", default=[])) if isinstance(r, dict)]
    response_unit = responses[0].get("unit") if responses else None
    delta_unit = ss.get("delta_unit") or ss.get("effect_unit") or response_unit
    sd_unit = ss.get("sd_unit") or response_unit
    if ss.get("delta_unit") and ss.get("sd_unit") and C.normalize_unit(ss["delta_unit"]) != C.normalize_unit(ss["sd_unit"]):
        out["status"] = "input_error"
        out["errors"].append("delta_unit and sd_unit are incompatible")
        return out

    if delta_raw is not None and sd_raw is not None:
        n = n_two_group(delta, sd, alpha, power, tails, n_pop)
        out.update({"method": "two_group_mean", "n_per_group": n, "total_n": (n * arms if n else None),
                    "formula": f"n/group = 2*({z_text}+z(power))^2*sd^2/delta^2" +
                               ("; finite-population corrected" if n_pop is not None else ""),
                    "inputs": {"delta": delta, "sd": sd, "population_size": n_pop,
                               "delta_unit": delta_unit, "sd_unit": sd_unit, "arms": arms}})
    elif p1_raw is not None and p2_raw is not None:
        n = n_proportion(p1, p2, alpha, power, tails)
        out.update({"method": "two_proportion", "n_per_group": n, "total_n": (n * arms if n else None),
                    "formula": f"n = [{z_text}*sqrt(2*pbar*(1-pbar)) + z(power)*sqrt(p1*(1-p1)+p2*(1-p2))]^2 / (p1-p2)^2",
                    "inputs": {"p1": p1, "p2": p2, "proportion_unit": "fraction", "arms": arms}})
    elif cv_raw is not None and rel_raw is not None:
        rel_unit = str(ss.get("relative_effect_unit") or ("percent" if rel > 1 else "fraction")).lower()
        if rel_unit in {"percent", "%", "percentage"}:
            relative_fraction = rel / 100.0
        elif rel_unit in {"fraction", "ratio", "1"}:
            relative_fraction = rel
        else:
            out["status"] = "input_error"
            out["errors"].append("relative_effect_unit must be fraction or percent")
            return out
        ratio = relative_fraction / cv
        n = n_two_group(ratio, 1.0, alpha, power, tails, n_pop)
        out.update({"method": "two_group_standardised", "n_per_group": n, "total_n": (n * arms if n else None),
                    "formula": f"n/group = 2*({z_text}+z(power))^2 / (relative_effect/CV)^2",
                    "inputs": {"cv": cv, "cv_unit": "fraction", "relative_effect": rel,
                               "relative_effect_unit": rel_unit, "relative_effect_fraction": relative_fraction,
                               "standardised_delta": ratio, "population_size": n_pop, "arms": arms}})
        out["assumptions"].append("CV is a fraction and relative effect is interpreted using relative_effect_unit; the absolute mean is not needed.")
    else:
        for cv_ in (0.1, 0.2, 0.3):
            for rel_ in (0.2, 0.3, 0.5):
                n = n_two_group(rel_ / cv_, 1.0, alpha, power, tails)
                out["sensitivity"].append({"cv": cv_, "cv_unit": "fraction", "relative_effect": rel_,
                                           "relative_effect_unit": "fraction", "n_per_group": n,
                                           "total_n": n * arms if n else None})
        out["method"] = "sensitivity_grid"
        out["formula"] = f"n/group = 2*({z_text}+z(power))^2 / (relative_effect/CV)^2"
        out["status"] = "assumption_grid"
        out["assumptions"].append("No effect size, SD or CV was supplied. The grid is a planning aid, not a single answer; choose an anchor with the domain expert.")
        return out
    if out["n_per_group"] is not None:
        out["status"] = "computed"
        if out["method"] == "two_group_mean":
            out["achieved_power"] = round(power_two_group(out["n_per_group"], delta, sd, alpha, tails), 3)
        elif out["method"] == "two_group_standardised":
            out["achieved_power"] = round(power_two_group(out["n_per_group"], ratio, 1.0, alpha, tails), 3)
        elif out["method"] == "two_proportion":
            out["achieved_power"] = round(power_proportion(out["n_per_group"], p1, p2, alpha, tails), 3)
    else:
        out["status"] = "input_error"
        out["errors"].append("The selected formula is singular or has no finite positive sample size")
    return out


# --------------------------------------------------------------------------- #
# materials, cost, timeline
# --------------------------------------------------------------------------- #


def build_materials(case: dict) -> tuple[list[dict], list[dict]]:
    rows, issues = [], []
    for m in as_list(get(case, "materials", "reagents", "consumables", default=[])):
        if not isinstance(m, dict):
            m = {"name": str(m)}
        qty_raw = m.get("qty") if m.get("qty") is not None else m.get("quantity")
        per_sample_raw = m.get("qty_per_sample") if m.get("qty_per_sample") is not None else m.get("per_sample")
        price_raw = m.get("unit_price") if m.get("unit_price") is not None else m.get("price")
        qty, per_sample, price = strict_num(qty_raw), strict_num(per_sample_raw), strict_num(price_raw)
        cost_issues = []
        if qty_raw not in (None, "") and qty is None:
            cost_issues.append("invalid_qty")
        if per_sample_raw not in (None, "") and per_sample is None:
            cost_issues.append("invalid_qty_per_sample")
        if price_raw not in (None, "") and (price is None or price < 0):
            cost_issues.append("invalid_unit_price")
        if qty_raw in (None, "") and per_sample_raw in (None, ""):
            cost_issues.append("quantity_to_confirm")
        if price_raw in (None, ""):
            cost_issues.append("unit_price_to_confirm")
        if qty is not None and qty < 0 or per_sample is not None and per_sample < 0:
            cost_issues.append("negative_quantity")
        cat = m.get("catalog") or m.get("catalog_number") or m.get("cat_no")
        rows.append({
            "item": m.get("name") or m.get("item") or "unnamed",
            "spec": m.get("spec") or m.get("grade") or "",
            "supplier": m.get("supplier") or m.get("vendor") or "",
            "catalog": cat if cat else None,
            "qty": qty, "qty_per_sample": per_sample, "unit": m.get("unit") or "",
            "unit_price": price, "currency": m.get("currency") or get(case, "currency", default="") or "",
            "lead_time_days": strict_num(m.get("lead_time_days")),
            "available": m.get("available") if m.get("available") is not None else m.get("availability", "TO CONFIRM"),
            "cost_input_issues": cost_issues,
            "source": "input:materials",
        })
        if not cat:
            issues.append({"item": rows[-1]["item"], "field": "catalog", "status": "to_confirm",
                           "note": "No catalogue number supplied; none was invented."})
        if price is None:
            issues.append({"item": rows[-1]["item"], "field": "unit_price", "status": "to_confirm",
                           "note": "No price supplied; cost is reported as unknown, not estimated."})
    return rows, issues


def build_equipment(case: dict) -> list[dict]:
    rows = []
    for e in as_list(get(case, "equipment", "instruments", default=[])):
        if not isinstance(e, dict):
            e = {"name": str(e)}
        rate_raw = e.get("day_rate") if e.get("day_rate") is not None else e.get("rate")
        days_raw = e.get("days") if e.get("days") is not None else e.get("booking_days")
        qty_raw = e.get("qty", 1)
        qty, rate, days = strict_num(qty_raw, 1), strict_num(rate_raw), strict_num(days_raw)
        cost_issues = []
        if qty is None or qty <= 0:
            cost_issues.append("invalid_qty")
        if rate_raw in (None, ""):
            cost_issues.append("day_rate_to_confirm")
        elif rate is None or rate < 0:
            cost_issues.append("invalid_day_rate")
        if days_raw in (None, ""):
            cost_issues.append("booking_days_to_confirm")
        elif days is None or days < 0:
            cost_issues.append("invalid_booking_days")
        rows.append({"item": e.get("name") or "unnamed", "model": e.get("model") or "",
                     "spec": e.get("spec") or e.get("range") or "", "qty": qty,
                     "day_rate": rate, "days": days, "currency": e.get("currency") or get(case, "currency", default="") or "",
                     "lead_time_days": strict_num(e.get("lead_time_days")),
                     "available": e.get("available") if e.get("available") is not None else e.get("availability", "TO CONFIRM"),
                     "cost_input_issues": cost_issues, "source": "input:equipment"})
    return rows


def _time_value(raw, target: str, workday_hours: float) -> tuple[float | None, str | None]:
    """Parse minutes/days with explicit units; numeric bare values use the field unit."""
    if raw in (None, ""):
        return (0.0, None) if target == "wait_days" else (None, None)
    value = strict_num(raw)
    if value is not None:
        return value, None
    match = re.fullmatch(r"\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*([A-Za-zµμ°]+)\s*", str(raw))
    if not match:
        return None, f"invalid {target}: {raw!r}"
    number = strict_num(match.group(1))
    unit = C.normalize_unit(match.group(2))
    if target == "duration_min":
        factors = {"s": 1 / 60, "min": 1, "h": 60, "d": 60 * workday_hours}
        if unit not in factors:
            return None, f"duration unit {match.group(2)!r} is incompatible with minutes"
        return number * factors[unit], None
    factors = {"s": 1 / 86400, "min": 1 / 1440, "h": 1 / 24, "d": 1}
    if unit not in factors:
        return None, f"wait unit {match.group(2)!r} is incompatible with days"
    return number * factors[unit], None


def resolve_workday_hours(case: dict) -> float:
    raw = get(case, "working_hours_per_day", "workday_hours", default=None)
    value = strict_num(raw, 8.0)
    return value if value is not None and value > 0 else 8.0


def build_steps(case: dict, variables: list[dict], materials: list[dict], equipment: list[dict],
                total_n: int | None = None, workday_hours: float = 8.0) -> tuple[list[dict], bool]:
    raw = as_list(get(case, "steps", "procedure", "workflow", default=[]))
    steps, templated = [], False
    if raw:
        for i, s in enumerate(raw, start=1):
            if not isinstance(s, dict):
                s = {"action": str(s)}
            explicit_min = s.get("duration_min") is not None
            duration_raw = s.get("duration_min") if explicit_min else s.get("duration")
            duration, duration_error = _time_value(duration_raw, "duration_min", workday_hours)
            wait, wait_error = _time_value(s.get("wait_days"), "wait_days", workday_hours)
            depends_raw = s.get("depends_on") if s.get("depends_on") is not None else ([f"S{i-1:02d}"] if i > 1 else [])
            per_sample_raw = s.get("per_sample", False)
            per_sample = per_sample_raw if isinstance(per_sample_raw, bool) else str(per_sample_raw).strip().lower() in {"true", "yes", "1"}
            steps.append({"id": str(s.get("id") or f"S{i:02d}"), "phase": s.get("phase") or "execution",
                          "action": s.get("action") or s.get("step") or "unnamed step",
                          "equipment": s.get("equipment") or "", "materials": s.get("materials") or "",
                          "parameters": s.get("parameters") if s.get("parameters") is not None else (s.get("parameter_values") or ""),
                          "duration_min": duration, "duration_unit": "min",
                          "duration_interpretation": "explicit duration_min" if explicit_min else "bare duration interpreted as minutes",
                          "wait_days": wait, "wait_unit": "calendar_day",
                          "timing_error": "; ".join(x for x in (duration_error, wait_error) if x) or None,
                          "depends_on": D.id_list(depends_raw), "per_sample": per_sample,
                          "sample_count_for_workload": total_n if per_sample else None,
                          "effective_duration_min": (None if per_sample and total_n is None else
                                                       duration * total_n if per_sample and duration is not None else duration),
                          "workload_status": ("resolved" if not per_sample or total_n is not None else "total_n_to_confirm"),
                          "output": s.get("output") or "", "qc": s.get("qc") or "",
                          "acceptance": s.get("acceptance") or s.get("acceptance_criteria") or "",
                          "automation": s.get("automation") or s.get("opentrons") or s.get("robot") or ""})
    else:
        templated = True
        eq = ", ".join(e["item"] for e in equipment[:3]) if equipment else "TO CONFIRM"
        mat = ", ".join(m["item"] for m in materials[:3]) if materials else "TO CONFIRM"
        steps = [
            {"id": "S01", "phase": "approval", "action": "Confirm ethics/safety approval, sample availability and equipment booking",
             "equipment": "", "materials": "", "parameters": "approval IDs and booking references", "duration_min": 60,
             "wait_days": 0, "depends_on": [], "per_sample": False, "output": "approval and booking record", "qc": "all approvals current"},
            {"id": "S02", "phase": "preparation", "action": "Label, randomise and prepare samples; equilibrate to assay conditions",
             "equipment": eq, "materials": mat, "parameters": "randomisation seed; equilibration time TO CONFIRM",
             "duration_min": 30, "wait_days": 0, "depends_on": ["S01"], "per_sample": True,
             "output": "randomised sample log", "qc": "labels match randomisation list"},
            {"id": "S03", "phase": "intervention", "action": "Apply the intervention at the assigned level to each arm",
             "equipment": eq, "materials": mat, "parameters": "levels and units from variables.csv",
             "duration_min": 20, "wait_days": 0, "depends_on": ["S02"], "per_sample": True,
             "output": "treated samples", "qc": "dose log checked by second person"},
            {"id": "S04", "phase": "wait", "action": "Incubate / expose for the protocol duration",
             "equipment": "", "materials": "", "parameters": "duration and temperature TO CONFIRM",
             "duration_min": 0, "wait_days": 1, "depends_on": ["S03"], "per_sample": False,
             "output": "exposed samples", "qc": "incubator log"},
            {"id": "S05", "phase": "measurement", "action": "Measure the primary response and record raw instrument output",
             "equipment": eq, "materials": mat, "parameters": "assay settings TO CONFIRM",
             "duration_min": 15, "wait_days": 0, "depends_on": ["S04"], "per_sample": True,
             "output": "raw measurement file", "qc": "calibration/blank within range"},
            {"id": "S06", "phase": "analysis", "action": "QC, lock the dataset and analyse the pre-specified contrast",
             "equipment": "", "materials": "", "parameters": "alpha and model from sample_size.json",
             "duration_min": 120, "wait_days": 0, "depends_on": ["S05"], "per_sample": False,
             "output": "locked dataset and analysis report", "qc": "analysis script versioned"},
        ]
        for s in steps:
            s.update({"duration_unit": "min", "duration_interpretation": "generic planning template",
                      "wait_unit": "calendar_day", "timing_error": None,
                      "sample_count_for_workload": total_n if s["per_sample"] else None,
                      "effective_duration_min": (None if s["per_sample"] and total_n is None else
                                                       s["duration_min"] * total_n if s["per_sample"] else s["duration_min"]),
                      "workload_status": "resolved" if not s["per_sample"] or total_n is not None else "total_n_to_confirm"})
    for s in steps:
        s.setdefault("acceptance", "")
        s.setdefault("automation", "")
    graph = D.analyze_step_graph(steps)
    by_id = {s["id"]: s for s in steps}
    finish: dict[str, float] = {}
    timing_resolved = bool(steps) and all(
        s.get("effective_duration_min") is not None and s.get("effective_duration_min") >= 0 and
        s.get("wait_days") is not None and s.get("wait_days") >= 0 and not s.get("timing_error") for s in steps)
    crit: list[str] = []
    if graph["valid"] and timing_resolved:
        for n in graph["order"]:
            s = by_id[n]
            start = max([finish[d] for d in s.get("depends_on") or []], default=0.0)
            duration_days = s["effective_duration_min"] / (60.0 * workday_hours)
            exact_finish = start + duration_days + s["wait_days"]
            s["start_day"] = round(start, 6)
            s["finish_day"] = round(exact_finish, 6)
            finish[n] = exact_finish
        cur = max(finish, key=finish.get) if finish else None
        while cur:
            crit.append(cur)
            preds = [p for p in (by_id[cur].get("depends_on") or []) if p in by_id]
            cur = max(preds, key=lambda x: finish.get(x, 0)) if preds else None
        crit.reverse()  # dependency tracing is backward; reports use execution order
    else:
        for s in steps:
            s["start_day"], s["finish_day"] = None, None
    for s in steps:
        s["critical"] = s["id"] in crit
        s["critical_rank"] = crit.index(s["id"]) if s["id"] in crit else None
    return steps, templated


def timeline_summary(steps: list[dict], workday_hours: float = 8.0) -> dict:
    graph = D.analyze_step_graph(steps)
    base = {"acyclic": graph["acyclic"], "cycles": graph["cycles"],
            "duplicate_ids": graph["duplicate_ids"], "missing_dependencies": graph["missing_dependencies"],
            "workday_hours": workday_hours, "duration_unit": "working_day",
            "wait_unit": "calendar_day", "resource_capacity_status": "to_confirm"}
    resolved = bool(steps) and graph["valid"] and all(s.get("finish_day") is not None for s in steps)
    if not resolved:
        base.update({"duration_days": None, "critical_path": [], "schedulable": False,
                     "timing_status": "invalid_dependency_graph" if not graph["valid"] else "unresolved_sample_workload_or_time"})
        base["timing_note"] = "No schedule is claimed until dependencies, durations and per-sample total_n are resolved."
        return base
    finish = max(s["finish_day"] for s in steps)
    critical = [s["id"] for s in sorted((s for s in steps if s.get("critical")), key=lambda s: s.get("critical_rank"))]
    base.update({"duration_days": round(finish, 2), "critical_path": critical, "schedulable": True,
                 "timing_status": "dependency_schedule_resolved"})
    base["timing_note"] = ("finish=start+effective_duration_min/(60*workday_hours)+wait_days; "
                           "effective_duration_min=duration_min*total_n for per_sample steps. "
                           "This is an earliest-start dependency schedule, not a verified shared-resource/calendar booking; wait days are calendar days.")
    return base


# --------------------------------------------------------------------------- #
# risks, stopping, safety, data management
# --------------------------------------------------------------------------- #


def build_risks(case: dict) -> list[dict]:
    rows = []
    for r in as_list(get(case, "risks", "failure_modes", default=[])):
        if not isinstance(r, dict):
            r = {"name": str(r)}
        rows.append({"failure_mode": r.get("name") or r.get("failure_mode") or "unnamed",
                     "likelihood": r.get("likelihood") or "to_confirm",
                     "impact": r.get("impact") or "to_confirm",
                     "detection": r.get("detection") or "to_confirm",
                     "mitigation": r.get("mitigation") or "to_confirm",
                     "stop_rule": r.get("stop_rule") or "to_confirm",
                     "alternative_path": r.get("alternative_path") or r.get("fallback") or "to_confirm",
                     "source": r.get("source") or "input:risks"})
    defaults = [
        ("contamination / batch failure", "blank and positive control out of prespecified range",
         "single-use consumables; include blank per batch", "stop and quarantine the affected batch",
         "replace validated consumables and repeat only after root-cause review"),
        ("insufficient sample / attrition", "available n falls below the prespecified arm/batch allocation",
         "track accrual and attrition by arm; prespecify replacement rules", "pause; do not silently replace or change the estimand",
         "revise recruitment/resource plan with reason, evidence and conclusion-scope impact"),
        ("instrument failure or drift", "calibration or prespecified QC chart fails",
         "calibrate before each run; identify a compatible backup", "stop and quarantine affected measurements",
         "re-calibrate or use a validated backup after cross-check"),
        ("no detectable signal", "positive control fails or all readouts are outside validated QC limits",
         "check assay sensitivity, positive control and raw traces", "do not escalate outside the approved domain or call this a biological null",
         "troubleshoot the assay before considering a separately justified design revision"),
        ("unblinding / allocation error", "allocation or code-break log mismatches the assigned experimental unit",
         "allocation concealment, blinded role list and second-person check", "pause and quarantine affected assignments/data for expert review",
         "document protocol deviation and assess validity; never re-randomize after outcomes merely to repair bias"),
    ]
    existing = {r["failure_mode"].lower() for r in rows}
    for name, detection, mitigation, stop_rule, alternative in defaults:
        if name.lower() not in existing:
            rows.append({"failure_mode": name, "likelihood": "to_confirm", "impact": "to_confirm",
                         "detection": detection, "mitigation": mitigation, "stop_rule": stop_rule,
                         "alternative_path": alternative, "source": "default_template"})
    return rows


def build_safety(case: dict) -> dict:
    hazards = as_list(get(case, "hazards", "safety", default=[]))
    rows = []
    for h in hazards:
        if isinstance(h, dict):
            rows.append({"hazard": h.get("name") or h.get("hazard") or "unnamed", "sds": h.get("sds") or None,
                         "ppe": h.get("ppe") or "TO CONFIRM", "waste": h.get("waste") or "TO CONFIRM",
                         "first_aid": h.get("first_aid") or "TO CONFIRM", "source": "input"})
        else:
            rows.append({"hazard": str(h), "sds": None, "ppe": "TO CONFIRM", "waste": "TO CONFIRM",
                         "first_aid": "TO CONFIRM", "source": "input"})
    ethics = get(case, "ethics", default={}) or {}
    if not isinstance(ethics, dict):
        ethics = {"note": str(ethics)}
    blob = C.text_blob(case)
    human_raw = get(case, "human_material_involved", "human_subjects", default=None)
    animal_raw = get(case, "animal_involved", "animal_subjects", default=None)
    human = human_raw if isinstance(human_raw, bool) else bool(re.search(
        r"\b(?:human|patient|participant|blood|serum|plasma)\b|human\s+tissue|人体|受试者|患者|志愿者|人血", blob, re.I))
    # Word boundaries avoid classifying "concentration" or "preparation" as rat research.
    animal = animal_raw if isinstance(animal_raw, bool) else bool(re.search(
        r"\b(?:mouse|mice|rat|rats|rabbit|rabbits|animal|animals|zebrafish)\b|\bin\s+vivo\b|小鼠|大鼠|动物实验",
        blob, re.I))
    required_raw = ethics.get("required") if "required" in ethics else ethics.get("approval_required")
    ethics_required = (human or animal) if required_raw is None else (
        required_raw if isinstance(required_raw, bool) else str(required_raw).strip().lower() not in {"false", "no", "not required", "none", "0"})
    approval_status = ethics.get("approval_status") or "TO CONFIRM"
    approval_id = ethics.get("approval_id") or None
    consent = ethics.get("consent") or ("TO CONFIRM" if human else "not applicable / confirm")
    approval_open = ethics_required and (
        str(approval_status).lower() not in {"approved", "current", "valid"} or not approval_id or
        (human and str(consent).upper() == "TO CONFIRM")
    )
    sds_missing = [r["hazard"] for r in rows if not r["sds"]]
    confirmations = (["current ethics approval/ID" + (" and consent form" if human else "")] if approval_open else [])
    if not rows:
        confirmations.append("hazard inventory")
    elif sds_missing:
        confirmations.append("SDS for: " + ", ".join(sds_missing))
    return {"hazards": rows, "hazard_count": len(rows),
            "sds_missing": sds_missing,
            "human_material_involved": human, "animal_involved": animal,
            "ethics_required": ethics_required, "approval_open": approval_open,
            "approval_status": approval_status,
            "approval_id": approval_id,
            "consent": consent,
            "notes": ethics.get("notes") or "",
            "to_confirm": confirmations}


def build_data_management(case: dict) -> dict:
    dm = get(case, "data_management", default={}) or {}
    if not isinstance(dm, dict):
        dm = {}
    return {"raw_data_location": dm.get("raw_data_location") or "TO CONFIRM",
            "file_naming": dm.get("file_naming") or "date_project_step_sampleID_version",
            "backup": dm.get("backup") or "TO CONFIRM",
            "access": dm.get("access") or "TO CONFIRM",
            "retention": dm.get("retention") or "TO CONFIRM",
            "analysis_script_version": dm.get("analysis_script_version") or "TO CONFIRM",
            "locked_dataset": dm.get("locked_dataset") or "lock after QC; no edits to raw",
            "metadata": ["sample ID", "arm", "batch", "operator", "instrument ID", "timestamp", "units", "raw file hash"]}


# --------------------------------------------------------------------------- #
# candidates and recommendation
# --------------------------------------------------------------------------- #


def budget_info(case: dict) -> dict:
    raw = get(case, "budget", "budget_total", "max_cost", default=None)
    if isinstance(raw, dict):
        amount = strict_num(raw.get("amount") if raw.get("amount") is not None else raw.get("value"))
        currency = raw.get("currency") or get(case, "currency", default=None)
    else:
        amount = strict_num(raw)
        currency = get(case, "currency", default=None)
    return {"amount": amount, "currency": currency,
            "status": "input" if amount is not None and amount >= 0 else "to_confirm"}


def build_cost_model(case: dict, materials: list[dict], equipment: list[dict]) -> dict:
    fixed, per_sample, equip = 0.0, 0.0, 0.0
    issues, unknown_items, availability = [], [], []
    if not materials:
        issues.append("materials_to_confirm")
    if not equipment:
        issues.append("equipment_to_confirm")
    for m in materials:
        item = m.get("item")
        item_issues = list(m.get("cost_input_issues") or [])
        issues.extend(f"material:{item}:{issue}" for issue in item_issues)
        if item_issues:
            unknown_items.append(item)
        if not item_issues and m.get("unit_price") is not None:
            if m.get("qty") is not None:
                fixed += m["qty"] * m["unit_price"]
            if m.get("qty_per_sample") is not None:
                per_sample += m["qty_per_sample"] * m["unit_price"]
        state = m.get("available")
        if state is False or str(state).strip().lower() in {"unavailable", "out_of_stock", "discontinued", "booked", "no"}:
            availability.append(f"material:{item}:{state}")
    for e in equipment:
        item = e.get("item")
        item_issues = list(e.get("cost_input_issues") or [])
        issues.extend(f"equipment:{item}:{issue}" for issue in item_issues)
        if item_issues:
            unknown_items.append(item)
        if not item_issues and e.get("day_rate") is not None and e.get("days") is not None and e.get("qty") is not None:
            equip += e["qty"] * e["day_rate"] * e["days"]
        state = e.get("available")
        if state is False or str(state).strip().lower() in {"unavailable", "out_of_service", "booked", "no"}:
            availability.append(f"equipment:{item}:{state}")
    currencies = sorted({str(x.get("currency")).strip().upper() for x in list(materials) + list(equipment)
                         if x.get("currency") not in (None, "")})
    if len(currencies) > 1:
        issues.append("mixed_explicit_currencies:" + "+".join(currencies))
    currency = currencies[0] if len(currencies) == 1 else (get(case, "currency", default=None) if not currencies else None)
    return {"fixed_material_subtotal": fixed, "per_sample_unit_cost": per_sample,
            "equipment_subtotal": equip, "issues": issues,
            "unknown_cost_items": sorted(set(unknown_items)), "currency": currency,
            "explicit_currencies": currencies, "unavailable_resources": availability,
            "needs_total_n": any(m.get("qty_per_sample") is not None for m in materials)}


def build_candidates(case: dict, ss: dict, timeline: dict, materials: list[dict],
                     equipment: list[dict], budget: float | None) -> list[dict]:
    arms = max(1, len(as_list(get(case, "arms", "groups", default=[]))) or 2)
    base_n = ss.get("n_per_group")
    model = build_cost_model(case, materials, equipment)
    budget_meta = budget_info(case)
    deadline = strict_num(get(case, "max_duration_days", "deadline_days", "time_limit_days", default=None))
    variables, _ = build_variables(case)
    variants = [
        ("V1", "screening", base_n, 1, "primary declared arms only; one batch", 0.8),
        ("V2", "confirmatory", base_n, 2, "primary declared arms; two independent batches", 1.0),
        ("V3", "high-information", math.ceil(base_n * 1.5) if base_n is not None else None, 3,
         "primary declared arms; 1.5x n/group/batch and three independent batches", 1.5),
    ]
    out = []
    inputs = ss.get("inputs") or {}
    for vid, label, n, batches, levels, info in variants:
        total = n * arms * batches if n is not None else None
        candidate_steps, _ = build_steps(case, variables, materials, equipment, total, resolve_workday_hours(case))
        candidate_timeline = timeline_summary(candidate_steps, resolve_workday_hours(case))
        days = candidate_timeline.get("duration_days")
        duration_status = (candidate_timeline.get("timing_status") if batches == 1 else
                           "known_lower_bound_batch_repetition_and_calendar_to_confirm" if days is not None else
                           candidate_timeline.get("timing_status"))
        if deadline is None or days is None:
            within_deadline = None
        elif days > deadline:
            within_deadline = False
        elif batches == 1:
            within_deadline = True
        else:
            within_deadline = None  # a lower bound below the deadline does not prove feasibility
        pw = None
        if n is not None and ss.get("method") == "two_group_mean":
            pw = power_two_group(n, inputs.get("delta"), inputs.get("sd"), ss.get("alpha"), ss.get("tails"))
        elif n is not None and ss.get("method") == "two_group_standardised":
            pw = power_two_group(n, inputs.get("standardised_delta"), 1.0, ss.get("alpha"), ss.get("tails"))
        elif n is not None and ss.get("method") == "two_proportion":
            pw = power_proportion(n, inputs.get("p1"), inputs.get("p2"), ss.get("alpha"), ss.get("tails"))
        subtotal = (model["fixed_material_subtotal"] + model["equipment_subtotal"] +
                    (model["per_sample_unit_cost"] * total if total is not None else 0))
        cost_issues = list(model["issues"])
        if total is None and model["needs_total_n"]:
            cost_issues.append("total_n_to_confirm_for_per_sample_cost")
        if budget is not None and budget_meta.get("currency") and model.get("currency") and \
                str(budget_meta["currency"]).upper() != str(model["currency"]).upper():
            cost_issues.append("budget_currency_mismatch")
        fully_known = not cost_issues and (total is not None or not model["needs_total_n"])
        cost_known = round(subtotal, 2) if fully_known else None
        within_budget = (cost_known <= budget) if fully_known and budget is not None and cost_known is not None else None
        out.append({"version": vid, "label": label, "n_per_group": n, "n_per_group_per_batch": n,
                    "arms": arms, "batches": batches, "total_n": total, "levels": levels,
                    "power": round(pw, 3) if pw is not None else None,
                    "power_basis": "n/group/batch; cluster and batch effects not estimated" if pw is not None else "not_calculable",
                    "meets_target_power": (pw >= ss.get("power") if pw is not None else None),
                    "duration_days": days, "duration_status": duration_status,
                    "deadline_days": deadline, "within_deadline": within_deadline,
                    "cost_known": cost_known, "known_cost_subtotal": round(subtotal, 2),
                    "cost_currency": model.get("currency"),
                    "cost_status": "known" if fully_known else "partial_unknown_resource_inputs",
                    "cost_issues": cost_issues, "unknown_cost_items": model["unknown_cost_items"],
                    "within_budget": within_budget,
                    "resource_feasible": False if model["unavailable_resources"] else None,
                    "unavailable_resources": model["unavailable_resources"],
                    "information_score": info})
    target_power = ss.get("power", 0.8)
    eligible = [c for c in out if c["within_budget"] is True and c["power"] is not None and
                c["power"] >= target_power and c["resource_feasible"] is not False and
                (c["deadline_days"] is None or c["within_deadline"] is True)]
    rec = max(eligible, key=lambda c: (c["information_score"], -c["cost_known"]))["version"] if eligible else "V2"
    reason = ("highest-information candidate meeting arithmetic budget and target power without a declared resource or deadline conflict"
              if eligible else "confirmatory fallback; affordability, power, availability or deadline remains unverified")
    for c in out:
        c["recommended"] = c["version"] == rec
        c["recommendation_basis"] = reason if c["recommended"] else "not selected by the deterministic constraint filter"
    return out


def plan_summary(case: dict) -> dict:
    """Compact before/after signature used by the revision evidence log."""
    variables, _ = build_variables(case)
    ss = sample_size(case)
    materials, _ = build_materials(case)
    equipment = build_equipment(case)
    steps, _ = build_steps(case, variables, materials, equipment, ss.get("total_n"), resolve_workday_hours(case))
    timeline = timeline_summary(steps, resolve_workday_hours(case))
    budget = budget_info(case)["amount"]
    candidates = build_candidates(case, ss, timeline, materials, equipment, budget)
    return {
        "arms": [str(a) for a in as_list(get(case, "arms", "groups", default=[]))],
        "parameter_domains": {v["name"]: v.get("levels") or v.get("range") or "TO CONFIRM"
                              for v in variables if v.get("role") == "independent"},
        "responses": [v["name"] for v in variables if v.get("role") == "dependent"],
        "n_per_group": ss.get("n_per_group"), "total_n": ss.get("total_n"),
        "duration_days": timeline.get("duration_days"), "budget": budget,
        "recommended": next((c["version"] for c in candidates if c.get("recommended")), None),
        "candidate_cost_status": {c["version"]: c.get("cost_status") for c in candidates},
    }


# --------------------------------------------------------------------------- #
# prose
# --------------------------------------------------------------------------- #


def protocol_markdown(case: dict, obj: str, hyp: list[str], variables, controls, ss, materials,
                      equipment, steps, timeline, risks, safety, dm, assumptions, candidates, rec,
                      ledger, feedback, revision, preflight, risks_and_alternatives=None,
                      exceptions_uncertainties=None) -> str:
    L = ["# Experiment protocol", "", f"**Objective.** {obj or 'TO CONFIRM'}", "",
         f"**Structured preflight.** {preflight['status']}: {preflight['error_count']} structural error(s), "
         f"{preflight['open_confirmation_count']} open confirmation(s). Planning only; execution is not authorized.", ""]
    L += ["## 1. Testable question and hypotheses", ""]
    L += [f"- H{i}: {h}" for i, h in enumerate(hyp, start=1)] or ["- TO CONFIRM: no hypothesis supplied."]
    L += ["", "## 2. Variables and operational definitions", "",
          "| Variable | Role | Definition | Unit | Measurement | Range/levels | Status |", "|---|---|---|---|---|---|---|"]
    for v in variables:
        L.append(f"| {v['name']} | {v['role']} | {v['operational_definition']} | {v['unit']} | {v['measurement']} | {v['range'] or v['levels'] or '-'} | {v['status']} |")
    L += ["", "## 3. Controls", "", "| Type | Purpose | Confounder excluded | n | Source |", "|---|---|---|---:|---|"]
    for c in controls:
        L.append(f"| {c['type']} | {c['purpose']} | {c['excludes']} | {c['n'] or '-'} | {c['source']} |")
    L += ["", "## 4. Sample size", "",
          f"- Method: **{ss.get('method')}**; status: **{ss.get('status')}**.",
          f"- n per group: **{ss.get('n_per_group') or 'TO CONFIRM'}**; total: **{ss.get('total_n') or 'TO CONFIRM'}**.",
          f"- Formula: {ss.get('formula') or 'not applicable'}.", ""]
    for a in ss.get("assumptions") or []:
        L.append(f"- Assumption: {a}")
    for e in ss.get("errors") or []:
        L.append(f"- Input error: {e}")
    if ss.get("inputs"):
        L.append(f"- Inputs and units: `{json.dumps(C.json_safe(ss['inputs']), ensure_ascii=False, sort_keys=True)}`")
    if ss.get("sensitivity"):
        L += ["", "| CV | Relative effect | n/group | Total |", "|---:|---:|---:|---:|"]
        for r in ss["sensitivity"]:
            L.append(f"| {r['cv']} | {r['relative_effect']:.0%} | {r['n_per_group']} | {r['total_n']} |")
    L += ["", "## 5. Materials and equipment", "",
          "| Item | Spec | Supplier | Catalogue | Qty | Unit price | Currency | Source |", "|---|---|---|---|---|---:|---|---|"]
    for m in materials:
        quantity = m["qty"] if m.get("qty") is not None else m.get("qty_per_sample")
        L.append(f"| {m['item']} | {m['spec']} | {m['supplier']} | {m['catalog'] or 'TO CONFIRM'} | {fmt(quantity)} {m['unit']} | {fmt(m['unit_price'])} | {m['currency']} | {m['source']} |")
    for e in equipment:
        L.append(f"| {e['item']} | {e['spec'] or e['model']} | - | - | {fmt(e['qty'])} | {fmt(e['day_rate'])} / day | - | {e['source']} |")
    L += ["", "## 6. Procedure and timing", "",
          f"Critical path: **{' -> '.join(timeline.get('critical_path') or []) or 'TO CONFIRM'}**; "
          f"estimated duration **{timeline.get('duration_days') if timeline.get('duration_days') is not None else 'TO CONFIRM'} working days**. {timeline.get('timing_note', '')}", "",
          "| ID | Phase | Action | Depends on | Unit duration (min) | Per sample | Effective duration (min) | Wait (calendar d) | Start day | Finish day | Critical | QC |",
          "|---|---|---|---|---:|---|---:|---:|---:|---:|---|---|"]
    for s in steps:
        L.append(f"| {s['id']} | {s['phase']} | {s['action']} | {', '.join(s.get('depends_on') or []) or '-'} | {fmt(s.get('duration_min'))} | {s.get('per_sample')} | {fmt(s.get('effective_duration_min'))} | {fmt(s.get('wait_days'))} | {s.get('start_day')} | {s.get('finish_day')} | {'yes' if s.get('critical') else ''} | {s.get('qc') or ''} |")
    L += ["", "## 7. Parameter ranges and stopping rules", "",
          "| Parameter | Allowed range | Source | Out-of-range action |", "|---|---|---|---|"]
    for v in variables:
        if v["role"] == "independent":
            L.append(f"| {v['name']} | {v['range'] or v['levels'] or 'TO CONFIRM'} | {v['status']} | stop; do not extrapolate outside the stated domain |")
    L += ["", "## 8. Risks, anomalies and stop/go", "",
          "| Failure mode | Likelihood | Impact | Detection | Mitigation | Stop rule | Alternative path |", "|---|---|---|---|---|---|---|"]
    for r in risks:
        L.append(f"| {r['failure_mode']} | {r['likelihood']} | {r['impact']} | {r['detection']} | {r['mitigation']} | {r['stop_rule']} | {r.get('alternative_path') or 'TO CONFIRM'} |")
    if risks_and_alternatives:
        L += ["", "### Alternative paths and plan-level fallbacks", "",
              "| ID | Failure mode | Trigger | Stop rule | Alternative path | Fallback version | Status |",
              "|---|---|---|---|---|---|---|"]
        for alt in risks_and_alternatives.get("alternatives") or []:
            L.append(f"| {alt.get('id')} | {alt.get('failure_mode')} | {alt.get('detection_trigger')} | {alt.get('stop_rule')} | "
                     f"{alt.get('alternative_path')} | {alt.get('fallback_version')} | {alt.get('status')} |")
        for fallback in risks_and_alternatives.get("plan_fallbacks") or []:
            L.append(f"| - | plan fallback | {fallback.get('condition')} | - | {fallback.get('from_version')} -> {fallback.get('to_version')} | "
                     f"{fallback.get('to_version')} | {fallback.get('status')} |")
    L += ["", "## 9. Safety and ethics", "",
          f"- Human material involved: **{safety['human_material_involved']}**; animal involved: **{safety['animal_involved']}**.",
          f"- Approval status: **{safety['approval_status']}**; approval ID: {safety['approval_id'] or 'TO CONFIRM'}.",
          f"- Consent: {safety['consent']}."]
    for h in safety["hazards"]:
        L.append(f"- {h['hazard']}: SDS {h['sds'] or 'TO CONFIRM'}, PPE {h['ppe']}, waste {h['waste']}.")
    L += ["", "## 10. Data management", ""]
    for k, v in dm.items():
        if k != "metadata":
            L.append(f"- **{k}**: {v}")
    L += ["", "## 11. Versioned candidate plans", "",
          "| Version | Design | n/group/batch | Total n | Batches | Power | Duration (d) | Duration status | Known subtotal | Total cost | Cost status | Within budget/deadline | Recommended |",
          "|---|---|---:|---:|---:|---:|---:|---|---:|---:|---|---|---|"]
    for c in candidates:
        feasibility = f"budget={c['within_budget'] if c['within_budget'] is not None else 'unknown'}; deadline={c['within_deadline'] if c['within_deadline'] is not None else 'unknown'}"
        L.append(f"| {c['version']} | {c['label']} | {c['n_per_group'] if c['n_per_group'] is not None else 'TO CONFIRM'} | {c['total_n'] if c['total_n'] is not None else 'TO CONFIRM'} | {c['batches']} | {c['power'] if c['power'] is not None else 'unknown'} | {c['duration_days'] if c['duration_days'] is not None else 'unknown'} | {c['duration_status']} | {c['known_cost_subtotal']} | {c['cost_known'] if c['cost_known'] is not None else 'unknown'} | {c['cost_status']} | {feasibility} | {'YES' if c['recommended'] else ''} |")
    recommended_row = next(c for c in candidates if c["recommended"])
    L += ["", f"**Recommended version:** {rec}. Basis: {recommended_row['recommendation_basis']}. This is a planning recommendation, not an authorisation to execute.", ""]
    L += ["## 12. Facts, assumptions and items to confirm", "",
          "| Item | Kind | Value | Source | Impact if wrong |", "|---|---|---|---|---|"]
    for a in assumptions:
        L.append(f"| {a['item']} | {a['kind']} | {a['value']} | {a['source']} | {a['impact']} |")

    L += ["", "## 13. Hypothesis-to-evidence ledger and measurement feedback", "",
          "Each row preserves the chain **hypothesis → variables → controls → sample → steps → decision → risks**.", "",
          "| Hypothesis | Variables (I/D/C) | Controls | Sample | Measurement/analysis steps | Decision | Risk triggers | Trace |",
          "|---|---|---|---|---|---|---|---|"]
    for row in ledger.get("rows") or []:
        vv = row["variables"]
        variables_text = f"I: {', '.join(vv['independent']) or 'TO CONFIRM'}; D: {', '.join(vv['dependent']) or 'TO CONFIRM'}; C: {', '.join(vv['confounders']) or 'none declared'}"
        controls_text = ", ".join(c["type"] for c in row["controls"]) or "TO CONFIRM"
        sample = row["sample"]
        sample_text = f"{sample['n_per_group'] or 'TO CONFIRM'}/group; total {sample['total_n'] or 'TO CONFIRM'} ({sample['status']})"
        step_text = f"measure: {', '.join(row['steps']['measurement_ids']) or 'TO CONFIRM'}; analysis: {', '.join(row['steps']['analysis_ids']) or 'TO CONFIRM'}"
        risk_text = "; ".join(f"{r['failure_mode']}: {r['trigger']}" for r in row["risks"][:3])
        L.append(f"| {row['hypothesis']['id']}: {row['hypothesis']['statement']} | {variables_text} | {controls_text} | {sample_text} | {step_text} | {row['decision_rule_id']} | {risk_text} | {row['trace_status']} |")
        decision = row["decision"]
        L += ["", f"**{row['decision_rule_id']} decision gates.** Contrast: {decision.get('primary_contrast')}. "
              f"Statistical: `{json.dumps(C.json_safe(decision.get('statistical_gate')), ensure_ascii=False)}`. "
              f"Effect: {decision.get('effect_gate')} QC: {decision.get('qc_gate')} Decision: {decision.get('decision')}", ""]
    L += ["", "### Closed-loop state", "",
          f"- State: **{feedback['state']}**; supplied rows: {feedback['record_count']}; accepted for update: {feedback['accepted_count']}; rejected: {len(feedback['rejected_record_indices'])}.",
          f"- Parameters/domains: `{json.dumps(C.json_safe(feedback['parameters']), ensure_ascii=False)}`.",
          f"- Targets: `{json.dumps(C.json_safe(feedback['targets']), ensure_ascii=False)}`.",
          f"- Constraints: `{json.dumps(C.json_safe(feedback['constraints']), ensure_ascii=False)}`.",
          f"- Next action: {feedback['next_action']}",
          "- No surrogate recommendation is claimed. Accepted measurements are evidence for a reasoned revision, not proof of a future response or automatic constraint satisfaction.", "",
          "| Record | Parameters | Targets | Accepted | Problems |", "|---:|---|---|---|---|"]
    for row in feedback.get("records") or []:
        problems = []
        for key in ("schema_errors", "missing_parameters", "missing_targets", "invalid_parameters",
                    "invalid_targets", "unit_errors", "out_of_domain_parameters"):
            if row.get(key):
                problems.append(f"{key}={row[key]}")
        if row.get("qc_failed"):
            problems.append("QC failed")
        if row.get("qc_unconfirmed"):
            problems.append("QC unconfirmed; explicit qc_pass=true required")
        L.append(f"| {row['record_index']} | `{json.dumps(C.json_safe(row['parameter_values']), ensure_ascii=False)}` | "
                 f"`{json.dumps(C.json_safe(row['target_values']), ensure_ascii=False)}` | {row['accepted_for_update']} | {'; '.join(problems) or '-'} |")

    L += ["", "## 14. Revision evidence and conclusion scope", "",
          f"- Stage: **{revision['stage']}**; input changes: **{revision['change_count']}**; evidence: **{revision['evidence_status']}**; feedback response: **{revision.get('feedback_response_status')}**.",
          f"- Reason: {revision['reason']}",
          f"- Conclusion scope ({revision['conclusion_scope_class']}): {revision['conclusion_scope_impact']}",
          f"- Operator evidence (not independently verified): `{json.dumps(C.json_safe(revision['evidence']), ensure_ascii=False)}`.", "",
          "| JSON pointer | Operation | Before | After |", "|---|---|---|---|"]
    if not revision.get("changes"):
        L.append("| - | no input change | - | - |")
    for change in revision.get("changes") or []:
        before = json.dumps(C.json_safe(change.get("before")), ensure_ascii=False, sort_keys=True)
        after = json.dumps(C.json_safe(change.get("after")), ensure_ascii=False, sort_keys=True)
        L.append(f"| `{change['path']}` | {change['operation']} | `{before}` | `{after}` |")

    L += ["", "## 15. Structured preflight and automation simulation", "",
          f"Status: **{preflight['status']}**; structural errors: **{preflight['error_count']}**; open confirmations: **{preflight['open_confirmation_count']}**.", "",
          "| Check | Result | Severity | Blocking | Message |", "|---|---|---|---|---|"]
    for check in preflight["checks"]:
        if not check["ok"]:
            L.append(f"| {check['id']} | OPEN | {check['severity']} | {'yes' if check['blocking_execution'] else 'no'} | {check['message']} |")
    automation = preflight.get("automation") or {}
    L += ["", f"Automation required: **{automation.get('required')}**; simulation status: **{automation.get('simulation_status')}**; "
          f"evidence verified: **{automation.get('simulation_evidence_verified')}**.",
          "For Opentrons, simulation is offline only: `python -B /skills/weekly-skill/scripts/opentrons_simulate.py --protocol <protocol.py> --out /app/work/opentrons_simulation.json --runlog /app/work/opentrons_runlog.txt`. A successful structural preflight or simulation is not a hardware run or safety approval.", ""]
    if exceptions_uncertainties:
        exc = exceptions_uncertainties.get("exceptions") or []
        unc = exceptions_uncertainties.get("uncertainties") or []
        mis = exceptions_uncertainties.get("missing") or []
        L += ["## 16. Exceptions, uncertainties and missing inputs", "",
              f"Separate registers: **{len(exc)} exception(s)**, **{len(unc)} uncertainty item(s)**, **{len(mis)} missing input item(s)**. "
              "Exceptions are structural/input failures; uncertainties are open judgements or confirmations; missing inputs are absent values. None is silently resolved.", "",
              "### Exceptions", ""]
        if exc:
            for item in exc:
                L.append(f"- **{item.get('id')} {item.get('kind')}** ({item.get('source')}): {item.get('message')}")
        else:
            L.append("- None recorded for this run.")
        L += ["", "### Uncertainties", ""]
        if unc:
            for item in unc:
                L.append(f"- **{item.get('id')} {item.get('kind')}** ({item.get('source')}): {item.get('statement')}")
        else:
            L.append("- None recorded for this run.")
        L += ["", "### Missing inputs", ""]
        if mis:
            for item in mis:
                L.append(f"- **{item.get('field')}** ({item.get('source')}): {item.get('reason')}")
        else:
            L.append("- None recorded for this run.")
        L.append("")
    L += ["> This is a planning document. It does not claim that approvals, vendor quotes, equipment bookings or safety sign-off exist. Execute only after the listed confirmations are closed.", ""]
    return "\n".join(L)


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #


def run(args) -> int:
    out_dir = C.ensure_dir(args.out)
    input_path = Path(args.input)
    input_dir = Path(args.input_dir) if args.input_dir else (input_path.parent if input_path.exists() else Path("/input"))
    case, err = C.load_case(args.input)
    base_case = copy.deepcopy(case)
    override_data, revision_metadata = None, {}
    if not err and args.stage == "finalize" and Path(args.work, "protocol_overrides.json").exists():
        try:
            raw_override = C.read_json(Path(args.work) / "protocol_overrides.json")
            if not isinstance(raw_override, dict):
                raise ValueError("override root must be a JSON object")
            override_data, revision_metadata = D.extract_revision_metadata(raw_override)

            def merge(dst, src):
                for k, v in src.items():
                    if isinstance(v, dict) and isinstance(dst.get(k), dict):
                        merge(dst[k], v)
                    else:
                        dst[k] = v
            merge(case, override_data)
        except Exception as exc:
            err = f"invalid protocol_overrides.json: {exc}"
            case = copy.deepcopy(base_case)
    rb = C.ResultBuilder(case, CHALLENGE_ID, out_dir, input_dir)
    if err:
        rb.data["uncertainty"].append(err)
        rb.data["exceptions"] = [{"id": "EX-01", "kind": "input_unreadable", "code": "case-readable",
                                  "source": str(args.input), "locator": "", "message": err,
                                  "blocking_execution": True, "status": "open",
                                  "remediation": "provide a readable JSON object case file"}]
        rb.data["uncertainties"] = []
        rb.data["missing"] = []
        rb.data["exceptions_uncertainties"] = {
            "schema_version": "exceptions-uncertainties/v1",
            "summary": {"exception_count": 1, "uncertainty_count": 0, "missing_count": 0, "execution_ready": False},
            "exceptions": rb.data["exceptions"], "uncertainties": [], "missing": [],
            "note": "Input could not be read; no protocol was generated.", "execution_ready": False}
        C.write_json(out_dir / "exceptions_and_uncertainties.json", rb.data["exceptions_uncertainties"])
        rb.finish("error", f"Cannot read input: {err}")
        rb.apply_contract({})
        rb.write()
        return 2
    task = C.load_task(args.task)
    rb.add_source(args.input)
    if args.task and Path(args.task).exists():
        rb.add_source(args.task)
    if override_data is not None:
        rb.add_source(Path(args.work) / "protocol_overrides.json", note="reasoned finalize override; _revision metadata is preserved in revision_log.json")

    obj = str(get(case, "objective", "goal", "research_goal", "aim", default="") or "")
    if not obj:
        obj = C.text_blob(task)[:800] if task else ""
    if not obj.strip():
        rb.data["uncertainty"].append("No objective was supplied in case.json or task.md.")
        rb.data["exceptions"] = []
        rb.data["uncertainties"] = [{"id": "U-01", "kind": "missing_objective", "item": "objective",
                                     "statement": "No objective was supplied in case.json or task.md.",
                                     "source": str(args.input), "impact": "no protocol can be generated",
                                     "blocking_execution": True, "status": "open"}]
        rb.data["missing"] = [{"id": "M-01", "item": "objective", "field": "objective",
                               "source": "input:case.json", "reason": "no research objective supplied",
                               "status": "missing",
                               "resolution": "supply a research objective or task.md"}]
        rb.data["exceptions_uncertainties"] = {
            "schema_version": "exceptions-uncertainties/v1",
            "summary": {"exception_count": 0, "uncertainty_count": 1, "missing_count": 1, "execution_ready": False},
            "exceptions": [], "uncertainties": rb.data["uncertainties"], "missing": rb.data["missing"],
            "note": "No objective; no protocol was generated.", "execution_ready": False}
        C.write_json(out_dir / "exceptions_and_uncertainties.json", rb.data["exceptions_uncertainties"])
        rb.finish("empty", "No research objective to turn into a protocol.")
        rb.apply_contract({})
        rb.write()
        return 0

    hyp = []
    for h in as_list(get(case, "hypotheses", "hypothesis", default=[])):
        hyp.append(h if isinstance(h, str) else json.dumps(h, ensure_ascii=False))
    if not hyp:
        hyp = ["TO CONFIRM: the objective must be restated as a directional, measurable hypothesis with a comparator and a decision threshold."]
        rb.data["uncertainty"].append("No hypothesis was supplied; the protocol keeps it as a confirmation item rather than inventing one.")

    variables, var_assumptions = build_variables(case)
    ss = sample_size(case)
    total_n = ss.get("total_n")
    controls = build_controls(case, total_n)
    materials, mat_issues = build_materials(case)
    equipment = build_equipment(case)
    steps, templated = build_steps(case, variables, materials, equipment, total_n, resolve_workday_hours(case))
    timeline = timeline_summary(steps, resolve_workday_hours(case))
    risks = build_risks(case)
    safety = build_safety(case)
    dm = build_data_management(case)
    budget = budget_info(case)["amount"]
    candidates = build_candidates(case, ss, timeline, materials, equipment, budget)
    rec = next((c["version"] for c in candidates if c["recommended"]), "V2")

    decision_rules = D.build_decision_rules(case, hyp, variables, ss)
    ledger = D.build_design_ledger(case, hyp, variables, controls, ss, steps, risks, decision_rules)
    feedback = D.build_feedback_loop(case, variables, decision_rules)
    after_summary = {
        "arms": [str(a) for a in as_list(get(case, "arms", "groups", default=[]))],
        "parameter_domains": {v["name"]: v.get("levels") or v.get("range") or "TO CONFIRM"
                              for v in variables if v.get("role") == "independent"},
        "responses": [v["name"] for v in variables if v.get("role") == "dependent"],
        "n_per_group": ss.get("n_per_group"), "total_n": ss.get("total_n"),
        "duration_days": timeline.get("duration_days"), "budget": budget, "recommended": rec,
        "candidate_cost_status": {c["version"]: c.get("cost_status") for c in candidates},
    }
    before_summary = plan_summary(base_case) if args.stage == "finalize" and override_data is not None else {}
    revision = D.build_revision(args.stage, base_case, case, override_data, revision_metadata,
                                before_summary, after_summary, feedback)
    simulation_path = Path(args.work) / "opentrons_simulation.json"
    simulation = None
    simulation_error = None
    if simulation_path.exists():
        try:
            simulation = C.read_json(simulation_path)
        except Exception as exc:
            simulation_error = f"Unreadable Opentrons simulation record: {exc}"
            simulation = {"status": "failed", "error": simulation_error,
                          "protocol_path": None, "runlog_path": None}
        rb.add_source(simulation_path, note="offline simulation record; never hardware execution")
        if isinstance(simulation, dict) and simulation.get("protocol_path") and Path(simulation["protocol_path"]).is_file():
            rb.add_source(simulation["protocol_path"], note="simulated Opentrons protocol")
        if isinstance(simulation, dict) and simulation.get("runlog_path") and Path(simulation["runlog_path"]).is_file():
            rb.add_source(simulation["runlog_path"], note="offline Opentrons runlog")
    preflight = D.build_preflight(case, hyp, variables, controls, ss, steps, timeline, risks, safety,
                                  candidates, decision_rules, feedback, revision, simulation, templated)
    candidate_provenance = D.build_candidate_provenance(case, candidates, ss, budget)
    risks_and_alternatives = D.build_risks_and_alternatives(risks, candidates, rec)

    assumptions = []
    assumptions.append({"item": "research objective", "kind": "fact", "value": obj[:200],
                        "source": source_ref(input_path, "objective"), "impact": "primary driver"})
    for h in hyp:
        assumptions.append({"item": "hypothesis", "kind": "fact" if not h.startswith("TO CONFIRM") else "to_confirm",
                            "value": h, "source": source_ref(input_path, "hypotheses"), "impact": "defines the contrast"})
    assumptions += var_assumptions
    assumptions.append({"item": "sample size", "kind": ("assumption" if ss.get("status") in {"computed", "assumption_grid"} else
                                                         "fact" if ss.get("status") == "input" else "to_confirm"),
                        "value": json.dumps({k: ss.get(k) for k in ("method", "n_per_group", "total_n")}),
                        "source": "computed from input:case.json#sample_size", "impact": "power and resource plan"})
    for issue in mat_issues:
        assumptions.append({"item": f"{issue['item']} {issue['field']}", "kind": "to_confirm",
                            "value": "missing", "source": "input:materials", "impact": issue["note"]})
    if templated:
        assumptions.append({"item": "procedure", "kind": "assumption", "value": "generic phase template",
                            "source": "generated", "impact": "step actions, durations and parameters must be replaced with the lab's SOP"})
    if not safety["hazards"]:
        assumptions.append({"item": "hazard inventory", "kind": "to_confirm", "value": "none supplied",
                            "source": "input:hazards", "impact": "safety review cannot be completed"})
    if budget is None:
        assumptions.append({"item": "budget", "kind": "to_confirm", "value": "not supplied",
                            "source": "input:budget", "impact": "cannot decide affordability"})
    assumptions.append({"item": "execution status", "kind": "assumption",
                        "value": "planning only; approvals/bookings/quotes are not claimed",
                        "source": "Skill policy", "impact": "do not execute before confirmation"})

    protocol = {"objective": obj, "hypotheses": hyp, "variables": variables, "controls": controls,
                "sample_size": ss, "materials": materials, "equipment": equipment,
                "steps": steps, "timeline": timeline, "risks": risks, "safety": safety,
                "data_management": dm, "parameters": [v for v in variables if v["role"] == "independent"],
                "assumptions": assumptions, "candidates": candidates, "recommended": rec,
                "decision_rules": decision_rules, "design_ledger": ledger,
                "feedback_loop": feedback, "revision": revision, "preflight": preflight,
                "candidate_provenance": candidate_provenance,
                "risks_and_alternatives": risks_and_alternatives,
                "execution_ready": False,
                "blocking_confirmations": [a["item"] for a in assumptions if a["kind"] == "to_confirm"] +
                                          [c["id"] for c in preflight["checks"] if c["blocking_execution"]]}

    C.write_json(out_dir / "protocol.json", protocol)
    C.write_json(out_dir / "effective_case.json", case)
    C.write_json(out_dir / "sample_size.json", ss)
    C.write_json(out_dir / "timeline.json", {"steps": steps, **timeline})
    C.write_json(out_dir / "stopping_rules.json", {"rules": [{"trigger": r["detection"], "action": r["stop_rule"],
                                                               "failure_mode": r["failure_mode"]} for r in risks],
                                                   "human_escalation": "any safety event, approval lapse, or out-of-range parameter"})
    C.write_json(out_dir / "risks_and_alternatives.json", risks_and_alternatives)
    C.write_csv(out_dir / "variables.csv", variables)
    C.write_csv(out_dir / "controls.csv", controls)
    C.write_csv(out_dir / "materials.csv", materials)
    C.write_csv(out_dir / "equipment.csv", equipment)
    C.write_csv(out_dir / "steps.csv", steps)
    C.write_csv(out_dir / "risks.csv", risks)
    C.write_csv(out_dir / "alternatives.csv", risks_and_alternatives["alternatives"],
                columns=["id", "failure_mode", "detection_trigger", "stop_rule", "alternative_path",
                         "fallback_version", "status", "source"])
    C.write_csv(out_dir / "candidate_provenance.csv", candidate_provenance,
                columns=["version", "parameter", "value", "unit", "basis", "source", "status", "recheck"])
    C.write_csv(out_dir / "assumptions.csv", assumptions)
    C.write_csv(out_dir / "candidates.csv", candidates)
    C.write_json(out_dir / "safety.json", safety)
    C.write_json(out_dir / "design_ledger.json", ledger)
    C.write_json(out_dir / "feedback_loop.json", feedback)
    C.write_json(out_dir / "revision_log.json", revision)
    C.write_json(out_dir / "preflight.json", preflight)
    C.write_text(out_dir / "revision.md", D.revision_markdown(revision))
    C.write_text(out_dir / "preflight.md", D.preflight_markdown(preflight))
    C.write_text(out_dir / "data_management.md", "\n".join(f"- **{k}**: {v}" for k, v in dm.items() if k != "metadata") + "\n")
    C.write_text(out_dir / "protocol.md", protocol_markdown(case, obj, hyp, variables, controls, ss, materials,
                                                            equipment, steps, timeline, risks, safety, dm,
                                                            assumptions, candidates, rec, ledger, feedback,
                                                            revision, preflight))

    counts = {"variables": len(variables), "controls": len(controls), "steps": len(steps),
              "materials": len(materials), "equipment": len(equipment), "risks": len(risks),
              "candidates": len(candidates), "to_confirm": sum(1 for a in assumptions if a["kind"] == "to_confirm"),
              "hazards_without_sds": len(safety["sds_missing"]), "timeline_days": timeline.get("duration_days"),
              "ledger_rows": len(ledger.get("rows") or []), "accepted_measurements": feedback.get("accepted_count"),
              "rejected_measurements": len(feedback.get("rejected_record_indices") or []),
              "preflight_errors": preflight.get("error_count"),
              "preflight_open_confirmations": preflight.get("open_confirmation_count"),
              "revision_changes": revision.get("change_count")}
    rb.data["counts"] = counts
    rb.data["protocol"] = protocol
    rb.data["sample_size"] = ss
    rb.data["timeline"] = timeline
    rb.data["variables"] = variables
    rb.data["controls"] = controls
    rb.data["materials"] = materials
    rb.data["equipment"] = equipment
    rb.data["risks"] = risks
    rb.data["safety"] = safety
    rb.data["candidates"] = candidates
    rb.data["recommended"] = rec
    rb.data["assumptions"] = assumptions
    rb.data["decision_rules"] = decision_rules
    rb.data["design_ledger"] = ledger
    rb.data["feedback_loop"] = feedback
    rb.data["revision"] = revision
    rb.data["preflight"] = preflight
    rb.data["candidate_provenance"] = candidate_provenance
    rb.data["risks_and_alternatives"] = risks_and_alternatives
    rb.data["exceptions"] = []
    rb.data["uncertainties"] = []
    rb.data["missing"] = []
    rb.apply_contract({"protocol": "protocol", "sample_size": "sample_size", "timeline": "timeline",
                       "candidates": "candidates", "counts": "counts", "design_ledger": "design_ledger",
                       "feedback_loop": "feedback_loop", "preflight": "preflight", "revision": "revision",
                       "recommended_version": "recommended", "decision_rules": "decision_rules",
                       "candidate_provenance": "candidate_provenance",
                       "risks_and_alternatives": "risks_and_alternatives",
                       "exceptions": "exceptions", "uncertainties": "uncertainties", "missing": "missing"})
    rb.data["change_records"].extend({
        "at": C.utc_now(), "action": "protocol input revised", "path": change["path"],
        "operation": change["operation"], "before": change["before"], "after": change["after"],
        "reason": revision["reason"], "evidence": revision["evidence"],
        "conclusion_scope_impact": revision["conclusion_scope_impact"],
    } for change in revision.get("changes") or [])
    rb.add_evidence("Sample size is computed from the stated effect size and SD, not copied from a template.",
                    "sample_size.json", ss.get("formula") or "fixed/unknown")
    rb.add_evidence("Every material catalogue number shown comes from the input; missing numbers are null.",
                    "materials.csv", f"{sum(1 for m in materials if not m['catalog'])} missing catalogue numbers")
    rb.add_evidence("Timeline is the longest path through the dependency graph.", "timeline.json",
                    f"{timeline.get('duration_days')} working days")
    rb.add_evidence("Three versioned plans are compared on n, power, duration and known cost.",
                    "candidates.csv", f"recommended {rec}")
    rb.add_evidence("Hypotheses are linked to variables, controls, sample, steps, decision rules and risks.",
                    "design_ledger.json", f"{len(ledger.get('rows') or [])} ledger row(s)")
    rb.add_evidence("Measurement rows are accepted only after completeness, unit, parameter-domain and QC checks.",
                    "feedback_loop.json", f"accepted={feedback['accepted_count']}; rejected={len(feedback['rejected_record_indices'])}")
    rb.add_evidence("Revision changes retain reason, evidence, JSON-pointer diffs and conclusion-scope impact.",
                    "revision_log.json", f"stage={revision['stage']}; changes={revision['change_count']}", revision["reason"])
    rb.add_evidence("Structured preflight reports structural errors separately from open execution confirmations.",
                    "preflight.json", preflight["status"])

    if templated:
        rb.data["uncertainty"].append("No procedure steps were supplied; the step list is a generic phase template and must be replaced with the lab SOP before execution.")
    if ss.get("status") == "assumption_grid":
        rb.data["uncertainty"].append("No effect size/SD was supplied; sample size is a sensitivity grid, not a single answer.")
    if mat_issues:
        rb.data["uncertainty"].append(f"{len(mat_issues)} material field(s) are missing (catalogue/price); missing values were left blank, not invented.")
    if budget is None:
        rb.data["uncertainty"].append("No budget was supplied; affordability is unknown.")
    if not safety["hazards"]:
        rb.data["uncertainty"].append("No hazard/SDS inventory was supplied; safety review is incomplete.")
    if safety["human_material_involved"] or safety["animal_involved"] or safety.get("ethics_required"):
        rb.data["uncertainty"].append("The case involves declared human/animal or other ethics scope; current approval is a blocking confirmation and is not assumed.")
    if timeline.get("duration_days") is None:
        rb.data["uncertainty"].append("Step durations were not supplied; the timeline is not schedulable.")
    if not timeline.get("critical_path"):
        rb.data["uncertainty"].append("No critical path could be derived.")
    if feedback.get("rejected_record_indices"):
        rb.data["uncertainty"].append(f"Rejected measurement row(s) {feedback['rejected_record_indices']}; they were not used as revision evidence.")
    if not revision.get("evidence_complete"):
        rb.data["uncertainty"].append("A finalize revision changed inputs without complete reason/evidence/conclusion-scope metadata.")
    if not revision.get("feedback_response_complete"):
        rb.data["uncertainty"].append("The revision does not completely respond to accepted measurement evidence or explicit review requests.")
    if simulation_error:
        rb.data["uncertainty"].append(simulation_error)
    if not preflight.get("ok"):
        rb.data["uncertainty"].append(f"Structured preflight failed: {preflight['open_execution_blockers']}.")

    status = "ok"
    if (templated or ss.get("status") in {"assumption_grid", "input_error"} or not materials or not safety["hazards"]
            or budget is None or not preflight.get("ok") or not revision.get("evidence_complete") or
            not revision.get("feedback_response_complete")):
        status = "partial"
    rb.finish(status, f"Protocol with {len(variables)} variables, {len(controls)} controls, {len(steps)} steps, "
                      f"n={ss.get('n_per_group') or 'TBD'}/group, {len(candidates)} versions; "
                      f"{counts['to_confirm']} confirmation item(s); recommended {rec}.")
    if not rb.data["contract_compliance"]["ok"]:
        rb.data["uncertainty"].append(f"Output contract is not fully delivered: {rb.data['contract_compliance']}")
        rb.data["status"] = "partial"
    internal_errors = [c["message"] for c in preflight["checks"] if not c["ok"] and c["severity"] == "error"]
    internal_errors += [f"contract: {x}" for x in rb.data["contract_compliance"]["type_errors"]]
    internal_errors += [f"unmapped contract field: {x}" for x in rb.data["contract_compliance"]["unmapped"]]
    rb.data["validation"] = {"ok": not internal_errors, "errors": internal_errors,
                             "scope": "generation-time structural preflight; run validate.py for independent artifact checks"}
    exceptions_uncertainties = D.build_exceptions_and_uncertainties(
        case, hyp, assumptions, mat_issues, ss, timeline, safety, candidates, feedback, revision,
        preflight, simulation_error, rb.data["contract_compliance"], templated, budget)
    rb.data["exceptions"] = exceptions_uncertainties["exceptions"]
    rb.data["uncertainties"] = exceptions_uncertainties["uncertainties"]
    rb.data["missing"] = exceptions_uncertainties["missing"]
    rb.data["exceptions_uncertainties"] = exceptions_uncertainties
    counts.update({"exceptions": len(exceptions_uncertainties["exceptions"]),
                   "uncertainties": len(exceptions_uncertainties["uncertainties"]),
                   "missing_inputs": len(exceptions_uncertainties["missing"])})
    protocol["exceptions_uncertainties"] = exceptions_uncertainties
    C.write_json(out_dir / "protocol.json", protocol)
    C.write_json(out_dir / "exceptions_and_uncertainties.json", exceptions_uncertainties)
    C.write_csv(out_dir / "exceptions.csv", exceptions_uncertainties["exceptions"],
                columns=["id", "kind", "code", "source", "locator", "message",
                         "blocking_execution", "status", "remediation"])
    C.write_csv(out_dir / "uncertainties.csv", exceptions_uncertainties["uncertainties"],
                columns=["id", "kind", "item", "statement", "source", "impact",
                         "blocking_execution", "status"])
    C.write_csv(out_dir / "missing_inputs.csv", exceptions_uncertainties["missing"],
                columns=["id", "item", "field", "source", "reason", "status", "resolution"])
    C.write_text(out_dir / "protocol.md", protocol_markdown(
        case, obj, hyp, variables, controls, ss, materials, equipment, steps, timeline, risks, safety, dm,
        assumptions, candidates, rec, ledger, feedback, revision, preflight,
        risks_and_alternatives=risks_and_alternatives,
        exceptions_uncertainties=exceptions_uncertainties))
    plan_dir = C.ensure_dir(out_dir / "candidate_plans")
    for c in candidates:
        C.write_text(plan_dir / f"{c['version']}_{c['label']}.md",
                     D.candidate_plan_markdown(c, candidate_provenance, risks_and_alternatives,
                                               exceptions_uncertainties))
    for p, kind in [(out_dir / "protocol.md", "protocol"), (out_dir / "protocol.json", "protocol"),
                    (out_dir / "effective_case.json", "effective_input"),
                    (out_dir / "sample_size.json", "sample_size"),
                    (out_dir / "variables.csv", "table"), (out_dir / "controls.csv", "table"),
                    (out_dir / "materials.csv", "table"), (out_dir / "equipment.csv", "table"),
                    (out_dir / "steps.csv", "table"), (out_dir / "timeline.json", "timeline"),
                    (out_dir / "risks.csv", "table"), (out_dir / "stopping_rules.json", "rules"),
                    (out_dir / "risks_and_alternatives.json", "risks_alternatives"),
                    (out_dir / "alternatives.csv", "table"),
                    (out_dir / "candidate_provenance.csv", "table"),
                    (out_dir / "exceptions_and_uncertainties.json", "exceptions_uncertainties"),
                    (out_dir / "exceptions.csv", "table"), (out_dir / "uncertainties.csv", "table"),
                    (out_dir / "missing_inputs.csv", "table"),
                    (out_dir / "safety.json", "safety"), (out_dir / "assumptions.csv", "table"),
                    (out_dir / "candidates.csv", "table"), (out_dir / "design_ledger.json", "traceability"),
                    (out_dir / "feedback_loop.json", "measurement_feedback"),
                    (out_dir / "revision_log.json", "revision"), (out_dir / "revision.md", "revision"),
                    (out_dir / "preflight.json", "preflight"), (out_dir / "preflight.md", "preflight"),
                    (out_dir / "data_management.md", "plan")]:
        if p.exists():
            rb.add_artifact(p, kind)
    for p in sorted(plan_dir.glob("V*.md")):
        rb.add_artifact(p, "candidate_plan")
    rb.write()
    return 0


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Experiment protocol generation and refinement")
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--input-dir", default=None)
    ap.add_argument("--stage", default="prepare", choices=["prepare", "finalize"])
    return ap.parse_args(argv)


if __name__ == "__main__":
    sys.exit(run(parse_args()))
