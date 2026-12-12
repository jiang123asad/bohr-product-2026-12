#!/usr/bin/env python3
"""Statistical analysis and interpretation Skill.

Chooses a test from the design and the observed data, checks assumptions, reports
effect sizes with confidence intervals and exact p-values, applies a stated
multiplicity correction, and labels every result as confirmatory or exploratory.
No imputation, no test shopping, no post-hoc rewriting of the primary question.
"""
from __future__ import annotations

import argparse
import itertools
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

CHALLENGE_ID = "challenge-c0e1e220"
SKILL_NAME = "statistical-analysis-interpretation"
SEED = 20261212

try:
    import numpy as np  # type: ignore
    HAVE_NUMPY = True
except Exception:
    np = None
    HAVE_NUMPY = False
try:
    from scipy import stats as st  # type: ignore
    HAVE_SCIPY = True
except Exception:
    st = None
    HAVE_SCIPY = False


# --------------------------------------------------------------------------- #
# small statistical toolkit
# --------------------------------------------------------------------------- #


def _clean(values):
    return [float(v) for v in values if v is not None and math.isfinite(float(v))]


def mean(v):
    return sum(v) / len(v) if v else None


def sd(v):
    if len(v) < 2:
        return None
    m = mean(v)
    return math.sqrt(sum((x - m) ** 2 for x in v) / (len(v) - 1))


