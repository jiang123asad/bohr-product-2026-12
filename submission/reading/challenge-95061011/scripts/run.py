#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Cross-paper comparison matrix and cautious synthesis.

Reads /input/comparison-workorder.json and every supplied corpus document.
Builds a common-field matrix (one cell per document x field) with exact
source_document_id and paragraph_id, tests comparability of task, metric, units,
material, pollutant and budget before any quantitative synthesis, and separates
source findings from synthesis inference.

It never pools unlike datasets/dyes and never turns a single-paper summary into
a multi-document comparison.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reading_common as rc  # noqa: E402

CHALLENGE_ID = "challenge-95061011"
VERSION = "1.0.0"

DEFAULT_FIELDS = ["question", "population_material", "material", "method", "sample_size", "task",
                  "metric", "units", "outcome", "effect", "limitations", "pollutant", "budget"]
FIELD_KEYWORDS = {
    "question": ["objective", "aim", "we investigate", "this study", "purpose", "research question", "hypothesis"],
    "population_material": ["sample", "specimen", "material", "participant", "dataset", "we used", "composed",
                            "synthesized", "purchased", "collected"],
    "method": ["method", "assay", "model", "algorithm", "procedure", "measured", "performed", "trained",
               "simulated", "calculated"],
    "sample_size": [r"\bn\s*=", "samples", "specimens", "participants", "replicates"],
    "task": ["task", "classification", "regression", "degradation", "adsorption", "removal", "prediction",
             "segmentation", "detection"],
    "metric": ["accuracy", "rmse", "mae", r"r\^?2", "removal efficiency", "rate constant", "auc", "f1",
               "precision", "recall", "yield"],
    "units": ["mg/l", "mg/g", "mm", "nm", "min", "hours", "%", "ppm", "mol", "temperature"],
    "outcome": ["result", "increase", "decrease", "improved", "reduced", "higher", "lower", "no significant",
                "unchanged", "promoted", "inhibited"],
    "effect": ["p =", "p <", "±", "confidence interval", "% increase", "% decrease", "fold"],
    "limitations": ["limitation", "small sample", "cannot", "future work", "not general", "further studies",
                    "caution"],
    "pollutant": ["dye", "pollutant", "methylene blue", "rhb", "methyl orange", "heavy metal", "antibiotic",
                  "pesticide", "phenol"],
    "budget": ["budget", "cost", "gpu", "hours", "runtime", "energy"],
}
FIELD_ORDER = DEFAULT_FIELDS + ["dataset", "condition", "statistics"]
UNIT_RE = re.compile(r"(?<=\d)\s*(%|\u00b0C|mg/L|mg/g|mg|g/L|g|kg|\u00b5g|ng|mL|L|mM|\u00b5M|nM|mol|mmol|"
                     r"nm|mm|cm|m|min|h|s|K|Pa|MPa|kV|V|mA|A|ppm)(?![A-Za-z])")
NUMBER_RE = re.compile(r"(?<![\w.])[-+\u2212]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?")
DIR_POS = re.compile(r"\b(increas\w*|higher|improve\w*|promot\w*|enhanc\w*|greater|rise|rises|rose)\b", re.I)
DIR_NEG = re.compile(r"\b(decreas\w*|lower|reduc\w*|inhibit\w*|suppress\w*|declin\w*|less|drop\w*)\b", re.I)
DIR_NONE = re.compile(r"\b(no significant|not significant|unchanged|no change|comparable|similar)\b", re.I)
HEDGE = re.compile(r"\b(may|might|could|suggest\w*|appear\w*|likely|possibly|associated with|correlat\w*)\b", re.I)


