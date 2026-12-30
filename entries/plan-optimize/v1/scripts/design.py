#!/usr/bin/env python3
"""Traceability, measurement-feedback, revision and preflight helpers.

The module deliberately does not fit a surrogate model or execute laboratory
hardware.  It preserves declared parameter/target domains, validates supplied
measurements, and makes revision and simulation evidence explicit.
"""
from __future__ import annotations

import copy
import json
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any

import common as C

SCHEMA_VERSION = "1.1.0"


def as_list(value: Any) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    return [value]


def deep_get(case: dict, *names: str, default=None):
    value = C.deep_find(case, names)
    return default if value is None else value


def deep_find_path(case: Any, names: tuple[str, ...]) -> str | None:
    """Locate a key for honest provenance instead of assuming /measurements."""
    wanted = {name.lower() for name in names}
    queue: list[tuple[Any, str]] = [(case, "")]
    while queue:
        node, path = queue.pop(0)
        if isinstance(node, dict):
            for key, value in node.items():
                child = f"{path}/{_pointer(key)}"
                if str(key).lower() in wanted and value not in (None, "", [], {}):
                    return child
                if str(key).lower() != "output_contract" and isinstance(value, (dict, list)):
                    queue.append((value, child))
        elif isinstance(node, list):
            for i, value in enumerate(node):
                if isinstance(value, (dict, list)):
                    queue.append((value, f"{path}/{i}"))
    return None


def canonical_hash(value: Any) -> str:
    text = json.dumps(C.json_safe(value), ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))
    return C.sha256_text(text)


def id_list(value: Any) -> list[str]:
    if value is None or value == "":
        return []
    values = value if isinstance(value, list) else [value]
    return [str(v) for v in values if v is not None and str(v) != ""]


def analyze_step_graph(steps: list[dict]) -> dict:
    """Return dependency errors and a topological order without hiding errors."""
    ids = [str(s.get("id")) for s in steps]
    counts = Counter(ids)
    duplicates = sorted(k for k, n in counts.items() if n > 1)
    known = set(ids)
    missing = []
    deps = {}
    for s in steps:
        sid = str(s.get("id"))
        declared = id_list(s.get("depends_on"))
        # Preserve edges from every duplicate declaration.  The graph is already
        # invalid when IDs repeat, but a later duplicate must not erase a cycle.
        deps[sid] = sorted(set(deps.get(sid, []) + declared))
        for dep in declared:
            if dep not in known:
                missing.append({"step_id": sid, "dependency": dep})

    # Duplicate IDs make a unique graph impossible.  Still return deterministic
    # diagnostics rather than crashing or silently renaming a step.
    unique_ids = list(dict.fromkeys(ids))
    state = {sid: 0 for sid in unique_ids}
    stack: list[str] = []
    order: list[str] = []
    cycles: list[list[str]] = []

    def visit(sid: str) -> None:
        if state[sid] == 2:
            return
        if state[sid] == 1:
            if sid in stack:
                cycle = stack[stack.index(sid):] + [sid]
                if cycle not in cycles:
                    cycles.append(cycle)
            return
        state[sid] = 1
        stack.append(sid)
        for dep in deps.get(sid, []):
            if dep in state:
                visit(dep)
        stack.pop()
        state[sid] = 2
        order.append(sid)

    for sid in unique_ids:
        visit(sid)
    return {
        "order": order,
        "acyclic": not cycles,
        "cycles": cycles,
        "duplicate_ids": duplicates,
        "missing_dependencies": missing,
        "valid": not cycles and not duplicates and not missing,
    }


def _is_null_hypothesis(text: str) -> bool:
    return bool(re.match(r"^\s*(?:H0|H_0|null\b|零假设)", text, re.I))


