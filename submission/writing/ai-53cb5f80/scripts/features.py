#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic detector for AI-ish academic prose features.

The taxonomy is deliberately narrow and inspectable.  Every detection is a
character span with a type, subtype, paragraph/sentence locator and severity.
It is a *candidate*, not a verdict: packages 3 and 4 decide separately whether
to rewrite or to preserve the span.

Types
  formulaic_transition  sentence-initial connectors, including empty framing
  inflated_claim        evaluative importance / novelty language
  empty_triad           three coordinated abstract nouns with no measurable item
  not_x_but_y           rhetorical negation contrast
  generic_summary       content-free summary or significance statement
  excessive_hedging     stacked hedges in one sentence
  em_dash_overuse       two or more em dashes in one paragraph
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import core


@dataclass
class Rule:
    type: str
    subtype: str
    pattern: str
    severity: str = "medium"
    flags: int = re.IGNORECASE
    note: str = ""


TRANSITIONS = [
    ("moreover", r"Moreover\s*,", "medium"),
    ("furthermore", r"Furthermore\s*,", "medium"),
    ("additionally", r"Additionally\s*,", "medium"),
    ("in_addition", r"In\s+addition\s*,", "medium"),
    ("also", r"Also\s*,", "low"),
    ("besides", r"Besides\s*,", "medium"),
    ("notably", r"Notably\s*,", "medium"),
    ("importantly", r"Importantly\s*,", "medium"),
    ("crucially", r"Crucially\s*,", "high"),
    ("specifically", r"Specifically\s*,", "low"),
    ("in_particular", r"In\s+particular\s*,", "low"),
    ("similarly", r"Similarly\s*,", "low"),
    ("likewise", r"Likewise\s*,", "low"),
    ("consequently", r"Consequently\s*,", "low"),
    ("therefore", r"Therefore\s*,", "low"),
    ("thus", r"Thus\s*,", "low"),
    ("hence", r"Hence\s*,", "low"),
    ("overall", r"Overall\s*,", "high"),
    ("in_summary", r"In\s+summary\s*,", "high"),
    ("in_conclusion", r"In\s+conclusion\s*,", "high"),
    ("taken_together", r"Taken\s+together\s*,", "medium"),
    ("however", r"However\s*,", "low"),
    ("nevertheless", r"Nevertheless\s*,", "low"),
    ("in_recent_years", r"In\s+recent\s+years\s*,", "high"),
    ("with_development", r"With\s+the\s+(?:rapid\s+)?(?:development|growth|advance)\s+of\s+[^,]{2,60},", "high"),
]

EMPTY_FRAMING = [
    (r"It\s+is\s+(?:important|worth|necessary)\s+to\s+(?:note|mention|emphasize|highlight)\s+that\s*", "it_is_important"),
    (r"It\s+should\s+be\s+(?:noted|emphasized|mentioned)\s+that\s*", "it_should_be_noted"),
    (r"Needless\s+to\s+say\s*,?\s*", "needless_to_say"),
    (r"(?:值得|需要|应当|必须)(?:指出|注意|强调)(?:的是)?[，,]\s*", "zh_framing"),
    (r"众所周知[，,]\s*", "zh_framing"),
]

INFLATED = [
    (r"plays?\s+(?:a|an)\s+(?:crucial|pivotal|vital|key|critical|important)\s+role\s+in", "role_in", "contributes to", "medium"),
    (r"plays?\s+(?:a|an)\s+(?:crucial|pivotal|vital|key|critical|important)\s+role\s+for", "role_for", "contributes to", "medium"),
    (r"(?:sheds?|casts?)\s+(?:new\s+)?light\s+on", "shed_light", "clarifies", "medium"),
    (r"(?:paves?|paved)\s+the\s+way\s+for", "pave_way", "enables", "high"),
    (r"opens?\s+(?:new\s+)?(?:avenues?|possibilities|directions)", "open_avenues", "offers a direction for", "high"),
    (r"holds?\s+(?:great\s+)?promise\s+for", "hold_promise", "may be useful for", "high"),
    (r"(?:provides?|offers?)\s+valuable\s+insights?\s+(?:into|for)", "valuable_insights", "shows", "medium"),
    (r"(?:underscores?|highlights?)\s+the\s+(?:importance|potential|need)\s+of", "underscore", "supports", "medium"),
    (r"has\s+the\s+potential\s+to\s+revolutioni[sz]e", "revolutionize", "may change", "high"),
    (r"\b(?:unprecedented|revolutionary|groundbreaking|paradigm[- ]shifting)\b", "unprecedented", "", "high"),
    (r"\b(?:remarkably|strikingly|notably)\s+(?:high|low|strong|large|effective)\b", "remarkably", "", "medium"),
    (r"\b(?:robustly|clearly|convincingly|definitively)\s+(?:demonstrates?|shows?|proves?|establishes?)\b", "robustly", "", "medium"),
    (r"\b(?:significantly|substantially)\s+(?:advances?|improves?|enhances?)\b", "significantly", "", "medium"),
    (r"(?:起到|发挥)(?:了)?(?:至关|重要|关键|核心)(?:的)?作用", "zh_role", "有助于", "medium"),
    (r"(?:具有|有着)(?:重要|深远|重大)(?:的)?(?:理论|现实|指导|实践)意义", "zh_significance", "", "high"),
    (r"(?:提供|开辟)(?:了)?(?:新的)?(?:思路|方向|途径|视角)", "zh_new_direction", "提示", "medium"),
    (r"(?:奠定)(?:了)?(?:坚实|重要)(?:的)?基础", "zh_foundation", "为……提供依据", "high"),
    (r"(?:注入)(?:了)?(?:新的)?(?:活力|动力)", "zh_vitality", "", "high"),
    (r"(?:前所|史无前例|革命性|颠覆性)", "zh_unprecedented", "", "high"),
]

