#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Protocol-like systematic review over a finite snapshot.

Builds criteria clauses, screens a supplied record set in two stages, reconciles
a PRISMA-like flow, extracts an evidence table, appraises risk of bias, and
synthesises directions.  It does NOT claim a live search or dual human screening.

Usage:
    python run.py --input /input/case.json --task /input/task.md --out /app/output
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

CHALLENGE_ID = "challenge-51977f9b"

TITLE_KEYS = ("title", "paper_title", "article_title", "name")
ABSTRACT_KEYS = ("abstract", "summary", "text", "snippet")
YEAR_KEYS = ("year", "publication_year", "published_year")
DOI_KEYS = ("doi", "DOI")
AUTHOR_KEYS = ("authors", "author")
VENUE_KEYS = ("venue", "journal", "publication")
DESIGN_KEYS = ("design", "study_design", "type", "publication_type")
ID_KEYS = ("record_id", "id", "paper_id", "study_id", "doi")


def load_records(case, input_dir):
    raw = K.as_records(case, ("records", "papers", "studies", "candidates",
                              "articles", "items", "documents"))
    out = []
    for i, rec in enumerate(raw):
        rid = str(K.first_value(rec, ID_KEYS) or f"R{i + 1:03d}")
        title = K.norm_ws(str(K.first_value(rec, TITLE_KEYS) or ""))
        abstract = K.norm_ws(str(K.first_value(rec, ABSTRACT_KEYS) or ""))
        fulltext = K.first_value(rec, ("fulltext", "full_text", "text_full", "body")) or ""
        path = K.first_value(rec, ("fulltext_path", "path", "file", "pdf_path"))
        resolved = None
        if path:
            candidate = Path(str(path))
            if not candidate.is_absolute():
                candidate = input_dir / str(path).replace("\\", "/")
            if candidate.exists():
                info = K.extract_text(candidate)
                fulltext = info.get("text") or fulltext
                resolved = K.relative_posix(candidate, input_dir)
        year_value = K.first_value(rec, YEAR_KEYS)
        year = None
        if year_value is not None:
            m = re.search(r"(19|20)\d{2}", str(year_value))
            year = int(m.group(0)) if m else None
        out.append({
            "record_id": rid,
            "title": title,
            "abstract": abstract,
            "fulltext": fulltext,
            "fulltext_path": resolved,
            "authors": K.first_value(rec, AUTHOR_KEYS),
            "year": year,
            "doi": (str(K.first_value(rec, DOI_KEYS)).lower()
                    if K.first_value(rec, DOI_KEYS) else None),
            "venue": K.first_value(rec, VENUE_KEYS),
            "design": str(K.first_value(rec, DESIGN_KEYS) or "").lower().replace("-", "_").replace(" ", "_"),
            "fulltext_available": bool(rec.get("fulltext_available", bool(fulltext))),
            "language": rec.get("language"),
            "sample_size": K.first_value(rec, ("sample_size", "n", "n_participants")),
            "population": rec.get("population"),
            "intervention": rec.get("intervention"),
            "comparator": rec.get("comparator"),
            "outcome": rec.get("outcome"),
            "effect": K.first_value(rec, ("effect", "effect_size", "result")),
            "direction": (str(rec.get("direction")).lower() if rec.get("direction") else None),
            "supplied_label": rec.get("screening_label") or rec.get("label"),
            "supplied_reason": rec.get("screening_reason") or rec.get("reason"),
        })
    return out


