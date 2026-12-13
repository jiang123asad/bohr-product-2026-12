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


def z_alpha(alpha, tails=2):
    return ND.inv_cdf(1 - alpha / tails)


def z_beta(power):
    return ND.inv_cdf(power)


def n_two_group(delta, sd, alpha=0.05, power=0.8, tails=2, n_pop=None):
    if not delta or not sd or delta <= 0 or sd <= 0:
        return None
    n = 2 * ((z_alpha(alpha, tails) + z_beta(power)) ** 2) * (sd ** 2) / (delta ** 2)
    n = math.ceil(n)
    if n_pop:
        n = math.ceil(n / (1 + (n - 1) / n_pop))
    return max(2, n)


def power_two_group(n, delta, sd, alpha=0.05, tails=2):
    if not n or not delta or not sd:
        return None
    z = math.sqrt(n / 2) * delta / sd
    za = z_alpha(alpha, tails)
    return ND.cdf(z - za) + ND.cdf(-z - za)


def n_proportion(p1, p2, alpha=0.05, power=0.8, tails=2):
    if p1 is None or p2 is None or p1 == p2:
        return None
    pbar = (p1 + p2) / 2
    za, zb = z_alpha(alpha, tails), z_beta(power)
    n = ((za * math.sqrt(2 * pbar * (1 - pbar)) + zb * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2) / ((p1 - p2) ** 2)
    return max(2, math.ceil(n))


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
            "levels": "",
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
    has_control = any(re.search(r"control|vehicle|placebo|sham|untreated|wild.?type", a, re.I) for a in arms) or \
        re.search(r"control group|vehicle control|placebo", text)
    if has_control:
        controls.append({"type": "negative/vehicle", "purpose": "estimates the response without the intervention",
                         "excludes": "time, handling and vehicle effects", "n": total_n // max(1, len(arms)) if total_n and arms else None,
                         "source": "input:arms"})
    else:
        controls.append({"type": "negative/vehicle", "purpose": "REQUIRED: isolates the intervention from vehicle/handling effects",
                         "excludes": "vehicle, handling, time", "n": None, "source": "to_confirm"})
    if get(case, "positive_control", "reference_control", default=None):
        controls.append({"type": "positive", "purpose": "checks that the assay can detect a known effect",
                         "excludes": "assay insensitivity / null result ambiguity",
                         "n": total_n // max(1, len(arms)) if total_n and arms else None,
                         "source": "input:positive_control"})
    else:
        controls.append({"type": "positive", "purpose": "RECOMMENDED: confirms assay sensitivity with a reference standard",
                         "excludes": "assay failure masked as a negative result", "n": None, "source": "to_confirm"})
    design = str(get(case, "design", "design_type", default="") or "")
    if re.search(r"block|random", design, re.I) or re.search(r"randomi[sz]", text):
        controls.append({"type": "design", "purpose": "randomisation and blocking reduce allocation and batch bias",
                         "excludes": "selection bias, batch/time confounding", "n": None, "source": "input:design"})
    else:
        controls.append({"type": "design", "purpose": "REQUIRED: randomise allocation and block by batch/day",
                         "excludes": "selection bias, batch/time confounding", "n": None, "source": "to_confirm"})
    if re.search(r"blind", text):
        controls.append({"type": "design", "purpose": "blinding of allocation/measurement",
                         "excludes": "measurement and reporting bias", "n": None, "source": "input:text"})
    return controls


# --------------------------------------------------------------------------- #
# sample size
# --------------------------------------------------------------------------- #


def sample_size(case: dict) -> dict:
    ss = get(case, "sample_size", "power", default={}) or {}
    if not isinstance(ss, dict):
        ss = {}
    alpha = num(ss.get("alpha"), 0.05)
    power = num(ss.get("power"), 0.8)
    tails = int(num(ss.get("tails"), 2))
    n_pop = num(ss.get("population_size") or ss.get("N"))
    delta = num(ss.get("effect_size") or ss.get("delta") or ss.get("difference"))
    sd = num(ss.get("sd") or ss.get("sigma") or ss.get("standard_deviation"))
    cv = num(ss.get("cv") or ss.get("coefficient_of_variation"))
    rel = num(ss.get("relative_effect") or ss.get("percent_change"))
    p1, p2 = num(ss.get("p1")), num(ss.get("p2"))
    n_fixed = num(ss.get("n_per_group") or ss.get("n") or get(case, "n_per_group"))

    out = {"method": None, "alpha": alpha, "power": power, "tails": tails,
           "n_per_group": None, "total_n": None, "formula": None, "inputs": {},
           "assumptions": [], "sensitivity": [], "status": "to_confirm"}
    if n_fixed:
        out.update({"method": "fixed_by_input", "n_per_group": int(n_fixed),
                    "total_n": int(n_fixed) * max(1, len(as_list(get(case, "arms", default=[])))) or int(n_fixed),
                    "formula": "n fixed by the input, not estimated", "status": "input"})
        out["assumptions"].append("n was supplied by the case; no power calculation was substituted.")
        return out
    arms = max(1, len(as_list(get(case, "arms", "groups", default=[]))) or 2)
    if p1 is not None and p2 is not None:
        n = n_proportion(p1, p2, alpha, power, tails)
        out.update({"method": "two_proportion", "n_per_group": n, "total_n": (n * arms if n else None),
                    "formula": "n = [z(1-a/2)*sqrt(2*pbar*(1-pbar)) + z(power)*sqrt(p1(1-p1)+p2(1-p2))]^2 / (p1-p2)^2",
                    "inputs": {"p1": p1, "p2": p2}})
    elif delta and sd:
        n = n_two_group(delta, sd, alpha, power, tails, n_pop)
        out.update({"method": "two_group_mean", "n_per_group": n, "total_n": (n * arms if n else None),
                    "formula": "n/group = 2*(z(1-a/2)+z(power))^2*sd^2/delta^2" +
                               ("; finite-population corrected" if n_pop else ""),
                    "inputs": {"delta": delta, "sd": sd, "population_size": n_pop}})
    elif cv and rel:
        # scale-free: delta/sd = relative_effect / cv
        ratio = (rel / 100.0) / cv if rel > 1 else rel / cv
        n = n_two_group(ratio, 1.0, alpha, power, tails, n_pop)
        out.update({"method": "two_group_standardised", "n_per_group": n, "total_n": (n * arms if n else None),
                    "formula": "n/group = 2*(z(1-a/2)+z(power))^2 / (relative_effect/CV)^2",
                    "inputs": {"cv": cv, "relative_effect": rel, "standardised_delta": ratio}})
        out["assumptions"].append("CV and relative effect were supplied; the absolute mean is not needed.")
    else:
        for cv_ in (0.1, 0.2, 0.3):
            for rel_ in (0.2, 0.3, 0.5):
                n = n_two_group((rel_ * 100) / 100.0 / cv_, 1.0, alpha, power, tails)
                out["sensitivity"].append({"cv": cv_, "relative_effect": rel_, "n_per_group": n,
                                           "total_n": n * arms if n else None})
        out["method"] = "sensitivity_grid"
        out["formula"] = "n/group = 2*(z(1-a/2)+z(power))^2 / (relative_effect/CV)^2"
        out["status"] = "assumption_grid"
        out["assumptions"].append("No effect size, SD or CV was supplied. The grid is a planning aid, not a single answer; choose an anchor with the domain expert.")
        return out
    if out["n_per_group"] and out["method"] != "fixed_by_input":
        out["status"] = "computed"
        if out["method"] == "two_group_mean":
            out["achieved_power"] = round(power_two_group(out["n_per_group"], delta, sd, alpha, tails) or 0, 3)
        elif out["method"] == "two_group_standardised":
            out["achieved_power"] = round(power_two_group(out["n_per_group"], ratio, 1.0, alpha, tails) or 0, 3)
    return out


# --------------------------------------------------------------------------- #
# materials, cost, timeline
# --------------------------------------------------------------------------- #


def build_materials(case: dict) -> tuple[list[dict], list[dict]]:
    rows, issues = [], []
    for m in as_list(get(case, "materials", "reagents", "consumables", default=[])):
        if not isinstance(m, dict):
            m = {"name": str(m)}
        qty = num(m.get("qty") or m.get("quantity"))
        per_sample = num(m.get("qty_per_sample") or m.get("per_sample"))
        price = num(m.get("unit_price") or m.get("price"))
        cat = m.get("catalog") or m.get("catalog_number") or m.get("cat_no")
        rows.append({
            "item": m.get("name") or m.get("item") or "unnamed",
            "spec": m.get("spec") or m.get("grade") or "",
            "supplier": m.get("supplier") or m.get("vendor") or "",
            "catalog": cat if cat else None,
            "qty": qty, "qty_per_sample": per_sample, "unit": m.get("unit") or "",
            "unit_price": price, "currency": m.get("currency") or get(case, "currency", default="") or "",
            "lead_time_days": num(m.get("lead_time_days")),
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
        rows.append({"item": e.get("name") or "unnamed", "model": e.get("model") or "",
                     "spec": e.get("spec") or e.get("range") or "", "qty": num(e.get("qty"), 1),
                     "day_rate": num(e.get("day_rate") or e.get("rate")),
                     "days": num(e.get("days") or e.get("booking_days")),
                     "lead_time_days": num(e.get("lead_time_days")),
                     "source": "input:equipment"})
    return rows


def build_steps(case: dict, variables: list[dict], materials: list[dict], equipment: list[dict]) -> tuple[list[dict], bool]:
    raw = as_list(get(case, "steps", "procedure", "workflow", default=[]))
    steps, templated = [], False
    if raw:
        for i, s in enumerate(raw, start=1):
            if not isinstance(s, dict):
                s = {"action": str(s)}
            duration_raw = s.get("duration_min") if s.get("duration_min") is not None else s.get("duration")
            depends_raw = s.get("depends_on") if s.get("depends_on") is not None else ([f"S{i-1:02d}"] if i > 1 else [])
            steps.append({"id": str(s.get("id") or f"S{i:02d}"), "phase": s.get("phase") or "execution",
                          "action": s.get("action") or s.get("step") or "unnamed step",
                          "equipment": s.get("equipment") or "", "materials": s.get("materials") or "",
                          "parameters": s.get("parameters") if s.get("parameters") is not None else (s.get("parameter_values") or ""),
                          "duration_min": num(duration_raw),
                          "wait_days": num(s.get("wait_days"), 0) or 0,
                          "depends_on": D.id_list(depends_raw),
                          "per_sample": bool(s.get("per_sample")), "output": s.get("output") or "",
                          "qc": s.get("qc") or "",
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
    # Topological timing preserves dependency errors for preflight instead of
    # silently dropping unknown edges or claiming that a cyclic DAG is valid.
    for s in steps:
        s.setdefault("acceptance", "")
        s.setdefault("automation", "")
    graph = D.analyze_step_graph(steps)
    by_id = {s["id"]: s for s in steps}
    order = graph["order"] if graph["acyclic"] else list(by_id)
    finish = {}
    if graph["acyclic"]:
        for n in order:
            s = by_id[n]
            start = max([finish.get(d, 0) for d in s.get("depends_on") or [] if d in by_id], default=0)
            dur_h = ((s.get("duration_min") or 0) / 60.0) / 8.0
            s["start_day"] = round(start, 2)
            s["finish_day"] = round(start + dur_h + (s.get("wait_days") or 0), 2)
            finish[n] = s["finish_day"]
        crit, cur = [], max(finish, key=finish.get) if finish else None
        while cur:
            crit.append(cur)
            preds = [p for p in (by_id[cur].get("depends_on") or []) if p in by_id]
            cur = max(preds, key=lambda x: finish.get(x, 0)) if preds else None
    else:
        crit = []
        for s in steps:
            s["start_day"], s["finish_day"] = None, None
    for s in steps:
        s["critical"] = s["id"] in crit
    return steps, templated


def timeline_summary(steps: list[dict]) -> dict:
    graph = D.analyze_step_graph(steps)
    if not steps or not graph["acyclic"]:
        return {"duration_days": None, "critical_path": [], "acyclic": graph["acyclic"],
                "cycles": graph["cycles"], "duplicate_ids": graph["duplicate_ids"],
                "missing_dependencies": graph["missing_dependencies"],
                "schedulable": False}
    finish = max((s.get("finish_day") or 0) for s in steps)
    schedulable = graph["valid"] and all(s.get("duration_min") is not None for s in steps)
    return {"duration_days": round(finish, 2), "critical_path": [s["id"] for s in steps if s.get("critical")],
            "acyclic": True, "cycles": [], "duplicate_ids": graph["duplicate_ids"],
            "missing_dependencies": graph["missing_dependencies"], "schedulable": schedulable,
            "timing_note": "Known durations give a planning lower bound when any duration is missing; missing durations are not treated as measured zeroes."}


# --------------------------------------------------------------------------- #
# risks, stopping, safety, data management
# --------------------------------------------------------------------------- #


def build_risks(case: dict) -> list[dict]:
    rows = []
    for r in as_list(get(case, "risks", "hazards", default=[])):
        if isinstance(r, dict):
            rows.append({"failure_mode": r.get("name") or r.get("failure_mode") or "unnamed",
                         "likelihood": r.get("likelihood") or "to_confirm",
                         "impact": r.get("impact") or "to_confirm",
                         "detection": r.get("detection") or "to_confirm",
                         "mitigation": r.get("mitigation") or "to_confirm",
                         "stop_rule": r.get("stop_rule") or "to_confirm", "source": "input"})
    defaults = [
        ("contamination / batch failure", "medium", "high", "blank and positive control out of range",
         "single-use consumables; include blank per batch", "stop batch if blank exceeds validated limit"),
        ("insufficient sample / attrition", "medium", "high", "enrolment below plan at midpoint",
         "track recruitment weekly; pre-specify replacement", "pause if available n < planned n per group"),
        ("instrument failure or drift", "low", "high", "calibration check fails; QC chart shift",
         "book backup instrument; calibrate before each run", "stop and re-calibrate; do not report affected run"),
        ("no detectable signal", "medium", "high", "all arms indistinguishable; CI excludes target effect",
         "positive control; assay sensitivity check", "do not escalate dose outside the approved range; review design"),
        ("unblinding / allocation error", "low", "medium", "allocation log mismatch",
         "sealed randomisation list; second-person check", "stop and re-randomise affected samples"),
    ]
    existing = {r["failure_mode"].lower() for r in rows}
    for d in defaults:
        if d[0].lower() not in existing:
            rows.append({"failure_mode": d[0], "likelihood": d[1], "impact": d[2], "detection": d[3],
                         "mitigation": d[4], "stop_rule": d[5], "source": "default_template"})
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
    human = bool(re.search(r"\b(?:human|patient|participant|blood|serum|plasma|tissue)\b", C.text_blob(case), re.I))
    # Word boundaries avoid classifying "concentration" or "preparation" as rat research.
    animal = bool(re.search(r"\b(?:mouse|mice|rat|rats|rabbit|rabbits|animal|animals|zebrafish)\b|\bin\s+vivo\b",
                            C.text_blob(case), re.I))
    approval_status = ethics.get("approval_status") or "TO CONFIRM"
    approval_id = ethics.get("approval_id") or None
    consent = ethics.get("consent") or ("TO CONFIRM" if human else "not applicable / confirm")
    approval_open = (human or animal) and (
        str(approval_status).lower() not in {"approved", "current", "valid"} or not approval_id or
        (human and str(consent).upper() == "TO CONFIRM")
    )
    sds_missing = [r["hazard"] for r in rows if not r["sds"]]
    confirmations = (["current ethics approval and consent form"] if approval_open else [])
    if not rows:
        confirmations.append("hazard inventory")
    elif sds_missing:
        confirmations.append("SDS for: " + ", ".join(sds_missing))
    return {"hazards": rows, "hazard_count": len(rows),
            "sds_missing": sds_missing,
            "human_material_involved": human, "animal_involved": animal,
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


def build_candidates(case: dict, ss: dict, timeline: dict, materials: list[dict],
                     equipment: list[dict], budget: float | None) -> list[dict]:
    arms = max(1, len(as_list(get(case, "arms", "groups", default=[]))) or 2)
    base_n = ss.get("n_per_group")
    base_total = ss.get("total_n") or ((base_n or 0) * arms)
    per_sample_cost, unknown_cost_items = 0.0, []
    for m in materials:
        if m.get("qty_per_sample") is not None and m.get("unit_price") is not None:
            per_sample_cost += m["qty_per_sample"] * m["unit_price"]
        elif m.get("unit_price") is None:
            unknown_cost_items.append(m["item"])
    fixed = 0.0
    for m in materials:
        if m.get("qty") is not None and m.get("unit_price") is not None and m.get("qty_per_sample") is None:
            fixed += m["qty"] * m["unit_price"]
    equip_cost = sum((e.get("day_rate") or 0) * (e.get("days") or 0) for e in equipment)
    base_days = timeline.get("duration_days") or 0

    variants = [
        ("V1", "screening", base_n or 8, 1, "control + highest level only", 0.8),
        ("V2", "confirmatory", base_n or 12, 2, "all planned levels", 1.0),
        ("V3", "high-information", math.ceil((base_n or 12) * 1.5), 3, "all levels + intermediate level", 1.5),
    ]
    out = []
    for vid, label, n, batches, levels, info in variants:
        total = n * arms * batches
        delta = num((ss.get("inputs") or {}).get("delta")) if isinstance(ss, dict) else None
        sd = num((ss.get("inputs") or {}).get("sd")) if isinstance(ss, dict) else None
        pw = power_two_group(n, delta, sd) if delta and sd else None
        days = base_days + max(0, total - (base_total or total)) * 0.02 + (batches - 1) * 2
        cost = fixed + per_sample_cost * total + equip_cost * max(1, days / max(base_days or 1, 1))
        known = not unknown_cost_items
        out.append({"version": vid, "label": label, "n_per_group": n, "arms": arms, "batches": batches,
                    "total_n": total, "levels": levels, "power": round(pw, 3) if pw else None,
                    "duration_days": round(days, 2), "cost_known": round(cost, 2) if known else None,
                    "cost_status": "known" if known else "partial_unknown_prices",
                    "unknown_cost_items": sorted(set(unknown_cost_items)),
                    "within_budget": (cost <= budget) if (budget is not None and known) else None,
                    "information_score": info})
    # deterministic recommendation: highest-information version with a known
    # in-budget cost and target power; otherwise the confirmatory V2 default
    target_power = num((get(case, "sample_size", default={}) or {}).get("power"), 0.8) if isinstance(get(case, "sample_size", default={}), dict) else 0.8
    eligible = [c for c in out if (c["within_budget"] is True) and (c["power"] is None or c["power"] >= target_power - 0.02)]
    rec = max(eligible, key=lambda c: (c["information_score"], -(c["cost_known"] or 0))).get("version") if eligible else "V2"
    for c in out:
        c["recommended"] = c["version"] == rec
    return out


def plan_summary(case: dict) -> dict:
    """Compact before/after signature used by the revision evidence log."""
    variables, _ = build_variables(case)
    ss = sample_size(case)
    materials, _ = build_materials(case)
    equipment = build_equipment(case)
    steps, _ = build_steps(case, variables, materials, equipment)
    timeline = timeline_summary(steps)
    budget = num(get(case, "budget", "budget_total", "max_cost"))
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
                      ledger, feedback, revision, preflight) -> str:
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
    if ss.get("sensitivity"):
        L += ["", "| CV | Relative effect | n/group | Total |", "|---:|---:|---:|---:|"]
        for r in ss["sensitivity"]:
            L.append(f"| {r['cv']} | {r['relative_effect']:.0%} | {r['n_per_group']} | {r['total_n']} |")
    L += ["", "## 5. Materials and equipment", "",
          "| Item | Spec | Supplier | Catalogue | Qty | Unit price | Currency | Source |", "|---|---|---|---|---|---:|---|---|"]
    for m in materials:
        L.append(f"| {m['item']} | {m['spec']} | {m['supplier']} | {m['catalog'] or 'TO CONFIRM'} | {fmt(m['qty'] or m['qty_per_sample'])} {m['unit']} | {fmt(m['unit_price'])} | {m['currency']} | {m['source']} |")
    for e in equipment:
        L.append(f"| {e['item']} | {e['spec'] or e['model']} | - | - | {fmt(e['qty'])} | {fmt(e['day_rate'])} / day | - | {e['source']} |")
    L += ["", "## 6. Procedure and timing", "",
          f"Critical path: **{' -> '.join(timeline.get('critical_path') or []) or 'TO CONFIRM'}**; "
          f"estimated duration **{timeline.get('duration_days') or 'TO CONFIRM'} working days** (from stated step durations only).", "",
          "| ID | Phase | Action | Depends on | Duration (min) | Wait (d) | Start day | Finish day | Critical | QC |",
          "|---|---|---|---|---:|---:|---:|---:|---|---|"]
    for s in steps:
        L.append(f"| {s['id']} | {s['phase']} | {s['action']} | {', '.join(s.get('depends_on') or []) or '-'} | {fmt(s.get('duration_min'))} | {fmt(s.get('wait_days'))} | {s.get('start_day')} | {s.get('finish_day')} | {'yes' if s.get('critical') else ''} | {s.get('qc') or ''} |")
    L += ["", "## 7. Parameter ranges and stopping rules", "",
          "| Parameter | Allowed range | Source | Out-of-range action |", "|---|---|---|---|"]
    for v in variables:
        if v["role"] == "independent":
            L.append(f"| {v['name']} | {v['range'] or v['levels'] or 'TO CONFIRM'} | {v['status']} | stop; do not extrapolate outside the stated domain |")
    L += ["", "## 8. Risks, anomalies and stop/go", "",
          "| Failure mode | Likelihood | Impact | Detection | Mitigation | Stop rule |", "|---|---|---|---|---|---|"]
    for r in risks:
        L.append(f"| {r['failure_mode']} | {r['likelihood']} | {r['impact']} | {r['detection']} | {r['mitigation']} | {r['stop_rule']} |")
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
          "| Version | Design | n/group | Total n | Batches | Power | Duration (d) | Known cost | Budget | Recommended |",
          "|---|---|---:|---:|---:|---:|---:|---:|---|---|"]
    for c in candidates:
        L.append(f"| {c['version']} | {c['label']} | {c['n_per_group']} | {c['total_n']} | {c['batches']} | {c['power'] or '-'} | {c['duration_days']} | {c['cost_known'] if c['cost_known'] is not None else 'unknown'} | {c['within_budget'] if c['within_budget'] is not None else 'unknown'} | {'YES' if c['recommended'] else ''} |")
    L += ["", f"**Recommended version:** {rec}. The recommendation maximises information among versions that meet the stated budget and target power; it is a planning recommendation, not an authorisation to execute.", ""]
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
        for key in ("schema_errors", "missing_parameters", "missing_targets", "unit_errors", "out_of_domain_parameters"):
            if row.get(key):
                problems.append(f"{key}={row[key]}")
        if row.get("qc_failed"):
            problems.append("QC failed")
        L.append(f"| {row['record_index']} | `{json.dumps(C.json_safe(row['parameter_values']), ensure_ascii=False)}` | "
                 f"`{json.dumps(C.json_safe(row['target_values']), ensure_ascii=False)}` | {row['accepted_for_update']} | {'; '.join(problems) or '-'} |")

    L += ["", "## 14. Revision evidence and conclusion scope", "",
          f"- Stage: **{revision['stage']}**; input changes: **{revision['change_count']}**; evidence: **{revision['evidence_status']}**.",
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
          "For Opentrons, simulation is offline only: `python -B /skills/weekly-skill/scripts/opentrons_simulate.py --protocol <protocol.py> --out /app/work/opentrons_simulation.json --runlog /app/work/opentrons_runlog.txt`. A successful structural preflight or simulation is not a hardware run or safety approval.", "",
          "> This is a planning document. It does not claim that approvals, vendor quotes, equipment bookings or safety sign-off exist. Execute only after the listed confirmations are closed.", ""]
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
    steps, templated = build_steps(case, variables, materials, equipment)
    timeline = timeline_summary(steps)
    risks = build_risks(case)
    safety = build_safety(case)
    dm = build_data_management(case)
    budget = num(get(case, "budget", "budget_total", "max_cost"))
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
                                before_summary, after_summary)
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
    preflight = D.build_preflight(case, hyp, variables, controls, ss, steps, timeline, safety,
                                  candidates, decision_rules, feedback, revision, simulation, templated)

    assumptions = []
    assumptions.append({"item": "research objective", "kind": "fact", "value": obj[:200],
                        "source": source_ref(input_path, "objective"), "impact": "primary driver"})
    for h in hyp:
        assumptions.append({"item": "hypothesis", "kind": "fact" if not h.startswith("TO CONFIRM") else "to_confirm",
                            "value": h, "source": source_ref(input_path, "hypotheses"), "impact": "defines the contrast"})
    assumptions += var_assumptions
    assumptions.append({"item": "sample size", "kind": "assumption" if ss.get("status") in {"computed", "assumption_grid"} else "to_confirm",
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
    C.write_csv(out_dir / "variables.csv", variables)
    C.write_csv(out_dir / "controls.csv", controls)
    C.write_csv(out_dir / "materials.csv", materials)
    C.write_csv(out_dir / "equipment.csv", equipment)
    C.write_csv(out_dir / "steps.csv", steps)
    C.write_csv(out_dir / "risks.csv", risks)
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
    plan_dir = C.ensure_dir(out_dir / "candidate_plans")
    for c in candidates:
        lines = [f"# Candidate {c['version']} — {c['label']}", "",
                 f"- n per group: {c['n_per_group']}; arms: {c['arms']}; batches: {c['batches']}; total: {c['total_n']}",
                 f"- Levels: {c['levels']}", f"- Power: {c['power'] if c['power'] is not None else 'not calculable from supplied inputs'}",
                 f"- Duration: {c['duration_days']} working days", f"- Known cost: {c['cost_known'] if c['cost_known'] is not None else 'unknown'}",
                 f"- Within budget: {c['within_budget'] if c['within_budget'] is not None else 'unknown'}",
                 f"- Information score: {c['information_score']}", "",
                 "This version uses the same variables, controls, procedure and stopping rules as the master protocol; only the replication/batch/level choices differ.", "",
                 f"See `../protocol.md` for the full procedure. Recommended: {'yes' if c['recommended'] else 'no'}."]
        C.write_text(plan_dir / f"{c['version']}_{c['label']}.md", "\n".join(lines) + "\n")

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
    if safety["human_material_involved"] or safety["animal_involved"]:
        rb.data["uncertainty"].append("The case appears to involve human material or animals; ethics approval is a blocking confirmation and is not assumed.")
    if timeline.get("duration_days") is None:
        rb.data["uncertainty"].append("Step durations were not supplied; the timeline is not schedulable.")
    if not timeline.get("critical_path"):
        rb.data["uncertainty"].append("No critical path could be derived.")
    if feedback.get("rejected_record_indices"):
        rb.data["uncertainty"].append(f"Rejected measurement row(s) {feedback['rejected_record_indices']}; they were not used as revision evidence.")
    if not revision.get("evidence_complete"):
        rb.data["uncertainty"].append("A finalize revision changed inputs without complete reason/evidence metadata.")
    if simulation_error:
        rb.data["uncertainty"].append(simulation_error)
    if not preflight.get("ok"):
        rb.data["uncertainty"].append(f"Structured preflight failed: {preflight['open_execution_blockers']}.")

    status = "ok"
    if (templated or ss.get("status") == "assumption_grid" or not materials or not safety["hazards"]
            or budget is None or not preflight.get("ok") or not revision.get("evidence_complete")):
        status = "partial"
    rb.finish(status, f"Protocol with {len(variables)} variables, {len(controls)} controls, {len(steps)} steps, "
                      f"n={ss.get('n_per_group') or 'TBD'}/group, {len(candidates)} versions; "
                      f"{counts['to_confirm']} confirmation item(s); recommended {rec}.")
    rb.apply_contract({"protocol": "protocol", "sample_size": "sample_size", "timeline": "timeline",
                       "candidates": "candidates", "counts": "counts", "design_ledger": "design_ledger",
                       "feedback_loop": "feedback_loop", "preflight": "preflight", "revision": "revision"})
    for p, kind in [(out_dir / "protocol.md", "protocol"), (out_dir / "protocol.json", "protocol"),
                    (out_dir / "effective_case.json", "effective_input"),
                    (out_dir / "variables.csv", "table"), (out_dir / "controls.csv", "table"),
                    (out_dir / "materials.csv", "table"), (out_dir / "equipment.csv", "table"),
                    (out_dir / "steps.csv", "table"), (out_dir / "timeline.json", "timeline"),
                    (out_dir / "risks.csv", "table"), (out_dir / "stopping_rules.json", "rules"),
                    (out_dir / "safety.json", "safety"), (out_dir / "assumptions.csv", "table"),
                    (out_dir / "candidates.csv", "table"), (out_dir / "design_ledger.json", "traceability"),
                    (out_dir / "feedback_loop.json", "measurement_feedback"),
                    (out_dir / "revision_log.json", "revision"), (out_dir / "revision.md", "revision"),
                    (out_dir / "preflight.json", "preflight"), (out_dir / "preflight.md", "preflight"),
                    (out_dir / "data_management.md", "plan")]:
        if p.exists():
            rb.add_artifact(p, kind)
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
