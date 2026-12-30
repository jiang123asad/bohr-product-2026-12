#!/usr/bin/env python3
"""Core battery-test parsing, metric derivation and figure rendering.

The public entry point is ``plot_cycles.py <data.csv> <request.json> <out_dir>``.
Everything here is deterministic: the same CSV and JSON produce the same data
record and the same SVG (apart from optional document metadata).

Design rules:
* step text wins; when absent, current sign is used (discharge < 0, rest == 0);
* capacity columns may be single (per-step reset) or separate charge/discharge
  columns (per-cycle cumulative), and CC + CV charge segments are stitched;
* missing cycles and half cycles stay missing: no interpolation, no CE point,
  no retention point for an incomplete cycle;
* target element ids follow the challenge contract (chg-n, dchg-n, cyclabel-n,
  cyclead-n, retention, ce).
"""
from __future__ import annotations

import csv
import json
import math
import os
import re
import sys
import warnings
from collections import OrderedDict, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import figurekit as fk  # noqa: E402

CHALLENGE_ID = "challenge-c855eb23"
SKILL_VERSION = "1.1.0"
PLOT_SCHEMA = "bohrium-graphics/battery-figure-info@2"
ISSUE_SCHEMA = "bohrium-graphics/battery-issues@2"

CYCLE_ALIASES = (
    "Cycle ID", "Cycle_ID", "Cycle Index", "Cycle_Index", "cycle number",
    "Cycle Number", "Cycle", "cycle", "循环号", "循环编号", "循环",
)
STEP_ALIASES = (
    "Step Type", "Step_Type", "工步状态", "工步类型", "Step", "step",
    "工步", "Mode", "mode", "State", "state", "Status", "status",
)
VOLTAGE_ALIASES = (
    "Voltage", "voltage", "Voltage(V)", "Voltage (V)", "Potential", "potential",
    "Ewe", "ewe", "电压",
)
CURRENT_ALIASES = (
    "Current", "current", "Current(A)", "Current (A)", "Current(mA)",
    "Current (mA)", "I", "i", "电流",
)
EFFICIENCY_ALIASES = (
    "Coulombic Efficiency", "Coulombic Efficiency(%)", "Coulombic efficiency (%)",
    "CE", "ce", "库伦效率", "库仑效率",
)
TIME_ALIASES = ("Time", "time", "Time(s)", "Time (s)", "Time(min)", "时间")


def norm_key(value) -> str:
    """Lowercase alphanumeric key, keeping CJK characters."""
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", str(value or "").lower())


def _aliases(kind: str):
    return {
        "cycle": CYCLE_ALIASES,
        "step": STEP_ALIASES,
        "voltage": VOLTAGE_ALIASES,
        "current": CURRENT_ALIASES,
        "efficiency": EFFICIENCY_ALIASES,
        "time": TIME_ALIASES,
    }[kind]


def find_col(cols, kind: str):
    """Find a column by exact normalized alias, then by conservative substring."""
    aliases = [norm_key(a) for a in _aliases(kind)]
    normal = [(c, norm_key(c)) for c in cols]
    for alias in aliases:
        if not alias:
            continue
        for col, ncol in normal:
            if ncol == alias:
                return col
    for alias in aliases:
        if len(alias) < 2:
            continue
        for col, ncol in normal:
            if alias in ncol:
                return col
    return None


def _unit_candidates(col):
    """Unit candidates from bracket, slash suffix and the whole header."""
    s = str(col or "")
    out = []
    for m in re.finditer(r"[\(\[]\s*([^\)\]]+?)\s*[\)\]]", s):
        out.append(m.group(1))
    if "/" in s:
        parts = s.split("/")
        if len(parts) >= 2:
            out.append("/".join(parts[1:]))
            out.append(parts[-1])
    out.append(s)
    return out


def _norm_unit(text) -> str:
    s = str(text or "").strip().lower()
    s = s.replace("µ", "u").replace("μ", "u").replace("·", "").replace("•", "")
    s = s.replace("⁻¹", "-1").replace("−1", "-1").replace("^-1", "-1").replace("^−1", "-1")
    s = s.replace(".", "")
    s = re.sub(r"\s+", "", s)
    return s.strip("()[]{};,")


def classify_capacity_unit(text):
    t = _norm_unit(text)
    if not t:
        return None
    if re.search(r"mah(?:/g|g-?1|g1)", t) or ("mah" in t and ("/g" in t or "g-1" in t)):
        return "specific"
    if re.search(r"(?:^|[^a-z])uah(?:$|[^a-z])", t) or t in ("uah",):
        return "uah"
    if t in ("mah", "ma.h"):
        return "mah"
    if t in ("ah", "a.h"):
        return "ah"
    # Fallback for verbose headers such as "Gravimetric capacity in mAh".
    if "mah" in t:
        return "specific" if ("/g" in t or "g-1" in t) else "mah"
    if "uah" in t:
        return "uah"
    if t.endswith("ah"):
        return "ah"
    return None


def infer_capacity_unit(col, cfg=None):
    """Return {kind, label, specific, assumed, source, raw}."""
    configured = fk.case_get(cfg, "capacity_unit", "data_unit") if isinstance(cfg, dict) else None
    if configured:
        kind = classify_capacity_unit(configured)
        if kind:
            return {"kind": kind, "label": "mAh g⁻¹" if kind == "specific" else
                    {"mah": "mAh", "ah": "Ah", "uah": "uAh"}[kind],
                    "specific": kind == "specific", "assumed": False,
                    "source": "config", "raw": str(configured)}
    for cand in _unit_candidates(col):
        kind = classify_capacity_unit(cand)
        if kind:
            return {"kind": kind, "label": "mAh g⁻¹" if kind == "specific" else
                    {"mah": "mAh", "ah": "Ah", "uah": "uAh"}[kind],
                    "specific": kind == "specific", "assumed": False,
                    "source": "header", "raw": str(cand)}
    return {"kind": "mah", "label": "mAh", "specific": False, "assumed": True,
            "source": "default", "raw": str(col or "")}


def infer_voltage_factor(col):
    """Voltage in mV is converted to V; V and unknown headers stay as-is."""
    for cand in _unit_candidates(col):
        t = _norm_unit(cand)
        if t in ("mv", "millivolt", "millivolts"):
            return 0.001, "mV"
        if t in ("v", "volt", "volts"):
            return 1.0, "V"
    t = _norm_unit(col)
    if "mv" in t:
        return 0.001, "mV"
    return 1.0, "V"


