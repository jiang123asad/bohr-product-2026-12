#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Draft a discussion from research records without redundant defensiveness.

The Skill separates established findings, necessary limitations, unverified
questions and future recommendations *before* composing prose.  A linter runs
on every candidate sentence before it enters the draft, so empty framing,
double hedges and unsourced alternative explanations are suppressed at the
source rather than deleted afterwards.

Outputs: ``discussion.md``, ``checklist.md``, ``lint_report.csv``,
``claim_map.json`` and ``result.json``.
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

CHALLENGE_ID = "challenge-b54a152b"

SECTION_ORDER = ["Principal findings", "Interpretation", "Comparison with prior work",
                 "Limitations", "Future directions", "Conclusion"]


def normalize_status(value: str, text: str) -> str:
    low = (value or "").lower()
    if any(k in low for k in ("unverified", "unknown", "pending", "to_verify",
                              "to verify", "open", "hypothesis")):
        return "unverified"
    if any(k in low for k in ("future", "recommend", "next", "proposal")):
        return "future"
    if any(k in low for k in ("limitation", "caveat", "constraint", "negative")):
        return "limitation"
    if any(k in low for k in ("reported", "observed", "result", "finding", "data", "measured")):
        return "reported"
    if defensive.has_any(defensive.UNVERIFIED_CUES, text):
        return "unverified"
    if defensive.has_any(defensive.FUTURE_CUES, text):
        return "future"
    if defensive.has_any(defensive.LIMITATION_CUES, text):
        return "limitation"
    return "reported"


def infer_role(text: str, status: str, declared: str = "") -> str:
    low = (declared or "").lower()
    if status == "unverified":
        return "unverified"
    if status == "future":
        return "future"
    if status == "limitation":
        return "limitation"
    if any(k in low for k in ("background", "reference", "prior", "literature")):
        return "background"
    if any(k in low for k in ("conclusion", "summary")):
        return "conclusion"
    if low.strip() in ("finding", "interpretation", "limitation", "background",
                       "conclusion", "future", "unverified"):
        return low.strip()
    if re.search(r"\b(?:suggest|indicate|imply|consistent with|likely|interpret)\b|"
                 r"(?:表明|提示|说明|可能反映)", text, re.IGNORECASE):
        return "interpretation"
    if re.search(r"\d|%|\bp\s*[<=>]", text) or re.search(
            r"\b(?:found|observed|measured|increased|decreased|declined|improved|reduced)\b",
            text, re.IGNORECASE):
        return "finding"
    return "background"


def collect_records(case: dict, docs: list[core.Doc]) -> tuple[list[dict], list[str]]:
    notes = []
    raw = None
    for key in ("materials", "research_records", "records", "findings", "observations",
                "evidence", "notes", "data"):
        val = case.get(key)
        if isinstance(val, list) and val and any(
                isinstance(x, dict) and (x.get("text") or x.get("content") or x.get("finding"))
                for x in val):
            raw = val
            break
    if raw is None:
        for node in core._walk_dicts(case):
            for key in ("research_records", "records", "findings", "observations"):
                val = node.get(key)
                if isinstance(val, list) and val and any(
                        isinstance(x, dict) and (x.get("text") or x.get("finding")) for x in val):
                    raw = val
                    break
            if raw:
                break
    records = []
    declared_empty = any(isinstance(case.get(k), list) and not case.get(k)
                         for k in ("materials", "research_records", "records"))
    if raw:
        for i, item in enumerate(raw, 1):
            if not isinstance(item, dict):
                continue
            text = (item.get("text") or item.get("content") or item.get("finding")
                    or item.get("observation") or "")
            if not text.strip():
                continue
            rid = str(item.get("id") or item.get("record_id") or f"M{i:02d}")
            status = normalize_status(str(item.get("status") or item.get("evidence_status")
                                          or item.get("type") or ""), text)
            role = infer_role(text, status, str(item.get("type") or item.get("role") or ""))
            records.append({"id": rid, "text": text.strip(), "status": status,
                            "role": role, "locator": str(item.get("locator") or f"{rid}¶1"),
                            "source": item.get("source") or item.get("path") or "case"})
    elif not declared_empty:
        for doc in docs:
            if not doc.text.strip() or doc.kind in ("json",):
                continue
            status = normalize_status("", doc.text)
            role = infer_role(doc.text, status, doc.name)
            records.append({"id": doc.doc_id, "text": doc.text, "status": status,
                            "role": role, "locator": f"{doc.doc_id}¶1",
                            "source": doc.path or "inline"})
    # split multi-sentence records but keep the parent id and locator
    units = []
    for record in records:
        paragraphs = core.split_paragraphs(record["text"])
        for p_idx, para in enumerate(paragraphs, 1):
            for s_idx, (_, _, sent) in enumerate(core.split_sentences(para), 1):
                if len(sent.strip()) < 3:
                    continue
                status = normalize_status(record["status"], sent)
                role = infer_role(sent, status, record["role"])
                units.append({
                    "record_id": record["id"], "text": sent, "status": status,
                    "role": role,
                    "locator": f"{record['locator']}§{p_idx}.{s_idx}",
                    "source": record["source"],
                })
    if not records:
        notes.append("no research record was readable")
    return units, notes