def norm_criteria(case):
    raw = case.get("criteria") or case.get("eligibility") or {}
    include, exclude = [], []
    if isinstance(raw, dict):
        for key, target in (("include", include), ("inclusion", include),
                            ("inclusion_criteria", include),
                            ("exclude", exclude), ("exclusion", exclude),
                            ("exclusion_criteria", exclude)):
            value = raw.get(key)
            if isinstance(value, list):
                for i, item in enumerate(value):
                    if isinstance(item, str):
                        target.append({"id": f"{'I' if target is include else 'E'}{len(target) + 1}",
                                       "dimension": "general", "text": item, "terms": []})
                    elif isinstance(item, dict):
                        target.append(dict(item))
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict):
                target = include if str(item.get("kind", "include")).startswith("inc") else exclude
                target.append(dict(item))
    for i, item in enumerate(include):
        item.setdefault("id", f"I{i + 1}")
        item.setdefault("dimension", "general")
        item["text"] = item.get("text") or item.get("criterion") or ""
    for i, item in enumerate(exclude):
        item.setdefault("id", f"E{i + 1}")
        item.setdefault("dimension", "general")
        item["text"] = item.get("text") or item.get("criterion") or ""
    return include, exclude


def term_match(terms, text):
    if not terms:
        return None
    low = text.lower()
    hits = []
    for term in terms:
        t = str(term).lower().strip()
        if t and t in low:
            hits.append(term)
    return hits or None


def evaluate(record, include, exclude):
    """Return (decision, reason_code, reason, matched, failed, evidence)."""
    title_abs = f"{record['title']} {record['abstract']}".strip()
    if not title_abs:
        return ("maybe", "insufficient_info", "Title and abstract are empty; cannot screen.",
                [], [], None)
    # Supplied labels are recorded but never called human screening.
    if record.get("supplied_label"):
        label = str(record["supplied_label"]).lower()
        if label in ("include", "exclude", "maybe"):
            return (label, "supplied_label",
                    f"Supplied screening label: {record.get('supplied_reason') or 'no reason supplied'}",
                    [], [], record.get("abstract")[:300] or record["title"])
    # Exclusion criteria first.
    for crit in exclude:
        terms = crit.get("terms") or ([crit["text"]] if crit.get("text") else [])
        hits = term_match(terms, title_abs)
        if hits:
            return ("exclude", crit["id"],
                    f"Matched exclusion criterion {crit['id']}: {crit['text']} (terms: {', '.join(map(str, hits))})",
                    [], [], hits)
    matched, failed = [], []
    for crit in include:
        dimension = str(crit.get("dimension", "general")).lower()
        if dimension == "year":
            min_year = crit.get("min_year")
            max_year = crit.get("max_year")
            if min_year is not None and (record["year"] is None or record["year"] < int(min_year)):
                failed.append(crit["id"])
            elif max_year is not None and (record["year"] is None or record["year"] > int(max_year)):
                failed.append(crit["id"])
            else:
                matched.append({"criterion": crit["id"], "evidence": str(record["year"])})
            continue
        if dimension == "language":
            langs = [str(x).lower() for x in crit.get("languages") or []]
            if langs and record.get("language") and str(record["language"]).lower() not in langs:
                failed.append(crit["id"])
            else:
                matched.append({"criterion": crit["id"], "evidence": str(record.get("language") or "not stated")})
            continue
        terms = crit.get("terms") or []
        if not terms and crit.get("text"):
            # Derive simple content terms from the criterion text.
            terms = [t for t in re.findall(r"[A-Za-z\u4e00-\u9fff]{4,}", crit["text"])
                     if t.lower() not in K.STOPWORDS][:6]
        hits = term_match(terms, title_abs)
        if hits:
            matched.append({"criterion": crit["id"], "evidence": ", ".join(map(str, hits))})
        else:
            failed.append(crit["id"])
    if failed:
        return ("exclude", failed[0] + "_not_met",
                f"Inclusion criterion {failed[0]} not met by title/abstract.",
                matched, failed, record["abstract"][:300] or record["title"])
    return ("include", "all_criteria_met",
            "All inclusion criteria matched at title/abstract stage.",
            matched, [], record["abstract"][:300] or record["title"])


