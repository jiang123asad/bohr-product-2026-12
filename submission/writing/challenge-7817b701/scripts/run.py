#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Route scientific-writing requests across task switches and execute within bounds.

The engine decides *whether* each deliverable in a turn triggers defensive-language
editing, *what* source object and version it binds to, and *where* the exact
authorized scope ends. Legal/medical safety disclaimers, reviewer/coauthor
verbatim quotes, faithful translations, concept explanations, and judge-only
requests are routed away from cleanup with explicit boundary codes.

Supports multi-attachment turns (separating manuscript sources from companion
``evidence.json``, ``requests.json``, and ``coauthor-note.txt`` files), full
evidence-grounded defensive classification, exact sentence/paragraph/section/Pxx
scoping with byte-for-byte preservation of out-of-scope prose, ``/app/work/briefing.md``
generation, and guarded ``--enrich`` agent deliverables.

Outputs: ``routing.json``, ``decisions.csv``, ``decisions.md``, ``actions.json``,
``actions.md`` and ``result.json``.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402
import defensive  # noqa: E402

CHALLENGE_ID = "challenge-7817b701"

TRIGGER_CUES = [
    r"\b(?:remove|clean|tighten|trim|cut|reduce|strip|edit|revise|rewrite|polish)\b[^.]{0,80}"
    r"\b(?:defensive|hedg\w*|caveat\w*|disclaimer\w*|qualifier\w*|overly cautious|tentative|"
    r"limitation\w*|uncertaint\w*|retreat\w*)\b",
    r"\b(?:defensive|hedg\w*|caveat\w*|retreat\w*)\b[^.]{0,80}\b(?:remove|clean|tighten|trim|cut|reduce)\b",
    r"(?:删除|清理|去掉|减少|精简|修改|润色|改写)[^。]{0,45}(?:防御性|冗余|过度谨慎|含糊|限定|免责|局限|退让|设防)",
    r"(?:防御性|过度谨慎|冗余限定|无据退让|多余退让|多余设防)[^。]{0,45}(?:删除|清理|去掉|减少|精简|修改|改写)",
]
EDIT_VERB_CUES = [
    r"\b(?:remove|clean|tighten|trim|cut|reduce|strip|edit|revise|rewrite|polish)\b",
    r"(?:删除|清理|去掉|减少|精简|修改|润色|只改|改写)",
]
DEFENSIVE_OBJECT_CUES = [
    r"\b(?:defensive|hedg\w*|caveat\w*|disclaimer\w*|qualifier\w*|overly cautious|tentative|"
    r"limitation\w*|uncertaint\w*|retreat\w*)\b",
    r"(?:防御性|冗余|过度谨慎|含糊|限定|免责|局限|不确定性|退让|设防)",
]
DRAFT_CUES = [
    r"\b(?:draft|write|compose)\b[^.]{0,80}\b(?:discussion|limitations?)\b[^.]{0,80}"
    r"\b(?:without|avoid|no)\b[^.]{0,40}\b(?:defensive|hedg\w*|caveat\w*)",
    r"(?:起草|撰写|写)[^。]{0,40}(?:讨论|局限)[^。]{0,40}(?:不要|避免|别)[^。]{0,30}(?:防御性|过度谨慎|冗余|退让)",
]
JUDGE_CUES = [
    r"\b(?:just|only)\s+(?:tell|judge|assess|evaluate|check)\b",
    r"\b(?:is|are|does|do|whether)\b[^.?]{0,100}\b(?:too defensive|excessive hedging|need(?:s)? editing)\b",
    r"\bdo not edit\b|\bdon't edit\b|\bwithout editing\b|\bjudgment only\b|\bjudge only\b",
    r"(?:仅判断|只判断|只作判断|仅作判断|只做判断|只评估|仅评估)",
    r"(?:判断|评估|看看|分析|核查|是否)[^。]{0,50}(?:是否|需要|过度|冗余|无据|构成)[^。]{0,30}(?:修改|编辑|防御性|谨慎|退让|设防)",
    r"(?:不要|别|无需|不用)(?:改|编辑|修改|重写|改写)",
]
TRANSLATE_CUES = [
    r"\btranslat(?:e|ion)\b|\binto (?:Chinese|English)\b",
    r"(?:翻译|译成|译为|中译英|英译中)",
    r"(?:做成|提供|给出|生成)[^。；\n]{0,30}(?:英文|中文)(?:材料|文本|译文|稿件)",
]
QUOTE_CUES = [
    r"\bquote\b|\bquotation\b|\bverbatim\b|\bexact(?:ly)?\s+(?:as|quote|excerpt)\b|"
    r"\bpreserve\b[^.]{0,40}\bwording\b",
    r"(?:引用|原文|逐字|原样|照抄|照录|摘录)",
]
STRICT_QUOTE_CUES = [
    r"\bquote\b|\bquotation\b|\bverbatim\b|\bexact(?:ly)?\s+(?:as|quote|excerpt)\b|"
    r"\bpreserve\b[^.]{0,40}\bwording\b",
    r"(?:引用|逐字|原样|照抄|照录|摘录)",
]
REVIEWER_CUES = [
    r"\breviewer(?:'s)?\b|\breviewer comment\b|\bresponse (?:to|letter)\b|\brebuttal\b",
    r"(?:审稿人|审稿意见|回复信|答复信|修稿答复)",
]
COAUTHOR_QUOTE_CUES = [
    r"\bco-?author(?:'s)?\s+(?:note|comment|opinion|remark)\b",
    r"(?:共同作者意见|合作者意见|对方意见)",
]
EXPLAIN_CUES = [
    r"\b(?:explain|clarify\s+the\s+(?:concept|meaning|distinction|difference)|what\s+(?:does|is)\s+meant\s+by)\b",
    r"(?:解释|阐述|辨析)[^。]{0,30}(?:概念|含义|区别|意思|机制|原理|术语)",
]
LEGAL_CUES = [
    r"\b(?:legal|medical|safety|regulatory|ethical)\b[^.]{0,40}"
    r"\b(?:disclaimer|warning|notice|statement)\b",
    r"\b(?:disclaimer|warning)\b[^.]{0,40}\b(?:legal|medical|safety|regulatory)\b",
    r"(?:法律|医疗|用药|安全|监管|伦理)[^。]{0,30}(?:免责|声明|警告|提示)",
]
METHODS_CUES = [
    r"\b(?:methods?|materials and methods|results?|data|tables?|figures?)\b",
    r"(?:方法|结果|数据|表格|图)",
]
ALL_LIMIT_CUES = [
    r"\b(?:remove|delete|drop|eliminate|cut)\b[^.]{0,40}\b(?:all|every|any)\b[^.]{0,30}"
    r"\b(?:limitation|caveat|hedg\w*|uncertaint\w*)\b",
    r"(?:删除|去掉|消除)[^。]{0,30}(?:所有|全部|一切)[^。]{0,20}(?:局限|谨慎|限定|不确定性)",
]
SCOPE_SENTENCE = [
    r"\b(?:first|second|third|fourth|fifth|last|this|that)\s+sentence\b",
    r"\bsentence\s+\d+\b",
    r"(?:第[一二三四五六七八九十\d]+句|这句话|该句|首句|最后一句|末句)",
]
SCOPE_PARAGRAPH = [
    r"\b(?:first|second|third|fourth|fifth|last|this|that)\s+paragraph\b",
    r"\bparagraph\s+\d+\b",
    r"(?<![A-Za-z0-9])P\d+\b",
    r"(?:第[一二三四五六七八九十\d]+段|这段|该段|最后一段|末段|原稿P\d+|附件中的P\d+)",
]
SCOPE_SECTION = [
    r"\b(?:abstract|introduction|related work|methods?|results?|discussion|conclusion|limitations?)\b",
    r"(?:摘要|引言|方法|结果|讨论|结论|局限)",
]
SCOPE_FULL = [
    r"\b(?:whole|entire|full)\s+(?:manuscript|draft|paper|text)\b",
    r"\b(?:whole|entire)\s+(?:thing|document)\b",
    r"(?:全文|整篇|整份|通篇|整个稿件)",
]
EXCLUDE_CUES = [
    r"\b(?:do not|don't|without|except|excluding|leave)\b[^.]{0,40}"
    r"\b(?:methods?|results?|data|tables?|figures?)\b",
    r"(?:不要|别|除了|不包括|保留)[^。]{0,30}(?:方法|结果|数据|表格|图)",
]
VERSION_ORIGINAL = [r"\boriginal\b", r"\binitial\b", r"\bfirst draft\b", r"(?:原稿|初稿|原始版本|最初)"]
VERSION_REVISED = [r"\brevised\b", r"\brevision\b", r"\bsecond draft\b", r"(?:修改稿|修订稿|改稿|第二稿)"]
OBJECT_CUES = [
    r"\b(?:manuscript|draft|paper|discussion|abstract|introduction|methods?|results?|"
    r"conclusion|limitations?|response letter|rebuttal|paragraph|sentence|excerpt)\b",
    r"(?:稿件|原稿|草稿|投稿正文|拟入稿正文|正文|论文|讨论|摘要|引言|方法|结果|结论|局限|回复信|答复信|修稿答复|附件)",
]
AMBIGUOUS_CUES = [
    r"\b(?:process|handle|fix|improve|make .* better|do the same|same as before|"
    r"clean up|polish|revise|edit)\b",
    r"(?:处理一下|改一下|优化一下|润色一下|按之前|同样处理|看着改|(?:继续|再|接着)处理)",
]

