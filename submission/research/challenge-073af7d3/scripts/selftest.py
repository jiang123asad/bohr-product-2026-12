#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end self-test verifying zero-clobber intake, direct contract authoring, and audit."""
import json, subprocess, sys, tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent

def main():
    with tempfile.TemporaryDirectory(prefix="selftest-v3-") as td:
        root = Path(td)
        in_dir, work_dir, out_dir = root / "input", root / "work", root / "output"
        (in_dir / "papers").mkdir(parents=True)
        out_dir.mkdir(parents=True)
        (in_dir / "papers" / "p1.txt").write_text("In 2024, neural surrogates reduced error by 18% but failed on permafrost sites.\n", encoding="utf-8")
        case = {"case_id": "synthetic-v3-01", "output_contract": {"status": "string", "main_result": "string", "evidence": "array", "uncertainty": "array"}}
        (in_dir / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")

        assert subprocess.run([sys.executable, str(SCRIPTS / "toolkit.py"), "--input", str(in_dir), "--work", str(work_dir), "intake"], capture_output=True).returncode == 0
        assert not (out_dir / "result.json").exists(), "intake must NEVER clobber or pre-create result.json"

        inv = json.loads((work_dir / "inventory.json").read_text(encoding="utf-8"))
        fid = next(f["file_id"] for f in inv["files"] if f["rel_path"] == "papers/p1.txt")

        # Simulate agent directly writing exact output_contract result.json
        res = {
            "case_id": "synthetic-v3-01",
            "status": "ok",
            "main_result": "Within the synthetic snapshot, neural surrogates reduced error by 18% while failing on permafrost sites.",
            "evidence": [{"evidence_id": "E1", "file_id": fid, "page": 1, "quote": "neural surrogates reduced error by 18% but failed on permafrost sites."}],
            "uncertainty": ["Bounded synthetic 1-file snapshot; field_wide=false."],
        }
        (out_dir / "result.json").write_text(json.dumps(res, indent=2), encoding="utf-8")

        r_aud = subprocess.run([sys.executable, str(SCRIPTS / "toolkit.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir), "audit"], capture_output=True, text=True)
        assert r_aud.returncode == 0, f"audit failed: {r_aud.stdout}\n{r_aud.stderr}"
        rep = json.loads(r_aud.stdout)
        assert rep["ok"] is True and rep["checks"]["quotes_verified"] == 1 and rep["checks"]["operations_log_present"] is True
    print("SELF-TEST PASS (v3.0)")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
