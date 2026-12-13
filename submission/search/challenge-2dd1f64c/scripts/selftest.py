#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end self-test for the literature screening Skill.

Runs the synthetic mini case twice and checks labels, ranks, duplicate merging,
determinism, and the independent validator.  All example records are synthetic.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCREEN = ROOT / "scripts" / "screen.py"
VALIDATE = ROOT / "scripts" / "validate.py"
CASE = ROOT / "examples" / "mini_case.json"
JUDGMENTS = ROOT / "examples" / "mini_judgments.json"


def run(cmd):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    failures = []
    tmp = Path(tempfile.mkdtemp(prefix="lit-screen-selftest-"))
    out1 = tmp / "run1"
    out2 = tmp / "run2"

    code, stdout, stderr = run([
        sys.executable, str(SCREEN),
        "--input", str(CASE), "--task", str(tmp / "none.md"),
        "--out", str(out1), "--judgments", str(JUDGMENTS),
    ])
    if code != 0:
        failures.append(f"screen.py failed: {stderr or stdout}")
    result = load(out1 / "result.json")

    by_id = {r["id"]: r for r in result["candidates"]}
    if result["status"] != "ok":
        failures.append(f"verified mini judgments status {result['status']} != ok")
    expected = {
        "p1": ("keep", "core_evidence", 1),
        "p3": ("maybe", "background", 2),
        "p2": ("exclude", "duplicate_version", None),
        "p4": ("exclude", "out_of_scope", None),
        "p5": ("exclude", "out_of_scope", None),
    }
    for rid, (label, sublabel, rank) in expected.items():
        row = by_id.get(rid)
        if not row:
            failures.append(f"missing {rid}")
            continue
        if row["label"] != label:
            failures.append(f"{rid}: label {row['label']} != {label}")
        if row["sublabel"] != sublabel:
            failures.append(f"{rid}: sublabel {row['sublabel']} != {sublabel}")
        if rank is not None and row["rank"] != rank:
            failures.append(f"{rid}: rank {row['rank']} != {rank}")

    if result["counts"]["unique_works"] != 4:
        failures.append(f"unique_works {result['counts']['unique_works']} != 4")
    if by_id["p2"].get("duplicate_of") != "p1":
        failures.append("p2 was not merged into p1")

    code, stdout, stderr = run([
        sys.executable, str(VALIDATE),
        "--input", str(CASE), "--result", str(out1 / "result.json"),
    ])
    if code != 0:
        failures.append(f"validate.py failed: {stderr or stdout}")

    # Determinism: a second run with the same input must produce the same order.
    code, stdout, stderr = run([
        sys.executable, str(SCREEN),
        "--input", str(CASE), "--task", str(tmp / "none.md"),
        "--out", str(out2), "--judgments", str(JUDGMENTS),
    ])
    if code != 0:
        failures.append(f"second run failed: {stderr or stdout}")
    else:
        result2 = load(out2 / "result.json")
        order1 = [(r["id"], r["label"]) for r in result["candidates"]]
        order2 = [(r["id"], r["label"]) for r in result2["candidates"]]
        if order1 != order2:
            failures.append("ranking is not deterministic across runs")

    # Heuristic-only run must still be complete and honest.
    out3 = tmp / "heuristic"
    code, stdout, stderr = run([
        sys.executable, str(SCREEN),
        "--input", str(CASE), "--task", str(tmp / "none.md"),
        "--out", str(out3), "--judgments", str(tmp / "missing.json"),
    ])
    if code != 0:
        failures.append(f"heuristic run failed: {stderr or stdout}")
    else:
        h = load(out3 / "result.json")
        if h["counts"]["input_records"] != 5:
            failures.append("heuristic run did not screen all records")
        if h["status"] != "partial":
            failures.append(f"heuristic run status {h['status']} != partial")

    print("SELF-TEST", "PASS" if not failures else "FAIL")
    for item in failures:
        print(" -", item)
    print("artifacts:", tmp)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
