#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end & workorder self-test for challenge-2bfd9194 (v2.0)."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "scripts" / "run.py"
VALIDATE = ROOT / "scripts" / "validate.py"
CASE = ROOT / "examples" / "mini_case.json"
FIXTURES = ROOT / "examples" / "fixtures"


def run_cmd(cmd):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env)
    return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    failures = []
    with tempfile.TemporaryDirectory(prefix="ingest-selftest-") as td:
        tmp = Path(td)
        input_dir = tmp / "input"
        shutil.copytree(FIXTURES, input_dir)
        case_obj = load(CASE)
        # Enrich synthetic test with root metadata.json, aliases, admin version note, and workorder query
        (input_dir / "metadata.json").write_text(json.dumps({
            "papers/chen2023.md": {"project": "PROJ-BATTERY-09", "aliases": ["chen_preprint_old.md"]},
        }, ensure_ascii=False), encoding="utf-8")
        case_obj["searches"] = [{"id": "Q01", "query": "PROJ-BATTERY-09 chen", "latest_only": True}]
        (input_dir / "case.json").write_text(json.dumps(case_obj, ensure_ascii=False, indent=2), encoding="utf-8")

        out1 = tmp / "out1"
        out2 = tmp / "out2"

        before = {p.relative_to(input_dir).as_posix(): p.read_bytes()
                  for p in input_dir.rglob("*") if p.is_file()}

        # Verify --stage intake writes documents_fulltext.md & briefing.md WITHOUT prematurely writing result.json
        in_rc, in_out, in_err = run_cmd([
            sys.executable, "-B", str(RUN),
            "--input", str(input_dir / "case.json"), "--out", str(out1), "--work", str(tmp / "work1"), "--stage", "intake",
        ])
        if in_rc != 0 or (out1 / "result.json").exists() or not (tmp / "work1" / "documents_fulltext.md").exists():
            failures.append(f"intake stage failed or prematurely created result.json: rc={in_rc}")

        code, stdout, stderr = run_cmd([
            sys.executable, "-B", str(RUN),
            "--input", str(input_dir / "case.json"), "--out", str(out1), "--work", str(tmp / "work1"),
        ])
        if code != 0:
            failures.append(f"run.py failed ({code}): {stderr or stdout}")
            return _finish(failures)
        result = load(out1 / "result.json")

        if result["case_id"] != "SYN-INGEST-001":
            failures.append(f"case_id not preserved: {result['case_id']}")
        if result["status"] != "partial":
            failures.append(f"expected partial status, got {result['status']}")
        if len(result["files"]) != 7:
            failures.append(f"expected 7 library files (excluding metadata.json sidecar), got {len(result['files'])}")
        if len(result["version_chains"]) != 1:
            failures.append(f"expected one version chain, got {len(result['version_chains'])}")
        else:
            chain = result["version_chains"][0]
            latest = next((f for f in result["files"] if f["file_id"] == chain["latest_file_id"]), None)
            if not latest or "notes_v2" not in latest["path"]:
                failures.append("latest version is not notes_v2")
        if not result["duplicates"]:
            failures.append("exact duplicate notes_v2_copy was not detected")
        if result["output_contract"] != case_obj["output_contract"]:
            failures.append("output_contract not preserved verbatim")
        if result["contract_compliance"].get("unmapped"):
            failures.append(f"expected zero unmapped contract keys, got {result['contract_compliance']}")
        if result.get("reviewer_notes") is None:
            failures.append("reviewer_notes contract key was left null")
        if not result.get("workorder_results") or result["workorder_results"][0].get("matched_count", 0) < 1:
            failures.append("workorder query Q01 failed to match metadata.json project/alias")

        # Verify standalone search CLI and rollback verifier CLI
        sc_rc, sc_out, sc_err = run_cmd([
            sys.executable, "-B", str(out1 / "search_library.py"),
            "--index", str(out1 / "library_index.json"), "--query", "chen_preprint_old.md",
        ])
        if sc_rc != 0 or json.loads(sc_out).get("count", 0) < 1:
            failures.append(f"search_library.py alias search failed: {sc_err or sc_out}")

        rb_rc, rb_out, rb_err = run_cmd([
            sys.executable, "-B", str(out1 / "rollback_archive.py"),
            "--out", str(out1), "--verify",
        ])
        if rb_rc != 0 or not json.loads(rb_out).get("ok"):
            failures.append(f"rollback_archive.py --verify failed: {rb_err or rb_out}")

        for obj in result["archive"]["objects"]:
            apath = out1 / obj["archive_path"]
            if not apath.exists():
                failures.append(f"archive object missing {obj['archive_path']}")
            elif hashlib.sha256(apath.read_bytes()).hexdigest() != obj["sha256"]:
                failures.append(f"archive hash mismatch {obj['archive_path']}")

        after = {p.relative_to(input_dir).as_posix(): p.read_bytes()
                 for p in input_dir.rglob("*") if p.is_file()}
        if before != after:
            failures.append("input files changed during ingestion (originals must be untouched)")

        code, stdout, stderr = run_cmd([
            sys.executable, "-B", str(VALIDATE),
            "--input", str(input_dir / "case.json"),
            "--result", str(out1 / "result.json"),
            "--report", str(out1 / "validation.json"),
        ])
        if code != 0:
            failures.append(f"validate.py failed: {stderr or stdout}")

        # Determinism check
        code, stdout, stderr = run_cmd([
            sys.executable, "-B", str(RUN),
            "--input", str(input_dir / "case.json"), "--out", str(out2), "--work", str(tmp / "work2"),
        ])
        if code != 0:
            failures.append(f"second run failed: {stderr or stdout}")
        else:
            result2 = load(out2 / "result.json")
            if [f["path"] for f in result["files"]] != [f["path"] for f in result2["files"]]:
                failures.append("file order is not deterministic")

        # Decision + file_metadata + enrichment finalize path
        conflict = next((c for c in result["conflicts"] if c["status"] == "open"), None)
        if conflict:
            enrich = tmp / "enrichment.json"
            enrich.write_text(json.dumps({
                "file_metadata": {
                    "papers/chen2023.md": {"instrument": "BioLogic-VMP3", "year": 2023},
                },
                "resolutions": [{
                    "conflict_id": conflict["conflict_id"],
                    "decision": "keep_declared_metadata",
                    "note": "synthetic self-test resolution",
                }],
                "contract_fields": {"reviewer_notes": "All 7 synthetic files audited."},
            }, ensure_ascii=False), encoding="utf-8")
            out3 = tmp / "out3"
            code, stdout, stderr = run_cmd([
                sys.executable, "-B", str(RUN),
                "--input", str(input_dir / "case.json"), "--out", str(out3),
                "--work", str(tmp / "work3"), "--stage", "finalize", "--enrich", str(enrich),
            ])
            if code != 0:
                failures.append(f"finalize with enrichment failed: {stderr or stdout}")
            else:
                result3 = load(out3 / "result.json")
                resolved = next(c for c in result3["conflicts"] if c["conflict_id"] == conflict["conflict_id"])
                chen_f = next((f for f in result3["files"] if f["path"] == "papers/chen2023.md"), {})
                if resolved["status"] != "resolved" or result3.get("reviewer_notes") != "All 7 synthetic files audited.":
                    failures.append("enrichment resolution or contract_fields not applied")
                if (chen_f.get("metadata") or {}).get("instrument") != "BioLogic-VMP3":
                    failures.append("file_metadata curation was not propagated to result.json/manifest")

        # Empty input directory
        empty = tmp / "empty"
        empty.mkdir()
        (empty / "case.json").write_text(json.dumps({"case_id": "EMPTY-1"}), encoding="utf-8")
        code, stdout, stderr = run_cmd([
            sys.executable, "-B", str(RUN), "--input", str(empty / "case.json"), "--out", str(tmp / "empty_out"),
        ])
        if code != 0 or load(tmp / "empty_out" / "result.json")["status"] != "empty":
            failures.append("empty input did not produce status=empty")

        # Missing case file
        code, stdout, stderr = run_cmd([
            sys.executable, "-B", str(RUN), "--input", str(tmp / "nope.json"), "--out", str(tmp / "error_out"),
        ])
        if code == 0 or load(tmp / "error_out" / "result.json")["status"] != "error":
            failures.append("missing case file did not produce status=error")

    return _finish(failures)


def _finish(failures):
    if failures:
        print("SELF-TEST FAIL")
        for item in failures:
            print(f"- {item}")
        return 1
    print("SELF-TEST PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
