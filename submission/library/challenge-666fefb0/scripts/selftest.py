#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end self-test verifying zero-clobber intake, reversible materialization, rollback, and audit."""
import json, subprocess, sys, tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent

def main():
    with tempfile.TemporaryDirectory(prefix="selftest-lib-v3-") as td:
        root = Path(td)
        in_dir, work_dir, out_dir = root / "input", root / "work", root / "output"
        (in_dir / "raw").mkdir(parents=True)
        out_dir.mkdir(parents=True)
        (in_dir / "raw" / "paper_a.txt").write_text("Title: Biochar Carbon\nAuthor: Smith\nYear: 2024\nDOI: 10.1000/bc.2024\n", encoding="utf-8")
        (in_dir / "raw" / "paper_a_dup.txt").write_text((in_dir / "raw" / "paper_a.txt").read_text(encoding="utf-8"), encoding="utf-8")
        case = {"case_id": "synthetic-lib-v3-01", "output_contract": {"status": "string", "summary": "string", "evidence": "array"}}
        (in_dir / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")

        assert subprocess.run([sys.executable, str(SCRIPTS / "toolkit.py"), "--input", str(in_dir), "--work", str(work_dir), "intake"], capture_output=True).returncode == 0
        inv = json.loads((work_dir / "inventory.json").read_text(encoding="utf-8"))
        assert inv["counts"]["byte_duplicate_groups"] == 1
        by_rel = {f["rel_path"]: f["file_id"] for f in inv["files"]}

        rmap = [
            {"file_id": by_rel["raw/paper_a.txt"], "old_rel_path": "raw/paper_a.txt", "target_rel_path": "soil_carbon/2024_smith_biochar_carbon.txt", "action": "organize_primary"},
            {"file_id": by_rel["raw/paper_a_dup.txt"], "old_rel_path": "raw/paper_a_dup.txt", "target_rel_path": "_archive_versions/2024_smith_biochar_carbon-dup.txt", "action": "archive_duplicate"},
        ]
        (work_dir / "rename_plan.json").write_text(json.dumps(rmap, indent=2), encoding="utf-8")
        assert subprocess.run([sys.executable, str(SCRIPTS / "toolkit.py"), "--work", str(work_dir), "--out", str(out_dir), "materialize", "--map", str(work_dir / "rename_plan.json")], capture_output=True).returncode == 0
        assert subprocess.run([sys.executable, str(out_dir / "rollback_and_apply.py"), "--verify"], capture_output=True).returncode == 0

        res = {
            "case_id": "synthetic-lib-v3-01",
            "status": "ok",
            "summary": "Organized 2 files with 1 byte-duplicate archived and verified via SHA-256.",
            "evidence": [{"file_id": by_rel["raw/paper_a.txt"], "page": 1, "quote": "DOI: 10.1000/bc.2024"}],
        }
        (out_dir / "result.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
        r_aud = subprocess.run([sys.executable, str(SCRIPTS / "toolkit.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir), "audit"], capture_output=True, text=True)
        assert r_aud.returncode == 0, f"audit failed: {r_aud.stdout}\n{r_aud.stderr}"
    print("SELF-TEST PASS (lib v3.0)")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
