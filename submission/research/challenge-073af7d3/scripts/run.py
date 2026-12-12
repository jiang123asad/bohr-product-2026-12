#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Frontier and trend analysis over a finite paper corpus.

Clusters papers by theme, counts by year/venue/method, identifies emergence,
decline, stability and method shifts, selects representatives with an explicit
rule, and reports corpus gaps.  Every claim is scoped to the supplied corpus.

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

CHALLENGE_ID = "challenge-073af7d3"

TITLE_KEYS = ("title", "paper_title", "name")
ABSTRACT_KEYS = ("abstract", "summary", "text", "snippet")
YEAR_KEYS = ("year", "publication_year", "published_year", "date")
VENUE_KEYS = ("venue", "journal", "conference", "publication", "booktitle")
METHOD_KEYS = ("method", "method_type", "design", "study_design", "approach")
THEME_KEYS = ("theme", "themes", "topic", "topics")
CITATION_KEYS = ("citations", "citation_count", "cited_by", "n_citations")
DOI_KEYS = ("doi", "DOI")
ID_KEYS = ("paper_id", "id", "doi", "title")


def load_papers(case, input_dir):
    raw = K.as_records(case, ("papers", "records", "corpus", "studies", "items",
                              "documents", "articles"))
    out = []
    for i, rec in enumerate(raw):
        pid = str(K.first_value(rec, ID_KEYS) or f"P{i + 1:03d}")
        year_value = K.first_value(rec, YEAR_KEYS)
        year = None
        if year_value is not None:
            m = re.search(r"(19|20)\d{2}", str(year_value))
            year = int(m.group(0)) if m else None
        out.append({
            "paper_id": pid,
            "title": K.norm_ws(str(K.first_value(rec, TITLE_KEYS) or "")),
            "abstract": K.norm_ws(str(K.first_value(rec, ABSTRACT_KEYS) or "")),
            "year": year,
            "venue": K.first_value(rec, VENUE_KEYS) or "not_reported",
            "method": str(K.first_value(rec, METHOD_KEYS) or "not_reported").lower().replace(" ", "_"),
            "citations": K.first_value(rec, CITATION_KEYS),
            "doi": K.first_value(rec, DOI_KEYS),
            "authors": K.first_value(rec, ("authors", "author")),
            "theme_raw": K.first_value(rec, THEME_KEYS),
            "keywords": K.first_value(rec, ("keywords", "tags")),
        })
    return out


def load_themes(case, papers):
    raw = case.get("themes") or case.get("topics")
    themes = []
    if isinstance(raw, list):
        for i, item in enumerate(raw):
            if isinstance(item, str):
                themes.append({"id": K.slugify(item), "label": item, "keywords": [item]})
            elif isinstance(item, dict):
                themes.append({
                    "id": str(item.get("id") or item.get("theme_id") or f"T{i + 1}"),
                    "label": str(item.get("label") or item.get("name") or item.get("id") or f"Theme {i + 1}"),
                    "keywords": [str(k) for k in item.get("keywords") or []],
                })
    if not themes:
        # Deterministic fallback: the most common content terms become themes.
        df = Counter()
        for paper in papers:
            text = paper["title"] + " " + paper["abstract"]
            if paper.get("keywords"):
                text += " " + str(paper["keywords"])
            for term in set(K.tokenize(text)):
                if len(term) > 3 and not term.isdigit():
                    df[term] += 1
        seeds = [t for t, c in sorted(df.items(), key=lambda kv: (-kv[1], kv[0]))
                 if c >= 2][:6]
        themes = [{"id": f"T{i + 1}", "label": seed, "keywords": [seed]}
                  for i, seed in enumerate(seeds)]
    return themes


