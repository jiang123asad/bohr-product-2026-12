#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build an evidence-bound knowledge graph from two independent papers.

Uses per-paper source_id and JATS paragraph_id, never invents PDF page numbers,
keeps generic method/material terms as concepts rather than merging physical
samples, records merge and do-not-merge decisions, and executes at least three
queries with evidence.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reading_common as rc  # noqa: E402

CHALLENGE_ID = "product-arena-10-760d1a0b"
VERSION = "1.0.0"

ENTITY_TYPES = {"paper", "researcher", "material", "method", "task", "metric", "conclusion", "condition", "dataset"}
RELATIONS = {"authored", "studies", "uses_method", "measures", "has_condition", "reports", "reported_as",
             "compared_with", "supports", "contradicts", "part_of"}
METHODS = ["adsorption", "photocatalysis", "photocatalytic degradation", "catalysis", "oxidation",
           "regression", "classification", "clustering", "simulation", "molecular dynamics", "dft",
           "euler method", "finite element", "spectroscopy", "xrd", "sem", "tem", "pcr", "assay",
           "chromatography", "mass spectrometry", "nmr", "ftir"]
TASKS = ["removal", "degradation", "adsorption", "photocatalysis", "prediction", "classification",
         "synthesis", "treatment", "detection", "segmentation", "regression"]
METRICS = ["removal efficiency", "degradation efficiency", "adsorption capacity", "surface area",
           "rate constant", "accuracy", "rmse", "mae", "r2", "auc", "f1", "yield", "conversion",
           "selectivity", "sensitivity", "pore volume", "band gap"]
MATERIAL_RE = re.compile(r"\b(activated carbon|activated charcoal|methylene blue|methyl orange|rhodamine b|rhb|"
                         r"tio2|zno|graphene oxide|graphene|carbon nanotube|chitosan|zeolite|silica|"
                         r"iron oxide|fe3o4|al2o3|cuo|mof|biochar|aerogel|hydrogel|polymer|membrane)\b", re.I)
COND_RE = re.compile(r"\b(pH\s*[-+]?\d+(?:\.\d+)?|\d+(?:\.\d+)?\s*(?:°C|C|mg/L|mg l-1|mM|µM|uM|nM|min|h|s|%))\b")
OUTCOME_RE = re.compile(r"\b(increas\w*|decreas\w*|higher|lower|improv\w*|reduc\w*|no significant|"
                        r"not significant|unchanged|no effect|promot\w*|inhibit\w*)\b", re.I)
ACRONYM_RE = re.compile(r"\b([A-Z][A-Za-z0-9-]*(?:\s+[A-Za-z0-9-]+){0,4})\s*\(([A-Z]{2,6})\)")


def norm_label(s):
    s = re.sub(r"\s+", " ", str(s or "")).strip(" .,;:()[]")
    return s


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", norm_label(s).lower()).strip("-")


def load_manifest(input_dir, case):
    for name in ("corpus-manifest.json", "manifest.json"):
        p = Path(input_dir) / name
        if p.exists():
            obj = rc.load_json(p, {})
            if isinstance(obj, dict):
                return obj, str(p)
    return {}, None


def manifest_docs(manifest, case):
    docs = manifest.get("documents") if isinstance(manifest, dict) else None
    if not isinstance(docs, list):
        docs = case.get("documents") or []
    out = []
    for i, d in enumerate(docs if isinstance(docs, list) else [], 1):
        if not isinstance(d, dict):
            continue
        out.append({
            "source_id": str(d.get("source_id") or d.get("id") or d.get("paper_id") or f"paper-{i}"),
            "doi": d.get("doi"), "title": d.get("title"), "authors": d.get("authors") or [],
            "year": d.get("year"), "license": d.get("license"), "version": d.get("version"),
            "path": d.get("path") or d.get("file") or d.get("material_path"),
            "sha256": d.get("sha256") or d.get("hash"),
            "order": i,
        })
    return out


