#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""One-command demo for the literature-screening Skill.

Runs the bundled synthetic case through the real prepare/finalize pipeline, then
prints the reviewable top of the ranking and runs the independent validator.
No network, credentials, third-party packages or hidden case answers.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def run(cmd: list[str]) -> None:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(
        cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout or "")
        sys.stderr.write(proc.stderr or "")
        raise SystemExit(f"command failed ({proc.returncode}): {' '.join(cmd)}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the bundled screening demo.")
    parser.add_argument("--out", default="", help="output directory (default: fresh temp dir)")
    args = parser.parse_args()
    out = Path(args.out).expanduser().resolve() if args.out else Path(tempfile.mkdtemp(prefix="lit-screen-demo-"))
    out.mkdir(parents=True, exist_ok=True)

    case = ROOT / "examples" / "mini_case.json"
    task = ROOT / "examples" / "none.md"
    judgments = ROOT / "examples" / "mini_judgments.json"

    run([
        sys.executable, str(ROOT / "scripts" / "screen.py"),
        "--input", str(case), "--task", str(task), "--out", str(out), "--stage", "prepare",
    ])
    run([
        sys.executable, str(ROOT / "scripts" / "screen.py"),
        "--input", str(case), "--task", str(task), "--out", str(out),
        "--judgments", str(judgments), "--stage", "finalize",
    ])
    report = out / "validation.json"
    run([
        sys.executable, str(ROOT / "scripts" / "validate.py"),
        "--input", str(case), "--result", str(out / "result.json"), "--report", str(report),
    ])

    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    counts = result.get("counts", {})
    ranked = result.get("ranked_candidates", [])
    validation = json.loads(report.read_text(encoding="utf-8"))

    print("DEMO — literature screening and ranking")
    print(f"input: {counts.get('input_records')} records -> {counts.get('unique_works')} unique works")
    print(
        "labels: "
        f"keep={counts.get('keep')} maybe={counts.get('maybe')} exclude={counts.get('exclude')}; "
        f"duplicates_merged={counts.get('duplicates_merged')}"
    )
    print("top of the reviewable ranking:")
    for row in ranked[:3]:
        print(
            f"  {row.get('rank')}. [{row.get('label')}/{row.get('relevance')}] "
            f"{row.get('title')}  score={row.get('score')}"
        )
    print(f"validation: ok={validation.get('ok')} errors={len(validation.get('errors', []))} "
          f"warnings={len(validation.get('warnings', []))}")
    print(f"outputs: {out}")
    print("open: review.md, review.csv, result.json, validation.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
