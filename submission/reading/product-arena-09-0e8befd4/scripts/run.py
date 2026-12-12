#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build evidence-bound nanopublications from research-paper claims.

Each assertion is a single subject-predicate-object statement tied to an exact
quote, page/paragraph/char-span locator and source metadata. The export is
JSON-LD plus a documented flattened schema. Agent-supplied assertions are
accepted only if their quote is found verbatim in the declared paragraph.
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

CHALLENGE_ID = "product-arena-09-0e8befd4"
VERSION = "1.0.0"
RELATIONS = {
    "increases": ["increase", "increases", "increased", "higher", "improve", "improves", "improved",
                  "promote", "promotes", "promoted", "enhance", "enhances", "enhanced"],
    "decreases": ["decrease", "decreases", "decreased", "lower", "lowers", "lowered", "reduce", "reduces",
                  "reduced", "inhibit", "inhibits", "inhibited", "suppress", "suppresses"],
    "associated_with": ["associated with", "correlated with", "correlates with", "related to", "linked to"],
    "causes": ["cause", "causes", "caused", "leads to", "led to", "results in", "resulted in"],
    "no_effect": ["no significant", "not significant", "no change", "did not change", "unchanged",
                  "no effect", "comparable"],
    "measured_as": ["measured as", "quantified as", "expressed as", "defined as"],
    "part_of": ["part of", "component of", "belongs to"],
    "reports": ["reports", "reported", "shows", "showed", "found", "observed"],
}
REL_LOOKUP = {p: rel for rel, ps in RELATIONS.items() for p in ps}
HEDGES = re.compile(r"\b(may|might|could|suggest\w*|appear\w*|likely|possibly|potential\w*|associated with|correlat\w*)\b", re.I)
CAUSAL = {"causes", "increases", "decreases", "inhibits", "promotes"}
OVERBROAD = re.compile(r"\b(all|every|always|never|none|universally|completely|entirely)\b", re.I)
NEGATION = re.compile(r"\b(no|not|never|none|neither|nor|without|failed to|did not|does not)\b", re.I)
NUMBER_RE = re.compile(r"(?<![\w.])[-+\u2212]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?")
CLAIM_HINT = re.compile(r"\b(increas\w*|decreas\w*|higher|lower|improv\w*|reduc\w*|promot\w*|inhibit\w*|"
                        r"associat\w*|correlat\w*|cause\w*|lead\w*|result\w*|no significant|not significant|"
                        r"unchanged|no effect|suggest\w*|show\w*|found|observ\w*|report\w*|enhanc\w*|"
                        r"suppress\w*|measured as|defined as)\b", re.I)


def source_metadata(case, input_dir):
    meta = {}
    for key in ("source_id", "doi", "title", "authors", "year", "license", "version", "url"):
        if case.get(key) is not None:
            meta[key] = case[key]
    for mf in ("corpus-manifest.json", "manifest.json"):
        p = Path(input_dir) / mf
        if p.exists():
            obj = rc.load_json(p, {})
            if isinstance(obj, dict):
                for key in ("source_id", "doi", "title", "authors", "year", "license", "version", "url"):
                    if obj.get(key) is not None and key not in meta:
                        meta[key] = obj[key]
                if isinstance(obj.get("documents"), list) and obj["documents"]:
                    d = obj["documents"][0]
                    for key in ("source_id", "doi", "title", "authors", "year", "license", "version", "url"):
                        if d.get(key) is not None and key not in meta:
                            meta[key] = d[key]
    return meta


