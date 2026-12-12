#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the two-paper knowledge graph."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reading_common as rc  # noqa: E402

CHALLENGE_ID = "product-arena-10-760d1a0b"
ENTITY_TYPES = {"paper", "researcher", "material", "method", "task", "metric", "conclusion", "condition", "dataset"}
RELATIONS = {"authored", "studies", "uses_method", "measures", "has_condition", "reports", "reported_as",
             "compared_with", "supports", "contradicts", "part_of"}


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
    doc_ids = [d.get("source_id") for d in docs]
    if len(doc_ids) != len(set(doc_ids)):
        errors.append("duplicate source_id in documents")
    if len(docs) >= 2:
        dois = [d.get("doi") for d in docs if d.get("doi")]
        titles = [d.get("title") for d in docs if d.get("title")]
        if len(dois) != len(set(dois)):
            errors.append("two documents share a DOI; root metadata may have been copied")
        if len(titles) != len(set(titles)):
            errors.append("two documents share a title; root metadata may have been copied")
    para_index = {}
    for d in docs:
        if not d.get("source_id"):
            errors.append("document without source_id")
        for p in d.get("paragraphs") or []:
            pid = p.get("paragraph_id")
            if not pid:
                errors.append(f"{d.get('source_id')}: paragraph without id")
                continue
            if p.get("page") is not None:
                errors.append(f"{d.get('source_id')}/{pid}: page must be null (no PDF page numbers)")
            para_index[(d["source_id"], pid)] = p
            if not p.get("text"):
                errors.append(f"{d.get('source_id')}/{pid}: empty text")

    nodes = result.get("nodes") or {}
    if not isinstance(nodes, dict):
        errors.append("nodes is not an object")
        nodes = {}
    for nid, n in nodes.items():
        if n.get("node_id") != nid:
            errors.append(f"node key mismatch: {nid}")
        if n.get("type") not in ENTITY_TYPES:
            errors.append(f"{nid}: invalid type {n.get('type')}")
        if not n.get("label"):
            errors.append(f"{nid}: missing label")
        if not n.get("concept_id"):
            errors.append(f"{nid}: missing concept_id")
        if not n.get("source_id"):
            errors.append(f"{nid}: missing source_id")
        if not n.get("evidence"):
            errors.append(f"{nid}: no evidence")
        for e in n.get("evidence") or []:
            if e.get("page") is not None:
                errors.append(f"{nid}: evidence page must be null")
            if e.get("paragraph_id") == "manifest":
                continue
            para = para_index.get((e.get("source_id"), e.get("paragraph_id")))
            if not para:
                errors.append(f"{nid}: evidence paragraph not found")
            elif e.get("quote") and rc.norm_ws(e["quote"]) not in rc.norm_ws(para.get("text")):
                errors.append(f"{nid}: evidence quote not verbatim in paragraph")

    edges = result.get("edges") or []
    for e in edges:
        if e.get("source") not in nodes or e.get("target") not in nodes:
            errors.append(f"edge {e.get('edge_id')}: unknown endpoint")
        if e.get("relation") not in RELATIONS:
            errors.append(f"edge {e.get('edge_id')}: invalid relation {e.get('relation')}")
        if e.get("inferred") is not False:
            errors.append(f"edge {e.get('edge_id')}: direct edge marked inferred")
        if e.get("page") is not None:
            errors.append(f"edge {e.get('edge_id')}: page must be null")
        para = para_index.get((e.get("source_id"), e.get("paragraph_id")))
        if e.get("paragraph_id") == "manifest":
            continue
        if not para:
            errors.append(f"edge {e.get('edge_id')}: paragraph not found")
        elif e.get("quote") and rc.norm_ws(e["quote"]) not in rc.norm_ws(para.get("text")):
            errors.append(f"edge {e.get('edge_id')}: quote not verbatim in paragraph")
    for e in result.get("inferred_edges") or []:
        if e.get("inferred") is not True:
            errors.append(f"inferred edge {e.get('edge_id')} not tagged inferred")
        if e.get("source") not in nodes or e.get("target") not in nodes:
            errors.append(f"inferred edge {e.get('edge_id')}: unknown endpoint")

    for m in result.get("merge_log") or []:
        if m.get("decision") not in ("merged_concept", "merged_alias", "single_paper", "not_merged"):
            errors.append(f"merge log {m.get('concept_id')}: invalid decision")
        if not m.get("basis"):
            errors.append(f"merge log {m.get('concept_id')}: missing basis")
    for c in result.get("do_not_merge") or []:
        if not c.get("reason"):
            errors.append("do_not_merge entry without reason")

    queries = result.get("queries") or []
    if len(queries) < 3:
        errors.append(f"only {len(queries)} queries; at least 3 required")
    qids = set()
    for q in queries:
        if not q.get("query_id") or q["query_id"] in qids:
            errors.append("query without unique id")
        qids.add(q.get("query_id"))
        if q.get("executed") is not True:
            errors.append(f"query {q.get('query_id')} was not executed")
        if "results" not in q:
            errors.append(f"query {q.get('query_id')} has no results")

    counts = result.get("counts") or {}
    for k, v in (("documents", len(docs)), ("nodes", len(nodes)), ("edges", len(edges)),
                 ("inferred_edges", len(result.get("inferred_edges") or [])),
                 ("queries", len(queries)), ("do_not_merge", len(result.get("do_not_merge") or [])),
                 ("unresolved_coref", len(result.get("unresolved_coref") or []))):
        if counts.get(k) != v:
            errors.append(f"counts.{k}={counts.get(k)} != {v}")
    if result.get("node_count") != len(nodes):
        errors.append("node_count mismatch")
    if result.get("edge_count") != len(edges):
        errors.append("edge_count mismatch")
    if result.get("query_count") != len(queries):
        errors.append("query_count mismatch")

    if len(docs) < 2 and result.get("status") == "ok":
        errors.append("status ok with fewer than two independent papers")
    if result.get("status") == "ok" and len(queries) < 3:
        errors.append("status ok with fewer than three queries")
    if not docs and result.get("status") not in ("empty", "partial", "error"):
        errors.append("no documents but status is not empty/partial/error")

    report = {"ok": not errors, "errors": errors, "warnings": warnings,
              "checked": {"documents": len(docs), "nodes": len(nodes), "edges": len(edges),
                          "inferred_edges": len(result.get("inferred_edges") or []),
                          "queries": len(queries), "status": result.get("status"),
                          "contract_preserved": (result.get("output_contract") == case.get("output_contract")) if isinstance(case, dict) else None}}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.report:
        rc.dump_json(report, args.report)
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
