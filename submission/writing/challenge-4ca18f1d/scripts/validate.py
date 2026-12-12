#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the bilingual terminology database."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402
import run as engine  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--report", default=None)
    args = ap.parse_args(argv)
    case_path = Path(args.input)
    if case_path.is_dir():
        case_path = case_path / "case.json"
    case = core.jload(case_path, {}) or {}
    result = core.jload(args.result, None)
    errors, warnings, checks = [], [], {}
    if result is None:
        errors.append(f"result.json missing or invalid: {args.result}")
        return report(args.report, errors, warnings, checks, None)

    e, w = core.check_common(result, case)
    errors.extend(e)
    warnings.extend(w)
    for key in ("terms", "pending", "stats", "sources", "evidence", "status", "summary"):
        if key not in result:
            errors.append(f"missing top-level field: {key}")
    terms = result.get("terms", [])
    pending = result.get("pending", [])
    checks["terms"] = len(terms)
    checks["pending"] = len(pending)

    ids = [t.get("term_id") for t in terms]
    if len(ids) != len(set(ids)):
        errors.append("term ids are not unique")
    for t in terms:
        if not t.get("source_term"):
            errors.append("term without a source_term")
        if not t.get("source_locator"):
            errors.append(f"{t.get('term_id')}: missing source_locator")
        if t.get("status") in ("ok", "conflict") and not t.get("target_term"):
            errors.append(f"{t.get('term_id')}: status {t.get('status')} without a target")
        if t.get("status") == "pending" and t.get("target_term"):
            errors.append(f"{t.get('term_id')}: pending row carries a target")
        if t.get("status") == "conflict" and not t.get("conflict_group"):
            errors.append(f"{t.get('term_id')}: conflict row without a group")

    keys = [(engine.norm(t.get("source_term", "")), engine.norm(t.get("domain", "")),
             engine.norm(t.get("target_term", ""))) for t in terms]
    if len(keys) != len(set(keys)):
        errors.append("duplicate (source, domain, target) rows were not merged")

    corpus = engine.corpus_text(case, core.discover_documents(case_path, case))
    for t in terms:
        target = t.get("target_term", "")
        if target and engine.norm(target) not in engine.norm(corpus):
            errors.append(f"{t.get('term_id')}: target {target!r} is not attested in the input")
        source = t.get("source_term", "")
        if source and engine.norm(source) not in engine.norm(corpus):
            errors.append(f"{t.get('term_id')}: source {source!r} is not attested in the input")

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
    if result.get("status") == "ok" and (pending or conflict_keys):
        errors.append("status=ok with pending or conflicting terms")

    out = Path(args.result).parent
    csv_path, json_path = out / "terms.csv", out / "terms.json"
    if not csv_path.exists() or not json_path.exists():
        errors.append("terms.csv or terms.json is missing")
    else:
        with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
            csv_rows = list(csv.DictReader(fh))
        if len(csv_rows) != len(terms):
            errors.append("terms.csv row count does not match result terms")
        json_rows = (core.jload(json_path, {}) or {}).get("terms", [])
        if len(json_rows) != len(terms):
            errors.append("terms.json row count does not match result terms")
    if pending and not (out / "pending.json").exists():
        errors.append("pending.json is missing")
    if not (out / "sources.json").exists():
        errors.append("sources.json is missing")
    if not (out / "evidence.json").exists():
        errors.append("evidence.json is missing")

    return report(args.report, errors, warnings, checks, result)


def report(path, errors, warnings, checks, result) -> int:
    payload = {"ok": not errors, "errors": errors, "warnings": warnings, "checks": checks}
    if path:
        core.jdump(path, payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