def _unresolved(value: Any) -> bool:
    """Conservatively identify placeholders, including inside nested gates."""
    if isinstance(value, dict):
        return any(_unresolved(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return any(_unresolved(v) for v in value)
    text = str(value if value is not None else "TO CONFIRM").strip().lower()
    return text in {"", "none", "null", "nan"} or "to confirm" in text or "待确认" in text


def assess_hypotheses(hypotheses: list[str], variables: list[dict]) -> list[dict]:
    """Return conservative testability evidence; never infer a missing direction.

    This is a preflight aid, not a claim that prose can be fully parsed.  A clear
    structured decision rule can still be reviewed when one lexical cue is absent.
    """
    outcomes = [str(v.get("name") or "") for v in variables if v.get("role") == "dependent"]
    rows = []
    for i, hypothesis in enumerate(hypotheses, start=1):
        text = str(hypothesis)
        low = text.lower()
        null = _is_null_hypothesis(text)
        comparator = bool(re.search(r"\b(?:vs\.?|versus|compared|relative|than|comparator)\b|相比|比较|对照", low))
        direction = bool(re.search(
            r"\b(?:increas|decreas|higher|lower|improv|reduc|differ|chang|associat|correlat|effect|superior|non.?inferior)", low)
            or re.search(r"提高|增加|降低|减少|改善|差异|不同|影响|相关|优于|非劣", text))
        threshold = bool(re.search(r"(?:>=|<=|≥|≤|>|<|by at least|at least|minimum|threshold|非劣界值|至少|不低于|不超过)\s*(?:of\s*)?\d", low))
        outcome_names = [name for name in outcomes if name and name.lower() in low]
        outcome = bool(outcome_names)
        missing = [] if null else [name for name, present in (
            ("comparison", comparator), ("direction_or_association", direction),
            ("decision_threshold", threshold), ("declared_outcome_name", outcome)) if not present]
        rows.append({"hypothesis_index": i - 1, "statement": text, "is_null": null,
                     "comparison": comparator, "direction_or_association": direction,
                     "decision_threshold": threshold, "outcome_names_matched": outcome_names,
                     "missing_elements": missing, "testable_by_conservative_check": null or not missing})
    return rows


def build_decision_rules(case: dict, hypotheses: list[str], variables: list[dict], ss: dict) -> list[dict]:
    """Create explicit, falsifiable decision gates without inventing thresholds."""
    alternatives = [h for h in hypotheses if not _is_null_hypothesis(h) and not h.startswith("TO CONFIRM")]
    nulls = [h for h in hypotheses if _is_null_hypothesis(h)]
    supplied = as_list(deep_get(case, "decision_rules", "decision_criteria",
                                  "acceptance_criteria", "success_criteria", default=[]))
    arms = [str(a) for a in as_list(deep_get(case, "arms", "groups", default=[]))]
    alpha = ss.get("alpha", 0.05)
    alpha_supplied = isinstance(deep_get(case, "sample_size", default={}), dict) and \
        deep_get(case, "sample_size", default={}).get("alpha") is not None
    rules = []

    if supplied:
        for i, raw in enumerate(supplied, start=1):
            rec = dict(raw) if isinstance(raw, dict) else {"criterion": str(raw)}
            hid = str(rec.get("hypothesis_id") or f"H{i:02d}")
            statement = rec.get("hypothesis") or (alternatives[i - 1] if i <= len(alternatives) else "TO CONFIRM")
            rules.append({
                "id": rec.get("id") or f"D{i:02d}",
                "hypothesis_id": hid,
                "hypothesis": statement,
                "null_hypotheses": nulls,
                "primary_contrast": rec.get("primary_contrast") or rec.get("contrast") or "TO CONFIRM",
                "statistical_gate": rec.get("statistical_gate") or rec.get("alpha") or alpha,
                "effect_gate": rec.get("effect_gate") or rec.get("threshold") or rec.get("criterion") or "TO CONFIRM",
                "analysis_model": rec.get("analysis_model") or rec.get("model") or "TO CONFIRM",
                "multiplicity": rec.get("multiplicity") or "TO CONFIRM if more than one primary contrast",
                "qc_gate": rec.get("qc_gate") or "All linked controls must meet their supplied acceptance limits; absent limits remain TO CONFIRM.",
                "decision": rec.get("decision") or "Support the hypothesis only when statistical, effect and QC gates all pass; control failure makes the run invalid, not evidence for the null.",
                "status": rec.get("status") or "input",
                "source": f"input:decision_rules[{i - 1}]",
            })
        return rules

    if not alternatives:
        return [{
            "id": "D01", "hypothesis_id": "H01",
            "hypothesis": "TO CONFIRM: directional comparison, outcome and effect threshold",
            "null_hypotheses": nulls,
            "primary_contrast": "TO CONFIRM", "statistical_gate": "TO CONFIRM",
            "effect_gate": "TO CONFIRM", "analysis_model": "TO CONFIRM",
            "multiplicity": "TO CONFIRM", "qc_gate": "TO CONFIRM",
            "decision": "No support/no-support decision is allowed until the hypothesis and acceptance gates are defined.",
            "status": "to_confirm", "source": "generated:missing_hypothesis",
        }]

    control_pattern = re.compile(r"control|vehicle|placebo|sham|untreated|reference|wild.?type|对照|溶剂|空白", re.I)
    for i, statement in enumerate(alternatives, start=1):
        if len(arms) == 2:
            # Put the intervention first and the reference second.  Reversing this
            # contrast would also reverse a directional increase/decrease claim.
            reference = next((a for a in arms if control_pattern.search(a)), arms[1])
            intervention = next((a for a in arms if a != reference), arms[0])
            contrast = f"{intervention} vs {reference}; confirm the estimand and direction for H{i:02d}"
        else:
            contrast = f"TO CONFIRM: select the arms and estimand for H{i:02d} before unblinding"
        rules.append({
            "id": f"D{i:02d}", "hypothesis_id": f"H{i:02d}", "hypothesis": statement,
            "null_hypotheses": nulls,
            "primary_contrast": contrast,
            "statistical_gate": {
                "alpha": alpha, "tails": ss.get("tails", 2),
                "alpha_source": "input:sample_size.alpha" if alpha_supplied else "planning_default:0.05; confirm before unblinding",
                "rule": "Use the prespecified primary test at alpha; a non-significant result is not proof of equivalence.",
            },
            "effect_gate": f"Use only the direction and minimum effect explicitly stated in H{i:02d}; do not infer an additional threshold.",
            "analysis_model": deep_get(case, "analysis_model", "statistical_model", default="TO CONFIRM"),
            "multiplicity": deep_get(case, "multiplicity", "multiplicity_correction",
                                     default=("not applicable: one primary contrast" if len(alternatives) == 1 else
                                              "TO CONFIRM: multiple primary contrasts require a multiplicity procedure")),
            "qc_gate": "Negative/vehicle and positive/reference controls must meet prespecified acceptance limits; if a limit is absent it remains TO CONFIRM. Failed controls invalidate the affected run.",
            "decision": "Claim support only if the primary contrast passes the statistical gate, the effect meets the stated direction/minimum, and QC passes. Otherwise report no support or an invalid run as applicable; do not claim equivalence from non-significance.",
            "status": "derived_from_input",
            "source": f"input:hypotheses + input:sample_size (D{i:02d})",
        })
    return rules


def build_design_ledger(case: dict, hypotheses: list[str], variables: list[dict], controls: list[dict],
                        ss: dict, steps: list[dict], risks: list[dict], decision_rules: list[dict]) -> dict:
    """Link hypothesis → variables → controls → n → steps → decision → risks."""
    indep = [v["name"] for v in variables if v.get("role") == "independent"]
    dep = [v["name"] for v in variables if v.get("role") == "dependent"]
    conf = [v["name"] for v in variables if v.get("role") == "confounder"]
    all_steps = [str(s.get("id")) for s in steps]
    measure_steps = [str(s.get("id")) for s in steps if re.search(
        r"measur|assay|read|detect|harvest|weigh|quantif|测量|检测|读取|称量",
        f"{s.get('phase', '')} {s.get('action', '')}", re.I)]
    analysis_steps = [str(s.get("id")) for s in steps if re.search(
        r"analys|statistic|分析|统计", f"{s.get('phase', '')} {s.get('action', '')}", re.I)]
    rows = []
    for rule in decision_rules:
        missing = []
        if not indep:
            missing.append("independent_variable")
        if not dep:
            missing.append("dependent_variable")
        if not controls:
            missing.append("controls")
        if ss.get("n_per_group") is None:
            missing.append("confirmed_sample_size")
        if not all_steps:
            missing.append("procedure_steps")
        if not measure_steps:
            missing.append("measurement_step")
        if rule.get("status") == "to_confirm":
            missing.append("decision_rule")
        rows.append({
            "hypothesis": {"id": rule.get("hypothesis_id"), "statement": rule.get("hypothesis"),
                           "null_statements": rule.get("null_hypotheses") or []},
            "variables": {"independent": indep, "dependent": dep, "confounders": conf},
            "controls": [{"type": c.get("type"), "purpose": c.get("purpose"),
                          "excludes": c.get("excludes"), "n": c.get("n"), "source": c.get("source")}
                         for c in controls],
            "sample": {"n_per_group": ss.get("n_per_group"), "total_n": ss.get("total_n"),
                       "status": ss.get("status"), "source": "sample_size.json"},
            "steps": {"all_ids": all_steps, "measurement_ids": measure_steps,
                      "analysis_ids": analysis_steps, "source": "steps.csv"},
            "decision_rule_id": rule.get("id"), "decision": rule,
            "risks": [{"failure_mode": r.get("failure_mode"), "trigger": r.get("detection"),
                       "stop_rule": r.get("stop_rule")} for r in risks],
            "trace_status": "partial" if missing else "linked",
            "missing_links": missing,
        })
    return {
        "schema_version": "design-ledger/v1",
        "chain": "hypothesis -> variables -> controls -> sample -> steps -> decision -> risks",
        "rows": rows,
        "complete": bool(rows) and all(r["trace_status"] == "linked" for r in rows),
        "source_policy": "Links are conservative mappings to the supplied protocol components; unresolved links stay explicit.",
    }


def _domain_values(variable: dict) -> list[str]:
    levels = variable.get("levels")
    if levels in (None, ""):
        return []
    if isinstance(levels, list):
        return [str(x).strip() for x in levels]
    return [x.strip() for x in str(levels).split(",") if x.strip()]


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def check_parameter_domain(variable: dict, value: Any) -> dict:
    levels = _domain_values(variable)
    if levels:
        numeric_levels = [_number(x) for x in levels]
        numeric_value = _number(value)
        if all(x is not None for x in numeric_levels) and numeric_value is not None:
            ok = any(abs(numeric_value - x) <= 1e-12 for x in numeric_levels if x is not None)
        else:
            ok = str(value).strip() in levels
        return {"ok": ok, "status": "within_levels" if ok else "outside_levels", "domain": levels}
    range_text = str(variable.get("range") or "").strip()
    if range_text:
        number = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
        match = re.match(rf"^\s*[\[\(]?\s*({number})\s*(?:\.\.|,|to|[-–—])\s*({number})",
                         range_text, re.I)
        value_num = _number(value)
        if match:
            lo, hi = sorted((_number(match.group(1)), _number(match.group(2))))
            if value_num is None:
                return {"ok": False, "status": "non_numeric_or_nonfinite_for_numeric_range",
                        "domain": {"min": lo, "max": hi, "raw": range_text}}
            ok = lo <= value_num <= hi
            return {"ok": ok, "status": "within_range" if ok else "outside_range",
                    "domain": {"min": lo, "max": hi, "raw": range_text}}
        return {"ok": None, "status": "domain_not_machine_readable", "domain": range_text}
    return {"ok": None, "status": "domain_to_confirm", "domain": None}


def _constraint_rows(case: dict) -> list[dict]:
    raw = deep_get(case, "constraints", "parameter_constraints", default=[])
    rows = []
    if isinstance(raw, dict) and not any(k in raw for k in ("type", "expression", "name", "constraint")):
        for name, value in raw.items():
            rows.append({"name": str(name), "definition": value, "source": "input:constraints"})
    else:
        for i, item in enumerate(as_list(raw)):
            if isinstance(item, dict):
                rows.append({**item, "source": item.get("source") or f"input:constraints[{i}]"})
            else:
                rows.append({"definition": item, "source": f"input:constraints[{i}]"})
    budget = deep_get(case, "budget", "budget_total", "max_cost", default=None)
    if budget is not None:
        rows.append({"name": "budget", "definition": budget, "source": "input:budget"})
    for row in rows:
        row["evaluation"] = ("budget evaluated separately; arithmetic affordability is reported"
                             if row.get("name") == "budget" else
                             "declared but not machine-evaluated; satisfaction remains TO CONFIRM")
    return rows


def review_requests(case: dict) -> list[dict]:
    """Normalize explicit reviewer/revision requests without confusing measurements."""
    raw = deep_get(case, "review_requests", "reviewer_feedback", "revision_feedback", default=[])
    rows = []
    for i, item in enumerate(as_list(raw), start=1):
        if isinstance(item, dict):
            rows.append({"id": str(item.get("id") or item.get("request_id") or f"R{i:02d}"),
                         "request": item.get("request") or item.get("comment") or item.get("text") or
                                    item.get("issue") or json.dumps(C.json_safe(item), ensure_ascii=False),
                         "source": item.get("source") or f"input:review_requests[{i - 1}]"})
        else:
            rows.append({"id": f"R{i:02d}", "request": str(item),
                         "source": f"input:review_requests[{i - 1}]"})
    return rows


def build_feedback_loop(case: dict, variables: list[dict], decision_rules: list[dict]) -> dict:
    """Validate BayBE-like flat/nested measurement rows for a later revision.

    No recommendation is fabricated: accepted measurements become revision
    evidence, while pending/failed/out-of-domain rows are excluded from updates.
    """
    parameters = [v for v in variables if v.get("role") == "independent"]
    targets = [v for v in variables if v.get("role") == "dependent"]
    measurement_names = ("measurements", "measurement_records", "observed_measurements", "feedback_measurements")
    raw = deep_get(case, *measurement_names, default=[])
    record_path = deep_find_path(case, measurement_names) or "/measurements"
    if isinstance(raw, dict) and isinstance(raw.get("records"), list):
        raw = raw["records"]
        record_path += "/records"
    records = as_list(raw)
    validations = []
    for i, record in enumerate(records):
        rec = record if isinstance(record, dict) else {"value": record}
        nested_p = rec.get("parameters") or rec.get("parameter_values") or {}
        nested_t = rec.get("targets") or rec.get("target_values") or {}
        p_values = {v["name"]: (nested_p.get(v["name"]) if isinstance(nested_p, dict) and v["name"] in nested_p
                                else rec.get(v["name"])) for v in parameters}
        t_values = {v["name"]: (nested_t.get(v["name"]) if isinstance(nested_t, dict) and v["name"] in nested_t
                                else rec.get(v["name"])) for v in targets}
        missing_parameters = [k for k, v in p_values.items() if v is None or v == ""]
        missing_targets = [k for k, v in t_values.items() if v is None or v == ""]
        invalid_parameters = [k for k, v in p_values.items()
                              if k not in missing_parameters and isinstance(v, (dict, list, bool))]
        invalid_targets = []
        for name, value in t_values.items():
            if name in missing_targets:
                continue
            # Dependent measurements must be finite numeric values unless the
            # response declares explicit categorical levels.  Pending/NaN/Inf are
            # not observations and must never enter a revision.
            categorical_levels = next((v.get("levels") for v in targets if v["name"] == name), None)
            if categorical_levels not in (None, "", []):
                if str(value).strip() not in _domain_values(next(v for v in targets if v["name"] == name)):
                    invalid_targets.append(name)
            elif _number(value) is None:
                invalid_targets.append(name)
        unit_errors = []
        units = rec.get("units") if isinstance(rec.get("units"), dict) else {}
        for variable in parameters + targets:
            declared = variable.get("unit")
            supplied = units.get(variable["name"])
            if supplied and declared and declared != "TO CONFIRM":
                if C.normalize_unit(str(supplied)) != C.normalize_unit(str(declared)):
                    unit_errors.append({"variable": variable["name"], "declared": declared, "supplied": supplied})
        domains = {v["name"]: check_parameter_domain(v, p_values.get(v["name"]))
                   for v in parameters if v["name"] not in missing_parameters}
        out_of_domain = [name for name, result in domains.items() if result["ok"] is False]
        for name in invalid_parameters:
            if name in domains:
                domains[name]["ok"] = False
                domains[name]["status"] = "invalid_parameter_value"
        out_of_domain = sorted(set(out_of_domain) | set(invalid_parameters))
        status = str(rec.get("status") or "").strip().lower()
        qc_failed = rec.get("qc_pass") is False or status in {
            "failed", "invalid", "qc_failed", "rejected", "pending", "planned", "not_run"
        }
        qc_unconfirmed = rec.get("qc_pass") is not True
        if rec.get("qc_pass") is False or status in {"failed", "invalid", "qc_failed", "rejected"}:
            qc_unconfirmed = False
        schema_errors = ([] if parameters else ["no_declared_parameters"]) + ([] if targets else ["no_declared_targets"])
        unresolved_domains = [name for name, result in domains.items() if result["ok"] is None]
        accepted = not (schema_errors or missing_parameters or missing_targets or invalid_targets or
                        unit_errors or out_of_domain or qc_failed or qc_unconfirmed)
        validations.append({
            "record_index": i, "source": f"input:case.json#{record_path}/{i}",
            "parameter_values": p_values, "target_values": t_values,
            "missing_parameters": missing_parameters, "missing_targets": missing_targets,
            "invalid_parameters": invalid_parameters, "invalid_targets": invalid_targets,
            "unit_errors": unit_errors, "schema_errors": schema_errors, "domain_checks": domains,
            "out_of_domain_parameters": out_of_domain,
            "unresolved_parameter_domains": unresolved_domains,
            "qc_failed": qc_failed, "qc_unconfirmed": qc_unconfirmed, "accepted_for_update": accepted,
            "raw_record": rec,
        })
    accepted_indices = [v["record_index"] for v in validations if v["accepted_for_update"]]
    rejected_indices = [v["record_index"] for v in validations if not v["accepted_for_update"]]
    if not records:
        state = "awaiting_measurements"
    elif accepted_indices and rejected_indices:
        state = "partial_measurement_acceptance"
    elif accepted_indices:
        state = "ready_for_revision"
    else:
        state = "measurement_errors"
    next_action = (
        "Review accepted measurements against the linked decision rules, then rerun --stage finalize with the records and a reasoned _revision envelope. "
        "Do not treat a measurement row as a new recommendation or as proof that a constraint is satisfied."
        if accepted_indices else
        "Record actual parameter values and target values with units and QC for each executed configuration; do not update from pending, failed, incomplete or out-of-domain rows."
    )
    return {
        "schema_version": "measurement-feedback/v1",
        "parameters": [{"name": v["name"], "unit": v.get("unit"),
                        "domain": v.get("levels") or v.get("range") or "TO CONFIRM",
                        "source": v.get("source") or "input:factors"} for v in parameters],
        "targets": [{"name": v["name"], "unit": v.get("unit"), "measurement": v.get("measurement"),
                     "direction": v.get("direction") or "TO CONFIRM",
                     "target": v.get("target") if v.get("target") is not None else "TO CONFIRM",
                     "source": v.get("source") or "input:response"} for v in targets],
        "constraints": _constraint_rows(case),
        "decision_rule_ids": [r.get("id") for r in decision_rules],
        "review_requests": review_requests(case),
        "loop": [
            "propose configurations only inside declared parameter domains and constraints",
            "execute the linked protocol steps and retain control/QC results",
            "record one flat or nested row per executed configuration with every parameter and target",
            "validate completeness, units, domains and QC; quarantine rejected rows",
            "use accepted rows as cited evidence in a reasoned finalize revision; re-run preflight before the next round",
        ],
        "records": validations,
        "record_count": len(records),
        "accepted_record_indices": accepted_indices,
        "rejected_record_indices": rejected_indices,
        "accepted_count": len(accepted_indices),
        "state": state,
        "next_action": next_action,
        "recommendation": {"status": "not_generated",
                           "reason": "No surrogate/optimizer is run implicitly. A BayBE adapter may consume the validated flat rows, but its recommendations require separate domain/constraint checks."},
        "input_format": {
            "flat": {"<parameter name>": "actual set value", "<target name>": "measured value",
                     "units": {"<variable name>": "optional explicit unit"}, "qc_pass": True},
            "nested": {"parameters": {"<parameter name>": "actual set value"},
                       "targets": {"<target name>": "measured value"}, "qc_pass": True},
        },
    }


def _pointer(token: Any) -> str:
    return str(token).replace("~", "~0").replace("/", "~1")


def diff_json(before: Any, after: Any, path: str = "") -> list[dict]:
    """Small deterministic JSON diff; list replacement is one auditable change."""
    if isinstance(before, dict) and isinstance(after, dict):
        changes = []
        for key in sorted(set(before) | set(after)):
            child = f"{path}/{_pointer(key)}"
            if key not in before:
                changes.append({"path": child, "operation": "added", "before": None, "after": after[key]})
            elif key not in after:
                changes.append({"path": child, "operation": "removed", "before": before[key], "after": None})
            else:
                changes.extend(diff_json(before[key], after[key], child))
        return changes
    if before != after:
        operation = "added" if before is None else "removed" if after is None else "changed"
        return [{"path": path or "/", "operation": operation, "before": before, "after": after}]
    return []


def extract_revision_metadata(override: dict) -> tuple[dict, dict]:
    """Return (case-only override, metadata); metadata is never merged into case."""
    body = copy.deepcopy(override)
    metadata = body.pop("_revision", None)
    if metadata is None:
        metadata = body.pop("revision_metadata", None)
    if metadata is None:
        metadata = {}
    if not isinstance(metadata, dict):
        metadata = {"reason": str(metadata)}
    return body, metadata


def build_revision(stage: str, base_case: dict, revised_case: dict, override: dict | None,
                   metadata: dict | None, before_summary: dict | None, after_summary: dict | None,
                   feedback: dict | None = None) -> dict:
    metadata = metadata or {}
    feedback = feedback or {}
    changes = diff_json(base_case, revised_case) if stage == "finalize" and override is not None else []
    reason = metadata.get("reason")
    evidence = as_list(metadata.get("evidence") or metadata.get("sources"))
    measurement_roots = {"measurements", "measurement_records", "observed_measurements", "feedback_measurements"}
    changed_roots = {c["path"].split("/")[1] if c["path"].startswith("/") and len(c["path"].split("/")) > 1 else c["path"]
                     for c in changes}
    if stage == "prepare":
        reason = "Baseline generated from the supplied case; no revision applied."
        evidence = [{"source": "input:case.json"}]
        scope_class = "baseline"
    elif changed_roots & {"objective", "goal", "research_goal", "aim", "hypotheses", "hypothesis",
                          "factors", "independent_variables", "variables", "interventions", "response",
                          "primary_response", "outcome", "outcomes", "arms", "groups", "constraints"}:
        scope_class = "estimand_or_domain_changed"
    elif changed_roots & measurement_roots:
        scope_class = "measurement_evidence_updated"
    elif changes:
        scope_class = "resource_or_procedure_only"
    else:
        scope_class = "no_input_change"
    supplied_scope = metadata.get("conclusion_scope") or metadata.get("conclusion_scope_impact")
    statement = supplied_scope or (
        "No conclusion broadening is inferred. Interpret any later result only within the revised hypotheses, arms, parameter domains and accepted measurement evidence."
    )
    evidence_complete = stage == "prepare" or not changes or bool(reason and evidence and supplied_scope)

    # A measurement diff is not itself evidence.  Every accepted row used in a
    # measurement revision needs an operator evidence locator (or an explicit
    # structured record index), and rejected rows cannot be silently accepted.
    measurement_changed = bool(changed_roots & measurement_roots)
    accepted_indices = list(feedback.get("accepted_record_indices") or [])
    rejected_indices = list(feedback.get("rejected_record_indices") or [])
    declared_indices = {int(x) for x in as_list(metadata.get("measurement_record_indices") or
                                                metadata.get("accepted_record_indices"))
                        if isinstance(x, int) and not isinstance(x, bool)}
    evidence_text = [json.dumps(C.json_safe(item), ensure_ascii=False).lower() for item in evidence]
    measurement_links = []
    for index in accepted_indices:
        linked = index in declared_indices or any(
            re.search(rf"(?:row\s*#?\s*{index}\b|/(?:measurements|measurement_records|observed_measurements|feedback_measurements)/{index}\b)",
                      text) for text in evidence_text)
        measurement_links.append({"record_index": index, "evidence_linked": linked})
    measurement_response_complete = (not measurement_changed or
                                     bool(accepted_indices) and not rejected_indices and
                                     all(item["evidence_linked"] for item in measurement_links))

    requests = feedback.get("review_requests") or []
    raw_responses = as_list(metadata.get("responses") or metadata.get("feedback_responses") or [])
    responses = [dict(r) if isinstance(r, dict) else {"action": str(r)} for r in raw_responses]
    changed_paths = {c.get("path") for c in changes}
    response_rows = []
    for request in requests:
        match = next((r for r in responses if str(r.get("request_id") or r.get("id")) == str(request.get("id"))), None)
        paths = set(id_list((match or {}).get("changed_paths")))
        path_match = bool(paths & changed_paths) or any(any(p == path or path.startswith(p + "/") for p in paths)
                                                        for path in changed_paths)
        no_change_explained = bool((match or {}).get("rationale")) and str((match or {}).get("disposition") or "").lower() in {
            "rejected", "deferred", "no_change", "not_applicable"
        }
        addressed = bool(match and (match.get("action") or match.get("response")) and (path_match or no_change_explained))
        response_rows.append({"request_id": request.get("id"), "addressed": addressed,
                              "matched_changed_paths": sorted(paths & changed_paths),
                              "response": match})
    review_response_complete = not requests or (stage == "finalize" and all(r["addressed"] for r in response_rows))
    feedback_response_complete = measurement_response_complete and review_response_complete
    return {
        "schema_version": "revision-log/v1",
        "stage": stage,
        "base_case_sha256": canonical_hash(base_case),
        "revised_case_sha256": canonical_hash(revised_case),
        "override_sha256": canonical_hash(override) if override is not None else None,
        "change_count": len(changes),
        "changes": changes,
        "reason": reason or ("TO CONFIRM: revision reason was not supplied" if changes else "No input change"),
        "evidence": evidence,
        "evidence_status": "complete" if evidence_complete else "reason_evidence_or_scope_missing",
        "evidence_complete": evidence_complete,
        "conclusion_scope_supplied": bool(supplied_scope) or stage == "prepare" or not changes,
        "conclusion_scope_class": scope_class,
        "conclusion_scope_impact": statement,
        "measurement_evidence_links": measurement_links,
        "measurement_response_complete": measurement_response_complete,
        "review_responses": response_rows,
        "review_response_complete": review_response_complete,
        "feedback_response_complete": feedback_response_complete,
        "feedback_response_status": "complete" if feedback_response_complete else "measurement_or_review_response_missing",
        "before_plan": before_summary or {},
        "after_plan": after_summary or {},
        "note": "Evidence entries are operator-supplied provenance, not independently verified measurements or approvals. No measured future response is inferred.",
    }


def revision_markdown(revision: dict) -> str:
    lines = ["# Revision evidence", "", f"- Stage: **{revision['stage']}**",
             f"- Changes: **{revision['change_count']}**",
             f"- Reason: {revision['reason']}",
             f"- Evidence status: **{revision['evidence_status']}**",
             f"- Feedback response: **{revision.get('feedback_response_status')}**",
             f"- Conclusion scope: **{revision['conclusion_scope_class']}** — {revision['conclusion_scope_impact']}",
             "", "Evidence supplied by the operator is provenance, not independent verification.", ""]
    if revision.get("evidence"):
        lines += ["## Evidence", ""]
        for item in revision["evidence"]:
            lines.append(f"- `{json.dumps(C.json_safe(item), ensure_ascii=False, sort_keys=True)}`")
        lines.append("")
    lines += ["## Input diff", "", "| Path | Operation | Before | After |", "|---|---|---|---|"]
    if not revision.get("changes"):
        lines.append("| - | no input change | - | - |")
    for change in revision.get("changes") or []:
        before = json.dumps(C.json_safe(change.get("before")), ensure_ascii=False, sort_keys=True)
        after = json.dumps(C.json_safe(change.get("after")), ensure_ascii=False, sort_keys=True)
        lines.append(f"| `{change['path']}` | {change['operation']} | `{before}` | `{after}` |")
    lines += ["", "## Plan impact", "",
              f"- Before: `{json.dumps(C.json_safe(revision.get('before_plan') or {}), ensure_ascii=False, sort_keys=True)}`",
              f"- After: `{json.dumps(C.json_safe(revision.get('after_plan') or {}), ensure_ascii=False, sort_keys=True)}`", ""]
    return "\n".join(lines)


def _automation_spec(case: dict, steps: list[dict]) -> dict:
    raw = deep_get(case, "automation", "opentrons", "robot_protocol", default=None)
    automated_steps = [s for s in steps if s.get("automation") not in (None, "", {}, [])]
    required = raw not in (None, "", {}, []) or bool(automated_steps)
    if isinstance(raw, dict):
        spec = dict(raw)
    elif raw not in (None, ""):
        spec = {"platform": str(raw)}
    else:
        spec = {}
    spec["required"] = required
    spec["automated_step_ids"] = [s.get("id") for s in automated_steps]
    spec.setdefault("platform", "opentrons" if required else None)
    return spec


def verify_simulation_evidence(simulation: dict | None) -> dict:
    if not isinstance(simulation, dict):
        return {"verified": False, "reason": "no simulation record", "status": "missing"}
    status = simulation.get("status") or "unknown"
    if status != "passed":
        return {"verified": False, "reason": f"simulation status is {status}", "status": status}
    protocol_hash = simulation.get("protocol_sha256")
    runlog_hash = simulation.get("runlog_sha256")
    if not protocol_hash or not runlog_hash:
        return {"verified": False, "reason": "passed record lacks protocol/runlog hashes", "status": status}
    protocol_path = simulation.get("protocol_path")
    runlog_path = simulation.get("runlog_path")
    if not protocol_path or not Path(protocol_path).is_file():
        return {"verified": False, "reason": "simulated protocol file is missing", "status": status}
    if C.sha256_file(protocol_path) != protocol_hash:
        return {"verified": False, "reason": "protocol hash differs from simulated file", "status": status}
    if not runlog_path or not Path(runlog_path).is_file():
        return {"verified": False, "reason": "simulation runlog is missing", "status": status}
    if C.sha256_file(runlog_path) != runlog_hash:
        return {"verified": False, "reason": "runlog hash mismatch", "status": status}
    return {"verified": True, "reason": "passed status and protocol/runlog hashes verified", "status": status}


def build_preflight(case: dict, hypotheses: list[str], variables: list[dict], controls: list[dict],
                    ss: dict, steps: list[dict], timeline: dict, risks: list[dict], safety: dict, candidates: list[dict],
                    decision_rules: list[dict], feedback: dict, revision: dict,
                    simulation: dict | None, templated: bool) -> dict:
    checks = []

    def add(check_id: str, ok: bool, message: str, severity: str = "error",
            blocking: bool = True, locator: str = "") -> None:
        checks.append({"id": check_id, "ok": bool(ok), "severity": severity,
                       "blocking_execution": bool(blocking and not ok), "message": message,
                       "locator": locator})

    add("objective-present", bool(deep_get(case, "objective", "goal", "research_goal", "aim", default=None)),
        "Research objective is present." if deep_get(case, "objective", "goal", "research_goal", "aim", default=None)
        else "No structured objective field; confirm that task text is the intended objective.", "warning", True, "case.json#/objective")
    hypothesis_assessments = assess_hypotheses(hypotheses, variables)
    hypothesis_gaps = {f"H{row['hypothesis_index'] + 1:02d}": row["missing_elements"]
                       for row in hypothesis_assessments if row["missing_elements"]}
    hypothesis_ok = bool(hypotheses) and not any(h.startswith("TO CONFIRM") for h in hypotheses) and not hypothesis_gaps
    add("hypothesis-testable", hypothesis_ok,
        "Hypotheses contain comparator, direction/association, threshold and a declared outcome name." if hypothesis_ok
        else f"Hypothesis elements requiring clarification: {hypothesis_gaps or 'no testable hypothesis supplied'}",
        "warning", True, "design_ledger.json")
    bad_vars = [v.get("name") for v in variables if v.get("status") != "defined" or
                v.get("unit") in (None, "", "TO CONFIRM") or v.get("measurement") in (None, "", "TO CONFIRM")]
    add("variables-operational", not bad_vars,
        "All variables have operational definitions, units and measurements." if not bad_vars
        else f"Variables requiring operational definition/unit/measurement: {bad_vars}", "warning", True, "variables.csv")
    missing_domains = [v.get("name") for v in variables if v.get("role") == "independent" and not (v.get("range") or v.get("levels"))]
    add("parameter-domains", not missing_domains,
        "Every independent parameter has a declared finite domain." if not missing_domains
        else f"Independent parameters without a finite domain: {missing_domains}", "warning", True, "variables.csv")
    control_gaps = [c.get("type") for c in controls if c.get("source") == "to_confirm" or
                    c.get("status") in {"to_confirm", "not_used_requires_justification"}]
    add("controls-confirmed", not control_gaps,
        "Negative/positive controls and randomization/blocking/blinding have supplied, non-contradictory sources." if not control_gaps
        else f"Controls proposed, absent, or requiring justification: {control_gaps}", "warning", True, "controls.csv")
    add("sample-size-inputs-valid", ss.get("status") != "input_error",
        "Sample-size inputs are finite and within their mathematical domains." if ss.get("status") != "input_error"
        else f"Invalid sample-size inputs: {ss.get('errors')}", "error", True, "sample_size.json")
    add("sample-size-resolved", ss.get("n_per_group") is not None,
        f"n/group={ss.get('n_per_group')}, total_n={ss.get('total_n')}." if ss.get("n_per_group") is not None
        else "Only a sensitivity grid or invalid inputs are available; select and justify n before execution.",
        "warning", True, "sample_size.json")
    unresolved_rule_fields = {r.get("id"): [key for key in ("primary_contrast", "statistical_gate", "effect_gate",
                                                             "analysis_model", "multiplicity", "qc_gate")
                                            if _unresolved(r.get(key))]
                              for r in decision_rules}
    unresolved_rule_fields = {key: value for key, value in unresolved_rule_fields.items() if value}
    rules_ok = bool(decision_rules) and all(r.get("status") != "to_confirm" for r in decision_rules) and not unresolved_rule_fields
    add("decision-rules-defined", rules_ok,
        "Primary contrast, statistical/effect/QC gates and invalid-run semantics are explicit." if rules_ok
        else f"Decision fields requiring confirmation: {unresolved_rule_fields or 'no executable decision rule'}",
        "warning", True, "design_ledger.json")

    graph = analyze_step_graph(steps)
    add("step-ids-unique", not graph["duplicate_ids"],
        "Step IDs are unique." if not graph["duplicate_ids"] else f"Duplicate step IDs: {graph['duplicate_ids']}", "error", True, "steps.csv")
    add("dependencies-exist", not graph["missing_dependencies"],
        "All dependency IDs exist." if not graph["missing_dependencies"] else f"Unknown dependencies: {graph['missing_dependencies']}", "error", True, "steps.csv")
    add("timeline-acyclic", graph["acyclic"],
        "The dependency graph is acyclic." if graph["acyclic"] else f"Dependency cycles: {graph['cycles']}", "error", True, "timeline.json")
    add("procedure-not-template", not templated,
        "Procedure steps came from the input." if not templated else "Generic steps are planning placeholders and require SOP replacement.", "warning", True, "steps.csv")
    missing_duration = [s.get("id") for s in steps if s.get("duration_min") is None]
    add("step-durations", not missing_duration,
        "Every step has an explicit duration (zero is preserved where declared)." if not missing_duration
        else f"Steps without durations; timing is not fully schedulable: {missing_duration}", "warning", True, "steps.csv")
    negative_timing = [s.get("id") for s in steps if (s.get("duration_min") is not None and s.get("duration_min") < 0) or
                       (s.get("wait_days") is not None and s.get("wait_days") < 0)]
    add("step-time-domain", not negative_timing,
        "Durations and waits are non-negative and use declared units." if not negative_timing
        else f"Negative duration/wait values are invalid: {negative_timing}", "error", True, "steps.csv")
    timing_issues = [s.get("id") for s in steps if s.get("timing_error")]
    add("step-time-units", not timing_issues,
        "Step time values were parsed without silently changing units." if not timing_issues
        else f"Steps with invalid/ambiguous time values: {[(s.get('id'), s.get('timing_error')) for s in steps if s.get('timing_error')]}",
        "error", True, "steps.csv")
    missing_parameters = [s.get("id") for s in steps if s.get("phase") not in {"approval", "wait", "analysis"}
                          and s.get("parameters") in (None, "", {}, [])]
    add("step-parameters-explicit", not missing_parameters,
        "Every execution/measurement step has explicit parameters." if not missing_parameters
        else f"Steps needing explicit parameter values/ranges and units: {missing_parameters}", "warning", True, "steps.csv")
    missing_binding = [s.get("id") for s in steps if re.search(r"intervention|measurement|measure|prep", str(s.get("phase") or ""), re.I)
                       and not (s.get("equipment") or s.get("materials"))]
    add("step-resource-binding", not missing_binding,
        "Preparation/intervention/measurement steps name equipment or materials." if not missing_binding
        else f"Steps without equipment/material bindings: {missing_binding}", "warning", True, "steps.csv")
    risk_gaps = {r.get("failure_mode"): [field for field in ("likelihood", "impact", "detection", "mitigation", "stop_rule", "alternative_path")
                                        if not r.get(field) or "to_confirm" in str(r.get(field)).lower()]
                 for r in risks}
    risk_gaps = {name: fields for name, fields in risk_gaps.items() if fields}
    add("risk-response-complete", bool(risks) and not risk_gaps,
        "Every failure mode has likelihood/impact, detection, mitigation, stop and alternative path." if risks and not risk_gaps
        else f"Risk entries requiring assessment or an alternative path: {risk_gaps}", "warning", True, "risks.csv")
    unavailable = sorted({resource for c in candidates for resource in c.get("unavailable_resources") or []})
    add("resource-availability", not unavailable,
        "No explicitly unavailable required material/equipment was supplied." if not unavailable
        else f"Required resources are explicitly unavailable; revise or confirm substitutes: {unavailable}",
        "warning", True, "candidates.csv")

    sds_missing = safety.get("sds_missing") or []
    add("hazards-and-sds", bool(safety.get("hazards")) and not sds_missing,
        "Hazard inventory and SDS references are present." if safety.get("hazards") and not sds_missing
        else f"Hazard inventory missing or SDS unresolved: {sds_missing or 'no hazards supplied'}", "warning", True, "safety.json")
    if safety.get("human_material_involved") or safety.get("animal_involved") or safety.get("ethics_required"):
        approved = (str(safety.get("approval_status") or "").lower() in {"approved", "current", "valid"} and
                    bool(safety.get("approval_id")) and
                    (not safety.get("human_material_involved") or str(safety.get("consent") or "").upper() != "TO CONFIRM"))
        add("ethics-current", approved,
            "Ethics approval status/ID and any required consent are present." if approved else "Current ethics approval/ID and any required consent are blocking confirmations.", "warning", True, "safety.json")

    rejected = feedback.get("rejected_record_indices") or []
    add("measurement-rows-valid", not rejected,
        f"Accepted {feedback.get('accepted_count', 0)} supplied measurement row(s); none were rejected." if not rejected
        else f"Rejected measurement row indices: {rejected}; inspect missing fields, units, domains and QC.", "error", True, "feedback_loop.json")
    unresolved = sorted({name for row in feedback.get("records") or [] if row.get("accepted_for_update")
                         for name in row.get("unresolved_parameter_domains") or []})
    add("feedback-domains-resolved", not unresolved,
        "Accepted measurement rows have machine-checkable parameter domains." if not unresolved
        else f"Accepted rows with unresolved parameter domains require expert review: {unresolved}", "warning", True, "feedback_loop.json")

    revision_ok = revision.get("evidence_complete", False)
    add("revision-evidence", revision_ok,
        "Revision reason, evidence and an explicit conclusion-scope impact are recorded." if revision_ok
        else "Finalize changed inputs without reason, evidence or explicit conclusion scope; complete the _revision envelope.",
        "warning", True, "revision_log.json")
    feedback_revision_ok = revision.get("feedback_response_complete", False)
    add("revision-responds-to-feedback", feedback_revision_ok,
        "Measurement evidence links and every explicit review request have an auditable response." if feedback_revision_ok
        else "Revision does not link every accepted measurement to evidence or does not disposition every review request.",
        "warning", True, "revision_log.json")
    unresolved_constraints = [c.get("name") or c.get("definition") for c in feedback.get("constraints") or []
                              if c.get("name") != "budget"]
    add("constraints-resolved", not unresolved_constraints,
        "No unevaluated non-budget constraint remains." if not unresolved_constraints
        else f"Declared constraints are not machine-evaluated and require expert confirmation: {unresolved_constraints}",
        "warning", True, "feedback_loop.json")
    cost_gaps = sorted({issue for c in candidates for issue in c.get("cost_issues") or []})
    add("candidate-cost-inputs", not cost_gaps,
        "Candidate costs include all required quantity/price/booking inputs in one currency." if not cost_gaps
        else f"Cost totals are unknown or partial; known subtotals are not affordability claims: {cost_gaps}",
        "warning", True, "candidates.csv")
    deadline_gaps = [c.get("version") for c in candidates if c.get("within_deadline") is False]
    add("candidate-deadlines", not deadline_gaps,
        "No candidate exceeds the supplied duration limit." if not deadline_gaps
        else f"Candidates exceeding the supplied duration limit: {deadline_gaps}", "warning", True, "candidates.csv")

    automation = _automation_spec(case, steps)
    sim_check = verify_simulation_evidence(simulation)
    automation["simulation_status"] = sim_check["status"]
    automation["simulation_evidence_verified"] = sim_check["verified"]
    automation["simulation_verification_note"] = sim_check["reason"]
    if automation["required"]:
        severity = "error" if sim_check["status"] in {"failed", "error"} else "warning"
        add("opentrons-simulation", sim_check["verified"],
            sim_check["reason"] if sim_check["verified"] else
            f"Opentrons automation requires a passed, hash-linked offline simulation before execution: {sim_check['reason']}",
            severity, True, "work/opentrons_simulation.json")
        unstructured = [s.get("id") for s in steps if s.get("id") in automation["automated_step_ids"]
                        and s.get("parameters") in (None, "", {}, [])]
        add("automation-steps-explicit", not unstructured,
            "Automated steps carry structured parameters." if not unstructured
            else f"Automated steps lack structured volume/source/destination/instrument parameters: {unstructured}", "warning", True, "steps.csv")

    errors = [c for c in checks if not c["ok"] and c["severity"] == "error"]
    warnings = [c for c in checks if not c["ok"] and c["severity"] == "warning"]
    blockers = [c["id"] for c in checks if c["blocking_execution"]]
    status = "fail" if errors else "pass_with_confirmations" if warnings else "pass"
    return {
        "schema_version": "structured-preflight/v1",
        "status": status, "ok": not errors,
        "error_count": len(errors), "open_confirmation_count": len(warnings),
        "open_execution_blockers": blockers,
        "checks": checks,
        "hypothesis_assessments": hypothesis_assessments,
        "automation": automation,
        "simulation_evidence": simulation,
        "execution_ready": False,
        "note": "A passing structural preflight is not safety/ethics approval, equipment booking or authorization to execute. Execution remains disabled in this planning Skill.",
    }


def preflight_markdown(preflight: dict) -> str:
    lines = ["# Structured preflight", "", f"**{preflight['status']}** — {preflight['error_count']} structural error(s), "
             f"{preflight['open_confirmation_count']} open confirmation(s).", "",
             "Execution remains disabled; this is not safety/ethics approval or a hardware run.", "",
             "| Check | Result | Severity | Blocking | Message |", "|---|---|---|---|---|"]
    for check in preflight["checks"]:
        lines.append(f"| {check['id']} | {'PASS' if check['ok'] else 'OPEN'} | {check['severity']} | "
                     f"{'yes' if check['blocking_execution'] else 'no'} | {check['message']} |")
    lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# candidate provenance, risks/alternatives, exceptions/uncertainties
# --------------------------------------------------------------------------- #

CANDIDATE_PROVENANCE_PARAMETERS = (
    "n_per_group_per_batch", "arms", "batches", "total_n", "power", "duration_days",
    "known_cost_subtotal", "cost_known", "within_budget", "within_deadline",
    "information_score", "recommended",
)


def build_candidate_provenance(case: dict, candidates: list[dict], ss: dict, budget: float | None) -> list[dict]:
    """One re-checkable row per candidate parameter: value, basis, source and status.

    This is a lookup layer, not a new calculation: every value is copied from the
    candidate/sample-size outputs and points back to the artifact that owns it.
    """
    declared_arms = as_list(deep_get(case, "arms", "groups", default=[]))
    rows: list[dict] = []
    target_power = ss.get("power")
    for cand in candidates:
        version = cand.get("version")
        n = cand.get("n_per_group")
        n_status = "computed" if n is not None else "to_confirm"
        if n is None:
            n_basis = "sample-size inputs do not resolve n/group; candidate allocation remains TO CONFIRM"
        elif version == "V3":
            n_basis = f"ceil(1.5 * sample_size.json n_per_group) = ceil(1.5 * {ss.get('n_per_group')}) = {n}"
        else:
            n_basis = "sample_size.json n_per_group used unchanged for this version"
        rows.append({"version": version, "parameter": "n_per_group_per_batch", "value": n,
                     "unit": "per group per batch", "basis": n_basis,
                     "source": "sample_size.json#/n_per_group + candidates.csv",
                     "status": n_status, "recheck": "validate.py sample-size-arithmetic and cand-total"})
        rows.append({"version": version, "parameter": "arms", "value": cand.get("arms"), "unit": "arms",
                     "basis": (f"count of declared primary arms ({len(declared_arms)} in case.json)"
                               if declared_arms else "two-arm planning assumption; case.json#/arms is absent"),
                     "source": "case.json#/arms" if declared_arms else "default:two-arm-assumption",
                     "status": "input" if declared_arms else "assumption",
                     "recheck": "compare with case.json arms list"})
        rows.append({"version": version, "parameter": "batches", "value": cand.get("batches"), "unit": "independent batches",
                     "basis": f"fixed design choice for {version}: {cand.get('batches')} independent batch(es)",
                     "source": "candidates.csv#/batches", "status": "design_choice",
                     "recheck": "confirm batch scheduling and shared-resource calendar"})
        total_basis = (f"n_per_group * arms * batches = {n} * {cand.get('arms')} * {cand.get('batches')} = {cand.get('total_n')}"
                       if cand.get("total_n") is not None else "n_per_group is unresolved; total_n remains TO CONFIRM")
        rows.append({"version": version, "parameter": "total_n", "value": cand.get("total_n"), "unit": "samples",
                     "basis": total_basis, "source": "candidates.csv#/total_n",
                     "status": "computed" if cand.get("total_n") is not None else "to_confirm",
                     "recheck": "validate.py cand-total"})
        if cand.get("power") is None:
            power_basis = f"not calculable from supplied sample-size method/inputs (method={ss.get('method')})"
            power_status = "not_calculable"
        else:
            power_basis = (f"{cand.get('power_basis')}; method={ss.get('method')}, alpha={ss.get('alpha')}, "
                           f"tails={ss.get('tails')}, target_power={target_power}")
            power_status = "computed"
        rows.append({"version": version, "parameter": "power", "value": cand.get("power"), "unit": "probability",
                     "basis": power_basis, "source": "sample_size.json#/inputs + candidates.csv#/power",
                     "status": power_status, "recheck": "validate.py cand-power and sample-size-arithmetic"})
        duration_basis = "longest path through the dependency DAG with per-sample workload multiplied by total_n"
        if "lower_bound" in str(cand.get("duration_status") or ""):
            duration_basis += "; lower bound only because batch repetition and shared-resource calendar are not confirmed"
        rows.append({"version": version, "parameter": "duration_days", "value": cand.get("duration_days"),
                     "unit": "working days", "basis": duration_basis,
                     "source": "timeline.json#/duration_days + candidates.csv#/duration_days",
                     "status": cand.get("duration_status") or ("computed" if cand.get("duration_days") is not None else "to_confirm"),
                     "recheck": "validate.py duration-arithmetic"})
        cost_status = cand.get("cost_status") or ""
        rows.append({"version": version, "parameter": "known_cost_subtotal", "value": cand.get("known_cost_subtotal"),
                     "unit": cand.get("cost_currency") or "currency unspecified",
                     "basis": "fixed material subtotal + equipment subtotal + per-sample unit cost * total_n; only supplied inputs are summed",
                     "source": "materials.csv + equipment.csv + candidates.csv#/known_cost_subtotal",
                     "status": "partial_unknown_resource_inputs" if cost_status != "known" else "computed",
                     "recheck": "validate.py candidate cost arithmetic and cost-input issues"})
        rows.append({"version": version, "parameter": "cost_known", "value": cand.get("cost_known"),
                     "unit": cand.get("cost_currency") or "currency unspecified",
                     "basis": "null unless every required quantity, price, currency and total_n is known",
                     "source": "candidates.csv#/cost_known + cost_status",
                     "status": "known" if cand.get("cost_known") is not None else "partial",
                     "recheck": "inspect candidates.csv cost_issues and unknown_cost_items"})
        budget_note = "budget absent" if budget is None else f"budget={budget}"
        cost_note = "cost total unknown" if cand.get("cost_known") is None else f"known cost={cand.get('cost_known')}"
        rows.append({"version": version, "parameter": "within_budget", "value": cand.get("within_budget"),
                     "unit": "boolean", "basis": f"known total <= budget ({budget_note}; {cost_note})",
                     "source": "case.json#/budget + candidates.csv#/within_budget",
                     "status": "computed" if cand.get("within_budget") is not None else "to_confirm",
                     "recheck": "recompute after closing missing cost inputs"})
        deadline = cand.get("deadline_days")
        deadline_note = "deadline absent" if deadline is None else f"deadline={deadline}"
        rows.append({"version": version, "parameter": "within_deadline", "value": cand.get("within_deadline"),
                     "unit": "boolean", "basis": f"duration_days compared with supplied deadline ({deadline_note})",
                     "source": "case.json#/max_duration_days + candidates.csv#/within_deadline",
                     "status": "computed" if cand.get("within_deadline") is not None else "to_confirm",
                     "recheck": "confirm batch calendar and shared-resource bookings"})
        rows.append({"version": version, "parameter": "information_score", "value": cand.get("information_score"),
                     "unit": "heuristic score", "basis": "deterministic planning heuristic assigned by version; not a measured information gain",
                     "source": "candidates.csv#/information_score", "status": "heuristic",
                     "recheck": "compare stated design choice, not an empirical effect"})
        rows.append({"version": version, "parameter": "recommended", "value": bool(cand.get("recommended")),
                     "unit": "boolean", "basis": cand.get("recommendation_basis") or "",
                     "source": "candidates.csv#/recommended",
                     "status": "deterministic_recommendation",
                     "recheck": "validate.py one-recommended and constraint-filter review"})
    return rows


def build_risks_and_alternatives(risks: list[dict], candidates: list[dict], rec: str) -> dict:
    """Separate the risk register from its fallback paths and plan-level fallbacks."""
    fallback_plan = "V1" if rec == "V2" else rec
    alternatives = []
    enriched_risks = []
    for index, risk in enumerate(risks, start=1):
        alternative = risk.get("alternative_path")
        defined = alternative not in (None, "", "to_confirm", "TO CONFIRM") and not str(alternative).startswith("TO CONFIRM")
        gaps = [field for field in ("likelihood", "impact", "detection", "mitigation", "stop_rule", "alternative_path")
                if not risk.get(field) or "to_confirm" in str(risk.get(field)).lower()]
        enriched = dict(risk)
        enriched["assessment_status"] = "complete" if not gaps else "partial"
        enriched["assessment_gaps"] = gaps
        enriched["alternative_id"] = f"ALT-{index:02d}"
        enriched_risks.append(enriched)
        alternatives.append({"id": f"ALT-{index:02d}", "failure_mode": risk.get("failure_mode"),
                             "detection_trigger": risk.get("detection"),
                             "stop_rule": risk.get("stop_rule"),
                             "alternative_path": alternative if defined else "TO CONFIRM",
                             "fallback_version": fallback_plan if rec == "V2" else rec,
                             "status": "defined" if defined else "to_confirm",
                             "source": risk.get("source") or "risks.csv"})
    plan_fallbacks = []
    for cand in candidates:
        if cand.get("version") == rec:
            continue
        plan_fallbacks.append({"from_version": rec, "to_version": cand.get("version"),
                               "condition": "use only if the recommended plan fails a stated budget, power, resource, deadline or QC gate, or an accepted stop rule fires",
                               "basis": "lower-information planning alternative; re-run preflight and record reasoned revision evidence",
                               "status": "planning_only"})
    gaps = {r["failure_mode"]: r["assessment_gaps"] for r in enriched_risks if r["assessment_gaps"]}
    return {
        "schema_version": "risks-alternatives/v1",
        "risk_count": len(enriched_risks),
        "alternative_count": len(alternatives),
        "complete": bool(enriched_risks) and not gaps,
        "risks": enriched_risks,
        "alternatives": alternatives,
        "plan_fallbacks": plan_fallbacks,
        "recommended_version": rec,
        "assessment_gaps": gaps,
        "note": "Risk likelihood/impact and alternative paths are planning judgements, not measured probabilities, approvals or bookings.",
        "execution_ready": False,
    }


def build_exceptions_and_uncertainties(case: dict, hypotheses: list[str], assumptions: list[dict],
                                       mat_issues: list[dict], ss: dict, timeline: dict, safety: dict,
                                       candidates: list[dict], feedback: dict, revision: dict,
                                       preflight: dict, simulation_error: str | None,
                                       contract_compliance: dict | None, templated: bool,
                                       budget: float | None) -> dict:
    """Keep structural/input exceptions, open uncertainties and missing inputs in
    three separate lists instead of one mixed prose bucket."""
    exceptions: list[dict] = []
    uncertainties: list[dict] = []
    missing: list[dict] = []

    def add_exception(kind: str, code: str, source: str, locator: str, message: str,
                      blocking: bool = True, remediation: str = "") -> None:
        exceptions.append({"id": f"EX-{len(exceptions) + 1:02d}", "kind": kind, "code": code,
                           "source": source, "locator": locator, "message": message,
                           "blocking_execution": bool(blocking), "status": "open",
                           "remediation": remediation or "correct the input/artifact and rerun run.py and validate.py"})

    def add_uncertainty(kind: str, item: str, statement: str, source: str,
                        impact: str = "", blocking: bool = False) -> None:
        uncertainties.append({"id": f"U-{len(uncertainties) + 1:02d}", "kind": kind, "item": item,
                              "statement": statement, "source": source, "impact": impact,
                              "blocking_execution": bool(blocking), "status": "open"})

    def add_missing(item: str, field: str, source: str, reason: str) -> None:
        missing.append({"id": f"M-{len(missing) + 1:02d}", "item": item, "field": field,
                        "source": source, "reason": reason, "status": "missing",
                        "resolution": "supply the input, mark not applicable, or retain as an explicit confirmation"})

    for check in preflight.get("checks") or []:
        if not check.get("ok") and check.get("severity") == "error":
            add_exception("structural_preflight_error", check.get("id"), check.get("locator") or "preflight.json",
                          check.get("locator") or "", check.get("message") or "",
                          bool(check.get("blocking_execution")),
                          "fix the structural input/artifact and rerun preflight and validate.py")
    if ss.get("status") == "input_error":
        for index, error in enumerate(ss.get("errors") or []):
            add_exception("sample_size_input_error", "sample-size-inputs-valid", "sample_size.json",
                          f"errors[{index}]", str(error), True,
                          "supply finite numeric scalars within their mathematical domains")
    rejected = feedback.get("rejected_record_indices") or []
    records = feedback.get("records") or []
    index_to_record = {r.get("record_index"): r for r in records}
    for index in rejected:
        row = index_to_record.get(index) or {}
        reasons = []
        for key in ("schema_errors", "missing_parameters", "missing_targets", "invalid_parameters",
                    "invalid_targets", "unit_errors", "out_of_domain_parameters", "qc_failed"):
            if row.get(key):
                reasons.append(f"{key}={row.get(key)}")
        add_exception("rejected_measurement", "measurement-rows-valid", "feedback_loop.json",
                      f"records[{index}]", "; ".join(reasons) or "measurement row failed validation",
                      True, "supply a complete, QC-passed, unit/domain-compatible row before using it as revision evidence")
    if not revision.get("evidence_complete"):
        add_exception("revision_evidence_incomplete", "revision-evidence", "revision_log.json", "/_revision",
                      "finalize changed inputs without complete reason, evidence or explicit conclusion scope",
                      True, "complete the _revision envelope and rerun finalize")
    if not revision.get("feedback_response_complete"):
        add_exception("revision_feedback_unlinked", "revision-responds-to-feedback", "revision_log.json",
                      "/measurements or /review_requests",
                      "accepted measurement rows or explicit review requests lack an auditable response",
                      True, "link each accepted row to operator evidence and answer each review request")
    simulation_codes = {c.get("id") for c in preflight.get("checks") or [] if not c.get("ok")}
    automation = preflight.get("automation") or {}
    if simulation_error and "opentrons-simulation" not in simulation_codes:
        add_exception("simulation_error", "simulation-evidence", "work/opentrons_simulation.json", "",
                      simulation_error, True, "regenerate honest simulation evidence; never claim a pass")
    if automation.get("required") and not automation.get("simulation_evidence_verified") and \
            "opentrons-simulation" not in simulation_codes:
        add_exception("simulation_not_verified", "opentrons-simulation", "work/opentrons_simulation.json", "",
                      automation.get("simulation_verification_note") or "simulation evidence is not verified",
                      True, "run the offline simulation adapter and verify protocol/runlog hashes")
    if contract_compliance:
        for field in contract_compliance.get("unmapped") or []:
            add_exception("output_contract_unmapped", "output-contract", "result.json",
                          f"output_contract/{field}", f"declared output_contract field is absent: {field}",
                          True, "map the declared contract field to a real result payload")
        for error in contract_compliance.get("type_errors") or []:
            add_exception("output_contract_type_error", "output-contract", "result.json",
                          f"output_contract/{error.get('field')}",
                          f"contract field {error.get('field')} has wrong type/value: expected {error.get('expected')!r}, got {error.get('actual')!r}",
                          True, "deliver the declared type from the actual computed value")

    for check in preflight.get("checks") or []:
        if not check.get("ok") and check.get("severity") == "warning":
            add_uncertainty("open_execution_confirmation", check.get("id"), check.get("message") or "",
                            check.get("locator") or "preflight.json",
                            "blocks execution until confirmed", bool(check.get("blocking_execution")))
    for row in assumptions:
        if row.get("kind") == "to_confirm":
            add_uncertainty("to_confirm_item", row.get("item") or "", f"{row.get('item')} is not confirmed: {row.get('value')}",
                            row.get("source") or "assumptions.csv", row.get("impact") or "",
                            "included in blocking_confirmations")
    if hypotheses and all(str(h).startswith("TO CONFIRM") for h in hypotheses):
        add_uncertainty("missing_hypothesis", "hypotheses",
                        "No testable hypothesis was supplied; direction and threshold remain TO CONFIRM.",
                        "assumptions.csv", "the primary contrast is undefined", True)
    if ss.get("status") == "assumption_grid":
        add_uncertainty("sample_size_grid", "sample_size",
                        "No effect size/SD was supplied; sample size is a 3x3 sensitivity grid, not a single answer.",
                        "sample_size.json", "n/group and power are unresolved", True)
    if templated:
        add_uncertainty("template_procedure", "steps",
                        "No procedure steps were supplied; the step list is a generic phase template and must be replaced with the lab SOP.",
                        "steps.csv", "durations, parameters and resource bindings are placeholders", True)
    if safety.get("approval_open"):
        add_uncertainty("ethics_confirmation", "ethics.approval",
                        "Current ethics approval/ID and any required consent remain a blocking confirmation.",
                        "safety.json", "execution is not authorized", True)
    if not safety.get("hazards"):
        add_uncertainty("safety_inventory_missing", "hazards",
                        "No hazard/SDS inventory was supplied; safety review is incomplete.",
                        "safety.json", "PPE, waste and first-aid handling cannot be verified", True)
    if budget is None:
        add_uncertainty("budget_missing", "budget",
                        "No budget was supplied; affordability is unknown.", "case.json#/budget",
                        "within_budget is null for every candidate", False)
    if timeline.get("duration_days") is None:
        add_uncertainty("timeline_unresolved", "timeline",
                        "The timeline is not schedulable from the supplied step durations and dependencies.",
                        "timeline.json", "no defensible duration or critical path", True)
    elif not timeline.get("critical_path"):
        add_uncertainty("critical_path_missing", "timeline.critical_path",
                        "No critical path could be derived from the dependency graph.",
                        "timeline.json", "schedule risk is not localized", True)
    cost_gaps = sorted({issue for c in candidates for issue in c.get("cost_issues") or []})
    if cost_gaps:
        add_uncertainty("partial_cost", "candidate cost",
                        "Known cost subtotals are partial; missing catalogue/price/quantity or currency inputs keep total cost unknown: " + ", ".join(cost_gaps),
                        "candidates.csv", "affordability and within_budget cannot be asserted", False)
    lower_bound_versions = [c.get("version") for c in candidates
                            if "lower_bound" in str(c.get("duration_status") or "")]
    if lower_bound_versions:
        add_uncertainty("duration_lower_bound", "candidate duration",
                        f"{lower_bound_versions} durations are lower bounds until batch repetition and shared-resource calendar are confirmed.",
                        "candidates.csv", "deadline feasibility is unverified", False)
    if any(c.get("within_budget") is None for c in candidates):
        add_uncertainty("budget_feasibility_unverified", "candidate budget",
                        "At least one candidate has unknown cost or no supplied budget; within_budget is not asserted.",
                        "candidates.csv", "affordability is unknown", False)
    fallback = next((c for c in candidates if c.get("recommended")), {})
    if fallback and "fallback" in str(fallback.get("recommendation_basis") or "").lower():
        add_uncertainty("recommendation_fallback", "recommended version",
                        f"{fallback.get('version')} is a disclosed fallback because affordability, power, availability or deadline remains unverified.",
                        "candidates.csv", "the highest-information version is not established as feasible", False)
    if safety.get("sds_missing"):
        add_uncertainty("sds_missing", "hazards.sds",
                        "SDS references are missing for: " + ", ".join(safety.get("sds_missing") or []),
                        "safety.json", "hazard handling references are incomplete", True)

    for issue in mat_issues:
        add_missing(issue.get("item") or "material", f"materials.{issue.get('field')}",
                    "input:materials", issue.get("note") or "material field missing")
    if hypotheses and all(str(h).startswith("TO CONFIRM") for h in hypotheses):
        add_missing("hypotheses", "hypotheses", "input:hypotheses", "no hypothesis supplied")
    if ss.get("status") == "assumption_grid":
        add_missing("effect size / SD", "sample_size.effect_size|sd", "input:sample_size",
                    "no effect size or SD supplied; sample size uses a sensitivity grid")
    if templated:
        add_missing("procedure steps", "steps", "input:steps", "no steps supplied; a generic phase template is used")
    if budget is None:
        add_missing("budget", "budget", "input:budget", "no budget supplied")
    if not safety.get("hazards"):
        add_missing("hazards", "hazards", "input:hazards", "no hazard inventory supplied")
    if safety.get("approval_open"):
        add_missing("ethics approval", "ethics.approval_status|approval_id|consent", "input:ethics",
                    "current approval/ID or required consent is not confirmed")

    return {
        "schema_version": "exceptions-uncertainties/v1",
        "summary": {"exception_count": len(exceptions), "uncertainty_count": len(uncertainties),
                    "missing_count": len(missing), "execution_ready": False},
        "exceptions": exceptions,
        "uncertainties": uncertainties,
        "missing": missing,
        "note": "Exceptions are structural or input failures; uncertainties are open judgements/confirmations; missing lists absent inputs. None is silently resolved.",
        "execution_ready": False,
    }


def candidate_plan_markdown(cand: dict, provenance: list[dict], risks_and_alternatives: dict,
                            exceptions_uncertainties: dict) -> str:
    """Render one candidate plan with parameter provenance, risk alternatives and
    separately listed exceptions/uncertainties."""
    version = cand.get("version")
    rows = [r for r in provenance if r.get("version") == version]
    alt_by_id = {a.get("id"): a for a in risks_and_alternatives.get("alternatives") or []}
    lines = [
        f"# Candidate {version} — {cand.get('label')}", "",
        f"- n per group per batch: {cand.get('n_per_group') if cand.get('n_per_group') is not None else 'TO CONFIRM'}; arms: {cand.get('arms')}; batches: {cand.get('batches')}; total: {cand.get('total_n') if cand.get('total_n') is not None else 'TO CONFIRM'}",
        f"- Design scope: {cand.get('levels')}",
        f"- Power: {cand.get('power') if cand.get('power') is not None else 'not calculable from supplied inputs'}; basis: {cand.get('power_basis')}",
        f"- Duration: {cand.get('duration_days') if cand.get('duration_days') is not None else 'unknown'} working days; status: {cand.get('duration_status')}",
        f"- Known cost subtotal: {cand.get('known_cost_subtotal')} {cand.get('cost_currency') or '(currency unspecified)'}",
        f"- Fully known total cost: {cand.get('cost_known') if cand.get('cost_known') is not None else 'unknown'}; status: {cand.get('cost_status')}",
        f"- Cost issues: {cand.get('cost_issues') or 'none'}",
        f"- Within budget: {cand.get('within_budget') if cand.get('within_budget') is not None else 'unknown'}; within deadline: {cand.get('within_deadline') if cand.get('within_deadline') is not None else 'unknown'}",
        f"- Information score (deterministic planning heuristic): {cand.get('information_score')}",
        f"- Recommended: {'yes' if cand.get('recommended') else 'no'}; basis: {cand.get('recommendation_basis')}",
        "",
        "This version uses the same declared variables, controls, procedure and stopping rules as the master protocol. Sample and batch choices are explicit; unpriced resources, batch overhead and shared-resource bookings remain confirmations.",
        "",
        "## Parameter provenance",
        "",
        "| Parameter | Value | Unit | Basis | Source | Status | Re-check |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        lines.append(f"| {row.get('parameter')} | {row.get('value')} | {row.get('unit')} | {row.get('basis')} | "
                     f"`{row.get('source')}` | {row.get('status')} | {row.get('recheck')} |")
    lines += ["", "## Risks and alternatives", "",
              "| Failure mode | Detection / trigger | Stop rule | Alternative path | Status |",
              "|---|---|---|---|---|"]
    for risk in risks_and_alternatives.get("risks") or []:
        alt = alt_by_id.get(risk.get("alternative_id"), {})
        lines.append(f"| {risk.get('failure_mode')} | {risk.get('detection')} | {risk.get('stop_rule')} | "
                     f"{alt.get('alternative_path') or risk.get('alternative_path')} | {alt.get('status') or risk.get('assessment_status')} |")
    fallbacks = [f"{p.get('from_version')} -> {p.get('to_version')}" for p in risks_and_alternatives.get("plan_fallbacks") or []]
    lines += ["", f"Plan-level fallbacks from the recommended version **{risks_and_alternatives.get('recommended_version')}**: "
                  f"{', '.join(fallbacks) if fallbacks else 'none'}. Fallbacks are planning options only; re-run preflight and record reasoned revision evidence before switching.", ""]
    lines += ["## Exceptions and uncertainties", "", "### Exceptions", ""]
    exceptions = exceptions_uncertainties.get("exceptions") or []
    if exceptions:
        for item in exceptions:
            lines.append(f"- **{item.get('id')} {item.get('kind')}** ({item.get('source')}): {item.get('message')}")
    else:
        lines.append("- None recorded for this run.")
    lines += ["", "### Uncertainties", ""]
    uncertainties = exceptions_uncertainties.get("uncertainties") or []
    if uncertainties:
        for item in uncertainties:
            lines.append(f"- **{item.get('id')} {item.get('kind')}** ({item.get('source')}): {item.get('statement')}")
    else:
        lines.append("- None recorded for this run.")
    lines += ["", "### Missing inputs", ""]
    missing = exceptions_uncertainties.get("missing") or []
    if missing:
        for item in missing:
            lines.append(f"- **{item.get('field')}** ({item.get('source')}): {item.get('reason')}")
    else:
        lines.append("- None recorded for this run.")
    lines += ["", "See `../protocol.md` for the full procedure and `../exceptions_and_uncertainties.json` for the machine-readable registers.", ""]
    return "\n".join(lines)
