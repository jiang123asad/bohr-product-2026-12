#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the bilingual terminology database.

The validator re-reads the input, the result and every companion artifact.  It
checks the output contract, stable ids, attestation, evidence links, verified
quotes, abbreviation links, coverage counts and the on-disk table mirrors.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402
import provenance  # noqa: E402
import run as engine  # noqa: E402

REQUIRED_TOP = (
    "case_id", "challenge_id", "status", "summary", "artifacts", "evidence",
    "uncertainty", "missing", "sources", "change_records", "validation",
    "output_contract", "terms", "pending", "changes", "stats",
)
TERM_REQUIRED = (
    "term_id", "source_term", "target_term", "domain", "definition",
    "usage_boundary", "aliases", "evidence_ids", "collection_status",
    "review_status", "status", "source_locator", "confidence", "evidence_level",
)
ALLOWED_STATUS = {"ok", "conflict", "pending", "incomplete_variant"}
ALLOWED_LEVEL = {"A", "B", "C", "D"}


def _contains(haystack: str, needle: str) -> bool:
    hay = core.norm_ws(core.strip_markdown(haystack or "")).casefold()
    ndl = core.norm_ws(needle or "").casefold()
    return bool(ndl) and ndl in hay


def _contract_fields(contract) -> list[str]:
    if isinstance(contract, dict):
        names = []
        for key in ("required_fields", "fields", "required", "properties", "keys"):
            val = contract.get(key)
            if isinstance(val, list):
                names.extend(str(v) for v in val if isinstance(v, (str, int)))
            elif isinstance(val, dict):
                names.extend(str(k) for k in val)
        names.extend(str(k) for k in contract.keys()
                     if k not in ("required_fields", "fields", "required",
                                  "properties", "keys", "language", "notes"))
        return list(dict.fromkeys(names))
    if isinstance(contract, list):
        return [str(v) for v in contract if isinstance(v, (str, int))]
    return []


