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
SECTION_LABELS_ZH = {
    "Principal findings": "主要发现",
    "Interpretation": "结果解释",
    "Comparison with prior work": "与既往研究比较",
    "Limitations": "局限性",
    "Future directions": "未来研究方向",
    "Conclusion": "结论",
}


def requested_language(case: dict) -> str | None:
    """Read only an explicit language declaration; never infer it from facts."""
    contract = case.get("output_contract") if isinstance(case.get("output_contract"), dict) else {}
    value = case.get("language") or contract.get("language")
    return str(value).strip() if value not in (None, "") else None


def section_labels(case: dict) -> dict[str, str]:
    language = (requested_language(case) or "en").lower()
    if language.startswith("zh") or language in ("cn", "chinese", "中文", "汉语"):
        return dict(SECTION_LABELS_ZH)
    return {name: name for name in SECTION_ORDER}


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
    """Lint a candidate sentence before it enters the draft.

    A declared limitation or future recommendation is itself the source record
    for that proposition; it does not need a second record with similar words.
    Other claims may not use their own wording as corroboration.
    """
    direct_source = unit["role"] in ("limitation", "future") or unit["status"] in ("limitation", "future")
    scoped_evidence = (unit["text"] + "\n" + evidence_text) if direct_source else evidence_text
    issues = defensive.classify_text(unit["text"], scoped_evidence)
    if any(i["kind"] == "unverified" for i in issues):
        return "", issues, "unverified"
    cleaned = defensive.apply_issues(unit["text"], issues)
    # Defence in depth: no cleanup path may silently discard numeric evidence.
    if cleaned and not defensive._preserves_research_tokens(unit["text"], cleaned):
        cleaned = unit["text"]
        for issue in issues:
            if issue["kind"] in ("redundant", "overgeneralized"):
                defensive._needs_preservation_review(issue)
    if not cleaned.strip():
        return "", issues, "removed_all_content"
    for issue in issues:
        issue["record_id"] = unit["record_id"]
        issue["role"] = unit["role"]
    return cleaned, issues, "kept"


def build_draft(units: list[dict], evidence_text: str,
                labels: dict[str, str] | None = None) -> tuple[str, list[dict], list[dict], list[dict]]:
    labels = labels or {name: name for name in SECTION_ORDER}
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
        # Remove the candidate from general corroboration. clean_unit adds it
        # back only for a declared limitation/future direct-source exception.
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
            "section": bucket, "heading": labels.get(bucket, bucket), "sentence": cleaned,
            "record_id": unit["record_id"], "locator": unit["locator"],
            "status": unit["status"], "role": role,
            "source": unit.get("source", "case"), "source_text": unit["text"],
        })
    lines = []
    for name in SECTION_ORDER:
        items = buckets[name]
        if not items:
            continue
        lines.append(f"## {labels.get(name, name)}")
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


def build_evidence(claim_rows: list[dict]) -> list[dict]:
    """Populate the common evidence contract from the direct source records."""
    evidence = []
    for index, claim in enumerate(claim_rows, 1):
        claim_id = f"C{index:04d}"
        claim["claim_id"] = claim_id
        quote = claim.get("source_text") or ""
        evidence.append({
            "claim_id": claim_id,
            "claim": claim.get("sentence", ""),
            "section": claim.get("section", ""),
            "record_id": claim.get("record_id", ""),
            "source": claim.get("source", "case"),
            "locator": claim.get("locator", ""),
            "quote": quote,
            "status": claim.get("status", ""),
            "match_type": ("verbatim" if core.norm_ws(quote) == core.norm_ws(claim.get("sentence", ""))
                           else "pre_entry_cleanup"),
        })
    return evidence


