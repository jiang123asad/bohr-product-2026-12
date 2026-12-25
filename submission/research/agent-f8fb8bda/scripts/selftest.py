#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end self-test for agent-f8fb8bda v2.0."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="selftest-f8fb8bda-") as td:
        root = Path(td)
        in_dir, work_dir, out_dir = root / "input", root / "work", root / "output"
        (in_dir / "papers").mkdir(parents=True)

        (in_dir / "papers" / "study_a.txt").write_text("In temperate loam plots, biochar at 20 t/ha increased SOC by 14.2% over 3 years (p=0.01).\n", encoding="utf-8")
        (in_dir / "papers" / "study_b.txt").write_text("In sandy arid soils, biochar at 5 t/ha showed no significant SOC change after 1 year (p=0.44).\n", encoding="utf-8")

        case = {
            "case_id": "synthetic-dr-f8fb8bda-01",
            "research_question": "Does biochar increase soil organic carbon across climates?",
            "output_contract": {"status": "string", "sub_questions": "array", "evidence_matrix": "array", "claims": "array", "summary": "string"},
        }
        (in_dir / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")

        assert subprocess.run([sys.executable, str(SCRIPTS / "intake.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir), "--challenge-id", "agent-f8fb8bda", "intake"], capture_output=True).returncode == 0
        inv = json.loads((work_dir / "inventory.json").read_text(encoding="utf-8"))
        by_rel = {f["rel_path"]: f["file_id"] for f in inv["files"]}

        plan = {
            "case_id": "synthetic-dr-f8fb8bda-01",
            "research_question": case["research_question"],
            "sub_questions": [
                {"sub_question_id": "SQ1", "question": "What SOC effect sizes are reported?", "depends_on": [], "parallel_group": 1, "target_evidence": "SOC % change", "stopping_condition": "all 2 files read"},
                {"sub_question_id": "SQ2", "question": "Why do reported SOC effects diverge across studies?", "depends_on": ["SQ1"], "parallel_group": 2, "target_evidence": "soil type, dose, duration", "stopping_condition": "conflict matrix built"},
            ],
            "retrieval_plan": {
                "live_search_executed": False, "corpus_records_total": 2, "unique_works_total": 2,
                "batches": [{"batch_id": "B1", "sub_question_ids": ["SQ1", "SQ2"], "mode": "executed_closed_corpus", "query_or_scope": "all supplied files", "status": "completed", "yield_count": 2}],
                "screening_summary": [
                    {"record_id": "R1", "file_id": by_rel["papers/study_a.txt"], "work_id": "W1", "decision": "include", "reason": "Primary field SOC trial"},
                    {"record_id": "R2", "file_id": by_rel["papers/study_b.txt"], "work_id": "W2", "decision": "include", "reason": "Primary field SOC trial"},
                ],
            },
            "evidence_matrix": [
                {"evidence_id": "EV1", "sub_question_ids": ["SQ1", "SQ2"], "record_id": "R1", "work_id": "W1", "file_id": by_rel["papers/study_a.txt"], "page": 1, "section_or_table": "Results", "basis": "full_text", "study_design": "experiment", "population_or_system": "temperate loam", "intervention_or_method": "biochar 20 t/ha", "comparator": "control", "outcome_and_units": "SOC % change", "reported_value": "+14.2% (p=0.01)", "direction": "increase", "time_window": "3 years", "quote": "biochar at 20 t/ha increased SOC by 14.2% over 3 years (p=0.01)."},
                {"evidence_id": "EV2", "sub_question_ids": ["SQ1", "SQ2"], "record_id": "R2", "work_id": "W2", "file_id": by_rel["papers/study_b.txt"], "page": 1, "section_or_table": "Results", "basis": "full_text", "study_design": "experiment", "population_or_system": "sandy arid soils", "intervention_or_method": "biochar 5 t/ha", "comparator": "control", "outcome_and_units": "SOC % change", "reported_value": "no significant change (p=0.44)", "direction": "no_effect", "time_window": "1 year", "quote": "biochar at 5 t/ha showed no significant SOC change after 1 year (p=0.44)."},
            ],
            "conflicts": [
                {"conflict_id": "CF1", "sub_question_id": "SQ2", "evidence_ids_side_a": ["EV1"], "evidence_ids_side_b": ["EV2"], "comparability_check": {"population_match": "different", "method_match": "different", "design_match": "same", "comparator_match": "same", "outcome_unit_match": "same", "time_window_match": "different"}, "conflict_type": "population_or_method_heterogeneity", "synthesis_explanation": "Divergence coincides with soil texture (loam vs sandy), dosage (20 vs 5 t/ha), and horizon (3 vs 1 yr)."}
            ],
            "claims": [
                {"claim_id": "CL1", "sub_question_ids": ["SQ1", "SQ2"], "kind": "inferred", "statement": "Within the 2-study corpus, SOC response depends on dosage, soil texture, and duration; findings are heterogeneous rather than a matched contradiction.", "evidence_ids": ["EV1", "EV2"], "scope": "2 supplied synthetic papers", "confidence": 0.78, "confidence_basis": ["Both primary sources verified verbatim"]}
            ],
            "research_gaps": [{"gap_id": "G1", "sub_question_id": "SQ2", "gap_type": "no_corpus_evidence", "statement": "No matched-dose multi-climate trial exists in this snapshot.", "tested_bounds": "Checked both supplied files", "next_decisive_evidence": "Factorial dose x climate field experiment."}],
        }
        (work_dir / "synthesis_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")

        assert subprocess.run([sys.executable, str(SCRIPTS / "run.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir), "--plan", str(work_dir / "synthesis_plan.json")], capture_output=True).returncode == 0
        r_val = subprocess.run([sys.executable, str(SCRIPTS / "validate.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir)], capture_output=True, text=True)
        assert r_val.returncode == 0, f"validate failed: {r_val.stdout}\n{r_val.stderr}"

    print("SELF-TEST PASS (agent-f8fb8bda v2.0)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