def collect_paragraphs(case, input_dir):
    paras = []
    pdfs = sorted(Path(input_dir).rglob("*.pdf"))
    for p in pdfs:
        try:
            pdf = rc.extract_pdf(p)
        except Exception:
            continue
        for page in pdf.pages:
            blocks = [b for b in page.blocks if b.kind == "text" and b.text.strip()]
            for j, b in enumerate(rc.order_blocks(blocks, page.width, page.height), 1):
                for k, sent in enumerate(rc.split_sentences(b.text)):
                    paras.append({"paragraph_id": f"p{page.number:03d}-b{j:03d}", "sentence_index": k,
                                  "text": rc.norm_ws(sent[2]), "raw_block": rc.norm_ws(b.text),
                                  "page": page.number, "bbox": rc.bbox_round(b.bbox),
                                  "source": str(p), "char_span": [sent[0], sent[1]]})
    for p in sorted(Path(input_dir).rglob("*")):
        if p.suffix.lower() not in (".txt", ".md", ".json"):
            if p.suffix.lower() not in (".xml",):
                continue
        if p.name.lower() in ("case.json", "task.md", "submission.md", "corpus-manifest.json",
                              "material.json", "primary-material.json", "secondary-material.json"):
            continue
        if p.suffix.lower() == ".json":
            obj = rc.load_json(p, None)
            if isinstance(obj, dict) and isinstance(obj.get("paragraphs"), list):
                for j, x in enumerate(obj["paragraphs"], 1):
                    if isinstance(x, dict) and x.get("text"):
                        paras.append({"paragraph_id": str(x.get("paragraph_id") or f"json-p{j:03d}"),
                                      "sentence_index": 0, "text": rc.norm_ws(x["text"]),
                                      "raw_block": rc.norm_ws(x["text"]), "page": x.get("page"),
                                      "bbox": x.get("bbox"), "source": str(p), "char_span": [0, len(x["text"])]})
            continue
        try:
            txt = rc.read_text(p)
        except Exception:
            continue
        for j, (a, b, para) in enumerate(rc.split_paragraphs(txt), 1):
            for k, sent in enumerate(rc.split_sentences(para)):
                paras.append({"paragraph_id": f"p{j:03d}", "sentence_index": k, "text": rc.norm_ws(sent[2]),
                              "raw_block": rc.norm_ws(para), "page": 1, "bbox": None,
                              "source": str(p), "char_span": [sent[0], sent[1]]})
    return paras


def split_claim(sentence):
    """Split a compound sentence into independently checkable clauses."""
    s = sentence.strip()
    parts = re.split(r";\s+|,\s+(?:and|while|whereas|but)\s+", s)
    return [p.strip(" ,;") for p in parts if len(p.strip()) >= 15]


def find_relation(text):
    low = (text or "").lower()
    best = None
    for phrase, rel in sorted(REL_LOOKUP.items(), key=lambda x: -len(x[0])):
        if re.search(r"(?<![A-Za-z])" + re.escape(phrase) + r"(?![A-Za-z])", low):
            best = rel; break
    return best or "reports"


def entity_type(label):
    low = (label or "").lower()
    if re.search(r"carbon|tio2|oxide|adsorbent|material|sample|dye|methylene|rhb|metal|nanoparticle|membrane", low):
        return "material"
    if re.search(r"efficiency|rate|capacity|yield|concentration|area|pore|temperature|ph\b|rmse|accuracy|auc", low):
        return "outcome"
    if re.search(r"adsorption|photocatalysis|degradation|oxidation|reduction|diffusion|reaction|process", low):
        return "process"
    if re.search(r"bacteria|cell|plant|animal|organism|species|strain", low):
        return "organism"
    return "unknown"


def split_entities(clause, relation):
    low = clause.lower()
    rel_phrase = None
    for phrase, rel in sorted(REL_LOOKUP.items(), key=lambda x: -len(x[0])):
        if rel == relation and re.search(r"(?<![A-Za-z])" + re.escape(phrase) + r"(?![A-Za-z])", low):
            rel_phrase = phrase; break
    if not rel_phrase:
        return "study", clause[:120]
    idx = low.find(rel_phrase)
    before = clause[:idx].strip(" ,;:")
    after = clause[idx + len(rel_phrase):].strip(" ,;:")
    # trim leading auxiliaries from object
    after = re.sub(r"^(from|to|by|with|in|on|for|at|of|the|a|an)\s+", "", after, flags=re.I)
    before = re.sub(r"^(we|this study|the authors|it)\s+", "", before, flags=re.I)
    if len(before.split()) > 12:
        before = " ".join(before.split()[-8:])
    if len(after.split()) > 18:
        after = " ".join(after.split()[:18])
    return before or "study", after or clause[:120]


def condition_of(text):
    m = re.search(r"\b(?:at|under|in|for|with)\s+([^.;]{1,80}?(?:\d+(?:\.\d+)?\s*(?:%|°C|mg/L|mM|min|h|s|pH\s*\d+(?:\.\d+)?)))", text, re.I)
    return m.group(1).strip() if m else None