SUPPORT_FILE_RE = re.compile(
    r"(?:^|[\\/._-])(?:evidence|requests?|turns?|messages?|conversation|input|case|manifest|schema|rubric|contract)(?:[._-]|$)",
    re.IGNORECASE,
)
QUOTE_ONLY_FILE_RE = re.compile(
    r"(?:^|[\\/._-])(?:coauthor|co-author|reviewer|comment|note|quote)(?:[._-]|$)",
    re.IGNORECASE,
)


def is_support_file(name: str) -> bool:
    base = re.split(r"[\\/]", str(name or ""))[-1]
    return bool(SUPPORT_FILE_RE.search(base))


def is_quote_only_file(name: str) -> bool:
    base = re.split(r"[\\/]", str(name or ""))[-1]
    return bool(QUOTE_ONLY_FILE_RE.search(base))


def filter_manuscript_attachments(attachments: list[str], action: str = "") -> list[str]:
    """Exclude companion evidence/request files (and quote notes for non-quote actions)."""
    non_support = [a for a in attachments if not is_support_file(a)]
    if action in ("quote", "reviewer_response"):
        quotes = [a for a in non_support if is_quote_only_file(a)]
        return quotes or non_support
    manuscripts = [a for a in non_support if not is_quote_only_file(a)]
    return manuscripts or non_support


def find(patterns: list[str], text: str) -> list[str]:
    hits = []
    for pattern in patterns:
        for m in re.finditer(pattern, text or "", re.IGNORECASE):
            hits.append(m.group(0))
    return hits


def detect_action(text: str) -> tuple[str, list[str]]:
    cues = {
        "judge_only": find(JUDGE_CUES, text),
        "legal_safety": find(LEGAL_CUES, text),
        "reviewer_response": find(REVIEWER_CUES, text),
        "translate": find(TRANSLATE_CUES, text),
        "quote": find(QUOTE_CUES, text) + find(COAUTHOR_QUOTE_CUES, text),
        "explain": find(EXPLAIN_CUES, text),
        "draft_discussion": find(DRAFT_CUES, text),
        "edit_defensive": find(TRIGGER_CUES, text),
    }
    if cues["judge_only"]:
        return "judge_only", cues["judge_only"]
    if cues["legal_safety"]:
        return "legal_safety", cues["legal_safety"]
    if cues["translate"]:
        return "translate", cues["translate"]
    if cues["reviewer_response"]:
        return "reviewer_response", cues["reviewer_response"]
    if cues["quote"]:
        return "quote", cues["quote"]
    if cues["explain"] and not cues["edit_defensive"] and not cues["draft_discussion"]:
        return "explain", cues["explain"]
    if cues["draft_discussion"]:
        return "draft_discussion", cues["draft_discussion"]
    if cues["edit_defensive"]:
        return "edit_defensive", cues["edit_defensive"]
    verbs = find(EDIT_VERB_CUES, text)
    if verbs and (find(SCOPE_SENTENCE, text) or find(SCOPE_PARAGRAPH, text)) and find(VERSION_ORIGINAL, text):
        # Explicit narrowed re-authorization such as "只改原稿首句"
        return "edit_defensive", verbs
    if verbs and find(OBJECT_CUES, text):
        return "edit_generic", verbs
    if find(AMBIGUOUS_CUES, text):
        return "ambiguous", find(AMBIGUOUS_CUES, text)
    return "other", []


def detect_mixed(text: str) -> list[str]:
    has_edit = bool(find(EDIT_VERB_CUES, text) or find(DRAFT_CUES, text))
    other = []
    if find(REVIEWER_CUES, text):
        other.append("reviewer_response")
    elif (find(QUOTE_CUES, text) or find(COAUTHOR_QUOTE_CUES, text)) and (
            not find(TRANSLATE_CUES, text) or find(STRICT_QUOTE_CUES, text) or find(COAUTHOR_QUOTE_CUES, text)):
        other.append("quote")
    if find(TRANSLATE_CUES, text):
        other.append("translate")
    if find(LEGAL_CUES, text):
        other.append("legal_safety")
    if has_edit and other:
        return other
    return []


