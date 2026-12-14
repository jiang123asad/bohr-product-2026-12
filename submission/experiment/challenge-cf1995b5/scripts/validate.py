#!/usr/bin/env python3
"""Independent validator for protocol generation outputs."""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from statistics import NormalDist

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import design as D  # noqa: E402
import run as R  # noqa: E402

CHALLENGE_ID = "challenge-cf1995b5"
ND = NormalDist()


def independent_n_mean(delta, sd, alpha, power, tails, population=None):
    if any(v is None for v in (delta, sd, alpha, power, tails)) or not (0 < alpha < 1 and 0 < power < 1):
        return None
    if tails not in (1, 2) or delta <= 0 or sd <= 0:
        return None
    za = ND.inv_cdf(1 - alpha / tails)
    zb = ND.inv_cdf(power)
    raw = 2 * (za + zb) ** 2 * sd ** 2 / delta ** 2
    n = math.ceil(raw)
    if population is not None:
        n = math.ceil(n / (1 + (n - 1) / population))
    return max(2, n)


def independent_n_proportion(p1, p2, alpha, power, tails):
    if any(v is None for v in (p1, p2, alpha, power, tails)) or not (0 < alpha < 1 and 0 < power < 1):
        return None
    if tails not in (1, 2) or not 0 <= p1 <= 1 or not 0 <= p2 <= 1 or p1 == p2:
        return None
    pbar = (p1 + p2) / 2
    null_var = 2 * pbar * (1 - pbar)
    alt_var = p1 * (1 - p1) + p2 * (1 - p2)
    if null_var <= 0 or alt_var <= 0:
        return None
    za, zb = ND.inv_cdf(1 - alpha / tails), ND.inv_cdf(power)
    return max(2, math.ceil((za * math.sqrt(null_var) + zb * math.sqrt(alt_var)) ** 2 / (p1 - p2) ** 2))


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
    check("result-exists", rp.exists(), str(rp))
    if not rp.exists():
        C.write_json(args.report or Path(args.out) / "validation.json",
                     {"ok": False, "errors": errors, "warnings": warnings, "checks": checks})
        print(json.dumps({"ok": False, "errors": errors}, indent=2))
        return 1
    res = C.read_json(rp)
    out = Path(args.out)
    effective_path = out / "effective_case.json"
    effective_case = C.read_json(effective_path) if effective_path.exists() else case
    check("case-id", str(res.get("case_id")) == str(case.get("case_id") or case.get("id") or "unknown"),
          f"{res.get('case_id')} vs {case.get('case_id')}")
    check("challenge-id", res.get("challenge_id") == CHALLENGE_ID, str(res.get("challenge_id")))
    check("status", res.get("status") in {"ok", "partial", "empty", "error"}, str(res.get("status")))
    if "output_contract" in case:
        check("contract", res.get("output_contract") == case.get("output_contract"), "contract changed")
    else:
        check("contract", res.get("output_contract") is None)
    if case.get("output_contract") is not None:
        compliance = res.get("contract_compliance") or {}
        check("contract-delivery", compliance.get("ok") is True,
              f"unmapped={compliance.get('unmapped')}; type_errors={compliance.get('type_errors')}")
        contract = case.get("output_contract")
        keys = list(contract) if isinstance(contract, dict) else contract if isinstance(contract, list) else [contract]
        for key in keys:
            check(f"contract-field:{key}", key in res, "declared output field missing")

    for art in res.get("artifacts") or []:
        p = out / art["path"]
        check(f"artifact:{art['path']}", p.exists(), str(p))
        if p.exists() and art.get("sha256"):
            check(f"artifact-hash:{art['path']}", C.sha256_file(p) == art["sha256"], "hash mismatch")

    if res.get("status") in {"ok", "partial"}:
        required_files = ("protocol.md", "protocol.json", "effective_case.json", "sample_size.json", "timeline.json", "variables.csv",
                          "controls.csv", "steps.csv", "materials.csv", "equipment.csv", "risks.csv", "stopping_rules.json",
                          "safety.json", "data_management.md", "assumptions.csv", "candidates.csv",
                          "design_ledger.json", "feedback_loop.json", "revision_log.json", "revision.md",
                          "preflight.json", "preflight.md")
        for f in required_files:
            check(f"file:{f}", (out / f).exists(), f"{f} missing")
        artifact_paths = {str(a.get("path")).replace("\\", "/") for a in res.get("artifacts") or []}
        for f in required_files:
            check(f"artifact-listed:{f}", f in artifact_paths, f"{f} exists but is not bound by a result artifact hash")
        candidate_artifacts = [p for p in artifact_paths if p.startswith("candidate_plans/V") and p.endswith(".md")]
        check("candidate-artifacts", len(candidate_artifacts) == 3, str(candidate_artifacts))
        proto = res.get("protocol") or {}
        ss = res.get("sample_size") or {}
        disk_protocol = C.read_json(out / "protocol.json") if (out / "protocol.json").exists() else {}
        check("protocol-artifact-consistency", proto == disk_protocol, "result.protocol differs from protocol.json")
        disk_ss = C.read_json(out / "sample_size.json") if (out / "sample_size.json").exists() else {}
        check("sample-size-artifact-consistency", ss == disk_ss == proto.get("sample_size"),
              "result/protocol/sample_size.json disagree")
        for key, filename in (("design_ledger", "design_ledger.json"), ("feedback_loop", "feedback_loop.json"),
                              ("revision", "revision_log.json"), ("preflight", "preflight.json")):
            disk_value = C.read_json(out / filename) if (out / filename).exists() else None
            check(f"artifact-consistency:{filename}", res.get(key) == disk_value == proto.get(key),
                  f"result/protocol/{filename} disagree")
        check("objective", bool(proto.get("objective")), "empty objective")
        check("execution-not-claimed", proto.get("execution_ready") is False, "execution_ready must be false")
        check("three-versions", len(res.get("candidates") or []) == 3, str(len(res.get("candidates") or [])))
        check("one-recommended", sum(1 for x in res.get("candidates") or [] if x.get("recommended")) == 1,
              "recommended count != 1")
        # Independent sample-size arithmetic (formulas are reimplemented here,
        # rather than calling the generator's n helpers).
        check("sample-alpha-domain", isinstance(ss.get("alpha"), (int, float)) and 0 < ss["alpha"] < 1,
              str(ss.get("alpha")))
        check("sample-power-domain", isinstance(ss.get("power"), (int, float)) and 0 < ss["power"] < 1,
              str(ss.get("power")))
        check("sample-tails-domain", ss.get("tails") in {1, 2}, str(ss.get("tails")))
        n_value = ss.get("n_per_group")
        check("sample-n-domain", n_value is None or (isinstance(n_value, int) and n_value >= 1), str(n_value))
        check("sample-input-error-semantics", ss.get("status") != "input_error" or
              (n_value is None and bool(ss.get("errors"))), "invalid sample inputs were hidden")
        inp = ss.get("inputs") or {}
        if ss.get("method") == "two_group_mean":
            n = independent_n_mean(inp.get("delta"), inp.get("sd"), ss.get("alpha"), ss.get("power"),
                                   ss.get("tails"), inp.get("population_size"))
            check("sample-size-arithmetic", n == n_value, f"{n} vs {n_value}")
        elif ss.get("method") == "two_proportion":
            n = independent_n_proportion(inp.get("p1"), inp.get("p2"), ss.get("alpha"), ss.get("power"), ss.get("tails"))
            check("sample-size-arithmetic", n == n_value, f"{n} vs {n_value}")
        elif ss.get("method") == "two_group_standardised":
            n = independent_n_mean(inp.get("standardised_delta"), 1.0, ss.get("alpha"), ss.get("power"),
                                   ss.get("tails"), inp.get("population_size"))
            check("sample-size-arithmetic", n == n_value, f"{n} vs {n_value}")
        expected_arms = max(1, len(D.as_list(effective_case.get("arms") or effective_case.get("groups"))) or 2)
        check("sample-total-arithmetic", (ss.get("total_n") is None and n_value is None) or
              (n_value is not None and ss.get("total_n") == n_value * expected_arms),
              f"total={ss.get('total_n')}; n={n_value}; arms={expected_arms}")
        if ss.get("sensitivity"):
            for row in ss["sensitivity"]:
                relative = row.get("relative_effect")
                if row.get("relative_effect_unit") in {"percent", "%", "percentage"}:
                    relative = relative / 100
                n = independent_n_mean(relative / row["cv"], 1.0, ss.get("alpha"), ss.get("power"), ss.get("tails"))
                check(f"grid:{row['cv']}:{row['relative_effect']}", n == row["n_per_group"], f"{n} vs {row['n_per_group']}")
        # timeline DAG and critical path
        steps = proto.get("steps") or []
        ids = {s.get("id") for s in steps}
        check("step-ids-unique", len(ids) == len(steps), "duplicate step IDs")
        check("dependencies-exist", all(d in ids for s in steps for d in (s.get("depends_on") or [])),
              "unknown dependency ID")
        tl = proto.get("timeline") or {}
        check("critical-path", all(c in ids for c in tl.get("critical_path") or []), "critical path unknown IDs")
        check("duration-arithmetic", tl.get("duration_days") is not None and
              abs(tl["duration_days"] - max((s.get("finish_day") or 0) for s in steps)) < 0.05,
              "duration is not the max finish day")
        graph = D.analyze_step_graph(steps)
        check("timeline-acyclic", graph["acyclic"] and tl.get("acyclic") is True,
              f"cycles={graph['cycles']}")
        check("timeline-graph-diagnostics", tl.get("duplicate_ids") == graph["duplicate_ids"] and
              tl.get("missing_dependencies") == graph["missing_dependencies"],
              "timeline diagnostics differ from the step graph")
        # materials: catalogue and price are either supplied or blank, never fabricated
        for m in proto.get("materials") or []:
            check(f"catalog:{m.get('item')}", m.get("catalog") is None or bool(str(m.get("catalog")).strip()),
                  "empty catalogue string")
            check(f"price:{m.get('item')}", m.get("unit_price") is None or m.get("unit_price") > 0,
                  "non-positive price")
        # candidates arithmetic
        arms = max(1, len(case.get("arms") or []) or 2)
        for cand in res.get("candidates") or []:
            check(f"cand-total:{cand['version']}", cand.get("total_n") == cand.get("n_per_group") * arms * cand.get("batches"),
                  f"{cand.get('total_n')} vs n*arms*batches")
            check(f"cand-power:{cand['version']}", cand.get("power") is None or 0 <= cand["power"] <= 1, "power out of range")
        check("assumptions-kind", all(a.get("kind") in {"fact", "assumption", "to_confirm"} for a in res.get("assumptions") or []),
              "unknown assumption kind")

        # Hypothesis-to-evidence traceability and measurement feedback.
        ledger = res.get("design_ledger") or {}
        ledger_rows = ledger.get("rows") or []
        variable_names = {v.get("name") for v in proto.get("variables") or []}
        decision_ids = {r.get("id") for r in res.get("decision_rules") or []}
        check("ledger-present", bool(ledger_rows), "no hypothesis-to-evidence rows")
        check("ledger-chain", ledger.get("chain") == "hypothesis -> variables -> controls -> sample -> steps -> decision -> risks",
              "unexpected trace chain")
        for row in ledger_rows:
            vv = row.get("variables") or {}
            linked_variables = set(vv.get("independent") or []) | set(vv.get("dependent") or []) | set(vv.get("confounders") or [])
            check(f"ledger-variables:{row.get('decision_rule_id')}", linked_variables <= variable_names,
                  "ledger references an unknown variable")
            linked_steps = set((row.get("steps") or {}).get("all_ids") or [])
            check(f"ledger-steps:{row.get('decision_rule_id')}", linked_steps <= ids,
                  "ledger references an unknown step")
            check(f"ledger-decision:{row.get('decision_rule_id')}", row.get("decision_rule_id") in decision_ids,
                  "ledger decision rule is missing")
            sample = row.get("sample") or {}
            check(f"ledger-sample:{row.get('decision_rule_id')}",
                  sample.get("n_per_group") == ss.get("n_per_group") and sample.get("total_n") == ss.get("total_n"),
                  "ledger sample allocation differs from sample_size")
        feedback = res.get("feedback_loop") or {}
        records = feedback.get("records") or []
        accepted = [r.get("record_index") for r in records if r.get("accepted_for_update")]
        check("feedback-record-count", feedback.get("record_count") == len(records), "measurement record count mismatch")
        check("feedback-accepted-indices", feedback.get("accepted_record_indices") == accepted,
              "accepted measurement indices are inconsistent")
        check("feedback-accepted-count", feedback.get("accepted_count") == len(accepted), "accepted measurement count mismatch")
        for row in records:
            if row.get("accepted_for_update"):
                check(f"feedback-valid:{row.get('record_index')}",
                      not (row.get("schema_errors") or row.get("missing_parameters") or row.get("missing_targets") or
                           row.get("unit_errors") or row.get("out_of_domain_parameters") or row.get("qc_failed")),
                      "an incomplete/out-of-domain/QC-failed row was accepted")
        check("no-implicit-optimizer-claim", (feedback.get("recommendation") or {}).get("status") == "not_generated",
              "an unsupported optimizer recommendation was claimed")

        # Revision records must be complete and bound to the actual revised case.
        revision = res.get("revision") or {}
        changes = revision.get("changes") or []
        check("revision-change-count", revision.get("change_count") == len(changes), "revision diff count mismatch")
        effective_case = C.read_json(out / "effective_case.json") if (out / "effective_case.json").exists() else {}
        check("revision-base-hash", revision.get("base_case_sha256") == D.canonical_hash(case),
              "revision log does not hash the original input case")
        check("revision-case-hash", revision.get("revised_case_sha256") == D.canonical_hash(effective_case),
              "revision log does not hash the effective revised case")
        check("revision-independent-diff", changes == D.diff_json(case, effective_case) if revision.get("stage") == "finalize" else not changes,
              "revision JSON-pointer diff differs from original/effective inputs")
        check("revision-change-schema", all(c.get("path") and c.get("operation") in {"added", "removed", "changed"} and
                                             "before" in c and "after" in c for c in changes),
              "revision diff lacks path/operation/before/after")
        check("revision-evidence-complete", revision.get("evidence_status") == "complete" and
              revision.get("evidence_complete") is True,
              "changed inputs lack revision reason/evidence")
        change_record_paths = {c.get("path") for c in res.get("change_records") or []}
        check("revision-native-change-records", all(c.get("path") in change_record_paths for c in changes),
              "result.change_records does not preserve every revision diff")

        # Structured preflight is a real consistency check, not a decorative pass.
        preflight = res.get("preflight") or {}
        preflight_checks = preflight.get("checks") or []
        pre_errors = [c for c in preflight_checks if not c.get("ok") and c.get("severity") == "error"]
        pre_warnings = [c for c in preflight_checks if not c.get("ok") and c.get("severity") == "warning"]
        check("preflight-error-count", preflight.get("error_count") == len(pre_errors), "preflight error count mismatch")
        check("preflight-warning-count", preflight.get("open_confirmation_count") == len(pre_warnings), "preflight confirmation count mismatch")
        check("preflight-ok-semantics", preflight.get("ok") == (not pre_errors), "preflight ok does not match structural errors")
        check("preflight-structural-ok", preflight.get("ok") is True,
              f"structural preflight failed: {[c.get('id') for c in pre_errors]}")
        check("preflight-not-execution", preflight.get("execution_ready") is False,
              "preflight must not authorize execution")
        automation = preflight.get("automation") or {}
        if automation.get("required"):
            verified = D.verify_simulation_evidence(preflight.get("simulation_evidence"))
            check("automation-evidence-consistency", automation.get("simulation_evidence_verified") == verified["verified"],
                  f"simulation evidence state mismatch: {verified['reason']}")
            check("automation-simulation-passed", verified["verified"], verified["reason"], warning_only=True)
        check("protocol-md", (out / "protocol.md").exists() and "planning document" in C.read_text(out / "protocol.md"),
              "planning disclaimer missing")
        if res.get("status") == "ok":
            check("ok-has-no-template-steps", not any("generic phase template" in u for u in res.get("uncertainty") or []),
                  "status ok despite generic template")

    ok = not errors
    C.write_json(args.report or out / "validation.json",
                 {"ok": ok, "challenge_id": CHALLENGE_ID, "checks": checks,
                  "errors": errors, "warnings": warnings, "validated_at": C.utc_now()})
    print(json.dumps({"ok": ok, "errors": errors, "warnings": warnings}, indent=2, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
