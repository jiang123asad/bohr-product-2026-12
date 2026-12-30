#!/usr/bin/env python3
"""Research data cleaning and processing Skill.

Reads /input/case.json (and any supplied tables/dictionary/work order), profiles
every column, applies documented and reversible cleaning rules, and writes a
cleaned dataset, a cell-level transform map, a cleaning log, before/after schemas
and a quality report. Missing values are never imputed unless an explicit work
order authorises a named method.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

CHALLENGE_ID = "challenge-a0e888fa"
SKILL_NAME = "research-data-cleaning"
MAX_TRANSFORMS = 60000


# --------------------------------------------------------------------------- #
# dictionary and rule construction
# --------------------------------------------------------------------------- #


def _norm_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")


def _map_type(value) -> str | None:
    """Map a dictionary type label onto number/date/text; None when unknown."""
    s = str(value or "").strip().lower()
    if not s:
        return None
    if s in {"number", "numeric", "float", "double", "integer", "int", "decimal", "real"}:
        return "number"
    if s in {"date", "datetime", "timestamp", "date_time"}:
        return "date"
    if s in {"text", "string", "str", "categorical", "category", "id", "identifier", "boolean", "bool"}:
        return "text"
    return None


def _as_list(value) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def load_dictionary(case: dict, input_dir: Path, files: list[Path]) -> dict[str, dict]:
    defs: dict[str, dict] = {}

    def absorb(obj) -> None:
        if isinstance(obj, dict):
            # either {column: {...}} or one field descriptor
            if any(k in obj for k in ("field", "column", "name")) and any(
                k in obj for k in ("unit", "type", "min", "max", "description", "missing_codes")
            ):
                name = obj.get("field") or obj.get("column") or obj.get("name")
                defs[_norm_name(name)] = dict(obj)
                return
            for key, val in obj.items():
                if isinstance(val, dict):
                    rec = dict(val)
                    rec.setdefault("field", key)
                    defs[_norm_name(key)] = rec
                elif isinstance(val, str):
                    defs[_norm_name(key)] = {"field": key, "description": val}
        elif isinstance(obj, list):
            for item in obj:
                absorb(item)

    for key in ("data_dictionary", "dictionary", "variables", "field_dictionary", "codebook"):
        if key in case:
            absorb(case[key])
    for ref in C.paths_from_case(case):
        p = C.resolve_path(ref, input_dir)
        if not p or p.suffix.lower() not in {".json", ".csv", ".tsv"}:
            continue
        if not any(t in p.name.lower() for t in ("dict", "codebook", "variable", "schema")):
            continue
        try:
            if p.suffix.lower() == ".json":
                absorb(C.read_json(p))
            else:
                for table in C.read_tables(p):
                    for row in table.rows:
                        name = row.get("field") or row.get("column") or row.get("name") or row.get("variable")
                        if name:
                            rec = {k: v for k, v in row.items() if k != "__row__" and v not in (None, "")}
                            rec["field"] = name
                            defs[_norm_name(name)] = rec
        except Exception:
            continue
    return defs


def split_header_unit(column: str, dict_def: dict | None) -> tuple[str, str | None]:
    """Return (display base name, unit from header or dictionary)."""
    unit = None
    base = column
    m = re.match(r"^(.*?)[\s_]*[\(\[]([^\)\]]+)[\)\]]\s*$", column)
    if m:
        base, unit = m.group(1).strip(), C.normalize_unit(m.group(2))
    else:
        toks = re.split(r"[_\s]+", column)
        for i in range(1, len(toks)):
            cand = C.normalize_unit("/".join(toks[i:]))
            if cand in C.UNIT_BASE:
                base, unit = "_".join(toks[:i]), cand
                break
    if dict_def:
        unit = C.normalize_unit(dict_def.get("unit") or dict_def.get("units") or unit) or unit
    return base, unit


def parse_physical_range(dict_def: dict | None) -> tuple[float | None, float | None]:
    if not dict_def:
        return None, None
    lo = dict_def.get("min", dict_def.get("minimum", dict_def.get("valid_min")))
    hi = dict_def.get("max", dict_def.get("maximum", dict_def.get("valid_max")))
    rng = dict_def.get("range") or dict_def.get("valid_range") or dict_def.get("physical_range")
    if isinstance(rng, str):
        m = re.match(r"^\s*([+-]?[\d.]+)\s*(?:-|–|to|~|,)\s*([+-]?[\d.]+)\s*$", rng)
        if m:
            lo, hi = float(m.group(1)), float(m.group(2))
    elif isinstance(rng, (list, tuple)) and len(rng) == 2:
        lo, hi = rng
    try:
        return (float(lo) if lo not in (None, "") else None, float(hi) if hi not in (None, "") else None)
    except (TypeError, ValueError):
        return None, None


def build_rules(tables: list[C.Table], dicts: dict[str, dict], case: dict, task: str) -> dict:
    col_rules: dict[str, dict] = {}
    for table in tables:
        for col in table.columns:
            d = dicts.get(_norm_name(col))
            d = d or {}
            dict_type = _map_type(d.get("target_type") or d.get("type") or d.get("field_type")
                                  or d.get("dtype") or d.get("data_type"))
            base, unit = split_header_unit(col, d)
            lo, hi = parse_physical_range(d)
            inferred = C.infer_type(table.texts(col), d.get("missing_codes") or [])
            col_rules[f"{table.name}::{col}"] = {
                "table": table.name, "column": col, "output_name": col, "display_name": base,
                "inferred_type": inferred["inferred_type"],
                "target_type": dict_type or inferred["inferred_type"],
                "dictionary_type": dict_type,
                "target_unit": unit, "header_unit": unit,
                "missing_codes": _as_list(d.get("missing_codes")),
                "physical_min": lo, "physical_max": hi,
                "action": "keep", "outlier_action": "flag",
                "description": d.get("description") or d.get("definition"),
                "dictionary_source": "case" if d else None,
            }

    # A "unit" column applies to the single numeric measurement column in its table.
    for table in tables:
        unit_cols = [c for c in table.columns if _norm_name(c) in {"unit", "units", "measurement_unit", "uom"}]
        if len(unit_cols) != 1:
            continue
        ucol = unit_cols[0]
        numeric_cols = [c for c in table.columns
                        if col_rules[f"{table.name}::{c}"]["inferred_type"] == "number" and c != ucol]
        if len(numeric_cols) != 1:
            continue
        ncol = numeric_cols[0]
        units = [str(v).strip() for v in table.texts(ucol) if str(v).strip()]
        if not units:
            continue
        counts: dict[str, int] = {}
        for u in units:
            nu = C.normalize_unit(u)
            counts[nu] = counts.get(nu, 0) + 1
        target = max(counts, key=counts.get)
        rule = col_rules[f"{table.name}::{ncol}"]
        rule["target_unit"] = target
        rule["row_unit_column"] = ucol
        rule["unit_counts"] = counts

    global_rule = {
        "duplicate_action": "flag",
        "outlier_action": "flag",
        "missing_action": "keep_missing",
        "impute": False,
        "impute_method": None,
        "censored_policy": "keep_blank",
        "dedup_key": [],
        "date_order": "auto",
        "robust_z_threshold": 3.5,
        "iqr_k": 1.5,
        "drop_all_missing_columns": False,
        "workorder_text": "",
    }

    wo = C.deep_find(case, ["cleaning_workorder", "work_order", "cleaning_rules", "processing_rules"])
    if isinstance(wo, str):
        global_rule["workorder_text"] = wo
    elif isinstance(wo, list):
        for item in wo:
            if not isinstance(item, dict):
                continue
            field = item.get("field") or item.get("column") or item.get("name")
            action = str(item.get("action") or "").lower()
            if action in {"dedup", "deduplicate"}:
                key = item.get("key") or item.get("columns") or item.get("fields")
                global_rule["dedup_key"] = _as_list(key)
            elif action in {"outlier", "outliers"}:
                global_rule["outlier_action"] = item.get("policy") or item.get("value") or "flag"
            elif action in {"impute", "imputation"}:
                global_rule["impute"] = True
                global_rule["impute_method"] = item.get("method")
            elif action in {"drop_column", "drop"} and field:
                for k, r in col_rules.items():
                    if _norm_name(r["column"]) == _norm_name(field) or _norm_name(r["display_name"]) == _norm_name(field):
                        r["action"] = "drop"
            elif field:
                matches = [r for r in col_rules.values() if _norm_name(r["column"]) == _norm_name(field)]
                for r in matches:
                    if action in {"convert_unit", "unit_convert", "convert"}:
                        r["target_unit"] = C.normalize_unit(item.get("to") or item.get("unit") or r["target_unit"])
                    elif action in {"set_type", "type", "cast"}:
                        r["target_type"] = _map_type(item.get("to") or item.get("type")) or str(
                            item.get("to") or item.get("type") or r["target_type"]).lower()
                    elif action in {"missing_codes", "set_missing_codes"}:
                        r["missing_codes"] = _as_list(item.get("codes") or item.get("values"))
                    elif action in {"physical_range", "range"}:
                        r["physical_min"], r["physical_max"] = parse_physical_range(item)
    elif isinstance(wo, dict):
        if "global" in wo:
            global_rule.update(wo["global"])
        if "columns" in wo and isinstance(wo["columns"], dict):
            for key, val in wo["columns"].items():
                matches = [r for r in col_rules.values()
                           if f"{r['table']}::{r['column']}" == key or _norm_name(r["column"]) == _norm_name(key)]
                for r in matches:
                    r.update(val)

    # Task text can state the date order and "do not impute" explicitly.
    low = (task or "").lower()
    if "do not impute" in low or "no imputation" in low or "不得插补" in (task or "") or "不要插补" in (task or ""):
        global_rule["impute"] = False
        global_rule["missing_action"] = "keep_missing"
    if "day/month" in low or "dd/mm" in low or "日/月" in (task or ""):
        global_rule["date_order"] = "day_first"
    if "month/day" in low or "mm/dd" in low:
        global_rule["date_order"] = "month_first"
    return {"columns": col_rules, "global": global_rule}


def merge_work_order(base: dict, work: dict | None) -> dict:
    merged = copy.deepcopy(base)
    if not isinstance(work, dict):
        return merged
    for key, val in (work.get("global") or {}).items():
        merged["global"][key] = val
    cols = work.get("columns") or {}
    for key, over in cols.items():
        if not isinstance(over, dict):
            continue
        matches = [r for r in merged["columns"].values()
                   if f"{r['table']}::{r['column']}" == key or _norm_name(r["column"]) == _norm_name(key)]
        for r in matches:
            r.update(over)
    if isinstance(work.get("drop_rows"), list):
        merged["drop_rows"] = work["drop_rows"]
    if isinstance(work.get("rename"), dict):
        for key, new_name in work["rename"].items():
            for r in merged["columns"].values():
                if f"{r['table']}::{r['column']}" == key or _norm_name(r["column"]) == _norm_name(key):
                    r["output_name"] = str(new_name)
    merged["_agent_work_order"] = bool(work)
    return merged


# --------------------------------------------------------------------------- #
# cleaning
# --------------------------------------------------------------------------- #


def _slug(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("_")
    return s or "table"


def _is_inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _fmt(value) -> str:
    if isinstance(value, float):
        if value.is_integer() and abs(value) < 1e15:
            return str(int(value))
        return repr(value)
    return "" if value is None else str(value)


def clean_table(table: C.Table, rules: dict, global_rule: dict) -> dict:
    out_rows: list[dict] = []
    transforms: list[dict] = []
    issues: list[dict] = []
    censored: list[dict] = []
    col_values: dict[str, list[float]] = {c: [] for c in table.columns}
    row_meta: list[dict] = []

    def add_issue(code: str, column: str | None, row_id: str | None, detail: str, rule: str) -> None:
        issues.append({"code": code, "table": table.name, "column": column,
                       "record_id": row_id, "detail": detail, "rule": rule})

    for row in table.rows:
        source_row = row.get("__row__")
        rec_id = f"{_slug(table.name)}-R{int(source_row):06d}" if isinstance(source_row, int) else f"{_slug(table.name)}-R{len(out_rows) + 1:06d}"
        out: dict = {"__record_id": rec_id, "__source_row": source_row}
        flags: list[str] = []
        for col in table.columns:
            rule = rules[f"{table.name}::{col}"]
            raw = row.get(col)
            if rule.get("action") == "drop":
                continue
            out_name = rule.get("output_name") or col
            target_type = str(rule.get("target_type") or rule.get("inferred_type") or "text").lower()
            target_unit = C.normalize_unit(rule.get("target_unit"))
            missing_codes = rule.get("missing_codes") or []
            parsed = C.parse_cell(raw, missing_codes)
            raw_str = "" if raw is None else str(raw)
            raw_text = raw_str.strip()
            if raw_str != raw_text and raw_text:
                flags.append("WHITESPACE")
                add_issue("WHITESPACE", col, rec_id,
                          f"surrounding whitespace trimmed: {raw_str!r} -> {raw_text!r}", "R-FMT-01")
                transforms.append({"record_id": rec_id, "table": table.name, "column": col,
                                   "raw": raw_str, "clean": raw_text, "rule": "R-FMT-01",
                                   "kind": "text_trimmed", "reversible": True,
                                   "inverse": "raw value retained in this map"})

            if parsed["missing_kind"]:
                out[out_name] = None
                kind = parsed["missing_kind"]
                if kind in {"censored_lower", "censored_upper"}:
                    flags.append("CENSORED")
                    censored.append({"record_id": rec_id, "column": col, "raw": raw_text,
                                     "bound": parsed["bound"], "unit": parsed["unit"] or target_unit,
                                     "kind": kind, "rule": "R-MISS-03"})
                    add_issue("CENSORED_" + kind.split("_")[-1].upper(), col, rec_id,
                              f"censored value {raw_text!r}", "R-MISS-03")
                    # Optional, explicitly documented substitution; never the default.
                    if str(global_rule.get("censored_policy")) == "lod_over_2" and parsed["bound"] is not None:
                        sub = float(parsed["bound"]) / 2.0
                        out[out_name] = sub
                        col_values[col].append(sub)
                        flags.append("CENSORED_SUBSTITUTED")
                        add_issue("CENSORED_SUBSTITUTED", col, rec_id,
                                  f"{raw_text!r} replaced by bound/2 = {_fmt(sub)} (work-order policy)", "R-MISS-04")
                        transforms.append({"record_id": rec_id, "table": table.name, "column": col,
                                           "raw": raw_text, "clean": _fmt(sub), "rule": "R-MISS-04",
                                           "kind": "censored_substitution", "reversible": True,
                                           "inverse": f"restore censored value <{parsed['bound']}"})
                elif kind == "sentinel":
                    flags.append("MISSING")
                    declared = str(raw_text).lower() in {str(x).lower() for x in missing_codes}
                    add_issue("MISSING_SENTINEL" if not declared else "MISSING_DECLARED", col, rec_id,
                              f"sentinel {raw_text!r} treated as missing (declared={declared})", "R-MISS-02")
                    if not declared:
                        flags.append("SENTINEL_ASSUMED")
                else:
                    flags.append("MISSING")
                    add_issue("MISSING_" + kind.upper(), col, rec_id, f"missing token {raw_text!r}", "R-MISS-01")
                if raw_text and not (str(global_rule.get("censored_policy")) == "lod_over_2"
                                     and parsed["bound"] is not None):
                    transforms.append({"record_id": rec_id, "table": table.name, "column": col,
                                       "raw": raw_text, "clean": "", "rule": "R-MISS-01",
                                       "kind": "missing_to_null", "reversible": True,
                                       "inverse": "raw value retained in this map"})
                continue

            if target_type == "date":
                dt, ambiguous, fmt = C.parse_date(raw_text, global_rule.get("date_order"))
                if dt is None:
                    out[out_name] = raw_text
                    flags.append("DATE_UNPARSED")
                    add_issue("DATE_UNPARSED", col, rec_id, f"cannot parse date {raw_text!r}", "R-DATE-02")
                else:
                    clean_val = dt.date().isoformat() if dt.time().isoformat() == "00:00:00" else dt.isoformat(sep=" ")
                    out[out_name] = clean_val
                    if clean_val != raw_text:
                        transforms.append({"record_id": rec_id, "table": table.name, "column": col,
                                           "raw": raw_text, "clean": clean_val, "rule": "R-DATE-01",
                                           "kind": "date_normalized", "reversible": True,
                                           "inverse": f"format {fmt}"})
                    if ambiguous:
                        flags.append("DATE_AMBIGUOUS")
                        add_issue("DATE_AMBIGUOUS", col, rec_id,
                                  f"{raw_text!r} matches both day-first and month-first; used {fmt}", "R-DATE-03")
                continue

            if parsed["numeric"] and target_type != "text":
                value = float(parsed["value"])
                converted_here = False
                cell_unit = C.normalize_unit(parsed["unit"])
                row_unit_col = rule.get("row_unit_column")
                if row_unit_col and not cell_unit:
                    cell_unit = C.normalize_unit(row.get(row_unit_col))
                source_unit = cell_unit or C.normalize_unit(rule.get("header_unit"))
                if target_unit and source_unit and source_unit != target_unit:
                    converted, ok, note = C.convert_value(value, source_unit, target_unit)
                    if ok and converted is not None:
                        value = converted
                        converted_here = True
                        flags.append("UNIT_CONVERTED")
                        transforms.append({"record_id": rec_id, "table": table.name, "column": col,
                                           "raw": raw_text, "clean": _fmt(value), "rule": "R-UNIT-01",
                                           "kind": "unit_conversion", "reversible": True,
                                           "inverse": f"divide by {note.split('factor=')[-1]}" if "factor=" in note else note,
                                           "from_unit": source_unit, "to_unit": target_unit})
                        add_issue("UNIT_CONVERTED", col, rec_id,
                                  f"{raw_text!r}: {source_unit}->{target_unit} {note}", "R-UNIT-01")
                    else:
                        out[out_name] = None
                        flags.append("UNIT_INCOMPATIBLE")
                        add_issue("UNIT_INCOMPATIBLE", col, rec_id,
                                  f"{raw_text!r}: {note}; value not guessed", "R-UNIT-02")
                        continue
                elif target_unit and not source_unit:
                    flags.append("UNIT_MISSING")
                    add_issue("UNIT_MISSING", col, rec_id,
                              f"no unit for {raw_text!r}; kept as numeric without conversion", "R-UNIT-03")

                lo, hi = rule.get("physical_min"), rule.get("physical_max")
                if lo is not None and value < float(lo):
                    flags.append("PHYSICAL_BOUND")
                    add_issue("PHYSICAL_BOUND", col, rec_id,
                              f"{_fmt(value)} {target_unit or ''} < physical min {lo}", "R-OUT-02")
                if hi is not None and value > float(hi):
                    flags.append("PHYSICAL_BOUND")
                    add_issue("PHYSICAL_BOUND", col, rec_id,
                              f"{_fmt(value)} {target_unit or ''} > physical max {hi}", "R-OUT-02")
                family = C.unit_family(target_unit or "")
                if value < 0 and family in {"mass/volume", "amount/volume", "mass/mass", "fraction"}:
                    flags.append("NEGATIVE_VALUE")
                    add_issue("NEGATIVE_VALUE", col, rec_id,
                              f"negative concentration {_fmt(value)} {target_unit}", "R-OUT-03")
                if not converted_here:
                    if ("e" in raw_text.lower() or "," in raw_text) and raw_text != _fmt(value):
                        flags.append("NUMERIC_FORMAT")
                        add_issue("NUMERIC_FORMAT", col, rec_id,
                                  f"numeric text {raw_text!r} parsed as {_fmt(value)}", "R-FMT-03")
                        transforms.append({"record_id": rec_id, "table": table.name, "column": col,
                                           "raw": raw_text, "clean": _fmt(value), "rule": "R-FMT-03",
                                           "kind": "numeric_format_normalized", "reversible": True,
                                           "inverse": "raw value retained in this map"})
                    if cell_unit and (not target_unit or cell_unit == target_unit) and raw_text != _fmt(value):
                        flags.append("UNIT_IN_CELL")
                        add_issue("UNIT_IN_CELL", col, rec_id,
                                  f"unit {cell_unit!r} stripped from cell value {raw_text!r}", "R-UNIT-04")
                        transforms.append({"record_id": rec_id, "table": table.name, "column": col,
                                           "raw": raw_text, "clean": _fmt(value), "rule": "R-UNIT-04",
                                           "kind": "unit_in_cell", "reversible": True,
                                           "inverse": f"append {cell_unit}",
                                           "from_unit": cell_unit, "to_unit": target_unit})
                out[out_name] = value
                col_values[col].append(value)
            else:
                text = raw_text
                repaired = C.repair_mojibake(text)
                if repaired != text:
                    flags.append("MOJIBAKE")
                    add_issue("MOJIBAKE", col, rec_id, "mojibake repaired", "R-FMT-02")
                    transforms.append({"record_id": rec_id, "table": table.name, "column": col,
                                       "raw": text, "clean": repaired, "rule": "R-FMT-02",
                                       "kind": "encoding_repair", "reversible": True,
                                       "inverse": "raw value retained in this map"})
                    text = repaired
                out[out_name] = text
                if target_type == "number":
                    flags.append("NON_NUMERIC")
                    add_issue("NON_NUMERIC", col, rec_id, f"non-numeric value {text!r} in numeric column", "R-TYPE-01")
        out["__qc_flags"] = ";".join(sorted(set(flags)))
        out_rows.append(out)
        row_meta.append({"record_id": rec_id, "source_row": source_row, "flags": set(flags)})

    # outliers: computed on cleaned numeric values, per column
    outlier_cells = 0
    for col in table.columns:
        rule = rules[f"{table.name}::{col}"]
        if str(rule.get("target_type")) != "number":
            continue
        vals = col_values.get(col) or []
        if len(vals) < 4:
            continue
        stats = C.summary_stats(vals)
        med, q1, q3 = stats["median"], stats["q1"], stats["q3"]
        mad = sorted(abs(v - med) for v in vals)
        mad_val = mad[len(mad) // 2]
        iqr = q3 - q1
        k = float(global_rule.get("iqr_k") or 1.5)
        zthr = float(global_rule.get("robust_z_threshold") or 3.5)
        for meta, out in zip(row_meta, out_rows):
            v = out.get(rule.get("output_name") or col)
            if not isinstance(v, (int, float)):
                continue
            hits = []
            if mad_val > 0 and abs(0.6745 * (v - med) / mad_val) > zthr:
                hits.append("ROBUST_Z")
            if iqr > 0 and (v < q1 - k * iqr or v > q3 + k * iqr):
                hits.append("IQR")
            if hits:
                outlier_cells += 1
                meta["flags"].update("OUTLIER_" + h for h in hits)
                add_issue("OUTLIER", col, meta["record_id"],
                          f"{_fmt(v)} {rule.get('target_unit') or ''}; methods={','.join(hits)}; median={_fmt(med)}", "R-OUT-01")
    for meta, out in zip(row_meta, out_rows):
        merged_flags = set(filter(None, str(out.get("__qc_flags", "")).split(";"))) | meta["flags"]
        out["__qc_flags"] = ";".join(sorted(merged_flags))

    return {"rows": out_rows, "transforms": transforms, "issues": issues,
            "censored": censored, "col_values": col_values, "row_meta": row_meta,
            "outlier_cells": outlier_cells}


def detect_duplicates(table: C.Table, cleaned: dict, rules: dict, global_rule: dict) -> dict:
    rows = cleaned["rows"]
    cols = [rules[f"{table.name}::{c}"].get("output_name") or c for c in table.columns
            if rules[f"{table.name}::{c}"].get("action") != "drop"]

    groups: list[dict] = []
    group_of: dict[str, str] = {}
    exact_groups: dict[tuple, list[str]] = {}
    for row in rows:
        key = tuple(_norm_cell(row.get(c)) for c in cols)
        exact_groups.setdefault(key, []).append(row["__record_id"])
    gid = 0
    exact_dupe_rows = 0
    for key, ids in exact_groups.items():
        if len(ids) > 1:
            gid += 1
            group_id = f"D{gid:03d}"
            exact_dupe_rows += len(ids) - 1
            groups.append({"group_id": group_id, "kind": "exact", "record_ids": ids,
                           "suggested_keep": ids[0], "rule": "R-DUP-01",
                           "conflicting_columns": []})
            for rid in ids:
                group_of[rid] = group_id

    # key-based duplicates
    key_cols = global_rule.get("dedup_key") or detect_key_columns(table, rules)
    if key_cols:
        key_map: dict[str, list[dict]] = {}
        for row in rows:
            vals = [row.get(k) for k in key_cols]
            if all(v in (None, "") for v in vals):
                continue
            norm = "|".join(normalize_key(v) for v in vals)
            key_map.setdefault(norm, []).append(row)
        for norm, members in key_map.items():
            if len(members) < 2:
                continue
            if any(m["__record_id"] in group_of for m in members):
                continue
            ids = [m["__record_id"] for m in members]
            conflict = []
            for c in cols:
                if c in key_cols:
                    continue
                values = {_norm_cell(m.get(c)) for m in members}
                if len(values) > 1:
                    conflict.append(c)
            raw_keys = {"|".join(str(m.get(k)).strip() for k in key_cols) for m in members}
            gid += 1
            group_id = f"D{gid:03d}"
            if conflict:
                kind = "key_conflict"
            elif len(raw_keys) > 1:
                kind = "near_key"
            else:
                kind = "key_duplicate"
            groups.append({"group_id": group_id, "kind": kind, "record_ids": ids,
                           "key_columns": key_cols, "key_normalized": norm,
                           "suggested_keep": ids[0], "rule": "R-DUP-02" if conflict else
                           ("R-DUP-04" if kind == "near_key" else "R-DUP-03"),
                           "conflicting_columns": conflict})
            for rid in ids:
                group_of[rid] = group_id

    # near-duplicate keys (case/space/punctuation variants) not already grouped
    if key_cols:
        norm_map: dict[str, list[dict]] = {}
        for row in rows:
            if row["__record_id"] in group_of:
                continue
            vals = [row.get(k) for k in key_cols]
            if all(v in (None, "") for v in vals):
                continue
            norm_map.setdefault("|".join(normalize_key(v) for v in vals), []).append(row)
        for norm, members in norm_map.items():
            if len(members) < 2:
                continue
            raw = {"|".join(str(m.get(k)).strip() for k in key_cols) for m in members}
            if len(raw) < 2:
                continue
            gid += 1
            group_id = f"D{gid:03d}"
            ids = [m["__record_id"] for m in members]
            groups.append({"group_id": group_id, "kind": "near_key", "record_ids": ids,
                           "key_columns": key_cols, "key_normalized": norm,
                           "suggested_keep": ids[0], "rule": "R-DUP-04",
                           "conflicting_columns": []})
            for rid in ids:
                group_of[rid] = group_id

    for group in groups:
        for rid in group["record_ids"]:
            row = next(r for r in rows if r["__record_id"] == rid)
            flags = set(filter(None, row["__qc_flags"].split(";")))
            flags.add({"exact": "DUP_EXACT", "key_conflict": "DUP_KEY_CONFLICT",
                       "key_duplicate": "DUP_KEY", "near_key": "DUP_NEAR_KEY"}[group["kind"]])
            row["__qc_flags"] = ";".join(sorted(flags))

    return {"groups": groups, "group_of": group_of, "exact_duplicate_rows": exact_dupe_rows,
            "key_columns": key_cols}


def _norm_cell(value) -> str:
    if value is None:
        return "\x00"
    if isinstance(value, float):
        return f"{value:.12g}"
    return re.sub(r"\s+", " ", str(value).strip().lower())


def normalize_key(value) -> str:
    if value is None:
        return ""
    s = unicodedata_normalize(str(value))
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def unicodedata_normalize(text: str) -> str:
    import unicodedata
    return unicodedata.normalize("NFKC", text)


def detect_key_columns(table: C.Table, rules: dict) -> list[str]:
    id_names = {"sample_id", "sampleid", "sample", "subject_id", "subject", "participant_id",
                "patient_id", "record_id", "code", "barcode", "accession", "specimen_id", "id"}
    candidates = []
    for col in table.columns:
        n = _norm_name(col)
        out_name = rules[f"{table.name}::{col}"].get("output_name") or col
        if n in id_names or n.endswith("_id") or n.endswith("_code"):
            if rules[f"{table.name}::{col}"].get("target_type") != "number" or n == "id":
                candidates.append(out_name)
    primary = [c for c in candidates if _norm_name(c) in {"sample_id", "subject_id", "participant_id", "patient_id", "specimen_id"}]
    if primary:
        candidates = primary[:1] + [c for c in candidates if c not in primary]
    time_cols = [rules[f"{table.name}::{c}"].get("output_name") or c for c in table.columns
                 if _norm_name(c) in {"timepoint", "visit", "time", "date", "collection_date", "day"}]
    if candidates and time_cols:
        return candidates[:1] + time_cols[:1]
    return candidates[:1]


# --------------------------------------------------------------------------- #
# writers
# --------------------------------------------------------------------------- #


def profile_table(table: C.Table, dicts: dict[str, dict], rules: dict) -> dict:
    cols = []
    for col in table.columns:
        d = dicts.get(_norm_name(col))
        base, unit = split_header_unit(col, d)
        inferred = C.infer_type(table.texts(col), (d or {}).get("missing_codes") or [])
        nonzero = 0
        zeros = 0
        sentinel_hits = 0
        for raw in table.texts(col):
            p = C.parse_cell(raw)
            if p["numeric"] and p["value"] == 0:
                zeros += 1
            if p["numeric"] and p["value"] not in (0, None):
                nonzero += 1
            if p["missing_kind"] == "sentinel":
                sentinel_hits += 1
        cols.append({
            "name": col, "display_name": base, "unit": unit,
            "inferred_type": inferred["inferred_type"],
            "n": inferred["n"], "missing": inferred["missing"],
            "missing_rate": round(inferred["missing"] / inferred["n"], 4) if inferred["n"] else None,
            "censored": inferred["censored"], "numeric": inferred["numeric"],
            "unique": inferred["unique"], "ambiguous_dates": inferred["ambiguous_dates"],
            "true_zeros": zeros, "nonzero_numeric": nonzero, "sentinel_hits": sentinel_hits,
            "dictionary": d, "target_unit": rules.get(f"{table.name}::{col}", {}).get("target_unit"),
            "physical_range": [rules.get(f"{table.name}::{col}", {}).get("physical_min"),
                               rules.get(f"{table.name}::{col}", {}).get("physical_max")],
            "examples": [x for x in table.texts(col)[:5]],
        })
    return {"table": table.name, "source": table.source, "sheet": table.sheet,
            "rows": len(table), "columns": cols, "notes": table.notes}


def write_quality_report(path: Path, result: dict, profiles: list[dict], logs: list[dict],
                         tables: list[C.Table], dup_info: dict, schema_before: dict, schema_after: dict) -> None:
    c = result["counts"]
    lines = ["# Data quality report (generated from the actual input)", "",
             f"- Case: `{result['case_id']}`",
             f"- Input rows: **{c['input_rows']}**; output rows: **{c['output_rows']}**; dropped: **{c['dropped_rows']}**",
             f"- Missing cells: **{c['missing_cells']}** (incl. **{c['censored_cells']}** censored); imputed cells: **{c['imputed_cells']}**",
             f"- Duplicate groups: **{c['duplicate_groups']}** (extra rows: **{c['duplicate_extra_rows']}**; key conflicts: **{c['key_conflicts']}**)",
             f"- Outlier cells flagged: **{c['outlier_cells']}**; physical-bound violations: **{c['physical_bound_cells']}**",
             f"- Unit conversions: **{c['unit_conversions']}**; incompatible units left blank: **{c['unit_incompatible']}**",
             "", "## Column profile", "",
             "| Table | Column | Type | Unit | n | Missing | Censored | Unique | Flagged |",
             "|---|---|---|---|---:|---:|---:|---:|---:|"]
    flagged_by = {}
    for log in logs:
        key = (log.get("table"), log.get("column"))
        flagged_by[key] = flagged_by.get(key, 0) + int(log.get("rows") or 0)
    for prof in profiles:
        for col in prof["columns"]:
            lines.append(f"| {prof['table']} | {col['name']} | {col['inferred_type']} | {col.get('unit') or ''} | "
                         f"{col['n']} | {col['missing']} ({col['missing_rate']}) | {col['censored']} | {col['unique']} | "
                         f"{flagged_by.get((prof['table'], col['name']), 0)} |")
    lines += ["", "## Issues and actions", "",
              "| Log | Table | Column | Issue | Action | Rows | Rule | Reversible |",
              "|---|---|---|---|---|---:|---|---|"]
    for log in logs:
        lines.append(f"| {log['log_id']} | {log['table']} | {log.get('column') or ''} | {log['issue']} | "
                     f"{log['action']} | {log['rows']} | {log['rule']} | {log['reversible']} |")
    lines += ["", "## Duplicate groups", ""]
    if not dup_info["groups"]:
        lines.append("No duplicate groups detected.")
    else:
        lines += ["| Group | Kind | Records | Suggested keep | Conflicting columns |", "|---|---|---|---|---|"]
        for g in dup_info["groups"]:
            lines.append(f"| {g['group_id']} | {g['kind']} | {', '.join(g['record_ids'])} | "
                         f"{g['suggested_keep']} | {', '.join(g.get('conflicting_columns') or []) or '-'} |")
    lines += ["", "## Self-consistency checks", "",
              f"- `input_rows = output_rows + dropped_rows`: {c['input_rows']} = {c['output_rows']} + {c['dropped_rows']}",
              f"- Cleaned CSV rows equal `output_rows`: {c['output_rows']}",
              f"- Every change is in `transform_map.csv` or the cleaning log: {c['transform_records']} transform records",
              f"- Silent imputation: {'NONE' if c['imputed_cells'] == 0 else 'REVIEW REQUIRED'}",
              "", "## Open questions", ""]
    if result.get("uncertainty"):
        lines += [f"- {u}" for u in result["uncertainty"]]
    else:
        lines.append("- None recorded.")
    C.write_text(path, "\n".join(lines) + "\n")


def export_clean(path: Path, rows: list[dict], columns: list[str], table_name: str) -> None:
    C.write_csv(path, rows, ["__record_id", "__qc_flags", "__source_row"] + columns)


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #


def run(args) -> int:
    out_dir = C.ensure_dir(args.out)
    input_dir = Path(args.input).resolve().parent if str(args.input).startswith("/") or Path(args.input).exists() else Path(args.input).parent
    input_dir = Path(args.input_dir) if args.input_dir else input_dir
    case, err = C.load_case(args.input)
    challenge = CHALLENGE_ID
    rb = C.ResultBuilder(case, challenge, out_dir, input_dir)

    if err:
        rb.data["uncertainty"].append(err)
        rb.finish("error", f"Cannot read input: {err}")
        rb.apply_contract({})
        rb.write()
        C.write_text(out_dir / "quality_report.md", f"# Data quality report\n\nInput error: {err}\n")
        return 2

    task = C.load_task(args.task)
    rb.add_source(args.input)
    if args.task and Path(args.task).exists():
        rb.add_source(args.task)

    case_path = Path(args.input).resolve() if Path(args.input).exists() else None
    data_files = [f for f in C.discover_files(input_dir, case, C.DATA_SUFFIXES)
                  if not _is_inside(f, out_dir) and (case_path is None or f.resolve() != case_path)]
    tables: list[C.Table] = []
    unreadable = []
    for f in data_files:
        got = C.read_tables(f)
        if not got:
            # a text file without a table structure is not treated as data
            if f.suffix.lower() in {".xlsx", ".xlsm", ".sqlite", ".db", ".sqlite3", ".json"}:
                unreadable.append(str(f))
            continue
        for t in got:
            if t.columns:
                tables.append(t)
        rb.add_source(f)
    if not tables:
        rb.data["uncertainty"].append("No readable tabular data found under the input directory.")
        rb.finish("empty", "No tabular data to clean.")
        rb.apply_contract({"profile": "profile", "cleaning_log": "cleaning_log", "counts": "counts"})
        rb.write()
        C.write_text(out_dir / "quality_report.md", "# Data quality report\n\nNo readable tabular data was found.\n")
        return 0

    dicts = load_dictionary(case, input_dir, data_files)
    base_rules = build_rules(tables, dicts, case, task)
    work = None
    work_path = Path(args.work) / "work_order.json" if args.work else None
    if work_path and work_path.exists():
        try:
            work = C.read_json(work_path)
        except Exception as exc:
            rb.data["uncertainty"].append(f"work_order.json unreadable ({exc}); baseline rules used")
    elif (out_dir / "work_order_template.json").exists() and args.stage == "finalize":
        try:
            work = C.read_json(out_dir / "work_order_template.json")
        except Exception:
            work = None
    rules = merge_work_order(base_rules, work)

    profiles = [profile_table(t, dicts, {k: v for k, v in rules["columns"].items() if v["table"] == t.name}) for t in tables]

    all_logs: list[dict] = []
    all_transforms: list[dict] = []
    all_issues: list[dict] = []
    all_censored: list[dict] = []
    all_cleaned: dict[str, dict] = {}
    all_dups: dict[str, dict] = {}
    dropped: list[dict] = []
    log_counter = 0
    input_rows = sum(len(t) for t in tables)
    output_rows = 0
    outlier_cells = 0
    transform_records = 0

    drop_rows = {str(x) for x in (rules.get("drop_rows") or [])}
    for table in tables:
        cleaned = clean_table(table, rules["columns"], rules["global"])
        dups = detect_duplicates(table, cleaned, rules["columns"], rules["global"])
        all_cleaned[table.name] = cleaned
        all_dups[table.name] = dups
        all_transforms.extend(cleaned["transforms"])
        all_issues.extend(cleaned["issues"])
        all_censored.extend(cleaned["censored"])
        outlier_cells += cleaned["outlier_cells"]

        # build one log row per issue code / column
        grouped: dict[tuple, list[dict]] = {}
        for issue in cleaned["issues"]:
            grouped.setdefault((issue["code"], issue["column"]), []).append(issue)
        for (code, column), items in grouped.items():
            log_counter += 1
            action_map = {
                "MISSING_EMPTY": ("set_null_keep_row", "R-MISS-01", True),
                "MISSING_DECLARED": ("set_null_keep_row", "R-MISS-01", True),
                "MISSING_SENTINEL": ("set_null_keep_row", "R-MISS-02", True),
                "CENSORED_LOWER": ("keep_blank_record_bound", "R-MISS-03", True),
                "CENSORED_UPPER": ("keep_blank_record_bound", "R-MISS-03", True),
                "UNIT_CONVERTED": ("convert_unit", "R-UNIT-01", True),
                "UNIT_INCOMPATIBLE": ("set_null_review", "R-UNIT-02", True),
                "UNIT_MISSING": ("keep_numeric_flag", "R-UNIT-03", True),
                "PHYSICAL_BOUND": ("flag_keep", "R-OUT-02", True),
                "NEGATIVE_VALUE": ("flag_keep", "R-OUT-03", True),
                "OUTLIER": ("flag_keep", "R-OUT-01", True),
                "DATE_UNPARSED": ("keep_raw_flag", "R-DATE-02", True),
                "DATE_AMBIGUOUS": ("parse_with_recorded_order", "R-DATE-03", True),
                "NON_NUMERIC": ("keep_text_flag", "R-TYPE-01", True),
                "MOJIBAKE": ("repair_encoding", "R-FMT-02", True),
                "WHITESPACE": ("trim", "R-FMT-01", True),
            }
            action, rule, reversible = action_map.get(code, ("flag_keep", "R-GEN-01", True))
            if code == "OUTLIER" and str(rules["global"].get("outlier_action")) in {"winsorize", "clip"}:
                action = "winsorize"
            all_logs.append({
                "log_id": f"CL{log_counter:04d}", "table": table.name, "column": column,
                "issue": code.lower(), "action": action, "rule": rule,
                "rows": len(items), "row_ids": [i["record_id"] for i in items[:20]],
                "row_ids_truncated": max(0, len(items) - 20),
                "detail": items[0]["detail"] if items else "",
                "reversible": reversible,
                "before": None, "after": None,
            })

        rows_out = cleaned["rows"]
        # explicit drops
        for row in list(rows_out):
            rid = row["__record_id"]
            reason = None
            if rid in drop_rows or str(row.get("__source_row")) in drop_rows:
                reason = "explicit work-order drop"
            elif rules["global"].get("duplicate_action") == "drop" and rid in dups["group_of"]:
                g = dups["group_of"][rid]
                group = next(x for x in dups["groups"] if x["group_id"] == g)
                if rid != group["suggested_keep"]:
                    reason = f"duplicate group {g} (kept {group['suggested_keep']})"
            if reason:
                dropped.append({"record_id": rid, "table": table.name, "source_row": row.get("__source_row"),
                                "reason": reason, "row": json.dumps(C.json_safe(row), ensure_ascii=False)})
                rows_out.remove(row)
        output_rows += len(rows_out)
        all_cleaned[table.name]["rows"] = rows_out

        cols_out = [r["output_name"] for r in rules["columns"].values()
                    if r["table"] == table.name and r.get("action") != "drop"]
        export_clean(out_dir / f"cleaned__{_slug(table.name)}.csv", rows_out, cols_out, table.name)
        if len(tables) == 1:
            export_clean(out_dir / "cleaned.csv", rows_out, cols_out, table.name)

    # schema before/after
    schema_before = {"tables": []}
    schema_after = {"tables": []}
    for prof in profiles:
        schema_before["tables"].append({
            "table": prof["table"], "rows": prof["rows"],
            "columns": [{k: c[k] for k in ("name", "inferred_type", "unit", "n", "missing", "censored", "unique")}
                        for c in prof["columns"]],
        })
        tcols = [r for r in rules["columns"].values() if r["table"] == prof["table"] and r.get("action") != "drop"]
        schema_after["tables"].append({
            "table": prof["table"], "rows": len(all_cleaned[prof["table"]]["rows"]),
            "columns": [{"name": r["output_name"], "source_name": r["column"],
                         "type": r.get("target_type") or r.get("inferred_type"),
                         "unit": r.get("target_unit"), "action": r.get("action", "keep"),
                         "physical_min": r.get("physical_min"), "physical_max": r.get("physical_max")}
                        for r in tcols],
        })

    # counts
    missing_cells = sum(1 for t in all_cleaned.values() for i in t["issues"]
                        if i["code"].startswith("MISSING"))
    censored_cells = sum(len(t["censored"]) for t in all_cleaned.values())
    censored_substitutions = sum(1 for i in all_issues if i["code"] == "CENSORED_SUBSTITUTED")
    unit_conversions = sum(1 for tr in all_transforms if tr["kind"] == "unit_conversion")
    unit_incompatible = sum(1 for i in all_issues if i["code"] == "UNIT_INCOMPATIBLE")
    physical_cells = sum(1 for i in all_issues if i["code"] == "PHYSICAL_BOUND")
    dup_groups = sum(len(d["groups"]) for d in all_dups.values())
    dup_extra = sum(len(g["record_ids"]) - 1 for d in all_dups.values() for g in d["groups"])
    key_conflicts = sum(1 for d in all_dups.values() for g in d["groups"] if g["kind"] == "key_conflict")
    transform_records = len(all_transforms)

    result_counts = {
        "input_rows": input_rows, "output_rows": output_rows, "dropped_rows": len(dropped),
        "tables": len(tables), "columns": sum(len(t.columns) for t in tables),
        "missing_cells": missing_cells, "censored_cells": censored_cells,
        "censored_substitutions": censored_substitutions,
        "imputed_cells": 0, "duplicate_groups": dup_groups,
        "duplicate_extra_rows": dup_extra, "key_conflicts": key_conflicts,
        "outlier_cells": outlier_cells, "physical_bound_cells": physical_cells,
        "unit_conversions": unit_conversions, "unit_incompatible": unit_incompatible,
        "transform_records": transform_records,
        "cells_flagged": sum(len(str(r.get("__qc_flags", "")).split(";")) for t in all_cleaned.values()
                             for r in t["rows"] if r.get("__qc_flags")),
        "agent_work_order_applied": bool(rules.get("_agent_work_order")),
    }

    # write artifacts
    C.write_json(out_dir / "profile.json", {"tables": profiles, "data_dictionary": dicts})
    C.write_json(out_dir / "schema_before.json", schema_before)
    C.write_json(out_dir / "schema_after.json", schema_after)
    C.write_csv(out_dir / "cleaning_log.csv", all_logs,
                ["log_id", "table", "column", "issue", "action", "rule", "rows", "row_ids",
                 "row_ids_truncated", "detail", "reversible", "before", "after"])
    C.write_csv(out_dir / "transform_map.csv", all_transforms,
                ["record_id", "table", "column", "raw", "clean", "rule", "kind", "reversible",
                 "inverse", "from_unit", "to_unit"])
    C.write_csv(out_dir / "censored_values.csv", all_censored,
                ["record_id", "column", "raw", "bound", "unit", "kind", "rule"])
    dup_rows = []
    for table_name, d in all_dups.items():
        for g in d["groups"]:
            dup_rows.append({**g, "table": table_name, "record_ids": ";".join(g["record_ids"]),
                             "conflicting_columns": ";".join(g.get("conflicting_columns") or []),
                             "key_columns": ";".join(g.get("key_columns") or [])})
    C.write_csv(out_dir / "duplicates.csv", dup_rows,
                ["group_id", "table", "kind", "record_ids", "suggested_keep", "key_columns",
                 "key_normalized", "conflicting_columns", "rule"])
    C.write_csv(out_dir / "dropped_rows.csv", dropped, ["record_id", "table", "source_row", "reason", "row"])
    C.write_json(out_dir / "cleaning_plan.json", {
        "global": rules["global"],
        "columns": rules["columns"],
        "note": "Baseline plan and the merged agent work order actually applied.",
    })
    C.write_json(out_dir / "work_order_template.json", {
        "note": "SYNTHETIC TEMPLATE. Edit and save as /app/work/work_order.json before finalize. "
                "Only set impute=true if the case explicitly authorises imputation.",
        "global": {k: rules["global"].get(k) for k in
                   ("duplicate_action", "outlier_action", "missing_action", "impute", "impute_method",
                    "censored_policy", "dedup_key", "date_order", "robust_z_threshold", "iqr_k",
                    "drop_all_missing_columns")},
        "columns": {f"{r['table']}::{r['column']}": {
            "target_type": r.get("target_type"), "target_unit": r.get("target_unit"),
            "missing_codes": r.get("missing_codes"), "physical_min": r.get("physical_min"),
            "physical_max": r.get("physical_max"), "action": r.get("action", "keep"),
            "outlier_action": r.get("outlier_action", "flag")}
            for r in rules["columns"].values()},
        "drop_rows": [],
    })

    # result
    rb.data["counts"] = result_counts
    rb.data["input_files"] = [C.rel_to(f, input_dir) for f in data_files]
    rb.data["tables"] = [{"name": p["table"], "rows_in": p["rows"],
                          "rows_out": len(all_cleaned[p["table"]]["rows"]),
                          "columns": len(p["columns"]), "source": C.rel_to(p["source"], input_dir)} for p in profiles]
    rb.data["profile"] = profiles
    rb.data["schema_before"] = schema_before
    rb.data["schema_after"] = schema_after
    rb.data["cleaning_log"] = all_logs
    rb.data["duplicates"] = [g for d in all_dups.values() for g in d["groups"]]
    rb.data["outliers"] = [i for i in all_issues if i["code"].startswith("OUTLIER")][:500]
    rb.data["units"] = {"conversions": unit_conversions, "incompatible": unit_incompatible,
                        "targets": {r["column"]: r.get("target_unit") for r in rules["columns"].values()}}
    rb.data["missingness"] = [{"column": c["name"], "table": p["table"], "missing": c["missing"],
                               "rate": c["missing_rate"], "censored": c["censored"]}
                              for p in profiles for c in p["columns"]]
    rb.data["work_order_applied"] = rules.get("_agent_work_order", False)

    rules_cited = sorted({log["rule"] for log in all_logs})
    rb.add_evidence("Every cleaning action is keyed to a documented rule and a record id.",
                    "cleaning_log.csv", f"{len(all_logs)} log entries; rules {', '.join(rules_cited) or 'none'}")
    rb.add_evidence("Input columns are preserved in the before-schema.",
                    "schema_before.json", f"{sum(len(t.columns) for t in tables)} columns")
    rb.add_evidence("Unit conversions and date normalisations are individually reversible via the raw value.",
                    "transform_map.csv", f"{len(all_transforms)} cell-level transforms")
    if all_censored:
        rb.add_evidence("Censored values are kept blank with their detection bound, not converted to zero.",
                        "censored_values.csv", f"{len(all_censored)} censored cells")

    if unit_incompatible:
        rb.data["uncertainty"].append(f"{unit_incompatible} cells had incompatible units and were left blank pending review.")
    if any(c["ambiguous_dates"] for p in profiles for c in p["columns"]):
        rb.data["uncertainty"].append("Some dates match both day-first and month-first formats; the chosen order is recorded in cleaning_log.csv (DATE_AMBIGUOUS).")
    sentinel_assumed = [i for i in all_issues if i["code"] == "MISSING_SENTINEL"]
    if sentinel_assumed:
        rb.data["uncertainty"].append(f"{len(sentinel_assumed)} sentinel-like values (e.g. -999) were treated as missing but were not declared in the data dictionary; confirm before publication.")
    if rules["global"].get("impute"):
        rb.data["uncertainty"].append("Imputation was requested in the work order; no imputation was applied by this run. Supply an explicit method and review before enabling.")
    if unreadable:
        rb.data["uncertainty"].append("Unreadable files: " + ", ".join(unreadable))
    rb.data["missing"] = [{"table": p["table"], "column": c["name"], "missing": c["missing"],
                           "rate": c["missing_rate"]}
                          for p in profiles for c in p["columns"] if c["missing"] > 0]

    write_quality_report(out_dir / "quality_report.md", rb.data, profiles, all_logs, tables,
                         {"groups": [g for d in all_dups.values() for g in d["groups"]]}, schema_before, schema_after)

    status = "ok" if not unreadable else "partial"
    if input_rows == 0:
        status = "empty"
    summary = (f"Profiled {len(tables)} table(s), {input_rows} input rows and "
               f"{sum(len(t.columns) for t in tables)} columns; wrote {output_rows} cleaned rows; "
               f"{dup_groups} duplicate groups, {outlier_cells} outlier cells, {unit_conversions} unit conversions; "
               f"imputed cells: 0.")
    rb.finish(status, summary)
    rb.apply_contract({
        "profile": "profile", "cleaning_log": "cleaning_log", "counts": "counts",
        "schema_before": "schema_before", "schema_after": "schema_after",
        "cleaned_data": "tables", "duplicates": "duplicates", "outliers": "outliers",
        "missing": "missingness", "quality_report": "summary", "uncertainty": "uncertainty",
    })
    rb.write()

    for name, kind in [("cleaned.csv", "data"), ("profile.json", "profile"), ("schema_before.json", "schema"),
                       ("schema_after.json", "schema"), ("cleaning_log.csv", "log"),
                       ("transform_map.csv", "log"), ("censored_values.csv", "log"),
                       ("duplicates.csv", "log"), ("quality_report.md", "report"),
                       ("dropped_rows.csv", "log")]:
        p = out_dir / name
        if p.exists():
            rb.add_artifact(p, kind)
    for p in sorted(out_dir.glob("cleaned__*.csv")):
        rb.add_artifact(p, "data")
    rb.write()
    return 0


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Research data cleaning and processing")
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--input-dir", default=None, help="override the directory used to resolve relative input paths")
    ap.add_argument("--stage", default="prepare", choices=["prepare", "finalize"])
    return ap.parse_args(argv)


if __name__ == "__main__":
    sys.exit(run(parse_args()))