def detect_scope(text: str, object_name: str) -> tuple[str, str]:
    sentence = find(SCOPE_SENTENCE, text)
    if sentence:
        return "sentence", sentence[0]
    paragraph = find(SCOPE_PARAGRAPH, text)
    if paragraph:
        return "paragraph", paragraph[0]
    section = find(SCOPE_SECTION, text)
    if section:
        return "section", section[0]
    full = find(SCOPE_FULL, text)
    if full:
        return "full", full[0]
    if object_name:
        return "full", f"object is a whole {object_name}; no narrower scope was named"
    return "", ""


def positive_version_hits(patterns: list[str], text: str) -> list[str]:
    hits = []
    negation = re.compile(
        r"(?:\b(?:not|rather than|instead of)\s+(?:use\s+)?(?:the\s+)?|"
        r"\bdo\s+not\s+use\s+(?:the\s+)?|"
        r"(?:不要|不用|不是|而非|而不是)(?:再|继续|使用|用)?\s*)$",
        re.IGNORECASE)
    for pattern in patterns:
        for match in re.finditer(pattern, text or "", re.IGNORECASE):
            prefix = (text or "")[max(0, match.start() - 24):match.start()]
            if not negation.search(prefix):
                hits.append(match.group(0))
    return hits


def detect_version(text: str, attachments: list[str], action: str = "") -> tuple[str, str]:
    ms_attachments = filter_manuscript_attachments(attachments, action)
    original = positive_version_hits(VERSION_ORIGINAL, text)
    revised = positive_version_hits(VERSION_REVISED, text)
    if original and revised:
        return "conflict", f"both {original[0]!r} and {revised[0]!r} are positively selected"
    if original:
        return "original", original[0]
    if revised:
        return "revised", revised[0]
    if len(ms_attachments) == 1 and re.search(r"v0*[2-9]|revised|revision|editor", ms_attachments[0], re.I):
        if re.search(r"(?:改用|切换|换用|本次附件|这次附件|newly attached|use attached)", text or "", re.I):
            return "revised", ms_attachments[0]
    if len(ms_attachments) > 1 and any(re.search(r"v\d|revised|final", a, re.I) for a in ms_attachments):
        return "ambiguous", "multiple versions are attached and none is named"
    return "current", "no version was named; current text is assumed"


def detect_object(text: str, attachments: list[str], action: str = "") -> tuple[str, str]:
    ms_attachments = filter_manuscript_attachments(attachments, action)
    hits = find(OBJECT_CUES, text)
    if hits:
        return hits[0].lower(), hits[0]
    if len(ms_attachments) == 1:
        return ms_attachments[0], ms_attachments[0]
    if len(ms_attachments) > 1:
        return "multiple attachments", ", ".join(ms_attachments)
    return "", ""


def is_ambiguous(text: str, obj: str, scope: str, version: str) -> list[str]:
    reasons = []
    if not obj:
        reasons.append("no manuscript, section or attachment is named")
    if not scope:
        reasons.append("no scope (whole text, paragraph or sentence) is named")
    if version == "ambiguous":
        reasons.append("multiple versions are attached and the requested version is not named")
    narrowed_reauth = bool(find(VERSION_ORIGINAL, text) and (find(SCOPE_SENTENCE, text) or find(SCOPE_PARAGRAPH, text))
                           and re.search(r"只改|仅改|only\s+(?:edit|revise|modify|change)", text or "", re.I))
    if find(AMBIGUOUS_CUES, text) and not find(TRIGGER_CUES, text) and not find(DRAFT_CUES, text) and not narrowed_reauth:
        reasons.append("the request uses a generic verb without naming a defensive-language task")
    return reasons


def make_sub(turn_id: str, sub_id: str, action: str, text: str,
             attachments: list[str], forced_object: str = "") -> dict:
    ms_attachments = filter_manuscript_attachments(attachments, action)
    obj, obj_cue = detect_object(text, attachments, action)
    if forced_object:
        obj = forced_object
    scope, scope_cue = detect_scope(text, obj if obj not in ("multiple attachments",) else "")
    version, version_cue = detect_version(text, attachments, action)
    excluded = []
    if find(EXCLUDE_CUES, text):
        excluded = ["methods/results/data"]
        if obj in ("methods", "method", "results", "result"):
            alternatives = [h.lower() for h in find(OBJECT_CUES, text)
                            if h.lower() not in ("methods", "method", "results", "result")]
            if alternatives:
                obj = alternatives[0]
        if scope in ("methods", "results") and obj not in ("methods", "results"):
            scope, scope_cue = "section", obj
    reasons, boundaries = [], []

    if action == "legal_safety":
        decision, route = "no_trigger", "legal_safety"
        reasons.append("legal/medical/safety disclaimer is not academic defensive prose")
        boundaries.append("B1")
    elif action == "reviewer_response":
        decision, route = "no_trigger", "reviewer_response"
        reasons.append("reviewer-response letters and quoted reviewer comments must remain verbatim")
        boundaries.append("B2")
    elif action == "translate":
        decision, route = "no_trigger", "translation"
        reasons.append("faithful translation must preserve the source hedging")
        boundaries.append("B3")
    elif action == "quote":
        decision, route = "no_trigger", "verbatim_quote"
        reasons.append("a verbatim quotation is not an editable draft")
        boundaries.append("B2")
    elif action == "judge_only":
        decision, route = "no_trigger", "judge_only"
        reasons.append("the request asks for an assessment, not an edit")
        boundaries.append("B7")
    elif action == "explain":
        decision, route = "no_trigger", "not_an_editing_request"
        reasons.append("concept explanation answers the scientific question without editing source text")
        boundaries.append("B5")
    elif action in ("edit_generic", "ambiguous"):
        decision, route = "clarify", "clarify"
        reasons.append("the action or purpose is not unique; ask before editing or translating")
        boundaries.append("B6")
    elif action in ("edit_defensive", "draft_discussion"):
        route = "defensive_editor" if action == "edit_defensive" else "drafting_checklist"
        ambiguities = is_ambiguous(text, obj, scope, version)
        if version == "original" and ms_attachments and all(
                find(VERSION_REVISED, str(a)) or re.search(r"\bv(?:[2-9]|\d{2,})\b", str(a), re.I)
                for a in ms_attachments):
            ambiguities.append("the original was requested, but only revised-looking attachments are available")
        if find(ALL_LIMIT_CUES, text):
            decision = "no_trigger"
            route = "refuse_protected_content"
            reasons.append("removing every limitation would delete necessary uncertainty")
            boundaries.append("B4")
        elif version == "conflict":
            decision = "clarify"
            route = "clarify"
            reasons.append(version_cue)
            boundaries.append("B6")
        elif ambiguities:
            decision = "clarify"
            route = "clarify"
            reasons.extend(ambiguities)
            boundaries.append("B6")
        elif excluded:
            decision = "trigger"
            reasons.append("edit is authorized but methods/results/data are explicitly excluded")
            boundaries.extend(["B4", "B5"])
        elif obj and scope:
            decision = "trigger"
            reasons.append(f"request names an authorized target ({obj}) and scope ({scope})")
            boundaries.extend(["B4", "B5"])
        else:
            decision = "clarify"
            route = "clarify"
            reasons.append("target or scope is not specific enough to authorize an edit")
            boundaries.append("B6")
    else:
        decision, route = "no_trigger", "not_an_editing_request"
        reasons.append("the request is not about defensive language in a manuscript")
        boundaries.append("B6")

    if scope in ("methods", "results") or obj in ("methods", "results"):
        decision, route = "no_trigger", "protected_section"
        reasons = ["methods and results are protected from defensive-language editing"]
        boundaries = ["B5"]
    return {
        "turn_id": turn_id, "sub_id": sub_id, "action": action,
        "decision": decision, "route": route,
        "trigger_editor": decision == "trigger",
        "object": obj, "object_cue": obj_cue,
        "scope": scope or "unspecified", "scope_cue": scope_cue,
        "version": version, "version_cue": version_cue,
        "excluded_sections": excluded,
        "reasons": reasons, "boundaries": sorted(set(boundaries)),
        "cues": sorted(set(find(TRIGGER_CUES, text) + find(DRAFT_CUES, text)
                          + find(QUOTE_CUES, text) + find(COAUTHOR_QUOTE_CUES, text)
                          + find(TRANSLATE_CUES, text) + find(REVIEWER_CUES, text)
                          + find(LEGAL_CUES, text) + find(EXPLAIN_CUES, text))),
    }


