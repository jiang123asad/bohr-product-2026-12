#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Scoped novelty assessment of a proposal against supplied prior work.

Decomposes the proposal into claims, compares each claim with every prior work
using lexical coverage/Jaccard plus claim type, lists shared terms and
differences, and returns a claim-level and project-level verdict.  Novelty is
relative to the supplied corpus, never global.

Usage:
    python run.py --input /input/case.json --task /input/task.md --out /app/output
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import skillkit as K  # noqa: E402

CHALLENGE_ID = "challenge-041f89c5"

TITLE_KEYS = ("title", "paper_title", "name")
ABSTRACT_KEYS = ("abstract", "summary", "text", "description")
YEAR_KEYS = ("year", "publication_year", "published_year", "date")
DOI_KEYS = ("doi", "DOI")
ID_KEYS = ("paper_id", "id", "doi", "work_id")
METHOD_KEYS = ("method", "methods", "methodology", "approach", "design")
OUTCOME_KEYS = ("outcome", "outcomes", "task", "target", "endpoint")
DATA_KEYS = ("data", "dataset", "datasets", "data_source")
CONTEXT_KEYS = ("context", "population", "site", "system", "setting")
CLAIM_KEYS = ("claims", "contributions", "findings", "key_claims", "novelty_claims")

STOP = set(K.STOPWORDS) | {
    "using", "used", "use", "based", "study", "paper", "propose", "proposed",
    "present", "presented", "develop", "developed", "introduce", "introduced",
    "show", "shown", "demonstrate", "demonstrated", "result", "results",
    "method", "methods", "approach", "novel", "new", "first", "paper",
    "across", "within", "compared", "comparison", "than", "that", "this",
    "with", "from", "into", "also", "can", "may", "our", "their", "its",
}


def stem(token):
    t = token.lower()
    if len(t) <= 3:
        return t
    for suffix, repl in (("ations", "ate"), ("ation", "ate"), ("ments", "ment"),
                         ("ment", "ment"), ("ingly", ""), ("ing", ""), ("edly", ""),
                         ("ed", ""), ("ies", "y"), ("es", ""), ("s", "")):
        if t.endswith(suffix) and len(t) - len(suffix) >= 3:
            t = t[: -len(suffix)] + repl
            break
    if t.endswith("e") and len(t) > 4:
        t = t[:-1]
    return t


def terms(text):
    out = []
    for token in K.tokenize(text or ""):
        t = token.lower()
        if len(t) < 3 or t in STOP or t.isdigit():
            continue
        out.append(stem(t))
    return out


def term_set(text):
    return set(terms(text))


def coverage(claim_terms, prior_terms):
    if not claim_terms:
        return 0.0, 0.0, []
    shared = sorted(claim_terms & prior_terms)
    cov = len(shared) / len(claim_terms)
    union = claim_terms | prior_terms
    jac = len(shared) / len(union) if union else 0.0
    return round(cov, 3), round(jac, 3), shared


def split_sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?。！？])\s+", K.norm_ws(text or "")) if s.strip()]


def claim_type(text):
    low = text.lower()
    if re.search(r"\d+(?:\.\d+)?\s*%|\bp\s*[<=]|reduc|improv|outperform|error|accuracy|f1|auc", low):
        return "performance"
    if re.search(r"validat|evaluat|benchmark|test(ed)?\b|across\s+\d+|field trial", low):
        return "validation"
    if re.search(r"develop|propos|introduc|combin|hybrid|framework|model|algorithm|pipeline", low):
        return "method"
    if re.search(r"apply|deploy|use case|scale", low):
        return "application"
    return "method"


