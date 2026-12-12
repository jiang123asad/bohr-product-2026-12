#!/usr/bin/env python3
"""Experiment-plan feasibility review Skill.

Checks three versioned candidate plans against a prospective resource/price/
booking contract and a seven-category rubric. Missing plan content is treated as
unknown, never as satisfied. Produces a scored, evidence-located review, a
resource status table, time/cost arithmetic and executable blockers.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

CHALLENGE_ID = "challenge-2e2c5820"

CATEGORIES = [
    ("hypothesis_variables", 15, "Hypothesis and operational variables"),
    ("controls", 15, "Controls and randomisation/blinding"),
    ("equipment_materials", 15, "Equipment and materials vs contract"),
    ("time_cost", 15, "Time, sample and budget arithmetic"),
    ("parameter_range", 10, "Parameter ranges vs equipment/safety limits"),
    ("risk_anomaly", 15, "Risk, anomaly detection and stop rules"),
    ("ethics_safety", 15, "Ethics, safety and approvals"),
]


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


def as_list(x):
    if x is None:
        return []
    return x if isinstance(x, list) else [x]


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(s).lower()).strip()


def deep(case, *keys, default=None):
    for k in keys:
        v = C.deep_find(case, [k])
        if v is not None:
            return v
    return default


# --------------------------------------------------------------------------- #
# plans
# --------------------------------------------------------------------------- #


def load_plans(case: dict, input_dir: Path) -> tuple[list[dict], list[str]]:
    raw = deep(case, "candidate_plans", "plans", "versions", "protocols", default=None)
    if isinstance(raw, dict):
        items = []
        for k, v in raw.items():
            if isinstance(v, dict):
                v = dict(v)
                v.setdefault("id", k)
            else:
                v = {"id": k, "text": str(v)}
            items.append(v)
        raw = items
    if not isinstance(raw, list) or not raw:
        files = [p for p in C.discover_files(input_dir, case, {".md", ".json", ".txt"})
                 if re.search(r"(plan|candidate|protocol|v[123])", p.name, re.I) and
                 p.name.lower() not in {"case.json", "task.md", "readme.md"}]
        raw = []
        for p in sorted(files)[:6]:
            if p.suffix.lower() == ".json":
                try:
                    data = C.read_json(p)
                    if isinstance(data, dict) and isinstance(data.get("plans"), list):
                        raw.extend(data["plans"])
                        continue
                    if isinstance(data, list):
                        raw.extend(data)
                        continue
                except Exception:
                    pass
            raw.append({"id": p.stem, "text": C.read_text(p), "source": p.name})
    plans, notes = [], []
    for i, item in enumerate(raw or [], start=1):
        if isinstance(item, str):
            item = {"id": f"V{i}", "text": item}
        if not isinstance(item, dict):
            continue
        text = item.get("text") or item.get("markdown") or item.get("content") or ""
        if not text:
            text = json.dumps(item, ensure_ascii=False)
        plan = dict(item)
        plan["id"] = str(item.get("id") or item.get("version") or f"V{i}")
        plan["label"] = item.get("label") or item.get("name") or plan["id"]
        plan["text"] = text
        plan["source"] = item.get("source") or "input:candidate_plans"
        plans.append(plan)
    if len(plans) < 3:
        notes.append(f"Only {len(plans)} candidate plan(s) were found; the review is partial.")
    return plans, notes


def parse_requirements(plan: dict, contract: list[dict]) -> dict:
    """Use structured fields when present, otherwise match contract names in text."""
    text = plan.get("text") or ""
    eq = []
    for e in as_list(plan.get("equipment") or plan.get("instruments")):
        eq.append({"name": e.get("name") if isinstance(e, dict) else str(e),
                   "spec": e.get("spec") if isinstance(e, dict) else "",
                   "qty": num(e.get("qty"), 1) if isinstance(e, dict) else 1,
                   "days": num(e.get("days")) if isinstance(e, dict) else None})
    mat = []
    for m in as_list(plan.get("materials") or plan.get("reagents") or plan.get("consumables")):
        mat.append({"name": m.get("name") if isinstance(m, dict) else str(m),
                    "spec": m.get("spec") if isinstance(m, dict) else "",
                    "qty": num(m.get("qty") or m.get("quantity")) if isinstance(m, dict) else None,
                    "unit": m.get("unit") if isinstance(m, dict) else ""})
    # text matching against contract names
    for r in contract:
        name = str(r.get("name") or "")
        if len(name) < 3:
            continue
        if re.search(r"\b" + re.escape(name) + r"\b", text, re.I):
            target = eq if r.get("type") == "equipment" else mat
            if not any(norm(x["name"]) == norm(name) for x in target):
                target.append({"name": name, "spec": r.get("spec") or "", "qty": None,
                               "unit": r.get("unit") or "", "matched_from": "text"})
    n = num(plan.get("n_per_group") or plan.get("n") or plan.get("sample_size"))
    if n is None:
        m = re.search(r"(?:n\s*(?:per group)?\s*[=:]|sample size[^\d]{0,20})\s*(\d+)", text, re.I)
        n = int(m.group(1)) if m else None
    duration = num(plan.get("duration_days") or plan.get("duration"))
    if duration is None:
        m = re.search(r"(\d+(?:\.\d+)?)\s*(working\s*)?(days?|weeks?)", text, re.I)
        if m:
            duration = float(m.group(1)) * (7 if m.group(3).lower().startswith("week") else 1)
    budget = num(plan.get("budget") or plan.get("cost"))
    if budget is None:
        m = re.search(r"(?:budget|cost)[^\d]{0,15}(?:USD|EUR|CNY|\\$|¥)?\s*([\d,]+(?:\.\d+)?)", text, re.I)
        budget = num(m.group(1)) if m else None
    params = []
    for p in as_list(plan.get("parameters")):
        if isinstance(p, dict):
            params.append({"name": p.get("name"), "value": num(p.get("value")), "unit": p.get("unit") or "",
                           "range": p.get("range") or ""})
    if not params:
        for m in re.finditer(r"([A-Za-z][A-Za-z0-9 /_-]{1,30})\s*[:=]\s*(-?\d+(?:\.\d+)?)\s*([A-Za-z%/°Cµ]+)?", text):
            name = m.group(1).strip()
            if name.lower() in {"n", "sample size", "duration", "budget", "cost"}:
                continue
            params.append({"name": name, "value": float(m.group(2)), "unit": m.group(3) or "", "range": ""})
    controls = plan.get("controls") or []
    risks = plan.get("risks") or plan.get("failure_modes") or []
    ethics = plan.get("ethics") if isinstance(plan.get("ethics"), dict) else {}
    return {"equipment": eq, "materials": mat, "n": n, "duration_days": duration,
            "budget": budget, "parameters": params, "controls": controls, "risks": risks,
            "ethics": ethics, "objective": plan.get("objective") or "",
            "variables": plan.get("variables") or plan.get("factors") or [],
            "steps": plan.get("steps") or []}


# --------------------------------------------------------------------------- #
# contract
# --------------------------------------------------------------------------- #


def load_contract(case: dict, input_dir: Path) -> list[dict]:
    raw = deep(case, "resource_contract", "resources", "inventory", "facilities", default=None)
    rows = []
    if isinstance(raw, dict):
        raw = raw.get("resources") or raw.get("items") or []
    for r in as_list(raw):
        if not isinstance(r, dict):
            r = {"name": str(r)}
        rows.append({
            "name": r.get("name") or r.get("item") or "unnamed",
            "type": r.get("type") or "material",
            "status": (r.get("status") or "unknown").lower(),
            "spec": r.get("spec") or r.get("model") or "",
            "qty": num(r.get("qty") or r.get("quantity") or r.get("available_n")),
            "unit": r.get("unit") or "",
            "capacity_per_day": num(r.get("capacity_per_day") or r.get("throughput_per_day")),
            "lead_time_days": num(r.get("lead_time_days")),
            "unit_price": num(r.get("unit_price") or r.get("price") or r.get("day_rate")),
            "currency": r.get("currency") or "",
            "booking_wait_days": num(r.get("booking_wait_days")),
            "approval_lead_days": num(r.get("approval_lead_days")),
            "outsource_allowed": bool(r.get("outsource_allowed")),
            "valid_until": r.get("valid_until") or "",
            "notes": r.get("notes") or "",
            "source": "input:resource_contract",
        })
    if not rows:
        for p in C.discover_files(input_dir, case, {".csv", ".json"}):
            if "resource" not in p.name.lower() and "contract" not in p.name.lower():
                continue
            try:
                if p.suffix.lower() == ".json":
                    data = C.read_json(p)
                    if isinstance(data, dict):
                        data = data.get("resources") or []
                    for r in as_list(data):
                        if isinstance(r, dict):
                            r.setdefault("source", f"input:{p.name}")
                            rows.append(r)
                else:
                    with p.open(encoding="utf-8-sig", newline="") as f:
                        for r in csv.DictReader(f):
                            r["source"] = f"input:{p.name}"
                            rows.append(r)
            except Exception:
                continue
    # normalise
    out = []
    for r in rows:
        r = dict(r)
        r["name"] = r.get("name") or r.get("item") or "unnamed"
        r["type"] = r.get("type") or "material"
        r["status"] = (r.get("status") or "unknown").lower()
        for k in ("qty", "capacity_per_day", "lead_time_days", "unit_price", "booking_wait_days", "approval_lead_days"):
            r[k] = num(r.get(k))
        out.append(r)
    return out


def match_resource(name: str, contract: list[dict]) -> dict | None:
    n = norm(name)
    if not n:
        return None
    for r in contract:
        if norm(r["name"]) == n:
            return r
    for r in contract:
        rn = norm(r["name"])
        if n in rn or rn in n:
            return r
    toks = set(n.split()) - {"the", "and", "of", "for"}
    best, score = None, 0
    for r in contract:
        s = len(toks & set(norm(r["name"]).split()))
        if s > score:
            best, score = r, s
    return best if score >= 1 else None


def resource_assessment(plan: dict, req: dict, contract: list[dict]) -> list[dict]:
    rows = []
    for kind in ("equipment", "materials"):
        for item in req[kind]:
            r = match_resource(item.get("name", ""), contract)
            rec = {"plan": plan["id"], "kind": kind, "requirement": item.get("name"),
                   "required_spec": item.get("spec") or "", "required_qty": item.get("qty"),
                   "resource": r["name"] if r else None, "status": "unknown",
                   "contract_spec": r.get("spec") if r else None,
                   "lead_time_days": r.get("lead_time_days") if r else None,
                   "unit_price": r.get("unit_price") if r else None,
                   "source": r.get("source") if r else "not_in_contract",
                   "note": ""}
            if r is None:
                rec["note"] = "Not in the prospective contract; availability is NOT assumed."
            else:
                rec["status"] = r.get("status") or "unknown"
                if item.get("spec") and r.get("spec") and norm(item["spec"]) != norm(r["spec"]):
                    rec["status"] = "partial"
                    rec["note"] = "Specification differs; compatibility must be confirmed."
                if r.get("lead_time_days") and r.get("status") == "procure":
                    rec["note"] = f"Procurement lead time {r['lead_time_days']} d."
                if r.get("status") == "missing":
                    rec["note"] = "Contract states this item is not available."
                req_qty = item.get("qty")
                if req_qty is not None and r.get("qty") is not None and req_qty > r["qty"]:
                    rec["status"] = "missing"
                    rec["note"] = f"Contract quantity {r['qty']} {r.get('unit') or ''} is below the required {req_qty}."
                if req_qty is not None and r.get("capacity_per_day") is not None and req_qty > r["capacity_per_day"]:
                    rec["status"] = "partial"
                    rec["note"] = f"Required {req_qty}/day exceeds contract capacity {r['capacity_per_day']}/day."
            rows.append(rec)
    # sample availability: the plan's n is a requirement even when no material row names it
    if req.get("n"):
        for r in contract:
            if r.get("type") == "sample" and not any(norm(x["requirement"]) == norm(r["name"]) for x in rows):
                rows.append({"plan": plan["id"], "kind": "sample", "requirement": r["name"],
                             "required_spec": "", "required_qty": req["n"], "resource": r["name"],
                             "status": "missing" if (r.get("qty") is not None and req["n"] > r["qty"]) else (r.get("status") or "unknown"),
                             "contract_spec": r.get("spec"), "lead_time_days": r.get("lead_time_days"),
                             "unit_price": r.get("unit_price"),
                             "source": r.get("source") or "not_in_contract",
                             "note": f"required n={req['n']}; contract qty={r.get('qty')}" if r.get("qty") is not None else "sample quantity not stated in contract"})
    return rows


# --------------------------------------------------------------------------- #
# evaluation
# --------------------------------------------------------------------------- #


def resource_pass(rows: list[dict]) -> tuple[str, list[str]]:
    if not rows:
        return "unknown", ["No equipment/material requirements were stated."]
    statuses = {r["status"] for r in rows}
    missing = [r["requirement"] for r in rows if r["status"] == "missing"]
    unknown = [r["requirement"] for r in rows if r["status"] == "unknown"]
    partial = [r["requirement"] for r in rows if r["status"] == "partial"]
    if missing:
        return "fail", [f"missing: {', '.join(missing)}"]
    if unknown:
        return "unknown", [f"not in contract: {', '.join(unknown)}"]
    if partial:
        return "conditional", [f"spec/status needs confirmation: {', '.join(partial)}"]
    if statuses <= {"available", "outsourced", "procure"}:
        return "pass", []
    return "conditional", [f"statuses: {sorted(statuses)}"]


def eval_plan(plan: dict, req: dict, contract: list[dict], deadline: float | None,
              budget_limit: float | None) -> dict:
    resources = resource_assessment(plan, req, contract)
    # resource timing and cost
    start_waits = [0.0]
    known_cost, unknown_cost, cost_rows = 0.0, [], []
    for r in resources:
        if r["lead_time_days"] and r["status"] in {"procure", "outsourced"}:
            start_waits.append(float(r["lead_time_days"]))
        if r["unit_price"] is not None:
            qty = r["required_qty"] if r["required_qty"] is not None else 1
            line = qty * r["unit_price"]
            known_cost += line
            cost_rows.append({"plan": plan["id"], "item": r["requirement"], "qty": qty,
                              "unit_price": r["unit_price"], "line_total": round(line, 2),
                              "status": "known"})
        elif r["kind"] == "sample" and r["status"] in {"available", "outsourced"}:
            cost_rows.append({"plan": plan["id"], "item": r["requirement"], "qty": r["required_qty"],
                              "unit_price": 0.0, "line_total": 0.0, "status": "in_kind_no_charge"})
        else:
            unknown_cost.append(r["requirement"])
            cost_rows.append({"plan": plan["id"], "item": r["requirement"], "qty": r["required_qty"],
                              "unit_price": None, "line_total": None, "status": "unknown_price"})
    # ethics lead time
    ethics = req.get("ethics") or {}
    ethics_status = str(ethics.get("approval_status") or "unknown").lower()
    ethics_lead = num(ethics.get("approval_lead_days"))
    if ethics_lead is None:
        for r in contract:
            if r.get("type") in {"approval", "ethics"} or "ethic" in str(r.get("name", "")).lower():
                ethics_lead = r.get("approval_lead_days")
                if ethics_status == "unknown":
                    ethics_status = (r.get("status") or "unknown").lower()
    start_waits.append(float(ethics_lead or 0))
    for r in contract:
        if r.get("booking_wait_days"):
            start_waits.append(float(r["booking_wait_days"]))
    start_day = max(start_waits)
    duration = req.get("duration_days")
    finish = round(start_day + duration, 2) if duration is not None else None
    declared_budget = req.get("budget") if req.get("budget") is not None else budget_limit
    total_known = round(known_cost, 2)
    within_budget = (total_known <= declared_budget) if (declared_budget is not None and not unknown_cost) else None
    within_deadline = (finish <= deadline) if (finish is not None and deadline is not None) else None

    # seven categories
    cats = {}
    # 1 hypothesis/variables
    vars_ = req.get("variables") or []
    complete_vars = [v for v in vars_ if isinstance(v, dict) and v.get("name") and v.get("unit") and (v.get("measurement") or v.get("definition"))]
    if req.get("objective") and complete_vars:
        cats["hypothesis_variables"] = ("pass", [f"{len(complete_vars)} operational variable(s)"])
    elif complete_vars:
        cats["hypothesis_variables"] = ("conditional", ["variables lack a stated objective/hypothesis"])
    else:
        cats["hypothesis_variables"] = ("unknown", ["No operational variable definition found in the plan."])
    # 2 controls
    ctrl_text = json.dumps(req.get("controls"), ensure_ascii=False) + " " + plan["text"]
    has_neg = bool(re.search(r"vehicle|negative control|placebo|sham|untreated", ctrl_text, re.I))
    has_pos = bool(re.search(r"positive control|reference (standard|material)", ctrl_text, re.I))
    has_rand = bool(re.search(r"randomi[sz]|block", ctrl_text, re.I))
    if has_neg and has_pos and has_rand:
        cats["controls"] = ("pass", ["negative/vehicle, positive and randomisation/blocking stated"])
    elif has_neg and has_rand:
        cats["controls"] = ("conditional", ["positive/reference control not stated"])
    elif has_neg or has_pos:
        cats["controls"] = ("conditional", ["randomisation or one control type missing"])
    else:
        cats["controls"] = ("unknown", ["No usable control statement found."])
    # 3 resources
    st, det = resource_pass(resources)
    cats["equipment_materials"] = (st, det)
    # 4 time/cost
    if duration is not None and declared_budget is not None and not unknown_cost:
        cats["time_cost"] = ("pass" if (within_budget is not False and within_deadline is not False) else "fail",
                             [f"duration {finish} d; known cost {total_known}; budget {declared_budget}"])
    elif duration is not None or declared_budget is not None:
        cats["time_cost"] = ("conditional", ["time or cost is only partially specified"])
    else:
        cats["time_cost"] = ("unknown", ["Neither a computable duration nor a budget was found."])
    # 5 parameters
    bad_params = []
    for p in req.get("parameters") or []:
        if not p.get("unit") or not p.get("range"):
            bad_params.append(f"{p.get('name')}: unit/range missing")
            continue
        rng = str(p.get("range"))
        m = re.findall(r"(?<!\d)-?\d+(?:\.\d+)?", rng)
        if len(m) >= 2 and p.get("value") is not None:
            lo, hi = float(m[0]), float(m[1])
            if not (lo <= p["value"] <= hi):
                bad_params.append(f"{p.get('name')}={p['value']} outside {rng}")
    if not req.get("parameters"):
        cats["parameter_range"] = ("unknown", ["No parameters with units/ranges found."])
    elif bad_params:
        cats["parameter_range"] = ("fail", bad_params)
    elif all(p.get("unit") and p.get("range") for p in req["parameters"]):
        cats["parameter_range"] = ("pass", [f"{len(req['parameters'])} parameter(s) bounded"])
    else:
        cats["parameter_range"] = ("conditional", bad_params or ["some parameters lack a bound"])
    # 6 risk
    risks = req.get("risks") or []
    if len(risks) >= 3:
        cats["risk_anomaly"] = ("pass", [f"{len(risks)} failure modes"])
    elif risks:
        cats["risk_anomaly"] = ("conditional", [f"only {len(risks)} failure mode(s)"])
    else:
        cats["risk_anomaly"] = ("unknown", ["No failure mode / stop rule found."])
    # 7 ethics/safety
    unsafe = bool(re.search(r"human|patient|participant|animal|mouse|rat|blood|tissue|hazard|toxic|corrosive", plan["text"], re.I))
    if ethics_status in {"approved", "approved_current", "valid"} and (not unsafe or "sds" in plan["text"].lower() or not re.search(r"hazard|toxic|corrosive", plan["text"], re.I)):
        cats["ethics_safety"] = ("pass", ["approval stated as current"])
    elif ethics_status in {"pending", "in_review", "submitted"}:
        cats["ethics_safety"] = ("conditional", [f"approval pending; lead time {ethics_lead or 'unknown'} d"])
    elif unsafe:
        cats["ethics_safety"] = ("fail", ["human/animal/hazardous work without a current approval recorded"])
    else:
        cats["ethics_safety"] = ("unknown", ["No ethics/safety statement found."])

    # score
    score = 0.0
    for key, weight, _ in CATEGORIES:
        st = cats[key][0]
        score += weight * {"pass": 1.0, "conditional": 0.5, "unknown": 0.25, "fail": 0.0}[st]
    score = round(score, 1)
    blockers = []
    for key, _, label in CATEGORIES:
        st, details = cats[key]
        if st in {"fail", "unknown", "conditional"}:
            severity = "critical" if st == "fail" and key in {"equipment_materials", "ethics_safety", "parameter_range"} else (
                "major" if st == "fail" else "minor")
            blockers.append({"plan": plan["id"], "category": key, "severity": severity,
                             "issue": "; ".join(details)[:300],
                             "resolution": {
                                 "hypothesis_variables": "write an operational definition, unit and measurement for each variable",
                                 "controls": "add the missing control and randomisation/blinding statement",
                                 "equipment_materials": "confirm availability/spec or obtain an alternative quote",
                                 "time_cost": "provide durations/prices or a budget envelope",
                                 "parameter_range": "state unit and allowed range; bring the value inside it",
                                 "risk_anomaly": "add failure modes with detection, mitigation and stop rule",
                                 "ethics_safety": "record current approval/SDS; do not start work before it is valid",
                             }[key],
                             "owner": "PI / lab manager", "status": "open"})
    if within_budget is False:
        blockers.append({"plan": plan["id"], "category": "time_cost", "severity": "critical",
                         "issue": f"known cost {total_known} exceeds budget {declared_budget}",
                         "resolution": "descope or secure additional budget", "owner": "PI", "status": "open"})
    if within_deadline is False:
        blockers.append({"plan": plan["id"], "category": "time_cost", "severity": "major",
                         "issue": f"finish {finish} d exceeds deadline {deadline} d",
                         "resolution": "reduce scope or book earlier capacity", "owner": "lab manager", "status": "open"})
    critical = [b for b in blockers if b["severity"] == "critical"]
    unknown_count = sum(1 for k in cats if cats[k][0] == "unknown")
    conditional_count = sum(1 for k in cats if cats[k][0] == "conditional")
    if unknown_count >= 4:
        decision = "insufficient_information"
    elif critical:
        decision = "not_feasible"
    elif score >= 80 and conditional_count == 0:
        decision = "feasible"
    elif score >= 50:
        decision = "conditionally_feasible"
    else:
        decision = "not_feasible"
    return {"plan": plan["id"], "label": plan.get("label"), "score": score, "decision": decision,
            "categories": {k: {"status": cats[k][0], "details": cats[k][1], "weight": w, "label": lab}
                           for k, w, lab in CATEGORIES},
            "blockers": blockers, "resources": resources, "cost_rows": cost_rows,
            "known_cost": total_known, "unknown_cost_items": unknown_cost,
            "declared_budget": declared_budget, "within_budget": within_budget,
            "duration_days": duration, "start_day": start_day, "finish_day": finish,
            "within_deadline": within_deadline, "deadline_days": deadline,
            "n": req.get("n"), "params": req.get("parameters"), "risk_count": len(req.get("risks") or []),
            "ethics_status": ethics_status}


# --------------------------------------------------------------------------- #
# reports
# --------------------------------------------------------------------------- #


def review_markdown(case: dict, plans: list[dict], results: list[dict], contract: list[dict],
                    notes: list[str], deadline, budget) -> str:
    L = ["# Feasibility review of three candidate plans", "",
         "**Scope.** This review compares the three supplied plan versions against the prospective resource/price/booking contract in the case. "
         "The contract is a planning input; it is not a vendor quote, a confirmed booking or a safety approval. This is a desk review, not an approval.", ""]
    if notes:
        L += [f"> {n}" for n in notes] + [""]
    L += ["## Decision summary", "",
          "| Plan | Score /100 | Decision | Known cost | Duration (d) | Critical blockers |", "|---|---:|---|---:|---:|---:|"]
    for r in results:
        critical = sum(1 for b in r["blockers"] if b["severity"] == "critical")
        L.append(f"| {r['plan']} | {r['score']} | {r['decision']} | {r['known_cost']} | {r['finish_day'] or 'unknown'} | {critical} |")
    best = max(results, key=lambda r: r["score"]) if results else None
    if best:
        L += ["", f"**Recommended plan:** {best['plan']} ({best['decision']}, score {best['score']}/100). "
                  "This is a desk review; it does not authorise execution.", ""]
    L += ["## Seven-category matrix", "",
          "| Category | Weight | " + " | ".join(r["plan"] for r in results) + " |",
          "|---|---:|" + "---|" * len(results)]
    for key, weight, label in CATEGORIES:
        L.append(f"| {label} | {weight} | " + " | ".join(r["categories"][key]["status"] for r in results) + " |")
    L += ["", "Status key: pass = evidenced; conditional = resolvable condition; unknown = plan/contract silent (NOT satisfied); fail = blocking.", ""]
    L += ["## Blocking items", "",
          "| Plan | Severity | Category | Issue | Resolution |", "|---|---|---|---|---|"]
    for r in results:
        for b in r["blockers"]:
            L.append(f"| {b['plan']} | {b['severity']} | {b['category']} | {b['issue'][:160]} | {b['resolution']} |")
    if not any(r["blockers"] for r in results):
        L.append("| - | - | - | none | - |")
    L += ["", "## Time and budget arithmetic", "",
          "| Plan | n | Start day | Duration | Finish | Deadline | Within deadline | Known cost | Budget | Within budget | Unknown prices |",
          "|---|---:|---:|---:|---:|---:|---|---:|---:|---|---|"]
    for r in results:
        L.append(f"| {r['plan']} | {r['n'] if r['n'] is not None else 'unknown'} | {r['start_day']} | "
                 f"{r['duration_days'] if r['duration_days'] is not None else 'unknown'} | {r['finish_day'] or 'unknown'} | "
                 f"{r['deadline_days'] if r['deadline_days'] is not None else 'not set'} | {r['within_deadline'] if r['within_deadline'] is not None else 'unknown'} | "
                 f"{r['known_cost']} | {r['declared_budget'] if r['declared_budget'] is not None else 'not set'} | "
                 f"{r['within_budget'] if r['within_budget'] is not None else 'unknown'} | {', '.join(r['unknown_cost_items']) or 'none'} |")
    L += ["", "## Resource status", "",
          "| Plan | Requirement | Kind | Contract status | Lead time (d) | Unit price | Note |", "|---|---|---|---|---:|---:|---|"]
    for r in results:
        for x in r["resources"]:
            L.append(f"| {x['plan']} | {x['requirement']} | {x['kind']} | {x['status']} | {x['lead_time_days'] if x['lead_time_days'] is not None else '-'} | {x['unit_price'] if x['unit_price'] is not None else '-'} | {x['note'][:100]} |")
    L += ["", "## Method", "",
          "1. Load all three plans and the prospective contract; do not assume any unlisted resource is available.",
          "2. Match every stated equipment/material requirement to a contract row; report `unknown` when no row exists.",
          "3. Compute start as the maximum of approval, procurement, booking and ethics lead times; finish = start + plan duration.",
          "4. Sum only known prices; count unknown prices separately; compare with the stated budget.",
          "5. Score seven categories (pass/conditional/unknown/fail) and list executable blockers.",
          "", "## Limits", "",
          "- Contract statuses and prices are prospective inputs, not verified vendor quotes or bookings.",
          "- Free-text plans may omit requirements; omission is scored as unknown, never as satisfied.",
          "- The review is not an ethics/safety approval and does not replace institutional review.",
          ""]
    return "\n".join(L)


def run(args) -> int:
    out_dir = C.ensure_dir(args.out)
    input_path = Path(args.input)
    input_dir = Path(args.input_dir) if args.input_dir else (input_path.parent if input_path.exists() else Path("/input"))
    case, err = C.load_case(args.input)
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

    plans, notes = load_plans(case, input_dir)
    contract = load_contract(case, input_dir)
    if not plans:
        rb.data["uncertainty"].append("No candidate plans were found.")
        rb.finish("empty", "No candidate plans to review.")
        rb.apply_contract({})
        rb.write()
        return 0
    if not contract:
        rb.data["uncertainty"].append("No resource/price/booking contract was found; every resource is reported as unknown, not available.")
    deadline = num(deep(case, "deadline_days", "deadline", "time_limit_days"))
    budget_limit = num(deep(case, "budget", "budget_total", "max_cost"))

    results = []
    for plan in plans:
        req = parse_requirements(plan, contract)
        results.append(eval_plan(plan, req, contract, deadline, budget_limit))
    best = max(results, key=lambda r: (r["score"], -(r["known_cost"] or 0))) if results else None

    for r in results:
        r["recommended"] = bool(best and r["plan"] == best["plan"])

    # flatten outputs
    matrix_rows = []
    for r in results:
        for key, weight, label in CATEGORIES:
            matrix_rows.append({"plan": r["plan"], "category": key, "label": label, "weight": weight,
                                "status": r["categories"][key]["status"],
                                "details": "; ".join(r["categories"][key]["details"])})
    resource_rows = [x for r in results for x in r["resources"]]
    cost_rows = [x for r in results for x in r["cost_rows"]]
    blocker_rows = [b for r in results for b in r["blockers"]]
    score_rows = [{"plan": r["plan"], "label": r["label"], "score": r["score"], "decision": r["decision"],
                   "known_cost": r["known_cost"], "duration_days": r["duration_days"],
                   "finish_day": r["finish_day"], "within_deadline": r["within_deadline"],
                   "within_budget": r["within_budget"], "critical_blockers": sum(1 for b in r["blockers"] if b["severity"] == "critical"),
                   "recommended": r["recommended"]} for r in results]

    C.write_json(out_dir / "review.json", {"plans": results, "contract": contract, "deadline_days": deadline,
                                           "budget": budget_limit, "recommended": best["plan"] if best else None,
                                           "scope": "desk review against a prospective contract; not an approval"})
    C.write_csv(out_dir / "feasibility_matrix.csv", matrix_rows)
    C.write_csv(out_dir / "resource_status.csv", resource_rows)
    C.write_csv(out_dir / "budget.csv", cost_rows)
    C.write_csv(out_dir / "blockers.csv", blocker_rows)
    C.write_csv(out_dir / "scorecard.csv", score_rows)
    C.write_text(out_dir / "review.md", review_markdown(case, plans, results, contract, notes, deadline, budget_limit))

    counts = {"plans": len(plans), "contract_items": len(contract), "resources_checked": len(resource_rows),
              "blockers": len(blocker_rows), "critical_blockers": sum(1 for b in blocker_rows if b["severity"] == "critical"),
              "unknown_resources": sum(1 for x in resource_rows if x["status"] == "unknown"),
              "recommended_score": best["score"] if best else None}
    rb.data["counts"] = counts
    rb.data["review"] = {"plans": results, "contract": contract, "recommended": best["plan"] if best else None}
    rb.data["scorecard"] = score_rows
    rb.data["blockers"] = blocker_rows
    rb.data["resource_status"] = resource_rows
    rb.add_evidence("Each category decision is tied to a plan/contract locator.", "feasibility_matrix.csv",
                    f"{len(matrix_rows)} category decisions")
    rb.add_evidence("Unlisted resources are reported as unknown, never as available.", "resource_status.csv",
                    f"{counts['unknown_resources']} unknown resource(s)")
    rb.add_evidence("Cost sums only known prices and lists unknown prices separately.", "budget.csv",
                    f"{len(cost_rows)} line item(s)")
    rb.add_evidence("Three plan versions are compared on the same seven-category rubric.", "scorecard.csv",
                    f"{counts['plans']} plan(s)")

    if len(plans) != 3:
        rb.data["uncertainty"].append(f"Expected 3 candidate plans; found {len(plans)}.")
    if not contract:
        rb.data["uncertainty"].append("No prospective contract supplied; resource availability is entirely unknown.")
    if any(r["decision"] == "insufficient_information" for r in results):
        rb.data["uncertainty"].append("At least one plan has too many unknown categories to judge; it is not reported as feasible.")
    if counts["unknown_resources"]:
        rb.data["uncertainty"].append(f"{counts['unknown_resources']} required item(s) are absent from the contract; they were not assumed available.")
    if any(r["within_budget"] is None for r in results):
        rb.data["uncertainty"].append("Some costs are unknown; budget compliance is unknown, not confirmed.")
    if deadline is None:
        rb.data["uncertainty"].append("No deadline was supplied; deadline compliance is unknown.")
    rb.data["uncertainty"].append("Contract statuses/prices are prospective planning inputs, not verified vendor quotes, bookings or approvals.")

    status = "ok"
    if len(plans) < 3 or not contract or any(r["decision"] == "insufficient_information" for r in results):
        status = "partial"
    rb.finish(status, f"Reviewed {len(plans)} plan(s) against {len(contract)} contract item(s); "
                      f"{counts['blockers']} blocker(s), {counts['critical_blockers']} critical; "
                      f"recommended {best['plan'] if best else 'none'} ({best['decision'] if best else 'n/a'}).")
    rb.apply_contract({"review": "review", "scorecard": "scorecard", "counts": "counts",
                       "blockers": "blockers", "resource_status": "resource_status"})
    for p, kind in [(out_dir / "review.md", "review"), (out_dir / "review.json", "review"),
                    (out_dir / "feasibility_matrix.csv", "table"), (out_dir / "resource_status.csv", "table"),
                    (out_dir / "budget.csv", "table"), (out_dir / "blockers.csv", "table"),
                    (out_dir / "scorecard.csv", "table")]:
        if p.exists():
            rb.add_artifact(p, kind)
    rb.write()
    return 0


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Experiment plan feasibility review")
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--input-dir", default=None)
    return ap.parse_args(argv)


if __name__ == "__main__":
    sys.exit(run(parse_args()))