GENERIC_SUMMARY = [
    (r"^(?:In\s+summary|In\s+conclusion|Overall|Taken\s+together|Collectively|To\s+sum\s+up|All\s+in\s+all)\s*,\s*", "en_summary"),
    (r"^(?:综上所述|总而言之|总的来说|总之)\s*[，,]\s*", "zh_summary"),
    (r"\bthis\s+(?:study|paper|work)\s+(?:provides?|offers?|contributes?|advances?)\s+(?:a\s+)?(?:valuable\s+)?(?:insights?|understanding|framework|perspective|reference)", "significance_statement_en"),
    (r"(?:本研究|本文|该研究)(?:为|对)[^。]{0,40}(?:提供|奠定|贡献)", "significance_statement_zh"),
]

NOT_X_BUT_Y = [
    (r"\bnot\s+(?:only\s+)?([^,.;:]{1,70}?)\s+but\s+(?:also\s+)?([^,.;:]{1,70})", "en_not_only"),
    (r"\bnot\s+([^,.;:]{1,55}?)\s*,\s*but\s+([^,.;:]{1,55})", "en_not_but"),
    (r"\brather\s+than\s+([^,.;:]{1,55}?)\s*,\s*([^,.;:]{1,70})", "en_rather_than"),
    (r"不是([^，。；]{1,40})[，,]\s*而是([^，。；]{1,50})", "zh_not_but"),
    (r"并非([^，。；]{1,40})[，,]\s*而是([^，。；]{1,50})", "zh_not_but"),
]

HEDGES = [
    r"\bmay\b", r"\bmight\b", r"\bcould\b", r"\bpossibly\b", r"\bpotentially\b",
    r"\bpresumably\b", r"\barguably\b", r"\bseemingly\b", r"\bapparently\b",
    r"\blikely\b", r"\bunlikely\b", r"\bperhaps\b", r"\bsomewhat\b",
    r"\bto\s+some\s+extent\b", r"\bit\s+is\s+possible\b", r"\bit\s+seems\b",
    r"\bwe\s+believe\b", r"\bin\s+our\s+view\b",
    r"可能", r"或许", r"也许", r"似乎", r"大概", r"在一定程度上", r"相对来说",
]
HEDGE_RE = re.compile("|".join("(?:%s)" % h for h in HEDGES), re.IGNORECASE)

ABSTRACT_NOUNS = {
    "efficiency", "accuracy", "robustness", "scalability", "interpretability",
    "reliability", "flexibility", "transparency", "fairness", "sustainability",
    "novelty", "significance", "importance", "effectiveness", "applicability",
    "generalizability", "reproducibility", "sensitivity", "stability",
    "performance", "quality", "validity", "utility", "versatility",
    "效率", "准确", "准确性", "鲁棒", "鲁棒性", "可扩展", "可解释", "可靠", "可靠性",
    "灵活", "灵活性", "透明", "公平", "可持续", "新颖", "重要性", "有效性", "适用",
    "泛化", "稳定", "稳定性", "性能", "质量",
}

TRIAD_EN = re.compile(
    r"\b([A-Za-z][A-Za-z\-]{2,}),\s+([A-Za-z][A-Za-z\-]{2,}),\s+and\s+([A-Za-z][A-Za-z\-]{2,})\b",
    re.IGNORECASE,
)
TRIAD_ZH = re.compile(r"([\u4e00-\u9fff]{2,6})、([\u4e00-\u9fff]{2,6})和([\u4e00-\u9fff]{2,6})")