def parse_mass(cfg, log):
    """Return (active mass in mg or None, note)."""
    if not isinstance(cfg, dict):
        return None, None
    candidates = [
        ("active_mass", fk.case_get(cfg, "active_mass_unit", "mass_unit")),
        ("active_mass_mg", fk.case_get(cfg, "active_mass_unit", "mass_unit")),
        ("active_material_mass_mg", None),
        ("mass_mg", None),
        ("electrode_mass_mg", None),
        ("mass", fk.case_get(cfg, "mass_unit")),
    ]
    for key, unit_raw in candidates:
        if fk.case_get(cfg, key) is None:
            continue
        v = fk.to_float(fk.case_get(cfg, key))
        if v is None or v <= 0 or not math.isfinite(v):
            log.add("invalid_active_mass", f"{key}={fk.case_get(cfg, key)!r} is not positive",
                    "mass ignored; capacity falls back to mAh unless data are already specific")
            return None, None
        unit = str(unit_raw or ("mg" if key.endswith("_mg") else "mg")).strip().lower()
        unit = unit.replace("µ", "u").replace("μ", "u")
        if unit in ("g", "gram", "grams"):
            mg, shown = v * 1000.0, f"{key}={v} g"
        elif unit == "kg":
            mg, shown = v * 1e6, f"{key}={v} kg"
        elif unit in ("ug", "microgram", "micrograms"):
            mg, shown = v / 1000.0, f"{key}={v} ug"
        elif unit in ("mg", "milligram", "milligrams"):
            mg, shown = v, f"{key}={v} mg"
        else:
            log.add("unknown_mass_unit", f"mass unit {unit!r} not recognised for {key}",
                    "mass treated as mg", severity="warning")
            mg, shown = v, f"{key}={v} (unit assumed mg)"
        return mg, shown
    return None, None


def step_kind(value, cfg):
    """Classify one step value as charge, discharge, rest or None."""
    s = str(value or "").strip().lower()
    if not s:
        return None
    charge_words = [str(x).strip().lower() for x in
                    (fk.case_get(cfg, "charge_steps", "charge_values") or [])]
    discharge_words = [str(x).strip().lower() for x in
                       (fk.case_get(cfg, "discharge_steps", "discharge_values") or [])]
    rest_words = [str(x).strip().lower() for x in
                  (fk.case_get(cfg, "rest_steps", "rest_values") or [])]

    for words, kind in ((rest_words, "rest"), (discharge_words, "discharge"),
                        (charge_words, "charge")):
        if s in words:
            return kind
    if any(w and w in s for w in rest_words):
        return "rest"
    # Discharge must be tested before charge because "discharge" contains "charge".
    if any(w and w in s for w in discharge_words):
        return "discharge"
    if any(tok in s for tok in ("discharge", "dischg", "dchg", "放", "放电")):
        return "discharge"
    if any(w and w in s for w in charge_words):
        return "charge"
    if any(tok in s for tok in ("charge", "chg", "充", "充电")):
        return "charge"
    if any(tok in s for tok in ("rest", "ocv", "open circuit", "静置", "搁置", "pause", "idle")):
        return "rest"
    return None


def capacity_columns(cols, log):
    """Identify generic, charge and discharge capacity columns.

    Returns {charge: col|None, discharge: col|None, generic: col|None, all: [...]}.
    """
    found = []
    for col in cols:
        n = norm_key(col)
        is_capacity = (any(tok in n for tok in ("capacity", "cap", "容量", "比容量"))
                       or n in ("q", "qmah", "qah")
                       or (n.startswith("q") and any(tok in n for tok in
                                                     ("charge", "discharge", "chg", "dchg", "充", "放"))))
        if not is_capacity:
            continue
        if any(tok in n for tok in ("efficiency", "coulomb", "efficiencypercent")):
            continue
        has_dis = any(tok in n for tok in ("discharge", "dischg", "dchg", "放"))
        n_without_dis = (n.replace("discharge", "").replace("dischg", "")
                         .replace("dchg", "").replace("放", ""))
        has_chg = any(tok in n_without_dis for tok in ("charge", "chg", "充"))
        if has_dis and has_chg:
            role = "generic"
        elif has_dis:
            role = "discharge"
        elif has_chg:
            role = "charge"
        else:
            role = "generic"
        found.append({"column": col, "role": role})
    result = {"charge": None, "discharge": None, "generic": None, "all": found}
    for rec in found:
        role = rec["role"]
        if role in ("charge", "discharge"):
            if result[role] is None:
                result[role] = rec["column"]
            else:
                log.add("duplicate_capacity_column",
                        f"multiple {role} capacity columns: {result[role]!r}, {rec['column']!r}",
                        f"using {result[role]!r}")
        elif result["generic"] is None:
            result["generic"] = rec["column"]
        else:
            log.add("duplicate_capacity_column",
                    f"multiple generic capacity columns: {result['generic']!r}, {rec['column']!r}",
                    f"using {result['generic']!r}")
    if result["charge"] is None and result["discharge"] is None:
        # A lone "Charge Capacity" column is still usable for both phases.
        for rec in found:
            if rec["role"] in ("charge", "discharge"):
                result["generic"] = rec["column"]
                break
    if result["charge"] is None and result["discharge"] is None and result["generic"] is None:
        # Last resort: first header that carries a capacity-like token.
        for col in cols:
            n = norm_key(col)
            if "capacity" in n or "容量" in n:
                result["generic"] = col
                break
    return result


class IssueLog:
    """Ordered, aggregated anomaly log used for issues.json / anomalies.csv."""

    def __init__(self):
        self._records = OrderedDict()

    def add(self, category, detail, action, cycle=None, severity="warning", count=1):
        key = (str(category), cycle, str(action), str(severity))
        if key in self._records:
            rec = self._records[key]
            rec["count"] += int(count)
            if detail and detail not in rec["detail"]:
                rec["detail"] = (rec["detail"] + "; " + str(detail))[:600]
            return
        self._records[key] = {
            "category": str(category),
            "severity": str(severity),
            "cycle": cycle,
            "count": int(count),
            "detail": str(detail)[:600],
            "action": str(action),
        }

    def records(self):
        return list(self._records.values())

    def by_category(self, category):
        return [r for r in self._records.values() if r["category"] == category]

    def has(self, category):
        return any(r["category"] == category for r in self._records.values())


