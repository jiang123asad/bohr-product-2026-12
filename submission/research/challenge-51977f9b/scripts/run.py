#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Systematic Literature Review & PRISMA 2020 Reconciliation Builder (challenge-51977f9b)."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import intake as INTAKE  # noqa: E402

CHALLENGE_ID = "challenge-51977f9b"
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


def compute_prisma_flow(screening: list[dict]) -> dict:
    identified = len(screening)
    duplicates_removed = sum(1 for r in screening if r.get("is_duplicate") or r.get("stage1_ta_decision") == "duplicate")
    screened_ta = identified - duplicates_removed

    non_dup = [r for r in screening if not (r.get("is_duplicate") or r.get("stage1_ta_decision") == "duplicate")]
    excluded_ta = sum(1 for r in non_dup if r.get("stage1_ta_decision") == "exclude")
    pending_ta = sum(1 for r in non_dup if r.get("stage1_ta_decision") == "pending_review")
    fulltext_assessed = sum(1 for r in non_dup if r.get("stage1_ta_decision") == "include")

    ft_pool = [r for r in non_dup if r.get("stage1_ta_decision") == "include"]
    excluded_ft = sum(1 for r in ft_pool if r.get("stage2_ft_decision") == "exclude")
    pending_ft = sum(1 for r in ft_pool if r.get("stage2_ft_decision") == "pending_review")
    included = sum(1 for r in ft_pool if r.get("stage2_ft_decision") == "include")

    ta_reasons = Counter(r.get("stage1_reason_code") or "unspecified" for r in non_dup if r.get("stage1_ta_decision") == "exclude")
    ft_reasons = Counter(r.get("stage2_reason_code") or "unspecified" for r in ft_pool if r.get("stage2_ft_decision") == "exclude")

    eq1 = (identified == duplicates_removed + screened_ta)
    eq2 = (screened_ta == excluded_ta + pending_ta + fulltext_assessed)
    eq3 = (fulltext_assessed == excluded_ft + pending_ft + included)

    return {
        "counts": {
            "identified": identified,
            "duplicates_removed": duplicates_removed,
            "screened_title_abstract": screened_ta,
            "excluded_title_abstract": excluded_ta,
            "pending_title_abstract": pending_ta,
            "fulltext_assessed": fulltext_assessed,
            "excluded_fulltext": excluded_ft,
            "pending_fulltext": pending_ft,
            "included": included,
        },
        "exclusion_reasons_ta": dict(sorted(ta_reasons.items())),
        "exclusion_reasons_ft": dict(sorted(ft_reasons.items())),
        "reconciliation": {
            "eq1_identified_eq_dups_plus_screened": eq1,
            "eq2_screened_eq_ta_excl_plus_pending_plus_ft": eq2,
            "eq3_ft_eq_ft_excl_plus_pending_plus_included": eq3,
            "flow_reconciled": (eq1 and eq2 and eq3),
        },
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Systematic Literature Review Builder")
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

    plan_path = Path(args.plan) if args.plan else (work_dir / "review_plan.json")
    plan = json.loads(plan_path.read_text(encoding="utf-8")) if plan_path.exists() else {}
    used_agent_plan = bool(plan)

    screening = plan.get("screening_records") or []
    prisma = compute_prisma_flow(screening)
    extracted = plan.get("extracted_studies") or []
    rob = plan.get("quality_appraisal") or []
    evidence = plan.get("evidence_records") or []
    conflicts = plan.get("conflicts") or []
    claims = plan.get("synthesized_claims") or []
    gaps = plan.get("research_gaps") or []

    status_val = "empty" if not screening else ("ok" if (used_agent_plan and prisma["reconciliation"]["flow_reconciled"]) else "partial")
    uncertainty = list(plan.get("uncertainty") or [])
    if not used_agent_plan:
        uncertainty.append({"kind": "fallback_mode", "detail": "No agent review_plan.json provided; partial skeleton emitted."})

    result = {
        "case_id": case_id,
        "challenge_id": CHALLENGE_ID,
        "skill_version": VERSION,
        "status": status_val,
        "live_search": False,
        "dual_human_screening": False,
        "review_question": plan.get("review_question") or case.get("review_question") or case.get("question") or "Systematic literature review",
        "protocol_version": plan.get("protocol_version") or "1.0",
        "summary": (
            f"Screened {prisma['counts']['identified']} records ({prisma['counts']['duplicates_removed']} duplicates removed, "
            f"{prisma['counts']['excluded_title_abstract']} TA excluded, {prisma['counts']['excluded_fulltext']} FT excluded, "
            f"{prisma['counts']['included']} included; PRISMA reconciled={prisma['reconciliation']['flow_reconciled']}); "
            f"extracted {len(extracted)} study/studies and appraised {len(rob)} with design-specific RoB."
        ),
        "search_strategy": plan.get("search_strategy") or {"queries": []},
        "eligibility_criteria": plan.get("eligibility_criteria") or {"include": [], "exclude": []},
        "prisma_flow": prisma,
        "counts": {
            **prisma["counts"],
            "extracted_studies": len(extracted),
            "quality_appraisals": len(rob),
            "evidence_records": len(evidence),
            "conflicts": len(conflicts),
            "synthesized_claims": len(claims),
            "research_gaps": len(gaps),
        },
        "screening_records": screening,
        "extracted_studies": extracted,
        "quality_appraisal": rob,
        "evidence_records": evidence,
        "conflicts": conflicts,
        "synthesized_claims": claims,
        "research_gaps": gaps,
        "operations_log": "operations.jsonl",
        "sources": inventory.get("files", []),
        "uncertainty": uncertainty,
        "change_records": [{"timestamp": now_iso(), "action": "finalize_systematic_review", "used_agent_plan": used_agent_plan}],
        "output_contract": contract.get("raw"),
    }

    overrides = plan.get("contract_overrides") or {}
    if isinstance(overrides, dict):
        for k, v in overrides.items():
            result[k] = v
    for fk, fmeta in (contract.get("fields") or {}).items():
        if fk not in result:
            if fk in ("screening", "screening_log"):
                result[fk] = screening
            elif fk in ("extraction", "evidence_table"):
                result[fk] = extracted
            elif fk in ("risk_of_bias", "quality"):
                result[fk] = rob
            elif fk in ("claims", "conclusions"):
                result[fk] = claims
            elif fk in ("gaps",):
                result[fk] = gaps
            else:
                result[fk] = INTAKE.default_value_for_type(fmeta.get("type"))

    INTAKE.atomic_write_json(out_dir / "result.json", result)
    INTAKE.atomic_write_json(out_dir / "prisma_flow.json", prisma)
    write_jsonl(out_dir / "screening.jsonl", screening)
    write_jsonl(out_dir / "evidence.jsonl", evidence)
    write_jsonl(out_dir / "claims.jsonl", claims)
    write_csv(out_dir / "screening.csv", screening, [
        "record_id", "work_id", "title", "year", "is_duplicate", "duplicate_of",
        "stage1_ta_decision", "stage1_reason_code", "fulltext_available",
        "stage2_ft_decision", "stage2_reason_code", "final_decision", "reviewer_source",
    ])
    write_csv(out_dir / "extraction.csv", extracted, [
        "record_id", "work_id", "study_design", "population", "intervention",
        "comparator", "outcome", "sample_size", "effect_reported", "direction", "evidence_ids",
    ])
    write_csv(out_dir / "risk_of_bias.csv", rob, ["record_id", "instrument", "overall_quality", "impact_on_synthesis", "domains"])

    prot_md = [
        f"# Systematic Review Protocol — `{case_id}`",
        "",
        f"- **Review Question**: {result['review_question']}",
        "- **Boundaries**: `live_search=false`, `dual_human_screening=false` (finite snapshot screening + prospective protocol).",
        "",
        "## Search Queries",
    ]
    for q in (result["search_strategy"].get("queries") or []):
        prot_md.append(f"- **{q.get('database')}** (`{q.get('execution_status')}`): `{q.get('boolean_string')}` — {q.get('segment_rationale')}")
    prot_md.extend(["", "## PRISMA 2020 Flow Summary", "```json", json.dumps(prisma, ensure_ascii=False, indent=2), "```"])
    INTAKE.atomic_write_text(out_dir / "protocol.md", "\n".join(prot_md))

    syn_md = [f"# Systematic Review Synthesis — `{case_id}`", "", f"- **Included Studies**: {prisma['counts']['included']} | **PRISMA Reconciled**: {prisma['reconciliation']['flow_reconciled']}", "", "## Synthesized Claims"]
    for cl in claims:
        syn_md.append(f"- **`{cl.get('claim_id')}` [{cl.get('kind')}]**: {cl.get('statement')} (evidence: `{', '.join(cl.get('evidence_ids') or [])}`)")
    if conflicts:
        syn_md.extend(["", "## Conflicts"])
        for cf in conflicts:
            syn_md.append(f"- **`{cf.get('conflict_id')}`**: {cf.get('explanation')}")
    if gaps:
        syn_md.extend(["", "## Research Gaps"])
        for g in gaps:
            syn_md.append(f"- **`{g.get('gap_id')}`**: {g.get('statement')} — *Tested Scope*: {g.get('tested_scope')}")
    INTAKE.atomic_write_text(out_dir / "synthesis.md", "\n".join(syn_md))

    INTAKE.append_op(work_dir, {"phase": "finalize", "action": "build_systematic_review_deliverables", "counts": result["counts"]})
    print(json.dumps({"ok": True, "case_id": case_id, "status": status_val, "counts": result["counts"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
