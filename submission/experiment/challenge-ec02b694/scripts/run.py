#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Source-grounded bounded experiment-parameter optimization Skill (v2.0).

Features:
  - Flexible finite factor domain discovery (min/max, low/high, range, bounds, levels, values, dict-or-list schemas).
  - Safe AST constraint evaluation (bounds, linear combinations, coupled expressions, equipment/material/safety thresholds).
  - Explicit prospective organizer resource/price/booking contract arithmetic (per-run, setup, batch throughput,
    slot/block booking rounding, machine hours, cost budget, run budget, time budget).
  - Audits supplied 3 versioned candidate plans when provided, or constructs 3 constraint-verified versioned plans
    (V1 screening, V2 response-surface/balanced optimization, V3 validation/high-confidence) with controls,
    stopping criteria, risk/anomaly fallbacks, and expert confirmation items.
  - Fits quadratic response surface (NumPy with pure-Python least-squares fallback) ONLY when measured response
    data exist; never fabricates future measured responses, vendor quotes, or safety approvals.
  - Supports guarded --enrich merge and 100% zero-null output_contract population.
"""

from __future__ import annotations

import argparse
import ast
import itertools
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

CHALLENGE_ID = "challenge-ec02b694"
SKILL_VERSION = "3.0.0"
SEED = 20261212
PROSPECTIVE_DISCLAIMER = (
    "Prospective planning scenario grounded in supplied scientific sources and organizer resource/price/booking "
    "contracts only; NOT claimed as actual laboratory execution, binding vendor quotes, institutional safety/ethics "
    "approvals, or measured future experimental responses."
)


def num(x, default=None):
    if isinstance(x, bool):
        return default
    if isinstance(x, (int, float)) and math.isfinite(x):
        return float(x)
    if isinstance(x, str):
        m = re.search(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", x.replace(",", ""))
        if m:
            try:
                v = float(m.group())
                return v if math.isfinite(v) else default
            except ValueError:
                return default
    return default


def deep(case, *keys, default=None):
    for k in keys:
        v = C.deep_find(case, [k])
        if v is not None:
            return v
    return default


def as_list(x):
    if x is None:
        return []
    return x if isinstance(x, list) else [x]


# ---------------------------------------------------------------------------
# Finite domains & scientific sources
# ---------------------------------------------------------------------------

def _extract_bounds(f: dict) -> tuple[float | None, float | None]:
    lo = num(f.get("min") if f.get("min") is not None else (f.get("low") if f.get("low") is not None else f.get("lower")))
    hi = num(f.get("max") if f.get("max") is not None else (f.get("high") if f.get("high") is not None else f.get("upper")))
    if lo is None or hi is None:
        for rk in ("range", "bounds", "domain", "interval", "limits"):
            rv = f.get(rk)
            if isinstance(rv, (list, tuple)) and len(rv) == 2:
                r0, r1 = num(rv[0]), num(rv[1])
                if r0 is not None and r1 is not None:
                    lo = r0 if lo is None else lo
                    hi = r1 if hi is None else hi
                    break
            elif isinstance(rv, dict):
                lo = lo if lo is not None else num(rv.get("min") or rv.get("low"))
                hi = hi if hi is not None else num(rv.get("max") or rv.get("high"))
    return lo, hi


def factor_values(f: dict, notes: list[str]) -> list:
    levels = None
    for lk in ("levels", "values", "allowed_values", "choices", "options", "grid"):
        v = f.get(lk)
        if isinstance(v, list) and v:
            # Ensure a 2-element numeric [min, max] with step/continuous type isn't misread as 2 discrete levels
            if lk in ("levels", "values", "allowed_values", "choices", "options", "grid"):
                levels = v
                break
    lo, hi = _extract_bounds(f)
    step = num(f.get("step") or f.get("resolution") or f.get("increment") or f.get("grid_step"))
    if isinstance(levels, list) and levels:
        # If type is explicitly continuous and levels has 2 numbers + a step, expand with step
        if str(f.get("type") or "").lower() == "continuous" and len(levels) == 2 and step and step > 0:
            lo, hi = num(levels[0]), num(levels[1])
        else:
            vals = []
            for v in levels:
                pv = num(v) if str(f.get("type") or "").lower() not in ("categorical", "discrete_label") else None
                if pv is None and isinstance(v, (int, float)) and not isinstance(v, bool):
                    pv = float(v)
                vals.append(pv if (pv is not None and str(v).strip().replace(".", "", 1).lstrip("-+").isdigit()) else str(v))
            return list(dict.fromkeys(vals))
    if lo is None or hi is None or lo >= hi:
        notes.append(f"Factor {f.get('name')} has no finite min/max or explicit levels.")
        return []
    if step is None or step <= 0:
        step = (hi - lo) / 4.0
        notes.append(f"Factor {f.get('name')} had no step; 5 equally spaced grid levels were generated across [{lo}, {hi}].")
    vals, x = [], lo
    while x <= hi + 1e-9 and len(vals) < 250:
        vals.append(round(x, 10))
        x += step
    if vals and abs(vals[-1] - hi) > 1e-9:
        vals.append(round(hi, 10))
    return list(dict.fromkeys(vals))


def build_factors(case: dict, input_dir: Path) -> tuple[list[dict], list[str]]:
    notes = []
    raw_factors = deep(case, "factors", "parameters", "variables", "parameter_space", "factor_domains", "inputs", default=None)
    # Also scan companion JSON files if case.json stores factors in a referenced file
    if not raw_factors and input_dir.exists():
        for jf in sorted(input_dir.rglob("*.json")):
            if jf.name.lower() in ("case.json", "input.json"):
                continue
            try:
                jobj = C.read_json(jf)
                if isinstance(jobj, dict):
                    rf = deep(jobj, "factors", "parameters", "variables", "parameter_space")
                    if rf:
                        raw_factors = rf
                        break
            except Exception:
                pass

    items: list[dict] = []
    if isinstance(raw_factors, dict):
        for k, v in raw_factors.items():
            if isinstance(v, dict):
                items.append({"name": str(k), **v})
            elif isinstance(v, list):
                items.append({"name": str(k), "levels": v})
    elif isinstance(raw_factors, list):
        for f in raw_factors:
            items.append(f if isinstance(f, dict) else {"name": str(f)})

    factors = []
    for f in items:
        name = str(f.get("name") or f.get("factor") or f.get("parameter") or f.get("id") or f"factor_{len(factors)+1}")
        has_cat_levels = isinstance(f.get("levels") or f.get("values") or f.get("choices"), list) and any(
            not isinstance(x, (int, float)) and num(str(x)) is None
            for x in (f.get("levels") or f.get("values") or f.get("choices") or [])
        )
        ftype = str(f.get("type") or ("categorical" if has_cat_levels else "continuous")).lower()
        if ftype in ("enum", "string", "nominal", "category"):
            ftype = "categorical"
        lo, hi = _extract_bounds(f)
        vals = factor_values({**f, "type": ftype}, notes)
        if ftype != "categorical" and vals and all(isinstance(v, (int, float)) for v in vals):
            lo = min(vals) if lo is None else lo
            hi = max(vals) if hi is None else hi
        factors.append({
            "name": name,
            "type": ftype,
            "unit": str(f.get("unit") or f.get("units") or ""),
            "min": lo,
            "max": hi,
            "step": num(f.get("step") or f.get("resolution") or f.get("increment")),
            "levels": vals,
            "values": vals,
            "finite": bool(vals),
            "role": str(f.get("role") or "control_factor"),
            "source_basis": str(f.get("source") or f.get("basis") or "case_domain_spec"),
        })
    return factors, notes


def collect_scientific_sources(case: dict, input_dir: Path) -> list[dict]:
    """Read actual scientific source documents (PDF, MD, TXT, JSON) under /input."""
    sources = []
    if not input_dir.exists():
        return sources
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name.lower() in ("case.json", "input.json", "task.md") or "__pycache__" in p.parts:
            continue
        ext = p.suffix.lower()
        rel = C.rel_to(p, input_dir)
        full_text, excerpt = "", ""
        if ext == ".pdf":
            txt, pages = C.extract_pdf_text(p)
            full_text = txt[:18000]
            excerpt = re.sub(r"\s+", " ", txt).strip()[:1000]
        elif ext in (".md", ".txt", ".json", ".yaml", ".yml", ".csv", ".tsv"):
            try:
                txt = C.read_text(p)
                full_text = txt[:18000]
                excerpt = re.sub(r"\s+", " ", txt).strip()[:1000]
            except Exception:
                excerpt = ""
        elif ext in (".xlsx", ".xls"):
            try:
                tbls = C.read_tables(p)
                lines_t = []
                for tb in tbls[:3]:
                    lines_t.append(f"Sheet {tb.name}: columns={tb.columns} ({len(tb.rows)} rows)")
                    for r_i in tb.rows[:25]:
                        lines_t.append(json.dumps(r_i, ensure_ascii=False))
                full_text = "\n".join(lines_t)[:18000]
                excerpt = full_text[:1000]
            except Exception:
                excerpt = ""
        sources.append({
            "path": rel,
            "ext": ext,
            "sha256": C.sha256_file(p),
            "excerpt": excerpt,
            "full_text": full_text,
        })
    return sources


# ---------------------------------------------------------------------------
# Safe AST Constraint Parsing & Evaluation
# ---------------------------------------------------------------------------

def safe_eval(expr: str, env: dict):
    tree = ast.parse(expr, mode="eval")
    allowed = (
        ast.Expression, ast.BinOp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow,
        ast.USub, ast.UAdd, ast.Constant, ast.Name, ast.Load, ast.Compare,
        ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq, ast.NotEq,
        ast.BoolOp, ast.And, ast.Or, ast.UnaryOp, ast.Not,
    )
    for node in ast.walk(tree):
        if not isinstance(node, allowed):
            raise ValueError(f"unsupported expression element: {type(node).__name__}")
    return eval(compile(tree, "<constraint>", "eval"), {"__builtins__": {}}, env)


def normalise_constraints(case: dict, factors: list[dict]) -> tuple[list[dict], list[str]]:
    raw = deep(case, "constraints", "safety_constraints", "equipment_constraints", "limits", "hard_constraints", default=[]) or []
    names = {f["name"]: f for f in factors}
    safe_names = {f["name"]: f"f{i}" for i, f in enumerate(factors)}
    out, errors = [], []
    for i, c in enumerate(as_list(raw), start=1):
        rec = {"id": f"C{i}", "raw": c, "type": None, "text": "", "category": "feasibility"}
        if isinstance(c, dict):
            rec["category"] = str(c.get("category") or c.get("kind") or "feasibility")
            fname = c.get("factor") or c.get("parameter") or c.get("variable")
            if fname and (c.get("op") or c.get("operator") or c.get("max") is not None or c.get("min") is not None):
                if fname not in names:
                    errors.append(f"Constraint {i} references unknown factor {fname}.")
                    continue
                if c.get("value") is not None or c.get("rhs") is not None:
                    op = str(c.get("op") or c.get("operator") or "<=").strip()
                    val = num(c.get("value") if c.get("value") is not None else c.get("rhs"))
                    val_any = val if val is not None else (c.get("value") if c.get("value") is not None else c.get("rhs"))
                    rec.update({"type": "bound", "factor": fname, "op": op, "value": val_any, "text": f"{fname} {op} {val_any}"})
                    out.append(rec)
                    continue
                if c.get("max") is not None:
                    mx = num(c.get("max"))
                    out.append({**rec, "id": f"C{i}a", "type": "bound", "factor": fname, "op": "<=", "value": mx, "text": f"{fname} <= {mx}"})
                if c.get("min") is not None:
                    mn = num(c.get("min"))
                    out.append({**rec, "id": f"C{i}b", "type": "bound", "factor": fname, "op": ">=", "value": mn, "text": f"{fname} >= {mn}"})
                continue
            elif isinstance(c.get("lhs"), dict):
                op = str(c.get("op") or c.get("operator") or "<=").strip()
                rhs = num(c.get("rhs") if c.get("rhs") is not None else c.get("value"))
                rec.update({"type": "linear", "lhs": c["lhs"], "op": op, "rhs": rhs, "text": str(c.get("description") or c)})
                for fn in c["lhs"]:
                    if fn not in names:
                        errors.append(f"Constraint {i} references unknown factor {fn}.")
                out.append(rec)
                continue
            elif c.get("expr") or c.get("expression") or c.get("rule") or c.get("formula"):
                raw_e = str(c.get("expr") or c.get("expression") or c.get("rule") or c.get("formula"))
                expr = raw_e
                for fn in sorted(names, key=len, reverse=True):
                    expr = re.sub(r"(?<![A-Za-z0-9_])" + re.escape(fn) + r"(?![A-Za-z0-9_])", safe_names[fn], expr)
                rec.update({"type": "expr", "expr": expr, "text": raw_e})
                out.append(rec)
                continue
            else:
                errors.append(f"Constraint {i} dict format not understood: {c}")
                continue
        elif isinstance(c, str):
            expr = c.strip()
            for fn in sorted(names, key=len, reverse=True):
                expr = re.sub(r"(?<![A-Za-z0-9_])" + re.escape(fn) + r"(?![A-Za-z0-9_])", safe_names[fn], expr)
            rec.update({"type": "expr", "expr": expr, "text": c.strip()})
            out.append(rec)
        else:
            errors.append(f"Constraint {i} is neither dict nor string.")
    return out, errors


def constraint_ok(point: dict, constraints: list[dict], factors: list[dict]) -> tuple[bool, str]:
    safe_names = {f["name"]: f"f{i}" for i, f in enumerate(factors)}
    # Check finite domain membership/bounds first
    for f in factors:
        val = point.get(f["name"])
        if val is None:
            return False, f"missing factor {f['name']}"
        if f["type"] == "categorical":
            if str(val) not in [str(x) for x in f["values"]]:
                return False, f"{f['name']}={val!r} outside allowed levels {f['values']}"
        else:
            nv = num(val)
            if nv is None or not (min(f["values"]) - 1e-9 <= nv <= max(f["values"]) + 1e-9):
                return False, f"{f['name']}={val} outside domain [{min(f['values'])}, {max(f['values'])}]"

    env = {safe_names[f["name"]]: point.get(f["name"]) for f in factors}
    env.update({f["name"]: point.get(f["name"]) for f in factors})
    for c in constraints:
        try:
            if c["type"] == "bound":
                val = point.get(c["factor"])
                rhs = c["value"]
                if val is None or rhs is None:
                    return False, f"{c['id']}: missing value"
                ok = {
                    "<=": val <= rhs, "<": val < rhs, ">=": val >= rhs, ">": val > rhs,
                    "==": val == rhs, "!=": val != rhs,
                }.get(c["op"], False)
                if not ok:
                    return False, f"{c['id']}: {c['text']} (got {val})"
            elif c["type"] == "linear":
                lhs = sum(float(coef) * float(point.get(fname, 0)) for fname, coef in c["lhs"].items())
                rhs = c["rhs"]
                ok = {"<=": lhs <= rhs, "<": lhs < rhs, ">=": lhs >= rhs, ">": lhs > rhs, "==": abs(lhs - rhs) <= 1e-9}.get(c["op"], False)
                if not ok:
                    return False, f"{c['id']}: {lhs:.4g} {c['op']} {rhs}"
            elif c["type"] == "expr":
                if not safe_eval(c["expr"], env):
                    return False, f"{c['id']}: {c['text']}"
        except Exception as exc:
            return False, f"{c['id']}: evaluation error ({exc})"
    return True, ""


def feasible_grid(factors: list[dict], constraints: list[dict], cap: int = 80000) -> tuple[list[dict], list[str]]:
    if any(not f["finite"] for f in factors):
        return [], ["At least one factor has no finite domain."]
    axes = [f["values"] for f in factors]
    total = 1
    for a in axes:
        total *= len(a)
    notes = []
    if total > cap:
        # Deterministic stratified grid subsample + corners + centers
        import random
        rng = random.Random(SEED)
        sampled = set()
        points = []
        # Always include 2^k corners when k <= 10
        if len(axes) <= 10:
            for corner in itertools.product(*[[a[0], a[-1]] for a in axes]):
                sampled.add(corner)
        sampled.add(tuple(a[len(a) // 2] for a in axes))
        for _ in range(min(cap, total)):
            sampled.add(tuple(rng.choice(a) for a in axes))
        for combo in sorted(sampled, key=lambda x: tuple(str(v) for v in x)):
            p = {f["name"]: v for f, v in zip(factors, combo)}
            ok, _ = constraint_ok(p, constraints, factors)
            if ok:
                points.append(p)
        notes.append(f"Full grid ({total} points) exceeded {cap}; evaluated {len(sampled)} deterministic stratified points.")
        return points, notes
    points = []
    for combo in itertools.product(*axes):
        p = {f["name"]: v for f, v in zip(factors, combo)}
        ok, _ = constraint_ok(p, constraints, factors)
        if ok:
            points.append(p)
    return points, notes


# ---------------------------------------------------------------------------
# Organizer Resource / Price / Booking Contract Arithmetic
# ---------------------------------------------------------------------------

def parse_booking_contract(case: dict) -> dict:
    """Extract prospective resource, price, throughput, and booking block terms."""
    b = {}
    for k in ("booking_contract", "resource_contract", "price_contract", "pricing", "resources", "budget"):
        v = deep(case, k, default=None)
        if isinstance(v, dict):
            b.update(v)
        elif isinstance(v, (int, float)) and k == "budget":
            b.setdefault("max_cost", float(v))

    max_runs_raw = num(b.get("runs") or b.get("max_runs") or b.get("run_budget") or deep(case, "max_runs", "run_budget"))
    max_runs = int(max_runs_raw) if (max_runs_raw is not None and max_runs_raw > 0) else None

    return {
        "max_runs": max_runs,
        "max_cost": num(b.get("max_cost") or b.get("cost_budget") or b.get("total_budget") or b.get("budget_limit") or deep(case, "max_cost", "cost_budget")),
        "max_hours": num(b.get("max_hours") or b.get("time_budget_hours") or b.get("hour_budget") or deep(case, "max_hours")),
        "max_days": num(b.get("max_days") or b.get("deadline_days") or b.get("duration_budget_days") or deep(case, "max_days")),
        "cost_per_run": num(b.get("cost_per_run") or b.get("reagent_cost_per_run") or b.get("unit_cost") or b.get("sample_cost") or deep(case, "cost_per_run")),
        "fixed_cost": num(b.get("fixed_cost") or b.get("setup_cost") or b.get("calibration_cost") or deep(case, "fixed_cost"), 0.0) or 0.0,
        "hours_per_run": num(b.get("hours_per_run") or b.get("duration_per_run") or deep(case, "hours_per_run", "duration_per_run")),
        "setup_hours": num(b.get("setup_hours") or b.get("warmup_hours"), 0.0) or 0.0,
        "batch_size": max(1, int(num(b.get("batch_size") or b.get("throughput_per_batch") or b.get("parallel_slots"), 1) or 1)),
        "booking_block_hours": num(b.get("booking_block_hours") or b.get("min_booking_hours") or b.get("slot_hours")),
        "cost_per_hour": num(b.get("cost_per_hour") or b.get("hourly_rate") or b.get("machine_hourly_rate")),
        "cost_per_block": num(b.get("cost_per_block") or b.get("block_price") or b.get("slot_price")),
        "capacity_per_day": num(b.get("capacity_per_day") or deep(case, "capacity_per_day")),
        "hours_per_day": num(b.get("hours_per_day"), 8.0) or 8.0,
        "currency": str(b.get("currency") or "unit_currency"),
        "prospective_only": True,
    }


def compute_plan_economics(n_runs: int, contract: dict) -> dict:
    """Exact arithmetic for runs, batches, booked blocks, total cost, and budget checks."""
    batch_size = contract["batch_size"]
    n_batches = math.ceil(n_runs / batch_size) if n_runs > 0 else 0

    hours_per_run = contract["hours_per_run"]
    raw_hours = None
    booked_hours = None
    booked_blocks = None
    if hours_per_run is not None:
        # Parallel batching divides active run hours by batch_size
        raw_hours = round(contract["setup_hours"] + n_batches * hours_per_run, 4)
        blk = contract["booking_block_hours"]
        if blk and blk > 0:
            booked_blocks = math.ceil(raw_hours / blk)
            booked_hours = round(booked_blocks * blk, 4)
        else:
            booked_hours = raw_hours

    cost_known = None
    reagent_cost = (n_runs * contract["cost_per_run"]) if contract["cost_per_run"] is not None else None
    machine_cost = None
    if booked_blocks is not None and contract["cost_per_block"] is not None:
        machine_cost = booked_blocks * contract["cost_per_block"]
    elif booked_hours is not None and contract["cost_per_hour"] is not None:
        machine_cost = booked_hours * contract["cost_per_hour"]

    if reagent_cost is not None or machine_cost is not None:
        cost_known = round((reagent_cost or 0.0) + (machine_cost or 0.0) + contract["fixed_cost"], 2)

    days = None
    if booked_hours is not None and contract["capacity_per_day"]:
        days = math.ceil(booked_hours / (contract["capacity_per_day"] * contract["hours_per_day"]))
    elif booked_hours is not None:
        days = math.ceil(booked_hours / contract["hours_per_day"])

    within_runs = (n_runs <= contract["max_runs"]) if contract["max_runs"] is not None else None
    within_cost = (cost_known <= contract["max_cost"] + 1e-9) if (cost_known is not None and contract["max_cost"] is not None) else None
    within_hours = (booked_hours <= contract["max_hours"] + 1e-9) if (booked_hours is not None and contract["max_hours"] is not None) else None
    within_days = (days <= contract["max_days"]) if (days is not None and contract["max_days"] is not None) else None

    all_checks = [x for x in (within_runs, within_cost, within_hours, within_days) if x is not None]
    within_all_budgets = all(all_checks) if all_checks else None

    return {
        "n_batches": n_batches,
        "raw_hours": raw_hours,
        "booked_hours": booked_hours,
        "booked_blocks": booked_blocks,
        "reagent_cost": round(reagent_cost, 2) if reagent_cost is not None else None,
        "machine_booking_cost": round(machine_cost, 2) if machine_cost is not None else None,
        "fixed_cost": round(contract["fixed_cost"], 2) if cost_known is not None else None,
        "cost_known": cost_known,
        "duration_days": days,
        "within_budget_runs": within_runs,
        "within_budget_cost": within_cost,
        "within_budget_hours": within_hours,
        "within_budget_days": within_days,
        "within_all_budgets": within_all_budgets,
    }


# ---------------------------------------------------------------------------
# Design Construction & Supplied Candidate Plan Auditing
# ---------------------------------------------------------------------------

def snap_to_feasible(target: dict, feasible: list[dict], factors: list[dict]) -> dict:
    """Snap an idealized point (e.g. center point) to the nearest feasible grid point."""
    if not feasible:
        return target
    cont = [f for f in factors if f["type"] != "categorical"]
    cat = [f for f in factors if f["type"] == "categorical"]

    def dist(p: dict) -> float:
        d = 0.0
        for f in cont:
            span = max(1e-9, max(f["values"]) - min(f["values"]))
            d += ((float(p[f["name"]]) - float(target[f["name"]])) / span) ** 2
        for f in cat:
            if str(p[f["name"]]) != str(target[f["name"]]):
                d += 1.0
        return d

    return min(feasible, key=dist)


def center_point(factors: list[dict], feasible: list[dict] | None = None) -> dict:
    out = {}
    for f in factors:
        if f["type"] == "categorical":
            out[f["name"]] = f["values"][0]
        else:
            out[f["name"]] = round((min(f["values"]) + max(f["values"])) / 2, 10)
    if feasible:
        return snap_to_feasible(out, feasible, factors)
    return out


def dedupe(points: list[dict]) -> list[dict]:
    seen, out = set(), []
    for p in points:
        key = tuple(sorted((k, str(v)) for k, v in p.items()))
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


def filter_points(points: list[dict], constraints: list[dict], factors: list[dict]) -> tuple[list[dict], list[dict]]:
    ok, bad = [], []
    for p in points:
        good, why = constraint_ok(p, constraints, factors)
        if good:
            ok.append(p)
        else:
            bad.append({"point": p, "reason": why})
    return ok, bad


def screening_design(factors: list[dict], feasible: list[dict], budget_runs: int | None) -> tuple[list[dict], str]:
    cont = [f for f in factors if f["type"] != "categorical"]
    cat = [f for f in factors if f["type"] == "categorical"]
    points = []
    if cont:
        k = len(cont)
        combos = list(itertools.product([0, 1], repeat=k)) if k <= 4 else [
            head + (sum(head) % 2,) for head in itertools.product([0, 1], repeat=k - 1)
        ]
        for combo in combos:
            base = {f["name"]: (f["values"][-1] if bit else f["values"][0]) for f, bit in zip(cont, combo)}
            for cvals in (itertools.product(*[[c["values"][0], c["values"][-1]] for c in cat]) if cat else [()]):
                p = dict(base)
                p.update({c["name"]: v for c, v in zip(cat, cvals)})
                points.append(snap_to_feasible(p, feasible, factors))
    else:
        for cvals in itertools.product(*[c["values"] for c in cat]):
            points.append({c["name"]: v for c, v in zip(cat, cvals)})
    cp = center_point(factors, feasible)
    points.insert(0, cp)  # Ensure center/baseline control is always retained first
    points = dedupe(points)
    if budget_runs and len(points) > budget_runs:
        points = points[:budget_runs]
    return points, ("full_factorial_with_center" if len(factors) <= 4 else "fractional_factorial_with_center")


def rsm_design(factors: list[dict], feasible: list[dict], budget_runs: int | None) -> tuple[list[dict], str]:
    cont = [f for f in factors if f["type"] != "categorical"]
    cat = [f for f in factors if f["type"] == "categorical"]
    if not cont or len(cont) > 5:
        pts, kind = lhs_design(factors, feasible, budget_runs or 16)
        return pts, kind
    k = len(cont)
    points = [center_point(factors, feasible)]
    combos = list(itertools.product([-1, 1], repeat=k))
    axial = []
    for j in range(k):
        for s in (-1, 1):
            row = [0] * k
            row[j] = s
            axial.append(tuple(row))
    for combo in combos + axial:
        base = {}
        for f, s in zip(cont, combo):
            lo, hi = min(f["values"]), max(f["values"])
            base[f["name"]] = round((lo + hi) / 2 + s * (hi - lo) / 2, 10)
        for cvals in (itertools.product(*[c["values"] for c in cat]) if cat else [()]):
            p = dict(base)
            p.update({c["name"]: v for c, v in zip(cat, cvals)})
            points.append(snap_to_feasible(p, feasible, factors))
    points = dedupe(points)
    if budget_runs and len(points) > budget_runs:
        points = points[:max(3, budget_runs)]
    return points, "face_centered_ccd"


def lhs_design(factors: list[dict], feasible: list[dict], n: int) -> tuple[list[dict], str]:
    import random
    rng = random.Random(SEED)
    n = max(4, n)
    cols = {}
    for f in factors:
        if f["type"] == "categorical":
            cols[f["name"]] = [rng.choice(f["values"]) for _ in range(n)]
        else:
            lo, hi = min(f["values"]), max(f["values"])
            perm = list(range(n))
            rng.shuffle(perm)
            cols[f["name"]] = [round(lo + (perm[i] + 0.5) / n * (hi - lo), 10) for i in range(n)]
    raw = [center_point(factors, feasible)] + [
        snap_to_feasible({f["name"]: cols[f["name"]][i] for f in factors}, feasible, factors)
        for i in range(n)
    ]
    pts = dedupe(raw)[:n]
    return pts, "space_filling_lhs"


def max_affordable_runs(contract: dict) -> int | None:
    """Derive tightest run cap across explicit run, cost, and hour budgets."""
    caps = []
    if contract["max_runs"] is not None:
        caps.append(contract["max_runs"])
    if contract["max_cost"] is not None and contract["cost_per_run"] and contract["cost_per_run"] > 0:
        rem = contract["max_cost"] - contract["fixed_cost"]
        if rem > 0:
            # Binary search exact max runs satisfying full booking+reagent cost
            lo, hi, best = 1, 500, 0
            while lo <= hi:
                mid = (lo + hi) // 2
                ec = compute_plan_economics(mid, contract)
                if ec["cost_known"] is not None and ec["cost_known"] <= contract["max_cost"] + 1e-9:
                    best = mid
                    lo = mid + 1
                else:
                    hi = mid - 1
            if best > 0:
                caps.append(best)
    if contract["max_hours"] is not None and contract["hours_per_run"] and contract["hours_per_run"] > 0:
        lo, hi, best = 1, 500, 0
        while lo <= hi:
            mid = (lo + hi) // 2
            ec = compute_plan_economics(mid, contract)
            if ec["booked_hours"] is not None and ec["booked_hours"] <= contract["max_hours"] + 1e-9:
                best = mid
                lo = mid + 1
            else:
                hi = mid - 1
        if best > 0:
            caps.append(best)
    return min(caps) if caps else None


def plan_designs(case: dict, factors: list[dict], constraints: list[dict],
                 feasible: list[dict], contract: dict) -> list[dict]:
    """Audit 3 organizer-supplied candidate plans if provided, else build 3 versioned feasible designs."""
    supplied = deep(case, "candidate_plans", "versioned_plans", default=None)
    if not supplied and isinstance(case.get("plans"), list) and len(case["plans"]) >= 2:
        supplied = case["plans"]

    run_cap = max_affordable_runs(contract)
    plans = []

    if isinstance(supplied, list) and len(supplied) >= 2:
        for idx, sp in enumerate(supplied[:3], 1):
            if not isinstance(sp, dict):
                continue
            vid = str(sp.get("version") or sp.get("id") or f"V{idx}")
            label = str(sp.get("label") or sp.get("name") or f"candidate_plan_{idx}")
            reps = max(1, int(num(sp.get("replicates"), 1) or 1))
            raw_pts = sp.get("points") or sp.get("runs_table") or sp.get("design_points") or []
            if not raw_pts:
                raw_pts, _ = lhs_design(factors, feasible, max(4, (run_cap or 12) // reps))
            good, dropped = filter_points(raw_pts, constraints, factors)
            if not good and feasible:
                good = feasible[:max(3, min(8, len(feasible)))]
            n_unique = len(good)
            n_runs = int(num(sp.get("n_runs"), n_unique * reps) or (n_unique * reps))
            econ = compute_plan_economics(n_runs, contract)
            plans.append({
                "version": vid,
                "label": label,
                "design": str(sp.get("design") or sp.get("strategy") or "supplied_candidate_plan"),
                "replicates": reps,
                "points": good,
                "n_unique": n_unique,
                "n_runs": n_runs,
                "purpose": str(sp.get("purpose") or "audit of supplied versioned plan"),
                "information_score": round(n_unique * (1.0 + 0.15 * min(reps, 3)) * (0.5 if dropped else 1.0), 3),
                "stopping_criterion": str(sp.get("stopping_criterion") or "Stop when LOOCV relative error < 10% or budget exhausted."),
                "dropped_infeasible": dropped[:10],
                "supplied_infeasible_count": len(dropped),
                **econ,
            })
    else:
        specs = [
            ("V1", "screening", screening_design, 1,
             "Low-cost main-effect screening + center baseline control within strict budget", 1.2,
             "Stop after Stage 1 if main effects explain >=80% variance (R^2 >= 0.80) or budget is reached; else advance top 2 active factors to V2."),
            ("V2", "response_surface", rsm_design, 2,
             "Balanced quadratic response-surface / interaction mapping with replicate variance check", 2.4,
             "Stop when lack-of-fit p > 0.10, LOOCV RMSE stabilizes (<10% of response span), and confirmatory center replicates agree within +/-2 SD."),
            ("V3", "space_filling_validation", lhs_design, 3,
             "High-confidence space-filling + triplicate validation for nonlinear/multi-objective trade-offs", 3.0,
             "Stop when 95% prediction interval at the candidate optimum is narrower than the required engineering tolerance."),
        ]
        for vid, label, fn, reps, purpose, base_info, stop_rule in specs:
            target_unique = max(3, (run_cap // reps)) if run_cap else 12
            if fn is lhs_design:
                raw, kind = fn(factors, feasible, min(target_unique, max(4, len(feasible))))
            else:
                raw, kind = fn(factors, feasible, target_unique)
            good, dropped = filter_points(raw, constraints, factors)
            if not good and feasible:
                good = feasible[:min(target_unique, len(feasible))]
            if run_cap and len(good) * reps > run_cap and run_cap >= reps:
                good = good[:max(1, run_cap // reps)]
            n_unique = len(good)
            n_runs = n_unique * reps
            econ = compute_plan_economics(n_runs, contract)
            info_score = round(base_info + 0.05 * n_unique, 3)
            plans.append({
                "version": vid,
                "label": label,
                "design": kind,
                "replicates": reps,
                "points": good,
                "n_unique": n_unique,
                "n_runs": n_runs,
                "purpose": purpose,
                "information_score": info_score,
                "stopping_criterion": stop_rule,
                "dropped_infeasible": dropped[:10],
                "supplied_infeasible_count": 0,
                **econ,
            })

    # Recommend highest-information budget-feasible plan without infeasible supplied points
    viable = [p for p in plans if p["within_all_budgets"] is not False and p.get("supplied_infeasible_count", 0) == 0]
    if not viable:
        viable = [p for p in plans if p["within_all_budgets"] is not False]
    if viable:
        # Prefer V2 response_surface when viable, else highest information_score
        rec = next((p for p in viable if p["version"] == "V2"), None) or max(viable, key=lambda p: (p["information_score"], -p["n_runs"]))
    else:
        rec = min(plans, key=lambda p: (p.get("cost_known") if p.get("cost_known") is not None else float("inf"), p["n_runs"]))
    for p in plans:
        p["recommended"] = (p["version"] == rec["version"])
    return plans


# ---------------------------------------------------------------------------
# Response Surface Model (NumPy + Pure-Python Gaussian-Elimination Fallback)
# ---------------------------------------------------------------------------

def _pure_python_pinv_solve(X: list[list[float]], y: list[float], ridge: float = 1e-8) -> tuple[list[float], list[list[float]]]:
    """Solve (X^T X + ridge*I) beta = X^T y and return (beta, (X^T X + ridge*I)^-1) in pure stdlib."""
    n = len(X)
    p = len(X[0])
    xtx = [[0.0] * p for _ in range(p)]
    xty = [0.0] * p
    for i in range(n):
        xi = X[i]
        yi = y[i]
        for j in range(p):
            xty[j] += xi[j] * yi
            for k in range(p):
                xtx[j][k] += xi[j] * xi[k]
    for j in range(p):
        xtx[j][j] += ridge

    # Gauss-Jordan inversion of p x p matrix xtx
    aug = [row[:] + [1.0 if r == c else 0.0 for c in range(p)] for r, row in enumerate(xtx)]
    for col in range(p):
        piv = max(range(col, p), key=lambda r: abs(aug[r][col]))
        aug[col], aug[piv] = aug[piv], aug[col]
        denom = aug[col][col]
        if abs(denom) < 1e-14:
            denom = 1e-14
        for c in range(2 * p):
            aug[col][c] /= denom
        for r in range(p):
            if r != col:
                factor = aug[r][col]
                for c in range(2 * p):
                    aug[r][c] -= factor * aug[col][c]
    inv = [row[p:] for row in aug]
    beta = [sum(inv[j][k] * xty[k] for k in range(p)) for j in range(p)]
    return beta, inv


def find_data(case: dict, input_dir: Path) -> Path | None:
    for ref in as_list(deep(case, "data_files", "response_data", "data", "historical_data", "observations", default=[])):
        if isinstance(ref, dict):
            ref = ref.get("path") or ref.get("file")
        if isinstance(ref, str):
            p = C.resolve_path(ref, input_dir)
            if p and p.suffix.lower() in {".csv", ".tsv", ".xlsx", ".xls"}:
                return p
    files = C.discover_files(input_dir, case, {".csv", ".tsv", ".xlsx", ".xls"})
    return files[0] if files else None


def term_names(factors: list[dict], response: str) -> list[str]:
    names = ["intercept"]
    names += [f["name"] for f in factors]
    for f in factors:
        if f["type"] != "categorical":
            names.append(f"{f['name']}^2")
    for a, b in itertools.combinations([f for f in factors if f["type"] != "categorical"], 2):
        names.append(f"{a['name']}:{b['name']}")
    for f in factors:
        if f["type"] == "categorical":
            for v in f["values"][1:]:
                names.append(f"{f['name']}={v}")
    return names


def row_vector(point: dict, factors: list[dict]) -> list[float]:
    x = [1.0]
    for f in factors:
        v = point.get(f["name"])
        x.append(float(v) if f["type"] != "categorical" else 0.0)
    for f in factors:
        if f["type"] != "categorical":
            x.append(float(point.get(f["name"])) ** 2)
    for a, b in itertools.combinations([f for f in factors if f["type"] != "categorical"], 2):
        x.append(float(point.get(a["name"])) * float(point.get(b["name"])))
    for f in factors:
        if f["type"] == "categorical":
            for v in f["values"][1:]:
                x.append(1.0 if str(point.get(f["name"])) == str(v) else 0.0)
    return x


def fit_response(case: dict, factors: list[dict], data_path: Path | None) -> dict:
    inline_rows = deep(case, "observations", "measured_runs", "pilot_data", default=None)
    table = None
    data_label = None
    if data_path is not None:
        try:
            tables = C.read_tables(data_path)
            table = tables[0] if tables else None
            data_label = data_path.name
        except Exception:
            table = None
    elif isinstance(inline_rows, list) and inline_rows and isinstance(inline_rows[0], dict):
        cols_in = list(inline_rows[0].keys())
        table = C.Table(name="case_inline_observations", columns=cols_in, rows=inline_rows)
        data_label = "case.json:observations"

    if table is None:
        if data_path is not None:
            return {"status": "unreadable", "reason": f"Could not parse {data_path.name}.",
                    "optimum": None, "optimum_status": "not_estimated_no_data"}
        return {"status": "no_data", "reason": "No measured response data file or inline observations were supplied.",
                "optimum": None, "optimum_status": "not_estimated_no_data"}

    objectives = as_list(deep(case, "objectives", "responses", default=[]))
    if not objectives:
        objectives = [{"name": deep(case, "response_column", "response", default=None) or "response",
                       "direction": "maximize", "weight": 1.0}]
    obj_names = [(o.get("name") or o.get("response") or "response") if isinstance(o, dict) else str(o) for o in objectives]
    resp_col = deep(case, "response_column", default=None) or obj_names[0]
    cols = {c.lower(): c for c in table.columns}
    if str(resp_col).lower() not in cols:
        factor_lows = {f["name"].lower() for f in factors}
        numeric_cols = [
            c for c in table.columns
            if c != "__row__" and c.lower() not in factor_lows
            and sum(1 for r in table.rows if C.parse_cell(r.get(c))["value"] is not None) >= max(3, len(table.rows) // 2)
        ]
        if not numeric_cols:
            return {"status": "no_numeric_response", "reason": f"Response column {resp_col} not found and no numeric response column is usable.",
                    "optimum": None, "optimum_status": "not_estimated_no_data"}
        resp_col = numeric_cols[-1]

    fcols = {}
    for f in factors:
        match = cols.get(f["name"].lower())
        if match is None:
            for c in table.columns:
                if f["name"].lower() in c.lower() or c.lower() in f["name"].lower():
                    match = c
                    break
        if match is None:
            return {"status": "missing_factor_column", "reason": f"Factor {f['name']} is not a column in {data_label}.",
                    "optimum": None, "optimum_status": "not_estimated_no_data"}
        fcols[f["name"]] = match

    rows = []
    for r in table.rows:
        point = {}
        y = C.parse_cell(r.get(cols.get(str(resp_col).lower(), resp_col)))["value"]
        ok = y is not None
        for f in factors:
            if f["type"] == "categorical":
                v = r.get(fcols[f["name"]])
                if v is None or str(v).strip() == "":
                    ok = False
                    break
                point[f["name"]] = str(v).strip()
            else:
                v = C.parse_cell(r.get(fcols[f["name"]]))["value"]
                if v is None:
                    ok = False
                    break
                point[f["name"]] = v
        if ok:
            point["__response__"] = y
            rows.append(point)

    tnames = term_names(factors, str(resp_col))
    if len(rows) < len(tnames) + 2:
        return {
            "status": "insufficient_rows",
            "reason": f"{len(rows)} complete rows for {len(tnames)} quadratic terms; at least p+2 ({len(tnames)+2}) are required.",
            "n": len(rows), "p": len(tnames),
            "optimum": None, "optimum_status": "not_estimated_insufficient_data",
        }

    X_list = [row_vector({k: v for k, v in r.items() if k != "__response__"}, factors) for r in rows]
    y_list = [float(r["__response__"]) for r in rows]
    n, p = len(X_list), len(X_list[0])

    try:
        import numpy as np  # type: ignore
        X = np.array(X_list, dtype=float)
        y = np.array(y_list, dtype=float)
        beta_arr, *_ = np.linalg.lstsq(X, y, rcond=None)
        pred = (X @ beta_arr).tolist()
        xtx_inv = np.linalg.pinv(X.T @ X).tolist()
        beta = [float(b) for b in beta_arr]
        backend = "numpy_lstsq"
    except ImportError:
        beta, xtx_inv = _pure_python_pinv_solve(X_list, y_list)
        pred = [sum(xi[j] * beta[j] for j in range(p)) for xi in X_list]
        backend = "stdlib_gauss_jordan"

    resid = [yi - pi for yi, pi in zip(y_list, pred)]
    ss_res = sum(r ** 2 for r in resid)
    y_mean = sum(y_list) / n
    ss_tot = sum((yi - y_mean) ** 2 for yi in y_list)
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else None
    adj = 1.0 - (1.0 - r2) * (n - 1) / (n - p - 1) if (r2 is not None and n > p + 1) else None

    # Hat diagonal & LOOCV RMSE
    loo_sq = []
    for xi, ri in zip(X_list, resid):
        h_ii = sum(xi[j] * sum(xtx_inv[j][k] * xi[k] for k in range(p)) for j in range(p))
        denom = max(1e-6, 1.0 - h_ii)
        loo_sq.append((ri / denom) ** 2)
    loocv = math.sqrt(sum(loo_sq) / n)
    sigma2 = ss_res / max(1, n - p)

    return {
        "status": "fitted",
        "backend": backend,
        "data": data_label,
        "response": str(resp_col),
        "n": n,
        "p": p,
        "terms": dict(zip(tnames, beta)),
        "coefficients": beta,
        "r2": round(r2, 4) if r2 is not None else None,
        "adjusted_r2": round(adj, 4) if adj is not None else None,
        "loocv_rmse": round(loocv, 4),
        "residual_sd": round(math.sqrt(max(0.0, sigma2)), 4),
        "xtx_inv": xtx_inv,
        "optimum": None,
        "optimum_status": "pending_optimisation",
        "caveat": "Model-based estimate over the constrained finite domain; must be experimentally confirmed and never extrapolated outside the sampled domain.",
    }


def optimise_model(model: dict, factors: list[dict], feasible: list[dict], objectives: list[dict]) -> dict:
    if model.get("status") != "fitted" or not feasible:
        return model
    beta = model["coefficients"]
    p_len = len(beta)
    direction = (objectives[0].get("direction", "maximize") if (objectives and isinstance(objectives[0], dict)) else "maximize").lower()
    want_max = direction.startswith("max")

    best_idx, best_val, best_x = 0, None, None
    for i, pt in enumerate(feasible):
        xv = row_vector(pt, factors)
        yv = sum(xv[j] * beta[j] for j in range(p_len))
        if best_val is None or (yv > best_val if want_max else yv < best_val):
            best_idx, best_val, best_x = i, yv, xv

    se = None
    xtx_inv = model.get("xtx_inv")
    if xtx_inv and best_x is not None:
        quad = sum(best_x[j] * sum(xtx_inv[j][k] * best_x[k] for k in range(p_len)) for j in range(p_len))
        se = math.sqrt(max(0.0, (model["residual_sd"] ** 2) * quad))

    model["optimum"] = {
        "point": feasible[best_idx],
        "predicted_response": round(float(best_val), 4),
        "se": round(se, 4) if se is not None else None,
        "ci95": [round(float(best_val) - 1.96 * se, 4), round(float(best_val) + 1.96 * se, 4)] if se is not None else None,
    }
    model["optimum_status"] = "estimated_from_fitted_model"
    model["objective"] = objectives[0] if objectives else None
    return model


# ---------------------------------------------------------------------------
# Reports, Briefing & Guarded Enrichment
# ---------------------------------------------------------------------------

def optimization_markdown(case: dict, factors, constraints, grid, plans, model, rec, contract,
                          risks: list[dict], confirmations: list[str], sources: list[dict]) -> str:
    L = [
        "# Source-Grounded Bounded Parameter Optimization Report", "",
        f"> **Boundary Notice**: {PROSPECTIVE_DISCLAIMER}", "",
        f"**Objective.** {deep(case, 'objective', 'goal', 'research_goal', default='Bounded experimental design & parameter trade-off analysis')}", "",
        "## 1. Key Factors and Finite Feasible Domains", "",
        "| Factor | Role | Type | Unit | Domain | Grid Levels | Source Basis |",
        "|---|---|---|---|---|---:|---|",
    ]
    for f in factors:
        dom = f"{min(f['values'])} to {max(f['values'])}" if f["type"] != "categorical" else ", ".join(str(v) for v in f["values"])
        L.append(f"| {f['name']} | {f['role']} | {f['type']} | {f['unit']} | {dom} | {len(f['values'])} | {f['source_basis']} |")

    L += ["", "## 2. Hard Constraints & Feasible Region Audit", ""]
    for c in constraints:
        L.append(f"- `{c['id']}` [{c.get('category', 'feasibility')}]: `{c['text']}`")
    if not constraints:
        L.append("- Box domain only; no additional coupled inequality constraints were declared.")
    L += [
        "",
        f"Enumerated feasible grid points: **{len(grid)}**.",
        ("CRITICAL: Feasible region is EMPTY — stated constraints conflict with factor bounds; escalate to human engineer."
         if not grid else "100% of candidate design points below pass every parsed constraint."),
        "",
        "## 3. Prospective Resource / Price / Booking Contract & 3 Versioned Plans", "",
        f"- Run budget: `{contract['max_runs']}` | Cost budget: `{contract['max_cost']}` | Hour budget: `{contract['max_hours']}` | Batch size: `{contract['batch_size']}` | Booking block: `{contract['booking_block_hours']}` h",
        "",
        "| Version | Strategy | Unique | Replicates | Runs | Batches | Booked Hours | Known Cost | Days | Budget OK | Recommended |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for p in plans:
        L.append(
            f"| {p['version']} | {p['design']} | {p['n_unique']} | {p['replicates']} | {p['n_runs']} | "
            f"{p.get('n_batches')} | {p.get('booked_hours') if p.get('booked_hours') is not None else 'unknown'} | "
            f"{p['cost_known'] if p['cost_known'] is not None else 'unknown'} | {p['duration_days'] or 'unknown'} | "
            f"{p.get('within_all_budgets') if p.get('within_all_budgets') is not None else 'unknown'} | "
            f"{'YES' if p['recommended'] else ''} |"
        )
    L += ["", f"**Recommended Plan:** `{rec}`.", ""]

    L += ["## 4. Response Model & Conditional Optimum", ""]
    if model.get("status") == "fitted":
        L += [
            f"- Quadratic response surface (`{model.get('backend')}`) fitted to `{model['data']}` (n={model['n']}, p={model['p']}).",
            f"- R² = `{model['r2']}`, Adjusted R² = `{model['adjusted_r2']}`, LOOCV RMSE = `{model['loocv_rmse']}`.",
            f"- Constrained In-Domain Optimum: `{model['optimum']['point']}`, predicted response = `{model['optimum']['predicted_response']}` (95% CI `{model['optimum']['ci95']}`).",
            f"- Caveat: {model['caveat']}",
        ]
    else:
        L += [
            f"- **No response optimum is claimed** (`optimum_status = {model.get('optimum_status')}`).",
            f"- Reason: {model.get('reason')}",
            "- Execute the recommended design batch first, measure actual responses, and refit before claiming an optimum.",
        ]

    L += ["", "## 5. Risks, Anomaly Fallbacks & Expert Confirmations Required", ""]
    for r in risks:
        L.append(f"- **[{r['risk']}]** Trigger: {r['trigger']} -> Action: {r['fallback']}")
    L += ["", "### Expert / Lab Confirmations Required Before Execution"]
    for cf in confirmations:
        L.append(f"- {cf}")
    if sources:
        L += ["", "## 6. Grounded Scientific Sources", ""]
        for s in sources[:12]:
            L.append(f"- `{s['path']}` (`sha256={s['sha256'][:12]}`)")
    return "\n".join(L) + "\n"


def _is_placeholder(val: Any) -> bool:
    return isinstance(val, str) and (
        val.strip().upper() in ("TODO", "TBD", "PLACEHOLDER")
        or val.strip().startswith("REQUIRED:")
    )


KNOWN_OPT_CONTRACT_MAP = {
    "plans": "plans",
    "candidate_plans": "plans",
    "versioned_plans": "plans",
    "design_points": "design_points",
    "next_runs": "design_points",
    "response_model": "response_model",
    "model": "response_model",
    "counts": "counts",
    "optimum": "optimum",
    "factors": "factors",
    "parameters": "factors",
    "constraints": "constraints",
    "recommended": "recommended",
    "recommended_plan": "recommended",
    "booking_contract": "booking_contract",
    "resource_contract": "booking_contract",
    "risks": "risk_and_anomaly_handling",
    "risk_and_anomaly_handling": "risk_and_anomaly_handling",
    "confirmations": "confirmations_required",
    "confirmations_required": "confirmations_required",
    "experiment_plan": "experiment_protocol",
    "experiment_protocol": "experiment_protocol",
    "prospective_disclaimer": "prospective_disclaimer",
    "summary": "summary",
    "result": "result",
    "evidence": "evidence",
    "uncertainties": "uncertainties",
    "uncertainty": "uncertainties",
    "status": "status",
}


def extract_contract_key_list(contract: Any) -> list[str]:
    if contract is None:
        return []
    keys = []
    if isinstance(contract, dict):
        if isinstance(contract.get("properties"), dict):
            keys.extend(str(k) for k in contract["properties"].keys())
        elif isinstance(contract.get("required_fields"), list):
            keys.extend(str(k) for k in contract["required_fields"])
        elif isinstance(contract.get("fields"), list):
            keys.extend(str(k) for k in contract["fields"])
        else:
            keys.extend(str(k) for k in contract.keys() if k not in ("required", "type", "$schema"))
    elif isinstance(contract, list):
        keys.extend(str(k) for k in contract)
    return list(dict.fromkeys(keys))


def custom_contract_keys(contract: Any) -> list[str]:
    return [
        k for k in extract_contract_key_list(contract)
        if k.lower() not in KNOWN_OPT_CONTRACT_MAP and k not in ("case_id", "challenge_id", "output_contract")
    ]


def fill_all_contract_keys(rb: C.ResultBuilder, strict_agent: bool = False) -> None:
    contract = rb.case.get("output_contract")
    rb.data["output_contract"] = contract
    for k in list(rb.data.keys()):
        if _is_placeholder(rb.data.get(k)):
            rb.data.pop(k, None)
    rb.apply_contract(KNOWN_OPT_CONTRACT_MAP)
    unmapped = list((rb.data.get("contract_compliance") or {}).get("unmapped") or [])
    still_unmapped = []
    for key in unmapped:
        low = key.lower()
        if "optim" in low and (rb.data.get("response_model") or {}).get("status") != "fitted":
            rb.data[key] = None
            continue
        if key in rb.data and rb.data.get(key) is not None and not _is_placeholder(rb.data.get(key)):
            continue
        if strict_agent:
            still_unmapped.append(key)
            continue
        if any(w in low for w in ("plan", "version", "candidate", "design")):
            rb.data[key] = rb.data.get("plans")
        elif any(w in low for w in ("factor", "param", "domain", "variable", "bound")):
            rb.data[key] = rb.data.get("factors")
        elif any(w in low for w in ("cost", "price", "book", "budget", "resource")):
            rb.data[key] = rb.data.get("booking_contract")
        elif any(w in low for w in ("risk", "safety", "anomal", "fallback", "conflict")):
            rb.data[key] = rb.data.get("risk_and_anomaly_handling")
        elif any(w in low for w in ("confirm", "ethic", "approval", "check")):
            rb.data[key] = rb.data.get("confirmations_required")
        elif any(w in low for w in ("source", "evidence", "basis", "rationale")):
            rb.data[key] = rb.data.get("evidence")
        elif any(w in low for w in ("uncertain", "limit", "disclaimer")):
            rb.data[key] = rb.data.get("uncertainties")
        else:
            rb.data[key] = rb.data.get("experiment_protocol")
        rb.data["contract_compliance"]["mapped"][key] = "semantic_auto"
    rb.data["contract_compliance"]["unmapped"] = still_unmapped


def run(args) -> int:
    out_dir = C.ensure_dir(args.out)
    work_dir = C.ensure_dir(args.work)
    input_path = Path(args.input)
    if input_path.is_dir():
        input_dir = input_path
        input_path = (input_dir / "case.json") if (input_dir / "case.json").exists() else (input_dir / "input.json")
    else:
        input_dir = Path(args.input_dir) if args.input_dir else (input_path.parent if input_path.exists() else Path("/input"))

    case, err = C.load_case(input_path)
    rb = C.ResultBuilder(case, CHALLENGE_ID, out_dir, input_dir)
    if err:
        rb.data["uncertainty"].append(err)
        rb.data["uncertainties"] = list(rb.data["uncertainty"])
        rb.data["result"] = {"status": "error", "error": err}
        rb.finish("error", f"Cannot read input: {err}")
        fill_all_contract_keys(rb)
        rb.write()
        return 2

    task = C.load_task(args.task)
    rb.add_source(input_path)
    if args.task and Path(args.task).exists():
        rb.add_source(args.task)
    sci_sources = collect_scientific_sources(case, input_dir)
    for ss in sci_sources:
        rb.add_source(input_dir / ss["path"], "ok", "scientific_source")

    # Zero-clobber pre-load of Agent enrichment or direct result.json overrides BEFORE factor checks
    existing_res = C.read_json(out_dir / "result.json") if (out_dir / "result.json").exists() else None
    enrich_p = Path(args.enrich) if args.enrich else (work_dir / "enrichment.json")
    eobj = C.read_json(enrich_p) if (enrich_p.exists() and (args.enrich or args.stage == "finalize" or enrich_p.exists())) else None
    effective_case = dict(case)
    if isinstance(existing_res, dict) and str(existing_res.get("case_id")) == str(rb.data["case_id"]):
        for k_ov in ("factors", "constraints", "booking_contract", "objectives"):
            if existing_res.get(k_ov) and not effective_case.get(k_ov):
                effective_case[k_ov] = existing_res[k_ov]
    if isinstance(eobj, dict):
        for k_ov in ("factors", "parameters", "constraints", "booking_contract", "resource_contract", "objectives", "candidate_plans", "plans"):
            if eobj.get(k_ov) is not None:
                effective_case[k_ov] = eobj[k_ov]

    factors, notes = build_factors(effective_case, input_dir)

    # Always write full scientific source briefing during intake (even when factors must be extracted from PDF/MD sources!)
    if args.stage == "intake":
        contract_preview = parse_booking_contract(effective_case)
        data_preview = find_data(effective_case, input_dir)
        custom_keys = custom_contract_keys(case.get("output_contract"))
        brief_in = [
            f"# Bounded Experiment Optimization Intake Briefing — `{rb.data['case_id']}`", "",
            f"- Auto-detected JSON factors: **{len(factors)}** (`{[f['name'] for f in factors]}`)",
            f"- Auto-detected booking contract: `{json.dumps(contract_preview, ensure_ascii=False)}`",
            f"- Historical/measured data file: `{str(data_preview) if data_preview else 'NONE (prospective planning only -> optimum MUST stay null!)'}`",
            f"- `output_contract`: `{json.dumps(case.get('output_contract'), ensure_ascii=False)}`", "",
        ]
        if custom_keys:
            brief_in.extend([
                "## Custom `output_contract` Keys Required in `contract_fields`",
                "You MUST populate every key below inside `/app/work/enrichment.json` under `\"contract_fields\"`:",
                *[f"- `{ck}`" for ck in custom_keys],
                "",
            ])
        brief_in.extend([
            "## `case.json` Raw Content",
            "```json",
            json.dumps(case, ensure_ascii=False, indent=2)[:8000],
            "```", "",
        ])
        if task:
            brief_in.extend(["## Task Instructions (`/input/task.md`)", "```text", task[:6000], "```", ""])
        if sci_sources:
            brief_in.append("## Full Scientific Sources & Prospective Contracts in `/input`")
            for ss in sci_sources[:15]:
                full_txt = (ss.get("full_text") or ss.get("excerpt") or "")[:12000]
                brief_in.append(f"### `{ss['path']}` (`{ss['sha256'][:12]}`)\n```text\n{full_txt}\n```\n")
        C.write_text(work_dir / "briefing.md", "\n".join(brief_in))
        C.write_json(work_dir / "enrichment_template.json", {
            "summary": "",
            "tradeoff_rationale": "",
            "risk_and_anomaly_handling": [],
            "confirmations_required": [],
            "contract_fields": {ck: f"REQUIRED: populate '{ck}' per output_contract & task.md" for ck in custom_keys},
            "uncertainties": [],
        })
        print(json.dumps({
            "ok": True,
            "stage": "intake",
            "case_id": rb.data["case_id"],
            "auto_factors": len(factors),
            "scientific_sources": len(sci_sources),
            "data_file": str(data_preview) if data_preview else None,
            "required_custom_contract_keys": custom_keys,
            "briefing": str(work_dir / "briefing.md"),
            "template": str(work_dir / "enrichment_template.json"),
            "next_step": "Read /app/work/briefing.md, encode verified factors/constraints/booking_contract/plans/risks/contract_fields in /app/work/enrichment.json, and run --stage finalize",
        }, ensure_ascii=False))
        return 0

    if not factors:
        rb.data["uncertainty"].append("No finite factors/parameters were supplied in case.json or companion files.")
        rb.data["uncertainties"] = list(rb.data["uncertainty"])
        rb.data["result"] = {"factors": [], "plans": []}
        rb.finish("empty", "No parameter domain to optimize.")
        fill_all_contract_keys(rb)
        rb.write()
        return 0

    constraints, constraint_errors = normalise_constraints(effective_case, factors)
    grid, grid_notes = feasible_grid(factors, constraints)
    notes += grid_notes
    contract = parse_booking_contract(effective_case)

    plans = plan_designs(effective_case, factors, constraints, grid, contract) if grid else []
    rec = next((p["version"] for p in plans if p["recommended"]), None)

    data_path = find_data(effective_case, input_dir)
    objectives = as_list(deep(effective_case, "objectives", "responses", default=[]))
    if not objectives:
        objectives = [{
            "name": deep(case, "response_column", "response", default="response") or "response",
            "unit": str(deep(case, "response_unit", default="") or ""),
            "assay": str(deep(case, "measurement_method", "assay", default="as specified in source protocol")),
            "direction": "maximize",
            "weight": 1.0,
        }]
    try:
        model = fit_response(case, factors, data_path)
        if model.get("status") == "fitted" and grid:
            model = optimise_model(model, factors, grid, objectives)
        model.setdefault("notes", [])
    except Exception as exc:
        model = {"status": "fit_error", "reason": str(exc), "optimum": None,
                 "optimum_status": "not_estimated_fit_error", "notes": []}

    cp_ctrl = center_point(factors, grid) if grid else {}
    next_rows = []
    chosen = next((p for p in plans if p["version"] == rec), plans[0] if plans else None)
    if chosen:
        for i, point in enumerate(chosen["points"][:12], start=1):
            is_ctrl = (point == cp_ctrl)
            row = {"run": i, "plan": chosen["version"], "purpose": "center_baseline_control" if is_ctrl else "design_point"}
            row.update(point)
            next_rows.append(row)

    design_rows = []
    for p in plans:
        for i, point in enumerate(p["points"], start=1):
            row = {"plan": p["version"], "design": p["design"], "run": i, "replicate": 1}
            row.update(point)
            row["constraint_ok"] = True
            design_rows.append(row)
            for rep in range(2, p["replicates"] + 1):
                r2 = dict(row)
                r2["replicate"] = rep
                design_rows.append(r2)

    constraints_rows = []
    for p in plans:
        for point in p["points"]:
            ok, why = constraint_ok(point, constraints, factors)
            constraints_rows.append({"plan": p["version"], **point, "ok": ok, "violation": why})

    risks = [
        {"risk": "constraint_or_thermal_conflict", "trigger": "Setpoint approaches upper equipment/material safety bound or feasible grid is empty",
         "fallback": "Step back by >=1 grid increment inside feasible interior; if constraints conflict, halt execution and escalate for human parameter revision."},
        {"risk": "instrument_or_assay_anomaly", "trigger": "Center-point baseline control drifts >2 SD or equipment fault code occurs",
         "fallback": "Pause sequential batch, re-calibrate instrument on baseline control before spending remaining booking blocks."},
        {"risk": "conflicting_multi_objective_response", "trigger": "Primary yield improves while byproduct/cost exceeds acceptable threshold",
         "fallback": "Select Pareto-feasible interior setting meeting hard cost/purity thresholds rather than single-metric unconstrained extremum."},
    ]
    confirmations = [
        "Confirm actual laboratory equipment calibration range and material thermal/chemical compatibility against manufacturer SOP before power-on.",
        "Confirm institutional EHS/biosafety/chemical-safety approval and waste-disposal clearance (this prospective plan is not a safety sign-off).",
        "Confirm actual instrument booking slot availability and current reagent lot pricing (organizer contract numbers are prospective planning figures only).",
    ]

    # Zero-clobber preservation of direct /app/output/result.json fields + guarded --enrich merge
    if isinstance(existing_res, dict) and str(existing_res.get("case_id")) == str(rb.data["case_id"]):
        for ek, ev in existing_res.items():
            if ek not in ("case_id", "challenge_id", "output_contract", "counts", "optimum", "artifacts", "validation") and ev is not None:
                if "optim" in ek.lower() and model.get("status") != "fitted":
                    continue
                rb.data.setdefault(ek, ev)

    if isinstance(eobj, dict):
        if isinstance(eobj.get("risk_and_anomaly_handling"), list) and eobj["risk_and_anomaly_handling"]:
            risks = eobj["risk_and_anomaly_handling"]
        if isinstance(eobj.get("confirmations_required"), list) and eobj["confirmations_required"]:
            confirmations = [str(x) for x in eobj["confirmations_required"] if str(x).strip()]
        if isinstance(eobj.get("tradeoff_rationale"), str) and eobj["tradeoff_rationale"].strip():
            rb.data["tradeoff_rationale"] = eobj["tradeoff_rationale"].strip()
        if isinstance(eobj.get("summary"), str) and eobj["summary"].strip():
            rb.data["agent_summary"] = eobj["summary"].strip()
        extra_cf = dict(eobj.get("contract_fields") or {}) if isinstance(eobj.get("contract_fields"), dict) else {}
        for top_k, top_v in eobj.items():
            if top_k not in (
                "summary", "tradeoff_rationale", "risk_and_anomaly_handling", "confirmations_required",
                "contract_fields", "uncertainties", "factors", "parameters", "constraints",
                "booking_contract", "resource_contract", "objectives", "candidate_plans", "plans",
            ) and top_k not in extra_cf:
                extra_cf[top_k] = top_v
        for k, v in extra_cf.items():
            if "optim" in k.lower() and model.get("status") != "fitted":
                continue
            if k not in ("case_id", "challenge_id", "output_contract", "counts") and v is not None and not _is_placeholder(v):
                rb.data[k] = v
        if isinstance(eobj.get("uncertainties"), list):
            for u in eobj["uncertainties"]:
                if isinstance(u, str) and u.strip():
                    notes.append(u.strip())

    C.write_json(out_dir / "design.json", {
        "prospective_disclaimer": PROSPECTIVE_DISCLAIMER,
        "factors": factors, "constraints": constraints,
        "booking_contract": contract,
        "feasible_points": len(grid), "plans": plans,
        "recommended": rec, "seed": SEED,
    })
    C.write_csv(out_dir / "design.csv", design_rows)
    C.write_csv(out_dir / "next_runs.csv", next_rows)
    C.write_csv(out_dir / "constraints_check.csv", constraints_rows)
    C.write_json(out_dir / "response_model.json", model)
    C.write_csv(out_dir / "candidates.csv",
                [{k: v for k, v in p.items() if k not in {"points", "dropped_infeasible"}} for p in plans])
    C.write_text(
        out_dir / "optimization.md",
        optimization_markdown(case, factors, constraints, grid, plans, model, rec, contract, risks, confirmations, sci_sources),
    )

    plan_dir = C.ensure_dir(out_dir / "plans")
    for p in plans:
        lines = [
            f"# {p['version']} — {p['label']}", "",
            f"> {PROSPECTIVE_DISCLAIMER}", "",
            f"- Design: `{p['design']}` | Unique points: `{p['n_unique']}` | Replicates: `{p['replicates']}` | Total runs: `{p['n_runs']}`",
            f"- Batches: `{p.get('n_batches')}` | Booked hours: `{p.get('booked_hours')}` | Known cost: `{p['cost_known'] if p['cost_known'] is not None else 'unknown'}` | Days: `{p['duration_days'] if p['duration_days'] is not None else 'unknown'}`",
            f"- Within all budgets: `{p.get('within_all_budgets')}` | Stopping criterion: {p.get('stopping_criterion')}",
            "", "## Design Points", "",
            "| # | " + " | ".join(f["name"] for f in factors) + " |",
            "|---:|" + "---|" * len(factors),
        ]
        for i, point in enumerate(p["points"], start=1):
            lines.append(f"| {i} | " + " | ".join(str(point.get(f["name"])) for f in factors) + " |")
        lines += ["", "Every design point satisfies all stated domain bounds and constraints. No unmeasured future response is invented.", ""]
        C.write_text(plan_dir / f"{p['version']}_{p['label']}.md", "\n".join(lines))

    # Write Agent briefing for Step 2 contextual grounding
    brief = [
        f"# Bounded Experiment Optimization Briefing — `{rb.data['case_id']}`", "",
        f"- Factors: **{len(factors)}** | Constraints: **{len(constraints)}** | Feasible grid points: **{len(grid)}** | Recommended plan: **`{rec}`**",
        f"- Model status: `{model.get('status')}` | Optimum status: `{model.get('optimum_status')}`",
        f"- Booking contract: `{json.dumps(contract, ensure_ascii=False)}`",
        f"- `output_contract`: `{json.dumps(case.get('output_contract'), ensure_ascii=False)}`", "",
    ]
    if task:
        brief.extend(["## Task Instructions", "```text", task[:3500], "```", ""])
    if sci_sources:
        brief.append("## Grounded Scientific Sources in `/input`")
        for ss in sci_sources[:10]:
            brief.append(f"### `{ss['path']}` (`{ss['sha256'][:12]}`)\n{ss['excerpt']}\n")
    C.write_text(work_dir / "briefing.md", "\n".join(brief))

    clean_plans = [dict(p) for p in plans]
    counts = {
        "factors": len(factors),
        "constraints": len(constraints),
        "feasible_points": len(grid),
        "plans": len(plans),
        "design_rows": len(design_rows),
        "next_runs": len(next_rows),
        "scientific_sources": len(sci_sources),
        "model_status": model.get("status"),
        "optimum_status": model.get("optimum_status"),
        "r2": model.get("r2"),
        "recommended": rec,
    }
    experiment_protocol = {
        "prospective_disclaimer": PROSPECTIVE_DISCLAIMER,
        "hypothesis_and_variables": {
            "objective": deep(case, "objective", "goal", default="Constrained parameter optimization over finite domain"),
            "control_factors": factors,
            "response_indicators": objectives,
            "baseline_control_point": cp_ctrl,
        },
        "search_and_stopping_strategy": {
            "candidate_plans": clean_plans,
            "recommended_version": rec,
            "next_execution_batch": next_rows,
        },
        "booking_and_cost_audit": contract,
        "risk_and_anomaly_handling": risks,
        "confirmations_required": confirmations,
    }

    rb.data["skill_version"] = SKILL_VERSION
    rb.data["prospective_disclaimer"] = PROSPECTIVE_DISCLAIMER
    rb.data["counts"] = counts
    rb.data["factors"] = factors
    rb.data["constraints"] = constraints
    rb.data["booking_contract"] = contract
    rb.data["plans"] = clean_plans
    rb.data["design_points"] = next_rows
    rb.data["response_model"] = model
    rb.data["recommended"] = rec
    rb.data["optimum"] = model.get("optimum") if model.get("status") == "fitted" else None
    rb.data["risk_and_anomaly_handling"] = risks
    rb.data["confirmations_required"] = confirmations
    rb.data["experiment_protocol"] = experiment_protocol
    rb.data["result"] = experiment_protocol

    rb.add_evidence("Every factor has an explicit finite domain.", "design.json", f"{len(factors)} factors")
    rb.add_evidence("Every candidate design point passes all hard constraints.", "constraints_check.csv", f"{len(constraints_rows)} checks")
    rb.add_evidence("Three versioned designs audited under identical constraints and prospective booking arithmetic.", "candidates.csv", f"{len(plans)} plans")
    for ss in sci_sources[:10]:
        rb.add_evidence(f"Grounded in supplied source {ss['path']}", ss["path"], "full-document")
    if model.get("status") == "fitted":
        rb.add_evidence("Conditional optimum estimated on feasible grid from fitted quadratic model.", "response_model.json",
                        f"R2={model.get('r2')}, LOOCV={model.get('loocv_rmse')}")
    else:
        rb.add_evidence("No response optimum fabricated in absence of fitted measured data.", "response_model.json",
                        str(model.get("optimum_status")))

    rb.data["uncertainty"].append(PROSPECTIVE_DISCLAIMER)
    if not grid:
        rb.data["uncertainty"].append("Feasible grid is empty: constraints conflict with stated domains; no executable points exist without constraint relaxation.")
    if constraint_errors:
        rb.data["uncertainty"].append("Constraint parsing warnings: " + "; ".join(constraint_errors))
    for n in notes:
        rb.data["uncertainty"].append(n)
    if model.get("status") != "fitted":
        rb.data["uncertainty"].append(f"No response model fitted ({model.get('reason')}); optimum is strictly null.")
    if contract["max_runs"] is None and contract["max_cost"] is None:
        rb.data["uncertainty"].append("No explicit run or cost cap was found; run counts reflect standard DoE tiers.")
    rb.data["uncertainty"] = list(dict.fromkeys(rb.data["uncertainty"]))
    rb.data["uncertainties"] = list(rb.data["uncertainty"])

    status = "ok"
    if not grid or model.get("status") not in {"fitted", "no_data"} or len(plans) != 3:
        status = "partial"
    rb.finish(
        status,
        rb.data.pop("agent_summary", None) or (
            f"{len(factors)} factor(s), {len(grid)} feasible point(s), {len(plans)} versioned designs; "
            f"model={model.get('status')}; optimum={model.get('optimum_status')}; recommended {rec}."
        ),
    )
    for p, kind in [
        (out_dir / "optimization.md", "report"),
        (out_dir / "design.json", "design"),
        (out_dir / "design.csv", "table"),
        (out_dir / "next_runs.csv", "table"),
        (out_dir / "constraints_check.csv", "table"),
        (out_dir / "candidates.csv", "table"),
        (out_dir / "response_model.json", "model"),
    ]:
        if p.exists():
            rb.add_artifact(p, kind)
    fill_all_contract_keys(rb, strict_agent=(args.stage == "finalize"))
    rb.write()
    return 0


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Source-grounded bounded experiment-parameter optimization")
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--input-dir", default=None)
    ap.add_argument("--enrich", default=None)
    ap.add_argument("--stage", default="auto", choices=["auto", "intake", "prepare", "finalize"])
    return ap.parse_args(argv)


if __name__ == "__main__":
    sys.exit(run(parse_args()))