def _rules() -> list[Rule]:
    rules = []
    for subtype, pattern, severity in TRANSITIONS:
        rules.append(Rule("formulaic_transition", subtype, pattern, severity,
                          flags=re.IGNORECASE, note="sentence-initial connector"))
    for pattern, subtype in EMPTY_FRAMING:
        rules.append(Rule("formulaic_transition", subtype, pattern, "high",
                          flags=re.IGNORECASE, note="empty framing"))
    for pattern, subtype, replacement, severity in INFLATED:
        rules.append(Rule("inflated_claim", subtype, pattern, severity,
                          flags=re.IGNORECASE, note=f"neutral: {replacement}" if replacement else "evaluative intensifier"))
    for pattern, subtype in GENERIC_SUMMARY:
        rules.append(Rule("generic_summary", subtype, pattern, "high",
                          flags=re.IGNORECASE, note="content-free summary"))
    for pattern, subtype in NOT_X_BUT_Y:
        rules.append(Rule("not_x_but_y", subtype, pattern, "low",
                          flags=re.IGNORECASE, note="rhetorical negation contrast"))
    return rules


RULES = _rules()


def _severity_rank(sev: str) -> int:
    return {"low": 1, "medium": 2, "high": 3}.get(sev, 2)


def _overlaps(a: dict, b: dict) -> bool:
    return a["paragraph_id"] == b["paragraph_id"] and a["start"] < b["end"] and b["start"] < a["end"]


def detect_in_paragraph(para: core.Paragraph) -> list[dict]:
    text = para.text or ""
    if para.style == "heading" or len(text.strip()) < 3:
        return []
    sentences = core.split_sentences(text)
    found: list[dict] = []
    for sent_no, (sent_start, sent_end, sent_text) in enumerate(sentences, 1):
        sentence_id = f"{para.pid}S{sent_no:02d}"
        for rule in RULES:
            for m in re.finditer(rule.pattern, sent_text, rule.flags):
                # transitions/framing only count at the beginning of a sentence
                if rule.type == "formulaic_transition" and m.start() > 2:
                    continue
                found.append({
                    "type": rule.type,
                    "subtype": rule.subtype,
                    "paragraph_id": para.pid,
                    "sentence_id": sentence_id,
                    "sentence_index": sent_no,
                    "sentence_start": sent_start,
                    "sentence_text": sent_text,
                    "start": sent_start + m.start(),
                    "end": sent_start + m.end(),
                    "quote": text[sent_start + m.start():sent_start + m.end()],
                    "severity": rule.severity,
                    "detector_note": rule.note,
                })
        # triads need the abstractness test
        for m in TRIAD_EN.finditer(sent_text):
            items = [m.group(1), m.group(2), m.group(3)]
            if sum(1 for i in items if _is_abstract(i)) >= 2:
                found.append(_span(para, sent_no, sent_start, sent_text, m, "empty_triad",
                                   "abstract_triad_en", "medium",
                                   "three coordinated abstractions; no measured quantity"))
        for m in TRIAD_ZH.finditer(sent_text):
            items = [m.group(1), m.group(2), m.group(3)]
            if sum(1 for i in items if _is_abstract(i)) >= 2:
                found.append(_span(para, sent_no, sent_start, sent_text, m, "empty_triad",
                                   "abstract_triad_zh", "medium",
                                   "three coordinated abstractions; no measured quantity"))
        # stacked hedges: one span for an adjacent double hedge, otherwise
        # individual hedges that are separated by content
        double = list(re.finditer(
            r"\b(?:may|might|could)\s+(?:potentially|possibly|conceivably)\b|"
            r"(?:potentially|possibly)\s+(?:may|might|could)\b|"
            r"\bit\s+is\s+possible\s+that\b", sent_text, re.IGNORECASE))
        hedges = list(HEDGE_RE.finditer(sent_text))
        if double:
            for m in double:
                found.append(_span(para, sent_no, sent_start, sent_text, m,
                                   "excessive_hedging", "double_hedge", "medium",
                                   "stacked modal hedges in one phrase"))
        elif len(hedges) >= 3:
            for m in hedges:
                found.append(_span(para, sent_no, sent_start, sent_text, m,
                                   "excessive_hedging", "hedge_stack", "medium",
                                   f"{len(hedges)} separated hedges in one sentence"))
    # paragraph-level em dash overuse
    dashes = list(re.finditer(r"—|——", text))
    if len(dashes) >= 2:
        for m in dashes:
            sent_no, sent_start, sent_text = _sentence_at(text, m.start())
            found.append(_span(para, sent_no, sent_start, sent_text, m, "em_dash_overuse",
                               "multiple_em_dashes", "medium",
                               f"{len(dashes)} em dashes in one paragraph"))
    # de-duplicate overlapping spans.  Specific phrase-level findings win over
    # a broad generic-summary span, and both win over a bare connector.
    priority = {"inflated_claim": 6, "not_x_but_y": 6, "empty_triad": 6,
                "excessive_hedging": 5, "em_dash_overuse": 4,
                "formulaic_transition": 3, "generic_summary": 2}
    found.sort(key=lambda f: (-priority.get(f["type"], 1), f["start"],
                              -len(f["quote"]), f["type"]))
    deduped: list[dict] = []
    for item in found:
        if any(_overlaps(item, kept) for kept in deduped):
            continue
        deduped.append(item)
    deduped.sort(key=lambda f: (f["start"], f["type"]))
    return deduped


