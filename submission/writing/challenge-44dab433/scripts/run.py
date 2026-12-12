#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Remove redundant defensive language while retaining necessary limitations.

For every defensive span the Skill records a keep/remove/rewrite decision and a
material-grounded reason.  Design limitations, negative results, genuine
uncertainty and scope conditions are kept; repeated disclaimers, empty framing,
double hedges and unsourced alternative explanations are removed.  A change
that would delete a number or a citation is blocked.

Outputs: ``revised.md``, ``diff.patch``, ``rationale.csv``,
``fidelity_report.json`` and ``result.json``.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402
import defensive  # noqa: E402

CHALLENGE_ID = "challenge-44dab433"


def locate_manuscript(case: dict, docs: list[core.Doc]) -> tuple[str, str]:
    for key in ("manuscript", "draft", "text", "source_text"):
        val = case.get(key)
        if isinstance(val, str) and len(val.strip()) > 40:
            return val, f"case.json:{key}"
    for key in ("manuscript_file", "draft_file", "source_file"):
        val = case.get(key)
        if isinstance(val, str):
            for doc in docs:
                if doc.path and Path(doc.path).name == Path(val).name:
                    return doc.text, doc.path
            p = Path(val)
            if p.is_file():
                text, _ = core.read_text(p)
                return text, str(p)
    prose = [d for d in docs if d.kind in ("md", "markdown", "txt", "text", "docx")
             and not any(h in d.name.lower() for h in
                         ("evidence", "record", "source", "note", "limitation", "method"))]
    if prose:
        chosen = max(prose, key=lambda d: len(d.text))
        return chosen.text, chosen.path or chosen.doc_id
    return "", ""


def collect_evidence(case: dict, docs: list[core.Doc], manuscript_name: str) -> str:
    parts = []
    for key in ("materials", "evidence", "research_records", "records",
                "limitations", "notes", "observations"):
        val = case.get(key)
        if isinstance(val, list):
            for item in val:
                if isinstance(item, dict):
                    text = item.get("text") or item.get("content") or item.get("note") or ""
                    if text:
                        parts.append(str(text))
                elif isinstance(item, str):
                    parts.append(item)
    for doc in docs:
        if doc.path == manuscript_name or doc.kind == "json":
            continue
        if any(h in doc.name.lower() for h in
               ("evidence", "record", "limitation", "method", "note", "source")):
            parts.append(doc.text)
    return "\n".join(parts)


def decide_issues(issues: list[dict]) -> list[dict]:
    for issue in issues:
        kind = issue["kind"]
        issue["original_kind"] = kind
        if kind == "necessary":
            issue["action"] = "keep"
            issue["final_reason"] = issue["reason"]
        elif kind == "redundant":
            if issue.get("replacement"):
                issue["action"] = "rewrite"
            else:
                issue["action"] = "remove"
            issue["final_reason"] = issue["reason"]
        elif kind == "overgeneralized":
            issue["action"] = "rewrite"
            issue["final_reason"] = "replace a universal quantifier with the tested scope"
        elif kind == "unverified":
            issue["action"] = "remove_unverified"
            issue["final_reason"] = ("materials mark this as unverified; stating it as a study "
                                     "defect would invent evidence")
            issue["kind"] = "redundant"
        else:
            issue["action"] = "flag"
            issue["final_reason"] = "ambiguous; keep for author review"
    return issues


def apply_safely(paragraph: str, issues: list[dict]) -> tuple[str, list[dict], bool]:
    """Apply edits unless they remove a number or citation."""
    before_numbers = set(core.extract_numbers(paragraph))
    before_cites = set(core.extract_citations(paragraph))
    revised = defensive.apply_issues_to_paragraph(paragraph, issues)
    after_numbers = set(core.extract_numbers(revised))
    after_cites = set(core.extract_citations(revised))
    blocked = False
    if not before_numbers <= after_numbers or not before_cites <= after_cites:
        blocked = True
        for issue in issues:
            if issue["action"] in ("remove", "rewrite", "remove_unverified"):
                issue["action"] = "keep"
                issue["final_reason"] += " [blocked: edit would remove a number or citation]"
        return paragraph, issues, blocked
    return revised, issues, blocked