def assign_theme(paper, themes):
    if paper.get("theme_raw"):
        values = paper["theme_raw"] if isinstance(paper["theme_raw"], list) else [paper["theme_raw"]]
        for val in values:
            for theme in themes:
                if K.norm_key(str(val)) in (K.norm_key(theme["id"]), K.norm_key(theme["label"])):
                    return theme["id"], [theme["id"]], "explicit"
    title = paper["title"].lower()
    body = (paper["abstract"] + " " + str(paper.get("keywords") or "")).lower()
    scores = []
    for theme in themes:
        score = 0
        hits = []
        for keyword in theme["keywords"]:
            kw = str(keyword).lower()
            if kw and kw in title:
                score += 2
                hits.append(keyword)
            if kw and kw in body:
                score += 1
                hits.append(keyword)
        scores.append((score, theme["id"], hits))
    scores.sort(key=lambda x: (-x[0], [t["id"] for t in themes].index(x[1])))
    if scores and scores[0][0] > 0:
        return scores[0][1], [s[1] for s in scores if s[0] == scores[0][0]], "keyword"
    return "unclassified", [], "none"


def period_split(years):
    if not years:
        return None, None
    lo, hi = min(years), max(years)
    if lo == hi:
        return (lo, hi), (lo, hi)
    mid = lo + (hi - lo) // 2
    return (lo, mid), (mid + 1, hi)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Research frontier and trend analysis")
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
    topic = str(K.first_value(case, ("topic", "research_topic", "question", "aim")) or "").strip()
    papers = load_papers(case, input_dir)
    result = K.result_skeleton(case_id, CHALLENGE_ID, K.get_contract(case))

    if not papers:
        result["status"] = "empty"
        result["summary"] = "No papers were supplied; no trend can be computed."
        result["counts"] = {"papers": 0}
        K.finalize(result, out_dir, case, input_dir, summary=result["summary"])
        return 0
    if not topic:
        topic = "Trends in the supplied corpus"

    themes = load_themes(case, papers)
    for paper in papers:
        theme_id, all_themes, basis = assign_theme(paper, themes)
        paper["theme"] = theme_id
        paper["themes_all"] = all_themes
        paper["theme_basis"] = basis
    years = [p["year"] for p in papers if p["year"]]
    early, late = period_split(years)

    theme_rows = []
    for theme in themes:
        members = [p for p in papers if p["theme"] == theme["id"]]
        years_t = sorted({p["year"] for p in members if p["year"]})
        early_n = sum(1 for p in members if p["year"] and early and early[0] <= p["year"] <= early[1])
        late_n = sum(1 for p in members if p["year"] and late and late[0] <= p["year"] <= late[1])
        status = "stable"
        if not members:
            status = "absent"
        elif early_n == 0 and late_n > 0:
            status = "emerging"
        elif early_n > 0 and late_n == 0:
            status = "declining"
        elif late_n < early_n * 0.5:
            status = "declining"
        elif late_n > early_n * 1.5:
            status = "growing"
        theme_rows.append({
            "theme_id": theme["id"], "label": theme["label"],
            "papers": len(members), "share": round(len(members) / len(papers), 3),
            "first_year": years_t[0] if years_t else None,
            "last_year": years_t[-1] if years_t else None,
            "early_count": early_n, "late_count": late_n,
            "status": status,
            "paper_ids": [p["paper_id"] for p in members],
            "keywords": theme["keywords"],
        })
    unclassified = [p for p in papers if p["theme"] == "unclassified"]
    if unclassified:
        theme_rows.append({
            "theme_id": "unclassified", "label": "Unclassified",
            "papers": len(unclassified), "share": round(len(unclassified) / len(papers), 3),
            "first_year": min((p["year"] for p in unclassified if p["year"]), default=None),
            "last_year": max((p["year"] for p in unclassified if p["year"]), default=None),
            "early_count": 0, "late_count": 0, "status": "unclassified",
            "paper_ids": [p["paper_id"] for p in unclassified], "keywords": [],
        })

    # Year/theme counts.
    year_counts = defaultdict(Counter)
    for paper in papers:
        if paper["year"]:
            year_counts[paper["year"]]["total"] += 1
            year_counts[paper["year"]][paper["theme"]] += 1
    year_rows = []
    for year in sorted(year_counts):
        row = {"year": year, "total": year_counts[year]["total"]}
        for theme in themes:
            row[theme["id"]] = year_counts[year][theme["id"]]
        if unclassified:
            row["unclassified"] = year_counts[year]["unclassified"]
        row["share_of_corpus"] = round(row["total"] / len(papers), 3)
        year_rows.append(row)

    venue_counts = Counter(str(p["venue"]) for p in papers)
    venue_rows = [{"venue": v, "papers": c, "share": round(c / len(papers), 3)}
                  for v, c in sorted(venue_counts.items(), key=lambda kv: (-kv[1], kv[0]))]
    method_counts = Counter(p["method"] for p in papers)
    method_rows = []
    for method, count in sorted(method_counts.items(), key=lambda kv: (-kv[1], kv[0])):
        early_m = sum(1 for p in papers if p["method"] == method and p["year"] and early and early[0] <= p["year"] <= early[1])
        late_m = sum(1 for p in papers if p["method"] == method and p["year"] and late and late[0] <= p["year"] <= late[1])
        method_rows.append({"method": method, "papers": count,
                            "share": round(count / len(papers), 3),
                            "early_count": early_m, "late_count": late_m,
                            "delta": late_m - early_m})

    # Representatives per theme: earliest, most cited (if citations), latest.
    reps = []
    for row in theme_rows:
        members = [p for p in papers if p["theme"] == row["theme_id"] and p["year"]]
        if not members:
            continue
        chosen = {}

        def pick(paper, criterion):
            chosen.setdefault(paper["paper_id"], []).append(criterion)

        earliest = sorted(members, key=lambda p: (p["year"], p["paper_id"]))[0]
        pick(earliest, "earliest_in_theme")
        latest = sorted(members, key=lambda p: (-p["year"], p["paper_id"]))[0]
        pick(latest, "latest_in_theme")
        cited = [p for p in members if isinstance(p["citations"], (int, float))]
        if cited:
            top = sorted(cited, key=lambda p: (-float(p["citations"]), p["paper_id"]))[0]
            pick(top, "most_cited_in_theme")
        for pid, criteria in chosen.items():
            paper = next(p for p in papers if p["paper_id"] == pid)
            reps.append({
                "theme_id": row["theme_id"], "paper_id": pid, "year": paper["year"],
                "title": paper["title"], "venue": paper["venue"],
                "method": paper["method"], "citations": paper["citations"],
                "criterion": " + ".join(criteria),
                "selection_rule": "earliest + latest + most cited (if citations supplied); not citation-only",
            })
    order = {"earliest_in_theme": 0, "latest_in_theme": 1, "most_cited_in_theme": 2}
    reps.sort(key=lambda r: (r["theme_id"],
                             order.get(r["criterion"].split(" + ")[0], 3), r["paper_id"]))

    # Claims.
    claims = []
    span = f"{min(years)}-{max(years)}" if years else "unknown years"

    def add_claim(text, metric, value, paper_ids, years_list, confidence, basis, kind="corpus_trend"):
        claims.append({
            "claim_id": f"TC{len(claims) + 1:03d}",
            "text": text,
            "metric": metric,
            "value": value,
            "years": years_list,
            "paper_ids": paper_ids,
            "scope": f"supplied corpus ({len(papers)} papers, {span})",
            "field_wide": False,
            "kind": kind,
            "confidence": confidence,
            "confidence_basis": basis,
        })

    add_claim(f"The supplied corpus contains {len(papers)} papers spanning {span}.",
              "corpus_size", len(papers), [p["paper_id"] for p in papers],
              sorted(set(years)), 0.95, ["direct count of the supplied records"])
    for row in theme_rows:
        if row["theme_id"] == "unclassified":
            continue
        add_claim(
            f"Theme '{row['label']}' contains {row['papers']} of {len(papers)} corpus papers "
            f"({row['share']:.0%}); status={row['status']} "
            f"(early {row['early_count']} vs late {row['late_count']}).",
            "theme_share", {"papers": row["papers"], "share": row["share"],
                            "status": row["status"]},
            row["paper_ids"], [row["first_year"], row["last_year"]],
            0.8 if row["papers"] >= 3 else 0.55,
            [f"{row['papers']} corpus papers assigned to this theme",
             f"period split {early} vs {late}"])
    # Method shift claim: the largest absolute early/late delta.
    if method_rows:
        shift = max(method_rows, key=lambda r: (abs(r["delta"]), r["method"]))
        add_claim(
            f"Method '{shift['method']}' shifts from {shift['early_count']} papers in the early "
            f"period to {shift['late_count']} in the late period (delta {shift['delta']:+d}).",
            "method_shift", shift, [p["paper_id"] for p in papers if p["method"] == shift["method"]],
            [early[0] if early else None, late[1] if late else None],
            0.6 if shift["papers"] < 4 else 0.75,
            ["method labels copied from the supplied records", "early/late split by corpus years"])
    # Corpus gaps: themes with no recent papers or <= 1 paper.
    for row in theme_rows:
        if row["theme_id"] == "unclassified":
            continue
        if row["status"] == "declining" or row["papers"] <= 1:
            add_claim(
                f"Corpus gap signal: theme '{row['label']}' has {row['papers']} paper(s) and "
                f"{row['late_count']} in the late period. This is a gap in the supplied corpus, "
                f"not evidence that the topic is absent from the field.",
                "corpus_gap", {"papers": row["papers"], "late_count": row["late_count"]},
                row["paper_ids"], [row["first_year"], row["last_year"]], 0.55,
                ["theme count within this corpus", "no external denominator"], kind="corpus_gap")

    # Theme-year counts CSV.
    theme_cols = ["theme_id", "label", "papers", "share", "first_year", "last_year",
                  "early_count", "late_count", "status", "paper_ids"]
    K.write_csv(out_dir / "themes.csv", theme_rows, theme_cols)
    K.write_csv(out_dir / "theme_year_counts.csv", year_rows,
                ["year", "total"] + [t["id"] for t in themes] +
                (["unclassified"] if unclassified else []) + ["share_of_corpus"])
    K.write_csv(out_dir / "venues.csv", venue_rows, ["venue", "papers", "share"])
    K.write_csv(out_dir / "methods.csv", method_rows,
                ["method", "papers", "share", "early_count", "late_count", "delta"])
    K.write_csv(out_dir / "representatives.csv", reps,
                ["theme_id", "paper_id", "year", "title", "venue", "method",
                 "citations", "criterion", "selection_rule"])
    K.write_csv(out_dir / "claims.csv", claims,
                ["claim_id", "text", "metric", "value", "years", "paper_ids", "scope",
                 "field_wide", "kind", "confidence", "confidence_basis"])
    K.write_json(out_dir / "themes.json", {"topic": topic, "themes": themes,
                                           "assignments": [{k: p[k] for k in
                                                            ("paper_id", "title", "year", "theme",
                                                             "themes_all", "theme_basis")}
                                                           for p in papers],
                                           "periods": {"early": early, "late": late}})

    lines = [f"# Frontier and trend analysis — {case_id}", "",
             f"**Topic.** {topic}", "",
             f"Corpus: {len(papers)} papers, {span}. All counts are within this corpus; "
             "no field-wide denominator is available.", "",
             "## Themes", "",
             K.md_table(theme_rows, ["theme_id", "label", "papers", "share", "first_year",
                                     "last_year", "early_count", "late_count", "status"],
                        ["ID", "Theme", "Papers", "Share", "First", "Last",
                         "Early", "Late", "Status"]), "",
             "## Year distribution", "",
             K.md_table(year_rows, ["year", "total"] + [t["id"] for t in themes] +
                        (["unclassified"] if unclassified else []),
                        ["Year", "Total"] + [t["label"] for t in themes] +
                        (["Unclassified"] if unclassified else [])), "",
             "## Venues", "",
             K.md_table(venue_rows, ["venue", "papers", "share"], ["Venue", "Papers", "Share"]), "",
             "## Methods", "",
             K.md_table(method_rows, ["method", "papers", "early_count", "late_count", "delta"],
                        ["Method", "Papers", "Early", "Late", "Delta"]), "",
             "## Representative works", "",
             K.md_table(reps, ["theme_id", "paper_id", "year", "criterion", "title"],
                        ["Theme", "Paper", "Year", "Criterion", "Title"]), "",
             "## Claims", ""]
    for claim in claims:
        lines.append(f"### {claim['claim_id']} · {claim['kind']} · confidence {claim['confidence']}")
        lines.append("")
        lines.append(claim["text"])
        lines.append("")
        lines.append("Scope: " + claim["scope"] + ". Field-wide: false.")
        lines.append("")
    lines += ["## Limits", "",
              "- All trends are normalised to the supplied corpus; the corpus is not a complete field sample.",
              "- Theme assignment is keyword-based (title weight 2, abstract 1) or explicit.",
              "- Emergence/decline is a period-count heuristic, not a causal claim.",
              "- Representative selection is earliest + latest + most cited, not citation-only.",
              "- No citation database, no external denominator, no network."]
    K.write_text(out_dir / "trends.md", "\n".join(lines))

    status = "ok"
    if len(papers) < 3 or not years or len(set(years)) < 2 or unclassified:
        status = "partial"
    unclassified_ids = [p["paper_id"] for p in unclassified]
    counts = {
        "papers": len(papers),
        "years": len(set(years)),
        "year_min": min(years) if years else None,
        "year_max": max(years) if years else None,
        "themes": len(themes),
        "unclassified": len(unclassified),
        "claims": len(claims),
        "representatives": len(reps),
        "methods": len(method_rows),
        "venues": len(venue_rows),
    }
    result.update({
        "status": status,
        "topic": topic,
        "corpus": {
            "papers": len(papers),
            "years": sorted(set(years)),
            "year_min": min(years) if years else None,
            "year_max": max(years) if years else None,
            "early_period": list(early) if early else None,
            "late_period": list(late) if late else None,
            "normalization": "all counts and shares are within the supplied corpus; no field-wide denominator",
        },
        "papers": [{k: v for k, v in p.items() if k != "abstract"} for p in papers],
        "themes": theme_rows,
        "theme_year_counts": year_rows,
        "venues": venue_rows,
        "methods": method_rows,
        "representatives": reps,
        "claims": claims,
        "counts": counts,
        "outputs": {"trends": "trends.md", "themes": "themes.csv",
                    "theme_year_counts": "theme_year_counts.csv",
                    "venues": "venues.csv", "methods": "methods.csv",
                    "representatives": "representatives.csv", "claims": "claims.csv"},
    })
    result["evidence"] = [
        {"claim": f"{len(papers)} papers counted", "source": "themes.csv",
         "locator": "paper_ids column"},
        {"claim": "theme-year distribution", "source": "theme_year_counts.csv",
         "locator": "rows year=YYYY"},
        {"claim": "representatives selected by explicit rule", "source": "representatives.csv",
         "locator": "criterion column"},
    ]
    if unclassified_ids:
        result["uncertainty"].append(
            f"{len(unclassified_ids)} paper(s) could not be assigned to a theme: {unclassified_ids}")
    if len(set(years)) < 2:
        result["uncertainty"].append("Fewer than two distinct years; trend claims are not reliable.")
    result["uncertainty"].append(
        "Counts are normalised to the supplied corpus only; no field-wide prevalence or citation coverage is claimed.")
    result["summary"] = (
        f"Clustered {len(papers)} papers into {len(themes)} themes across {span}; "
        f"theme statuses: " +
        ", ".join(f"{r['theme_id']}={r['status']}" for r in theme_rows) +
        f"; {len(claims)} corpus-scoped claims and {len(reps)} representatives.")
    if args.stage == "finalize":
        K.add_change(result, "finalize")

    K.finalize(result, out_dir, case, input_dir,
               artifacts=[(out_dir / "trends.md", "report"),
                          (out_dir / "themes.csv", "themes"),
                          (out_dir / "theme_year_counts.csv", "counts"),
                          (out_dir / "venues.csv", "venues"),
                          (out_dir / "methods.csv", "methods"),
                          (out_dir / "representatives.csv", "representatives"),
                          (out_dir / "claims.csv", "claims")],
               summary=result["summary"],
               alias_map={"trends": "claims", "themes": "themes",
                          "theme_year_counts": "theme_year_counts",
                          "venues": "venues", "methods": "methods",
                          "representatives": "representatives"})
    print(json.dumps({"status": status, "papers": len(papers), "themes": len(themes),
                      "claims": len(claims), "out": str(out_dir)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
