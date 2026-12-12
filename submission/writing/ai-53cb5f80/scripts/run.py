#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Contextual triage of AI-ish features: must_fix / optional / preserve.

The Skill does **not** rewrite.  For every script-flagged candidate it records
the observed features, the contextual function, a strict decision, the protected
elements, a reason code and a concrete handling direction.  A formal pattern
match is never treated as an automatic editing problem.

Outputs: ``decision_table.csv``, ``decision_table.md`` and ``result.json``.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402
import features  # noqa: E402

CHALLENGE_ID = "ai-53cb5f80"

KEEP_TRANSITIONS = {"however", "nevertheless", "therefore", "thus", "consequently",
                    "similarly", "likewise", "specifically", "in_particular"}

FUNCTION_PRIORITY = [
    "definition", "method_order", "condition_scope", "evidence_limitation",
    "conclusion_boundary", "negation_scope", "quoted_text", "numeric_qualification",
    "contrastive_connective", "logical_inference", "epistemic_modality",
    "parenthetical_apposition", "ordinary_connective",
]

REASON_TEXT = {
    "M1_meaning": "changes or inflates the proposition / claim strength",
    "M2_clarity": "adds empty structure or repetition without information",
    "M3_tone": "evaluative or promotional tone inappropriate for the section",
    "P1_definition": "carries a formal definition that must stay intact",
    "P2_method_order": "marks the order of experimental steps",
    "P3_condition": "limits the claim to a condition, population or setting",
    "P4_evidence_limit": "reports a real limitation, negative result or uncertainty",
    "P5_conclusion_boundary": "bounds the conclusion to what was tested",
    "P6_quotation": "is quoted or must remain verbatim",
    "P7_negation_scope": "distinguishes the tested alternative from a rejected one",
    "O1_author_style": "a style preference, not an error",
    "O2_rhetorical_function": "performs a rhetorical function that the author may keep",
    "O3_supported_emphasis": "emphasis is supported by local evidence",
}


def annotate_sections(paragraphs: list[core.Paragraph]) -> None:
    current = "body"
    for para in paragraphs:
        m = re.match(r"^#{1,6}\s+(.*)$", para.text.strip())
        if m:
            current = m.group(1).strip()
            para.section = current
        else:
            para.section = current


def context_text(candidate: dict, paragraphs: list[core.Paragraph]) -> str:
    if candidate.get("context"):
        return candidate["context"]
    pid = candidate.get("paragraph_id")
    for i, para in enumerate(paragraphs):
        if para.pid == pid:
            parts = [paragraphs[i - 1].text if i > 0 else "", para.text,
                     paragraphs[i + 1].text if i + 1 < len(paragraphs) else ""]
            return "\n".join(p for p in parts if p)
    return candidate.get("text", "")


def collect_candidates(case: dict, paragraphs: list[core.Paragraph]) -> list[dict]:
    raw = None
    for key in ("candidates", "script_candidates", "items", "targets", "passages",
                "features", "flagged"):
        val = case.get(key)
        if isinstance(val, list) and val and any(
                isinstance(x, dict) and (x.get("text") or x.get("quote") or x.get("expression"))
                for x in val):
            raw = val
            break
    if raw is None:
        for node in core._walk_dicts(case):
            for key in ("candidates", "script_candidates", "passages", "flagged"):
                val = node.get(key)
                if isinstance(val, list) and val and any(
                        isinstance(x, dict) and (x.get("text") or x.get("quote")) for x in val):
                    raw = val
                    break
            if raw:
                break
    out = []
    if raw:
        for i, item in enumerate(raw, 1):
            if not isinstance(item, dict):
                continue
            text = (item.get("text") or item.get("quote") or item.get("expression")
                    or item.get("candidate_text") or "")
            if not text.strip():
                continue
            cid = str(item.get("id") or item.get("candidate_id") or item.get("anchor")
                      or f"C{i:02d}")
            pid = item.get("paragraph_id") or item.get("pid") or item.get("locator") or ""
            matched = None
            for para in paragraphs:
                if pid and para.pid == pid:
                    matched = para
                    break
            if matched is None:
                for para in paragraphs:
                    if text in para.text:
                        matched = para
                        break
            out.append({
                "id": cid, "text": text, "paragraph_id": matched.pid if matched else (str(pid) or cid),
                "context": item.get("context") or (matched.text if matched else ""),
                "locator": item.get("locator") or (matched.pid if matched else (str(pid) or cid)),
                "section": item.get("section") or getattr(matched, "section", "body") if matched else item.get("section", "body"),
                "source": "case_candidates",
            })
        if out:
            return out
    # No explicit list: every detected feature is a candidate.
    for feat in features.detect(paragraphs):
        para = next((p for p in paragraphs if p.pid == feat["paragraph_id"]), None)
        out.append({
            "id": f"C{len(out) + 1:02d}", "text": feat["quote"],
            "paragraph_id": feat["paragraph_id"], "context": para.text if para else "",
            "locator": feat["sentence_id"], "section": getattr(para, "section", "body") if para else "body",
            "source": "auto_detected",
        })
    return out