def deduplicate(records):
    groups, removed = [], set()
    by_doi, by_title = defaultdict(list), defaultdict(list)
    for rec in records:
        if rec["doi"]:
            by_doi[rec["doi"]].append(rec)
        if rec["title"]:
            key = (K.norm_key(rec["title"]), rec["year"])
            by_title[key].append(rec)
    for key, members in list(by_doi.items()) + list(by_title.items()):
        ids = [m["record_id"] for m in members if m["record_id"] not in removed]
        if len(ids) > 1:
            canonical = ids[0]
            groups.append({
                "duplicate_group": f"D{len(groups) + 1:03d}",
                "canonical_id": canonical,
                "member_ids": ids,
                "basis": "doi" if isinstance(key, str) else "title+year",
                "reason": "Same DOI" if isinstance(key, str) else "Same normalised title and year",
            })
            for rid in ids[1:]:
                removed.add(rid)
    return groups, removed


def screen(records, include, exclude):
    dup_groups, duplicate_ids = deduplicate(records)
    screening = []
    for rec in records:
        if rec["record_id"] in duplicate_ids:
            screening.append({
                "record_id": rec["record_id"], "title": rec["title"], "year": rec["year"],
                "doi": rec["doi"], "ta_decision": "duplicate", "ta_reason_code": "duplicate",
                "ta_reason": "Duplicate of an earlier record in the snapshot.",
                "ft_decision": None, "ft_reason_code": None, "ft_reason": None,
                "final_decision": "exclude", "stage": "deduplication",
                "locator": f"{rec['record_id']}#title",
                "label_source": "rule",
            })
            continue
        decision, code, reason, matched, failed, evidence = evaluate(rec, include, exclude)
        ft_decision = None
        ft_code = ft_reason = None
        final = decision
        stage = "title_abstract"
        if decision == "include":
            if not rec["fulltext_available"]:
                final, stage = "exclude", "full_text"
                ft_decision, ft_code = "exclude", "fulltext_not_available"
                ft_reason = "Record passed title/abstract but no full text was supplied in the snapshot."
            else:
                text = rec["fulltext"] or rec["abstract"]
                # Re-check the outcome/intervention at full text if the text exists.
                conclusion = evaluate({**rec, "title": rec["title"], "abstract": text},
                                      include, exclude)
                if conclusion[0] == "exclude":
                    final, stage = "exclude", "full_text"
                    ft_decision, ft_code, ft_reason = "exclude", conclusion[1], conclusion[2]
                else:
                    final, stage = "include", "full_text"
                    ft_decision, ft_code, ft_reason = "include", "all_criteria_met", "Passed full-text check."
        screening.append({
            "record_id": rec["record_id"], "title": rec["title"], "year": rec["year"],
            "doi": rec["doi"], "ta_decision": decision, "ta_reason_code": code,
            "ta_reason": reason, "ft_decision": ft_decision, "ft_reason_code": ft_code,
            "ft_reason": ft_reason, "final_decision": final, "stage": stage,
            "locator": f"{rec['record_id']}#title-abstract",
            "label_source": "supplied" if rec.get("supplied_label") else "rule",
            "matched_criteria": matched, "failed_criteria": failed,
            "evidence": evidence,
        })
    return screening, dup_groups


def extraction_row(rec):
    return {
        "record_id": rec["record_id"],
        "title": rec["title"],
        "authors": rec["authors"] if isinstance(rec["authors"], str)
        else "; ".join(rec["authors"] or []) if rec["authors"] else None,
        "year": rec["year"],
        "doi": rec["doi"],
        "design": rec["design"] or "not_reported",
        "population": rec.get("population") or "not_reported",
        "intervention": rec.get("intervention") or ("biochar" if "biochar" in (rec["title"] + " " + rec["abstract"]).lower() else "not_reported"),
        "comparator": rec.get("comparator") or "not_reported",
        "outcome": rec.get("outcome") or "not_reported",
        "sample_size": rec.get("sample_size") or "not_reported",
        "effect": rec.get("effect") or "not_reported",
        "locator": f"{rec['record_id']}#title-abstract",
    }


def cue_block(text, patterns):
    for block in K.segment_document(text, "x", "body"):
        if re.search(patterns, block["text"], re.I):
            return block
    return None