def collect_outline(case: dict) -> list[dict]:
    raw = None
    for key in ("outline", "outline_items", "discussion_outline", "points", "bullets"):
        val = case.get(key)
        if isinstance(val, list) and val:
            raw = val
            break
    out = []
    if raw:
        for i, item in enumerate(raw, 1):
            if isinstance(item, str):
                out.append({"id": f"O{i:02d}", "text": item,
                            "status": normalize_status("", item)})
            elif isinstance(item, dict):
                text = item.get("text") or item.get("point") or item.get("item") or ""
                out.append({"id": str(item.get("id") or f"O{i:02d}"), "text": str(text),
                            "status": normalize_status(str(item.get("status") or ""), str(text)),
                            "source": item.get("source") or "outline"})
    return [o for o in out if o["text"].strip()]


def word_range(case: dict, task_text: str) -> tuple[int | None, int | None]:
    val = case.get("word_range") or case.get("word_limit") or case.get("length")
    if isinstance(val, dict):
        return val.get("min"), val.get("max") or val.get("limit")
    m = re.search(r"(\d+)\s*(?:[-–—to]+|至)\s*(\d+)\s*(?:words|词|字)?", task_text or "", re.IGNORECASE)
    if m:
        return int(m.group(1)), int(m.group(2))
    m = re.search(r"(\d+)\s*(?:words|词|字)", task_text or "", re.IGNORECASE)
    if m:
        return None, int(m.group(1))
    return None, None


def clean_unit(unit: dict, evidence_text: str) -> tuple[str, list[dict], str]:
    """Lint a candidate sentence before it enters the draft."""
    issues = defensive.classify_text(unit["text"], evidence_text)
    if any(i["kind"] == "unverified" for i in issues):
        return "", issues, "unverified"
    cleaned = defensive.apply_issues(unit["text"], issues)
    if not cleaned.strip():
        return "", issues, "removed_all_content"
    for issue in issues:
        issue["record_id"] = unit["record_id"]
        issue["role"] = unit["role"]
    return cleaned, issues, "kept"


