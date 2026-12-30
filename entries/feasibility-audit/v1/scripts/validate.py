#!/usr/bin/env python3
"""Independent validator for feasibility review outputs.

Re-reads the case and result, recomputes contract fields, scores, decisions,
quantity/time/cost arithmetic, risk grading, gaps/uncertainty separation and
artifact counts. Exits 1 on any structural error.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

CHALLENGE_ID = "challenge-2e2c5820"
CATEGORIES = {"hypothesis_variables", "controls", "equipment_materials", "time_cost",
              "parameter_range", "risk_anomaly", "ethics_safety"}
WEIGHTS = {"hypothesis_variables": 15, "controls": 15, "equipment_materials": 15,
           "time_cost": 15, "parameter_range": 10, "risk_anomaly": 15, "ethics_safety": 15}
STATUS_VALUE = {"pass": 1.0, "conditional": 0.5, "unknown": 0.25, "fail": 0.0}
DECISIONS = {"feasible", "conditionally_feasible", "not_feasible", "insufficient_information"}
RESOURCE_STATUSES = {"available", "partial", "outsourced", "procure", "missing", "unknown"}
COST_STATUSES = {"known", "unknown_price", "in_kind_no_charge"}


def unit_key(u) -> str:
    u = C.normalize_unit(u) or ""
    if len(u) > 2 and u.endswith("s") and not u.endswith("ss"):
        u = u[:-1]
    return u


def csv_rows(path: Path) -> list[dict]:
    try:
        tbl = C.read_csv_table(path)
        return [r for r in tbl.rows if any(str(v).strip() for k, v in r.items() if k != "__row__")]
    except Exception:
        return []


def param_state(p: dict) -> str:
    """Return inside / outside / incomplete for one normalized parameter."""
    dom = p.get("domain") or {}
    vals = p.get("values") if isinstance(p.get("values"), list) and p.get("values") else (
        [p.get("value")] if p.get("value") is not None else [])
    unit = p.get("unit") or ""
    has_domain = dom.get("values") is not None or dom.get("min") is not None or dom.get("max") is not None
    if not vals or not unit or not has_domain:
        return "incomplete"
    d_unit = p.get("domain_unit") or ""
    try:
        check_vals = [float(v) for v in vals]
    except (TypeError, ValueError):
        return "incomplete"
    if d_unit and unit_key(unit) != unit_key(d_unit):
        conv_vals = []
        for v in vals:
            cv, exact, _ = C.convert_value(v, unit, d_unit)
            if not exact or cv is None:
                return "incomplete"
            conv_vals.append(cv)
        check_vals = conv_vals
    if dom.get("values") is not None:
        allowed = dom["values"]
        if not all(isinstance(a, (int, float)) for a in allowed):
            return "incomplete"
        for v in check_vals:
            if not any(abs(v - float(a)) <= 1e-9 for a in allowed):
                return "outside"
        return "inside"
    lo, hi = dom.get("min"), dom.get("max")
    for v in check_vals:
        if lo is not None and v < lo - 1e-9:
            return "outside"
        if hi is not None and v > hi + 1e-9:
            return "outside"
    return "inside"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--report", default=None)
    args = ap.parse_args(argv)
    errors, warnings, checks = [], [], []

    def check(name, ok, detail="", warning_only=False):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})
        if not ok:
            (warnings if warning_only else errors).append(f"{name}: {detail}")

    case, err = C.load_case(args.input)
    check("case-readable", not err, err)
    rp = Path(args.result)
    out = Path(args.out)
    check("result-exists", rp.exists(), str(rp))
    if not rp.exists():
        C.write_json(args.report or out / "validation.json",
                     {"ok": False, "errors": errors, "warnings": warnings, "checks": checks})
        print(json.dumps({"ok": False, "errors": errors}, indent=2))
        return 1
    res = C.read_json(rp)
    check("case-id", str(res.get("case_id")) == str(case.get("case_id") or case.get("id") or "unknown"),
          f"{res.get('case_id')} vs {case.get('case_id')}")
    check("challenge-id", res.get("challenge_id") == CHALLENGE_ID, str(res.get("challenge_id")))
    check("status", res.get("status") in {"ok", "partial", "empty", "error"}, str(res.get("status")))
    if "output_contract" in case:
        check("contract", res.get("output_contract") == case.get("output_contract"), "contract changed")
    else:
        check("contract", res.get("output_contract") is None)
    check("missing-is-list", isinstance(res.get("missing"), list), type(res.get("missing")).__name__)
    check("uncertainty-is-list", isinstance(res.get("uncertainty"), list), type(res.get("uncertainty")).__name__)

    # ---- output_contract field self-check (independent recomputation) ----
    stored_path = out / "contract_checklist.json"
    check("file:contract_checklist.json", stored_path.exists(), str(stored_path))
    recomputed = C.check_output_contract(case.get("output_contract"), res)
    for e in recomputed["entries"]:
        check(f"contract-field:{e['field']}", e["ok"],
              e["note"] or f"expected {e['expected_type']}, got {e['actual_type']}")
    if stored_path.exists():
        try:
            stored = C.read_json(stored_path)
            s_sum, r_sum = stored.get("summary") or {}, recomputed["summary"]
            check("contract-checklist-stored", s_sum.get("total") == r_sum.get("total") and
                  s_sum.get("ok") == r_sum.get("ok") and s_sum.get("failed_fields") == r_sum.get("failed_fields"),
                  f"stored {s_sum} vs recomputed {r_sum}")
        except Exception as exc:
            check("contract-checklist-readable", False, str(exc))
    res_self = (res.get("contract_selfcheck") or {}).get("summary") or {}
    check("contract-selfcheck-in-result", res_self.get("total") == recomputed["summary"].get("total") and
          res_self.get("ok") == recomputed["summary"].get("ok"),
          f"{res_self} vs {recomputed['summary']}")

    for art in res.get("artifacts") or []:
        p = out / art["path"]
        check(f"artifact:{art['path']}", p.exists(), str(p))
        if p.exists() and art.get("sha256"):
            check(f"artifact-hash:{art['path']}", C.sha256_file(p) == art["sha256"], "hash mismatch")

    if res.get("status") in {"ok", "partial"}:
        for f in ("review.md", "review.json", "feasibility_matrix.csv", "resource_status.csv",
                  "budget.csv", "blockers.csv", "scorecard.csv", "risk_register.csv", "gaps.csv",
                  "uncertainty.csv", "contract_checklist.json"):
            check(f"file:{f}", (out / f).exists(), f"{f} missing")
        plans = (res.get("review") or {}).get("plans") or []
        check("plans>=1", len(plans) >= 1, str(len(plans)))
        check("one-recommended", sum(1 for x in res.get("scorecard") or [] if x.get("recommended")) == 1,
              "recommended count != 1")
        risk_register = res.get("risk_register") or []
        gaps = res.get("gaps") or []
        uncertainties = res.get("uncertainties") or []

        # CSV counts must match result lists
        check("csv:feasibility_matrix", len(csv_rows(out / "feasibility_matrix.csv")) == 7 * len(plans),
              f"{len(csv_rows(out / 'feasibility_matrix.csv'))} vs {7 * len(plans)}")
        check("csv:resource_status", len(csv_rows(out / "resource_status.csv")) == len(res.get("resource_status") or []),
              f"{len(csv_rows(out / 'resource_status.csv'))} vs {len(res.get('resource_status') or [])}")
        check("csv:blockers", len(csv_rows(out / "blockers.csv")) == len(res.get("blockers") or []),
              f"{len(csv_rows(out / 'blockers.csv'))} vs {len(res.get('blockers') or [])}")
        check("csv:scorecard", len(csv_rows(out / "scorecard.csv")) == len(plans),
              f"{len(csv_rows(out / 'scorecard.csv'))} vs {len(plans)}")
        check("csv:risk_register", len(csv_rows(out / "risk_register.csv")) == len(risk_register),
              f"{len(csv_rows(out / 'risk_register.csv'))} vs {len(risk_register)}")
        check("csv:gaps", len(csv_rows(out / "gaps.csv")) == len(gaps),
              f"{len(csv_rows(out / 'gaps.csv'))} vs {len(gaps)}")
        check("csv:uncertainty", len(csv_rows(out / "uncertainty.csv")) == len(uncertainties),
              f"{len(csv_rows(out / 'uncertainty.csv'))} vs {len(uncertainties)}")
        check("csv:budget", len(csv_rows(out / "budget.csv")) ==
              sum(len(p.get("cost_rows") or []) for p in plans), "budget.csv row count mismatch")
        check("missing-list", len(res.get("missing") or []) == len(gaps),
              f"{len(res.get('missing') or [])} vs {len(gaps)} gaps")

        for p in plans:
            pid = p.get("plan")
            cats = p.get("categories") or {}
            check(f"plan:{pid}:categories", set(cats.keys()) == CATEGORIES,
                  str(set(cats.keys()) ^ CATEGORIES))
            check(f"plan:{pid}:score", 0 <= p.get("score", -1) <= 100, str(p.get("score")))
            check(f"plan:{pid}:decision", p.get("decision") in DECISIONS, str(p.get("decision")))
            for key, cat in cats.items():
                check(f"plan:{pid}:{key}:status", cat.get("status") in STATUS_VALUE, str(cat.get("status")))
                check(f"plan:{pid}:{key}:details-list", isinstance(cat.get("details"), list),
                      type(cat.get("details")).__name__)
                check(f"plan:{pid}:{key}:locator", bool(cat.get("locator")), "category locator missing")
            # score recomputation
            expected_score = round(sum(WEIGHTS[k] * STATUS_VALUE.get(cats.get(k, {}).get("status"), 0)
                                       for k in CATEGORIES), 1)
            check(f"plan:{pid}:score-recompute", abs(expected_score - (p.get("score") or 0)) <= 0.11,
                  f"expected {expected_score}, got {p.get('score')}")
            # decision rule recomputation
            unknown_count = sum(1 for k in CATEGORIES if cats.get(k, {}).get("status") == "unknown")
            conditional_count = sum(1 for k in CATEGORIES if cats.get(k, {}).get("status") == "conditional")
            fail_count = sum(1 for k in CATEGORIES if cats.get(k, {}).get("status") == "fail")
            blockers = p.get("blockers") or []
            critical_count = sum(1 for b in blockers if b.get("severity") == "critical")
            if unknown_count >= 4:
                exp_decision = "insufficient_information"
            elif critical_count:
                exp_decision = "not_feasible"
            elif (p.get("score") or 0) >= 80 and conditional_count == 0 and unknown_count == 0 and fail_count == 0:
                exp_decision = "feasible"
            elif (p.get("score") or 0) >= 50:
                exp_decision = "conditionally_feasible"
            else:
                exp_decision = "not_feasible"
            check(f"plan:{pid}:decision-rule", p.get("decision") == exp_decision,
                  f"expected {exp_decision}, got {p.get('decision')}")
            # time arithmetic
            if p.get("duration_days") is not None and p.get("start_day") is not None:
                check(f"plan:{pid}:finish", p.get("finish_day") is not None and
                      abs((p.get("start_day") + p["duration_days"]) - p["finish_day"]) < 0.05,
                      f"{p.get('start_day')}+{p.get('duration_days')} vs {p.get('finish_day')}")
            drivers = p.get("start_drivers") or []
            if drivers:
                max_driver = max(float(d.get("days") or 0) for d in drivers)
                check(f"plan:{pid}:start-drivers", abs(max_driver - (p.get("start_day") or 0)) < 0.05,
                      f"max driver {max_driver} vs start {p.get('start_day')}")
            if p.get("finish_day") is not None and p.get("deadline_days") is not None:
                check(f"plan:{pid}:within-deadline", p.get("within_deadline") ==
                      (p["finish_day"] <= p["deadline_days"]),
                      f"{p.get('finish_day')} vs {p.get('deadline_days')}")
            # cost arithmetic
            cost_rows = p.get("cost_rows") or []
            for c in cost_rows:
                check(f"plan:{pid}:cost-status:{c.get('item')}", c.get("status") in COST_STATUSES,
                      str(c.get("status")))
            known = sum((x.get("line_total") or 0) for x in cost_rows)
            check(f"plan:{pid}:cost", abs(known - (p.get("known_cost") or 0)) < 0.05,
                  f"{known} vs {p.get('known_cost')}")
            unknown_rows = [c for c in cost_rows if c.get("status") == "unknown_price"]
            if p.get("declared_budget") is None or unknown_rows or p.get("unknown_cost_items"):
                exp_budget = None
            else:
                exp_budget = (p.get("known_cost") or 0) <= p["declared_budget"] + 1e-9
            check(f"plan:{pid}:within-budget", p.get("within_budget") == exp_budget,
                  f"expected {exp_budget}, got {p.get('within_budget')}")
            # resource quantity/status invariants
            resources = p.get("resources") or []
            em_status = cats.get("equipment_materials", {}).get("status")
            for x in resources:
                req = x.get("requirement")
                check(f"plan:{pid}:resource-status:{req}", x.get("status") in RESOURCE_STATUSES,
                      str(x.get("status")))
                if x.get("resource") is None:
                    check(f"plan:{pid}:unmatched:{req}", x.get("status") == "unknown",
                          "unmatched resource must be unknown")
                if (x.get("shortfall_qty") or 0) > 1e-9:
                    check(f"plan:{pid}:shortfall-status:{req}", x.get("status") in {"missing", "partial"},
                          f"shortfall but status {x.get('status')}")
                    check(f"plan:{pid}:shortfall-not-pass:{req}", em_status != "pass",
                          "shortfall resource counted as pass")
                if x.get("status") in {"unknown", "partial"}:
                    check(f"plan:{pid}:unverified-not-pass:{req}", em_status != "pass",
                          f"{x.get('status')} resource counted as pass")
                if x.get("unit_compatible") is False:
                    check(f"plan:{pid}:unit-mismatch-not-pass:{req}", em_status != "pass",
                          "unit-mismatch resource counted as pass")
                # independent quantity recomputation when both quantities are numeric
                rq, cq = x.get("required_qty"), x.get("contract_qty")
                if rq is not None and cq is not None:
                    ru, cu = unit_key(x.get("required_unit")), unit_key(x.get("contract_unit"))
                    if not ru or not cu or ru == cu:
                        exp_short = max(0.0, float(rq) - float(cq))
                        check(f"plan:{pid}:qty-shortfall:{req}",
                              abs(exp_short - float(x.get("shortfall_qty") or 0)) < 0.05,
                              f"expected shortfall {exp_short}, got {x.get('shortfall_qty')}")
                        if exp_short > 1e-9:
                            check(f"plan:{pid}:qty-shortfall-status:{req}", x.get("status") in {"missing", "partial"},
                                  "numeric shortfall not reflected in status")
                    else:
                        conv, exact, _ = C.convert_value(float(rq), x.get("required_unit"), x.get("contract_unit"))
                        if exact and conv is not None:
                            exp_short = max(0.0, conv - float(cq))
                            check(f"plan:{pid}:qty-shortfall-converted:{req}",
                                  abs(exp_short - float(x.get("shortfall_qty") or 0)) < 0.05,
                                  f"expected converted shortfall {exp_short}, got {x.get('shortfall_qty')}")
                # throughput recomputation
                if x.get("days_needed") is not None and rq is not None and x.get("capacity_per_day") is not None:
                    import math
                    exp_days = math.ceil((float(rq) / float(x["capacity_per_day"])) - 1e-9)
                    check(f"plan:{pid}:days-needed:{req}", int(x["days_needed"]) == exp_days,
                          f"expected {exp_days}, got {x.get('days_needed')}")
            if em_status == "pass":
                check(f"plan:{pid}:pass-resources",
                      all(x.get("status") in {"available", "outsourced", "procure"} and not (x.get("shortfall_qty") or 0) > 1e-9
                          for x in resources) and bool(resources),
                      "equipment_materials pass with non-pass or missing resources")
            # risk grading consistency
            plan_risks = [r for r in risk_register if r.get("plan") == pid]
            complete = [r for r in plan_risks if r.get("completeness") == "complete"]
            for r in plan_risks:
                check(f"plan:{pid}:risk-fields:{r.get('risk_id')}",
                      isinstance(r.get("missing_fields"), list), "missing_fields not a list")
                if r.get("completeness") == "complete":
                    check(f"plan:{pid}:risk-complete:{r.get('risk_id')}",
                          bool(r.get("detection") and r.get("mitigation") and r.get("stop_rule")),
                          "complete risk lacks detection/mitigation/stop_rule")
            risk_status = cats.get("risk_anomaly", {}).get("status")
            if risk_status == "pass":
                handled = [r for r in plan_risks if r.get("mitigation") and
                           (r.get("detection") or r.get("stop_rule") or r.get("fallback"))]
                check(f"plan:{pid}:risk-pass", len(handled) >= 3,
                      f"risk pass with {len(handled)} handled risk(s)")
            if risk_status == "fail":
                check(f"plan:{pid}:risk-fail",
                      any(r.get("severity") == "critical" and not r.get("mitigation") for r in plan_risks),
                      "risk fail without a critical unmitigated risk")
            # parameter range consistency
            states = [param_state(x) for x in (p.get("params") or [])]
            pr = cats.get("parameter_range", {}).get("status")
            if pr == "pass":
                check(f"plan:{pid}:param-pass", bool(states) and all(s == "inside" for s in states),
                      str(states))
            elif pr == "fail":
                check(f"plan:{pid}:param-fail", any(s == "outside" for s in states), str(states))
            elif pr == "conditional":
                check(f"plan:{pid}:param-conditional", "outside" not in states and "incomplete" in states,
                      str(states))
            elif pr == "unknown":
                check(f"plan:{pid}:param-unknown", not states or all(s == "incomplete" for s in states),
                      str(states))
            # ethics consistency
            eth = p.get("ethics") or {}
            if cats.get("ethics_safety", {}).get("status") == "pass":
                eth_ok_status = (p.get("ethics_status") in {"approved", "exempt", "not_required"} or
                                 (p.get("ethics_status") == "unknown" and eth.get("no_trigger_stated") and
                                  not eth.get("requires_ethics") and not eth.get("hazardous")))
                check(f"plan:{pid}:ethics-pass-status", eth_ok_status, str(p.get("ethics_status")))
                if eth.get("hazardous"):
                    check(f"plan:{pid}:ethics-pass-sds", bool(eth.get("sds")),
                          "hazardous work pass without SDS/hazard handling")
        # blocker fields
        for b in res.get("blockers") or []:
            check(f"blocker:{b.get('plan')}:{b.get('category')}:severity",
                  b.get("severity") in {"critical", "major", "minor"}, str(b.get("severity")))
            check(f"blocker:{b.get('plan')}:{b.get('category')}:resolution", bool(b.get("resolution")),
                  "blocker resolution missing")
            check(f"blocker:{b.get('plan')}:{b.get('category')}:owner", bool(b.get("owner")),
                  "blocker owner missing")
        for g in gaps:
            if g.get("blocking") == "yes":
                check(f"gap:{g.get('plan')}:{g.get('gap_type')}:action", bool(g.get("next_action")),
                      "blocking gap without next_action")
        check("review-disclaimer", "not a vendor quote" in C.read_text(out / "review.md").lower(),
              "prospective-contract disclaimer missing")
        check("no-approval-claim", "authorise execution" not in C.read_text(out / "review.md").lower() or
              "does not authorise" in C.read_text(out / "review.md").lower(),
              "review claims execution authorisation")
        if res.get("status") == "ok":
            check("ok-three-plans", len(plans) == 3, str(len(plans)))
            check("ok-contract", bool((res.get("review") or {}).get("contract")), "empty contract on ok status")
            check("ok-no-insufficient", all(p.get("decision") != "insufficient_information" for p in plans),
                  "insufficient_information plan on ok status")

    ok = not errors
    C.write_json(args.report or out / "validation.json",
                 {"ok": ok, "challenge_id": CHALLENGE_ID, "checks": checks,
                  "errors": errors, "warnings": warnings, "validated_at": C.utc_now()})
    print(json.dumps({"ok": ok, "errors": errors, "warnings": warnings}, indent=2, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