def load_material(path):
    obj = rc.load_json(path, None)
    docs = []
    if isinstance(obj, list):
        # list of documents or paragraphs
        if any(isinstance(x, dict) and ("paragraphs" in x or "sections" in x) for x in obj):
            for x in obj:
                if isinstance(x, dict):
                    docs.append({"source_id": x.get("source_id") or x.get("id"),
                                 "title": x.get("title"), "doi": x.get("doi"),
                                 "paragraphs": x.get("paragraphs") or x.get("sections") or []})
        else:
            groups = {}
            for x in obj:
                if isinstance(x, dict):
                    sid = str(x.get("source_id") or x.get("paper_id") or x.get("document_id") or "paper-1")
                    groups.setdefault(sid, []).append(x)
            docs = [{"source_id": k, "paragraphs": v} for k, v in groups.items()]
    elif isinstance(obj, dict):
        if isinstance(obj.get("documents"), list):
            return load_material_dict_list(obj["documents"])
        if isinstance(obj.get("papers"), list):
            return load_material_dict_list(obj["papers"])
        if isinstance(obj.get("paragraphs"), list):
            docs = [{"source_id": obj.get("source_id") or obj.get("paper_id") or "paper-1",
                     "title": obj.get("title"), "doi": obj.get("doi"), "paragraphs": obj["paragraphs"]}]
        elif isinstance(obj.get("materials"), list):
            docs = [{"source_id": obj.get("source_id") or "paper-1", "paragraphs": obj["materials"]}]
        else:
            for k, v in obj.items():
                if isinstance(v, list):
                    docs.append({"source_id": str(k), "paragraphs": v})
                elif isinstance(v, dict) and isinstance(v.get("paragraphs"), list):
                    docs.append({"source_id": str(v.get("source_id") or k), "title": v.get("title"),
                                 "doi": v.get("doi"), "paragraphs": v["paragraphs"]})
    return docs


def load_material_dict_list(items):
    docs = []
    for x in items:
        if isinstance(x, dict):
            docs.append({"source_id": x.get("source_id") or x.get("id"),
                         "title": x.get("title"), "doi": x.get("doi"),
                         "paragraphs": x.get("paragraphs") or x.get("sections") or []})
    return docs


def normalize_paragraphs(doc, fallback_id):
    paras = []
    for i, p in enumerate(doc.get("paragraphs") or [], 1):
        if isinstance(p, str):
            text = p; pid = f"p{i:03d}"; page = None
        elif isinstance(p, dict):
            text = p.get("text") or p.get("paragraph") or p.get("content") or ""
            pid = str(p.get("paragraph_id") or p.get("id") or f"p{i:03d}")
            page = p.get("page")
        else:
            continue
        text = rc.norm_ws(text)
        if not text:
            continue
        paras.append({"paragraph_id": pid, "text": text, "page": page,
                      "jats_paragraph_id": pid, "synthetic_paragraph_id": not bool(
                          isinstance(p, dict) and (p.get("paragraph_id") or p.get("id"))),
                      "source_id": doc.get("source_id") or fallback_id})
    return paras


def build_documents(input_dir, case):
    manifest, manifest_path = load_manifest(input_dir, case)
    metas = manifest_docs(manifest, case)
    if not metas:
        metas = [{"source_id": case.get("source_id") or "paper-1", "doi": case.get("doi"),
                  "title": case.get("title"), "authors": case.get("authors") or [],
                  "year": case.get("year"), "license": case.get("license"),
                  "version": case.get("version"), "path": None, "sha256": None, "order": 1}]
    raw_docs = []
    for name in ("material.json", "primary-material.json", "secondary-material.json"):
        p = Path(input_dir) / name
        if p.exists():
            raw_docs.extend(load_material(p))
    # map material docs to metadata by source_id, order, or title
    by_sid = {m["source_id"]: m for m in metas}
    docs = []
    for i, rd in enumerate(raw_docs):
        sid = rd.get("source_id")
        meta = by_sid.get(sid) if sid else None
        if meta is None and i < len(metas):
            meta = metas[i]
        if meta is None:
            meta = {"source_id": sid or f"paper-{i + 1}", "doi": rd.get("doi"), "title": rd.get("title"),
                    "authors": [], "year": None, "license": None, "version": None,
                    "path": None, "sha256": None, "order": i + 1}
        sid = meta["source_id"]
        docs.append({"source_id": sid, "doi": meta.get("doi"), "title": meta.get("title") or rd.get("title"),
                     "authors": meta.get("authors") or [], "year": meta.get("year"),
                     "license": meta.get("license"), "version": meta.get("version"),
                     "path": meta.get("path"), "sha256": meta.get("sha256"),
                     "metadata_source": "manifest" if meta in metas else "material",
                     "sha256_verified": None,
                     "paragraphs": normalize_paragraphs(rd, sid)})
    # dedupe docs by source_id
    seen, unique = set(), []
    for d in docs:
        if d["source_id"] in seen:
            continue
        seen.add(d["source_id"]); unique.append(d)
    return unique, metas, manifest_path


