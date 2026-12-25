#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deep Research Orchestrator & Evidence Matrix Builder (agent-f8fb8bda)."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import intake as INTAKE  # noqa: E402

CHALLENGE_ID = "agent-f8fb8bda"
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


def compute_coverage(sub_questions: list[dict], evidence: list[dict]) -> list[dict]:
    cov_rows = []
    for sq in sub_questions:
        sqid = sq.get("sub_question_id")
        evs = [e for e in evidence if sqid in (e.get("sub_question_ids") or [])]
        works = sorted({str(e.get("work_id") or e.get("record_id") or e.get("file_id")) for e in evs})
        status = "covered" if len(works) >= 2 else ("partial" if len(works) == 1 else "gap")
        cov_rows.append({
            "sub_question_id": sqid,
            "question": sq.get("question"),
            "unique_works_count": len(works),
            "evidence_items_count": len(evs),
            "coverage_status": status,
            "work_ids": works,
            "evidence_ids": [e.get("evidence_id") for e in evs],
        })
    return cov_rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Deep Research Evidence Synthesis Builder")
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

    plan_path = Path(args.plan) if args.plan else (work_dir / "synthesis_plan.json")
    plan = json.loads(plan_path.read_text(encoding="utf-8")) if plan_path.exists() else {}
    used_agent_plan = bool(plan)

    rq = plan.get("research_question") or case.get("research_question") or case.get("question") or "Bounded multi-source evidence synthesis"
    sub_qs = plan.get("sub_questions") or [
        {"sub_question_id": "SQ1", "question": rq, "depends_on": [], "parallel_group": 1, "target_evidence": "primary evidence", "stopping_condition": "all supplied files inspected"}
    ]
    retrieval_plan = plan.get("retrieval_plan") or {"live_search_executed": False, "batches": [], "screening_summary": []}
    retrieval_plan["live_search_executed"] = False
    evidence = plan.get("evidence_matrix") or []
    conflicts = plan.get("conflicts") or []
    claims = plan.get("claims") or []
    gaps = plan.get("research_gaps") or []
    proposal_checks = plan.get("bounded_proposal_checks") or []
    coverage = compute_coverage(sub_qs, evidence)

    status_val = "empty" if (not inventory.get("files") and not evidence) else ("ok" if (used_agent_plan and evidence and claims) else "partial")
    uncertainty = list(plan.get("uncertainty") or [])
    if not used_agent_plan:
        uncertainty.append({"kind": "fallback_mode", "detail": "No agent synthesis_plan.json provided; partial skeleton emitted."})

    result = {
        "case_id": case_id,
        "challenge_id": CHALLENGE_ID,
        "skill_version": VERSION,
        "status": status_val,
        "live_search": False,
        "field_wide": False,
        "research_question": rq,
        "summary": (
            f"Decomposed question into {len(sub_qs)} DAG sub-question(s); extracted {len(evidence)} verbatim-anchored evidence row(s), "
            f"{len(conflicts)} decomposed conflict(s), {len(claims)} epistemically tagged claim(s), and {len(gaps)} bounded gap(s)."
        ),
        "counts": {
            "sub_questions": len(sub_qs),
            "covered_sub_questions": sum(1 for c in coverage if c["coverage_status"] == "covered"),
            "partial_sub_questions": sum(1 for c in coverage if c["coverage_status"] == "partial"),
            "gap_sub_questions": sum(1 for c in coverage if c["coverage_status"] == "gap"),
            "evidence_items": len(evidence),
            "conflicts": len(conflicts),
            "claims": len(claims),
            "research_gaps": len(gaps),
            "proposal_checks": len(proposal_checks),
        },
        "sub_questions": sub_qs,
        "retrieval_plan": retrieval_plan,
        "coverage": coverage,
        "evidence_matrix": evidence,
        "conflicts": conflicts,
        "claims": claims,
        "research_gaps": gaps,
        "bounded_proposal_checks": proposal_checks,
        "operations_log": "operations.jsonl",
        "sources": inventory.get("files", []),
        "uncertainty": uncertainty,
        "change_records": [{"timestamp": now_iso(), "action": "finalize_deep_research_synthesis", "used_agent_plan": used_agent_plan}],
        "output_contract": contract.get("raw"),
    }

    overrides = plan.get("contract_overrides") or {}
    if isinstance(overrides, dict):
        for k, v in overrides.items():
            result[k] = v
    for fk, fmeta in (contract.get("fields") or {}).items():
        if fk not in result:
            if fk in ("evidence", "evidence_table"):
                result[fk] = evidence
            elif fk in ("conclusions", "findings"):
                result[fk] = claims
            elif fk in ("gaps", "open_questions"):
                result[fk] = gaps
            else:
                result[fk] = INTAKE.default_value_for_type(fmeta.get("type"))

    INTAKE.atomic_write_json(out_dir / "result.json", result)
    write_jsonl(out_dir / "evidence.jsonl", evidence)
    write_jsonl(out_dir / "claims.jsonl", claims)
    write_jsonl(out_dir / "screening.jsonl", retrieval_plan.get("screening_summary") or [])
    write_csv(out_dir / "evidence_matrix.csv", evidence, [
        "evidence_id", "sub_question_ids", "work_id", "file_id", "page", "section_or_table",
        "basis", "study_design", "population_or_system", "intervention_or_method",
        "comparator", "outcome_and_units", "reported_value", "direction", "quote",
    ])
    write_csv(out_dir / "coverage.csv", coverage, ["sub_question_id", "question", "unique_works_count", "evidence_items_count", "coverage_status", "work_ids"])

    plan_md = [f"# Research Plan & Sub-Question DAG — `{case_id}`", "", f"**Research Question**: {rq}", "", "## Sub-Questions"]
    for sq in sub_qs:
        plan_md.append(f"- **`{sq['sub_question_id']}`** (depends_on: `{sq.get('depends_on') or []}`, group {sq.get('parallel_group', 1)}): {sq.get('question')} — *Stop*: {sq.get('stopping_condition')}")
    INTAKE.atomic_write_text(out_dir / "plan.md", "\n".join(plan_md))

    syn_md = [f"# Deep Research Synthesis — `{case_id}`", "", f"- **Question**: {rq}", f"- **Status**: `{status_val}` | `live_search=false` | `field_wide=false`", "", "## Synthesized Claims"]
    for cl in claims:
        syn_md.append(f"- **`{cl.get('claim_id')}` [{cl.get('kind')}]** (conf={cl.get('confidence')}): {cl.get('statement')} — *Evidence*: `{', '.join(cl.get('evidence_ids') or [])}`")
    if conflicts:
        syn_md.extend(["", "## Decomposed Conflicts"])
        for cf in conflicts:
            syn_md.append(f"- **`{cf.get('conflict_id')}` ({cf.get('conflict_type')})**: {cf.get('synthesis_explanation')}")
    if gaps:
        syn_md.extend(["", "## Research Gaps & Tested Bounds"])
        for g in gaps:
            syn_md.append(f"- **`{g.get('gap_id')}` ({g.get('gap_type')})**: {g.get('statement')} — *Bounds*: {g.get('tested_bounds')}")
    INTAKE.atomic_write_text(out_dir / "synthesis.md", "\n".join(syn_md))

    INTAKE.append_op(work_dir, {"phase": "finalize", "action": "build_deep_research_deliverables", "counts": result["counts"]})
    print(json.dumps({"ok": True, "case_id": case_id, "status": status_val, "counts": result["counts"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
