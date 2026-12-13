#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""One-command demo for the methods/statistics review Skill.

Runs the bundled synthetic manuscript through the real reviewer and validator,
prints the design, issue counts and the highest-severity located issues. No
network, credentials or third-party packages.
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
        cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=env,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout or "")
        sys.stderr.write(proc.stderr or "")
        raise SystemExit(f"command failed ({proc.returncode}): {' '.join(cmd)}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the bundled methods-review demo.")
    parser.add_argument("--out", default="", help="output directory (default: fresh temp dir)")
    args = parser.parse_args()
    out = Path(args.out).expanduser().resolve() if args.out else Path(tempfile.mkdtemp(prefix="methods-review-demo-"))
    out.mkdir(parents=True, exist_ok=True)

    case = ROOT / "examples" / "mini_case.json"
    task = ROOT / "examples" / "task.md"
    result_path = out / "result.json"
    report_path = out / "validation.json"

    run([
        sys.executable, "-B", str(ROOT / "scripts" / "run.py"),
        "--input", str(case), "--task", str(task), "--out", str(out),
    ])
    run([
        sys.executable, "-B", str(ROOT / "scripts" / "validate.py"),
        "--input", str(case), "--result", str(result_path), "--report", str(report_path),
    ])

    result = json.loads(result_path.read_text(encoding="utf-8"))
    validation = json.loads(report_path.read_text(encoding="utf-8"))
    issues = result.get("issues", [])
    severity = result.get("severity_counts", {})

    print("DEMO — methods and statistics review")
    print(result.get("summary", ""))
    print(f"design: {result.get('design')}; severity: {severity}; overall: {result.get('overall')}")
    print("highest-severity located issues:")
    high = [x for x in issues if x.get("severity") == "high"] or issues
    for row in high[:2]:
        print(f"  {row.get('issue_id')} [{row.get('domain')}] {row.get('finding')}")
        print(f"    locator: {row.get('locator')}")
    print(f"validation: ok={validation.get('ok')} errors={len(validation.get('errors', []))} "
          f"warnings={len(validation.get('warnings', []))}")
    print(f"outputs: {out}")
    print("open: methods_report.md, issues.csv, checklist.csv, stats_inventory.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