def add_node(graph, source_id, ntype, label, para=None, quote=None, span=None, concept_label=None):
    label = norm_label(label)
    if not label or ntype not in ENTITY_TYPES:
        return None
    cid = f"concept:{ntype}:{slug(concept_label or label)}"
    nid = f"{ntype}:{source_id}:{slug(label)}"
    if nid in graph["nodes"]:
        node = graph["nodes"][nid]
        if para and quote and not any(e.get("paragraph_id") == para["paragraph_id"] and e.get("quote") == quote for e in node["evidence"]):
            node["evidence"].append(evidence(para, quote, span))
        if label not in node["aliases"]:
            node["aliases"].append(label)
        return nid
    graph["nodes"][nid] = {"node_id": nid, "type": ntype, "label": label, "concept_id": cid,
                           "source_id": source_id, "aliases": [label],
                           "evidence": [evidence(para, quote, span)] if para and quote else [],
                           "attributes": {}, "inferred": False}
    return nid


def evidence(para, quote, span=None):
    return {"source_id": para.get("source_id"), "paragraph_id": para.get("paragraph_id"),
            "page": None, "page_note": "JATS paragraph id; no original PDF page in this package",
            "quote": quote, "char_span": span}


def add_edge(graph, source, target, relation, para, quote, span=None, strength="direct", inferred=False):
    if relation not in RELATIONS or source not in graph["nodes"] or target not in graph["nodes"]:
        return None
    key = (source, target, relation, para.get("source_id"), para.get("paragraph_id"))
    for e in graph["edges"]:
        if (e["source"], e["target"], e["relation"], e["source_id"], e["paragraph_id"]) == key:
            return e["edge_id"]
    eid = f"e{len(graph['edges']) + 1:05d}"
    graph["edges"].append({"edge_id": eid, "source": source, "target": target, "relation": relation,
                           "source_id": para.get("source_id"), "paragraph_id": para.get("paragraph_id"),
                           "page": None, "page_note": "JATS paragraph id; no original PDF page",
                           "quote": quote, "char_span": span, "evidence_strength": strength,
                           "inferred": inferred, "direction": f"{source} -> {target}"})
    return eid


def find_span(text, label):
    m = re.search(re.escape(label), text, re.I)
    return [m.start(), m.end()] if m else None