def normalize_request(cfg, case, log):
    """Map legacy and challenge-contract config keys onto one request object."""
    if not isinstance(cfg, dict):
        cfg = {}
    # ---- active mass -------------------------------------------------------
    mass_mg, mass_note = parse_mass(cfg, log)
    # ---- capacity / retention basis ---------------------------------------
    basis_raw = fk.case_get(cfg, "retention_of", "capacity_type", "capacity_basis", "capacity")
    basis_text = str(basis_raw or "discharge").strip().lower()
    if "charge" in basis_text and "discharge" not in basis_text:
        capacity_type = "charge"
    elif "discharge" in basis_text or not basis_text:
        capacity_type = "discharge"
    else:
        capacity_type = "discharge"
        log.add("invalid_capacity_type", f"retention_of/capacity_type={basis_raw!r}",
                "treated as discharge")
    # ---- coulombic efficiency ---------------------------------------------
    ce_raw = fk.case_get(cfg, "coulombic_efficiency", "ce_definition", "ce")
    ce_text = re.sub(r"\s+", "", str(ce_raw or "discharge/charge").lower())
    if ce_text in ("charge/discharge", "charge/dchg", "charge/charge?"):
        ce_mode = "charge/discharge"
    elif ce_text == "discharge/charge":
        ce_mode = "discharge/charge"
    elif ce_text:
        ce_mode = "discharge/charge"
        log.add("invalid_coulombic_efficiency", f"coulombic_efficiency={ce_raw!r}",
                "treated as discharge/charge")
    else:
        ce_mode = "discharge/charge"
    # ---- cycle lists -------------------------------------------------------
    def as_cycles(value):
        if value is None:
            return []
        if isinstance(value, (list, tuple)):
            vals = value
        else:
            vals = [value]
        out = []
        for v in vals:
            n = fk.to_float(v)
            if n is None:
                continue
            iv = int(round(n))
            if iv > 0 and iv not in out:
                out.append(iv)
        return out

    target_raw = fk.case_get(cfg, "target_cycles", "target_cycle")
    if target_raw is None:
        target_raw = fk.case_get(cfg, "cycles")
    targets = as_cycles(target_raw)
    plot_raw = fk.case_get(cfg, "plot_cycles", "voltage_cycles", "selected_cycles")
    if plot_raw is None:
        plot_raw = fk.case_get(cfg, "cycles")
    plot_cycles = as_cycles(plot_raw)
    plot_from_config = plot_raw is not None
    # ---- retention base ----------------------------------------------------
    base_raw = fk.case_get(cfg, "retention_base_cycle", "retention_base", "base_cycle")
    if base_raw is None:
        base_raw = 1
    base_is_first = isinstance(base_raw, str) and base_raw.strip().lower() in ("first", "initial")
    base_cycle = None if base_is_first else fk.to_float(base_raw)
    if base_cycle is not None:
        base_cycle = int(round(base_cycle))
    # ---- figure width ------------------------------------------------------
    width_raw = fk.case_get(cfg, "figure_width_mm", "width_mm")
    width_cm = fk.to_float(fk.case_get(cfg, "width_cm"))
    width_source = "figure_width_mm"
    if width_raw is not None and fk.to_float(width_raw):
        width_mm = float(fk.to_float(width_raw))
    elif width_cm:
        width_mm = width_cm * 10.0
        width_source = "width_cm"
    else:
        width_mm = 170.0
        width_source = "default"
    if width_mm < 40 or width_mm > 400:
        log.add("unusual_figure_width", f"figure width {width_mm} mm outside 40-400 mm",
                "clamped to 40-400 mm")
        width_mm = min(400.0, max(40.0, width_mm))
    # ---- current sign ------------------------------------------------------
    sign_raw = str(fk.case_get(cfg, "current_sign", "charge_sign") or "positive").lower()
    positive_is_charge = sign_raw.startswith("pos")
    return {
        "raw_config": cfg,
        "active_mass_mg": mass_mg,
        "mass_note": mass_note,
        "capacity_type": capacity_type,
        "ce_mode": ce_mode,
        "targets": targets,
        "plot_cycles": plot_cycles,
        "plot_from_config": plot_from_config,
        "base_is_first": base_is_first,
        "base_cycle": base_cycle,
        "width_mm": width_mm,
        "width_cm": width_mm / 10.0,
        "width_source": width_source,
        "positive_is_charge": positive_is_charge,
    }


def _stitch_and_orient(points):
    """Stitch CC+CV/step segments and return points sorted by capacity from 0.

    A new step segment whose first capacity lies below the previous cumulative
    end is treated as a per-step reset and offset to the previous end.  Curves
    reported as remaining capacity (descending) are mirrored so every curve
    starts at zero capacity and increases to the right.
    """
    if not points:
        return []
    segments = []
    cur = []
    last_step = object()
    for p in points:
        step = p.get("step_raw")
        if cur and step not in (None, "") and last_step not in (None, "") and step != last_step:
            segments.append(cur)
            cur = []
        cur.append(p)
        last_step = step
    if cur:
        segments.append(cur)

    stitched = []
    prev_end = None
    for seg in segments:
        vals = [p["capacity_plot"] for p in seg if p["capacity_plot"] is not None]
        if not vals:
            continue
        seg_min, seg_max = min(vals), max(vals)
        offset = 0.0
        if prev_end is not None:
            tol = max(1e-9, 1e-4 * abs(prev_end))
            if seg_min < prev_end - tol:
                offset = prev_end - seg_min
        for p in seg:
            q = dict(p)
            q["x"] = p["capacity_plot"] + offset
            stitched.append(q)
        prev_end = max(seg_max + offset, prev_end if prev_end is not None else -math.inf)

    if not stitched:
        return []
    min_x = min(p["x"] for p in stitched)
    max_x = max(p["x"] for p in stitched)
    tol = max(1e-9, 1e-4 * max(abs(max_x), abs(min_x), 1.0))
    if max_x - min_x > tol:
        for p in stitched:
            p["x"] = p["x"] - min_x
        max_x = max(p["x"] for p in stitched)
        if len(stitched) >= 2 and stitched[0]["x"] > stitched[-1]["x"] + tol:
            for p in stitched:
                p["x"] = max_x - p["x"]
    stitched.sort(key=lambda p: p["x"])
    return stitched