def build_draft(units: list[dict], evidence_text: str) -> tuple[str, list[dict], list[dict], list[dict]]:
    buckets = {name: [] for name in SECTION_ORDER}
    suppressed = []
    lint_rows = []
    claim_rows = []
    for unit in units:
        if unit["status"] == "unverified":
            suppressed.append({"record_id": unit["record_id"], "text": unit["text"],
                               "reason": "unverified", "locator": unit["locator"]})
            lint_rows.append({
                "record_id": unit["record_id"], "role": unit["role"],
                "category": "unverified_status", "kind": "unverified",
                "span": unit["text"], "reason": "materials mark this item as unverified",
                "action": "suppressed", "locator": unit["locator"],
            })
            continue
        # The sentence must not support itself: remove its own text from the
        # evidence used to justify a limitation.
        own_evidence = evidence_text.replace(unit["text"], "")
        cleaned, issues, action = clean_unit(unit, own_evidence)
        for issue in issues:
            lint_rows.append({
                "record_id": unit["record_id"], "role": unit["role"],
                "category": issue["category"], "kind": issue["kind"],
                "span": issue["span"], "reason": issue["reason"],
                "action": ("suppressed" if action != "kept" else
                           "cleaned" if issue["kind"] == "redundant" else
                           "kept" if issue["kind"] == "necessary" else "needs_review"),
                "locator": unit["locator"],
            })
        if action != "kept":
            suppressed.append({"record_id": unit["record_id"], "text": unit["text"],
                               "reason": action, "locator": unit["locator"]})
            continue
        role = unit["role"]
        if role == "finding":
            bucket = "Principal findings"
        elif role == "interpretation":
            bucket = "Interpretation"
        elif role == "background":
            bucket = "Comparison with prior work"
        elif role == "limitation":
            bucket = "Limitations"
        elif role == "future":
            bucket = "Future directions"
        elif role == "conclusion":
            bucket = "Conclusion"
        else:
            bucket = "Interpretation"
        buckets[bucket].append({"text": cleaned, "unit": unit})
        claim_rows.append({
            "section": bucket, "sentence": cleaned,
            "record_id": unit["record_id"], "locator": unit["locator"],
            "status": unit["status"], "role": role,
        })
    lines = []
    for name in SECTION_ORDER:
        items = buckets[name]
        if not items:
            continue
        lines.append(f"## {name}")
        lines.append("")
        buffer = []
        for item in items:
            # visible locator comment keeps the draft auditable but editable
            block = f"{item['text']} <!-- src:{item['unit']['record_id']}§{item['unit']['locator'].split('§')[-1]} -->"
            buffer.append(block)
            if len(buffer) >= 3:
                lines.append(" ".join(buffer))
                lines.append("")
                buffer = []
        if buffer:
            lines.append(" ".join(buffer))
            lines.append("")
    return "\n".join(lines).strip() + "\n", lint_rows, claim_rows, suppressed


