#!/usr/bin/env python3
"""Synthetic end-to-end test for the multistep analysis Skill."""
from __future__ import annotations

import csv
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    tmp = Path(tempfile.mkdtemp(prefix="step_selftest_"))
    failures = []

    def expect(name, cond, detail=""):
        print(("PASS " if cond else "FAIL ") + name + (f" :: {detail}" if detail and not cond else ""))
        if not cond:
            failures.append(name)

    def prepare(name, csv_name, case_name):
        d = tmp / name
        inp, out, work = d / "input", d / "output", d / "work"
        for x in (inp, out, work):
            x.mkdir(parents=True)
        shutil.copy(PKG / "examples" / csv_name, inp / csv_name)
        case = json.loads((PKG / "examples" / case_name).read_text(encoding="utf-8"))
        (inp / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")
        (inp / "task.md").write_text("Run the full ingest-clean-analyse-visualise-report chain. Do not invent numbers.", encoding="utf-8")
        return inp, out, work, case

    def run_case(inp, out, work):
        return run([sys.executable, str(HERE / "run.py"), "--input", str(inp / "case.json"),
                    "--task", str(inp / "task.md"), "--out", str(out), "--work", str(work)])

    # ------------------------------------------------------------------ grouped case
    inp, out, work, case = prepare("main", "mini_step.csv", "mini_case.json")
    p = run_case(inp, out, work)
    expect("run exit 0", p.returncode == 0, p.stdout + p.stderr)
    if not (out / "result.json").exists():
        print(p.stdout, p.stderr)
        return 1
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    c = res.get("counts", {})
    expect("status ok", res.get("status") == "ok", str(res.get("status")))
    expect("31 input rows", c.get("input_rows") == 31, str(c.get("input_rows")))
    expect("30 after dedup", c.get("rows_after_dedup") == 30, str(c.get("rows_after_dedup")))
    expect("1 duplicate", c.get("duplicates_removed") == 1, str(c.get("duplicates_removed")))
    expect("28 complete", c.get("complete_outcome_rows") == 28, str(c.get("complete_outcome_rows")))
    expect("5 steps", c.get("steps") == 5, str(c.get("steps")))
    expect("all steps completed", c.get("steps_completed") == 5, str(c.get("steps_completed")))
    expect("all claims supported", c.get("claims_supported") == c.get("claims_total"),
           f"{c.get('claims_supported')}/{c.get('claims_total')}")
    expect("figure svg", (out / "figure.svg").exists())
    expect("figure png", (out / "figure.png").exists())
    expect("report", (out / "report.md").exists())
    expect("pipeline", (out / "pipeline.json").exists())
    expect("ledger", (out / "claim_ledger.json").exists())
    expect("manifest seed", (json.loads((out / "run_manifest.json").read_text(encoding="utf-8")).get("seed")) == 20261212)
    expect("contract mapped", all(k in res for k in case["output_contract"]), str(res.get("contract_compliance")))

    # v1.1 checks: contract self-check, lineage hashes, locator checks, evidence, missing/anomalies
    checklist = res.get("contract_checklist") or {}
    expect("contract checklist ok", checklist.get("summary", {}).get("failed") == 0
           and checklist.get("summary", {}).get("total") == len(case["output_contract"]), str(checklist.get("summary")))
    expect("contract checklist file", (out / "contract_checklist.json").exists())
    audit = json.loads((out / "audit_report.json").read_text(encoding="utf-8")) if (out / "audit_report.json").exists() else {}
    expect("audit report ok", audit.get("summary", {}).get("ok") is True, str(audit.get("summary", {}).get("errors")))
    expect("result audit ok", res.get("audit", {}).get("ok") is True, str(res.get("audit", {}).get("errors")))
    expect("evidence entries", len(res.get("evidence") or []) >= c.get("claims_supported", 0),
           f"{len(res.get('evidence') or [])} vs {c.get('claims_supported')}")
    expect("missing is list", isinstance(res.get("missing"), list))
    expect("anomalies is list", isinstance(res.get("anomalies"), list))
    expect("uncertainty is list", isinstance(res.get("uncertainty"), list) and len(res.get("uncertainty")) > 0)
    expect("missing rows listed", any(m.get("kind") == "missing_values" for m in res.get("missing") or []),
           str(res.get("missing")))

    pipe = json.loads((out / "pipeline.json").read_text(encoding="utf-8"))
    nodes = pipe.get("nodes") or []
    expect("every node stamps output hashes",
           all(n.get("output_files") and all(o.get("sha256") for o in n["output_files"]) for n in nodes),
           "missing stamped hashes")
    expect("every node stamps input hashes",
           all(n.get("input_files") and all(o.get("sha256") for o in n["input_files"]) for n in nodes),
           "missing stamped input hashes")
    ledger = json.loads((out / "claim_ledger.json").read_text(encoding="utf-8"))
    claims = ledger.get("claims") or []
    expect("claims carry checks", all(cl.get("checks") for cl in claims))
    expect("claim checks resolved",
           all(r.get("ok") for cl in claims for r in (cl.get("check_results") or [])))
    expect("locator checks counted", c.get("locator_checks", 0) >= c.get("claims_total", 0),
           f"{c.get('locator_checks')} vs {c.get('claims_total')}")
    expect("no outliers flagged in main fixture", c.get("outliers_flagged") == 0, str(c.get("outliers_flagged")))
    expect("unit undeclared recorded",
           any(u.get("column") == "response" and u.get("status") == "undeclared"
               for u in res.get("ingest", {}).get("unit_table", [])))
    with open(out / "intermediate" / "01_cleaned.csv", "r", encoding="utf-8", newline="") as fh:
        cleaned_rows = list(csv.DictReader(fh))
    expect("cleaned rows 30", len(cleaned_rows) == 30, str(len(cleaned_rows)))
    src_ids = [r.get("__source_row") for r in cleaned_rows]
    expect("cleaned source rows present and unique",
           all(str(x or "").strip() for x in src_ids) and len(set(src_ids)) == len(src_ids),
           str(src_ids[:10]))

    report = (out / "report.md").read_text(encoding="utf-8")
    expect("report cites claims", "[C0" in report)
    expect("report states p", "Exact p-value" in report)
    expect("report no unverified values", "withheld" not in report or "Unsupported" in report)
    expect("report states no declared unit", "no declared unit" in report)

    # determinism of cleaned data and claims
    out2 = tmp / "main2"
    work2 = tmp / "work2"
    work2.mkdir()
    p2 = run_case(inp, out2, work2)
    expect("second run exit 0", p2.returncode == 0, p2.stdout + p2.stderr)
    if (out2 / "intermediate" / "01_cleaned.csv").exists():
        expect("deterministic cleaned data",
               (out / "intermediate" / "01_cleaned.csv").read_bytes() == (out2 / "intermediate" / "01_cleaned.csv").read_bytes())
    ledger2 = json.loads((out2 / "claim_ledger.json").read_text(encoding="utf-8"))
    vals = [(x["text"], x["value"], [k.get("token") for k in x.get("checks") or []]) for x in claims]
    vals2 = [(x["text"], x["value"], [k.get("token") for k in x.get("checks") or []]) for x in ledger2["claims"]]
    expect("deterministic claims", vals == vals2)

    v = run([sys.executable, str(HERE / "validate.py"), "--input", str(inp / "case.json"),
             "--result", str(out / "result.json"), "--out", str(out)])
    expect("validator", v.returncode == 0, v.stdout + v.stderr)
    a = run([sys.executable, str(HERE / "audit.py"), "--result", str(out / "result.json"),
             "--out", str(out), "--input-dir", str(inp)])
    expect("audit cli", a.returncode == 0, a.stdout + a.stderr)

    # ------------------------------------------------------------------ no-group stop rule
    inp3, out3, work3, case3 = prepare("nogroup", "mini_nogroup.csv", "mini_nogroup_case.json")
    p3 = run_case(inp3, out3, work3)
    expect("nogroup exit 0", p3.returncode == 0, p3.stdout + p3.stderr)
    res3 = json.loads((out3 / "result.json").read_text(encoding="utf-8"))
    pipe3 = json.loads((out3 / "pipeline.json").read_text(encoding="utf-8"))
    analyse = next(n for n in pipe3["nodes"] if n["id"] == "analyse")
    expect("analyse skipped", analyse["status"] == "skipped", analyse["status"])
    expect("partial status", res3.get("status") == "partial", str(res3.get("status")))
    report3 = (out3 / "report.md").read_text(encoding="utf-8")
    expect("report explains no group", "No group column" in report3 or "no group column" in report3, report3[:300])
    expect("no p-value claim", "Exact p-value" not in report3)
    expect("nogroup missing column listed",
           any(m.get("kind") == "missing_column" for m in res3.get("missing") or []), str(res3.get("missing")))
    expect("nogroup anomaly step listed",
           any(a.get("kind") == "step_skipped" for a in res3.get("anomalies") or []), str(res3.get("anomalies")))
    expect("nogroup audit ok", res3.get("audit", {}).get("ok") is True, str(res3.get("audit", {}).get("errors")))
    v3 = run([sys.executable, str(HERE / "validate.py"), "--input", str(inp3 / "case.json"),
              "--result", str(out3 / "result.json"), "--out", str(out3)])
    expect("nogroup validator", v3.returncode == 0, v3.stdout + v3.stderr)

    # ------------------------------------------------------------------ unit + outlier + non-parametric case
    inp5, out5, work5, case5 = prepare("unit_outlier", "mini_outlier.csv", "mini_outlier_case.json")
    p5 = run_case(inp5, out5, work5)
    expect("outlier case exit 0", p5.returncode == 0, p5.stdout + p5.stderr)
    res5 = json.loads((out5 / "result.json").read_text(encoding="utf-8"))
    c5 = res5.get("counts", {})
    units = {u["column"]: u["unit"] for u in res5.get("ingest", {}).get("unit_table", [])}
    expect("header unit parsed", units.get("response_mg_L") == "mg/l", str(units))
    expect("time unit parsed", units.get("time_h") == "h", str(units))
    expect("outlier case status ok", res5.get("status") == "ok", str(res5.get("status")))
    expect("outlier rows", c5.get("input_rows") == 16 and c5.get("complete_outcome_rows") == 15, str(c5))
    expect("missing rows", c5.get("missing_outcome_rows") == 1, str(c5))
    outliers = res5.get("clean_summary", {}).get("outliers", {})
    expect("one outlier flagged", outliers.get("n_flagged") == 1, str(outliers.get("n_flagged")))
    flagged = (outliers.get("flagged") or [{}])[0]
    expect("outlier is row 17 value 99", flagged.get("source_row") == 17 and flagged.get("value") == 99.0, str(flagged))
    expect("outlier listed in anomalies",
           any(x.get("kind") == "outlier" and x.get("source_row") == 17 for x in res5.get("anomalies") or []),
           str(res5.get("anomalies")))
    expect("outlier case contract checklist ok",
           res5.get("contract_checklist", {}).get("summary", {}).get("failed") == 0
           and res5.get("contract_checklist", {}).get("summary", {}).get("total") == len(case5["output_contract"]),
           str(res5.get("contract_checklist", {}).get("summary")))
    expect("cleaned_data contract string mapped",
           isinstance(res5.get("cleaned_data"), str) and res5.get("cleaned_data") == "intermediate/01_cleaned.csv",
           str(res5.get("cleaned_data")))
    expect("report mapped to summary string",
           isinstance(res5.get("report"), str) and "report claims verified" in res5.get("report", ""),
           str(res5.get("report"))[:80])
    report5 = (out5 / "report.md").read_text(encoding="utf-8")
    expect("report shows unit", "mg/l" in report5 and "response_mg_L" in report5)
    expect("report uses Mann-Whitney after failed normality", "Mann-Whitney U" in report5)
    expect("report flags row 17", "Flagged row 17" in report5)
    expect("outlier case audit ok", res5.get("audit", {}).get("ok") is True, str(res5.get("audit", {}).get("errors")))
    v5 = run([sys.executable, str(HERE / "validate.py"), "--input", str(inp5 / "case.json"),
              "--result", str(out5 / "result.json"), "--out", str(out5)])
    expect("outlier case validator", v5.returncode == 0, v5.stdout + v5.stderr)

    # negative test: tampering with a claim value must make audit.py exit 1
    tamper = tmp / "tamper"
    shutil.copytree(out5, tamper)
    tampered = json.loads((tamper / "result.json").read_text(encoding="utf-8"))
    tampered["claim_ledger"]["claims"][0]["value"] = int(tampered["claim_ledger"]["claims"][0]["value"]) + 1
    (tamper / "result.json").write_text(json.dumps(tampered, ensure_ascii=False, indent=2), encoding="utf-8")
    a_t = run([sys.executable, str(HERE / "audit.py"), "--result", str(tamper / "result.json"),
               "--out", str(tamper), "--input-dir", str(inp5)])
    expect("audit catches tampered claim value", a_t.returncode == 1, a_t.stdout + a_t.stderr)

    # ------------------------------------------------------------------ auto selection (no analysis_plan)
    inp6, out6, work6, case6 = prepare("auto", "mini_auto.csv", "mini_auto_case.json")
    p6 = run_case(inp6, out6, work6)
    expect("auto case exit 0", p6.returncode == 0, p6.stdout + p6.stderr)
    res6 = json.loads((out6 / "result.json").read_text(encoding="utf-8"))
    sel6 = res6.get("clean_summary", {}).get("selection", {})
    expect("auto outcome by name heuristic", res6["analysis"].get("outcome") == "response_score",
           str(res6["analysis"].get("outcome")))
    expect("auto numeric-coded group detected", res6["analysis"].get("group") == "class",
           str(res6["analysis"].get("group")))
    expect("auto selection provenance",
           sel6.get("outcome_source") == "heuristic_name"
           and sel6.get("group_source") == "heuristic_integer_code", str(sel6))
    expect("auto test performed",
           res6["analysis"].get("performed") is True
           and res6["analysis"]["test"].get("method") == "Welch ANOVA",
           str(res6["analysis"].get("test", {}).get("method")))
    expect("auto status ok", res6.get("status") == "ok", str(res6.get("status")))
    expect("auto audit ok", res6.get("audit", {}).get("ok") is True, str(res6.get("audit", {}).get("errors")))
    v6 = run([sys.executable, str(HERE / "validate.py"), "--input", str(inp6 / "case.json"),
              "--result", str(out6 / "result.json"), "--out", str(out6)])
    expect("auto validator", v6.returncode == 0, v6.stdout + v6.stderr)

    # ------------------------------------------------------------------ association screen (no group, numeric predictors)
    inp7, out7, work7, case7 = prepare("assoc", "mini_assoc.csv", "mini_assoc_case.json")
    p7 = run_case(inp7, out7, work7)
    expect("assoc case exit 0", p7.returncode == 0, p7.stdout + p7.stderr)
    res7 = json.loads((out7 / "result.json").read_text(encoding="utf-8"))
    pipe7 = json.loads((out7 / "pipeline.json").read_text(encoding="utf-8"))
    an7 = next(n for n in pipe7["nodes"] if n["id"] == "analyse")
    expect("assoc analyse completed", an7["status"] == "completed", an7["status"])
    assoc7 = res7["analysis"].get("associations") or []
    expect("assoc strongest marker_a", bool(assoc7) and assoc7[0].get("column") == "marker_a", str(assoc7[:1]))
    expect("assoc rho near 1", bool(assoc7) and abs(assoc7[0].get("spearman_rho", 0)) > 0.99, str(assoc7[:1]))
    expect("assoc screened count", res7["analysis"].get("associations_screened") == 2,
           str(res7["analysis"].get("associations_screened")))
    expect("assoc scatter figure", res7.get("figure", {}).get("chart") == "scatter",
           str(res7.get("figure", {}).get("chart")))
    report7 = (out7 / "report.md").read_text(encoding="utf-8")
    expect("assoc report mentions Spearman", "Spearman" in report7)
    expect("assoc status ok", res7.get("status") == "ok", str(res7.get("status")))
    expect("assoc audit ok", res7.get("audit", {}).get("ok") is True, str(res7.get("audit", {}).get("errors")))
    v7 = run([sys.executable, str(HERE / "validate.py"), "--input", str(inp7 / "case.json"),
              "--result", str(out7 / "result.json"), "--out", str(out7)])
    expect("assoc validator", v7.returncode == 0, v7.stdout + v7.stderr)

    # ------------------------------------------------------------------ task-text driven plan (CLI override path)
    inp8, out8, work8, case8 = prepare("taskplan", "mini_auto.csv", "mini_auto_case.json")
    (inp8 / "task.md").write_text("Compare malic_acid across class.", encoding="utf-8")
    p8 = run_case(inp8, out8, work8)
    expect("task-plan exit 0", p8.returncode == 0, p8.stdout + p8.stderr)
    res8 = json.loads((out8 / "result.json").read_text(encoding="utf-8"))
    expect("task-plan outcome from task text", res8["analysis"].get("outcome") == "malic_acid",
           str(res8["analysis"].get("outcome")))
    expect("task-plan outcome source", res8.get("clean_summary", {}).get("selection", {}).get("outcome_source") == "task_text",
           str(res8.get("clean_summary", {}).get("selection")))
    expect("task-plan audit ok", res8.get("audit", {}).get("ok") is True, str(res8.get("audit", {}).get("errors")))

    # CLI override must win over the task text
    out9 = tmp / "override"
    work9 = tmp / "work9"
    work9.mkdir()
    p9 = run([sys.executable, str(HERE / "run.py"), "--input", str(inp8 / "case.json"),
              "--task", str(inp8 / "task.md"), "--out", str(out9), "--work", str(work9),
              "--outcome", "alcohol", "--group", "class"])
    expect("override exit 0", p9.returncode == 0, p9.stdout + p9.stderr)
    res9 = json.loads((out9 / "result.json").read_text(encoding="utf-8"))
    expect("override outcome wins", res9["analysis"].get("outcome") == "alcohol", str(res9["analysis"].get("outcome")))
    expect("override source recorded", res9.get("clean_summary", {}).get("selection", {}).get("outcome_source") == "explicit_plan")
    expect("override audit ok", res9.get("audit", {}).get("ok") is True, str(res9.get("audit", {}).get("errors")))

    # ------------------------------------------------------------------ empty input (no readable table)
    inp0, out0, work0, _case0 = prepare("empty", "mini_step.csv", "mini_case.json")
    (inp0 / "mini_step.csv").unlink()
    (inp0 / "case.json").write_text(json.dumps({
        "case_id": "SYNTH-EMPTY", "challenge_id": "agent-6aefb2fd",
        "output_contract": {"pipeline": "object", "claim_ledger": "object", "counts": "object"}}), encoding="utf-8")
    p0 = run_case(inp0, out0, work0)
    expect("empty case exit 0", p0.returncode == 0, p0.stdout + p0.stderr)
    res0 = json.loads((out0 / "result.json").read_text(encoding="utf-8"))
    expect("empty status", res0.get("status") == "empty", str(res0.get("status")))
    expect("empty audit ok", res0.get("audit", {}).get("ok") is True, str(res0.get("audit", {}).get("errors")))
    v0 = run([sys.executable, str(HERE / "validate.py"), "--input", str(inp0 / "case.json"),
              "--result", str(out0 / "result.json"), "--out", str(out0)])
    expect("empty validator", v0.returncode == 0, v0.stdout + v0.stderr)

    # pure-function tests
    t_audit = run([sys.executable, str(HERE / "test_audit.py")])
    expect("test_audit", t_audit.returncode == 0, t_audit.stdout + t_audit.stderr)

    shutil.rmtree(tmp, ignore_errors=True)
    if failures:
        print("SELF-TEST FAIL: " + ", ".join(failures))
        return 1
    print("SELF-TEST PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
