#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AI-like prose editing with spans, minimal rewrites and a feature ledger.

Reads a manuscript and an optional list of numbered targets.  Every AI-ish
feature is detected as a character span, rewritten only when the rewrite is
meaning-preserving, and recorded in a ledger with before/after text, rationale
and meaning risk.  Numbers, citation strings and meaningful hedges are checked
before and after; a rewrite that changes them is rejected or reported.

Outputs: ``edited_manuscript.md``, ``before_manuscript.md``,
``replacements.md`` (drop-in text per target), ``fidelity_checklist.md/.csv``
(保真核对表), ``sentence_changes.md`` (逐句对照), ``feature_ledger.csv/.json``,
``edit_diff.patch``, ``stats.json``, ``ai_feature_checklist.json``,
``fidelity_report.json`` and ``result.json``.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402
import features  # noqa: E402
import fidelity  # noqa: E402

CHALLENGE_ID = "ai-e194e609"

KEEP_TRANSITIONS = {"however", "nevertheless", "therefore", "thus", "consequently",
                    "similarly", "likewise", "specifically", "in_particular"}

LABEL_RE = re.compile(
    r"^\s*(?P<prefix>[\[【(（]?\s*(?P<id>E\d{1,2})\s*[\]】)）:：.\-]?\s+)", re.IGNORECASE)


def target_paragraphs(case: dict, paragraphs: list[core.Paragraph]) -> list[dict]:
    """Return targets with id, text and (when possible) a paragraph span."""
    raw = None
    for key in ("targets", "candidates", "passages", "segments", "items", "edits"):
        val = case.get(key)
        if isinstance(val, list) and val and any(
                isinstance(x, dict) and (x.get("text") or x.get("quote") or x.get("original"))
                for x in val):
            raw = val
            break
    if raw is None:
        for node in core._walk_dicts(case):
            for key in ("targets", "passages", "segments"):
                val = node.get(key)
                if isinstance(val, list) and val and any(
                        isinstance(x, dict) and (x.get("text") or x.get("quote")) for x in val):
                    raw = val
                    break
            if raw:
                break
    targets: list[dict] = []
    if raw:
        for i, item in enumerate(raw, 1):
            if not isinstance(item, dict):
                continue
            text = (item.get("text") or item.get("quote") or item.get("original")
                    or item.get("source_text") or "")
            if not text.strip():
                continue
            tid = str(item.get("id") or item.get("target_id") or item.get("candidate_id")
                      or f"E{i:02d}")
            pid = item.get("paragraph_id") or item.get("pid") or item.get("locator")
            context = item.get("context") or item.get("paragraph") or ""
            start = end = -1
            candidates = [p for p in paragraphs if not pid or p.pid == pid] or paragraphs
            for para in candidates:
                idx = para.text.find(text)
                if idx >= 0:
                    start, end, pid = idx, idx + len(text), para.pid
                    context = context or para.text
                    break
            targets.append({"id": tid, "text": text, "paragraph_id": pid if pid else "",
                            "start": start, "end": end, "context": context,
                            "highlights": item.get("highlights") or item.get("highlight") or [],
                            "source": "case_targets"})
        if targets:
            return targets
    # Numbered target paragraphs in the Word manuscript ("E01 ..." at the start)
    covered: set[str] = set()
    for para in paragraphs:
        m = LABEL_RE.match(para.text)
        if not m:
            continue
        rest = para.text[m.end():]
        body = rest.strip()
        if len(body) < 2:
            continue
        start = m.end() + (len(rest) - len(rest.lstrip()))
        end = start + len(body)
        targets.append({"id": m.group("id").upper(), "text": body,
                        "paragraph_id": para.pid, "start": start, "end": end,
                        "prefix": m.group("prefix"), "context": para.text,
                        "highlights": list(para.highlights), "source": "docx_label"})
        covered.add(para.pid)
    # Word highlights: the whole paragraph is the editable passage, the
    # highlighted runs are the AI-style expressions inside it.
    used_ids = {t["id"].upper() for t in targets}
    seq = 0
    for para in paragraphs:
        if para.pid in covered or not para.highlights:
            continue
        seq += 1
        while f"E{seq:02d}" in used_ids:
            seq += 1
        tid = f"E{seq:02d}"
        used_ids.add(tid)
        targets.append({"id": tid, "text": para.text,
                        "paragraph_id": para.pid, "start": 0, "end": len(para.text),
                        "context": para.text, "highlights": list(para.highlights),
                        "source": "docx_highlight"})
        covered.add(para.pid)
    if targets:
        return targets
    # Whole paragraphs that contain at least one detected feature
    for para in paragraphs:
        if features.detect([para]):
            targets.append({"id": f"E{len(targets) + 1:02d}", "text": para.text,
                            "paragraph_id": para.pid, "start": 0, "end": len(para.text),
                            "context": para.text, "highlights": [],
                            "source": "paragraph"})
    return targets


