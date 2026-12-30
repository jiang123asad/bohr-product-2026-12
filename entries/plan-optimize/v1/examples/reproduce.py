#!/usr/bin/env python3
"""Reproduce the synthetic end-to-end example and verify the expected invariants.

This is an engineering fixture only: it is not a real experiment, vendor quote,
approval or benchmark result. It runs the same public commands documented in
README.md / SKILL.md and then checks a small set of observable outputs.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
CASE = PKG / "examples" / "mini_case.json"
EXPECTED = PKG / "examples" / "expected.md"


def run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="Reproduce and verify the synthetic protocol example")
    ap.add_argument("--out", default=None, help="directory for output/work (default: a fresh temp directory)")
    ap.add_argument("--clean", action="store_true", help="remove a generated temp directory on success")
    args = ap.parse_args(argv)

    temp_root = None
    if args.out:
        base = Path(args.out).resolve()
        if base.exists():
            shutil.rmtree(base)
        base.mkdir(parents=True)
    else:
        temp_root = Path(tempfile.mkdtemp(prefix="plan_optimize_example_"))
        base = temp_root
    out_dir = base / "output"
    work_dir = base / "work"
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    task_path = base / "task.md"
    task_path.write_text("Reproduce the synthetic protocol fixture; engineering check only.\n", encoding="utf-8")

    generate = [sys.executable, "-B", str(PKG / "scripts" / "run.py"), "--input", str(CASE),
                "--task", str(task_path), "--out", str(out_dir), "--work", str(work_dir)]
    validate = [sys.executable, "-B", str(PKG / "scripts" / "validate.py"), "--input", str(CASE),
                "--result", str(out_dir / "result.json"), "--out", str(out_dir)]
    print("RUN:", " ".join(f'"{c}"' if " " in c else c for c in generate))
    p = run(generate)
    if p.returncode != 0:
        print(p.stdout)
        print(p.stderr)
        print("EXAMPLE REPRODUCTION FAIL: run.py returned", p.returncode)
        return 1
    print("RUN:", " ".join(f'"{c}"' if " " in c else c for c in validate))
    v = run(validate)
    if v.returncode != 0:
        print(v.stdout)
        print(v.stderr)
        print("EXAMPLE REPRODUCTION FAIL: validate.py returned", v.returncode)
        return 1

    res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
    checks: list[tuple[str, bool, str]] = []

    def check(name: str, condition: bool, detail: str = "") -> None:
        checks.append((name, bool(condition), detail))

    ss = res.get("sample_size") or {}
    cands = res.get("candidates") or []
    timeline = res.get("timeline") or {}
    compliance = res.get("contract_compliance") or {}
    eu = res.get("exceptions_uncertainties") or {}
    ra = res.get("risks_and_alternatives") or {}
    prov = res.get("candidate_provenance") or []
    vehicle = next((m for m in res.get("materials") or [] if m.get("item") == "Vehicle (DMSO)"), {})
    expected_files = [
        "protocol.md", "protocol.json", "effective_case.json", "sample_size.json", "timeline.json",
        "variables.csv", "controls.csv", "steps.csv", "materials.csv", "equipment.csv", "risks.csv",
        "stopping_rules.json", "risks_and_alternatives.json", "alternatives.csv",
        "candidate_provenance.csv", "exceptions_and_uncertainties.json", "exceptions.csv",
        "uncertainties.csv", "missing_inputs.csv", "safety.json", "data_management.md",
        "assumptions.csv", "candidates.csv", "design_ledger.json", "feedback_loop.json",
        "revision_log.json", "revision.md", "preflight.json", "preflight.md", "result.json",
    ]
    check("case_id", res.get("case_id") == "SYNTH-PROTOCOL-001", str(res.get("case_id")))
    check("status ok", res.get("status") == "ok", str(res.get("status")))
    check("sample size 63/126", ss.get("n_per_group") == 63 and ss.get("total_n") == 126,
          f"{ss.get('n_per_group')}/{ss.get('total_n')}")
    check("three candidates, one recommended", len(cands) == 3 and
          sum(1 for c in cands if c.get("recommended")) == 1, str(len(cands)))
    check("missing catalogue/price not invented", vehicle.get("catalog") in (None, "", "TO CONFIRM") and
          vehicle.get("unit_price") in (None, "", "TO CONFIRM"), str(vehicle))
    check("cost remains partial", all(c.get("cost_known") is None and
                                      c.get("cost_status") == "partial_unknown_resource_inputs" for c in cands),
          str([c.get("cost_status") for c in cands]))
    check("timeline 17.12 working days, S01->S06", abs((timeline.get("duration_days") or 0) - 17.12) < 0.05 and
          timeline.get("critical_path") == ["S01", "S02", "S03", "S04", "S05", "S06"],
          f"{timeline.get('duration_days')} {timeline.get('critical_path')}")
    check("contract self-check passes", compliance.get("ok") is True and
          all(c.get("status") in {"pass", "null"} for c in compliance.get("checks") or []) and
          compliance.get("fail_count") == 0, str(compliance.get("checks")))
    check("candidate provenance covers 12 parameters x 3 versions",
          {r.get("version") for r in prov} == {"V1", "V2", "V3"} and
          all(len([r for r in prov if r.get("version") == v]) >= 12 for v in ("V1", "V2", "V3")),
          str(len(prov)))
    check("risks and alternatives separated", ra.get("risk_count") == len(ra.get("alternatives") or []) ==
          len(res.get("risks") or []) and bool(ra.get("plan_fallbacks")), str(ra.get("risk_count")))
    check("exceptions empty, uncertainties and missing listed", eu.get("exceptions") == [] and
          len(eu.get("uncertainties") or []) >= 2 and
          any(m.get("field") in {"materials.catalog", "materials.unit_price"} for m in eu.get("missing") or []),
          str(eu.get("summary")))
    check("execution_ready false", (res.get("protocol") or {}).get("execution_ready") is False)
    check("all expected artifacts exist and are hashed",
          all((out_dir / name).exists() for name in expected_files) and
          {a.get("path") for a in res.get("artifacts") or []} >= set(expected_files) - {"result.json"},
          str([name for name in expected_files if not (out_dir / name).exists()]))

    for name, ok, detail in checks:
        print(("PASS " if ok else "FAIL ") + name + (f" :: {detail}" if detail and not ok else ""))
    failures = [name for name, ok, _ in checks if not ok]
    print(f"Output directory: {out_dir}")
    print(f"Expected-result reference: {EXPECTED}")
    if failures:
        print("EXAMPLE REPRODUCTION FAIL: " + ", ".join(failures))
        return 1
    print(f"EXAMPLE REPRODUCTION PASS ({len(checks)} checks)")
    if args.clean and temp_root is not None:
        shutil.rmtree(temp_root, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
