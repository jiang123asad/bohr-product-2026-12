#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent Forensic Validator for challenge-80dd5ddc (Versioned KB QA)."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_core as AUDIT  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Validate challenge-80dd5ddc outputs")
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

    report, _ = AUDIT.run_audit(
        input_dir,
        work_dir,
        out_dir,
        required_files=[
            "result.json",
            "manifest_6dim.json",
            "manifest_6dim.csv",
            "kb_index.json",
            "search_kb.py",
            "answers.md",
            "evidence.csv",
        ],
    )

    # Verify standalone search_kb.py CLI works cleanly
    cli = out_dir / "search_kb.py"
    if cli.exists():
        proc = subprocess.run([sys.executable, str(cli), "--self-check"], capture_output=True, text=True)
        if proc.returncode != 0:
            report["errors"].append(f"search_kb.py --self-check failed: {proc.stderr}")
        else:
            report["checks"]["search_cli_self_check"] = json.loads(proc.stdout)

    # Verify QA domain invariants: not_in_library has 0 citations; answered_verified has >=1 citation
    res_path = out_dir / "result.json"
    if res_path.exists():
        res = json.loads(res_path.read_text(encoding="utf-8"))
        for ans in res.get("answers") or []:
            st = ans.get("answer_status")
            cits = ans.get("citations") or []
            if st == "not_in_library" and cits:
                report["errors"].append(f"{ans.get('question_id')}: not_in_library must not fabricate citations")
            if st == "answered_verified" and not cits:
                report["errors"].append(f"{ans.get('question_id')}: answered_verified requires at least one verbatim citation")
            if st == "conflicting_evidence" and len(cits) < 2:
                report["warnings"].append(f"{ans.get('question_id')}: conflicting_evidence should cite both conflicting sides")

    report["ok"] = len(report["errors"]) == 0
    report_path = Path(args.report) if args.report else (out_dir / "audit_report.json")
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