def primary_function(funcs: list[str], feat: dict, sentence: str, context: str) -> str:
    fset = set(funcs)
    if feat["type"] == "formulaic_transition":
        if feat["subtype"] in ("however", "nevertheless"):
            fset.add("contrastive_connective")
        elif feat["subtype"] in ("therefore", "thus", "consequently", "hence"):
            fset.add("logical_inference")
    if feat["type"] == "excessive_hedging":
        fset.add("epistemic_modality")
    if feat["type"] == "not_x_but_y":
        fset.add("negation_scope")
    if feat["type"] == "em_dash_overuse":
        return "parenthetical_apposition" if re.search(r"—[^—]{2,80}—", sentence) else "ordinary_punctuation"
    if feat["type"] == "empty_triad":
        return "enumeration"
    # Protected rhetorical functions win over a type-based label.
    for name in ("definition", "method_order", "condition_scope",
                 "evidence_limitation", "conclusion_boundary", "negation_scope",
                 "quoted_text"):
        if name in fset:
            return name
    if feat["type"] == "formulaic_transition":
        if feat["subtype"] in ("it_is_important", "it_should_be_noted",
                               "needless_to_say", "zh_framing"):
            return "empty_framing"
        if feat["subtype"] in ("overall", "in_summary", "in_conclusion"):
            return "summary_frame"
        if "contrastive_connective" in fset:
            return "contrastive_connective"
        if "logical_inference" in fset:
            return "logical_inference"
        return "ordinary_connective"
    if feat["type"] == "inflated_claim":
        return "supported_emphasis" if has_evidence(sentence) or has_evidence(context) else "evaluative_claim"
    if feat["type"] == "empty_triad":
        return "enumeration"
    if feat["type"] == "generic_summary":
        return "summary_frame"
    if feat["type"] == "excessive_hedging":
        return "epistemic_modality"
    if feat["type"] == "em_dash_overuse":
        return "parenthetical_apposition" if re.search(r"—[^—]{2,80}—", sentence) else "ordinary_punctuation"
    for name in FUNCTION_PRIORITY:
        if name in fset:
            return name
    return "ordinary_connective"


def has_evidence(text: str) -> bool:
    if re.search(r"\d+(?:\.\d+)?\s?%|\bp\s*[<=>]\s*0?\.\d|\bCI\b", text):
        return True
    if core.extract_citations(text):
        return True
    nums = [n for n in core.extract_numbers(text) if not re.fullmatch(r"(?:19|20)\d{2}", n)]
    return bool(nums)


def transition_density(context: str) -> int:
    return len(re.findall(
        r"(?:^|[.!?]\s+)(?:Moreover|Furthermore|Additionally|In addition|Notably|"
        r"Importantly|Overall|In summary|In conclusion|Taken together)\s*,",
        context, re.IGNORECASE))


