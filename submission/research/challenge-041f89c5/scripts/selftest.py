#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end self-test for v4.0 zero-clobber direct-contract package."""
import json, subprocess, sys, tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
MODE = "constraints"

def main():
    with tempfile.TemporaryDirectory(prefix="selftest-v4-") as td:
        root = Path(td)
        in_dir, work_dir, out_dir = root / "input", root / "work", root / "output"
        (in_dir / "docs").mkdir(parents=True)
        out_dir.mkdir(parents=True)
        (in_dir / "docs" / "study_v1.md").write_text("# Protocol v1\nBatch used 12 glass jars at 25 C.\n", encoding="utf-8")
        (in_dir / "docs" / "study_v2.md").write_text("# Protocol v2\nBatch used 16 glass jars at 25 C, superseding v1, with 40 GPU hours.\n", encoding="utf-8")
        case = {"case_id": "synthetic-v4-test", "output_contract": {"status": "string", "summary": "string", "evidence": "array"}}
        (in_dir / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")

        assert subprocess.run([sys.executable, str(SCRIPTS / "toolkit.py"), "--input", str(in_dir), "--work", str(work_dir), "intake"], capture_output=True).returncode == 0
        assert not (out_dir / "result.json").exists(), "intake must never clobber result.json"

        inv = json.loads((work_dir / "inventory.json").read_text(encoding="utf-8"))
        by_rel = {f["rel_path"]: f["file_id"] for f in inv["files"]}
        fid2 = by_rel["docs/study_v2.md"]

        # Test read-batch efficiency command
        rb = subprocess.run([sys.executable, str(SCRIPTS / "toolkit.py"), "--work", str(work_dir), "read-batch", by_rel["docs/study_v1.md"], fid2, "--max-lines", "50"], capture_output=True, text=True)
        assert rb.returncode == 0 and "16 glass jars" in rb.stdout

        if MODE == "kb":
            assert subprocess.run([sys.executable, str(SCRIPTS / "toolkit.py"), "--work", str(work_dir), "--out", str(out_dir), "build-kb"], capture_output=True).returncode == 0
            q = subprocess.run([sys.executable, str(out_dir / "search_kb.py"), "--index", str(out_dir / "kb_index.json"), "--query", "glass jars"], capture_output=True, text=True)
            assert q.returncode == 0 and "16 glass jars" in q.stdout
        elif MODE == "prisma":
            sc = [
                {"record_id": "R1", "is_duplicate": False, "stage1_ta_decision": "include", "stage2_ft_decision": "include"},
                {"record_id": "R2", "is_duplicate": True, "stage1_ta_decision": "duplicate", "stage2_ft_decision": "not_applicable"},
            ]
            (out_dir / "screening.jsonl").write_text("\n".join(json.dumps(x) for x in sc) + "\n", encoding="utf-8")
            cp = subprocess.run([sys.executable, str(SCRIPTS / "toolkit.py"), "check-prisma", "--screening", str(out_dir / "screening.jsonl")], capture_output=True, text=True)
            assert cp.returncode == 0 and json.loads(cp.stdout)["reconciled"] is True
        elif MODE == "constraints":
            cs = [{"check_id": "C1", "constraint_name": "compute", "required_value": 40, "available_limit": 100, "operator": "<="}]
            (work_dir / "constraints.json").write_text(json.dumps(cs), encoding="utf-8")
            cc = subprocess.run([sys.executable, str(SCRIPTS / "toolkit.py"), "check-constraints", "--spec", str(work_dir / "constraints.json")], capture_output=True, text=True)
            assert cc.returncode == 0 and json.loads(cc.stdout)["violations"] == 0

        res = {
            "case_id": "synthetic-v4-test",
            "status": "ok",
            "live_search": False,
            "summary": "Verified canonical v2 protocol using 16 glass jars and 40 GPU hours.",
            "evidence": [{"evidence_id": "E1", "file_id": fid2, "page": 1, "quote": "Batch used 16 glass jars at 25 C, superseding v1, with 40 GPU hours."}],
        }
        (out_dir / "result.json").write_text(json.dumps(res, indent=2), encoding="utf-8")

        aud = subprocess.run([sys.executable, str(SCRIPTS / "toolkit.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir), "audit"], capture_output=True, text=True)
        assert aud.returncode == 0, f"audit failed: {aud.stdout}\n{aud.stderr}"
        rep = json.loads(aud.stdout)
        assert rep["ok"] is True and rep["zero_warnings"] is True and rep["checks"]["quotes_verified"] == 1
    print("SELF-TEST PASS (v4.0 " + MODE + ")")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