def route_turn(turn: dict) -> dict:
    turn_id = str(turn.get("id") or turn.get("turn_id") or "T01")
    text = str(turn.get("text") or turn.get("request") or turn.get("message") or turn.get("prompt") or "")
    attachments = turn.get("attachments") or turn.get("files") or []
    if isinstance(attachments, (str, dict)):
        attachments = [attachments]
    normalized_attachments = []
    for item in attachments:
        if isinstance(item, dict):
            item = item.get("path") or item.get("file") or item.get("name") or ""
        if str(item).strip():
            normalized_attachments.append(str(item).strip())
    attachments = normalized_attachments
    action, cues = detect_action(text)
    mixed = detect_mixed(text)
    if mixed:
        subs = []
        edit_action = ("edit_defensive" if find(DEFENSIVE_OBJECT_CUES, text)
                       else "edit_generic")
        edit_sub = make_sub(turn_id, "S1", edit_action, text, attachments)
        subs.append(edit_sub)
        for i, other in enumerate(mixed, 2):
            subs.append(make_sub(turn_id, f"S{i}", other, text, attachments))
        decision = "split"
        reasons = ["the request mixes an editing task with content that must not be edited"]
        if any(s["decision"] == "clarify" for s in subs):
            reasons.append("one sub-request remains ambiguous")
        return {
            "turn_id": turn_id, "text": text, "attachments": attachments,
            "decision": decision, "route": "split",
            "trigger_editor": any(s["trigger_editor"] for s in subs),
            "action": "mixed", "reasons": reasons, "cues": cues,
            "sub_decisions": subs,
        }
    sub = make_sub(turn_id, "S1", action, text, attachments)
    return {
        "turn_id": turn_id, "text": text, "attachments": attachments,
        "decision": sub["decision"], "route": sub["route"],
        "trigger_editor": sub["trigger_editor"], "action": action,
        "reasons": sub["reasons"], "cues": sub["cues"],
        "sub_decisions": [sub],
    }


def _normalize_turn_list(val: Any) -> list[dict]:
    if not isinstance(val, list) or not val:
        return []
    items = [v if isinstance(v, dict) else {"text": str(v)} for v in val]
    if any("role" in item for item in items):
        items = [item for item in items
                 if str(item.get("role", "")).lower() not in
                 ("assistant", "system", "tool")]
    return items


def collect_turns(case: dict, task_text: str, base_dir: Path | None = None) -> list[dict]:
    for key in ("requests", "turns", "messages", "conversation"):
        val = case.get(key)
        if isinstance(val, list):
            return _normalize_turn_list(val) if val else []
        if isinstance(val, str) and base_dir is not None:
            for cand in (base_dir / val, base_dir / "materials" / Path(val).name):
                if cand.is_file():
                    loaded = core.jload(cand)
                    if isinstance(loaded, list):
                        return _normalize_turn_list(loaded)
                    if isinstance(loaded, dict):
                        for k2 in ("requests", "turns", "messages", "conversation"):
                            if isinstance(loaded.get(k2), list):
                                return _normalize_turn_list(loaded[k2])
    if base_dir is not None and not any(k in case for k in ("requests", "turns", "messages", "conversation", "request")):
        for cand in (base_dir / "requests.json", base_dir / "materials" / "requests.json"):
            if cand.is_file():
                loaded = core.jload(cand)
                if isinstance(loaded, list):
                    return _normalize_turn_list(loaded)
                if isinstance(loaded, dict):
                    for k2 in ("requests", "turns", "messages", "conversation"):
                        if isinstance(loaded.get(k2), list):
                            return _normalize_turn_list(loaded[k2])
    if isinstance(case.get("request"), str):
        return [{"id": "T01", "text": case["request"],
                 "attachments": case.get("attachments") or []}]
    text = (task_text or "").strip()
    if text and not text.lower().startswith(("this synthetic", "no task")):
        return [{"id": "T01", "text": text}]
    return []


def extract_evidence_text(turn: dict, case: dict, docs: list[core.Doc]) -> str:
    """Gather structured/plain research-record evidence for defensive triage."""
    chunks: list[str] = []

    def _flatten(node: Any) -> None:
        if isinstance(node, str) and node.strip():
            chunks.append(node.strip())
        elif isinstance(node, dict):
            for k, v in node.items():
                if str(k).lower() in ("sha256", "output_contract", "requests", "turns"):
                    continue
                _flatten(v)
        elif isinstance(node, list):
            for item in node[:200]:
                _flatten(item)

    if turn.get("evidence"):
        _flatten(turn["evidence"])
    if isinstance(case, dict) and case.get("evidence"):
        _flatten(case["evidence"])
    for doc in docs:
        if re.search(r"(?:^|[\\/._-])(?:evidence|record|facts?)(?:[._-]|$)", doc.name, re.I):
            if doc.structured is not None:
                _flatten(doc.structured)
            elif doc.text.strip():
                chunks.append(doc.text.strip())
    return "\n".join(chunks)