def parse_csv(csv_path, req, cfg, log):
    """Parse CSV rows, classify steps and convert units."""
    rows, cols, delim, encoding = fk.read_table(csv_path)
    mapping = {
        "cycle": find_col(cols, "cycle"),
        "step": find_col(cols, "step"),
        "voltage": find_col(cols, "voltage"),
        "current": find_col(cols, "current"),
        "efficiency": find_col(cols, "efficiency"),
        "time": find_col(cols, "time"),
    }
    cap_cols = capacity_columns(cols, log)
    mapping["capacity"] = cap_cols["generic"] or " | ".join(
        c for c in (cap_cols["charge"], cap_cols["discharge"]) if c)
    if not mapping["cycle"] or not mapping["capacity"]:
        return {"error": "missing_columns", "rows": rows, "cols": cols, "delimiter": delim,
                "encoding": encoding, "mapping": mapping, "cap_cols": cap_cols,
                "data": [], "parse_errors": 0}
    # Units per capacity column.
    units = {}
    for col in cols:
        if col in (cap_cols["charge"], cap_cols["discharge"], cap_cols["generic"]):
            units[col] = infer_capacity_unit(col, cfg)
    if cap_cols["generic"] and cap_cols["generic"] not in units:
        units[cap_cols["generic"]] = infer_capacity_unit(cap_cols["generic"], cfg)
    v_factor, v_unit = infer_voltage_factor(mapping["voltage"]) if mapping["voltage"] else (1.0, "V")
    mass_g = (req["active_mass_mg"] / 1000.0) if req["active_mass_mg"] else None
    data = []
    parse_errors = 0
    rest_rows = 0
    step_inferred_rows = 0
    fallback_rows = 0
    missing_voltage_rows = 0
    missing_capacity_rows = 0
    unknown_step_rows = 0
    neg_capacity_rows = 0

    for i, row in enumerate(rows, start=2):
        cyc_raw = fk.to_float(row.get(mapping["cycle"]))
        if cyc_raw is None or not math.isfinite(cyc_raw):
            parse_errors += 1
            log.add("unparsed_cycle_row", f"row {i}: cycle is not numeric",
                    "row skipped")
            continue
        cyc_int = int(round(cyc_raw))
        if cyc_int <= 0:
            parse_errors += 1
            log.add("nonpositive_cycle_row", f"row {i}: cycle={cyc_raw}",
                    "row skipped")
            continue
        step_raw = row.get(mapping["step"]) if mapping["step"] else None
        kind = step_kind(step_raw, cfg)
        cur = fk.to_float(row.get(mapping["current"])) if mapping["current"] else None
        if kind is None:
            if cur is not None and math.isfinite(cur):
                if abs(cur) <= 1e-12:
                    kind = "rest"
                else:
                    kind = "charge" if ((cur > 0) == req["positive_is_charge"]) else "discharge"
                    step_inferred_rows += 1
            elif (step_raw is None or str(step_raw).strip() == "") and mapping["current"] is None:
                kind = "discharge"
                fallback_rows += 1
            else:
                unknown_step_rows += 1
                log.add("unknown_step_row",
                        f"row {i}: step={step_raw!r}, current={cur!r}",
                        "row skipped; no charge/discharge inferred")
                continue
        if kind == "rest":
            rest_rows += 1
            continue
        if kind not in ("charge", "discharge"):
            unknown_step_rows += 1
            continue
        cap_col = cap_cols.get(kind) or cap_cols.get("generic")
        if not cap_col:
            missing_capacity_rows += 1
            log.add("missing_capacity_column", f"row {i}: no capacity column for {kind}",
                    "row skipped")
            continue
        cap_raw = fk.to_float(row.get(cap_col))
        if cap_raw is None or not math.isfinite(cap_raw):
            missing_capacity_rows += 1
            log.add("missing_capacity_value", f"row {i}: capacity is blank/non-numeric",
                    "row skipped; no value imputed")
            continue
        if cap_raw < 0:
            neg_capacity_rows += 1
            cap_raw = abs(cap_raw)
        unit = units.get(cap_col) or infer_capacity_unit(cap_col, cfg)
        factor = {"mah": 1.0, "ah": 1000.0, "uah": 0.001, "specific": 1.0}[unit["kind"]]
        cap_mah = cap_raw * factor
        if unit["specific"]:
            capacity_plot = cap_raw
            row_specific = True
        elif mass_g:
            capacity_plot = cap_mah / mass_g
            row_specific = True
        else:
            capacity_plot = cap_mah
            row_specific = False
        v = fk.to_float(row.get(mapping["voltage"])) if mapping["voltage"] else None
        if v is not None and math.isfinite(v):
            v = v * v_factor
        else:
            v = None
            if mapping["voltage"]:
                missing_voltage_rows += 1
        data.append({
            "row": i,
            "cycle": cyc_int,
            "step": kind,
            "step_raw": None if step_raw is None else str(step_raw).strip(),
            "capacity_raw": cap_raw,
            "capacity_mah": cap_mah,
            "capacity_plot": capacity_plot,
            "specific_row": row_specific,
            "voltage": v,
            "current": cur,
        })

    if rest_rows:
        log.add("rest_rows_excluded", f"{rest_rows} rest row(s) ignored",
                "rest segments are not plotted or used in capacities")
    if step_inferred_rows:
        log.add("step_inferred_from_current",
                f"{step_inferred_rows} row(s) classified by current sign",
                "positive=charge, negative=discharge, zero=rest")
    if fallback_rows:
        log.add("step_inferred", f"{fallback_rows} row(s) had no step/current column",
                "all records treated as discharge")
    if missing_voltage_rows:
        log.add("missing_voltage_value",
                f"{missing_voltage_rows} numeric capacity row(s) lack voltage",
                "capacity metrics still use them; curves omit those points")
    if missing_capacity_rows:
        log.add("missing_capacity_value",
                f"{missing_capacity_rows} row(s) had no usable capacity",
                "rows skipped; no value imputed")
    if unknown_step_rows:
        log.add("unknown_step_row", f"{unknown_step_rows} row(s) with unknown step",
                "rows skipped")
    if neg_capacity_rows:
        log.add("negative_capacity", f"{neg_capacity_rows} negative capacity value(s)",
                "absolute magnitude used as capacity")
    if parse_errors:
        log.add("unparsed_rows", f"{parse_errors} row(s) skipped due to cycle/format",
                "no synthetic rows added")
    # Unit assumptions / degradation.
    specific = any(rec["specific_row"] for rec in data) or mass_g is not None
    used_units = [units[c] for c in units]
    for u in used_units:
        if u["assumed"]:
            log.add("capacity_unit_assumed",
                    f"column {u['raw']!r} has no explicit capacity unit",
                    "treated as mAh before mass conversion")
    if not specific:
        log.add("capacity_unit_degraded",
                "No active mass and no specific-capacity unit: capacity is shown in mAh, not mAh/g.",
                "capacity shown in mAh; active mass not supplied")
    return {
        "rows": rows, "cols": cols, "delimiter": delim, "encoding": encoding,
        "mapping": mapping, "cap_cols": cap_cols, "units": units,
        "voltage_factor": v_factor, "voltage_unit": v_unit,
        "data": data, "parse_errors": parse_errors,
        "specific_capacity": specific,
        "capacity_unit": "mAh g⁻¹" if specific else "mAh",
        "active_mass_mg": req["active_mass_mg"],
        "mass_note": req["mass_note"],
        "rest_rows": rest_rows,
        "missing_voltage_rows": missing_voltage_rows,
        "missing_capacity_rows": missing_capacity_rows,
        "unknown_step_rows": unknown_step_rows,
    }


