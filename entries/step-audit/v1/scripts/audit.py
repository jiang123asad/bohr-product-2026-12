#!/usr/bin/env python3
"""Independent audit for the reproducible multistep analysis outputs.

The pure functions below do no file IO except through the explicit paths passed
in. `audit_outputs()` re-reads result.json and every artifact on disk and checks:

* output_contract fields: presence and declared type (contract_checklist);
* claim ledger: every locator check resolves to the stated value, the value
  formats to the token written in the claim text, and every number in the claim
  text is backed by a check;
* pipeline lineage: node ids/edges/acyclicity and SHA-256 of every node input
  and output;
* counts reconciliation: ingest rows, dedup, complete cases, cleaned CSV rows,
  outlier flags, step and claim counters;
* units: claim units agree with the header unit declared in 00_ingest.json;
* evidence / missing / anomalies / uncertainty coverage.

The CLI wrapper writes audit_report.json and exits 1 when any error is found.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

CHALLENGE_ID = "agent-6aefb2fd"
ALLOWED_NODE_STATUS = {"completed", "skipped", "blocked", "failed", "partial"}
REQUIRED_RESULT_KEYS = ["case_id", "challenge_id", "status", "output_contract", "summary",
                        "artifacts", "evidence", "uncertainty", "missing", "anomalies",
                        "sources", "change_records", "validation"]
NUM_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_])[-+]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?(?![A-Za-z0-9_])")
UNIT_EXEMPT = {None, "rows", "observations", "count"}


def resolve_artifact(out_dir: Path, artifact: str, locator: str):
    """Resolve a dot locator in a JSON artifact or a small locator grammar in CSV."""
    p = Path(out_dir) / str(artifact)
    if not p.exists():
        raise FileNotFoundError(f"artifact missing: {artifact}")
    if p.suffix == ".json":
        val = C.read_json(p)
        for part in str(locator).split("."):
            if part == "":
                continue
            val = val[int(part)] if isinstance(val, list) else val[part]
        return val
    if p.suffix == ".csv":
        with open(p, "r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            rows = list(reader)
        key = str(locator)
        if key == "rows":
            return len(rows)
        if key == "n_columns":
            return len(reader.fieldnames or [])
        if key.startswith("row:"):
            _, idx, col = key.split(":", 2)
            return rows[int(idx)].get(col)
        raise KeyError(f"unsupported csv locator: {locator}")
    raise KeyError(f"unsupported artifact type: {artifact}")


def _values_match(claim_value, resolved) -> bool:
    if claim_value is None:
        return resolved is not None
    if isinstance(claim_value, bool) or isinstance(resolved, bool):
        return str(claim_value) == str(resolved)
    if isinstance(claim_value, (int, float)) and isinstance(resolved, (int, float)):
        return abs(float(resolved) - float(claim_value)) <= max(1e-9, abs(float(claim_value)) * 1e-9)
    return str(resolved) == str(claim_value)


def verify_claim(claim: dict, out_dir: Path) -> list[dict]:
    """Return the list of issues for one ledger claim (empty list = fully verified)."""
    issues: list[dict] = []
    cid = claim.get("claim_id", "?")
    checks = claim.get("checks") or []
    if not checks:
        issues.append({"code": "claim_has_no_checks", "claim_id": cid,
                       "detail": "every claim must carry at least one locator check"})
        return issues
    tokens: set[str] = set()
    all_ok = True
    # legacy primary fields (value/source/locator) must agree with their check
    src0, loc0, cval0 = claim.get("source"), claim.get("locator"), claim.get("value")
    primary = next((chk for chk in checks
                    if (chk.get("artifact") or src0) == src0 and chk.get("locator") == loc0), None)
    if primary is None:
        issues.append({"code": "primary_check_missing", "claim_id": cid,
                       "detail": f"no check matches claim source={src0!r} locator={loc0!r}"})
        all_ok = False
    elif not (cval0 is None and primary.get("value") is None) and not _values_match(primary.get("value"), cval0):
        issues.append({"code": "primary_value_mismatch", "claim_id": cid,
                       "detail": f"claim value={cval0!r} vs primary check value={primary.get('value')!r}"})
        all_ok = False
    for i, chk in enumerate(checks):
        art = chk.get("artifact") or claim.get("source")
        loc = chk.get("locator")
        try:
            val = resolve_artifact(out_dir, art, loc)
        except Exception as exc:
            issues.append({"code": "check_unresolved", "claim_id": cid, "index": i,
                           "detail": f"{art}#{loc}: {exc}"})
            all_ok = False
            continue
        v = chk.get("value")
        if not _values_match(v, val):
            issues.append({"code": "check_value_mismatch", "claim_id": cid, "index": i,
                           "detail": f"{art}#{loc}: artifact={val!r} check={v!r}"})
            all_ok = False
        if isinstance(v, float) and not isinstance(v, bool):
            expected_token = C.fmt_num(v, chk.get("sig", 4))
            if chk.get("token") is not None and chk.get("token") != expected_token:
                issues.append({"code": "token_mismatch", "claim_id": cid, "index": i,
                               "detail": f"stored token {chk.get('token')!r} != formatted value {expected_token!r}"})
                all_ok = False
        if chk.get("token") is not None:
            tokens.add(str(chk["token"]))
    # every number written in the claim text must be one of the formatted check tokens;
    # identifiers in backticks (column names, group labels, file names) are not result values
    scrub = re.sub(r"`[^`]*`", "", str(claim.get("text", "")))
    for tok in NUM_TOKEN_RE.findall(scrub):
        if tok not in tokens:
            issues.append({"code": "uncited_number", "claim_id": cid,
                           "detail": f"number {tok!r} in claim text is not backed by any check token"})
            all_ok = False
    status = claim.get("status")
    if status == "supported" and not all_ok:
        issues.append({"code": "claim_marked_supported_but_failed", "claim_id": cid,
                       "detail": "ledger marks the claim supported but a locator check failed"})
    if status == "unsupported" and all_ok:
        issues.append({"code": "claim_marked_unsupported_but_ok", "claim_id": cid,
                       "detail": "ledger marks the claim unsupported but every check resolved"})
    if status not in {"supported", "unsupported"}:
        issues.append({"code": "claim_status_invalid", "claim_id": cid, "detail": f"status={status!r}"})
    return issues


def dag_is_acyclic(nodes: list[dict], edges: list[dict]) -> tuple[bool, list[str]]:
    ids = [n.get("id") for n in nodes]
    adj = {i: [] for i in ids}
    indeg = {i: 0 for i in ids}
    for e in edges:
        a, b = e.get("from"), e.get("to")
        if a in adj and b in adj:
            adj[a].append(b)
            indeg[b] += 1
    queue = [i for i in ids if indeg[i] == 0]
    seen = 0
    while queue:
        cur = queue.pop(0)
        seen += 1
        for nxt in adj[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                queue.append(nxt)
    return seen == len(ids), sorted(i for i in ids if indeg[i] > 0)


def audit_outputs(result_path, out_dir=None, input_dir=None) -> dict:
    result_path = Path(result_path)
    out_dir = Path(out_dir) if out_dir else result_path.parent
    input_dir = Path(input_dir) if input_dir else None
    errors: list[dict] = []
    warnings: list[dict] = []
    checks_total = 0

    def add(code: str, ok: bool, detail: str = "", severity: str = "error") -> bool:
        nonlocal checks_total
        checks_total += 1
        if not ok:
            rec = {"code": code, "detail": detail, "severity": severity}
            (errors if severity == "error" else warnings).append(rec)
        return bool(ok)

    if not result_path.exists():
        return {"challenge_id": CHALLENGE_ID, "summary": {
            "ok": False, "checks_total": 1, "checks_failed": 1,
            "errors": [f"result.json not found: {result_path}"], "warnings": []},
            "contract_checklist": None, "claims": None, "pipeline": None,
            "reconciliation": None, "units": None, "evidence": None}
    try:
        result = C.read_json(result_path)
    except Exception as exc:
        return {"challenge_id": CHALLENGE_ID, "summary": {
            "ok": False, "checks_total": 1, "checks_failed": 1,
            "errors": [f"result.json unreadable: {exc}"], "warnings": []},
            "contract_checklist": None, "claims": None, "pipeline": None,
            "reconciliation": None, "units": None, "evidence": None}

    status = result.get("status")
    # ---- result shape ----
    for key in REQUIRED_RESULT_KEYS:
        add(f"result_key:{key}", key in result, f"missing top-level key {key}")
    add("case_id", bool(result.get("case_id")), "case_id is empty")
    add("challenge_id", result.get("challenge_id") == CHALLENGE_ID, str(result.get("challenge_id")))

    # ---- output_contract self-check ----
    contract = result.get("output_contract")
    checklist = C.check_contract(contract, result)
    for e in checklist["entries"]:
        add(f"contract_field:{e['field']}", e["ok"],
            f"expected {e['expected_type']}, got {e['actual_type']} ({e['note']})")
    stored = result.get("contract_checklist")
    add("contract_checklist_stored", stored == checklist,
        "result.json contract_checklist does not match a fresh check of result.json")
    disk = out_dir / "contract_checklist.json"
    if disk.exists():
        add("contract_checklist_file", C.read_json(disk) == checklist,
            "contract_checklist.json differs from the checklist recomputed from result.json")
    add("contract_preserved", "output_contract" in result, "output_contract key missing from result")

    # ---- artifacts and sources ----
    for art in result.get("artifacts") or []:
        p = out_dir / art.get("path", "")
        ok = p.exists()
        add(f"artifact_exists:{art.get('path')}", ok, str(p))
        if ok and art.get("sha256"):
            add(f"artifact_sha:{art.get('path')}", C.sha256_file(p) == art["sha256"], "sha256 mismatch")
        if ok and art.get("bytes") is not None:
            add(f"artifact_bytes:{art.get('path')}", p.stat().st_size == art["bytes"], "byte size mismatch")
    if input_dir is not None:
        for src in result.get("sources") or []:
            p = Path(src.get("path", ""))
            if not p.is_absolute():
                p = input_dir / p
            ok = p.exists()
            add(f"source_exists:{src.get('path')}", ok, str(p), severity="warning")
            if ok and src.get("sha256"):
                add(f"source_sha:{src.get('path')}", C.sha256_file(p) == src["sha256"], "sha256 mismatch")

    pipe = result.get("pipeline") or {}
    nodes = pipe.get("nodes") or []
    edges = pipe.get("edges") or []
    ledger = result.get("claim_ledger") or {}
    claims = ledger.get("claims") or []
    counts = result.get("counts") or {}

    # ---- claim ledger verification ----
    claim_issues: list[dict] = []
    supported_claims = []
    for c in claims:
        iss = verify_claim(c, out_dir)
        claim_issues.extend(iss)
        if c.get("status") == "supported":
            supported_claims.append(c)
    for iss in claim_issues:
        add(f"claim:{iss.get('code')}:{iss.get('claim_id')}", False, iss.get("detail", ""))
    if claims:
        total_checks = sum(len(c.get("checks") or []) for c in claims)
        resolved_checks = sum(1 for c in claims for chk in (c.get("check_results") or []) if chk.get("ok"))
        supported_n = len(supported_claims)
        add("ledger_supported_count", ledger.get("supported") == supported_n,
            f"ledger.supported={ledger.get('supported')} vs {supported_n}")
        add("ledger_total_count", ledger.get("total") == len(claims),
            f"ledger.total={ledger.get('total')} vs {len(claims)}")
        add("ledger_unsupported_list", len(ledger.get("unsupported") or []) == len(claims) - supported_n,
            "unsupported list length does not match claim statuses")
        add("claim_results_complete", bool(claims) and all(c.get("check_results") for c in claims),
            "a claim has no stored check_results")
        claim_block = {"total": len(claims), "supported": supported_n,
                       "unsupported": len(claims) - supported_n,
                       "checks_total": total_checks, "checks_resolved": resolved_checks,
                       "issues": claim_issues}
    else:
        claim_block = {"total": 0, "supported": 0, "unsupported": 0, "checks_total": 0,
                       "checks_resolved": 0, "issues": claim_issues}
        if status not in {"empty", "error"}:
            add("claims_present", False, "no claims in claim_ledger")

    # ---- report.md ----
    report_path = out_dir / "report.md"
    add("report_exists", report_path.exists(), str(report_path))
    if report_path.exists():
        report = report_path.read_text(encoding="utf-8")
        for c in supported_claims:
            add(f"report_has:{c['claim_id']}", c.get("report_line", "") in report,
                "supported claim line absent from report.md")
        for m in re.finditer(r"\[(C\d+)\]", report):
            cid = m.group(1)
            rec = next((c for c in claims if c.get("claim_id") == cid), None)
            add(f"report_claim_known:{cid}", rec is not None and rec.get("status") == "supported",
                "report cites a claim that is missing or unsupported")
        for line in report.splitlines():
            if re.search(r"\d", line) and not line.startswith("#") and not line.startswith("Case `"):
                if "[C" not in line and "withheld" not in line and not line.startswith("- (limit)"):
                    add("report_numbers_cited", False, f"uncited numeric line: {line[:120]}")
        add("unsupported_not_silent",
            not ledger.get("unsupported") or "withheld" in report,
            "unsupported claims not disclosed in report.md")

    # ---- evidence / missing / anomalies / uncertainty ----
    evidence = result.get("evidence") or []
    ev_pairs = {(e.get("claim_id"), e.get("source"), e.get("locator")) for e in evidence}
    missing_ev = [c.get("claim_id") for c in supported_claims
                  if (c.get("claim_id"), c.get("source"), c.get("locator")) not in ev_pairs]
    add("evidence_for_supported_claims", not missing_ev,
        f"supported claims without evidence entry: {missing_ev[:10]}")
    for key in ("uncertainty", "missing", "anomalies"):
        add(f"list:{key}", isinstance(result.get(key), list), f"result.{key} must be a list")
    evidence_block = {"entries": len(evidence), "supported_claims": len(supported_claims),
                      "covered": len(supported_claims) - len(missing_ev)}

    if status not in {"empty", "error"}:
        clean_summary_path = out_dir / "intermediate" / "02_clean_summary.json"
        ingest_path = out_dir / "intermediate" / "00_ingest.json"
        clean_summary = C.read_json(clean_summary_path) if clean_summary_path.exists() else {}
        ingest = C.read_json(ingest_path) if ingest_path.exists() else {}
        if not add("ingest_exists", ingest_path.exists(), str(ingest_path)):
            ingest = {}
        if not add("clean_summary_exists", clean_summary_path.exists(), str(clean_summary_path)):
            clean_summary = {}
        missing_outcome = int(clean_summary.get("missing_outcome_rows") or 0)
        if missing_outcome > 0:
            add("missing_values_listed",
                any(m.get("kind") == "missing_values" for m in result.get("missing") or []),
                "missing outcome rows were not listed in result.missing")
        outliers = clean_summary.get("outliers") or {}
        if int(outliers.get("n_flagged") or 0) > 0:
            add("outliers_listed",
                any(a.get("kind") == "outlier" for a in result.get("anomalies") or []),
                "outlier flags were not listed in result.anomalies")
        non_completed = [n for n in nodes if n.get("status") != "completed"]
        if non_completed:
            add("blocked_steps_listed",
                any(str(a.get("kind", "")).startswith("step_") for a in result.get("anomalies") or [])
                and bool(result.get("uncertainty")),
                "skipped/blocked steps must be listed in anomalies and uncertainty")
        if ledger.get("unsupported"):
            add("withheld_claims_listed",
                any(a.get("kind") == "withheld_claim" for a in result.get("anomalies") or []),
                "withheld claims must be listed in result.anomalies")

    # ---- pipeline lineage ----
    pipeline_issues: list[dict] = []
    acyclic = False
    lineage_ok = False
    if status not in {"empty", "error"}:
        ids = [n.get("id") for n in nodes]
        add("pipeline_nodes", len(nodes) >= 4, f"{len(nodes)} nodes")
        add("pipeline_ids_unique", len(ids) == len(set(ids)), "duplicate node ids")
        for n in nodes:
            add(f"node_status:{n.get('id')}", n.get("status") in ALLOWED_NODE_STATUS, str(n.get("status")))
            outs = n.get("outputs") or []
            recs = n.get("output_files") or []
            if not add(f"node_output_files:{n.get('id')}", len(outs) == len(recs) and bool(recs),
                       "outputs and output_files differ in length"):
                pipeline_issues.append({"node": n.get("id"), "detail": "outputs/output_files length mismatch"})
            for rel, ref in zip(outs, recs):
                p = out_dir / rel
                ok = p.exists()
                add(f"node_output_exists:{n.get('id')}:{rel}", ok, str(p))
                sha_ok = False
                if ok:
                    sha_ok = ref.get("sha256") == C.sha256_file(p)
                    add(f"node_output_sha:{n.get('id')}:{rel}", sha_ok,
                        f"stamped sha256 differs from file for {rel}")
                if not ok or not sha_ok:
                    pipeline_issues.append({"node": n.get("id"), "detail": f"output not verifiable: {rel}"})
            ins = n.get("inputs") or []
            in_recs = n.get("input_files") or []
            if not add(f"node_input_files:{n.get('id')}", len(ins) == len(in_recs) and bool(in_recs),
                       "inputs and input_files differ in length"):
                pipeline_issues.append({"node": n.get("id"), "detail": "inputs/input_files length mismatch"})
            for rel, ref in zip(ins, in_recs):
                cands = [out_dir / rel] + ([input_dir / rel] if input_dir is not None else [])
                p = next((c for c in cands if c.exists()), None)
                ok = p is not None
                add(f"node_input_exists:{n.get('id')}:{rel}", ok, str(rel))
                if ok:
                    sha_ok = ref.get("sha256") == C.sha256_file(p)
                    add(f"node_input_sha:{n.get('id')}:{rel}", sha_ok,
                        f"stamped sha256 differs from file for {rel}")
                    if not sha_ok:
                        pipeline_issues.append({"node": n.get("id"), "detail": f"input sha mismatch: {rel}"})
                else:
                    pipeline_issues.append({"node": n.get("id"), "detail": f"input missing: {rel}"})
        for e in edges:
            add(f"edge:{e.get('from')}->{e.get('to')}",
                e.get("from") in ids and e.get("to") in ids, "edge references unknown node")
        acyclic, leftovers = dag_is_acyclic(nodes, edges)
        add("dag_acyclic", acyclic, f"cycle involving {leftovers}")
        add("pipeline_seed", isinstance(pipe.get("seed"), int), str(pipe.get("seed")))
        lineage_ok = acyclic and not pipeline_issues
    pipeline_block = {"nodes": len(nodes), "edges": len(edges), "acyclic": bool(acyclic),
                      "lineage_ok": bool(lineage_ok), "issues": pipeline_issues}

    # ---- counts and intermediate reconciliation ----
    recon_issues: list[dict] = []
    recon: dict = {}
    if status not in {"empty", "error"} and ingest and clean_summary:
        def rec_check(name: str, ok: bool, detail: str = "") -> bool:
            recon[name] = {"ok": bool(ok), "detail": detail}
            if not ok:
                recon_issues.append({"item": name, "detail": detail})
            add(f"reconcile:{name}", ok, detail)
            return ok

        rec_check("counts_present", bool(counts), "counts missing")
        input_rows = int(counts.get("input_rows", -1))
        after = int(counts.get("rows_after_dedup", -1))
        dup = int(counts.get("duplicates_removed", -1))
        complete = int(counts.get("complete_outcome_rows", -1))
        missing_out = int(counts.get("missing_outcome_rows", -1))
        rec_check("ingest_rows", int(ingest.get("rows", -2)) == input_rows,
                  f"ingest.rows={ingest.get('rows')} counts.input_rows={input_rows}")
        rec_check("row_conservation", input_rows == after + dup,
                  f"{input_rows} != {after} + {dup}")
        rec_check("clean_summary_rows", int(clean_summary.get("input_rows", -2)) == input_rows,
                  f"clean_summary.input_rows={clean_summary.get('input_rows')} vs {input_rows}")
        rec_check("outcome_conservation", after == complete + missing_out,
                  f"{after} != {complete} + {missing_out}")
        outliers = clean_summary.get("outliers") or {}
        rec_check("outlier_screened", int(outliers.get("n_screened", -1)) == complete,
                  f"outliers.n_screened={outliers.get('n_screened')} vs complete={complete}")
        rec_check("outlier_count", int(outliers.get("n_flagged", -1)) == len(outliers.get("flagged") or []) ==
                  int(counts.get("outliers_flagged", -2)),
                  f"n_flagged={outliers.get('n_flagged')} listed={len(outliers.get('flagged') or [])} "
                  f"counts={counts.get('outliers_flagged')}")
        csv_path = out_dir / "intermediate" / "01_cleaned.csv"
        if add("cleaned_csv_exists", csv_path.exists(), str(csv_path)):
            with open(csv_path, "r", encoding="utf-8", newline="") as fh:
                reader = csv.DictReader(fh)
                rows = list(reader)
                fieldnames = reader.fieldnames or []
            rec_check("cleaned_csv_rows", len(rows) == after,
                      f"csv rows={len(rows)} counts.rows_after_dedup={after}")
            rec_check("cleaned_csv_columns", fieldnames == ["__source_row"] + list(ingest.get("columns") or []),
                      f"columns={fieldnames}")
            src_ids = [r.get("__source_row") for r in rows]
            rec_check("cleaned_source_rows", all(str(x or "").strip() for x in src_ids) and
                      len(set(src_ids)) == len(src_ids),
                      "every cleaned row needs a unique, non-empty __source_row")
        j3 = out_dir / "intermediate" / "03_analysis.json"
        j4 = out_dir / "intermediate" / "04_test.json"
        j5 = out_dir / "intermediate" / "05_figure_spec.json"
        analysis = C.read_json(j3) if j3.exists() else {}
        fig_spec = C.read_json(j5) if j5.exists() else {}
        rec_check("analysis_file", j3.exists() and j4.exists(), "03_analysis.json / 04_test.json missing")
        rec_check("analysis_columns", analysis.get("outcome") == clean_summary.get("outcome") and
                  analysis.get("group") == clean_summary.get("group"),
                  "analysis outcome/group differ from 02_clean_summary.json")
        rec_check("figure_spec_file", j5.exists(), "05_figure_spec.json missing")
        visual = next((n for n in nodes if n.get("id") == "visualise"), None)
        rendered = bool(visual and visual.get("status") == "completed")
        rec_check("figure_rendered_flag", bool(fig_spec.get("rendered")) == rendered,
                  f"figure_spec.rendered={fig_spec.get('rendered')} visualise={visual.get('status') if visual else None}")
        if rendered:
            rec_check("figure_files", (out_dir / "figure.svg").exists() and (out_dir / "figure.png").exists(),
                      "figure.svg / figure.png missing while visualise is completed")
            svg = out_dir / "figure.svg"
            if svg.exists():
                rec_check("figure_editable_text", "<text" in svg.read_text(encoding="utf-8", errors="replace"),
                          "SVG has no <text> elements")
            rec_check("figure_n_nonzero", int(fig_spec.get("n") or 0) > 0, f"figure n={fig_spec.get('n')}")
        rec_check("steps_count", int(counts.get("steps", -1)) == len(nodes),
                  f"counts.steps={counts.get('steps')} nodes={len(nodes)}")
        rec_check("steps_completed", int(counts.get("steps_completed", -1)) ==
                  sum(1 for n in nodes if n.get("status") == "completed"),
                  "counts.steps_completed mismatch")
        rec_check("steps_skipped", int(counts.get("steps_skipped", -1)) ==
                  sum(1 for n in nodes if n.get("status") == "skipped"), "counts.steps_skipped mismatch")
        rec_check("steps_blocked", int(counts.get("steps_blocked", -1)) ==
                  sum(1 for n in nodes if n.get("status") == "blocked"), "counts.steps_blocked mismatch")
        rec_check("claims_total", int(counts.get("claims_total", -1)) == len(claims),
                  f"counts.claims_total={counts.get('claims_total')} claims={len(claims)}")
        rec_check("claims_supported", int(counts.get("claims_supported", -1)) == len(supported_claims),
                  f"counts.claims_supported={counts.get('claims_supported')} supported={len(supported_claims)}")
        rec_check("locator_checks", int(counts.get("locator_checks", -1)) ==
                  sum(len(c.get("checks") or []) for c in claims), "counts.locator_checks mismatch")
        manifest_path = out_dir / "run_manifest.json"
        if rec_check("manifest_exists", manifest_path.exists(), str(manifest_path)):
            manifest = C.read_json(manifest_path)
            rec_check("manifest_seed", manifest.get("seed") == pipe.get("seed"),
                      f"manifest seed {manifest.get('seed')} vs pipeline {pipe.get('seed')}")
            rec_check("manifest_inputs_hashed",
                      all(i.get("sha256") for i in manifest.get("inputs") or []),
                      "manifest input hashes missing")
            rec_check("manifest_node_status",
                      manifest.get("node_status") == {n.get("id"): n.get("status") for n in nodes},
                      "manifest node_status differs from pipeline.json")
    reconciliation_block = {"ok": not recon_issues, "items": recon, "issues": recon_issues}

    # ---- units ----
    unit_issues: list[dict] = []
    unit_block: dict = {"outcome_unit": None, "status": None, "claims_with_units": 0}
    if status not in {"empty", "error"} and ingest and clean_summary:
        unit_table = ingest.get("unit_table") or []
        outcome = clean_summary.get("outcome")
        entry = next((u for u in unit_table if u.get("column") == outcome), None)
        declared = entry.get("unit") if entry else None
        unit_block.update({"outcome_unit": declared, "status": entry.get("status") if entry else None})
        add("unit_table_present", bool(unit_table), "00_ingest.json has no unit_table")
        for c in claims:
            cu = c.get("unit")
            if cu not in UNIT_EXEMPT:
                unit_block["claims_with_units"] += 1
                ok = declared is not None and cu == declared
                if not ok:
                    unit_issues.append({"claim_id": c.get("claim_id"), "unit": cu, "declared": declared,
                                        "where": "claim"})
                    add(f"unit_claim:{c.get('claim_id')}", False,
                        f"claim unit {cu!r} but header unit for outcome is {declared!r}")
            for i, chk in enumerate(c.get("checks") or []):
                xu = chk.get("unit")
                if xu not in UNIT_EXEMPT:
                    unit_block["checks_with_units"] = unit_block.get("checks_with_units", 0) + 1
                    ok = declared is not None and xu == declared
                    if not ok:
                        unit_issues.append({"claim_id": c.get("claim_id"), "index": i, "unit": xu,
                                            "declared": declared, "where": "check"})
                        add(f"unit_check:{c.get('claim_id')}:{i}", False,
                            f"check unit {xu!r} but header unit for outcome is {declared!r}")
    unit_block["issues"] = unit_issues

    # ---- summary ----
    error_msgs = [f"{e['code']}: {e['detail']}" for e in errors]
    warning_msgs = [f"{w['code']}: {w['detail']}" for w in warnings]
    summary = {"ok": not errors, "challenge_id": CHALLENGE_ID,
               "checks_total": checks_total, "checks_failed": len(errors),
               "warnings_total": len(warnings), "errors": error_msgs, "warnings": warning_msgs,
               "status": status}
    return {"challenge_id": CHALLENGE_ID, "contract_checklist": checklist,
            "claims": claim_block, "pipeline": pipeline_block, "reconciliation": reconciliation_block,
            "units": unit_block, "evidence": evidence_block, "summary": summary,
            "errors": error_msgs, "warnings": warning_msgs}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Independent audit of multistep analysis outputs")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--out", default=None)
    ap.add_argument("--input-dir", default=None)
    ap.add_argument("--report", default=None)
    args = ap.parse_args(argv)
    result_path = Path(args.result)
    out_dir = Path(args.out) if args.out else result_path.parent
    report = audit_outputs(result_path, out_dir, Path(args.input_dir) if args.input_dir else None)
    C.write_json(args.report or out_dir / "audit_report.json", report)
    print(json.dumps(report["summary"], indent=2, ensure_ascii=False))
    return 0 if report["summary"]["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