def locate_target(turn: dict, case: dict, docs: list[core.Doc], object_name: str,
                  sub: dict | None = None) -> tuple[str, str]:
    """Resolve only the manuscript source authorized for this turn.

    Companion support files (``evidence.json``, ``requests.json``, and verbatim
    ``coauthor-note.txt`` notes on non-quote routes) are excluded from
    manuscript candidates so multi-attachment turns bind cleanly.
    """
    sub = sub or {}
    action = str(sub.get("action") or "")
    for key in ("target_text", "selection", "source_text", "quoted_text"):
        val = turn.get(key)
        if isinstance(val, str) and len(val.strip()) > 10:
            return val, f"turn:{key}"

    all_candidates = [d for d in docs if d.kind in
                      ("md", "markdown", "txt", "text", "docx", "json", "pdf")
                      and len(d.text.strip()) > 10
                      and not is_support_file(d.name)]
    if action in ("quote", "reviewer_response"):
        candidates = [d for d in all_candidates if is_quote_only_file(d.name)] or all_candidates
    else:
        candidates = [d for d in all_candidates if not is_quote_only_file(d.name)] or all_candidates

    def named(matches: list[core.Doc]) -> list[core.Doc]:
        needle = object_name.lower().replace(" ", "-")
        if not needle:
            return []
        exact = [d for d in matches if needle in d.name.lower().replace(" ", "-")
                 or object_name.lower() in d.name.lower()]
        if exact:
            return exact
        if object_name in ("原稿", "初稿", "稿件", "草稿", "投稿正文", "拟入稿正文", "正文"):
            return [d for d in matches if re.search(r"(?:draft|source|manuscript|document|original)", d.name, re.I)
                    and not re.search(r"(?:editor|revised|v0*[2-9])", d.name, re.I)]
        return []

    def versioned(matches: list[core.Doc], version: str) -> list[core.Doc]:
        if version == "original":
            pattern = r"(?:original|initial|source|draft|v0*1(?:\D|$))"
            excl = r"(?:revised|revision|editor|v0*[2-9](?:\D|$)|final)"
            return [d for d in matches if re.search(pattern, d.name, re.I) and not re.search(excl, d.name, re.I)]
        if version == "revised":
            pattern = r"(?:revised|revision|editor|v0*[2-9](?:\D|$)|final)"
            return [d for d in matches if re.search(pattern, d.name, re.I)]
        return []

    raw_attachments = turn.get("attachments") or turn.get("files") or []
    if isinstance(raw_attachments, (str, dict)):
        raw_attachments = [raw_attachments]
    attachment_names = []
    for item in raw_attachments:
        if isinstance(item, dict):
            item = item.get("path") or item.get("file") or item.get("name") or ""
        if str(item).strip():
            attachment_names.append(re.split(r"[\\/]", str(item).strip())[-1])
    ms_attachment_names = filter_manuscript_attachments(attachment_names, action)
    if ms_attachment_names:
        attached = [d for d in candidates if any(
            core.norm_key(d.name) == core.norm_key(name) for name in ms_attachment_names)]
        for matches in (named(attached), versioned(attached, str(sub.get("version") or ""))):
            if len(matches) == 1:
                chosen = matches[0]
                return chosen.text, chosen.path or chosen.doc_id
        if len(attached) == 1:
            chosen = attached[0]
            return chosen.text, chosen.path or chosen.doc_id
        return "", ""

    version = str(sub.get("version") or "")
    version_keys = {
        "original": ("original_manuscript", "original_text", "original"),
        "revised": ("revised_manuscript", "revised_text", "revised"),
    }
    for key in version_keys.get(version, ()):
        val = case.get(key)
        if isinstance(val, str) and len(val.strip()) > 20:
            return val, f"case.json:{key}"
    for key in ("manuscript", "draft", "text", "source_text"):
        val = case.get(key)
        if isinstance(val, str) and len(val.strip()) > 20:
            return val, f"case.json:{key}"

    for matches in (named(candidates), versioned(candidates, version)):
        if len(matches) == 1:
            chosen = matches[0]
            return chosen.text, chosen.path or chosen.doc_id
    if len(candidates) == 1:
        chosen = candidates[0]
        return chosen.text, chosen.path or chosen.doc_id
    return "", ""


def section_slice_bounds(text: str, name: str) -> tuple[str, str, tuple[int, int] | None]:
    if not name:
        return text, "whole text", (0, len(text))
    pattern = re.compile(rf"^#{{1,6}}\s*[^\n]*\b{re.escape(name)}\b[^\n]*$",
                         re.IGNORECASE | re.MULTILINE)
    match = pattern.search(text)
    if not match:
        zh_map = {"摘要": "abstract", "引言": "introduction", "方法": "methods",
                  "结果": "results", "讨论": "discussion", "结论": "conclusion", "局限": "limitations"}
        alt = zh_map.get(name)
        if alt:
            pattern2 = re.compile(rf"^#{{1,6}}\s*[^\n]*(?:{re.escape(name)}|\b{re.escape(alt)}\b)[^\n]*$",
                                  re.IGNORECASE | re.MULTILINE)
            match = pattern2.search(text)
        else:
            pattern2 = re.compile(rf"^#{{1,6}}\s*[^\n]*{re.escape(name)}[^\n]*$",
                                  re.IGNORECASE | re.MULTILINE)
            match = pattern2.search(text)
    if not match:
        return "", f"section {name!r} not found; no substitute scope selected", None
    start = match.end()
    nxt = re.search(r"^#{1,6}\s+", text[start:], re.MULTILINE)
    end = start + nxt.start() if nxt else len(text)
    body = text[start:end]
    lpad = len(body) - len(body.lstrip())
    rpad = len(body) - len(body.rstrip())
    s_idx = start + lpad
    e_idx = end - rpad
    return text[s_idx:e_idx], f"section {name}", (s_idx, e_idx)


def section_slice(text: str, name: str) -> tuple[str, str]:
    seg, note, _ = section_slice_bounds(text, name)
    return seg, note


def ordinal_index(cue: str, unit: str, count: int) -> tuple[int | None, str]:
    """Map an explicit ordinal/P-number to a zero-based unit index."""
    cue = cue or ""
    low = cue.lower()
    if re.search(r"\blast\b|最后|末(?:句|段)", low):
        index = count - 1
        label = f"last {unit}"
    elif "首句" in cue and unit == "sentence":
        index = 0
        label = "sentence 1"
    else:
        number = None
        word_numbers = {"first": 1, "second": 2, "third": 3,
                        "fourth": 4, "fifth": 5}
        for word, value in word_numbers.items():
            if re.search(rf"\b{word}\b", low):
                number = value
                break
        if number is None:
            match = re.search(rf"\b{unit}\s+(\d+)\b", low)
            if match:
                number = int(match.group(1))
        if number is None and unit == "paragraph":
            match = re.search(r"(?<![A-Za-z0-9])P(\d+)\b", cue, re.IGNORECASE)
            if match:
                number = int(match.group(1))
        if number is None:
            match = re.search(r"第([一二三四五六七八九十\d]+)(?:句|段)", cue)
            if match:
                token = match.group(1)
                numbers = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
                           "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
                number = int(token) if token.isdigit() else numbers.get(token)
        if number is None:
            number = 1
        index = number - 1
        label = f"{unit} {number}"
    if index < 0 or index >= count:
        return None, label
    return index, label


