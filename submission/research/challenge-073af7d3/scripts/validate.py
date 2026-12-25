#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent Forensic Validator for challenge-073af7d3 (Frontier & Trend Analysis)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_core as AUDIT  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Validate challenge-073af7d3 outputs")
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
        required_files=["result.json", "trends_report.md", "time_series.csv", "topic_evolution.csv", "representatives.csv", "evidence.jsonl", "claims.jsonl"],
    )

    res_path = out_dir / "result.json"
    if res_path.exists():
        res = json.loads(res_path.read_text(encoding="utf-8"))
        ev_ids = {e.get("evidence_id") for e in res.get("evidence_records") or [] if e.get("evidence_id")}
        # Check evidence ID links in claims, reps, conflicts, gaps
        for cl in res.get("synthesized_claims") or []:
            if cl.get("field_wide") is True:
                report["errors"].append(f"claim {cl.get('claim_id')} sets field_wide=true")
            for eid in cl.get("evidence_ids") or []:
                if eid not in ev_ids:
                    report["errors"].append(f"claim {cl.get('claim_id')} references unknown evidence_id '{eid}'")
        # Check annual counts sum to dated_works
        tt = res.get("time_trends") or {}
        ann_sum = sum(r.get("count", 0) for r in tt.get("annual_series") or [])
        if tt.get("dated_works") is not None and ann_sum != tt.get("dated_works"):
            report["errors"].append(f"annual_series sum ({ann_sum}) != dated_works ({tt.get('dated_works')})")

    report["ok"] = len(report["errors"]) == 0
    report_path = Path(args.report) if args.report else (out_dir / "audit_report.json")
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
