#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end self-test for challenge-c050aaed v5.0."""
import json, subprocess, sys, tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent

def main():
    with tempfile.TemporaryDirectory(prefix="selftest-c050aaed-v5-") as td:
        root = Path(td)
        in_dir, work_dir, out_dir = root / "input", root / "work", root / "output"
        (in_dir / "papers").mkdir(parents=True)
        out_dir.mkdir(parents=True)
        (in_dir / "papers" / "p1.txt").write_text("Random forest reduced soil carbon prediction error by 18% across 12 temperate field sites.\n", encoding="utf-8")
        case = {
            "case_id": "synthetic-annot-v5-01",
            "output_contract": {"status": "string", "summary": "string", "structured_notes": "array"},
            "annotations": [
                {"id": "A1", "document_id": "papers/p1.txt", "page": 1, "type": "高亮", "color": "yellow", "quote": "Random forest reduced soil carbon prediction error by 18%", "note": "Strong field result", "tags": ["ML", "soil-carbon"]},
                {"id": "A2", "document_id": "papers/p1.txt", "page": None, "type": "margin_note", "quote": "across 12 temperate field sites", "note": "Verify sample size", "tags": ["statistics"]},
            ],
        }
        (in_dir / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")

        assert subprocess.run([sys.executable, str(SCRIPTS / "toolkit.py"), "--input", str(in_dir), "--work", str(work_dir), "intake"], capture_output=True).returncode == 0
        assert subprocess.run([sys.executable, str(SCRIPTS / "toolkit.py"), "--work", str(work_dir), "summary-all", "--lines", "10"], capture_output=True).returncode == 0
        ea = subprocess.run([sys.executable, str(SCRIPTS / "toolkit.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir), "extract-annots"], capture_output=True, text=True)
        assert ea.returncode == 0 and json.loads(ea.stdout)["verified_same_page"] == 1
        assert not (out_dir / "result.json").exists(), "extract-annots must never clobber result.json"

        inv = json.loads((work_dir / "inventory.json").read_text(encoding="utf-8"))
        fid = next(f["file_id"] for f in inv["files"] if f["rel_path"] == "papers/p1.txt")
        res = {
            "case_id": "synthetic-annot-v5-01",
            "status": "partial",
            "summary": "Extracted 2 annotations (1 verified on page 1, 1 unlocated), distilled 1 structured note, and shipped query_annotations.py CLI.",
            "structured_notes": [{"note_id": "N1", "category": "finding", "annotation_ids": ["A1"], "file_id": fid, "page": 1, "quote": "Random forest reduced soil carbon prediction error by 18%"}],
        }
        (out_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        aud = subprocess.run([sys.executable, str(SCRIPTS / "toolkit.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir), "audit"], capture_output=True, text=True)
        assert aud.returncode == 0, f"audit failed: {aud.stdout}\n{aud.stderr}"
        rep = json.loads(aud.stdout)
        assert rep["ok"] is True and rep["zero_warnings"] is True and rep["checks"].get("query_annotations.py_ok") is True
    print("SELF-TEST PASS (c050aaed v5.0)")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