def extract_entities(graph, docs):
    for doc in docs:
        sid = doc["source_id"]
        title = doc.get("title") or sid
        pnode = add_node(graph, sid, "paper", title or sid, None, None)
        if pnode:
            graph["nodes"][pnode]["attributes"]["doi"] = doc.get("doi")
            graph["nodes"][pnode]["attributes"]["year"] = doc.get("year")
            graph["nodes"][pnode]["attributes"]["license"] = doc.get("license")
            graph["nodes"][pnode]["evidence"].append({
                "source_id": sid, "paragraph_id": "manifest", "page": None,
                "page_note": "metadata locator; not a PDF page",
                "quote": f"{title}; DOI {doc.get('doi') or 'not reported'}; authors {', '.join(doc.get('authors') or [])}",
                "char_span": None})
        for author in doc.get("authors") or []:
            author = norm_label(author)
            if not author:
                continue
            nid = f"researcher:{slug(author)}"
            if nid not in graph["nodes"]:
                graph["nodes"][nid] = {"node_id": nid, "type": "researcher", "label": author,
                                       "concept_id": f"concept:researcher:{slug(author)}",
                                       "source_id": sid, "aliases": [author], "attributes": {},
                                       "evidence": [{"source_id": sid, "paragraph_id": "manifest", "page": None,
                                                     "page_note": "metadata locator; not a PDF page",
                                                     "quote": f"author list: {author}", "char_span": None}],
                                       "inferred": False}
            else:
                if sid not in graph["nodes"][nid].get("source_ids", []):
                    graph["nodes"][nid].setdefault("source_ids", []).append(sid)
            add_edge(graph, nid, pnode, "authored", {"source_id": sid, "paragraph_id": "manifest"}, f"author list: {author}")
        for para in doc["paragraphs"]:
            text = para["text"]
            found = {}
            # materials
            for m in MATERIAL_RE.finditer(text):
                label = norm_label(m.group(1))
                nid = add_node(graph, sid, "material", label, para, text, [m.start(), m.end()])
                if nid: found.setdefault("material", []).append(nid)
            # generic material before "was used"
            for m in re.finditer(r"\b([A-Z][A-Za-z0-9-]*(?:\s+[A-Za-z0-9-]+){0,3})\s+(?:was|were)\s+used\b", text):
                label = norm_label(m.group(1))
                if len(label) >= 3 and label.lower() not in ("this", "the", "it"):
                    nid = add_node(graph, sid, "material", label, para, text, [m.start(1), m.end(1)])
                    if nid: found.setdefault("material", []).append(nid)
            # methods
            low = text.lower()
            for method in METHODS:
                if re.search(r"(?<![A-Za-z])" + re.escape(method) + r"(?![A-Za-z])", low):
                    idx = low.find(method)
                    nid = add_node(graph, sid, "method", method, para, text, [idx, idx + len(method)])
                    if nid: found.setdefault("method", []).append(nid)
            # tasks
            for task in TASKS:
                if re.search(r"(?<![A-Za-z])" + re.escape(task) + r"(?![A-Za-z])", low):
                    idx = low.find(task)
                    nid = add_node(graph, sid, "task", task, para, text, [idx, idx + len(task)])
                    if nid: found.setdefault("task", []).append(nid)
            # metrics
            for metric in METRICS:
                if metric in low:
                    idx = low.find(metric)
                    nid = add_node(graph, sid, "metric", metric, para, text, [idx, idx + len(metric)])
                    if nid: found.setdefault("metric", []).append(nid)
            # conditions
            for m in COND_RE.finditer(text):
                label = norm_label(m.group(1))
                nid = add_node(graph, sid, "condition", label, para, text, [m.start(), m.end()])
                if nid: found.setdefault("condition", []).append(nid)
            # outcome/conclusion
            if OUTCOME_RE.search(text):
                om = OUTCOME_RE.search(text)
                label = norm_label(text[:160])
                nid = add_node(graph, sid, "conclusion", label, para, text, [om.start(), om.end()])
                if nid: found.setdefault("conclusion", []).append(nid)
            # edges within the sentence (direct evidence only)
            for mat in found.get("material", []):
                add_edge(graph, pnode, mat, "studies", para, text)
                for meth in found.get("method", []):
                    add_edge(graph, mat, meth, "uses_method", para, text)
                for metric in found.get("metric", []):
                    add_edge(graph, mat, metric, "measures", para, text)
                for cond in found.get("condition", []):
                    add_edge(graph, mat, cond, "has_condition", para, text)
                for concl in found.get("conclusion", []):
                    add_edge(graph, mat, concl, "reports", para, text)
            for metric in found.get("metric", []):
                for concl in found.get("conclusion", []):
                    add_edge(graph, metric, concl, "reported_as", para, text)
            for a in ACRONYM_RE.finditer(text):
                full, abbr = norm_label(a.group(1)), a.group(2)
                graph["alias_candidates"].append({"source_id": sid, "paragraph_id": para["paragraph_id"],
                                                  "full": full, "abbreviation": abbr,
                                                  "quote": text, "char_span": [a.start(), a.end()]})


