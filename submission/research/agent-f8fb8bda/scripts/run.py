#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deep research synthesis over a finite evidence snapshot.

Decomposes a question into sub-questions, maps evidence, separates findings
from inference, reports coverage/contradictions/gaps, and gives every claim a
confidence with an explicit basis.  No citation is invented.

Usage:
    python run.py --input /input/case.json --task /input/task.md --out /app/output
    python run.py ... --claims /app/work/synthesis.json --stage finalize
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import skillkit as K  # noqa: E402

CHALLENGE_ID = "agent-f8fb8bda"
DESIGN_WEIGHT = {
    "systematic_review": 0.9, "meta_analysis": 0.9, "rct": 0.9,
    "cohort": 0.75, "field_experiment": 0.75, "experiment": 0.7,
    "incubation": 0.55, "in_vitro": 0.45, "model": 0.4, "review": 0.6,
    "unknown": 0.5,
}
POS_CUES = r"increas|higher|positive|enhanc|improv|greater|升高|增加|提高|正相关"
NEG_CUES = r"decreas|lower|negative|reduc|declin|降低|减少|负相关"
NULL_CUES = r"no significant|no effect|no change|not significant|unchanged|did not|无显著|没有显著|无变化"
MIXED_CUES = r"mixed|inconsistent|varies|heterogen|不一致|混合"


def load_papers(case, input_dir):
    records = K.as_records(case, ("papers", "evidence", "records", "studies",
                                  "documents", "corpus", "sources"))
    papers = []
    for i, rec in enumerate(records):
        pid = str(K.first_value(rec, ("paper_id", "id", "study_id", "doi")) or f"P{i + 1:03d}")
        path_value = K.first_value(rec, ("path", "file", "full_text", "source_path"))
        text = K.first_value(rec, ("text", "abstract", "summary", "content")) or ""
        resolved = None
        if path_value:
            candidate = Path(str(path_value))
            if not candidate.is_absolute():
                candidate = input_dir / str(path_value).replace("\\", "/")
            if candidate.exists():
                info = K.extract_text(candidate)
                text = info.get("text") or text
                resolved = K.relative_posix(candidate, input_dir)
        papers.append({
            "paper_id": pid,
            "title": str(K.first_value(rec, ("title", "paper_title", "name")) or pid),
            "authors": K.first_value(rec, ("authors", "author")),
            "year": int(re.search(r"(19|20)\d{2}", str(K.first_value(rec, ("year", "publication_year")) or "")) .group(0))
            if re.search(r"(19|20)\d{2}", str(K.first_value(rec, ("year", "publication_year")) or "")) else None,
            "doi": K.first_value(rec, ("doi", "DOI")),
            "venue": K.first_value(rec, ("venue", "journal", "publication")),
            "design": str(K.first_value(rec, ("design", "study_design", "type")) or "unknown").lower().replace(" ", "_"),
            "text": text,
            "path": resolved,
            "findings_raw": rec.get("findings") if isinstance(rec.get("findings"), list) else [],
            "limitations": K.first_value(rec, ("limitations", "limitation")),
        })
    return papers


def classify_direction(text):
    low = text.lower()
    if re.search(NULL_CUES, low):
        return "no_effect"
    if re.search(MIXED_CUES, low):
        return "mixed"
    pos, neg = bool(re.search(POS_CUES, low)), bool(re.search(NEG_CUES, low))
    if pos and not neg:
        return "increase"
    if neg and not pos:
        return "decrease"
    if pos and neg:
        return "mixed"
    return "unclear"


