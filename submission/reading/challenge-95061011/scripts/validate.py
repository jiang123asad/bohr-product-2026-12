#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the multi-paper comparison result.

Checks document/paragraph coverage, matrix completeness, exact cell locators,
quote verbatim-ness, comparability pair coverage, inference tagging, single-
paper honesty, contract echo and artifact hashes. Exit 1 on structural errors.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reading_common as rc  # noqa: E402

CHALLENGE_ID = "challenge-95061011"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--report", default="")
    args = ap.parse_args(argv)
    errors, warnings = [], []
    rp = Path(args.result)
    if not rp.exists():
        print('{"ok": false, "errors": ["result.json missing"]}')
        return 1
    result = rc.load_json(rp, {})
    inp = Path(args.input)
    case = rc.load_json(inp, {}) or {} if inp.is_file() and inp.suffix.lower() == ".json" else rc.find_case(args.input)[0]
    ce, cw = rc.check_core(result, case, rp.parent, CHALLENGE_ID)
    errors.extend(ce); warnings.extend(cw)

    docs = result.get("documents") or []
    if not docs:
        if result.get("status") not in ("empty", "error"):
            errors.append("no documents but status is not empty/error")
    ids = []
    para_index = {}
    for d in docs:
        did = d.get("source_document_id")
        if not did:
            errors.append("document without source_document_id")
            continue
        if did in ids:
            errors.append(f"duplicate source_document_id: {did}")
        ids.append(did)
        paragraphs = d.get("paragraphs") or []
        if not paragraphs:
            errors.append(f"{did}: no paragraphs")
        local = {}
        for p in paragraphs:
            pid = p.get("paragraph_id")
            if not pid:
                errors.append(f"{did}: paragraph without paragraph_id")
                continue
            if pid in local:
                errors.append(f"{did}: duplicate paragraph_id {pid}")
            local[pid] = p
            if not p.get("text"):
                errors.append(f"{did}/{pid}: empty paragraph text")
        para_index[did] = local

    fields = result.get("fields") or []
    matrix = result.get("matrix")
    if not isinstance(matrix, dict):
        errors.append("matrix is not an object")
        matrix = {}
    for f in fields:
        if f not in matrix:
            errors.append(f"matrix missing field {f}")
            continue
        for did in ids:
            cell = matrix[f].get(did)
            if not isinstance(cell, dict):
                errors.append(f"matrix[{f}][{did}] missing")
                continue
            if cell.get("source_document_id") != did:
                errors.append(f"matrix[{f}][{did}]: source_document_id mismatch")
            quote = cell.get("quote")
            if quote:
                pid = cell.get("paragraph_id")
                para = para_index.get(did, {}).get(pid)
                if not para:
                    errors.append(f"matrix[{f}][{did}]: unknown paragraph_id {pid}")
                elif rc.norm_ws(quote) not in rc.norm_ws(para.get("text")):
                    errors.append(f"matrix[{f}][{did}]: quote not verbatim in paragraph {pid}")
            elif cell.get("value") is not None and cell.get("status") == "reported":
                errors.append(f"matrix[{f}][{did}]: value without quote")

    comp = result.get("comparability") or {}
    pairs = comp.get("pairs") or []
    expected_pairs = len(ids) * (len(ids) - 1) // 2
    if len(pairs) != expected_pairs:
        errors.append(f"comparability pairs {len(pairs)} != {expected_pairs}")
    for p in pairs:
        if p.get("a") not in ids or p.get("b") not in ids:
            errors.append("comparability pair references unknown document")
        if p.get("comparable"):
            for dim in ("task", "metric", "units", "material"):
                if p.get("dimensions", {}).get(dim) not in ("same", "compatible", None):
                    errors.append(f"pair {p.get('a')}/{p.get('b')} comparable but {dim} is {p['dimensions'].get(dim)}")
        if not p.get("comparison_dimensions") and not p.get("dimensions"):
            errors.append("comparability pair without dimensions")
    if comp.get("pooling") not in ("not_attempted", "descriptive_range_only"):
        warnings.append(f"unusual pooling status: {comp.get('pooling')}")
    if comp.get("pooling") == "descriptive_range_only" and not comp.get("pooling_basis"):
        errors.append("pooling attempted without a documented basis")

    for a in result.get("agreements") or []:
        if a.get("state") not in ("agreement", "conflict", "partial", "unclear", "single_document"):
            errors.append(f"unknown agreement state: {a.get('state')}")
        if not a.get("documents"):
            errors.append("agreement without documents")
        if a.get("state") == "conflict" and len({d.get("direction") for d in a["documents"]}) < 2:
            warnings.append("conflict without two distinct directions")
    for inf in result.get("synthesis_inferences") or []:
        if inf.get("inference") is not True:
            errors.append("synthesis inference not tagged inference=true")
        if not inf.get("based_on"):
            errors.append("synthesis inference without based_on")
        for b in inf["based_on"]:
            if b.get("document") not in ids:
                errors.append("synthesis inference references unknown document")
    for f in result.get("source_findings") or []:
        if not f.get("quote"):
            errors.append("source finding without quote")
        if f.get("source_document_id") not in ids:
            errors.append("source finding references unknown document")

    cov = result.get("coverage") or {}
    if cov.get("documents_supplied") != len(docs):
        errors.append("coverage.documents_supplied mismatch")
    if cov.get("fields") != len(fields):
        errors.append("coverage.fields mismatch")
    if cov.get("total_cells") != len(docs) * len(fields):
        errors.append("coverage.total_cells mismatch")
    if result.get("document_count") != len(docs):
        errors.append("document_count mismatch")

    if len(docs) == 1 and result.get("status") == "ok":
        errors.append("single-document result must not be status ok")
    if len(docs) > 1 and result.get("status") == "ok":
        if not pairs:
            errors.append("multi-document ok result without comparability pairs")

    counts = result.get("counts") or {}
    for key, value in (("documents", len(docs)), ("fields", len(fields)), ("cells", len(docs) * len(fields)),
                       ("conflicts", len(result.get("conflicts") or [])),
                       ("inferences", len(result.get("synthesis_inferences") or []))):
        if counts.get(key) != value:
            errors.append(f"counts.{key} mismatch")

    report = {"ok": not errors, "errors": errors, "warnings": warnings,
              "checked": {"documents": len(docs), "fields": len(fields),
                          "cells": len(docs) * len(fields), "pairs": len(pairs),
                          "conflicts": len(result.get("conflicts") or []),
                          "status": result.get("status"),
                          "contract_preserved": (result.get("output_contract") == case.get("output_contract")) if isinstance(case, dict) else None}}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.report:
        rc.dump_json(report, args.report)
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