def review_agent_draft(candidate: str, baseline_claims: list[dict], units: list[dict],
                       evidence_text: str, labels: dict[str, str]) -> tuple[list[dict], list[dict], dict, str]:
    """Admit an agent draft only when every sentence passes the source gate.

    Rejection is atomic: the already complete deterministic draft remains the
    deliverable.  Unsupported prose is blocked *before entry*, not deleted from
    the clean manuscript after it has been presented as a result.
    """
    clean_candidate = re.sub(r"<!--.*?-->", "", candidate, flags=re.DOTALL)
    clean_candidate = re.sub(r"[ \t]+\n", "\n", clean_candidate)
    clean_candidate = re.sub(r"\n{3,}", "\n\n", clean_candidate).strip() + "\n"
    expected_headings = [labels[name] for name in SECTION_ORDER
                         if any(c.get("section") == name for c in baseline_claims)]
    actual_heading_lines = re.findall(r"^#{1,6}[ \t]+.+?[ \t]*$", clean_candidate, flags=re.MULTILINE)
    actual_headings = [re.sub(r"^#{1,6}\s+", "", line).strip() for line in actual_heading_lines]
    expected_heading_lines = [f"## {heading}" for heading in expected_headings]
    rejected = []
    gate_rows = []
    if actual_heading_lines != expected_heading_lines:
        rejected.append({"locator": "document", "text": " / ".join(actual_headings),
                         "reason": "section structure differs from the evidence-backed baseline",
                         "categories": ["discussion_structure"]})
        gate_rows.append({
            "record_id": "agent_draft", "role": "edited", "category": "discussion_structure",
            "kind": "unsupported", "span": " / ".join(actual_headings),
            "reason": "candidate must preserve the baseline discussion sections",
            "action": "blocked_before_entry", "locator": "document",
        })

    support = {}
    for claim in baseline_claims:
        support[core.norm_ws(claim["sentence"])] = claim
    for unit in units:
        if unit["status"] == "unverified":
            continue
        support.setdefault(core.norm_ws(unit["text"]), {
            "record_id": unit["record_id"], "locator": unit["locator"],
            "status": unit["status"], "role": unit["role"],
            "source": unit.get("source", "case"), "source_text": unit["text"],
            "section": "", "heading": "",
        })
    label_to_section = {label: name for name, label in labels.items()}
    mapped = []
    sentence_count = 0
    current_heading = ""
    for paragraph in core.split_paragraphs(clean_candidate):
        heading = re.match(r"^##\s+(.+?)\s*$", paragraph.strip())
        if heading:
            current_heading = heading.group(1).strip()
            continue
        if paragraph.lstrip().startswith("#"):
            continue
        for start, end, sentence in core.split_sentences(paragraph):
            sentence_count += 1
            locator = f"agent§{sentence_count:03d}"
            source = support.get(core.norm_ws(sentence))
            scoped_evidence = evidence_text
            if source:
                source_text = source.get("source_text", "")
                scoped_evidence = evidence_text.replace(source_text, "")
                if source.get("role") in ("limitation", "future") or source.get("status") in ("limitation", "future"):
                    scoped_evidence = source_text + "\n" + scoped_evidence
            issues = defensive.classify_text(sentence, scoped_evidence)
            blocking = [i for i in issues if i["kind"] in
                        ("redundant", "unverified", "overgeneralized", "needs_review")]
            actual_section = label_to_section.get(current_heading, "")
            expected_section = source.get("section", "") if source else ""
            wrong_section = bool(source and expected_section and actual_section != expected_section)
            if source is None or blocking or wrong_section:
                reasons = [i["reason"] for i in blocking]
                categories = [i["category"] for i in blocking]
                if source is None:
                    reasons.insert(0, "sentence has no exact supported source or approved baseline wording")
                    categories.append("unsupported_agent_sentence")
                if wrong_section:
                    reasons.append(f"sentence belongs in {expected_section}, not {actual_section or 'an unlabelled block'}")
                    categories.append("discussion_structure")
                rejected.append({"locator": locator, "text": sentence,
                                 "reason": "; ".join(reasons), "categories": categories})
                for issue in blocking:
                    gate_rows.append({
                        "record_id": "agent_draft", "role": "edited",
                        "category": issue["category"], "kind": issue["kind"],
                        "span": issue["span"], "reason": issue["reason"],
                        "action": "blocked_before_entry", "locator": locator,
                    })
                if source is None:
                    gate_rows.append({
                        "record_id": "agent_draft", "role": "edited",
                        "category": "unsupported_agent_sentence", "kind": "unsupported",
                        "span": sentence, "reason": "sentence has no exact supported source or approved baseline wording",
                        "action": "blocked_before_entry", "locator": locator,
                    })
                if wrong_section:
                    gate_rows.append({
                        "record_id": "agent_draft", "role": "edited",
                        "category": "discussion_structure", "kind": "unsupported", "span": sentence,
                        "reason": f"sentence belongs in {expected_section}, not {actual_section or 'an unlabelled block'}",
                        "action": "blocked_before_entry", "locator": locator,
                    })
                continue
            row = dict(source)
            row.update({
                "section": label_to_section.get(current_heading, source.get("section", "")),
                "heading": current_heading, "sentence": sentence,
                "agent_locator": locator,
            })
            mapped.append(row)
    if not sentence_count:
        rejected.append({"locator": "document", "text": "", "reason": "candidate has no discussion sentences",
                         "categories": ["empty_agent_draft"]})
    accepted = not rejected and bool(mapped)
    report = {
        "status": "accepted" if accepted else "rejected",
        "sentences": sentence_count,
        "accepted_sentences": len(mapped) if accepted else 0,
        "rejected": rejected,
        "policy": "atomic pre-entry gate; the deterministic baseline remains the clean deliverable on rejection",
    }
    return (mapped if accepted else baseline_claims), gate_rows, report, clean_candidate


