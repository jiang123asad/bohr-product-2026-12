#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Topic Definition, Novelty Boundary & Quantitative Feasibility Builder (challenge-041f89c5)."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import intake as INTAKE  # noqa: E402

CHALLENGE_ID = "challenge-041f89c5"
VERSION = "2.0.0"


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def write_csv(path: Path, rows: list[dict], cols: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            out = {}
            for c in cols:
                v = r.get(c)
                if isinstance(v, list):
                    out[c] = "; ".join(str(x) for x in v)
                elif isinstance(v, dict):
                    out[c] = json.dumps(v, ensure_ascii=False)
                elif v is None:
                    out[c] = ""
                else:
                    out[c] = v
            w.writerow(out)


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


def evaluate_quantitative_checks(checks: list[dict]) -> tuple[list[dict], int]:
    """Deterministically evaluate numeric feasibility constraints so arithmetic is never wrong."""
    out = []
    violations = 0
    for chk in checks:
        c = dict(chk)
        req = c.get("required_value")
        lim = c.get("available_limit")
        op = str(c.get("operator") or "<=").strip()
        if isinstance(req, (int, float)) and isinstance(lim, (int, float)):
            margin = round(float(lim) - float(req), 4)
            if op == "<=":
                passed = req <= lim
            elif op == "<":
                passed = req < lim
            elif op == ">=":
                passed = req >= lim
            elif op == ">":
                passed = req > lim
            elif op == "==":
                passed = req == lim
            else:
                passed = None
            c["computed_margin"] = margin
            c["computed_status"] = "satisfied" if passed is True else ("violated" if passed is False else "unknown_operator")
            if passed is False:
                violations += 1
        else:
            c["computed_margin"] = None
            c["computed_status"] = "insufficient_numeric_inputs"
        out.append(c)
    return out, violations


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Research Topic Novelty & Feasibility Auditor")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--plan", default=None)
    ap.add_argument("--task", default=None)
    ap.add_argument("--stage", default="finalize")
    args = ap.parse_args(argv)

    in_arg = Path(args.input)
    input_dir = in_arg.parent if in_arg.is_file() else in_arg
    work_dir = Path(args.work)
    out_dir = Path(args.out)
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    inv_path = work_dir / "inventory.json"
    if not inv_path.exists():
        INTAKE.run_intake(input_dir, work_dir, out_dir, CHALLENGE_ID)
    inventory = json.loads(inv_path.read_text(encoding="utf-8"))
    case_path = input_dir / "case.json"
    case = json.loads(case_path.read_text(encoding="utf-8-sig")) if case_path.exists() else {}
    case_id = inventory.get("case_id", "unknown")
    contract = inventory.get("output_contract", {"raw": None, "fields": {}})

    plan_path = Path(args.plan) if args.plan else (work_dir / "eval_plan.json")
    plan = json.loads(plan_path.read_text(encoding="utf-8")) if plan_path.exists() else {}
    used_agent_plan = bool(plan)

    prob_def = plan.get("problem_definition") or {"raw_idea": str(case.get("proposal") or ""), "falsifiable_hypotheses": []}
    ret_cov = plan.get("retrieval_coverage") or {"prior_works_count": 0, "live_search_executed": False, "scope_bounds": "Finite supplied corpus only (global_novelty_claim=false)."}
    ret_cov["live_search_executed"] = False
    prior_matrix = plan.get("prior_work_matrix") or []
    novelty = plan.get("novelty_assessment") or {"overall_verdict": "unverified_or_unclear", "global_novelty_claim": False, "claims": [], "contrary_or_negative_evidence": [], "research_gaps": []}
    novelty["global_novelty_claim"] = False

    feas = dict(plan.get("feasibility_assessment") or {"overall_verdict": "insufficient_evidence", "prerequisites": [], "quantitative_constraint_checks": [], "failure_risks_and_mitigations": []})
    q_checks, q_violations = evaluate_quantitative_checks(feas.get("quantitative_constraint_checks") or [])
    feas["quantitative_constraint_checks"] = q_checks
    feas["quantitative_violations_count"] = q_violations
    if q_violations > 0 and feas.get("overall_verdict") == "feasible_as_scoped":
        feas["overall_verdict"] = "infeasible_under_constraints"

    evidence = plan.get("evidence_records") or []
    rec = plan.get("decision_recommendation") or {"recommendation": "hold_for_missing_evidence", "rationale": "Fallback mode without full evaluation plan."}

    status_val = "empty" if (not inventory.get("files") and not prior_matrix) else ("ok" if (used_agent_plan and evidence) else "partial")
    uncertainty = list(plan.get("uncertainty") or [])
    if not used_agent_plan:
        uncertainty.append({"kind": "fallback_mode", "detail": "No agent eval_plan.json provided; partial skeleton emitted."})

    result = {
        "case_id": case_id,
        "challenge_id": CHALLENGE_ID,
        "skill_version": VERSION,
        "status": status_val,
        "live_search": False,
        "global_novelty_claim": False,
        "summary": (
            f"Evaluated {len(prob_def.get('falsifiable_hypotheses') or [])} falsifiable hypothesis/hypotheses against "
            f"{len(prior_matrix)} prior work(s): novelty='{novelty.get('overall_verdict')}' (global_novelty_claim=false), "
            f"feasibility='{feas.get('overall_verdict')}' ({q_violations} numeric constraint violation(s)), "
            f"contrary evidence={len(novelty.get('contrary_or_negative_evidence') or [])}, recommendation='{rec.get('recommendation')}'."
        ),
        "counts": {
            "hypotheses": len(prob_def.get("falsifiable_hypotheses") or []),
            "prior_works": len(prior_matrix),
            "novelty_claims": len(novelty.get("claims") or []),
            "contrary_evidence": len(novelty.get("contrary_or_negative_evidence") or []),
            "research_gaps": len(novelty.get("research_gaps") or []),
            "feasibility_prerequisites": len(feas.get("prerequisites") or []),
            "quantitative_constraint_checks": len(q_checks),
            "quantitative_violations": q_violations,
            "evidence_records": len(evidence),
        },
        "problem_definition": prob_def,
        "retrieval_coverage": ret_cov,
        "prior_work_matrix": prior_matrix,
        "novelty_assessment": novelty,
        "feasibility_assessment": feas,
        "decision_recommendation": rec,
        "evidence_records": evidence,
        "operations_log": "operations.jsonl",
        "sources": inventory.get("files", []),
        "uncertainty": uncertainty,
        "change_records": [{"timestamp": now_iso(), "action": "finalize_topic_novelty_feasibility", "used_agent_plan": used_agent_plan}],
        "output_contract": contract.get("raw"),
    }

    overrides = plan.get("contract_overrides") or {}
    if isinstance(overrides, dict):
        for k, v in overrides.items():
            result[k] = v
    for fk, fmeta in (contract.get("fields") or {}).items():
        if fk not in result:
            if fk in ("novelty", "verdict"):
                result[fk] = novelty
            elif fk in ("feasibility",):
                result[fk] = feas
            elif fk in ("prior_work", "comparisons"):
                result[fk] = prior_matrix
            else:
                result[fk] = INTAKE.default_value_for_type(fmeta.get("type"))

    INTAKE.atomic_write_json(out_dir / "result.json", result)
    write_jsonl(out_dir / "evidence.jsonl", evidence)
    write_csv(out_dir / "prior_work_matrix.csv", prior_matrix, [
        "paper_id", "title", "year", "task", "object_or_population", "method",
        "data_and_scale", "evaluation_metric", "key_result", "comparability", "comparability_reason", "evidence_ids",
    ])
    write_csv(out_dir / "novelty_claims.csv", novelty.get("claims") or [], [
        "claim_id", "novelty_type", "verdict", "closest_prior_ids", "overlap_summary", "delta_boundary", "confidence", "evidence_ids",
    ])
    write_csv(out_dir / "feasibility_checks.csv", q_checks, [
        "check_id", "constraint_name", "required_value", "available_limit", "unit", "operator", "computed_margin", "computed_status", "note",
    ])

    md = [
        f"# Research Topic, Novelty & Feasibility Assessment — `{case_id}`",
        "",
        f"- **Novelty Verdict**: `{novelty.get('overall_verdict')}` (`global_novelty_claim=false`, `live_search=false`)",
        f"- **Feasibility Verdict**: `{feas.get('overall_verdict')}` (numeric constraint violations: {q_violations})",
        f"- **Decision Recommendation**: `{rec.get('recommendation')}` — {rec.get('rationale')}",
        "",
        "## 1. Falsifiable Problem Definition",
        f"- **Object**: {prob_def.get('research_object')}",
    ]
    for h in prob_def.get("falsifiable_hypotheses") or []:
        md.append(f"- **`{h.get('hypothesis_id')}`**: {h.get('statement')} | *Threshold*: {h.get('success_threshold')} | *Falsification*: {h.get('falsification_condition')}")
    md.extend(["", "## 2. Novelty Boundary Claims"])
    for c in novelty.get("claims") or []:
        md.append(f"- **`{c.get('claim_id')}` [{c.get('novelty_type')} -> `{c.get('verdict')}`]** (closest: `{c.get('closest_prior_ids')}`): {c.get('delta_boundary')}")
    if novelty.get("contrary_or_negative_evidence"):
        md.extend(["", "## 3. Contrary / Negative Evidence"])
        for ce in novelty["contrary_or_negative_evidence"]:
            md.append(f"- **`{ce.get('conflict_id')}` ({ce.get('paper_id')})**: {ce.get('contrary_finding')} — *Impact*: {ce.get('impact_on_proposal')}")
    md.extend(["", "## 4. Conditional Feasibility & Quantitative Constraints"])
    for p in feas.get("prerequisites") or []:
        md.append(f"- **`{p.get('dimension')}` [{p.get('status')}]**: {p.get('requirement')} — {p.get('evidence_or_assumption_note')}")
    for q in q_checks:
        md.append(f"- **Constraint `{q.get('check_id')}` ({q.get('constraint_name')})**: {q.get('required_value')} {q.get('operator')} {q.get('available_limit')} {q.get('unit')} -> **`{q.get('computed_status')}`** (margin={q.get('computed_margin')})")
    INTAKE.atomic_write_text(out_dir / "assessment_report.md", "\n".join(md))

    INTAKE.append_op(work_dir, {"phase": "finalize", "action": "build_topic_novelty_feasibility", "counts": result["counts"]})
    print(json.dumps({"ok": True, "case_id": case_id, "status": status_val, "counts": result["counts"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