def build_aliases(graph, docs):
    concepts = {}
    for node in graph["nodes"].values():
        concepts.setdefault(node["concept_id"], []).append(node)
    merge_log = []
    do_not_merge = []
    for cid, nodes in concepts.items():
        labels = sorted({n["label"] for n in nodes})
        sources = sorted({n["source_id"] for n in nodes})
        entry = {"concept_id": cid, "labels": labels, "sources": sources,
                 "node_ids": [n["node_id"] for n in nodes],
                 "decision": "merged_concept" if len(sources) > 1 else "single_paper",
                 "basis": "identical normalized label" if len(labels) == 1 else "alias expansion",
                 "confidence": 0.9 if len(labels) == 1 else 0.7,
                 "do_not_merge": None}
        if len(sources) > 1:
            entry["do_not_merge"] = ("same generic concept label does not imply the same physical sample, "
                                     "model instance, dataset or experimental condition")
            do_not_merge.append({"concept_id": cid, "reason": entry["do_not_merge"], "sources": sources})
        merge_log.append(entry)
    # acronym definitions per paper; merge only if the expansion is identical
    by_abbr = {}
    for a in graph["alias_candidates"]:
        by_abbr.setdefault(a["abbreviation"], []).append(a)
    for abbr, items in by_abbr.items():
        fulls = sorted({norm_label(i["full"]).lower() for i in items})
        sources = sorted({i["source_id"] for i in items})
        if len(fulls) > 1 and len(sources) > 1:
            do_not_merge.append({"abbreviation": abbr, "expansions": sorted({i["full"] for i in items}),
                                 "sources": sources,
                                 "reason": "same abbreviation expands differently across papers; do not merge"})
        elif len(fulls) == 1 and len(sources) > 1:
            merge_log.append({"concept_id": f"concept:acronym:{slug(abbr)}", "labels": [items[0]["full"], abbr],
                              "sources": sources, "decision": "merged_alias", "basis": "same expansion in both papers",
                              "confidence": 0.8, "do_not_merge": None})
    graph["merge_log"] = merge_log
    graph["do_not_merge"] = do_not_merge
    graph["aliases"] = {cid: {"labels": e["labels"], "sources": e["sources"], "decision": e["decision"],
                              "basis": e["basis"]} for cid, e in
                        ((e["concept_id"], e) for e in merge_log)}
    return merge_log, do_not_merge


def unresolved_coref(docs):
    out = []
    for d in docs:
        for p in d["paragraphs"]:
            if re.search(r"\b(it|this|these|those|the material|the sample|the method)\b", p["text"], re.I):
                if not MATERIAL_RE.search(p["text"]):
                    out.append({"source_id": d["source_id"], "paragraph_id": p["paragraph_id"],
                                "quote": p["text"][:300],
                                "reason": "pronoun/demonstrative without an explicit antecedent in the same paragraph"})
    return out