def extract_evidence(papers):
    evidence = []
    for paper in papers:
        blocks = K.segment_document(paper["text"], paper["paper_id"], paper["title"]) if paper["text"] else []
        locators = {b["locator"]: b for b in blocks}
        used = []
        for raw in paper["findings_raw"]:
            if not isinstance(raw, dict):
                continue
            quote = K.norm_ws(str(raw.get("quote") or raw.get("text") or raw.get("claim") or ""))
            if not quote:
                continue
            loc = str(raw.get("locator") or "")
            block = locators.get(loc)
            if block is None:
                found_loc, found_block = K.locate_quote(blocks, quote, paper["paper_id"])
                if found_block:
                    loc, block = found_loc, found_block
            if block is None or K.norm_ws(quote) not in K.norm_ws(block["text"]):
                # Do not include an unverified claim/quote.
                evidence.append({
                    "evidence_id": f"EV{len(evidence) + 1:03d}",
                    "paper_id": paper["paper_id"], "quote": quote, "locator": loc or None,
                    "verified": False, "reason": "quote not found verbatim in the supplied text",
                    "kind": "unverified", "direction": classify_direction(quote),
                    "sub_question_id": raw.get("sub_question_id") or raw.get("sq"),
                })
                continue
            if loc in used:
                continue
            used.append(loc)
            evidence.append({
                "evidence_id": f"EV{len(evidence) + 1:03d}",
                "paper_id": paper["paper_id"], "quote": quote, "locator": loc,
                "verified": True, "kind": str(raw.get("kind") or "finding").lower(),
                "direction": str(raw.get("direction") or classify_direction(quote)).lower(),
                "sub_question_id": raw.get("sub_question_id") or raw.get("sq"),
                "outcome": raw.get("outcome"),
                "value": raw.get("value"),
            })
        if paper["findings_raw"]:
            continue
        # Extract result-like sentences from the abstract.
        for block in blocks:
            if block["section"].lower() not in ("abstract", "results", "findings", "body"):
                continue
            text = block["text"]
            if re.search(r"\b(p\s*[<>=]|%\b|increas|decreas|no significant|associated|"
                         r"higher|lower|effect|增加|降低|显著)", text, re.I):
                evidence.append({
                    "evidence_id": f"EV{len(evidence) + 1:03d}",
                    "paper_id": paper["paper_id"], "quote": text, "locator": block["locator"],
                    "verified": True, "kind": "finding",
                    "direction": classify_direction(text), "sub_question_id": None,
                    "outcome": None, "value": None,
                })
                break
    return evidence


def default_sub_questions(question, papers):
    q = question.strip().rstrip("?.")
    templates = [
        ("SQ1", f"What is the reported effect or answer for: {q}?"),
        ("SQ2", "Which populations, systems or contexts are covered by the evidence?"),
        ("SQ3", "Which methods and study designs support the answer?"),
        ("SQ4", "Do the findings agree, or are there contradictory results?"),
        ("SQ5", f"What remains unresolved about: {q}?"),
    ]
    return [{"sub_question_id": sid, "question": text, "source": "template",
             "depends_on": []} for sid, text in templates]


def load_sub_questions(case, question, papers):
    raw = case.get("sub_questions")
    if isinstance(raw, list) and raw:
        out = []
        for i, item in enumerate(raw):
            if isinstance(item, str):
                out.append({"sub_question_id": f"SQ{i + 1}", "question": item})
            elif isinstance(item, dict):
                out.append({
                    "sub_question_id": str(item.get("sub_question_id") or item.get("id") or f"SQ{i + 1}"),
                    "question": str(item.get("question") or item.get("text") or ""),
                    "depends_on": item.get("depends_on") or [],
                    "source": "case",
                })
        return [s for s in out if s["question"]]
    return default_sub_questions(question, papers)


def map_evidence(sub_questions, evidence, papers):
    paper_title = {p["paper_id"]: p["title"] for p in papers}
    for ev in evidence:
        if not ev.get("verified"):
            ev["sub_question_id"] = ev.get("sub_question_id") or None
            continue
        explicit = ev.get("sub_question_id")
        if explicit and any(s["sub_question_id"] == explicit for s in sub_questions):
            ev["mapping"] = "explicit"
            continue
        text = ev["quote"] + " " + paper_title.get(ev["paper_id"], "")
        best = None
        for sq in sub_questions:
            q_terms = set(K.tokenize(sq["question"]))
            if not q_terms:
                continue
            score = len(q_terms & set(K.tokenize(text))) / len(q_terms)
            if best is None or score > best[0]:
                best = (score, sq["sub_question_id"])
        if best and best[0] >= 0.16:
            ev["sub_question_id"] = best[1]
            ev["mapping"] = f"lexical:{best[0]:.2f}"
        else:
            ev["sub_question_id"] = None
            ev["mapping"] = "unmapped"
    return evidence


