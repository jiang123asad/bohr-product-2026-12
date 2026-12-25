#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent Forensic Validator for challenge-c050aaed (Annotation Distillation & Retrieval)."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_core as AUDIT  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Validate challenge-c050aaed outputs")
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
            "annotations_normalized.json",
            "structured_notes.json",
            "knowledge_graph.json",
            "annotation_index.json",
            "query_annotations.py",
            "manifest_6dim.csv",
            "retrieval.md",
        ],
    )

    cli = out_dir / "query_annotations.py"
    if cli.exists():
        proc = subprocess.run([sys.executable, str(cli), "--self-check"], capture_output=True, text=True)
        if proc.returncode != 0:
            report["errors"].append(f"query_annotations.py --self-check failed: {proc.stderr}")
        else:
            report["checks"]["query_cli_self_check"] = json.loads(proc.stdout)

    # Check that unlocated annotations were NOT merged into duplicates
    res_path = out_dir / "result.json"
    if res_path.exists():
        res = json.loads(res_path.read_text(encoding="utf-8"))
        for a in res.get("annotations") or []:
            if a.get("page") is None and a.get("duplicate_of"):
                report["errors"].append(f"unlocated annotation {a['annotation_id']} was erroneously deduplicated")

    report["ok"] = len(report["errors"]) == 0
    report_path = Path(args.report) if args.report else (out_dir / "audit_report.json")
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
