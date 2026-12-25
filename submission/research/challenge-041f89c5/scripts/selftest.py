#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end self-test for v5.0 zero-clobber direct-contract Skill package."""
import json, subprocess, sys, tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
MODE = "constraints"

def main():
    with tempfile.TemporaryDirectory(prefix="selftest-v5-") as td:
        root = Path(td)
        in_dir, work_dir, out_dir = root / "input", root / "work", root / "output"
        (in_dir / "docs").mkdir(parents=True)
        out_dir.mkdir(parents=True)
        (in_dir / "docs" / "paper_v1.txt").write_text("Title: Soil Carbon Trial\nYear: 2022\nBatch used 12 glass jars.\n", encoding="utf-8")
        (in_dir / "docs" / "paper_v2.txt").write_text("Title: Soil Carbon Trial\nYear: 2024\nDOI: 10.1000/sc.2024\nBatch used 16 glass jars and increased SOC by 14.2% (p=0.01) using 40 GPU hours.\n", encoding="utf-8")
        case = {"case_id": "synthetic-v5-test", "output_contract": {"status": "string", "summary": "string", "evidence": "array"}}
        (in_dir / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")

        assert subprocess.run([sys.executable, str(SCRIPTS / "toolkit.py"), "--input", str(in_dir), "--work", str(work_dir), "intake"], capture_output=True).returncode == 0
        assert subprocess.run([sys.executable, str(SCRIPTS / "toolkit.py"), "--work", str(work_dir), "summary-all", "--lines", "10"], capture_output=True).returncode == 0
        assert not (out_dir / "result.json").exists(), "intake must NEVER clobber result.json"

        inv = json.loads((work_dir / "inventory.json").read_text(encoding="utf-8"))
        by_rel = {f["rel_path"]: f["file_id"] for f in inv["files"]}
        fid1, fid2 = by_rel["docs/paper_v1.txt"], by_rel["docs/paper_v2.txt"]

        if MODE == "kb":
            assert subprocess.run([sys.executable, str(SCRIPTS / "toolkit.py"), "--work", str(work_dir), "--out", str(out_dir), "build-kb"], capture_output=True).returncode == 0
            q = subprocess.run([sys.executable, str(out_dir / "search_kb.py"), "--index", str(out_dir / "kb_index.json"), "--query", "16 glass jars"], capture_output=True, text=True)
            assert q.returncode == 0 and "16 glass jars" in q.stdout
        elif MODE == "lib":
            rmap = [
                {"file_id": fid2, "old_rel_path": "docs/paper_v2.txt", "target_rel_path": "soil/2024_trial.txt", "action": "organize_primary"},
                {"file_id": fid1, "old_rel_path": "docs/paper_v1.txt", "target_rel_path": "_archive_versions/2022_trial-v1.txt", "action": "archive_superseded"},
            ]
            (work_dir / "rename_plan.json").write_text(json.dumps(rmap), encoding="utf-8")
            assert subprocess.run([sys.executable, str(SCRIPTS / "toolkit.py"), "--work", str(work_dir), "--out", str(out_dir), "materialize", "--map", str(work_dir / "rename_plan.json")], capture_output=True).returncode == 0
        elif MODE == "trends":
            meta = [{"paper_id": "P1", "year": 2022, "theme": "baseline"}, {"paper_id": "P2", "year": 2024, "theme": "surrogate"}]
            (work_dir / "corpus_meta.json").write_text(json.dumps(meta), encoding="utf-8")
            tr = subprocess.run([sys.executable, str(SCRIPTS / "toolkit.py"), "check-trends", "--meta", str(work_dir / "corpus_meta.json")], capture_output=True, text=True)
            assert tr.returncode == 0 and json.loads(tr.stdout)["dated_works"] == 2
        elif MODE == "constraints":
            cs = [{"check_id": "C1", "constraint_name": "compute", "required_value": 40, "available_limit": 100, "operator": "<="}]
            (work_dir / "constraints.json").write_text(json.dumps(cs), encoding="utf-8")
            cc = subprocess.run([sys.executable, str(SCRIPTS / "toolkit.py"), "check-constraints", "--spec", str(work_dir / "constraints.json")], capture_output=True, text=True)
            assert cc.returncode == 0 and json.loads(cc.stdout)["violations"] == 0
        elif MODE == "screen":
            jd = [
                {"id": "P2", "title": "Soil Carbon Trial", "year": 2024, "label": "keep", "relevance": "direct", "sublabel": "core_evidence", "reason_codes": ["R0"]},
                {"id": "P1", "title": "Soil Carbon Trial", "year": 2022, "label": "exclude", "relevance": "irrelevant", "sublabel": "duplicate_version", "duplicate_of": "P2", "reason_codes": ["R7"]},
            ]
            (work_dir / "judgments.json").write_text(json.dumps(jd), encoding="utf-8")
            rs = subprocess.run([sys.executable, str(SCRIPTS / "toolkit.py"), "--out", str(out_dir), "rank-screen", "--judgments", str(work_dir / "judgments.json")], capture_output=True, text=True)
            assert rs.returncode == 0 and json.loads(rs.stdout)["keep"] == 1

        res = {
            "case_id": "synthetic-v5-test",
            "status": "ok",
            "live_search": False,
            "field_wide": False,
            "global_novelty_claim": False,
            "summary": "Verified canonical v2 paper reporting 14.2% SOC increase (p=0.01) with 40 GPU hours.",
            "evidence": [{"evidence_id": "EV1", "file_id": fid2, "page": 1, "quote": "Batch used 16 glass jars and increased SOC by 14.2% (p=0.01) using 40 GPU hours."}],
        }
        (out_dir / "result.json").write_text(json.dumps(res, indent=2), encoding="utf-8")

        aud = subprocess.run([sys.executable, str(SCRIPTS / "toolkit.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir), "audit"], capture_output=True, text=True)
        assert aud.returncode == 0, f"audit failed: {aud.stdout}\n{aud.stderr}"
        rep = json.loads(aud.stdout)
        assert rep["ok"] is True and rep["zero_warnings"] is True and rep["checks"]["quotes_verified"] == 1
    print("SELF-TEST PASS (v5.0 " + MODE + ")")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
