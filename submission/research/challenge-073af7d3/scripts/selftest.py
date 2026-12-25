#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end self-test for challenge-073af7d3 v2.0."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="selftest-073af7d3-") as td:
        root = Path(td)
        in_dir, work_dir, out_dir = root / "input", root / "work", root / "output"
        (in_dir / "sources").mkdir(parents=True)

        (in_dir / "sources" / "p1_2020.txt").write_text("2020 Process-based incubation model established baseline soil organic carbon decay rates.\n", encoding="utf-8")
        (in_dir / "sources" / "p2_2024.txt").write_text("2024 Foundation neural surrogates replaced hand-tuned soil carbon models but failed on permafrost cores.\n", encoding="utf-8")

        case = {
            "case_id": "synthetic-trend-073af7d3-01",
            "topic": "Soil carbon modeling evolution",
            "output_contract": {"status": "string", "time_trends": "object", "topic_evolution": "array", "research_gaps": "array", "summary": "string"},
        }
        (in_dir / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")

        assert subprocess.run([sys.executable, str(SCRIPTS / "intake.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir), "--challenge-id", "challenge-073af7d3", "intake"], capture_output=True).returncode == 0
        inv = json.loads((work_dir / "inventory.json").read_text(encoding="utf-8"))
        by_rel = {f["rel_path"]: f["file_id"] for f in inv["files"]}

        plan = {
            "case_id": "synthetic-trend-073af7d3-01",
            "topic": "Soil carbon modeling evolution",
            "date_basis_disclosure": "Journal publication years verified from source texts.",
            "problem_decomposition": [{"sub_question_id": "SQ1", "question": "How did modeling paradigms shift from 2020 to 2024?", "target_dimension": "topic_evolution"}],
            "papers": [
                {"paper_id": "P1", "file_id": by_rel["sources/p1_2020.txt"], "title": "Process Baseline", "year": 2020, "date_basis": "published", "venue": "Soil Bio", "primary_theme": "process_models", "method_family": "process_based"},
                {"paper_id": "P2", "file_id": by_rel["sources/p2_2024.txt"], "title": "Neural Surrogates", "year": 2024, "date_basis": "published", "venue": "GCB", "primary_theme": "neural_surrogates", "method_family": "neural_network"},
            ],
            "themes": [
                {"theme_id": "process_models", "label": "Process-Based Models", "evolution_pattern": "declining", "phase_transitions": "Dominant in early window (2020), superseded by surrogates in 2024.", "terminology_drift": [{"earlier_term": "hand-tuned soil carbon models", "later_term": "foundation neural surrogates", "evidence_ids": ["EV2"]}]},
                {"theme_id": "neural_surrogates", "label": "Neural Surrogates", "evolution_pattern": "emerging", "phase_transitions": "Emerged in 2024 window.", "terminology_drift": []},
            ],
            "representative_works": [
                {"paper_id": "P1", "phase_or_theme": "early/process_models", "criteria": ["foundational_method_origin"], "selection_rationale": "Established baseline decay rates.", "evidence_ids": ["EV1"]},
                {"paper_id": "P2", "phase_or_theme": "late/neural_surrogates", "criteria": ["turning_point", "most_recent_frontier"], "selection_rationale": "Marked shift to neural surrogates and exposed permafrost failure regime.", "evidence_ids": ["EV2"]},
            ],
            "evidence_records": [
                {"evidence_id": "EV1", "paper_id": "P1", "file_id": by_rel["sources/p1_2020.txt"], "page": 1, "quote": "Process-based incubation model established baseline soil organic carbon decay rates.", "supports_dimension": "representative_work"},
                {"evidence_id": "EV2", "paper_id": "P2", "file_id": by_rel["sources/p2_2024.txt"], "page": 1, "quote": "Foundation neural surrogates replaced hand-tuned soil carbon models but failed on permafrost cores.", "supports_dimension": "research_gap"},
            ],
            "conflicts": [],
            "research_gaps": [{"gap_id": "G1", "gap_type": "method_failure_regime", "statement": "Neural surrogates failed on permafrost cores in this corpus.", "supporting_evidence_ids": ["EV2"], "tested_scope_and_exclusions": "Scoped to 2 supplied synthetic papers; does not establish global absence.", "next_evidence_needed": "Cross-biome permafrost validation studies."}],
            "synthesized_claims": [{"claim_id": "CL1", "kind": "observed", "statement": "Within the 2-paper corpus (2020-2024), modeling shifted from process-based to neural surrogates while permafrost performance remained unresolved.", "evidence_ids": ["EV1", "EV2"], "field_wide": False, "confidence": 0.78, "confidence_basis": ["Both corpus sources verified verbatim"]}],
        }
        (work_dir / "trend_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")

        assert subprocess.run([sys.executable, str(SCRIPTS / "run.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir), "--plan", str(work_dir / "trend_plan.json")], capture_output=True).returncode == 0
        r_val = subprocess.run([sys.executable, str(SCRIPTS / "validate.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir)], capture_output=True, text=True)
        assert r_val.returncode == 0, f"validate failed: {r_val.stdout}\n{r_val.stderr}"

    print("SELF-TEST PASS (challenge-073af7d3 v2.0)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