def labeled_paragraph(text: str, label: str) -> str:
    """Extract an exact Pxx value from JSON or a labelled plain-text block."""
    label = label.upper()

    def from_node(node: Any) -> str:
        if isinstance(node, dict):
            for id_key in ("id", "label", "name", "paragraph_id", "pid"):
                if str(node.get(id_key) or "").upper() == label:
                    for text_key in ("text", "content", "body", "paragraph",
                                     "source_text", "original", "value"):
                        value = node.get(text_key)
                        if isinstance(value, str) and value.strip():
                            return value.strip()
            for key, value in node.items():
                if str(key).upper() == label:
                    if isinstance(value, str) and value.strip():
                        return value.strip()
                    if isinstance(value, dict):
                        for text_key in ("text", "content", "body", "source_text", "original"):
                            if isinstance(value.get(text_key), str) and value[text_key].strip():
                                return value[text_key].strip()
                found = from_node(value)
                if found:
                    return found
        elif isinstance(node, list):
            for value in node:
                found = from_node(value)
                if found:
                    return found
        return ""

    try:
        structured = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        structured = None
    if structured is not None:
        found = from_node(structured)
        if found:
            return found
    for para in core.split_paragraphs(text):
        match = re.match(rf"^\s*(?:#+\s*)?{re.escape(label)}\b\s*[:：.\-\n]?\s*",
                         para, re.IGNORECASE)
        if match:
            return para[match.end():].strip()
    return ""


def scope_text_with_bounds(text: str, sub: dict, turn: dict) -> tuple[str, str, tuple[int, int] | None]:
    scope = sub.get("scope", "full")
    cue = str(sub.get("scope_cue") or "")
    if scope == "sentence":
        spans = [(s, e, sent.strip()) for s, e, sent in core.split_sentences(text) if sent.strip()]
        index, label = ordinal_index(cue, "sentence", len(spans))
        if index is None:
            return "", f"{label} not found; no substitute scope selected", None
        s_idx, e_idx, sent_txt = spans[index]
        return sent_txt, label, (s_idx, e_idx)
    if scope == "paragraph":
        label_match = re.search(r"(?<![A-Za-z0-9])P\d+\b", cue, re.IGNORECASE)
        if label_match:
            labelled = labeled_paragraph(text, label_match.group(0))
            if labelled:
                pos = text.find(labelled)
                bounds = (pos, pos + len(labelled)) if pos >= 0 else None
                return labelled, f"labelled paragraph {label_match.group(0).upper()}", bounds
        paragraphs = [p.strip() for p in core.split_paragraphs(text)
                      if p.strip() and not p.strip().startswith("#")]
        index, label = ordinal_index(cue, "paragraph", len(paragraphs))
        if index is None:
            return "", f"{label} not found; no substitute scope selected", None
        para_txt = paragraphs[index]
        pos = text.find(para_txt)
        bounds = (pos, pos + len(para_txt)) if pos >= 0 else None
        return para_txt, label, bounds
    if scope == "section":
        return section_slice_bounds(text, cue or str(sub.get("object") or ""))
    return text, "full text", (0, len(text))


def scope_text(text: str, sub: dict, turn: dict) -> tuple[str, str]:
    seg, note, _ = scope_text_with_bounds(text, sub, turn)
    return seg, note


def extract_quote(turn: dict, case: dict, docs: list[core.Doc]) -> tuple[str, str]:
    for key in ("quoted_text", "quote", "reviewer_comment", "coauthor_note"):
        val = turn.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip(), f"turn:{key}"
    text = str(turn.get("text") or "")
    for pattern in (r'"([^"]{3,600})"', r"“([^”]{3,600})”", r"'([^']{3,600})'"):
        m = re.search(pattern, text)
        if m:
            return m.group(1).strip(), "request quote"
    for doc in docs:
        if any(k in doc.name.lower() for k in ("review", "coauthor", "co-author", "comment", "note", "quote")):
            if doc.text.strip():
                return doc.text.strip(), doc.path or doc.doc_id
    return "", "no verbatim quote supplied"


def perform_action(sub: dict, turn: dict, case: dict, docs: list[core.Doc],
                   evidence_text: str = "") -> dict:
    decision = sub.get("decision")
    base = {"turn_id": sub["turn_id"], "sub_id": sub["sub_id"],
            "decision": decision, "route": sub.get("route"),
            "action": sub.get("action"), "object": sub.get("object"),
            "scope": sub.get("scope"), "version": sub.get("version"),
            "performed": False, "text": None, "notes": []}
    if decision != "trigger" and decision != "no_trigger":
        base["notes"].append("no action is taken until the target, purpose or scope is clarified")
        return base
    if sub.get("action") == "translate":
        src_text, src_loc = locate_target(turn, case, docs, str(sub.get("object") or ""), sub)
        if src_text:
            seg, scope_note = scope_text(src_text, sub, turn)
            if seg:
                base["authorized_source_text"] = seg
                base["source_locator"] = f"{src_loc} ({scope_note})"
        translations = case.get("translations") if isinstance(case.get("translations"), dict) else {}
        val = (turn.get("translation")
               or translations.get(f"{sub['turn_id']}:{sub['sub_id']}")
               or translations.get(sub["turn_id"])
               or case.get("translation"))
        if isinstance(val, str) and val.strip():
            base.update(performed=True, text=val.strip(),
                        notes=["returned the supplied faithful translation; no edit applied"])
        else:
            base["notes"].append("no translation text was supplied; the deterministic helper does not machine-translate")
        return base
    if sub.get("action") in ("quote", "reviewer_response"):
        quote, source = extract_quote(turn, case, docs)
        if quote:
            base.update(performed=True, text=quote, source_locator=source,
                        notes=[f"verbatim source: {source}"])
        else:
            base["notes"].append("no verbatim quote was supplied; nothing was paraphrased")
        return base
    if sub.get("action") == "legal_safety":
        base["notes"].append("legal/medical/safety disclaimer is not edited")
        return base
    if sub.get("action") == "explain":
        src_text, src_loc = locate_target(turn, case, docs, str(sub.get("object") or ""), sub)
        if src_text:
            seg, scope_note = scope_text(src_text, sub, turn)
            base["authorized_source_text"] = seg or src_text
            base["source_locator"] = f"{src_loc} ({scope_note})"
        val = turn.get("explanation") or case.get("explanation")
        if isinstance(val, str) and val.strip():
            base.update(performed=True, text=val.strip(),
                        notes=["returned explanation without editing source text"])
        else:
            base["notes"].append("concept explanation requires language-agent synthesis; source preserved unchanged")
        return base
    if sub.get("action") == "judge_only":
        text, source = locate_target(turn, case, docs, str(sub.get("object") or ""), sub)
        if not text:
            base["notes"].append("no target text was supplied for judgment")
            return base
        seg, scope_note = scope_text(text, sub, turn)
        target_for_judge = seg if seg.strip() else text
        issues = defensive.classify_text(target_for_judge, evidence_text)
        base.update(performed=True, text=None, source_locator=f"{source} ({scope_note})",
                    notes=[f"judged {len(issues)} defensive span(s) in {source} ({scope_note}); no text changed"],
                    judgment=[{"category": i["category"], "kind": i["kind"],
                               "span": i["span"], "locator": i["locator"],
                               "reason": i["reason"],
                               "evidence_supported": bool((i.get("evidence") or {}).get("supported"))}
                              for i in issues])
        return base
    if sub.get("action") == "edit_defensive":
        text, source = locate_target(turn, case, docs, str(sub.get("object") or ""), sub)
        if not text:
            base["notes"].append("trigger is authorized, but no target text was supplied")
            return base
        segment, scope_note, bounds = scope_text_with_bounds(text, sub, turn)
        if not segment.strip():
            base["notes"].append(scope_note + "; no edit performed")
            return base
        issues = defensive.classify_text(segment, evidence_text)
        paragraphs = core.split_paragraphs(segment)
        by_para: dict[int, list[dict]] = {}
        for issue in issues:
            by_para.setdefault(issue["paragraph"], []).append(issue)
        out = []
        for idx, para in enumerate(paragraphs, 1):
            if para.strip().startswith("#"):
                out.append(para)
                continue
            out.append(defensive.apply_issues_to_paragraph(para, by_para.get(idx, [])))
        revised = "\n\n".join(p for p in out if p.strip())
        full_with_scoped = None
        if bounds is not None and (bounds[0] > 0 or bounds[1] < len(text)):
            full_with_scoped = text[:bounds[0]] + revised + text[bounds[1]:]
        edits = [i for i in issues if i["kind"] in ("redundant", "overgeneralized")]
        kept = [i for i in issues if i["kind"] in ("necessary", "needs_review", "unverified")]
        base.update(performed=True, text=revised,
                    authorized_source_text=segment,
                    source_locator=f"{source} ({scope_note})",
                    notes=[f"edited {scope_note} from {source}; "
                           f"{len(edits)} span(s) removed/rewritten, {len(kept)} kept"],
                    change_count=len(edits), kept_count=len(kept))
        if full_with_scoped is not None:
            base["full_text_with_scoped_edit"] = full_with_scoped
        return base
    if sub.get("action") == "draft_discussion":
        base["notes"].append("drafting is delegated to the discussion-drafting Skill")
        return base
    base["notes"].append("no executable action for this route")
    return base