def risk_of_bias(rec):
    text = rec["fulltext"] or rec["abstract"]
    domains = {}
    checks = {
        "selection": (r"randomi[sz]ed|random allocation|allocation conceal", r"not randomi[sz]ed|convenience sample"),
        "performance": (r"double[- ]blind|blinded|sham", r"not blinded|open[- ]label"),
        "detection": (r"blinded outcome|objective measurement|automated", r"unblinded outcome|self[- ]report"),
        "attrition": (r"no missing|complete data|no loss to follow", r"missing data|lost to follow|withdr[ae]w|dropout"),
        "reporting": (r"pre[- ]?regist|protocol|all outcomes", r"selective reporting|outcome switching"),
        "other": (r"no conflict|none declared|no funding", r"funded by|conflict of interest"),
    }
    for domain, (low_pat, high_pat) in checks.items():
        block = cue_block(text, low_pat) if text else None
        if block:
            loc = block["locator"].replace("x#", f"{rec['record_id']}#")
            domains[domain] = {"judgement": "low", "basis": block["text"][:240],
                               "locator": loc}
            continue
        block = cue_block(text, high_pat) if text else None
        if block:
            loc = block["locator"].replace("x#", f"{rec['record_id']}#")
            domains[domain] = {"judgement": "some_concerns", "basis": block["text"][:240],
                               "locator": loc}
        else:
            domains[domain] = {"judgement": "unclear",
                               "basis": "Not reported in the supplied text.",
                               "locator": f"{rec['record_id']}#title-abstract"}
    judgements = [d["judgement"] for d in domains.values()]
    if "high" in judgements:
        overall = "high"
    elif "some_concerns" in judgements or ("low" in judgements and "unclear" in judgements):
        overall = "some_concerns"
    elif all(j == "unclear" for j in judgements):
        overall = "unclear"
    elif all(j == "low" for j in judgements):
        overall = "low"
    else:
        overall = "unclear"
    if rec["design"] in ("meta_analysis", "systematic_review"):
        overall = "unclear"
        domains["other"] = {"judgement": "unclear",
                            "basis": "Design-level appraisal only; meta-analysis quality not assessed with AMSTAR.",
                            "locator": f"{rec['record_id']}#title-abstract"}
    return {"record_id": rec["record_id"], "design": rec["design"] or "not_reported",
            "domains": domains, "overall": overall}


def direction(text):
    low = text.lower()
    if re.search(r"no significant|no effect|no change|did not change|无显著", low):
        return "no_effect"
    if re.search(r"increas|higher|enhanc|增加|提高", low):
        return "increase"
    if re.search(r"decreas|lower|reduc|降低", low):
        return "decrease"
    return "unclear"


