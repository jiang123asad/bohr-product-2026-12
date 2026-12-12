#!/usr/bin/env python3
"""Bounded experiment-parameter optimization Skill.

Builds a finite feasible domain from stated factor ranges and constraints,
compares three versioned designs (screening, response-surface/LHS, validation),
and only reports an optimum when response data support a fitted model. Without
data it returns a design and a next-experiment batch, never a predicted optimum.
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

CHALLENGE_ID = "challenge-ec02b694"
SEED = 20261212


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


# --------------------------------------------------------------------------- #
# finite domains
# --------------------------------------------------------------------------- #


def factor_values(f: dict, notes: list[str]) -> list:
    levels = f.get("levels") or f.get("values")
    if isinstance(levels, list) and levels:
        vals = []
        for v in levels:
            pv = num(v)
            vals.append(pv if pv is not None else str(v))
        return list(dict.fromkeys(vals))
    lo, hi = num(f.get("min")), num(f.get("max"))
    step = num(f.get("step"))
    if lo is None or hi is None or lo >= hi:
        notes.append(f"Factor {f.get('name')} has no finite min/max or levels.")
        return []
    if step is None or step <= 0:
        step = (hi - lo) / 4.0
        notes.append(f"Factor {f.get('name')} had no step; 5 equally spaced levels were used as a design choice.")
    vals, x = [], lo
    while x <= hi + 1e-9 and len(vals) < 200:
        vals.append(round(x, 10))
        x += step
    if vals and abs(vals[-1] - hi) > 1e-9:
        vals.append(hi)
    return vals


def build_factors(case: dict) -> tuple[list[dict], list[str]]:
    notes = []
    factors = []
    for f in as_list(deep(case, "factors", "parameters", "inputs", default=[])):
        if not isinstance(f, dict):
            f = {"name": str(f)}
        name = f.get("name") or f.get("factor") or f"factor_{len(factors)+1}"
        ftype = (f.get("type") or ("categorical" if f.get("levels") else "continuous")).lower()
        vals = factor_values({**f, "type": ftype}, notes)
        factors.append({"name": name, "type": ftype, "unit": f.get("unit") or "",
                        "min": num(f.get("min")), "max": num(f.get("max")),
                        "step": num(f.get("step")), "levels": vals,
                        "values": vals, "finite": bool(vals),
                        "role": f.get("role") or "factor"})
    return factors, notes


def safe_eval(expr: str, env: dict):
    tree = ast.parse(expr, mode="eval")
    allowed = (ast.Expression, ast.BinOp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow,
               ast.USub, ast.UAdd, ast.Constant, ast.Name, ast.Load, ast.Compare,
               ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq, ast.NotEq, ast.BoolOp, ast.And, ast.Or)
    for node in ast.walk(tree):
        if not isinstance(node, allowed):
            raise ValueError(f"unsupported expression element: {type(node).__name__}")
    return eval(compile(tree, "<constraint>", "eval"), {"__builtins__": {}}, env)


def normalise_constraints(case: dict, factors: list[dict]) -> tuple[list[dict], list[str]]:
    raw = deep(case, "constraints", "limits", default=[]) or []
    names = {f["name"]: f for f in factors}
    safe_names = {f["name"]: f"f{i}" for i, f in enumerate(factors)}
    out, errors = [], []
    for i, c in enumerate(as_list(raw), start=1):
        rec = {"id": f"C{i}", "raw": c, "type": None, "text": ""}
        if isinstance(c, dict):
            if c.get("factor"):
                fname = c["factor"]
                if fname not in names:
                    errors.append(f"Constraint {i} references unknown factor {fname}.")
                    continue
                rec.update({"type": "bound", "factor": fname, "op": c.get("op") or "<=",
                            "value": num(c.get("value")), "text": f"{fname} {c.get('op') or '<='} {c.get('value')}"})
            elif c.get("lhs"):
                rec.update({"type": "linear", "lhs": c["lhs"], "op": c.get("op") or "<=",
                            "rhs": num(c.get("rhs")), "text": str(c)})
                for fname in c["lhs"]:
                    if fname not in names:
                        errors.append(f"Constraint {i} references unknown factor {fname}.")
            elif c.get("expr"):
                expr = str(c["expr"])
                for fname in sorted(names, key=len, reverse=True):
                    expr = re.sub(r"\b" + re.escape(fname) + r"\b", safe_names[fname], expr)
                rec.update({"type": "expr", "expr": expr, "text": str(c["expr"])})
            else:
                errors.append(f"Constraint {i} is not understood: {c}")
                continue
        elif isinstance(c, str):
            expr = c
            for fname in sorted(names, key=len, reverse=True):
                expr = re.sub(r"\b" + re.escape(fname) + r"\b", safe_names[fname], expr)
            rec.update({"type": "expr", "expr": expr, "text": c})
        else:
            errors.append(f"Constraint {i} is not a dict or string.")
            continue
        out.append(rec)
    return out, errors


def constraint_ok(point: dict, constraints: list[dict], factors: list[dict]) -> tuple[bool, str]:
    safe_names = {f["name"]: f"f{i}" for i, f in enumerate(factors)}
    env = {safe_names[f["name"]]: point.get(f["name"]) for f in factors}
    env.update({f["name"]: point.get(f["name"]) for f in factors})
    for c in constraints:
        try:
            if c["type"] == "bound":
                val = point.get(c["factor"])
                rhs = c["value"]
                if val is None or rhs is None:
                    return False, f"{c['id']}: missing value"
                ok = {"<=": val <= rhs, "<": val < rhs, ">=": val >= rhs, ">": val > rhs,
                      "==": val == rhs, "!=": val != rhs}.get(c["op"], False)
                if not ok:
                    return False, f"{c['id']}: {c['text']} (value {val})"
            elif c["type"] == "linear":
                lhs = sum(float(coef) * point.get(fname, 0) for fname, coef in c["lhs"].items())
                rhs = c["rhs"]
                ok = {"<=": lhs <= rhs, "<": lhs < rhs, ">=": lhs >= rhs, ">": lhs > rhs}.get(c["op"], False)
                if not ok:
                    return False, f"{c['id']}: {lhs:.4g} {c['op']} {rhs}"
            elif c["type"] == "expr":
                if not safe_eval(c["expr"], env):
                    return False, f"{c['id']}: {c['text']}"
        except Exception as exc:
            return False, f"{c['id']}: evaluation error {exc}"
    return True, ""


def feasible_grid(factors: list[dict], constraints: list[dict], cap=50000) -> tuple[list[dict], list[str]]:
    if any(not f["finite"] for f in factors):
        return [], ["At least one factor has no finite domain."]
    axes = [f["values"] for f in factors]
    total = 1
    for a in axes:
        total *= len(a)
        if total > cap:
            return [], [f"Full grid would exceed {cap} points; the domain is finite but too large to enumerate."]
    points = []
    for combo in itertools.product(*axes):
        p = {f["name"]: v for f, v in zip(factors, combo)}
        ok, why = constraint_ok(p, constraints, factors)
        if ok:
            points.append(p)
    return points, []


# --------------------------------------------------------------------------- #
# designs
# --------------------------------------------------------------------------- #


def center_point(factors: list[dict]) -> dict:
    out = {}
    for f in factors:
        if f["type"] == "categorical":
            out[f["name"]] = f["values"][0]
        else:
            out[f["name"]] = round((min(f["values"]) + max(f["values"])) / 2, 10)
    return out


def screening_design(factors: list[dict], budget_runs: int | None) -> tuple[list[dict], str]:
    cont = [f for f in factors if f["type"] != "categorical"]
    cat = [f for f in factors if f["type"] == "categorical"]
    points = []
    if cont:
        k = len(cont)
        if k <= 4:
            combos = list(itertools.product([0, 1], repeat=k))
        else:
            combos = []
            for head in itertools.product([0, 1], repeat=k - 1):
                last = sum(head) % 2
                combos.append(head + (last,))
        for combo in combos:
            base = {f["name"]: (f["values"][-1] if bit else f["values"][0]) for f, bit in zip(cont, combo)}
            for cvals in itertools.product(*[[c["values"][0], c["values"][-1]] for c in cat]) if cat else [()]:
                p = dict(base)
                p.update({c["name"]: v for c, v in zip(cat, cvals)})
                points.append(p)
    else:
        for cvals in itertools.product(*[c["values"] for c in cat]):
            points.append({c["name"]: v for c, v in zip(cat, cvals)})
    points.append(center_point(factors))
    points = dedupe(points)
    if budget_runs and len(points) > budget_runs:
        points = points[:budget_runs]
    return points, "full_factorial" if len(factors) <= 4 else "fractional_factorial"


def rsm_design(factors: list[dict], budget_runs: int | None) -> tuple[list[dict], str]:
    cont = [f for f in factors if f["type"] != "categorical"]
    cat = [f for f in factors if f["type"] == "categorical"]
    if not cont or len(cont) > 5:
        pts, kind = lhs_design(factors, budget_runs or 20)
        return pts, "lhs_" + kind
    k = len(cont)
    points = []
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
        for cvals in itertools.product(*[c["values"] for c in cat]) if cat else [()]:
            p = dict(base)
            p.update({c["name"]: v for c, v in zip(cat, cvals)})
            points.append(p)
    for _ in range(3):
        points.append(center_point(factors))
    points = dedupe(points)
    if budget_runs and len(points) > budget_runs:
        # keep factorial corners, then centers/axial
        points = points[:max(3, budget_runs)]
    return points, "face_centered_ccd"


def lhs_design(factors: list[dict], n: int) -> tuple[list[dict], str]:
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
            cols[f["name"]] = [round(lo + (perm[i] + rng.random()) / n * (hi - lo), 10) for i in range(n)]
    return [{f["name"]: cols[f["name"]][i] for f in factors} for i in range(n)], "latin_hypercube"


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


def plan_designs(factors: list[dict], constraints: list[dict], budget_runs: int | None,
                 cost_per_run: float | None, fixed_cost: float, hours_per_run: float | None,
                 capacity_per_day: float | None) -> list[dict]:
    specs = [
        ("V1", "screening", screening_design, 1, "main effects; minimum runs", 1.0),
        ("V2", "response_surface", rsm_design, 2, "curvature and two-factor interactions", 2.2),
        ("V3", "validation", rsm_design, 3, "model validation and replication at the optimum/center", 3.0),
    ]
    plans = []
    for vid, label, fn, reps, purpose, info in specs:
        raw, kind = fn(factors, (budget_runs // reps) if budget_runs else None)
        good, dropped = filter_points(raw, constraints, factors)
        n_unique = len(good)
        n_runs = n_unique * reps
        if budget_runs and n_runs > budget_runs:
            keep = max(1, budget_runs // reps)
            good = good[:keep]
            n_unique = len(good)
            n_runs = n_unique * reps
        cost = (n_runs * cost_per_run + fixed_cost) if cost_per_run is not None else None
        days = math.ceil((n_runs * hours_per_run) / (capacity_per_day * 8)) if (hours_per_run and capacity_per_day) else None
        plans.append({"version": vid, "label": label, "design": kind, "replicates": reps,
                      "points": good, "n_unique": n_unique, "n_runs": n_runs,
                      "purpose": purpose, "information_score": info,
                      "cost_known": round(cost, 2) if cost is not None else None,
                      "duration_days": days,
                      "within_budget_runs": (n_runs <= budget_runs) if budget_runs is not None else None,
                      "dropped_infeasible": dropped[:10]})
    # recommendation: V2 if it fits, otherwise V1 if it fits, otherwise the smallest overrun
    viable = [p for p in plans if p["within_budget_runs"] is not False]
    rec = next((p for p in viable if p["version"] == "V2"), None) or (viable[0] if viable else min(plans, key=lambda p: p["n_runs"]))
    for p in plans:
        p["recommended"] = p["version"] == rec["version"]
    return plans


# --------------------------------------------------------------------------- #
# response model
# --------------------------------------------------------------------------- #


def find_data(case: dict, input_dir: Path) -> Path | None:
    for ref in as_list(deep(case, "data_files", "data", "historical_data", default=[])):
        if isinstance(ref, dict):
            ref = ref.get("path") or ref.get("file")
        if isinstance(ref, str):
            p = C.resolve_path(ref, input_dir)
            if p and p.suffix.lower() in {".csv", ".xlsx", ".xls"}:
                return p
    files = C.discover_files(input_dir, case, {".csv", ".xlsx", ".xls"})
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
                x.append(1.0 if point.get(f["name"]) == v else 0.0)
    return x


def load_table(path: Path) -> C.Table | None:
    try:
        tables = C.read_tables(path)
        return tables[0] if tables else None
    except Exception:
        return None


def fit_response(case: dict, factors: list[dict], data_path: Path | None) -> dict:
    import numpy as np
    if data_path is None:        return {"status": "no_data", "reason": "No response data file was supplied.",
                "optimum": None, "optimum_status": "not_estimated_no_data"}
    table = load_table(data_path)
    if table is None:
        return {"status": "unreadable", "reason": f"Could not parse {data_path.name}.",
                "optimum": None, "optimum_status": "not_estimated_no_data"}
    objectives = as_list(deep(case, "objectives", "responses", default=[]))
    if not objectives:
        objectives = [{"name": deep(case, "response_column", "response", default=None) or "response",
                       "direction": "maximize", "weight": 1.0}]
    obj_names = []
    for o in objectives:
        if isinstance(o, dict):
            obj_names.append(o.get("name") or o.get("response") or "response")
        else:
            obj_names.append(str(o))
    resp_col = deep(case, "response_column", default=None) or obj_names[0]
    cols = {c.lower(): c for c in table.columns}
    if str(resp_col).lower() not in cols:
        numeric_cols = [c for c in table.columns if c != "__row__" and
                        sum(1 for r in table.rows if C.parse_cell(r.get(c))["value"] is not None) >= max(3, len(table.rows) // 2)]
        if not numeric_cols:
            return {"status": "no_numeric_response", "reason": f"Response column {resp_col} not found and no numeric column is usable.",
                    "optimum": None, "optimum_status": "not_estimated_no_data"}
        resp_col = numeric_cols[-1]
    # factor columns
    fcols = {}
    for f in factors:
        match = cols.get(f["name"].lower())
        if match is None:
            for c in table.columns:
                if f["name"].lower() in c.lower() or c.lower() in f["name"].lower():
                    match = c
                    break
        if match is None:
            return {"status": "missing_factor_column", "reason": f"Factor {f['name']} is not a column in {data_path.name}.",
                    "optimum": None, "optimum_status": "not_estimated_no_data"}
        fcols[f["name"]] = match
    rows = []
    for r in table.rows:
        point, y = {}, C.parse_cell(r.get(cols.get(str(resp_col).lower(), resp_col)))["value"]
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
    if len(rows) < len(term_names(factors, str(resp_col))) + 2:
        return {"status": "insufficient_rows",
                "reason": f"{len(rows)} complete rows for {len(term_names(factors, str(resp_col)))} model terms; at least p+2 are required.",
                "n": len(rows), "p": len(term_names(factors, str(resp_col))),
                "optimum": None, "optimum_status": "not_estimated_insufficient_data"}
    X = np.array([row_vector({k: v for k, v in r.items() if k != "__response__"}, factors) for r in rows], dtype=float)
    y = np.array([r["__response__"] for r in rows], dtype=float)
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    pred = X @ beta
    resid = y - pred
    ss_res = float((resid ** 2).sum())
    ss_tot = float(((y - y.mean()) ** 2).sum())
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else None
    n, p = X.shape
    adj = 1 - (1 - r2) * (n - 1) / (n - p - 1) if (r2 is not None and n > p + 1) else None
    try:
        xtx_inv = np.linalg.pinv(X.T @ X)
        h = np.einsum("ij,jk,ik->i", X, xtx_inv, X)
        loo = resid / np.clip(1 - h, 1e-9, None)
        loocv = float(np.sqrt((loo ** 2).mean()))
    except Exception:
        xtx_inv, loocv = None, None
    sigma2 = ss_res / max(1, n - p)
    terms = dict(zip(term_names(factors, str(resp_col)), [float(b) for b in beta]))
    return {"status": "fitted", "data": data_path.name, "response": str(resp_col),
            "n": n, "p": p, "terms": terms, "coefficients": [float(b) for b in beta],
            "r2": round(r2, 4) if r2 is not None else None,
            "adjusted_r2": round(adj, 4) if adj is not None else None,
            "loocv_rmse": round(loocv, 4) if loocv is not None else None,
            "residual_sd": round(math.sqrt(max(0, sigma2)), 4),
            "xtx_inv": xtx_inv.tolist() if xtx_inv is not None else None,
            "optimum": None, "optimum_status": "pending_optimisation",
            "caveat": "Model-based estimate from the supplied data; extrapolation outside the sampled domain is not allowed."}


def optimise_model(model: dict, factors: list[dict], feasible: list[dict], objectives: list[dict]) -> dict:
    if model.get("status") != "fitted":
        return model
    import numpy as np
    Xf = np.array([row_vector(p, factors) for p in feasible], dtype=float)
    beta = np.array(model["coefficients"], dtype=float)
    preds = Xf @ beta
    weights = []
    for o in objectives:
        weights.append(float(o.get("weight", 1.0)) if isinstance(o, dict) else 1.0)
    if not weights:
        weights = [1.0]
    if len(weights) == 1:
        direction = (objectives[0].get("direction", "maximize") if isinstance(objectives[0], dict) else "maximize").lower()
        idx = int(np.argmax(preds) if direction.startswith("max") else np.argmin(preds))
    else:
        # weighted desirability on the same grid (single-response model only)
        norm = (preds - preds.min()) / (preds.max() - preds.min()) if preds.max() > preds.min() else np.zeros_like(preds)
        direction = (objectives[0].get("direction", "maximize") if isinstance(objectives[0], dict) else "maximize").lower()
        des = norm if direction.startswith("max") else 1 - norm
        idx = int(np.argmax(des))
    best = feasible[idx]
    pred = float(preds[idx])
    se = None
    if model.get("xtx_inv"):
        x = Xf[idx]
        var = model["residual_sd"] ** 2 * float(x @ np.array(model["xtx_inv"]) @ x)
        se = math.sqrt(max(0, var))
    model["optimum"] = {"point": best, "predicted_response": round(pred, 4),
                        "se": round(se, 4) if se is not None else None,
                        "ci95": [round(pred - 1.96 * se, 4), round(pred + 1.96 * se, 4)] if se is not None else None}
    model["optimum_status"] = "estimated_from_fitted_model"
    model["objective"] = objectives[0] if objectives else None
    return model


# --------------------------------------------------------------------------- #
# reports
# --------------------------------------------------------------------------- #


def optimization_markdown(case: dict, factors, constraints, grid, plans, model, rec, budget) -> str:
    L = ["# Bounded parameter optimization", "",
         f"**Objective.** {deep(case, 'objective', 'goal', default='TO CONFIRM')}", ""]
    L += ["## 1. Factors and finite domains", "",
          "| Factor | Type | Unit | Domain | Levels |", "|---|---|---|---:|---:|"]
    for f in factors:
        dom = f"{min(f['values'])} to {max(f['values'])}" if f["type"] != "categorical" else ", ".join(str(v) for v in f["values"])
        L.append(f"| {f['name']} | {f['type']} | {f['unit']} | {dom} | {len(f['values'])} |")
    L += ["", "## 2. Constraints and feasible region", ""]
    for c in constraints:
        L.append(f"- `{c['text']}`")
    if not constraints:
        L.append("- No constraints were supplied; the box domain is the feasible region.")
    L += ["", f"Feasible grid points: **{len(grid)}**. " +
          ("The grid is empty: the constraints conflict with the stated domains; no design point can satisfy them." if not grid else
           "Every design point below was checked against these constraints."), ""]
    L += ["## 3. Three versioned designs", "",
          "| Version | Design | Unique points | Runs | Replicates | Purpose | Known cost | Days | Within run budget | Recommended |",
          "|---|---|---:|---:|---:|---|---:|---:|---|---|"]
    for p in plans:
        L.append(f"| {p['version']} | {p['design']} | {p['n_unique']} | {p['n_runs']} | {p['replicates']} | {p['purpose']} | "
                 f"{p['cost_known'] if p['cost_known'] is not None else 'unknown'} | {p['duration_days'] or 'unknown'} | "
                 f"{p['within_budget_runs'] if p['within_budget_runs'] is not None else 'unknown'} | {'YES' if p['recommended'] else ''} |")
    L += ["", f"**Recommended design:** {rec}. Selection rule: prefer the response-surface design if it fits the run budget; otherwise the screening design; never exceed the stated run budget without saying so.", ""]
    L += ["## 4. Response model and optimum", ""]
    if model.get("status") == "fitted":
        L += [f"- Model: quadratic response surface fitted to `{model['data']}` (n={model['n']}, p={model['p']}).",
              f"- R² = {model['r2']}; adjusted R² = {model['adjusted_r2']}; LOOCV RMSE = {model['loocv_rmse']}.",
              f"- Optimum (model-based, constrained): **{model['optimum']['point']}**, predicted response "
              f"**{model['optimum']['predicted_response']}** (95% CI {model['optimum']['ci95']}).",
              f"- Caveat: {model['caveat']}"]
    else:
        L += [f"- **No optimum is reported.** Status: `{model.get('optimum_status')}`.",
              f"- Reason: {model.get('reason') or 'no response data/model'}.",
              "- The design below is the next experiment; a predicted optimum requires fitted response data inside the feasible domain."]
    L += ["", "## 5. Recommended next experiment", ""]
    next_plan = next((p for p in plans if p["version"] == rec), plans[0] if plans else None)
    if next_plan:
        L += [f"- Run the first **{min(8, next_plan['n_runs'])}** points of {next_plan['version']} ({next_plan['design']}), including at least one centre point.",
              "- Measure the response with the stated assay and units; record run order, batch and raw file.",
              "- Stop and refit after the first batch; do not extrapolate outside the finite domains.",
              "- If the observed response is outside the model's support, add a lack-of-fit point rather than moving outside the domain."]
    L += ["", "## 6. Assumptions and limits", ""]
    for n in (model.get("notes") or []):
        L.append(f"- {n}")
    L += ["- Factor ranges and constraints are planning inputs from the case; they are not equipment certifications.",
          "- A design point is not a measured result. No response value is invented for unmeasured points.",
          "- Model-based optima are conditional on the fitted model, the sampled domain and the stated constraints.",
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

    factors, notes = build_factors(case)
    if not factors:
        rb.data["uncertainty"].append("No factors/parameters were supplied.")
        rb.finish("empty", "No parameter domain to optimize.")
        rb.apply_contract({})
        rb.write()
        return 0
    constraints, constraint_errors = normalise_constraints(case, factors)
    grid, grid_notes = feasible_grid(factors, constraints)
    notes += grid_notes
    budget = deep(case, "budget", default={}) or {}
    if not isinstance(budget, dict):
        budget = {"total": num(budget)}
    budget_runs = int(num(budget.get("runs") or budget.get("max_runs") or deep(case, "max_runs"), 0)) or None
    cost_per_run = num(budget.get("cost_per_run") or deep(case, "cost_per_run"))
    fixed_cost = num(budget.get("fixed_cost") or deep(case, "fixed_cost"), 0) or 0
    hours_per_run = num(budget.get("hours_per_run") or deep(case, "hours_per_run"))
    capacity = num(budget.get("capacity_per_day") or deep(case, "capacity_per_day"))

    plans = plan_designs(factors, constraints, budget_runs, cost_per_run, fixed_cost, hours_per_run, capacity) if grid else []
    rec = next((p["version"] for p in plans if p["recommended"]), None)

    data_path = find_data(case, input_dir)
    objectives = as_list(deep(case, "objectives", "responses", default=[]))
    if not objectives:
        objectives = [{"name": deep(case, "response_column", "response", default="response") or "response",
                       "direction": "maximize", "weight": 1.0}]
    try:
        model = fit_response(case, factors, data_path)
        if model.get("status") == "fitted" and grid:
            model = optimise_model(model, factors, grid, objectives)
        model.setdefault("notes", [])
    except ImportError:
        model = {"status": "missing_numpy", "reason": "numpy is not installed; no model fit.",
                 "optimum": None, "optimum_status": "not_estimated_missing_dependency", "notes": []}
    except Exception as exc:
        model = {"status": "fit_error", "reason": str(exc), "optimum": None,
                 "optimum_status": "not_estimated_fit_error", "notes": []}

    # next runs
    next_rows = []
    chosen = next((p for p in plans if p["version"] == rec), plans[0] if plans else None)
    if chosen:
        for i, point in enumerate(chosen["points"][:8], start=1):
            row = {"run": i, "plan": chosen["version"], "purpose": "design point"}
            row.update(point)
            if model.get("status") == "fitted" and model.get("optimum"):
                row["note"] = "include centre point" if point == center_point(factors) else "design point"
            next_rows.append(row)

    # design table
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

    C.write_json(out_dir / "design.json", {"factors": factors, "constraints": constraints,
                                           "feasible_points": len(grid), "plans": plans,
                                           "recommended": rec, "seed": SEED})
    C.write_csv(out_dir / "design.csv", design_rows)
    C.write_csv(out_dir / "next_runs.csv", next_rows)
    C.write_csv(out_dir / "constraints_check.csv", constraints_rows)
    C.write_json(out_dir / "response_model.json", model)
    C.write_csv(out_dir / "candidates.csv",
                [{k: v for k, v in p.items() if k not in {"points", "dropped_infeasible"}} for p in plans])
    C.write_text(out_dir / "optimization.md", optimization_markdown(case, factors, constraints, grid, plans, model, rec, budget))
    plan_dir = C.ensure_dir(out_dir / "plans")
    for p in plans:
        lines = [f"# {p['version']} — {p['label']}", "",
                 f"- Design: {p['design']}; unique points: {p['n_unique']}; runs: {p['n_runs']}; replicates: {p['replicates']}",
                 f"- Purpose: {p['purpose']}", f"- Known cost: {p['cost_known'] if p['cost_known'] is not None else 'unknown'}",
                 f"- Duration: {p['duration_days'] if p['duration_days'] is not None else 'unknown'} days",
                 f"- Within run budget: {p['within_budget_runs'] if p['within_budget_runs'] is not None else 'unknown'}",
                 "", "## Design points", "",
                 "| # | " + " | ".join(f["name"] for f in factors) + " |",
                 "|---:|" + "---|" * len(factors)]
        for i, point in enumerate(p["points"], start=1):
            lines.append(f"| {i} | " + " | ".join(str(point.get(f["name"])) for f in factors) + " |")
        lines += ["", "All points satisfy the stated constraints. No response is predicted for these points until data are measured and a model is fitted.", ""]
        C.write_text(plan_dir / f"{p['version']}_{p['label']}.md", "\n".join(lines))

    counts = {"factors": len(factors), "constraints": len(constraints), "feasible_points": len(grid),
              "plans": len(plans), "design_rows": len(design_rows), "next_runs": len(next_rows),
              "model_status": model.get("status"), "optimum_status": model.get("optimum_status"),
              "r2": model.get("r2"), "recommended": rec}
    rb.data["counts"] = counts
    rb.data["factors"] = factors
    rb.data["constraints"] = constraints
    rb.data["plans"] = [{k: v for k, v in p.items() if k != "points"} for p in plans]
    rb.data["design_points"] = next_rows
    rb.data["response_model"] = model
    rb.data["recommended"] = rec
    rb.data["optimum"] = model.get("optimum")

    rb.add_evidence("Every factor has a finite domain.", "design.json", f"{len(factors)} factors")
    rb.add_evidence("Every design point was checked against the constraints.", "constraints_check.csv",
                    f"{len(constraints_rows)} checks")
    rb.add_evidence("Three versioned designs are compared under the same constraints.", "candidates.csv", f"{len(plans)} plans")
    if model.get("status") == "fitted":
        rb.add_evidence("The optimum is conditional on the fitted response model.", "response_model.json",
                        f"R2={model.get('r2')}, LOOCV={model.get('loocv_rmse')}")
    else:
        rb.add_evidence("No optimum was reported without response data.", "response_model.json",
                        str(model.get("optimum_status")))

    if not grid:
        rb.data["uncertainty"].append("The feasible grid is empty: constraints conflict with the stated domains. No design or optimum is proposed.")
    if constraint_errors:
        rb.data["uncertainty"].append("Constraint parsing issues: " + "; ".join(constraint_errors))
    for n in notes:
        rb.data["uncertainty"].append(n)
    if model.get("status") != "fitted":
        rb.data["uncertainty"].append("No response model was fitted (" + str(model.get("reason")) + "); the optimum is reported as null, not guessed.")
    if budget_runs is None:
        rb.data["uncertainty"].append("No run budget was supplied; the run counts are design choices, not a confirmed capacity.")
    if cost_per_run is None:
        rb.data["uncertainty"].append("No per-run cost was supplied; cost is unknown.")
    if model.get("status") == "fitted":
        rb.data["uncertainty"].append("The optimum is model-based within the sampled domain; it is not a measured result and must be verified.")

    status = "ok"
    if not grid or model.get("status") not in {"fitted", "no_data"} or len(plans) != 3:
        status = "partial"
    if not grid:
        status = "partial"
    rb.finish(status, f"{len(factors)} factor(s), {len(grid)} feasible point(s), {len(plans)} designs; "
                      f"model={model.get('status')}; optimum={model.get('optimum_status')}; recommended {rec}.")
    rb.apply_contract({"plans": "plans", "design_points": "design_points", "response_model": "response_model",
                       "counts": "counts", "optimum": "optimum"})
    for p, kind in [(out_dir / "optimization.md", "report"), (out_dir / "design.json", "design"),
                    (out_dir / "design.csv", "table"), (out_dir / "next_runs.csv", "table"),
                    (out_dir / "constraints_check.csv", "table"), (out_dir / "candidates.csv", "table"),
                    (out_dir / "response_model.json", "model")]:
        if p.exists():
            rb.add_artifact(p, kind)
    rb.write()
    return 0


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Bounded experiment-parameter optimization")
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--input-dir", default=None)
    return ap.parse_args(argv)


if __name__ == "__main__":
    sys.exit(run(parse_args()))
