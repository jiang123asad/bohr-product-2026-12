#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end self-test for challenge-c050aaed v2.0."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="selftest-c050aaed-") as td:
        root = Path(td)
        in_dir = root / "input"
        work_dir = root / "work"
        out_dir = root / "output"
        (in_dir / "papers").mkdir(parents=True)

        p1 = in_dir / "papers" / "p1.txt"
        p1.write_text("Random forest reduced soil carbon prediction error by 18% across 12 temperate field sites.\n", encoding="utf-8")
        p1_copy = in_dir / "papers" / "p1_copy.txt"
        p1_copy.write_text(p1.read_text(encoding="utf-8"), encoding="utf-8")

        case = {
            "case_id": "synthetic-annot-c050aaed-01",
            "output_contract": {"status": "string", "annotations": "array", "structured_notes": "array", "summary": "string"},
            "documents": [
                {"document_id": "D1", "path": "papers/p1.txt", "title": "Soil Carbon ML", "version": "v1"},
                {"document_id": "D1_copy", "path": "papers/p1_copy.txt", "title": "Soil Carbon ML (dup)", "version": "v1"},
            ],
            "annotations": [
                {"id": "A1", "document_id": "D1", "page": 1, "type": "高亮", "color": "yellow", "quote": "Random forest reduced soil carbon prediction error by 18%", "note": "Strong field benchmark", "tags": ["ML", "Soil Organic Carbon"]},
                {"id": "A2", "document_id": "D1_copy", "page": 1, "type": "highlight", "color": "yellow", "quote": "Random forest reduced soil carbon prediction error by 18%", "note": "Strong field benchmark", "tags": ["机器学习"]},
                {"id": "A3", "document_id": "D1", "page": None, "type": "margin_note", "quote": "across 12 temperate field sites", "note": "Check sample size", "tags": ["statistics"]},
            ],
            "queries": [
                {"id": "Q1", "query": "random forest", "tags": ["machine-learning"]},
                {"id": "Q2", "query": "quantum tunneling"},
            ],
        }
        (in_dir / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")

        assert subprocess.run([sys.executable, str(SCRIPTS / "intake.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir), "--challenge-id", "challenge-c050aaed", "intake"], capture_output=True).returncode == 0
        assert subprocess.run([sys.executable, str(SCRIPTS / "run.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir), "--stage", "extract"], capture_output=True).returncode == 0

        inv = json.loads((work_dir / "inventory.json").read_text(encoding="utf-8"))
        by_rel = {f["rel_path"]: f["file_id"] for f in inv["files"]}
        notes_plan = {
            "case_id": "synthetic-annot-c050aaed-01",
            "structured_notes": [
                {
                    "note_id": "N001", "category": "finding", "title": "Random forest field error reduction",
                    "claim": "Random forest achieved an 18% reduction in soil carbon prediction error across 12 temperate field sites.",
                    "annotation_ids": ["A1"], "document_id": "D1", "document_version": "v1",
                    "evidence": [{"file_id": by_rel["papers/p1.txt"], "page": 1, "quote": "Random forest reduced soil carbon prediction error by 18% across 12 temperate field sites."}],
                    "tags": ["machine-learning", "soil-carbon"], "entities": ["random forest", "temperate field sites"], "confidence": 0.92,
                }
            ],
            "knowledge_links": [],
        }
        (work_dir / "notes_plan.json").write_text(json.dumps(notes_plan, ensure_ascii=False, indent=2), encoding="utf-8")

        r_fin = subprocess.run([sys.executable, str(SCRIPTS / "run.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir), "--stage", "finalize", "--notes-plan", str(work_dir / "notes_plan.json")], capture_output=True, text=True)
        assert r_fin.returncode == 0, f"finalize failed: {r_fin.stderr}"

        r_val = subprocess.run([sys.executable, str(SCRIPTS / "validate.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir)], capture_output=True, text=True)
        assert r_val.returncode == 0, f"validate failed: {r_val.stdout}\n{r_val.stderr}"

        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res["counts"]["duplicate_groups"] == 1
        assert res["queries"][0]["no_match"] is False
        assert res["queries"][1]["no_match"] is True

    print("SELF-TEST PASS (challenge-c050aaed v2.0)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
