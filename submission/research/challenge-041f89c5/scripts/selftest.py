#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end self-test for challenge-041f89c5 v2.0."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="selftest-041f89c5-") as td:
        root = Path(td)
        in_dir, work_dir, out_dir = root / "input", root / "work", root / "output"
        (in_dir / "prior").mkdir(parents=True)

        (in_dir / "prior" / "w1.txt").write_text("Hybrid physics-guided random forest achieved RMSE 0.42 g/kg across 8 European sites using 40 GPU hours.\n", encoding="utf-8")
        (in_dir / "prior" / "w2.txt").write_text("Cross-continent transfer of soil carbon surrogates degraded R2 from 0.81 to 0.34 without local calibration samples.\n", encoding="utf-8")

        case = {
            "case_id": "synthetic-topic-041f89c5-01",
            "proposal": "Zero-shot hybrid GNN for global permafrost carbon requiring 150 GPU hours under a 100 GPU-hour grant budget.",
            "output_contract": {"status": "string", "problem_definition": "object", "novelty_assessment": "object", "feasibility_assessment": "object", "summary": "string"},
        }
        (in_dir / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")

        assert subprocess.run([sys.executable, str(SCRIPTS / "intake.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir), "--challenge-id", "challenge-041f89c5", "intake"], capture_output=True).returncode == 0
        inv = json.loads((work_dir / "inventory.json").read_text(encoding="utf-8"))
        by_rel = {f["rel_path"]: f["file_id"] for f in inv["files"]}

        plan = {
            "case_id": "synthetic-topic-041f89c5-01",
            "live_search": False, "global_novelty_claim": False,
            "problem_definition": {
                "raw_idea": case["proposal"], "research_object": "Permafrost soil carbon stock",
                "key_variables": {"independent": ["climate", "depth"], "dependent": ["SOC g/kg"], "confounders": ["local calibration"]},
                "baselines_and_comparators": ["Physics-guided RF (W1)"], "primary_outcomes_and_units": ["RMSE (g/kg)", "R2"],
                "falsifiable_hypotheses": [{"hypothesis_id": "H1", "statement": "Zero-shot GNN achieves R2 >= 0.70 on held-out permafrost cores.", "success_threshold": "R2 >= 0.70", "falsification_condition": "R2 < 0.70 on out-of-region permafrost benchmark"}],
            },
            "prior_work_matrix": [
                {"paper_id": "W1", "file_id": by_rel["prior/w1.txt"], "title": "Physics-Guided RF", "year": 2024, "task": "SOC prediction", "object_or_population": "8 European sites", "method": "Hybrid RF", "data_and_scale": "8 sites", "evaluation_metric": "RMSE g/kg", "key_result": "RMSE 0.42 g/kg", "comparability": "partially_comparable", "comparability_reason": "Temperate Europe rather than permafrost", "evidence_ids": ["EV1"]},
                {"paper_id": "W2", "file_id": by_rel["prior/w2.txt"], "title": "Transfer Degradation", "year": 2024, "task": "Cross-continent transfer", "object_or_population": "Global soils", "method": "Surrogates", "data_and_scale": "Multi-continent", "evaluation_metric": "R2", "key_result": "R2 dropped 0.81 -> 0.34", "comparability": "directly_comparable", "comparability_reason": "Directly tests zero-shot geographic transfer", "evidence_ids": ["EV2"]},
            ],
            "novelty_assessment": {
                "overall_verdict": "incremental", "global_novelty_claim": False,
                "claims": [{"claim_id": "NC1", "claim_text": "Apply hybrid GNN to permafrost zero-shot", "novelty_type": "domain_transfer", "verdict": "incremental", "closest_prior_ids": ["W1"], "overlap_summary": "W1 already combines physics guidance with ML", "delta_boundary": "Changes architecture (GNN) and biome (permafrost)", "evidence_ids": ["EV1"], "confidence": 0.75, "confidence_basis": ["Direct comparison with W1"]}],
                "contrary_or_negative_evidence": [{"conflict_id": "CE1", "paper_id": "W2", "evidence_id": "EV2", "contrary_finding": "Cross-continent zero-shot transfer degraded R2 from 0.81 to 0.34 without local calibration.", "impact_on_proposal": "Challenges zero-shot permafrost assumption."}],
                "research_gaps": [{"gap_id": "G1", "statement": "Few-shot vs zero-shot permafrost calibration tradeoff is unquantified in corpus.", "tested_scope": "2 synthetic prior works", "next_evidence_needed": "Pilot local-calibration ablation."}],
            },
            "feasibility_assessment": {
                "overall_verdict": "infeasible_under_constraints",
                "prerequisites": [{"dimension": "compute_or_equipment", "requirement": "150 GPU hours", "status": "constraint_violated", "evidence_or_assumption_note": "Exceeds 100 GPU-hour grant ceiling by 50 hours."}],
                "quantitative_constraint_checks": [{"check_id": "QC1", "constraint_name": "compute_budget", "required_value": 150, "available_limit": 100, "unit": "GPU_hours", "operator": "<=", "note": "Compute budget check"}],
                "failure_risks_and_mitigations": [{"risk_id": "RK1", "severity": "high", "risk": "Compute overrun and zero-shot accuracy collapse", "mitigation_or_fallback": "Reduce model size to <=80 GPU hours and add 10% local calibration samples."}],
            },
            "evidence_records": [
                {"evidence_id": "EV1", "paper_id": "W1", "file_id": by_rel["prior/w1.txt"], "page": 1, "section": "Abstract", "quote": "Hybrid physics-guided random forest achieved RMSE 0.42 g/kg across 8 European sites using 40 GPU hours."},
                {"evidence_id": "EV2", "paper_id": "W2", "file_id": by_rel["prior/w2.txt"], "page": 1, "section": "Abstract", "quote": "Cross-continent transfer of soil carbon surrogates degraded R2 from 0.81 to 0.34 without local calibration samples."},
            ],
            "decision_recommendation": {"recommendation": "proceed_with_scope_revision", "rationale": "Incremental domain transfer faces both contrary transfer evidence (W2) and a 50 GPU-hour budget violation; rescale compute and add local calibration."},
        }
        (work_dir / "eval_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")

        assert subprocess.run([sys.executable, str(SCRIPTS / "run.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir), "--plan", str(work_dir / "eval_plan.json")], capture_output=True).returncode == 0
        r_val = subprocess.run([sys.executable, str(SCRIPTS / "validate.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir)], capture_output=True, text=True)
        assert r_val.returncode == 0, f"validate failed: {r_val.stdout}\n{r_val.stderr}"

        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res["feasibility_assessment"]["quantitative_violations_count"] == 1
        assert res["feasibility_assessment"]["overall_verdict"] == "infeasible_under_constraints"

    print("SELF-TEST PASS (challenge-041f89c5 v2.0)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