def make_assertion(text, para, source, index, origin, supplied=None):
    relation = (supplied or {}).get("predicate") or (supplied or {}).get("relation") or find_relation(text)
    if relation not in RELATIONS:
        relation = "reports"
    if supplied:
        subj = supplied.get("subject")
        obj = supplied.get("object")
        if isinstance(subj, dict):
            subj = subj.get("label") or subj.get("name")
        if isinstance(obj, dict):
            obj = obj.get("label") or obj.get("name")
        subj = str(subj or "").strip()
        obj = str(obj or "").strip()
    else:
        subj, obj = split_entities(text, relation)
    quote = (supplied or {}).get("quote") or text
    return {
        "assertion_id": f"np-{index:04d}",
        "assertion": text,
        "subject": {"label": subj or None, "entity_type": entity_type(subj), "normalized_id": slug(subj)},
        "predicate": {"label": relation, "relation_id": f"rel:{relation}", "relation_uri": None},
        "object": {"label": obj or None, "entity_type": entity_type(obj), "normalized_id": slug(obj)},
        "polarity": "negative" if NEGATION.search(text) else "positive",
        "conditions": (supplied or {}).get("conditions") or condition_of(text),
        "evidence": {"quote": quote, "source_id": source.get("source_id"), "page": para.get("page"),
                     "paragraph_id": para.get("paragraph_id"), "bbox": para.get("bbox"),
                     "char_span": supplied.get("char_span") if supplied else para.get("char_span"),
                     "evidence_type": "text"},
        "source": source,
        "confidence": 0.9 if supplied else 0.5,
        "confidence_basis": "agent-supplied and quote-verified" if supplied else "heuristic sentence extraction; entity boundaries need review",
        "attribution": {"agent": "agent" if supplied else "skill-heuristic", "derived_from": "sentence"},
        "origin": origin,
        "quality": [],
        "status": "verified" if supplied else "needs_review",
    }


def slug(label):
    s = re.sub(r"[^a-z0-9]+", "-", str(label or "").lower()).strip("-")
    return f"entity:{s}" if s else None


def assess(assertion, paragraphs_by_id, source):
    flags = []
    quote = assertion["evidence"].get("quote") or ""
    pid = assertion["evidence"].get("paragraph_id")
    para = paragraphs_by_id.get(pid)
    if not quote:
        flags.append(("missing_evidence", "critical", "no quote"))
    elif not para:
        flags.append(("unknown_paragraph", "critical", f"paragraph {pid} not found"))
    elif rc.norm_ws(quote) not in rc.norm_ws(para["text"]) and rc.norm_ws(quote) not in rc.norm_ws(para.get("raw_block", "")):
        flags.append(("quote_not_found", "critical", "quote is not verbatim in the declared paragraph"))
    if not assertion["subject"].get("label") or not assertion["object"].get("label"):
        flags.append(("missing_subject_or_object", "critical", "subject/object is empty"))
    else:
        toks = [t for t in re.findall(r"[A-Za-z]{3,}", assertion["subject"]["label"].lower()) if t not in ("the", "and", "was", "were", "for", "with")]
        if toks and not any(t in quote.lower() for t in toks):
            flags.append(("subject_not_in_evidence", "critical", "subject label not found in quote"))
        toks = [t for t in re.findall(r"[A-Za-z]{3,}", assertion["object"]["label"].lower()) if t not in ("the", "and", "was", "were", "for", "with")]
        if toks and not any(t in quote.lower() for t in toks):
            flags.append(("object_not_in_evidence", "critical", "object label not found in quote"))
    if len(quote) > 500:
        flags.append(("evidence_too_long", "warning", "quote > 500 chars; not a minimal evidence span"))
    if OVERBROAD.search(quote):
        flags.append(("overbroad_claim", "warning", "universal quantifier without an explicit scope"))
    if assertion["predicate"]["label"] in CAUSAL and HEDGES.search(quote):
        flags.append(("causal_overreach", "warning", "causal/directional predicate attached to a hedged statement"))
    if assertion["predicate"]["label"] in CAUSAL and NEGATION.search(quote):
        flags.append(("negated_causal", "warning", "negated sentence with a causal predicate; check polarity"))
    nums_src = sorted(NUMBER_RE.findall(quote))
    nums_claim = sorted(NUMBER_RE.findall(assertion["assertion"]))
    if nums_claim != nums_src:
        flags.append(("numeric_mismatch", "critical", "assertion numbers differ from evidence quote"))
    if not source.get("doi") and not source.get("title"):
        flags.append(("missing_source_metadata", "warning", "no DOI/title in source"))
    if not assertion["evidence"].get("page") and not assertion["evidence"].get("paragraph_id"):
        flags.append(("missing_locator", "critical", "no page or paragraph locator"))
    if not assertion.get("conditions") and OVERBROAD.search(assertion["assertion"]):
        flags.append(("condition_missing", "warning", "broad claim without an extracted condition"))
    assertion["quality"] = [{"code": c, "severity": s, "detail": d} for c, s, d in flags]
    if any(s == "critical" for _, s, _ in flags):
        assertion["status"] = "rejected"
    elif assertion["status"] != "verified" or any(s == "warning" for _, s, _ in flags):
        assertion["status"] = "needs_review" if assertion["status"] != "rejected" else "rejected"
    else:
        assertion["status"] = "verified"
    return assertion