def compute_metrics(ds, req, log):
    """Derive per-cycle capacities, CE, retention and normalized curves."""
    data = ds["data"]
    by_cycle = defaultdict(lambda: {"charge": [], "discharge": []})
    for p in data:
        by_cycle[p["cycle"]][p["step"]].append(p)
    cycles = sorted(by_cycle)
    curves = {}
    per_cycle = []
    ce_mode = req["ce_mode"]
    cap_type = req["capacity_type"]

    for c in cycles:
        raw_chg = by_cycle[c]["charge"]
        raw_dis = by_cycle[c]["discharge"]
        chg_curve = _stitch_and_orient(raw_chg)
        dis_curve = _stitch_and_orient(raw_dis)
        curves[c] = {"charge": chg_curve, "discharge": dis_curve}
        q_ch = max((p["x"] for p in chg_curve), default=None)
        q_dis = max((p["x"] for p in dis_curve), default=None)
        complete = (q_ch is not None and q_dis is not None and q_ch > 0 and q_dis > 0)
        selected = q_dis if cap_type == "discharge" else q_ch
        ce = None
        if complete:
            if ce_mode == "charge/discharge":
                ce = q_ch / q_dis * 100.0
            else:
                ce = q_dis / q_ch * 100.0
        per_cycle.append({
            "cycle": c,
            "charge": q_ch,
            "discharge": q_dis,
            "selected": selected,
            "coulombic_efficiency": ce,
            "complete": complete,
            "n_charge_points": len(raw_chg),
            "n_discharge_points": len(raw_dis),
            "n_charge_curve_points": sum(1 for p in chg_curve if p.get("voltage") is not None),
            "n_discharge_curve_points": sum(1 for p in dis_curve if p.get("voltage") is not None),
        })

    # Missing cycles and incomplete half cycles are listed separately.
    missing_cycles = []
    if cycles:
        for c in range(min(cycles), max(cycles) + 1):
            if c not in by_cycle:
                missing_cycles.append(c)
    missing_half = []
    for m in per_cycle:
        if not m["complete"]:
            missing_half.append(m["cycle"])
            missing = []
            if m["charge"] is None or m["charge"] <= 0:
                missing.append("charge")
            if m["discharge"] is None or m["discharge"] <= 0:
                missing.append("discharge")
            log.add("half_cycle_missing",
                    f"cycle {m['cycle']}: {'+'.join(missing) or 'invalid'} capacity missing",
                    "no CE or retention point plotted for this cycle", cycle=m["cycle"])
    if missing_cycles:
        log.add("missing_cycles",
                f"{len(missing_cycles)} cycle(s) absent between {min(cycles)} and {max(cycles)}",
                "left as gaps; no interpolation", count=len(missing_cycles))

    # Base cycle for retention.
    base_cycle = None
    if req["base_is_first"]:
        base_cycle = next((m["cycle"] for m in per_cycle if m["complete"]), None)
    elif req["base_cycle"] is not None:
        base_cycle = req["base_cycle"]
    base = next((m for m in per_cycle if m["cycle"] == base_cycle), None)
    base_complete = bool(base and base["complete"] and base["selected"])
    if base_cycle is None:
        log.add("retention_base_missing",
                "no complete cycle is available as retention base",
                "retention is null for every cycle")
    elif base is None:
        log.add("retention_base_missing",
                f"retention base cycle {base_cycle} is absent",
                "retention is null for every cycle")
    elif not base_complete:
        log.add("retention_base_incomplete",
                f"retention base cycle {base_cycle} lacks a complete charge/discharge pair",
                "retention is null for every cycle")

    retention_series = []
    if base_complete:
        for m in per_cycle:
            if m["complete"] and m["selected"] is not None:
                retention_series.append({
                    "cycle": m["cycle"],
                    "retention_percent": m["selected"] / base["selected"] * 100.0,
                })

    # Target retention, including explicit nulls for absent/incomplete targets.
    target_metrics = []
    for t in req["targets"]:
        tm = next((m for m in per_cycle if m["cycle"] == t), None)
        ret = None
        if base_complete and tm and tm["complete"] and tm["selected"] is not None:
            ret = tm["selected"] / base["selected"] * 100.0
        target_metrics.append({
            "cycle": t,
            "capacity": tm["selected"] if tm else None,
            "retention_percent": ret,
            "present": tm is not None,
            "complete": bool(tm and tm["complete"]),
        })
        if tm is None:
            log.add("retention_unavailable", f"requested target cycle {t} is absent",
                    "null retention; target cycle absent", cycle=t)
        elif not tm["complete"]:
            log.add("retention_unavailable",
                    f"requested target cycle {t} is incomplete",
                    "null retention; half cycle missing", cycle=t)
        elif base_complete and ret is None:
            log.add("retention_unavailable", f"retention not computable for cycle {t}",
                    "null retention", cycle=t)

    ce_series = [
        {"cycle": m["cycle"], "coulombic_efficiency": m["coulombic_efficiency"]}
        for m in per_cycle if m["complete"] and m["coulombic_efficiency"] is not None
    ]
    ce_values = [x["coulombic_efficiency"] for x in ce_series]
    retention_targets = target_metrics
    metrics = {
        "cycles_present": len(cycles),
        "cycle_min": min(cycles) if cycles else None,
        "cycle_max": max(cycles) if cycles else None,
        "missing_cycles": missing_cycles,
        "missing_half_cycles": missing_half,
        "complete_cycles": sum(1 for m in per_cycle if m["complete"]),
        "per_cycle": per_cycle,
        "retention": {
            "base_cycle": base_cycle,
            "base_capacity": base["selected"] if base_complete else None,
            "targets": retention_targets,
            "series": retention_series,
            "formula": "Q(target)/Q(base)*100 with the configured capacity type; "
                       "complete cycles only",
        },
        "capacity_type": cap_type,
        "capacity_unit": ds["capacity_unit"],
        "coulombic_efficiency": {
            "definition": "charge/discharge*100" if ce_mode == "charge/discharge"
            else "discharge/charge*100",
            "mean": (sum(ce_values) / len(ce_values)) if ce_values else None,
            "min": min(ce_values) if ce_values else None,
            "max": max(ce_values) if ce_values else None,
            "n": len(ce_values),
            "series": ce_series,
        },
        "conversion": {
            "capacity_unit_in": " | ".join(sorted({u["label"] for u in ds["units"].values()})) or "mAh",
            "active_mass_mg": ds["active_mass_mg"],
            "mass_note": ds["mass_note"],
            "specific_capacity": ds["specific_capacity"],
            "voltage_unit_in": ds["voltage_unit"],
        },
    }
    return metrics, curves


