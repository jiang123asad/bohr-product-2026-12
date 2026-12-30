#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Defensive-language taxonomy and deterministic triage.

A "defensive" span is not automatically redundant.  The classifier separates:

* ``necessary``  - a design limitation, negative result, scope condition,
  genuine uncertainty or reported constraint that must stay;
* ``redundant``  - empty framing, double hedging, unsourced alternative
  explanations, generic caution or generic future-work boilerplate;
* ``unverified`` - an outline question or unresolved issue that the materials
  do not establish and that must not be written as a defect;
* ``overgeneralized`` - a universal claim followed by a denial, which should be
  bounded rather than defended;
* ``needs_review`` - ambiguous; the author decides.

The module is shared by the drafting, editing and routing packages.
"""

from __future__ import annotations

import re
from collections import Counter

import core

# Chinese and English surface rules share one decision path.  Without this
# canonicalisation a ``*_zh`` match used to fall through to ``needs_review``
# even when its English counterpart was safely handled.
CATEGORY_ALIASES = {
    "empty_framing_zh": "empty_framing",
    "double_hedge_zh": "double_hedge",
    "generic_caution_zh": "generic_caution",
    "generic_future_work_zh": "generic_future_work",
    "vague_qualifier_zh": "vague_qualifier",
    "unsourced_alternative_zh": "unsourced_alternative",
}

REDUNDANT_CATEGORIES = {
    "empty_framing", "double_hedge", "resource_disclaimer", "opinion_hedge",
    "vague_qualifier", "generic_caution", "unsourced_alternative",
    "generic_future_work",
}

NECESSARY_CUES = [
    r"\b(?:cross-sectional|longitudinal|retrospective|prospective|randomi[sz]ed|"
    r"non-randomi[sz]ed|observational|single[- ](?:centre|center|site|arm|batch)|"
    r"small sample|sample size|selection bias|measurement error|missing data|"
    r"confound|did not (?:measure|assess|test|include)|not (?:measured|assessed|tested)|"
    r"negative result|null result|no significant|underpowered|generali[sz]ab)\b",
    r"(?:横断面|纵向|回顾性|前瞻性|随机|非随机|观察性|单中心|样本量|选择偏倚|测量误差|缺失数据|"
    r"混杂|未测量|未评估|阴性结果|无显著|把握度不足|外推)",
]

UNVERIFIED_CUES = [
    r"\b(?:to be (?:verified|confirmed|determined)|unverified|unknown|unclear|"
    r"not (?:yet )?(?:known|assessed|measured)|open question|hypothesi[sz])\b",
    r"(?:待核实|待确认|尚未确定|未知|不清楚|未评估|未测量|有待验证|假设)",
]

FUTURE_CUES = [
    r"\b(?:future (?:work|research|studies)|further (?:work|research|studies)|"
    r"should be (?:tested|examined|explored)|next step|recommend(?:ed|ation)?)\b",
    r"(?:未来研究|后续研究|进一步研究|有待|建议)",
]

FINDING_CUES = [
    r"\b(?:we (?:found|observed|measured|recorded|detected)|the (?:results|data) (?:show|showed|indicate)|"
    r"increased|decreased|declined|improved|reduced|higher|lower)\b",
    r"\d+(?:\.\d+)?\s?%|\bp\s*[<=>]\s*0?\.\d",
    r"(?:结果|发现|观察到|增加|降低|下降|提高)",
]

LIMITATION_CUES = [
    r"\b(?:limitation|limited|cannot|could not|did not|only|single|small|"
    r"confound|bias|generali[sz]|underpowered|missing)\b",
    r"(?:局限|限制|不足|仅|单一|无法|未能|偏倚|外推)",
]

STOPWORDS = {
    "the", "and", "that", "this", "with", "from", "were", "was", "have", "has",
    "for", "not", "but", "are", "our", "their", "which", "would", "could",
    "should", "may", "might", "can", "into", "than", "then", "also", "such",
    "these", "those", "there", "here", "been", "being", "does", "did", "how",
    "what", "when", "where", "while", "because", "about", "more", "most",
    "some", "any", "all", "each", "other", "only", "very", "much", "many",
}


def content_tokens(text: str) -> set[str]:
    words = re.findall(r"[A-Za-z][A-Za-z\-]{3,}|[\u4e00-\u9fff]{2,6}", text or "")
    return {w.lower() for w in words if w.lower() not in STOPWORDS}


def has_any(patterns: list[str], text: str) -> bool:
    return any(re.search(p, text or "", re.IGNORECASE) for p in patterns)


def evidence_match(sentence: str, evidence_text: str) -> dict:
    s_tokens = content_tokens(sentence)
    e_tokens = content_tokens(evidence_text)
    if not s_tokens or not e_tokens:
        return {"score": 0.0, "supported": False, "shared": []}
    shared = sorted(s_tokens & e_tokens)
    jaccard = len(shared) / len(s_tokens | e_tokens)
    limitation_bonus = 0.15 if (has_any(LIMITATION_CUES, sentence)
                                and has_any(LIMITATION_CUES, evidence_text)) else 0.0
    score = round(min(1.0, jaccard + limitation_bonus), 4)
    return {"score": score, "supported": score >= 0.20 or len(shared) >= 2,
            "shared": shared[:12]}


def sentence_units(text: str) -> list[dict]:
    out = []
    for p_idx, para in enumerate(core.split_paragraphs(text), 1):
        for s_idx, (start, end, sent) in enumerate(core.split_sentences(para), 1):
            out.append({"paragraph": p_idx, "sentence": s_idx, "text": sent,
                        "start": start, "end": end, "paragraph_text": para})
    return out


def overgeneralized_spans(sentence: str) -> list[dict]:
    out = []
    universal = re.search(r"\b(all|every|always|never|any|none|universally)\b", sentence, re.IGNORECASE)
    denial = re.search(r"\b(although|but|except|cannot|not all|may not|does not|do not|"
                       r"only|however)\b", sentence, re.IGNORECASE)
    if universal and denial:
        out.append({"start": universal.start(), "end": universal.end(),
                    "text": universal.group(0), "category": "overgeneralized"})
    for m in re.finditer(r"(?:所有|全部|任何|从不|总是)", sentence):
        if re.search(r"(?:但|然而|并非|不能|不完全|仅)", sentence):
            out.append({"start": m.start(), "end": m.end(), "text": m.group(0),
                        "category": "overgeneralized"})
    return out


def classify_text(text: str, evidence_text: str = "") -> list[dict]:
    """Return one issue per defensive span, with a keep/remove decision."""
    issues: list[dict] = []
    seen_limitations: list[set[str]] = []
    for unit in sentence_units(text):
        sentence = unit["text"]
        spans = core.find_defensive_spans(sentence)
        spans.extend(overgeneralized_spans(sentence))
        canonical_spans = []
        for span in spans:
            copied = dict(span)
            detected = copied["category"]
            copied["category"] = CATEGORY_ALIASES.get(detected, detected)
            copied["rule_id"] = detected
            canonical_spans.append(copied)
        spans = canonical_spans
        # A limitation repeated in a later sentence is redundant even when it
        # contains no defensive phrase of its own.
        tokens_sentence = content_tokens(sentence)
        if (has_any(LIMITATION_CUES, sentence) and len(tokens_sentence) >= 3
                and any(len(tokens_sentence & prior) >= max(3, int(0.6 * len(tokens_sentence)))
                        for prior in seen_limitations)):
            if not any(s["start"] == 0 and s["end"] == len(sentence) for s in spans):
                spans.append({"start": 0, "end": len(sentence),
                              "text": sentence, "category": "repeated_limitation"})
        # dedupe identical spans
        spans.sort(key=lambda s: (s["start"], -(s["end"] - s["start"])))
        deduped = []
        for span in spans:
            if any(span["start"] < k["end"] and k["start"] < span["end"] for k in deduped):
                continue
            deduped.append(span)
        for span in deduped:
            verdict = classify_span(span, sentence, evidence_text, seen_limitations)
            issues.append({
                "paragraph": unit["paragraph"],
                "sentence": unit["sentence"],
                "sentence_start": unit["start"],
                "sentence_end": unit["end"],
                "span_start": unit["start"] + span["start"],
                "span_end": unit["start"] + span["end"],
                "span": span["text"],
                "category": span["category"],
                "rule_id": span.get("rule_id", span["category"]),
                "sentence_text": sentence,
                **verdict,
            })
        if has_any(LIMITATION_CUES, sentence) and len(content_tokens(sentence)) >= 3:
            seen_limitations.append(content_tokens(sentence))
    for i, issue in enumerate(issues, 1):
        issue["issue_id"] = f"L{i:04d}"
        issue["locator"] = f"P{issue['paragraph']:02d}§{issue['sentence']:02d}"
    return issues


def has_named_future_gap(sentence: str, span: dict) -> bool:
    """Require a research object/action beyond the generic future-work frame."""
    remainder = (sentence[:span.get("start", 0)] + " " +
                 sentence[span.get("end", 0):])
    remainder = re.sub(r"^[\s,，;；:：.。·-]+|[\s,，;；:：.。·-]+$", "", remainder)
    if not remainder:
        return False
    if core.is_cjk(remainder):
        return len(re.findall(r"[\u4e00-\u9fff]", remainder)) >= 2
    return len(content_tokens(remainder)) >= 1


def classify_span(span: dict, sentence: str, evidence_text: str,
                  seen_limitations: list[set[str]]) -> dict:
    category = span["category"]
    match = evidence_match(sentence, evidence_text)
    limitation_sentence = has_any(LIMITATION_CUES, sentence)
    unverified = has_any(UNVERIFIED_CUES, sentence)
    future = has_any(FUTURE_CUES, sentence)
    specific_scope = bool(re.search(
        r"\b(?:under|only if|only when|in (?:this|the) (?:setting|population|cohort|sample)|"
        r"for (?:samples|patients|adults)|tested conditions)\b|在.*条件下|仅当|适用于",
        sentence, re.IGNORECASE))
    tokens = content_tokens(sentence)
    repeated = any(len(tokens & prior) >= max(3, int(0.6 * len(tokens))) for prior in seen_limitations)

    if category == "empty_framing":
        return _verdict("redundant", "empty framing adds no proposition", "", "low")
    if category == "repeated_limitation":
        return _verdict("redundant", "same limitation already stated earlier", "", "low")
    if category == "double_hedge":
        return _verdict("redundant", "two modals on one claim; one suffices", collapse_hedge(span["text"]), "low")
    if category == "resource_disclaimer":
        if match["supported"] and limitation_sentence:
            return _verdict("necessary", "reported resource constraint is part of the study boundary",
                            span["text"], "low", match)
        return _verdict("redundant", "generic disclaimer unrelated to a reported constraint", "", "medium",
                        match)
    if category == "opinion_hedge":
        return _verdict("redundant", "opinion frame adds no evidence to the proposition", "", "medium")
    if category == "vague_qualifier":
        if specific_scope:
            return _verdict("necessary", "qualifier is tied to a specific scope condition", span["text"], "low")
        return _verdict("redundant", "vague qualifier without a measurable referent", "", "medium")
    if category in ("unsourced_alternative", "generic_caution"):
        if match["supported"] and (limitation_sentence or match["score"] >= 0.30):
            return _verdict("necessary", "matches a limitation recorded in the materials", span["text"], "low",
                            match)
        return _verdict("redundant", "alternative explanation is not recorded in the materials", "", "medium",
                        match)
    if category == "generic_future_work":
        if match["supported"] and future and has_named_future_gap(sentence, span):
            return _verdict("necessary", "named future research gap is recorded in the materials", span["text"], "low", match)
        return _verdict("redundant", "generic future-work boilerplate without a specified gap", "", "medium",
                        match)
    if category == "overgeneralized":
        return _verdict("overgeneralized", "universal claim followed by a denial", "the tested", "medium",
                        match)
    if category == "unsourced_alternative_zh":
        if match["supported"]:
            return _verdict("necessary", "matches a recorded limitation", span["text"], "low", match)
        return _verdict("redundant", "alternative explanation is not recorded", "", "medium", match)
    if unverified:
        return _verdict("unverified", "materials mark this as unverified; do not state it as a defect",
                        "", "high", match)
    if limitation_sentence and match["supported"]:
        return _verdict("necessary", "design limitation or negative result supported by the materials",
                        span["text"], "low", match)
    if repeated:
        return _verdict("redundant", "same limitation already stated earlier", "", "medium", match)
    if limitation_sentence:
        return _verdict("needs_review", "limitation is plausible but not matched to a material", span["text"],
                        "high", match)
    return _verdict("needs_review", "defensive span without a clear evidence match", span["text"], "high", match)


def _verdict(kind: str, reason: str, replacement: str, risk: str,
             match: dict | None = None) -> dict:
    return {
        "kind": kind,
        "reason": reason,
        "replacement": replacement,
        "risk": risk,
        "evidence": match or {"score": 0.0, "supported": False, "shared": []},
    }


def collapse_hedge(text: str) -> str:
    out = re.sub(r"\b(may|might|could)\s+(?:potentially|possibly|conceivably)\b",
                 r"\1", text, flags=re.IGNORECASE)
    out = re.sub(r"\b(?:potentially|possibly)\s+(may|might|could)\b",
                 r"\1", out, flags=re.IGNORECASE)
    out = re.sub(r"\bit\s+is\s+possible\s+that\s+([^.]{3,120}?)\s+(may|might|could)\b",
                 r"\1 \2", out, flags=re.IGNORECASE)
    for pair in ("或许可能", "可能或许", "也许可能", "可能也许", "似乎可能"):
        out = out.replace(pair, "可能")
    return out


def _counter_missing(before: list[str], after: list[str]) -> Counter:
    """Return the multiset of tokens that an edit would lose."""
    return Counter(before) - Counter(after)


def _preserves_research_tokens(before: str, after: str) -> bool:
    return not (_counter_missing(core.extract_numbers(before), core.extract_numbers(after))
                or _counter_missing(core.extract_citations(before), core.extract_citations(after)))


def _needs_preservation_review(issue: dict) -> None:
    issue["kind"] = "needs_review"
    issue["risk"] = "high"
    issue["replacement"] = issue.get("span", "")
    issue["reason"] = ("automatic cleanup would remove a number or citation; "
                       "the source sentence is preserved for author review")


def _tidy_after_edit(text: str) -> str:
    out = re.sub(r"\s{2,}", " ", text)
    out = re.sub(r"\s+([,.;:!?，。；：！？])", r"\1", out)
    out = re.sub(r"\(\s*\)", "", out)
    # Remove only connectives made dangling by an actual pre-entry edit.
    out = re.sub(r"\s*,?\s*\b(?:although|though|whereas|while|but|because|and|or)\b\s*(?=[.!?。！？]|$)",
                 "", out, flags=re.IGNORECASE)
    out = re.sub(r"^[\s,，;；:：]+", "", out.strip())
    out = re.sub(r"^(?:that|which|although|though|whereas|while|but|because|and|or)\s+",
                 "", out, flags=re.IGNORECASE)
    out = re.sub(r"[,，;；:：](?=\s*[.!?。！？])", "", out)
    return out.strip()


def _substantive(text: str) -> bool:
    if core.is_cjk(text):
        return len(re.findall(r"[\u4e00-\u9fff]", text)) >= 2
    return len(content_tokens(text)) >= 2


def apply_issues(paragraph_text: str, issues: list[dict]) -> str:
    """Apply safe pre-entry edits transactionally, from right to left.

    A numeric result or citation is never sacrificed to remove a caveat.  If an
    edit would lose one, that issue is changed to ``needs_review`` and the exact
    source wording remains visible instead of silently deleting evidence.
    """
    edits = []
    for issue in issues:
        if issue["kind"] not in ("redundant", "overgeneralized"):
            continue
        if issue["span_start"] < 0 or issue["span_end"] > len(paragraph_text):
            continue
        replacement = issue.get("replacement", "")
        category = issue["category"]
        sentence_start = issue["sentence_start"]
        prefix = paragraph_text[sentence_start:issue["span_start"]].strip()
        whole_sentence = issue["sentence_text"].strip() == issue["span"]
        # A sentence-initial unsupported alternative or research plea has no
        # independent main clause to retain.  Remove the whole candidate before
        # entry rather than leaving "to test ..." or "at 10 mg/L" fragments.
        if category in ("unsourced_alternative", "generic_caution",
                        "generic_future_work") and not prefix:
            whole_sentence = True
        if category in ("unsourced_alternative", "generic_caution",
                        "generic_future_work", "repeated_limitation") and whole_sentence:
            edits.append((sentence_start, issue["sentence_end"], "", issue))
        else:
            edits.append((issue["span_start"], issue["span_end"], replacement, issue))
    out = paragraph_text
    for start, end, repl, issue in sorted(edits, key=lambda x: x[0], reverse=True):
        candidate = _tidy_after_edit(out[:start] + repl + out[end:])
        if not _preserves_research_tokens(out, candidate):
            _needs_preservation_review(issue)
            continue
        out = candidate
    out = _tidy_after_edit(out)
    if out and out[0].islower():
        out = out[0].upper() + out[1:]
    # A caveat removed from its sentence often leaves a dangling fragment.
    if out and not _substantive(out):
        out = ""
    if re.match(r"^(?:Overall|In summary|In conclusion)[, ]+(?:the )?(?:results|findings|data)"
                r"(?: are)?[.]?$", out, re.IGNORECASE):
        out = ""
    if re.match(r"^(?:to|of|in|for|with|at|and|but|that|which|while|because)\b", out, re.IGNORECASE) \
            and len(content_tokens(out)) < 4:
        out = ""
    if not _preserves_research_tokens(paragraph_text, out):
        for issue in issues:
            if issue["kind"] in ("redundant", "overgeneralized"):
                _needs_preservation_review(issue)
        return paragraph_text
    return out


def apply_issues_to_paragraph(paragraph: str, issues: list[dict]) -> str:
    """Apply edits sentence by sentence so a removed caveat cannot leave a
    dangling fragment glued to the next sentence."""
    out_sentences = []
    for idx, (start, end, sentence) in enumerate(core.split_sentences(paragraph), 1):
        local = []
        for issue in issues:
            if issue.get("sentence") != idx:
                continue
            copy = dict(issue)
            copy["span_start"] = issue["span_start"] - start
            copy["span_end"] = issue["span_end"] - start
            copy["sentence_start"] = 0
            copy["sentence_end"] = len(sentence)
            local.append(copy)
        cleaned = apply_issues(sentence, local)
        if cleaned:
            out_sentences.append(cleaned)
    return " ".join(out_sentences).strip()


DRAFTING_CHECKLIST = [
    {"id": "D1", "item": "Every finding sentence has a material id and locator."},
    {"id": "D2", "item": "Every limitation is recorded in the materials; no invented defect."},
    {"id": "D3", "item": "Unverified outline questions are not written as study defects."},
    {"id": "D4", "item": "No empty framing ('it is important to note') or double hedge."},
    {"id": "D5", "item": "No generic 'further research is needed' without a named gap."},
    {"id": "D6", "item": "Negative results and design boundaries are stated, not softened."},
    {"id": "D7", "item": "Numbers, units and sample sizes are copied verbatim."},
    {"id": "D8", "item": "The draft stays within the requested section and word range."},
]
