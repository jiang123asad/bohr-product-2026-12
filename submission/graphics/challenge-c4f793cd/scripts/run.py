#!/usr/bin/env python3
"""S04 - grouped bar figure with checked sample counts and error bars.

Reads a long-format measurement table (group, value [, subject]) or a summary
table (group, mean [, sd/sem/ci, n]).  It recomputes n, mean, SD, SEM and the
95% CI only when raw observations are present; summary-only input is plotted
with the declared statistics and explicitly marked as unverified.

Bar heights are the group means, error bars use the configured definition, and
the scatter is the raw observations (never synthetic points).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import figurekit as fk  # noqa: E402

CHALLENGE_ID = "challenge-c4f793cd"
GROUP_ALIASES = ("group", "condition", "treatment", "sample", "category", "genotype", "组", "分组", "组别")
VALUE_ALIASES = ("value", "measurement", "response", "y", "score", "observation", "数值", "测量值")
SUBJECT_ALIASES = ("subject", "subject_id", "animal", "mouse", "patient", "replicate", "id", "个体", "样本")
MEAN_ALIASES = ("mean", "average", "avg", "均值", "平均值")
SD_ALIASES = ("sd", "std", "stdev", "std_dev", "标准差")
SEM_ALIASES = ("sem", "sem_error", "standard_error", "标准误")
N_ALIASES = ("n", "count", "sample_size", "n_samples", "样本量", "例数")
CI_LO_ALIASES = ("ci_low", "ci_lower", "lower_ci", "ci95_low")
CI_HI_ALIASES = ("ci_high", "ci_upper", "upper_ci", "ci95_high")
ERROR_ALIASES = ("error", "err", "error_bar", "误差")


def norm_name(s):
    return re.sub(r"[\s_\-()\[\]/]+", "", str(s).lower())


def find_col(cols, aliases):
    norm = {c: norm_name(c) for c in cols}
    for a in aliases:
        na = norm_name(a)
        for c, n in norm.items():
            if n == na:
                return c
    for a in aliases:
        na = norm_name(a)
        if len(na) <= 2:
            continue
        for c, n in norm.items():
            if na and na in n:
                return c
    return None


def t_crit(df, conf=0.95):
    try:
        from scipy.stats import t
        return float(t.ppf(0.5 + conf / 2, df))
    except Exception:  # noqa: BLE001
        return 1.96


def compute_group(vals):
    n = len(vals)
    if n == 0:
        return {"n": 0, "mean": None, "sd": None, "sem": None, "ci95": None}
    mean = sum(vals) / n
    if n > 1:
        sd = math.sqrt(sum((v - mean) ** 2 for v in vals) / (n - 1))
        sem = sd / math.sqrt(n)
        ci = t_crit(n - 1) * sem
    else:
        sd = sem = ci = None
    return {"n": n, "mean": mean, "sd": sd, "sem": sem, "ci95": ci}


def error_for(g, error_type):
    et = str(error_type or "sem").lower()
    if et.startswith("sd") or "std" in et:
        return g.get("sd"), "SD"
    if et.startswith("ci") or "confidence" in et:
        return g.get("ci95"), "95% CI"
    return g.get("sem"), "SEM"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("positional", nargs="*")
    args = ap.parse_args(argv)
    if len(args.positional) >= 3:
        data_path, cfg_path, args.out = args.positional[0], args.positional[1], args.positional[2]
        case = {"case_id": Path(data_path).stem, "data": data_path, "config": cfg_path}
        input_dir = os.path.dirname(os.path.abspath(data_path))
        case_path = None
    else:
        if args.positional:
            args.input = args.positional[0]
        if len(args.positional) >= 2:
            args.out = args.positional[1]
        case_path = os.path.abspath(args.input)
        input_dir = os.path.dirname(case_path)
        case = fk.load_case(case_path)
        data_path = cfg_path = None
    out_dir = os.path.abspath(args.out)
    fk.ensure_dir(out_dir)
    result = fk.base_result(case, CHALLENGE_ID, status="error", summary="No grouped data processed.")
    val = fk.Validation()
    if not data_path:
        for key in ("data", "csv", "table", "measurements", "raw_data", "file"):
            p = fk.resolve_path(fk.case_get(case, key), input_dir)
            if p and os.path.isfile(p) and p.lower().endswith((".csv", ".tsv", ".txt")):
                data_path = p
                break
        if not data_path:
            data_path = fk.find_in_dir(input_dir, (), (".csv",))
    if not cfg_path:
        for key in ("config", "requirements", "plot_config", "params", "settings"):
            p = fk.resolve_path(fk.case_get(case, key), input_dir)
            if p and os.path.isfile(p) and p.lower().endswith(".json"):
                cfg_path = p
                break
        if not cfg_path:
            for p in fk.list_files(input_dir, (".json",), False):
                if os.path.basename(p).lower() != "case.json":
                    cfg_path = p
                    break
    cfg = fk.read_json(cfg_path, {}) if cfg_path else {}
    if not isinstance(cfg, dict):
        cfg = {}
    if case_path:
        result["sources"].append(fk.source_entry(case_path, "case"))
    result["sources"] += [fk.source_entry(data_path, "data"), fk.source_entry(cfg_path, "config")]
    if not data_path:
        result["status"] = "empty"
        result["summary"] = "No CSV/TSV table found."
        result["missing"].append("data table")
        fk.finalize(result, out_dir, val, [])
        print("EMPTY: no table")
        return 0
    try:
        rows, cols, delim, encoding = fk.read_table(data_path)
    except Exception as exc:  # noqa: BLE001
        result["status"] = "error"
        result["summary"] = f"Table unreadable: {exc}"
        fk.finalize(result, out_dir, val, [])
        print("ERROR: table unreadable")
        return 1
    gcol = find_col(cols, GROUP_ALIASES)
    vcol = find_col(cols, VALUE_ALIASES)
    scol = find_col(cols, SUBJECT_ALIASES)
    mcol = find_col(cols, MEAN_ALIASES)
    sdcol = find_col(cols, SD_ALIASES)
    semcol = find_col(cols, SEM_ALIASES)
    ncol = find_col(cols, N_ALIASES)
    locol = find_col(cols, CI_LO_ALIASES)
    hicol = find_col(cols, CI_HI_ALIASES)
    errcol = find_col(cols, ERROR_ALIASES)
    if not gcol:
        result["status"] = "error"
        result["summary"] = "No group column in the table."
        result["missing"].append("group column")
        fk.finalize(result, out_dir, val, [])
        print("ERROR: no group column")
        return 0
    raw_mode = bool(vcol)
    order = fk.case_get(cfg, "groups_order", "group_order", "order") or []
    groups = defaultdict(list)
    declared = {}
    if raw_mode:
        subject_values = defaultdict(dict)
        for r in rows:
            g = str(r.get(gcol) or "").strip()
            v = fk.to_float(r.get(vcol))
            if not g or v is None:
                continue
            groups[g].append(v)
            if scol and r.get(scol) not in (None, ""):
                subject_values[g][str(r.get(scol))] = v
        declared = {"n": {}, "mean": {}, "sd": {}, "sem": {}, "ci": {}}
        if ncol and mcol:
            for r in rows:
                g = str(r.get(gcol) or "").strip()
                if g and g not in declared["mean"]:
                    declared["n"][g] = fk.to_float(r.get(ncol))
                    declared["mean"][g] = fk.to_float(r.get(mcol))
                    if sdcol:
                        declared["sd"][g] = fk.to_float(r.get(sdcol))
                    if semcol:
                        declared["sem"][g] = fk.to_float(r.get(semcol))
        subject_values = {g: v for g, v in subject_values.items()}
    else:
        subject_values = {}
        if not mcol:
            result["status"] = "error"
            result["summary"] = "Neither raw values nor a mean column were found."
            fk.finalize(result, out_dir, val, [])
            print("ERROR: no values/mean")
            return 0
        for r in rows:
            g = str(r.get(gcol) or "").strip()
            m = fk.to_float(r.get(mcol))
            if not g or m is None:
                continue
            groups[g].append(m)
            declared[g] = {"mean": m,
                           "n": fk.to_float(r.get(ncol)) if ncol else None,
                           "sd": fk.to_float(r.get(sdcol)) if sdcol else None,
                           "sem": fk.to_float(r.get(semcol)) if semcol else None,
                           "ci": (fk.to_float(r.get(locol)), fk.to_float(r.get(hicol)))
                           if locol and hicol else None,
                           "error": fk.to_float(r.get(errcol)) if errcol else None}
    if not groups:
        result["status"] = "empty"
        result["summary"] = "No numeric group values."
        fk.finalize(result, out_dir, val, [])
        print("EMPTY: no numeric groups")
        return 0
    if order:
        ordered = [g for g in order if g in groups] + sorted(g for g in groups if g not in order)
    else:
        ordered = sorted(groups)
    error_type = str(fk.case_get(cfg, "error_type", "error", "errorbar") or "sem")
    stats = {}
    issues = []
    for g in ordered:
        if raw_mode:
            s = compute_group(groups[g])
            s["source"] = "raw observations"
            # compare any declared summary values
            for key, got, label in (("n", s["n"], "n"), ("mean", s["mean"], "mean"),
                                    ("sd", s["sd"], "SD"), ("sem", s["sem"], "SEM")):
                dv = (declared.get(key) or {}).get(g) if isinstance(declared.get(key), dict) else None
                if dv is not None and got is not None and abs(dv - got) > 1e-6:
                    issues.append({"issue_type": f"declared_{key}_mismatch", "group": g,
                                   "expected": got, "actual": dv, "status": "flagged",
                                   "action": "flagged only: recomputed from raw observations",
                                   "evidence": {"declared": dv, "recomputed": got}})
        else:
            d = declared.get(g, {})
            n = int(d["n"]) if d.get("n") else None
            mean = d["mean"]
            sd = d.get("sd")
            sem = d.get("sem")
            if sd is None and sem is not None and n:
                sd = sem * math.sqrt(n)
            if sem is None and sd is not None and n:
                sem = sd / math.sqrt(n)
            ci = ((d["ci"][1] - d["ci"][0]) / 2 if d.get("ci") and d["ci"][0] is not None
                  else (t_crit(n - 1) * sem if sem is not None and n else None))
            error = None
            et = error_type.lower()
            if et.startswith("sd"):
                error = sd
            elif et.startswith("ci"):
                error = ci
            else:
                error = sem
            s = {"n": n, "mean": mean, "sd": sd, "sem": sem, "ci95": ci,
                 "error_value": error, "error_type_used": error_type.upper(),
                 "source": "summary table (SD/SEM as declared or algebraically derived)"}
            if n is None:
                issues.append({"issue_type": "sample_size_missing", "group": g,
                               "expected": "n", "actual": None, "status": "flagged",
                               "action": "no n shown; not invented", "evidence": {}})
            if error is None:
                issues.append({"issue_type": "error_bar_unavailable", "group": g,
                               "expected": error_type.upper(), "actual": None, "status": "flagged",
                               "action": "no error bar drawn; not invented", "evidence": {}})
        stats[g] = s
    # error bars for raw groups
    for g in ordered:
        if raw_mode:
            stats[g]["error_value"], stats[g]["error_type_used"] = error_for(stats[g], error_type)
            if stats[g]["error_value"] is None:
                stats[g]["error_value"] = 0.0
                issues.append({"issue_type": "error_bar_unavailable", "group": g,
                               "expected": error_type.upper(), "actual": None, "status": "flagged",
                               "action": "single observation: no error bar", "evidence": {}})
    # significance
    comparisons = fk.case_get(cfg, "comparisons", "pairs", "significance_pairs") or []
    if isinstance(comparisons, dict):
        comparisons = [[k, v] for k, v in comparisons.items()]
    if isinstance(comparisons, list):
        comparisons = [[c.get("a"), c.get("b")] if isinstance(c, dict) else c for c in comparisons]
    tests = []
    for pair in comparisons:
        if not isinstance(pair, (list, tuple)) or len(pair) < 2:
            continue
        a, b = str(pair[0]), str(pair[1])
        if a not in stats or b not in stats:
            tests.append({"a": a, "b": b, "p": None, "test": None,
                          "status": "flagged", "reason": "group absent"})
            continue
        p = None
        test_name = None
        if raw_mode and len(groups[a]) > 1 and len(groups[b]) > 1:
            try:
                from scipy.stats import ttest_ind
                t, p = ttest_ind(groups[a], groups[b], equal_var=False)
                test_name = "Welch t-test on raw observations"
            except Exception:  # noqa: BLE001
                p = None
        elif all(stats[x].get("mean") is not None and stats[x].get("sem") and stats[x].get("n")
                 for x in (a, b)):
            # summary-only Welch approximation from mean/SEM/n; labelled as approximate
            try:
                sa = stats[a]["sem"] ** 2
                sb = stats[b]["sem"] ** 2
                se = math.sqrt(sa + sb)
                z = abs(stats[a]["mean"] - stats[b]["mean"]) / se if se else 0
                from scipy.stats import norm
                p = 2 * (1 - norm.cdf(z))
                test_name = "Welch approximation from summary mean/SEM (unverified)"
            except Exception:  # noqa: BLE001
                p = None
        stars = ""
        if p is not None:
            stars = "***" if p < 0.001 else "**" if p < 0.01 else "*" if p < 0.05 else "ns"
        tests.append({"a": a, "b": b, "p": p, "stars": stars, "test": test_name,
                      "status": "ok" if p is not None else "flagged",
                      "reason": None if p is not None else "insufficient raw data for a test"})
        if p is None:
            issues.append({"issue_type": "significance_unavailable", "group": f"{a} vs {b}",
                           "expected": "p value", "actual": None, "status": "flagged",
                           "action": "no bracket; test not invented", "evidence": {}})

    # figure
    try:
        import matplotlib
        matplotlib.use("Agg")
        matplotlib.rcParams["svg.fonttype"] = "none"
        matplotlib.rcParams["font.family"] = "DejaVu Sans"
        import matplotlib.pyplot as plt
    except Exception as exc:  # noqa: BLE001
        result["status"] = "error"
        result["summary"] = f"matplotlib unavailable: {exc}"
        fk.finalize(result, out_dir, val, [])
        print("ERROR: matplotlib missing")
        return 1
    width_mm = fk.to_float(fk.case_get(cfg, "figure_width_mm", "width_mm", "width"), 120) or 120
    fig, ax = plt.subplots(figsize=(width_mm / 25.4, width_mm / 25.4 * 0.72))
    xs = list(range(len(ordered)))
    means = [stats[g]["mean"] or 0 for g in ordered]
    errs = [stats[g].get("error_value") or 0 for g in ordered]
    colors = ["#4c78a8", "#f58518", "#54a24b", "#b279a2", "#e45756", "#72b7b2"]
    ax.bar(xs, means, yerr=errs, capsize=3, color=[colors[i % len(colors)] for i in xs],
           alpha=0.75, edgecolor="black", linewidth=0.6, error_kw={"lw": 0.9})
    show_points = fk.case_get(cfg, "scatter", "show_points", "points")
    show_points = True if show_points is None else bool(show_points)
    if raw_mode and show_points:
        rng = __import__("random").Random(7)
        for i, g in enumerate(ordered):
            vals = groups[g]
            jitter = [rng.uniform(-0.12, 0.12) for _ in vals]
            ax.scatter([i + j for j in jitter], vals, s=5, color="black", alpha=0.55,
                       linewidths=0, zorder=3)
    labels = []
    for g in ordered:
        n = stats[g].get("n")
        if n:
            n_show = int(n) if abs(float(n) - round(float(n))) < 1e-9 else n
            labels.append(f"{g}\nn={n_show}")
        else:
            labels.append(g)
    ax.set_xticks(xs)
    ax.set_xticklabels(labels, fontsize=7)
    ax.set_ylabel(str(fk.case_get(cfg, "y_label", "ylabel") or "Value"), fontsize=8)
    ax.tick_params(axis="y", labelsize=7)
    ax.set_title(str(fk.case_get(cfg, "title") or "Grouped measurements"), fontsize=9)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    # significance brackets
    if tests:
        ymax = max([m + e for m, e in zip(means, errs)] + [v for g in groups.values() for v in g] or [1])
        step = ymax * 0.10 if ymax else 1
        y = ymax + step * 0.5
        for t in tests:
            if t.get("p") is None or t["a"] not in stats or t["b"] not in stats:
                continue
            i, j = ordered.index(t["a"]), ordered.index(t["b"])
            ax.plot([i, i, j, j], [y, y + step * 0.15, y + step * 0.15, y], lw=0.7, color="black")
            ax.text((i + j) / 2, y + step * 0.2, t.get("stars") or "", ha="center",
                    va="bottom", fontsize=7)
            y += step * 0.8
        ax.set_ylim(0, y + step)
    fig.tight_layout(pad=0.6)
    out_svg = os.path.join(out_dir, "figure.svg")
    out_png = os.path.join(out_dir, "figure.png")
    fig.savefig(out_svg, format="svg")
    plt.close(fig)
    png_info = {}
    try:
        png_info = fk.render_svg_to_png(out_svg, out_png, dpi=300)
        val.check("png", True, str(png_info))
    except Exception as exc:  # noqa: BLE001
        val.warn("png", False, str(exc))

    # report
    for g in ordered:
        if raw_mode:
            st = stats[g]
            if st["n"] < 2:
                issues.append({"issue_type": "insufficient_replicates", "group": g,
                               "expected": "n>=2 for an error bar", "actual": st["n"],
                               "status": "flagged", "action": "error bar hidden", "evidence": {}})
    summary = {
        "schema": "bohrium-graphics/sample-stats@1",
        "case_id": fk.case_id_of(case),
        "input": os.path.basename(data_path),
        "mode": "raw" if raw_mode else "summary",
        "error_type": error_type.upper(),
        "error_definition": {"sd": "sample SD (n-1)", "sem": "SD/sqrt(n)",
                             "ci": "95% CI = t(0.975,n-1)*SEM"}.get(error_type.lower()[:3],
                                                                  error_type.upper()),
        "groups": [{"group": g, **{k: stats[g].get(k) for k in
                                   ("n", "mean", "sd", "sem", "ci95", "error_value",
                                    "error_type_used", "source")}} for g in ordered],
        "tests": tests,
        "issues": issues,
        "declared_columns": {"group": gcol, "value": vcol, "subject": scol,
                             "mean": mcol, "sd": sdcol, "sem": semcol, "n": ncol,
                             "ci_low": locol, "ci_high": hicol, "error": errcol},
        "columns": cols, "rows": len(rows), "delimiter": delim, "encoding": encoding,
        "figure_width_mm": width_mm, "renderer": png_info.get("renderer"), "dpi": 300,
        "uncertainty": [],
    }
    if not raw_mode:
        summary["uncertainty"].append("Summary-only input: n/mean/SD/SEM were not re-derived from raw observations.")
    if issues:
        summary["uncertainty"].append(f"{len(issues)} issue(s) flagged; see issues.json.")
    fk.write_json(os.path.join(out_dir, "stats.json"), summary)
    fk.write_json(os.path.join(out_dir, "issues.json"), {
        "schema": "bohrium-graphics/sample-issues@1", "case_id": fk.case_id_of(case),
        "issues": issues, "summary": {"issues": len(issues),
                                      "flagged": sum(1 for i in issues if i["status"] == "flagged")}})

    val.check("groups", len(ordered) >= 1, "no groups")
    val.check("means", all(stats[g].get("mean") is not None for g in ordered), "missing mean")
    if raw_mode:
        val.check("raw-n", all(stats[g]["n"] == len(groups[g]) for g in ordered), "n mismatch")
    result["status"] = "ok" if (val.ok and not issues and raw_mode) else "partial"
    result["summary"] = (f"Sample statistics: {len(ordered)} group(s), {len(rows)} rows, "
                         f"{'raw' if raw_mode else 'summary'} mode, {error_type.upper()} error bars, "
                         f"{len(issues)} flagged issue(s).")
    result["stats_summary"] = {"mode": "raw" if raw_mode else "summary",
                               "groups": {g: {"n": stats[g].get("n"), "mean": stats[g].get("mean"),
                                              "error": stats[g].get("error_value"),
                                              "error_type": stats[g].get("error_type_used")}
                                          for g in ordered},
                               "tests": tests}
    result["uncertainty"].extend(summary["uncertainty"])
    result["change_records"] = [{"at": fk.timestamp(), "action": "compute_group_stats",
                                 "version": "1.0.0", "groups": len(ordered)}]
    artifacts = [fk.artifact_entry(out_svg, "svg", "grouped bar figure"),
                 fk.artifact_entry(out_png, "png", "preview"),
                 fk.artifact_entry(os.path.join(out_dir, "stats.json"), "json",
                                   "sample counts, errors and tests"),
                 fk.artifact_entry(os.path.join(out_dir, "issues.json"), "json", "issue list")]
    fk.finalize(result, out_dir, val, artifacts)
    print(json.dumps({"status": result["status"], "groups": len(ordered),
                      "mode": "raw" if raw_mode else "summary", "issues": len(issues),
                      "validation_ok": val.ok}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