def collect_documents(workorder, input_dir):
    root = Path(input_dir)
    raw, seen = [], set()

    def add(v):
        if isinstance(v, str):
            raw.append(("", v))
        elif isinstance(v, dict):
            ident = v.get("source_document_id") or v.get("document_id") or v.get("id") or v.get("paper_id") or ""
            path = v.get("path") or v.get("file") or v.get("pdf") or v.get("local_path") or v.get("text_file")
            if isinstance(path, str):
                raw.append((str(ident), path))
            elif isinstance(v.get("text"), str) or isinstance(v.get("paragraphs"), list):
                raw.append((str(ident), v))
        elif isinstance(v, list):
            for x in v:
                add(x)

    for key in ("documents", "papers", "corpus", "sources", "files", "materials", "inputs"):
        if key in workorder:
            add(workorder[key])
    # corpus manifest
    for mf in ("corpus-manifest.json", "manifest.json"):
        p = root / mf
        if p.exists():
            obj = rc.load_json(p, {})
            if isinstance(obj, dict):
                for key in ("documents", "papers", "corpus", "items"):
                    if key in obj:
                        add(obj[key])
    paths = []
    for ident, v in raw:
        if isinstance(v, dict):
            paths.append((ident, v, None)); continue
        p = Path(v)
        if not p.is_absolute():
            p = root / v
        if not p.exists():
            hits = [x for x in rc.find_files(root, rc.PDF_EXTS | {".txt", ".md", ".json", ".xml"}) if x.name == Path(v).name]
            p = hits[0] if hits else p
        if p.exists() and str(p) not in seen:
            seen.add(str(p)); paths.append((ident, p, None))
    if not paths:
        for p in rc.find_files(root, rc.PDF_EXTS | {".txt", ".md"}):
            if p.name.lower() in ("task.md", "readme.md", "submission.md") or "workorder" in p.name.lower():
                continue
            if str(p) not in seen:
                seen.add(str(p)); paths.append(("", p, None))
    return paths


def load_document(ident, item, index):
    """Return a document with paragraph ids, text, metadata and locators."""
    if isinstance(item, dict):
        paragraphs = []
        for j, p in enumerate(item.get("paragraphs") or []):
            if isinstance(p, dict):
                paragraphs.append({"paragraph_id": str(p.get("paragraph_id") or p.get("id") or f"P{j + 1:03d}"),
                                   "text": rc.norm_ws(p.get("text") or ""), "page": p.get("page"),
                                   "bbox": p.get("bbox"), "section": p.get("section")})
            elif isinstance(p, str):
                paragraphs.append({"paragraph_id": f"P{j + 1:03d}", "text": rc.norm_ws(p), "page": None,
                                   "bbox": None, "section": None})
        text = item.get("text") or "\n\n".join(p["text"] for p in paragraphs)
        return {
            "source_document_id": ident or str(item.get("source_document_id") or item.get("doi") or f"doc-{index:02d}"),
            "title": item.get("title"), "authors": item.get("authors"), "year": item.get("year"),
            "doi": item.get("doi"), "path": item.get("path"), "full_text": bool(item.get("full_text", True)),
            "paragraphs": paragraphs or [{"paragraph_id": "P001", "text": rc.norm_ws(text), "page": None,
                                          "bbox": None, "section": None}],
            "text": rc.norm_ws(text), "metadata_source": "workorder_object",
        }
    p = Path(item)
    entry = {"source_document_id": ident or f"doc-{index:02d}", "path": str(p), "title": None, "authors": None,
             "year": None, "doi": None, "full_text": True, "metadata_source": "file"}
    paragraphs = []
    if p.suffix.lower() == ".pdf":
        pdf = rc.extract_pdf(p)
        for page in pdf.pages:
            blocks = [b for b in page.blocks if b.kind == "text" and b.bbox]
            for k, b in enumerate(rc.order_blocks(blocks, page.width, page.height)):
                txt = rc.norm_ws(b.text)
                if not txt:
                    continue
                paragraphs.append({"paragraph_id": f"P{len(paragraphs) + 1:03d}", "text": txt,
                                   "page": page.number, "bbox": rc.bbox_round(b.bbox), "section": None})
        meta = pdf.metadata or {}
        entry["title"] = meta.get("title")
        entry["authors"] = [a.strip() for a in re.split(r"[;,]", meta.get("author") or "") if a.strip()] or None
    elif p.suffix.lower() == ".json":
        obj = rc.load_json(p, {})
        if isinstance(obj, dict):
            for k in ("title", "authors", "year", "doi", "source_document_id", "license"):
                if obj.get(k) is not None:
                    entry[k] = obj[k]
            paras = obj.get("paragraphs") or obj.get("materials")
            if isinstance(paras, list):
                for j, x in enumerate(paras):
                    if isinstance(x, dict):
                        paragraphs.append({"paragraph_id": str(x.get("paragraph_id") or x.get("id") or f"P{j + 1:03d}"),
                                           "text": rc.norm_ws(x.get("text") or ""), "page": x.get("page"),
                                           "bbox": x.get("bbox"), "section": x.get("section")})
                    elif isinstance(x, str):
                        paragraphs.append({"paragraph_id": f"P{j + 1:03d}", "text": rc.norm_ws(x),
                                           "page": None, "bbox": None, "section": None})
            if not paragraphs and isinstance(obj.get("text"), str):
                paragraphs = [{"paragraph_id": f"P{j + 1:03d}", "text": rc.norm_ws(t), "page": None, "bbox": None, "section": None}
                              for j, t in enumerate(rc.split_paragraphs(obj["text"]))]
    else:
        txt = rc.read_text(p)
        for j, (_, _, para) in enumerate(rc.split_paragraphs(txt)):
            paragraphs.append({"paragraph_id": f"P{j + 1:03d}", "text": rc.norm_ws(para), "page": 1,
                               "bbox": None, "section": None})
    if not paragraphs:
        paragraphs = [{"paragraph_id": "P001", "text": rc.norm_ws(rc.read_text(p)) if p.suffix.lower() != ".pdf" else "",
                       "page": None, "bbox": None, "section": None}]
    entry["paragraphs"] = paragraphs
    entry["text"] = "\n\n".join(x["text"] for x in paragraphs)
    return entry


