#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent Forensic Validator for agent-f8fb8bda (Deep Research Orchestrator)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_core as AUDIT  # noqa: E402


def check_dag_acyclic(sub_qs: list[dict]) -> list[str]:
    errs = []
    ids = {sq.get("sub_question_id") for sq in sub_qs if sq.get("sub_question_id")}
    graph = {sq["sub_question_id"]: list(sq.get("depends_on") or []) for sq in sub_qs if sq.get("sub_question_id")}
    for sid, deps in graph.items():
        for d in deps:
            if d not in ids:
                errs.append(f"sub_question {sid} depends_on unknown id '{d}'")
    state = {}

    def dfs(u):
        state[u] = 1
        for v in graph.get(u, []):
            if v not in graph:
                continue
            if state.get(v) == 1:
                errs.append(f"cycle detected in sub_questions DAG involving '{u}' -> '{v}'")
            elif state.get(v, 0) == 0:
                dfs(v)
        state[u] = 2

    for u in graph:
        if state.get(u, 0) == 0:
            dfs(u)
    return errs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Validate agent-f8fb8bda outputs")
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
        required_files=["result.json", "plan.md", "synthesis.md", "evidence.jsonl", "claims.jsonl", "evidence_matrix.csv", "coverage.csv"],
    )

    res_path = out_dir / "result.json"
    if res_path.exists():
        res = json.loads(res_path.read_text(encoding="utf-8"))
        report["errors"].extend(check_dag_acyclic(res.get("sub_questions") or []))
        ev_ids = {e.get("evidence_id") for e in res.get("evidence_matrix") or [] if e.get("evidence_id")}
        for cl in res.get("claims") or []:
            kind = cl.get("kind")
            c_evs = cl.get("evidence_ids") or []
            if kind in ("observed", "inferred") and not c_evs:
                report["errors"].append(f"claim {cl.get('claim_id')} ({kind}) must cite at least one evidence_id")
            for eid in c_evs:
                if eid not in ev_ids:
                    report["errors"].append(f"claim {cl.get('claim_id')} cites unknown evidence_id '{eid}'")

    report["ok"] = len(report["errors"]) == 0
    report_path = Path(args.report) if args.report else (out_dir / "audit_report.json")
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