def sentence_span(text: str, sentence_index: int) -> tuple[int, int]:
    spans = core.split_sentences(text)
    if 1 <= sentence_index <= len(spans):
        return spans[sentence_index - 1][0], spans[sentence_index - 1][1]
    return 0, len(text)


def replace_span(text: str, start: int, end: int, replacement: str) -> str:
    return text[:start] + replacement + text[end:]


def cap_first(text: str) -> str:
    for i, ch in enumerate(text):
        if ch.isalpha():
            return text[:i] + ch.upper() + text[i + 1:]
    return text


def clean_sentence(text: str) -> str:
    text = re.sub(r"\s{2,}", " ", text)
    text = re.sub(r"\s+([,.;:!?，。；：！？])", r"\1", text)
    text = re.sub(r"([,;:])\s*([,;:])", r"\1", text)
    text = re.sub(r"\(\s*\)", "", text)
    text = text.strip()
    if text and text[0].islower():
        text = cap_first(text)
    return text


def rewrite_sentence(sentence: str, feats: list[dict]) -> tuple[str, list[dict]]:
    """Apply the feature rules to one sentence with sentence-local offsets."""
    edits = []
    actions = []
    for feat in feats:
        local_start = feat["start"] - feat["sentence_start"]
        local_end = feat["end"] - feat["sentence_start"]
        before = sentence[local_start:local_end]
        action, replacement, rationale, risk = decide_rewrite(feat, sentence, before)
        if action in ("rewrite", "delete", "delete_sentence"):
            if action == "delete_sentence":
                edits.append((0, len(sentence), ""))
            else:
                edits.append((local_start, local_end, replacement))
        actions.append({"feature": feat, "action": action, "replacement": replacement,
                        "rationale": rationale, "risk": risk, "before": before})
    if not edits:
        return sentence, actions
    out = sentence
    for start, end, repl in sorted(edits, key=lambda x: x[0], reverse=True):
        out = replace_span(out, start, end, repl)
    out = clean_sentence(out)
    return out, actions


def decide_rewrite(feat: dict, sentence: str, before: str) -> tuple[str, str, str, str]:
    ftype, subtype = feat["type"], feat["subtype"]
    if ftype == "formulaic_transition":
        if subtype in KEEP_TRANSITIONS:
            return "keep", before, "logical relation is explicit and useful", "low"
        if re.search(r"\d", sentence) and subtype in ("therefore", "thus", "consequently"):
            return "keep", before, "numeric result needs its causal connective", "low"
        replacement = ""
        # keep the following comma/space handling in clean_sentence
        return "delete", replacement, "connector adds no relation; delete it", "low"
    if ftype == "inflated_claim":
        replacement = neutral_replacement(before)
        if replacement is None:
            return "keep", before, "no meaning-preserving neutral form; author decision", "high"
        if replacement == "":
            return "delete", "", "delete evaluative inflation", "medium"
        return "rewrite", replacement, "replace evaluative inflation with a neutral verb", "medium"
    if ftype == "not_x_but_y":
        replacement = direct_contrast(before, subtype)
        if replacement is None:
            return "keep", before, "contrast carries scope or cannot be reordered safely", "high"
        return "rewrite", replacement, "state the positive claim directly; both terms kept", "low"
    if ftype == "generic_summary":
        if subtype in ("en_summary", "zh_summary"):
            return "delete", "", "remove the summary label; keep the proposition", "low"
        words = len(re.findall(r"[A-Za-z0-9]+|[\u4e00-\u9fff]", sentence))
        if words <= 18 and not re.search(r"\d", sentence) and not core.extract_citations(sentence):
            return "delete_sentence", "", "content-free significance statement", "medium"
        return "keep", before, "sentence contains specific content; only the label is removed", "low"
    if ftype == "excessive_hedging":
        replacement = collapse_hedge(before)
        if replacement == before:
            return "keep", before, "hedges are separated and may each carry scope", "low"
        return "rewrite", replacement, "collapse stacked hedges without changing modality", "low"
    if ftype == "em_dash_overuse":
        return "rewrite", ",", "replace an overused dash with ordinary punctuation", "low"
    if ftype == "empty_triad":
        return "flag", before, "three abstractions without a measured quantity; author must specify", "high"
    if ftype == "unsupported_generalization":
        return "flag", before, "unsourced appeal to prior studies; add a citation or drop the attribution", "high"
    if ftype == "mechanical_sequence":
        return "keep", before, "sequence marker may carry method order; merge only if items repeat", "low"
    return "keep", before, "no safe deterministic rewrite", "medium"