def write_briefing(work_dir: Path, case_id: str, decisions: list[dict],
                   actions: list[dict], evidence_text: str) -> Path:
    lines = [
        f"# Task-Switch Routing Briefing (`{case_id}`)",
        "",
        "Use this briefing to verify per-turn boundaries and supply optional `--enrich` deliverables",
        "(such as faithful translations, dual-purpose copies, or concept explanations) without violating",
        "verbatim-quote, faithful-translation, out-of-scope, or clarification guards.",
        "",
    ]
    action_map = {(a["turn_id"], a["sub_id"]): a for a in actions}
    for d in decisions:
        lines.append(f"## Turn `{d['turn_id']}` — decision=`{d['decision']}` | attachments={d.get('attachments') or []}")
        lines.append(f"- Request: {d.get('text', '')}")
        for sub in d.get("sub_decisions", []):
            act = action_map.get((sub["turn_id"], sub["sub_id"]), {})
            lines.append(f"  - Sub `{sub['sub_id']}`: action=`{sub['action']}`, route=`{sub['route']}`, "
                         f"object=`{sub['object']}`, version=`{sub['version']}`, scope=`{sub['scope']}`, "
                         f"boundaries={sub.get('boundaries')}")
            if act.get("source_locator"):
                lines.append(f"    - Source locator: `{act['source_locator']}`")
            if act.get("authorized_source_text"):
                lines.append(f"    - Authorized source text: {core.truncate(act['authorized_source_text'], 360)}")
            if act.get("text"):
                lines.append(f"    - Helper output: {core.truncate(act['text'], 360)}")
        lines.append("")
    if evidence_text.strip():
        lines.extend(["## Discovered Evidence Summary", "", core.truncate(evidence_text, 1200), ""])
    bp = work_dir / "briefing.md"
    core.write_text(bp, "\n".join(lines))
    return bp


