#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Clean and standardize literature-extracted tabular data.

Preserves raw values, maps column names, standardizes units with an explicit
formula and factor, marks missing/range/below-detection/unknown-unit cases,
detects duplicate extractions vs. conflicting records without merging unlike
conditions, and exports a row-level cleaning log and human-review list.

Never imputes a missing value. Organization-supplied extraction records are not
the original experimental data; different conditions/sources are not conflated.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reading_common as rc  # noqa: E402

CHALLENGE_ID = "challenge-f4bca185"
VERSION = "1.0.0"

CANONICAL = ["source_id", "row_id", "material", "metric", "condition", "value_raw", "unit_raw",
             "value", "unit", "value_low", "value_high", "value_upper", "uncertainty",
             "page", "paragraph_id", "quote", "notes", "flags", "needs_review"]

SYNONYMS = {
    "source_id": ["source_id", "source", "paper", "paper_id", "doi", "document", "document_id", "study", "study_id"],
    "row_id": ["row_id", "record_id", "extraction_id", "id", "uid"],
    "material": ["material", "adsorbent", "substance", "compound", "sample", "sample_name", "matrix", "material_name"],
    "metric": ["metric", "parameter", "variable", "endpoint", "indicator", "property", "measure", "measurement_type"],
    "condition": ["condition", "treatment", "experiment", "group", "setting", "condition_name", "test_condition"],
    "value": ["value", "result", "measurement", "mean", "data", "value_raw", "reported_value"],
    "unit": ["unit", "units", "uom", "unit_raw", "reported_unit"],
    "page": ["page", "page_number", "p", "pdf_page"],
    "paragraph_id": ["paragraph_id", "paragraph", "para", "para_id", "block_id"],
    "quote": ["quote", "evidence", "sentence", "text", "source_text"],
    "notes": ["notes", "note", "comment", "comments", "remark"],
}
FIELD_LOOKUP = {s: canon for canon, syns in SYNONYMS.items() for s in syns}

MISSING_CODES = {"", "na", "n/a", "nan", "null", "none", "-", "--", "—", "–", "nd", "n.d.", "nr", "n.r.",
                 "not reported", "not_reported", "unreported", "missing", "?", "??"}
LENGTH_UNITS = {"m": 1.0, "cm": 0.01, "mm": 0.001, "um": 1e-6, "nm": 1e-9, "km": 1000.0}
MASS_UNITS = {"kg": 1.0, "g": 1e-3, "mg": 1e-6, "ug": 1e-9, "ng": 1e-12}
TIME_UNITS = {"s": 1.0, "ms": 1e-3, "min": 60.0, "h": 3600.0, "hr": 3600.0, "day": 86400.0, "d": 86400.0}
VOLUME_UNITS = {"L": 1.0, "mL": 1e-3, "uL": 1e-6, "l": 1.0, "ml": 1e-3, "ul": 1e-6}
MASS_CONC_UNITS = {"mg/L": 1.0, "g/L": 1000.0, "ug/mL": 1.0, "ng/mL": 1e-3, "mg/mL": 1000.0,
                   "mg/m3": 1e-3, "ug/L": 1e-3}
MOLAR_UNITS = {"M": 1.0, "mM": 1e-3, "uM": 1e-6, "nM": 1e-9, "mol/L": 1.0,
               "mmol/L": 1e-3, "umol/L": 1e-6}
PRESSURE_UNITS = {"Pa": 1.0, "kPa": 1e3, "MPa": 1e6, "bar": 1e5, "atm": 101325.0}
ENERGY_UNITS = {"J": 1.0, "kJ": 1e3, "cal": 4.184}
FREQ_UNITS = {"Hz": 1.0, "kHz": 1e3, "MHz": 1e6}
SPECIFIC_AREA_UNITS = {"m2/g": 1.0, "m^2/g": 1.0, "m²/g": 1.0}


def norm_col(s):
    return re.sub(r"[^a-z0-9]+", "_", str(s or "").strip().lower()).strip("_")


