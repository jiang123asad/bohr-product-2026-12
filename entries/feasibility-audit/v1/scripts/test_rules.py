#!/usr/bin/env python3
"""Pure-function regression tests for the feasibility review rules.

Synthetic values only; no formal case data. Run: python -X utf8 -B scripts/test_rules.py
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common as C  # noqa: E402
import run as R  # noqa: E402

failures: list[str] = []


def expect(name: str, cond: bool, detail: str = "") -> None:
    print(("PASS " if cond else "FAIL ") + name + (f" :: {detail}" if detail and not cond else ""))
    if not cond:
        failures.append(name)


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    # parameter domains
    d = R.parse_domain("20-80")
    expect("domain range", d["min"] == 20 and d["max"] == 80, str(d))
    d = R.parse_domain({"min": 20, "max": 80})
    expect("domain dict", d["min"] == 20 and d["max"] == 80, str(d))
    d = R.parse_domain([5, 10, 20])
    expect("domain finite list", d["values"] == [5.0, 10.0, 20.0], str(d))
    d = R.parse_domain(">= 3")
    expect("domain lower bound", d["min"] == 3 and d["max"] is None, str(d))
    d = R.parse_domain("10, 20, 30")
    expect("domain csv set", d["values"] == [10.0, 20.0, 30.0], str(d))
    d = R.parse_domain([{"value": 0.1, "label": "low"}, {"value": 1, "label": "high"}])
    expect("domain dict list", d["values"] == [0.1, 1.0], str(d))

    # quantity comparison with unit conversion
    ok, req, avail, note = R.compare_quantity(0.4, "L", 500, "mL")
    expect("0.4 L <= 500 mL", ok and abs(req - 400) < 1e-9 and abs(avail - 500) < 1e-9, note)
    ok, req, avail, note = R.compare_quantity(2, "L", 500, "mL")
    expect("2 L > 500 mL", ok and req > avail, note)
    ok, req, avail, note = R.compare_quantity(2, "vials", 3, "vial")
    expect("plural unit singularised", ok and req == 2 and avail == 3, note)
    ok, req, avail, note = R.compare_quantity(2, "vial", 3, "mL")
    expect("incompatible units flagged", not ok, note)

    # specification comparison
    expect("spec exact", R.compare_spec("400-700 nm", "400-700 nm") == "exact")
    expect("spec contained", R.compare_spec("400-700 nm", "400-700 nm, 96-well") == "contained")
    expect("spec range covered", R.compare_spec("400-700 nm", "300-900 nm") == "range_covered")
    expect("spec differs", R.compare_spec("400-700 nm", "200-300 nm") == "differs")
    expect("spec not stated", R.compare_spec("", "400-700 nm") == "not_stated")

    # negation-aware controls
    expect("affirmed positive control", R.has_affirmed(r"positive control", "Vehicle control and positive control."))
    expect("no positive control", not R.has_affirmed(r"positive control", "We use no positive control."))
    expect("positive control not included", not R.has_affirmed(r"positive control", "Positive control is not included."))
    expect("without positive control", not R.has_affirmed(r"positive control", "Run without a positive control."))
    expect("non-randomised", not R.has_affirmed(r"randomi[sz]\w*", "non-randomised allocation"))
    expect("blinding false suffix", not R.has_affirmed(r"blinding", "blinding: false"))
    expect("plural count groups", R._parse_plural_count("3 groups and 2 replicates", "groups|arms|conditions") == 3)
    expect("plural count arms", R._parse_plural_count("5 arms", "groups|arms|conditions") == 5)
    expect("plural count no digit", R._parse_plural_count("arms were balanced", "groups|arms|conditions") is None)

    # ethics triggers and negation
    eth = R._parse_ethics({}, "No human or animal samples; non-hazardous reagents.")
    expect("no ethics trigger", eth["no_trigger_stated"] and not eth["triggers"] and not eth["hazardous"], str(eth))
    eth = R._parse_ethics({}, "Human serum samples; ethics approval pending, lead time 10 days.")
    expect("human serum pending", eth["required"] and eth["approval_status"] == "pending" and
           eth["approval_lead_days"] == 10 and "human" in eth["triggers"], str(eth))
    eth = R._parse_ethics({}, "IRB approval: approved; SDS on file.")
    expect("approved with SDS", eth["approval_status"] == "approved" and eth["sds"], str(eth))
    eth = R._parse_ethics({}, "No ethics approval required; cell-free assay.")
    expect("ethics not required", eth["approval_status"] == "not_required" and not eth["required"], str(eth))

    # risk grading and text support
    rk = R.normalize_risk({"name": "contamination", "severity": "major", "detection": "blank",
                           "mitigation": "repeat", "stop_rule": "stop if positive"}, "", "P", 1)
    expect("risk complete", rk["completeness"] == "complete" and not rk["missing_fields"], str(rk))
    rk = R.normalize_risk({"name": "contamination"}, "", "P", 1)
    expect("risk name only", rk["completeness"] == "incomplete" and
           set(rk["missing_fields"]) == {"detection", "mitigation", "stop_rule"}, str(rk))
    rk = R.normalize_risk({"name": "contamination"}, "Monitor contamination by blank wells every plate; "
                           "repeat the affected plate; stop if two blanks are positive.", "P", 1)
    expect("risk text support", rk["completeness"] == "complete", str(rk))
    rk = R.normalize_risk("contamination: monitor blanks; repeat plate; stop if two blanks positive.", "", "P", 1)
    expect("risk descriptive string", rk["completeness"] == "complete", str(rk))
    rk = R.normalize_risk({"name": "backup shaker failure"}, "", "P", 1)
    expect("risk name not mitigation", rk["completeness"] == "incomplete", str(rk))
    rk = R.normalize_risk({"name": "contamination", "severity": "high", "detection": "blank",
                           "mitigation": "repeat", "stop_rule": "stop if positive"}, "", "P", 1)
    expect("stated high maps major", rk["severity"] == "major" and rk["severity_source"] == "stated", str(rk))
    expect("severity toxic critical", R.derive_severity("toxic reagent spill")[0] == "critical")
    expect("severity contamination major", R.derive_severity("contamination")[0] == "major")
    expect("severity unspecified", R.derive_severity("odd observation")[0] == "unspecified")

    # end-to-end rule evaluation in memory: throughput, unit conversion, n x groups x replicates
    plan = {
        "id": "PX", "label": "synthetic", "text": "Shaker, buffer and samples; n = 5 per group, 4 groups, "
        "3 replicates; 2 days; budget 5000. Vehicle control, positive control, randomised. "
        "Temperature 25 C (range 20-80 C). Three failure modes with detection, mitigation and stop rules. "
        "No human or animal samples; non-hazardous reagents.",
        "objective": "Synthetic rule test", "variables": [{"name": "pH", "unit": "pH", "measurement": "meter"}],
        "controls": ["vehicle control", "positive control", "randomised"],
        "equipment": [{"name": "Shaker", "spec": "50-300 rpm", "qty": 60, "unit": "run", "days": 2}],
        "materials": [{"name": "Buffer", "qty": "2 L"}],
        "n_per_group": 5, "groups": 4, "replicates": 3, "duration_days": 2, "budget": 5000,
        "parameters": [{"name": "temperature", "value": 25, "unit": "C", "range": {"min": 20, "max": 80}}],
        "risks": [
            {"name": "contamination", "detection": "blank", "mitigation": "repeat", "stop_rule": "stop if positive"},
            {"name": "drift", "detection": "check", "mitigation": "recalibrate", "stop_rule": "halt if out of tolerance"},
            {"name": "spill", "detection": "visual check", "mitigation": "clean and repeat", "stop_rule": "stop if hazardous"},
        ],
    }
    contract = [
        {"row": 1, "name": "Shaker", "type": "equipment", "status": "available", "spec": "50-300 rpm",
         "qty": 100.0, "unit": "run", "capacity_per_day": 20.0, "unit_price": 10.0, "price_basis": "per_day",
         "source": "synthetic[row 1]"},
        {"row": 2, "name": "Buffer", "type": "material", "status": "available", "spec": ">=99%",
         "qty": 500.0, "unit": "mL", "unit_price": 1.0, "price_basis": "per_unit", "source": "synthetic[row 2]"},
        {"row": 3, "name": "Samples", "type": "sample", "status": "available", "qty": 50.0,
         "unit": "aliquots", "source": "synthetic[row 3]"},
    ]
    req = R.parse_requirements(plan, contract)
    expect("n x groups x replicates", req["required_samples"] == 60, str(req["required_samples"]))
    res = R.eval_plan(plan, req, contract, 40, 5000, {})
    by = {x["requirement"]: x for x in res["resources"]}
    expect("shaker throughput partial", by["Shaker"]["status"] == "partial" and by["Shaker"]["days_needed"] == 3,
           str(by.get("Shaker")))
    expect("buffer unit shortfall", by["Buffer"]["status"] == "missing" and
           abs(by["Buffer"]["shortfall_qty"] - 1500) < 1e-6, str(by.get("Buffer")))
    expect("sample shortfall", by["Samples"]["status"] == "missing" and by["Samples"]["shortfall_qty"] == 10,
           str(by.get("Samples")))
    expect("buffer cost converted", abs(res["known_cost"] - 2020.0) < 0.01, str(res["known_cost"]))
    expect("critical blockers", res["decision"] == "not_feasible" and
           any(b["severity"] == "critical" for b in res["blockers"]), res["decision"])
    expect("controls/parameter/risk pass", all(res["categories"][k]["status"] == "pass"
                                               for k in ("controls", "parameter_range", "risk_anomaly", "ethics_safety")),
           str({k: v["status"] for k, v in res["categories"].items()}))
    plan2 = dict(plan)
    plan2["text"] = "Shaker, buffer and samples; n = 5 per group; 2 days; budget 5000. No reliability controls described here."
    plan2["controls"] = {"negative_control": True, "positive_control": False, "randomization": "blocked"}
    req2 = R.parse_requirements(plan2, contract)
    res2 = R.eval_plan(plan2, req2, contract, 40, 5000, {})
    expect("dict controls positive false", res2["categories"]["controls"]["status"] == "conditional",
           str(res2["categories"]["controls"]))

    # output_contract checklist
    chk = C.check_output_contract({"a": "array", "b": "object", "c": "number", "d": "string"},
                                  {"a": [1], "b": {"x": 1}, "c": 3, "d": "ok"})
    expect("contract checklist ok", chk["summary"]["ok"] == 4 and chk["summary"]["failed"] == 0, str(chk["summary"]))
    chk = C.check_output_contract({"a": "array"}, {"a": {"wrong": 1}})
    expect("contract checklist type fail", chk["summary"]["failed"] == 1 and
           chk["entries"][0]["note"].startswith("expected list"), str(chk["entries"]))
    chk = C.check_output_contract({"b": "object"}, {"b": None})
    expect("contract checklist missing", chk["entries"][0]["present"] is False, str(chk["entries"]))

    if failures:
        print("TEST-RULES FAIL: " + ", ".join(failures))
        return 1
    print("TEST-RULES PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
