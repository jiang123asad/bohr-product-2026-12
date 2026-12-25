#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent Forensic Validator for challenge-041f89c5 (Topic, Novelty & Feasibility Auditor)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_core as AUDIT  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Validate challenge-041f89c5 outputs")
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
        required_files=["result.json", "assessment_report.md", "prior_work_matrix.csv", "novelty_claims.csv", "feasibility_checks.csv", "evidence.jsonl"],
    )

    res_path = out_dir / "result.json"
    if res_path.exists():
        res = json.loads(res_path.read_text(encoding="utf-8"))
        nov = res.get("novelty_assessment") or {}
        feas = res.get("feasibility_assessment") or {}
        if nov.get("global_novelty_claim") is True:
            report["errors"].append("novelty_assessment.global_novelty_claim=true is forbidden")
        if feas.get("quantitative_violations_count", 0) > 0 and feas.get("overall_verdict") == "feasible_as_scoped":
            report["errors"].append("cannot mark overall_verdict=feasible_as_scoped when quantitative constraints are violated")
        ev_ids = {e.get("evidence_id") for e in res.get("evidence_records") or [] if e.get("evidence_id")}
        for c in nov.get("claims") or []:
            for eid in c.get("evidence_ids") or []:
                if eid not in ev_ids:
                    report["errors"].append(f"novelty claim {c.get('claim_id')} cites unknown evidence_id '{eid}'")

    report["ok"] = len(report["errors"]) == 0
    report_path = Path(args.report) if args.report else (out_dir / "audit_report.json")
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
