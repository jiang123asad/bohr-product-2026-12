#!/usr/bin/env python3
"""Experimental result interpretation and anomaly-analysis Skill.

Produces five checkable outputs: trend, anomaly points, ranked cause hypotheses,
verification steps and follow-up experiments. Every statement is tied to a data
row, table/sheet, threshold and method. Causes are hypotheses, never asserted
facts. Also supports 197-style bending traces and a reproducible 5-split /
2-estimator Iris computational experiment without claiming wet-lab results.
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

CHALLENGE_ID = "challenge-8354c69a"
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


def canon(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(s).lower())


def median(xs):
    xs = sorted(xs)
    n = len(xs)
    if not n:
        return None
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def mean(xs):
    return sum(xs) / len(xs) if xs else None


def sd(xs):
    if len(xs) < 2:
        return None
    m = mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def quantile(xs, q):
    xs = sorted(xs)
    if not xs:
        return None
    pos = (len(xs) - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


def bh(pvals: list[float | None]) -> list[float | None]:
    idx = [(i, p) for i, p in enumerate(pvals) if p is not None]
    if not idx:
        return pvals
    idx.sort(key=lambda t: t[1])
    m = len(pvals)
    out = [None] * len(pvals)
    prev = 1.0
    for rank, (i, p) in reversed(list(enumerate(idx, start=1))):
        val = min(prev, p * m / rank)
        out[i] = min(1.0, val)
        prev = val
    return out


# --------------------------------------------------------------------------- #
# schema
# --------------------------------------------------------------------------- #

VALUE_HINTS = ["value", "response", "measurement", "result", "signal", "load", "force",
               "absorbance", "od", "viability", "inhibition", "concentration", "peakarea", "y"]
TIME_HINTS = ["time", "day", "hour", "timestamp", "displacement", "strain", "x"]
GROUP_HINTS = ["group", "treatment", "condition", "arm", "genotype", "dose"]
SAMPLE_HINTS = ["sample", "sampleid", "specimen", "subject", "id"]
BATCH_HINTS = ["batch", "plate", "run", "sheet", "block", "replicate", "rep"]


def pick_col(columns, hints, exclude=()):
    for c in columns:
        cc = canon(c)
        if c in exclude:
            continue
        if cc in hints:
            return c
    for c in columns:
        cc = canon(c)
        if c in exclude:
            continue
        if any(h in cc for h in hints):
            return c
    return None


def header_unit(name: str) -> str:
    m = re.search(r"[\(\[]\s*([^\)\]]+)[\)\]]", str(name))
    return m.group(1).strip() if m else ""


def detect_schema(table: C.Table) -> dict:
    cols = [c for c in table.columns if c != "__row__"]
    value = pick_col(cols, VALUE_HINTS)
    time = pick_col(cols, TIME_HINTS, exclude=(value,))
    group = pick_col(cols, GROUP_HINTS, exclude=(value, time))
    sample = pick_col(cols, SAMPLE_HINTS, exclude=(value, time, group))
    batch = pick_col(cols, BATCH_HINTS, exclude=(value, time, group, sample))
    if value is None:
        # numeric column with the most distinct values, excluding id/time
        best, score = None, -1
        for c in cols:
            if c in {time, sample}:
                continue
            vals = [C.parse_cell(r.get(c))["value"] for r in table.rows]
            vals = [v for v in vals if v is not None]
            if len(vals) >= max(3, len(table.rows) // 2):
                sc = len(set(vals))
                if sc > score:
                    best, score = c, sc
        value = best
    unit = header_unit(value) if value else ""
    unit_col = pick_col(cols, ["unit", "units"], exclude=(value, time, group, sample, batch))
    if not unit and unit_col:
        for r in table.rows[:5]:
            u = str(r.get(unit_col) or "").strip()
            if u:
                unit = u
                break
    return {"value": value, "time": time, "group": group, "sample": sample,
            "batch": batch, "unit": unit, "unit_col": unit_col, "columns": cols}


def parse_float(v):
    p = C.parse_cell(v)
    kind = p.get("missing_kind") or ("numeric" if p.get("numeric") else "non_numeric")
    return p["value"], kind


def table_observations(table: C.Table, schema: dict, source: str, default_batch=None) -> list[dict]:
    rows = []
    for i, r in enumerate(table.rows, start=1):
        v, kind = parse_float(r.get(schema["value"])) if schema["value"] else (None, "empty")
        if v is None:
            continue
        rec = {"row_id": f"{source}:{r.get('__row__', i)}", "source": source, "table": table.name,
               "sheet": table.sheet or "", "row": r.get("__row__", i), "value": v,
               "value_kind": kind, "unit": schema["unit"] or "",
               "time": num(r.get(schema["time"])) if schema["time"] else None,
               "group": (str(r.get(schema["group"])) if schema["group"] and r.get(schema["group"]) not in (None, "") else "all"),
               "sample": (str(r.get(schema["sample"])) if schema["sample"] and r.get(schema["sample"]) not in (None, "") else f"{source}:{i}"),
               "batch": (str(r.get(schema["batch"])) if schema["batch"] and r.get(schema["batch"]) not in (None, "") else (default_batch or table.name)),
               "replicate": 1}
        g = rec["group"].lower()
        rec["is_control"] = bool(re.search(r"control|vehicle|blank|untreated|wild.?type|wt", g))
        rows.append(rec)
    return rows


def collect_tables(input_dir: Path, case: dict) -> tuple[list[C.Table], list[str]]:
    paths = []
    for ref in as_list(deep(case, "data_files", "data", default=[])):
        if isinstance(ref, dict):
            ref = ref.get("path") or ref.get("file")
        if isinstance(ref, str):
            p = C.resolve_path(ref, input_dir)
            if p and p.exists():
                paths.append(p)
    if not paths:
        paths = C.discover_files(input_dir, case, {".csv", ".xlsx", ".xls", ".sqlite", ".db", ".json"})
    tables, notes = [], []
    for p in paths:
        try:
            for t in C.read_tables(p):
                t.source = str(p)
                tables.append(t)
        except Exception as exc:
            notes.append(f"Could not read {p.name}: {exc}")
    return tables, notes


# --------------------------------------------------------------------------- #
# statistics
# --------------------------------------------------------------------------- #


def ols(x, y):
    n = len(x)
    if n < 3 or len(set(x)) < 2:
        return None
    mx, my = mean(x), mean(y)
    sxx = sum((a - mx) ** 2 for a in x)
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    slope = sxy / sxx
    intercept = my - slope * mx
    resid = [b - (intercept + slope * a) for a, b in zip(x, y)]
    ss_res = sum(r * r for r in resid)
    ss_tot = sum((b - my) ** 2 for b in y)
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else None
    se = math.sqrt(ss_res / (n - 2) / sxx) if n > 2 else None
    t = slope / se if se and se > 0 else None
    p = None
    if t is not None:
        try:
            from scipy import stats
            p = float(2 * stats.t.sf(abs(t), n - 2))
        except Exception:
            p = float(2 * (1 - _norm_cdf(abs(t))))
    crit = 1.96
    try:
        from scipy import stats
        crit = float(stats.t.ppf(0.975, n - 2))
    except Exception:
        pass
    return {"n": n, "slope": slope, "intercept": intercept, "r2": r2, "slope_se": se,
            "t": t, "p": p, "slope_ci": [slope - crit * se, slope + crit * se] if se is not None else None,
            "residual_sd": math.sqrt(ss_res / max(1, n - 2))}


def _norm_cdf(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def mann_kendall(x, y):
    n = len(y)
    s = 0
    for i in range(n - 1):
        for j in range(i + 1, n):
            s += 1 if y[j] > y[i] else (-1 if y[j] < y[i] else 0)
    var = n * (n - 1) * (2 * n + 5) / 18
    z = (s - 1) / math.sqrt(var) if s > 0 else ((s + 1) / math.sqrt(var) if s < 0 else 0)
    p = 2 * (1 - _norm_cdf(abs(z)))
    return {"S": s, "tau": s / (n * (n - 1) / 2) if n > 1 else None, "z": z, "p": p}


def welch(x, y):
    nx, ny = len(x), len(y)
    if nx < 2 or ny < 2:
        return None
    mx, my = mean(x), mean(y)
    vx, vy = sd(x) ** 2, sd(y) ** 2
    se = math.sqrt(vx / nx + vy / ny)
    if se == 0:
        return {"diff": mx - my, "se": 0, "t": None, "p": None, "df": None}
    t = (mx - my) / se
    df = (vx / nx + vy / ny) ** 2 / ((vx / nx) ** 2 / (nx - 1) + (vy / ny) ** 2 / (ny - 1))
    p = 2 * (1 - _norm_cdf(abs(t)))
    try:
        from scipy import stats
        p = float(2 * stats.t.sf(abs(t), df))
    except Exception:
        pass
    return {"diff": mx - my, "se": se, "t": t, "p": p, "df": df,
            "ci95": [mx - my - 1.96 * se, mx - my + 1.96 * se]}


def hedges_g(x, y):
    nx, ny = len(x), len(y)
    if nx < 2 or ny < 2:
        return None
    sp = math.sqrt(((nx - 1) * sd(x) ** 2 + (ny - 1) * sd(y) ** 2) / (nx + ny - 2))
    if sp == 0:
        return None
    d = (mean(x) - mean(y)) / sp
    j = 1 - 3 / (4 * (nx + ny) - 9)
    return d * j


def changepoint(x, y):
    n = len(y)
    best = None
    for k in range(3, n - 2):
        a, b = y[:k], y[k:]
        w = welch(b, a)
        if not w or w.get("t") is None:
            continue
        if best is None or abs(w["t"]) > abs(best["t"]):
            best = {"index": k, "time": x[k] if k < len(x) else None, "t": w["t"], "p": w["p"],
                    "before_mean": mean(a), "after_mean": mean(b),
                    "diff": (mean(b) - mean(a)) if (mean(b) is not None and mean(a) is not None) else None}
    return best


def piecewise_bic(x, y):
    lin = ols(x, y)
    if not lin:
        return None
    n = len(y)
    best = None
    for k in range(3, n - 3):
        # two-segment continuous fit: y = a + b*x + c*max(0, x - xk)
        xk = x[k]
        X = [[1, a, max(0, a - xk)] for a in x]
        beta = _lstsq3(X, y)
        if beta is None:
            continue
        resid = [b - (beta[0] + beta[1] * a + beta[2] * max(0, a - xk)) for a, b in zip(x, y)]
        rss = sum(r * r for r in resid)
        bic = n * math.log(rss / n + 1e-12) + 3 * math.log(n)
        if best is None or bic < best["bic"]:
            best = {"index": k, "time": xk, "slope_before": beta[1],
                    "slope_after": beta[1] + beta[2], "bic": bic, "rss": rss}
    if best is None:
        return None
    bic_lin = n * math.log(sum((b - (lin["intercept"] + lin["slope"] * a)) ** 2 for a, b in zip(x, y)) / n + 1e-12) + 2 * math.log(n)
    best["delta_bic_vs_linear"] = bic_lin - best["bic"]
    best["plateau"] = bool(best["delta_bic_vs_linear"] > 10 and abs(best["slope_after"]) < abs(best["slope_before"]) * 0.5)
    return best


def _lstsq3(X, y):
    # normal equations for 3 parameters, no numpy dependency
    import numpy as np
    try:
        Xa = np.array(X, dtype=float)
        ya = np.array(y, dtype=float)
        beta, *_ = np.linalg.lstsq(Xa, ya, rcond=None)
        return [float(b) for b in beta]
    except Exception:
        return None


def trend_rows(obs: list[dict], alpha=0.05):
    groups = {}
    for o in obs:
        if o.get("time") is None:
            continue
        groups.setdefault((o["unit"], o["group"]), []).append(o)
    out = []
    for (unit, group), rows in groups.items():
        rows = sorted(rows, key=lambda r: r["time"])
        x = [r["time"] for r in rows]
        y = [r["value"] for r in rows]
        if len(y) < 3 or len(set(x)) < 2:
            continue
        lin = ols(x, y)
        if not lin:
            continue
        mk = mann_kendall(x, y)
        cp = changepoint(x, y) if len(y) >= 6 else None
        pw = piecewise_bic(x, y) if len(y) >= 8 else None
        direction = "increase" if lin["slope"] > 0 else ("decrease" if lin["slope"] < 0 else "flat")
        out.append({"scope": "group" if group != "all" else "overall", "group": group, "unit": unit,
                    "n": lin["n"], "slope": round(lin["slope"], 6), "slope_ci": [round(v, 6) for v in lin["slope_ci"]] if lin["slope_ci"] else None,
                    "p": lin["p"], "r2": round(lin["r2"], 4) if lin["r2"] is not None else None,
                    "mann_kendall_tau": round(mk["tau"], 4) if mk["tau"] is not None else None,
                    "mann_kendall_p": mk["p"], "direction": direction,
                    "changepoint": cp, "piecewise": pw,
                    "method": "OLS slope with t CI; Mann-Kendall; exploratory changepoint"})
    # BH across trend p-values
    padj = bh([r["p"] for r in out])
    for r, p in zip(out, padj):
        r["p_bh"] = p
    return out


def anomaly_rows(obs: list[dict], threshold=3.5):
    groups = {}
    for o in obs:
        groups.setdefault((o["group"], o["unit"]), []).append(o)
    out = []
    for (group, unit), rows in groups.items():
        vals = [r["value"] for r in rows]
        med = median(vals)
        mad = median([abs(v - med) for v in vals]) if vals else 0
        iqr = (quantile(vals, 0.75) - quantile(vals, 0.25)) if len(vals) >= 4 else 0
        scale = 1.4826 * mad if mad > 0 else (iqr / 1.349 if iqr > 0 else (sd(vals) or 0))
        for r in rows:
            z = (r["value"] - med) / scale if scale > 0 else 0
            if abs(z) >= threshold:
                out.append({"row_id": r["row_id"], "source": r["source"], "table": r["table"],
                            "sample": r["sample"], "batch": r["batch"], "group": r["group"],
                            "time": r["time"], "value": r["value"], "unit": r["unit"],
                            "robust_z": round(z, 3), "threshold": threshold,
                            "severity": "extreme" if abs(z) >= 5 else ("high" if abs(z) >= 4 else "moderate"),
                            "method": "robust z = 0.6745*(x-median)/MAD" if mad > 0 else "robust z with IQR/standard-deviation fallback",
                            "note": "Statistical outlier; cause not established."})
    out.sort(key=lambda r: -abs(r["robust_z"]))
    return out


def batch_report(obs: list[dict]):
    batches = {}
    for o in obs:
        batches.setdefault(o["batch"], []).append(o["value"])
    rows = [{"batch": b, "n": len(v), "mean": round(mean(v), 5), "sd": round(sd(v), 5) if sd(v) is not None else None,
             "median": round(median(v), 5)} for b, v in batches.items()]
    # eta^2 from one-way group means
    allv = [o["value"] for o in obs]
    grand = mean(allv)
    ss_between = sum(len(v) * (mean(v) - grand) ** 2 for v in batches.values()) if grand is not None else 0
    ss_total = sum((v - grand) ** 2 for v in allv) if grand is not None else 0
    eta2 = ss_between / ss_total if ss_total > 0 else None
    p = None
    if len(batches) >= 2 and all(len(v) >= 2 for v in batches.values()):
        try:
            from scipy import stats
            p = float(stats.f_oneway(*batches.values()).pvalue)
        except Exception:
            p = None
    # confounding: a group observed in only one batch
    group_batches = {}
    for o in obs:
        group_batches.setdefault(o["group"], set()).add(o["batch"])
    confounded = [g for g, bs in group_batches.items() if len(bs) == 1 and len(batches) > 1]
    return {"batch_sizes": {b: len(v) for b, v in batches.items()}, "batch_means": {b: round(mean(v), 5) for b, v in batches.items()},
            "eta2_batch": round(eta2, 4) if eta2 is not None else None, "anova_p": p,
            "groups_in_single_batch": confounded, "batch_rows": rows}


def control_comparison(obs: list[dict]):
    controls = [o for o in obs if o.get("is_control")]
    if not controls:
        return {"control_present": False, "comparisons": [], "note": "No control/vehicle/blank group was detected; effect estimates are not adjusted."}
    cvals = [o["value"] for o in controls]
    groups = {}
    for o in obs:
        if not o.get("is_control"):
            groups.setdefault(o["group"], []).append(o["value"])
    comps = []
    for g, vals in groups.items():
        w = welch(vals, cvals)
        if not w:
            continue
        comps.append({"group": g, "n": len(vals), "control_n": len(cvals), "mean": round(mean(vals), 5),
                      "control_mean": round(mean(cvals), 5), "diff": round(w["diff"], 5),
                      "ci95": [round(x, 5) for x in w["ci95"]] if w.get("ci95") else None,
                      "p": w["p"], "hedges_g": round(hedges_g(vals, cvals), 3) if hedges_g(vals, cvals) is not None else None,
                      "method": "Welch t; Hedges g"})
    padj = bh([c["p"] for c in comps])
    for c, p in zip(comps, padj):
        c["p_bh"] = p
    return {"control_present": True, "control_n": len(cvals), "control_mean": round(mean(cvals), 5),
            "comparisons": comps, "note": "Unadjusted group comparison; batch/confounding checks are separate."}


def saturation_check(obs: list[dict]):
    vals = [o["value"] for o in obs]
    if not vals:
        return {"saturated": None, "reason": "no values"}
    mx, mn = max(vals), min(vals)
    at_max = [o for o in obs if o["value"] == mx]
    repeated = len(at_max) >= 3
    frac = len(at_max) / len(vals)
    return {"max": mx, "min": mn, "n_at_max": len(at_max), "fraction_at_max": round(frac, 4),
            "saturated": bool(repeated and frac >= 0.02),
            "rows": [o["row_id"] for o in at_max[:20]],
            "note": "Repeated identical maxima are consistent with clipping/saturation but do not prove it."}


# --------------------------------------------------------------------------- #
# hypotheses and follow-ups
# --------------------------------------------------------------------------- #


def build_hypotheses(obs, trends, anomalies, batch, control, saturation, quality):
    rows = []
    def add(hid, text, for_, against, score, testability, follow):
        rows.append({"id": hid, "hypothesis": text, "status": "hypothesis_only",
                     "evidence_for": "; ".join(for_) if for_ else "none",
                     "evidence_against": "; ".join(against) if against else "none",
                     "score": score, "testability": testability, "follow_up": follow})
    batch_sig = (batch.get("eta2_batch") or 0) >= 0.2 or (batch.get("anova_p") is not None and batch["anova_p"] < 0.05)
    add("H1", "Batch/plate/run effect explains part of the variation.",
        ([f"batch eta2={batch.get('eta2_batch')}", f"ANOVA p={batch.get('anova_p')}"] if batch_sig else []),
        ([] if batch_sig else [f"batch eta2={batch.get('eta2_batch')}"]),
        2 if batch_sig else 0, "high",
        "Re-measure one random sample per batch against the same control; test whether batch means converge.")
    ctrl_trend = next((t for t in trends if t["scope"] == "group" and "control" in t["group"].lower()), None)
    drift = ctrl_trend and ctrl_trend.get("p") is not None and ctrl_trend["p"] < 0.05
    add("H2", "Assay/control drift over time rather than a treatment effect.",
        ([f"control slope={ctrl_trend.get('slope')} (p={ctrl_trend.get('p')})"] if drift else []),
        ([] if drift else ["no significant control slope"]),
        2 if drift else 0, "high",
        "Run the control at the start, middle and end of a new plate; test slope against zero.")
    add("H3", "Signal saturation/clipping at the instrument ceiling.",
        ([f"{saturation.get('n_at_max')} values at the maximum ({saturation.get('fraction_at_max')})"] if saturation.get("saturated") else []),
        ([] if saturation.get("saturated") else ["no repeated ceiling value"]),
        2 if saturation.get("saturated") else 0, "high",
        "Dilute the affected samples 1:10 and re-measure; a proportional decrease supports saturation.")
    anom_batch = {}
    for a in anomalies:
        anom_batch[a["batch"]] = anom_batch.get(a["batch"], 0) + 1
    clustered = bool(anomalies) and max(anom_batch.values(), default=0) >= max(2, 0.6 * len(anomalies))
    add("H4", "A measurement/transcription outlier or instrument fault, not a biological change.",
        ([f"{len(anomalies)} robust outliers; {max(anom_batch.values(), default=0)} in one batch"] if anomalies else []),
        ([] if anomalous_cluster_against(anomalies) else ["outliers are spread across batches"] if anomalies else ["no outliers detected"]),
        2 if anomalies else 0, "high",
        "Re-measure the original aliquot and a fresh aliquot; a single discordant value supports a measurement artifact.")
    add("H5", "Sample mislabelling or sample swap.",
        (["outlier(s) cluster by sample across batches"] if any(len({a['batch'] for a in anomalies if a['sample'] == s}) > 1 for s in {a['sample'] for a in anomalies}) else []),
        (["no repeated sample-level anomaly"] if anomalies else ["no anomaly to trace"]),
        1 if anomalies else 0, "medium",
        "Audit sample labels against the randomisation list; verify identity with an independent marker.")
    group_sig = any((c.get("p_bh") is not None and c["p_bh"] < 0.05) for c in control.get("comparisons") or [])
    add("H6", "A genuine group/treatment effect consistent across batches.",
        ([f"control comparison p_BH={[c.get('p_bh') for c in control.get('comparisons') or []]}"] if group_sig else []),
        ([] if group_sig else ["no group difference survives control comparison"]),
        2 if group_sig else 0, "medium",
        "Independent replication with randomised batch and pre-registered contrast; do not reuse the discovery batch.")
    trend_sig = any((t.get("p_bh") is not None and t["p_bh"] < 0.05) for t in trends)
    add("H7", "A monotonic time/dose trend.",
        ([f"trend slope p_BH={[t.get('p_bh') for t in trends]}"] if trend_sig else []),
        ([] if trend_sig else ["no trend survives BH correction"]),
        1 if trend_sig else 0, "medium",
        "Add sampling points around the changepoint/plateau and test the pre-specified trend.")
    rows.sort(key=lambda r: (-r["score"], {"high": 0, "medium": 1, "low": 2}.get(r["testability"], 3)))
    for i, r in enumerate(rows, start=1):
        r["rank"] = i
    return rows


def anomalous_cluster_against(anomalies):
    if not anomalies:
        return False
    batches = {}
    for a in anomalies:
        batches[a["batch"]] = batches.get(a["batch"], 0) + 1
    return max(batches.values(), default=0) < 2


def followups(hypotheses):
    rows = []
    for h in hypotheses:
        if h["score"] <= 0 and h["rank"] > 4:
            continue
        rows.append({"hypothesis_id": h["id"], "priority": h["rank"], "action": h["follow_up"],
                     "sample": "affected samples + matched control" if h["id"] in {"H3", "H4", "H5"} else "new independent batch",
                     "replicates": 3, "replicates_note": "planning default, not a claim about existing replicates",
                     "readout": "same assay with raw instrument file and batch log",
                     "decision_rule": {
                         "H1": "batch means converge within the assay's repeatability limit",
                         "H2": "control slope is not different from zero",
                         "H3": "diluted signal scales proportionally",
                         "H4": "re-measured value moves inside the robust control limits",
                         "H5": "label audit resolves the swap",
                         "H6": "pre-specified group contrast replicates with CI excluding zero",
                         "H7": "trend remains with added points and pre-specified model",
                     }.get(h["id"], "pre-specified decision rule"),
                     "cost_time": "TO CONFIRM with the lab"})
    return rows


def quality_report(obs, tables, notes):
    groups = {}
    for o in obs:
        groups.setdefault(o["group"], []).append(o)
    units = sorted({o["unit"] for o in obs if o["unit"]})
    missing = sum(1 for t in tables for r in t.rows for c in t.columns if c != "__row__" and str(r.get(c, "")).strip() == "")
    dup = len(obs) - len({(o["sample"], o["time"], o["group"], o["batch"], o["value"]) for o in obs})
    return {"tables": len(tables), "rows": len(obs), "groups": {g: len(v) for g, v in groups.items()},
            "units": units, "unit_ambiguous": len(units) > 1,
            "missing_cells": missing, "duplicate_rows_by_key": dup,
            "batches": len({o["batch"] for o in obs}),
            "control_present": any(o["is_control"] for o in obs),
            "replicate_column_present": any("replicate" in canon(c) for t in tables for c in t.columns),
            "notes": notes,
            "ambiguities": (["More than one unit is present; values were not pooled across units."] if len(units) > 1 else []) +
                           ([] if any(o["unit"] for o in obs) else ["No unit was found in the column header or case; units are unknown."]) +
                           ([] if any(o["is_control"] for o in obs) else ["No control group detected; effect estimates are unadjusted."])}


# --------------------------------------------------------------------------- #
# traces
# --------------------------------------------------------------------------- #


def trace_files(input_dir: Path, case: dict) -> list[Path]:
    raw = deep(case, "traces_dir", "trace_dir", "traces", default=None)
    if isinstance(raw, str):
        p = C.resolve_path(raw, input_dir)
        if p and p.is_dir():
            return sorted([x for x in p.rglob("*") if x.suffix.lower() in {".csv", ".txt"}])
        if p and p.exists():
            return [p]
    dirs = [d for d in (input_dir / "traces", input_dir / "raw_traces", input_dir / "curves") if d.is_dir()]
    files = []
    for d in dirs:
        files += [x for x in d.rglob("*") if x.suffix.lower() in {".csv", ".txt"}]
    if files:
        return sorted(files)
    return sorted([p for p in C.discover_files(input_dir, case, {".csv", ".txt"})
                   if re.search(r"trace|curve|bend", p.name, re.I)])


def trace_features(files: list[Path]) -> tuple[list[dict], list[dict], list[str]]:
    rows, notes = [], []
    for p in files:
        try:
            t = C.read_csv_table(p)
        except Exception:
            continue
        cols = [c for c in t.columns if c != "__row__"]
        nums = []
        for c in cols:
            vals = [C.parse_cell(r.get(c))["value"] for r in t.rows]
            vals = [v for v in vals if v is not None]
            if len(vals) >= max(3, len(t.rows) // 2):
                nums.append((c, vals))
        if len(nums) < 2:
            notes.append(f"{p.name}: fewer than two numeric columns; skipped.")
            continue
        xcol = next((c for c, _ in nums if any(h in canon(c) for h in TIME_HINTS)), nums[0][0])
        ycol = next((c for c, _ in nums if any(h in canon(c) for h in ["load", "force", "stress", "value", "response"])), nums[1][0])
        if xcol == ycol:
            ycol = nums[1][0]
        pairs = []
        for r in t.rows:
            x, y = num(r.get(xcol)), num(r.get(ycol))
            if x is not None and y is not None:
                pairs.append((x, y))
        if len(pairs) < 3:
            continue
        pairs.sort()
        x = [a for a, _ in pairs]
        y = [b for _, b in pairs]
        # initial slope on first 20% (at least 3 points)
        k = max(3, int(len(pairs) * 0.2))
        init = ols(x[:k], y[:k])
        maxy = max(y)
        imax = y.index(maxy)
        area = sum((x[i + 1] - x[i]) * (y[i + 1] + y[i]) / 2 for i in range(len(x) - 1))
        row = {"trace_id": p.stem, "file": p.name, "group": re.split(r"[_\-.]", p.stem)[0] or "all",
               "n": len(pairs), "max_load": round(maxy, 6), "displacement_at_max": round(x[imax], 6),
               "initial_slope": round(init["slope"], 6) if init else None,
               "initial_r2": round(init["r2"], 4) if init and init["r2"] is not None else None,
               "area": round(area, 6), "final_load": round(y[-1], 6),
               "monotonic_fraction": round(sum(1 for i in range(len(y) - 1) if y[i + 1] >= y[i]) / max(1, len(y) - 1), 3),
               "at_ceiling": y.count(maxy) >= 3,
               "x_col": xcol, "y_col": ycol, "unit": header_unit(ycol)}
        rows.append(row)
    # outlier flags across traces
    if rows:
        for key in ("max_load", "initial_slope", "area"):
            vals = [r[key] for r in rows if r.get(key) is not None]
            med = median(vals)
            mad = median([abs(v - med) for v in vals]) if vals else 0
            scale = 1.4826 * mad if mad > 0 else (sd(vals) or 0)
            for r in rows:
                if r.get(key) is None:
                    continue
                z = (r[key] - med) / scale if scale > 0 else 0
                r[f"{key}_robust_z"] = round(z, 3)
                if abs(z) >= 3.5:
                    r.setdefault("flags", []).append(f"{key} robust z={z:.2f}")
    anomalies = [{"trace_id": r["trace_id"], "group": r["group"], "flags": r.get("flags"),
                  "max_load": r["max_load"], "initial_slope": r["initial_slope"],
                  "note": "Trace-level outlier; cause not established."} for r in rows if r.get("flags")]
    return rows, anomalies, notes


# --------------------------------------------------------------------------- #
# Iris computational experiment
# --------------------------------------------------------------------------- #


def load_iris(case: dict, input_dir: Path):
    path = None
    for ref in as_list(deep(case, "dataset_path", "data_files", default=[])):
        if isinstance(ref, dict):
            ref = ref.get("path") or ref.get("file")
        if isinstance(ref, str):
            p = C.resolve_path(ref, input_dir)
            if p and p.suffix.lower() in {".csv", ".xlsx"}:
                path = p
                break
    if path is None:
        files = [p for p in C.discover_files(input_dir, case, {".csv", ".xlsx"}) if "iris" in p.name.lower()]
        path = files[0] if files else None
    if path is not None:
        t = C.read_tables(path)[0]
        cols = [c for c in t.columns if c != "__row__"]
        target = deep(case, "target_column", default=None) or next((c for c in reversed(cols) if any(isinstance(r.get(c), str) and not num(r.get(c)) for r in t.rows[:10])), cols[-1])
        feats = [c for c in cols if c != target]
        X, y = [], []
        for r in t.rows:
            vals = [num(r.get(c)) for c in feats]
            if all(v is not None for v in vals) and r.get(target) not in (None, ""):
                X.append(vals)
                y.append(str(r.get(target)))
        return X, y, [target] + feats, f"input:{path.name}"
    try:
        from sklearn.datasets import load_iris as sk_iris
        d = sk_iris()
        return [list(map(float, row)) for row in d.data], [str(v) for v in d.target], ["target"] + list(d.feature_names), "sklearn:iris"
    except Exception:
        return None


def _standardise(train, test):
    import numpy as np
    mu = np.mean(train, axis=0)
    s = np.std(train, axis=0)
    s[s == 0] = 1
    return (train - mu) / s, (test - mu) / s


def estimator_predict(name, Xtr, ytr, Xte):
    import numpy as np
    classes = sorted(set(ytr))
    if name in {"centroid", "nearest_centroid"}:
        cents = np.array([np.mean(Xtr[np.array(ytr) == c], axis=0) for c in classes])
        d = ((Xte[:, None, :] - cents[None, :, :]) ** 2).sum(axis=2)
        return [classes[i] for i in np.argmin(d, axis=1)]
    if name in {"knn", "knn5"}:
        k = 5
        out = []
        for row in Xte:
            d = ((Xtr - row) ** 2).sum(axis=1)
            idx = np.argsort(d)[:k]
            vals = [ytr[i] for i in idx]
            out.append(max(set(vals), key=vals.count))
        return out
    if name in {"logistic", "logreg", "logistic_regression"}:
        Xtr = np.asarray(Xtr); Xte = np.asarray(Xte)
        Y = np.zeros((len(ytr), len(classes)))
        for i, c in enumerate(ytr):
            Y[i, classes.index(c)] = 1
        W = np.zeros((Xtr.shape[1], len(classes)))
        b = np.zeros(len(classes))
        lr = 0.5
        for _ in range(400):
            z = Xtr @ W + b
            z -= z.max(axis=1, keepdims=True)
            p = np.exp(z) / np.exp(z).sum(axis=1, keepdims=True)
            g = (p - Y) / len(ytr)
            W -= lr * (Xtr.T @ g + 1e-3 * W)
            b -= lr * g.sum(axis=0)
        z = Xte @ W + b
        return [classes[i] for i in np.argmax(z, axis=1)]
    raise ValueError(f"unsupported estimator {name}")


def iris_experiment(case: dict, input_dir: Path) -> dict:
    loaded = load_iris(case, input_dir)
    if loaded is None:
        return {"status": "missing_data", "reason": "No Iris CSV and sklearn is unavailable; no computational result was fabricated."}
    X, y, columns, source = loaded
    if len(X) < 30:
        return {"status": "insufficient_rows", "reason": f"Only {len(X)} complete rows.", "source": source}
    import numpy as np
    from collections import Counter
    splits = int(num(deep(case, "splits", "n_splits", default=5), 5))
    ests = [str(x) for x in as_list(deep(case, "estimators", default=["logistic", "knn"]))] or ["logistic", "knn"]
    seed = int(num(deep(case, "seed", default=SEED), SEED))
    rng = np.random.RandomState(seed)
    classes = sorted(set(y))
    folds = [[] for _ in range(splits)]
    for c in classes:
        idx = [i for i, v in enumerate(y) if v == c]
        rng.shuffle(idx)
        for j, i in enumerate(idx):
            folds[j % splits].append(i)
    metrics, preds = [], {}
    for est in ests:
        preds[est] = [None] * len(y)
        for f in range(splits):
            test = folds[f]
            train = [i for k in range(splits) if k != f for i in folds[k]]
            Xtr = np.array([X[i] for i in train], dtype=float)
            Xte = np.array([X[i] for i in test], dtype=float)
            Xtr, Xte = _standardise(Xtr, Xte)
            ytr = [y[i] for i in train]
            p = estimator_predict(est, Xtr, ytr, Xte)
            for i, v in zip(test, p):
                preds[est][i] = v
            acc = sum(1 for i, v in zip(test, p) if y[i] == v) / len(test)
            recalls = []
            f1s = []
            for c in classes:
                tp = sum(1 for i, v in zip(test, p) if y[i] == c and v == c)
                fp = sum(1 for i, v in zip(test, p) if y[i] != c and v == c)
                fn = sum(1 for i, v in zip(test, p) if y[i] == c and v != c)
                rec = tp / (tp + fn) if tp + fn else 0
                prec = tp / (tp + fp) if tp + fp else 0
                recalls.append(rec)
                f1s.append(2 * prec * rec / (prec + rec) if prec + rec else 0)
            metrics.append({"estimator": est, "fold": f + 1, "n_test": len(test),
                            "accuracy": round(acc, 4), "macro_f1": round(mean(f1s), 4),
                            "macro_recall": round(mean(recalls), 4)})
    summary = {}
    for est in ests:
        accs = [m["accuracy"] for m in metrics if m["estimator"] == est]
        f1s = [m["macro_f1"] for m in metrics if m["estimator"] == est]
        summary[est] = {"accuracy_mean": round(mean(accs), 4), "accuracy_sd": round(sd(accs), 4) if sd(accs) else 0.0,
                        "macro_f1_mean": round(mean(f1s), 4), "macro_f1_sd": round(sd(f1s), 4) if sd(f1s) else 0.0,
                        "folds": len(accs)}
    comparison = None
    if len(ests) >= 2:
        a = [m["accuracy"] for m in metrics if m["estimator"] == ests[0]]
        b = [m["accuracy"] for m in metrics if m["estimator"] == ests[1]]
        diffs = [x - z for x, z in zip(a, b)]
        p = None
        try:
            from scipy import stats
            p = float(stats.ttest_rel(a, b).pvalue)
        except Exception:
            p = None
        comparison = {"estimators": [ests[0], ests[1]], "mean_difference": round(mean(diffs), 4),
                      "sd_difference": round(sd(diffs), 4) if sd(diffs) else None,
                      "paired_t_p": p, "n_splits": len(diffs),
                      "note": "Paired across the same deterministic splits; no wet-lab claim."}
    return {"status": "ok", "source": source, "dataset": "iris", "n": len(X), "features": columns[1:],
            "target": columns[0], "classes": classes, "splits": splits, "estimators": ests, "seed": seed,
            "fold_metrics": metrics, "summary": summary, "comparison": comparison,
            "note": "Computational experiment only; results describe estimator behaviour on Iris, not a biological effect."}


# --------------------------------------------------------------------------- #
# report
# --------------------------------------------------------------------------- #


def interpretation_markdown(obs, trends, anomalies, batch, control, saturation, hyps, follow, quality, traces, trace_anom, iris, notes, ambiguities):
    L = ["# Experimental result interpretation", "",
         "**Scope.** This report describes the supplied data. Causes are ranked hypotheses, not established mechanisms. "
         "No wet-lab measurement or replicate count is invented.", ""]
    if iris:
        L += ["## Computational experiment (Iris)", "",
              f"- Source: `{iris.get('source')}`; n={iris.get('n')}; {iris.get('splits')} stratified splits; estimators {iris.get('estimators')}; seed {iris.get('seed')}.",
              "- This is a computational experiment, not a wet-lab result.", "",
              "| Estimator | Accuracy mean ± SD | Macro-F1 mean ± SD | Folds |", "|---|---:|---:|---:|"]
        for e, s in (iris.get("summary") or {}).items():
            L.append(f"| {e} | {s['accuracy_mean']} ± {s['accuracy_sd']} | {s['macro_f1_mean']} ± {s['macro_f1_sd']} | {s['folds']} |")
        if iris.get("comparison"):
            c = iris["comparison"]
            L.append(f"\nPaired difference ({c['estimators'][0]} − {c['estimators'][1]}): {c['mean_difference']} (paired p={c['paired_t_p']}).")
        L.append("")
    if traces:
        L += ["## Bending traces", "",
              f"- {len(traces)} trace(s) parsed; {len(trace_anom)} flagged at |robust z| ≥ 3.5 on max load/initial slope/area.",
              "", "| Trace | Group | Max load | Initial slope | Area | Flags |", "|---|---|---:|---:|---:|---|"]
        for t in traces[:40]:
            L.append(f"| {t['trace_id']} | {t['group']} | {t['max_load']} | {t['initial_slope']} | {t['area']} | {', '.join(t.get('flags') or []) or '-'} |")
        if len(traces) > 40:
            L.append(f"| ... | | | | | {len(traces)-40} more in trace_features.csv |")
        L.append("")
    L += ["## 1. Data inventory", "",
          f"- Tables/readers: {quality['tables']}; numeric observations: {quality['rows']}; groups: {quality['groups']}; batches: {quality['batches']}.",
          f"- Units: {', '.join(quality['units']) or 'unknown'}; unit ambiguity: {quality['unit_ambiguous']}.",
          f"- Missing cells: {quality['missing_cells']}; duplicate rows by key: {quality['duplicate_rows_by_key']}; control present: {quality['control_present']}.",
          "", "## 2. Trend", ""]
    if trends:
        L += ["| Scope | Group | n | Slope (unit/time) | 95% CI | p | p_BH | R² | MK tau | Direction | Changepoint |",
              "|---|---|---:|---:|---|---:|---:|---:|---:|---|---|"]
        for t in trends:
            cp = t.get("changepoint")
            L.append(f"| {t['scope']} | {t['group']} | {t['n']} | {t['slope']} | {t['slope_ci']} | {t['p']} | {t['p_bh']} | {t['r2']} | {t['mann_kendall_tau']} | {t['direction']} | {cp['time'] if cp else '-'} |")
    else:
        L.append("No group had at least three numeric time points; no trend was estimated. This is not evidence of no effect.")
    L += ["", "## 3. Anomalies", ""]
    if anomalies:
        L += ["| Row | Sample | Batch | Group | Time | Value | Robust z | Severity |", "|---|---|---|---|---:|---:|---:|---|"]
        for a in anomalies[:50]:
            L.append(f"| {a['row_id']} | {a['sample']} | {a['batch']} | {a['group']} | {a['time'] if a['time'] is not None else '-'} | {a['value']} | {a['robust_z']} | {a['severity']} |")
        if len(anomalies) > 50:
            L.append(f"| ... | | | | | | | {len(anomalies)-50} more in anomalies.csv |")
    else:
        L.append("No value exceeded the robust-z threshold. A null outlier screen does not prove data quality.")
    L += ["", "## 4. Control, batch and saturation checks", "",
          f"- Control present: **{control.get('control_present')}**; {control.get('note')}"]
    if control.get("comparisons"):
        L += ["", "| Group | n | Mean | Control mean | Difference | 95% CI | p | p_BH | Hedges g |", "|---|---:|---:|---:|---:|---|---:|---:|---:|"]
        for c in control["comparisons"]:
            L.append(f"| {c['group']} | {c['n']} | {c['mean']} | {c['control_mean']} | {c['diff']} | {c['ci95']} | {c['p']} | {c['p_bh']} | {c['hedges_g']} |")
    L += ["", f"- Batch: eta²={batch.get('eta2_batch')}; ANOVA p={batch.get('anova_p')}; groups confined to one batch: {batch.get('groups_in_single_batch') or 'none'}.",
          f"- Saturation: {saturation.get('saturated')} ({saturation.get('n_at_max')} values at max {saturation.get('max')}); {saturation.get('note')}.",
          "", "## 5. Ranked hypotheses", "",
          "| Rank | ID | Hypothesis | Score | Testability | Evidence for | Evidence against |", "|---:|---|---|---:|---|---|---|"]
    for h in hyps:
        L.append(f"| {h['rank']} | {h['id']} | {h['hypothesis']} | {h['score']} | {h['testability']} | {h['evidence_for'][:160]} | {h['evidence_against'][:120]} |")
    L += ["", "## 6. Verification steps", ""]
    for h in hyps[:4]:
        L.append(f"- **{h['id']}** — {h['follow_up']}")
    L += ["", "## 7. Follow-up experiments", "",
          "| Priority | Hypothesis | Action | Sample | Replicates | Readout | Decision rule |", "|---:|---|---|---|---:|---|---|"]
    for f in follow:
        L.append(f"| {f['priority']} | {f['hypothesis_id']} | {f['action']} | {f['sample']} | {f['replicates']} | {f['readout']} | {f['decision_rule']} |")
    L += ["", "## 8. Units, method and threshold ambiguities", ""]
    for a in ambiguities:
        L.append(f"- {a}")
    if not ambiguities:
        L.append("- No unit/method ambiguity was detected, but this does not prove the metadata are complete.")
    L += ["", "## 9. Limits", "",
          "- Cause hypotheses are ranked by statistical consistency, not by experimental intervention.",
          "- Replicate counts are counted only if present; the follow-up `replicates=3` is a planning default, not an observed n.",
          "- Thresholds (robust z ≥ 3.5, BH α=0.05) are stated defaults unless the case supplies its own.",
          "- With multiple units, values are not pooled; each unit is analysed separately.",
          ""]
    return "\n".join(L)


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #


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

    tables, table_notes = collect_tables(input_dir, case)
    trace_paths = trace_files(input_dir, case)
    iris_cfg = deep(case, "computational_experiment", "iris_experiment", default=None)
    iris = None
    if iris_cfg:
        try:
            iris = iris_experiment(case, input_dir)
        except Exception as exc:
            iris = {"status": "error", "reason": str(exc)}

    if not tables and not trace_paths and not iris_cfg:
        rb.data["uncertainty"].append("No table, trace set or computational-experiment configuration was found.")
        rb.finish("empty", "No experimental data to interpret.")
        rb.apply_contract({})
        rb.write()
        return 0

    schema = None
    obs = []
    if tables:
        # choose the table with the clearest value column
        best = None
        for t in tables:
            s = detect_schema(t)
            score = (2 if s["value"] else 0) + (2 if s["time"] else 0) + (1 if s["group"] else 0) + (1 if s["batch"] else 0)
            if best is None or score > best[0]:
                best = (score, t, s)
        if best and best[2]["value"]:
            schema = best[2]
            for t in tables:
                s = detect_schema(t)
                if s["value"]:
                    obs += table_observations(t, s, f"{t.source}:{t.sheet or t.name}" if hasattr(t, "source") else t.name,
                                              default_batch=t.sheet or t.name)
    traces, trace_anom, trace_notes = trace_features(trace_paths) if trace_paths else ([], [], [])
    notes = table_notes + trace_notes
    case_unit = deep(case, "unit", "units", default=None)
    if isinstance(case_unit, str):
        for o in obs:
            if not o.get("unit"):
                o["unit"] = case_unit
    quality = quality_report(obs, tables, notes)
    if schema is None and traces:
        quality["notes"].append("No tidy table with a detect value column; interpretation is based on trace features.")
    if schema is not None:
        quality["schema"] = schema
    if iris:
        quality["computational_experiment"] = iris.get("status")

    if not obs and not traces and not iris:
        rb.data["uncertainty"].append("Inputs were found but no usable numeric observations could be parsed.")
        rb.finish("partial", "No usable numeric observations.")
        rb.apply_contract({})
        rb.write()
        return 0

    trends = trend_rows(obs) if obs else []
    anomalies = anomaly_rows(obs, float(num(deep(case, "anomaly_threshold", default=3.5), 3.5))) if obs else []
    batch = batch_report(obs) if obs else {"batch_sizes": {}, "eta2_batch": None, "anova_p": None, "groups_in_single_batch": []}
    control = control_comparison(obs) if obs else {"control_present": False, "comparisons": [], "note": "No control detected."}
    saturation = saturation_check(obs) if obs else {"saturated": None, "reason": "no tidy values"}
    hyps = build_hypotheses(obs, trends, anomalies, batch, control, saturation, quality)
    follow = followups(hyps)

    ambiguities = quality["ambiguities"] + [
        "Cause is not identifiable from observational data alone; the listed follow-ups are discriminating tests.",
        "The robust-z threshold and BH alpha are method defaults; the case may specify different thresholds.",
    ]
    if not any(o.get("replicate") and o.get("replicate") != 1 for o in obs):
        ambiguities.append("No replicate column was found; replicate count is unknown and not inferred.")
    if iris:
        ambiguities.append("The Iris experiment is computational; estimator differences do not imply biological differences.")

    C.write_csv(out_dir / "observations.csv", obs)
    C.write_csv(out_dir / "anomalies.csv", anomalies)
    C.write_json(out_dir / "trend.json", {"trends": trends, "method": "per group/unit; OLS + Mann-Kendall; BH"})
    C.write_csv(out_dir / "batch_report.csv", batch.get("batch_rows") or [])
    C.write_json(out_dir / "batch_effect.json", batch)
    C.write_csv(out_dir / "control_comparison.csv", control.get("comparisons") or [])
    C.write_json(out_dir / "control_check.json", control)
    C.write_json(out_dir / "saturation.json", saturation)
    C.write_csv(out_dir / "hypotheses.csv", hyps)
    C.write_csv(out_dir / "followups.csv", follow)
    C.write_json(out_dir / "data_quality.json", quality)
    if traces:
        C.write_csv(out_dir / "trace_features.csv", traces)
        C.write_csv(out_dir / "trace_anomalies.csv", trace_anom)
    if iris:
        C.write_json(out_dir / "computational_experiment.json", iris)
        C.write_csv(out_dir / "fold_metrics.csv", iris.get("fold_metrics") or [])

    C.write_text(out_dir / "interpretation.md",
                 interpretation_markdown(obs, trends, anomalies, batch, control, saturation, hyps, follow,
                                         quality, traces, trace_anom, iris, notes, ambiguities))

    counts = {"tables": len(tables), "observations": len(obs), "traces": len(traces),
              "trace_anomalies": len(trace_anom), "anomalies": len(anomalies),
              "trends": len(trends), "hypotheses": len(hyps), "followups": len(follow),
              "saturated": saturation.get("saturated"), "control_present": control.get("control_present"),
              "iris_status": iris.get("status") if iris else None}
    rb.data["counts"] = counts
    rb.data["trend"] = {"trends": trends}
    rb.data["anomalies"] = anomalies
    rb.data["hypotheses"] = hyps
    rb.data["followups"] = follow
    rb.data["quality"] = quality
    rb.data["batch"] = batch
    rb.data["control"] = control
    rb.data["saturation"] = saturation
    rb.data["traces"] = {"features": traces, "anomalies": trace_anom}
    rb.data["computational_experiment"] = iris
    rb.data["interpretation"] = {"trend": trends, "anomalies": anomalies, "hypotheses": hyps,
                                 "followups": follow, "units": quality["units"]}

    rb.add_evidence("Trend slope and CI are computed per group/unit from the supplied rows.", "trend.json",
                    f"{len(trends)} trend(s)")
    rb.add_evidence("Anomalies are tied to row_id, sample, batch and robust z.", "anomalies.csv",
                    f"{len(anomalies)} outlier(s)")
    rb.add_evidence("Cause candidates carry evidence for and against and a discriminating follow-up.", "hypotheses.csv",
                    f"{len(hyps)} hypothesis(es)")
    rb.add_evidence("Control, batch and saturation checks are reported separately from the trend.", "control_check.json",
                    f"control={control.get('control_present')}, batch eta2={batch.get('eta2_batch')}")
    if traces:
        rb.add_evidence("Each bending trace is reduced to reproducible features.", "trace_features.csv", f"{len(traces)} trace(s)")
    if iris:
        rb.add_evidence("The Iris experiment is a deterministic computational comparison, not a wet-lab result.",
                        "computational_experiment.json", f"{iris.get('splits')} splits × {len(iris.get('estimators') or [])} estimators")

    if not control.get("control_present"):
        rb.data["uncertainty"].append("No control group detected; treatment comparisons are unadjusted and cannot separate assay drift.")
    if quality.get("unit_ambiguous"):
        rb.data["uncertainty"].append("More than one unit is present; values were not pooled across units.")
    if not quality.get("replicate_column_present") and obs:
        rb.data["uncertainty"].append("No replicate column was found; replicate count is unknown, not inferred.")
    if anomalies:
        rb.data["uncertainty"].append(f"{len(anomalies)} statistical outlier(s) were flagged; outlier status does not identify the cause.")
    if saturation.get("saturated"):
        rb.data["uncertainty"].append("Repeated values at the maximum are consistent with saturation; a dilution check is required before interpreting them as biology.")
    if iris and iris.get("status") != "ok":
        rb.data["uncertainty"].append("The Iris computational experiment could not run: " + str(iris.get("reason")))
    if iris and iris.get("status") == "ok":
        rb.data["uncertainty"].append("The Iris results are computational and do not constitute a wet-lab measurement or causal claim.")
    if not trends and obs:
        rb.data["uncertainty"].append("No trend could be estimated (fewer than three time points or no time column); this is not evidence of no effect.")
    if schema is None and obs:
        rb.data["uncertainty"].append("No single clear schema was detected; columns were inferred and are recorded in data_quality.json.")

    status = "ok"
    if schema is None and obs:
        status = "partial"
    if iris and iris.get("status") not in {"ok", None}:
        status = "partial"
    if not obs and not traces and not iris:
        status = "partial"
    rb.finish(status, f"{len(obs)} observation(s), {len(traces)} trace(s), {len(anomalies)} anomaly(ies), "
                      f"{len(hyps)} ranked hypotheses, {len(follow)} follow-up(s); "
                      f"control={control.get('control_present')}; Iris={iris.get('status') if iris else 'n/a'}.")
    rb.apply_contract({"trend": "trend", "anomalies": "anomalies", "hypotheses": "hypotheses",
                       "followups": "followups", "counts": "counts", "quality": "quality"})
    for p, kind in [(out_dir / "interpretation.md", "report"), (out_dir / "observations.csv", "table"),
                    (out_dir / "trend.json", "analysis"), (out_dir / "anomalies.csv", "table"),
                    (out_dir / "hypotheses.csv", "table"), (out_dir / "followups.csv", "table"),
                    (out_dir / "data_quality.json", "quality"), (out_dir / "batch_effect.json", "analysis"),
                    (out_dir / "control_check.json", "analysis"), (out_dir / "saturation.json", "analysis"),
                    (out_dir / "trace_features.csv", "table"), (out_dir / "trace_anomalies.csv", "table"),
                    (out_dir / "computational_experiment.json", "analysis"), (out_dir / "fold_metrics.csv", "table")]:
        if p.exists():
            rb.add_artifact(p, kind)
    rb.write()
    return 0


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Experimental result interpretation and anomaly analysis")
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--input-dir", default=None)
    return ap.parse_args(argv)


if __name__ == "__main__":
    sys.exit(run(parse_args()))
