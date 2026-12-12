#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Citation and fact checking against a supplied manuscript and source set.

Extracts cited claims, resolves numeric/author-year/key markers, searches the
cited source for a verbatim supporting/contradicting passage, and reports
supported / partially_supported / contradicted / not_found / unverifiable with
a real quote and locator.  Also reports dangling citations, uncited references,
duplicate references and retractions.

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

CHALLENGE_ID = "challenge-cbe96f01"

TITLE_KEYS = ("title", "paper_title", "name")
ABSTRACT_KEYS = ("abstract", "summary")
TEXT_KEYS = ("fulltext", "full_text", "text", "body", "content")
YEAR_KEYS = ("year", "publication_year", "published_year", "date")
DOI_KEYS = ("doi", "DOI")
ID_KEYS = ("ref_id", "reference_id", "id", "key", "paper_id")
AUTHOR_KEYS = ("authors", "author", "first_author")
CLAIM_KEYS = ("claims", "statements", "sentences", "fact_checks")
CITATION_KEYS = ("citations", "refs", "references", "citation_ids")

STOP = set(K.STOPWORDS) | {
    "also", "may", "can", "would", "could", "show", "shows", "shown", "reported",
    "report", "reports", "study", "studies", "paper", "article", "result",
    "results", "using", "used", "use", "however", "therefore", "thus", "than",
    "that", "this", "these", "those", "with", "from", "into", "across", "all",
    "consistent", "consistently", "well", "established",
}

POS = re.compile(r"increas|higher|enhanc|improve|positive|greater|promot|"
                 r"增加|提高|促进|升高", re.I)
NEG = re.compile(r"decreas|lower|reduc|negative|declin|抑制|降低|减少", re.I)
NULL = re.compile(r"no significant|no effect|no change|did not|not associated|"
                  r"无显著|没有显著|无变化|无关", re.I)
UNIVERSAL = re.compile(r"\ball\b|\balways\b|\buniversal|every soil|所有|普遍|一致", re.I)
OUTCOME_PHRASES = ("soil organic carbon", "dissolved organic carbon",
                   "soil respiration", "leaching", "soil carbon")


def norm_term(t):
    t = t.lower()
    if len(t) <= 3:
        return t
    for suffix, repl in (("ations", "ate"), ("ation", "ate"), ("ments", "ment"),
                         ("ing", ""), ("ed", ""), ("ies", "y"), ("es", ""), ("s", "")):
        if t.endswith(suffix) and len(t) - len(suffix) >= 3:
            t = t[: -len(suffix)] + repl
            break
    return t


def terms(text, keep_numbers=True):
    out = []
    for token in K.tokenize(text or ""):
        t = token.lower()
        if keep_numbers and re.fullmatch(r"\d+(?:\.\d+)?", t):
            out.append(t)
            continue
        if len(t) < 3 or t in STOP or t.isdigit():
            continue
        out.append(norm_term(t))
    return out


def term_set(text, keep_numbers=True):
    return set(terms(text, keep_numbers))


def direction(text):
    if NULL.search(text):
        return 0
    pos = bool(POS.search(text))
    neg = bool(NEG.search(text))
    if pos and not neg:
        return 1
    if neg and not pos:
        return -1
    if pos and neg:
        return None
    return None


def numbers(text):
    return set(re.findall(r"\d+(?:\.\d+)?", text or ""))


def load_text(record, input_dir, text_keys=TEXT_KEYS):
    text = str(K.first_value(record, text_keys) or "")
    path = K.first_value(record, ("path", "file", "fulltext_path", "source_path"))
    resolved = None
    if path:
        candidate = Path(str(path))
        if not candidate.is_absolute():
            candidate = input_dir / str(path).replace("\\", "/")
        if candidate.exists():
            info = K.extract_text(candidate)
            if info.get("text"):
                text = info["text"]
                resolved = K.relative_posix(candidate, input_dir)
    return text, resolved