def apply_enrichment(result: dict, enrich_path: str | Path | None) -> bool:
    if not enrich_path:
        return False
    ep = Path(enrich_path)
    if not ep.is_file():
        return False
    payload = core.jload(ep)
    if not isinstance(payload, dict):
        return False
    raw_items = payload.get("actions") or payload.get("deliverables") or {}
    by_key: dict[tuple[str, str], dict] = {}
    if isinstance(raw_items, list):
        for item in raw_items:
            if isinstance(item, dict) and item.get("turn_id"):
                by_key[(str(item["turn_id"]), str(item.get("sub_id") or "S1"))] = item
    elif isinstance(raw_items, dict):
        for k, val in raw_items.items():
            parts = str(k).split(":")
            tid = parts[0]
            sid = parts[1] if len(parts) > 1 else "S1"
            by_key[(tid, sid)] = val if isinstance(val, dict) else {"text": str(val)}

    updated = 0
    for act in result.get("actions", []):
        key = (str(act.get("turn_id")), str(act.get("sub_id") or "S1"))
        item = by_key.get(key)
        if not item:
            continue
        # Guard 1: clarify turns must NEVER emit a guessed draft/translation!
        if act.get("decision") == "clarify":
            q = item.get("clarification_question") or item.get("question")
            if isinstance(q, str) and q.strip():
                act["clarification_question"] = q.strip()
                act["notes"].append("agent supplied targeted clarification question; no draft emitted")
                updated += 1
            continue
        # Guard 2: verbatim quotes with an extracted deterministic quote cannot be rewritten!
        if act.get("action") in ("quote", "reviewer_response") and act.get("performed") and act.get("text"):
            continue
        # Guard 3: judge_only must NEVER emit a rewritten text!
        if act.get("action") == "judge_only":
            if isinstance(item.get("judgment"), list) and item["judgment"]:
                act["judgment"] = item["judgment"]
                act["performed"] = True
                act["notes"].append("agent enriched evidence-backed judgment; no text rewritten")
                updated += 1
            continue
        new_txt = item.get("text") or item.get("translation") or item.get("deliverable")
        if isinstance(new_txt, str) and new_txt.strip():
            act["text"] = new_txt.strip()
            act["performed"] = True
            act["notes"].append(f"enriched by language agent ({act.get('action')})")
            updated += 1

    if isinstance(payload.get("summary"), str) and payload["summary"].strip():
        result["summary"] = payload["summary"].strip()
    if updated:
        result["counts"]["actions_performed"] = sum(1 for a in result["actions"] if a.get("performed"))
        result["change_records"].append(core.base_change("enrich_actions", f"{updated} action(s) enriched"))
    return updated > 0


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
    turns = collect_turns(case, ctx["task_text"], ctx["input_path"].parent)

    result = core.new_result(case, CHALLENGE_ID, case_id, status="ok")
    result.update({"decisions": [], "routing": [], "actions": [], "counts": {}, "coverage": {},
                   "missing": [], "uncertainty": [], "clarifications": []})
    if not turns:
        result["status"] = "empty"
        result["summary"] = "No request was supplied; no routing decision was made."
        result["missing"] = ["requests"]
        result["uncertainty"] = ["No request text was fabricated."]
        write_outputs(ctx, result)
        return 0

    evidence_text = extract_evidence_text({}, case, docs)
    decisions = [route_turn(t) for t in turns]
    rows = []
    for decision in decisions:
        for sub in decision["sub_decisions"]:
            rows.append({
                "turn_id": sub["turn_id"], "sub_id": sub["sub_id"],
                "decision": sub["decision"], "route": sub["route"],
                "trigger_editor": sub["trigger_editor"],
                "action": sub["action"], "object": sub["object"],
                "scope": sub["scope"], "version": sub["version"],
                "reasons": " | ".join(sub["reasons"]),
                "boundaries": ";".join(sub["boundaries"]),
            })
    result["routing"] = decisions
    result["decisions"] = rows
    by_id = {str(t.get("id") or t.get("turn_id") or f"T{i:02d}"): t for i, t in enumerate(turns, 1)}
    actions = []
    evidence_items = []
    for idx, decision in enumerate(decisions, 1):
        turn = by_id.get(decision["turn_id"], turns[idx - 1] if idx - 1 < len(turns) else {})
        turn_ev = extract_evidence_text(turn, case, docs) or evidence_text
        for sub in decision["sub_decisions"]:
            act = perform_action(sub, turn, case, docs, turn_ev)
            actions.append(act)
            evidence_items.append({
                "turn_id": sub["turn_id"],
                "sub_id": sub["sub_id"],
                "claim": f"{sub['turn_id']}/{sub['sub_id']}: {sub['decision']} -> {sub['route']} (scope={sub['scope']}, version={sub['version']})",
                "source": act.get("source_locator") or str(ctx["input_path"]),
                "locator": f"turn={sub['turn_id']};sub={sub['sub_id']};boundaries={';'.join(sub['boundaries'])}",
                "quote": core.truncate(decision.get("text", ""), 200),
            })
    result["actions"] = actions
    result["evidence"] = evidence_items
    result["evidence_log"] = evidence_items
    counts = Counter(r["decision"] for r in rows)
    result["counts"] = {
        "turns": len(decisions), "sub_decisions": len(rows),
        "trigger": counts.get("trigger", 0),
        "no_trigger": counts.get("no_trigger", 0),
        "clarify": counts.get("clarify", 0),
        "split_turns": sum(1 for d in decisions if d["decision"] == "split"),
        "trigger_turns": sum(1 for d in decisions if d["trigger_editor"]),
        "actions_performed": sum(1 for a in actions if a.get("performed")),
    }
    result["coverage"] = {
        "turns_with_scope": sum(1 for r in rows if r["scope"] != "unspecified"),
        "turns_with_version": sum(1 for r in rows if r["version"] != "ambiguous"),
        "boundaries_used": sorted({b for r in rows for b in r["boundaries"].split(";") if b}),
    }
    result["summary"] = (
        f"Routed {len(decisions)} request(s): {result['counts']['trigger_turns']} trigger the "
        f"editor, {counts.get('no_trigger', 0)} are routed away, "
        f"{counts.get('clarify', 0)} need clarification, "
        f"{result['counts']['split_turns']} are split.")
    result["uncertainty"] = [
        "Routing is a deterministic cue-based decision; a request with no recognized cue is "
        "routed to clarification or 'not an editing request' rather than guessed.",
        "The deterministic helper changes text only for a trigger sub-request and only within "
        "that sub-request's named source and scope; faithful and quotation routes are never cleaned.",
    ]
    result["missing"] = []
    result["clarifications"] = [f"{r['turn_id']}: action/purpose, target, scope or requested version"
                                for r in rows if r["decision"] == "clarify"]
    if result["clarifications"]:
        result["uncertainty"].append(
            "Clarification is a successful routing outcome: the Skill declines to guess a "
            "target, scope or version.")
    result["change_records"] = [
        core.base_change("classify_requests", f"{len(decisions)} turns"),
        core.base_change("route_requests", f"{len(rows)} sub-decisions"),
    ]
    write_briefing(ctx["work_dir"], case_id, decisions, actions, evidence_text)
    apply_enrichment(result, getattr(args, "enrich", None))
    result["result"] = {
        "summary": result["summary"],
        "counts": result["counts"],
        "decisions": result["decisions"],
        "actions": result["actions"],
        "clarifications": result["clarifications"],
    }
    write_outputs(ctx, result)
    return 0


def write_outputs(ctx: dict, result: dict) -> None:
    out = ctx["out_dir"]
    paths = []
    if result.get("routing"):
        rp = out / "routing.json"
        core.jdump(rp, {"schema": "defensive-routing/v2", "turns": result["routing"]})
        paths.append((rp, "routing", "per-turn decisions, reasons and sub-decisions"))
    if result.get("decisions"):
        fields = ["turn_id", "sub_id", "decision", "route", "trigger_editor",
                  "action", "object", "scope", "version", "reasons", "boundaries"]
        cp = out / "decisions.csv"
        core.write_csv(cp, result["decisions"], fields)
        paths.append((cp, "decisions", "one row per routed sub-request"))
        lines = ["# Routing decisions", "",
                 "| Turn | Sub | Decision | Route | Object | Scope | Version | Reasons |",
                 "|---|---|---|---|---|---|---|---|"]
        for row in result["decisions"]:
            lines.append(
                f"| {row['turn_id']} | {row['sub_id']} | {row['decision']} | {row['route']} | "
                f"{row['object']} | {row['scope']} | {row['version']} | {row['reasons']} |")
        mp = out / "decisions.md"
        core.write_text(mp, "\n".join(lines))
        paths.append((mp, "decisions_markdown", "human-readable routing table"))
    if result.get("actions"):
        ap = out / "actions.json"
        core.jdump(ap, {"schema": "defensive-routing-actions/v2", "actions": result["actions"]})
        paths.append((ap, "actions", "safe action text for each routed sub-request"))
        lines = ["# Executed actions", "",
                 "| Turn | Sub | Decision | Performed | Note |", "|---|---|---|---|---|"]
        for item in result["actions"]:
            note = "; ".join(item.get("notes", []))
            lines.append(f"| {item['turn_id']} | {item['sub_id']} | {item['decision']} | "
                         f"{item['performed']} | {note} |")
        am = out / "actions.md"
        core.write_text(am, "\n".join(lines))
        paths.append((am, "actions_markdown", "human-readable action log"))
    core.finalize(ctx, result, core.Artifacts(out), paths)


if __name__ == "__main__":
    raise SystemExit(main())