def load_proposal(case):
    proposal = case.get("proposal") or case.get("manuscript") or case.get("submission") or {}
    if not isinstance(proposal, dict):
        proposal = {"abstract": str(proposal)}
    title = str(K.first_value(proposal, TITLE_KEYS) or case.get("title") or "")
    abstract = str(K.first_value(proposal, ABSTRACT_KEYS) or case.get("abstract") or "")
    claims_raw = K.first_value(proposal, CLAIM_KEYS)
    claims = []
    if isinstance(claims_raw, list):
        for i, item in enumerate(claims_raw):
            if isinstance(item, str):
                claims.append({"claim_id": f"C{i + 1}", "text": K.norm_ws(item)})
            elif isinstance(item, dict):
                claims.append({
                    "claim_id": str(item.get("claim_id") or item.get("id") or f"C{i + 1}"),
                    "text": K.norm_ws(str(item.get("text") or item.get("claim") or item.get("statement") or "")),
                    "declared_type": item.get("type"),
                })
    if not claims:
        sentences = split_sentences(abstract)
        cues = re.compile(r"\b(we|this (study|paper|work)|here)\b.*\b(propose|present|develop|introduce|show|demonstrate|combine|hybrid|validate|apply)\b", re.I)
        picked = [s for s in sentences if cues.search(s)]
        if not picked:
            picked = sentences[:3]
        for i, sentence in enumerate(picked[:8]):
            claims.append({"claim_id": f"C{i + 1}", "text": sentence})
    if not claims:
        claims = [{"claim_id": "C1", "text": title or abstract or "No proposal claim supplied."}]
    evidence = proposal.get("evidence") or case.get("evidence") or []
    evidence_map = {}
    if isinstance(evidence, list):
        for item in evidence:
            if isinstance(item, dict):
                cid = item.get("claim_id") or item.get("id")
                if cid:
                    evidence_map.setdefault(str(cid), []).append(item)
    for claim in claims:
        if not claim.get("declared_type"):
            claim["type"] = claim_type(claim["text"])
        else:
            claim["type"] = str(claim["declared_type"]).lower()
        claim["terms"] = sorted(term_set(claim["text"]))
        claim["evidence"] = evidence_map.get(claim["claim_id"], [])
        if claim["evidence"]:
            claim["support_status"] = "proposal_evidence_present"
        elif claim["type"] == "performance" and re.search(r"\d", claim["text"]):
            claim["support_status"] = "asserted_without_evidence"
        else:
            claim["support_status"] = "not_assessed"
    return {
        "title": K.norm_ws(title),
        "abstract": K.norm_ws(abstract),
        "claims": claims,
        "methods": proposal.get("methods") or proposal.get("method") or proposal.get("methodology"),
        "data": proposal.get("data") or proposal.get("dataset"),
        "context": proposal.get("context") or proposal.get("population") or proposal.get("site"),
        "evaluation_plan": proposal.get("evaluation_plan") or proposal.get("validation_plan"),
    }


def load_prior(case):
    raw = K.as_records(case, ("prior_work", "prior_works", "related_work", "related_works",
                              "literature", "papers", "baselines"))
    out = []
    for i, item in enumerate(raw):
        title = K.norm_ws(str(K.first_value(item, TITLE_KEYS) or ""))
        abstract = K.norm_ws(str(K.first_value(item, ABSTRACT_KEYS) or ""))
        claims_raw = K.first_value(item, CLAIM_KEYS)
        claim_texts = []
        if isinstance(claims_raw, list):
            for c in claims_raw:
                if isinstance(c, str):
                    claim_texts.append(c)
                elif isinstance(c, dict):
                    claim_texts.append(str(c.get("text") or c.get("claim") or ""))
        elif isinstance(claims_raw, str):
            claim_texts = [claims_raw]
        methods = K.first_value(item, METHOD_KEYS)
        outcomes = K.first_value(item, OUTCOME_KEYS)
        data = K.first_value(item, DATA_KEYS)
        context = K.first_value(item, CONTEXT_KEYS)
        body = " ".join([title, abstract] + claim_texts)
        out.append({
            "paper_id": str(K.first_value(item, ID_KEYS) or f"W{i + 1:03d}"),
            "title": title,
            "abstract": abstract,
            "year": K.first_value(item, YEAR_KEYS),
            "doi": K.first_value(item, DOI_KEYS),
            "venue": K.first_value(item, ("venue", "journal", "conference")),
            "claims": claim_texts,
            "methods": methods if isinstance(methods, str) else "; ".join(map(str, methods or [])),
            "outcome": outcomes if isinstance(outcomes, str) else "; ".join(map(str, outcomes or [])),
            "data": data if isinstance(data, str) else "; ".join(map(str, data or [])),
            "context": context if isinstance(context, str) else "; ".join(map(str, context or [])),
            "terms": sorted(term_set(body)),
        })
    return out


