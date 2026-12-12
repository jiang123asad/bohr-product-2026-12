#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end self-test for the coverage/omission Skill.

All references and records are synthetic. Checks the frozen denominator, hit
matching, duplicate reference merging, four miss categories tied to a query /
field / source / window, supplemental marginal gain with a fixed denominator,
the no-retrieval and no-supplemental cases, determinism and the validator.
"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "scripts" / "run.py"
VALIDATE = ROOT / "scripts" / "validate.py"
CASE = ROOT / "examples" / "mini_case.json"


def run(cmd):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env)
    return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    failures = []
    tmp = Path(tempfile.mkdtemp(prefix="coverage-selftest-"))
    out1, out2 = tmp / "run1", tmp / "run2"

    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(CASE),
                                "--task", str(tmp / "none.md"), "--out", str(out1)])
    if code != 0:
        print("SELF-TEST FAIL")
        print(" - run.py failed:", stderr or stdout)
        return 1
    result = load(out1 / "result.json")
    counts = result.get("counts", {})
    cov = result.get("coverage", {})

    if result.get("status") != "partial":
        failures.append(f"status {result.get('status')} != partial (scopus timeout)")
    expected = {"reference_total_raw": 9, "reference_unique": 8, "reference_duplicates": 1,
                "reference_ineligible": 1, "reference_eligible": 7, "reference_matchable": 7,
                "reference_hits": 7, "reference_missed": 0, "reference_missed_baseline": 4,
                "reference_resolved_by_supplemental": 4}
    for key, value in expected.items():
        if counts.get(key) != value:
            failures.append(f"counts.{key}={counts.get(key)} != {value}")
    if cov.get("baseline_coverage_matchable") != 0.4286:
        failures.append(f"baseline coverage {cov.get('baseline_coverage_matchable')} != 0.4286")
    if cov.get("coverage_matchable") != 1.0:
        failures.append(f"final coverage {cov.get('coverage_matchable')} != 1.0")
    if cov.get("denominator_retrieval_dependent") is not False:
        failures.append("denominator is marked retrieval-dependent")
    if "reference set" not in (cov.get("denominator_origin") or "").lower():
        failures.append("denominator origin does not name the frozen reference set")

    cats = result.get("miss_categories", {})
    for category in ("query_term_gap", "time_window_gap", "source_gap", "field_restriction"):
        if cats.get(category) != 1:
            failures.append(f"miss category {category}={cats.get(category)} != 1")
    misses = {m["ref_id"]: m for m in result.get("miss_analysis", [])}
    checks = {
        "r4": ("query_term_gap", "q3"),
        "r5": ("time_window_gap", "q4"),
        "r6": ("source_gap", "q4"),
        "r7": ("field_restriction", "q3"),
    }
    for rid, (category, query_id) in checks.items():
        miss = misses.get(rid)
        if not miss:
            failures.append(f"{rid} has no miss analysis")
            continue
        if miss["category"] != category:
            failures.append(f"{rid} category {miss['category']} != {category}")
        if miss["query_id"] != query_id:
            failures.append(f"{rid} query {miss['query_id']} != {query_id}")
        if not miss.get("evidence"):
            failures.append(f"{rid} miss has no evidence")
    if not misses.get("r5", {}).get("time_window"):
        failures.append("time_window_gap does not carry a window")
    if misses.get("r6", {}).get("source") != "embase":
        failures.append("source_gap does not name embase")

    refs = {r["ref_id"]: r for r in result.get("references", [])}
    if refs.get("r8", {}).get("status") != "ineligible":
        failures.append("r8 (retracted) was not excluded from the denominator")
    if "r1dup" in refs:
        failures.append("duplicate reference r1dup was not merged")

    sup = result.get("supplemental_search", {})
    if not sup.get("performed"):
        failures.append("supplemental search was not recognised")
    else:
        if sup.get("denominator_fixed") is not True or sup.get("denominator") != 7:
            failures.append("supplemental search does not use the fixed denominator 7")
        if sup.get("coverage_before") != 0.4286 or sup.get("coverage_after") != 1.0:
            failures.append("supplemental before/after coverage is wrong")
        if sup.get("absolute_gain") != 0.5714:
            failures.append(f"absolute gain {sup.get('absolute_gain')} != 0.5714")
        if sup.get("new_hit_count") != 4:
            failures.append("supplemental new_hit_count != 4")
        if len(sup.get("per_query", [])) != 5:
            failures.append("supplemental per-query log incomplete")
        rounds = sup.get("per_round", [])
        if [r["new_hit_count"] for r in rounds] != [3, 1, 0]:
            failures.append(f"per-round gains {[r['new_hit_count'] for r in rounds]} != [3, 1, 0]")
        stop = sup.get("stop_rule", {})
        if stop.get("reason") != "no_new_hits" or stop.get("at_round") != 3:
            failures.append(f"stop rule {stop} is not no_new_hits at round 3")

    contract = load(CASE).get("output_contract")
    if result.get("output_contract") != contract:
        failures.append("output_contract was not preserved verbatim")
    if result.get("notes") != result.get("summary"):
        failures.append("contract alias 'notes' was not filled")

    code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input", str(CASE),
                                "--result", str(out1 / "result.json")])
    if code != 0:
        failures.append(f"validate.py failed: {stderr or stdout}")
    else:
        report = json.loads(stdout)
        if report.get("errors"):
            failures.append(f"validator errors: {report['errors']}")

    # Determinism
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(CASE),
                                "--task", str(tmp / "none.md"), "--out", str(out2)])
    if code != 0:
        failures.append(f"second run failed: {stderr or stdout}")
    else:
        result2 = load(out2 / "result.json")
        sig1 = [(r["ref_id"], r["status"], r.get("match_method"), r.get("miss_category"))
                for r in result["references"]]
        sig2 = [(r["ref_id"], r["status"], r.get("match_method"), r.get("miss_category"))
                for r in result2["references"]]
        if sig1 != sig2:
            failures.append("reference matching is not deterministic across runs")

    # The denominator must stay frozen when retrieval is removed: 7, not 0.
    no_retrieval = copy.deepcopy(load(CASE))
    no_retrieval["case_id"] = "synthetic-coverage-no-retrieval"
    no_retrieval.pop("retrieval", None)
    no_retrieval.pop("supplemental_queries", None)
    nr_path = tmp / "no_retrieval.json"
    nr_path.write_text(json.dumps(no_retrieval, ensure_ascii=False), encoding="utf-8")
    out3 = tmp / "no_retrieval"
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(nr_path),
                                "--task", str(tmp / "none.md"), "--out", str(out3)])
    if code != 0:
        failures.append(f"no-retrieval run failed: {stderr or stdout}")
    else:
        nr = load(out3 / "result.json")
        if nr["coverage"]["denominator_matchable"] != 7:
            failures.append("denominator changed when retrieval was removed")
        if nr["coverage"]["numerator"] != 0:
            failures.append("no-retrieval run reports hits")
        if nr["coverage"]["coverage_matchable"] != 0.0:
            failures.append("no-retrieval coverage is not 0.0")
        if nr["supplemental_search"].get("marginal_gain") is not None:
            failures.append("no-retrieval run claims marginal gain")

    # Without supplemental queries, no gain is claimed and four misses remain.
    no_sup = copy.deepcopy(load(CASE))
    no_sup["case_id"] = "synthetic-coverage-no-supplemental"
    no_sup.pop("supplemental_queries", None)
    ns_path = tmp / "no_sup.json"
    ns_path.write_text(json.dumps(no_sup, ensure_ascii=False), encoding="utf-8")
    out4 = tmp / "no_sup"
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(ns_path),
                                "--task", str(tmp / "none.md"), "--out", str(out4)])
    if code != 0:
        failures.append(f"no-supplemental run failed: {stderr or stdout}")
    else:
        ns = load(out4 / "result.json")
        if ns["coverage"]["numerator"] != 3 or ns["coverage"]["missed_count"] != 4:
            failures.append("no-supplemental coverage should be 3 hits / 4 misses")
        if ns["supplemental_search"].get("performed") is not False:
            failures.append("no-supplemental run claims a supplemental search")
        if ns["supplemental_search"].get("marginal_gain") is not None:
            failures.append("no-supplemental run claims marginal gain")

    # Empty and missing cases
    empty_path = tmp / "empty.json"
    empty_path.write_text(json.dumps({"case_id": "synthetic-coverage-empty",
                                      "reference_set": [], "retrieval": {"records": []}}),
                          encoding="utf-8")
    out5 = tmp / "empty"
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(empty_path),
                                "--task", str(tmp / "none.md"), "--out", str(out5)])
    if code != 0:
        failures.append(f"empty run failed: {stderr or stdout}")
    else:
        if load(out5 / "result.json")["status"] != "empty":
            failures.append("empty reference set did not produce status empty")

    out6 = tmp / "missing"
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(tmp / "absent.json"),
                                "--task", str(tmp / "none.md"), "--out", str(out6)])
    if code != 0:
        failures.append(f"missing-case run failed: {stderr or stdout}")
    else:
        if load(out6 / "result.json")["status"] != "error":
            failures.append("missing case did not produce status error")

    print("SELF-TEST", "PASS" if not failures else "FAIL")
    for item in failures:
        print(" -", item)
    print("artifacts:", tmp)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