def load_supplied(case, work_dir):
    raw = case.get("assertions") or case.get("claims")
    if isinstance(raw, dict):
        raw = raw.get("assertions") or raw.get("claims") or []
    if not raw:
        for p in (Path(work_dir) / "assertions.json", Path(work_dir) / "nanopubs.json"):
            if p.exists():
                obj = rc.load_json(p, {})
                raw = obj.get("assertions") if isinstance(obj, dict) else obj
                if raw:
                    return raw if isinstance(raw, list) else [], str(p)
    return (raw if isinstance(raw, list) else []), ("case.json" if raw else None)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build evidence-bound nanopublications.")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--task", default="")
    args = ap.parse_args(argv)
    rc.ensure_utf8_stdout()
    input_dir, out_dir, work_dir = Path(args.input).resolve(), Path(args.out).resolve(), Path(args.work).resolve()
    explicit = None
    if input_dir.is_file() and input_dir.suffix.lower() == ".json":
        explicit = input_dir; input_dir = input_dir.parent
    out_dir.mkdir(parents=True, exist_ok=True); work_dir.mkdir(parents=True, exist_ok=True)
    case, case_path = (rc.load_json(explicit, {}) or {}, explicit) if explicit else rc.find_case(input_dir)
    builder = rc.ResultBuilder(rc.case_id_of(case), CHALLENGE_ID, case.get("output_contract"), out_dir)
    builder.add_change("start", f"nanopublication {VERSION}")
    if case_path:
        builder.add_source(case_path, "ok", "case")

    source = source_metadata(case, input_dir)
    source.setdefault("source_id", case.get("source_id") or case.get("document_id") or (Path(source.get("title") or "source").stem))
    paragraphs = collect_paragraphs(case, input_dir)
    by_id = {}
    for p in paragraphs:
        pid = p["paragraph_id"]
        if pid not in by_id or len(p.get("raw_block", "")) > len(by_id[pid].get("raw_block", "")):
            by_id[pid] = p
    supplied_raw, supplied_from = load_supplied(case, work_dir)

    supplied = []
    rejected_supplied = []
    for i, s in enumerate(supplied_raw, 1):
        if not isinstance(s, dict):
            rejected_supplied.append({"index": i, "reason": "not an object"}); continue
        pid = s.get("paragraph_id") or (s.get("evidence") or {}).get("paragraph_id")
        para = by_id.get(pid)
        quote = s.get("quote") or (s.get("evidence") or {}).get("quote")
        if not para or not quote or (rc.norm_ws(quote) not in rc.norm_ws(para["text"]) and
                                     rc.norm_ws(quote) not in rc.norm_ws(para.get("raw_block", ""))):
            rejected_supplied.append({"index": i, "assertion": s.get("assertion") or s.get("text"),
                                      "reason": "quote/paragraph not found verbatim"}); continue
        text = s.get("assertion") or s.get("text") or quote
        supplied.append((text, para, s))

    supplied_ids = set()
    assertions = []
    for i, (text, para, s) in enumerate(supplied, 1):
        a = make_assertion(text, para, source, i, "agent_supplied", s)
        a = assess(a, by_id, source)
        assertions.append(a); supplied_ids.add(a["assertion_id"])

    if not supplied:
        n = 0
        for para in paragraphs:
            if not CLAIM_HINT.search(para["text"]):
                continue
            for clause in split_claim(para["text"]):
                if not CLAIM_HINT.search(clause) or len(clause) < 20:
                    continue
                n += 1
                a = make_assertion(clause, para, source, n, "heuristic", None)
                assertions.append(assess(a, by_id, source))
                if n >= 40:
                    break
            if n >= 40:
                break

    # duplicates
    seen = {}
    for a in assertions:
        key = (a["subject"]["normalized_id"], a["predicate"]["label"], a["object"]["normalized_id"],
               a["evidence"]["quote"])
        if key in seen:
            a["quality"].append({"code": "duplicate_assertion", "severity": "warning",
                                 "detail": f"same as {seen[key]}"})
            a["status"] = "needs_review"
        else:
            seen[key] = a["assertion_id"]

    verified = [a for a in assertions if a["status"] == "verified"]
    needs = [a for a in assertions if a["status"] == "needs_review"]
    rejected = [a for a in assertions if a["status"] == "rejected"]
    quality = {"verified": len(verified), "needs_review": len(needs), "rejected": len(rejected),
               "supplied_assertions": len(supplied_raw), "accepted_supplied": len(supplied),
               "rejected_supplied": rejected_supplied,
               "by_code": {}}
    for a in assertions:
        for q in a["quality"]:
            quality["by_code"][q["code"]] = quality["by_code"].get(q["code"], 0) + 1

    if not paragraphs:
        status = "empty"
        summary = "No readable paper text was supplied; no nanopublication was created."
        builder.add_missing("paper text/PDF with a text layer")
    elif not assertions:
        status = "partial"
        summary = "No claim sentence or agent assertion was found; no nanopublication was created."
        builder.add_missing("claim sentences or agent-supplied assertions")
    elif rejected:
        status = "partial"
        summary = (f"Built {len(assertions)} assertion(s): {len(verified)} verified, {len(needs)} need review, "
                   f"{len(rejected)} rejected; corrections are listed, not silently applied.")
    elif not supplied:
        status = "partial"
        summary = (f"Built {len(assertions)} heuristic assertion(s); all quotes are verbatim but subject/object "
                   "boundaries and predicates need agent review. Supply /app/work/assertions.json for a verified export.")
    else:
        status = "ok"
        summary = f"Built {len(assertions)} evidence-bound assertion(s); all quotes verified; JSON-LD exported."

    builder.result.update({
        "status": status, "summary": summary,
        "source": source,
        "source_count": 1 if source.get("source_id") else 0,
        "paragraph_count": len(paragraphs),
        "assertions": assertions, "assertion_count": len(assertions),
        "quality": quality,
        "supplied_from": supplied_from,
        "counts": {"assertions": len(assertions), "verified": len(verified),
                   "needs_review": len(needs), "rejected": len(rejected),
                   "paragraphs": len(paragraphs)},
        "task_notes": rc.task_text(input_dir)[:1500] if rc.task_text(input_dir) else None,
    })
    for a in assertions:
        builder.add_evidence(a["assertion"][:160], a["evidence"].get("source_id") or "",
                             f"page={a['evidence'].get('page')}; paragraph={a['evidence'].get('paragraph_id')}; span={a['evidence'].get('char_span')}",
                             quote=(a["evidence"].get("quote") or "")[:300])
    if not source.get("doi"):
        builder.add_uncertainty("source DOI is not reported in the supplied metadata")
    if not source.get("authors"):
        builder.add_uncertainty("source authors are not reported in the supplied metadata")
    if not supplied:
        builder.add_uncertainty("heuristic subject/object extraction is not a semantic parser; review before reuse")
    if rejected:
        builder.add_uncertainty(f"{len(rejected)} assertion(s) rejected for missing/incorrect evidence")
    builder.add_uncertainty("Confidence is a provenance/quality score, not a probability that the claim is true")
    builder.add_uncertainty("Nanopublication IDs are local to this run; no external registry was contacted")

    rc.apply_contract(builder, case.get("output_contract"), CONTRACT_ALIASES)
    builder.add_change("extract_complete", f"{len(assertions)} assertions")
    rc.dump_json(builder.result, out_dir / "result.json")
    for name in write_artifacts(builder.result, out_dir):
        builder.add_artifact(name, "nanopublication")
    rc.dump_json(builder.result, out_dir / "result.json")
    print(f"{status.upper()} -> {out_dir / 'result.json'} ({len(assertions)} assertions, {len(verified)} verified)")
    return 0