def contradiction_pairs(evidence):
    pairs = []
    by_sq = defaultdict(list)
    for ev in evidence:
        if ev.get("verified") and ev.get("sub_question_id"):
            by_sq[ev["sub_question_id"]].append(ev)
    for sq, items in by_sq.items():
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                a, b = items[i], items[j]
                if a["paper_id"] == b["paper_id"]:
                    continue
                if a.get("outcome") and b.get("outcome") and \
                        K.norm_key(a["outcome"]) != K.norm_key(b["outcome"]):
                    continue
                da, db = a.get("direction"), b.get("direction")
                opposite = {da, db} == {"increase", "decrease"} or \
                    ("no_effect" in (da, db) and "increase" in (da, db)) or \
                    ("no_effect" in (da, db) and "decrease" in (da, db))
                if not opposite:
                    continue
                overlap = K.jaccard(K.tokenize(a["quote"]), K.tokenize(b["quote"]))
                pairs.append({
                    "contradiction_id": f"CT{len(pairs) + 1:03d}",
                    "sub_question_id": sq,
                    "evidence_ids": [a["evidence_id"], b["evidence_id"]],
                    "paper_ids": [a["paper_id"], b["paper_id"]],
                    "directions": [da, db],
                    "term_overlap": round(overlap, 3),
                    "resolution": "unresolved",
                    "note": "Both results are reported; the snapshot does not explain the difference.",
                })
    return pairs


def build_claims(sub_questions, evidence, papers, contradictions):
    claims = []
    paper_by_id = {p["paper_id"]: p for p in papers}
    for sq in sub_questions:
        items = [e for e in evidence if e.get("verified") and e.get("sub_question_id") == sq["sub_question_id"]]
        if not items:
            claims.append({
                "claim_id": f"CL{len(claims) + 1:03d}",
                "sub_question_id": sq["sub_question_id"],
                "type": "gap",
                "text": f"The supplied snapshot contains no verified evidence for sub-question "
                        f"{sq['sub_question_id']}: {sq['question']} This is a corpus gap, not proof "
                        f"that no research exists.",
                "evidence_ids": [],
                "paper_ids": [],
                "confidence": 0.20,
                "confidence_basis": ["0.20 base for a corpus gap", "no verified evidence mapped"],
            })
            continue
        # One finding claim per paper (strongest first by design/year).
        strongest = sorted(items, key=lambda e: (-DESIGN_WEIGHT.get(
            paper_by_id.get(e["paper_id"], {}).get("design", "unknown"), 0.5),
            -(paper_by_id.get(e["paper_id"], {}).get("year") or 0), e["evidence_id"]))[:3]
        for ev in strongest:
            paper = paper_by_id.get(ev["paper_id"], {})
            claims.append({
                "claim_id": f"CL{len(claims) + 1:03d}",
                "sub_question_id": sq["sub_question_id"],
                "type": "finding",
                "text": f"{paper.get('title', ev['paper_id'])} reports: {ev['quote']}",
                "evidence_ids": [ev["evidence_id"]],
                "paper_ids": [ev["paper_id"]],
                "confidence": round(min(0.90, 0.35 + 0.10 * min(len(items), 4) +
                                        (0.10 if paper.get("design") in
                                         ("systematic_review", "meta_analysis", "rct") else 0.0)), 2),
                "confidence_basis": [
                    f"{len(items)} verified evidence item(s) for {sq['sub_question_id']}",
                    f"design={paper.get('design', 'unknown')}",
                    "direct quote from the supplied text",
                ],
            })
        # A cross-study inference, explicitly labelled.
        directions = Counter(e["direction"] for e in items)
        consistent = len(directions) == 1
        claims.append({
            "claim_id": f"CL{len(claims) + 1:03d}",
            "sub_question_id": sq["sub_question_id"],
            "type": "inference",
            "text": (f"Across {len({e['paper_id'] for e in items})} paper(s) and {len(items)} "
                     f"verified evidence item(s), the reported directions are "
                     f"{dict(directions)}. " +
                     ("The snapshot is consistent on direction, but consistency is not proof of "
                      "causality or of field-wide agreement." if consistent else
                      "The snapshot is not consistent; the disagreement is retained rather than averaged.")),
            "evidence_ids": [e["evidence_id"] for e in items],
            "paper_ids": sorted({e["paper_id"] for e in items}),
            "confidence": round(min(0.85, 0.30 + 0.06 * min(len(items), 6) +
                                    (0.10 if consistent else 0.0)), 2),
            "confidence_basis": [
                f"{len(items)} evidence item(s) across {len({e['paper_id'] for e in items})} paper(s)",
                "direction counted from quoted text",
                "inference, not a direct finding",
            ],
        })
    # Contradiction claims.
    for ct in contradictions:
        claims.append({
            "claim_id": f"CL{len(claims) + 1:03d}",
            "sub_question_id": ct["sub_question_id"],
            "type": "contradiction",
            "text": f"Contradictory directions ({ct['directions'][0]} vs {ct['directions'][1]}) "
                    f"are reported for {ct['sub_question_id']}; no resolution is possible from the snapshot alone.",
            "evidence_ids": ct["evidence_ids"],
            "paper_ids": ct["paper_ids"],
            "confidence": 0.85,
            "confidence_basis": ["two verified quotes with opposite direction cues",
                                  "term overlap %.2f" % ct["term_overlap"]],
        })
    return claims