def neutral_replacement(phrase: str) -> str | None:
    low = phrase.lower()
    table = [
        (r"plays?\s+(?:a|an)\s+(?:crucial|pivotal|vital|key|critical|important)\s+role\s+in", "contributes to"),
        (r"plays?\s+(?:a|an)\s+(?:crucial|pivotal|vital|key|critical|important)\s+role\s+for", "contributes to"),
        (r"(?:sheds?|casts?)\s+(?:new\s+)?light\s+on", "clarifies"),
        (r"(?:paves?|paved)\s+the\s+way\s+for", "enables"),
        (r"opens?\s+(?:new\s+)?(?:avenues?|possibilities|directions)", "offers a direction"),
        (r"holds?\s+(?:great\s+)?promise\s+for", "may be useful for"),
        (r"(?:provides?|offers?)\s+valuable\s+insights?\s+(?:into|for)", "clarifies"),
        (r"(?:underscores?|highlights?)\s+the\s+(?:importance|potential|need)\s+of", "supports"),
        (r"\bunprecedented\b\s*", ""),
        (r"\brevolutionary\b\s*", ""),
        (r"\bgroundbreaking\b\s*", ""),
        (r"\bparadigm[- ]shifting\b\s*", ""),
        (r"\bremarkably\s+", ""),
        (r"\b(?:robustly|clearly|convincingly|definitively)\s+", ""),
        (r"\b(?:significantly|substantially)\s+", ""),
        (r"(?:起到|发挥)(?:了)?(?:至关|重要|关键|核心)(?:的)?作用", "有助于"),
        (r"(?:具有|有着)(?:重要|深远|重大)(?:的)?(?:理论|现实|指导|实践)意义", ""),
        (r"(?:提供|开辟)(?:了)?(?:新的)?(?:思路|方向|途径|视角)", "提示"),
        (r"(?:奠定)(?:了)?(?:坚实|重要)(?:的)?基础", "为……提供依据"),
        (r"(?:注入)(?:了)?(?:新的)?(?:活力|动力)", ""),
        (r"(?:前所|史无前例|革命性|颠覆性)", ""),
    ]
    for pattern, repl in table:
        if re.search(pattern, phrase, re.IGNORECASE):
            return repl
    return None


def direct_contrast(phrase: str, subtype: str) -> str | None:
    # "not caused by X but by Y" -> "caused by Y rather than X"
    m = re.search(r"\bnot\s+(\w+)\s+by\s+([^,.;:]{1,50}?)\s+but\s+by\s+([^,.;:]{1,50})",
                  phrase, re.IGNORECASE)
    if m:
        participle, x, y = m.group(1), m.group(2).strip(), m.group(3).strip()
        return f"{participle} by {y} rather than {x}"
    # "was not caused by X but by Y" -> "was caused by Y rather than by X"
    m = re.search(r"\b(was|is|were|are)\s+not\s+(\w+)\s+by\s+([^,.;:]{1,50}?)\s+but\s+by\s+([^,.;:]{1,50})",
                  phrase, re.IGNORECASE)
    if m:
        verb, participle, x, y = m.group(1), m.group(2), m.group(3).strip(), m.group(4).strip()
        return f"{verb} {participle} by {y} rather than by {x}"
    m = re.search(r"\bnot\s+(?:only\s+)?([^,.;:]{1,70}?)\s+but\s+(?:also\s+)?([^,.;:]{1,70})",
                  phrase, re.IGNORECASE)
    if m:
        x, y = m.group(1).strip(), m.group(2).strip()
        if subtype == "en_not_only":
            return f"{y} as well as {x}"
        return f"{y} rather than {x}"
    m = re.search(r"不是([^，。；]{1,40})[，,]\s*而是([^，。；]{1,50})", phrase)
    if m:
        return f"{m.group(2).strip()}，而非{m.group(1).strip()}"
    m = re.search(r"并非([^，。；]{1,40})[，,]\s*而是([^，。；]{1,50})", phrase)
    if m:
        return f"{m.group(2).strip()}，而非{m.group(1).strip()}"
    return None


