#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""One-command demo for the coverage/omission Skill.

Runs the bundled synthetic case through the real engine and validator, then
prints the coverage arithmetic and the baseline miss profile. No network,
credentials, third-party packages or hidden case answers.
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
    parser = argparse.ArgumentParser(description="Run the bundled coverage demo.")
    parser.add_argument("--out", default="", help="output directory (default: fresh temp dir)")
    args = parser.parse_args()
    out = Path(args.out).expanduser().resolve() if args.out else Path(tempfile.mkdtemp(prefix="coverage-demo-"))
    out.mkdir(parents=True, exist_ok=True)

    case = ROOT / "examples" / "mini_case.json"
    task = ROOT / "examples" / "none.md"
    result_path = out / "result.json"
    report_path = out / "validation.json"

    run([
        sys.executable, str(ROOT / "scripts" / "run.py"),
        "--input", str(case), "--task", str(task), "--out", str(out),
    ])
    run([
        sys.executable, str(ROOT / "scripts" / "validate.py"),
        "--input", str(case), "--result", str(result_path), "--report", str(report_path),
    ])

    result = json.loads(result_path.read_text(encoding="utf-8"))
    cov = result.get("coverage", {})
    misses = result.get("miss_analysis", [])
    validation = json.loads(report_path.read_text(encoding="utf-8"))

    print("DEMO — search coverage and omission analysis")
    print(
        "coverage: "
        f"{cov.get('baseline_numerator')}/{cov.get('denominator_matchable')} "
        f"({cov.get('baseline_coverage_matchable')}) -> "
        f"{cov.get('numerator')}/{cov.get('denominator_matchable')} "
        f"({cov.get('coverage_matchable')}); absolute gain={cov.get('absolute_gain')}"
    )
    print(f"baseline misses: {cov.get('baseline_missed_count')}; resolved by supplemental: "
          f"{cov.get('resolved_by_supplemental')}; still missed: {cov.get('missed_count')}")
    print("baseline miss profile:")
    for row in misses[:4]:
        print(
            f"  {row.get('ref_id')}: {row.get('category')} "
            f"(query={row.get('query_id')}, field={row.get('field')}, source={row.get('source')})"
        )
    print(f"validation: ok={validation.get('ok')} errors={len(validation.get('errors', []))} "
          f"warnings={len(validation.get('warnings', []))}")
    print(f"outputs: {out}")
    print("open: misses.md, coverage_matrix.csv, result.json, validation.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
