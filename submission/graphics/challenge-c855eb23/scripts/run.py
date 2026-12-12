#!/usr/bin/env python3
"""S02 - battery charge/discharge and cycling performance figure.

Reads a real CSV test record plus the JSON plotting configuration, identifies
charge/discharge steps, converts capacity units using the configured active
mass, computes retention and coulombic efficiency with the configured basis,
and writes an editable SVG (plus PNG preview) and a data/derivation record.

Missing cycles are left as gaps; no measurement is interpolated or invented.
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

CHALLENGE_ID = "challenge-c855eb23"

ALIASES = {
    "cycle": ("cycle", "cycle_no", "cycle_number", "cycle_index", "cyc", "cycle_id",
              "循环", "循环号", "循环编号"),
    "step": ("step", "step_index", "step_no", "step_number", "工步", "工步号", "mode",
             "state", "status", "instruction", "step_type", "step_name"),
    "capacity": ("capacity", "cap", "q", "charge_capacity", "discharge_capacity",
                 "capacity_mah", "cap_mah", "specific_capacity", "q_mah", "容量", "比容量"),
    "voltage": ("voltage", "voltage_v", "v", "potential", "ewe", "voltage(v)", "电压"),
    "current": ("current", "current_ma", "current_a", "i", "i_ma", "电流"),
    "time": ("time", "time_s", "time_min", "t", "时间"),
    "efficiency": ("efficiency", "ce", "coulombic_efficiency", "ce_percent",
                   "库伦效率", "库仑效率"),
    "mass": ("mass", "active_mass", "active_mass_mg", "mass_mg"),
}


def norm(s):
    return re.sub(r"[\s_\-()\[\]/]+", "", str(s).lower())


def find_col(cols, kind):
    normed = [(c, norm(c)) for c in cols]
    for alias in ALIASES[kind]:
        a = norm(alias)
        for c, n in normed:
            if n == a:
                return c
    for alias in ALIASES[kind]:
        a = norm(alias)
        for c, n in normed:
            if a and a in n:
                return c
    return None


def unit_from_header(col):
    if not col:
        return None
    m = re.search(r"[\(\[]\s*([^\)\]]+)[\)\]]", str(col))
    return m.group(1).strip() if m else None


def parse_mass(cfg):
    """Return active mass in mg and a note."""
    for key in ("active_mass_mg", "active_material_mass_mg", "mass_mg", "active_mass",
                "electrode_mass_mg", "mass"):
        v = fk.to_float(fk.case_get(cfg, key))
        if v:
            unit = str(fk.case_get(cfg, "mass_unit", "active_mass_unit") or "mg").lower()
            if unit in ("g", "gram", "grams"):
                return v * 1000, f"{key}={v} g"
            if unit in ("kg",):
                return v * 1e6, f"{key}={v} kg"
            if unit in ("ug", "µg", "μg"):
                return v / 1000, f"{key}={v} ug"
            return v, f"{key}={v} mg"
    return None, None


def parse_capacity_unit(col, cfg):
    u = str(fk.case_get(cfg, "capacity_unit", "data_unit", "unit") or "").lower().strip()
    if not u:
        u = (unit_from_header(col) or "").lower()
    u = u.replace(" ", "")
    if "mah/g" in u or "mahg-1" in u or "mah·g" in u:
        return "specific", "mAh/g"
    if u in ("ah",):
        return "ah", "Ah"
    if u in ("µah", "uah", "μah"):
        return "uah", "uAh"
    if u in ("mah", "ma·h"):
        return "mah", "mAh"
    if u:
        return "mah", u
    return "mah", "mAh"


def step_kind(value, cfg):
    s = str(value or "").strip().lower()
    charge_words = [str(x).lower() for x in (fk.case_get(cfg, "charge_steps", "charge_values") or [])]
    discharge_words = [str(x).lower() for x in (fk.case_get(cfg, "discharge_steps", "discharge_values") or [])]
    if s in charge_words or any(w and w in s for w in charge_words):
        return "charge"
    if s in discharge_words or any(w and w in s for w in discharge_words):
        return "discharge"
    if any(w in s for w in ("discharge", "dchg", "dischg", "放", "放电")):
        return "discharge"
    if any(w in s for w in ("charge", "chg", "充", "充电")):
        return "charge"
    if any(w in s for w in ("rest", "ocv", "静置", "搁置", "pause")):
        return "rest"
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("positional", nargs="*")
    args = ap.parse_args(argv)
    # plot_cycles.py <csv> <config.json> <out_dir>
    if len(args.positional) >= 3:
        csv_path, cfg_path, args.out = args.positional[0], args.positional[1], args.positional[2]
        case = {"case_id": Path(csv_path).stem, "data": csv_path, "config": cfg_path}
        input_dir = os.path.dirname(os.path.abspath(csv_path))
        case_path = None
    else:
        if args.positional:
            args.input = args.positional[0]
        if len(args.positional) >= 2:
            args.out = args.positional[1]
        case_path = os.path.abspath(args.input)
        input_dir = os.path.dirname(case_path)
        case = fk.load_case(case_path)
        csv_path = cfg_path = None
    out_dir = os.path.abspath(args.out)
    fk.ensure_dir(out_dir)
    result = fk.base_result(case, CHALLENGE_ID, status="error", summary="No battery data processed.")
    val = fk.Validation()

    # locate CSV + config
    if not csv_path:
        for key in ("data", "csv", "data_csv", "test_record", "measurements", "file"):
            p = fk.resolve_path(fk.case_get(case, key), input_dir)
            if p and os.path.isfile(p) and p.lower().endswith((".csv", ".txt", ".tsv")):
                csv_path = p
                break
        if not csv_path:
            p = fk.find_in_dir(input_dir, (), (".csv",))
            csv_path = p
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
        if not cfg_path and isinstance(case, dict) and any(k in case for k in ("active_mass_mg", "capacity_type")):
            cfg_path = case_path
    cfg = fk.read_json(cfg_path, {}) if cfg_path else {}
    if not isinstance(cfg, dict):
        cfg = {}
    # if case.json is itself the config
    if not cfg and any(k in case for k in ("active_mass_mg", "capacity_type", "retention_base_cycle")):
        cfg = case
    if case_path:
        result["sources"].append(fk.source_entry(case_path, "case"))
    result["sources"] += [fk.source_entry(csv_path, "csv"), fk.source_entry(cfg_path, "config")]
    if not csv_path:
        result["status"] = "empty"
        result["summary"] = "No CSV test record found."
        result["missing"].append("battery CSV")
        fk.finalize(result, out_dir, val, [])
        print("EMPTY: no CSV")
        return 0

    try:
        rows, cols, delim, encoding = fk.read_table(csv_path)
    except Exception as exc:  # noqa: BLE001
        result["status"] = "error"
        result["summary"] = f"CSV unreadable: {exc}"
        fk.finalize(result, out_dir, val, [])
        print("ERROR: CSV unreadable")
        return 1
    colmap = {k: find_col(cols, k) for k in ALIASES}
    result["sources"][-2]["columns"] = cols
    if not rows or not colmap["cycle"] or not colmap["capacity"]:
        result["status"] = "empty" if not rows else "error"
        result["summary"] = ("CSV has no usable rows." if not rows else
                             f"Required columns missing (cycle={colmap['cycle']}, capacity={colmap['capacity']}).")
        result["missing"] += [k for k in ("cycle", "capacity") if not colmap[k]]
        fk.finalize(result, out_dir, val, [])
        print("EMPTY/ERROR: missing columns")
        return 0

    mass_mg, mass_note = parse_mass(cfg)
    cap_kind, cap_label = parse_capacity_unit(colmap["capacity"], cfg)
    cap_type = str(fk.case_get(cfg, "capacity_type", "capacity_basis", "capacity") or "discharge").lower()
    if "charge" in cap_type and "discharge" not in cap_type:
        cap_type = "charge"
    else:
        cap_type = "discharge"
    retention_base = fk.case_get(cfg, "retention_base_cycle", "retention_base", "base_cycle")
    if retention_base is None:
        retention_base = 1
    target_cycles = fk.case_get(cfg, "target_cycles", "target_cycle", "cycles")
    if isinstance(target_cycles, list):
        targets = [int(x) for x in target_cycles if fk.to_float(x)]
    elif target_cycles is not None and fk.to_float(target_cycles):
        targets = [int(fk.to_float(target_cycles))]
    else:
        targets = []
    ce_def = str(fk.case_get(cfg, "coulombic_efficiency", "ce_definition", "ce") or "discharge/charge").lower()
    plot_cycles = fk.case_get(cfg, "plot_cycles", "voltage_cycles", "selected_cycles")
    width_mm = fk.to_float(fk.case_get(cfg, "figure_width_mm", "width_mm", "width"), 170) or 170

    # parse rows
    data = []
    parse_errors = 0
    for r in rows:
        cyc = fk.to_float(r.get(colmap["cycle"]))
        cap = fk.to_float(r.get(colmap["capacity"]))
        if cyc is None or cap is None:
            parse_errors += 1
            continue
        step = r.get(colmap["step"]) if colmap["step"] else None
        kind = step_kind(step, cfg)
        if kind is None and colmap["current"]:
            cur = fk.to_float(r.get(colmap["current"]))
            if cur is not None and cur != 0:
                positive_is_charge = str(fk.case_get(cfg, "current_sign", "charge_sign") or
                                         "positive").lower().startswith("pos")
                kind = "charge" if (cur > 0) == positive_is_charge else "discharge"
        if kind is None:
            kind = "discharge"  # single-step files are treated as discharge, disclosed below
        v = fk.to_float(r.get(colmap["voltage"])) if colmap["voltage"] else None
        ce = fk.to_float(r.get(colmap["efficiency"])) if colmap["efficiency"] else None
        data.append({"cycle": int(round(cyc)), "step": kind, "capacity_raw": cap,
                     "voltage": v, "ce_raw": ce, "step_raw": step})
    if not data:
        result["status"] = "empty"
        result["summary"] = "No numeric cycle/capacity rows could be parsed."
        fk.finalize(result, out_dir, val, [])
        print("EMPTY: no numeric rows")
        return 0

    # unit conversion
    def to_mah(cap):
        if cap_kind == "ah":
            return cap * 1000
        if cap_kind == "uah":
            return cap / 1000
        return cap

    mass_g = (mass_mg / 1000.0) if mass_mg else None
    specific = cap_kind == "specific" or (mass_g is not None)
    for d in data:
        mah = to_mah(d["capacity_raw"])
        d["capacity_mah"] = mah
        d["capacity_specific"] = (mah / mass_g) if mass_g else (d["capacity_raw"] if cap_kind == "specific" else None)
    cap_unit_label = "mAh g⁻¹" if specific else "mAh"
    extra_uncertainty = []
    if not specific:
        extra_uncertainty.append(
            "No active mass and no specific-capacity unit: capacity is shown in mAh, not mAh/g.")

    # per-cycle extremes (charge capacity = max in charge, discharge = max in discharge)
    by_cycle = defaultdict(lambda: {"charge": [], "discharge": [], "rest": []})
    for d in data:
        by_cycle[d["cycle"]][d["step"]].append(d)
    cycles = sorted(by_cycle)
    metrics = {"cycles_present": len(cycles), "cycle_min": min(cycles), "cycle_max": max(cycles),
               "missing_cycles": [], "per_cycle": [], "retention": None,
               "capacity_type": cap_type, "capacity_unit": cap_unit_label,
               "coulombic_efficiency": {}, "conversion": {
                   "capacity_unit_in": cap_label, "active_mass_mg": mass_mg,
                   "mass_note": mass_note, "specific_capacity": specific}}
    ce_values = []
    for c in cycles:
        ch = by_cycle[c]["charge"]
        dis = by_cycle[c]["discharge"]
        q_ch = max((x["capacity_specific"] if specific and x["capacity_specific"] is not None
                    else x["capacity_mah"] for x in ch), default=None)
        q_dis = max((x["capacity_specific"] if specific and x["capacity_specific"] is not None
                     else x["capacity_mah"] for x in dis), default=None)
        q_sel = q_dis if cap_type == "discharge" else q_ch
        ce = None
        if q_ch and q_dis:
            ce = (q_dis / q_ch * 100) if ce_def.startswith("discharge") else (q_ch / q_dis * 100)
            ce_values.append(ce)
        elif colmap["efficiency"] and dis and dis[-1]["ce_raw"] is not None:
            ce = dis[-1]["ce_raw"]
            ce_values.append(ce)
        metrics["per_cycle"].append({"cycle": c, "charge": q_ch, "discharge": q_dis,
                                     "selected": q_sel, "coulombic_efficiency": ce,
                                     "n_charge_points": len(ch), "n_discharge_points": len(dis)})
    for c in range(min(cycles), max(cycles) + 1):
        if c not in by_cycle:
            metrics["missing_cycles"].append(c)
    # retention
    base_cycle = None
    if isinstance(retention_base, str) and retention_base.lower() in ("first", "initial"):
        base_cycle = next((m["cycle"] for m in metrics["per_cycle"] if m["selected"] is not None), None)
    elif fk.to_float(retention_base):
        base_cycle = int(fk.to_float(retention_base))
    base = next((m for m in metrics["per_cycle"] if m["cycle"] == base_cycle), None)
    target_metrics = []
    for t in targets:
        tm = next((m for m in metrics["per_cycle"] if m["cycle"] == t), None)
        ret = None
        if base and base["selected"] and tm and tm["selected"] is not None:
            ret = tm["selected"] / base["selected"] * 100
        target_metrics.append({"cycle": t, "capacity": tm["selected"] if tm else None,
                               "retention_percent": ret})
    metrics["retention"] = {"base_cycle": base_cycle,
                            "base_capacity": base["selected"] if base else None,
                            "targets": target_metrics,
                            "formula": "Q(target)/Q(base)*100 with the configured capacity type"}
    metrics["coulombic_efficiency"] = {
        "definition": "discharge/charge*100" if ce_def.startswith("discharge") else "charge/discharge*100",
        "mean": (sum(ce_values) / len(ce_values)) if ce_values else None,
        "min": min(ce_values) if ce_values else None,
        "max": max(ce_values) if ce_values else None,
        "n": len(ce_values),
    }

    # ---------------- plot ----------------
    try:
        import matplotlib
        matplotlib.use("Agg")
        matplotlib.rcParams["svg.fonttype"] = "none"
        matplotlib.rcParams["font.family"] = "DejaVu Sans"
        import matplotlib.pyplot as plt
        from matplotlib.ticker import MaxNLocator
    except Exception as exc:  # noqa: BLE001
        result["status"] = "error"
        result["summary"] = f"matplotlib unavailable: {exc}"
        fk.finalize(result, out_dir, val, [])
        print("ERROR: matplotlib missing")
        return 1

    width_in = width_mm / 25.4
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(width_in, width_in * 0.44),
                                   gridspec_kw={"width_ratios": [1.05, 1]})
    # panel a: voltage vs capacity for selected cycles
    if isinstance(plot_cycles, list) and plot_cycles:
        sel = [int(x) for x in plot_cycles if fk.to_float(x)]
    else:
        n = max(1, len(cycles))
        picks = [cycles[0], cycles[n // 3], cycles[2 * n // 3], cycles[-1]] if n >= 4 else cycles
        sel = sorted(set(picks))
    cmap = plt.get_cmap("viridis")
    denom = max(1, len(sel) - 1)
    style_handles = {}
    for i, c in enumerate(sel):
        color = cmap(i / denom if denom else 0.5)
        for kind, ls in (("charge", "-"), ("discharge", "--")):
            pts = by_cycle.get(c, {}).get(kind, [])
            pts = [p for p in pts if p["voltage"] is not None and
                   (p["capacity_specific"] if specific else p["capacity_mah"]) is not None]
            if not pts:
                continue
            pts.sort(key=lambda p: p["capacity_specific"] if specific else p["capacity_mah"])
            xs = [p["capacity_specific"] if specific else p["capacity_mah"] for p in pts]
            ys = [p["voltage"] for p in pts]
            line, = ax1.plot(xs, ys, ls, color=color, lw=1.1,
                             label=kind if kind not in style_handles else None)
            if kind not in style_handles:
                style_handles[kind] = line
        # label the cycle at the end of its charge profile instead of a 6-row legend
        ch = [p for p in by_cycle.get(c, {}).get("charge", [])
              if p["voltage"] is not None and
              (p["capacity_specific"] if specific else p["capacity_mah"]) is not None]
        if ch:
            ch.sort(key=lambda p: p["capacity_specific"] if specific else p["capacity_mah"])
            ax1.annotate(str(c), (ch[-1]["capacity_specific"] if specific else ch[-1]["capacity_mah"],
                                  ch[-1]["voltage"]), xytext=(3, -5 - 6 * i),
                         textcoords="offset points", fontsize=5.2, color=color,
                         va="top")

    ax1.set_xlabel(f"Specific capacity ({cap_unit_label})" if specific else f"Capacity ({cap_unit_label})",
                   fontsize=8)
    ax1.set_ylabel("Voltage (V)", fontsize=8)
    ax1.tick_params(labelsize=7)
    if style_handles:
        from matplotlib.lines import Line2D
        proxy = [Line2D([0], [0], color="0.25", lw=1.1, ls="-"),
                 Line2D([0], [0], color="0.25", lw=1.1, ls="--")]
        ax1.legend(proxy, ["charge", "discharge"], fontsize=6, frameon=False, loc="lower right")
    ax1.set_title("(a) Voltage profiles", fontsize=9, loc="left")
    for s in ("top", "right"):
        ax1.spines[s].set_visible(False)

    # panel b: capacity and CE
    cap_map = {m["cycle"]: m["selected"] for m in metrics["per_cycle"]}
    ce_map = {m["cycle"]: m["coulombic_efficiency"] for m in metrics["per_cycle"]}
    all_cycles = list(range(min(cycles), max(cycles) + 1))
    cap_plot = [cap_map.get(c) for c in all_cycles]
    cap_vals = [v for v in cap_plot if v is not None]
    if cap_vals:
        ax2.plot(all_cycles, cap_plot, "-o", ms=2.2, lw=1.0, color="#c0392b", label="Capacity")
        ax2.set_ylim(0, max(cap_vals) * 1.12)
    ax2.set_xlabel("Cycle number", fontsize=8)
    ax2.set_ylabel(f"{'Specific capacity' if specific else 'Capacity'} ({cap_unit_label})", fontsize=8)
    ax2.tick_params(labelsize=7)
    ax2.set_title("(b) Cycling performance", fontsize=9, loc="left")
    for s in ("top",):
        ax2.spines[s].set_visible(False)
    ce_plot = [ce_map.get(c) for c in all_cycles]
    ce_vals = [v for v in ce_plot if v is not None]
    if ce_vals:
        ax2b = ax2.twinx()
        ax2b.plot(all_cycles, ce_plot, "s--", ms=2.0, lw=0.9, color="#2c7fb8", label="Coulombic efficiency")
        ax2b.set_ylabel("Coulombic efficiency (%)", fontsize=8, color="#2c7fb8")
        ax2b.set_ylim(0, 110)
        ax2b.tick_params(labelsize=7, colors="#2c7fb8")
    ax2.set_xlim(left=max(0, min(cycles) - 1))
    ax2.xaxis.set_major_locator(MaxNLocator(integer=True, nbins=6))
    # retention annotation for the largest target that exists
    annot = None
    for t in target_metrics:
        if t["retention_percent"] is not None:
            annot = f"{t['retention_percent']:.1f}% after {t['cycle']} cycles"
    if annot:
        ax2.text(0.02, 0.04, "Retention: " + annot, transform=ax2.transAxes, fontsize=6.5)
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

    # ---------------- report ----------------
    info = {
        "schema": "bohrium-graphics/battery-figure-info@1",
        "case_id": fk.case_id_of(case),
        "csv": os.path.basename(csv_path),
        "config": os.path.basename(cfg_path) if cfg_path else None,
        "columns": {k: v for k, v in colmap.items() if v},
        "rows": len(rows), "parsed_rows": len(data), "parse_errors": parse_errors,
        "delimiter": delim, "encoding": encoding,
        "capacity_type": cap_type,
        "capacity_unit": cap_unit_label,
        "specific_capacity": specific,
        "active_mass_mg": mass_mg,
        "mass_note": mass_note,
        "configuration_echo": cfg,
        "metrics": {k: metrics[k] for k in ("cycles_present", "cycle_min", "cycle_max",
                                            "missing_cycles", "retention", "coulombic_efficiency")},
        "per_cycle": metrics["per_cycle"],
        "figure_width_mm": width_mm,
        "renderer": png_info.get("renderer"),
        "png_dpi": png_info.get("dpi"),
        "uncertainty": list(extra_uncertainty),
    }
    if not colmap["step"] and not colmap["current"]:
        info["uncertainty"].append("No step/current column: all records were treated as discharge.")
    if metrics["missing_cycles"]:
        info["uncertainty"].append(f"{len(metrics['missing_cycles'])} cycle(s) absent from the CSV; "
                                   "they are gaps, not interpolated points.")
    if targets and any(t["retention_percent"] is None for t in target_metrics):
        info["uncertainty"].append("At least one requested target cycle is absent; its retention is null.")
    fk.write_json(os.path.join(out_dir, "figure_info.json"), info)
    issue_list = []
    if metrics["missing_cycles"]:
        issue_list.append({"issue_type": "missing_cycles", "status": "flagged",
                           "count": len(metrics["missing_cycles"]),
                           "cycles": metrics["missing_cycles"][:200],
                           "action": "left as gaps; no interpolation",
                           "evidence": {"first": metrics["cycle_min"], "last": metrics["cycle_max"]}})
    if not specific:
        issue_list.append({"issue_type": "capacity_unit_degraded", "status": "flagged",
                           "action": "capacity shown in mAh; active mass not supplied",
                           "evidence": {"capacity_unit_in": cap_label}})
    if not colmap["step"] and not colmap["current"]:
        issue_list.append({"issue_type": "step_inferred", "status": "flagged",
                           "action": "all records treated as discharge",
                           "evidence": {"columns": list(colmap)}})
    for t in target_metrics:
        if t["retention_percent"] is None:
            issue_list.append({"issue_type": "retention_unavailable", "status": "flagged",
                               "cycle": t["cycle"], "action": "null retention; target cycle absent or no capacity",
                               "evidence": t})
    fk.write_json(os.path.join(out_dir, "issues.json"), {
        "schema": "bohrium-graphics/battery-issues@1", "case_id": fk.case_id_of(case),
        "issues": issue_list, "summary": {"issues": len(issue_list),
                                          "flagged": sum(1 for x in issue_list if x["status"] == "flagged")}})
    result["issues_summary"] = {"issues": len(issue_list),
                                "flagged": sum(1 for x in issue_list if x["status"] == "flagged")}

    val.check("cycles", metrics["cycle_max"] >= 1, "no cycle numbers")
    val.check("capacity", len(cap_vals) >= 1, "no capacity points")
    if metrics["retention"]["targets"]:
        val.check("retention-computable",
                  all(t["retention_percent"] is not None or t["cycle"] not in cycles
                      for t in metrics["retention"]["targets"]),
                  "retention missing for a cycle that exists")
    result["status"] = "ok" if val.ok else "partial"
    result["summary"] = (f"Battery figure: {len(cycles)} cycle(s), {len(data)} rows, "
                         f"{'specific ' if specific else ''}capacity in {cap_unit_label}, "
                         f"retention {_ret_text(metrics)}.")
    result["battery_metrics"] = info["metrics"]
    result["figure_info"] = {"columns": info["columns"], "capacity_unit": cap_unit_label,
                             "specific_capacity": specific, "active_mass_mg": mass_mg}
    result["uncertainty"].extend(info["uncertainty"])
    result["change_records"] = [{"at": fk.timestamp(), "action": "plot_battery",
                                 "version": "1.0.0", "rows": len(data)}]
    artifacts = [fk.artifact_entry(out_svg, "svg", "battery performance figure"),
                 fk.artifact_entry(out_png, "png", "preview"),
                 fk.artifact_entry(os.path.join(out_dir, "figure_info.json"), "json",
                                   "units, metrics and missingness record"),
                 fk.artifact_entry(os.path.join(out_dir, "issues.json"), "json",
                                   "missing cycles and unit limitations")]
    fk.finalize(result, out_dir, val, artifacts)
    print(json.dumps({"status": result["status"], "cycles": len(cycles),
                      "retention": metrics["retention"]["targets"],
                      "validation_ok": val.ok}, ensure_ascii=False, default=str))
    return 0


def _ret_text(metrics):
    t = metrics["retention"]["targets"]
    if not t:
        return "n/a"
    r = next((x for x in t if x["retention_percent"] is not None), None)
    return f"{r['retention_percent']:.1f}% at cycle {r['cycle']}" if r else "n/a"


if __name__ == "__main__":
    raise SystemExit(main())