def write_artifacts(result, out_dir):
    out = Path(out_dir)
    ctx = {
        "@context": {
            "npx": "http://www.nanopub.org/nschema#",
            "rel": "https://example.org/relation/",
            "prov": "http://www.w3.org/ns/prov#",
            "dct": "http://purl.org/dc/terms/",
            "source_id": "dct:source",
            "assertion": "npx:assertion",
            "provenance": "npx:provenance",
            "pubinfo": "npx:pubinfo",
            "subject": "npx:subject",
            "predicate": "npx:predicate",
            "object": "npx:object",
            "evidence": "npx:evidence",
            "quote": "npx:quote",
            "page": "npx:page",
            "paragraph_id": "npx:paragraphId",
            "confidence": "npx:confidence",
        }
    }
    graph = []
    for a in result["assertions"]:
        graph.append({
            "@id": f"urn:nanopub:{a['assertion_id']}",
            "@type": "npx:Nanopublication",
            "assertion": {
                "@type": "npx:Assertion",
                "subject": a["subject"],
                "predicate": a["predicate"],
                "object": a["object"],
                "polarity": a["polarity"],
                "conditions": a["conditions"],
                "text": a["assertion"],
            },
            "provenance": {
                "@type": "npx:Provenance",
                "evidence": a["evidence"],
                "source": a["source"],
                "attribution": a["attribution"],
                "confidence": a["confidence"],
                "confidence_basis": a["confidence_basis"],
            },
            "pubinfo": {"@type": "npx:PubInfo", "status": a["status"], "quality": a["quality"]},
        })
    rc.dump_json({"@context": ctx["@context"], "@graph": graph}, out / "nanopubs.jsonld")
    rows = []
    for a in result["assertions"]:
        rows.append({"assertion_id": a["assertion_id"], "assertion": a["assertion"],
                     "subject": a["subject"]["label"], "predicate": a["predicate"]["label"],
                     "object": a["object"]["label"], "polarity": a["polarity"],
                     "conditions": a["conditions"], "quote": a["evidence"]["quote"],
                     "page": a["evidence"]["page"], "paragraph_id": a["evidence"]["paragraph_id"],
                     "source_id": a["evidence"]["source_id"], "doi": a["source"].get("doi"),
                     "status": a["status"], "confidence": a["confidence"],
                     "quality_codes": ";".join(q["code"] for q in a["quality"])})
    rc.write_csv(rows, out / "assertions.csv",
                 ["assertion_id", "assertion", "subject", "predicate", "object", "polarity", "conditions",
                  "quote", "page", "paragraph_id", "source_id", "doi", "status", "confidence", "quality_codes"])
    rc.dump_json({"quality": result["quality"], "assertions": [
        {"assertion_id": a["assertion_id"], "status": a["status"], "quality": a["quality"]} for a in result["assertions"]]},
        out / "quality.json")
    q = ["# Nanopublication quality report", "", result["summary"], "",
         f"- assertions: {result['counts']['assertions']}",
         f"- verified: {result['counts']['verified']}",
         f"- needs_review: {result['counts']['needs_review']}",
         f"- rejected: {result['counts']['rejected']}", "",
         "## By code", ""]
    for k, v in sorted(result["quality"]["by_code"].items()):
        q.append(f"- `{k}`: {v}")
    q += ["", "## Assertions", ""]
    for a in result["assertions"]:
        q.append(f"### {a['assertion_id']} — {a['status']}")
        q.append(f"- text: {a['assertion']}")
        q.append(f"- SPO: `{a['subject']['label']}` — `{a['predicate']['label']}` — `{a['object']['label']}`")
        q.append(f"- evidence: p.{a['evidence'].get('page')} / {a['evidence'].get('paragraph_id')}: “{a['evidence'].get('quote', '')[:300]}”")
        for flag in a["quality"]:
            q.append(f"- {flag['severity']} `{flag['code']}`: {flag['detail']}")
        q.append("")
    q += ["## Limits", ""]
    for u in result.get("uncertainty") or []:
        q.append(f"- {u}")
    rc.write_text("\n".join(q) + "\n", out / "quality-report.md")
    return ["nanopubs.jsonld", "assertions.csv", "quality.json", "quality-report.md"]


CONTRACT_ALIASES = {
    "nanopublications": "assertions", "assertions": "assertions", "claims": "assertions",
    "quality": "quality", "evidence": "assertions", "sources": "source", "source": "source",
}


if __name__ == "__main__":
    sys.exit(main())