def load_references(case, input_dir):
    raw = K.as_records(case, ("references", "reference_list", "sources", "bibliography",
                              "refs", "cited_works"))
    refs = []
    for i, rec in enumerate(raw):
        rid = str(K.first_value(rec, ID_KEYS) or f"R{i + 1}")
        abstract = str(K.first_value(rec, ABSTRACT_KEYS) or "")
        inline_full = str(K.first_value(rec, ("fulltext", "full_text", "body", "content")) or "")
        fulltext, path = load_text(rec, input_dir)
        if not fulltext and abstract:
            fulltext = abstract
        text_type = rec.get("text_type")
        if not text_type:
            if path or inline_full:
                text_type = "full_text"
            elif abstract:
                text_type = "abstract"
            else:
                text_type = "title_only"
        authors = K.first_value(rec, AUTHOR_KEYS)
        if isinstance(authors, list):
            first_author = str(authors[0]) if authors else ""
        else:
            first_author = str(authors or "")
        refs.append({
            "ref_id": rid,
            "index": rec.get("index") or rec.get("number") or rec.get("order") or i + 1,
            "title": K.norm_ws(str(K.first_value(rec, TITLE_KEYS) or "")),
            "abstract": K.norm_ws(abstract),
            "text": K.normalize_newlines(fulltext),
            "text_type": text_type,
            "path": path,
            "year": K.first_value(rec, YEAR_KEYS),
            "doi": (str(K.first_value(rec, DOI_KEYS)).lower()
                    if K.first_value(rec, DOI_KEYS) else None),
            "first_author": first_author,
            "venue": K.first_value(rec, ("venue", "journal", "conference")),
            "retracted": bool(rec.get("retracted", False)),
            "retraction_note": rec.get("retraction_note"),
        })
    return refs


def load_claims(case, manuscript):
    raw = K.first_value(manuscript, CLAIM_KEYS) if isinstance(manuscript, dict) else None
    claims = []
    if isinstance(raw, list):
        for i, item in enumerate(raw):
            if isinstance(item, str):
                cits = extract_markers(item)
                claims.append({"claim_id": f"K{i + 1}", "text": item, "citations": cits,
                               "locator": None})
            elif isinstance(item, dict):
                text = K.norm_ws(str(item.get("text") or item.get("claim") or item.get("statement") or ""))
                cits = item.get("citations") or item.get("refs") or extract_markers(text)
                if isinstance(cits, (str, int)):
                    cits = [str(cits)]
                claims.append({
                    "claim_id": str(item.get("claim_id") or item.get("id") or f"K{i + 1}"),
                    "text": text,
                    "citations": [str(c) for c in cits],
                    "locator": item.get("locator"),
                })
    if claims:
        return claims
    # Extract cited sentences from the manuscript.
    text = ""
    if isinstance(manuscript, dict):
        text = str(K.first_value(manuscript, TEXT_KEYS) or "")
        sections = manuscript.get("sections")
        if not text and isinstance(sections, dict):
            text = "\n\n".join(f"# {k}\n{v}" for k, v in sections.items())
        elif not text and isinstance(sections, list):
            text = "\n\n".join(str(s.get("text") if isinstance(s, dict) else s) for s in sections)
    else:
        text = str(manuscript or "")
    if not text:
        return []
    blocks = K.segment_document(text, "manuscript", "Manuscript")
    for block in blocks:
        base_loc = block["locator"].rsplit("/s", 1)[0]
        for i, (_, _, sentence) in enumerate(K.sentence_split(block["text"]), start=1):
            markers = extract_markers(sentence)
            if markers:
                claims.append({
                    "claim_id": f"K{len(claims) + 1}",
                    "text": sentence,
                    "citations": markers,
                    "locator": f"{base_loc}/s{i}",
                })
    return claims