def _plotted_cycles(metrics, req):
    present = {m["cycle"] for m in metrics["per_cycle"]}
    if req["plot_from_config"]:
        requested = req["plot_cycles"]
        return sorted(c for c in requested if c in present)
    present_sorted = sorted(present)
    n = len(present_sorted)
    if n >= 4:
        picks = [present_sorted[0], present_sorted[n // 3],
                 present_sorted[(2 * n) // 3], present_sorted[-1]]
        return sorted(set(picks))
    return present_sorted


def _color_list(count):
    import matplotlib.pyplot as plt
    if count <= 10:
        cmap = plt.get_cmap("tab10")
        return [cmap(i % 10) for i in range(count)]
    cmap = plt.get_cmap("tab20")
    return [cmap(i % 20) for i in range(count)]


def plot_figure(metrics, curves, req, info, out_dir, log):
    """Render the two-panel editable SVG (plus PNG preview)."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import numpy as np
        from matplotlib.lines import Line2D
        from matplotlib.ticker import MaxNLocator, MultipleLocator, ScalarFormatter
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"matplotlib unavailable: {exc}") from exc

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        matplotlib.rcParams.update({
            "svg.fonttype": "none",
            "font.family": "sans-serif",
            "font.sans-serif": ["Arial", "Liberation Sans", "DejaVu Sans"],
            "mathtext.default": "regular",
            "axes.linewidth": 0.6,
            "xtick.major.width": 0.5,
            "ytick.major.width": 0.5,
            "xtick.minor.width": 0.4,
            "ytick.minor.width": 0.4,
            "xtick.direction": "out",
            "ytick.direction": "out",
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "savefig.facecolor": "white",
        })

        width_mm = req["width_mm"]
        width_in = width_mm / 25.4
        height_factor = 0.56 if width_mm <= 100 else 0.44
        fig, (ax1, ax2) = plt.subplots(
            1, 2, figsize=(width_in, width_in * height_factor),
            gridspec_kw={"width_ratios": [1.08, 1.0]})

        per = metrics["per_cycle"]
        cap_map = {m["cycle"]: m["selected"] for m in per}
        ce_map = {m["cycle"]: m["coulombic_efficiency"] for m in per}
        ret_map = {x["cycle"]: x["retention_percent"]
                   for x in metrics["retention"]["series"]}
        plotted = _plotted_cycles(metrics, req)
        colors = _color_list(max(1, len(plotted)))
        color_for = {c: colors[i] for i, c in enumerate(plotted)}

        # ------------------------------------------------------------------
        # Panel (a): voltage profiles, direct labels with leader lines
        # ------------------------------------------------------------------
        all_x, all_y = [], []
        selected_info = []
        expected_gids = []
        for c in plotted:
            ch = [p for p in curves.get(c, {}).get("charge", [])
                  if p.get("voltage") is not None and p.get("x") is not None]
            dis = [p for p in curves.get(c, {}).get("discharge", [])
                   if p.get("voltage") is not None and p.get("x") is not None]
            if not ch and not dis:
                log.add("selected_cycle_not_drawn",
                        f"selected cycle {c} has no voltage-capacity point",
                        "cycle omitted from panel (a)", cycle=c)
                continue
            col = color_for[c]
            if ch:
                line, = ax1.plot([p["x"] for p in ch], [p["voltage"] for p in ch],
                                 "-", color=col, lw=1.15, solid_capstyle="round")
                line.set_gid(f"chg-{c}")
                expected_gids.append(f"chg-{c}")
                all_x.extend(p["x"] for p in ch)
                all_y.extend(p["voltage"] for p in ch)
            if dis:
                line, = ax1.plot([p["x"] for p in dis], [p["voltage"] for p in dis],
                                 "--", color=col, lw=1.05, dash_capstyle="round")
                line.set_gid(f"dchg-{c}")
                expected_gids.append(f"dchg-{c}")
                all_x.extend(p["x"] for p in dis)
                all_y.extend(p["voltage"] for p in dis)
            anchor_pts = ch or dis
            anchor = (anchor_pts[-1]["x"], anchor_pts[-1]["voltage"])
            selected_info.append({"cycle": c, "color": col, "anchor": anchor,
                                  "has_charge": bool(ch), "has_discharge": bool(dis)})

        if all_x:
            xmin_data, xmax_data = min(all_x), max(all_x)
        else:
            xmin_data, xmax_data = 0.0, 1.0
        if all_y:
            ymin_data, ymax_data = min(all_y), max(all_y)
        else:
            ymin_data, ymax_data = 2.5, 4.5
        x_span = max(xmax_data - xmin_data, 1e-9)
        x_left = min(0.0, xmin_data * 1.02)
        x_right = max(xmax_data * 1.22, x_left + 0.2 * max(xmax_data, 1.0))
        ax1.set_xlim(x_left, x_right)
        y_span = max(ymax_data - ymin_data, 0.2)
        y_bottom = max(0.0, ymin_data - 0.10 * y_span) if ymin_data >= 0 else ymin_data - 0.10 * y_span
        y_top = ymax_data + 0.10 * y_span
        ax1.set_ylim(y_bottom, y_top)
        ax1.xaxis.set_major_locator(MaxNLocator(nbins=5, min_n_ticks=3))
        ax1.yaxis.set_major_locator(MaxNLocator(nbins=5, min_n_ticks=3))
        ax1.xaxis.set_major_formatter(ScalarFormatter(useOffset=False))
        ax1.yaxis.set_major_formatter(ScalarFormatter(useOffset=False))

        # Direct cycle labels in the reserved right margin, spread vertically.
        if selected_info:
            ordered = sorted(selected_info, key=lambda item: item["anchor"][1], reverse=True)
            n_lab = len(ordered)
            y_hi = y_top - 0.11 * (y_top - y_bottom)
            y_lo = y_bottom + 0.11 * (y_top - y_bottom)
            x_label = xmax_data + 0.055 * x_span
            for idx, item in enumerate(ordered):
                if n_lab == 1:
                    y_label = (y_top + y_bottom) / 2.0
                else:
                    y_label = y_hi - (y_hi - y_lo) * idx / (n_lab - 1)
                c = item["cycle"]
                col = item["color"]
                ax_anchor, ay_anchor = item["anchor"]
                lead_x = [ax_anchor, x_label - 0.025 * x_span]
                lead_y = [ay_anchor, y_label]
                if abs(lead_y[1] - lead_y[0]) > 0.005 * (y_top - y_bottom):
                    lead, = ax1.plot(lead_x, lead_y, "-", color=col, lw=0.35, alpha=0.55)
                    lead.set_gid(f"cyclead-{c}")
                    expected_gids.append(f"cyclead-{c}")
                txt = ax1.text(x_label, y_label, str(c), color=col, fontsize=5.5,
                               ha="left", va="center", clip_on=False)
                txt.set_gid(f"cyclabel-{c}")
                expected_gids.append(f"cyclabel-{c}")

        proxy = [Line2D([0], [0], color="#333333", lw=1.15, ls="-"),
                 Line2D([0], [0], color="#333333", lw=1.05, ls="--")]
        leg1 = ax1.legend(proxy, ["Charge", "Discharge"], fontsize=5.5, frameon=False,
                          loc="lower center", handlelength=1.6, borderpad=0.2,
                          labelspacing=0.25)
        for t in leg1.get_texts():
            t.set_fontsize(5.5)
        cap_label = "Specific capacity (mAh g⁻¹)" if ds_specific(info) else "Capacity (mAh)"
        ax1.set_xlabel(cap_label, fontsize=7, labelpad=2)
        ax1.set_ylabel("Voltage (V)", fontsize=7, labelpad=2)
        ax1.tick_params(labelsize=6, length=2.5, pad=1.5)
        ax1.set_title("(a) Voltage profiles", fontsize=7, loc="left", pad=4)
        ax1.spines["top"].set_visible(False)
        ax1.spines["right"].set_visible(False)

        # ------------------------------------------------------------------
        # Panel (b): capacity, CE and retention
        # ------------------------------------------------------------------
        if per:
            cmin, cmax = metrics["cycle_min"], metrics["cycle_max"]
            all_cycles = list(range(cmin, cmax + 1))
            cap_y = [cap_map.get(c) if cap_map.get(c) is not None else np.nan
                     for c in all_cycles]
            cap_line, = ax2.plot(all_cycles, cap_y, "-o", ms=2.3, lw=1.0,
                                 color="#c0392b", label="Capacity")
            cap_line.set_gid("capacity")
            cap_vals = [v for v in cap_y if not (isinstance(v, float) and math.isnan(v))]
            if cap_vals:
                lo = min(cap_vals)
                hi = max(cap_vals)
                if hi > 0:
                    ax2.set_ylim(min(0.0, lo * 1.1), max(hi * 1.15, hi + 1e-9))
                elif hi == 0:
                    ax2.set_ylim(0, 1)
                else:
                    ax2.set_ylim(lo * 1.15 if lo < 0 else 0, 0)
            left_x = cmin - 0.5 if cmin > 0.5 else 0.0
            ax2.set_xlim(left_x, cmax + 0.5)
            ax2.xaxis.set_major_locator(MaxNLocator(integer=True, nbins=5, min_n_ticks=3))
            ax2.yaxis.set_major_locator(MaxNLocator(nbins=5, min_n_ticks=3))
            ax2.yaxis.set_major_formatter(ScalarFormatter(useOffset=False))
        else:
            ax2.set_xlim(0, 1)
            ax2.set_ylim(0, 1)
        panel_b_label = "Specific capacity (mAh g⁻¹)" if ds_specific(info) else "Capacity (mAh)"
        ax2.set_xlabel("Cycle number", fontsize=7, labelpad=2)
        ax2.set_ylabel(panel_b_label, fontsize=7, labelpad=2, color="#c0392b")
        ax2.tick_params(labelsize=6, length=2.5, pad=1.5)
        ax2.set_title("(b) Cycling performance", fontsize=7, loc="left", pad=4)
        ax2.spines["top"].set_visible(False)
        ax2.tick_params(axis="y", colors="#c0392b")

        ce_vals = [x["coulombic_efficiency"] for x in metrics["coulombic_efficiency"]["series"]]
        ret_vals = [x["retention_percent"] for x in metrics["retention"]["series"]]
        handles = [cap_line]
        labels = ["Capacity"]
        right_vals = ce_vals + ret_vals
        if right_vals or per:
            ax2b = ax2.twinx()
            if per:
                all_cycles = list(range(metrics["cycle_min"], metrics["cycle_max"] + 1))
                if metrics["coulombic_efficiency"]["series"]:
                    ce_y = [ce_map.get(c) if ce_map.get(c) is not None else np.nan
                            for c in all_cycles]
                    ce_line, = ax2b.plot(all_cycles, ce_y, "--o", ms=2.2, lw=0.85,
                                         color="#1f77b4", label="Coulombic efficiency",
                                         mfc="white", mew=0.75)
                    ce_line.set_gid("ce")
                    expected_gids.append("ce")
                    handles.append(ce_line)
                    labels.append("Coulombic efficiency")
                if metrics["retention"]["series"]:
                    ret_y = [ret_map.get(c) if ret_map.get(c) is not None else np.nan
                             for c in all_cycles]
                    ret_line, = ax2b.plot(all_cycles, ret_y, ":^", ms=2.4, lw=0.85,
                                          color="#d35400", label="Capacity retention",
                                          mfc="none", mew=0.8)
                    ret_line.set_gid("retention")
                    expected_gids.append("retention")
                    handles.append(ret_line)
                    labels.append("Capacity retention")
            upper = max(110.0, max(right_vals) * 1.10) if right_vals else 110.0
            lower = min(0.0, min(right_vals) * 1.05) if right_vals else 0.0
            ax2b.set_ylim(lower, upper)
            if upper - lower <= 140:
                ax2b.yaxis.set_major_locator(MultipleLocator(20))
            else:
                ax2b.yaxis.set_major_locator(MaxNLocator(nbins=5, min_n_ticks=3))
            ax2b.yaxis.set_major_formatter(ScalarFormatter(useOffset=False))
            ax2b.set_ylabel("Efficiency / retention (%)", fontsize=7,
                            labelpad=3, color="#1f77b4")
            ax2b.tick_params(labelsize=6, length=2.5, pad=1.5)
            ax2b.spines["top"].set_visible(False)
            # Legend on the primary axis so both right-hand series appear once.
            leg2 = ax2.legend(handles, labels, fontsize=5.3, frameon=False,
                              loc="lower left", handlelength=1.8, borderpad=0.2,
                              labelspacing=0.25)
            for t in leg2.get_texts():
                t.set_fontsize(5.3)
            # Annotate the last computable target retention without covering the line.
            note = next((t for t in reversed(metrics["retention"]["targets"])
                         if t["retention_percent"] is not None), None)
            if note is not None and metrics["retention"]["base_cycle"] is not None:
                tx, ty = note["cycle"], note["retention_percent"]
                right_edge = tx >= (metrics["cycle_max"] - (metrics["cycle_max"] - metrics["cycle_min"]) * 0.25)
                offset = (-9, -10) if right_edge else (9, -10)
                ann = ax2b.annotate(
                    f"{ty:.1f}%", xy=(tx, ty), xytext=offset,
                    textcoords="offset points", fontsize=5.3, color="#d35400",
                    ha="right" if right_edge else "left", va="top",
                    arrowprops=dict(arrowstyle="-", lw=0.35, color="#d35400", alpha=0.7))
                ann.set_gid("retention-note")
                expected_gids.append("retention-note")
        else:
            leg2 = ax2.legend(handles, labels, fontsize=5.3, frameon=False,
                              loc="lower left", handlelength=1.8, borderpad=0.2)
            for t in leg2.get_texts():
                t.set_fontsize(5.3)

        fig.tight_layout(pad=0.35)

        def _visible_ticks(axis_obj):
            lo, hi = axis_obj.get_view_interval()
            return [float(v) for v in axis_obj.get_ticklocs()
                    if lo - 1e-9 <= float(v) <= hi + 1e-9]

        tick_info = {
            "panel_a": {
                "xticks": _visible_ticks(ax1.xaxis),
                "yticks": _visible_ticks(ax1.yaxis),
            },
            "panel_b": {
                "xticks": _visible_ticks(ax2.xaxis),
                "yticks_left": _visible_ticks(ax2.yaxis),
                "yticks_right": _visible_ticks(ax2b.yaxis) if "ax2b" in locals() else [],
            },
        }
        out_svg = os.path.join(out_dir, "figure.svg")
        out_png = os.path.join(out_dir, "figure.png")
        fig.savefig(out_svg, format="svg")
        plt.close(fig)

    png_info = {}
    try:
        png_info = fk.render_svg_to_png(out_svg, out_png, dpi=300)
    except Exception as exc:  # noqa: BLE001
        log.add("png_preview_unavailable", str(exc),
                "SVG is still valid; PNG preview not produced", severity="warning")

    axes_info = {
        "panel_a": {
            "xlim": [float(x_left), float(x_right)],
            "ylim": [float(y_bottom), float(y_top)],
            "data_xlim": [float(min(all_x)), float(max(all_x))] if all_x else None,
            "data_ylim": [float(min(all_y)), float(max(all_y))] if all_y else None,
            "xticks": tick_info["panel_a"]["xticks"],
            "yticks": tick_info["panel_a"]["yticks"],
            "scale": "linear",
        },
        "panel_b": {
            "xlim": [float(v) for v in ax2.get_xlim()],
            "ylim_left": [float(v) for v in ax2.get_ylim()],
            "ylim_right": [float(v) for v in (ax2b.get_ylim() if 'ax2b' in locals() else (0, 110))],
            "xticks": tick_info["panel_b"]["xticks"],
            "yticks_left": tick_info["panel_b"]["yticks_left"],
            "yticks_right": tick_info["panel_b"]["yticks_right"],
            "scale": "linear",
        },
    }
    return {
        "svg": out_svg, "png": out_png, "png_info": png_info,
        "expected_gids": sorted(set(expected_gids)),
        "plotted_cycles": sorted(item["cycle"] for item in selected_info),
        "axes": axes_info,
    }


def ds_specific(info):
    """Small helper used by the plotting code and validators."""
    return bool(info.get("specific_capacity"))


def verify_svg(svg_path, expected_gids, width_mm):
    """Parse the SVG back and check gids, width, editable text and duplicates."""
    out = {"ok": False, "errors": [], "warnings": [], "present_gids": [],
           "missing_gids": [], "duplicate_gids": [], "width_mm": None,
           "text_count": 0, "has_text": False}
    try:
        doc = fk.SVGDocument(svg_path)
    except Exception as exc:  # noqa: BLE001
        out["errors"].append(f"SVG parse failed: {exc}")
        return out
    ids = []
    for el in doc.root.iter():
        eid = el.get("id")
        if eid:
            ids.append(eid)
    from collections import Counter
    counts = Counter(ids)
    present = set(ids)
    out["present_gids"] = sorted(g for g in expected_gids if g in present)
    out["missing_gids"] = sorted(g for g in expected_gids if g not in present)
    out["duplicate_gids"] = sorted(g for g in expected_gids if counts[g] > 1)
    out["width_mm"] = doc.size.get("mm_w")
    if out["missing_gids"]:
        out["errors"].append("missing gids: " + ", ".join(out["missing_gids"]))
    if out["duplicate_gids"]:
        out["errors"].append("duplicate gids: " + ", ".join(out["duplicate_gids"]))
    if out["width_mm"] is None or abs(out["width_mm"] - float(width_mm)) > 0.8:
        out["errors"].append(f"SVG width {out['width_mm']} mm != {width_mm} mm")
    texts = doc.texts()
    out["text_count"] = len(texts)
    out["has_text"] = len(texts) >= 5
    if not out["has_text"]:
        out["errors"].append("SVG has too few editable <text> elements")
    out["ok"] = not out["errors"]
    return out


# --------------------------------------------------------------------------- #
# output_contract audit
# --------------------------------------------------------------------------- #
def contract_keys(contract):
    keys = []
    if isinstance(contract, dict):
        for k in contract.keys():
            keys.append(str(k))
        for sub in ("required_fields", "fields", "properties", "required"):
            v = contract.get(sub)
            if isinstance(v, list):
                keys.extend(str(x) for x in v)
            elif isinstance(v, dict):
                keys.extend(str(x) for x in v.keys())
    elif isinstance(contract, list):
        keys.extend(str(x) for x in contract)
    return list(dict.fromkeys(keys))


def _artifact_for_contract_key(key, artifacts):
    nk = "".join(ch for ch in str(key).lower() if ch.isalnum())
    ext_map = (("svg", ".svg"), ("png", ".png"), ("pdf", ".pdf"),
               ("tiff", ".tiff"), ("tif", ".tif"), ("csv", ".csv"),
               ("json", ".json"))
    # Prefer semantic tokens before a generic extension match.
    tokens = ("contract_check", "output_contract", "figure_info", "info", "issues",
              "anomalies", "validation", "figure_svg", "figure_png")
    for token in tokens:
        if token in nk:
            hit = next((a for a in artifacts
                        if token.replace("_", "") in
                        str(a.get("path", "")).lower().replace("_", "")), None)
            if hit:
                return os.path.basename(str(hit.get("path")))
    for token, ext in ext_map:
        if token in nk:
            hit = next((a for a in artifacts
                        if str(a.get("path", "")).lower().endswith(ext)), None)
            if hit:
                return os.path.basename(str(hit.get("path")))
    return None


def audit_contract(contract, result_preview, artifacts):
    """Return a per-field audit record without mutating result_preview."""
    fields = []
    filled, missing, unmapped = [], [], []
    if contract is None:
        return {"schema": "bohrium-graphics/output-contract-check@1",
                "present": False, "ok": True, "fields": [],
                "filled": [], "missing": [], "unmapped": [],
                "notes": "no output_contract in case.json"}
    for key in contract_keys(contract):
        if key in result_preview and result_preview.get(key) is not None:
            status, target = "filled", key
            filled.append(key)
        elif key in ("case_id", "status"):
            status, target = "implied", key
            filled.append(key)
        else:
            hit = _artifact_for_contract_key(key, artifacts)
            if hit:
                status, target = "artifact", hit
                filled.append(key)
            else:
                status, target = "unmapped", None
                unmapped.append(key)
                result_preview.setdefault(key, None)
        fields.append({"key": key, "status": status, "target": target})
    ok = not any(f["status"] == "unmapped" for f in fields)
    return {
        "schema": "bohrium-graphics/output-contract-check@1",
        "present": True,
        "ok": ok,
        "fields": fields,
        "filled": filled,
        "missing": missing,
        "unmapped": unmapped,
        "notes": "all contract fields filled or mapped to artifacts" if ok
        else "unmapped contract fields were set to null and listed",
    }


def write_anomalies_csv(path, records):
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(["category", "severity", "cycle", "count", "detail", "action"])
        for r in records:
            writer.writerow([r.get("category", ""), r.get("severity", ""),
                             "" if r.get("cycle") is None else r.get("cycle"),
                             r.get("count", 1), r.get("detail", ""), r.get("action", "")])
    return str(path)