def relation_for(cov, jac, same_method):
    if cov >= 0.80 and jac >= 0.45 and same_method:
        return "identical"
    if cov >= 0.55 or jac >= 0.35:
        return "overlapping"
    if cov >= 0.30 or jac >= 0.15:
        return "related"
    return "distinct"


def method_terms(text):
    low = str(text or "").lower()
    found = set()
    for label, pattern in (
        ("random_forest", r"random forest"),
        ("process_model", r"process[- ]based|mechanistic"),
        ("hybrid", r"hybrid"),
        ("deep_learning", r"deep learning|neural network|transformer"),
        ("meta_analysis", r"meta[- ]analysis"),
        ("field_trial", r"field trial|field experiment|long[- ]term trial"),
        ("remote_sensing", r"remote sensing|satellite"),
    ):
        if re.search(pattern, low):
            found.add(label)
    return found


def compare_claim(claim, prior_works, proposal):
    comparisons = []
    claim_terms = set(claim["terms"])
    claim_methods = method_terms(claim["text"] + " " + str(proposal.get("methods") or ""))
    for work in prior_works:
        cov, jac, shared = coverage(claim_terms, set(work["terms"]))
        prior_methods = method_terms(work["title"] + " " + work["abstract"] +
                                     " " + " ".join(work["claims"]) + " " + str(work["methods"] or ""))
        same_method = bool(claim_methods & prior_methods)
        relation = relation_for(cov, jac, same_method)
        differences = []
        missing_in_prior = sorted(claim_methods - prior_methods)
        if missing_in_prior:
            differences.append("Method elements not detected in prior: " + ", ".join(missing_in_prior))
        prior_only = sorted(prior_methods - claim_methods)
        if prior_only:
            differences.append("Prior uses method elements not in the claim: " + ", ".join(prior_only))
        if cov < 0.6:
            differences.append(f"Lexical coverage of the claim by this prior is only {cov:.0%}.")
        comparisons.append({
            "paper_id": work["paper_id"],
            "title": work["title"],
            "year": work["year"],
            "doi": work["doi"],
            "coverage": cov,
            "jaccard": jac,
            "shared_terms": shared,
            "relation": relation,
            "same_method_family": same_method,
            "differences": differences,
            "prior_methods": sorted(prior_methods),
            "claim_methods": sorted(claim_methods),
        })
    comparisons.sort(key=lambda c: (-c["coverage"], -c["jaccard"], c["paper_id"]))
    best = comparisons[0] if comparisons else None
    if best is None:
        verdict = "unclear"
        reason = "No prior work was supplied; novelty cannot be assessed."
        confidence = 0.2
    elif claim["type"] == "performance":
        if claim["support_status"] == "asserted_without_evidence":
            verdict = "unclear"
            reason = ("A numeric performance claim without proposal evidence or an evaluation plan "
                      "cannot be assessed as novel; the comparison is asserted, not demonstrated.")
            confidence = 0.35
        elif best["relation"] in ("identical", "overlapping") and re.search(r"\d", claim["text"]):
            verdict = "unclear"
            reason = ("A numeric performance claim cannot be established as novel from abstracts alone; "
                      "the prior corpus does not report the same benchmark comparison.")
            confidence = 0.4
        else:
            verdict = "novel" if best["relation"] in ("related", "distinct") else "unclear"
            reason = "No prior in the corpus reports the same performance comparison."
            confidence = 0.45
    elif best["relation"] == "identical":
        verdict = "not_novel"
        reason = f"Prior {best['paper_id']} covers the claim with relation identical (coverage {best['coverage']:.0%})."
        confidence = 0.8
    elif best["relation"] == "overlapping":
        verdict = "incremental"
        reason = (f"Prior {best['paper_id']} overlaps the claim (coverage {best['coverage']:.0%}); "
                  "the claim adds or changes method/data/context elements.")
        confidence = 0.65 if best["coverage"] >= 0.65 else 0.55
    elif best["relation"] == "related":
        verdict = "novel" if len(claim_terms) >= 5 else "unclear"
        reason = (f"Closest prior {best['paper_id']} is related only (coverage {best['coverage']:.0%}); "
                  "no prior states this claim.")
        confidence = 0.55 if len(claim_terms) >= 5 else 0.4
    else:
        verdict = "novel" if len(claim_terms) >= 5 else "unclear"
        reason = "No prior in the corpus is lexically close to this claim."
        confidence = 0.5 if len(claim_terms) >= 5 else 0.35
    if len(claim_terms) < 4:
        verdict = "unclear"
        reason = "The claim is too short to compare reliably; add outcome, method and context."
        confidence = min(confidence, 0.35)
    basis = [
        f"{len(claim_terms)} content terms in the claim",
        f"{len(prior_works)} prior works in the supplied corpus",
        f"best coverage {best['coverage']:.0%}" if best else "no prior works",
        f"claim type={claim['type']}",
    ]
    return {
        "claim_id": claim["claim_id"],
        "text": claim["text"],
        "type": claim["type"],
        "support_status": claim["support_status"],
        "verdict": verdict,
        "reason": reason,
        "confidence": round(confidence, 2),
        "confidence_basis": basis,
        "closest_prior": best["paper_id"] if best else None,
        "closest_coverage": best["coverage"] if best else None,
        "comparisons": comparisons,
    }