def quantile(v, q):
    v = sorted(v)
    if not v:
        return None
    if len(v) == 1:
        return v[0]
    pos = (len(v) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return v[lo] + (v[hi] - v[lo]) * (pos - lo)


def fmt_p(p):
    if p is None:
        return "not estimable"
    if p == 0:
        return "< 1e-300"
    if p < 0.001:
        return f"{p:.3e}"
    return f"{p:.4f}"


def fmt(x, digits=3):
    if x is None:
        return "NA"
    if isinstance(x, float):
        if abs(x) >= 1e5 or (abs(x) < 1e-3 and x != 0):
            return f"{x:.3e}"
        return f"{x:.{digits}f}"
    return str(x)


def holm(pvals: list[float]) -> list[float]:
    m = len(pvals)
    order = sorted(range(m), key=lambda i: pvals[i])
    adj = [1.0] * m
    running = 0.0
    for rank, idx in enumerate(order):
        val = min(1.0, (m - rank) * pvals[idx])
        running = max(running, val)
        adj[idx] = running
    return adj


def bh(pvals: list[float]) -> list[float]:
    m = len(pvals)
    order = sorted(range(m), key=lambda i: pvals[i])
    adj = [1.0] * m
    running = 1.0
    for rank in range(m - 1, -1, -1):
        idx = order[rank]
        val = min(running, pvals[idx] * m / (rank + 1))
        running = val
        adj[idx] = val
    return adj


def hedges_g(a, b):
    na, nb = len(a), len(b)
    if na < 2 or nb < 2:
        return None, None
    va, vb = sd(a) ** 2, sd(b) ** 2
    pooled = math.sqrt(((na - 1) * va + (nb - 1) * vb) / (na + nb - 2))
    if pooled == 0:
        return None, None
    d = (mean(a) - mean(b)) / pooled
    j = 1 - 3 / (4 * (na + nb) - 9)
    g = d * j
    se = math.sqrt((na + nb) / (na * nb) + g * g / (2 * (na + nb)))
    return g, se


def t_crit(df, alpha=0.05):
    try:
        return float(st.t.ppf(1 - alpha / 2, df))
    except Exception:
        return 1.96


def norm_crit(alpha=0.05):
    try:
        return float(st.norm.ppf(1 - alpha / 2))
    except Exception:
        return 1.96


def bootstrap_ci(fn, a, b, n_boot=1000, alpha=0.05, seed=SEED):
    if not HAVE_NUMPY or not HAVE_SCIPY:
        return None, None
    rng = np.random.default_rng(seed)
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    vals = []
    for _ in range(n_boot):
        aa = rng.choice(a, size=len(a), replace=True)
        bb = rng.choice(b, size=len(b), replace=True)
        try:
            v = fn(aa, bb)
        except Exception:
            continue
        if v is not None and math.isfinite(float(v)):
            vals.append(float(v))
    if len(vals) < 50:
        return None, None
    return float(np.quantile(vals, alpha / 2)), float(np.quantile(vals, 1 - alpha / 2))


def rank_biserial(a, b):
    if not HAVE_SCIPY:
        return None
    try:
        u = st.mannwhitneyu(a, b, alternative="two-sided").statistic
    except Exception:
        return None
    return 2 * float(u) / (len(a) * len(b)) - 1


def dunn_posthoc(groups: list[tuple[str, list[float]]], alpha=0.05):
    """Dunn's pairwise test after Kruskal-Wallis with tie correction and Holm."""
    all_vals = [v for _, g in groups for v in g]
    n = len(all_vals)
    if n == 0:
        return []
    ranks = {}
    if HAVE_SCIPY:
        r = st.rankdata(all_vals)
        pos = 0
        for label, g in groups:
            for i, v in enumerate(g):
                ranks[(label, i)] = float(r[pos + i])
            pos += len(g)
    tie_term = 0.0
    counts = {}
    for v in all_vals:
        counts[v] = counts.get(v, 0) + 1
    for t in counts.values():
        if t > 1:
            tie_term += t ** 3 - t
    out = []
    raw = []
    for (l1, g1), (l2, g2) in itertools.combinations(groups, 2):
        if not g1 or not g2:
            continue
        r1 = [ranks.get((l1, i), 0.0) for i in range(len(g1))]
        r2 = [ranks.get((l2, i), 0.0) for i in range(len(g2))]
        diff = (sum(r1) / len(r1)) - (sum(r2) / len(r2))
        se = math.sqrt((n * (n + 1) / 12 - tie_term / (12 * (n - 1))) * (1 / len(g1) + 1 / len(g2)))
        if se == 0:
            continue
        z = diff / se
        p = 2 * float(st.norm.sf(abs(z))) if HAVE_SCIPY else None
        raw.append({"group_a": l1, "group_b": l2, "mean_rank_diff": diff, "z": z, "p": p})
    if raw:
        adj = holm([r["p"] if r["p"] is not None else 1.0 for r in raw])
        for r, pa in zip(raw, adj):
            r["p_adjusted"] = pa
            r["method"] = "Dunn with Holm"
            r["significant"] = pa < alpha
    return raw


def games_howell_like(groups, alpha=0.05):
    """Pairwise Welch t tests with Holm correction (labeled honestly, not Games-Howell)."""
    raw = []
    for (l1, g1), (l2, g2) in itertools.combinations(groups, 2):
        if len(g1) < 2 or len(g2) < 2:
            continue
        res = welch_t(g1, g2)
        res.update({"group_a": l1, "group_b": l2})
        raw.append(res)
    if raw:
        adj = holm([r["p"] if r["p"] is not None else 1.0 for r in raw])
        for r, pa in zip(raw, adj):
            r["p_adjusted"] = pa
            r["method_posthoc"] = "pairwise Welch t + Holm"
            r["significant"] = pa < alpha
    return raw


def welch_t(a, b):
    na, nb = len(a), len(b)
    ma, mb = mean(a), mean(b)
    va, vb = sd(a) ** 2, sd(b) ** 2
    se = math.sqrt(va / na + vb / nb)
    if se == 0:
        return {"method": "Welch t-test", "ok": False, "reason": "zero standard error"}
    t = (ma - mb) / se
    df = (va / na + vb / nb) ** 2 / ((va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1))
    p = 2 * float(st.t.sf(abs(t), df)) if HAVE_SCIPY else None
    crit = t_crit(df)
    diff = ma - mb
    return {"method": "Welch t-test", "ok": True, "statistic": t, "df": df, "p": p,
            "mean_a": ma, "mean_b": mb, "mean_diff": diff,
            "mean_diff_ci": [diff - crit * se, diff + crit * se],
            "se_diff": se, "n_a": na, "n_b": nb}


def mann_whitney(a, b):
    try:
        res = st.mannwhitneyu(a, b, alternative="two-sided")
    except Exception as exc:
        return {"method": "Mann-Whitney U", "ok": False, "reason": str(exc)}
    r = 2 * float(res.statistic) / (len(a) * len(b)) - 1
    ci = bootstrap_ci(lambda x, y: float(np.median(x) - np.median(y)), a, b)
    return {"method": "Mann-Whitney U", "ok": True, "statistic": float(res.statistic),
            "p": float(res.pvalue), "rank_biserial": r, "rank_biserial_ci": list(ci) if ci[0] is not None else None,
            "median_a": quantile(a, 0.5), "median_b": quantile(b, 0.5),
            "median_diff": quantile(a, 0.5) - quantile(b, 0.5), "n_a": len(a), "n_b": len(b)}


def paired_t(a, b):
    diffs = [x - y for x, y in zip(a, b)]
    n = len(diffs)
    md = mean(diffs)
    s = sd(diffs)
    if not s:
        return {"method": "Paired t-test", "ok": False, "reason": "zero SD of differences"}
    se = s / math.sqrt(n)
    t = md / se
    df = n - 1
    p = 2 * float(st.t.sf(abs(t), df)) if HAVE_SCIPY else None
    crit = t_crit(df)
    dz = md / s
    return {"method": "Paired t-test", "ok": True, "statistic": t, "df": df, "p": p,
            "mean_diff": md, "mean_diff_ci": [md - crit * se, md + crit * se],
            "cohen_dz": dz, "n_pairs": n}


def wilcoxon(a, b):
    diffs = [x - y for x, y in zip(a, b)]
    try:
        res = st.wilcoxon(diffs, alternative="two-sided", zero_method="wilcox")
    except Exception as exc:
        return {"method": "Wilcoxon signed-rank", "ok": False, "reason": str(exc)}
    nz = [d for d in diffs if d != 0]
    r = None
    if nz:
        pos = sum(1 for d in nz if d > 0)
        neg = len(nz) - pos
        r = (pos - neg) / len(nz)
    ci = bootstrap_ci(lambda x, y: float(np.median(x - y)), a, b)
    return {"method": "Wilcoxon signed-rank", "ok": True, "statistic": float(res.statistic),
            "p": float(res.pvalue), "median_diff": quantile(diffs, 0.5),
            "median_diff_ci": list(ci) if ci[0] is not None else None,
            "rank_biserial": r, "n_pairs": len(diffs)}


def welch_anova(groups):
    res = C.welch_anova(groups)
    if not res.get("ok"):
        return res
    # effect size from group means
    allv = [v for g in groups for v in g]
    grand = mean(allv)
    ss_b = sum(len(g) * (mean(g) - grand) ** 2 for g in groups)
    ss_t = sum((v - grand) ** 2 for v in allv)
    k = len(groups)
    df_w = len(allv) - k
    ss_w = ss_t - ss_b
    ms_w = ss_w / df_w if df_w > 0 else None
    eta2 = ss_b / ss_t if ss_t > 0 else None
    omega2 = (ss_b - (k - 1) * ms_w) / (ss_t + ms_w) if ms_w and (ss_t + ms_w) > 0 else None
    res.update({"ss_between": ss_b, "ss_total": ss_t, "eta_squared": eta2,
                "omega_squared": omega2, "n_total": len(allv), "k": k})
    ci = None
    if HAVE_NUMPY:
        rng = np.random.default_rng(SEED)
        boot = []
        for _ in range(500):
            samples = [list(rng.choice(g, size=len(g), replace=True)) for g in groups]
            gg = mean([v for s in samples for v in s])
            sb = sum(len(s) * (mean(s) - gg) ** 2 for s in samples)
            stt = sum((v - gg) ** 2 for s in samples for v in s)
            if stt > 0:
                boot.append(sb / stt)
        if len(boot) > 50:
            ci = [float(np.quantile(boot, 0.025)), float(np.quantile(boot, 0.975))]
    res["eta_squared_ci"] = ci
    return res


def kruskal(groups):
    try:
        res = st.kruskal(*groups)
    except Exception as exc:
        return {"ok": False, "reason": str(exc)}
    allv = [v for g in groups for v in g]
    n = len(allv)
    k = len(groups)
    eps2 = (float(res.statistic) - k + 1) / (n - k) if n > k else None
    return {"ok": True, "method": "Kruskal-Wallis", "statistic": float(res.statistic),
            "df": k - 1, "p": float(res.pvalue), "epsilon_squared": eps2, "n_total": n, "k": k}


def friedman(groups):
    try:
        res = st.friedmanchisquare(*groups)
    except Exception as exc:
        return {"ok": False, "reason": str(exc)}
    return {"ok": True, "method": "Friedman test", "statistic": float(res.statistic),
            "df": len(groups) - 1, "p": float(res.pvalue), "k": len(groups),
            "n_blocks": len(groups[0])}


def chi_square(table):
    try:
        res = st.chi2_contingency(table, correction=False)
    except Exception as exc:
        return {"ok": False, "reason": str(exc)}
    chi2, p, dof, expected = res
    n = sum(sum(row) for row in table)
    r, c = len(table), len(table[0])
    v = math.sqrt(chi2 / (n * (min(r, c) - 1))) if n and min(r, c) > 1 else None
    small = sum(1 for row in expected for e in row if e < 5)
    return {"ok": True, "method": "Pearson chi-square", "statistic": float(chi2), "p": float(p),
            "df": int(dof), "cramers_v": v, "n": n, "expected_lt5_cells": small,
            "expected_lt5_fraction": small / (r * c)}


def fisher_2x2(table):
    try:
        res = st.fisher_exact(table)
    except Exception as exc:
        return {"ok": False, "reason": str(exc)}
    return {"method": "Fisher exact", "ok": True, "odds_ratio": float(res.statistic), "p": float(res.pvalue)}


def or_ci(a, b, c, d):
    if min(a, b, c, d) == 0:
        a, b, c, d = a + 0.5, b + 0.5, c + 0.5, d + 0.5
        corrected = True
    else:
        corrected = False
    orv = (a * d) / (b * c)
    se = math.sqrt(1 / a + 1 / b + 1 / c + 1 / d)
    return orv, [math.exp(math.log(orv) - 1.96 * se), math.exp(math.log(orv) + 1.96 * se)], corrected


def pearson(x, y):
    res = st.pearsonr(x, y)
    r = float(res[0])
    n = len(x)
    z = math.atanh(r) if abs(r) < 1 else None
    ci = None
    if z is not None and n > 3:
        se = 1 / math.sqrt(n - 3)
        ci = [math.tanh(z - 1.96 * se), math.tanh(z + 1.96 * se)]
    return {"method": "Pearson correlation", "r": r, "p": float(res[1]), "ci": ci, "n": n}


def spearman(x, y):
    res = st.spearmanr(x, y)
    r = float(res.statistic)
    n = len(x)
    ci = None
    if n > 3 and abs(r) < 1:
        z = math.atanh(r)
        se = 1.06 / math.sqrt(n - 3)
        ci = [math.tanh(z - 1.96 * se), math.tanh(z + 1.96 * se)]
    return {"method": "Spearman correlation", "rho": r, "p": float(res.pvalue), "ci": ci, "n": n}


# --------------------------------------------------------------------------- #
# design / column inference
# --------------------------------------------------------------------------- #


def norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")


def column_kind(table: C.Table, col: str) -> str:
    return C.infer_type(table.texts(col))["inferred_type"]


def choose_columns(table: C.Table, case: dict, task: str) -> dict:
    plan = C.deep_find(case, ["analysis_plan", "statistical_plan", "plan"]) or {}
    if not isinstance(plan, dict):
        plan = {}
    explicit_outcome = (plan.get("outcome") or plan.get("dependent_variable") or
                        C.deep_find(case, ["outcome", "dependent_variable", "response", "endpoint"]))
    explicit_group = (plan.get("group") or plan.get("factor") or
                      C.deep_find(case, ["group", "factor", "treatment", "condition", "arm", "grouping"]))
    explicit_subject = plan.get("subject") or C.deep_find(case, ["subject", "subject_id", "participant_id", "patient_id"])
    explicit_pre = plan.get("pre") or C.deep_find(case, ["pre", "before", "baseline"])
    explicit_post = plan.get("post") or C.deep_find(case, ["post", "after", "followup", "follow_up"])

    cols = table.columns
    def match(name):
        if not name or not isinstance(name, str):
            return None
        for c in cols:
            if c == name or norm(c) == norm(name):
                return c
        return None

    outcome = match(explicit_outcome)
    group = match(explicit_group)
    subject = match(explicit_subject)
    pre, post = match(explicit_pre), match(explicit_post)

    numeric = [c for c in cols if column_kind(table, c) == "number" and not norm(c).endswith("_id")]
    categorical = [c for c in cols if column_kind(table, c) in {"categorical", "text"} and
                   not norm(c).endswith("_id") and 1 < len({str(v).strip() for v in table.texts(c) if str(v).strip()}) <= 12]
    if not group:
        ranked = []
        for c in categorical:
            vals = [str(v).strip() for v in table.texts(c) if str(v).strip()]
            counts = {}
            for v in vals:
                counts[v] = counts.get(v, 0) + 1
            if len(counts) < 2:
                continue
            balance = min(counts.values()) / max(counts.values())
            hint = 1.0 if norm(c) in {"group", "treatment", "condition", "arm", "cohort", "class", "site"} else 0.0
            ranked.append((hint + balance, c))
        if ranked:
            group = max(ranked)[1]
    if not outcome:
        exclude = {group, subject, pre, post}
        candidates = [c for c in numeric if c not in exclude]
        if candidates:
            outcome = candidates[0]
    if not pre or not post:
        for a, b in itertools.permutations(cols, 2):
            if norm(a) in {"pre", "before", "baseline"} and norm(b) in {"post", "after", "followup", "follow_up"}:
                pre, post = a, b
                break

    outcomes = plan.get("outcomes") or plan.get("outcome_list")
    if isinstance(outcomes, list):
        outcomes = [match(o) for o in outcomes]
        outcomes = [o for o in outcomes if o]
    else:
        outcomes = [outcome] if outcome else [c for c in numeric if c not in {group, subject, pre, post}][:6]

    return {"outcome": outcome, "outcomes": outcomes, "group": group, "subject": subject,
            "pre": pre, "post": post, "explicit": bool(explicit_outcome or explicit_group or plan),
            "plan": plan, "numeric": numeric, "categorical": categorical}


# --------------------------------------------------------------------------- #
# analysis
# --------------------------------------------------------------------------- #


def descriptives(table: C.Table, outcome: str, group: str | None) -> list[dict]:
    rows = []
    buckets: dict[str, list[float]] = {}
    missing = 0
    for rec in table.rows:
        v = C.parse_cell(rec.get(outcome))
        if v["value"] is None:
            missing += 1
            continue
        key = str(rec.get(group)).strip() if group else "all"
        if group and (key == "" or key.lower() in C.MISSING_TOKENS):
            missing += 1
            continue
        buckets.setdefault(key, []).append(float(v["value"]))
    for key, vals in sorted(buckets.items()):
        s = C.summary_stats(vals)
        sk = None
        ku = None
        if HAVE_SCIPY and len(vals) >= 3:
            try:
                sk = float(st.skew(vals, bias=False))
                ku = float(st.kurtosis(vals, bias=False))
            except Exception:
                pass
        rows.append({"outcome": outcome, "group": key, **s, "skewness": sk, "kurtosis": ku})
    return rows, missing


def shapiro_check(vals: list[float], alpha: float) -> dict:
    n = len(vals)
    if n < 3:
        return {"test": "Shapiro-Wilk", "n": n, "p": None, "normal": False,
                "note": "n<3; normality not testable"}
    if n > 5000:
        try:
            res = st.normaltest(vals)
            return {"test": "D'Agostino K2", "n": n, "p": float(res.pvalue),
                    "normal": float(res.pvalue) > alpha, "note": "n>5000"}
        except Exception:
            return {"test": "Shapiro-Wilk", "n": n, "p": None, "normal": False, "note": "test failed"}
    try:
        p = float(st.shapiro(vals).pvalue)
    except Exception as exc:
        return {"test": "Shapiro-Wilk", "n": n, "p": None, "normal": False, "note": str(exc)}
    return {"test": "Shapiro-Wilk", "n": n, "p": p, "normal": p > alpha,
            "note": "p>alpha is not proof of normality"}


def levene_check(groups, alpha):
    try:
        res = st.levene(*groups, center="median")
        return {"test": "Levene (median)", "statistic": float(res.statistic), "p": float(res.pvalue),
                "equal_variance": float(res.pvalue) > alpha}
    except Exception as exc:
        return {"test": "Levene (median)", "p": None, "equal_variance": None, "note": str(exc)}


def analyse_numeric(table, outcome, group, alpha, design="independent", subject=None,
                    pre=None, post=None, mode="exploratory", multiplicity="holm"):
    desc, missing = descriptives(table, outcome, group)
    n_used = sum(d["n"] for d in desc)
    result = {"id": f"num::{outcome}", "kind": "numeric_group", "outcome": outcome, "group": group,
              "n_used": n_used, "n_missing": missing, "descriptives": desc, "design": design,
              "mode": mode, "assumptions": [], "test": None, "effect": {}, "sensitivity": []}
    groups = []
    for d in desc:
        vals = []
        for rec in table.rows:
            if group and str(rec.get(group)).strip() != d["group"]:
                continue
            p = C.parse_cell(rec.get(outcome))
            if p["value"] is not None:
                vals.append(float(p["value"]))
        if len(vals) >= 2:
            groups.append((d["group"], vals))

    if design == "paired" and pre and post:
        pairs = []
        for rec in table.rows:
            a, b = C.parse_cell(rec.get(pre)), C.parse_cell(rec.get(post))
            if a["value"] is not None and b["value"] is not None:
                pairs.append((float(a["value"]), float(b["value"])))
        if len(pairs) >= 3:
            a = [p[0] for p in pairs]
            b = [p[1] for p in pairs]
            diffs = [x - y for x, y in pairs]
            sh = shapiro_check(diffs, alpha)
            result["assumptions"].append({"check": "normality_of_differences", **sh})
            if sh["normal"]:
                test = paired_t(a, b)
            else:
                test = wilcoxon(a, b)
            result["test"] = test
            result["effect"] = {"type": "cohen_dz" if test["method"] == "Paired t-test" else "rank_biserial",
                                "value": test.get("cohen_dz") if test["method"] == "Paired t-test" else test.get("rank_biserial"),
                                "ci": test.get("mean_diff_ci") if test["method"] == "Paired t-test" else test.get("median_diff_ci")}
            result["n_used"] = len(pairs)
        else:
            result["test"] = {"ok": False, "reason": "fewer than 3 complete pairs"}
        return result

    if len(groups) < 2:
        result["test"] = {"ok": False, "reason": "fewer than two groups with n>=2"}
        result["note"] = "Descriptive statistics only."
        return result

    normals = []
    for label, vals in groups:
        sh = shapiro_check(vals, alpha)
        normals.append(sh["normal"])
        result["assumptions"].append({"group": label, "check": "normality", **sh})
    lev = levene_check([g[1] for g in groups], alpha)
    result["assumptions"].append({"check": "variance_homogeneity", **lev})

    # outlier flag (robust z, not removed from the primary analysis)
    flagged = 0
    for _, vals in groups:
        med = quantile(vals, 0.5)
        mad = sorted(abs(v - med) for v in vals)
        mad = mad[len(mad) // 2] if mad else 0
        if mad > 0:
            flagged += sum(1 for v in vals if abs(0.6745 * (v - med) / mad) > 3.5)
    result["outlier_cells_flagged"] = flagged

    all_normal = all(normals)
    if len(groups) == 2:
        a, b = groups[0][1], groups[1][1]
        if all_normal:
            test = welch_t(a, b)
            test["selection_reason"] = "two independent groups; Shapiro p>alpha in both"
        else:
            test = mann_whitney(a, b)
            test["selection_reason"] = "two independent groups; Shapiro p<=alpha in at least one group"
        result["test"] = test
        g, se = hedges_g(a, b)
        result["effect"] = {"type": "hedges_g", "value": g,
                            "ci": [g - 1.96 * se, g + 1.96 * se] if g is not None and se else None,
                            "direction": "group_a_minus_group_b", "group_a": groups[0][0], "group_b": groups[1][0]}
    else:
        vals = [g[1] for g in groups]
        if all_normal:
            test = welch_anova(vals)
            test["selection_reason"] = ">=3 independent groups; Shapiro p>alpha in all groups"
        else:
            test = kruskal(vals)
            test["selection_reason"] = ">=3 independent groups; Shapiro p<=alpha in at least one group"
        result["test"] = test
        result["effect"] = {"type": "eta_squared" if all_normal else "epsilon_squared",
                            "value": test.get("eta_squared") if all_normal else test.get("epsilon_squared"),
                            "ci": test.get("eta_squared_ci")}
        result["posthoc"] = games_howell_like(groups, alpha) if all_normal else dunn_posthoc(groups, alpha)

    # sensitivity: recompute after removing robust-z outliers, clearly secondary
    if flagged and HAVE_SCIPY:
        trimmed = []
        for label, vals in groups:
            med = quantile(vals, 0.5)
            mad = sorted(abs(v - med) for v in vals)
            mad = mad[len(mad) // 2] if mad else 0
            keep = [v for v in vals if mad == 0 or abs(0.6745 * (v - med) / mad) <= 3.5]
            if len(keep) >= 2:
                trimmed.append((label, keep))
        if len(trimmed) == len(groups):
            if len(trimmed) == 2:
                t2 = welch_t(trimmed[0][1], trimmed[1][1]) if all_normal else mann_whitney(trimmed[0][1], trimmed[1][1])
            else:
                t2 = welch_anova([g[1] for g in trimmed]) if all_normal else kruskal([g[1] for g in trimmed])
            result["sensitivity"].append({"name": "excluding robust-z flagged values", "test": t2,
                                          "note": "Sensitivity only; not the primary result."})
    result["test"]["alpha"] = alpha
    return result


def analyse_categorical(table, outcome, group, alpha):
    levels_out = []
    levels_grp = []
    for rec in table.rows:
        a = str(rec.get(outcome)).strip() if rec.get(outcome) is not None else ""
        b = str(rec.get(group)).strip() if rec.get(group) is not None else ""
        if not a or not b or a.lower() in C.MISSING_TOKENS or b.lower() in C.MISSING_TOKENS:
            continue
        if a not in levels_out:
            levels_out.append(a)
        if b not in levels_grp:
            levels_grp.append(b)
    if len(levels_out) < 2 or len(levels_grp) < 2:
        return {"id": f"cat::{outcome}", "kind": "categorical", "ok": False,
                "reason": "need at least 2 levels in both variables"}
    table_counts = [[0] * len(levels_out) for _ in levels_grp]
    for rec in table.rows:
        a = str(rec.get(outcome)).strip() if rec.get(outcome) is not None else ""
        b = str(rec.get(group)).strip() if rec.get(group) is not None else ""
        if a in levels_out and b in levels_grp:
            table_counts[levels_grp.index(b)][levels_out.index(a)] += 1
    chi = chi_square(table_counts)
    n = sum(sum(r) for r in table_counts)
    result = {"id": f"cat::{outcome}", "kind": "categorical", "outcome": outcome, "group": group,
              "levels_outcome": levels_out, "levels_group": levels_grp, "table": table_counts,
              "n_used": n, "test": chi, "assumptions": []}
    if len(levels_out) == 2 and len(levels_grp) == 2:
        a, b = table_counts[0][0], table_counts[0][1]
        c, d = table_counts[1][0], table_counts[1][1]
        fisher = fisher_2x2([[a, b], [c, d]])
        orv, ci, corrected = or_ci(a, b, c, d)
        result["fisher"] = fisher
        result["effect"] = {"type": "odds_ratio", "value": orv, "ci": ci,
                            "zero_cell_correction": corrected,
                            "note": "OR for row1/col1 vs row2/col1; check the 2x2 table orientation."}
        if chi.get("expected_lt5_fraction", 0) > 0.2:
            result["test"] = fisher
            result["test"]["selection_reason"] = "expected counts <5 in >20% cells; Fisher exact used"
    else:
        result["effect"] = {"type": "cramers_v", "value": chi.get("cramers_v")}
    return result


def analyse_correlation(table, x, y, alpha):
    xs, ys = [], []
    for rec in table.rows:
        a, b = C.parse_cell(rec.get(x)), C.parse_cell(rec.get(y))
        if a["value"] is not None and b["value"] is not None:
            xs.append(float(a["value"]))
            ys.append(float(b["value"]))
    if len(xs) < 4:
        return {"id": f"corr::{x}::{y}", "kind": "correlation", "ok": False, "reason": "fewer than 4 pairs"}
    shx, shy = shapiro_check(xs, alpha), shapiro_check(ys, alpha)
    if shx["normal"] and shy["normal"]:
        test = pearson(xs, ys)
    else:
        test = spearman(xs, ys)
    return {"id": f"corr::{x}::{y}", "kind": "correlation", "x": x, "y": y,
            "n_used": len(xs), "test": test,
            "assumptions": [{"check": "normality_x", **shx}, {"check": "normality_y", **shy}]}


# --------------------------------------------------------------------------- #
# orchestration
# --------------------------------------------------------------------------- #


def build_analyses(tables: list[C.Table], case: dict, task: str) -> tuple[list[dict], dict, list[str]]:
    notes = []
    plan = C.deep_find(case, ["analysis_plan", "statistical_plan", "plan"]) or {}
    if not isinstance(plan, dict):
        plan = {}
    alpha = float(plan.get("alpha") or C.deep_find(case, ["alpha", "significance_level"]) or 0.05)
    mult = str(plan.get("multiplicity") or C.deep_find(case, ["multiplicity", "multiple_comparison"]) or "holm").lower()
    if mult in {"none", "no", "false"}:
        mult = "none"
    mode = str(plan.get("mode") or plan.get("analysis_type") or
               C.deep_find(case, ["mode", "analysis_type", "confirmatory"]) or "").lower()
    low_task = (task or "").lower()
    if "confirmatory" in low_task or "primary endpoint" in low_task or "确证" in (task or ""):
        mode = "confirmatory"
    if not mode or mode not in {"confirmatory", "exploratory"}:
        mode = "exploratory"
        notes.append("No pre-specified confirmatory analysis was declared; all results are labelled exploratory.")

    analyses = []
    used = None
    for table in tables:
        cols = choose_columns(table, case, task)
        if cols["group"] and cols["outcomes"]:
            used = table
            break
    if used is None:
        used = max(tables, key=len)
        cols = choose_columns(used, case, task)

    group = cols["group"]
    subject = cols["subject"]
    design = str(plan.get("design") or ("paired" if plan.get("paired") else "independent")).lower()
    outcomes = cols["outcomes"] or []

    if cols["pre"] and cols["post"] and (design == "paired" or plan.get("paired")):
        analyses.append(analyse_numeric(used, cols["post"], None, alpha, design="paired",
                                        pre=cols["pre"], post=cols["post"], mode=mode,
                                        multiplicity=mult))
    for outcome in outcomes[:8]:
        if not group:
            continue
        kind = column_kind(used, outcome)
        if kind != "number":
            continue
        a = analyse_numeric(used, outcome, group, alpha, design="independent",
                            mode=mode, multiplicity=mult)
        if subject and design == "paired":
            a["note"] = "Paired structure detected but not used for this outcome; see pre/post analysis."
        analyses.append(a)

    # categorical association if a categorical outcome/group pair exists
    if group:
        for cand in cols["categorical"]:
            if cand == group:
                continue
            if len({str(v).strip() for v in used.texts(cand) if str(v).strip()}) <= 6:
                analyses.append(analyse_categorical(used, cand, group, alpha))
                break
    # correlation if no grouping
    if not analyses and len(cols["numeric"]) >= 2:
        analyses.append(analyse_correlation(used, cols["numeric"][0], cols["numeric"][1], alpha))
    if not analyses:
        notes.append("No analysable outcome/group pair was detected.")

    # multiplicity across the primary outcome tests
    primary = [a for a in analyses if a.get("kind") == "numeric_group" and a.get("test", {}).get("p") is not None]
    if mult != "none" and len(primary) > 1:
        ps = [a["test"]["p"] for a in primary]
        adj = holm(ps) if mult.startswith("holm") else bh(ps) if mult in {"bh", "fdr", "benjamini"} else ps
        for a, pa in zip(primary, adj):
            a["test"]["p_adjusted"] = pa
            a["test"]["multiplicity"] = f"{mult} across {len(primary)} outcome tests"
            a["test"]["significant_adjusted"] = pa < alpha
    else:
        for a in primary:
            a["test"]["p_adjusted"] = a["test"].get("p")
            a["test"]["multiplicity"] = "none (single primary test)"

    return analyses, {"alpha": alpha, "multiplicity": mult, "mode": mode,
                      "design": design, "group": group, "outcomes": outcomes,
                      "subject": subject, "pre": cols["pre"], "post": cols["post"],
                      "table": used.name, "plan_explicit": cols["explicit"]}, notes


def interpret(a: dict, alpha: float) -> str:
    test = a.get("test") or {}
    if not test.get("ok", True):
        return f"Not estimable: {test.get('reason', 'test failed')}."
    p = test.get("p")
    eff = a.get("effect") or {}
    if p is None:
        return "Test produced no p-value; report descriptives only."
    direction = ""
    if "mean_diff" in test:
        direction = f"mean difference {fmt(test['mean_diff'])} (95% CI {fmt(test.get('mean_diff_ci', [None])[0])} to {fmt(test.get('mean_diff_ci', [None, None])[1])})"
    elif "median_diff" in test:
        direction = f"median difference {fmt(test['median_diff'])}"
    elif "rank_biserial" in test:
        direction = f"rank-biserial r = {fmt(test['rank_biserial'])}"
    sig = "statistically significant at alpha" if p < alpha else "not statistically significant at alpha"
    mode = a.get("mode", "exploratory")
    caution = ("Exploratory result; it is a hypothesis for confirmation, not proof."
               if mode != "confirmatory" else "Pre-specified confirmatory comparison.")
    return (f"{test.get('method')}: p = {fmt_p(p)} ({sig} = {alpha}); {direction}; "
            f"effect {eff.get('type')} = {fmt(eff.get('value'))}. {caution}")


def write_report(path: Path, result: dict, analyses: list[dict], plan: dict, tables: list[C.Table]) -> None:
    lines = ["# Statistical analysis report", "",
             f"- Case: `{result['case_id']}`",
             f"- Analysis mode: **{plan['mode']}** (alpha = {plan['alpha']}, multiplicity = {plan['multiplicity']})",
             f"- Table analysed: `{plan['table']}`; rows: {result['counts']['input_rows']}; after exact-duplicate removal: {result['counts']['rows_analysed']}",
             f"- Missing values: complete-case per analysis; no imputation.",
             "", "## Analysis decisions", ""]
    for a in analyses:
        lines.append(f"- **{a['id']}** ({a.get('kind')}): n={a.get('n_used')}, missing={a.get('n_missing', 0)}; "
                     f"mode={a.get('mode', plan['mode'])}.")
    lines += ["", "## Results", ""]
    for a in analyses:
        lines += [f"### {a['id']}", ""]
        test = a.get("test") or {}
        if a.get("descriptives"):
            lines += ["| Group | n | Mean | SD | Median | IQR |", "|---|---:|---:|---:|---:|---:|"]
            for d in a["descriptives"]:
                lines.append(f"| {d['group']} | {d['n']} | {fmt(d.get('mean'))} | {fmt(d.get('sd'))} | "
                             f"{fmt(d.get('median'))} | {fmt(d.get('q1'))}–{fmt(d.get('q3'))} |")
            lines.append("")
        if test:
            lines.append(f"- Method: **{test.get('method', 'n/a')}**; statistic = {fmt(test.get('statistic'))}; "
                         f"df = {fmt(test.get('df'))}; p = **{fmt_p(test.get('p'))}**"
                         + (f"; p adjusted = **{fmt_p(test.get('p_adjusted'))}**" if test.get("p_adjusted") is not None else "") + ".")
            if test.get("selection_reason"):
                lines.append(f"- Selection: {test['selection_reason']}.")
            eff = a.get("effect") or {}
            if eff.get("value") is not None:
                ci = eff.get("ci")
                lines.append(f"- Effect: {eff.get('type')} = {fmt(eff.get('value'))}"
                             + (f" (95% CI {fmt(ci[0])} to {fmt(ci[1])})" if ci else "") + ".")
            lines.append(f"- Interpretation: {interpret(a, plan['alpha'])}")
        if a.get("posthoc"):
            lines += ["", "| Pair | p | p adjusted | Significant |", "|---|---:|---:|---|"]
            for ph in a["posthoc"]:
                lines.append(f"| {ph.get('group_a')} vs {ph.get('group_b')} | {fmt_p(ph.get('p'))} | "
                             f"{fmt_p(ph.get('p_adjusted'))} | {ph.get('significant')} |")
        if a.get("assumptions"):
            lines += ["", "| Check | Result | Note |", "|---|---|---|"]
            for ch in a["assumptions"]:
                lines.append(f"| {ch.get('check')} | p={fmt_p(ch.get('p'))} | {ch.get('note', '')} |")
        if a.get("sensitivity"):
            lines.append("")
            for s in a["sensitivity"]:
                t2 = s["test"]
                lines.append(f"- Sensitivity ({s['name']}): p = {fmt_p(t2.get('p'))}; not the primary result.")
        lines.append("")
    lines += ["## Limits", ""]
    for u in result.get("uncertainty") or ["None recorded."]:
        lines.append(f"- {u}")
    C.write_text(path, "\n".join(lines) + "\n")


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
    if args.stage == "finalize" and Path(args.work, "stats_plan.json").exists():
        try:
            override = C.read_json(Path(args.work) / "stats_plan.json")
            if isinstance(override, dict):
                base_plan = C.deep_find(case, ["analysis_plan", "statistical_plan", "plan"]) or {}
                if not isinstance(base_plan, dict):
                    base_plan = {}
                merged = {k: v for k, v in base_plan.items() if k != "note"}
                merged.update({k: v for k, v in override.items() if k != "note"})
                case["analysis_plan"] = merged
                rb.data["change_records"].append({"at": C.utc_now(), "action": "agent stats_plan merged", "version": "1.0.0"})
        except Exception as exc:
            rb.data["uncertainty"].append(f"Agent stats_plan unreadable ({exc}); baseline plan used.")

    data_files = C.discover_files(input_dir, case, C.DATA_SUFFIXES)
    tables: list[C.Table] = []
    for f in data_files:
        got = C.read_tables(f)
        for t in got:
            if t.columns:
                tables.append(t)
        if got:
            rb.add_source(f)
    if not tables:
        rb.finish("empty", "No tabular data found for statistical analysis.")
        rb.data["uncertainty"].append("No readable tables under the input directory.")
        rb.apply_contract({})
        rb.write()
        return 0
    if not HAVE_SCIPY:
        rb.data["uncertainty"].append("scipy is not installed: descriptive statistics were produced, inferential tests were not run.")
    if not HAVE_NUMPY:
        rb.data["uncertainty"].append("numpy is not installed: bootstrap confidence intervals were skipped.")

    # exact duplicate removal (documented)
    dup_total = 0
    cleaned_tables = []
    dup_records = []
    for table in tables:
        seen = {}
        keep = []
        for row in table.rows:
            key = tuple(str(row.get(c)).strip().lower() for c in table.columns)
            if key in seen:
                dup_total += 1
                dup_records.append({"table": table.name, "source_row": row.get("__row__"),
                                    "duplicate_of": seen[key]})
                continue
            seen[key] = row.get("__row__")
            keep.append(row)
        cleaned_tables.append(C.Table(table.name, table.columns, keep, table.source, table.sheet, table.notes))
    tables = cleaned_tables

    if not HAVE_SCIPY:
        rb.data["counts"] = {"input_rows": sum(len(t) for t in tables) + dup_total, "rows_analysed": sum(len(t) for t in tables),
                             "exact_duplicates_removed": dup_total, "tests_run": 0}
        rb.finish("partial", "Descriptive-only output: scipy is missing, so no inferential test was run.")
        rb.apply_contract({})
        rb.write()
        return 0

    analyses, plan, notes = build_analyses(tables, case, task)
    alpha = plan["alpha"]
    for a in analyses:
        a["mode"] = plan["mode"] if plan["mode"] else "exploratory"
        a["interpretation"] = interpret(a, alpha)

    # write plan template for the agent pass
    C.write_json(out_dir / "stats_plan.json", {
        "note": "Baseline plan and the settings actually used. Edit and copy to /app/work/stats_plan.json before --stage finalize.",
        "alpha": alpha, "multiplicity": plan["multiplicity"], "mode": plan["mode"],
        "design": plan["design"], "table": plan["table"], "group": plan["group"],
        "outcomes": plan["outcomes"], "subject": plan["subject"],
        "pre": plan["pre"], "post": plan["post"],
        "confirmatory_requires": "a pre-specified primary outcome declared in the case, not chosen after seeing p-values",
    })

    # tables
    desc_rows = []
    assumption_rows = []
    test_rows = []
    for a in analyses:
        for d in a.get("descriptives") or []:
            desc_rows.append({**d, "analysis": a["id"], "mode": a.get("mode")})
        for ch in a.get("assumptions") or []:
            assumption_rows.append({"analysis": a["id"], "outcome": a.get("outcome"),
                                    "group": ch.get("group", ""), "check": ch.get("check"),
                                    "test": ch.get("test"), "statistic": ch.get("statistic"),
                                    "p": ch.get("p"), "conclusion": ch.get("normal", ch.get("equal_variance")),
                                    "note": ch.get("note", "")})
        t = a.get("test") or {}
        eff = a.get("effect") or {}
        ci = eff.get("ci")
        test_rows.append({
            "analysis": a["id"], "kind": a.get("kind"), "outcome": a.get("outcome"),
            "group": a.get("group"), "method": t.get("method"), "statistic": t.get("statistic"),
            "df": t.get("df"), "p_exact": t.get("p"), "p_adjusted": t.get("p_adjusted"),
            "multiplicity": t.get("multiplicity"), "n_used": a.get("n_used"),
            "n_missing": a.get("n_missing"), "effect_type": eff.get("type"),
            "effect_value": eff.get("value"), "effect_ci_low": ci[0] if ci else None,
            "effect_ci_high": ci[1] if ci else None,
            "mode": a.get("mode"), "alpha": alpha,
            "significant": (t.get("p") is not None and t.get("p") < alpha),
            "significant_adjusted": (t.get("p_adjusted") is not None and t.get("p_adjusted") < alpha),
            "interpretation": a.get("interpretation"),
        })
    C.write_csv(out_dir / "descriptives.csv", desc_rows,
                ["analysis", "outcome", "group", "n", "missing", "mean", "sd", "se", "median",
                 "q1", "q3", "min", "max", "range", "skewness", "kurtosis", "mode"])
    C.write_csv(out_dir / "assumptions.csv", assumption_rows,
                ["analysis", "outcome", "group", "check", "test", "statistic", "p", "conclusion", "note"])
    C.write_csv(out_dir / "tests.csv", test_rows,
                ["analysis", "kind", "outcome", "group", "method", "statistic", "df", "p_exact",
                 "p_adjusted", "multiplicity", "n_used", "n_missing", "effect_type", "effect_value",
                 "effect_ci_low", "effect_ci_high", "mode", "alpha", "significant", "significant_adjusted",
                 "interpretation"])

    counts = {
        "input_rows": sum(len(t) for t in tables) + dup_total,
        "rows_analysed": sum(len(t) for t in tables),
        "exact_duplicates_removed": dup_total,
        "analyses": len(analyses),
        "tests_run": len([a for a in analyses if (a.get("test") or {}).get("p") is not None]),
        "missing_excluded": sum(a.get("n_missing", 0) for a in analyses),
        "outliers_flagged": sum(a.get("outlier_cells_flagged", 0) for a in analyses),
        "multiplicity_family_size": len([a for a in analyses if (a.get("test") or {}).get("p_adjusted") is not None]),
        "confirmatory_tests": len([a for a in analyses if a.get("mode") == "confirmatory"]),
        "exploratory_tests": len([a for a in analyses if a.get("mode") == "exploratory"]),
    }
    rb.data["counts"] = counts
    rb.data["analysis_plan"] = {k: v for k, v in plan.items() if k != "plan"}
    rb.data["analyses"] = analyses
    rb.data["descriptives"] = desc_rows
    rb.data["assumption_checks"] = assumption_rows
    rb.data["tests"] = test_rows
    rb.data["duplicates_removed"] = dup_records[:200]
    rb.data["mode"] = plan["mode"]
    rb.data["alpha"] = alpha
    rb.data["multiplicity"] = plan["multiplicity"]
    rb.data["notes"] = notes
    rb.data["claim_strength"] = ("confirmatory" if plan["mode"] == "confirmatory"
                                 else "exploratory; do not describe as proof or as a confirmed effect")

    for a in analyses:
        if a.get("test", {}).get("p") is not None:
            rb.add_evidence(a["interpretation"], "tests.csv", a["id"], quote=None)
    if dup_total:
        rb.add_evidence(f"{dup_total} exact duplicate rows removed before analysis.",
                        "result.json", "duplicates_removed")

    if plan["mode"] != "confirmatory":
        rb.data["uncertainty"].append("No confirmatory primary endpoint was declared; p-values are exploratory and are not corrected for all possible questions.")
    if counts["multiplicity_family_size"] > 1:
        rb.data["uncertainty"].append(f"Multiplicity correction '{plan['multiplicity']}' was applied across {counts['multiplicity_family_size']} primary tests; post-hoc families are corrected separately.")
    if any((a.get("test") or {}).get("n_used") is not None for a in analyses):
        small = [a["id"] for a in analyses if isinstance(a.get("n_used"), int) and a["n_used"] < 20]
        if small:
            rb.data["uncertainty"].append("Small samples (<20) in: " + ", ".join(small) + "; normality checks have low power.")
    if dup_total:
        rb.data["uncertainty"].append(f"{dup_total} exact duplicate rows were removed; confirm they are export artefacts, not legitimate replicates.")
    if counts["outliers_flagged"]:
        rb.data["uncertainty"].append(f"{counts['outliers_flagged']} values were flagged as robust-z outliers; the primary test retains them and a labelled sensitivity analysis excludes them.")
    for note in notes:
        rb.data["uncertainty"].append(note)

    write_report(out_dir / "report.md", rb.data, analyses, plan, tables)
    status = "ok" if analyses and any((a.get("test") or {}).get("p") is not None for a in analyses) else "partial"
    rb.finish(status, f"Ran {counts['tests_run']} inferential test(s) across {len(analyses)} analyses on {counts['rows_analysed']} rows; "
                      f"mode={plan['mode']}, alpha={alpha}, multiplicity={plan['multiplicity']}.")
    rb.apply_contract({"analyses": "analyses", "tests": "tests", "descriptives": "descriptives",
                       "assumptions": "assumption_checks", "counts": "counts",
                       "analysis_plan": "analysis_plan", "duplicates": "duplicates_removed"})
    for name, kind in [("report.md", "report"), ("tests.csv", "table"), ("descriptives.csv", "table"),
                       ("assumptions.csv", "table"), ("stats_plan.json", "plan")]:
        p = out_dir / name
        if p.exists():
            rb.add_artifact(p, kind)
    rb.write()
    return 0


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Statistical analysis and interpretation")
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--input-dir", default=None)
    ap.add_argument("--stage", default="prepare", choices=["prepare", "finalize"])
    return ap.parse_args(argv)


if __name__ == "__main__":
    sys.exit(run(parse_args()))