def decide(candidate: dict, feat: dict, context: str) -> dict:
    sentence = feat["sentence_text"]
    funcs = features.context_functions(context + "\n" + sentence)
    func = primary_function(funcs, feat, sentence, context)
    ftype, subtype = feat["type"], feat["subtype"]
    decision, code, direction, protected = "optional", "O1_author_style", "", []
    confidence = 0.6

    if ftype == "formulaic_transition":
        if subtype in ("it_is_important", "it_should_be_noted", "needless_to_say",
                       "zh_framing"):
            decision, code = "must_fix", "M2_clarity"
            direction = "Delete the empty framing; start with the proposition itself."
            confidence = 0.9
        elif subtype in KEEP_TRANSITIONS:
            if func in ("contrastive_connective", "logical_inference"):
                decision, code = "preserve", "O2_rhetorical_function"
                direction = "Keep: the connector marks a real contrast or inference."
                protected = ["logical relation"]
                confidence = 0.85
            else:
                decision, code = "optional", "O1_author_style"
                direction = "Author choice: a single connector is acceptable; remove only if the relation is already obvious."
        elif subtype in ("overall", "in_summary", "in_conclusion"):
            if not has_evidence(sentence):
                decision, code = "must_fix", "M2_clarity"
                direction = "Delete the summary label or replace the sentence with the specific finding it summarises."
                confidence = 0.85
            else:
                decision, code = "optional", "O1_author_style"
                direction = "Author choice: keep the summary only if it restates a result, not as a generic closing."
        elif subtype in ("in_recent_years", "with_development"):
            if re.search(r"\b(?:19|20)\d{2}\b", sentence):
                decision, code = "preserve", "P5_conclusion_boundary"
                direction = "Keep: the opening is anchored to a specific year."
                protected = ["time frame"]
            else:
                decision, code = "must_fix", "M2_clarity"
                direction = "Replace the generic 'recent years' opening with the specific time range or delete it."
                confidence = 0.85
        elif func in ("contrastive_connective", "logical_inference"):
            decision, code = "preserve", "O2_rhetorical_function"
            direction = "Keep: the connector carries the local argument relation."
            protected = ["argument relation"]
        elif func in ("definition", "method_order", "condition_scope",
                      "evidence_limitation", "conclusion_boundary", "quoted_text"):
            code = {"definition": "P1_definition", "method_order": "P2_method_order",
                    "condition_scope": "P3_condition", "evidence_limitation": "P4_evidence_limit",
                    "conclusion_boundary": "P5_conclusion_boundary",
                    "quoted_text": "P6_quotation"}[func]
            decision = "preserve"
            direction = ("Keep: the connector belongs to a protected "
                         f"{func.replace('_', ' ')}; removing it would weaken or blur that function.")
            protected = [func]
            confidence = 0.85
        elif has_evidence(sentence):
            decision, code = "optional", "O3_supported_emphasis"
            direction = "Author choice: the sentence already contains evidence; the connector is redundant but not misleading."
        elif transition_density(context) >= 3:
            decision, code = "must_fix", "M2_clarity"
            direction = "Delete this connector; the paragraph already uses a chain of formulaic transitions."
            confidence = 0.85
        else:
            decision, code = "optional", "O1_author_style"
            direction = "Author choice: remove if the adjacent sentences already make the relation clear."

    elif ftype == "inflated_claim":
        if func == "evidence_limitation":
            decision, code = "must_fix", "M1_meaning"
            direction = "Replace the inflated claim with the measured effect; do not claim importance that the limitation contradicts."
            confidence = 0.9
        elif subtype in ("unprecedented", "revolutionize", "zh_unprecedented"):
            decision, code = "must_fix", "M1_meaning"
            direction = "Delete the novelty intensifier unless the case materials contain an explicit novelty comparison."
            confidence = 0.9
        elif has_evidence(sentence) or has_evidence(context):
            decision, code = "optional", "O3_supported_emphasis"
            direction = "Author choice: local evidence supports the emphasis; a neutral verb would be more precise."
        else:
            decision, code = "must_fix", "M1_meaning"
            direction = "Replace with a neutral verb that states what was shown; do not add a stronger claim."
            confidence = 0.85

    elif ftype == "empty_triad":
        items = [m.group(0) for m in re.finditer(r"[A-Za-z][A-Za-z\-]+|[\u4e00-\u9fff]{2,6}", feat["quote"])]
        if any(re.search(r"\d", i) for i in items) or has_evidence(sentence):
            decision, code = "optional", "O3_supported_emphasis"
            direction = "Author choice: at least one item is measured; keep only the dimensions actually reported."
        else:
            decision, code = "must_fix", "M2_clarity"
            direction = "Replace the three abstractions with the measured dimensions, or delete one item only after author confirmation."
            confidence = 0.8

    elif ftype == "not_x_but_y":
        scope_markers = re.search(
            r"\b(?:only|under|in this|in the|control|baseline|rather than|compared with|"
            r"tested|condition|sample|cohort)\b|\d", sentence, re.IGNORECASE)
        if scope_markers or func in ("condition_scope", "negation_scope", "evidence_limitation"):
            decision, code = "preserve", "P7_negation_scope"
            direction = "Keep: the contrast distinguishes the tested alternative from a rejected one; removing X would lose the comparison."
            protected = ["negation scope", "rejected alternative"]
            confidence = 0.9
        elif func == "definition":
            decision, code = "preserve", "P1_definition"
            direction = "Keep: the contrast is part of the formal definition."
            protected = ["definition"]
            confidence = 0.9
        else:
            decision, code = "optional", "O2_rhetorical_function"
            direction = "Author choice: the contrast is rhetorical; state the positive claim directly only if no scope is lost."

    elif ftype == "generic_summary":
        section = str(candidate.get("section") or "").lower()
        if "conclusion" in section and has_evidence(context):
            decision, code = "preserve", "P5_conclusion_boundary"
            direction = "Keep: a conclusion may restate the specific findings; ensure it stays within the tested boundary."
            protected = ["conclusion boundary"]
            confidence = 0.8
        elif has_evidence(sentence) or has_evidence(context):
            decision, code = "optional", "O1_author_style"
            direction = "Author choice: remove the summary label but keep the specific content."
        else:
            decision, code = "must_fix", "M2_clarity"
            direction = "Delete the content-free summary or replace it with the specific finding it claims to summarise."
            confidence = 0.85

    elif ftype == "excessive_hedging":
        if subtype == "double_hedge":
            decision, code = "must_fix", "M2_clarity"
            direction = "Keep one modal ('may' or 'might') and delete the second; modality is unchanged."
            confidence = 0.9
        elif func == "evidence_limitation":
            decision, code = "preserve", "P4_evidence_limit"
            direction = "Keep: the hedge reports genuine uncertainty or a limitation."
            protected = ["uncertainty", "limitation"]
            confidence = 0.85
        else:
            decision, code = "optional", "O1_author_style"
            direction = "Author choice: separated hedges may each carry scope; reduce only if they stack on one claim."

    elif ftype == "em_dash_overuse":
        count = len(re.findall(r"——|—", context))
        if func == "parenthetical_apposition" and count == 2:
            decision, code = "preserve", "O2_rhetorical_function"
            direction = "Keep: the paired dashes mark a deliberate parenthetical."
            protected = ["parenthetical"]
            confidence = 0.75
        elif count >= 3:
            decision, code = "must_fix", "M2_clarity"
            direction = "Use commas or parentheses and keep at most one dash in the paragraph."
            confidence = 0.85
        else:
            decision, code = "optional", "O1_author_style"
            direction = "Author choice: replace one dash with a comma if the sentence reads as a list."

    else:
        decision, code = "optional", "O1_author_style"
        direction = "Manual review: the candidate does not match the local AI-feature taxonomy."
        confidence = 0.4

    binary = {"must_fix": "revise", "preserve": "keep", "optional": "author_choice"}[decision]
    return {
        "decision": decision,
        "binary_verdict": binary,
        "reason_codes": [code],
        "reason": REASON_TEXT.get(code, code),
        "context_function": func,
        "context_functions": funcs,
        "handling_direction": direction,
        "protected_elements": protected,
        "confidence": confidence,
    }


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
    paragraphs = core.build_paragraphs(docs)
    annotate_sections(paragraphs)
    candidates = collect_candidates(case, paragraphs)

    result = core.new_result(case, CHALLENGE_ID, case_id, status="ok")
    result.update({"decisions": [], "candidates": [], "counts": {},
                   "by_decision": {}, "by_function": {}, "by_type": {},
                   "scope": {
                       "candidate_only": True,
                       "rewriting": False,
                       "expanded_beyond_candidates": False,
                       "note": "Only supplied candidates are judged; no text is rewritten."},
                   "missing": [], "uncertainty": []})

    if not candidates:
        result["status"] = "empty"
        result["summary"] = "No candidate expression was supplied; no judgment is possible."
        result["missing"] = ["candidates"]
        result["uncertainty"] = ["No candidate was fabricated."]
        write_outputs(ctx, result, [])
        return 0

    decisions = []
    for cand in candidates:
        para = core.Paragraph(pid=cand["id"], doc_id="candidate", index=1, text=cand["text"])
        feats = features.detect([para])
        if not feats:
            feats = [{
                "feature_id": "F0001", "type": "unclassified", "subtype": "script_candidate",
                "paragraph_id": cand["id"], "sentence_id": f"{cand['id']}S01",
                "sentence_index": 1, "sentence_start": 0, "sentence_text": cand["text"],
                "start": 0, "end": len(cand["text"]), "quote": cand["text"],
                "severity": "low", "detector_note": "no local taxonomy match",
            }]
        for feat in feats:
            context = context_text(cand, paragraphs) or cand["text"]
            d = decide(cand, feat, context)
            decisions.append({
                "decision_id": f"D{len(decisions) + 1:04d}",
                "candidate_id": cand["id"],
                "feature_id": f"{cand['id']}-{feat.get('feature_id', 'F0001')}",
                "type": feat["type"],
                "subtype": feat["subtype"],
                "quote": feat["quote"],
                "candidate_text": cand["text"],
                "locator": cand["locator"],
                "context_locator": cand["paragraph_id"],
                "context_quote": core.truncate(context, 400),
                "section": cand.get("section", "body"),
                **d,
            })
    # An overused paragraph may contain several em dashes; report one decision
    # for the paragraph, with the occurrence count, instead of repeating it.
    merged: list[dict] = []
    em_groups: dict[str, dict] = {}
    for d in decisions:
        if d["type"] == "em_dash_overuse":
            key = d["candidate_id"]
            if key in em_groups:
                em_groups[key]["occurrences"] += 1
                em_groups[key]["quote"] += " " + d["quote"]
                continue
            d["occurrences"] = 1
            em_groups[key] = d
            merged.append(d)
        else:
            merged.append(d)
    decisions = merged
    for i, d in enumerate(decisions, 1):
        d["decision_id"] = f"D{i:04d}"
    result["decisions"] = decisions
    result["candidates"] = [{"id": c["id"], "locator": c["locator"], "chars": len(c["text"]),
                             "decisions": sum(1 for d in decisions if d["candidate_id"] == c["id"])}
                            for c in candidates]
    counts = Counter(d["decision"] for d in decisions)
    result["counts"] = {
        "candidates": len(candidates),
        "decisions": len(decisions),
        "must_fix": counts.get("must_fix", 0),
        "optional": counts.get("optional", 0),
        "preserve": counts.get("preserve", 0),
    }
    result["by_decision"] = dict(sorted(counts.items()))
    result["by_function"] = dict(sorted(Counter(d["context_function"] for d in decisions).items()))
    result["by_type"] = dict(sorted(Counter(d["type"] for d in decisions).items()))
    result["evidence_log"] = [
        {"claim": d["quote"], "source": d["candidate_id"],
         "locator": d["locator"], "decision": d["decision"],
         "context_quote": d["context_quote"]}
        for d in decisions
    ]
    if any(d["decision"] == "optional" for d in decisions):
        result["uncertainty"].append(
            "Optional rows are author choices, not automatic edits; the binary column marks them as author_choice.")
    if any(d["type"] == "unclassified" for d in decisions):
        result["uncertainty"].append(
            "Some script candidates did not match the local taxonomy and are marked for manual review.")
    result["status"] = "ok"
    result["decision_table"] = decisions
    result["summary"] = (
        f"Judged {len(decisions)} feature(s) across {len(candidates)} candidate(s): "
        f"{counts.get('must_fix', 0)} must_fix, {counts.get('optional', 0)} optional, "
        f"{counts.get('preserve', 0)} preserve. No text was rewritten.")
    result["change_records"] = [
        core.base_change("read_candidates", f"{len(candidates)} candidates"),
        core.base_change("contextual_decision", f"{len(decisions)} decisions"),
    ]
    write_outputs(ctx, result, decisions)
    return 0


