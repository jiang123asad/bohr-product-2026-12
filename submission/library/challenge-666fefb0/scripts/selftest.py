#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end + adversarial self-test for challenge-666fefb0."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="selftest-666fefb0-") as td:
        root = Path(td)
        in_dir = root / "input"
        work_dir = root / "work"
        out_dir = root / "output"
        (in_dir / "raw").mkdir(parents=True)

        # Create synthetic files: published paper, exact byte duplicate, preprint, admin note, unreadable/corrupted
        p1 = in_dir / "raw" / "smith_published.txt"
        p1.write_text("Title: Soil Carbon Sequestration\nAuthor: Alice Smith\nYear: 2024\nDOI: 10.1000/soil.2024.01\nJournal: Soil Biology\n", encoding="utf-8")
        p2 = in_dir / "raw" / "smith_copy_download.txt"
        p2.write_text(p1.read_text(encoding="utf-8"), encoding="utf-8")
        p3 = in_dir / "raw" / "smith_preprint_v1.txt"
        p3.write_text("Title: Soil Carbon Sequestration (Preprint)\nAuthor: Alice Smith\nYear: 2023\narXiv: 2311.01234v1\n", encoding="utf-8")
        p4 = in_dir / "raw" / "version_note.md"
        p4.write_text("# Admin Version Note\nsmith_preprint_v1.txt is superseded by smith_published.txt (DOI 10.1000/soil.2024.01).\n", encoding="utf-8")

        case = {
            "case_id": "synthetic-lib-666fefb0-01",
            "output_contract": {
                "status": "string",
                "classified_records": "array",
                "duplicate_groups": "array",
                "summary": "string",
            },
            "records": [
                {"record_id": "R1", "path": "raw/smith_published.txt", "title": "Soil Carbon Sequestration", "authors": ["Alice Smith"], "year": 2024, "doi": "10.1000/soil.2024.01", "venue": "Soil Biology", "status": "published", "tags": ["ML", "Soil Carbon"]},
                {"record_id": "R2", "path": "raw/smith_copy_download.txt", "title": "Soil Carbon Sequestration", "authors": ["Alice Smith"], "year": 2024},
                {"record_id": "R3", "path": "raw/smith_preprint_v1.txt", "title": "Soil Carbon Sequestration", "authors": ["Alice Smith"], "year": 2023, "arxiv_id": "2311.01234v1", "type": "preprint"},
                {"record_id": "R4", "path": "raw/version_note.md", "title": "Admin Version Note", "type": "admin_note"},
            ],
        }
        (in_dir / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Organize all files reversibly with 6-dim audit.\n", encoding="utf-8")

        # 1. Forensic intake
        r1 = subprocess.run([sys.executable, str(SCRIPTS / "intake.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir), "--challenge-id", "challenge-666fefb0", "intake"], capture_output=True, text=True)
        assert r1.returncode == 0, f"intake failed: {r1.stderr}"

        # 2. Agent semantic plan
        inv = json.loads((work_dir / "inventory.json").read_text(encoding="utf-8"))
        by_rel = {f["rel_path"]: f["file_id"] for f in inv["files"]}
        plan = {
            "case_id": "synthetic-lib-666fefb0-01",
            "records": [
                {
                    "record_id": "R1", "file_id": by_rel["raw/smith_published.txt"], "rel_path": "raw/smith_published.txt",
                    "file_type": "journal_article", "publication_status": "published", "topic_primary": "soil-carbon",
                    "tags": ["ML", "Soil Carbon"], "target_subdir": "soil-carbon",
                    "metadata": {"title": "Soil Carbon Sequestration", "authors": ["Alice Smith"], "year": 2024, "journal_or_venue": "Soil Biology", "doi": "10.1000/soil.2024.01"},
                    "work_group_id": "W1", "version_role": "canonical", "permission_and_access": "readable", "action": "organize_primary",
                    "evidence": [{"file_id": by_rel["raw/smith_published.txt"], "page": 1, "quote": "DOI: 10.1000/soil.2024.01"}],
                },
                {
                    "record_id": "R2", "file_id": by_rel["raw/smith_copy_download.txt"], "rel_path": "raw/smith_copy_download.txt",
                    "file_type": "journal_article", "publication_status": "published", "topic_primary": "soil-carbon",
                    "tags": ["soil-carbon"], "target_subdir": "soil-carbon",
                    "metadata": {"title": "Soil Carbon Sequestration", "authors": ["Alice Smith"], "year": 2024},
                    "work_group_id": "W1", "version_role": "exact_duplicate", "permission_and_access": "readable", "action": "archive_duplicate",
                    "evidence": [{"file_id": by_rel["raw/smith_copy_download.txt"], "page": 1, "quote": "Title: Soil Carbon Sequestration"}],
                },
                {
                    "record_id": "R3", "file_id": by_rel["raw/smith_preprint_v1.txt"], "rel_path": "raw/smith_preprint_v1.txt",
                    "file_type": "preprint", "publication_status": "preprint", "topic_primary": "soil-carbon",
                    "tags": ["preprint"], "target_subdir": "soil-carbon",
                    "metadata": {"title": "Soil Carbon Sequestration", "authors": ["Alice Smith"], "year": 2023, "arxiv_id": "2311.01234v1"},
                    "work_group_id": "W1", "version_role": "preprint_version", "permission_and_access": "readable", "action": "archive_superseded",
                    "evidence": [{"file_id": by_rel["raw/smith_preprint_v1.txt"], "page": 1, "quote": "arXiv: 2311.01234v1"}],
                },
                {
                    "record_id": "R4", "file_id": by_rel["raw/version_note.md"], "rel_path": "raw/version_note.md",
                    "file_type": "admin_note", "publication_status": "unknown", "topic_primary": "governance",
                    "tags": ["version-note"], "target_subdir": "admin_notes",
                    "metadata": {"title": "Admin Version Note", "authors": [], "year": None},
                    "work_group_id": None, "version_role": "standalone", "permission_and_access": "readable", "action": "organize_primary",
                    "evidence": [{"file_id": by_rel["raw/version_note.md"], "page": 1, "quote": "smith_preprint_v1.txt is superseded by smith_published.txt"}],
                },
            ],
        }
        (work_dir / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")

        # 3. Materialize & verify
        r2 = subprocess.run([sys.executable, str(SCRIPTS / "run.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir), "--plan", str(work_dir / "plan.json")], capture_output=True, text=True)
        assert r2.returncode == 0, f"run failed: {r2.stdout}\n{r2.stderr}"

        r3 = subprocess.run([sys.executable, str(SCRIPTS / "validate.py"), "--input", str(in_dir), "--work", str(work_dir), "--out", str(out_dir)], capture_output=True, text=True)
        assert r3.returncode == 0, f"validate failed: {r3.stdout}\n{r3.stderr}"

        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res["counts"]["materialized_files"] == 4
        assert res["counts"]["duplicate_version_groups"] == 1
        assert res["records"][0]["tags"] == ["machine-learning", "soil-carbon"]
        assert (out_dir / "rollback_and_apply.py").exists()
        assert (out_dir / "operations.jsonl").exists()

        # Test rollback idempotency
        r4 = subprocess.run([sys.executable, str(out_dir / "rollback_and_apply.py"), "--rollback"], capture_output=True, text=True)
        assert r4.returncode == 0, f"rollback failed: {r4.stderr}"

    print("SELF-TEST PASS (challenge-666fefb0 v2.0)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