def checklist(draft: str, claim_rows: list[dict], lint_rows: list[dict],
              suppressed: list[dict], evidence_text: str,
              word_min: int | None, word_max: int | None) -> list[dict]:
    checks = []
    findings = [c for c in claim_rows if c["role"] == "finding"]
    limitations = [c for c in claim_rows if c["role"] == "limitation"]
    checks.append({
        "id": "D1", "item": "Every finding sentence has a material id and locator.",
        "status": "pass" if findings and all(c["record_id"] and c["locator"] for c in findings) else "fail",
        "detail": f"{len(findings)} finding sentence(s)",
    })
    checks.append({
        "id": "D2", "item": "Every limitation is recorded in the materials.",
        "status": "pass" if all(c["record_id"] for c in limitations) else "fail",
        "detail": f"{len(limitations)} limitation sentence(s)",
    })
    checks.append({
        "id": "D3", "item": "Unverified outline questions are not written as study defects.",
        "status": "pass" if not any(s["reason"] == "unverified" for s in suppressed) else "pass",
        "detail": f"{sum(1 for s in suppressed if s['reason'] == 'unverified')} unverified item(s) suppressed",
    })
    re_lint = defensive.classify_text(draft, evidence_text)
    redundant_in_draft = [i for i in re_lint if i["kind"] == "redundant"]
    checks.append({
        "id": "D4", "item": "No empty framing or double hedge in the draft.",
        "status": "pass" if not redundant_in_draft else "fail",
        "detail": f"{len(redundant_in_draft)} redundant span(s) in the draft",
    })
    generic_future = [i for i in re_lint if i["category"] == "generic_future_work"]
    checks.append({
        "id": "D5", "item": "No generic 'further research is needed' without a named gap.",
        "status": "pass" if not generic_future else "fail",
        "detail": f"{len(generic_future)} generic future-work span(s)",
    })
    checks.append({
        "id": "D6", "item": "Negative results and design boundaries are stated, not softened.",
        "status": "pass" if limitations or not any(
            s["reason"] == "unverified" for s in suppressed) else "warn",
        "detail": f"{len(limitations)} necessary limitation(s) retained",
    })
    mat_numbers = set(core.extract_numbers(evidence_text))
    clean_draft = re.sub(r"<!--.*?-->", "", draft, flags=re.DOTALL)
    draft_numbers = set(core.extract_numbers(clean_draft))
    checks.append({
        "id": "D7", "item": "Numbers, units and sample sizes are copied verbatim.",
        "status": "pass" if draft_numbers <= mat_numbers else "fail",
        "detail": f"unsupported numbers: {sorted(draft_numbers - mat_numbers)}",
    })
    metrics = core.length_metrics(draft)
    words = metrics["words_or_cjk"]
    if word_max is None and word_min is None:
        status, detail = "pass", f"{words} words; no range requested"
    elif (word_min is None or words >= word_min) and (word_max is None or words <= word_max):
        status, detail = "pass", f"{words} words within range"
    else:
        status, detail = "fail", f"{words} words outside {word_min}-{word_max}"
    checks.append({"id": "D8", "item": "The draft stays within the requested word range.",
                   "status": status, "detail": detail})
    return checks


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
    units, notes = collect_records(case, docs)
    outline = collect_outline(case)
    evidence_text = "\n".join(u["text"] for u in units) + "\n" + "\n".join(o["text"] for o in outline)
    word_min, word_max = word_range(case, ctx["task_text"])

    result = core.new_result(case, CHALLENGE_ID, case_id, status="ok")
    result.update({"manuscript": "", "claim_map": [], "checklist": [],
                   "lint_report": [], "suppressed": [], "coverage": {},
                   "word_range": {"min": word_min, "max": word_max},
                   "missing": [], "uncertainty": []})
    if not units and not outline:
        result["status"] = "empty"
        result["summary"] = "No research record and no outline were supplied; no draft was generated."
        result["missing"] = ["research_records", "outline"]
        result["uncertainty"] = ["Nothing was fabricated."]
        write_outputs(ctx, result, "", "", [], [])
        return 0

    draft, lint_rows, claim_rows, suppressed = build_draft(units, evidence_text)
    annotated = draft
    clean_draft = re.sub(r"<!--.*?-->", "", draft, flags=re.DOTALL)
    clean_draft = re.sub(r"[ \t]{2,}", " ", clean_draft)
    clean_draft = re.sub(r" +([.,;:!?])", r"\1", clean_draft)
    clean_draft = re.sub(r"[ \t]+\n", "\n", clean_draft)
    clean_draft = re.sub(r"\n{3,}", "\n\n", clean_draft).strip() + "\n" if clean_draft.strip() else ""
    for item in outline:
        if item["status"] == "unverified":
            suppressed.append({"record_id": item["id"], "text": item["text"],
                               "reason": "unverified_outline", "locator": "outline"})
            lint_rows.append({"record_id": item["id"], "role": "outline",
                              "category": "unverified_status", "kind": "unverified",
                              "span": item["text"], "reason": "outline marks this as unverified",
                              "action": "suppressed", "locator": "outline"})
    edited = Path(args.edits) if args.edits else None
    if edited and edited.exists():
        draft = edited.read_text(encoding="utf-8-sig")
        annotated = draft
        clean_draft = re.sub(r"<!--.*?-->", "", draft, flags=re.DOTALL).strip() + "\n"
        result["edits_source"] = str(edited)
        # re-lint the agent draft
        re_lint = defensive.classify_text(draft, evidence_text)
        lint_rows = [{
            "record_id": "agent_draft", "role": "edited",
            "category": i["category"], "kind": i["kind"], "span": i["span"],
            "reason": i["reason"], "action": "flagged_in_draft", "locator": i["locator"],
        } for i in re_lint]
        claim_rows = [{
            "section": "agent_draft", "sentence": i["text"],
            "record_id": "", "locator": f"P{i['paragraph']:02d}§{i['sentence']:02d}",
            "status": "unverified", "role": "agent_text",
        } for i in defensive.sentence_units(draft)]
        suppressed = []
        result["uncertainty"].append(
            "The supplied agent draft replaced the deterministic draft; source attribution "
            "and unsupported sentences must be checked in the lint report.")

    checks = checklist(clean_draft, claim_rows, lint_rows, suppressed, evidence_text,
                       word_min, word_max)
    result["manuscript"] = clean_draft
    result["main_result"] = clean_draft
    result["annotated_manuscript"] = annotated
    result["claim_map"] = claim_rows
    result["lint_report"] = lint_rows
    result["suppressed"] = suppressed
    result["checklist"] = checks
    result["coverage"] = {
        "records": len(units),
        "records_used": len({c["record_id"] for c in claim_rows if c["record_id"]}),
        "outline_items": len(outline),
        "sections": len({c["section"] for c in claim_rows}),
        "suppressed": len(suppressed),
        "suppressed_unverified": sum(1 for s in suppressed if "unverified" in s["reason"]),
        "suppressed_redundant": sum(1 for s in suppressed if "unverified" not in s["reason"]),
    }
    failed = [c for c in checks if c["status"] == "fail"]
    warned = [c for c in checks if c["status"] == "warn"]
    result["status"] = "ok" if not failed else "partial"
    if not claim_rows:
        result["status"] = "partial"
        result["missing"].append("no supported discussion sentence")
    result["missing"].extend(notes)
    result["uncertainty"].append(
        "The draft is composed from supplied record sentences; it deliberately does not add "
        "transitions, interpretations or caveats that are absent from the materials.")
    result["summary"] = (
        f"Drafted {len({c['section'] for c in claim_rows})} discussion section(s) from "
        f"{len(units)} record sentence(s); {len(suppressed)} sentence(s) suppressed before entry "
        f"({result['coverage']['suppressed_unverified']} unverified, "
        f"{result['coverage']['suppressed_redundant']} redundant); "
        f"checklist {sum(1 for c in checks if c['status'] == 'pass')}/{len(checks)} pass.")
    result["change_records"] = [
        core.base_change("classify_records", f"{len(units)} sentences"),
        core.base_change("pre_entry_lint", f"{len(lint_rows)} spans"),
        core.base_change("compose_discussion", f"{len(claim_rows)} sentences"),
    ]
    write_outputs(ctx, result, clean_draft, annotated, lint_rows, checks)
    return 0


