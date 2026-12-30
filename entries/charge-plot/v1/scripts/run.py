#!/usr/bin/env python3
"""S02 - battery charge/discharge and cycling performance figure.

Runtime entry points:
    python plot_cycles.py <data.csv> <request.json> <output_dir>
    python run.py --input case.json --out output_dir

The legacy ``case.json`` form and the challenge request schema are both
supported.  Missing cycles/half cycles stay missing; no measurement is
interpolated or invented.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import engine  # noqa: E402
import figurekit as fk  # noqa: E402

CHALLENGE_ID = engine.CHALLENGE_ID


def _locate_inputs(args, case, case_path, input_dir):
    """Return (csv_path, cfg_path) from positional or case.json inputs."""
    positional = list(args.positional or [])
    if len(positional) >= 3:
        return os.path.abspath(positional[0]), os.path.abspath(positional[1])
    csv_path = cfg_path = None
    if case_path:
        for key in ("data", "csv", "data_csv", "test_record", "measurements", "file"):
            p = fk.resolve_path(fk.case_get(case, key), input_dir)
            if p and os.path.isfile(p) and p.lower().endswith((".csv", ".txt", ".tsv")):
                csv_path = p
                break
        if not csv_path:
            csv_path = fk.find_in_dir(input_dir, (), (".csv",))
        for key in ("config", "requirements", "plot_config", "params", "settings", "request"):
            p = fk.resolve_path(fk.case_get(case, key), input_dir)
            if p and os.path.isfile(p) and p.lower().endswith(".json"):
                cfg_path = p
                break
        if not cfg_path:
            for p in fk.list_files(input_dir, (".json",), False):
                if os.path.basename(p).lower() != "case.json":
                    cfg_path = p
                    break
        if not cfg_path and isinstance(case, dict) and any(
                k in case for k in ("active_mass", "active_mass_mg", "capacity_type",
                                    "retention_base_cycle")):
            cfg_path = case_path
    return csv_path, cfg_path


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("positional", nargs="*")
    args = ap.parse_args(argv)

    case_path = None
    if len(args.positional) >= 3:
        out_dir = os.path.abspath(args.positional[2])
        case = {"case_id": Path(args.positional[0]).stem}
    else:
        if args.positional:
            args.input = args.positional[0]
        if len(args.positional) >= 2:
            args.out = args.positional[1]
        case_path = os.path.abspath(args.input)
        case = fk.load_case(case_path)
        out_dir = os.path.abspath(args.out)
    input_dir = os.path.dirname(os.path.abspath(args.positional[0])) if (
        len(args.positional) >= 3) else os.path.dirname(case_path or os.getcwd())
    fk.ensure_dir(out_dir)

    result = fk.base_result(case, CHALLENGE_ID, status="error",
                            summary="No battery data processed.")
    val = fk.Validation()
    log = engine.IssueLog()
    csv_path, cfg_path = _locate_inputs(args, case, case_path, input_dir)

    cfg = fk.read_json(cfg_path, {}) if cfg_path else {}
    if not isinstance(cfg, dict):
        cfg = {}
        log.add("config_unreadable", f"config {cfg_path!r} is not a JSON object",
                "empty/default configuration used")
    if not cfg and any(k in case for k in ("active_mass", "active_mass_mg", "capacity_type",
                                           "retention_base_cycle")):
        cfg = case
    if case_path:
        result["sources"].append(fk.source_entry(case_path, "case"))
    result["sources"].append(fk.source_entry(csv_path, "csv"))
    if cfg_path:
        result["sources"].append(fk.source_entry(cfg_path, "config"))

    if not csv_path or not os.path.isfile(csv_path):
        result["status"] = "empty"
        result["summary"] = "No CSV test record found."
        result["missing"].append("battery CSV")
        fk.finalize(result, out_dir, val, [])
        print("EMPTY: no CSV")
        return 0

    req = engine.normalize_request(cfg, case, log)
    try:
        ds = engine.parse_csv(csv_path, req, cfg, log)
    except Exception as exc:  # noqa: BLE001
        result["status"] = "error"
        result["summary"] = f"CSV unreadable: {exc}"
        result["uncertainty"].append(str(exc))
        fk.finalize(result, out_dir, val, [])
        print("ERROR: CSV unreadable")
        return 1

    cols = ds.get("cols") or []
    rows = ds.get("rows") or []
    if not rows:
        result["status"] = "empty"
        result["summary"] = "CSV has no usable rows."
        result["missing"].append("data rows")
        fk.finalize(result, out_dir, val, [])
        print("EMPTY: no rows")
        return 0
    if ds.get("error") == "missing_columns":
        missing_cols = [k for k in ("cycle", "capacity") if not ds["mapping"].get(k)]
        result["status"] = "error"
        result["summary"] = (f"Required columns missing (cycle={ds['mapping'].get('cycle')}, "
                             f"capacity={ds['mapping'].get('capacity')}).")
        result["missing"] += missing_cols
        result["uncertainty"].append("Required cycle/capacity columns were not found.")
        fk.finalize(result, out_dir, val, [])
        print("ERROR: missing columns")
        return 0
    if not ds["data"]:
        result["status"] = "empty"
        result["summary"] = "No numeric cycle/capacity rows could be parsed."
        result["missing"].append("numeric cycle/capacity rows")
        fk.finalize(result, out_dir, val, [])
        print("EMPTY: no numeric rows")
        return 0

    metrics, curves = engine.compute_metrics(ds, req, log)
    specific = bool(ds["specific_capacity"])
    capacity_unit = ds["capacity_unit"]

    info = {
        "schema": engine.PLOT_SCHEMA,
        "case_id": fk.case_id_of(case),
        "csv": os.path.basename(csv_path),
        "config": os.path.basename(cfg_path) if cfg_path else None,
        "columns": {k: v for k, v in ds["mapping"].items() if v},
        "capacity_columns": ds["cap_cols"],
        "units": {str(k): v for k, v in ds["units"].items()},
        "rows": len(rows),
        "parsed_rows": len(ds["data"]),
        "parse_errors": ds["parse_errors"],
        "delimiter": ds["delimiter"],
        "encoding": ds["encoding"],
        "capacity_type": req["capacity_type"],
        "capacity_unit": capacity_unit,
        "specific_capacity": specific,
        "active_mass_mg": ds["active_mass_mg"],
        "mass_note": ds["mass_note"],
        "configuration_echo": cfg,
        "effective_config": {
            "active_mass_mg": ds["active_mass_mg"],
            "capacity_type": req["capacity_type"],
            "coulombic_efficiency": req["ce_mode"],
            "retention_base_cycle": req["base_cycle"],
            "retention_base_is_first": req["base_is_first"],
            "target_cycles": req["targets"],
            "requested_plot_cycles": req["plot_cycles"],
            "width_cm": req["width_cm"],
            "width_source": req["width_source"],
        },
        "metrics": {
            "cycles_present": metrics["cycles_present"],
            "cycle_min": metrics["cycle_min"],
            "cycle_max": metrics["cycle_max"],
            "missing_cycles": metrics["missing_cycles"],
            "missing_half_cycles": metrics["missing_half_cycles"],
            "complete_cycles": metrics["complete_cycles"],
            "retention": metrics["retention"],
            "coulombic_efficiency": metrics["coulombic_efficiency"],
        },
        "per_cycle": metrics["per_cycle"],
        "figure_width_mm": req["width_mm"],
        "width_cm": req["width_cm"],
        "renderer": None,
        "png_dpi": None,
        "uncertainty": [],
    }

    # ---------------- figure ----------------
    try:
        plot = engine.plot_figure(metrics, curves, req, info, out_dir, log)
    except Exception as exc:  # noqa: BLE001
        result["status"] = "error"
        result["summary"] = f"Figure rendering failed: {exc}"
        result["uncertainty"].append(str(exc))
        fk.finalize(result, out_dir, val, [])
        print("ERROR: rendering failed")
        return 1

    png_info = plot.get("png_info") or {}
    if png_info.get("renderer"):
        info["renderer"] = png_info.get("renderer")
        info["png_dpi"] = png_info.get("dpi")
    verify = engine.verify_svg(plot["svg"], plot["expected_gids"], req["width_mm"])
    info["gids"] = {
        "expected": plot["expected_gids"],
        "present": verify["present_gids"],
        "missing": verify["missing_gids"],
        "duplicate": verify["duplicate_gids"],
    }
    info["plotted_cycles"] = plot["plotted_cycles"]
    info["axes"] = plot["axes"]

    # ---------------- uncertainty text ----------------
    uncertainty = []
    if not specific:
        uncertainty.append(
            "No active mass and no specific-capacity unit: capacity is shown in mAh, not mAh/g.")
    if metrics["missing_cycles"]:
        uncertainty.append(f"{len(metrics['missing_cycles'])} cycle(s) absent from the CSV; "
                           "they are gaps, not interpolated points.")
    if metrics["missing_half_cycles"]:
        uncertainty.append(f"{len(metrics['missing_half_cycles'])} cycle(s) lack a complete "
                           "charge/discharge pair; no CE or retention point is drawn for them.")
    if not ds["mapping"].get("step") and not ds["mapping"].get("current"):
        uncertainty.append("No step/current column: all records were treated as discharge.")
    if req["targets"] and any(t["retention_percent"] is None for t in metrics["retention"]["targets"]):
        uncertainty.append("At least one requested target cycle is absent or incomplete; "
                           "its retention is null.")
    if verify["errors"]:
        uncertainty.extend("SVG check: " + e for e in verify["errors"])
    if not png_info.get("renderer"):
        uncertainty.append("PNG preview was not produced; the SVG remains the required output.")
    info["uncertainty"] = uncertainty

    # ---------------- issues + anomalies ----------------
    anomalies = log.records()
    issues = []
    if metrics["missing_cycles"]:
        issues.append({
            "issue_type": "missing_cycles", "status": "flagged",
            "count": len(metrics["missing_cycles"]),
            "cycles": metrics["missing_cycles"][:200],
            "action": "left as gaps; no interpolation",
            "evidence": {"first": metrics["cycle_min"], "last": metrics["cycle_max"]},
        })
    if metrics["missing_half_cycles"]:
        issues.append({
            "issue_type": "missing_half_cycles", "status": "flagged",
            "count": len(metrics["missing_half_cycles"]),
            "cycles": metrics["missing_half_cycles"][:200],
            "action": "no CE/retention point for incomplete cycles",
        })
    if not specific:
        issues.append({
            "issue_type": "capacity_unit_degraded", "status": "flagged",
            "action": "capacity shown in mAh; active mass not supplied",
            "evidence": {"capacity_unit_in": metrics["conversion"]["capacity_unit_in"]},
        })
    if log.has("step_inferred") or log.has("step_inferred_from_current"):
        issues.append({
            "issue_type": "step_inferred", "status": "flagged",
            "action": "charge/discharge inferred from step text or current sign",
            "evidence": {"columns": {k: v for k, v in ds["mapping"].items() if v}},
        })
    if log.has("retention_base_missing") or log.has("retention_base_incomplete"):
        issues.append({
            "issue_type": "retention_base_unavailable", "status": "flagged",
            "cycle": metrics["retention"]["base_cycle"],
            "action": "retention is null for every cycle",
        })
    for t in metrics["retention"]["targets"]:
        if t["retention_percent"] is None:
            issues.append({
                "issue_type": "retention_unavailable", "status": "flagged",
                "cycle": t["cycle"],
                "action": "null retention; target cycle absent or incomplete",
                "evidence": t,
            })
    if verify["errors"]:
        issues.append({
            "issue_type": "svg_contract_violation", "status": "flagged",
            "action": "review gids/width in SVG",
            "evidence": verify["errors"],
        })
    issues_blob = {
        "schema": engine.ISSUE_SCHEMA,
        "case_id": fk.case_id_of(case),
        "issues": issues,
        "anomalies": anomalies,
        "summary": {
            "issues": len(issues),
            "flagged": sum(1 for x in issues if x["status"] == "flagged"),
            "anomalies": len(anomalies),
        },
        "anomaly_categories": sorted({r["category"] for r in anomalies}),
    }
    info["anomaly_categories"] = issues_blob["anomaly_categories"]
    info["anomalies_count"] = len(anomalies)

    # ---------------- write text records ----------------
    info_path = os.path.join(out_dir, "figure_info.json")
    issues_path = os.path.join(out_dir, "issues.json")
    anomalies_path = os.path.join(out_dir, "anomalies.csv")
    fk.write_json(info_path, info)
    fk.write_json(issues_path, issues_blob)
    engine.write_anomalies_csv(anomalies_path, anomalies)

    result["issues_summary"] = issues_blob["summary"]
    result["anomalies_summary"] = {
        "count": len(anomalies),
        "categories": issues_blob["anomaly_categories"],
        "csv": "anomalies.csv",
    }
    result["battery_metrics"] = info["metrics"]
    result["figure_info"] = {
        "columns": info["columns"],
        "capacity_unit": capacity_unit,
        "specific_capacity": specific,
        "active_mass_mg": ds["active_mass_mg"],
        "width_cm": req["width_cm"],
        "gids": info["gids"],
        "axes": info["axes"],
    }
    result["uncertainty"].extend(uncertainty)
    result["change_records"] = [{
        "at": fk.timestamp(),
        "action": "plot_battery",
        "version": engine.SKILL_VERSION,
        "rows": len(ds["data"]),
        "selected_cycles": plot["plotted_cycles"],
    }]

    # ---------------- validation ----------------
    val.check("cycles", metrics["cycles_present"] >= 1,
              "no cycle numbers" if metrics["cycles_present"] < 1 else
              f"{metrics['cycles_present']} cycle(s)")
    val.check("capacity", any(m["selected"] is not None for m in metrics["per_cycle"]),
              "no capacity points")
    retention_bad = []
    base_cycle = metrics["retention"]["base_cycle"]
    base_m = next((m for m in metrics["per_cycle"] if m["cycle"] == base_cycle), None)
    base_complete = bool(base_m and base_m.get("complete") and base_m.get("selected"))
    for t in metrics["retention"]["targets"]:
        should_have = bool(base_complete and t["complete"])
        if should_have and t["retention_percent"] is None:
            retention_bad.append(t["cycle"])
        if not should_have and t["retention_percent"] is not None:
            retention_bad.append(t["cycle"])
    val.check("retention-consistent", not retention_bad,
              f"inconsistent target cycles: {retention_bad}" if retention_bad else
              "target nulls match incomplete/absent cycles")
    val.check("svg-parse", bool(verify["ok"]), "; ".join(verify["errors"]) if verify["errors"]
              else f"{len(verify['present_gids'])} target gid(s) present")

    artifacts = [
        fk.artifact_entry(plot["svg"], "svg", "battery performance figure"),
        fk.artifact_entry(plot["png"], "png", "preview rendered from the final SVG"),
        fk.artifact_entry(info_path, "json", "units, metrics and missingness record"),
        fk.artifact_entry(issues_path, "json", "issues and separately listed anomalies"),
        fk.artifact_entry(anomalies_path, "csv", "anomaly rows (category/action)"),
    ]
    if png_info.get("renderer"):
        val.check("png", os.path.isfile(plot["png"]) and os.path.getsize(plot["png"]) > 0,
                  str(png_info))
    else:
        val.warn("png", False, "PNG preview unavailable; SVG produced")

    # Tentative status, then contract audit and finalize.
    result["status"] = "ok" if val.ok else "partial"
    contract = fk.contract_copy(case)
    preview_for_audit = dict(result)
    audit = engine.audit_contract(contract, preview_for_audit, artifacts)
    audit["case_id"] = fk.case_id_of(case)
    check_path = os.path.join(out_dir, "output_contract_check.json")
    fk.write_json(check_path, audit)
    artifacts.append(fk.artifact_entry(check_path, "json",
                                      "per-field output_contract self-check"))
    val.check("output-contract", bool(audit.get("ok")),
              "all output_contract fields mapped" if audit.get("ok") else
              "unmapped: " + ", ".join(audit.get("unmapped", [])))
    if audit.get("unmapped"):
        val.warn("output-contract-unmapped", False, ", ".join(audit["unmapped"]))
    result["contract_fields"] = audit.get("fields", [])
    result["output_contract_check"] = {
        "ok": audit.get("ok"), "present": audit.get("present"),
        "filled": audit.get("filled", []), "unmapped": audit.get("unmapped", []),
    }
    result["contract_compliance_preview"] = {
        "present": audit.get("present"), "ok": audit.get("ok"),
        "fields": len(audit.get("fields", [])),
        "unmapped": audit.get("unmapped", []),
    }
    result["status"] = "ok" if val.ok else "partial"
    result["summary"] = (
        f"Battery figure: {metrics['cycles_present']} cycle(s), "
        f"{len(ds['data'])} rows, {'specific ' if specific else ''}capacity in "
        f"{capacity_unit}, retention {_ret_text(metrics)}.")

    fk.finalize(result, out_dir, val, artifacts)
    print(json.dumps({
        "status": result["status"],
        "cycles": metrics["cycles_present"],
        "retention": metrics["retention"]["targets"],
        "validation_ok": val.ok,
        "gids": len(verify["present_gids"]),
    }, ensure_ascii=False, default=str))
    return 0


def _ret_text(metrics):
    targets = metrics["retention"]["targets"]
    if not targets:
        return "n/a"
    hit = next((x for x in reversed(targets) if x["retention_percent"] is not None), None)
    return (f"{hit['retention_percent']:.1f}% at cycle {hit['cycle']}"
            if hit else "n/a")


if __name__ == "__main__":
    raise SystemExit(main())