def norm_text(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def norm_unit(u):
    u = norm_text(u)
    u = u.replace("µ", "u").replace("μ", "u").replace("−", "-").replace("^", "")
    u = re.sub(r"\s*[·.]\s*", "/", u)
    u = re.sub(r"\s+", "", u)
    u = re.sub(r"([A-Za-z]+)l-1\b", r"\1/L", u)
    u = re.sub(r"([A-Za-z]+)/l\b", r"\1/L", u)
    u = re.sub(r"\bper\b", "/", u)
    u = u.replace("liter", "L").replace("litre", "L")
    return u


def unit_info(unit, metric=""):
    """Return canonical unit/factor or an explicit unknown-unit record."""
    raw = norm_text(unit)
    u = norm_unit(unit)
    if not u:
        return None
    molar_context = bool(re.search(r"molar|concentration|mic|ic50|km|dissociation|mol", str(metric or ""), re.I))
    # case-sensitive molar units first (M vs m, mM vs mm)
    if u in MOLAR_UNITS:
        return {"dimension": "molar", "canonical": "mol/L", "factor": MOLAR_UNITS[u],
                "formula": f"{raw} x {MOLAR_UNITS[u]:g} = value in mol/L"}
    low = u.lower()
    if low in ("mol/l", "mmol/l", "umol/l"):
        factor = {"mol/l": 1.0, "mmol/l": 1e-3, "umol/l": 1e-6}[low]
        return {"dimension": "molar", "canonical": "mol/L", "factor": factor,
                "formula": f"{raw} x {factor:g} = value in mol/L"}
    # length symbols are ambiguous with molar; use the metric context
    if u in ("m", "mm", "um", "nm"):
        if molar_context:
            factor = {"m": 1.0, "mm": 1e-3, "um": 1e-6, "nm": 1e-9}[u]
            return {"dimension": "molar", "canonical": "mol/L", "factor": factor,
                    "formula": f"{raw} x {factor:g} = value in mol/L (metric context)"}
    maps = [
        (LENGTH_UNITS, "length", "m"), (MASS_UNITS, "mass", "kg"), (TIME_UNITS, "time", "s"),
        (VOLUME_UNITS, "volume", "L"), (MASS_CONC_UNITS, "mass_conc", "mg/L"),
        (PRESSURE_UNITS, "pressure", "Pa"), (ENERGY_UNITS, "energy", "J"),
        (FREQ_UNITS, "frequency", "Hz"), (SPECIFIC_AREA_UNITS, "specific_area", "m2/g"),
    ]
    for table, dim, canon in maps:
        if u in table:
            factor = table[u]
            return {"dimension": dim, "canonical": canon, "factor": factor,
                    "formula": f"{raw} x {factor:g} = value in {canon}"}
    low_map = {k.lower(): (v, dim, canon) for table, dim, canon in maps for k, v in table.items()}
    if low in low_map:
        factor, dim, canon = low_map[low]
        return {"dimension": dim, "canonical": canon, "factor": factor,
                "formula": f"{raw} x {factor:g} = value in {canon}"}
    if u == "%" or low == "percent":
        return {"dimension": "percent", "canonical": "%", "factor": 1.0, "formula": f"{raw} = %"}
    if low in ("°c", "c", "celsius"):
        return {"dimension": "temperature", "canonical": "°C", "factor": 1.0,
                "formula": "°C = °C"}
    if low in ("k", "kelvin"):
        return {"dimension": "temperature", "canonical": "K", "factor": 1.0, "formula": "K = K"}
    if low in ("mg l-1", "mg/l", "mg/liter"):
        return {"dimension": "mass_conc", "canonical": "mg/L", "factor": 1.0,
                "formula": "mg/L = mg/L"}
    return {"unknown": True, "raw": raw, "normalized": u}


def parse_value(raw):
    """Parse a reported value into a structured form. No imputation."""
    s = norm_text(raw)
    if s.lower() in MISSING_CODES:
        return {"kind": "missing", "raw": s, "value": None}
    s = s.replace("−", "-").replace("–", "-").replace("—", "-")
    # parenthetical uncertainty: 12.3 (1.2)
    unc = None
    m = re.match(r"^([-+]?\d+(?:[.,]\d+)?)\s*\(\s*([-+]?\d+(?:[.,]\d+)?)\s*\)$", s)
    if m:
        s = m.group(1); unc = to_float(m.group(2))
    # ± uncertainty
    m = re.match(r"^([-+]?\d+(?:[.,]\d+)?)\s*(?:\u00b1|\+/-)\s*([-+]?\d+(?:[.,]\d+)?)$", s)
    if m:
        s = m.group(1); unc = to_float(m.group(2))
    # below/above detection
    m = re.match(r"^(<|≤|<=|>|≥|>=)\s*([-+]?\d+(?:[.,]\d+)?)$", s)
    if m:
        op = m.group(1); v = to_float(m.group(2))
        return {"kind": "below_detection" if op in ("<", "≤", "<=") else "above_detection",
                "raw": norm_text(raw), "value": None,
                "value_upper" if op in ("<", "≤", "<=") else "value_lower": v}
    # range 10-20 / 10 to 20 (negative signs handled)
    m = re.match(r"^([-+]?\d+(?:[.,]\d+)?)\s*(?:-|~|to)\s*([-+]?\d+(?:[.,]\d+)?)$", s, re.I)
    if m:
        a, b = to_float(m.group(1)), to_float(m.group(2))
        if a is not None and b is not None and a <= b:
            return {"kind": "range", "raw": norm_text(raw), "value": None, "value_low": a, "value_high": b}
    # scientific: 1.2 x 10^3 / 1.2e3
    m = re.match(r"^([-+]?\d+(?:[.,]\d+)?)\s*[x×]\s*10\s*\^?\s*([-+]?\d+)$", s)
    if m:
        base = to_float(m.group(1)); exp = int(m.group(2))
        if base is not None:
            return {"kind": "number", "raw": norm_text(raw), "value": base * (10 ** exp), "uncertainty": unc}
    v = to_float(s)
    if v is None:
        return {"kind": "not_numeric", "raw": norm_text(raw), "value": None}
    return {"kind": "number", "raw": norm_text(raw), "value": v, "uncertainty": unc}


def to_float(s):
    if s is None:
        return None
    s = str(s).strip().replace(" ", "")
    s = s.replace("−", "-").replace("–", "-")
    if s.lower() in MISSING_CODES:
        return None
    # decimal comma: 1,23 (not thousands 1,234 or 1,234.5)
    if "," in s and "." not in s:
        if re.match(r"^[-+]?\d{1,3},\d{1,2}$", s):
            s = s.replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s and "." in s:
        s = s.replace(",", "")
    try:
        v = float(s)
        return v if math.isfinite(v) else None
    except ValueError:
        return None


def split_value_unit(raw, unit_col):
    s = norm_text(raw)
    if unit_col and norm_text(unit_col):
        return s, norm_text(unit_col)
    m = re.match(r"^(.+?)\s+([A-Za-z%°µμ][A-Za-z0-9%°µμ/^.*·\-\s]{0,25})$", s)
    if m and parse_value(m.group(1)).get("kind") in ("number", "below_detection", "above_detection"):
        return m.group(1), norm_text(m.group(2))
    m = re.match(r"^(.+?)(%|mg/L|mg l-1|µg/mL|ug/mL|g/L|mg|kg|min|h|s|mM|µM|nM)$", s, re.I)
    if m:
        return m.group(1), m.group(2)
    return s, norm_text(unit_col)


def detect_tables(case, input_dir):
    root = Path(input_dir)
    items = []
    raw = case.get("tables") or case.get("files") or case.get("data") or case.get("inputs") or []
    if isinstance(raw, (str, dict)):
        raw = [raw]
    for x in raw:
        if isinstance(x, str):
            p = Path(x)
            if not p.is_absolute():
                p = root / x
            if p.exists():
                items.append({"table_id": p.stem, "path": p})
        elif isinstance(x, dict):
            p = x.get("path") or x.get("file")
            if p:
                p = Path(p) if Path(p).is_absolute() else root / p
                if p.exists():
                    items.append({"table_id": str(x.get("table_id") or x.get("id") or p.stem), "path": p})
            elif isinstance(x.get("rows"), list):
                items.append({"table_id": str(x.get("table_id") or x.get("id") or f"table-{len(items) + 1}"),
                              "rows": x["rows"]})
    if items:
        return items
    for p in sorted(root.rglob("*")):
        if p.suffix.lower() in (".csv", ".tsv", ".json"):
            if p.name.lower() in ("case.json", "task.md", "corpus-manifest.json", "material.json",
                                  "primary-material.json", "secondary-material.json"):
                continue
            items.append({"table_id": p.stem, "path": p})
    return items


def load_table(item):
    if "rows" in item:
        rows = item["rows"]
        return [dict(r) for r in rows if isinstance(r, dict)]
    p = Path(item["path"])
    if p.suffix.lower() == ".json":
        obj = rc.load_json(p, [])
        if isinstance(obj, list):
            return [dict(r) for r in obj if isinstance(r, dict)]
        if isinstance(obj, dict):
            for key in ("rows", "records", "data", "table", "items"):
                if isinstance(obj.get(key), list):
                    return [dict(r) for r in obj[key] if isinstance(r, dict)]
        return []
    delim = "\t" if p.suffix.lower() == ".tsv" else ","
    with open(p, "r", encoding="utf-8-sig", newline="") as fh:
        return [dict(r) for r in csv.DictReader(fh, delimiter=delim)]


def map_columns(row, column_map):
    out, unmapped = {}, []
    for k, v in row.items():
        nk = norm_col(k)
        canon = column_map.get(nk) or column_map.get(k) or FIELD_LOOKUP.get(nk)
        if canon:
            out[canon] = v
        else:
            out[f"extra.{k}"] = v
            unmapped.append(k)
    return out, unmapped


def apply_synonyms(value, syn_map):
    v = norm_text(value)
    if not syn_map:
        return v, False
    low = v.lower()
    for canon, aliases in syn_map.items():
        if low == canon.lower() or low in [str(a).lower() for a in aliases]:
            return canon, low != canon.lower()
    return v, False


def clean_row(raw, meta, config, log, issues, row_index):
    row, unmapped = map_columns(raw, config["column_map"])
    for u in unmapped:
        issues.append({"code": "unmapped_column", "severity": "info", "table_id": meta["table_id"],
                       "row_index": row_index, "column": u,
                       "detail": "column preserved as extra.*; no canonical mapping"})
    source_id = norm_text(row.get("source_id")) or meta.get("source_id") or meta["table_id"]
    row_id = norm_text(row.get("row_id")) or f"{meta['table_id']}-R{row_index:04d}"
    material_raw = norm_text(row.get("material"))
    metric_raw = norm_text(row.get("metric"))
    condition = norm_text(row.get("condition"))
    material, mat_changed = apply_synonyms(material_raw, config.get("synonyms", {}).get("material", {}))
    metric, met_changed = apply_synonyms(metric_raw, config.get("synonyms", {}).get("metric", {}))
    value_raw, unit_raw = split_value_unit(row.get("value"), row.get("unit"))
    parsed = parse_value(value_raw)
    info = unit_info(unit_raw, metric_raw) if unit_raw else None
    value = parsed.get("value")
    unit = unit_raw
    factor = None
    formula = None
    conv_status = "unchanged"
    flags = []
    needs_review = False
    if info and not info.get("unknown"):
        canon = info["canonical"]
        if parsed.get("kind") == "number" and value is not None:
            factor = info["factor"]
            value = value * factor
            unit = canon
            formula = info["formula"]
            conv_status = "converted" if factor != 1 else "unchanged"
            if factor != 1:
                log.append({"rule": "U-001", "table_id": meta["table_id"], "row_id": row_id,
                            "field": "value", "before": f"{parsed['raw']} {unit_raw}",
                            "after": f"{value:g} {canon}", "reason": formula,
                            "source": str(meta.get("path") or "")})
        elif parsed.get("kind") in ("range", "below_detection", "above_detection"):
            factor = info["factor"]
            for k in ("value_low", "value_high", "value_upper", "value_lower"):
                if parsed.get(k) is not None:
                    parsed[k] = parsed[k] * factor
            unit = canon
            formula = info["formula"]
            conv_status = "range" if parsed["kind"] == "range" else parsed["kind"]
    elif unit_raw:
        conv_status = "unknown_unit"
        flags.append("unknown_unit")
        needs_review = True
        issues.append({"code": "unknown_unit", "severity": "warning", "table_id": meta["table_id"],
                       "row_id": row_id, "unit": unit_raw,
                       "detail": "no conversion applied; value is not comparable across units"})
    if parsed.get("kind") == "missing":
        flags.append("missing_value")
        needs_review = True
        issues.append({"code": "missing_value", "severity": "info", "table_id": meta["table_id"],
                       "row_id": row_id, "field": "value", "detail": "reported missing; left null, no imputation"})
    elif parsed.get("kind") == "range":
        flags.append("range_value")
        needs_review = True
        issues.append({"code": "range_value", "severity": "info", "table_id": meta["table_id"],
                       "row_id": row_id, "detail": "range retained as low/high; no midpoint imputed"})
    elif parsed.get("kind") in ("below_detection", "above_detection"):
        flags.append(parsed["kind"])
        needs_review = True
        issues.append({"code": parsed["kind"], "severity": "info", "table_id": meta["table_id"],
                       "row_id": row_id, "detail": "censored value retained; no substitution"})
    elif parsed.get("kind") == "not_numeric":
        flags.append("not_numeric")
        needs_review = True
        issues.append({"code": "not_numeric", "severity": "warning", "table_id": meta["table_id"],
                       "row_id": row_id, "raw": parsed.get("raw"),
                       "detail": "value could not be parsed as a number; raw retained"})
    if mat_changed:
        log.append({"rule": "S-001", "table_id": meta["table_id"], "row_id": row_id, "field": "material",
                    "before": material_raw, "after": material, "reason": "synonym map", "source": str(meta.get("path") or "")})
    if met_changed:
        log.append({"rule": "S-002", "table_id": meta["table_id"], "row_id": row_id, "field": "metric",
                    "before": metric_raw, "after": metric, "reason": "synonym map", "source": str(meta.get("path") or "")})
    rec = {
        "source_id": source_id, "row_id": row_id, "table_id": meta["table_id"],
        "material": material or None, "metric": metric or None, "condition": condition or None,
        "value_raw": parsed.get("raw", value_raw), "unit_raw": unit_raw or None,
        "value": value, "unit": unit or None,
        "value_low": parsed.get("value_low"), "value_high": parsed.get("value_high"),
        "value_upper": parsed.get("value_upper"), "value_lower": parsed.get("value_lower"),
        "uncertainty": parsed.get("uncertainty"),
        "page": row.get("page") or meta.get("page"), "paragraph_id": row.get("paragraph_id"),
        "quote": row.get("quote"), "notes": row.get("notes"),
        "flags": sorted(set(flags)), "needs_review": needs_review,
        "conversion_status": conv_status, "conversion_factor": factor, "conversion_formula": formula,
        "duplicate_of": None, "duplicate_status": None,
    }
    for k, v in row.items():
        if k.startswith("extra."):
            rec[k] = v
    return rec


def dedupe(records, issues):
    """Mark exact duplicates and key conflicts without dropping rows."""
    exact, keys = {}, {}
    for r in records:
        base = (r["source_id"], r["material"], r["metric"], r["condition"], r["value_raw"],
                r["unit_raw"], r["page"], r["paragraph_id"])
        if base in exact:
            r["duplicate_of"] = exact[base]["row_id"]
            r["duplicate_status"] = "duplicate_exact"
            r["flags"].append("duplicate_exact")
            issues.append({"code": "duplicate_exact", "severity": "info", "table_id": r["table_id"],
                           "row_id": r["row_id"], "duplicate_of": exact[base]["row_id"],
                           "detail": "same source/material/metric/condition/raw value/locator"})
        else:
            exact[base] = r
        key = (r["source_id"], r["material"], r["metric"], r["condition"])
        if key in keys:
            prev = keys[key]
            if (prev["value"], prev["unit"]) == (r["value"], r["unit"]) and r["value"] is not None:
                if r["duplicate_status"] is None:
                    r["duplicate_status"] = "duplicate_key"
                    r["duplicate_of"] = prev["row_id"]
                    r["flags"].append("duplicate_key")
                    issues.append({"code": "duplicate_key", "severity": "info", "table_id": r["table_id"],
                                   "row_id": r["row_id"], "duplicate_of": prev["row_id"],
                                   "detail": "same source/material/metric/condition and same canonical value"})
            else:
                r["duplicate_status"] = "key_conflict"
                r["needs_review"] = True
                r["flags"].append("key_conflict")
                issues.append({"code": "key_conflict", "severity": "warning", "table_id": r["table_id"],
                               "row_id": r["row_id"], "other_row": prev["row_id"],
                               "detail": "same key but different value/unit; not merged, human adjudication needed"})
        else:
            keys[key] = r
    return records


def outliers(records, config):
    ranges = config.get("valid_ranges") or {}
    for r in records:
        if not isinstance(r.get("value"), (int, float)):
            continue
        key = str(r.get("metric") or "")
        rng = ranges.get(key) or ranges.get(key.lower())
        if rng and len(rng) == 2:
            lo, hi = float(rng[0]), float(rng[1])
            if not (lo <= r["value"] <= hi):
                r["flags"].append("out_of_range")
                r["needs_review"] = True
    # IQR within metric+unit, only >= 4 values
    groups = {}
    for r in records:
        if isinstance(r.get("value"), (int, float)):
            groups.setdefault((r.get("metric"), r.get("unit")), []).append(r)
    for (metric, unit), rows in groups.items():
        if len(rows) < 4:
            continue
        vals = sorted(x["value"] for x in rows)
        q1 = vals[len(vals) // 4]; q3 = vals[(3 * len(vals)) // 4]
        iqr = q3 - q1
        if iqr <= 0:
            continue
        lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        for r in rows:
            if not (lo <= r["value"] <= hi) and "out_of_range" not in r["flags"]:
                r["flags"].append("outlier_iqr")
                r["needs_review"] = True


def write_artifacts(result, out_dir):
    out = Path(out_dir)
    rows = result["records"]
    fields = (["table_id"] + CANONICAL +
              ["conversion_status", "conversion_factor", "conversion_formula", "duplicate_of", "duplicate_status"] +
              sorted({k for r in rows for k in r if k.startswith("extra.")}))
    # flatten flags for CSV
    flat = []
    for r in rows:
        x = {k: (";".join(v) if isinstance(v, list) else v) for k, v in r.items()}
        flat.append(x)
    rc.write_csv(flat, out / "cleaned.csv", fields)
    rc.dump_json({"records": rows, "schema": result["schema"], "rules": result["rules"]}, out / "cleaned.json")
    rc.dump_json(result["schema"], out / "schema.json")
    rc.write_csv(result["cleaning_log"], out / "cleaning-log.csv",
                 ["rule", "table_id", "row_id", "field", "before", "after", "reason", "source"])
    rc.dump_json({"issues": result["issues"], "needs_human": result["needs_human"]}, out / "issues.json")
    rc.write_csv(result["unit_conversions"], out / "unit-conversions.csv",
                 ["table_id", "row_id", "metric", "value_raw", "unit_raw", "value", "unit", "factor", "formula", "status"])
    rc.dump_json(result["duplicates"], out / "duplicates.json")
    rep = ["# Data cleaning report", "", result["summary"], "", "## Schema", "",
           "| field | type | unit | description |", "|---|---|---|---|"]
    for f in result["schema"]["fields"]:
        rep.append(f"| {f['name']} | {f['type']} | {f.get('unit') or '—'} | {f.get('description') or ''} |")
    rep += ["", "## Rules applied", ""]
    for r in result["rules"]:
        rep.append(f"- `{r['id']}` **{r['name']}**: {r['description']}")
    rep += ["", "## Issues and human review", ""]
    for i in result["issues"][:200]:
        rep.append(f"- `{i['code']}` ({i.get('severity')}) {i.get('table_id')}/{i.get('row_id')}: {i.get('detail')}")
    if len(result["issues"]) > 200:
        rep.append(f"- ... {len(result['issues']) - 200} more in `issues.json`")
    rep += ["", "## Duplicates", ""]
    for d in result["duplicates"]:
        rep.append(f"- {d['status']}: {d['row_id']} -> {d.get('duplicate_of') or '—'}")
    rep += ["", "## Limits", ""]
    for u in result.get("uncertainty") or []:
        rep.append(f"- {u}")
    rc.write_text("\n".join(rep) + "\n", out / "report.md")
    return ["cleaned.csv", "cleaned.json", "schema.json", "cleaning-log.csv", "issues.json",
            "unit-conversions.csv", "duplicates.json", "report.md"]


def main(argv=None):
    ap = argparse.ArgumentParser(description="Clean and standardize literature-extracted tabular data.")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--task", default="")
    args = ap.parse_args(argv)
    rc.ensure_utf8_stdout()
    input_dir, out_dir = Path(args.input).resolve(), Path(args.out).resolve()
    explicit = None
    if input_dir.is_file() and input_dir.suffix.lower() == ".json":
        explicit = input_dir; input_dir = input_dir.parent
    out_dir.mkdir(parents=True, exist_ok=True); Path(args.work).mkdir(parents=True, exist_ok=True)
    case, case_path = (rc.load_json(explicit, {}) or {}, explicit) if explicit else rc.find_case(input_dir)
    builder = rc.ResultBuilder(rc.case_id_of(case), CHALLENGE_ID, case.get("output_contract"), out_dir)
    builder.add_change("start", f"data cleaning {VERSION}")
    if case_path:
        builder.add_source(case_path, "ok", "case")

    config = {
        "column_map": {norm_col(k): v for k, v in (case.get("column_map") or case.get("field_map") or {}).items()},
        "synonyms": case.get("synonyms") or {},
        "valid_ranges": case.get("valid_ranges") or case.get("ranges") or {},
        "primary_key": case.get("key_columns") or ["source_id", "material", "metric", "condition"],
    }
    items = detect_tables(case, input_dir)
    all_rows, log, issues, tables = [], [], [], []
    for item in items:
        try:
            raw_rows = load_table(item)
        except Exception as exc:
            issues.append({"code": "table_read_error", "severity": "error", "table_id": item.get("table_id"),
                           "detail": f"{type(exc).__name__}: {exc}"})
            continue
        if not raw_rows:
            issues.append({"code": "empty_table", "severity": "warning", "table_id": item.get("table_id"),
                           "detail": "no data rows"})
            continue
        tables.append({"table_id": item.get("table_id"), "path": str(item.get("path") or "inline"),
                       "rows": len(raw_rows)})
        if item.get("path"):
            builder.add_source(str(item["path"]), "ok", "extraction table")
        for i, raw in enumerate(raw_rows, 1):
            rec = clean_row(raw, item, config, log, issues, i)
            rec["table_id"] = item.get("table_id")
            all_rows.append(rec)
    all_rows = dedupe(all_rows, issues)
    outliers(all_rows, config)
    # duplicate summary
    duplicates = [{"row_id": r["row_id"], "table_id": r["table_id"], "status": r["duplicate_status"],
                   "duplicate_of": r["duplicate_of"], "material": r["material"], "metric": r["metric"],
                   "condition": r["condition"]} for r in all_rows if r["duplicate_status"]]
    needs_human = [r["row_id"] for r in all_rows if r.get("needs_review")]
    unknown_units = [r for r in all_rows if r.get("conversion_status") == "unknown_unit"]
    conflicts = [r for r in all_rows if r["duplicate_status"] == "key_conflict"]
    missing_vals = [r for r in all_rows if r.get("value") is None and "missing_value" in r.get("flags", [])]

    schema = {
        "fields": [
            {"name": "table_id", "type": "string", "unit": None, "description": "input extraction table id"},
            {"name": "source_id", "type": "string", "unit": None, "description": "input document/table id"},
            {"name": "row_id", "type": "string", "unit": None, "description": "stable row identity"},
            {"name": "material", "type": "string", "unit": None, "description": "material/substance (normalized)"},
            {"name": "metric", "type": "string", "unit": None, "description": "reported metric (normalized)"},
            {"name": "condition", "type": "string", "unit": None, "description": "experimental condition; never merged away"},
            {"name": "value_raw", "type": "string", "unit": None, "description": "reported value text, preserved"},
            {"name": "unit_raw", "type": "string", "unit": None, "description": "reported unit text, preserved"},
            {"name": "value", "type": "number", "unit": "canonical", "description": "converted numeric value; null for missing/range/censored"},
            {"name": "unit", "type": "string", "unit": "canonical", "description": "canonical unit"},
            {"name": "value_low", "type": "number", "unit": "canonical", "description": "range low"},
            {"name": "value_high", "type": "number", "unit": "canonical", "description": "range high"},
            {"name": "value_upper", "type": "number", "unit": "canonical", "description": "upper bound for below-detection"},
            {"name": "page", "type": "integer", "unit": None, "description": "source page"},
            {"name": "paragraph_id", "type": "string", "unit": None, "description": "source paragraph"},
            {"name": "quote", "type": "string", "unit": None, "description": "source evidence"},
            {"name": "flags", "type": "array", "unit": None, "description": "missing/range/duplicate/outlier flags"},
            {"name": "needs_review", "type": "boolean", "unit": None, "description": "human adjudication required"},
            {"name": "conversion_status", "type": "string", "unit": None, "description": "unchanged/converted/range/unknown_unit/below_detection/..."},
            {"name": "conversion_factor", "type": "number", "unit": None, "description": "multiplicative factor applied"},
            {"name": "conversion_formula", "type": "string", "unit": None, "description": "human-readable conversion"},
            {"name": "duplicate_status", "type": "string", "unit": None, "description": "duplicate_exact/duplicate_key/key_conflict"},
            {"name": "duplicate_of", "type": "string", "unit": None, "description": "row id of the earlier record"},
        ],
        "null_counts": {f: sum(1 for r in all_rows if r.get(f) is None) for f in
                        ("material", "metric", "value", "unit", "page", "quote")},
        "row_count": len(all_rows),
        "table_count": len(tables),
        "imputed_count": 0,
    }
    rules = [
        {"id": "S-001", "name": "material synonym normalization", "description": "exact synonym map only; no fuzzy merge"},
        {"id": "S-002", "name": "metric synonym normalization", "description": "exact synonym map only; original metric kept in value_raw history"},
        {"id": "U-001", "name": "unit conversion", "description": "canonical factor/formula recorded; original value/unit preserved"},
        {"id": "U-002", "name": "unknown unit", "description": "no conversion; value not comparable; human review"},
        {"id": "M-001", "name": "missing codes", "description": "NA/null/dash/nd -> null; no imputation"},
        {"id": "M-002", "name": "ranges", "description": "range kept as low/high; no midpoint"},
        {"id": "M-003", "name": "censored values", "description": "<x / >x kept as bound; no substitution"},
        {"id": "D-001", "name": "exact duplicate", "description": "same source/material/metric/condition/raw value/locator -> duplicate flag, row kept"},
        {"id": "D-002", "name": "key conflict", "description": "same key, different value/unit -> conflict, not merged"},
        {"id": "O-001", "name": "valid range", "description": "config range -> out_of_range flag; value unchanged"},
        {"id": "O-002", "name": "IQR outlier", "description": ">=4 values per metric+unit, 1.5 IQR -> flag only"},
    ]
    status = "ok"
    if not items or not tables or not all_rows:
        status = "empty" if not items else "partial"
        summary = "No extraction table could be read; no cleaning performed." if not items else \
                  "Tables were found but no data rows were usable; no cleaning performed."
        builder.add_missing("usable extraction table (CSV/TSV/JSON with rows)")
    else:
        if unknown_units or conflicts or any(i["severity"] in ("warning", "error") for i in issues):
            status = "partial"
        summary = (f"Cleaned {len(all_rows)} row(s) from {len(tables)} table(s); "
                   f"{len(log)} conversion/normalization change(s), {len(duplicates)} duplicate flag(s), "
                   f"{len(conflicts)} key conflict(s), {len(unknown_units)} unknown-unit row(s), "
                   f"{len(needs_human)} row(s) need review; imputed_count=0.")
        if unknown_units:
            builder.add_uncertainty(f"{len(unknown_units)} row(s) use an unknown unit and were not converted")
        if conflicts:
            builder.add_uncertainty(f"{len(conflicts)} key conflict(s) retained without merging; scientific adjudication needed")
        if missing_vals:
            builder.add_uncertainty(f"{len(missing_vals)} missing value(s) left null; no imputation")
    builder.add_uncertainty("Organization-supplied extraction records are not the original experimental data")
    builder.add_uncertainty("Different conditions/sources are not conflated; duplicate flags do not delete rows")
    builder.add_uncertainty("Literal unit conversion cannot replace scientific conflict adjudication")

    builder.result.update({
        "status": status, "summary": summary,
        "tables": tables, "table_count": len(tables),
        "records": all_rows, "row_count": len(all_rows),
        "schema": schema, "rules": rules,
        "cleaning_log": log, "change_count": len(log),
        "issues": issues, "needs_human": needs_human,
        "duplicates": duplicates,
        "unit_conversions": [{"table_id": r["table_id"], "row_id": r["row_id"], "metric": r["metric"],
                              "value_raw": r["value_raw"], "unit_raw": r["unit_raw"],
                              "value": r["value"], "unit": r["unit"], "factor": r["conversion_factor"],
                              "formula": r["conversion_formula"], "status": r["conversion_status"]}
                             for r in all_rows if r.get("conversion_status") not in (None, "unchanged")],
        "counts": {"tables": len(tables), "rows": len(all_rows), "changes": len(log),
                   "duplicates": len(duplicates), "conflicts": len(conflicts),
                   "unknown_units": len(unknown_units), "needs_review": len(needs_human),
                   "imputed": 0},
        "task_notes": rc.task_text(input_dir)[:1500] if rc.task_text(input_dir) else None,
    })
    for r in all_rows:
        if r.get("quote"):
            builder.add_evidence(f"{r['row_id']} {r['metric']}", r["source_id"],
                                 f"page={r.get('page')}; paragraph={r.get('paragraph_id')}", quote=r["quote"][:300])
    builder.add_missing("scientific adjudication for key conflicts (human decision)") if conflicts else None
    builder.add_missing("unit policy for unknown units") if unknown_units else None
    rc.apply_contract(builder, case.get("output_contract"), CONTRACT_ALIASES)
    builder.add_change("clean_complete", f"{len(all_rows)} rows")
    rc.dump_json(builder.result, out_dir / "result.json")
    for name in write_artifacts(builder.result, out_dir):
        builder.add_artifact(name, "cleaning")
    rc.dump_json(builder.result, out_dir / "result.json")
    print(f"{status.upper()} -> {out_dir / 'result.json'} ({len(all_rows)} rows, {len(log)} changes)")
    return 0


CONTRACT_ALIASES = {
    "cleaned": "records", "rows": "records", "data": "records", "schema": "schema",
    "cleaning_log": "cleaning_log", "change_log": "cleaning_log", "issues": "issues",
    "duplicates": "duplicates", "units": "unit_conversions", "unit_conversions": "unit_conversions",
}


if __name__ == "__main__":
    sys.exit(main())