def write_outputs(ctx: dict, result: dict, decisions: list[dict]) -> None:
    out = ctx["out_dir"]
    paths = []
    if decisions:
        fields = ["decision_id", "candidate_id", "feature_id", "type", "subtype",
                  "quote", "locator", "section", "context_function", "decision",
                  "binary_verdict", "reason_codes", "reason", "handling_direction",
                  "protected_elements", "confidence", "context_quote"]
        cp = out / "decision_table.csv"
        core.write_csv(cp, decisions, fields)
        paths.append((cp, "decision_table", "one row per detected feature"))
        lines = ["# AI-feature decision table", "",
                 "The table separates a formal pattern match from an editing problem. "
                 "No manuscript text is rewritten.", "",
                 "| Id | Candidate | Feature | Decision | Binary | Context function | Reason | Handling direction |",
                 "|---|---|---|---|---|---|---|---|"]
        for d in decisions:
            lines.append(
                f"| {d['decision_id']} | {d['candidate_id']} | {d['type']}/{d['subtype']} | "
                f"**{d['decision']}** | {d['binary_verdict']} | {d['context_function']} | "
                f"{d['reason_codes'][0]} | {d['handling_direction'].replace('|', '/')} |")
        lines += ["", "## Counts", "",
                  f"- must_fix: {result['counts']['must_fix']}",
                  f"- optional: {result['counts']['optional']}",
                  f"- preserve: {result['counts']['preserve']}"]
        mp = out / "decision_table.md"
        core.write_text(mp, "\n".join(lines))
        paths.append((mp, "decision_report", "human-readable decision table"))
        jp = out / "decisions.json"
        core.jdump(jp, {"schema": "ai-feature-decisions/v1", "decisions": decisions})
        paths.append((jp, "decisions_json", "machine-readable decisions"))
    core.finalize(ctx, result, core.Artifacts(out), paths)


if __name__ == "__main__":
    raise SystemExit(main())