def lint_mapped_claims(claim_rows: list[dict], evidence_text: str) -> list[dict]:
    """Re-lint each mapped sentence without letting its own text corroborate it."""
    findings = []
    for claim in claim_rows:
        source_text = claim.get("source_text", "")
        scoped = evidence_text.replace(source_text, "") if source_text else evidence_text
        if claim.get("role") in ("limitation", "future") or claim.get("status") in ("limitation", "future"):
            scoped = source_text + "\n" + scoped
        for issue in defensive.classify_text(claim.get("sentence", ""), scoped):
            issue["claim_id"] = claim.get("claim_id", "")
            findings.append(issue)
    return findings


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
    unverified_sources = [s for s in suppressed if "unverified" in str(s.get("reason", ""))]
    leaked_unverified = [s for s in unverified_sources
                         if core.norm_ws(s.get("text", "")) and
                         core.norm_ws(s.get("text", "")) in core.norm_ws(draft)]
    unverified_claims = [c for c in claim_rows if c.get("status") == "unverified" or c.get("role") == "unverified"]
    checks.append({
        "id": "D3", "item": "Unverified outline questions are not written as study defects.",
        "status": "pass" if not leaked_unverified and not unverified_claims else "fail",
        "detail": (f"{len(unverified_sources)} unverified item(s) suppressed; "
                   f"{len(leaked_unverified) + len(unverified_claims)} leaked"),
    })
    re_lint = lint_mapped_claims(claim_rows, evidence_text)
    redundant_in_draft = [i for i in re_lint if i["kind"] == "redundant"]
    checks.append({
        "id": "D4", "item": "No empty framing or double hedge in the draft.",
        "status": "pass" if not redundant_in_draft else "fail",
        "detail": f"{len(redundant_in_draft)} redundant span(s) in the draft",
    })
    generic_future = [i for i in re_lint
                      if i["category"] == "generic_future_work" and i["kind"] == "redundant"]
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
    # Unverified outline questions are audit records, never corroborating
    # evidence for a limitation, alternative explanation or future claim.
    evidence_text = ("\n".join(u["text"] for u in units if u["status"] != "unverified") + "\n" +
                     "\n".join(o["text"] for o in outline if o["status"] != "unverified"))
    labels = section_labels(case)
    language = requested_language(case)
    word_min, word_max = word_range(case, ctx["task_text"])

    result = core.new_result(case, CHALLENGE_ID, case_id, status="ok")
    result.update({"manuscript": "", "claim_map": [], "checklist": [],
                   "lint_report": [], "suppressed": [], "coverage": {},
                   "word_range": {"min": word_min, "max": word_max},
                   "language": language, "edit_gate": None,
                   "missing": [], "uncertainty": []})
    if not units and not outline:
        result["status"] = "empty"
        result["summary"] = "No research record and no outline were supplied; no draft was generated."
        result["missing"] = ["research_records", "outline"]
        result["uncertainty"] = ["Nothing was fabricated."]
        write_outputs(ctx, result, "", "", [], [])
        return 0

    draft, lint_rows, claim_rows, suppressed = build_draft(units, evidence_text, labels)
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
        candidate = edited.read_text(encoding="utf-8-sig")
        gated_claims, gate_rows, gate_report, candidate_clean = review_agent_draft(
            candidate, claim_rows, units, evidence_text, labels)
        gate_report["candidate"] = str(edited)
        result["edits_source"] = str(edited)
        result["edit_gate"] = gate_report
        lint_rows.extend(gate_rows)
        if gate_report["status"] == "accepted":
            claim_rows = gated_claims
            clean_draft = candidate_clean
            annotated = candidate_clean
            for claim in claim_rows:
                marker = f" <!-- src:{claim['record_id']}§{claim['locator'].split('§')[-1]} -->"
                annotated = annotated.replace(claim["sentence"], claim["sentence"] + marker, 1)
        else:
            result["uncertainty"].append(
                "The supplied agent draft was rejected before entry; the clean manuscript remains "
                "the complete evidence-backed deterministic baseline. See edit_gate.rejected.")

    evidence_rows = build_evidence(claim_rows)
    checks = checklist(clean_draft, claim_rows, lint_rows, suppressed, evidence_text,
                       word_min, word_max)
    result["manuscript"] = clean_draft
    result["main_result"] = clean_draft
    result["annotated_manuscript"] = annotated
    result["claim_map"] = claim_rows
    result["evidence"] = evidence_rows
    result["evidence_log"] = [dict(row) for row in evidence_rows]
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
    if result.get("edit_gate", {}) and result["edit_gate"].get("status") == "rejected":
        result["status"] = "partial"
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
        f"checklist {sum(1 for c in checks if c['status'] == 'pass')}/{len(checks)} pass."
        + (f" Agent edit gate: {result['edit_gate']['status']}." if result.get("edit_gate") else ""))
    result["change_records"] = [
        core.base_change("classify_records", f"{len(units)} sentences"),
        core.base_change("pre_entry_lint", f"{len(lint_rows)} spans"),
        core.base_change("compose_discussion", f"{len(claim_rows)} sentences"),
    ]
    if result.get("edit_gate"):
        result["change_records"].append(
            core.base_change("agent_pre_entry_gate", result["edit_gate"]["status"]))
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