def _required_contract_fields(contract) -> list[str]:
    if isinstance(contract, dict):
        for key in ("required_fields", "required"):
            val = contract.get(key)
            if isinstance(val, list):
                return [str(v) for v in val if isinstance(v, (str, int))]
    return []


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default=None)
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--report", default=None)
    args = ap.parse_args(argv)
    case_path = core._resolve_input_path(args.input)
    case = core.jload(case_path, {}) or {}
    result = core.jload(args.result, None)
    errors, warnings, checks = [], [], {}
    if result is None:
        errors.append(f"result.json missing or invalid: {args.result}")
        return report(args.report, errors, warnings, checks, None)

    e, w = core.check_common(result, case)
    errors.extend(e)
    warnings.extend(w)
    for key in REQUIRED_TOP:
        if key not in result:
            errors.append(f"missing top-level field: {key}")
    if result.get("challenge_id") != engine.CHALLENGE_ID:
        errors.append(f"challenge_id is not {engine.CHALLENGE_ID}")

    # ---- output_contract -------------------------------------------------
    contract = case.get("output_contract") if isinstance(case, dict) else None
    compliance = result.get("contract_compliance") or {}
    if contract is not None:
        if not compliance:
            errors.append("contract_compliance is missing while output_contract is present")
        elif compliance.get("preserved") is not True:
            errors.append("contract_compliance.preserved is not true")
        for name in _contract_fields(contract):
            if name not in result or result.get(name) is None:
                if name in _required_contract_fields(contract):
                    errors.append(f"required output_contract field is missing or null: {name}")
                else:
                    warnings.append(f"output_contract field is null: {name}")
        for name in compliance.get("unmapped", []) or []:
            warnings.append(f"output_contract field is unmapped: {name}")
    checks["contract"] = {
        "present": contract is not None,
        "fields": len(_contract_fields(contract)),
        "unmapped": len(compliance.get("unmapped", []) or []),
    }

    # ---- terms -----------------------------------------------------------
    docs = core.discover_documents(case_path, case)
    corpus = engine.corpus_text(case, docs)
    terms = result.get("terms", [])
    pending = result.get("pending", [])
    if not isinstance(terms, list):
        errors.append("terms is not a list")
        terms = []
    if not isinstance(pending, list):
        errors.append("pending is not a list")
        pending = []
    checks["terms"] = len(terms)
    checks["pending"] = len(pending)

    ids = [t.get("term_id") for t in terms]
    if len(ids) != len(set(ids)):
        errors.append("term ids are not unique")
    for t in terms:
        tid = t.get("term_id")
        if not tid or not str(tid).startswith("T"):
            errors.append(f"invalid stable term id: {tid!r}")
        for key in TERM_REQUIRED:
            if key not in t:
                errors.append(f"{tid}: missing term field {key}")
        if t.get("status") not in ALLOWED_STATUS:
            errors.append(f"{tid}: invalid status {t.get('status')!r}")
        if t.get("evidence_level") not in ALLOWED_LEVEL:
            errors.append(f"{tid}: invalid evidence_level {t.get('evidence_level')!r}")
        if not t.get("source_term"):
            errors.append(f"{tid}: term without a source_term")
        if not t.get("source_locator"):
            errors.append(f"{tid}: missing source_locator")
        if t.get("status") in ("ok", "conflict") and not t.get("target_term"):
            errors.append(f"{tid}: status {t.get('status')} without a target")
        if t.get("status") == "pending" and t.get("target_term"):
            errors.append(f"{tid}: pending row carries a target")
        if t.get("status") == "conflict" and not t.get("conflict_group"):
            errors.append(f"{tid}: conflict row without a group")
        if t.get("definition") and t.get("definition_status") == "missing":
            errors.append(f"{tid}: definition present but definition_status=missing")
        if not t.get("definition") and t.get("definition_status") != "missing":
            errors.append(f"{tid}: definition missing but not marked missing")
        if t.get("usage_boundary") and t.get("boundary_status") == "missing":
            errors.append(f"{tid}: usage_boundary present but boundary_status=missing")
        if not t.get("usage_boundary") and t.get("boundary_status") != "missing":
            errors.append(f"{tid}: usage_boundary missing but not marked missing")
        if t.get("collection_status") not in (None, "", "collected"):
            warnings.append(f"{tid}: collection_status is {t.get('collection_status')!r}")
        if t.get("abbreviation"):
            abbr = str(t.get("abbreviation"))
            if not _contains(corpus, abbr):
                errors.append(f"{tid}: abbreviation {abbr!r} is not attested in the input")

    keys = [(engine.norm(t.get("source_term", "")), engine.norm(t.get("domain", "")),
             engine.norm(t.get("target_term", ""))) for t in terms]
    if len(keys) != len(set(keys)):
        errors.append("duplicate (source, domain, target) rows were not merged")

    for t in terms:
        target = t.get("target_term", "")
        if target and engine.norm(target) not in engine.norm(corpus):
            errors.append(f"{t.get('term_id')}: target {target!r} is not attested in the input")
        source = t.get("source_term", "")
        if source and engine.norm(source) not in engine.norm(corpus):
            errors.append(f"{t.get('term_id')}: source {source!r} is not attested in the input")

    # ---- evidence --------------------------------------------------------
    ev_payload = core.jload(Path(args.result).parent / "evidence.json", {}) or {}
    evidence_rows = result.get("evidence", [])
    file_evidence = ev_payload.get("evidence", [])
    if not isinstance(evidence_rows, list):
        errors.append("evidence is not a list")
        evidence_rows = []
    if len(file_evidence) != len(evidence_rows):
        errors.append("evidence.json row count does not match result.evidence")
    ev_ids = [e.get("evidence_id") for e in evidence_rows]
    if len(ev_ids) != len(set(ev_ids)):
        errors.append("evidence ids are not unique")
    ev_by_id = {str(e.get("evidence_id")): e for e in evidence_rows}
    valid_terms = set(ids)
    for e in evidence_rows:
        eid = e.get("evidence_id")
        if e.get("term_id") and e.get("term_id") not in valid_terms:
            errors.append(f"{eid}: evidence points to unknown term {e.get('term_id')}")
        if e.get("quote_verified"):
            if not e.get("quote"):
                errors.append(f"{eid}: quote_verified=true without a quote")
            elif not _contains(corpus, e.get("quote")):
                errors.append(f"{eid}: verified quote not found in the supplied input: {e.get('quote')[:80]!r}")
        if e.get("status") == "unresolved" or e.get("verification") in ("unresolved_reference", "missing_quote"):
            warnings.append(f"{eid}: evidence gap ({e.get('verification') or e.get('status')})")
    for t in terms:
        tids = [x.strip() for x in str(t.get("evidence_ids", "")).split(";") if x.strip()]
        if not tids:
            errors.append(f"{t.get('term_id')}: term has no evidence id")
        for eid in tids:
            if eid not in ev_by_id:
                errors.append(f"{t.get('term_id')}: evidence id {eid!r} not found in evidence.json")
        if t.get("evidence_level") == "D":
            warnings.append(f"{t.get('term_id')}: evidence_level D (no verified quote)")

    # ---- conflicts and pending ------------------------------------------
    groups = defaultdict(set)
    for t in terms:
        if t.get("target_term"):
            groups[(engine.norm(t.get("source_term", "")), engine.norm(t.get("domain", "")))].add(
                engine.norm(t["target_term"]))
    conflict_keys = {k for k, values in groups.items() if len(values) > 1}
    if conflict_keys:
        for key in conflict_keys:
            conflict_terms = [t for t in terms
                              if engine.norm(t.get("source_term", "")) == key[0]
                              and engine.norm(t.get("domain", "")) == key[1]]
            if not all(t.get("status") == "conflict" for t in conflict_terms):
                errors.append(f"conflict not flagged consistently for {key[0]!r}")
        pending_conflicts = {engine.norm(p.get("source_term", ""))
                             for p in pending if p.get("reason") == "conflict"}
        if {k[0] for k in conflict_keys} - pending_conflicts:
            errors.append("a conflict group has no pending entry")
    pending_no_target = {engine.norm(p.get("source_term", "")) for p in pending
                         if p.get("reason") == "no_attested_target"}
    sources_without_target = {engine.norm(t.get("source_term", "")) for t in terms
                              if not t.get("target_term")}
    if sources_without_target - pending_no_target:
        errors.append("a source term without a target is not listed in pending.json")

    # ---- changes ---------------------------------------------------------
    ch_payload = core.jload(Path(args.result).parent / "changes.json", {}) or {}
    changes = result.get("changes", [])
    file_changes = ch_payload.get("changes", [])
    if not isinstance(changes, list):
        errors.append("changes is not a list")
        changes = []
    if len(file_changes) != len(changes):
        errors.append("changes.json row count does not match result.changes")
    for c in changes:
        action = c.get("action")
        if action == "merge_duplicate" and int(c.get("rows_merged", 0)) < 2:
            errors.append(f"merge_duplicate with rows_merged<2: {c.get('source_term')!r}")
        if action == "flag_conflict" and len(c.get("candidates", []) or []) < 2:
            errors.append(f"flag_conflict with fewer than two candidates: {c.get('source_term')!r}")
        if action == "link_abbreviation" and not (c.get("abbreviation") and c.get("locator")):
            errors.append(f"link_abbreviation without abbreviation/locator: {c.get('term_id')!r}")

    # ---- source manifest -------------------------------------------------
    src_payload = core.jload(Path(args.result).parent / "sources.json", {}) or {}
    literature = src_payload.get("sources", [])
    input_files = src_payload.get("input_files", result.get("sources", []))
    source_ids = [s.get("source_id") for s in literature if isinstance(s, dict)]
    if len(source_ids) != len(set(source_ids)):
        errors.append("sources.json contains duplicate source_id values")
    for s in literature:
        if not s.get("source_id"):
            errors.append("source record without source_id")
        if not s.get("title"):
            warnings.append(f"source {s.get('source_id')!r} has no title")
        if s.get("status") in ("unread", "missing", "access_failed"):
            warnings.append(f"source {s.get('source_id')!r} status is {s.get('status')}")
    for f in input_files:
        path = Path(f.get("path", ""))
        if f.get("sha256") and path.exists():
            if core.sha256_file(path) != f["sha256"]:
                errors.append(f"input file hash mismatch: {path}")

    # ---- stats and tables ------------------------------------------------
    stats = result.get("stats", {})
    if stats.get("terms") != len(terms):
        errors.append("stats.terms does not match terms")
    if stats.get("input_rows") is not None and stats.get("input_rows") < len(terms):
        errors.append("stats.input_rows is smaller than the term count")
    if stats.get("pending") != len(pending):
        errors.append("stats.pending does not match pending")
    if stats.get("definition_missing") != sum(
            1 for t in terms if t.get("definition_status") == "missing"):
        errors.append("stats.definition_missing does not match term rows")
    if stats.get("boundary_missing") is not None and stats.get("boundary_missing") != sum(
            1 for t in terms if t.get("boundary_status") == "missing"):
        errors.append("stats.boundary_missing does not match term rows")
    if stats.get("evidence") is not None and stats.get("evidence") != len(evidence_rows):
        errors.append("stats.evidence does not match evidence rows")
    if stats.get("evidence_verified") is not None and stats.get("evidence_verified") != sum(
            1 for e in evidence_rows if e.get("quote_verified")):
        errors.append("stats.evidence_verified does not match evidence rows")
    if stats.get("abbreviation_terms") is not None and stats.get("abbreviation_terms") != sum(
            1 for t in terms if t.get("abbreviation")):
        errors.append("stats.abbreviation_terms does not match term rows")
    if stats.get("alias_terms") is not None and stats.get("alias_terms") != sum(
            1 for t in terms if t.get("aliases")):
        errors.append("stats.alias_terms does not match term rows")
    if stats.get("source_records") is not None and stats.get("source_records") != len(literature):
        errors.append("stats.source_records does not match sources.json")
    if result.get("status") == "ok" and (pending or conflict_keys):
        errors.append("status=ok with pending or conflicting terms")

    out = Path(args.result).parent
    for name in ("terms.csv", "terms.json", "pending.json", "sources.json",
                 "evidence.json", "changes.json", "run-log.json", "summary.md"):
        if not (out / name).exists():
            errors.append(f"{name} is missing")
    csv_path, json_path = out / "terms.csv", out / "terms.json"
    if csv_path.exists() and json_path.exists():
        with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            csv_rows = list(reader)
            headers = reader.fieldnames or []
        if len(csv_rows) != len(terms):
            errors.append("terms.csv row count does not match result terms")
        for field in ("term_id", "source_term", "target_term", "definition",
                      "usage_boundary", "aliases", "evidence_ids", "status"):
            if field not in headers:
                errors.append(f"terms.csv is missing column: {field}")
        json_rows = (core.jload(json_path, {}) or {}).get("terms", [])
        if len(json_rows) != len(terms):
            errors.append("terms.json row count does not match result terms")
    tr_payload = core.jload(out / "terms.json", {}) or {}
    if tr_payload.get("schema") not in (None, "bilingual-terms/v1", "bilingual-terms/v2"):
        warnings.append(f"unexpected terms.json schema: {tr_payload.get('schema')!r}")
    pend_payload = core.jload(out / "pending.json", {}) or {}
    if len(pend_payload.get("pending", [])) != len(pending):
        errors.append("pending.json row count does not match result.pending")
    log_payload = core.jload(out / "run-log.json", {}) or {}
    if not log_payload.get("phases"):
        warnings.append("run-log.json has no phases")

    # ---- coverage summary ------------------------------------------------
    coverage = result.get("coverage", {})
    if coverage:
        if coverage.get("term_rows") not in (None, len(terms)):
            errors.append("coverage.term_rows does not match terms")
        if coverage.get("with_target") is not None and coverage.get("with_target") != sum(
                1 for t in terms if t.get("target_term")):
            errors.append("coverage.with_target does not match terms")
        if coverage.get("with_verified_quote") is not None and coverage.get("with_verified_quote") != sum(
                1 for t in terms if t.get("quote_status") == "verified_source"):
            errors.append("coverage.with_verified_quote does not match terms")
    checks.update({
        "evidence": len(evidence_rows),
        "evidence_verified": sum(1 for e in evidence_rows if e.get("quote_verified")),
        "changes": len(changes),
        "literature_sources": len(literature),
        "input_files": len(input_files),
        "evidence_levels": dict(Counter(t.get("evidence_level") for t in terms)),
        "review_status": dict(Counter(t.get("review_status") for t in terms)),
    })
    return report(args.report, errors, warnings, checks, result)


def report(path, errors, warnings, checks, result) -> int:
    payload = {"ok": not errors, "errors": errors, "warnings": warnings, "checks": checks}
    if path:
        core.jdump(path, payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
