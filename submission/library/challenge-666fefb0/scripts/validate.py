#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent Validator for challenge-666fefb0 (Research Library Organizer)."""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_core as AUDIT  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Validate challenge-666fefb0 outputs")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--result", default=None)
    ap.add_argument("--report", default=None)
    args = ap.parse_args(argv)

    in_arg = Path(args.input)
    input_dir = in_arg.parent if in_arg.is_file() else in_arg
    out_dir = Path(args.result).parent if args.result else Path(args.out)
    work_dir = Path(args.work)

    report, rc = AUDIT.run_audit(
        input_dir,
        work_dir,
        out_dir,
        required_files=[
            "result.json",
            "manifest_6dim.csv",
            "rename_map.csv",
            "duplicates_versions.csv",
            "taxonomy.json",
            "rollback_and_apply.py",
            "review.md",
        ],
    )

    # Domain-specific invariant checks
    res_path = out_dir / "result.json"
    if res_path.exists():
        res = json.loads(res_path.read_text(encoding="utf-8"))
        rmap = res.get("rename_map") or []
        targets = [r.get("target_rel_path", "").lower() for r in rmap]
        if len(targets) != len(set(targets)):
            report["errors"].append("collision detected in rename_map target_rel_path")

        # Verify rollback_and_apply.py --verify passes
        rb = out_dir / "rollback_and_apply.py"
        if rb.exists():
            proc = subprocess.run([sys.executable, str(rb), "--verify"], capture_output=True, text=True)
            if proc.returncode != 0:
                report["errors"].append(f"rollback_and_apply.py --verify failed: {proc.stdout} {proc.stderr}")
            else:
                report["checks"]["rollback_verify"] = json.loads(proc.stdout)

        # Verify duplicate pointers are acyclic and point to canonical records
        rec_by_id = {r["record_id"]: r for r in res.get("records") or []}
        for r in res.get("records") or []:
            dup_of = r.get("duplicate_of")
            if dup_of:
                if dup_of not in rec_by_id:
                    report["errors"].append(f"dangling duplicate_of '{dup_of}' on {r['record_id']}")
                elif rec_by_id[dup_of].get("duplicate_of"):
                    report["errors"].append(f"chained duplicate_of on {r['record_id']} -> {dup_of}")

    report["ok"] = len(report["errors"]) == 0
    report_path = Path(args.report) if args.report else (out_dir / "audit_report.json")
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
