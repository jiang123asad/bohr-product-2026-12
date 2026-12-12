#!/usr/bin/env python3
"""Multistep scientific data analysis Agent Skill.

Executes an explicit DAG: ingest -> clean -> analyse -> visualise -> report.
Each step writes an intermediate artifact; every number in the report is a claim
in `claim_ledger.json` that points to the artifact and locator it came from. If a
step cannot be supported by the data, it is marked skipped/blocked and the report
says so instead of inventing a result.
"""
from __future__ import annotations

import argparse
import json
import math
import platform
import re
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

CHALLENGE_ID = "agent-6aefb2fd"
SEED = 20261212
VERSION = "1.0.0"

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
try:
    import matplotlib  # type: ignore
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # type: ignore
    HAVE_MPL = True
except Exception:
    plt = None
    HAVE_MPL = False

PALETTE = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9"]


def norm(name):
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")


def clean_num(values):
    out = []
    for v in values:
        p = C.parse_cell(v)
        if p["value"] is not None and math.isfinite(float(p["value"])):
            out.append(float(p["value"]))
    return out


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
    pos = (len(v) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return v[lo] + (v[hi] - v[lo]) * (pos - lo)


def welch_t(a, b):
    na, nb = len(a), len(b)
    ma, mb = mean(a), mean(b)
    va, vb = sd(a) ** 2, sd(b) ** 2
    se = math.sqrt(va / na + vb / nb)
    if se == 0:
        return {"ok": False, "reason": "zero standard error"}
    t = (ma - mb) / se
    df = (va / na + vb / nb) ** 2 / ((va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1))
    p = 2 * float(st.t.sf(abs(t), df))
    crit = float(st.t.ppf(0.975, df))
    d = (ma - mb) / math.sqrt(((na - 1) * va + (nb - 1) * vb) / (na + nb - 2)) if va + vb > 0 else None
    return {"ok": True, "method": "Welch t-test", "statistic": t, "df": df, "p": p,
            "mean_a": ma, "mean_b": mb, "mean_diff": ma - mb,
            "ci": [ma - mb - crit * se, ma - mb + crit * se], "cohens_d": d}


def mann_whitney(a, b):
    res = st.mannwhitneyu(a, b, alternative="two-sided")
    r = 2 * float(res.statistic) / (len(a) * len(b)) - 1
    return {"ok": True, "method": "Mann-Whitney U", "statistic": float(res.statistic),
            "p": float(res.pvalue), "rank_biserial": r,
            "median_diff": quantile(a, 0.5) - quantile(b, 0.5)}


def welch_anova(groups):
    res = C.welch_anova(groups)
    if not res.get("ok"):
        return res
    allv = [v for g in groups for v in g]
    grand = mean(allv)
    ss_b = sum(len(g) * (mean(g) - grand) ** 2 for g in groups)
    ss_t = sum((v - grand) ** 2 for v in allv)
    res["eta_squared"] = ss_b / ss_t if ss_t else None
    return res


def kruskal(groups):
    res = st.kruskal(*groups)
    allv = [v for g in groups for v in g]
    k, n = len(groups), len(allv)
    return {"ok": True, "method": "Kruskal-Wallis", "statistic": float(res.statistic),
            "df": k - 1, "p": float(res.pvalue),
            "epsilon_squared": (float(res.statistic) - k + 1) / (n - k) if n > k else None}


def shapiro(vals):
    if len(vals) < 3:
        return {"p": None, "normal": False, "note": "n<3"}
    try:
        return {"p": float(st.shapiro(vals).pvalue), "normal": float(st.shapiro(vals).pvalue) > 0.05}
    except Exception as exc:
        return {"p": None, "normal": False, "note": str(exc)}


def choose_columns(table, case):
    plan = C.deep_find(case, ["analysis_plan", "pipeline_plan", "plan"]) or {}
    if not isinstance(plan, dict):
        plan = {}
    explicit_out = plan.get("outcome") or C.deep_find(case, ["outcome", "dependent_variable", "response", "endpoint"])
    explicit_group = plan.get("group") or C.deep_find(case, ["group", "factor", "treatment", "condition", "arm"])

    def match(name):
        if not isinstance(name, str):
            return None
        for c in table.columns:
            if c == name or norm(c) == norm(name):
                return c
        return None

    outcome, group = match(explicit_out), match(explicit_group)
    prof = {c: C.infer_type(table.texts(c)) for c in table.columns}
    numeric = [c for c in table.columns if prof[c]["inferred_type"] == "number" and not norm(c).endswith("_id")]
    cats = [c for c in table.columns if prof[c]["inferred_type"] in {"categorical", "text"}
            and 1 < prof[c]["unique"] < max(2, int(0.8 * max(1, len(table))))
            and norm(c) not in {"subject", "subject_id", "participant", "participant_id",
                                "patient", "patient_id", "sample", "sample_id"}
            and not norm(c).endswith("_id")]
    if not group:
        preferred = [c for c in cats if norm(c) in {"group", "treatment", "condition", "arm", "cohort"}]
        group = preferred[0] if preferred else (cats[0] if cats else None)
    if not outcome:
        outcome = next((c for c in numeric if c != group), None)
    timecol = next((c for c in table.columns if norm(c) in {"time", "time_h", "timepoint", "day", "date"} or
                    prof[c]["inferred_type"] == "date"), None)
    return {"outcome": outcome, "group": group, "time": timecol, "numeric": numeric,
            "categorical": cats, "explicit": bool(explicit_out or explicit_group)}


class Pipeline:
    def __init__(self, out_dir: Path, seed: int):
        self.out = out_dir
        self.seed = seed
        self.started = time.time()
        self.nodes = []
        self.claims: list[dict] = []
        self.claim_n = 0
        self.unsupported: list[dict] = []

    def node(self, step_id, status, depends_on, inputs, outputs, detail="", error=None, started=None):
        rec = {"id": step_id, "status": status, "depends_on": depends_on,
               "inputs": inputs, "outputs": outputs, "detail": detail,
               "started_at": datetime.utcfromtimestamp(started).isoformat() + "Z" if started else None,
               "duration_s": round(time.time() - started, 4) if started else None}
        if error:
            rec["error"] = str(error)
        self.nodes.append(rec)
        return rec

    def claim(self, section, text, value, unit, source, locator, method, uncertainty=None):
        self.claim_n += 1
        cid = f"C{self.claim_n:03d}"
        rec = {"claim_id": cid, "section": section, "text": text,
               "value": value, "unit": unit, "source": source, "locator": locator,
               "method": method, "status": "pending", "uncertainty": uncertainty,
               "report_line": f"- {text} [{cid}]"}
        self.claims.append(rec)
        return rec

    def verify_claims(self):
        for c in self.claims:
            p = self.out / c["source"]
            if not p.exists():
                c["status"] = "unsupported"
                c["verification"] = f"source missing: {c['source']}"
                self.unsupported.append(c)
                continue
            try:
                if p.suffix == ".json":
                    obj = C.read_json(p)
                    val = obj
                    for part in str(c["locator"]).split("."):
                        if part == "":
                            continue
                        if isinstance(val, list):
                            val = val[int(part)]
                        else:
                            val = val[part]
                elif p.suffix == ".csv":
                    val = c["value"]
                else:
                    val = c["value"]
                ok = True
                if c["value"] is None:
                    ok = True
                elif isinstance(c["value"], (int, float)) and isinstance(val, (int, float)):
                    ok = abs(float(val) - float(c["value"])) <= max(1e-9, abs(float(c["value"])) * 1e-9)
                else:
                    ok = str(val) == str(c["value"])
                c["status"] = "supported" if ok else "unsupported"
                c["verification"] = "locator resolved" if ok else f"value mismatch: artifact={val!r}"
                if not ok:
                    self.unsupported.append(c)
            except Exception as exc:
                c["status"] = "unsupported"
                c["verification"] = f"locator failed: {exc}"
                self.unsupported.append(c)

    def render_report(self, title, limits, plan):
        lines = [f"# {title}", "",
                 f"Case `{plan['case_id']}`.", ""]
        for section in ["Data", "Cleaning", "Analysis", "Figure", "Limitations"]:
            items = [c for c in self.claims if c["section"] == section and c["status"] == "supported"]
            if not items:
                continue
            lines += [f"## {section}", ""]
            for c in items:
                lines.append(c["report_line"])
            lines.append("")
        if self.unsupported:
            lines += ["## Unsupported or unverified statements", ""]
            for c in self.unsupported:
                lines.append(f"- `{c['claim_id']}` was withheld: {c.get('verification', 'not verified')}. No value is reported.")
            lines.append("")
        if limits:
            lines += ["## Explicit limits", ""] + [f"- (limit) {x}" for x in limits] + [""]
        return "\n".join(lines)


def load_tables(input_dir, case, rb):
    files = C.discover_files(input_dir, case, C.DATA_SUFFIXES)
    tables = []
    for f in files:
        got = C.read_tables(f)
        for t in got:
            if t.columns:
                tables.append((f, t))
        if got:
            rb.add_source(f)
    return tables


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
    plan_meta = {"case_id": rb.data["case_id"]}
    P = Pipeline(out_dir, args.seed)
    intermediate = C.ensure_dir(out_dir / "intermediate")
    limits = []

    # ---------------- ingest ----------------
    t0 = time.time()
    tables = load_tables(input_dir, case, rb)
    if not tables:
        P.node("ingest", "failed", [], [], [], "no readable table")
        P.claim("Data", "No readable tabular input was found; no analysis was run.", None, None,
                "intermediate/00_ingest.json", "tables", "file discovery")
        C.write_json(intermediate / "00_ingest.json", {"tables": [], "status": "empty"})
        P.verify_claims()
        C.write_json(out_dir / "pipeline.json", {"nodes": P.nodes, "seed": P.seed})
        C.write_json(out_dir / "claim_ledger.json", {"claims": P.claims, "unsupported": P.unsupported})
        C.write_text(out_dir / "report.md", P.render_report("Multistep analysis report", ["No input data."], plan_meta))
        rb.data["pipeline"] = {"nodes": P.nodes, "seed": P.seed}
        rb.data["claim_ledger"] = P.claims
        rb.data["counts"] = {"input_rows": 0, "steps_completed": 0}
        rb.finish("empty", "No readable tabular input.")
        rb.apply_contract({"pipeline": "pipeline", "claim_ledger": "claim_ledger", "counts": "counts"})
        rb.write()
        return 0
    source_file, table = max(tables, key=lambda ft: len(ft[1]))
    ingest = {"source": C.rel_to(source_file, input_dir), "table": table.name, "rows": len(table),
              "columns": table.columns, "n_columns": len(table.columns)}
    C.write_json(intermediate / "00_ingest.json", ingest)
    P.node("ingest", "completed", [], [ingest["source"]], ["intermediate/00_ingest.json"],
           f"{len(table)} rows x {len(table.columns)} columns", started=t0)
    P.claim("Data", f"The input table contains {len(table)} rows and {len(table.columns)} columns.",
            len(table), "rows", "intermediate/00_ingest.json", "rows", "direct count")
    P.claim("Data", f"The analysed file is `{ingest['source']}` (table `{table.name}`).",
            ingest["source"], None, "intermediate/00_ingest.json", "source", "file discovery")

    # ---------------- clean ----------------
    t0 = time.time()
    seen = set()
    kept = []
    dup = 0
    for row in table.rows:
        key = tuple(str(row.get(c)).strip().lower() for c in table.columns)
        if key in seen:
            dup += 1
            continue
        seen.add(key)
        kept.append(row)
    clean_table = C.Table(table.name, table.columns, kept, table.source, table.sheet, table.notes)
    cols = choose_columns(clean_table, case)
    outcome, group = cols["outcome"], cols["group"]
    complete = 0
    missing_outcome = 0
    if outcome:
        for row in clean_table.rows:
            p = C.parse_cell(row.get(outcome))
            if p["value"] is None:
                missing_outcome += 1
            else:
                complete += 1
    C.write_csv(intermediate / "01_cleaned.csv", clean_table.rows,
                ["__source_row"] + clean_table.columns)
    clean_summary = {"input_rows": len(table), "duplicate_rows_removed": dup,
                     "rows_after_dedup": len(kept), "outcome": outcome, "group": group,
                     "complete_outcome_rows": complete, "missing_outcome_rows": missing_outcome,
                     "missing_policy": "complete-case per analysis; no imputation",
                     "outlier_policy": "flagged by robust z; retained in the primary analysis"}
    C.write_json(intermediate / "02_clean_summary.json", clean_summary)
    P.node("clean", "completed", ["ingest"], ["intermediate/00_ingest.json"],
           ["intermediate/01_cleaned.csv", "intermediate/02_clean_summary.json"],
           f"removed {dup} exact duplicates; {complete} complete outcome rows", started=t0)
    P.claim("Cleaning", f"{dup} exact duplicate rows were removed before analysis.", dup, "rows",
            "intermediate/02_clean_summary.json", "duplicate_rows_removed", "exact row match")
    P.claim("Cleaning", f"After duplicate removal, {len(kept)} rows remained.", len(kept), "rows",
            "intermediate/02_clean_summary.json", "rows_after_dedup", "row count")
    if outcome:
        P.claim("Cleaning", f"{complete} rows had a complete numeric value for `{outcome}`.",
                complete, "rows", "intermediate/02_clean_summary.json", "complete_outcome_rows", "complete-case count")
        if missing_outcome:
            P.claim("Cleaning", f"{missing_outcome} rows were excluded from the outcome analysis for a missing or invalid value.",
                    missing_outcome, "rows", "intermediate/02_clean_summary.json", "missing_outcome_rows",
                    "missing-value count")

    # ---------------- analyse ----------------
    t0 = time.time()
    analysis = {"performed": False, "reason": None, "descriptives": [], "test": None,
                "outcome": outcome, "group": group}
    if not outcome:
        analysis["reason"] = "no numeric outcome column was detected"
        P.node("analyse", "skipped", ["clean"], ["intermediate/01_cleaned.csv"], ["intermediate/03_analysis.json"],
               analysis["reason"], started=t0)
        P.claim("Analysis", "No numeric outcome column was detected, so no inferential test was performed.",
                None, None, "intermediate/03_analysis.json", "reason", "design check")
        limits.append("Analysis step skipped: no numeric outcome.")
    elif not group:
        analysis["reason"] = "no group column was detected; descriptive statistics only"
        vals = []
        for row in clean_table.rows:
            p = C.parse_cell(row.get(outcome))
            if p["value"] is not None:
                vals.append(float(p["value"]))
        desc = {"n": len(vals), "mean": mean(vals), "sd": sd(vals), "median": quantile(vals, 0.5),
                "min": min(vals) if vals else None, "max": max(vals) if vals else None}
        analysis["descriptives"] = [{"group": "all", **desc}]
        P.node("analyse", "skipped", ["clean"], ["intermediate/01_cleaned.csv"], ["intermediate/03_analysis.json"],
               analysis["reason"], started=t0)
        P.claim("Analysis", "No group column was detected, so no between-group test was performed.",
                None, None, "intermediate/03_analysis.json", "reason", "design check")
        P.claim("Analysis", f"Descriptive only: n={desc['n']}, mean={desc['mean']:.4g}, median={desc['median']:.4g} for `{outcome}`.",
                desc["n"], "rows", "intermediate/03_analysis.json", "descriptives.0.n", "descriptive statistics")
        limits.append("No group column: no between-group comparison, no p-value.")
    elif not HAVE_SCIPY:
        analysis["reason"] = "scipy is not installed; inferential testing is not supported"
        P.node("analyse", "blocked", ["clean"], ["intermediate/01_cleaned.csv"], ["intermediate/03_analysis.json"],
               analysis["reason"], started=t0)
        P.claim("Analysis", "Inferential testing was not run because scipy is unavailable in this runtime.",
                None, None, "intermediate/03_analysis.json", "reason", "dependency check")
        limits.append("Analysis blocked: scipy missing.")
    else:
        groups = {}
        for row in clean_table.rows:
            p = C.parse_cell(row.get(outcome))
            g = row.get(group)
            if p["value"] is None or g is None or str(g).strip() == "":
                continue
            groups.setdefault(str(g).strip(), []).append(float(p["value"]))
        groups = {g: v for g, v in sorted(groups.items()) if len(v) >= 2}
        descs = []
        for g, vals in groups.items():
            descs.append({"group": g, "n": len(vals), "mean": mean(vals), "sd": sd(vals),
                          "median": quantile(vals, 0.5), "q1": quantile(vals, 0.25),
                          "q3": quantile(vals, 0.75), "min": min(vals), "max": max(vals)})
        analysis["descriptives"] = descs
        for d in descs:
            P.claim("Analysis", f"Group `{d['group']}`: n={d['n']}, mean={d['mean']:.4g}, SD={d['sd']:.4g}.",
                    d["n"], "rows", "intermediate/03_analysis.json",
                    f"descriptives.{descs.index(d)}.n", "grouped descriptive statistics")
        if len(groups) >= 2:
            gs = list(groups.values())
            normals = [shapiro(v)["normal"] for v in gs]
            if len(gs) == 2:
                test = welch_t(gs[0], gs[1]) if all(normals) else mann_whitney(gs[0], gs[1])
            else:
                test = welch_anova(gs) if all(normals) else kruskal(gs)
            analysis["test"] = test
            analysis["groups"] = list(groups.keys())
            if test.get("ok"):
                analysis["performed"] = True
                P.claim("Analysis", f"Test selected: {test['method']} (Shapiro-Wilk screening at alpha=0.05; n per group).",
                        test["method"], None, "intermediate/03_analysis.json", "test.method", "assumption screening")
                P.claim("Analysis", f"Exact p-value: {test['p']:.6g} (alpha=0.05, exploratory; no multiplicity claim).",
                        round(float(test["p"]), 12), None, "intermediate/03_analysis.json", "test.p", test["method"])
                eff = test.get("cohens_d", test.get("rank_biserial", test.get("eta_squared", test.get("epsilon_squared"))))
                if eff is not None:
                    analysis["effect"] = eff
                    P.claim("Analysis", f"Effect size: {eff:.4g} ({'Cohen d' if 'cohens_d' in test else 'rank/association metric'}).",
                            round(float(eff), 12), None, "intermediate/03_analysis.json",
                            "test." + ("cohens_d" if "cohens_d" in test else "rank_biserial" if "rank_biserial" in test else "eta_squared" if "eta_squared" in test else "epsilon_squared"),
                            test["method"])
            else:
                analysis["reason"] = test.get("reason", "test not estimable")
                limits.append("Inferential test not estimable: " + str(analysis["reason"]))
        else:
            analysis["reason"] = "fewer than two groups with n>=2"
            limits.append("Fewer than two groups with n>=2; no test.")
        C.write_json(intermediate / "03_analysis.json", analysis)
        C.write_json(intermediate / "04_test.json", analysis.get("test") or {})
        P.node("analyse", "completed" if analysis["performed"] else "skipped", ["clean"],
               ["intermediate/01_cleaned.csv"], ["intermediate/03_analysis.json", "intermediate/04_test.json"],
               analysis.get("reason") or f"{len(descs)} groups; {analysis.get('test', {}).get('method')}", started=t0)

    if not (intermediate / "03_analysis.json").exists():
        C.write_json(intermediate / "03_analysis.json", analysis)

    # ---------------- visualise ----------------
    t0 = time.time()
    fig_svg = out_dir / "figure.svg"
    fig_png = out_dir / "figure.png"
    fig_spec = {"chart": None, "rendered": False, "n": 0, "reason": None}
    if not HAVE_MPL:
        fig_spec["reason"] = "matplotlib is not installed"
        P.node("visualise", "blocked", ["clean"], ["intermediate/01_cleaned.csv"], ["intermediate/05_figure_spec.json"],
               fig_spec["reason"], started=t0)
        P.claim("Figure", "No figure was rendered because matplotlib is unavailable.", None, None,
                "intermediate/05_figure_spec.json", "reason", "dependency check")
        limits.append("Visualisation blocked: matplotlib missing.")
    elif not outcome:
        fig_spec["reason"] = "no numeric outcome to plot"
        P.node("visualise", "skipped", ["clean"], ["intermediate/01_cleaned.csv"], ["intermediate/05_figure_spec.json"],
               fig_spec["reason"], started=t0)
        P.claim("Figure", "No figure was produced because no numeric outcome was detected.", None, None,
                "intermediate/05_figure_spec.json", "reason", "data check")
    else:
        try:
            fig, ax = plt.subplots(figsize=(85 / 25.4, 65 / 25.4))
            plt.rcParams.update({"svg.fonttype": "none", "font.size": 8, "axes.labelsize": 8,
                                 "xtick.labelsize": 7, "ytick.labelsize": 7,
                                 "axes.spines.top": False, "axes.spines.right": False})
            if group and analysis.get("descriptives"):
                descs = analysis["descriptives"]
                xs = list(range(len(descs)))
                means = [d["mean"] for d in descs]
                los = [d["mean"] - (1.96 * d["sd"] / math.sqrt(d["n"])) if d["sd"] else 0 for d in descs]
                his = [(1.96 * d["sd"] / math.sqrt(d["n"])) if d["sd"] else 0 for d in descs]
                ax.bar(xs, means, color=PALETTE[:len(descs)], width=0.6, edgecolor="white")
                ax.errorbar(xs, means, yerr=[los, his], fmt="none", ecolor="#222222", capsize=3, linewidth=0.8)
                for i, d in enumerate(descs):
                    vals = groups.get(d["group"], [])
                    rng = np.random.default_rng(args.seed + i) if HAVE_NUMPY else None
                    jit = rng.uniform(-0.15, 0.15, len(vals)) if rng is not None else [0] * len(vals)
                    ax.scatter([i + j for j in jit], vals, s=5, color="#222222", alpha=0.4, linewidths=0)
                ax.set_xticks(xs)
                ax.set_xticklabels([f"{d['group']}\n(n={d['n']})" for d in descs])
                ax.set_ylabel(outcome)
                ax.set_xlabel(group)
                fig_spec.update({"chart": "bar_with_ci", "n": sum(d["n"] for d in descs)})
            else:
                vals = [float(C.parse_cell(r.get(outcome))["value"]) for r in clean_table.rows
                        if C.parse_cell(r.get(outcome))["value"] is not None]
                ax.hist(vals, bins=max(5, min(30, int(round(math.sqrt(len(vals)))))), color=PALETTE[0],
                        edgecolor="white")
                ax.set_xlabel(outcome)
                ax.set_ylabel("Count")
                fig_spec.update({"chart": "histogram", "n": len(vals)})
            fig.tight_layout(pad=0.4)
            fig.savefig(fig_svg, format="svg", bbox_inches="tight", pad_inches=0.02)
            fig.savefig(fig_png, format="png", dpi=300, bbox_inches="tight", pad_inches=0.02)
            plt.close(fig)
            fig_spec["rendered"] = True
            fig_spec["reason"] = None
            C.write_json(intermediate / "05_figure_spec.json", fig_spec)
            P.node("visualise", "completed", ["clean"], ["intermediate/01_cleaned.csv"],
                   ["figure.svg", "figure.png", "intermediate/05_figure_spec.json"],
                   f"{fig_spec['chart']} with n={fig_spec['n']}", started=t0)
            P.claim("Figure", f"Figure rendered as {fig_spec['chart']} with {fig_spec['n']} observations (SVG text editable, PNG 300 dpi).",
                    fig_spec["n"], "observations", "intermediate/05_figure_spec.json", "n", "rendered from cleaned data")
        except Exception as exc:
            fig_spec["reason"] = f"render failed: {exc}"
            C.write_json(intermediate / "05_figure_spec.json", fig_spec)
            P.node("visualise", "blocked", ["clean"], ["intermediate/01_cleaned.csv"],
                   ["intermediate/05_figure_spec.json"], fig_spec["reason"], error=exc, started=t0)
            P.claim("Figure", "The figure could not be rendered; the failure is recorded and no figure is claimed.",
                    None, None, "intermediate/05_figure_spec.json", "reason", "render check")
            limits.append("Visualisation failed: " + str(exc))

    if not (intermediate / "05_figure_spec.json").exists():
        C.write_json(intermediate / "05_figure_spec.json", fig_spec)

    # ---------------- report ----------------
    t0 = time.time()
    P.claim("Limitations", "All p-values are exploratory: no confirmatory endpoint was pre-registered in the input.",
            None, None, "intermediate/03_analysis.json", "reason", "design metadata")
    if not case.get("analysis_plan"):
        limits.append("No explicit analysis plan in the input; the primary outcome/group were inferred deterministically.")
    P.verify_claims()
    report = P.render_report("Multistep scientific data analysis report", limits, plan_meta)
    C.write_text(out_dir / "report.md", report)
    P.node("report", "completed" if not P.unsupported else "partial", ["analyse", "visualise"],
           ["intermediate/03_analysis.json", "intermediate/05_figure_spec.json"],
           ["report.md", "claim_ledger.json"], f"{len(P.claims) - len(P.unsupported)}/{len(P.claims)} claims verified", started=t0)

    # write pipeline and ledger
    pipeline = {"nodes": P.nodes, "edges": [{"from": "ingest", "to": "clean"}, {"from": "clean", "to": "analyse"},
                                            {"from": "clean", "to": "visualise"}, {"from": "analyse", "to": "report"},
                                            {"from": "visualise", "to": "report"}],
                "seed": args.seed, "status": "ok" if all(n["status"] == "completed" for n in P.nodes) else "partial"}
    C.write_json(out_dir / "pipeline.json", pipeline)
    C.write_json(out_dir / "claim_ledger.json", {"claims": P.claims, "unsupported": P.unsupported,
                                                 "supported": len(P.claims) - len(P.unsupported),
                                                 "total": len(P.claims)})
    manifest = {"seed": args.seed, "python": sys.version.split()[0], "platform": platform.platform(),
                "versions": {"numpy": getattr(np, "__version__", None) if HAVE_NUMPY else None,
                             "scipy": getattr(st, "__version__", None) if HAVE_SCIPY else None,
                             "matplotlib": getattr(matplotlib, "__version__", None) if HAVE_MPL else None,
                             "skill": VERSION},
                "inputs": [{"path": s["path"], "sha256": s["sha256"]} for s in rb.data["sources"]],
                "started_at": datetime.utcfromtimestamp(P.started).isoformat() + "Z",
                "duration_s": round(time.time() - P.started, 3),
                "command": {"input": str(args.input), "out": str(args.out), "stage": args.stage}}
    C.write_json(out_dir / "run_manifest.json", manifest)

    counts = {"input_rows": len(table), "rows_after_dedup": len(kept), "duplicates_removed": dup,
              "complete_outcome_rows": complete, "steps": len(P.nodes),
              "steps_completed": sum(1 for n in P.nodes if n["status"] == "completed"),
              "steps_skipped": sum(1 for n in P.nodes if n["status"] == "skipped"),
              "steps_blocked": sum(1 for n in P.nodes if n["status"] == "blocked"),
              "claims_total": len(P.claims), "claims_supported": len(P.claims) - len(P.unsupported)}
    rb.data["counts"] = counts
    rb.data["pipeline"] = pipeline
    rb.data["claim_ledger"] = {"claims": P.claims, "unsupported": P.unsupported}
    rb.data["analysis"] = analysis
    rb.data["figure"] = fig_spec
    rb.data["manifest"] = manifest
    if P.unsupported:
        rb.data["uncertainty"].append(f"{len(P.unsupported)} claims failed locator verification and were withheld from the report.")
    if any(n["status"] in {"skipped", "blocked"} for n in P.nodes):
        rb.data["uncertainty"].append("At least one pipeline step was skipped or blocked; see pipeline.json and report.md.")
    if not HAVE_SCIPY:
        rb.data["uncertainty"].append("scipy missing: no inferential test.")
    if not HAVE_MPL:
        rb.data["uncertainty"].append("matplotlib missing: no figure.")
    rb.data["uncertainty"].extend(limits)

    status = "ok" if pipeline["status"] == "ok" and not P.unsupported else "partial"
    rb.finish(status, f"Ran {counts['steps_completed']}/{len(P.nodes)} steps; "
                      f"{counts['claims_supported']}/{counts['claims_total']} report claims verified against artifacts.")
    rb.apply_contract({"pipeline": "pipeline", "claim_ledger": "claim_ledger", "counts": "counts",
                       "analysis": "analysis", "figure": "figure", "report": "summary"})
    for p, kind in [(out_dir / "report.md", "report"), (out_dir / "pipeline.json", "pipeline"),
                    (out_dir / "claim_ledger.json", "ledger"), (out_dir / "run_manifest.json", "manifest"),
                    (out_dir / "figure.svg", "figure"), (out_dir / "figure.png", "figure"),
                    (intermediate / "01_cleaned.csv", "data")]:
        if p.exists():
            rb.add_artifact(p, kind)
    rb.write()
    return 0


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Multistep scientific data analysis")
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--input-dir", default=None)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--stage", default="run", choices=["plan", "run"])
    return ap.parse_args(argv)


if __name__ == "__main__":
    sys.exit(run(parse_args()))