def coverage_matrix(sub_questions, evidence, papers):
    rows = []
    for sq in sub_questions:
        items = [e for e in evidence if e.get("verified") and e.get("sub_question_id") == sq["sub_question_id"]]
        pids = sorted({e["paper_id"] for e in items})
        if not items:
            status = "gap"
        elif len(pids) >= 2:
            status = "covered"
        else:
            status = "partial"
        rows.append({
            "sub_question_id": sq["sub_question_id"],
            "question": sq["question"],
            "papers": len(pids),
            "paper_ids": pids,
            "evidence_items": len(items),
            "status": status,
            "note": "No verified evidence in the snapshot" if status == "gap" else
                    ("Single evidence item; thin coverage" if status == "partial" else ""),
        })
    return rows


def validate_agent_claims(claims, evidence_by_id, result):
    accepted = []
    for claim in claims if isinstance(claims, list) else []:
        if not isinstance(claim, dict):
            continue
        eids = [str(x) for x in claim.get("evidence_ids") or []]
        if not eids:
            result["uncertainty"].append(f"claim {claim.get('claim_id')}: no evidence ids; rejected")
            continue
        bad = [e for e in eids if e not in evidence_by_id]
        if bad:
            result["uncertainty"].append(f"claim {claim.get('claim_id')}: unknown evidence {bad}; rejected")
            continue
        text = str(claim.get("text") or "").strip()
        if not text:
            result["uncertainty"].append("empty agent claim rejected")
            continue
        accepted.append({
            "claim_id": str(claim.get("claim_id") or f"AC{len(accepted) + 1:03d}"),
            "sub_question_id": claim.get("sub_question_id"),
            "type": claim.get("type") if claim.get("type") in ("finding", "inference", "gap", "contradiction") else "inference",
            "text": text,
            "evidence_ids": eids,
            "paper_ids": sorted({evidence_by_id[e]["paper_id"] for e in eids}),
            "confidence": float(claim.get("confidence") or 0.5),
            "confidence_basis": claim.get("confidence_basis") or ["agent claim; evidence verified"],
            "judged_by": "agent",
        })
    return accepted