def extract_cell(doc, field, keywords):
    best, best_score = None, 0
    for p in doc["paragraphs"]:
        text = p["text"]
        for sent in rc.split_sentences(text)[:80]:
            s = sent[2]
            low = s.lower()
            score = sum(2 if k.startswith("\\b") or k.startswith("r\\") else 1 for k in keywords if k.lower() in low)
            if field in ("sample_size", "metric", "effect") and NUMBER_RE.search(s):
                score += 2
            if field in ("metric", "units") and UNIT_RE.search(s):
                score += 1
            if score > best_score:
                best_score, best = score, (s, p, sent[0], sent[1])
    if not best or best_score < 1:
        return {"value": None, "unit": None, "quote": None, "source_document_id": doc["source_document_id"],
                "paragraph_id": None, "page": None, "bbox": None, "char_span": None,
                "status": "unreported", "confidence": 0.0, "method": "keyword_sentence_match"}
    s, p, a, b = best
    unit = None
    um = UNIT_RE.search(s)
    if um:
        unit = um.group(1)
    value = None
    if field in ("sample_size", "metric", "effect"):
        nm = NUMBER_RE.search(s)
        if nm:
            value = nm.group(0)
    if field == "metric":
        mm = next((k for k in keywords if k.lower() in s.lower() and not k.startswith("\\")), None)
        if mm:
            value = mm
    return {
        "value": value if value is not None else s[:400],
        "unit": unit, "quote": s, "source_document_id": doc["source_document_id"],
        "paragraph_id": p["paragraph_id"], "page": p.get("page"), "bbox": p.get("bbox"),
        "char_span": [a, b], "status": "reported", "confidence": round(min(0.9, 0.45 + 0.08 * best_score), 2),
        "method": "keyword_sentence_match",
    }


def load_overrides(work_dir, case):
    for key in ("matrix_overrides", "overrides", "cells"):
        v = case.get(key)
        if isinstance(v, dict):
            return v, f"case.json:{key}"
    p = Path(work_dir) / "matrix_overrides.json"
    if p.exists():
        return rc.load_json(p, {}) or {}, str(p)
    return {}, None