def verdict_rank(verdict):
    return {"not_novel": 0, "incremental": 1, "unclear": 2, "novel": 3}.get(verdict, 2)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Scoped novelty assessment")
    parser.add_argument("--input", default="/input/case.json")
    parser.add_argument("--task", default="/input/task.md")
    parser.add_argument("--out", default="/app/output")
    parser.add_argument("--stage", default="prepare", choices=("prepare", "finalize"))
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
    proposal = load_proposal(case)
    prior = load_prior(case)
    result = K.result_skeleton(case_id, CHALLENGE_ID, K.get_contract(case))

    if not proposal["claims"] or not proposal["title"] and not proposal["abstract"]:
        result["status"] = "empty"
        result["summary"] = "No proposal claim was supplied; novelty cannot be assessed."
        result["counts"] = {"prior_works": len(prior), "claims": 0}
        K.finalize(result, out_dir, case, input_dir, summary=result["summary"])
        return 0
    if not prior:
        for claim in proposal["claims"]:
            claim["verdict"] = "unclear"
            claim["reason"] = "No prior work was supplied; novelty cannot be assessed."
            claim["confidence"] = 0.2
            claim["confidence_basis"] = ["no prior works in the snapshot"]
            claim["comparisons"] = []
            claim["closest_prior"] = None
            claim["closest_coverage"] = None
        assessments = proposal["claims"]
    else:
        assessments = [compare_claim(claim, prior, proposal) for claim in proposal["claims"]]

    # Project verdict.
    counts_by_verdict = {v: sum(1 for a in assessments if a["verdict"] == v)
                         for v in ("novel", "incremental", "not_novel", "unclear")}
    supported = [a for a in assessments if a["verdict"] in ("novel", "incremental", "not_novel")]
    if not supported:
        project_verdict = "unclear"
        project_confidence = 0.35
        project_reason = "No claim could be assessed against the prior-work corpus."
    elif counts_by_verdict["not_novel"] == len(assessments):
        project_verdict = "not_novel"
        project_confidence = 0.75
        project_reason = "Every assessed claim has an identical prior in the supplied corpus."
    elif counts_by_verdict["novel"] == len(assessments):
        project_verdict = "novel"
        project_confidence = 0.6 if len(prior) >= 5 else 0.45
        project_reason = "Every assessed claim is novel relative to the supplied prior-work corpus."
    else:
        project_verdict = "incremental"
        project_confidence = 0.6 if len(prior) >= 5 else 0.45
        if counts_by_verdict["novel"]:
            project_reason = ("At least one claim is novel relative to this corpus, while at least one "
                              "other claim is overlapping or identical; the contribution is incremental.")
        elif counts_by_verdict["unclear"]:
            project_reason = ("Assessed claims overlap existing work or add method/data/context elements; "
                              f"{counts_by_verdict['unclear']} unclear claim(s) prevent a stronger verdict.")
        else:
            project_reason = ("All assessed claims overlap or are identical to prior work; the contribution "
                              "is incremental at best relative to this corpus.")
    if any(a["verdict"] == "unclear" for a in assessments):
        project_confidence = min(project_confidence, 0.55)
    if len(prior) < 3:
        project_confidence = min(project_confidence, 0.4)

    # Missing evidence.
    missing = []
    for a in assessments:
        if a["support_status"] == "asserted_without_evidence":
            missing.append(f"{a['claim_id']}: numeric/performance claim has no proposal evidence or evaluation plan.")
        if a["verdict"] == "unclear" and len(a["text"].split()) < 6:
            missing.append(f"{a['claim_id']}: claim too short to compare.")
    if not prior:
        missing.append("No prior-work corpus supplied; global novelty cannot be inferred.")
    if not proposal.get("methods"):
        missing.append("Proposal methods are not described; method differences cannot be checked.")
    if not proposal.get("data"):
        missing.append("Proposal data are not described; data differences cannot be checked.")
    if not proposal.get("evaluation_plan"):
        missing.append("No evaluation/validation plan supplied for the performance claims.")
    for work in prior:
        if not work["abstract"] and not work["claims"]:
            missing.append(f"{work['paper_id']}: no abstract or claims; comparison is title-only.")

    # Output tables.
    claim_rows = []
    comp_rows = []
    for a in assessments:
        claim_rows.append({
            "claim_id": a["claim_id"], "type": a["type"], "verdict": a["verdict"],
            "confidence": a["confidence"], "closest_prior": a["closest_prior"],
            "closest_coverage": a["closest_coverage"], "support_status": a["support_status"],
            "reason": a["reason"],
        })
        for c in a["comparisons"]:
            comp_rows.append({
                "claim_id": a["claim_id"], "paper_id": c["paper_id"], "title": c["title"],
                "year": c["year"], "coverage": c["coverage"], "jaccard": c["jaccard"],
                "relation": c["relation"], "same_method_family": c["same_method_family"],
                "shared_terms": "|".join(c["shared_terms"]),
                "differences": " | ".join(c["differences"]),
            })
    prior_rows = [{
        "paper_id": w["paper_id"], "title": w["title"], "year": w["year"],
        "doi": w["doi"], "venue": w["venue"], "methods": w["methods"],
        "outcome": w["outcome"], "data": w["data"], "context": w["context"],
    } for w in prior]
    K.write_csv(out_dir / "claims.csv", claim_rows,
                ["claim_id", "type", "verdict", "confidence", "closest_prior",
                 "closest_coverage", "support_status", "reason"])
    K.write_csv(out_dir / "comparisons.csv", comp_rows,
                ["claim_id", "paper_id", "title", "year", "coverage", "jaccard",
                 "relation", "same_method_family", "shared_terms", "differences"])
    K.write_csv(out_dir / "prior_work.csv", prior_rows,
                ["paper_id", "title", "year", "doi", "venue", "methods", "outcome",
                 "data", "context"])

    scope = f"supplied prior-work corpus ({len(prior)} works)"
    verdict = {
        "project_verdict": project_verdict,
        "confidence": project_confidence,
        "reason": project_reason,
        "scope": scope,
        "global_novelty_claim": False,
        "live_search": False,
        "counts_by_verdict": counts_by_verdict,
        "claim_assessments": [
            {k: a[k] for k in ("claim_id", "text", "type", "verdict", "confidence",
                               "closest_prior", "closest_coverage", "support_status",
                               "reason", "confidence_basis")}
            for a in assessments
        ],
        "missing_evidence": missing,
    }
    K.write_json(out_dir / "verdict.json", verdict)

    lines = [f"# Scoped novelty assessment — {case_id}", "",
             f"**Proposal.** {proposal['title'] or '(untitled)'}", "",
             f"> Novelty is relative to {scope}. This is not a global novelty claim. "
             "No live search was executed.", "",
             f"## Project verdict: {project_verdict} (confidence {project_confidence:.2f})", "",
             project_reason, "",
             "## Claim assessments", ""]
    for a in assessments:
        lines.append(f"### {a['claim_id']} · {a['type']} · {a['verdict']} "
                     f"(confidence {a['confidence']:.2f})")
        lines.append("")
        lines.append(f"> {a['text']}")
        lines.append("")
        lines.append(a["reason"])
        lines.append("")
        lines.append(f"Closest prior: {a['closest_prior'] or 'none'} "
                     f"(coverage {a['closest_coverage'] if a['closest_coverage'] is not None else 'n/a'}).")
        lines.append("")
        if a["comparisons"]:
            lines.append(K.md_table(a["comparisons"][:5],
                                    ["paper_id", "year", "coverage", "jaccard", "relation"],
                                    ["Prior", "Year", "Coverage", "Jaccard", "Relation"]))
            lines.append("")
    lines += ["## Missing evidence", ""]
    lines += [f"- {m}" for m in missing] or ["- None recorded."]
    lines += ["", "## Limits", "",
              "- The prior-work corpus is finite; absence from it is not evidence of global novelty.",
              "- Lexical coverage is a screening aid, not a semantic entailment judgement.",
              "- Abstract-level comparison cannot detect every overlap; full texts are not used.",
              "- The verdict does not assess scientific quality, feasibility or ethical approval."]
    K.write_text(out_dir / "novelty.md", "\n".join(lines))

    status = "ok"
    if not prior or any(a["verdict"] == "unclear" for a in assessments) or missing:
        status = "partial"
    if not prior:
        status = "partial"

    counts = {
        "prior_works": len(prior),
        "claims": len(assessments),
        "novel": counts_by_verdict["novel"],
        "incremental": counts_by_verdict["incremental"],
        "not_novel": counts_by_verdict["not_novel"],
        "unclear": counts_by_verdict["unclear"],
        "comparisons": len(comp_rows),
        "missing_evidence": len(missing),
    }
    result.update({
        "status": status,
        "proposal": {k: proposal[k] for k in ("title", "abstract", "methods", "data",
                                               "context", "evaluation_plan")},
        "proposal_claims": [{k: c[k] for k in ("claim_id", "text", "type",
                                                "support_status")}
                            for c in proposal["claims"]],
        "prior_work": prior_rows,
        "assessments": assessments,
        "project_verdict": project_verdict,
        "project_confidence": project_confidence,
        "project_reason": project_reason,
        "scope": scope,
        "global_novelty_claim": False,
        "live_search": False,
        "counts": counts,
        "outputs": {"novelty": "novelty.md", "claims": "claims.csv",
                    "comparisons": "comparisons.csv", "prior_work": "prior_work.csv",
                    "verdict": "verdict.json"},
    })
    result["evidence"] = [
        {"claim": f"{len(assessments)} proposal claims assessed", "source": "claims.csv",
         "locator": "claim_id rows"},
        {"claim": f"{len(comp_rows)} claim-prior comparisons", "source": "comparisons.csv",
         "locator": "coverage/jaccard columns"},
        {"claim": f"project verdict {project_verdict}", "source": "verdict.json",
         "locator": "project_verdict"},
    ]
    if not prior:
        result["uncertainty"].append("No prior work supplied; novelty is undetermined, not confirmed.")
    if any(a["verdict"] == "unclear" for a in assessments):
        result["uncertainty"].append("At least one claim is unclear; see claims.csv reasons.")
    result["uncertainty"].append(
        "Novelty is scoped to the supplied prior-work corpus; no global or live-search novelty is claimed.")
    result["summary"] = (
        f"Assessed {len(assessments)} proposal claims against {len(prior)} prior works: "
        f"{counts_by_verdict['novel']} novel, {counts_by_verdict['incremental']} incremental, "
        f"{counts_by_verdict['not_novel']} not novel, {counts_by_verdict['unclear']} unclear; "
        f"project verdict={project_verdict}.")
    if args.stage == "finalize":
        K.add_change(result, "finalize")

    K.finalize(result, out_dir, case, input_dir,
               artifacts=[(out_dir / "novelty.md", "report"),
                          (out_dir / "claims.csv", "claims"),
                          (out_dir / "comparisons.csv", "comparisons"),
                          (out_dir / "prior_work.csv", "prior-work"),
                          (out_dir / "verdict.json", "verdict")],
               summary=result["summary"],
               alias_map={"novelty": "assessments", "claims": "assessments",
                          "comparisons": "assessments", "prior_work": "prior_work",
                          "verdict": "project_verdict"})
    print(json.dumps({"status": status, "claims": len(assessments),
                      "project_verdict": project_verdict, "out": str(out_dir)},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