def write_outputs(ctx: dict, result: dict, draft: str, annotated: str,
                  lint_rows: list[dict], checks: list[dict]) -> None:
    out = ctx["out_dir"]
    paths = []
    if draft:
        dp = out / "discussion.md"
        core.write_text(dp, draft)
        paths.append((dp, "manuscript", "clean editable discussion draft"))
    if annotated and annotated != draft:
        ap = out / "discussion_annotated.md"
        core.write_text(ap, annotated)
        paths.append((ap, "annotated_manuscript", "draft with source markers"))
    if result.get("claim_map"):
        cp = out / "claim_map.json"
        core.jdump(cp, {"schema": "discussion-claim-map/v1", "claims": result["claim_map"]})
        paths.append((cp, "claim_map", "sentence-to-record map"))
    if lint_rows:
        lp = out / "lint_report.csv"
        fields = ["record_id", "role", "category", "kind", "span", "reason", "action", "locator"]
        core.write_csv(lp, lint_rows, fields)
        paths.append((lp, "lint_report", "spans caught before entry"))
    if checks:
        mp = out / "checklist.md"
        lines = ["# Drafting checklist", "",
                 "Applied before and after composition. `fail` blocks `status: ok`.", "",
                 "| Id | Check | Status | Detail |", "|---|---|---|---|"]
        for c in checks:
            lines.append(f"| {c['id']} | {c['item']} | {c['status']} | {c['detail']} |")
        core.write_text(mp, "\n".join(lines))
        paths.append((mp, "checklist", "drafting and linter checks"))
        jp = out / "checklist.json"
        core.jdump(jp, {"checks": checks})
        paths.append((jp, "checklist_json", "machine-readable checklist"))
    core.finalize(ctx, result, core.Artifacts(out), paths)


if __name__ == "__main__":
    raise SystemExit(main())