def main(argv: list[str] | None = None) -> int:
    args = core.cli_defaults(argv)
    ctx = core.read_context(args.input, args.task, args.out, args.work, args.materials)
    out = ctx["out_dir"]
    if ctx["error"]:
        core.error_result(ctx, CHALLENGE_ID, out)
        return 0
    case = ctx["case"] if isinstance(ctx["case"], dict) else {}
    case_id = core.case_identity(case)
    docs = core.discover_documents(ctx["input_path"], case,
                                   [ctx["materials"]] if ctx["materials"] else [])
    if ctx.get("task_path"):
        task_resolved = Path(ctx["task_path"]).resolve()
        docs = [d for d in docs if not (d.path and Path(d.path).resolve() == task_resolved)]
    ctx["docs"] = docs
    manuscript, manuscript_name = locate_manuscript(case, docs)
    evidence_text = collect_evidence(case, docs, manuscript_name)

    result = core.new_result(case, CHALLENGE_ID, case_id, status="ok")
    result.update({"manuscript": "", "original_manuscript": manuscript,
                   "revised_manuscript": "", "diff_text": "",
                   "rationale": [], "fidelity": {}, "counts": {},
                   "coverage": {}, "missing": [], "uncertainty": []})
    if not manuscript.strip():
        result["status"] = "empty"
        result["summary"] = "No manuscript was supplied; nothing was edited."
        result["missing"] = ["manuscript"]
        result["uncertainty"] = ["No text was fabricated."]
        write_outputs(ctx, result, "", "", [], {})
        return 0

    issues = decide_issues(defensive.classify_text(manuscript, evidence_text))
    # A specific limitation with no defensive phrase of its own is still a
    # decided span: keep it and show the author that it was checked.
    for unit in defensive.sentence_units(manuscript):
        if not defensive.has_any(defensive.LIMITATION_CUES, unit["text"]):
            continue
        if any(i["paragraph"] == unit["paragraph"] and i["sentence"] == unit["sentence"]
               for i in issues):
            continue
        issues.append({
            "issue_id": f"L{len(issues) + 1:04d}",
            "paragraph": unit["paragraph"], "sentence": unit["sentence"],
            "sentence_start": unit["start"], "sentence_end": unit["end"],
            "span_start": unit["start"], "span_end": unit["end"],
            "span": unit["text"], "category": "retained_limitation",
            "sentence_text": unit["text"], "kind": "necessary",
            "original_kind": "necessary", "action": "keep",
            "reason": "specific limitation or negative result; retained",
            "final_reason": "specific limitation or negative result; retained",
            "replacement": unit["text"], "risk": "low",
            "evidence": {"score": 0.0, "supported": False, "shared": []},
            "locator": f"P{unit['paragraph']:02d}§{unit['sentence']:02d}",
        })
    paragraphs = core.split_paragraphs(manuscript)
    by_para: dict[int, list[dict]] = {}
    for issue in issues:
        by_para.setdefault(issue["paragraph"], []).append(issue)

    revised_paragraphs = []
    blocked_count = 0
    for idx, para in enumerate(paragraphs, 1):
        if para.strip().startswith("#"):
            revised_paragraphs.append(para)
            continue
        para_issues = by_para.get(idx, [])
        new_para, para_issues, blocked = apply_safely(para, para_issues)
        if blocked:
            blocked_count += 1
        revised_paragraphs.append(new_para)
    revised = "\n\n".join(p for p in revised_paragraphs if p.strip())

    edits_path = Path(args.edits) if args.edits else None
    if edits_path and edits_path.exists():
        revised = edits_path.read_text(encoding="utf-8-sig")
        result["edits_source"] = str(edits_path)
        result["uncertainty"].append(
            "An agent-supplied revised manuscript replaced the deterministic edit; "
            "remaining defensive spans are listed in the rationale and re-lint.")
        re_lint = defensive.classify_text(revised, evidence_text)
        for issue in re_lint:
            issue.setdefault("action", "flag")
            issue["record_id"] = "agent_revision"
            issue["original_kind"] = issue["kind"]
            issue["final_reason"] = "remaining defensive span in the agent revision"
            result["rationale"].append(rationale_row(issue, before="", after=""))

    # rationale for the deterministic issues (or before agent override)
    if not (edits_path and edits_path.exists()):
        for issue in issues:
            result["rationale"].append(rationale_row(issue, before=issue["span"],
                                                     after=issue.get("replacement", "")))

    result["manuscript"] = revised
    result["main_result"] = revised
    result["revised_manuscript"] = revised
    result["diff_text"] = core.unified_diff(manuscript, revised, "original.md", "revised.md")
    result["fidelity"] = fidelity_report(manuscript, revised, issues)
    counts = Counter(r["action"] for r in result["rationale"])
    result["counts"] = {
        "issues": len(issues),
        "keep": counts.get("keep", 0),
        "remove": counts.get("remove", 0),
        "rewrite": counts.get("rewrite", 0),
        "flag": counts.get("flag", 0),
        "remove_unverified": counts.get("remove_unverified", 0),
        "blocked": blocked_count,
    }
    necessary = [i for i in issues if i["original_kind"] == "necessary"]
    retained = fidelity_necessary_retained(revised, necessary)
    result["fidelity"]["necessary_limitations"] = {
        "total": len(necessary), "retained": retained,
        "ok": retained == len(necessary),
    }
    result["fidelity"]["ok"] = bool(result["fidelity"].get("ok")) and retained == len(necessary)
    result["coverage"] = {
        "paragraphs": len(paragraphs),
        "issues": len(issues),
        "necessary": len(necessary),
        "redundant": sum(1 for i in issues if i["original_kind"] == "redundant"),
        "unverified": sum(1 for i in issues if i["original_kind"] == "unverified"),
        "needs_review": sum(1 for i in issues if i["original_kind"] == "needs_review"),
        "changed": manuscript != revised,
    }
    if result["counts"].get("flag") or result["counts"].get("remove_unverified") or blocked_count:
        result["status"] = "partial"
        result["uncertainty"].append(
            "Some spans were kept for author review, removed as unverified, or blocked by the "
            "number/citation safeguard; see rationale.csv.")
    if not result["fidelity"]["ok"]:
        result["status"] = "partial"
        result["uncertainty"].append("The fidelity check did not pass; inspect fidelity_report.json.")
    if not issues:
        result["uncertainty"].append("No defensive span was detected; the manuscript was left unchanged.")
    result["missing"] = [f"review:{i['issue_id']}" for i in issues
                         if i.get("action") == "flag"]
    result["summary"] = (
        f"Reviewed {len(issues)} defensive span(s): {counts.get('keep', 0)} kept, "
        f"{counts.get('remove', 0) + counts.get('remove_unverified', 0)} removed, "
        f"{counts.get('rewrite', 0)} rewritten, {counts.get('flag', 0)} flagged. "
        f"{retained}/{len(necessary)} necessary limitation(s) retained.")
    result["change_records"] = [
        core.base_change("detect_defensive_spans", f"{len(issues)} spans"),
        core.base_change("edit_manuscript", f"{len(paragraphs)} paragraphs"),
        core.base_change("fidelity_check", str(result["fidelity"]["ok"])),
    ]
    write_outputs(ctx, result, manuscript, revised, result["rationale"], result["fidelity"])
    return 0


