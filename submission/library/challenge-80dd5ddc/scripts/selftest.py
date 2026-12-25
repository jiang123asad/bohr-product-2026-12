#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end self-test for challenge-80dd5ddc v2.0."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="selftest-80dd5ddc-") as td:
        root = Path(td)
        in_dir = root / "input"
        work_dir = root / "work"
        out_dir = root / "output"
        (in_dir / "docs").mkdir(parents=True)

        (in_dir / "docs" / "protocol_v1.md").write_text("# Protocol v1\n\n## Setup\nEach incubation batch used 12 glass jars at 25 C.\n", encoding="utf-8")
        (in_dir / "docs" / "protocol_v2.md").write_text("# Protocol v2\n\n## Setup\nEach incubation batch used 16 glass jars at 25 C, superseding v1.\n", encoding="utf-8")
        (in_dir / "docs" / "results_a.md").write_text("# Results A\n\n## CO2 Flux\nCO2 efflux increased by 32% at week 4 (p = 0.03).\n", encoding="utf-8")
        (in_dir / "docs" / "results_b.md").write_text("# Results B\n\n## CO2 Flux\nCO2 efflux showed no significant difference at week 4 (p = 0.21).\n", encoding="utf-8")

        case = {
            "case_id": "synthetic-kb-80dd5ddc-01",
            "output_contract": {"status": "string", "answers": "array", "summary": "string"},
            "questions": [
                {"id": "Q1", "question": "How many glass jars are used in the latest protocol?"},
                {"id": "Q2", "question": "What happened to CO2 efflux at week 4?"},
                {"id": "Q3", "question": "What is the optimal nitrogen fertilization rate?"},
            ],
        }
        (in_dir / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")

        assert subprocess.run([sys.executable, str(SCRIPTS / "intake.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir), "--challenge-id", "challenge-80dd5ddc", "intake"], capture_output=True).returncode == 0
        assert subprocess.run([sys.executable, str(SCRIPTS / "run.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir), "--stage", "index"], capture_output=True).returncode == 0

        # Test generated search_kb.py CLI directly
        q_proc = subprocess.run([sys.executable, str(out_dir / "search_kb.py"), "--index", str(out_dir / "kb_index.json"), "--query", "glass jars"], capture_output=True, text=True)
        assert q_proc.returncode == 0
        q_res = json.loads(q_proc.stdout)
        assert q_res["hits"] and "16 glass jars" in q_res["hits"][0]["text"]

        inv = json.loads((work_dir / "inventory.json").read_text(encoding="utf-8"))
        by_rel = {f["rel_path"]: f["file_id"] for f in inv["files"]}
        qa_plan = {
            "case_id": "synthetic-kb-80dd5ddc-01",
            "answers": [
                {
                    "question_id": "Q1", "question": case["questions"][0]["question"],
                    "answer_status": "answered_verified", "answer_summary": "The latest protocol (v2) specifies 16 glass jars per batch.",
                    "version_scope": "latest_canonical", "version_note": "Superseded protocol_v1 (12 jars) excluded.",
                    "citations": [{"evidence_id": "Q1-E1", "file_id": by_rel["docs/protocol_v2.md"], "rel_path": "docs/protocol_v2.md", "version": "v2", "page": 1, "section": "Setup", "paragraph": 1, "line_start": 4, "line_end": 4, "locator": f"{by_rel['docs/protocol_v2.md']}#v2/p1/§Setup/¶1/L4-L4", "quote": "Each incubation batch used 16 glass jars at 25 C, superseding v1.", "support_role": "direct_support"}],
                    "conflicts": [], "missing_or_restricted": "", "confidence": 0.94, "confidence_basis": ["Direct canonical v2 statement"],
                },
                {
                    "question_id": "Q2", "question": case["questions"][1]["question"],
                    "answer_status": "conflicting_evidence", "answer_summary": "Sources disagree on week 4 CO2 efflux: Results A reports a 32% increase (p=0.03), whereas Results B reports no significant difference (p=0.21).",
                    "version_scope": "latest_canonical", "version_note": "",
                    "citations": [
                        {"evidence_id": "Q2-E1", "file_id": by_rel["docs/results_a.md"], "rel_path": "docs/results_a.md", "version": "v1", "page": 1, "section": "CO2 Flux", "paragraph": 1, "locator": f"{by_rel['docs/results_a.md']}#v1/p1", "quote": "CO2 efflux increased by 32% at week 4 (p = 0.03).", "support_role": "conflicting_side_a"},
                        {"evidence_id": "Q2-E2", "file_id": by_rel["docs/results_b.md"], "rel_path": "docs/results_b.md", "version": "v1", "page": 1, "section": "CO2 Flux", "paragraph": 1, "locator": f"{by_rel['docs/results_b.md']}#v1/p1", "quote": "CO2 efflux showed no significant difference at week 4 (p = 0.21).", "support_role": "conflicting_side_b"},
                    ],
                    "conflicts": [{"conflict_id": "CF001", "description": "32% increase (p=0.03) vs no significant difference (p=0.21)", "evidence_ids": ["Q2-E1", "Q2-E2"], "resolution": "unresolved_reported_both_sides"}],
                    "missing_or_restricted": "", "confidence": 0.5, "confidence_basis": ["Conflicting primary results across two documents"],
                },
                {
                    "question_id": "Q3", "question": case["questions"][2]["question"],
                    "answer_status": "not_in_library", "answer_summary": "Not in library: no supplied document reports an optimal nitrogen fertilization rate.",
                    "version_scope": "latest_canonical", "version_note": "",
                    "citations": [], "conflicts": [],
                    "missing_or_restricted": "Checked protocol_v2, results_a, results_b; none mention nitrogen fertilization rates.",
                    "confidence": 0.0, "confidence_basis": ["Explicit abstention after full corpus check"],
                },
            ],
        }
        (work_dir / "qa_plan.json").write_text(json.dumps(qa_plan, ensure_ascii=False, indent=2), encoding="utf-8")

        r_fin = subprocess.run([sys.executable, str(SCRIPTS / "run.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir), "--stage", "finalize", "--qa-plan", str(work_dir / "qa_plan.json")], capture_output=True, text=True)
        assert r_fin.returncode == 0, f"finalize failed: {r_fin.stderr}"

        r_val = subprocess.run([sys.executable, str(SCRIPTS / "validate.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir)], capture_output=True, text=True)
        assert r_val.returncode == 0, f"validate failed: {r_val.stdout}\n{r_val.stderr}"

    print("SELF-TEST PASS (challenge-80dd5ddc v2.0)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
