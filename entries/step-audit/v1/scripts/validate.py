#!/usr/bin/env python3
"""Independent validator for the multistep analysis package.

Re-reads the input case, result.json and every artifact. In addition to the
structural checks that were already in v1.0, it now:

* recomputes the output_contract checklist and flags missing / wrong-type fields;
* verifies every claim check (artifact + locator + value + formatted text token)
  including all numbers written in the claim text;
* verifies pipeline DAG acyclicity and the SHA-256 of every node input/output;
* reconciles ingest, dedup, complete cases, cleaned CSV rows and counters;
* delegates to audit.py for the full independent audit pass.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import audit as A  # noqa: E402

CHALLENGE_ID = "agent-6aefb2fd"


def resolve(obj, locator):
    val = obj
    for part in str(locator).split("."):
        if part == "":
            continue
        if isinstance(val, list):
            val = val[int(part)]
        else:
            val = val[part]
    return val


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--report", default=None)
    args = ap.parse_args(argv)
    errors, warnings, checks = [], [], []
    out = Path(args.out)
    result_path = Path(args.result)
    input_dir = Path(args.input).resolve().parent if Path(args.input).exists() else None

    def check(name, ok, detail="", warning_only=False):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})
        if not ok:
            (warnings if warning_only else errors).append(f"{name}: {detail}")

    case, err = C.load_case(args.input)
    check("case-readable", not err, err)
    check("result-exists", result_path.exists(), str(result_path))
    if not result_path.exists():
        C.write_json(args.report or out / "validation.json",
                     {"ok": False, "errors": errors, "warnings": warnings, "checks": checks})
        print(json.dumps({"ok": False, "errors": errors}, indent=2))
        return 1
    res = C.read_json(result_path)

    check("case-id", str(res.get("case_id")) == str(case.get("case_id") or case.get("id") or "unknown"),
          f"{res.get('case_id')} vs {case.get('case_id')}")
    check("challenge-id", res.get("challenge_id") == CHALLENGE_ID, str(res.get("challenge_id")))
    check("status", res.get("status") in {"ok", "partial", "empty", "error"}, str(res.get("status")))
    if "output_contract" in case:
        check("contract-preserved", res.get("output_contract") == case.get("output_contract"), "contract changed")
    else:
        check("contract-preserved", res.get("output_contract") is None, "contract should be null when absent")

    # contract field self-check (recomputed independently from result.json)
    checklist = C.check_contract(res.get("output_contract"), res)
    check("contract-fields", not checklist["summary"]["failed"],
          "failed contract fields: " + ", ".join(checklist["summary"]["failed_fields"]))
    check("contract-checklist-stored", res.get("contract_checklist") == checklist,
          "stored contract_checklist differs from recomputation")
    for e in checklist["entries"]:
        check(f"contract:{e['field']}", e["ok"],
              f"expected {e['expected_type']}, got {e['actual_type']} ({e['note']})")

    for art in res.get("artifacts") or []:
        p = out / art["path"]
        check(f"artifact:{art['path']}", p.exists(), str(p))
        if p.exists() and art.get("sha256"):
            check(f"artifact-hash:{art['path']}", C.sha256_file(p) == art["sha256"], "hash mismatch")

    pipe = res.get("pipeline") or {}
    nodes = pipe.get("nodes") or []
    check("pipeline-nodes", len(nodes) >= 4 or res.get("status") == "empty", str(len(nodes)))
    ids = {n.get("id") for n in nodes}
    allowed = {"completed", "skipped", "blocked", "failed", "partial"}
    for n in nodes:
        check(f"node-status:{n.get('id')}", n.get("status") in allowed, str(n.get("status")))
        for rel, ref in zip(n.get("outputs") or [], n.get("output_files") or []):
            p = out / rel
            check(f"node-output:{n.get('id')}:{rel}", p.exists(), str(p))
            if p.exists():
                check(f"node-output-hash:{n.get('id')}:{rel}", ref.get("sha256") == C.sha256_file(p),
                      "stamped sha256 mismatch")
    for e in pipe.get("edges") or []:
        check(f"edge:{e.get('from')}->{e.get('to')}", e.get("from") in ids and e.get("to") in ids,
              "edge references unknown node")
    acyclic, leftovers = A.dag_is_acyclic(nodes, pipe.get("edges") or [])
    check("dag-acyclic", acyclic, f"cycle involving {leftovers}")
    check("seed", isinstance(pipe.get("seed"), int), str(pipe.get("seed")))

    ledger = res.get("claim_ledger") or {}
    claims = ledger.get("claims") or []
    counts = res.get("counts") or {}
    check("claims-present", bool(claims) or res.get("status") in {"empty", "error"}, "no claims")
    check("claim-count", len(claims) == counts.get("claims_total"), f"{len(claims)} vs {counts.get('claims_total')}")
    supported = [c for c in claims if c.get("status") == "supported"]
    check("supported-count", len(supported) == counts.get("claims_supported"),
          f"{len(supported)} vs {counts.get('claims_supported')}")
    for c in claims:
        check(f"claim-checks:{c.get('claim_id')}", bool(c.get("checks")),
              "claim has no locator checks")
        iss = A.verify_claim(c, out)
        check(f"claim-verified:{c.get('claim_id')}", not iss,
              "; ".join(i.get("detail", "") for i in iss)[:300])
        check(f"claim-text:{c.get('claim_id')}", bool(c.get("text")) and c["claim_id"] in c.get("report_line", ""),
              "report line missing claim id")

    report_path = out / "report.md"
    check("report", report_path.exists(), str(report_path))
    if report_path.exists():
        report = report_path.read_text(encoding="utf-8")
        for c in supported:
            check(f"report-has:{c['claim_id']}", c.get("report_line") in report,
                  "claim line absent from report")
        for line in report.splitlines():
            if re.search(r"\d", line) and not line.startswith("#") and not line.startswith("Case `"):
                if "[C" not in line and "withheld" not in line and not line.startswith("- (limit)"):
                    check("numbers-cited", False, f"uncited numeric line: {line[:100]}")
        check("unsupported-not-silent", not ledger.get("unsupported") or "withheld" in report,
              "unsupported claims not disclosed")

    manifest_path = out / "run_manifest.json"
    check("manifest", manifest_path.exists(), str(manifest_path))
    if manifest_path.exists():
        manifest = C.read_json(manifest_path)
        check("manifest-seed", manifest.get("seed") == pipe.get("seed"), str(manifest.get("seed")))
        check("manifest-inputs-hashed", all(i.get("sha256") for i in manifest.get("inputs") or []),
              "missing input hashes")
        check("manifest-node-status",
              manifest.get("node_status") == {n.get("id"): n.get("status") for n in nodes},
              "node_status missing or stale")

    if counts:
        check("row-reconciliation",
              int(counts.get("input_rows", -1)) == int(counts.get("rows_after_dedup", -2)) + int(counts.get("duplicates_removed", -3)),
              f"{counts.get('input_rows')} != {counts.get('rows_after_dedup')} + {counts.get('duplicates_removed')}")

    visual = next((n for n in nodes if n.get("id") == "visualise"), None)
    if visual and visual.get("status") == "completed":
        check("figure-svg", (out / "figure.svg").exists(), "figure.svg missing")
        check("figure-png", (out / "figure.png").exists(), "figure.png missing")
        if (out / "figure.svg").exists():
            svg = (out / "figure.svg").read_text(encoding="utf-8", errors="replace")
            check("figure-editable", "<text" in svg, "SVG has no text elements")

    # full independent audit pass
    audit_report = A.audit_outputs(result_path, out, input_dir)
    for e in audit_report["errors"]:
        check(f"audit:{e.split(':', 1)[0]}", False, e.split(":", 1)[1].strip() if ":" in e else e)
    for w in audit_report["warnings"]:
        check(f"audit-warning:{w.split(':', 1)[0]}", False, w, warning_only=True)
    stored_audit = res.get("audit") or {}
    check("audit-summary-consistent", stored_audit.get("ok") == audit_report["summary"]["ok"],
          f"result.audit.ok={stored_audit.get('ok')} vs fresh audit={audit_report['summary']['ok']}")
    check("audit-report-file", (out / "audit_report.json").exists(), "audit_report.json missing")

    ok = not errors
    C.write_json(args.report or out / "validation.json",
                 {"ok": ok, "challenge_id": CHALLENGE_ID, "checks": checks,
                  "errors": errors, "warnings": warnings, "audit_summary": audit_report["summary"],
                  "validated_at": C.utc_now()})
    print(json.dumps({"ok": ok, "errors": errors[:20], "warnings": warnings[:20],
                      "audit_ok": audit_report["summary"]["ok"]}, indent=2, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
