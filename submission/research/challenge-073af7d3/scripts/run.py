#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic Temporal Statistics, Topic Evolution & Frontier Builder (challenge-073af7d3)."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import intake as INTAKE  # noqa: E402

CHALLENGE_ID = "challenge-073af7d3"
VERSION = "2.0.0"


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def write_csv(path: Path, rows: list[dict], cols: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            out = {}
            for c in cols:
                v = r.get(c)
                if isinstance(v, list):
                    out[c] = "; ".join(str(x) for x in v)
                elif isinstance(v, dict):
                    out[c] = json.dumps(v, ensure_ascii=False)
                elif v is None:
                    out[c] = ""
                else:
                    out[c] = v
            w.writerow(out)


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


def compute_time_windows(papers: list[dict]) -> dict:
    """Deterministically compute annual counts, period splits, growth rates, and inflection candidates."""
    unique_papers = [p for p in papers if not p.get("duplicate_of")]
    dated = [p for p in unique_papers if isinstance(p.get("year"), int)]
    missing_year_ids = [p["paper_id"] for p in unique_papers if not isinstance(p.get("year"), int)]
    n_total = len(unique_papers)

    if not dated:
        return {
            "year_span": None,
            "periods": {},
            "annual_series": [],
            "missing_year_ids": missing_year_ids,
            "inflection_signals": [],
            "method_shifts": [],
        }

    years = sorted(p["year"] for p in dated)
    lo, hi = years[0], years[-1]
    mid = lo + (hi - lo) // 2
    early_range = [lo, mid]
    late_range = [mid + 1, hi] if hi > lo else [lo, hi]

    by_year = defaultdict(list)
    for p in dated:
        by_year[p["year"]].append(p)

    annual_series = []
    prev_n = None
    inflections = []
    for y in range(lo, hi + 1):
        ps = by_year.get(y, [])
        cnt = len(ps)
        share = round(cnt / max(len(dated), 1), 4)
        delta = (cnt - prev_n) if prev_n is not None else None
        themes_y = Counter(p.get("primary_theme") or "unclassified" for p in ps)
        annual_series.append({
            "year": y,
            "count": cnt,
            "dated_corpus_share": share,
            "yoy_delta": delta,
            "theme_counts": dict(sorted(themes_y.items())),
            "paper_ids": [p["paper_id"] for p in ps],
        })
        if prev_n is not None and abs(cnt - prev_n) >= 2:
            inflections.append({
                "year": y,
                "delta": cnt - prev_n,
                "direction": "upturn" if cnt > prev_n else "downturn",
                "caution": "Finite-corpus step change; distinguish sampling fluctuation from field inflection.",
            })
        prev_n = cnt

    # Method shifts between early and late windows
    methods = sorted({str(p.get("method_family") or "not_reported") for p in dated})
    method_shifts = []
    for m in methods:
        e_n = sum(1 for p in dated if str(p.get("method_family") or "not_reported") == m and early_range[0] <= p["year"] <= early_range[1])
        l_n = sum(1 for p in dated if str(p.get("method_family") or "not_reported") == m and late_range[0] <= p["year"] <= late_range[1]) if hi > lo else e_n
        method_shifts.append({
            "method_family": m,
            "total": sum(1 for p in dated if str(p.get("method_family") or "not_reported") == m),
            "early_count": e_n,
            "late_count": l_n,
            "delta": l_n - e_n,
        })
    method_shifts.sort(key=lambda x: (-abs(x["delta"]), -x["total"], x["method_family"]))

    return {
        "year_span": [lo, hi],
        "periods": {"early": early_range, "late": late_range},
        "dated_works": len(dated),
        "total_unique_works": n_total,
        "missing_year_ids": missing_year_ids,
        "annual_series": annual_series,
        "inflection_signals": inflections,
        "method_shifts": method_shifts,
    }


def compute_theme_stats(papers: list[dict], themes_plan: list[dict], periods: dict) -> list[dict]:
    unique_papers = [p for p in papers if not p.get("duplicate_of")]
    n_total = max(len(unique_papers), 1)
    early = periods.get("early")
    late = periods.get("late")
    by_tid = {t.get("theme_id"): dict(t) for t in themes_plan if isinstance(t, dict) and t.get("theme_id")}

    # Ensure every theme referenced by papers exists
    for p in unique_papers:
        tid = p.get("primary_theme") or "unclassified"
        if tid not in by_tid:
            by_tid[tid] = {"theme_id": tid, "label": tid, "evolution_pattern": "unclassified", "phase_transitions": "", "terminology_drift": []}

    rows = []
    for tid, tmeta in by_tid.items():
        members = [p for p in unique_papers if (p.get("primary_theme") or "unclassified") == tid]
        yrs = sorted(p["year"] for p in members if isinstance(p.get("year"), int))
        e_n = sum(1 for p in members if isinstance(p.get("year"), int) and early and early[0] <= p["year"] <= early[1])
        l_n = sum(1 for p in members if isinstance(p.get("year"), int) and late and late[0] <= p["year"] <= late[1]) if (early != late) else e_n
        computed_status = "absent" if not members else (
            "emerging" if (e_n == 0 and l_n > 0) else (
                "declining" if (e_n > 0 and l_n == 0) or (l_n < 0.5 * e_n) else (
                    "growing" if (l_n > 1.5 * e_n) else "stable"
                )
            )
        )
        rows.append({
            "theme_id": tid,
            "label": tmeta.get("label") or tid,
            "works_count": len(members),
            "corpus_share": round(len(members) / n_total, 4),
            "first_year": yrs[0] if yrs else None,
            "last_year": yrs[-1] if yrs else None,
            "early_count": e_n,
            "late_count": l_n,
            "computed_period_status": computed_status,
            "evolution_pattern": tmeta.get("evolution_pattern") or computed_status,
            "phase_transitions": tmeta.get("phase_transitions") or "",
            "terminology_drift": tmeta.get("terminology_drift") or [],
            "paper_ids": [p["paper_id"] for p in members],
        })
    rows.sort(key=lambda x: (-x["works_count"], x["theme_id"]))
    return rows


def fallback_papers_from_case(case: dict, inventory: dict) -> list[dict]:
    raw = []
    for k in ("papers", "records", "corpus", "studies", "items", "documents", "sources"):
        if isinstance(case.get(k), list) and case[k]:
            raw = [x for x in case[k] if isinstance(x, dict)]
            break
    out = []
    for idx, r in enumerate(raw, 1):
        yv = r.get("year") or r.get("publication_year") or r.get("date")
        yr = None
        if yv is not None:
            m = re.search(r"(19|20)\d{2}", str(yv))
            yr = int(m.group(0)) if m else None
        out.append({
            "paper_id": str(r.get("paper_id") or r.get("id") or f"P{idx:02d}"),
            "file_id": None,
            "title": str(r.get("title") or r.get("name") or f"Record {idx}"),
            "year": yr,
            "date_basis": "supplied_metadata" if yr else "unknown",
            "venue": str(r.get("venue") or r.get("journal") or "not_reported"),
            "primary_theme": str(r.get("theme") or "unclassified"),
            "secondary_themes": [],
            "method_family": str(r.get("method") or r.get("design") or "not_reported").lower().replace(" ", "_"),
            "citations": r.get("citations") if isinstance(r.get("citations"), (int, float)) else None,
            "duplicate_of": None,
            "terminology_used": [],
            "key_finding": str(r.get("abstract") or "")[:200],
        })
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Frontier & Trend Analysis Engine")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--plan", default=None)
    ap.add_argument("--task", default=None)
    ap.add_argument("--stage", default="finalize")
    args = ap.parse_args(argv)

    in_arg = Path(args.input)
    input_dir = in_arg.parent if in_arg.is_file() else in_arg
    work_dir = Path(args.work)
    out_dir = Path(args.out)
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    inv_path = work_dir / "inventory.json"
    if not inv_path.exists():
        INTAKE.run_intake(input_dir, work_dir, out_dir, CHALLENGE_ID)
    inventory = json.loads(inv_path.read_text(encoding="utf-8"))
    case_path = input_dir / "case.json"
    case = json.loads(case_path.read_text(encoding="utf-8-sig")) if case_path.exists() else {}
    case_id = inventory.get("case_id", "unknown")
    contract = inventory.get("output_contract", {"raw": None, "fields": {}})

    plan_path = Path(args.plan) if args.plan else (work_dir / "trend_plan.json")
    plan = json.loads(plan_path.read_text(encoding="utf-8")) if plan_path.exists() else {}
    used_agent_plan = bool(plan)

    papers = plan.get("papers") if isinstance(plan.get("papers"), list) else fallback_papers_from_case(case, inventory)
    time_trends = compute_time_windows(papers)
    theme_evolution = compute_theme_stats(papers, plan.get("themes") or [], time_trends.get("periods") or {})
    reps = plan.get("representative_works") or []
    evidence = plan.get("evidence_records") or []
    conflicts = plan.get("conflicts") or []
    gaps = plan.get("research_gaps") or []
    claims = plan.get("synthesized_claims") or []
    sub_qs = plan.get("problem_decomposition") or []
    retrieval_cov = plan.get("retrieval_coverage") or {
        "corpus_records_total": len(papers),
        "unique_works_total": sum(1 for p in papers if not p.get("duplicate_of")),
        "year_span_observed": time_trends.get("year_span"),
        "live_search_executed": False,
        "scope_bounds": "Finite supplied corpus snapshot only; field_wide=false.",
    }
    retrieval_cov["live_search_executed"] = False

    # Enforce field_wide=false on all claims
    for cl in claims:
        cl["field_wide"] = False

    status_val = "empty" if not papers else ("ok" if (used_agent_plan and evidence and claims) else "partial")
    uncertainty = list(plan.get("uncertainty") or [])
    if time_trends.get("missing_year_ids"):
        uncertainty.append({"kind": "missing_year", "paper_ids": time_trends["missing_year_ids"], "detail": "Excluded from annual time-series counts; never imputed."})
    if not used_agent_plan:
        uncertainty.append({"kind": "fallback_mode", "detail": "Deterministic fallback ran without agent trend_plan.json."})

    result = {
        "case_id": case_id,
        "challenge_id": CHALLENGE_ID,
        "skill_version": VERSION,
        "status": status_val,
        "live_search": False,
        "field_wide": False,
        "topic": plan.get("topic") or case.get("topic") or case.get("research_question") or "Research frontier and trend analysis",
        "date_basis_disclosure": plan.get("date_basis_disclosure") or "Year statistics reflect dates explicitly reported in supplied sources; preprint vs published distinctions preserved.",
        "summary": (
            f"Analyzed {time_trends['total_unique_works']} unique works across observed span {time_trends['year_span']} "
            f"into {len(theme_evolution)} theme(s), {len(reps)} multi-criterion representative work(s), "
            f"{len(conflicts)} decomposed conflict(s), {len(gaps)} bounded research gap(s), and {len(evidence)} verbatim evidence anchor(s) (field_wide=false)."
        ),
        "counts": {
            "total_records": len(papers),
            "unique_works": time_trends["total_unique_works"],
            "dated_works": time_trends.get("dated_works", 0),
            "themes": len(theme_evolution),
            "representative_works": len(reps),
            "evidence_records": len(evidence),
            "conflicts": len(conflicts),
            "research_gaps": len(gaps),
            "synthesized_claims": len(claims),
        },
        "problem_decomposition": sub_qs,
        "retrieval_coverage": retrieval_cov,
        "time_trends": time_trends,
        "topic_evolution": theme_evolution,
        "representative_works": reps,
        "conflicts": conflicts,
        "research_gaps": gaps,
        "synthesized_claims": claims,
        "evidence_records": evidence,
        "papers": papers,
        "operations_log": "operations.jsonl",
        "sources": inventory.get("files", []),
        "uncertainty": uncertainty,
        "change_records": [{"timestamp": now_iso(), "action": "build_frontier_trend_deliverables", "used_agent_plan": used_agent_plan}],
        "output_contract": contract.get("raw"),
    }

    overrides = plan.get("contract_overrides") or {}
    if isinstance(overrides, dict):
        for k, v in overrides.items():
            result[k] = v
    for fk, fmeta in (contract.get("fields") or {}).items():
        if fk not in result:
            if fk in ("themes", "trends", "evolution"):
                result[fk] = theme_evolution
            elif fk in ("representatives", "key_works"):
                result[fk] = reps
            elif fk in ("gaps", "open_problems"):
                result[fk] = gaps
            elif fk in ("claims", "conclusions"):
                result[fk] = claims
            else:
                result[fk] = INTAKE.default_value_for_type(fmeta.get("type"))

    INTAKE.atomic_write_json(out_dir / "result.json", result)
    write_csv(out_dir / "time_series.csv", time_trends.get("annual_series") or [], ["year", "count", "dated_corpus_share", "yoy_delta", "paper_ids", "theme_counts"])
    write_csv(out_dir / "topic_evolution.csv", theme_evolution, ["theme_id", "label", "works_count", "corpus_share", "first_year", "last_year", "early_count", "late_count", "evolution_pattern", "phase_transitions"])
    write_csv(out_dir / "representatives.csv", reps, ["paper_id", "phase_or_theme", "criteria", "selection_rationale", "evidence_ids"])
    write_jsonl(out_dir / "evidence.jsonl", evidence)
    write_jsonl(out_dir / "claims.jsonl", claims)

    md = [
        f"# Research Frontier & Trend Analysis — `{case_id}`",
        "",
        f"- **Topic**: {result['topic']}",
        f"- **Scope**: Finite corpus ({time_trends['total_unique_works']} unique works, span `{time_trends['year_span']}`, `field_wide=false`, `live_search=false`)",
        f"- **Date Basis**: {result['date_basis_disclosure']}",
        "",
        "## 1. Temporal Trends",
        "| Year | Works | Corpus Share | YoY Delta |",
        "|---:|---:|---:|---:|",
    ]
    for row in time_trends.get("annual_series") or []:
        md.append(f"| {row['year']} | {row['count']} | {row['dated_corpus_share']} | {row['yoy_delta'] if row['yoy_delta'] is not None else '-'} |")
    md.extend(["", "## 2. Topic Evolution & Terminology Drift"])
    for t in theme_evolution:
        md.append(f"- **{t['label']} (`{t['theme_id']}`)**: {t['works_count']} works ({t['corpus_share']*100:.1f}%), {t['first_year']}–{t['last_year']}, early={t['early_count']} -> late={t['late_count']} (`{t['evolution_pattern']}`). {t['phase_transitions']}")
    md.extend(["", "## 3. Multi-Criterion Representative Works"])
    for r in reps:
        md.append(f"- **`{r.get('paper_id')}`** [{r.get('phase_or_theme')}] ({', '.join(r.get('criteria') or [])}): {r.get('selection_rationale')}")
    md.extend(["", "## 4. Decomposed Conflicts & Research Gaps"])
    for cf in conflicts:
        md.append(f"- **Conflict `{cf.get('conflict_id')}`** (`{cf.get('classification')}`): {cf.get('explanation')}")
    for g in gaps:
        md.append(f"- **Gap `{g.get('gap_id')}`** (`{g.get('gap_type')}`): {g.get('statement')} — *Bounds*: {g.get('tested_scope_and_exclusions')}")
    INTAKE.atomic_write_text(out_dir / "trends_report.md", "\n".join(md))

    INTAKE.append_op(work_dir, {"phase": "finalize", "action": "build_frontier_trend_deliverables", "counts": result["counts"]})
    print(json.dumps({"ok": True, "case_id": case_id, "status": status_val, "counts": result["counts"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
