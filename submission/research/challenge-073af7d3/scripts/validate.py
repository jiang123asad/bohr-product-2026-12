#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the frontier/trend package."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import skillkit as K  # noqa: E402

OVERCLAIM = re.compile(
    r"the literature shows|the field has|field-wide|globally|worldwide|all studies|"
    r"proves that|definitively|文献表明|领域普遍|全球范围", re.I)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="/input/case.json")
    parser.add_argument("--result", default="/app/output/result.json")
    parser.add_argument("--report", default="")
    args = parser.parse_args(argv)

    errors, warnings = [], []
    result_path = Path(args.result)
    if not result_path.exists():
        print(json.dumps({"ok": False, "errors": ["result.json missing"], "warnings": []}))
        return 1
    result = json.loads(result_path.read_text(encoding="utf-8"))
    case_path = Path(args.input)
    if not case_path.exists():
        errors.append("case.json missing")
        case = {}
    else:
        case, err = K.load_case(case_path)
        if err:
            errors.append(err)
            case = {}

    if result.get("status") not in ("ok", "partial", "empty", "error"):
        errors.append("invalid status")
    if str(result.get("case_id")) != str(K.get_case_id(case)):
        errors.append("case_id mismatch")
    if result.get("challenge_id") != "challenge-073af7d3":
        errors.append("challenge_id mismatch")
    if K.get_contract(case) is not None and result.get("output_contract") != K.get_contract(case):
        errors.append("output_contract not preserved verbatim")

    raw_papers = K.as_records(case, ("papers", "records", "corpus", "studies", "items",
                                     "documents", "articles"))
    input_ids = [str(K.first_value(p, ("paper_id", "id", "doi", "title")) or f"P{i + 1:03d}")
                 for i, p in enumerate(raw_papers)]
    papers = result.get("papers") or []
    out_ids = [str(p.get("paper_id")) for p in papers]
    if sorted(input_ids) != sorted(out_ids):
        errors.append(f"paper coverage mismatch: missing={sorted(set(input_ids) - set(out_ids))[:6]} "
                      f"extra={sorted(set(out_ids) - set(input_ids))[:6]}")
    theme_ids = [t.get("theme_id") for t in result.get("themes") or []]
    if len(theme_ids) != len(set(theme_ids)):
        errors.append("duplicate theme ids")
    for paper in papers:
        if paper.get("theme") not in theme_ids:
            errors.append(f"{paper.get('paper_id')}: theme {paper.get('theme')} not in theme table")

    # Recompute theme counts from papers.
    by_theme = Counter(str(p.get("theme")) for p in papers)
    years = [p.get("year") for p in papers if isinstance(p.get("year"), int)]
    if years:
        mid = min(years) + (max(years) - min(years)) // 2
        early = (min(years), mid)
        late = (mid + 1, max(years))
    else:
        early = late = None
    for theme in result.get("themes") or []:
        tid = theme.get("theme_id")
        members = [p for p in papers if p.get("theme") == tid]
        if theme.get("papers") != len(members):
            errors.append(f"theme {tid}: papers={theme.get('papers')} != {len(members)}")
        if by_theme.get(tid, 0) != len(members):
            errors.append(f"theme {tid}: paper assignment count mismatch")
        e_n = sum(1 for p in members if early and isinstance(p.get("year"), int) and early[0] <= p["year"] <= early[1])
        l_n = sum(1 for p in members if late and isinstance(p.get("year"), int) and late[0] <= p["year"] <= late[1])
        if theme.get("early_count") != e_n or theme.get("late_count") != l_n:
            errors.append(f"theme {tid}: early/late counts do not recompute")
        expected_status = "stable"
        if not members:
            expected_status = "absent"
        elif e_n == 0 and l_n > 0:
            expected_status = "emerging"
        elif e_n > 0 and l_n == 0:
            expected_status = "declining"
        elif l_n < e_n * 0.5:
            expected_status = "declining"
        elif l_n > e_n * 1.5:
            expected_status = "growing"
        if theme.get("status") != expected_status:
            errors.append(f"theme {tid}: status={theme.get('status')} != {expected_status}")
        if theme.get("share") is not None and papers:
            if abs(float(theme["share"]) - len(members) / len(papers)) > 0.01:
                errors.append(f"theme {tid}: share does not match counts")

    year_rows = result.get("theme_year_counts") or []
    counts_by_year = Counter(p.get("year") for p in papers if isinstance(p.get("year"), int))
    for row in year_rows:
        year = row.get("year")
        if counts_by_year.get(year) != row.get("total"):
            errors.append(f"year {year}: total != paper count")
        theme_sum = sum(int(row.get(t) or 0) for t in theme_ids)
        if theme_sum != row.get("total"):
            errors.append(f"year {year}: theme columns sum to {theme_sum}, total={row.get('total')}")
        for tid in theme_ids:
            expected = sum(1 for p in papers if p.get("year") == year and p.get("theme") == tid)
            if int(row.get(tid) or 0) != expected:
                errors.append(f"year {year} theme {tid}: count mismatch")
    if sum(r.get("total", 0) for r in year_rows) != len([p for p in papers if isinstance(p.get("year"), int)]):
        errors.append("year table total does not sum to dated papers")

    for venue in result.get("venues") or []:
        expected = sum(1 for p in papers if str(p.get("venue")) == str(venue.get("venue")))
        if venue.get("papers") != expected:
            errors.append(f"venue {venue.get('venue')}: count mismatch")
    for method in result.get("methods") or []:
        expected = sum(1 for p in papers if str(p.get("method")) == str(method.get("method")))
        if method.get("papers") != expected:
            errors.append(f"method {method.get('method')}: count mismatch")

    valid_ids = set(out_ids)
    for claim in result.get("claims") or []:
        cid = claim.get("claim_id")
        if claim.get("field_wide") is not False:
            errors.append(f"{cid}: field_wide must be false")
        if "supplied corpus" not in str(claim.get("scope", "")):
            errors.append(f"{cid}: scope must name the supplied corpus")
        if not claim.get("confidence_basis"):
            errors.append(f"{cid}: missing confidence_basis")
        if not (0 <= float(claim.get("confidence", -1)) <= 1):
            errors.append(f"{cid}: confidence out of range")
        for pid in claim.get("paper_ids") or []:
            if pid not in valid_ids:
                errors.append(f"{cid}: unknown paper id {pid}")
        if OVERCLAIM.search(str(claim.get("text", ""))):
            errors.append(f"{cid}: overclaiming language in a corpus-scoped claim")
        if claim.get("kind") not in ("corpus_trend", "corpus_gap"):
            errors.append(f"{cid}: invalid kind")

    reps = result.get("representatives") or []
    by_id = {p.get("paper_id"): p for p in papers}
    rep_keys = set()
    for rep in reps:
        key = (rep.get("theme_id"), rep.get("paper_id"))
        if key in rep_keys:
            errors.append(f"duplicate representative {key}")
        rep_keys.add(key)
        paper = by_id.get(rep.get("paper_id"))
        if not paper:
            errors.append(f"representative unknown paper {rep.get('paper_id')}")
            continue
        if paper.get("theme") != rep.get("theme_id"):
            errors.append(f"representative {key}: theme mismatch")
        if "selection_rule" not in rep:
            errors.append(f"representative {key}: missing selection_rule")
    for tid in theme_ids:
        members = [p for p in papers if p.get("theme") == tid]
        if not members:
            continue
        chosen = [r for r in reps if r.get("theme_id") == tid]
        if not chosen:
            errors.append(f"theme {tid}: no representative")
            continue
        criteria = " ".join(str(r.get("criterion")) for r in chosen)
        if "earliest_in_theme" not in criteria:
            errors.append(f"theme {tid}: earliest representative missing")
        if "latest_in_theme" not in criteria:
            errors.append(f"theme {tid}: latest representative missing")

    counts = result.get("counts") or {}
    expected_counts = {
        "papers": len(papers),
        "themes": len(theme_ids),
        "claims": len(result.get("claims") or []),
        "representatives": len(reps),
        "venues": len(result.get("venues") or []),
        "methods": len(result.get("methods") or []),
    }
    for key, value in expected_counts.items():
        if counts.get(key) != value:
            errors.append(f"counts.{key}={counts.get(key)} != {value}")
    if result.get("status") == "ok" and len(set(years)) < 2:
        errors.append("status ok with fewer than two distinct years")

    report = {"ok": not errors, "errors": errors, "warnings": warnings,
              "checked": {"papers": len(papers), "themes": len(theme_ids),
                          "claims": len(result.get("claims") or []),
                          "representatives": len(reps)}}
    if errors:
        result["validation"] = {"ok": False, "errors": errors}
        K.write_json(result_path, result)
    if args.report:
        K.write_json(Path(args.report), report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