def collapse_hedge(phrase: str) -> str:
    out = phrase
    out = re.sub(r"\b(may|might|could)\s+(?:potentially|possibly|conceivably)\b",
                 r"\1", out, flags=re.IGNORECASE)
    out = re.sub(r"\b(?:potentially|possibly)\s+(may|might|could)\b",
                 r"\1", out, flags=re.IGNORECASE)
    out = re.sub(r"\bit\s+is\s+possible\s+that\s+([^.]{3,120}?)\s+(may|might|could)\b",
                 r"\1 \2", out, flags=re.IGNORECASE)
    out = out.replace("可能会", "可能").replace("或许可能", "可能")
    out = out.replace("在一定程度上可能", "可能")
    return out


def rewrite_target(target: dict) -> tuple[str, list[dict]]:
    text = target["text"]
    para = core.Paragraph(pid=target["id"], doc_id="target", index=1, text=text)
    feats = features.detect([para])
    by_sentence: dict[int, list[dict]] = {}
    for feat in feats:
        by_sentence.setdefault(feat["sentence_index"], []).append(feat)
    out = text
    # rewrite from the last sentence backwards so offsets stay valid
    all_actions = []
    for sent_no in sorted(by_sentence, reverse=True):
        s0, s1 = sentence_span(out, sent_no)
        sentence = out[s0:s1]
        local_feats = []
        for feat in by_sentence[sent_no]:
            local = dict(feat)
            local["sentence_start"] = 0
            local["start"] = feat["start"] - s0
            local["end"] = feat["end"] - s0
            local_feats.append(local)
        new_sentence, actions = rewrite_sentence(sentence, local_feats)
        # restore absolute offsets for the ledger
        for act in actions:
            for feat in by_sentence[sent_no]:
                if act["feature"]["feature_id"] == feat["feature_id"]:
                    act["feature"] = feat
                    break
        all_actions.extend(actions)
        out = out[:s0] + new_sentence + out[s1:]
    order = {f["feature_id"]: i for i, f in enumerate(feats)}
    all_actions.sort(key=lambda a: order.get(a["feature"]["feature_id"], 0))
    return out, all_actions


def apply_agent_edits(target_text: str, baseline_after: str, edits: dict,
                      actions: list[dict]) -> tuple[str, list[dict]]:
    """Apply per-feature or per-target overrides from /app/work/edits.json."""
    out = baseline_after
    notes = []
    for action in actions:
        fid = action["feature"]["feature_id"]
        override = (edits.get("features") or {}).get(fid)
        if not override:
            continue
        kind = override.get("action", "keep")
        if kind == "keep":
            # restore the original span from the baseline target text
            before = action["before"]
            after = action.get("replacement", "")
            if after:
                out = out.replace(after, before, 1)
            action["action"] = "keep"
            action["rationale"] = override.get("note") or "agent preserved this span"
        elif kind in ("rewrite", "delete"):
            after = override.get("after", "")
            action["action"] = kind
            action["replacement"] = after
            action["rationale"] = override.get("note") or "agent override"
            out = out.replace(action.get("replacement", ""), after, 1) if action.get("replacement") else out
        notes.append({"feature_id": fid, "action": kind})
    target_override = (edits.get("targets") or {}).get(edits.get("_current_target", ""))
    if target_override:
        out = target_override
        notes.append({"target": edits.get("_current_target"), "action": "replace_text"})
    return out, notes


