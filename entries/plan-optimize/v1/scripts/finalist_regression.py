#!/usr/bin/env python3
"""Focused synthetic regression for finalist numerical/timing/revision rules.

All fixtures are generated here. These checks establish software behaviour only;
they are not formal evaluation cases or evidence that a protocol is executable.
"""
from __future__ import annotations

import math
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common as C  # noqa: E402
import design as D  # noqa: E402
import run as R  # noqa: E402


def main() -> int:
    failures: list[str] = []
    passed = 0

    def check(name: str, condition: bool, detail="") -> None:
        nonlocal passed
        if condition:
            passed += 1
        else:
            failures.append(f"{name}: {detail or 'condition failed'}")

    # Numeric scalars are parsed strictly; prose, booleans and non-finite values
    # cannot silently become planning defaults or observations.
    check("strict-zero", R.strict_num(0) == 0.0)
    check("strict-exponent", R.strict_num(" 5e-2 ") == 0.05)
    for index, value in enumerate((True, "0.05 alpha", "1,000", float("nan"), float("inf"), {}, [])):
        check(f"strict-reject-{index}", R.strict_num(value) is None, repr(value))

    def ss_case(**sample):
        return {"arms": ["control", "treatment"], "sample_size": sample}

    valid = R.sample_size(ss_case(alpha=0.05, power=0.8, tails=2, effect_size=0.5, sd=1.0))
    check("mean-n", valid.get("n_per_group") == 63 and valid.get("total_n") == 126, str(valid))
    check("mean-power", valid.get("status") == "computed" and valid.get("achieved_power") >= 0.8, str(valid))

    invalid_samples = [
        ("alpha-text", {"alpha": "0.05 two-sided", "effect_size": 0.5, "sd": 1}),
        ("power-text", {"power": "80 percent", "effect_size": 0.5, "sd": 1}),
        ("tails-text", {"tails": "two", "effect_size": 0.5, "sd": 1}),
        ("delta-unit-in-value", {"effect_size": "0.5 g", "sd": 1}),
        ("missing-sd", {"effect_size": 0.5}),
        ("multiple-methods", {"effect_size": 0.5, "sd": 1, "p1": 0.2, "p2": 0.4}),
        ("equal-proportions", {"p1": 0.2, "p2": 0.2}),
        ("percentage-as-proportion", {"p1": 20, "p2": 40}),
        ("fixed-zero", {"n_per_group": 0}),
        ("fixed-fraction", {"n_per_group": 2.5}),
    ]
    for name, sample in invalid_samples:
        result = R.sample_size(ss_case(**sample))
        check(name, result.get("status") == "input_error" and result.get("n_per_group") is None
              and bool(result.get("errors")), str(result))

    proportion = R.sample_size(ss_case(p1=0.2, p2=0.4))
    check("proportion-computed", proportion.get("method") == "two_proportion"
          and proportion.get("n_per_group", 0) >= 2 and proportion.get("achieved_power") is not None,
          str(proportion))
    relative = R.sample_size(ss_case(cv=0.2, relative_effect=20, relative_effect_unit="percent"))
    check("relative-percent-explicit", relative.get("status") == "computed"
          and relative.get("inputs", {}).get("relative_effect_fraction") == 0.2, str(relative))
    bad_relative_unit = R.sample_size(ss_case(cv=0.2, relative_effect=0.2, relative_effect_unit="ppm"))
    check("relative-unit-rejected", bad_relative_unit.get("status") == "input_error", str(bad_relative_unit))
    check("molarity-case-preserved", C.normalize_unit("mM") == "mmol/l"
          and C.normalize_unit("µM") == "µmol/l")
    check("length-not-molarity", C.normalize_unit("mm") == "mm" and C.normalize_unit("µm") == "µm")

    # Time values carry explicit dimensions and per-sample work uses total_n.
    check("duration-hours", R._time_value("2 h", "duration_min", 8) == (120.0, None))
    wait_value, wait_error = R._time_value("12 h", "wait_days", 8)
    check("wait-calendar-hours", wait_error is None and math.isclose(wait_value, 0.5), str((wait_value, wait_error)))
    check("duration-unit-error", R._time_value("2 mM", "duration_min", 8)[0] is None)

    step_case = {
        "steps": [{"id": "S01", "phase": "measurement", "action": "Measure",
                   "duration": "2 h", "per_sample": True, "depends_on": [],
                   "equipment": "reader", "materials": "sample", "parameters": "dose"}]
    }
    variables, _ = R.build_variables(step_case)
    steps, _ = R.build_steps(step_case, variables, [], [], total_n=10, workday_hours=8)
    check("per-sample-workload", steps[0].get("effective_duration_min") == 1200
          and steps[0].get("sample_count_for_workload") == 10, str(steps[0]))
    check("per-sample-schedule", R.timeline_summary(steps, 8).get("duration_days") == 2.5,
          str(R.timeline_summary(steps, 8)))
    chain_case = {"steps": [
        {"id": "S01", "phase": "preparation", "action": "Prepare", "duration_min": 60,
         "depends_on": [], "equipment": "bench", "materials": "sample", "parameters": "dose"},
        {"id": "S02", "phase": "analysis", "action": "Analyze", "duration_min": 60,
         "depends_on": ["S01"], "parameters": "model"},
    ]}
    chain_steps, _ = R.build_steps(chain_case, variables, [], [], total_n=2, workday_hours=8)
    check("critical-path-execution-order", R.timeline_summary(chain_steps, 8).get("critical_path") == ["S01", "S02"],
          str(R.timeline_summary(chain_steps, 8)))
    unresolved_steps, _ = R.build_steps(step_case, variables, [], [], total_n=None, workday_hours=8)
    check("unresolved-workload", R.timeline_summary(unresolved_steps, 8).get("schedulable") is False)
    negative_case = {"steps": [dict(step_case["steps"][0], duration_min=-1)]}
    negative_steps, _ = R.build_steps(negative_case, variables, [], [], total_n=10, workday_hours=8)
    check("negative-time-unscheduled", R.timeline_summary(negative_steps, 8).get("schedulable") is False)

    # Measurement validation separates executed, QC-confirmed observations from
    # planned/pending/non-finite rows and preserves the actual source path.
    def measurement_case(record):
        return {
            "factors": [{"name": "dose", "definition": "assigned dose", "unit": "µM",
                         "measurement": "dose log", "levels": [0, 1, 10]}],
            "response": [{"name": "response", "definition": "synthetic readout", "unit": "a.u.",
                          "measurement": "reader"}],
            "experiment": {"measurement_records": [record]},
        }

    def feedback_for(record):
        case = measurement_case(record)
        variables, _ = R.build_variables(case)
        return case, variables, D.build_feedback_loop(case, variables, [])

    _, _, accepted = feedback_for({"dose": 1, "response": 1.2, "units": {"dose": "µM"}, "qc_pass": True})
    check("measurement-accepted", accepted.get("accepted_record_indices") == [0], str(accepted))
    check("measurement-source-path", accepted["records"][0].get("source") ==
          "input:case.json#/experiment/measurement_records/0", str(accepted["records"][0]))
    for name, record, field in [
        ("qc-missing", {"dose": 1, "response": 1.2}, "qc_unconfirmed"),
        ("qc-pending", {"dose": 1, "response": 1.2, "qc_pass": True, "status": "pending"}, "qc_failed"),
        ("target-nan", {"dose": 1, "response": float("nan"), "qc_pass": True}, "invalid_targets"),
        ("parameter-bool", {"dose": True, "response": 1.2, "qc_pass": True}, "invalid_parameters"),
        ("unit-mismatch", {"dose": 1, "response": 1.2, "units": {"dose": "µL"}, "qc_pass": True}, "unit_errors"),
        ("outside-domain", {"dose": 2, "response": 1.2, "qc_pass": True}, "out_of_domain_parameters"),
    ]:
        _, _, feedback = feedback_for(record)
        row = feedback["records"][0]
        check(name, not row.get("accepted_for_update") and bool(row.get(field)), str(row))

    # Revision completeness requires reason, evidence, explicit conclusion scope
    # and a link from every accepted measurement to operator evidence.
    base_case, variables, valid_feedback = feedback_for({"dose": 1, "response": 1.2, "qc_pass": True})
    revised_case = dict(base_case)
    revised_case["budget"] = 250
    metadata = {"reason": "synthetic resource update", "evidence": [{"source": "fixture", "locator": "row 0"}],
                "conclusion_scope": "engineering regression only"}
    revision = D.build_revision("finalize", base_case, revised_case, {"budget": 250}, metadata,
                                {}, {}, valid_feedback)
    check("revision-complete", revision.get("evidence_complete") is True
          and revision.get("feedback_response_complete") is True, str(revision))
    no_scope = dict(metadata)
    no_scope.pop("conclusion_scope")
    incomplete = D.build_revision("finalize", base_case, revised_case, {"budget": 250}, no_scope,
                                  {}, {}, valid_feedback)
    check("revision-scope-required", incomplete.get("evidence_complete") is False)

    measurement_base = {"factors": base_case["factors"], "response": base_case["response"]}
    measurement_revised = dict(measurement_base)
    measurement_revised["measurements"] = [{"dose": 1, "response": 1.2, "qc_pass": True}]
    _, _, measurement_feedback = feedback_for({"dose": 1, "response": 1.2, "qc_pass": True})
    unlinked = D.build_revision("finalize", measurement_base, measurement_revised,
                                {"measurements": measurement_revised["measurements"]},
                                {"reason": "new measurement", "evidence": [{"source": "unrelated file"}],
                                 "conclusion_scope": "no scope broadening"}, {}, {}, measurement_feedback)
    check("measurement-link-required", unlinked.get("measurement_response_complete") is False, str(unlinked))

    # Contract delivery is checked independently of generation success.
    with tempfile.TemporaryDirectory(prefix="protocol_contract_") as tmp:
        contract_case = {"case_id": "SYNTH-CONTRACT",
                         "output_contract": {"sample size": {"type": "object"}, "recommended_version": "string"}}
        builder = C.ResultBuilder(contract_case, "challenge-cf1995b5", tmp, tmp)
        builder.data["sample_size"] = {"n_per_group": 2}
        builder.data["recommended"] = "V2"
        builder.apply_contract({"sample_size": "sample_size", "recommended_version": "recommended"})
        compliance = builder.data["contract_compliance"]
        check("contract-normalized-mapping", compliance.get("ok") is True
              and builder.data.get("sample size") == {"n_per_group": 2}
              and builder.data.get("recommended_version") == "V2", str(compliance))
        builder.data["sample_size"] = []
        builder.apply_contract({"sample_size": "sample_size", "recommended_version": "recommended"})
        check("contract-type-error", bool(builder.data["contract_compliance"].get("type_errors")))
        check("contract-self-check-records", any(c.get("normalized") == "sample_size" and c.get("status") == "type_error"
                                                 for c in builder.data["contract_compliance"].get("checks") or []),
              str(builder.data["contract_compliance"].get("checks")))
        nested = {"case_id": "SYNTH-NESTED-CONTRACT",
                  "output_contract": {"protocol.sample_size": {"type": "object"},
                                      "status": {"type": "string", "enum": ["ok", "partial"]}}}
        nb = C.ResultBuilder(nested, "challenge-cf1995b5", tmp, tmp)
        nb.data["protocol"] = {"sample_size": {"n_per_group": 2}}
        nb.data["status"] = "ok"
        nb.apply_contract({})
        ncomp = nb.data["contract_compliance"]
        check("contract-nested-self-check", ncomp.get("ok") is True and
              all(c.get("present") is True and c.get("type_ok") is True for c in ncomp.get("checks") or []) and
              nb.data.get("protocol.sample_size") == {"n_per_group": 2}, str(ncomp))
        nb.data["status"] = "unknown"
        nb.apply_contract({})
        check("contract-enum-error", any(c.get("status") == "enum_error"
                                          for c in nb.data["contract_compliance"].get("checks") or []),
              str(nb.data["contract_compliance"].get("checks")))

    # Candidate provenance, risk/alternative separation and plan fallbacks.
    prov_case = {"arms": ["control", "treatment"], "budget": 1000,
                 "sample_size": {"effect_size": 0.5, "sd": 1.0, "alpha": 0.05, "power": 0.8, "tails": 2}}
    pv_vars, _ = R.build_variables(prov_case)
    pv_ss = R.sample_size(prov_case)
    pv_mat, _ = R.build_materials(prov_case)
    pv_equip = R.build_equipment(prov_case)
    pv_steps, _ = R.build_steps(prov_case, pv_vars, pv_mat, pv_equip, pv_ss.get("total_n"), 8)
    pv_tl = R.timeline_summary(pv_steps, 8)
    pv_cands = R.build_candidates(prov_case, pv_ss, pv_tl, pv_mat, pv_equip, 1000)
    pv_rec = next(c["version"] for c in pv_cands if c.get("recommended"))
    prov = D.build_candidate_provenance(prov_case, pv_cands, pv_ss, 1000)
    check("provenance-all-candidates", {r["version"] for r in prov} == {"V1", "V2", "V3"} and
          all(set(D.CANDIDATE_PROVENANCE_PARAMETERS) <= {r["parameter"] for r in prov if r["version"] == v}
              for v in ("V1", "V2", "V3")), str(prov[:1]))
    v1_total = next(r for r in prov if r["version"] == "V1" and r["parameter"] == "total_n")
    check("provenance-total-formula", v1_total.get("value") == 63 * 2 * 1 and
          "63 * 2 * 1" in v1_total.get("basis", ""), str(v1_total))
    pv_risks = R.build_risks(prov_case)
    ra = D.build_risks_and_alternatives(pv_risks, pv_cands, pv_rec)
    check("risks-alternatives-unit", ra.get("risk_count") == len(ra.get("alternatives") or []) == len(pv_risks) and
          {p.get("to_version") for p in ra.get("plan_fallbacks") or []} == {"V1", "V2", "V3"} - {pv_rec},
          str(ra.get("plan_fallbacks")))

    # A directional two-arm contrast puts the intervention before the control.
    hypothesis = "Compared with control, treatment increases response by at least 10%."
    hypothesis_case = {"arms": ["control", "treatment"], "hypotheses": [hypothesis],
                       "analysis_model": "two-group test", "response": base_case["response"]}
    rules = D.build_decision_rules(hypothesis_case, [hypothesis], variables, valid)
    check("intervention-control-order", rules and rules[0].get("primary_contrast", "").startswith("treatment vs control"),
          str(rules))
    assessments = D.assess_hypotheses(["Treatment may do something."], variables)
    check("hypothesis-gap-visible", bool(assessments[0].get("missing_elements")), str(assessments))

    print(f"FINALIST REGRESSION: {passed} passed, {len(failures)} failed")
    if failures:
        for failure in failures:
            print("FAIL " + failure)
        return 1
    print("FINALIST REGRESSION PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
