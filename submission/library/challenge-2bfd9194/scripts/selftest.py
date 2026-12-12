#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end self-test for the ingestion/versioning/archiving Skill.

Uses only synthetic fixtures under examples/.  Prints SELF-TEST PASS on success.
"""

from __future__ import annotations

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


def run(cmd):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env)
    return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    failures = []
    tmp = Path(tempfile.mkdtemp(prefix="ingest-selftest-"))
    input_dir = tmp / "input"
    shutil.copytree(FIXTURES, input_dir)
    shutil.copy2(CASE, input_dir / "case.json")
    out1 = tmp / "out1"
    out2 = tmp / "out2"

    before = {p.relative_to(input_dir).as_posix(): p.read_bytes()
              for p in input_dir.rglob("*") if p.is_file()}

    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(input_dir / "case.json"),
                                "--out", str(out1)])
    if code != 0:
        failures.append(f"run.py failed ({code}): {stderr or stdout}")
        print_report(failures)
        return 1
    result = load(out1 / "result.json")

    if result["case_id"] != "SYN-INGEST-001":
        failures.append(f"case_id not preserved: {result['case_id']}")
    if result["status"] != "partial":
        failures.append(f"expected partial status (declared-unreadable file + conflicts), got {result['status']}")
    if len(result["files"]) != 7:
        failures.append(f"expected 7 files, got {len(result['files'])}")
    if len(result["version_chains"]) != 1:
        failures.append(f"expected one version chain, got {len(result['version_chains'])}")
    else:
        chain = result["version_chains"][0]
        if len(chain["file_ids"]) != 2:
            failures.append(f"version chain should contain the two drafts, got {chain['file_ids']}")
        latest = next((f for f in result["files"] if f["file_id"] == chain["latest_file_id"]), None)
        if not latest or "notes_v2" not in latest["path"]:
            failures.append("latest version is not notes_v2")
    if not result["duplicates"]:
        failures.append("exact duplicate notes_v2_copy was not detected")
    else:
        copy = next((f for f in result["files"] if f["path"].endswith("notes_v2_copy.md")), None)
        if not copy or not copy.get("duplicate_of"):
            failures.append("notes_v2_copy has no duplicate_of link")
    if result["output_contract"] != load(CASE)["output_contract"]:
        failures.append("output_contract not preserved verbatim")
    if result["contract_compliance"]["unmapped"] != ["reviewer_notes"]:
        failures.append(f"unexpected unmapped contract keys: {result['contract_compliance']}")

    for obj in result["archive"]["objects"]:
        apath = out1 / obj["archive_path"]
        if not apath.exists():
            failures.append(f"archive object missing {obj['archive_path']}")
            continue
        import hashlib
        if hashlib.sha256(apath.read_bytes()).hexdigest() != obj["sha256"]:
            failures.append(f"archive hash mismatch {obj['archive_path']}")

    after = {p.relative_to(input_dir).as_posix(): p.read_bytes()
             for p in input_dir.rglob("*") if p.is_file()}
    if before != after:
        failures.append("input files changed during ingestion (originals must be untouched)")

    code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input", str(input_dir / "case.json"),
                                "--result", str(out1 / "result.json"),
                                "--report", str(out1 / "validation.json")])
    if code != 0:
        failures.append(f"validate.py failed: {stderr or stdout}")

    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(input_dir / "case.json"),
                                "--out", str(out2)])
    if code != 0:
        failures.append(f"second run failed: {stderr or stdout}")
    else:
        result2 = load(out2 / "result.json")
        if [f["path"] for f in result["files"]] != [f["path"] for f in result2["files"]]:
            failures.append("file order is not deterministic")
        if result["version_chains"] != result2["version_chains"]:
            failures.append("version chains differ between identical runs")
        if result["duplicates"] != result2["duplicates"]:
            failures.append("duplicate groups differ between identical runs")

    # Decision path: resolve the first open conflict.
    conflict = next((c for c in result["conflicts"] if c["status"] == "open"), None)
    if conflict:
        decisions = tmp / "decisions.json"
        decisions.write_text(json.dumps({"resolutions": [{
            "conflict_id": conflict["conflict_id"],
            "decision": "keep_declared_metadata",
            "note": "synthetic self-test resolution",
        }]}, ensure_ascii=False), encoding="utf-8")
        out3 = tmp / "out3"
        code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(input_dir / "case.json"),
                                    "--out", str(out3), "--stage", "finalize",
                                    "--decisions", str(decisions)])
        if code != 0:
            failures.append(f"finalize with decisions failed: {stderr or stdout}")
        else:
            result3 = load(out3 / "result.json")
            resolved = next(c for c in result3["conflicts"] if c["conflict_id"] == conflict["conflict_id"])
            if resolved["status"] != "resolved":
                failures.append("conflict decision was not recorded")

    # Empty input directory.
    empty = tmp / "empty"
    empty.mkdir()
    shutil.copy2(CASE, empty / "case.json")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(empty / "case.json"),
                                "--out", str(tmp / "empty_out")])
    if code != 0 or load(tmp / "empty_out" / "result.json")["status"] != "empty":
        failures.append("empty input did not produce status=empty")

    # Missing case file.
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(tmp / "nope.json"),
                                "--out", str(tmp / "error_out")])
    if code == 0 or load(tmp / "error_out" / "result.json")["status"] != "error":
        failures.append("missing case file did not produce status=error")

    print_report(failures)
    return 0 if not failures else 1


def print_report(failures):
    if failures:
        print("SELF-TEST FAIL")
        for item in failures:
            print(f"- {item}")
    else:
        print("SELF-TEST PASS")


if __name__ == "__main__":
    raise SystemExit(main())