def run_queries(graph, docs):
    queries = []
    nodes = graph["nodes"].values()
    def ev(n):
        return [{"source_id": e["source_id"], "paragraph_id": e["paragraph_id"], "quote": e["quote"]}
                for e in n.get("evidence") or []]
    # Q1 materials per paper
    rows = []
    for d in docs:
        mats = [n for n in nodes if n["type"] == "material" and n["source_id"] == d["source_id"]]
        rows.append({"source_id": d["source_id"], "materials": [n["label"] for n in mats],
                     "node_ids": [n["node_id"] for n in mats], "evidence": [e for n in mats for e in ev(n)]})
    queries.append({"query_id": "q1", "question": "Which materials does each paper study?",
                    "executed": True, "language": "in-memory property lookup",
                    "results": rows, "unresolved": [] if any(r["materials"] for r in rows) else ["no material node"]})
    # Q2 methods and metrics
    rows = []
    for d in docs:
        methods = [n for n in nodes if n["type"] == "method" and n["source_id"] == d["source_id"]]
        metrics = [n for n in nodes if n["type"] == "metric" and n["source_id"] == d["source_id"]]
        rows.append({"source_id": d["source_id"],
                     "methods": [n["label"] for n in methods], "metrics": [n["label"] for n in metrics],
                     "evidence": [e for n in methods + metrics for e in ev(n)]})
    queries.append({"query_id": "q2", "question": "Which methods and metrics are reported in each paper?",
                    "executed": True, "language": "in-memory property lookup",
                    "results": rows, "unresolved": [] if any(r["methods"] or r["metrics"] for r in rows) else ["no method/metric"]})
    # Q3 shared concepts across papers
    by_concept = {}
    for n in nodes:
        if n["type"] in ("material", "method", "metric", "task"):
            by_concept.setdefault(n["concept_id"], []).append(n)
    rows = []
    for cid, ns in by_concept.items():
        srcs = sorted({n["source_id"] for n in ns})
        if len(srcs) > 1:
            rows.append({"concept_id": cid, "labels": sorted({n["label"] for n in ns}),
                         "sources": srcs, "node_ids": [n["node_id"] for n in ns],
                         "scope": "concept-level only; not the same sample/model/dataset/condition",
                         "evidence": [e for n in ns for e in ev(n)]})
    queries.append({"query_id": "q3", "question": "Which concepts appear in both papers, and on what evidence?",
                    "executed": True, "language": "in-memory concept index",
                    "results": rows, "unresolved": [] if rows else ["no shared concept"]})
    # Q4 outcomes per metric
    rows = []
    for d in docs:
        conc = [n for n in nodes if n["type"] == "conclusion" and n["source_id"] == d["source_id"]]
        for c in conc:
            direction = "increase" if re.search(r"increas|higher|improv|promot|enhanc", c["label"], re.I) else (
                "decrease" if re.search(r"decreas|lower|reduc|inhibit|suppress", c["label"], re.I) else "unclear")
            rows.append({"source_id": d["source_id"], "conclusion": c["label"], "direction": direction,
                         "node_id": c["node_id"], "evidence": ev(c)})
    queries.append({"query_id": "q4", "question": "What outcomes are reported, and in which direction?",
                    "executed": True, "language": "in-memory property lookup",
                    "results": rows, "unresolved": [] if rows else ["no conclusion node"]})
    # Q5 explicit cross-paper direction conflicts on a shared metric concept
    by_metric = {}
    for d in docs:
        for c in [n for n in nodes if n["type"] == "conclusion" and n["source_id"] == d["source_id"]]:
            direction = "increase" if re.search(r"increas|higher|improv|promot", c["label"], re.I) else (
                "decrease" if re.search(r"decreas|lower|reduc|inhibit", c["label"], re.I) else "unclear")
            by_metric.setdefault("removal efficiency", []).append({"source_id": d["source_id"],
                                                                    "direction": direction,
                                                                    "conclusion": c["label"],
                                                                    "node_id": c["node_id"]})
    conflicts = []
    for metric, items in by_metric.items():
        dirs = {i["direction"] for i in items}
        if len(dirs) > 1 and len({i["source_id"] for i in items}) > 1:
            conflicts.append({"metric_concept": metric, "items": items,
                              "note": "directions conflict; conditions/samples may differ, so do not pool"})
    queries.append({"query_id": "q5", "question": "Where do the two papers report opposite outcome directions for the same metric concept?",
                    "executed": True, "language": "in-memory cross-paper comparison",
                    "results": conflicts, "unresolved": [] if conflicts else ["no explicit direction conflict"]})
    return queries