def extract_markers(text):
    markers = []
    for group in re.findall(r"\[([0-9][0-9,\-\s]*)\]", text or ""):
        for part in group.split(","):
            part = part.strip()
            if "-" in part:
                lo, _, hi = part.partition("-")
                if lo.strip().isdigit() and hi.strip().isdigit():
                    lo_i, hi_i = int(lo), int(hi)
                    if 0 < hi_i - lo_i <= 20:
                        markers.extend(str(n) for n in range(lo_i, hi_i + 1))
            elif part.isdigit():
                markers.append(part)
    for key in re.findall(r"\[@([^\]]+)\]", text or ""):
        markers.append(key.strip())
    for author, year in re.findall(r"\(([A-Z][A-Za-z\-]+)(?:\s+et al\.)?,\s*(\d{4})\)", text or ""):
        markers.append(f"{author} {year}")
    for author, year in re.findall(r"([A-Z][A-Za-z\-]+)\s+et al\.\s*\((\d{4})\)", text or ""):
        markers.append(f"{author} {year}")
    seen, out = set(), []
    for m in markers:
        if m not in seen:
            seen.add(m)
            out.append(m)
    return out


def resolve_marker(marker, refs):
    marker = str(marker).strip()
    if marker.isdigit():
        for ref in refs:
            if str(ref["index"]) == marker:
                return ref, None
        return None, f"No reference numbered {marker}."
    low = marker.lower()
    for ref in refs:
        if low in (ref["ref_id"].lower(), str(ref.get("doi") or "").lower()):
            return ref, None
    m = re.match(r"([A-Za-z\-]+)\s+(\d{4})", marker)
    if m:
        author, year = m.group(1).lower(), m.group(2)
        for ref in refs:
            if author in ref["first_author"].lower() and str(ref["year"]) == year:
                return ref, None
        return None, f"No reference matches {marker}."
    return None, f"Citation marker '{marker}' is not in the reference list."


def sentence_units(ref):
    if not ref["text"] or ref["text_type"] == "title_only":
        return []
    units = []
    for block in K.segment_document(ref["text"], ref["ref_id"], ref["title"]):
        base_loc = block["locator"].rsplit("/s", 1)[0]
        for i, (_, _, sentence) in enumerate(K.sentence_split(block["text"]), start=1):
            units.append({"text": sentence, "locator": f"{base_loc}/s{i}"})
    return units


def check_citation(claim, ref, refs):
    if ref is None:
        return {
            "status": "unverifiable", "reason": "reference_missing",
            "quote": None, "locator": None, "basis": None,
            "coverage": 0.0, "shared_terms": [], "missing_terms": [],
            "closest_quote": None, "closest_locator": None,
        }
    if ref["retracted"]:
        return {
            "status": "unverifiable", "reason": "retracted_reference",
            "quote": None, "locator": None, "basis": ref["text_type"],
            "coverage": 0.0, "shared_terms": [], "missing_terms": [],
            "closest_quote": None, "closest_locator": None,
        }
    if not ref["text"] or ref["text_type"] == "title_only":
        return {
            "status": "unverifiable", "reason": "no_text_available",
            "quote": None, "locator": None, "basis": "title_only",
            "coverage": 0.0, "shared_terms": [], "missing_terms": [],
            "closest_quote": None, "closest_locator": None,
        }
    claim_terms = term_set(claim["text"])
    claim_nums = numbers(claim["text"])
    claim_dir = direction(claim["text"])
    claim_outcomes = {p for p in OUTCOME_PHRASES if p in claim["text"].lower()}
    units = sentence_units(ref)
    best = None
    for unit in units:
        shared = claim_terms & term_set(unit["text"])
        cov = len(shared) / len(claim_terms) if claim_terms else 0.0
        unit_nums = numbers(unit["text"])
        numeric_match = bool(claim_nums and claim_nums & unit_nums)
        numeric_conflict = bool(claim_nums and unit_nums and not (claim_nums & unit_nums))
        unit_outcomes = {p for p in OUTCOME_PHRASES if p in unit["text"].lower()}
        outcome_mismatch = bool(claim_outcomes and unit_outcomes and not (claim_outcomes & unit_outcomes))
        score = cov + (0.15 if numeric_match else 0) - (0.1 if numeric_conflict else 0)
        candidate = {
            "text": unit["text"], "locator": unit["locator"], "coverage": round(cov, 3),
            "shared": sorted(shared), "numeric_match": numeric_match,
            "numeric_conflict": numeric_conflict, "outcome_mismatch": outcome_mismatch,
            "score": score,
        }
        if best is None or candidate["score"] > best["score"]:
            best = candidate
    if best is None:
        return {
            "status": "unverifiable", "reason": "no_sentence_extracted",
            "quote": None, "locator": None, "basis": ref["text_type"],
            "coverage": 0.0, "shared_terms": [], "missing_terms": [],
            "closest_quote": None, "closest_locator": None,
        }

    base = {
        "basis": ref["text_type"],
        "coverage": best["coverage"],
        "shared_terms": best["shared"],
        "missing_terms": sorted(claim_terms - set(best["shared"])),
        "closest_quote": best["text"],
        "closest_locator": best["locator"],
        "numeric_match": best["numeric_match"],
        "numeric_conflict": best["numeric_conflict"],
    }
    if best["outcome_mismatch"]:
        return {**base, "status": "not_found", "reason": "outcome_mismatch",
                "quote": None, "locator": None}
    unit_dir = direction(best["text"])
    if claim_dir is not None and unit_dir is not None and claim_dir != unit_dir and best["coverage"] >= 0.35:
        return {**base, "status": "contradicted", "reason": "direction_conflict",
                "quote": best["text"], "locator": best["locator"]}
    if best["numeric_conflict"] and best["coverage"] >= 0.5:
        return {**base, "status": "contradicted", "reason": "numeric_conflict",
                "quote": best["text"], "locator": best["locator"]}
    if UNIVERSAL.search(claim["text"]) and ref["text_type"] != "full_text":
        return {**base, "status": "partially_supported", "reason": "scope_overreach_abstract",
                "quote": best["text"], "locator": best["locator"]}
    if UNIVERSAL.search(claim["text"]) and best["coverage"] < 0.9:
        return {**base, "status": "partially_supported", "reason": "scope_overreach",
                "quote": best["text"], "locator": best["locator"]}
    if best["coverage"] >= 0.55:
        return {**base, "status": "supported",
                "reason": "verbatim passage covers the claim",
                "quote": best["text"], "locator": best["locator"]}
    if best["coverage"] >= 0.30:
        return {**base, "status": "partially_supported", "reason": "partial_term_coverage",
                "quote": best["text"], "locator": best["locator"]}
    return {**base, "status": "not_found", "reason": "no_supporting_passage",
            "quote": None, "locator": None}