def main(argv=None):
    parser = argparse.ArgumentParser(description="Deep research evidence synthesis")
    parser.add_argument("--input", default="/input/case.json")
    parser.add_argument("--task", default="/input/task.md")
    parser.add_argument("--out", default="/app/output")
    parser.add_argument("--stage", default="prepare", choices=("prepare", "finalize"))
    parser.add_argument("--claims", default="")
    args = parser.parse_args(argv)

    case_path = Path(args.input)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    case, err = K.load_case(case_path)
    case_id = K.get_case_id(case) if case else "unknown"
    if err:
        K.error_result(out_dir, case, case_id, CHALLENGE_ID, err)
        print(err)
        return 2
    input_dir = case_path.parent
    question = str(K.first_value(case, ("research_question", "question", "topic", "aim")) or "").strip()
    papers = load_papers(case, input_dir)
    result = K.result_skeleton(case_id, CHALLENGE_ID, K.get_contract(case))

    if not question and not papers:
        result["status"] = "empty"
        result["summary"] = "No research question and no papers were supplied."
        result["counts"] = {"papers": 0, "sub_questions": 0}
        K.finalize(result, out_dir, case, input_dir, summary=result["summary"])
        return 0
    if not question:
        question = "Synthesis of the supplied evidence snapshot"

    sub_questions = load_sub_questions(case, question, papers)
    evidence = extract_evidence(papers)
    evidence = map_evidence(sub_questions, evidence, papers)
    contradictions = contradiction_pairs(evidence)
    claims = build_claims(sub_questions, evidence, papers, contradictions)
    coverage = coverage_matrix(sub_questions, evidence, papers)

    if args.claims and Path(args.claims).exists():
        payload, cerr = K.read_json_arg(args.claims)
        if cerr:
            result["uncertainty"].append(cerr)
        elif isinstance(payload, dict):
            agent_claims = validate_agent_claims(payload.get("claims"), 
                                                 {e["evidence_id"]: e for e in evidence}, result)
            if agent_claims:
                affected = {c.get("sub_question_id") for c in agent_claims}
                claims = [c for c in claims if c.get("sub_question_id") not in affected] + agent_claims

    # Evidence table / claims table.
    evidence_by_id = {e["evidence_id"]: e for e in evidence}
    for claim in claims:
        claim["evidence"] = [{
            "evidence_id": eid,
            "paper_id": evidence_by_id[eid]["paper_id"],
            "quote": evidence_by_id[eid]["quote"],
            "locator": evidence_by_id[eid]["locator"],
            "direction": evidence_by_id[eid]["direction"],
        } for eid in claim["evidence_ids"] if eid in evidence_by_id]

    evidence_rows = [{
        "evidence_id": e["evidence_id"], "paper_id": e["paper_id"],
        "sub_question_id": e.get("sub_question_id"),
        "quote": e["quote"], "locator": e.get("locator"),
        "direction": e.get("direction"), "kind": e.get("kind"),
        "verified": e.get("verified"), "mapping": e.get("mapping"),
    } for e in evidence]
    K.write_csv(out_dir / "evidence.csv", evidence_rows,
                ["evidence_id", "paper_id", "sub_question_id", "quote", "locator",
                 "direction", "kind", "verified", "mapping"])

    claim_rows = [{
        "claim_id": c["claim_id"], "sub_question_id": c["sub_question_id"],
        "type": c["type"], "text": c["text"],
        "paper_ids": c["paper_ids"], "evidence_ids": c["evidence_ids"],
        "confidence": c["confidence"],
        "confidence_basis": c["confidence_basis"],
    } for c in claims]
    K.write_csv(out_dir / "claims.csv", claim_rows,
                ["claim_id", "sub_question_id", "type", "text", "paper_ids",
                 "evidence_ids", "confidence", "confidence_basis"])
    K.write_csv(out_dir / "coverage.csv", coverage,
                ["sub_question_id", "question", "papers", "paper_ids",
                 "evidence_items", "status", "note"])

    decomposition = {
        "research_question": question,
        "sub_questions": sub_questions,
        "source": "case" if case.get("sub_questions") else "template",
        "note": "Template sub-questions are a deterministic decomposition aid, not a claim.",
    }
    K.write_json(out_dir / "decomposition.json", decomposition)

    lines = [f"# Evidence synthesis — {case_id}", "",
             f"**Question.** {question}", "",
             "## Decomposition", "",
             K.md_table(sub_questions, ["sub_question_id", "question", "depends_on"],
                        ["ID", "Sub-question", "Depends on"]), "",
             "## Coverage", "",
             K.md_table(coverage, ["sub_question_id", "papers", "evidence_items", "status", "note"],
                        ["ID", "Papers", "Evidence", "Status", "Note"]), "",
             "## Findings, inference and gaps", ""]
    for claim in claims:
        lines.append(f"### {claim['claim_id']} · {claim['sub_question_id']} · `{claim['type']}`")
        lines.append("")
        lines.append(claim["text"])
        lines.append("")
        lines.append(f"Confidence: {claim['confidence']} — " + "; ".join(claim["confidence_basis"]))
        if claim.get("evidence"):
            lines.append("")
            lines.append(K.md_table(claim["evidence"],
                                    ["evidence_id", "paper_id", "locator", "quote", "direction"],
                                    ["Evidence", "Paper", "Locator", "Quote", "Direction"]))
        lines.append("")
    lines += ["## Contradictions", ""]
    if contradictions:
        lines.append(K.md_table(contradictions, ["contradiction_id", "sub_question_id",
                                                 "paper_ids", "directions", "term_overlap",
                                                 "resolution"],
                                ["ID", "Sub-question", "Papers", "Directions", "Overlap", "Status"]))
    else:
        lines.append("No contradictory directions were detected among mapped evidence.")
    lines += ["", "## Limits", "",
              "- This is a finite snapshot, not a systematic search of the field.",
              "- Claims are either quoted findings or explicitly labelled inference.",
              "- A gap means no verified evidence in this snapshot, not that no research exists.",
              "- Confidence is an evidence-weight heuristic, not a probability of truth."]
    K.write_text(out_dir / "synthesis.md", "\n".join(lines))

    gaps = [row["sub_question_id"] for row in coverage if row["status"] == "gap"]
    partial = [row["sub_question_id"] for row in coverage if row["status"] == "partial"]
    unverified = [e["evidence_id"] for e in evidence if not e.get("verified")]
    unmapped = [e["evidence_id"] for e in evidence if e.get("mapping") == "unmapped"]
    status = "ok"
    if gaps or partial or unverified or unmapped:
        status = "partial"

    counts = {
        "papers": len(papers),
        "sub_questions": len(sub_questions),
        "evidence_items": len(evidence),
        "verified_evidence": sum(1 for e in evidence if e.get("verified")),
        "unverified_evidence": len(unverified),
        "unmapped_evidence": len(unmapped),
        "claims": len(claims),
        "findings": sum(1 for c in claims if c["type"] == "finding"),
        "inferences": sum(1 for c in claims if c["type"] == "inference"),
        "gaps": len(gaps),
        "contradictions": len(contradictions),
        "coverage": {row["sub_question_id"]: row["status"] for row in coverage},
    }
    result.update({
        "status": status,
        "research_question": question,
        "sub_questions": sub_questions,
        "papers": [{k: v for k, v in p.items() if k not in ("text", "findings_raw")} for p in papers],
        "evidence_items": evidence_rows,
        "claims": claims,
        "coverage": coverage,
        "contradictions": contradictions,
        "gaps": gaps,
        "counts": counts,
        "outputs": {"synthesis": "synthesis.md", "evidence": "evidence.csv",
                    "claims": "claims.csv", "coverage": "coverage.csv",
                    "decomposition": "decomposition.json"},
    })
    if gaps:
        result["uncertainty"].append(f"Corpus gaps (no verified evidence) for {gaps}; this is not a field-wide gap.")
    if partial:
        result["uncertainty"].append(f"Thin coverage (single evidence item) for {partial}.")
    if contradictions:
        result["uncertainty"].append(
            f"{len(contradictions)} unresolved contradiction(s): "
            f"{[c['contradiction_id'] for c in contradictions]}")
    if unverified:
        result["uncertainty"].append(
            f"{len(unverified)} supplied quote(s) could not be verified against the text and were excluded from claims: {unverified}")
    if unmapped:
        result["uncertainty"].append(f"{len(unmapped)} evidence item(s) could not be mapped to a sub-question: {unmapped}")
    result["summary"] = (
        f"Decomposed the question into {len(sub_questions)} sub-questions; mapped "
        f"{sum(1 for e in evidence if e.get('verified'))}/{len(evidence)} verified evidence "
        f"items from {len(papers)} papers; produced {len(claims)} claims "
        f"({counts['findings']} findings, {counts['inferences']} inferences, "
        f"{len(gaps)} gaps) with {len(contradictions)} contradiction(s).")
    if args.stage == "finalize":
        K.add_change(result, "finalize with agent claims" if args.claims else "finalize")

    result["evidence"] = [
        {"claim": f"{counts['verified_evidence']} verified evidence items",
         "source": "evidence.csv", "locator": "rows evidence_id=EV###"},
        {"claim": f"{counts['claims']} claims with confidence basis",
         "source": "claims.csv", "locator": "rows claim_id=CL###"},
        {"claim": f"{len(gaps)} corpus gaps reported",
         "source": "coverage.csv", "locator": "status=gap"},
    ]

    K.finalize(result, out_dir, case, input_dir,
               artifacts=[(out_dir / "synthesis.md", "report"),
                          (out_dir / "evidence.csv", "evidence"),
                          (out_dir / "claims.csv", "claims"),
                          (out_dir / "coverage.csv", "coverage"),
                          (out_dir / "decomposition.json", "decomposition")],
               summary=result["summary"],
               alias_map={"synthesis": "claims", "evidence_table": "evidence_items",
                          "coverage": "coverage", "decomposition": "sub_questions",
                          "contradictions": "contradictions", "gaps": "gaps"})
    print(json.dumps({"status": status, "papers": len(papers),
                      "claims": len(claims), "gaps": len(gaps),
                      "contradictions": len(contradictions), "out": str(out_dir)},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