def apply_overrides(docs, matrix, overrides):
    accepted, rejected = [], []
    by_id = {d["source_document_id"]: d for d in docs}
    for doc_id, fields in (overrides or {}).items():
        doc = by_id.get(str(doc_id))
        if not doc:
            rejected.append({"source_document_id": doc_id, "reason": "unknown document"})
            continue
        if not isinstance(fields, dict):
            rejected.append({"source_document_id": doc_id, "reason": "fields is not an object"})
            continue
        for field, cell in fields.items():
            if field not in matrix:
                rejected.append({"source_document_id": doc_id, "field": field, "reason": "unknown field"})
                continue
            if not isinstance(cell, dict):
                rejected.append({"source_document_id": doc_id, "field": field, "reason": "cell is not an object"})
                continue
            quote = cell.get("quote")
            pid = cell.get("paragraph_id")
            para = next((p for p in doc["paragraphs"] if p["paragraph_id"] == pid), None)
            if not quote:
                rejected.append({"source_document_id": doc_id, "field": field, "reason": "missing quote"})
                continue
            if not para or rc.norm_ws(quote) not in rc.norm_ws(para["text"]):
                rejected.append({"source_document_id": doc_id, "field": field,
                                 "reason": "quote not found in the declared paragraph"})
                continue
            new = dict(matrix[field].get(doc_id) or {})
            new.update({"value": cell.get("value"), "unit": cell.get("unit", new.get("unit")),
                        "quote": rc.norm_ws(quote), "source_document_id": doc_id, "paragraph_id": pid,
                        "page": cell.get("page", para.get("page")), "bbox": cell.get("bbox", para.get("bbox")),
                        "char_span": cell.get("char_span"), "status": "reported_by_agent",
                        "confidence": cell.get("confidence", 0.95), "method": "agent_override"})
            matrix[field][doc_id] = new
            accepted.append({"source_document_id": doc_id, "field": field, "paragraph_id": pid})
    return accepted, rejected


def norm_value(v):
    if v is None:
        return ""
    return re.sub(r"\s+", " ", str(v)).strip().lower()


def comparability(docs, matrix, dimensions):
    pairs = []
    for i in range(len(docs)):
        for j in range(i + 1, len(docs)):
            a, b = docs[i]["source_document_id"], docs[j]["source_document_id"]
            dims, reasons = {}, []
            for dim in dimensions:
                va = norm_value((matrix.get(dim, {}).get(a) or {}).get("value"))
                vb = norm_value((matrix.get(dim, {}).get(b) or {}).get("value"))
                if not va or not vb:
                    state = "unknown"
                elif va == vb:
                    state = "same"
                elif va in vb or vb in va:
                    state = "compatible"
                else:
                    state = "different"
                dims[dim] = state
                if state == "different":
                    reasons.append(f"{dim}: '{va[:60]}' vs '{vb[:60]}'")
            core = [d for d in ("task", "metric", "units", "material") if d in dimensions]
            ok = all(dims.get(d) in ("same", "compatible") for d in core) and not any(
                dims.get(d) == "different" for d in ("pollutant", "budget") if d in dimensions)
            if not core:
                ok = False
                reasons.append("no core comparability dimensions supplied")
            pairs.append({"a": a, "b": b, "dimensions": dims,
                          "comparable": bool(ok),
                          "level": "comparable" if ok else ("partial" if all(v != "different" for v in dims.values()) else "not_comparable"),
                          "reasons": reasons or ([] if ok else ["unknown core dimension"])})
    # groups
    groups = {}
    for d in docs:
        key = tuple(norm_value((matrix.get(k, {}).get(d["source_document_id"]) or {}).get("value"))
                    for k in ("task", "metric", "units", "material"))
        groups.setdefault(key, []).append(d["source_document_id"])
    return pairs, [{"signature": list(k), "documents": v} for k, v in groups.items() if len(v) > 1]