def integrity(refs, resolved_refs, claims):
    used = set()
    dangling = []
    for claim in claims:
        for marker in claim["citations"]:
            ref, err = resolve_marker(marker, refs)
            if ref:
                used.add(ref["ref_id"])
            else:
                dangling.append({"claim_id": claim["claim_id"], "marker": marker, "reason": err})
    uncited = [r["ref_id"] for r in refs if r["ref_id"] not in used]
    groups, seen = [], {}
    for ref in refs:
        key = ("doi", ref["doi"]) if ref["doi"] else ("title", K.norm_key(ref["title"]))
        if key in seen:
            gid = seen[key]
            group = next(g for g in groups if g["group_id"] == gid)
            group["member_ids"].append(ref["ref_id"])
        else:
            gid = f"DG{len(groups) + 1:03d}"
            seen[key] = gid
            groups.append({"group_id": gid, "basis": key[0], "member_ids": [ref["ref_id"]]})
    duplicates = [g for g in groups if len(g["member_ids"]) > 1]
    retracted = [r["ref_id"] for r in refs if r["retracted"]]
    return {"dangling_citations": dangling, "uncited_references": uncited,
            "duplicate_reference_groups": duplicates, "retracted_references": retracted}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Citation and fact checking")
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
    manuscript = case.get("manuscript") or case.get("paper") or case.get("document") or {}
    refs = load_references(case, input_dir)
    claims = load_claims(case, manuscript)
    result = K.result_skeleton(case_id, CHALLENGE_ID, K.get_contract(case))

    if not claims:
        result["status"] = "empty"
        result["summary"] = "No cited claims were found; there is nothing to check."
        result["counts"] = {"claims": 0, "references": len(refs), "citations": 0}
        K.finalize(result, out_dir, case, input_dir, summary=result["summary"])
        return 0
    if not refs:
        result["status"] = "partial"
        result["summary"] = "Claims were found but the reference list is empty."
    integrity_data = integrity(refs, None, claims)

    checks = []
    for claim in claims:
        if not claim["citations"]:
            checks.append({
                "claim_id": claim["claim_id"], "claim": claim["text"],
                "citation": None, "ref_id": None,
                "status": "unverifiable", "reason": "no_citation",
                "quote": None, "locator": None, "basis": None,
                "coverage": 0.0, "shared_terms": [], "missing_terms": [],
                "closest_quote": None, "closest_locator": None,
                "claim_locator": claim.get("locator"),
            })
            continue
        for marker in claim["citations"]:
            ref, resolve_err = resolve_marker(marker, refs)
            check = check_citation(claim, ref, refs)
            checks.append({
                "claim_id": claim["claim_id"],
                "claim": claim["text"],
                "citation": marker,
                "ref_id": ref["ref_id"] if ref else None,
                "claim_locator": claim.get("locator"),
                "resolve_error": resolve_err,
                **check,
            })

    # Reference usage counts.
    usage = {r["ref_id"]: 0 for r in refs}
    for check in checks:
        if check.get("ref_id"):
            usage[check["ref_id"]] = usage.get(check["ref_id"], 0) + 1
    ref_rows = []
    for ref in refs:
        ref_rows.append({
            "ref_id": ref["ref_id"], "index": ref["index"], "title": ref["title"],
            "year": ref["year"], "doi": ref["doi"], "first_author": ref["first_author"],
            "venue": ref["venue"], "text_type": ref["text_type"],
            "retracted": ref["retracted"], "used_count": usage.get(ref["ref_id"], 0),
            "path": ref["path"],
        })

    counts_by_status = {s: sum(1 for c in checks if c["status"] == s)
                        for s in ("supported", "partially_supported", "contradicted",
                                  "not_found", "unverifiable")}
    result.update({
        "status": "ok",
        "manuscript_title": (manuscript.get("title") if isinstance(manuscript, dict) else None),
        "claims": [{k: c[k] for k in ("claim_id", "text", "citations", "locator")}
                   for c in claims],
        "checks": checks,
        "references": ref_rows,
        "integrity": integrity_data,
        "counts": {
            "claims": len(claims),
            "citations": len(checks),
            "references": len(refs),
            "supported": counts_by_status["supported"],
            "partially_supported": counts_by_status["partially_supported"],
            "contradicted": counts_by_status["contradicted"],
            "not_found": counts_by_status["not_found"],
            "unverifiable": counts_by_status["unverifiable"],
            "dangling_citations": len(integrity_data["dangling_citations"]),
            "uncited_references": len(integrity_data["uncited_references"]),
            "duplicate_reference_groups": len(integrity_data["duplicate_reference_groups"]),
            "retracted_references": len(integrity_data["retracted_references"]),
        },
        "outputs": {"report": "citation_report.md", "claims": "claims.csv",
                    "references": "references.csv", "summary": "summary.json"},
    })
    if not refs:
        result["status"] = "partial"
    if any(c["status"] in ("contradicted", "not_found", "unverifiable") for c in checks) or \
            integrity_data["dangling_citations"] or integrity_data["uncited_references"] or \
            integrity_data["duplicate_reference_groups"] or integrity_data["retracted_references"]:
        result["status"] = "partial"

    claim_rows = []
    for c in checks:
        claim_rows.append({
            "claim_id": c["claim_id"], "citation": c["citation"], "ref_id": c["ref_id"],
            "status": c["status"], "reason": c.get("reason"), "coverage": c.get("coverage"),
            "quote": c.get("quote"), "locator": c.get("locator"), "basis": c.get("basis"),
            "claim_locator": c.get("claim_locator"),
        })
    K.write_csv(out_dir / "claims.csv", claim_rows,
                ["claim_id", "citation", "ref_id", "status", "reason", "coverage",
                 "quote", "locator", "basis", "claim_locator"])
    K.write_csv(out_dir / "references.csv", ref_rows,
                ["ref_id", "index", "title", "year", "doi", "first_author", "venue",
                 "text_type", "retracted", "used_count", "path"])
    K.write_json(out_dir / "summary.json", {
        "counts": result["counts"], "integrity": integrity_data,
        "status": result["status"],
    })

    lines = [f"# Citation and fact-check report — {case_id}", "",
             f"Claims: {len(claims)} · citations checked: {len(checks)} · references: {len(refs)}", "",
             "| Status | Count |", "|---|---|"]
    for status, n in counts_by_status.items():
        lines.append(f"| {status} | {n} |")
    lines += ["", "## Checks", "",
              K.md_table(checks, ["claim_id", "citation", "ref_id", "status", "reason",
                                  "coverage", "locator"],
                         ["Claim", "Citation", "Reference", "Status", "Reason",
                          "Coverage", "Locator"]), "",
              "## Integrity", "",
              f"- Dangling citations: {len(integrity_data['dangling_citations'])}",
              f"- Uncited references: {', '.join(integrity_data['uncited_references']) or 'none'}",
              f"- Duplicate reference groups: {len(integrity_data['duplicate_reference_groups'])}",
              f"- Retracted references: {', '.join(integrity_data['retracted_references']) or 'none'}",
              "", "## Verbatim passages", ""]
    for c in checks:
        if c.get("quote"):
            lines.append(f"### {c['claim_id']} → {c['ref_id']} · {c['status']}")
            lines.append("")
            lines.append(c["claim"])
            lines.append("")
            lines.append(f"> {c['quote']}")
            lines.append("")
            lines.append(f"`{c['locator']}`")
            lines.append("")
    lines += ["## Limits", "",
              "- Checks only the supplied manuscript claims and reference set; no live search.",
              "- Support requires a verbatim passage; titles alone never support a claim.",
              "- Abstract-level support is labelled `basis: abstract`; full text is preferred.",
              "- Lexical coverage and direction cues are screening aids, not peer review.",
              "- Retracted references are flagged, not silently used."]
    K.write_text(out_dir / "citation_report.md", "\n".join(lines))

    result["evidence"] = [
        {"claim": f"{counts_by_status['supported']} citations supported by a verbatim passage",
         "source": "claims.csv", "locator": "status=supported"},
        {"claim": f"{counts_by_status['contradicted']} citations contradicted",
         "source": "claims.csv", "locator": "status=contradicted"},
        {"claim": "reference integrity", "source": "summary.json", "locator": "integrity"},
    ]
    if integrity_data["dangling_citations"]:
        result["uncertainty"].append(
            f"{len(integrity_data['dangling_citations'])} citation marker(s) cannot be resolved.")
    if integrity_data["uncited_references"]:
        result["uncertainty"].append(
            f"{len(integrity_data['uncited_references'])} reference(s) are never cited.")
    if counts_by_status["unverifiable"]:
        result["uncertainty"].append(
            f"{counts_by_status['unverifiable']} check(s) are unverifiable (no text, retracted, or missing reference).")
    result["uncertainty"].append(
        "Checks are limited to the supplied claims and references; absence of support is not proof of falsehood.")
    result["summary"] = (
        f"Checked {len(checks)} citation(s) for {len(claims)} claim(s) against {len(refs)} reference(s): "
        f"{counts_by_status['supported']} supported, {counts_by_status['partially_supported']} partial, "
        f"{counts_by_status['contradicted']} contradicted, {counts_by_status['not_found']} not found, "
        f"{counts_by_status['unverifiable']} unverifiable; "
        f"{len(integrity_data['dangling_citations'])} dangling, "
        f"{len(integrity_data['uncited_references'])} uncited.")
    if args.stage == "finalize":
        K.add_change(result, "finalize")

    K.finalize(result, out_dir, case, input_dir,
               artifacts=[(out_dir / "citation_report.md", "report"),
                          (out_dir / "claims.csv", "claims"),
                          (out_dir / "references.csv", "references"),
                          (out_dir / "summary.json", "summary")],
               summary=result["summary"],
               alias_map={"report": "checks", "checks": "checks",
                          "claims": "checks", "references": "references",
                          "integrity": "integrity"})
    print(json.dumps({"status": result["status"], "claims": len(claims),
                      "citations": len(checks), "counts": counts_by_status,
                      "out": str(out_dir)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
