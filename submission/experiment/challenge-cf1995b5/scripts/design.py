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

    for i, statement in enumerate(alternatives, start=1):
        if len(arms) == 2:
            contrast = f"{arms[0]} vs {arms[1]}; confirm this is the primary contrast for H{i:02d}"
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
                                     default="TO CONFIRM if more than one primary contrast"),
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
        nums = re.findall(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", range_text)
        value_num = _number(value)
        if len(nums) >= 2 and value_num is not None:
            lo, hi = sorted((_number(nums[0]), _number(nums[1])))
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
        row["evaluation"] = "declared; enforce in recommendation/preflight, not assumed satisfied"
    return rows


def build_feedback_loop(case: dict, variables: list[dict], decision_rules: list[dict]) -> dict:
    """Validate BayBE-like flat/nested measurement rows for a later revision.

    No recommendation is fabricated: accepted measurements become revision
    evidence, while pending/failed/out-of-domain rows are excluded from updates.
    """
    parameters = [v for v in variables if v.get("role") == "independent"]
    targets = [v for v in variables if v.get("role") == "dependent"]
    raw = deep_get(case, "measurements", "measurement_records", "observed_measurements",
                   "feedback_measurements", default=[])
    if isinstance(raw, dict) and isinstance(raw.get("records"), list):
        raw = raw["records"]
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
        qc_failed = rec.get("qc_pass") is False or str(rec.get("status") or "").lower() in {
            "failed", "invalid", "qc_failed", "rejected"
        }
        schema_errors = ([] if parameters else ["no_declared_parameters"]) + ([] if targets else ["no_declared_targets"])
        unresolved_domains = [name for name, result in domains.items() if result["ok"] is None]
        accepted = not (schema_errors or missing_parameters or missing_targets or unit_errors or out_of_domain or qc_failed)
        validations.append({
            "record_index": i, "source": f"input:case.json#/measurements/{i}",
            "parameter_values": p_values, "target_values": t_values,
            "missing_parameters": missing_parameters, "missing_targets": missing_targets,
            "unit_errors": unit_errors, "schema_errors": schema_errors, "domain_checks": domains,
            "out_of_domain_parameters": out_of_domain,
            "unresolved_parameter_domains": unresolved_domains,
            "qc_failed": qc_failed, "accepted_for_update": accepted,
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
                   metadata: dict | None, before_summary: dict | None, after_summary: dict | None) -> dict:
    metadata = metadata or {}
    changes = diff_json(base_case, revised_case) if stage == "finalize" and override is not None else []
    reason = metadata.get("reason")
    evidence = as_list(metadata.get("evidence") or metadata.get("sources"))
    if stage == "prepare":
        reason = "Baseline generated from the supplied case; no revision applied."
        evidence = [{"source": "input:case.json"}]
        scope_class = "baseline"
    else:
        changed_roots = {c["path"].split("/")[1] if c["path"].startswith("/") and len(c["path"].split("/")) > 1 else c["path"]
                         for c in changes}
        if changed_roots & {"objective", "goal", "research_goal", "aim", "hypotheses", "hypothesis",
                            "factors", "independent_variables", "variables", "interventions", "response",
                            "primary_response", "outcome", "outcomes", "arms", "groups", "constraints"}:
            scope_class = "estimand_or_domain_changed"
        elif changed_roots & {"measurements", "measurement_records", "observed_measurements", "feedback_measurements"}:
            scope_class = "measurement_evidence_updated"
        elif changes:
            scope_class = "resource_or_procedure_only"
        else:
            scope_class = "no_input_change"
    statement = metadata.get("conclusion_scope") or metadata.get("conclusion_scope_impact") or (
        "No conclusion broadening is inferred. Interpret any later result only within the revised hypotheses, arms, parameter domains and accepted measurement evidence."
    )
    evidence_complete = stage == "prepare" or not changes or bool(reason and evidence)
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
        "evidence_status": "complete" if evidence_complete else "reason_or_evidence_missing",
        "evidence_complete": evidence_complete,
        "conclusion_scope_class": scope_class,
        "conclusion_scope_impact": statement,
        "before_plan": before_summary or {},
        "after_plan": after_summary or {},
        "note": "Evidence entries are operator-supplied provenance, not independently verified measurements or approvals. No measured future response is inferred.",
    }


def revision_markdown(revision: dict) -> str:
    lines = ["# Revision evidence", "", f"- Stage: **{revision['stage']}**",
             f"- Changes: **{revision['change_count']}**",
             f"- Reason: {revision['reason']}",
             f"- Evidence status: **{revision['evidence_status']}**",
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
                    ss: dict, steps: list[dict], timeline: dict, safety: dict, candidates: list[dict],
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
    hypothesis_ok = bool(hypotheses) and not any(h.startswith("TO CONFIRM") for h in hypotheses)
    add("hypothesis-testable", hypothesis_ok,
        "Hypothesis text is present; exact decision gates are linked in design_ledger.json." if hypothesis_ok
        else "Supply a directional, measurable hypothesis with comparator and effect threshold.", "warning", True, "design_ledger.json")
    bad_vars = [v.get("name") for v in variables if v.get("status") != "defined" or
                v.get("unit") in (None, "", "TO CONFIRM") or v.get("measurement") in (None, "", "TO CONFIRM")]
    add("variables-operational", not bad_vars,
        "All variables have operational definitions, units and measurements." if not bad_vars
        else f"Variables requiring operational definition/unit/measurement: {bad_vars}", "warning", True, "variables.csv")
    missing_domains = [v.get("name") for v in variables if v.get("role") == "independent" and not (v.get("range") or v.get("levels"))]
    add("parameter-domains", not missing_domains,
        "Every independent parameter has a declared finite domain." if not missing_domains
        else f"Independent parameters without a finite domain: {missing_domains}", "warning", True, "variables.csv")
    control_gaps = [c.get("type") for c in controls if c.get("source") == "to_confirm"]
    add("controls-confirmed", not control_gaps,
        "Negative/vehicle, positive/reference and design controls have supplied sources." if not control_gaps
        else f"Controls still proposed rather than confirmed: {control_gaps}", "warning", True, "controls.csv")
    add("sample-size-resolved", ss.get("n_per_group") is not None,
        f"n/group={ss.get('n_per_group')}, total_n={ss.get('total_n')}." if ss.get("n_per_group") is not None
        else "Only a sensitivity grid is available; select and justify n before execution.", "warning", True, "sample_size.json")
    rules_ok = bool(decision_rules) and all(r.get("status") != "to_confirm" for r in decision_rules)
    add("decision-rules-defined", rules_ok,
        "Primary contrast, statistical/effect/QC gates and invalid-run semantics are explicit." if rules_ok
        else "No executable decision rule is defined.", "warning", True, "design_ledger.json")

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

    sds_missing = safety.get("sds_missing") or []
    add("hazards-and-sds", bool(safety.get("hazards")) and not sds_missing,
        "Hazard inventory and SDS references are present." if safety.get("hazards") and not sds_missing
        else f"Hazard inventory missing or SDS unresolved: {sds_missing or 'no hazards supplied'}", "warning", True, "safety.json")
    if safety.get("human_material_involved") or safety.get("animal_involved"):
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
        "Revision reason/evidence and conclusion-scope impact are recorded." if revision_ok
        else "Finalize changed inputs without a reason or evidence; complete the _revision envelope.", "warning", True, "revision_log.json")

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
