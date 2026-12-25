#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end self-test for challenge-51977f9b v2.0."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="selftest-51977f9b-") as td:
        root = Path(td)
        in_dir, work_dir, out_dir = root / "input", root / "work", root / "output"
        (in_dir / "papers").mkdir(parents=True)

        (in_dir / "papers" / "r1.txt").write_text("Randomized controlled field trial (n=48 plots): drip irrigation increased wheat yield by 11% (p=0.02). Allocation was randomized with blinded yield weighing.\n", encoding="utf-8")
        (in_dir / "papers" / "r2.txt").write_text("Narrative review of historical irrigation practices without primary experimental data.\n", encoding="utf-8")

        case = {
            "case_id": "synthetic-sr-51977f9b-01",
            "review_question": "Does drip irrigation increase wheat yield in randomized field trials?",
            "output_contract": {"status": "string", "prisma_flow": "object", "extracted_studies": "array", "quality_appraisal": "array", "summary": "string"},
        }
        (in_dir / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")

        assert subprocess.run([sys.executable, str(SCRIPTS / "intake.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir), "--challenge-id", "challenge-51977f9b", "intake"], capture_output=True).returncode == 0
        inv = json.loads((work_dir / "inventory.json").read_text(encoding="utf-8"))
        by_rel = {f["rel_path"]: f["file_id"] for f in inv["files"]}

        plan = {
            "case_id": "synthetic-sr-51977f9b-01",
            "review_question": case["review_question"],
            "live_search": False, "dual_human_screening": False,
            "search_strategy": {"queries": [{"database": "PubMed", "execution_status": "prospective_protocol", "boolean_string": "(\"drip irrigation\"[tiab]) AND (wheat[tiab]) AND (randomized[tiab])", "fields_and_filters": "Title/Abstract, 2018-2026", "segment_rationale": "Combines intervention, crop, and RCT design"}]},
            "eligibility_criteria": {"include": [{"clause_id": "I1", "dimension": "design", "rule": "Randomized field trial"}], "exclude": [{"clause_id": "E1", "dimension": "design", "rule": "Narrative review without primary data"}]},
            "screening_records": [
                {"record_id": "R1", "file_id": by_rel["papers/r1.txt"], "work_id": "W1", "title": "Wheat Drip RCT", "year": 2024, "is_duplicate": False, "duplicate_of": None, "stage1_ta_decision": "include", "stage1_reason_code": "all_ta_met", "fulltext_available": True, "stage2_ft_decision": "include", "stage2_reason_code": "all_ft_met", "final_decision": "include", "reviewer_source": "agent_skill_screen", "evidence": [{"file_id": by_rel["papers/r1.txt"], "page": 1, "quote": "Randomized controlled field trial (n=48 plots): drip irrigation increased wheat yield by 11% (p=0.02)."}]},
                {"record_id": "R2", "file_id": by_rel["papers/r2.txt"], "work_id": "W2", "title": "Narrative Review", "year": 2022, "is_duplicate": False, "duplicate_of": None, "stage1_ta_decision": "exclude", "stage1_reason_code": "E1", "fulltext_available": True, "stage2_ft_decision": "not_applicable", "stage2_reason_code": "not_applicable", "final_decision": "exclude", "reviewer_source": "agent_skill_screen", "evidence": [{"file_id": by_rel["papers/r2.txt"], "page": 1, "quote": "Narrative review of historical irrigation practices without primary experimental data."}]},
                {"record_id": "R3", "file_id": by_rel["papers/r1.txt"], "work_id": "W1", "title": "Wheat Drip RCT (dup)", "year": 2024, "is_duplicate": True, "duplicate_of": "R1", "stage1_ta_decision": "duplicate", "stage1_reason_code": "duplicate", "fulltext_available": False, "stage2_ft_decision": "not_applicable", "stage2_reason_code": "not_applicable", "final_decision": "exclude", "reviewer_source": "agent_skill_screen", "evidence": []},
            ],
            "extracted_studies": [{"record_id": "R1", "work_id": "W1", "study_design": "RCT", "population": "wheat field plots", "intervention": "drip irrigation", "comparator": "control", "outcome": "wheat yield", "sample_size": "48 plots", "effect_reported": "+11% (p=0.02)", "direction": "increase", "evidence_ids": ["EV1"]}],
            "quality_appraisal": [{"record_id": "R1", "instrument": "RoB 2", "domains": [{"domain": "randomization_and_detection", "judgment": "low", "locator": f"{by_rel['papers/r1.txt']}#p1", "quote": "Allocation was randomized with blinded yield weighing."}], "overall_quality": "high", "impact_on_synthesis": "Low bias supports directional yield finding within this single-study snapshot."}],
            "evidence_records": [{"evidence_id": "EV1", "record_id": "R1", "file_id": by_rel["papers/r1.txt"], "page": 1, "section": "Results", "quote": "drip irrigation increased wheat yield by 11% (p=0.02)."}],
            "conflicts": [],
            "synthesized_claims": [{"claim_id": "CL1", "kind": "observed", "statement": "1 included RCT reports an 11% wheat yield increase (p=0.02); vote-count only, no meta-analysis pooling.", "evidence_ids": ["EV1"], "confidence": 0.72, "confidence_basis": ["Single low-risk RCT verified verbatim"]}],
            "research_gaps": [{"gap_id": "G1", "statement": "Multi-site replication beyond 1 RCT is absent from this snapshot.", "tested_scope": "3 supplied records (2 unique works)", "next_evidence_needed": "Multi-region RCT synthesis."}],
        }
        (work_dir / "review_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")

        assert subprocess.run([sys.executable, str(SCRIPTS / "run.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir), "--plan", str(work_dir / "review_plan.json")], capture_output=True).returncode == 0
        r_val = subprocess.run([sys.executable, str(SCRIPTS / "validate.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir)], capture_output=True, text=True)
        assert r_val.returncode == 0, f"validate failed: {r_val.stdout}\n{r_val.stderr}"

    print("SELF-TEST PASS (challenge-51977f9b v2.0)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