def direction_of(text):
    t = text or ""
    if DIR_NONE.search(t):
        return 0, "no_difference"
    pos, neg = bool(DIR_POS.search(t)), bool(DIR_NEG.search(t))
    if pos and not neg:
        return 1, "increase"
    if neg and not pos:
        return -1, "decrease"
    if pos and neg:
        return 0, "mixed"
    return None, "unclear"


def build_agreements(docs, matrix):
    by_metric = {}
    for d in docs:
        did = d["source_document_id"]
        cell = matrix.get("outcome", {}).get(did) or {}
        metric_cell = matrix.get("metric", {}).get(did) or {}
        metric = norm_value(metric_cell.get("value")) or "unspecified"
        sign, label = direction_of((cell.get("quote") or "") + " " + (matrix.get("effect", {}).get(did, {}).get("quote") or ""))
        by_metric.setdefault(metric, []).append({"source_document_id": did, "direction": sign, "label": label,
                                                 "quote": cell.get("quote"), "paragraph_id": cell.get("paragraph_id")})
    out = []
    for metric, items in by_metric.items():
        signs = {i["direction"] for i in items if i["direction"] is not None}
        if len(items) < 2:
            state = "single_document"
        elif len(signs) > 1:
            state = "conflict"
        elif len(signs) == 0:
            state = "unclear"
        else:
            state = "agreement"
        out.append({"metric": metric, "state": state, "documents": items,
                    "explanation": _explain(state, items)})
    return out


def _explain(state, items):
    if state == "agreement":
        return "All documents with a readable direction point the same way for this metric."
    if state == "conflict":
        return "Documents disagree in direction; check task/material/pollutant differences before attributing."
    if state == "single_document":
        return "Only one document reports a readable direction; this is not a cross-document synthesis."
    return "Direction is unclear or unreported."