def _span(para, sent_no, sent_start, sent_text, match, ftype, subtype, severity, note):
    return {
        "type": ftype, "subtype": subtype, "paragraph_id": para.pid,
        "sentence_id": f"{para.pid}S{sent_no:02d}", "sentence_index": sent_no,
        "sentence_start": sent_start, "sentence_text": sent_text,
        "start": sent_start + match.start(), "end": sent_start + match.end(),
        "quote": sent_text[match.start():match.end()],
        "severity": severity, "detector_note": note,
    }


def _sentence_at(text: str, offset: int) -> tuple[int, int, str]:
    for i, (start, end, seg) in enumerate(core.split_sentences(text), 1):
        if start <= offset <= end:
            return i, start, seg
    return 1, 0, text


def _is_abstract(word: str) -> bool:
    low = word.lower().strip()
    if low in ABSTRACT_NOUNS:
        return True
    if low.endswith(("ity", "ness", "ability", "ibility", "ence", "ance", "iveness")):
        return True
    if word in ABSTRACT_NOUNS:
        return True
    return False


def detect(paragraphs: list[core.Paragraph]) -> list[dict]:
    feats: list[dict] = []
    for para in paragraphs:
        feats.extend(detect_in_paragraph(para))
    feats.sort(key=lambda f: (f["paragraph_id"], f["start"], f["type"]))
    for i, feat in enumerate(feats, 1):
        feat["feature_id"] = f"F{i:04d}"
    return feats


# ---------------------------------------------------------------------------
# context and rewriting helpers (used by package 3 and 4)
# ---------------------------------------------------------------------------

CONTEXT_PATTERNS = {
    "definition": [r"\bis\s+defined\s+as\b", r"\brefers?\s+to\b", r"\bwe\s+define\b",
                   r"\bterm(?:ed)?\b", r"定义", r"指的是"],
    "method_order": [r"\b(?:first|second|third|then|next|afterwards?|finally)\b",
                     r"^\s*\d+[.)]\s", r"首先", r"其次", r"然后", r"最后"],
    "condition_scope": [r"\bunder\s+(?:the\s+)?(?:condition|tested|these|controlled)\b",
                        r"\bonly\s+(?:if|when)\b", r"\bwhen\b", r"\bfor\s+(?:samples|patients|adults)\b",
                        r"\bin\s+(?:this|the)\s+(?:setting|population|cohort)\b",
                        r"在.*条件下", r"仅当", r"适用于"],
    "evidence_limitation": [r"\blimitation\b", r"\blimited\b", r"\bcannot\b", r"\bdid\s+not\b",
                            r"\bsmall\s+sample\b", r"\bsingle\b", r"局限", r"不足", r"无法", r"未能"],
    "conclusion_boundary": [r"\bthese\s+results\b", r"\bunder\s+the\s+tested\s+conditions\b",
                            r"\bwe\s+do\s+not\s+claim\b", r"\bin\s+this\s+study\b",
                            r"在本研究", r"在.*范围内"],
    "numeric_qualification": [r"\d", r"p\s*[<=>]", r"\bCI\b", r"%"],
    "quoted_text": [r'["“][^"”]{3,}["”]', r"\bquote\b", r"原文"],
}


def context_functions(text: str) -> list[str]:
    text = text or ""
    hits = []
    for name, patterns in CONTEXT_PATTERNS.items():
        if any(re.search(p, text, re.IGNORECASE) for p in patterns):
            hits.append(name)
    return hits


def hedge_tokens(text: str) -> list[str]:
    return [m.group(0) for m in HEDGE_RE.finditer(text or "")]
