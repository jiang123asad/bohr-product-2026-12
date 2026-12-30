#!/usr/bin/env python3
"""Synthetic end-to-end test for protocol generation/refinement."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent


def run(cmd):
    if cmd and cmd[0] == sys.executable:
        cmd = [cmd[0], "-B", *cmd[1:]]
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    tmp = Path(tempfile.mkdtemp(prefix="protocol_selftest_"))
    inp, out = tmp / "input", tmp / "output"
    for d in (inp, out):
        d.mkdir()
    case = json.loads((PKG / "examples" / "mini_case.json").read_text(encoding="utf-8"))
    (inp / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")
    (inp / "task.md").write_text("Generate and compare three versioned protocols for this objective.", encoding="utf-8")
    failures = []

    def expect(name, cond, detail=""):
        print(("PASS " if cond else "FAIL ") + name + (f" :: {detail}" if detail and not cond else ""))
        if not cond:
            failures.append(name)

    base = [sys.executable, str(HERE / "run.py"), "--input", str(inp / "case.json"),
            "--task", str(inp / "task.md"), "--out", str(out)]
    p = run(base)
    expect("exit 0", p.returncode == 0, p.stdout + p.stderr)
    if not (out / "result.json").exists():
        print(p.stdout, p.stderr)
        return 1
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    ss = res.get("sample_size") or {}
    c = res.get("counts") or {}
    expect("status ok", res.get("status") == "ok", str(res.get("status")))
    expect("n per group computed", ss.get("n_per_group") == 63, str(ss.get("n_per_group")))
    expect("power method", ss.get("method") == "two_group_mean", str(ss.get("method")))
    expect("three candidates", c.get("candidates") == 3, str(c.get("candidates")))
    expect("one recommended", sum(1 for x in res.get("candidates") or [] if x.get("recommended")) == 1,
           str(res.get("candidates")))
    expect("protocol.md", (out / "protocol.md").exists())
    expect("variables.csv", (out / "variables.csv").exists())
    expect("controls.csv", (out / "controls.csv").exists())
    expect("steps.csv", (out / "steps.csv").exists())
    expect("timeline.json", (out / "timeline.json").exists())
    expect("assumptions.csv", (out / "assumptions.csv").exists())
    expect("candidate files", len(list((out / "candidate_plans").glob("V*.md"))) == 3)
    expect("contract fields", all(k in res for k in case["output_contract"]), str(res.get("contract_compliance")))
    compliance = res.get("contract_compliance") or {}
    expect("contract self-check", len(compliance.get("checks") or []) == len(case["output_contract"]) and
           all(c.get("present") is True and c.get("type_ok") is True and c.get("status") in {"pass", "null"}
               for c in compliance.get("checks") or []) and compliance.get("fail_count") == 0, str(compliance))
    expect("not execution ready", (res.get("protocol") or {}).get("execution_ready") is False)
    expect("design ledger artifact", (out / "design_ledger.json").exists())
    expect("feedback artifact", (out / "feedback_loop.json").exists())
    expect("revision artifact", (out / "revision_log.json").exists())
    expect("preflight artifact", (out / "preflight.json").exists())
    expect("candidate provenance artifact", (out / "candidate_provenance.csv").exists())
    expect("risks alternatives artifacts", (out / "risks_and_alternatives.json").exists() and
           (out / "alternatives.csv").exists())
    expect("exceptions uncertainties artifacts", (out / "exceptions_and_uncertainties.json").exists() and
           (out / "exceptions.csv").exists() and (out / "uncertainties.csv").exists() and
           (out / "missing_inputs.csv").exists())
    ledger = res.get("design_ledger") or {}
    expect("hypothesis-evidence chain", ledger.get("chain") == "hypothesis -> variables -> controls -> sample -> steps -> decision -> risks")
    expect("ledger linked", bool(ledger.get("rows")) and all(r.get("trace_status") == "linked" for r in ledger["rows"]),
           str(ledger.get("rows")))
    expect("decision gates", bool(res.get("decision_rules")) and "not proof of equivalence" in
           json.dumps(res["decision_rules"], ensure_ascii=False))
    expect("baseline awaits measurements", (res.get("feedback_loop") or {}).get("state") == "awaiting_measurements")
    expect("baseline preflight structurally ok", (res.get("preflight") or {}).get("ok") is True,
           str(res.get("preflight")))
    s04 = next(s for s in (res.get("protocol") or {}).get("steps") or [] if s.get("id") == "S04")
    expect("declared zero duration preserved", s04.get("duration_min") == 0, str(s04))
    expect("no false animal match", (res.get("safety") or {}).get("animal_involved") is False,
           str(res.get("safety")))
    expect("complete SDS not listed missing", not (res.get("safety") or {}).get("sds_missing"))

    from common import read_text
    import csv
    mat_rows = list(csv.DictReader((out / "materials.csv").open(encoding="utf-8")))
    mat = read_text(out / "materials.csv")
    expect("catalog preserved", "SX-001" in mat)
    vehicle = next((r for r in mat_rows if r["item"] == "Vehicle (DMSO)"), {})
    expect("missing catalog not invented", vehicle.get("catalog") == "", str(vehicle))
    expect("missing price not invented", vehicle.get("unit_price") == "", str(vehicle))
    protocol = read_text(out / "protocol.md")
    expect("formula in protocol", "n/group = 2*(z(1-a/2)+z(power))^2" in protocol)
    expect("planning disclaimer", "planning document" in protocol)
    expect("to-confirm items", "Vehicle (DMSO) unit_price" in read_text(out / "assumptions.csv"))
    prov = res.get("candidate_provenance") or []
    prov_versions = {r.get("version") for r in prov}
    expect("candidate provenance complete", prov_versions == {"V1", "V2", "V3"} and
           all(len([r for r in prov if r.get("version") == v]) >= 12 for v in prov_versions) and
           all(r.get("basis") and r.get("source") and r.get("status") and r.get("recheck") for r in prov),
           str(prov[:2]))
    ra = res.get("risks_and_alternatives") or {}
    expect("risk alternatives separated", ra.get("risk_count") == len(ra.get("alternatives") or []) ==
           len(res.get("risks") or []) and bool(ra.get("plan_fallbacks")),
           str(ra.get("summary") or ra.get("risk_count")))
    eu = res.get("exceptions_uncertainties") or {}
    expect("exceptions and uncertainties separated", res.get("exceptions") == eu.get("exceptions") and
           res.get("uncertainties") == eu.get("uncertainties") and res.get("missing") == eu.get("missing") and
           not eu.get("exceptions") and len(eu.get("uncertainties") or []) >= 2 and
           any(m.get("field") in {"materials.catalog", "materials.unit_price"} for m in eu.get("missing") or []),
           str(eu.get("summary")))
    expect("protocol separate registers", "16. Exceptions, uncertainties and missing inputs" in protocol and
           "Alternative paths and plan-level fallbacks" in protocol and "### Exceptions" in protocol and
           "### Uncertainties" in protocol and "### Missing inputs" in protocol)
    candidate_plan_text = read_text(out / "candidate_plans" / "V2_confirmatory.md")
    expect("candidate plan provenance and registers", "## Parameter provenance" in candidate_plan_text and
           "## Risks and alternatives" in candidate_plan_text and "### Exceptions" in candidate_plan_text and
           "### Missing inputs" in candidate_plan_text)

    v = run([sys.executable, str(HERE / "validate.py"), "--input", str(inp / "case.json"),
             "--result", str(out / "result.json"), "--out", str(out)])
    expect("validator", v.returncode == 0, v.stdout + v.stderr)

    # Measurement-aware finalize: exact diff, evidence, scope and validated row.
    work = tmp / "work"
    work.mkdir()
    override = {
        "_revision": {
            "reason": "Synthetic resource update plus one QC-passed measurement; engineering regression only.",
            "evidence": [{"source": "synthetic fixture", "locator": "selftest measurement row 0"}],
            "conclusion_scope": "No biological conclusion is drawn; only the revision and feedback mechanics are tested.",
        },
        "budget": 250,
        "measurements": [{
            "compound X dose": 10,
            "grain yield": 1.25,
            "units": {"compound X dose": "µM", "grain yield": "g/plant"},
            "qc_pass": True,
            "batch": "SYNTH-B1",
        }],
    }
    (work / "protocol_overrides.json").write_text(json.dumps(override, indent=2, ensure_ascii=False), encoding="utf-8")
    pf = run(base + ["--stage", "finalize", "--work", str(work)])
    expect("finalize exit 0", pf.returncode == 0, pf.stdout + pf.stderr)
    final = json.loads((out / "result.json").read_text(encoding="utf-8"))
    revision = final.get("revision") or {}
    feedback = final.get("feedback_loop") or {}
    expect("revision two changes", revision.get("change_count") == 2, str(revision))
    expect("revision reason retained", "Synthetic resource update" in str(revision.get("reason")))
    expect("revision evidence complete", revision.get("evidence_complete") is True)
    expect("revision budget diff", any(c.get("path") == "/budget" and c.get("before") == 5000 and c.get("after") == 250
                                       for c in revision.get("changes") or []), str(revision.get("changes")))
    expect("revision native records", any(c.get("path") == "/measurements" for c in final.get("change_records") or []))
    expect("measurement accepted", feedback.get("accepted_count") == 1 and feedback.get("state") == "ready_for_revision",
           str(feedback))
    expect("measurement provenance", (feedback.get("records") or [{}])[0].get("source") == "input:case.json#/measurements/0")
    expect("no fake optimizer", (feedback.get("recommendation") or {}).get("status") == "not_generated")
    expect("revision markdown", "Conclusion scope" in read_text(out / "revision.md"))
    vf = run([sys.executable, str(HERE / "validate.py"), "--input", str(inp / "case.json"),
              "--result", str(out / "result.json"), "--out", str(out)])
    expect("finalize validator", vf.returncode == 0, vf.stdout + vf.stderr)

    # A changed input without reason/evidence is visible and fails independent validation.
    work_missing = tmp / "work_missing_evidence"
    out_missing = tmp / "missing_evidence_output"
    work_missing.mkdir()
    (work_missing / "protocol_overrides.json").write_text(json.dumps({"budget": 100}), encoding="utf-8")
    pm = run([sys.executable, str(HERE / "run.py"), "--input", str(inp / "case.json"),
              "--out", str(out_missing), "--work", str(work_missing), "--stage", "finalize"])
    expect("missing-evidence finalize runs", pm.returncode == 0, pm.stdout + pm.stderr)
    missing_res = json.loads((out_missing / "result.json").read_text(encoding="utf-8"))
    expect("missing revision evidence flagged", (missing_res.get("revision") or {}).get("evidence_complete") is False)
    vm = run([sys.executable, str(HERE / "validate.py"), "--input", str(inp / "case.json"),
              "--result", str(out_missing / "result.json"), "--out", str(out_missing)])
    expect("missing revision evidence rejected", vm.returncode != 0, vm.stdout + vm.stderr)

    # under-specified case: no effect size, no steps, no materials
    inp2, out2 = tmp / "under_input", tmp / "under_output"
    for d in (inp2, out2):
        d.mkdir()
    under = {"case_id": "SYNTH-PROTOCOL-UNDER", "challenge_id": "challenge-cf1995b5",
             "objective": "Test whether a treatment changes a response.",
             "arms": ["control", "treatment"],
             "output_contract": {"protocol": "object", "sample_size": "object", "timeline": "object",
                                 "candidates": "array", "counts": "object"}}
    (inp2 / "case.json").write_text(json.dumps(under, indent=2), encoding="utf-8")
    p2 = run([sys.executable, str(HERE / "run.py"), "--input", str(inp2 / "case.json"),
              "--task", str(inp2 / "task.md"), "--out", str(out2)])
    expect("under exit 0", p2.returncode == 0, p2.stdout + p2.stderr)
    res2 = json.loads((out2 / "result.json").read_text(encoding="utf-8"))
    expect("under partial", res2.get("status") == "partial", str(res2.get("status")))
    expect("sensitivity grid", (res2.get("sample_size") or {}).get("status") == "assumption_grid",
           str((res2.get("sample_size") or {}).get("status")))
    expect("under three candidates", (res2.get("counts") or {}).get("candidates") == 3,
           str((res2.get("counts") or {}).get("candidates")))
    expect("under disclaimer", "TO CONFIRM" in read_text(out2 / "protocol.md"))
    expect("under missing inputs listed", (res2.get("counts") or {}).get("missing_inputs", 0) >= 2 and
           any(m.get("field") == "steps" for m in res2.get("missing") or []) and
           any(u.get("kind") == "sample_size_grid" for u in res2.get("uncertainties") or []),
           str((res2.get("exceptions_uncertainties") or {}).get("summary")))

    # empty case
    inp3, out3 = tmp / "empty_input", tmp / "empty_output"
    for d in (inp3, out3):
        d.mkdir()
    (inp3 / "case.json").write_text(json.dumps({"case_id": "EMPTY", "challenge_id": "challenge-cf1995b5"}), encoding="utf-8")
    p3 = run([sys.executable, str(HERE / "run.py"), "--input", str(inp3 / "case.json"),
              "--task", str(inp3 / "task.md"), "--out", str(out3)])
    expect("empty exit 0", p3.returncode == 0, p3.stdout + p3.stderr)
    res3 = json.loads((out3 / "result.json").read_text(encoding="utf-8"))
    expect("empty status", res3.get("status") == "empty", str(res3.get("status")))

    # Negative structural regression: duplicate IDs, cycle, bad measurement and
    # automation without simulation must never be presented as ready/valid.
    inp4, out4 = tmp / "bad_input", tmp / "bad_output"
    for d in (inp4, out4):
        d.mkdir()
    bad = {
        "case_id": "SYNTH-BAD-STRUCTURE", "challenge_id": "challenge-cf1995b5",
        "objective": "Synthetic invalid-input regression.", "arms": ["control", "treatment"],
        "factors": [{"name": "dose", "definition": "assigned dose", "unit": "µM",
                     "measurement": "dose log", "levels": [0, 1]}],
        "response": [{"name": "response", "definition": "synthetic readout", "unit": "a.u.",
                      "measurement": "reader"}],
        "steps": [
            {"id": "S01", "phase": "preparation", "action": "A", "duration_min": 10, "depends_on": ["S02"]},
            {"id": "S01", "phase": "measurement", "action": "B", "duration_min": 10, "depends_on": []},
            {"id": "S02", "phase": "analysis", "action": "C", "duration_min": 10, "depends_on": ["S01"]},
        ],
        "measurements": [{"dose": 2, "units": {"dose": "µL"}, "qc_pass": False}],
        "automation": {"platform": "opentrons", "protocol_path": "not_supplied.py"},
    }
    (inp4 / "case.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
    p4 = run([sys.executable, str(HERE / "run.py"), "--input", str(inp4 / "case.json"), "--out", str(out4)])
    expect("bad-structure run does not crash", p4.returncode == 0, p4.stdout + p4.stderr)
    bad_res = json.loads((out4 / "result.json").read_text(encoding="utf-8"))
    bad_pre = bad_res.get("preflight") or {}
    bad_check_ids = {c.get("id") for c in bad_pre.get("checks") or [] if not c.get("ok")}
    expect("duplicate IDs detected", "step-ids-unique" in bad_check_ids, str(bad_pre))
    expect("cycle detected", "timeline-acyclic" in bad_check_ids and
           (bad_res.get("timeline") or {}).get("acyclic") is False, str(bad_res.get("timeline")))
    expect("bad measurement rejected", (bad_res.get("feedback_loop") or {}).get("accepted_count") == 0 and
           len((bad_res.get("feedback_loop") or {}).get("rejected_record_indices") or []) == 1)
    bad_record = (bad_res.get("feedback_loop") or {}).get("records")[0]
    expect("unit/domain/QC errors retained", bool(bad_record.get("unit_errors")) and
           bool(bad_record.get("out_of_domain_parameters")) and bad_record.get("qc_failed") is True,
           str(bad_record))
    expect("automation pass not invented", (bad_pre.get("automation") or {}).get("simulation_evidence_verified") is False)
    bad_exc = bad_res.get("exceptions") or []
    expect("exceptions captured separately", any(e.get("kind") == "structural_preflight_error" for e in bad_exc) and
           any(e.get("kind") == "rejected_measurement" for e in bad_exc) and
           all(e.get("status") == "open" for e in bad_exc), str(bad_exc))
    expect("bad structure partial", bad_res.get("status") == "partial" and bad_pre.get("ok") is False)
    v4 = run([sys.executable, str(HERE / "validate.py"), "--input", str(inp4 / "case.json"),
              "--result", str(out4 / "result.json"), "--out", str(out4)])
    expect("negative validator fails", v4.returncode != 0, v4.stdout + v.stderr)

    # Explicit simulation utility writes honest error evidence for a missing file.
    sim_json = tmp / "missing_simulation.json"
    sim_log = tmp / "missing_simulation.runlog.txt"
    ps = run([sys.executable, str(HERE / "opentrons_simulate.py"), "--protocol", str(tmp / "absent.py"),
              "--out", str(sim_json), "--runlog", str(sim_log)])
    expect("missing protocol nonzero", ps.returncode == 2, ps.stdout + ps.stderr)
    sim_res = json.loads(sim_json.read_text(encoding="utf-8"))
    expect("missing protocol evidence", sim_res.get("status") == "error" and sim_res.get("hardware_execution") is False)

    shutil.rmtree(tmp, ignore_errors=True)
    if failures:
        print("SELF-TEST FAIL: " + ", ".join(failures))
        return 1
    print("SELF-TEST PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