def write_artifacts(result, out_dir):
    out = Path(out_dir)
    fields = result["fields"]
    docs = result["documents"]
    # matrix csv
    rows = []
    for f in fields:
        row = {"field": f}
        for d in docs:
            cell = result["matrix"].get(f, {}).get(d["source_document_id"]) or {}
            row[d["source_document_id"]] = cell.get("value")
            row[d["source_document_id"] + "__unit"] = cell.get("unit")
            row[d["source_document_id"] + "__paragraph"] = cell.get("paragraph_id")
        rows.append(row)
    headers = ["field"] + [x for d in docs for x in (d["source_document_id"], d["source_document_id"] + "__unit",
                                                      d["source_document_id"] + "__paragraph")]
    rc.write_csv(rows, out / "comparison-matrix.csv", headers)
    # md
    lines = ["# Comparison matrix", "",
             "Cells are source findings, not synthesis. `—` means unreported (null), not zero.", ""]
    lines.append("| field | " + " | ".join(d["source_document_id"] for d in docs) + " |")
    lines.append("|---|" + "---|" * len(docs))
    for f in fields:
        vals = []
        for d in docs:
            cell = result["matrix"].get(f, {}).get(d["source_document_id"]) or {}
            v = cell.get("value")
            v = "—" if v is None else str(v).replace("|", "/")[:120]
            vals.append(v)
        lines.append(f"| {f} | " + " | ".join(vals) + " |")
    lines += ["", "## Comparability", ""]
    for p in result["comparability"]["pairs"]:
        lines.append(f"- {p['a']} vs {p['b']}: **{p['level']}** — " +
                     "; ".join(f"{k}={v}" for k, v in p["dimensions"].items()) +
                     (f" ({'; '.join(p['reasons'])})" if p["reasons"] else ""))
    lines += ["", "## Agreements and conflicts", ""]
    for a in result["agreements"]:
        lines.append(f"- `{a['metric']}`: **{a['state']}** — {a['explanation']}")
    rc.write_text("\n".join(lines) + "\n", out / "comparison-matrix.md")
    # evidence cards
    cards = ["# Evidence cards", ""]
    for d in docs:
        cards.append(f"## {d['source_document_id']} — {d.get('title') or Path(str(d.get('path') or '')).name}")
        cards.append(f"- path: `{d.get('path')}`  |  DOI: {d.get('doi') or 'not reported'}")
        for f in fields:
            cell = result["matrix"].get(f, {}).get(d["source_document_id"]) or {}
            if cell.get("quote"):
                cards.append(f"- **{f}** ({cell.get('paragraph_id')}, p.{cell.get('page')}): “{cell['quote'][:300]}”")
        cards.append("")
    rc.write_text("\n".join(cards), out / "evidence-cards.md")
    rc.dump_json(result["comparability"], out / "comparability.json")
    rc.dump_json(result["coverage"], out / "coverage.json")
    # synthesis md
    s = ["# Synthesis", "", result["summary"], "",
         "## Source findings", ""]
    for f in fields:
        for d in docs:
            cell = result["matrix"].get(f, {}).get(d["source_document_id"]) or {}
            if cell.get("quote"):
                s.append(f"- **{d['source_document_id']} / {f}**: {cell['quote'][:300]} ({cell.get('paragraph_id')})")
    s += ["", "## Synthesis inference (not a source finding)", ""]
    for inf in result["synthesis_inferences"]:
        s.append(f"- {inf['statement']}  \n  based on: {', '.join(x['document'] + '/' + x['field'] for x in inf['based_on'])}")
    s += ["", "## Coverage and selection limits", ""]
    for k, v in result["coverage"].items():
        s.append(f"- {k}: {v}")
    rc.write_text("\n".join(s) + "\n", out / "synthesis.md")
    return ["comparison-matrix.csv", "comparison-matrix.md", "evidence-cards.md", "comparability.json",
            "coverage.json", "synthesis.md"]


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build a cross-paper comparison matrix with comparability gating.")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--task", default="")
    ap.add_argument("--stage", default="auto", choices=["auto", "prepare", "finalize"])
    args = ap.parse_args(argv)

    rc.ensure_utf8_stdout()
    input_dir, out_dir, work_dir = Path(args.input), Path(args.out), Path(args.work)
    explicit_case = None
    if input_dir.is_file() and input_dir.suffix.lower() == ".json":
        explicit_case = input_dir
        input_dir = input_dir.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    if explicit_case:
        case = rc.load_json(explicit_case, {}) or {}
        case_path = explicit_case
    else:
        case, case_path = rc.find_case(input_dir)
    task = rc.read_text(args.task) if args.task and Path(args.task).exists() else rc.task_text(input_dir)

    builder = rc.ResultBuilder(rc.case_id_of(case), CHALLENGE_ID, case.get("output_contract"), out_dir)
    builder.add_change("start", f"synthesis {VERSION}")
    if case_path:
        builder.add_source(case_path, "ok", "workorder")

    docs = []
    for i, (ident, item, _) in enumerate(collect_documents(case, input_dir), 1):
        try:
            doc = load_document(ident, item, i)
            docs.append(doc)
            if doc.get("path"):
                builder.add_source(doc["path"], "ok", "corpus document")
        except Exception as exc:
            builder.add_uncertainty(f"document {ident or i} could not be loaded: {exc}")
    # de-duplicate by path when the workorder repeats the same file
    seen_paths, unique = set(), []
    for d in docs:
        key = str(d.get("path") or d["source_document_id"])
        if key in seen_paths:
            continue
        seen_paths.add(key); unique.append(d)
    docs = unique

    if not docs:
        builder.result["status"] = "empty"
        builder.result["summary"] = "No corpus documents were supplied; no comparison was attempted."
        builder.add_missing("corpus documents (PDF/text/JSON)")
        rc.apply_contract(builder, case.get("output_contract"), CONTRACT_ALIASES)
        builder.add_change("finish_empty")
        builder.write(out_dir)
        print(f"EMPTY -> {out_dir / 'result.json'}")
        return 0

    requested = case.get("fields") or case.get("comparison_fields") or case.get("dimensions") or []
    fields = [f for f in (requested if isinstance(requested, list) else []) if isinstance(f, str)]
    fields = fields or DEFAULT_FIELDS
    for f in DEFAULT_FIELDS:
        if f not in fields:
            fields.append(f)
    matrix = {f: {} for f in fields}
    for d in docs:
        for f in fields:
            kws = FIELD_KEYWORDS.get(f, [f])
            matrix[f][d["source_document_id"]] = extract_cell(d, f, kws)
    overrides, ov_source = load_overrides(work_dir, case)
    accepted, rejected = apply_overrides(docs, matrix, overrides)

    dims = case.get("comparability_dimensions") or ["task", "metric", "units", "material", "pollutant", "budget"]
    dims = [d for d in dims if isinstance(d, str)]
    pairs, groups = comparability(docs, matrix, dims)
    agreements = build_agreements(docs, matrix)

    # synthesis inference: only explicit cross-document statements, with premises
    inferences = []
    conflicts = [a for a in agreements if a["state"] == "conflict"]
    for a in conflicts:
        dims_diff = []
        docs_here = [x["source_document_id"] for x in a["documents"]]
        for p in pairs:
            if p["a"] in docs_here and p["b"] in docs_here and not p["comparable"]:
                dims_diff.extend([k for k, v in p["dimensions"].items() if v == "different"])
        inferences.append({
            "statement": f"The documents disagree on the direction of '{a['metric']}'; the disagreement may be associated with "
                         f"{sorted(set(dims_diff)) or 'unreported differences in task, material or conditions'}.",
            "inference": True,
            "based_on": [{"document": x["source_document_id"], "field": "outcome"} for x in a["documents"]],
            "confidence": 0.45,
            "caveat": "Attribution is a hypothesis from the matrix, not a causal test.",
        })
    comparable_groups = [g for g in groups if len(g["documents"]) >= 2]
    if comparable_groups:
        inferences.append({
            "statement": f"{len(comparable_groups)} comparable group(s) share task/metric/units/material; "
                         "quantitative pooling is still not attempted without matching effect definitions and uncertainty.",
            "inference": True,
            "based_on": [{"document": did, "field": "task/metric/units/material"} for g in comparable_groups for did in g["documents"]],
            "confidence": 0.5, "caveat": "Grouping is string-based; inspect the cells before pooling.",
        })

    # coverage
    reported = {f: sum(1 for d in docs if (matrix[f].get(d["source_document_id"]) or {}).get("quote")) for f in fields}
    coverage = {
        "documents_supplied": len(docs),
        "documents_parsed": sum(1 for d in docs if d["paragraphs"] and d["text"]),
        "full_text_documents": sum(1 for d in docs if d.get("full_text")),
        "fields": len(fields),
        "reported_cells": sum(reported.values()),
        "total_cells": len(docs) * len(fields),
        "cell_coverage": round(sum(reported.values()) / max(1, len(docs) * len(fields)), 3),
        "reported_by_field": reported,
        "comparability_dimensions": dims,
        "comparable_pairs": sum(1 for p in pairs if p["comparable"]),
        "total_pairs": len(pairs),
        "selection_limit": "Only the documents supplied in the workorder are compared; this is not a systematic search and makes no claim of exhaustiveness.",
        "not_pooled": "No datasets, dyes, materials or metrics were pooled across unlike conditions.",
    }

    single = len(docs) == 1
    critical_missing = sum(1 for f in ("task", "metric", "units", "material") for d in docs
                           if not (matrix[f].get(d["source_document_id"]) or {}).get("quote"))
    if single:
        status = "partial"
        summary = ("Single-paper summary does not satisfy multi-document comparison. The matrix has one column; "
                   "comparability and synthesis are not applicable.")
        builder.add_missing("at least two corpus documents for a multi-document comparison")
    elif critical_missing >= len(docs):
        status = "partial"
        summary = (f"Built a {len(docs)}-document matrix, but core comparability fields are largely unreported; "
                   "quantitative synthesis is withheld.")
    else:
        status = "ok"
        summary = (f"Compared {len(docs)} documents across {len(fields)} fields; "
                   f"{coverage['comparable_pairs']}/{coverage['total_pairs']} pairs comparable; "
                   f"{len(conflicts)} direction conflict(s) retained; no pooling across unlike conditions.")

    builder.result.update({
        "status": status, "summary": summary,
        "documents": docs,
        "document_count": len(docs),
        "fields": fields,
        "matrix": matrix,
        "comparability": {"dimensions": dims, "pairs": pairs, "comparable_groups": groups,
                          "pooling": "not_attempted",
                          "pooling_reason": "effect definitions/uncertainty are not aligned; no unlike dataset or dye is pooled"},
        "agreements": agreements,
        "conflicts": conflicts,
        "synthesis_inferences": inferences,
        "source_findings": [{"source_document_id": d["source_document_id"], "field": f,
                             "value": matrix[f][d["source_document_id"]].get("value"),
                             "quote": matrix[f][d["source_document_id"]].get("quote"),
                             "paragraph_id": matrix[f][d["source_document_id"]].get("paragraph_id"),
                             "page": matrix[f][d["source_document_id"]].get("page")}
                            for d in docs for f in fields if (matrix[f].get(d["source_document_id"]) or {}).get("quote")],
        "coverage": coverage,
        "overrides_accepted": accepted,
        "overrides_rejected": rejected,
        "counts": {"documents": len(docs), "fields": len(fields),
                   "cells": len(docs) * len(fields),
                   "reported_cells": sum(reported.values()),
                   "conflicts": len(conflicts), "inferences": len(inferences),
                   "accepted_overrides": len(accepted), "rejected_overrides": len(rejected)},
        "task_notes": task[:1500] if task else None,
    })

    for f in fields:
        for d in docs:
            cell = matrix[f][d["source_document_id"]]
            if cell.get("quote"):
                builder.add_evidence(f"{d['source_document_id']} / {f}", str(d.get("path") or d["source_document_id"]),
                                     f"{cell.get('paragraph_id')}; p.{cell.get('page')}; span={cell.get('char_span')}",
                                     quote=cell["quote"][:300])
    for p in pairs:
        if not p["comparable"]:
            builder.add_uncertainty(f"{p['a']} vs {p['b']} not comparable: {'; '.join(p['reasons']) or 'unknown dimensions'}")
    if single:
        builder.add_uncertainty("single-paper input: no cross-document agreement, conflict or comparability claim")
    if rejected:
        builder.add_uncertainty(f"{len(rejected)} matrix override(s) rejected for missing/incorrect quotes")
    builder.add_uncertainty("Field extraction is keyword/sentence-based; the agent should confirm cells before quantitative use")
    builder.add_missing("quantitative pooling is not attempted; effect sizes and uncertainty are not harmonized")
    if coverage["cell_coverage"] < 0.5:
        builder.add_missing("more than half of matrix cells are unreported")

    rc.apply_contract(builder, case.get("output_contract"), CONTRACT_ALIASES)
    builder.add_change("compare_complete", f"{len(docs)} documents")
    rc.dump_json(builder.result, out_dir / "result.json")
    for name in write_artifacts(builder.result, out_dir):
        builder.add_artifact(name, "comparison")
    rc.dump_json(builder.result, out_dir / "result.json")
    print(f"{status.upper()} -> {out_dir / 'result.json'} ({len(docs)} docs, {len(conflicts)} conflicts)")
    return 0


CONTRACT_ALIASES = {
    "matrix": "matrix", "comparison_matrix": "matrix", "comparability": "comparability",
    "agreements": "agreements", "conflicts": "conflicts", "coverage": "coverage",
    "synthesis": "synthesis_inferences", "inferences": "synthesis_inferences",
    "documents": "documents", "fields": "fields", "source_findings": "source_findings",
}


if __name__ == "__main__":
    sys.exit(main())