def main(argv=None):
    parser = argparse.ArgumentParser(description="Systematic review over a finite snapshot")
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
    question = str(K.first_value(case, ("review_question", "research_question", "question", "aim")) or "").strip()
    records = load_records(case, input_dir)
    result = K.result_skeleton(case_id, CHALLENGE_ID, K.get_contract(case))

    if not records:
        result["status"] = "empty"
        result["summary"] = "No records were supplied; no screening is possible."
        result["counts"] = {"identified": 0}
        K.finalize(result, out_dir, case, input_dir, summary=result["summary"])
        return 0
    if not question:
        question = "Synthesis of the supplied record snapshot"

    include, exclude = norm_criteria(case)
    screening, dup_groups = screen(records, include, exclude)
    by_id = {r["record_id"]: r for r in records}
    included = [r for r in screening if r["final_decision"] == "include"]
    included_ids = [r["record_id"] for r in included]

    # Flow counts.
    identified = len(records)
    duplicates = sum(len(g["member_ids"]) - 1 for g in dup_groups)
    screened = sum(1 for r in screening if r["ta_decision"] != "duplicate")
    excluded_ta = [r for r in screening if r["final_decision"] == "exclude" and r["stage"] == "title_abstract"]
    fulltext_assessed = [r for r in screening if r["ta_decision"] == "include"]
    excluded_ft = [r for r in screening if r["ft_decision"] == "exclude"]
    ta_reasons = Counter(r["ta_reason_code"] for r in excluded_ta)
    ft_reasons = Counter(r["ft_reason_code"] for r in excluded_ft)
    prisma = {
        "identified": identified,
        "duplicates_removed": duplicates,
        "screened": screened,
        "excluded_title_abstract": len(excluded_ta),
        "excluded_title_abstract_by_reason": dict(sorted(ta_reasons.items())),
        "fulltext_assessed": len(fulltext_assessed),
        "excluded_fulltext": len(excluded_ft),
        "excluded_fulltext_by_reason": dict(sorted(ft_reasons.items())),
        "included": len(included),
        "reconciliation": {
            "identified": duplicates + screened,
            "screened": len(excluded_ta) + len(fulltext_assessed),
            "fulltext_assessed": len(excluded_ft) + len(included),
        },
    }
    flow_ok = all(prisma["reconciliation"][k] == prisma[k]
                  for k in ("identified", "screened", "fulltext_assessed"))

    # Extraction and appraisal.
    extraction = [extraction_row(by_id[r["record_id"]]) for r in included]
    rob = [risk_of_bias(by_id[r["record_id"]]) for r in included]

    # Synthesis by outcome/direction.
    groups = defaultdict(list)
    for row in extraction:
        groups[row["outcome"]].append(row)
    claims = []
    for outcome, rows in sorted(groups.items()):
        dirs = Counter((by_id[r["record_id"]].get("direction") or
                        direction(by_id[r["record_id"]]["abstract"] + " " +
                                  (by_id[r["record_id"]]["fulltext"] or "")))
                       for r in rows)
        claims.append({
            "claim_id": f"SR{len(claims) + 1:03d}",
            "type": "synthesis",
            "text": f"For outcome '{outcome}', {len(rows)} included study/studies report directions {dict(dirs)}. "
                    f"This is a vote count across the snapshot, not a pooled effect.",
            "record_ids": [r["record_id"] for r in rows],
            "evidence": [{"record_id": r["record_id"], "locator": r["locator"],
                          "quote": (by_id[r["record_id"]]["abstract"] or by_id[r["record_id"]]["title"])[:300]}
                         for r in rows],
            "confidence": "low" if len(rows) < 3 else "moderate",
            "meta_analysis": False,
        })
    if not claims:
        claims.append({
            "claim_id": "SR001", "type": "gap",
            "text": "No study met all criteria in this snapshot; no synthesis claim is possible.",
            "record_ids": [], "evidence": [], "confidence": "low", "meta_analysis": False,
        })

    # Search log is supplied, never executed.
    search_log = case.get("search_log")
    if not isinstance(search_log, list) or not search_log:
        search_log = [{
            "source": "supplied snapshot",
            "query": question,
            "date": case.get("snapshot_date"),
            "supplied": True,
            "note": "No live database search was executed by this Skill.",
        }]
    else:
        search_log = [dict(row, supplied=True) for row in search_log if isinstance(row, dict)]

    # Protocol.
    protocol = {
        "review_question": question,
        "snapshot_only": True,
        "live_search": False,
        "dual_human_screening": False,
        "criteria": {"include": include, "exclude": exclude},
        "search_log": search_log,
        "stages": ["deduplication", "title_abstract", "full_text", "extraction",
                   "risk_of_bias", "synthesis"],
        "note": "This is a protocol-like workflow over one finite snapshot; it is not a "
                "registered systematic review and does not claim exhaustive retrieval.",
    }
    K.write_json(out_dir / "protocol.json", protocol)
    K.write_csv(out_dir / "search_log.csv", search_log,
                ["source", "query", "date", "supplied", "note"])
    K.write_csv(out_dir / "screening.csv", screening,
                ["record_id", "title", "year", "doi", "ta_decision", "ta_reason_code",
                 "ta_reason", "ft_decision", "ft_reason_code", "ft_reason",
                 "final_decision", "stage", "locator", "label_source"])
    K.write_csv(out_dir / "extraction.csv", extraction,
                ["record_id", "title", "authors", "year", "doi", "design", "population",
                 "intervention", "comparator", "outcome", "sample_size", "effect", "locator"])
    rob_rows = []
    for item in rob:
        row = {"record_id": item["record_id"], "design": item["design"],
               "overall": item["overall"]}
        for domain, detail in item["domains"].items():
            row[domain] = detail["judgement"]
            row[f"{domain}_basis"] = detail["basis"]
            row[f"{domain}_locator"] = detail["locator"]
        rob_rows.append(row)
    rob_cols = ["record_id", "design", "selection", "performance", "detection",
                "attrition", "reporting", "other", "overall",
                "selection_basis", "performance_basis", "detection_basis",
                "attrition_basis", "reporting_basis", "other_basis"]
    K.write_csv(out_dir / "risk_of_bias.csv", rob_rows, rob_cols)
    K.write_json(out_dir / "prisma_flow.json", prisma)

    # Markdown protocol + synthesis.
    lines = [f"# Systematic review protocol and report — {case_id}", "",
             "> Snapshot-only workflow. No live database search and no dual human screening.",
             "", "## Review question", "", question, "",
             "## Eligibility criteria", "",
             K.md_table(include, ["id", "dimension", "text"], ["ID", "Dimension", "Include"]),
             "", K.md_table(exclude, ["id", "dimension", "text"], ["ID", "Dimension", "Exclude"]),
             "", "## Search log (supplied)", "",
             K.md_table(search_log, ["source", "query", "date", "supplied", "note"],
                        ["Source", "Query", "Date", "Supplied", "Note"]),
             "", "## PRISMA-like flow", "",
             f"- Identified: {prisma['identified']}",
             f"- Duplicates removed: {prisma['duplicates_removed']}",
             f"- Screened: {prisma['screened']}",
             f"- Excluded at title/abstract: {prisma['excluded_title_abstract']} "
             f"({prisma['excluded_title_abstract_by_reason']})",
             f"- Full text assessed: {prisma['fulltext_assessed']}",
             f"- Excluded at full text: {prisma['excluded_fulltext']} "
             f"({prisma['excluded_fulltext_by_reason']})",
             f"- Included: {prisma['included']}",
             f"- Reconciliation: {'PASS' if flow_ok else 'FAIL'}", "",
             "```mermaid",
             "flowchart TD",
             f"  A[Records in snapshot: {prisma['identified']}] --> B[Duplicates removed: {prisma['duplicates_removed']}]",
             f"  A --> C[Screened: {prisma['screened']}]",
             f"  C --> D[Excluded at title/abstract: {prisma['excluded_title_abstract']}]",
             f"  C --> E[Full text assessed: {prisma['fulltext_assessed']}]",
             f"  E --> F[Excluded at full text: {prisma['excluded_fulltext']}]",
             f"  E --> G[Included: {prisma['included']}]",
             "```", "",
             "## Included studies", "",
             K.md_table(extraction, ["record_id", "year", "design", "outcome", "effect"],
                        ["ID", "Year", "Design", "Outcome", "Effect"]), "",
             "## Risk of bias", "",
             K.md_table(rob_rows, ["record_id", "selection", "performance", "detection",
                                   "attrition", "reporting", "other", "overall"],
                        ["ID", "Selection", "Performance", "Detection", "Attrition",
                         "Reporting", "Other", "Overall"]), "",
             "## Synthesis", ""]
    for claim in claims:
        lines.append(f"### {claim['claim_id']} · confidence: {claim['confidence']}")
        lines.append("")
        lines.append(claim["text"])
        lines.append("")
    lines += ["## Limits", "",
              "- The input is a finite snapshot; no live search or database counts are claimed.",
              "- Screening is rule-based; supplied labels are recorded as `label_source: supplied`, "
              "not as human dual screening.",
              "- No meta-analysis is performed; synthesis is a vote count.",
              "- Risk-of-bias appraisal is based on reported text, not on a full domain checklist."]
    K.write_text(out_dir / "protocol.md", "\n".join(lines))
    K.write_text(out_dir / "synthesis.md", "\n".join(lines))

    status = "ok"
    if not flow_ok or not included or any(r["label_source"] == "supplied" for r in screening):
        status = "partial"
    if not included:
        status = "partial"

    counts = {
        "identified": identified,
        "duplicates_removed": duplicates,
        "screened": screened,
        "excluded_title_abstract": len(excluded_ta),
        "fulltext_assessed": len(fulltext_assessed),
        "excluded_fulltext": len(excluded_ft),
        "included": len(included),
        "extraction_rows": len(extraction),
        "risk_of_bias_rows": len(rob),
        "claims": len(claims),
        "flow_reconciled": flow_ok,
    }
    result.update({
        "status": status,
        "review_question": question,
        "protocol": protocol,
        "screening": screening,
        "included": included_ids,
        "excluded": [r["record_id"] for r in screening if r["final_decision"] == "exclude"],
        "duplicates": dup_groups,
        "prisma": prisma,
        "extraction": extraction,
        "risk_of_bias": rob,
        "claims": claims,
        "counts": counts,
        "snapshot_only": True,
        "live_search": False,
        "dual_human_screening": False,
        "outputs": {"protocol": "protocol.md", "search_log": "search_log.csv",
                    "screening": "screening.csv", "prisma": "prisma_flow.json",
                    "extraction": "extraction.csv", "risk_of_bias": "risk_of_bias.csv",
                    "synthesis": "synthesis.md"},
    })
    result["evidence"] = [
        {"claim": f"{len(included)} studies included", "source": "screening.csv",
         "locator": "final_decision=include"},
        {"claim": "PRISMA-like counts reconcile", "source": "prisma_flow.json",
         "locator": "reconciliation"},
        {"claim": "risk of bias per included study", "source": "risk_of_bias.csv",
         "locator": "overall column"},
    ]
    if not flow_ok:
        result["uncertainty"].append("PRISMA-like counts do not reconcile; see prisma_flow.reconciliation.")
    if not included:
        result["uncertainty"].append("No record met all criteria in this snapshot.")
    if any(r["label_source"] == "supplied" for r in screening):
        result["uncertainty"].append(
            "Some screening labels were supplied in the input; they are not human dual screening performed by this Skill.")
    result["uncertainty"].append(
        "Finite snapshot only: no live database search, no exhaustive retrieval, no pooled meta-analysis.")
    result["summary"] = (
        f"Screened {screened} unique records from a snapshot of {identified}; "
        f"{len(excluded_ta)} excluded at title/abstract, {len(included)} included after "
        f"full-text checks; extraction and risk-of-bias tables cover all included studies; "
        f"flow reconciled={flow_ok}.")
    if args.stage == "finalize":
        K.add_change(result, "finalize")

    K.finalize(result, out_dir, case, input_dir,
               artifacts=[(out_dir / "protocol.md", "protocol"),
                          (out_dir / "search_log.csv", "search-log"),
                          (out_dir / "screening.csv", "screening"),
                          (out_dir / "prisma_flow.json", "prisma"),
                          (out_dir / "extraction.csv", "extraction"),
                          (out_dir / "risk_of_bias.csv", "risk-of-bias"),
                          (out_dir / "synthesis.md", "report")],
               summary=result["summary"],
               alias_map={"prisma": "prisma", "screening": "screening",
                          "included": "included", "extraction": "extraction",
                          "risk_of_bias": "risk_of_bias", "protocol": "protocol",
                          "synthesis": "claims"})
    print(json.dumps({"status": status, "identified": identified,
                      "included": len(included), "flow_reconciled": flow_ok,
                      "out": str(out_dir)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
