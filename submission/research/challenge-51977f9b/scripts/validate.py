#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent Forensic Validator for challenge-51977f9b (PRISMA Systematic Review)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_core as AUDIT  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Validate challenge-51977f9b outputs")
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
        input_dir, work_dir, out_dir,
        required_files=["result.json", "protocol.md", "synthesis.md", "prisma_flow.json", "screening.jsonl", "screening.csv", "extraction.csv", "risk_of_bias.csv"],
    )

    res_path = out_dir / "result.json"
    if res_path.exists():
        res = json.loads(res_path.read_text(encoding="utf-8"))
        prisma = res.get("prisma_flow") or {}
        if not (prisma.get("reconciliation") or {}).get("flow_reconciled"):
            report["errors"].append("PRISMA 2020 flow equations failed reconciliation")
        if res.get("dual_human_screening") is True:
            report["errors"].append("dual_human_screening=true is forbidden for automated Skill execution")
        inc_ids = {r["record_id"] for r in res.get("screening_records") or [] if r.get("final_decision") == "include"}
        ext_ids = {e["record_id"] for e in res.get("extracted_studies") or [] if e.get("record_id")}
        rob_ids = {q["record_id"] for q in res.get("quality_appraisal") or [] if q.get("record_id")}
        if inc_ids - ext_ids:
            report["errors"].append(f"included studies missing from extraction: {sorted(inc_ids - ext_ids)}")
        if inc_ids - rob_ids:
            report["errors"].append(f"included studies missing from quality_appraisal: {sorted(inc_ids - rob_ids)}")

    report["ok"] = len(report["errors"]) == 0
    report_path = Path(args.report) if args.report else (out_dir / "audit_report.json")
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