def write_artifacts(result, out_dir):
    out = Path(out_dir)
    rc.dump_json({"nodes": result["nodes"], "edges": result["edges"],
                  "inferred_edges": result["inferred_edges"],
                  "aliases": result["aliases"], "merge_log": result["merge_log"],
                  "do_not_merge": result["do_not_merge"]}, out / "graph.json")
    rc.write_csv(list(result["nodes"].values()), out / "nodes.csv",
                 ["node_id", "type", "label", "concept_id", "source_id", "aliases"])
    rc.write_csv(result["edges"], out / "edges.csv",
                 ["edge_id", "source", "target", "relation", "source_id", "paragraph_id",
                  "quote", "evidence_strength", "inferred"])
    rc.dump_json({"aliases": result["aliases"], "merge_log": result["merge_log"],
                  "do_not_merge": result["do_not_merge"]}, out / "aliases.json")
    rc.dump_json({"queries": result["queries"]}, out / "queries.json")
    rep = ["# Knowledge graph report", "", result["summary"], "", "## Documents", ""]
    for d in result["documents"]:
        rep.append(f"- `{d['source_id']}` — {d.get('title') or 'untitled'} — DOI {d.get('doi') or 'not reported'}")
        rep.append(f"  - authors: {', '.join(d.get('authors') or []) or 'not reported'}; license: {d.get('license') or 'not reported'}")
        rep.append(f"  - paragraphs: {len(d['paragraphs'])} (JATS paragraph ids; no PDF pages)")
    rep += ["", "## Entities and relations", ""]
    rep.append(f"- nodes: {len(result['nodes'])}")
    rep.append(f"- direct edges: {len(result['edges'])}")
    rep.append(f"- inferred edges: {len(result['inferred_edges'])}")
    rep += ["", "## Merge / do-not-merge", ""]
    for m in result["merge_log"]:
        rep.append(f"- `{m['concept_id']}`: {m['decision']} — {m['basis']}")
    for c in result["do_not_merge"]:
        rep.append(f"- DO NOT MERGE: {c.get('concept_id') or c.get('abbreviation')} — {c['reason']}")
    rep += ["", "## Queries", ""]
    for q in result["queries"]:
        rep.append(f"### {q['query_id']} — {q['question']}")
        rep.append(f"- executed: {q['executed']}; result rows: {len(q['results'])}")
        for u in q.get("unresolved") or []:
            rep.append(f"- unresolved: {u}")
        rep.append("")
    rep += ["## Limits", ""]
    for u in result.get("uncertainty") or []:
        rep.append(f"- {u}")
    rc.write_text("\n".join(rep) + "\n", out / "report.md")
    return ["graph.json", "nodes.csv", "edges.csv", "aliases.json", "queries.json", "report.md"]


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build an evidence-bound two-paper knowledge graph.")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--task", default="")
    args = ap.parse_args(argv)
    rc.ensure_utf8_stdout()
    input_dir, out_dir = Path(args.input).resolve(), Path(args.out).resolve()
    explicit = None
    if input_dir.is_file() and input_dir.suffix.lower() == ".json":
        explicit = input_dir; input_dir = input_dir.parent
    out_dir.mkdir(parents=True, exist_ok=True); Path(args.work).mkdir(parents=True, exist_ok=True)
    case, case_path = (rc.load_json(explicit, {}) or {}, explicit) if explicit else rc.find_case(input_dir)
    builder = rc.ResultBuilder(rc.case_id_of(case), CHALLENGE_ID, case.get("output_contract"), out_dir)
    builder.add_change("start", f"knowledge graph {VERSION}")
    if case_path:
        builder.add_source(case_path, "ok", "case")

    docs, metas, manifest_path = build_documents(input_dir, case)
    for d in docs:
        if d.get("path"):
            p = Path(d["path"])
            if not p.is_absolute():
                p = input_dir / p
            if p.exists():
                d["sha256_actual"] = rc.sha256_file(p)
                if d.get("sha256"):
                    d["sha256_verified"] = (d["sha256"].lower() == d["sha256_actual"].lower())
    graph = {"nodes": {}, "edges": [], "alias_candidates": [], "merge_log": [], "do_not_merge": [], "aliases": {}}
    extract_entities(graph, docs)
    build_aliases(graph, docs)
    # inferred shared-concept edges (separate from direct evidence)
    by_concept = {}
    for n in graph["nodes"].values():
        if n["type"] in ("material", "method", "metric", "task"):
            by_concept.setdefault(n["concept_id"], []).append(n)
    inferred = []
    for cid, ns in by_concept.items():
        srcs = sorted({n["source_id"] for n in ns})
        if len(srcs) > 1:
            for i in range(len(ns)):
                for j in range(i + 1, len(ns)):
                    if ns[i]["source_id"] != ns[j]["source_id"]:
                        inferred.append({"edge_id": f"inf{len(inferred) + 1:05d}", "source": ns[i]["node_id"],
                                         "target": ns[j]["node_id"], "relation": "same_concept",
                                         "source_ids": [ns[i]["source_id"], ns[j]["source_id"]],
                                         "concept_id": cid, "inferred": True,
                                         "basis": "same normalized concept label",
                                         "do_not_merge": "concept-level similarity only; not the same sample/model/dataset/condition"})
    queries = run_queries(graph, docs)
    coref = unresolved_coref(docs)
    if manifest_path:
        builder.add_source(manifest_path, "ok", "corpus manifest")
    for d in docs:
        if d.get("path"):
            builder.add_source(str(d["path"]), "ok", "paper material")
    if len(docs) < 2:
        status = "partial"
        summary = f"Only {len(docs)} paper material(s) found; a cross-paper graph needs two independent sources."
        builder.add_missing("second independent paper material")
    elif not graph["nodes"]:
        status = "partial"
        summary = "Paper materials were read but no entity was extracted; graph is empty."
        builder.add_missing("extracted entities")
    elif not graph["edges"]:
        status = "partial"
        summary = "Entities were found but no direct relation could be bound to a sentence."
        builder.add_missing("evidence-bound relations")
    else:
        status = "ok"
        summary = (f"Built a {len(docs)}-paper graph: {len(graph['nodes'])} nodes, {len(graph['edges'])} direct edges, "
                   f"{len(inferred)} inferred concept links; executed {len(queries)} queries; "
                   f"{len(graph['do_not_merge'])} do-not-merge conflict(s).")
    for d in docs:
        if not d.get("doi"):
            builder.add_uncertainty(f"{d['source_id']}: DOI not reported in metadata")
        if not d.get("authors"):
            builder.add_uncertainty(f"{d['source_id']}: author list not reported")
    builder.add_uncertainty("Paragraph ids are organizer JATS ids; there are no original PDF page numbers in this package, and page is null everywhere")
    builder.add_uncertainty("Inline formulas/superscripts are linearized in the supplied text; secondary-publisher.xml is for checking only")
    builder.add_uncertainty("No image pixels, supplementary files, or underlying clinical/experimental data were supplied; no values were inferred from them")
    builder.add_uncertainty("Same generic material/method term is a concept-level link, not the same physical sample, model instance, dataset or condition")
    builder.add_uncertainty("Only explicit per-sentence co-occurrence relations are direct edges; cross-paper same_concept links are inferred")
    builder.add_uncertainty("Queries are in-memory property lookups, not a graph database/Cypher engine")
    if coref:
        builder.add_uncertainty(f"{len(coref)} paragraph(s) contain unresolved pronouns/demonstratives; no entity was forced")

    builder.result.update({
        "status": status, "summary": summary,
        "documents": docs, "document_count": len(docs),
        "nodes": graph["nodes"], "node_count": len(graph["nodes"]),
        "edges": graph["edges"], "edge_count": len(graph["edges"]),
        "inferred_edges": inferred, "inferred_edge_count": len(inferred),
        "aliases": graph["aliases"], "merge_log": graph["merge_log"],
        "do_not_merge": graph["do_not_merge"],
        "unresolved_coref": coref,
        "queries": queries, "query_count": len(queries),
        "counts": {"documents": len(docs), "nodes": len(graph["nodes"]), "edges": len(graph["edges"]),
                   "inferred_edges": len(inferred), "queries": len(queries),
                   "do_not_merge": len(graph["do_not_merge"]), "unresolved_coref": len(coref)},
        "task_notes": rc.task_text(input_dir)[:1500] if rc.task_text(input_dir) else None,
    })
    for n in graph["nodes"].values():
        for e in n.get("evidence") or []:
            if e.get("paragraph_id") not in (None, "manifest"):
                builder.add_evidence(f"node {n['node_id']}", e["source_id"],
                                     f"paragraph={e['paragraph_id']}", quote=e["quote"][:300])
    for e in graph["edges"]:
        builder.add_evidence(f"edge {e['edge_id']} {e['relation']}", e["source_id"],
                             f"paragraph={e['paragraph_id']}", quote=e["quote"][:300])
    if graph["do_not_merge"]:
        builder.add_uncertainty("do_not_merge records retain same-term objects as separate instances; merging them would conflate samples/conditions")
    rc.apply_contract(builder, case.get("output_contract"), CONTRACT_ALIASES)
    builder.add_change("graph_complete", f"{len(graph['nodes'])} nodes, {len(graph['edges'])} edges")
    rc.dump_json(builder.result, out_dir / "result.json")
    for name in write_artifacts(builder.result, out_dir):
        builder.add_artifact(name, "graph")
    rc.dump_json(builder.result, out_dir / "result.json")
    print(f"{status.upper()} -> {out_dir / 'result.json'} ({len(graph['nodes'])} nodes, {len(graph['edges'])} edges, {len(queries)} queries)")
    return 0


CONTRACT_ALIASES = {
    "graph": "nodes", "nodes": "nodes", "edges": "edges", "relations": "edges",
    "queries": "queries", "aliases": "aliases", "merge_log": "merge_log",
    "do_not_merge": "do_not_merge", "documents": "documents",
}


if __name__ == "__main__":
    sys.exit(main())
