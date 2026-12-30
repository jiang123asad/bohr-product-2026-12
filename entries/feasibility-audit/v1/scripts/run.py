#!/usr/bin/env python3
"""Experiment-plan feasibility review Skill.

Checks three versioned candidate plans against a prospective resource/price/
booking contract and a seven-category rubric. Missing plan content is treated as
unknown, never as satisfied. Produces a scored, evidence-located review, a
resource status table, time/cost arithmetic and executable blockers.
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

CHALLENGE_ID = "challenge-2e2c5820"

CATEGORIES = [
    ("hypothesis_variables", 15, "Hypothesis and operational variables"),
    ("controls", 15, "Controls and randomisation/blinding"),
    ("equipment_materials", 15, "Equipment and materials vs contract"),
    ("time_cost", 15, "Time, sample and budget arithmetic"),
    ("parameter_range", 10, "Parameter ranges vs equipment/safety limits"),
    ("risk_anomaly", 15, "Risk, anomaly detection and stop rules"),
    ("ethics_safety", 15, "Ethics, safety and approvals"),
]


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


def as_list(x):
    if x is None:
        return []
    return x if isinstance(x, list) else [x]


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(s).lower()).strip()


def deep(case, *keys, default=None):
    for k in keys:
        v = C.deep_find(case, [k])
        if v is not None:
            return v
    return default


# --------------------------------------------------------------------------- #
# normalization helpers
# --------------------------------------------------------------------------- #

STATUS_ALIASES = {
    "available": "available", "in_house": "available", "in-house": "available", "in house": "available",
    "owned": "available", "in_stock": "available", "in stock": "available", "existing": "available",
    "yes": "available", "confirmed": "available", "ready": "available", "on_site": "available",
    "partial": "partial", "limited": "partial", "shared": "partial", "degraded": "partial",
    "needs_check": "partial", "needs check": "partial", "capacity_limited": "partial",
    "outsourced": "outsourced", "outsource": "outsourced", "external": "outsourced",
    "third_party": "outsourced", "third party": "outsourced", "contract_service": "outsourced",
    "procure": "procure", "purchase": "procure", "buy": "procure", "order": "procure",
    "to_order": "procure", "to order": "procure", "procurement": "procure", "on_order": "procure",
    "missing": "missing", "unavailable": "missing", "not_available": "missing",
    "not available": "missing", "absent": "missing", "none": "missing", "no": "missing",
    "unknown": "unknown", "unclear": "unknown", "tbd": "unknown", "to_confirm": "unknown",
    "to confirm": "unknown", "not_stated": "unknown",
}
VALID_STATUS = {"available", "partial", "outsourced", "procure", "missing", "unknown"}
STOP_TOKENS = {"the", "a", "an", "and", "or", "of", "for", "with", "to", "in", "on", "kit", "grade"}
QTY_UNIT_WORDS = (r"vials?|mL|ml|µL|uL|μL|L|l|mg|g|kg|µg|ug|ng|units?|kits?|tubes?|aliquots?|"
                  r"plates?|boxes?|packs?|tablets?|capsules?|bottles?|sachets?|slides?|chips?|samples?|"
                  r"mice|rats|animals?|reactions?|wells?|cells?")


def pick(d, *keys, default=None):
    """Case-insensitive first non-empty value for any of the alias keys."""
    if not isinstance(d, dict):
        return default
    low = {str(k).lower(): v for k, v in d.items()}
    for k in keys:
        kk = str(k).lower()
        if kk in low:
            v = low[kk]
            if v not in (None, "", [], {}):
                return v
    return default


def as_bool(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return bool(v)
    if isinstance(v, str):
        s = v.strip().lower()
        if s in {"true", "yes", "y", "1", "allowed", "required", "on file", "current"}:
            return True
        if s in {"false", "no", "n", "0", "not allowed", "not required", "none"}:
            return False
    return None


def norm_status(s) -> str:
    raw = str(s or "").strip().lower()
    return STATUS_ALIASES.get(raw, raw if raw in VALID_STATUS else "unknown")


def unit_key(u) -> str:
    u = C.normalize_unit(u) or ""
    if len(u) > 2 and u.endswith("s") and not u.endswith("ss"):
        u = u[:-1]
    return u


def singular_norm(s) -> str:
    toks = []
    for t in norm(s).split():
        if len(t) > 3 and t.endswith("s") and not t.endswith("ss"):
            t = t[:-1]
        toks.append(t)
    return " ".join(toks)


def flatten_value(v) -> str:
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    if isinstance(v, (int, float, bool)):
        return str(v)
    if isinstance(v, list):
        return "\n".join(x for x in (flatten_value(i) for i in v) if x)
    if isinstance(v, dict):
        parts = []
        for k, val in v.items():
            fv = flatten_value(val)
            if fv:
                parts.append(f"{k}: {fv}")
        return "\n".join(parts)
    return str(v)


def has_affirmed(pattern: str, text: str) -> bool:
    """True only when pattern occurs without a nearby prefix or suffix negation."""
    for m in re.finditer(pattern, text or "", re.I):
        window = text[max(0, m.start() - 55):m.start()]
        window = re.split(r"[.;\n]", window)[-1].strip().lower()
        suffix = text[m.end():m.end() + 55]
        suffix = re.split(r"[.;\n]", suffix)[0].strip().lower()
        neg_prefix = bool(window and (
            re.search(r"\b(?:no|not|without|lack(?:s|ing|ed)?|missing|absent|neither|nor|never)\b[^,.;\n]{0,30}$", window) or
            re.search(r"\bnon[-\s]?$", window)))
        neg_suffix = bool(re.search(
            r"\b(?:(?:is|are|was|were|does|do|did)\s+)?(?:not|never)\s+"
            r"(?:included|used|present|available|performed|planned|applicable|required|tested|run)\b", suffix) or
            re.search(r"\b(?:omitted|absent|missing|excluded|lacking)\b", suffix) or
            re.match(r"\s*[:=]\s*(?:false|no|none|not\b|disabled|absent|n/?a)\b", suffix))
        if neg_prefix or neg_suffix:
            continue
        return True
    return False


def parse_qty_unit(value):
    """Return (qty, unit) from 2, '2 L', '500 mL' or {'value': 2, 'unit': 'L'}."""
    if isinstance(value, bool) or value is None:
        return None, ""
    if isinstance(value, dict):
        q = num(pick(value, "value", "qty", "quantity", "amount"))
        u = str(pick(value, "unit", "units", default="") or "")
        return q, u
    if isinstance(value, (int, float)):
        return float(value), ""
    if isinstance(value, str):
        m = re.search(r"(-?\d+(?:\.\d+)?)\s*([A-Za-zµμ°%/][A-Za-z0-9µμ°%/._-]*)?", value.replace(",", ""))
        if m:
            return float(m.group(1)), (m.group(2) or "")
    return None, ""


def _domain_num(v):
    if isinstance(v, dict):
        return num(pick(v, "value", "number", "level", "amount", "qty", "setting"))
    return num(v)


def parse_domain(value) -> dict:
    """Normalize a finite domain / range into {min, max, values, raw}."""
    dom = {"min": None, "max": None, "values": None, "raw": value}
    if value is None:
        dom["raw"] = ""
        return dom
    if isinstance(value, dict):
        lo = _domain_num(pick(value, "min", "minimum", "lower", "low", "from", "lo"))
        hi = _domain_num(pick(value, "max", "maximum", "upper", "high", "to", "hi"))
        vals = pick(value, "values", "allowed", "allowed_values", "domain", "levels", "options")
        if isinstance(vals, list):
            nums = [_domain_num(v) for v in vals]
            dom["values"] = nums if all(v is not None for v in nums) else [str(v) for v in vals]
        dom["min"], dom["max"] = lo, hi
        dom["raw"] = json.dumps(value, ensure_ascii=False, sort_keys=True)
        return dom
    if isinstance(value, (list, tuple)):
        nums = [_domain_num(v) for v in value]
        dom["values"] = nums if all(v is not None for v in nums) else [str(v) for v in value]
        dom["raw"] = ", ".join(str(v) for v in value)
        return dom
    s = str(value).strip()
    dom["raw"] = s
    if not s:
        return dom
    if re.search(r"[,;]", s) and not re.search(r"\d\s*(?:-|–|—|to)\s*\d", s, re.I):
        nums = [num(x) for x in re.split(r"[,;]", s) if num(x) is not None]
        if len(nums) >= 2:
            dom["values"] = nums
            return dom
    lo_m = re.search(r"(?:>=|≥|at least|min(?:imum)?)\s*(-?\d+(?:\.\d+)?)", s, re.I)
    hi_m = re.search(r"(?:<=|≤|at most|max(?:imum)?)\s*(-?\d+(?:\.\d+)?)", s, re.I)
    if lo_m:
        dom["min"] = float(lo_m.group(1))
    if hi_m:
        dom["max"] = float(hi_m.group(1))
    if lo_m or hi_m:
        return dom
    m = re.search(r"(-?\d+(?:\.\d+)?)\s*(?:-|–|—|~|to|\.\.)\s*(-?\d+(?:\.\d+)?)", s, re.I)
    if m:
        dom["min"], dom["max"] = float(m.group(1)), float(m.group(2))
        return dom
    if re.fullmatch(r"-?\d+(?:\.\d+)?", s):
        dom["values"] = [float(s)]
    return dom


def domain_unit(raw) -> str:
    m = re.search(r"\d\s*(?:-|–|—|~|to|,)\s*-?\d+(?:\.\d+)?\s*([A-Za-zµμ°%/]+)", str(raw))
    return m.group(1) if m else ""


def normalize_param(p) -> dict:
    if not isinstance(p, dict):
        return {"name": str(p), "value": None, "values": None, "unit": "", "range": "",
                "domain": parse_domain(None), "domain_unit": "", "evidence": "", "locator": "plan.parameters"}
    name = str(pick(p, "name", "parameter", "factor", "variable", "setting", default="") or "")
    raw_value = pick(p, "value", "planned", "setpoint", "selected", "target", "level", "planned_value")
    values = pick(p, "values", "levels", "planned_values")
    unit = str(pick(p, "unit", "units", "uom", default="") or "")
    if isinstance(raw_value, str):
        q, u = parse_qty_unit(raw_value)
        if q is not None:
            raw_value = q
        if not unit and u:
            unit = u
    value = num(raw_value)
    if not unit and name:
        m = re.search(r"[\(\[]([^\)\]]+)[\)\]]\s*$", name)
        if m:
            unit = m.group(1).strip()
    raw_dom = pick(p, "range", "allowed_range", "domain", "limits", "bounds", "valid_range", "allowed", "permitted")
    if raw_dom is None:
        lo = num(pick(p, "min", "minimum", "lower", "low"))
        hi = num(pick(p, "max", "maximum", "upper", "high"))
        vals = pick(p, "allowed_values", "finite_domain", "domain_values")
        if lo is not None or hi is not None or vals is not None:
            raw_dom = {"min": lo, "max": hi, "values": vals}
    dom = parse_domain(raw_dom)
    if dom.get("values") is None:
        vals = pick(p, "allowed_values", "finite_domain", "domain_values")
        if isinstance(vals, list):
            nums = [num(v) for v in vals]
            dom["values"] = nums if all(v is not None for v in nums) else [str(v) for v in vals]
    range_text = dom["raw"] if isinstance(dom["raw"], str) else json.dumps(dom["raw"], ensure_ascii=False, sort_keys=True)
    vals_list = None
    if isinstance(values, list):
        vals_list = [num(v) for v in values]
        if not all(v is not None for v in vals_list):
            vals_list = [str(v) for v in values]
    return {"name": name, "value": value, "values": vals_list, "unit": unit,
            "range": range_text, "domain": dom, "domain_unit": domain_unit(dom["raw"]),
            "evidence": str(pick(p, "evidence", "basis", "reference", "rationale", "justification",
                                 "source", default="") or ""),
            "locator": str(pick(p, "locator", "section", default="plan.parameters") or "plan.parameters")}


def normalize_variables(raw) -> list[dict]:
    out = []
    for v in as_list(raw):
        if isinstance(v, dict):
            out.append({
                "name": str(pick(v, "name", "variable", "factor", "outcome", default="") or ""),
                "unit": str(pick(v, "unit", "units", default="") or ""),
                "measurement": str(pick(v, "measurement", "measure", "metric", "readout", "indicator", "assay",
                                         "how_measured", "how", "operationalisation", "operationalization",
                                         default="") or ""),
                "definition": str(pick(v, "definition", "operational_definition", "description", default="") or ""),
                "locator": str(pick(v, "locator", "section", default="plan.variables") or "plan.variables"),
            })
        elif isinstance(v, str):
            s = v.strip()
            m = re.match(r"^(.+?)\s*[\(\[]([^\)\]]+)[\)\]]\s*[:—-]\s*(.+)$", s)
            if m:
                out.append({"name": m.group(1).strip(), "unit": m.group(2).strip(),
                            "measurement": m.group(3).strip(), "definition": "", "locator": "plan.variables"})
            else:
                out.append({"name": s, "unit": "", "measurement": "", "definition": "", "locator": "plan.variables"})
    return out


DETECT_RE = re.compile(r"\b(?:detect\w*|monitor\w*|check\w*|qc\b|readout|observe\w*|track\w*|log\w*|"
                       r"measure\w*|screen\w*|signal|visual)\b", re.I)
MITIG_RE = re.compile(r"\b(?:mitigat\w*|reduce\w*|retest\w*|re-test\w*|repeat\w*|replace\w*|backup|fallback|"
                      r"alternative|recalibrat\w*|adjust\w*|re-run|rerun|quarantine|store\w*|reject\w*|"
                      r"restart\w*|corrective|compensat\w*)\b", re.I)
STOP_RE = re.compile(r"\b(?:stop(?:ping)?\s+rules?|stop\s+if|abort\w*|halt\w*|pause\w*|threshold\w*|trigger\w*|"
                     r"criteri(?:on|a)|escalat\w*|kill\s*switch|if\s+[^.;\n]{0,45}\bthen\s+"
                     r"(?:stop|abort|repeat|reject|escalate))\b", re.I)


def derive_severity(desc: str) -> tuple[str, str]:
    t = str(desc).lower()
    if re.search(r"fatal|death|biohazard|radioactive|toxic|corrosive|explos|fire|electrocut|personal data|"
                 r"privacy|human subject|animal welfare|ethic|safety|injur|pathogen|infect", t):
        return "critical", "derived:keyword"
    if re.search(r"contaminat|failure|fail\b|breakdown|drift|batch|shortage|insufficient|loss|missing|"
                 r"outage|calibrat|deviation|equipment|instrument|sample|reagent|temperature", t):
        return "major", "derived:keyword"
    if re.search(r"delay|variation|noise|label|minor|variability", t):
        return "minor", "derived:keyword"
    return "unspecified", "not_stated"


def normalize_risk(item, text: str, plan_id: str, idx: int) -> dict:
    if isinstance(item, dict):
        d = item
    else:
        d = {"description": str(item)}
    desc = str(pick(d, "description", "name", "risk", "event", "failure_mode", "failure", "hazard", "issue",
                    default=f"risk {idx}") or f"risk {idx}")
    detection = str(pick(d, "detection", "detect", "detection_method", "detection_plan", "monitor", "monitoring",
                         "monitoring_plan", "indicator", "signal", "qc", "readout", "check", "how_detected",
                         default="") or "")
    mitigation = str(pick(d, "mitigation", "mitigate", "mitigation_plan", "mitigation_strategy", "response",
                          "response_plan", "action", "control", "corrective_action", "corrective", "contingency_plan",
                          "contingency_action", "plan_b", "backup_plan", default="") or "")
    stop_rule = str(pick(d, "stop_rule", "stop", "stop_criteria", "stop_condition", "abort", "abort_criteria",
                         "abort_rule", "halt", "pause", "trigger", "threshold", "decision_rule", "stopping_rule",
                         default="") or "")
    fallback = str(pick(d, "fallback", "degrade", "degradation", "alternative", "backup", "contingency",
                        "contingency_action", "backup_plan", default="") or "")
    raw_sev = str(pick(d, "severity", "severity_level", "level", "priority", "impact", "impact_level",
                       "criticality", default="") or "").strip().lower()
    sev_map = {"critical": "critical", "severe": "critical", "high": "major", "major": "major",
               "medium": "major", "moderate": "major", "minor": "minor", "low": "minor"}
    if raw_sev in sev_map:
        severity, sev_source = sev_map[raw_sev], "stated"
    else:
        severity, sev_source = derive_severity(desc)
    likelihood = str(pick(d, "likelihood", "probability", "likelihood_level", "frequency", default="") or "")
    owner = str(pick(d, "owner", "responsible", "contact", "escalation", "escalation_owner", default="") or "")
    evidence = str(pick(d, "evidence", "basis", "source", "rationale", "reference", default="") or "")
    locator = str(pick(d, "locator", "section", default=f"plan.risks[{idx}]") or f"plan.risks[{idx}]")

    # If the structured risk carries only a name, look for a plan sentence that states
    # detection / mitigation / stop criteria for it (grounded text support, not invention).
    key_tokens = [t for t in singular_norm(desc).split() if len(t) >= 4 and t not in STOP_TOKENS]
    if text and key_tokens and not (detection and mitigation and stop_rule):
        for lineno, raw_line in enumerate(text.splitlines(), start=1):
            line = raw_line.strip()
            low = line.lower()
            if not line or not any(tok in low or tok[:-1] in low for tok in key_tokens):
                continue
            snippet = line[:200]
            if not detection and DETECT_RE.search(line):
                detection = snippet
                locator = f"plan.text:line {lineno}"
            if not mitigation and MITIG_RE.search(line):
                mitigation = snippet
                locator = f"plan.text:line {lineno}"
            if not stop_rule and STOP_RE.search(line):
                stop_rule = snippet
                locator = f"plan.text:line {lineno}"
            if not fallback and re.search(r"\b(?:fallback|alternative|backup|degrad\w*|downgrade)\b", line, re.I):
                fallback = snippet
            if detection and mitigation and stop_rule:
                break
    # A risk entry may itself carry the handling text (e.g. a descriptive string).
    if (desc and len(desc) >= 30 and re.search(r"[;:—–]|\b(?:detection|mitigation|stop\s*rule)\b", desc, re.I)
            and not (detection and mitigation and stop_rule)):
        snippet = desc[:200]
        if not detection and DETECT_RE.search(desc):
            detection = snippet
        if not mitigation and MITIG_RE.search(desc):
            mitigation = snippet
        if not stop_rule and STOP_RE.search(desc):
            stop_rule = snippet
    missing_fields = [k for k, v in (("detection", detection), ("mitigation", mitigation),
                                     ("stop_rule", stop_rule)) if not v]
    if not missing_fields:
        completeness = "complete"
    elif len(missing_fields) < 3:
        completeness = "partial"
    else:
        completeness = "incomplete"
    return {"plan": plan_id, "risk_id": f"R{idx}", "risk": desc, "severity": severity,
            "severity_source": sev_source, "likelihood": likelihood, "detection": detection,
            "mitigation": mitigation, "stop_rule": stop_rule, "fallback": fallback, "owner": owner,
            "evidence": evidence, "locator": locator, "completeness": completeness,
            "missing_fields": missing_fields}


def compare_spec(req_spec, contract_spec) -> str:
    if not req_spec:
        return "not_stated"
    if not contract_spec:
        return "contract_spec_missing"
    rn, cn = norm(req_spec), norm(contract_spec)
    if not rn:
        return "not_stated"
    if rn == cn:
        return "exact"
    rt, ct = set(rn.split()), set(cn.split())
    if rt and rt <= ct:
        return "contained"
    rr = re.search(r"(-?\d+(?:\.\d+)?)\s*(?:-|–|—|~|to)\s*(-?\d+(?:\.\d+)?)", str(req_spec))
    cr = re.search(r"(-?\d+(?:\.\d+)?)\s*(?:-|–|—|~|to)\s*(-?\d+(?:\.\d+)?)", str(contract_spec))
    if rr and cr:
        rlo, rhi, clo, chi = float(rr.group(1)), float(rr.group(2)), float(cr.group(1)), float(cr.group(2))
        if rlo >= clo - 1e-9 and rhi <= chi + 1e-9:
            ru = re.findall(r"[A-Za-zµμ°%/]+", str(req_spec))
            cu = re.findall(r"[A-Za-zµμ°%/]+", str(contract_spec))
            if not ru or not cu or unit_key(ru[-1]) == unit_key(cu[-1]):
                return "range_covered"
    return "differs"


def compare_quantity(req_qty, req_unit, con_qty, con_unit):
    """Compare required and available quantities with unit conversion.

    Returns (compatible, req_in_contract_unit, available, note).
    """
    ru, cu = unit_key(req_unit), unit_key(con_unit)
    if not ru or not cu:
        return True, req_qty, con_qty, "unit not stated; compared numerically"
    if ru == cu:
        return True, req_qty, con_qty, f"same unit {ru}"
    conv, exact, _ = C.convert_value(req_qty, req_unit, con_unit)
    if exact and conv is not None:
        return True, conv, con_qty, f"{req_qty:g} {req_unit} -> {conv:g} {con_unit}"
    conv2, exact2, _ = C.convert_value(con_qty, con_unit, req_unit)
    if exact2 and conv2 is not None:
        return True, req_qty, conv2, f"{con_qty:g} {con_unit} -> {conv2:g} {req_unit}"
    return False, req_qty, con_qty, f"incompatible units {req_unit} vs {con_unit}"


def is_sample_row(r: dict) -> bool:
    typ = str(r.get("type") or "").lower()
    name = str(r.get("name") or "").lower()
    return typ in {"sample", "samples", "specimen", "biospecimen", "aliquot"} or bool(
        re.search(r"\b(samples?|specimens?|aliquots?|biospecimens?|serum|plasma|dna|rna)\b", name))



# --------------------------------------------------------------------------- #
# plans
# --------------------------------------------------------------------------- #


def _merge_nested_plan(item: dict) -> dict:
    plan = dict(item)
    for key in ("plan", "protocol", "candidate"):
        nested = item.get(key)
        if isinstance(nested, dict):
            for k, v in nested.items():
                plan.setdefault(k, v)
    return plan


def _plan_text(item: dict) -> str:
    parts = []
    for key in ("text", "markdown", "content", "plan_text", "protocol_text", "description", "summary", "rationale"):
        v = item.get(key)
        if isinstance(v, str) and v.strip():
            parts.append(v)
    for key in ("sections", "plan", "protocol", "procedure", "methods", "workflow", "steps"):
        v = item.get(key)
        if isinstance(v, (dict, list)):
            parts.append(flatten_value(v))
        elif isinstance(v, str) and v.strip() and v not in parts:
            parts.append(v)
    seen, out = set(), []
    for p in parts:
        if p and p not in seen:
            seen.add(p)
            out.append(p)
    return "\n".join(out)


def load_plans(case: dict, input_dir: Path) -> tuple[list[dict], list[str]]:
    raw = deep(case, "candidate_plans", "plans", "versions", "protocols", default=None)
    if isinstance(raw, dict):
        items = []
        for k, v in raw.items():
            if isinstance(v, dict):
                v = dict(v)
                v.setdefault("id", k)
            else:
                v = {"id": k, "text": str(v)}
            items.append(v)
        raw = items
    if not isinstance(raw, list) or not raw:
        files = [p for p in C.discover_files(input_dir, case, {".md", ".json", ".txt"})
                 if re.search(r"(plan|candidate|protocol|v[123])", p.name, re.I) and
                 p.name.lower() not in {"case.json", "task.md", "readme.md"}]
        raw = []
        for p in sorted(files)[:6]:
            if p.suffix.lower() == ".json":
                try:
                    data = C.read_json(p)
                    if isinstance(data, dict) and isinstance(data.get("plans"), list):
                        raw.extend(data["plans"])
                        continue
                    if isinstance(data, list):
                        raw.extend(data)
                        continue
                except Exception:
                    pass
            raw.append({"id": p.stem, "text": C.read_text(p), "source": p.name})
    plans, notes = [], []
    for i, item in enumerate(raw or [], start=1):
        if isinstance(item, str):
            item = {"id": f"V{i}", "text": item}
        if not isinstance(item, dict):
            continue
        plan = _merge_nested_plan(item)
        text = _plan_text(plan)
        if not text.strip():
            text = json.dumps(plan, ensure_ascii=False)
        plan["id"] = str(pick(plan, "id", "version", "version_id", "plan_id", "variant", default=f"V{i}"))
        plan["label"] = str(pick(plan, "label", "name", "title", default=plan["id"]))
        plan["text"] = text
        plan["source"] = item.get("source") or "input:candidate_plans"
        plan["text_chars"] = len(text)
        plan["text_sha256"] = C.sha256_text(text)
        if len(text.strip()) < 20:
            notes.append(f"{plan['id']} has very little readable text; structured fields are used and the rest is unknown.")
        plans.append(plan)
    if len(plans) < 3:
        notes.append(f"Only {len(plans)} candidate plan(s) were found; the review is partial.")
    return plans, notes


def _normalize_item(item, kind: str, locator: str) -> dict | None:
    if isinstance(item, str):
        s = item.strip()
        if not s:
            return None
        return {"name": s, "spec": "", "qty": 1.0 if kind == "equipment" else None, "qty_raw": None,
                "unit": "", "days": None, "qty_per_day": None, "locator": locator,
                "qty_assumed": kind == "equipment"}
    if not isinstance(item, dict):
        return None
    name = str(pick(item, "name", "item", "resource", "equipment", "instrument", "reagent", "material",
                    "label", "id", default="") or "").strip()
    if not name:
        return None
    qty_raw = pick(item, "qty", "quantity", "amount", "required_qty", "required_quantity", "count", "stock")
    qty, unit_from_qty = parse_qty_unit(qty_raw)
    unit = str(pick(item, "unit", "units", "uom", default="") or unit_from_qty or "")
    assumed = False
    if qty is None and kind == "equipment":
        qty, assumed = 1.0, True
    return {
        "name": name,
        "spec": str(pick(item, "spec", "specification", "model", "requirement", "critical_spec",
                         "capability", default="") or ""),
        "qty": qty,
        "qty_raw": qty_raw if isinstance(qty_raw, (str, int, float)) else None,
        "unit": unit,
        "days": num(pick(item, "days", "duration_days", "usage_days", "days_required", "day_count")),
        "qty_per_day": num(pick(item, "qty_per_day", "per_day", "daily_qty", "throughput_required",
                                "required_per_day")),
        "locator": str(pick(item, "locator", "section", "source", default=locator) or locator),
        "qty_assumed": assumed,
    }


def _add_items(target: list[dict], raw, kind: str, prefix: str) -> None:
    for idx, item in enumerate(as_list(raw)):
        rec = _normalize_item(item, kind, f"{prefix}[{idx}]")
        if rec and not any(norm(x["name"]) == norm(rec["name"]) for x in target):
            target.append(rec)


def _qty_near(text: str, match: re.Match) -> tuple[float | None, str]:
    line_start = text.rfind("\n", 0, match.start()) + 1
    line_end = text.find("\n", match.end())
    if line_end == -1:
        line_end = len(text)
    line = text[line_start:line_end]
    before = text[line_start:match.start()]
    after = text[match.end():line_end]
    if line.lstrip().startswith("|"):
        m = re.match(r"\s*\|\s*(\d+(?:\.\d+)?)\s*(?:\|\s*([A-Za-zµμ°%/]+))?", after)
        if m:
            return float(m.group(1)), (m.group(2) or "")
    m = re.match(r"\s*[,;:—\-]?\s*[\(\[]?\s*(?:qty|quantity|amount)?\s*[=:]?\s*(\d+(?:\.\d+)?)\s*(" +
                 QTY_UNIT_WORDS + r")?\b", after, re.I)
    if m and (m.group(2) or "(" in after[:4] or "[" in after[:4]):
        return float(m.group(1)), (m.group(2) or "")
    m = re.search(r"(?:qty|quantity|amount)\s*[=:]?\s*(\d+(?:\.\d+)?)\s*(" + QTY_UNIT_WORDS + r")?", line, re.I)
    if m:
        return float(m.group(1)), (m.group(2) or "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(" + QTY_UNIT_WORDS + r")\s*(?:of\s+|for\s+)?$", before, re.I)
    if m:
        return float(m.group(1)), m.group(2)
    m = re.match(r"\s*[x×]\s*(\d+)\b", after, re.I)
    if m:
        return float(m.group(1)), ""
    return None, ""


def _extract_text_sections(text: str, eq: list[dict], mat: list[dict]) -> None:
    section = None
    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        heading = re.match(r"^(?:#{1,4}\s*|\*\*|\d+[.)]\s*)?(?:required\s+)?(equipment|instruments?|materials?|"
                           r"reagents?|consumables?|supplies|resources)\b[:\s*]*$", line, re.I)
        if heading:
            section = "equipment" if re.search(r"equip|instrument", heading.group(1), re.I) else "materials"
            continue
        hm = re.match(r"^(?:#{1,4}\s*|\*\*)?(?:required\s+)?(equipment|instruments?|materials?|reagents?|"
                      r"consumables?|supplies|resources)\s*[:：]\s*(.+)$", line, re.I)
        if hm:
            section = "equipment" if re.search(r"equip|instrument", hm.group(1), re.I) else "materials"
            line = hm.group(2).strip()
        elif line.startswith("#") or re.match(r"^\*\*[^*]{2,60}\*\*:?$", line):
            section = None
            continue
        if not section:
            # a non-bullet line ends the section; a bullet after a heading continues it
            if not re.match(r"^[-*•]\s+|^\d+[.)]\s+|^\|", line):
                section = None
            continue
        if not re.match(r"^[-*•]\s+|^\d+[.)]\s+|^\|", line):
            section = None
            continue
        if line.startswith("|"):
            cells = [c.strip().strip("*") for c in line.strip("|").split("|")]
            if not cells or all(set(c) <= set("-: ") for c in cells):
                continue
            name = cells[0]
            if re.search(r"^(item|name|equipment|material|resource|reagent)$", name, re.I) and len(cells) > 1:
                continue
            rest = " ".join(cells[1:])
        else:
            body = re.sub(r"^[-*•]\s+|^\d+[.)]\s+", "", line).strip()
            body = re.sub(r"\*\*", "", body)
            name = re.split(r"\s*(?:—|–|\s-\s|:)\s*", body)[0]
            rest = body[len(name):]
        name = re.sub(r",\s*(?:qty|quantity|n)\b.*$", "", name, flags=re.I)
        name = re.sub(r"\s*\([^)]*\)", "", name).strip(" -*_`")
        if not name or len(name) > 80:
            continue
        qty = None
        unit = ""
        search_text = rest if line.startswith("|") else body
        qm = re.search(r"(\d+(?:\.\d+)?)\s*(" + QTY_UNIT_WORDS + r")\b", search_text, re.I)
        if qm:
            qty, unit = float(qm.group(1)), qm.group(2)
        elif line.startswith("|"):
            tm = re.match(r"^\s*(\d+(?:\.\d+)?)\s*(" + QTY_UNIT_WORDS + r")?\b", rest)
            if tm:
                qty, unit = float(tm.group(1)), (tm.group(2) or "")
        target = eq if section == "equipment" else mat
        if any(norm(x["name"]) == norm(name) for x in target):
            continue
        target.append({"name": name, "spec": "", "qty": qty if qty is not None else (1.0 if section == "equipment" else None),
                       "qty_raw": qty, "unit": unit or "", "days": None, "qty_per_day": None,
                       "locator": f"plan.text:line {lineno}", "matched_from": "text_heading",
                       "qty_assumed": section == "equipment" and qty is None})


def _parse_n_from_text(text: str) -> tuple[float | None, str]:
    m = re.search(r"\bn\s*(?:per\s+group)?\s*[=:]\s*(\d+)", text, re.I)
    if m:
        per = bool(re.search(r"per\s+group", text[m.start():m.start() + 45], re.I))
        return float(m.group(1)), ("per_group" if per else "unspecified")
    m = re.search(r"(\d+)\s*(?:samples?|participants?|subjects?|aliquots?|mice|rats|animals?)\s*"
                  r"(?:per\s+(?:group|arm|condition))?", text, re.I)
    if m:
        per = bool(re.search(r"per\s+(?:group|arm|condition)", m.group(0), re.I))
        return float(m.group(1)), ("per_group" if per else "unspecified")
    m = re.search(r"(\d+)\s*(?:per\s+group|/\s*group)\b", text, re.I)
    if m:
        return float(m.group(1)), "per_group"
    return None, "unspecified"


def _parse_plural_count(text: str, word: str) -> float | None:
    m = re.search(r"(\d+)\s*(?:[a-z-]+\s+){0,2}(?:" + word + r")\b", text, re.I)
    return float(m.group(1)) if m and m.group(1) else None


def _domain_for_name(name: str, text: str) -> str:
    if not name:
        return ""
    for line in text.splitlines():
        if re.search(re.escape(name), line, re.I):
            m = re.search(r"(?:range|domain|allowed|within|limits?|bounded|between|permitted)\D{0,15}"
                          r"(-?\d+(?:\.\d+)?\s*(?:-|–|—|to|~|\.\.|,)\s*-?\d+(?:\.\d+)?(?:\s*[A-Za-zµμ°%/]+)?)", line, re.I)
            if m:
                return m.group(1)
            m = re.search(r"\[\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*\]", line)
            if m:
                return f"{m.group(1)}-{m.group(2)}"
            m = re.search(r"(<=|<=|≤|>=|≥|<|>)\s*(-?\d+(?:\.\d+)?)", line)
            if m:
                return f"{m.group(1)} {m.group(2)}"
    return ""


def _parse_parameters_text(text: str) -> list[dict]:
    params = []
    skip = {"n", "sample size", "duration", "budget", "cost", "range", "domain", "allowed", "min", "max",
            "lower", "upper", "limit", "limits", "step", "total", "days", "weeks", "date", "version"}
    for line in text.splitlines():
        for m in re.finditer(r"(?<![A-Za-z0-9])([A-Za-z][A-Za-z0-9 /_-]{1,28})\s*[:=]\s*"
                             r"(-?\d+(?:\.\d+)?)\s*([A-Za-zµμ°%/]+)?", line):
            name = m.group(1).strip()
            if name.lower() in skip:
                continue
            dom = ""
            dm = re.search(r"(?:range|domain|allowed|within|limits?|bounded|between|permitted)\D{0,15}"
                           r"(-?\d+(?:\.\d+)?\s*(?:-|–|—|to|~|\.\.|,)\s*-?\d+(?:\.\d+)?(?:\s*[A-Za-zµμ°%/]+)?)",
                           line, re.I)
            if dm:
                dom = dm.group(1)
            else:
                bm = re.search(r"\[\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*\]", line)
                if bm:
                    dom = f"{bm.group(1)}-{bm.group(2)}"
            params.append({"name": name, "value": float(m.group(2)), "unit": m.group(3) or "",
                           "range": dom})
    return params


def _extract_text_objective(text: str) -> str:
    m = re.search(r"^\s*(?:objective|aim|goal|hypothesis|research question|purpose)\s*[:：]\s*(.+)$",
                  text, re.I | re.M)
    return m.group(1).strip() if m else ""


def _extract_text_variables(text: str) -> list[dict]:
    out = []
    m = re.search(r"^\s*(?:variables?|outcomes?|endpoints?|factors?|measurements?)\s*[:：]\s*(.+)$",
                  text, re.I | re.M)
    if not m:
        return out
    for part in re.split(r";|,(?![^()]*\))", m.group(1)):
        part = part.strip(" .;")
        if not part:
            continue
        mm = re.match(r"^(.+?)\s*[\(\[]([^\)\]]+)[\)\]]\s*[:—-]\s*(.+)$", part)
        if mm:
            out.append({"name": mm.group(1).strip(), "unit": mm.group(2).strip(),
                        "measurement": mm.group(3).strip(), "definition": "", "locator": "plan.text:variables"})
            continue
        mm = re.match(r"^(.+?)\s*[\(\[]([^\)\]]+)[\)\]]\s*$", part)
        if mm:
            out.append({"name": mm.group(1).strip(), "unit": mm.group(2).strip(), "measurement": "",
                        "definition": "", "locator": "plan.text:variables"})
            continue
        mm = re.match(r"^(.+?)\s*[:—-]\s*(.+)$", part)
        if mm:
            out.append({"name": mm.group(1).strip(), "unit": "", "measurement": mm.group(2).strip(),
                        "definition": "", "locator": "plan.text:variables"})
        else:
            out.append({"name": part, "unit": "", "measurement": "", "definition": "",
                        "locator": "plan.text:variables"})
    return out


def _extract_text_risks(text: str, plan_id: str) -> list[dict]:
    items: list[tuple[str, int]] = []
    section = False
    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        head = re.match(r"^(?:#{1,4}\s*|\*\*)?(?:risks?|failure modes?|risk register|hazards?|contingenc\w*)\b"
                        r"([^:：]*)(?:[:：]\s*(.+))?$", line, re.I)
        if head:
            section = True
            tail = (head.group(2) or "").strip()
            if tail:
                for part in re.split(r";", tail):
                    if part.strip(" ."):
                        items.append((part.strip(" ."), lineno))
            continue
        if section:
            if line.startswith("#"):
                section = False
                continue
            if re.match(r"^[-*•]\s+|^\d+[.)]\s+|^\|", line):
                if line.startswith("|"):
                    cells = [c.strip().strip("*") for c in line.strip("|").split("|")]
                    if not cells or all(set(c) <= set("-: ") for c in cells):
                        continue
                    if re.search(r"^(risk|failure|hazard|event|risk id)$", cells[0], re.I):
                        continue
                    items.append((cells[0] + (" " + " ".join(cells[1:]) if len(cells) > 1 else ""), lineno))
                else:
                    body = re.sub(r"^[-*•]\s+|^\d+[.)]\s+", "", line).strip()
                    body = re.sub(r"\*\*", "", body)
                    items.append((body, lineno))
            else:
                section = False
    if not items:
        m = re.search(r"(?:failure modes?|risks?)[^:\n]*:\s*([^\n.]+)", text, re.I)
        if m:
            for part in re.split(r"[,;]", m.group(1)):
                part = part.strip(" .")
                if part and len(part) <= 60:
                    items.append((part, 1))
    out = []
    for i, (body, lineno) in enumerate(items, start=1):
        if re.search(r"[:：]", body):
            name = re.split(r"\s*[:：]\s*", body)[0]
        else:
            name = " ".join(body.split()[:5])
        d = {"name": name.strip(), "description": body, "locator": f"plan.text:line {lineno}"}
        for key, pat in (("detection", r"(?:detect(?:ion)?|monitor(?:ing)?|check|readout)\s*[:=]\s*([^;.;\n]+)"),
                         ("mitigation", r"(?:mitigat(?:ion|e)?|response|action|corrective)\s*[:=]\s*([^;.;\n]+)"),
                         ("stop_rule", r"(?:stop(?:\s*rule)?|abort|halt|trigger|threshold)\s*[:=]\s*([^;.;\n]+)")):
            mm = re.search(pat, body, re.I)
            if mm:
                d[key] = mm.group(1).strip()
        out.append(normalize_risk(d, text, plan_id, i))
    return out


def _parse_ethics(plan: dict, text: str) -> dict:
    eth_raw = pick(plan, "ethics", "ethics_review", "ethics_review_info", "ethics_approval", "irb", "iacuc",
                   "safety_approval")
    eth = eth_raw if isinstance(eth_raw, dict) else {}
    text = text or ""
    if isinstance(eth_raw, str) and eth_raw.strip():
        text = text + "\n" + eth_raw
    elif isinstance(eth_raw, dict):
        for k in ("notes", "note", "description", "status_text", "details", "comment"):
            if isinstance(eth_raw.get(k), str) and eth_raw[k].strip():
                text = text + "\n" + eth_raw[k]
    raw_status = str(pick(eth, "approval_status", "status", "state", "ethics_status", "irb_status",
                          "iacuc_status", "approval", default="") or pick(plan, "ethics_status", "irb_status",
                                                                          "iacuc_status", "approval_status",
                                                                          default="") or "").strip().lower()
    lead = num(pick(eth, "approval_lead_days", "lead_time_days", "lead_days", "wait_days"))
    if lead is None:
        lead = num(pick(plan, "ethics_lead_days", "approval_lead_days"))
    if lead is None:
        lm = re.search(r"(?:ethics|ethic|IRB|IACUC|approval)[^.;\n]{0,60}?"
                       r"(?:lead(?:\s*time)?|takes?|within|needs?|wait)\D{0,15}(\d+(?:\.\d+)?)\s*(days?|weeks?)",
                       text, re.I)
        if not lm:
            lm = re.search(r"(?:lead(?:\s*time)?|wait)\D{0,12}(\d+(?:\.\d+)?)\s*(days?|weeks?)", text, re.I)
        if lm:
            lead = float(lm.group(1)) * (7 if lm.group(2).lower().startswith("week") else 1)
    required = pick(eth, "required", "needed", "applicable")
    if required is not None:
        required = as_bool(required)
    if required is None:
        required = as_bool(pick(plan, "ethics_required"))
    sds = bool(pick(eth, "sds", "sds_on_file", "hazard_handling", "safety_data_sheet",
                    "risk_assessment") or re.search(r"\bSDS\b|safety data sheet|hazard handling|risk assessment",
                                                    text, re.I))
    if not raw_status:
        if re.search(r"\bno\b[^.;\n]{0,30}\b(?:ethics|IRB|IACUC|approval)\b[^.;\n]{0,20}\b(?:required|needed)\b",
                     text, re.I) or re.search(r"\b(?:ethics|IRB|IACUC|approval)\b[^.;\n]{0,20}\bnot\s+"
                                              r"(?:required|needed|applicable)\b", text, re.I):
            raw_status = "not required"
    if not raw_status:
        m = re.search(r"(?:ethics|ethic|IRB|IACUC|institutional review|safety committee|approval)[^.\n]{0,55}?"
                      r"\b(approved|current|valid|pending|submitted|in review|under review|exempt|not required|"
                      r"not applicable|denied|rejected|expired|withdrawn|revoked|in place|granted|obtained|on file)\b",
                      text, re.I)
        if m:
            raw_status = m.group(1).lower()
        else:
            m2 = re.search(r"\b(approved|pending|submitted|exempt|denied|expired)\b[^.\n]{0,30}"
                           r"\b(?:ethics|IRB|IACUC|approval)\b", text, re.I)
            if m2:
                raw_status = m2.group(1).lower()
    status_map = {"current": "approved", "valid": "approved", "approved_current": "approved",
                  "approved": "approved", "submitted": "pending", "in review": "pending",
                  "under review": "pending", "pending": "pending", "exempt": "exempt",
                  "in place": "approved", "granted": "approved", "obtained": "approved",
                  "on file": "approved",
                  "not required": "not_required", "not applicable": "not_required",
                  "denied": "denied", "rejected": "denied", "expired": "expired",
                  "withdrawn": "withdrawn", "revoked": "revoked"}
    status = status_map.get(raw_status, raw_status)
    trigger_words = (r"human|patient|participant|volunteer|animal|mouse|mice|rat|rats|rabbit|pig|primate|"
                     r"blood|serum|plasma|tissue|biopsy|hazard\w*|toxic\w*|corrosive\w*|flammable|biohazard\w*|"
                     r"radioactive|personal data|personally identifiable|consent")
    neg_clause = re.compile(r"\b(?:no|not|without|never|neither|non|free of|exempt from|"
                            r"does not (?:involve|use|require|contain)|do not (?:involve|use|require)|no use of)\b"
                            r"[^.;\n]{0,60}", re.I)
    cleaned = neg_clause.sub(" ", text)
    triggers = sorted({m.group(0).lower() for m in re.finditer(r"\b(?:" + trigger_words + r")\b", cleaned, re.I)})
    no_trigger_stated = bool(re.search(r"\b(?:no|not|without|never)\b[^.;\n]{0,45}\b(?:human|animal|patient|"
                                       r"participant|hazard\w*|toxic\w*|corrosive\w*|personal data)\b", text, re.I))
    hazardous = bool(set(triggers) & {"hazard", "hazardous", "toxic", "toxicant", "corrosive", "flammable",
                                      "biohazard", "biohazardous", "radioactive"} or re.search(r"\b(?:hazard|toxic|corrosive|flammable|biohazard|radioactive)", " ".join(triggers), re.I))
    requires = bool(required) if required is not None else bool(triggers)
    return {"approval_status": status or "unknown", "approval_lead_days": lead,
            "required": requires, "required_explicit": required is not None, "sds": sds,
            "triggers": triggers, "no_trigger_stated": no_trigger_stated, "hazardous": hazardous,
            "basis": ("structured ethics field" if eth or raw_status else
                      ("text trigger words" if triggers else "no trigger stated"))}


def parse_requirements(plan: dict, contract: list[dict]) -> dict:
    """Use structured fields when present, then contract names and headed lists in text."""
    text = plan.get("text") or ""
    eq, mat = [], []
    eq_raw = pick(plan, "equipment", "instruments", "devices", "equipment_needed", "required_equipment",
                  "capital_equipment")
    mat_raw = pick(plan, "materials", "reagents", "consumables", "supplies", "materials_needed",
                   "required_materials", "chemicals", "kits")
    _add_items(eq, eq_raw, "equipment", "plan.equipment")
    _add_items(mat, mat_raw, "materials", "plan.materials")
    res = plan.get("resources")
    if isinstance(res, dict):
        _add_items(eq, pick(res, "equipment", "instruments", "devices"), "equipment", "plan.resources.equipment")
        _add_items(mat, pick(res, "materials", "reagents", "consumables", "supplies"), "materials",
                   "plan.resources.materials")
    elif isinstance(res, list):
        for idx, it in enumerate(res):
            if isinstance(it, dict):
                typ = str(pick(it, "type", "kind", "category", default="")).lower()
                if re.search(r"equip|instrument|device|machine", typ):
                    _add_items(eq, [it], "equipment", f"plan.resources[{idx}]")
                else:
                    _add_items(mat, [it], "materials", f"plan.resources[{idx}]")
    req_list = pick(plan, "required_resources", "requirements", "items")
    if isinstance(req_list, list):
        for idx, it in enumerate(req_list):
            if isinstance(it, dict) and re.search(r"equip|instrument|device",
                                                  str(pick(it, "type", "kind", "category", default="")), re.I):
                _add_items(eq, [it], "equipment", f"plan.required_resources[{idx}]")
            else:
                _add_items(mat, [it], "materials", f"plan.required_resources[{idx}]")
    # contract names explicitly mentioned in plan text
    for r in contract:
        name = str(r.get("name") or "")
        if len(name) < 3:
            continue
        m = re.search(r"(?<![A-Za-z0-9])" + re.escape(name) + r"(?![A-Za-z0-9])", text, re.I)
        if not m:
            continue
        target = eq if str(r.get("type", "")).lower() in {"equipment", "instrument", "device"} else mat
        kind = "equipment" if target is eq else "materials"
        if is_sample_row(r):
            continue  # samples are checked against n x groups x replicates below
        if any(norm(x["name"]) == norm(name) for x in target):
            continue
        qty_near, unit_near = _qty_near(text, m)
        qty = (qty_near if qty_near is not None else 1.0) if kind == "equipment" else qty_near
        line_no = text[:m.start()].count("\n") + 1
        target.append({"name": name, "spec": "", "qty": qty, "qty_raw": qty_near,
                       "unit": unit_near or str(r.get("unit") or ""), "days": None, "qty_per_day": None,
                       "locator": f"plan.text:line {line_no}", "matched_from": "text",
                       "qty_assumed": kind == "equipment" and qty_near is None})
    # explicit bullet / table requirement lists when structured lists are sparse
    _extract_text_sections(text, eq, mat)

    n_raw = pick(plan, "n_per_group", "n_per_group_planned", "samples_per_group", "sample_size_per_group")
    n_unit = "per_group" if n_raw is not None else "unspecified"
    if n_raw is None:
        n_raw = pick(plan, "n", "sample_size", "n_samples", "n_total", "samples", "sample_n")
    n = num(n_raw)
    if n is None:
        n, n_unit = _parse_n_from_text(text)
    groups_raw = pick(plan, "groups", "n_groups", "group_count", "arms", "n_arms", "treatment_groups",
                      "dose_groups", "conditions")
    if isinstance(groups_raw, list):
        groups = float(len(groups_raw))
    else:
        groups = num(groups_raw)
    if groups is None:
        groups = _parse_plural_count(text, "groups|arms|conditions")
    replicates = num(pick(plan, "replicates", "n_replicates", "replicate", "replicate_count"))
    if replicates is None:
        replicates = _parse_plural_count(text, "replicates?")
    required_samples, sample_basis = None, ""
    if n is not None:
        g = max(1.0, groups) if groups else 1.0
        r = max(1.0, replicates) if replicates else 1.0
        if n_unit == "per_group" or (g * r > 1 and re.search(r"per\s+(?:group|arm)", text, re.I)):
            required_samples = n * g * r
            sample_basis = f"n={n:g}{'/group' if n_unit == 'per_group' else ''} × {g:g} group(s) × {r:g} replicate(s) = {required_samples:g}"
        else:
            required_samples = n
            sample_basis = f"n={n:g}" + (" (sampling unit not stated; treated as total)" if g * r > 1 else "")
    dur_raw = pick(plan, "duration_days", "duration", "timeline_days", "total_days", "days")
    duration = num(dur_raw)
    if (duration is not None and isinstance(dur_raw, str) and re.search(r"\bweeks?\b", dur_raw, re.I)
            and not re.search(r"\bdays?\b", dur_raw, re.I)):
        duration *= 7
    if duration is None:
        dur_weeks = num(pick(plan, "duration_weeks", "timeline_weeks", "weeks"))
        if dur_weeks is not None:
            duration = dur_weeks * 7
    duration_source = "plan field" if duration is not None else ""
    steps = as_list(plan.get("steps") or plan.get("procedure") or plan.get("workflow"))
    if duration is None:
        step_sum = 0.0
        for st in steps:
            if isinstance(st, dict):
                d = num(pick(st, "duration_days", "days", "duration", "time_days"))
                if d:
                    step_sum += d
        if step_sum > 0:
            duration, duration_source = step_sum, "sum(step durations)"
    if duration is None:
        m = re.search(r"(?:duration|timeline|total(?:\s+duration)?|runs?\s+for|lasts?|over)\s*[^\d\n]{0,20}"
                      r"(\d+(?:\.\d+)?)\s*(working\s*)?(days?|weeks?)", text, re.I)
        if not m:
            m = re.search(r"(\d+(?:\.\d+)?)\s*(working\s*)?(days?|weeks?)\b", text, re.I)
        if m:
            duration = float(m.group(1)) * (7 if m.group(3).lower().startswith("week") else 1)
            duration_source = "plan text"
    budget_raw = pick(plan, "budget", "cost", "budget_limit", "total_budget", "budget_usd", "budget_total",
                      "budget_max", "max_budget", "budget_cap", "spending_limit", "limit")
    budget = None
    currency = str(pick(plan, "currency", default="") or "")
    if isinstance(budget_raw, dict):
        budget = num(pick(budget_raw, "amount", "value", "total", "budget", "limit", "max", "cap"))
        currency = str(pick(budget_raw, "currency", default="") or currency)
    else:
        budget = num(budget_raw)
    if budget is None:
        m = re.search(r"(?:budget|cost|funding)\s*(?:of|is|:|=)?\s*(?:USD|EUR|CNY|RMB|\$|¥)?\s*"
                      r"([\d,]+(?:\.\d+)?)\s*(USD|EUR|CNY|RMB|\$|¥)?", text, re.I)
        if not m:
            m = re.search(r"([\d,]+(?:\.\d+)?)\s*(USD|EUR|CNY|RMB|\$|¥)\s*(?:budget|total)", text, re.I)
        if m:
            budget = num(m.group(1))
            if m.lastindex and m.lastindex >= 2 and m.group(2):
                currency = m.group(2)
    params_raw = pick(plan, "parameters", "params", "parameter_settings", "parameter_domains")
    if isinstance(params_raw, dict):
        plist = []
        for k, v in params_raw.items():
            if isinstance(v, dict):
                d = dict(v)
                d.setdefault("name", k)
                plist.append(d)
            else:
                plist.append({"name": k, "value": v})
        params_raw = plist
    params = [normalize_param(p) for p in as_list(params_raw)]
    if not params:
        params = [normalize_param(p) for p in _parse_parameters_text(text)]
    for p in params:
        if not p.get("range") or p.get("domain", {}).get("min") is None and p.get("domain", {}).get("max") is None and p.get("domain", {}).get("values") is None:
            dom = _domain_for_name(p.get("name", ""), text)
            if dom:
                p["range"] = dom
                p["domain"] = parse_domain(dom)
                p["domain_unit"] = domain_unit(dom)
    controls = plan.get("controls") or plan.get("control") or []
    risks_raw = pick(plan, "risks", "failure_modes", "risk_register", "hazards", "contingencies",
                     "risk_mitigation", "risk_assessment")
    if risks_raw:
        risks = [normalize_risk(r, text, str(plan.get("id") or ""), i) for i, r in enumerate(as_list(risks_raw), start=1)]
    else:
        risks = _extract_text_risks(text, str(plan.get("id") or ""))
    variables = normalize_variables(pick(plan, "variables", "factors", "outcomes"))
    if not variables:
        variables = _extract_text_variables(text)
    objective = str(pick(plan, "objective", "aim", "goal", "hypothesis", "research_question", default="") or "")
    if not objective:
        objective = _extract_text_objective(text)
    ethics = _parse_ethics(plan, text)
    return {"equipment": eq, "materials": mat, "n": n, "n_unit": n_unit, "groups": groups,
            "replicates": replicates, "required_samples": required_samples, "sample_basis": sample_basis,
            "duration_days": duration, "duration_source": duration_source, "budget": budget,
            "currency": currency, "parameters": params, "controls": controls, "risks": risks,
            "ethics": ethics, "objective": objective, "variables": variables, "steps": steps}


# --------------------------------------------------------------------------- #
# contract
# --------------------------------------------------------------------------- #


def load_contract(case: dict, input_dir: Path) -> tuple[list[dict], dict]:
    raw = deep(case, "resource_contract", "resources", "inventory", "facilities", "booking_contract",
               "price_contract", default=None)
    meta = {}
    rows = []
    if isinstance(raw, dict):
        meta = {k: raw.get(k) for k in ("booking_wait_days", "approval_lead_days", "currency", "valid_until",
                                        "as_of", "contract_version")
                if raw.get(k) not in (None, "")}
        inner = raw.get("resources") or raw.get("items") or raw.get("rows") or raw.get("contract")
        if inner is not None:
            raw = inner
        else:
            reserved = {"booking_wait_days", "approval_lead_days", "currency", "valid_until", "as_of",
                        "contract_version", "notes", "note", "description", "title", "source"}
            keyed = []
            for k, v in raw.items():
                if str(k).lower() in reserved:
                    continue
                if isinstance(v, dict):
                    d = dict(v)
                    d.setdefault("name", k)
                    keyed.append(d)
                elif isinstance(v, list):
                    for x in v:
                        if isinstance(x, dict):
                            d = dict(x)
                            d.setdefault("name", k)
                            keyed.append(d)
            raw = keyed
    for r in as_list(raw):
        if not isinstance(r, dict):
            r = {"name": str(r)}
        rows.append(dict(r))
    if not rows:
        for p in C.discover_files(input_dir, case, {".csv", ".json"}):
            if "resource" not in p.name.lower() and "contract" not in p.name.lower():
                continue
            try:
                if p.suffix.lower() == ".json":
                    data = C.read_json(p)
                    if isinstance(data, dict):
                        meta.update({k: data.get(k) for k in ("booking_wait_days", "approval_lead_days",
                                                              "currency", "valid_until", "as_of")
                                     if data.get(k) not in (None, "")})
                        data = data.get("resources") or data.get("items") or []
                    for r in as_list(data):
                        if isinstance(r, dict):
                            r.setdefault("source", f"input:{p.name}")
                            rows.append(r)
                else:
                    with p.open(encoding="utf-8-sig", newline="") as f:
                        for r in csv.DictReader(f):
                            r["source"] = f"input:{p.name}"
                            rows.append(r)
            except Exception:
                continue
    # normalise with aliases, status vocabulary and row locators
    type_aliases = {"instrument": "equipment", "device": "equipment", "machine": "equipment",
                    "apparatus": "equipment", "tool": "equipment", "reagent": "material",
                    "consumable": "material", "chemical": "material", "supply": "material", "kit": "material",
                    "ethics": "approval", "committee": "approval"}
    out = []
    for idx, r in enumerate(rows, start=1):
        r = dict(r)
        name = str(pick(r, "name", "resource_name", "item", "resource", "equipment", "material", "service",
                        "label", default="unnamed") or "unnamed")
        typ_raw = str(pick(r, "type", "kind", "category", "resource_type", default="material") or "material").lower()
        typ = type_aliases.get(typ_raw, typ_raw)
        status = norm_status(pick(r, "status", "availability", "availability_status", "state", "booking_status",
                                  "procurement_status", default="unknown"))
        qty_raw = pick(r, "qty", "quantity", "available_qty", "available_quantity", "available_n", "stock",
                       "stock_qty", "amount", "available_amount")
        qty, unit_from_qty = parse_qty_unit(qty_raw)
        unit = str(pick(r, "unit", "units", "uom", "unit_of_measure", default="") or unit_from_qty or "")
        day_rate = num(pick(r, "day_rate", "rate_per_day", "daily_rate", "cost_per_day", "day_cost"))
        unit_price_raw = num(pick(r, "unit_price", "unit_cost", "price", "price_per_unit", "cost_per_unit",
                                  "rate", "cost"))
        if unit_price_raw is None and day_rate is not None:
            unit_price, price_basis = day_rate, "per_day"
        else:
            unit_price, price_basis = unit_price_raw, ("per_unit" if unit_price_raw is not None else None)
        out.append({
            "row": idx,
            "name": name,
            "type": typ,
            "status": status,
            "spec": str(pick(r, "spec", "specs", "specification", "model", "capability", "constraints", default="") or ""),
            "qty": qty,
            "unit": unit,
            "capacity_per_day": num(pick(r, "capacity_per_day", "throughput_per_day", "max_per_day",
                                         "daily_capacity", "capacity_day", "capacity", "throughput",
                                         "units_per_day")),
            "lead_time_days": num(pick(r, "lead_time_days", "lead_time", "lead_days", "delivery_days",
                                       "turnaround_days", "procurement_days", "procurement_lead_days",
                                       "shipping_days")),
            "unit_price": unit_price,
            "price_basis": price_basis,
            "currency": str(pick(r, "currency", "ccy", default="") or ""),
            "booking_wait_days": num(pick(r, "booking_wait_days", "booking_wait", "wait_days", "queue_days")),
            "approval_lead_days": num(pick(r, "approval_lead_days", "approval_lead", "approval_days")),
            "outsource_allowed": bool(as_bool(pick(r, "outsource_allowed", "can_outsource", default=False))),
            "valid_until": str(pick(r, "valid_until", "valid_to", "expires", default="") or ""),
            "notes": str(pick(r, "notes", "note", "comment", "remarks", default="") or ""),
            "source": f"{r.get('source') or 'input:resource_contract'}[row {idx}]",
        })
    return out, meta


def match_resource(name: str, contract: list[dict], kind: str | None = None) -> tuple[dict | None, str]:
    n = singular_norm(name)
    if not n:
        return None, "none"

    def type_bonus(r: dict) -> int:
        t = str(r.get("type") or "").lower()
        if kind == "equipment" and t in {"equipment", "instrument", "device"}:
            return 1
        if kind == "materials" and t in {"material", "reagent", "consumable", "sample", "supply"}:
            return 1
        return 0

    cands = [r for r in contract if singular_norm(r["name"]) == n]
    if cands:
        cands.sort(key=lambda r: -type_bonus(r))
        return cands[0], "exact"
    cands = [r for r in contract if n in singular_norm(r["name"]) or singular_norm(r["name"]) in n]
    if cands:
        cands.sort(key=lambda r: (-type_bonus(r), abs(len(singular_norm(r["name"])) - len(n))))
        return cands[0], "substring"
    toks = set(n.split()) - STOP_TOKENS
    best, best_score, best_ratio = None, 0.0, 0.0
    for r in contract:
        rt = set(singular_norm(r["name"]).split()) - STOP_TOKENS
        overlap = toks & rt
        if not overlap:
            continue
        score = len(overlap) + 0.5 * type_bonus(r)
        ratio = len(overlap) / max(1, len(toks | rt))
        if score > best_score or (abs(score - best_score) < 1e-9 and ratio > best_ratio):
            best, best_score, best_ratio = r, score, ratio
    if best is not None:
        overlap = toks & (set(singular_norm(best["name"]).split()) - STOP_TOKENS)
        if len(overlap) >= 2 or any(len(t) >= 5 for t in overlap):
            return best, "token_overlap"
    return None, "none"


def resource_assessment(plan: dict, req: dict, contract: list[dict]) -> list[dict]:
    rows = []
    for kind in ("equipment", "materials"):
        for idx, item in enumerate(req[kind]):
            r, rule = match_resource(item.get("name", ""), contract, kind)
            rec = {"plan": plan["id"], "kind": kind, "requirement": item.get("name"),
                   "required_spec": item.get("spec") or "", "required_qty": item.get("qty"),
                   "required_unit": item.get("unit") or "", "required_qty_raw": item.get("qty_raw"),
                   "required_days": item.get("days"), "required_per_day": item.get("qty_per_day"),
                   "resource": r["name"] if r else None, "contract_row": r.get("row") if r else None,
                   "contract_type": r.get("type") if r else None, "status": "unknown",
                   "contract_spec": r.get("spec") if r else None,
                   "contract_qty": r.get("qty") if r else None,
                   "contract_unit": r.get("unit") if r else None,
                   "shortfall_qty": None, "unit_compatible": None, "days_needed": None,
                   "capacity_per_day": r.get("capacity_per_day") if r else None,
                   "lead_time_days": r.get("lead_time_days") if r else None,
                   "booking_wait_days": r.get("booking_wait_days") if r else None,
                   "unit_price": r.get("unit_price") if r else None,
                   "price_basis": r.get("price_basis") if r else None,
                   "match_rule": rule, "spec_match": "not_stated",
                   "matched_from": item.get("matched_from", "structured"),
                   "source": r.get("source") if r else "not_in_contract",
                   "locator": item.get("locator") or f"plan.{kind}[{idx}]",
                   "note": ""}
            if r is None:
                rec["note"] = "Not in the prospective contract; availability is NOT assumed."
                rows.append(rec)
                continue
            rec["status"] = r.get("status") or "unknown"
            notes: list[str] = []
            is_sample = is_sample_row(r)
            spec_state = "not_applicable" if is_sample else compare_spec(item.get("spec"), r.get("spec"))
            rec["spec_match"] = spec_state
            if spec_state == "differs":
                rec["status"] = "partial"
                notes.append("Specification differs; compatibility must be confirmed.")
            elif spec_state == "contract_spec_missing" and item.get("spec"):
                notes.append("Contract row does not state a spec; compatibility not verified.")
            elif spec_state == "not_stated":
                notes.append("Plan does not state a specification; only availability is checked.")
            req_qty, req_unit = item.get("qty"), item.get("unit") or ""
            con_qty, con_unit = r.get("qty"), r.get("unit") or ""
            if is_sample and req.get("required_samples") is not None:
                req_qty, req_unit = req.get("required_samples"), con_unit or req_unit or "samples"
                rec.update({"kind": "sample", "required_qty": req_qty, "required_unit": req_unit,
                            "required_qty_raw": req.get("n"), "match_rule": "sample_total",
                            "locator": f"plan.n/sample_basis + contract:{r['name']}[row {r.get('row')}]"})
                notes.append(f"Sample requirement from {req.get('sample_basis')}.")
            if req_qty is not None:
                if con_qty is not None:
                    compat, req_conv, con_base, qnote = compare_quantity(req_qty, req_unit, con_qty, con_unit)
                    rec["unit_compatible"] = compat
                    if compat:
                        short = max(0.0, req_conv - con_base)
                        rec["shortfall_qty"] = round(short, 6)
                        if short > 1e-9:
                            rec["status"] = "missing"
                            notes.append(f"Quantity shortfall: required {req_qty:g} {req_unit} ({qnote}) exceeds "
                                         f"available {con_qty:g} {con_unit}; shortfall {short:g} {con_unit}.".replace("  ", " "))
                        else:
                            notes.append(f"Quantity check: required {req_qty:g} {req_unit} <= available "
                                         f"{con_qty:g} {con_unit} ({qnote}).")
                    else:
                        rec["unit_compatible"] = False
                        if rec["status"] != "missing":
                            rec["status"] = "partial"
                        notes.append(f"Unit mismatch: plan states {req_qty:g} {req_unit}, contract row is in "
                                     f"{con_unit}; quantity not verified.")
                elif rec["status"] in {"available", "partial"} and kind == "materials":
                    rec["status"] = "partial"
                    notes.append("Contract row gives no quantity; required amount is not verified.")
                elif r.get("status") in {"procure", "outsourced"}:
                    notes.append("Quantity is supplied by procurement/outsourcing; stock-count check not applicable.")
            elif kind == "materials" and rec["status"] in {"available", "partial"}:
                rec["status"] = "partial"
                notes.append("Plan does not state a required quantity; amount is not verified.")
            # per-day throughput: days_needed = ceil(required / capacity_per_day)
            cap = r.get("capacity_per_day")
            if cap is not None:
                per_day = item.get("qty_per_day")
                if per_day is not None:
                    compat, pd_conv, cap_conv, _ = compare_quantity(per_day, req_unit, cap, con_unit or req_unit)
                    if compat and pd_conv > cap_conv + 1e-9:
                        if rec["status"] != "missing":
                            rec["status"] = "partial"
                        notes.append(f"Throughput: required {per_day:g}/day exceeds capacity {cap:g}/day.")
                elif req_qty is not None:
                    compat, req_conv, cap_conv, _ = compare_quantity(req_qty, req_unit, cap, con_unit or req_unit)
                    dur = req.get("duration_days")
                    if compat and cap_conv > 0:
                        days_needed = math.ceil((req_conv / cap_conv) - 1e-9)
                        rec["days_needed"] = days_needed
                        if dur is not None and days_needed > dur + 1e-9:
                            if rec["status"] != "missing":
                                rec["status"] = "partial"
                            notes.append(f"Throughput: {req_qty:g} {req_unit} at {cap:g}/day needs {days_needed} "
                                         f"day(s), exceeding the {dur:g}-day plan.")
                        elif dur is None:
                            notes.append(f"Throughput: needs {days_needed} day(s) at {cap:g}/day; plan duration not stated.")
                        else:
                            notes.append(f"Throughput check: {req_qty:g} {req_unit} at {cap:g}/day needs "
                                         f"{days_needed} day(s) <= {dur:g}-day plan.")
                    elif not compat:
                        if rec["status"] != "missing":
                            rec["status"] = "partial"
                        notes.append(f"Throughput unit mismatch: required {req_unit}, capacity in {con_unit}; "
                                     "days needed not verified.")
            if r.get("status") == "missing":
                notes.append("Contract states this item is not available.")
            if r.get("status") == "procure":
                notes.append(f"Procurement lead time {r.get('lead_time_days')} d." if r.get("lead_time_days") is not None
                             else "Procurement lead time not stated.")
            if r.get("booking_wait_days"):
                notes.append(f"Booking wait {r['booking_wait_days']} d.")
            if r.get("valid_until"):
                notes.append(f"Contract row valid until {r['valid_until']}.")
            if r.get("notes"):
                notes.append(str(r["notes"])[:160])
            rec["note"] = " ".join(dict.fromkeys(notes))[:600]
            if rec["status"] == "available" and not rec["note"]:
                rec["note"] = "Listed as available in the prospective contract."
            rows.append(rec)
    # sample availability: total required samples = n x groups x replicates (when stated)
    required_samples = req.get("required_samples")
    if required_samples is not None:
        for r in contract:
            if not is_sample_row(r):
                continue
            if any(x.get("contract_row") == r.get("row") for x in rows):
                continue
            status = r.get("status") or "unknown"
            avail = r.get("qty")
            shortfall = None
            notes = []
            if avail is not None:
                if required_samples > avail + 1e-9:
                    status = "missing"
                    shortfall = round(required_samples - avail, 6)
                    notes.append(f"Sample shortfall: required {required_samples:g} ({req.get('sample_basis')}) "
                                 f"exceeds contract {avail:g} {r.get('unit') or 'samples'} by {shortfall:g}.")
                else:
                    notes.append(f"Sample quantity check: required {required_samples:g} ({req.get('sample_basis')}) "
                                 f"<= contract {avail:g} {r.get('unit') or 'samples'}.")
            elif status == "available":
                status = "partial"
                notes.append("Sample quantity not stated in the contract; required n cannot be verified.")
            cap = r.get("capacity_per_day")
            days_needed = None
            if cap and required_samples is not None and cap > 0:
                days_needed = math.ceil((required_samples / cap) - 1e-9)
                dur = req.get("duration_days")
                if dur is not None and days_needed > dur + 1e-9:
                    if status != "missing":
                        status = "partial"
                    notes.append(f"Sample throughput: {required_samples:g} samples at {cap:g}/day needs "
                                 f"{days_needed} day(s), exceeding the {dur:g}-day plan.")
                elif dur is None:
                    notes.append(f"Sample throughput: needs {days_needed} day(s) at {cap:g}/day; plan duration not stated.")
                else:
                    notes.append(f"Sample throughput check: {days_needed} day(s) at {cap:g}/day <= {dur:g}-day plan.")
            if r.get("status") == "missing":
                notes.append("Contract states samples are not available.")
            if r.get("booking_wait_days"):
                notes.append(f"Booking wait {r['booking_wait_days']} d.")
            if r.get("notes"):
                notes.append(str(r["notes"])[:160])
            rows.append({
                "plan": plan["id"], "kind": "sample", "requirement": r["name"], "required_spec": "",
                "required_qty": required_samples, "required_unit": r.get("unit") or "samples",
                "required_qty_raw": req.get("n"), "required_days": None, "required_per_day": None,
                "resource": r["name"], "contract_row": r.get("row"), "contract_type": r.get("type"),
                "status": status, "contract_spec": r.get("spec") or "", "contract_qty": avail,
                "contract_unit": r.get("unit") or "", "shortfall_qty": shortfall, "unit_compatible": True,
                "days_needed": days_needed, "capacity_per_day": r.get("capacity_per_day"),
                "lead_time_days": r.get("lead_time_days"), "booking_wait_days": r.get("booking_wait_days"),
                "unit_price": r.get("unit_price"), "price_basis": r.get("price_basis"),
                "match_rule": "sample_total", "spec_match": "not_applicable",
                "source": r.get("source") or "not_in_contract",
                "locator": f"plan.n_per_group/sample_basis + contract:{r['name']}[row {r.get('row')}]",
                "note": " ".join(dict.fromkeys(notes))[:600],
            })
    return rows


# --------------------------------------------------------------------------- #
# evaluation
# --------------------------------------------------------------------------- #


def resource_pass(rows: list[dict]) -> tuple[str, list[str]]:
    if not rows:
        return "unknown", ["No equipment/material requirements were stated."]
    missing_rows = [r for r in rows if r["status"] == "missing"]
    unknown_rows = [r for r in rows if r["status"] == "unknown"]
    partial_rows = [r for r in rows if r["status"] == "partial"]
    if missing_rows:
        det = [f"missing/shortfall: {r['requirement']} ({r['note'][:220]})" for r in missing_rows]
        det += [f"not in contract / unknown: {r['requirement']}" for r in unknown_rows]
        det += [f"needs confirmation: {r['requirement']} ({r['note'][:220]})" for r in partial_rows]
        return "fail", det
    if unknown_rows:
        return "unknown", ([f"not in contract / unknown: {r['requirement']}" for r in unknown_rows] +
                           [f"needs confirmation: {r['requirement']} ({r['note'][:220]})" for r in partial_rows])
    if partial_rows:
        return "conditional", [f"needs confirmation: {r['requirement']} ({r['note'][:220]})" for r in partial_rows]
    statuses = {r["status"] for r in rows}
    if statuses <= {"available", "outsourced", "procure"}:
        return "pass", [f"{len(rows)} requirement(s) matched: " + ", ".join(
            f"{r['requirement']}={r['status']}" for r in rows)]
    return "conditional", [f"statuses: {sorted(statuses)}"]


def eval_plan(plan: dict, req: dict, contract: list[dict], deadline: float | None,
              budget_limit: float | None, contract_meta: dict | None = None) -> dict:
    contract_meta = contract_meta or {}
    resources = resource_assessment(plan, req, contract)
    duration = req.get("duration_days")
    ethics = req.get("ethics") or {}
    ethics_status = str(ethics.get("approval_status") or "unknown").lower()
    ethics_lead = num(ethics.get("approval_lead_days"))

    # ---- time: start = max of waits that apply to requirements actually used ----
    start_drivers = [{"item": "baseline", "days": 0.0, "kind": "baseline"}]
    for r in resources:
        if r.get("lead_time_days") is not None and r["status"] in {"procure", "outsourced"} and r["lead_time_days"] > 0:
            start_drivers.append({"item": r["resource"] or r["requirement"],
                                  "days": float(r["lead_time_days"]), "kind": "procurement_lead",
                                  "status": r["status"], "locator": r.get("locator", "")})
        if r.get("booking_wait_days"):
            start_drivers.append({"item": r["resource"] or r["requirement"],
                                  "days": float(r["booking_wait_days"]), "kind": "booking_wait",
                                  "locator": r.get("locator", "")})
    pending_states = {"pending", "submitted", "in_review", "under review", "in review"}
    if ethics_lead and (ethics_status in pending_states or
                        (ethics_status == "unknown" and (ethics.get("requires_ethics") or ethics.get("required")))):
        start_drivers.append({"item": "ethics approval", "days": float(ethics_lead),
                              "kind": "approval_lead", "locator": "plan.ethics"})
    for r in contract:
        if r.get("type") in {"approval", "ethics"} or "ethic" in str(r.get("name", "")).lower():
            if ethics_status == "unknown":
                ethics_status = str(r.get("status") or "unknown").lower()
            if ethics_status in pending_states | {"unknown"} and r.get("approval_lead_days"):
                start_drivers.append({"item": r["name"], "days": float(r["approval_lead_days"]),
                                      "kind": "approval_lead", "locator": r.get("source", "")})
    if contract_meta.get("approval_lead_days") and ethics_status not in {"approved", "exempt", "not_required"}:
        d = num(contract_meta.get("approval_lead_days"))
        if d:
            start_drivers.append({"item": "contract approval lead", "days": float(d), "kind": "approval_lead"})
    if contract_meta.get("booking_wait_days"):
        d = num(contract_meta.get("booking_wait_days"))
        if d:
            start_drivers.append({"item": "contract booking wait", "days": float(d), "kind": "booking_wait"})
    start_day = max(d["days"] for d in start_drivers) if start_drivers else 0.0
    finish = round(start_day + duration, 2) if duration is not None else None

    # ---- cost: known prices x billed quantity; unknown quantities/prices stay unknown ----
    known_cost, unknown_cost, cost_rows = 0.0, [], []
    for r in resources:
        price = r.get("unit_price")
        if price is not None:
            basis = r.get("price_basis") or "per_unit"
            bill_qty, cost_note = None, ""
            if basis == "per_day":
                days = r.get("required_days")
                if days is None and r["kind"] == "equipment":
                    days = duration
                if days is not None:
                    bill_qty, cost_note = float(days), f"per-day rate x {float(days):g} day(s)"
                else:
                    cost_note = "per-day rate but usage days/duration not stated; cost not computed"
            else:
                qty = r.get("required_qty")
                if qty is not None:
                    pu, cu = r.get("required_unit") or "", r.get("contract_unit") or ""
                    if pu and cu and unit_key(pu) != unit_key(cu):
                        conv, exact, _ = C.convert_value(qty, pu, cu)
                        if exact and conv is not None:
                            bill_qty, cost_note = conv, f"{qty:g} {pu} -> {conv:g} {cu}"
                        else:
                            cost_note = f"unit mismatch {pu} vs {cu}; cost not computed"
                    else:
                        bill_qty = qty
                else:
                    cost_note = "required quantity not stated; cost not computed"
            if bill_qty is None:
                unknown_cost.append(r["requirement"])
                cost_rows.append({"plan": plan["id"], "item": r["requirement"], "qty": r.get("required_qty"),
                                  "qty_unit": r.get("required_unit") or r.get("contract_unit") or "",
                                  "unit_price": price, "line_total": None, "status": "unknown_price",
                                  "price_basis": basis, "note": cost_note})
            else:
                line = bill_qty * price
                known_cost += line
                cost_rows.append({"plan": plan["id"], "item": r["requirement"], "qty": bill_qty,
                                  "qty_unit": r.get("contract_unit") or r.get("required_unit") or "unit",
                                  "unit_price": price, "line_total": round(line, 2), "status": "known",
                                  "price_basis": basis, "note": cost_note})
        elif r["kind"] == "sample" and r["status"] in {"available", "outsourced"}:
            cost_rows.append({"plan": plan["id"], "item": r["requirement"], "qty": r["required_qty"],
                              "qty_unit": r.get("required_unit") or "samples", "unit_price": 0.0,
                              "line_total": 0.0, "status": "in_kind_no_charge", "price_basis": "in_kind",
                              "note": "sample row has no price; treated as in-kind/no-charge"})
        else:
            unknown_cost.append(r["requirement"])
            cost_rows.append({"plan": plan["id"], "item": r["requirement"], "qty": r["required_qty"],
                              "qty_unit": r.get("required_unit") or r.get("contract_unit") or "",
                              "unit_price": None, "line_total": None, "status": "unknown_price",
                              "price_basis": r.get("price_basis"),
                              "note": "no price in contract" if r.get("resource") else "resource not in contract; no price"})
    unknown_cost = list(dict.fromkeys(unknown_cost))
    declared_budget = req.get("budget") if req.get("budget") is not None else budget_limit
    total_known = round(known_cost, 2)
    within_budget = (total_known <= declared_budget) if (declared_budget is not None and not unknown_cost) else None
    within_deadline = (finish <= deadline) if (finish is not None and deadline is not None) else None

    # ---- seven categories ----
    cats = {}
    # 1 hypothesis/variables
    vars_ = req.get("variables") or []
    complete_vars = [v for v in vars_ if v.get("name") and v.get("unit") and (v.get("measurement") or v.get("definition"))]
    if req.get("objective") and complete_vars:
        cats["hypothesis_variables"] = ("pass", ["objective stated; " + f"{len(complete_vars)} operational variable(s): " +
                                               ", ".join(f"{v['name']} ({v['unit']}; {v.get('measurement') or v.get('definition')})"
                                                         for v in complete_vars)])
    elif complete_vars:
        cats["hypothesis_variables"] = ("conditional", ["variables lack a stated objective/hypothesis"])
    elif vars_:
        cats["hypothesis_variables"] = ("conditional", ["variables lack a unit and operational measurement/definition"])
    else:
        cats["hypothesis_variables"] = ("unknown", ["No objective/variable definition found in the plan."])
    # 2 controls (negation-aware: "no positive control" does not count as a positive control)
    ctrl_raw = req.get("controls")
    ctrl_parts = []
    if isinstance(ctrl_raw, dict):
        for k, v in ctrl_raw.items():
            kk = str(k).replace("_", " ").strip()
            if kk.lower() in {"positive", "negative", "vehicle", "reference", "blank", "internal"} and "control" not in kk.lower():
                kk += " control"
            if v is False or (isinstance(v, str) and v.strip().lower() in {"no", "false", "none", "absent", "not included", "not planned"}):
                ctrl_parts.append("no " + kk)
            elif isinstance(v, str) and v.strip().lower() not in {"yes", "true", "required", "planned", "included"}:
                ctrl_parts.append(kk + " " + v.strip())
            elif v not in (None, "", [], {}):
                ctrl_parts.append(kk)
    elif isinstance(ctrl_raw, list):
        for it in ctrl_raw:
            s = flatten_value(it) if isinstance(it, dict) else str(it)
            low = s.lower()
            negated = bool(re.search(r"\b(?:false|no|none|absent|not included|not planned)\b", low))
            for label in ("positive", "negative", "vehicle", "reference"):
                if label in low:
                    s += (" no " if negated else " ") + label + " control"
            ctrl_parts.append(s)
    elif ctrl_raw:
        ctrl_parts = [str(ctrl_raw)]
    ctrl_text = "\n".join(ctrl_parts) + "\n" + plan["text"]
    has_neg = has_affirmed(r"vehicle|negative control|placebo|sham|untreated|blank control|no-treatment", ctrl_text)
    has_pos = has_affirmed(r"positive control|reference (?:standard|material)|internal standard|calibrator", ctrl_text)
    has_rand = has_affirmed(r"randomi[sz]\w*|randomly (?:assigned|allocated)|block(?:ed|ing)?\b|stratified|blinding|blinded",
                            ctrl_text)
    missing_ctrl = []
    if not has_neg:
        missing_ctrl.append("negative/vehicle control")
    if not has_pos:
        missing_ctrl.append("positive/reference control")
    if not has_rand:
        missing_ctrl.append("randomisation/blocking/blinding")
    if not missing_ctrl:
        cats["controls"] = ("pass", ["negative/vehicle, positive and randomisation/blocking stated"])
    elif has_neg or has_pos or has_rand:
        cats["controls"] = ("conditional", ["missing: " + "; ".join(missing_ctrl)])
    else:
        cats["controls"] = ("unknown", ["No usable control statement found."])
    # 3 resources (quantity/unit/throughput arithmetic)
    st, det = resource_pass(resources)
    cats["equipment_materials"] = (st, det)
    # 4 time/cost arithmetic
    drivers = "; ".join(f"{d['item']} {d['days']:g}d" for d in start_drivers if d["days"] > 0) or "none"
    arith = (f"start=max({drivers})={start_day:g}d; "
             f"finish={start_day:g}+{duration if duration is not None else '?'}="
             f"{finish if finish is not None else 'unknown'}d; "
             f"deadline={deadline if deadline is not None else 'not set'}; "
             f"known cost={total_known}; unknown-price items={', '.join(unknown_cost) or 'none'}; "
             f"budget={declared_budget if declared_budget is not None else 'not set'}")
    if duration is not None and declared_budget is not None and not unknown_cost:
        ok = within_budget is not False and within_deadline is not False
        cats["time_cost"] = ("pass" if ok else "fail", [arith])
    elif duration is not None or declared_budget is not None:
        cats["time_cost"] = ("conditional", [arith + "; time or cost is only partially specified"])
    else:
        cats["time_cost"] = ("unknown", ["Neither a computable duration nor a budget was found."])
    # 5 parameter ranges / finite domains
    params = req.get("parameters") or []
    outside, incomplete, checked = [], [], []
    for p in params:
        name = p.get("name") or "parameter"
        unit = p.get("unit") or ""
        dom = p.get("domain") or {}
        has_domain = dom.get("values") is not None or dom.get("min") is not None or dom.get("max") is not None
        vals = p.get("values") if isinstance(p.get("values"), list) and p.get("values") else (
            [p.get("value")] if p.get("value") is not None else [])
        if not vals:
            incomplete.append(f"{name}: planned value missing")
            continue
        if not unit:
            incomplete.append(f"{name}: unit missing")
            continue
        if not has_domain:
            incomplete.append(f"{name}: no bounded domain/range stated")
            continue
        d_unit = p.get("domain_unit") or ""
        check_vals = list(vals)
        if d_unit and unit_key(unit) != unit_key(d_unit):
            conv_vals = []
            ok_unit = True
            for v in vals:
                cv, exact, _ = C.convert_value(v, unit, d_unit)
                if exact and cv is not None:
                    conv_vals.append(cv)
                else:
                    ok_unit = False
                    break
            if not ok_unit:
                incomplete.append(f"{name}: unit {unit} is not convertible to domain unit {d_unit}")
                continue
            check_vals = conv_vals
        if dom.get("values") is not None:
            allowed_raw = dom["values"]
            if all(isinstance(a, (int, float)) for a in allowed_raw):
                allowed = [float(a) for a in allowed_raw]
                bad = [v for v in check_vals if not any(abs(v - a) <= 1e-9 for a in allowed)]
                if bad:
                    outside.append(f"{name}={bad[0]:g} {unit} not in allowed set {allowed}")
                else:
                    checked.append(f"{name}={check_vals[0]:g} {unit} in allowed set {allowed}")
            else:
                incomplete.append(f"{name}: non-numeric domain {allowed_raw}; manual check required")
        else:
            lo, hi = dom.get("min"), dom.get("max")
            bad = []
            for v in check_vals:
                if lo is not None and v < lo - 1e-9:
                    bad.append(f"{name}={v:g} {unit} below lower bound {lo:g}")
                if hi is not None and v > hi + 1e-9:
                    bad.append(f"{name}={v:g} {unit} above upper bound {hi:g}")
            if bad:
                outside.extend(bad)
            else:
                lo_s = f"{lo:g}" if lo is not None else "-inf"
                hi_s = f"{hi:g}" if hi is not None else "+inf"
                checked.append(f"{name}={check_vals[0]:g} {unit} within [{lo_s}, {hi_s}] {d_unit}".strip())
    if not params:
        cats["parameter_range"] = ("unknown", ["No parameters with units/domains found in the plan."])
    elif outside:
        cats["parameter_range"] = ("fail", outside + incomplete)
    elif incomplete:
        cats["parameter_range"] = ("conditional" if checked else "unknown", incomplete + checked)
    else:
        cats["parameter_range"] = ("pass", checked or [f"{len(params)} parameter(s) within stated domains"])
    # 6 risk: count failure modes with a stated mitigation plus detection, stop rule or fallback
    risks = req.get("risks") or []
    complete_risks = [r for r in risks if r.get("completeness") == "complete"]
    handled_risks = [r for r in risks if r.get("mitigation") and
                     (r.get("detection") or r.get("stop_rule") or r.get("fallback"))]
    incomplete_risks = [r for r in risks if r.get("completeness") != "complete"]
    critical_unmitigated = [r for r in risks if r.get("severity") == "critical" and not r.get("mitigation")]
    if critical_unmitigated:
        cats["risk_anomaly"] = ("fail", [f"critical risk without a stated mitigation: {r['risk']}"
                                         for r in critical_unmitigated])
    elif len(handled_risks) >= 3:
        cats["risk_anomaly"] = ("pass", [f"{len(handled_risks)} handled failure mode(s) (mitigation with "
                                         f"detection/stop rule/fallback); {len(complete_risks)} complete with all three"])
    elif risks:
        miss = "; ".join(f"{r['risk_id']} {r['risk']} missing {', '.join(r['missing_fields'])}"
                         for r in incomplete_risks[:6])
        cats["risk_anomaly"] = ("conditional", [f"{len(risks)} risk(s), {len(handled_risks)} handled, "
                                                f"{len(complete_risks)} complete; {miss}"])
    else:
        cats["risk_anomaly"] = ("unknown", ["No failure mode / stop rule found."])
    # 7 ethics/safety (negation-aware triggers; explicit no-trigger statement is not "unknown")
    requires = bool(ethics.get("requires_ethics") or ethics.get("required"))
    hazardous = bool(ethics.get("hazardous"))
    no_trigger = bool(ethics.get("no_trigger_stated"))
    sds = bool(ethics.get("sds"))
    triggers_text = ", ".join(ethics.get("triggers") or []) or "explicit requirement"
    if ethics_status in {"approved", "exempt", "not_required"}:
        if hazardous and not sds:
            cats["ethics_safety"] = ("conditional", [f"approval status '{ethics_status}' but no SDS/hazard handling "
                                                     "recorded for hazardous work"])
        elif requires:
            cats["ethics_safety"] = ("pass", [f"approval status '{ethics_status}' recorded; triggers: {triggers_text}"])
        elif no_trigger:
            cats["ethics_safety"] = ("pass", ["plan states no human/animal/hazardous/personal-data trigger; "
                                              "approval not applicable"])
        else:
            cats["ethics_safety"] = ("pass", [f"approval status '{ethics_status}' recorded"])
    elif ethics_status in pending_states:
        cats["ethics_safety"] = ("conditional", [f"approval pending; lead time "
                                                 f"{ethics_lead if ethics_lead is not None else 'unknown'} d"])
    elif ethics_status in {"denied", "rejected", "expired", "withdrawn", "revoked"}:
        cats["ethics_safety"] = ("fail", [f"approval status '{ethics_status}' is not valid"])
    elif requires or hazardous:
        cats["ethics_safety"] = ("fail", ["human/animal/hazardous/personal-data work without a current approval "
                                          f"recorded; triggers: {triggers_text}"])
    elif no_trigger:
        cats["ethics_safety"] = ("pass", ["plan states no human/animal/hazardous/personal-data trigger; "
                                          "approval not applicable"])
    else:
        cats["ethics_safety"] = ("unknown", ["No ethics/safety statement or trigger information found."])

    # score
    score = 0.0
    for key, weight, _ in CATEGORIES:
        st = cats[key][0]
        score += weight * {"pass": 1.0, "conditional": 0.5, "unknown": 0.25, "fail": 0.0}[st]
    score = round(score, 1)

    cat_locators = {
        "hypothesis_variables": "; ".join(v.get("locator", "") for v in vars_ if v.get("locator")) or "plan.objective",
        "controls": "plan.controls / plan.text",
        "equipment_materials": "; ".join(r.get("locator", "") for r in resources if r.get("locator"))[:400] or
                               "plan.equipment / plan.materials",
        "time_cost": "plan.duration / plan.budget / contract lead, booking and approval rows",
        "parameter_range": "; ".join(p.get("locator", "") for p in params if p.get("locator"))[:400] or
                           "plan.parameters",
        "risk_anomaly": "; ".join(r.get("locator", "") for r in risks if r.get("locator"))[:400] or "plan.risks",
        "ethics_safety": "plan.ethics / plan.text" + (f" / contract:{ethics.get('committee')}"
                                                      if ethics.get("committee") else ""),
    }
    resolutions = {
        "hypothesis_variables": "write an operational definition, unit and measurement for each variable",
        "controls": "add the missing control and randomisation/blinding statement",
        "equipment_materials": "confirm availability/spec/quantity or obtain an alternative quote",
        "time_cost": "provide durations/prices or a budget envelope",
        "parameter_range": "state unit and allowed domain; bring the value inside it",
        "risk_anomaly": "add detection, mitigation and stop rule for each of at least three failure modes",
        "ethics_safety": "record current approval/SDS; do not start work before it is valid",
    }
    owners = {"hypothesis_variables": "PI", "controls": "PI", "equipment_materials": "lab manager / procurement",
              "time_cost": "lab manager / finance", "parameter_range": "PI / assay lead",
              "risk_anomaly": "PI / safety officer", "ethics_safety": "PI / ethics office"}
    blockers = []
    for key, _, label in CATEGORIES:
        st, details = cats[key]
        if st in {"fail", "unknown", "conditional"}:
            if st == "fail":
                severity = "critical" if key in {"equipment_materials", "ethics_safety", "parameter_range",
                                                 "risk_anomaly"} else "major"
            elif st == "conditional":
                severity = "major" if key in {"equipment_materials", "ethics_safety", "parameter_range"} else "minor"
            else:
                severity = "minor"
            blockers.append({"plan": plan["id"], "category": key, "severity": severity,
                             "issue": "; ".join(details)[:300],
                             "resolution": resolutions[key], "owner": owners[key], "status": "open",
                             "locator": cat_locators[key][:300],
                             "basis": f"category status={st}; severity rule for {key}"})
    # executable per-item resource blockers for shortfalls/missing items
    for r in resources:
        if r["status"] == "missing" or (r.get("shortfall_qty") or 0) > 1e-9:
            if r["requirement"] == "Samples" or r.get("kind") == "sample":
                res_txt = "secure more sample aliquots, reduce required n, or add a sample-source contract"
            else:
                res_txt = "procure the missing amount/alternative item, reduce the required amount, or confirm an alternative"
            blockers.append({"plan": plan["id"], "category": "equipment_materials", "severity": "critical",
                             "issue": f"{r['requirement']}: {r['note'][:220]}",
                             "resolution": res_txt, "owner": "lab manager / procurement", "status": "open",
                             "locator": r.get("locator", ""),
                             "basis": "resource status=missing or shortfall_qty>0"})
    # risk-detail blockers for major/critical incomplete risks
    for r in incomplete_risks:
        if r.get("severity") in {"critical", "major"}:
            blockers.append({"plan": plan["id"], "category": "risk_anomaly", "severity": "major",
                             "issue": f"{r['risk_id']} {r['risk']} lacks {', '.join(r['missing_fields'])}",
                             "resolution": "state how the risk is detected, mitigated and when the run stops",
                             "owner": "PI / safety officer", "status": "open",
                             "locator": r.get("locator", ""),
                             "basis": f"risk severity={r.get('severity')} ({r.get('severity_source')}); incomplete risk"})
    if within_budget is False:
        blockers.append({"plan": plan["id"], "category": "time_cost", "severity": "critical",
                         "issue": f"known cost {total_known} exceeds budget {declared_budget}",
                         "resolution": "descope or secure additional budget", "owner": "PI", "status": "open",
                         "locator": "plan.budget / budget.csv", "basis": "within_budget=false"})
    if within_deadline is False:
        blockers.append({"plan": plan["id"], "category": "time_cost", "severity": "major",
                         "issue": f"finish {finish} d exceeds deadline {deadline} d",
                         "resolution": "reduce scope or book earlier capacity", "owner": "lab manager",
                         "status": "open", "locator": "plan.duration / deadline_days",
                         "basis": "within_deadline=false"})
    critical = [b for b in blockers if b["severity"] == "critical"]
    unknown_count = sum(1 for k in cats if cats[k][0] == "unknown")
    conditional_count = sum(1 for k in cats if cats[k][0] == "conditional")
    fail_count = sum(1 for k in cats if cats[k][0] == "fail")
    if unknown_count >= 4:
        decision = "insufficient_information"
    elif critical:
        decision = "not_feasible"
    elif score >= 80 and conditional_count == 0 and unknown_count == 0 and fail_count == 0:
        decision = "feasible"
    elif score >= 50:
        decision = "conditionally_feasible"
    else:
        decision = "not_feasible"
    return {"plan": plan["id"], "label": plan.get("label"), "score": score, "decision": decision,
            "categories": {k: {"status": cats[k][0], "details": cats[k][1], "weight": w,
                               "label": lab, "locator": cat_locators[k][:300]}
                           for k, w, lab in CATEGORIES},
            "blockers": blockers, "resources": resources, "cost_rows": cost_rows,
            "known_cost": total_known, "unknown_cost_items": unknown_cost,
            "declared_budget": declared_budget, "within_budget": within_budget,
            "duration_days": duration, "duration_source": req.get("duration_source") or "",
            "start_day": start_day, "start_drivers": start_drivers,
            "start_basis": "waits are treated as parallel; start is the maximum wait, not the sum",
            "finish_day": finish, "within_deadline": within_deadline, "deadline_days": deadline,
            "n": req.get("n"), "n_unit": req.get("n_unit"), "groups": req.get("groups"),
            "replicates": req.get("replicates"), "required_samples": req.get("required_samples"),
            "sample_basis": req.get("sample_basis"), "params": params,
            "risks": risks, "risk_count": len(risks), "risk_complete": len(complete_risks),
            "controls": req.get("controls"), "variables": vars_, "objective": req.get("objective"),
            "ethics_status": ethics_status, "ethics": ethics,
            "source": plan.get("source"), "text_sha256": plan.get("text_sha256")}


# --------------------------------------------------------------------------- #
# reports
# --------------------------------------------------------------------------- #


GAP_ACTIONS = {
    "resource_not_in_contract": ("confirm availability/spec or obtain a quote for this item", "lab manager / procurement"),
    "contract_status_unknown": ("confirm contract status and quantity for this row", "lab manager / procurement"),
    "quantity_shortfall": ("increase available quantity, reduce required amount, or use an alternative", "lab manager / procurement"),
    "resource_missing": ("source an alternative item or add it to the contract", "lab manager / procurement"),
    "unit_mismatch": ("restate the requirement in the contract unit or confirm a conversion", "lab manager"),
    "spec_mismatch": ("confirm compatibility or select a matching specification", "lab manager"),
    "throughput_shortfall": ("add capacity, extend duration, or reduce the per-day load", "lab manager"),
    "resource_partial": ("confirm the partial/conditional contract status", "lab manager / procurement"),
    "price_or_quantity_unknown": ("state the required quantity or obtain a price", "lab manager / procurement"),
    "risk_detail_missing": ("add detection, mitigation and stop rule", "PI / safety officer"),
    "parameter_domain_missing": ("state unit and allowed range/domain from an SOP or source", "PI / assay lead"),
    "approval_or_sds_pending": ("confirm approval status/lead time and SDS or hazard handling", "PI / ethics office"),
    "plan_field_missing": ("add the missing field to the plan", "PI"),
    "duration_missing": ("state the total duration or step durations", "PI"),
    "budget_missing": ("state the budget envelope", "PI / finance"),
    "sample_size_missing": ("state n per group and the sampling unit", "PI / statistician"),
}


def build_gaps(results: list[dict]) -> list[dict]:
    """Missing information and unresolved items, separate from blocking decisions."""
    gaps: list[dict] = []

    def add(plan, category, gap_type, item, detail, severity, blocking, locator=""):
        action, owner = GAP_ACTIONS.get(gap_type, ("review the item", "PI"))
        row = {"plan": plan, "category": category, "gap_type": gap_type, "item": item,
               "detail": detail[:400], "severity": severity, "blocking": "yes" if blocking else "no",
               "next_action": action, "owner": owner, "locator": locator}
        key = (plan, gap_type, item, row["detail"][:120])
        if not any((g["plan"], g["gap_type"], g["item"], g["detail"][:120]) == key for g in gaps):
            gaps.append(row)

    for r in results:
        pid = r["plan"]
        for x in r["resources"]:
            note = x.get("note") or ""
            if x["status"] == "unknown":
                gap_type = "resource_not_in_contract" if not x.get("resource") else "contract_status_unknown"
                add(pid, "equipment_materials", gap_type, x["requirement"], note, "critical", True, x.get("locator", ""))
            elif x["status"] == "missing":
                gap_type = "quantity_shortfall" if (x.get("shortfall_qty") or 0) > 1e-9 else "resource_missing"
                add(pid, "equipment_materials", gap_type, x["requirement"], note, "critical", True, x.get("locator", ""))
            elif x["status"] == "partial":
                if x.get("unit_compatible") is False:
                    gap_type = "unit_mismatch"
                elif x.get("spec_match") == "differs":
                    gap_type = "spec_mismatch"
                elif x.get("days_needed") is not None and r.get("duration_days") is not None and x["days_needed"] > r["duration_days"] + 1e-9:
                    gap_type = "throughput_shortfall"
                elif (x.get("shortfall_qty") or 0) > 1e-9:
                    gap_type = "quantity_shortfall"
                else:
                    gap_type = "resource_partial"
                add(pid, "equipment_materials", gap_type, x["requirement"], note, "major", False, x.get("locator", ""))
        for c in r["cost_rows"]:
            if c.get("status") == "unknown_price":
                add(pid, "time_cost", "price_or_quantity_unknown", c.get("item", ""), c.get("note") or "price unknown",
                    "major", False, "budget.csv")
        for key, cat in r["categories"].items():
            st, details = cat.get("status"), "; ".join(cat.get("details") or [])
            if key == "equipment_materials":
                if st in {"unknown", "conditional"} and not any(g["plan"] == pid and g["category"] == key for g in gaps):
                    add(pid, key, "resource_partial" if st == "conditional" else "resource_not_in_contract",
                        "equipment/materials", details, "major", st == "unknown", cat.get("locator", ""))
            elif key == "risk_anomaly":
                for rk in r.get("risks") or []:
                    if rk.get("completeness") != "complete":
                        add(pid, key, "risk_detail_missing", f"{rk['risk_id']} {rk['risk']}",
                            f"missing {', '.join(rk.get('missing_fields') or [])}; severity={rk.get('severity')}",
                            "major" if rk.get("severity") in {"critical", "major"} else "minor", False,
                            rk.get("locator", ""))
                if st == "unknown" and not r.get("risks"):
                    add(pid, key, "plan_field_missing", "risks", details, "major", True, cat.get("locator", ""))
            elif key == "parameter_range":
                if st in {"conditional", "unknown"}:
                    add(pid, key, "parameter_domain_missing", "parameters", details, "major", st == "unknown",
                        cat.get("locator", ""))
            elif key == "ethics_safety":
                if st in {"conditional", "unknown"}:
                    add(pid, key, "approval_or_sds_pending", "ethics/safety", details, "major", st == "unknown",
                        cat.get("locator", ""))
            elif st in {"conditional", "unknown"}:
                add(pid, key, "plan_field_missing", key, details, "minor", False, cat.get("locator", ""))
        if r.get("n") is None:
            add(pid, "time_cost", "sample_size_missing", "n / sample size", "plan does not state n or a sampling unit",
                "major", True, "plan.n")
        if r.get("duration_days") is None:
            add(pid, "time_cost", "duration_missing", "duration", "plan does not state a total or step duration",
                "major", True, "plan.duration_days")
        if r.get("declared_budget") is None:
            add(pid, "time_cost", "budget_missing", "budget", "plan and case do not state a budget envelope",
                "major", True, "plan.budget")
    return gaps


def build_uncertainties(results: list[dict], contract: list[dict], contract_meta: dict,
                        deadline, budget) -> list[dict]:
    rows: list[dict] = []

    def add(plan, kind, detail, impact, resolve):
        rec = {"plan": plan or "all", "id": f"U{len(rows) + 1:02d}", "kind": kind, "detail": detail,
               "impact": impact, "how_to_resolve": resolve}
        if not any(r["plan"] == rec["plan"] and r["kind"] == kind and r["detail"] == detail for r in rows):
            rows.append(rec)

    add("all", "contract_scope",
        "Contract statuses, prices, booking waits and approvals are prospective planning inputs, not verified vendor quotes, bookings or approvals.",
        "Findings are a desk review; availability, cost and approval must be confirmed before execution.",
        "Confirm each contract row with the facility, vendor or committee.")
    add("all", "time_assumption",
        "Start day is the maximum of applicable approval, procurement and booking waits; waits are treated as parallel, not summed.",
        "If steps must be sequential, the real finish may be later than reported.",
        "Confirm whether procurement, booking and approval must run sequentially.")
    add("all", "parser_limit",
        "Free-text extraction is conservative: requirements, quantities or domains not found are reported as unknown or conditional, never as satisfied.",
        "A sparse plan can be under-scored or flagged for missing detail.",
        "Use structured fields or state requirements, quantities and domains explicitly in the plan.")
    add("all", "risk_grading",
        "Risk severity labelled derived:* follows the keyword rule in references/method.md; unspecified means the plan states no severity.",
        "Derived severity is a triage aid, not a formal risk assessment.",
        "State severity, likelihood and owner for each risk in the plan.")
    if any(r.get("valid_until") for r in contract) and not contract_meta.get("as_of"):
        add("all", "contract_validity",
            "Contract valid_until dates were not compared with an explicit as-of date.",
            "A contract row may be expired although its status still reads available/procure.",
            "Provide an as_of date or re-confirm quote/booking validity.")
    if deadline is None:
        add("all", "deadline", "No deadline was supplied; deadline compliance is unknown.", "Time feasibility cannot be confirmed.",
            "Provide deadline_days in the case.")
    if budget is None and not any(r.get("declared_budget") is not None for r in results):
        add("all", "budget", "No budget was supplied; budget compliance is unknown.", "Cost feasibility cannot be confirmed.",
            "Provide budget in the case or plan.")
    for r in results:
        pid = r["plan"]
        if r["decision"] == "insufficient_information":
            add(pid, "decision", "At least four categories are unknown; this plan is insufficient_information, not feasible.",
                "Recommendation for this plan is provisional.", "Supply the missing plan/contract fields.")
        text_matched = [x["requirement"] for x in r["resources"] if x.get("matched_from") in {"text", "text_heading"}]
        if text_matched:
            add(pid, "parser_limit", f"Requirements extracted from free text: {', '.join(text_matched)}.",
                "Names/quantities may be incomplete or ambiguous.", "Verify these requirements against the plan text.")
        derived = [rk["risk"] for rk in r.get("risks") or [] if rk.get("severity_source") == "derived:keyword"]
        if derived:
            add(pid, "risk_grading", f"Severity derived by keyword rule for: {', '.join(derived)}.",
                "Severity may differ from a formal risk assessment.", "State an explicit severity for these risks.")
        if "treated as total" in (r.get("sample_basis") or ""):
            add(pid, "sample_basis", f"n treated as total because the sampling unit is not stated ({r.get('sample_basis')}).",
                "Required sample count may be understated if n is per group.", "State n per group/arm and replicates explicitly.")
        if r.get("unknown_cost_items"):
            add(pid, "cost", f"Unknown price or quantity for: {', '.join(r['unknown_cost_items'])}.",
                "Known cost is a lower bound; budget compliance is unknown.", "Provide quantities and unit prices.")
        if r.get("within_deadline") is None and r.get("finish_day") is not None:
            add(pid, "deadline", "Finish day is computable but no deadline was supplied.",
                "Within-deadline cannot be evaluated.", "Provide deadline_days.")
    return rows


def _cell(v, limit: int = 160) -> str:
    s = "" if v is None else str(v)
    return s.replace("|", "/").replace("\n", " ").strip()[:limit]


def review_markdown(case: dict, plans: list[dict], results: list[dict], contract: list[dict],
                    notes: list[str], deadline, budget, gaps: list[dict] | None = None,
                    uncertainties: list[dict] | None = None) -> str:
    gaps = gaps or []
    uncertainties = uncertainties or []
    L = [f"# Feasibility review of {len(plans)} candidate plan(s)", "",
         "**Scope.** This review compares the supplied plan versions against the prospective resource/price/booking "
         "contract in the case. The contract is a planning input; it is not a vendor quote, a confirmed booking or a "
         "safety approval. This is a desk review, not an approval.", ""]
    if notes:
        L += [f"> {n}" for n in notes] + [""]
    L += ["## Decision summary", "",
          "| Plan | Label | Score /100 | Decision | Known cost | Finish (d) | Critical blockers | Recommended |",
          "|---|---|---:|---|---:|---:|---:|---|"]
    for r in results:
        critical = sum(1 for b in r["blockers"] if b["severity"] == "critical")
        L.append(f"| {r['plan']} | {_cell(r.get('label'), 60)} | {r['score']} | {r['decision']} | "
                 f"{r['known_cost']} | {r['finish_day'] if r['finish_day'] is not None else 'unknown'} | "
                 f"{critical} | {'yes' if r.get('recommended') else 'no'} |")
    best = max(results, key=lambda r: (r["score"], -(r["known_cost"] or 0))) if results else None
    if best:
        provisional = best["decision"] == "insufficient_information" or all(
            r["decision"] == "insufficient_information" for r in results)
        L += ["", f"**Recommended plan:** {best['plan']} ({best['decision']}, score {best['score']}/100)"
                  f"{' — provisional' if provisional else ''}. "
                  "This is a desk review; it does not authorise execution.", ""]
        if best["decision"] == "feasible":
            L += ["The recommended plan has no critical blocker and no unknown, conditional or fail category; it still "
                  "requires confirmation of the prospective contract before execution.", ""]
        elif best["decision"] == "conditionally_feasible":
            L += ["The recommended plan can start only after the listed major/minor blockers are resolved; "
                  "do not treat unresolved items as satisfied.", ""]
        elif best["decision"] == "not_feasible":
            L += ["No plan is executable as written; resolve the critical blockers or supply the missing "
                  "information before re-review.", ""]
    L += ["## Seven-category matrix", "",
          "| Category | Weight | " + " | ".join(r["plan"] for r in results) + " |",
          "|---|---:|" + "---|" * len(results)]
    for key, weight, label in CATEGORIES:
        L.append(f"| {label} | {weight} | " + " | ".join(r["categories"][key]["status"] for r in results) + " |")
    L += ["", "Status key: pass = evidenced; conditional = resolvable condition; unknown = plan/contract silent "
              "(NOT satisfied); fail = blocking.", "",
          "### Category evidence and locator", "",
          "| Plan | Category | Status | Details | Locator |", "|---|---|---|---|---|"]
    for r in results:
        for key, _, label in CATEGORIES:
            c = r["categories"][key]
            L.append(f"| {r['plan']} | {key} | {c['status']} | {_cell('; '.join(c['details']), 240)} | "
                     f"{_cell(c.get('locator', ''), 140)} |")
    # risk register
    L += ["", "## Risk register", "",
          "| Plan | Risk | Severity (source) | Detection | Mitigation | Stop rule | Completeness | Locator |",
          "|---|---|---|---|---|---|---|---|"]
    risk_any = False
    for r in results:
        for rk in r.get("risks") or []:
            risk_any = True
            L.append(f"| {r['plan']} | {_cell(rk['risk'], 60)} | {rk['severity']} ({rk['severity_source']}) | "
                     f"{'yes' if rk['detection'] else 'NO'} | {'yes' if rk['mitigation'] else 'NO'} | "
                     f"{'yes' if rk['stop_rule'] else 'NO'} | {rk['completeness']} | {_cell(rk.get('locator'), 80)} |")
    if not risk_any:
        L.append("| - | - | - | - | - | - | none | - |")
    L += ["", "## Blocking items", "",
          "| Plan | Severity | Category | Issue | Resolution | Owner | Locator |", "|---|---|---|---|---|---|---|"]
    for r in results:
        for b in r["blockers"]:
            L.append(f"| {b['plan']} | {b['severity']} | {b['category']} | {_cell(b['issue'], 180)} | "
                     f"{_cell(b['resolution'], 100)} | {_cell(b.get('owner'), 50)} | {_cell(b.get('locator'), 100)} |")
    if not any(r["blockers"] for r in results):
        L.append("| - | - | - | none | - | - | - |")
    L += ["", "## Time and budget arithmetic", "",
          "| Plan | n | Required samples | Start (d) | Start drivers | Duration | Finish | Deadline | Within deadline | Known cost | Budget | Within budget | Unknown prices |",
          "|---|---:|---:|---:|---|---:|---:|---:|---|---:|---:|---|---|"]
    for r in results:
        drivers = "; ".join(f"{d['item']} {d['days']:g}d" for d in r.get("start_drivers") or [] if d["days"] > 0) or "none"
        L.append(f"| {r['plan']} | {r['n'] if r['n'] is not None else 'unknown'} | "
                 f"{r['required_samples'] if r.get('required_samples') is not None else 'unknown'} | {r['start_day']} | "
                 f"{_cell(drivers, 100)} | {r['duration_days'] if r['duration_days'] is not None else 'unknown'} | "
                 f"{r['finish_day'] if r['finish_day'] is not None else 'unknown'} | "
                 f"{r['deadline_days'] if r['deadline_days'] is not None else 'not set'} | "
                 f"{r['within_deadline'] if r['within_deadline'] is not None else 'unknown'} | "
                 f"{r['known_cost']} | {r['declared_budget'] if r['declared_budget'] is not None else 'not set'} | "
                 f"{r['within_budget'] if r['within_budget'] is not None else 'unknown'} | "
                 f"{', '.join(r['unknown_cost_items']) or 'none'} |")
    L += ["", "Formulas: `start = max(approval lead, procurement lead, booking wait, ethics lead)`; "
              "`finish = start + duration`; `known_cost = sum(required_qty x unit_price)` only where quantity and price "
              "are known; sample checks use `n x groups x replicates` when the plan states `n` per group.", ""]
    L += ["## Resource status and quantity checks", "",
          "| Plan | Requirement | Kind | Required qty | Contract qty | Shortfall | Days needed | Status | Lead (d) | Unit price | Match | Note |",
          "|---|---|---|---:|---:|---:|---:|---|---:|---:|---|---|"]
    for r in results:
        for x in r["resources"]:
            req_qty = f"{x['required_qty']:g} {x.get('required_unit') or ''}".strip() if x.get("required_qty") is not None else "unknown"
            con_qty = f"{x['contract_qty']:g} {x.get('contract_unit') or ''}".strip() if x.get("contract_qty") is not None else "-"
            short = f"{x['shortfall_qty']:g}" if x.get("shortfall_qty") is not None else "-"
            L.append(f"| {x['plan']} | {_cell(x['requirement'], 50)} | {x['kind']} | {req_qty} | {con_qty} | {short} | "
                     f"{x['days_needed'] if x.get('days_needed') is not None else '-'} | {x['status']} | "
                     f"{x['lead_time_days'] if x['lead_time_days'] is not None else '-'} | "
                     f"{x['unit_price'] if x['unit_price'] is not None else '-'} | "
                     f"{x.get('match_rule', '-')} | {_cell(x['note'], 180)} |")
    if not any(r["resources"] for r in results):
        L.append("| - | - | - | - | - | - | - | - | - | - | - | no requirements parsed |")
    L += ["", "## Gaps and uncertainties", "",
          "### Missing information (gaps.csv)", "",
          "| Plan | Gap type | Item | Blocking | Detail | Next action | Owner |", "|---|---|---|---|---|---|---|"]
    for g in gaps:
        L.append(f"| {g['plan']} | {g['gap_type']} | {_cell(g['item'], 50)} | {g['blocking']} | "
                 f"{_cell(g['detail'], 180)} | {_cell(g['next_action'], 90)} | {_cell(g['owner'], 50)} |")
    if not gaps:
        L.append("| - | - | - | - | none | - | - |")
    L += ["", "### Uncertainties and assumptions (uncertainty.csv)", ""]
    for u in uncertainties:
        L.append(f"- **{u['plan']} / {u['kind']}:** {u['detail']}")
    if not uncertainties:
        L.append("- none")
    L += ["", "## Method", "",
          "1. Load all plans and the prospective contract; do not assume any unlisted or unstated resource is available.",
          "2. Match every equipment/material requirement to a contract row (exact, substring, token overlap); "
          "no row means `unknown`.",
          "3. Compare quantities with unit conversion; contract qty below required qty is `missing` with a shortfall. "
          "Throughput uses `days_needed = ceil(required / capacity_per_day)`.",
          "4. Samples: required = `n x groups x replicates` when n is per group; compare with the sample row qty.",
          "5. Time: start = maximum of applicable approval, procurement and booking waits; finish = start + duration.",
          "6. Cost: sum only known `quantity x unit_price`; per-day rates use usage days/duration; unknown prices or "
          "quantities stay unknown and budget compliance is `unknown`.",
          "7. Seven categories: pass/conditional/unknown/fail; missing plan content is unknown/conditional, not satisfied "
          "and not failed unless a value is outside a stated domain.",
          "8. Risk: pass requires at least three failure modes that each state detection, mitigation and a stop rule.",
          "9. Score = sum(weight x {pass 1.0, conditional 0.5, unknown 0.25, fail 0}); decision rules are in "
          "references/method.md.",
          "10. `contract_checklist.json` recomputes output_contract field presence and type; `validate.py` re-checks "
          "scores, decisions, arithmetic, gaps and contract fields.", "",
          "## Limits", "",
          "- Contract statuses and prices are prospective inputs, not verified vendor quotes or bookings.",
          "- Free-text plans may omit requirements; omission is scored as unknown/conditional, never as satisfied.",
          "- Risk severity marked `derived:*` is a keyword triage rule, not a formal risk assessment.",
          "- The review is not an ethics/safety approval and does not replace institutional review.",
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
        C.write_json(out_dir / "contract_checklist.json", rb.check_contract())
        rb.write()
        return 2
    task = C.load_task(args.task)
    rb.add_source(args.input)
    if args.task and Path(args.task).exists():
        rb.add_source(args.task)

    plans, notes = load_plans(case, input_dir)
    contract, contract_meta = load_contract(case, input_dir)
    if not plans:
        rb.data["uncertainty"].append("No candidate plans were found.")
        rb.finish("empty", "No candidate plans to review.")
        rb.apply_contract({})
        C.write_json(out_dir / "contract_checklist.json", rb.check_contract())
        rb.write()
        return 0
    if not contract:
        rb.data["uncertainty"].append("No resource/price/booking contract was found; every resource is reported as unknown, not available.")
    deadline = num(deep(case, "deadline_days", "deadline", "time_limit_days"))
    budget_limit = num(deep(case, "budget", "budget_total", "max_cost"))

    results = []
    for plan in plans:
        req = parse_requirements(plan, contract)
        results.append(eval_plan(plan, req, contract, deadline, budget_limit, contract_meta))
    best = max(results, key=lambda r: (r["score"], -(r["known_cost"] or 0))) if results else None

    for r in results:
        r["recommended"] = bool(best and r["plan"] == best["plan"])
    provisional = bool(best and (best["decision"] == "insufficient_information" or
                                 all(r["decision"] == "insufficient_information" for r in results)))
    if best:
        rationale = {
            "feasible": "highest score; no critical blocker and no unknown, conditional or fail category",
            "conditionally_feasible": "highest score; requires resolving the listed blockers before start",
            "not_feasible": "highest score, but critical blockers remain",
            "insufficient_information": "highest score, but too many categories are unknown; recommendation is provisional",
        }[best["decision"]]
    else:
        rationale = "no candidate plan"
    recommendation = {"plan": best["plan"] if best else None,
                      "decision": best["decision"] if best else None,
                      "score": best["score"] if best else None,
                      "provisional": provisional, "rationale": rationale}

    # flatten outputs
    matrix_rows = []
    for r in results:
        for key, weight, label in CATEGORIES:
            c = r["categories"][key]
            matrix_rows.append({"plan": r["plan"], "category": key, "label": label, "weight": weight,
                                "status": c["status"], "details": "; ".join(c["details"]),
                                "locator": c.get("locator", "")})
    resource_rows = [x for r in results for x in r["resources"]]
    cost_rows = [x for r in results for x in r["cost_rows"]]
    blocker_rows = [b for r in results for b in r["blockers"]]
    risk_rows = [rk for r in results for rk in (r.get("risks") or [])]
    score_rows = [{"plan": r["plan"], "label": r["label"], "score": r["score"], "decision": r["decision"],
                   "known_cost": r["known_cost"], "n": r.get("n"), "required_samples": r.get("required_samples"),
                   "start_day": r["start_day"], "duration_days": r["duration_days"],
                   "finish_day": r["finish_day"], "within_deadline": r["within_deadline"],
                   "within_budget": r["within_budget"], "risk_complete": r.get("risk_complete"),
                   "critical_blockers": sum(1 for b in r["blockers"] if b["severity"] == "critical"),
                   "recommended": r["recommended"]} for r in results]
    gaps = build_gaps(results)
    uncertainties = build_uncertainties(results, contract, contract_meta, deadline, budget_limit)

    C.write_json(out_dir / "review.json", {"plans": results, "contract": contract, "contract_meta": contract_meta,
                                           "deadline_days": deadline, "budget": budget_limit,
                                           "recommended": best["plan"] if best else None,
                                           "recommendation": recommendation,
                                           "risk_register": risk_rows, "gaps": gaps, "uncertainties": uncertainties,
                                           "scope": "desk review against a prospective contract; not an approval"})
    C.write_csv(out_dir / "feasibility_matrix.csv", matrix_rows)
    C.write_csv(out_dir / "resource_status.csv", resource_rows)
    C.write_csv(out_dir / "budget.csv", cost_rows)
    C.write_csv(out_dir / "blockers.csv", blocker_rows)
    C.write_csv(out_dir / "scorecard.csv", score_rows)
    C.write_csv(out_dir / "risk_register.csv", risk_rows)
    C.write_csv(out_dir / "gaps.csv", gaps)
    C.write_csv(out_dir / "uncertainty.csv", uncertainties)
    C.write_text(out_dir / "review.md", review_markdown(case, plans, results, contract, notes, deadline, budget_limit,
                                                       gaps=gaps, uncertainties=uncertainties))

    counts = {"plans": len(plans), "contract_items": len(contract), "resources_checked": len(resource_rows),
              "unknown_resources": sum(1 for x in resource_rows if x["status"] == "unknown"),
              "partial_resources": sum(1 for x in resource_rows if x["status"] == "partial"),
              "shortfall_resources": sum(1 for x in resource_rows if x["status"] == "missing" or (x.get("shortfall_qty") or 0) > 1e-9),
              "blockers": len(blocker_rows),
              "critical_blockers": sum(1 for b in blocker_rows if b["severity"] == "critical"),
              "gaps": len(gaps), "uncertainties": len(uncertainties), "risk_items": len(risk_rows),
              "incomplete_risks": sum(1 for rk in risk_rows if rk.get("completeness") != "complete"),
              "recommended_score": best["score"] if best else None}
    rb.data["counts"] = counts
    rb.data["review"] = {"plans": results, "contract": contract, "contract_meta": contract_meta,
                         "deadline_days": deadline, "budget": budget_limit,
                         "recommended": best["plan"] if best else None, "recommendation": recommendation,
                         "scope": "desk review against a prospective contract; not an approval"}
    rb.data["scorecard"] = score_rows
    rb.data["blockers"] = blocker_rows
    rb.data["resource_status"] = resource_rows
    rb.data["feasibility_matrix"] = matrix_rows
    rb.data["budget"] = cost_rows
    rb.data["risk_register"] = risk_rows
    rb.data["gaps"] = gaps
    rb.data["uncertainties"] = uncertainties
    rb.data["recommendation"] = recommendation
    rb.data["timeline"] = [{"plan": r["plan"], "start_day": r["start_day"],
                            "start_drivers": r.get("start_drivers") or [],
                            "duration_days": r["duration_days"], "finish_day": r["finish_day"],
                            "deadline_days": r["deadline_days"], "within_deadline": r["within_deadline"]}
                           for r in results]
    rb.data["missing"] = [f"[{g['plan']}] {g['gap_type']}: {g['item']} — {g['detail'][:200]}" for g in gaps]
    rb.data["uncertainty"] = [f"[{u['plan']}] {u['kind']}: {u['detail']}" for u in uncertainties]

    rb.add_evidence("Each category decision is tied to a plan/contract locator.", "feasibility_matrix.csv",
                    f"{len(matrix_rows)} category decisions with locator column")
    rb.add_evidence("Unlisted resources are reported as unknown, never as available.", "resource_status.csv",
                    f"{counts['unknown_resources']} unknown resource(s); {counts['shortfall_resources']} shortfall/missing")
    rb.add_evidence("Quantities are compared with unit conversion; throughput uses ceil(required / capacity_per_day).",
                    "resource_status.csv", f"{len(resource_rows)} resource rows")
    rb.add_evidence("Cost sums only known quantity x price and lists unknown prices/quantities separately.", "budget.csv",
                    f"{len(cost_rows)} line item(s)")
    rb.add_evidence("Risk pass requires at least three failure modes with detection, mitigation and stop rule.",
                    "risk_register.csv", f"{len(risk_rows)} risk row(s), {counts['incomplete_risks']} incomplete")
    rb.add_evidence("Missing information and uncertainties are listed separately from blocking decisions.",
                    "gaps.csv / uncertainty.csv", f"{len(gaps)} gap(s), {len(uncertainties)} uncertainty row(s)")
    rb.add_evidence("Three plan versions are compared on the same seven-category rubric.", "scorecard.csv",
                    f"{counts['plans']} plan(s)")
    rb.add_evidence("output_contract fields are checked for presence and type.", "contract_checklist.json",
                    "recomputed by check_contract() and independently by validate.py")

    status = "ok"
    if len(plans) < 3 or not contract or any(r["decision"] == "insufficient_information" for r in results):
        status = "partial"
    rb.finish(status, f"Reviewed {len(plans)} plan(s) against {len(contract)} contract item(s); "
                      f"{counts['blockers']} blocker(s), {counts['critical_blockers']} critical, "
                      f"{len(gaps)} gap(s); recommended {best['plan'] if best else 'none'} "
                      f"({best['decision'] if best else 'n/a'}).")
    known_contract = {"review": "review", "scorecard": "scorecard", "counts": "counts",
                      "blockers": "blockers", "resource_status": "resource_status",
                      "feasibility_matrix": "feasibility_matrix", "budget": "budget",
                      "risk_register": "risk_register", "gaps": "gaps", "uncertainties": "uncertainties",
                      "uncertainty": "uncertainty", "recommendation": "recommendation", "timeline": "timeline",
                      "missing": "missing", "evidence": "evidence"}
    rb.apply_contract(known_contract)
    for p, kind in [(out_dir / "review.md", "review"), (out_dir / "review.json", "review"),
                    (out_dir / "feasibility_matrix.csv", "table"), (out_dir / "resource_status.csv", "table"),
                    (out_dir / "budget.csv", "table"), (out_dir / "blockers.csv", "table"),
                    (out_dir / "scorecard.csv", "table"), (out_dir / "risk_register.csv", "table"),
                    (out_dir / "gaps.csv", "table"), (out_dir / "uncertainty.csv", "table")]:
        if p.exists():
            rb.add_artifact(p, kind)
    checklist = rb.check_contract()
    for _ in range(3):
        rb.data["contract_checklist"] = checklist
        nxt = rb.check_contract()
        if nxt["summary"] == checklist["summary"] and nxt["entries"] == checklist["entries"]:
            checklist = nxt
            break
        checklist = nxt
    rb.data["contract_checklist"] = checklist
    C.write_json(out_dir / "contract_checklist.json", checklist)
    rb.add_artifact(out_dir / "contract_checklist.json", "report")
    rb.apply_contract(known_contract)
    rb.write()
    return 0


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Experiment plan feasibility review")
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--input-dir", default=None)
    return ap.parse_args(argv)


if __name__ == "__main__":
    sys.exit(run(parse_args()))