def rationale_row(issue: dict, before: str, after: str) -> dict:
    return {
        "issue_id": issue.get("issue_id", ""),
        "locator": issue.get("locator", ""),
        "paragraph": issue.get("paragraph", ""),
        "sentence": issue.get("sentence", ""),
        "span": before,
        "category": issue.get("category", ""),
        "original_kind": issue.get("original_kind", issue.get("kind", "")),
        "action": issue.get("action", "keep"),
        "replacement": after,
        "reason": issue.get("final_reason") or issue.get("reason", ""),
        "evidence_score": (issue.get("evidence") or {}).get("score", 0),
        "evidence_shared": "; ".join((issue.get("evidence") or {}).get("shared", [])),
        "retained": issue.get("action") == "keep",
    }


def fidelity_necessary_retained(revised: str, necessary: list[dict]) -> int:
    norm = core.norm_ws(revised)
    retained = 0
    for issue in necessary:
        sentence = core.norm_ws(issue.get("sentence_text", ""))
        if sentence and sentence in norm:
            retained += 1
            continue
        span = core.norm_ws(issue.get("span", ""))
        if span and span in norm:
            retained += 1
    return retained


def fidelity_report(before: str, after: str, issues: list[dict]) -> dict:
    bnum, anum = set(core.extract_numbers(before)), set(core.extract_numbers(after))
    bcite, acite = set(core.extract_citations(before)), set(core.extract_citations(after))
    lost_numbers = sorted(bnum - anum)
    new_numbers = sorted(anum - bnum)
    lost_cites = sorted(bcite - acite)
    new_cites = sorted(acite - bcite)
    errors = []
    if lost_numbers:
        errors.append(f"numbers lost: {lost_numbers}")
    if new_numbers:
        errors.append(f"numbers introduced: {new_numbers}")
    if lost_cites:
        errors.append(f"citations lost: {lost_cites}")
    if new_cites:
        errors.append(f"citations introduced: {new_cites}")
    return {
        "ok": not errors,
        "errors": errors,
        "numbers": {"before": len(bnum), "after": len(anum),
                    "lost": lost_numbers, "introduced": new_numbers},
        "citations": {"before": sorted(bcite), "after": sorted(acite),
                      "lost": lost_cites, "introduced": new_cites},
        "edited_features": len(issues),
        "note": "A removal that deletes a number or citation is blocked and marked in rationale.csv.",
    }


def write_outputs(ctx: dict, result: dict, original: str, revised: str,
                  rationale: list[dict], fidelity: dict) -> None:
    out = ctx["out_dir"]
    paths = []
    if original:
        op = out / "original.md"
        core.write_text(op, original)
        paths.append((op, "original_manuscript", "input text"))
    if revised:
        rp = out / "revised.md"
        core.write_text(rp, revised)
        paths.append((rp, "manuscript", "revised text"))
    if result.get("diff_text"):
        dp = out / "diff.patch"
        core.write_text(dp, result["diff_text"])
        paths.append((dp, "diff", "unified diff"))
    if rationale:
        fields = ["issue_id", "locator", "paragraph", "sentence", "span", "category",
                  "original_kind", "action", "replacement", "reason",
                  "evidence_score", "evidence_shared", "retained"]
        cp = out / "rationale.csv"
        core.write_csv(cp, rationale, fields)
        paths.append((cp, "rationale", "keep/remove/rewrite rationale per span"))
        jp = out / "rationale.json"
        core.jdump(jp, {"schema": "defensive-edit-rationale/v1", "items": rationale})
        paths.append((jp, "rationale_json", "machine-readable rationale"))
    fp = out / "fidelity_report.json"
    core.jdump(fp, fidelity)
    paths.append((fp, "fidelity_report", "numbers, citations and necessary limitations"))
    core.finalize(ctx, result, core.Artifacts(out), paths)


if __name__ == "__main__":
    raise SystemExit(main())