def read_config(case: dict, task_text: str = "") -> dict:
    """Read optional genre / language / lock-scope / author-requirement settings."""
    cfg: dict = {}
    for key in ("config", "settings", "options", "requirements", "edit_requirements", "rules"):
        val = case.get(key)
        if isinstance(val, dict):
            cfg.update(val)
    language = cfg.get("language") or case.get("language") or ""
    genre = cfg.get("genre") or case.get("genre") or ""
    tone = cfg.get("tone") or cfg.get("style") or ""
    scope = cfg.get("scope") or cfg.get("edit_scope") or "targets_only"
    locked = cfg.get("locked_targets") or cfg.get("locked_paragraphs") or cfg.get("lock_scope") or []
    if isinstance(locked, str):
        locked = [locked]
    author = cfg.get("author_requirements") or cfg.get("author_notes") or case.get("author_requirements") or []
    if isinstance(author, str):
        author = [author]
    return {
        "language": language or "auto (follow the manuscript)",
        "genre": genre or "auto (scientific manuscript)",
        "tone": tone or "scientific, neutral, faithful",
        "scope": scope,
        "locked_scope": [str(x) for x in locked],
        "author_requirements": [str(x) for x in author],
        "task_text_chars": len(task_text or ""),
        "readonly_rule": "paragraphs outside the numbered targets are never edited",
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
    config = read_config(case, ctx.get("task_text", ""))
    targets = target_paragraphs(case, paragraphs)
    locked_ids = {x.strip().lower() for x in config["locked_scope"]}
    for t in targets:
        if t["id"].lower() in locked_ids or (t.get("paragraph_id") or "").lower() in locked_ids:
            t["locked"] = True

    result = core.new_result(case, CHALLENGE_ID, case_id, status="ok")
    result.update({"manuscript": "", "before_manuscript": "",
                   "feature_ledger": [], "features": [], "edits": [],
                   "diff_text": "", "fidelity": {}, "targets": [],
                   "coverage": {}, "missing": [], "uncertainty": [],
                   "replacements": [], "fidelity_checklist": [], "sentence_changes": [],
                   "unchanged_targets": [], "declined_edits": [], "stats": {},
                   "scope_check": {}, "feature_checklist": [], "config_used": config})
    if config["language"] and not str(config["language"]).startswith("auto"):
        result["language"] = config["language"]

    before = "\n\n".join(p.text for p in paragraphs if p.text.strip())
    if not targets and not before.strip():
        result["status"] = "empty"
        result["summary"] = "No manuscript text and no target passages were supplied."
        result["missing"] = ["manuscript"]
        result["uncertainty"] = ["Nothing was detected or rewritten."]
        write_outputs(ctx, result, "", "", "")
        return 0
    if not targets:
        targets = [{"id": f"E{i:02d}", "text": p.text, "paragraph_id": p.pid,
                    "start": 0, "end": len(p.text), "context": p.text, "highlights": [],
                    "source": "paragraph"}
                   for i, p in enumerate([p for p in paragraphs if p.text.strip()], 1)]
    result["before_manuscript"] = before
    result["targets"] = [{"id": t["id"], "paragraph_id": t["paragraph_id"],
                          "chars": len(t["text"]), "source": t["source"],
                          "highlight": t.get("highlights", []),
                          "locked": bool(t.get("locked"))}
                         for t in targets]

    edits = {}
    edits_path = Path(args.edits) if args.edits else ctx["work_dir"] / "edits.json"
    if edits_path.exists():
        loaded = core.jload(edits_path, {})
        if isinstance(loaded, dict):
            edits = loaded

    ledger: list[dict] = []
    target_results = []
    checklist_rows: list[dict] = []
    sentence_rows: list[dict] = []
    stats_rows: list[dict] = []
    global_id = 0
    for target in targets:
        if target.get("locked"):
            after_text, actions = target["text"], []
        else:
            after_text, actions = rewrite_target(target)
        for act in actions:
            global_id += 1
            act["feature"]["feature_id"] = f"F{global_id:04d}"
        if edits and not target.get("locked"):
            edits["_current_target"] = target["id"]
            after_text, notes = apply_agent_edits(target["text"], after_text, edits, actions)
            if notes:
                result["edits"].extend([dict(n, target_id=target["id"]) for n in notes])
        target_results.append({"target": target, "after": after_text, "actions": actions})
        for act in actions:
            feat = act["feature"]
            sentence_text = feat["sentence_text"]
            ledger.append({
                "feature_id": feat["feature_id"],
                "target_id": target["id"],
                "type": feat["type"],
                "subtype": feat["subtype"],
                "paragraph_id": feat["paragraph_id"],
                "sentence_id": feat["sentence_id"],
                "locator": f"{target['id']}|{feat['paragraph_id']}|s{feat['sentence_index']}|c{feat['start']}-{feat['end']}",
                "quote": feat["quote"],
                "sentence_before": sentence_text,
                "sentence_after": after_text if act["action"] in ("rewrite", "delete", "delete_sentence") else sentence_text,
                "action": act["action"],
                "replacement": act["replacement"],
                "rationale": act["rationale"],
                "meaning_risk": act["risk"],
                "severity": feat["severity"],
                "preserved": preserved_elements(sentence_text, after_text),
            })
        expected = fidelity.expected_deltas(actions)
        check = fidelity.check_target(target["text"], after_text, target["id"], expected)
        checklist_rows.append(fidelity.build_checklist_row(target, after_text, actions, check))
        sentence_rows.extend(fidelity.sentence_comparison(target["text"], after_text,
                                                          actions, target["id"]))
        stats_rows.append(dict(fidelity.stats(target["text"], after_text), target_id=target["id"]))

    result["feature_ledger"] = ledger
    result["features"] = [{k: v for k, v in row.items()
                           if k in ("feature_id", "target_id", "type", "subtype", "quote",
                                    "action", "meaning_risk", "locator")} for row in ledger]
    result["fidelity_checklist"] = checklist_rows
    result["sentence_changes"] = sentence_rows
    result["replacements"] = [{"id": r["target_id"], "paragraph_id": r["paragraph_id"],
                               "original": r["original"], "revised": r["revised"],
                               "changed": r["changed"], "status": r["status"],
                               "reasons": r["change_reasons"]} for r in checklist_rows]
    result["unchanged_targets"] = [
        {"id": r["target_id"], "status": r["status"],
         "reason": "locked by config" if r["status"] == "locked"
         else "原句已清楚或没有可安全改写的特征，按原文保留"}
        for r in checklist_rows if not r["changed"]]
    result["declined_edits"] = [
        {"feature_id": r["feature_id"], "target_id": r["target_id"], "type": r["type"],
         "quote": r["quote"], "action": r["action"], "rationale": r["rationale"],
         "meaning_risk": r["meaning_risk"]}
        for r in ledger if r["action"] in ("keep", "flag")]
    result["coverage"] = {
        "targets": len(targets),
        "targets_mapped": sum(1 for t in targets if t["start"] >= 0),
        "targets_changed": sum(1 for r in checklist_rows if r["changed"]),
        "targets_unchanged": sum(1 for r in checklist_rows if not r["changed"]),
        "targets_flagged": sum(1 for r in checklist_rows if r["status"] == "flagged"),
        "targets_needs_review": sum(1 for r in checklist_rows if r["status"] == "needs_review"),
        "targets_error": sum(1 for r in checklist_rows if r["status"] == "error"),
        "features": len(ledger),
        "features_rewritten": sum(1 for r in ledger if r["action"] == "rewrite"),
        "features_deleted": sum(1 for r in ledger if r["action"] in ("delete", "delete_sentence")),
        "features_deleted_sentences": sum(1 for r in ledger if r["action"] == "delete_sentence"),
        "features_flagged": sum(1 for r in ledger if r["action"] == "flag"),
        "features_kept": sum(1 for r in ledger if r["action"] == "keep"),
        "by_type": dict(sorted(Counter(r["type"] for r in ledger).items())),
    }

    # reconstruct the manuscript
    if all(t["start"] >= 0 and t["paragraph_id"] for t in targets):
        edited, replaced_count = reconstruct(paragraphs, target_results)
        result["reconstruction"] = {"mode": "in_place", "paragraphs_replaced": replaced_count}
    else:
        edited = assemble_targets(target_results)
        result["reconstruction"] = {"mode": "target_sections",
                                    "note": "not every target mapped to a paragraph"}
    target_pids = {t["paragraph_id"] for t in targets if t.get("paragraph_id")}
    changed_pids = {item["target"]["paragraph_id"] for item in target_results
                    if item["target"].get("paragraph_id") and item["after"] != item["target"]["text"]}
    result["scope_check"] = {
        "locked_scope_ok": changed_pids <= target_pids,
        "mode": result["reconstruction"]["mode"],
        "target_paragraphs": sorted(target_pids),
        "changed_paragraphs": sorted(changed_pids),
        "out_of_scope_changed": sorted(changed_pids - target_pids),
        "readonly_paragraphs": sum(1 for p in paragraphs if p.pid not in target_pids),
    }
    result["manuscript"] = edited
    result["main_result"] = edited
    result["diff_text"] = core.unified_diff(before, edited, "before.md", "edited.md")
    result["stats"] = {"global": fidelity.stats(before, edited), "targets": stats_rows}
    before_counts = Counter()
    for row in ledger:
        before_counts[row["type"]] += 1
    after_counts = result["stats"]["global"]["features_after"]
    result["feature_checklist"] = [
        dict(d, found=before_counts.get(d["id"], 0),
             remaining_after=after_counts.get(d["id"], 0))
        for d in features.FEATURE_DIMENSIONS]
    result["fidelity"] = fidelity_report(before, edited, ledger, checklist_rows)
    if not result["fidelity"]["ok"]:
        result["status"] = "partial"
    if any(r["action"] == "flag" for r in ledger):
        result["status"] = "partial"
        result["uncertainty"].append(
            "Some spans were flagged but not rewritten: a safe rewrite would require "
            "author data or a decision (empty triad item, citation, or author intent).")
    review_rows = [r for r in checklist_rows if r["status"] == "needs_review"]
    if review_rows:
        result["status"] = "partial"
        result["uncertainty"].append(
            "Fidelity review items remain for: " + ", ".join(r["target_id"] for r in review_rows)
            + ". See fidelity_checklist pending_review.")
    if not ledger:
        result["uncertainty"].append("No AI-ish feature was detected in the supplied targets.")
    result["missing"] = [f"{r['feature_id']}:{r['type']}_needs_author" for r in ledger
                         if r["action"] == "flag"]
    result["missing"] += [f"{r['target_id']}:needs_review:{'; '.join(r['pending_review'])}"
                          for r in review_rows]
    result["summary"] = (
        f"Processed {len(targets)} targets; changed {sum(1 for r in checklist_rows if r['changed'])}, "
        f"kept {sum(1 for r in checklist_rows if not r['changed'])}. "
        f"Detected {len(ledger)} AI-ish spans; rewrote {sum(1 for r in ledger if r['action'] == 'rewrite')}, "
        f"deleted {sum(1 for r in ledger if r['action'] in ('delete', 'delete_sentence'))}, "
        f"kept {sum(1 for r in ledger if r['action'] == 'keep')}, "
        f"flagged {sum(1 for r in ledger if r['action'] == 'flag')}. "
        f"Fidelity ok: {result['fidelity']['ok']}; scope locked: {result['scope_check']['locked_scope_ok']}.")
    result["change_records"] = [
        core.base_change("read_config", config["scope"]),
        core.base_change("detect_features", f"{len(ledger)} spans"),
        core.base_change("rewrite_targets", f"{len(targets)} targets"),
        core.base_change("fidelity_check", str(result["fidelity"]["ok"])),
    ]
    write_outputs(ctx, result, before, edited, result["diff_text"])
    return 0


def reconstruct(paragraphs: list[core.Paragraph], target_results: list[dict]) -> tuple[str, int]:
    by_para: dict[str, list[tuple[int, int, str]]] = {}
    for item in target_results:
        t = item["target"]
        if t["start"] < 0:
            continue
        by_para.setdefault(t["paragraph_id"], []).append((t["start"], t["end"], item["after"]))
    out = []
    replaced = 0
    for para in paragraphs:
        text = para.text
        for start, end, after in sorted(by_para.get(para.pid, []), key=lambda x: x[0], reverse=True):
            text = text[:start] + after + text[end:]
            replaced += 1
        out.append(text)
    return "\n\n".join(out), replaced


def assemble_targets(target_results: list[dict]) -> str:
    lines = ["# Edited target passages", "",
             "> Targets that could not be mapped to a manuscript paragraph are shown as sections.",
             ""]
    for item in target_results:
        t = item["target"]
        lines += [f"## {t['id']}", "", item["after"], ""]
    return "\n".join(lines)


def preserved_elements(before: str, after: str) -> str:
    kept = []
    if sorted(core.extract_numbers(before)) == sorted(core.extract_numbers(after)):
        kept.append("numbers")
    if core.extract_citations(before) == core.extract_citations(after):
        kept.append("citations")
    if fidelity.extract_quotes(before) == fidelity.extract_quotes(after):
        kept.append("quotes")
    if fidelity.count_hedges(after) <= fidelity.count_hedges(before):
        kept.append("hedge_strength")
    if fidelity.count_negation(after) == fidelity.count_negation(before):
        kept.append("negation")
    return "; ".join(kept)


def counter_hedges(text: str) -> int:
    return len(features.HEDGE_RE.findall(text or ""))


def fidelity_report(before: str, after: str, ledger: list[dict],
                    checklist_rows: list[dict] | None = None) -> dict:
    bnum, anum = Counter(core.extract_numbers(before)), Counter(core.extract_numbers(after))
    bcite, acite = set(core.extract_citations(before)), set(core.extract_citations(after))
    bhedge, ahedge = counter_hedges(before), counter_hedges(after)
    bstrong = len(fidelity.STRONG_RE.findall(before or ""))
    astrong = len(fidelity.STRONG_RE.findall(after or ""))
    bneg = fidelity.count_negation(before)
    aneg = fidelity.count_negation(after)
    lost_numbers = sorted(set(bnum) - set(anum))
    new_numbers = sorted(set(anum) - set(bnum))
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
    if astrong > bstrong:
        errors.append("claim strength increased")
    gcheck = fidelity.check_target(before, after, "global")
    for item in gcheck["items"]:
        if item["group"] in ("numbers", "citations", "claim_strength"):
            continue
        if item["status"] == "error":
            errors.append(f"{item['label']}: {item.get('note', '')}".strip())
    summary_rows = checklist_rows or []
    return {
        "ok": not errors,
        "errors": errors,
        "numbers": {"before": sum(bnum.values()), "after": sum(anum.values()),
                    "lost": lost_numbers, "introduced": new_numbers},
        "citations": {"before": sorted(bcite), "after": sorted(acite),
                      "lost": lost_cites, "introduced": new_cites},
        "quotes": {"before": fidelity.extract_quotes(before),
                   "after": fidelity.extract_quotes(after)},
        "terms": {"before": sorted(set(fidelity.extract_acronyms(before))),
                  "after": sorted(set(fidelity.extract_acronyms(after)))},
        "hedges": {"before": bhedge, "after": ahedge,
                   "note": "rewrites may reduce stacked hedges but must not add modality"},
        "claim_strength": {"strong_verbs_before": bstrong, "strong_verbs_after": astrong},
        "negation": {"before": bneg, "after": aneg,
                     "note": "a decrease is expected only when a not-X-but-Y span was rewritten"},
        "groups": {item["group"]: {"status": item["status"], "lost": item["lost"],
                                   "added": item["added"], "note": item.get("note", "")}
                   for item in gcheck["items"]},
        "targets": {r["target_id"]: {"status": r["status"], "errors": r["errors"],
                                     "pending_review": r["pending_review"]}
                    for r in summary_rows},
        "checklist_status": dict(Counter(r["status"] for r in summary_rows)),
        "edited_features": len(ledger),
    }


def write_outputs(ctx: dict, result: dict, before: str, edited: str, diff: str) -> None:
    out = ctx["out_dir"]
    paths = []
    ledger = result.get("feature_ledger", []) or []
    checklist_rows = result.get("fidelity_checklist", []) or []
    if before:
        bp = out / "before_manuscript.md"
        core.write_text(bp, before)
        paths.append((bp, "before_manuscript", "input text for comparison"))
    if edited:
        ep = out / "edited_manuscript.md"
        core.write_text(ep, edited)
        paths.append((ep, "manuscript", "edited text"))
    if ledger:
        fields = ["feature_id", "target_id", "type", "subtype", "locator", "quote",
                  "sentence_before", "sentence_after", "action", "replacement",
                  "rationale", "meaning_risk", "severity", "preserved"]
        lp = out / "feature_ledger.csv"
        core.write_csv(lp, ledger, fields)
        paths.append((lp, "feature_ledger", "one row per detected span"))
        jp = out / "feature_ledger.json"
        core.jdump(jp, {"schema": "ai-feature-ledger/v1", "features": ledger})
        paths.append((jp, "feature_ledger_json", "machine-readable ledger"))
    if checklist_rows:
        cp = out / "fidelity_checklist.md"
        core.write_text(cp, fidelity.render_checklist_md(checklist_rows))
        paths.append((cp, "fidelity_checklist", "per-target fidelity checklist"))
        csv_rows = [dict(r, actions="; ".join(r["actions"]),
                         checks=json.dumps(r["checks"], ensure_ascii=False, sort_keys=True),
                         pending_review="; ".join(r["pending_review"]),
                         errors="; ".join(r["errors"]),
                         change_reasons="; ".join(r["change_reasons"]),
                         highlight="; ".join(str(h) for h in r.get("highlight", [])))
                    for r in checklist_rows]
        cp_csv = out / "fidelity_checklist.csv"
        core.write_csv(cp_csv, csv_rows,
                       ["target_id", "paragraph_id", "status", "changed", "actions", "checks",
                        "pending_review", "errors", "change_reasons", "highlight",
                        "original", "revised"])
        paths.append((cp_csv, "fidelity_checklist_csv", "fidelity checklist as CSV"))
        rp = out / "replacements.md"
        core.write_text(rp, fidelity.render_replacements_md(checklist_rows))
        paths.append((rp, "replacements", "drop-in replacement text per target"))
    if result.get("sentence_changes"):
        sp = out / "sentence_changes.md"
        core.write_text(sp, fidelity.render_sentence_changes_md(result["sentence_changes"]))
        paths.append((sp, "sentence_changes", "sentence-level before/after/reason table"))
    if result.get("stats"):
        stp = out / "stats.json"
        core.jdump(stp, result["stats"])
        paths.append((stp, "stats", "before/after counts, similarity and feature counts"))
    if result.get("feature_checklist"):
        fcp = out / "ai_feature_checklist.json"
        core.jdump(fcp, {"schema": "ai-feature-checklist/v1",
                         "dimensions": result["feature_checklist"]})
        paths.append((fcp, "feature_checklist", "AI-feature dimension checklist with counts"))
    if diff:
        dp = out / "edit_diff.patch"
        core.write_text(dp, diff)
        paths.append((dp, "diff", "unified before/after diff"))
    fp = out / "fidelity_report.json"
    core.jdump(fp, result.get("fidelity", {}))
    paths.append((fp, "fidelity_report", "numbers, citations, quotes, hedges, claim strength"))
    core.finalize(ctx, result, core.Artifacts(out), paths)


if __name__ == "__main__":
    raise SystemExit(main())
