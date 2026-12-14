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

import core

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

NEGATIVE_RESULT_CUES = [
    r"\b(?:no|not)\s+(?:significant|detectable|observed|measured|tested|assessed|included|reported|found)\b",
    r"\bno\s+(?:significant\s+)?(?:difference|effect|association|change|evidence|improvement|reduction|increase)s?\b",
    r"\b(?:did|does|do|could|can|was|were|is|are)\s+not\s+(?:detect|observe|measure|test|assess|include|find|show|differ|reach|support|improve|reduce|increase|alter|affect)\b",
    r"\b(?:none|neither)\s+(?:of\s+the\s+[^.!?]{0,100}\s+)?(?:showed|show|demonstrated|demonstrate|met|meet|reported|report|differed|differ)\b",
    r"\b(?:negative|null)\s+(?:result|finding|outcome)s?\b",
    r"(?:阴性结果|无显著|不显著|无差异|无统计学意义|未见|未发现|未观察到|未检测到|未能|没有(?:发现|观察到|检测到|差异)|未(?:改善|提高|降低|减少|增加|改变|达到|支持)|不包括|未纳入)",
]

DESIGN_BOUNDARY_CUES = [
    r"\b(?:restricted|confined|limited)\s+to\b|\bonly\s+(?:in|for|under|at|the|a|an|tested|included|used)\b",
    r"\b(?:in vitro|ex vivo|pilot|single[- ](?:centre|center|site|arm|batch)|"
    r"tested (?:conditions|samples|population|materials)|under (?:these|the tested) conditions)\b",
    r"\b(?:not designed|not powered|outside (?:the|this) (?:study|scope)|excluded from)\b",
    r"(?:仅(?:在|对|纳入|测试|适用于)|限于|局限于|体外|离体|预实验|单中心|测试条件|本研究范围|未纳入|排除在外)",
]

RESOURCE_LIMITATION_CUES = [
    r"\b(?:limited|constrained|constraint(?:s)?|insufficient|unavailable)\b[^.!?]{0,60}"
    r"\b(?:time|resources?|funding|budget|staff|personnel|equipment|materials?|data|samples?)\b",
    r"\b(?:time|resources?|funding|budget|staff|personnel|equipment|materials?|data|samples?)\b[^.!?]{0,60}"
    r"\b(?:limited|constrained|constraint(?:s)?|insufficient|unavailable)\b",
    r"(?:时间|资源|经费|预算|人员|设备|材料|数据|样本)(?:有限|不足|受限|缺乏|不可用)|受(?:时间|资源|经费|预算|人员|设备|材料|数据|样本)限制",
]


def protected_result_or_boundary(text: str) -> bool:
    """True when deleting the sentence could erase a result or study boundary."""
    return (has_any(NECESSARY_CUES, text)
            or has_any(NEGATIVE_RESULT_CUES, text)
            or has_any(DESIGN_BOUNDARY_CUES, text))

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


def best_evidence_match(sentence: str, evidence_text: str = "",
                        evidence_records: list[str] | None = None) -> dict:
    """Match within individual materials instead of pooling unrelated records.

    Two records that each share one generic word do not jointly establish a
    limitation or an author's recommended follow-up.  Explicit record text is
    used by the runtime; the line-wise fallback keeps the older text-only API
    conservative and deterministic.
    """
    if evidence_records is None:
        texts = [line.strip() for line in (evidence_text or "").splitlines() if line.strip()]
    else:
        texts = [text.strip() for text in evidence_records if isinstance(text, str) and text.strip()]
    if not texts:
        return {"score": 0.0, "supported": False, "shared": []}
    matches = [evidence_match(sentence, text) for text in texts]
    return max(matches, key=lambda match: (
        bool(match.get("supported")), float(match.get("score", 0)), len(match.get("shared", []))))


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


def _is_repeated_limitation(tokens: set[str], seen_limitations: list[set[str]]) -> bool:
    """Require bidirectional overlap before treating two limitations as repeats.

    A later, longer sentence often introduces a new population, comparison or
    follow-up constraint while sharing most of the earlier limitation's
    vocabulary.  One-directional 60% overlap deleted that new boundary.  The
    later sentence must now be mostly covered *and* cover a substantial part of
    the earlier statement; exact/near duplicates such as the bundled example
    still satisfy both directions.
    """
    if len(tokens) < 3:
        return False
    for prior in seen_limitations:
        if len(prior) < 3:
            continue
        shared = len(tokens & prior)
        if (shared >= 3 and shared / len(tokens) >= 0.75
                and shared / len(prior) >= 0.60):
            return True
    return False


def classify_text(text: str, evidence_text: str = "",
                  evidence_records: list[str] | None = None) -> list[dict]:
    """Return one issue per defensive span, with a keep/remove decision."""
    issues: list[dict] = []
    seen_limitations: list[set[str]] = []
    for unit in sentence_units(text):
        sentence = unit["text"]
        spans = core.find_defensive_spans(sentence)
        spans.extend(overgeneralized_spans(sentence))
        # A limitation repeated in a later sentence is redundant even when it
        # contains no defensive phrase of its own.
        tokens_sentence = content_tokens(sentence)
        if (has_any(LIMITATION_CUES, sentence)
                and _is_repeated_limitation(tokens_sentence, seen_limitations)):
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
            verdict = classify_span(span, sentence, evidence_text, seen_limitations,
                                    evidence_records=evidence_records)
            issues.append({
                "paragraph": unit["paragraph"],
                "sentence": unit["sentence"],
                "sentence_start": unit["start"],
                "sentence_end": unit["end"],
                "span_start": unit["start"] + span["start"],
                "span_end": unit["start"] + span["end"],
                "span": span["text"],
                "category": span["category"],
                "sentence_text": sentence,
                **verdict,
            })
        if has_any(LIMITATION_CUES, sentence) and len(content_tokens(sentence)) >= 3:
            seen_limitations.append(content_tokens(sentence))
    for i, issue in enumerate(issues, 1):
        issue["issue_id"] = f"L{i:04d}"
        issue["locator"] = f"P{issue['paragraph']:02d}§{issue['sentence']:02d}"
    return issues


def classify_span(span: dict, sentence: str, evidence_text: str,
                  seen_limitations: list[set[str]],
                  evidence_records: list[str] | None = None) -> dict:
    category = span["category"]
    match = best_evidence_match(sentence, evidence_text, evidence_records)
    limitation_sentence = has_any(LIMITATION_CUES, sentence)
    unverified = has_any(UNVERIFIED_CUES, sentence)
    future = has_any(FUTURE_CUES, sentence)
    specific_scope = bool(re.search(
        r"\b(?:under|only if|only when|in (?:this|the) (?:setting|population|cohort|sample)|"
        r"for (?:samples|patients|adults)|tested conditions)\b|在.*条件下|仅当|适用于",
        sentence, re.IGNORECASE))
    tokens = content_tokens(sentence)
    repeated = _is_repeated_limitation(tokens, seen_limitations)
    protected = protected_result_or_boundary(sentence)

    # These two local rewrites do not erase the proposition and can therefore
    # be applied even when the same sentence also reports a negative result.
    if category in ("empty_framing", "empty_framing_zh"):
        return _verdict("redundant", "empty framing adds no proposition", "", "low")
    if category == "double_hedge":
        return _verdict("redundant", "two modals on one claim; one suffices", collapse_hedge(span["text"]), "low")

    # Safety precedes boilerplate removal.  In particular, a sentence such as
    # "No significant effect was detected, so caution is needed" is not a
    # disposable generic-caution sentence: it still carries the negative result.
    if category == "repeated_limitation" and repeated:
        # A genuinely repeated proposition is removable even if its wording
        # contains a design cue; the first, material-bearing statement remains.
        return _verdict("redundant", "same limitation already stated earlier", "", "low", match)
    if protected:
        return _verdict("necessary", "negative result or design boundary; retained", span["text"], "low", match)
    if category == "repeated_limitation":
        return _verdict("needs_review", "possible repeated limitation; retained", span["text"], "high", match)
    # Unknown/unclear statements can be genuine scientific uncertainty.  They
    # are not "unverified defects" merely because the manuscript says unknown.
    # Adjacent generic caution/future-work clauses remain eligible for a local
    # cleanup below, while all other uncertain propositions are retained.
    if unverified and category not in (
            "generic_caution", "generic_caution_zh",
            "generic_future_work", "generic_future_work_zh"):
        return _verdict("necessary", "genuine unresolved uncertainty; retained", span["text"], "low", match)
    if category == "resource_disclaimer":
        resource = has_any(RESOURCE_LIMITATION_CUES, sentence)
        if match["supported"] and (resource or limitation_sentence):
            return _verdict("necessary", "reported resource/design constraint is supported by the materials",
                            span["text"], "low", match)
        return _verdict("needs_review", "resource statement lacks a safe evidence match; retained",
                        span["text"], "high", match)
    if category == "overgeneralized":
        # There is no generally valid textual replacement for none/all.  Scope
        # must come from the study, so an automatic "the tested" substitution
        # is unsafe; preserve the source and ask the author to narrow it.
        return _verdict("needs_review", "universal claim requires an explicit, material-supported scope",
                        span["text"], "high", match)
    if category == "opinion_hedge":
        return _verdict("redundant", "generic opinion framing adds no proposition", "", "medium")
    if category == "vague_qualifier":
        if specific_scope:
            return _verdict("necessary", "qualifier is tied to a specific scope condition", span["text"], "low")
        return _verdict("redundant", "vague qualifier without a measurable referent", "", "medium")
    if category in ("unsourced_alternative", "generic_caution", "generic_caution_zh"):
        if match["supported"] and (limitation_sentence or match["score"] >= 0.30):
            return _verdict("necessary", "matches a limitation recorded in the materials", span["text"], "low",
                            match)
        return _verdict("redundant", "alternative explanation is not recorded in the materials", "", "medium",
                        match)
    if category in ("generic_future_work", "generic_future_work_zh"):
        if match["supported"] and future:
            return _verdict("necessary", "specific gap is recorded in the materials", span["text"], "low", match)
        return _verdict("redundant", "generic future-work boilerplate without a specified gap", "", "medium",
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
    out = out.replace("可能会", "可能").replace("或许可能", "可能")
    return out


def _terminal_punctuation_start(sentence: str) -> int:
    match = re.search(r"[.!?。！？](?:[\"'”’）】\]]*)\s*$", sentence)
    return match.start() if match else len(sentence)


def _substantive_remainder(text: str) -> bool:
    """Reject a purpose fragment as the only remainder of clause deletion."""
    stripped = (text or "").strip(" \t\r\n,，;；:：.!?。！？")
    if not stripped or re.match(r"^(?:to\b|以(?:便|求)?|用于|为了)", stripped, re.IGNORECASE):
        return False
    return bool(content_tokens(stripped) or re.search(r"[A-Za-z\u4e00-\u9fff]", stripped))


def _boilerplate_clause_range(sentence: str, issue: dict) -> tuple[int, int] | None:
    """Return an isolated clause range, or ``None`` for whole-sentence removal.

    Historically every generic-caution/future-work match removed its complete
    sentence.  That was safe only when the sentence contained no other claim.
    This helper recognizes explicit clause boundaries and preserves the other
    proposition.  If no reliable boundary exists, the caller retains the old
    whole-sentence behaviour for standalone boilerplate.
    """
    start, end = issue["span_start"], issue["span_end"]
    prefix, suffix = sentence[:start], sentence[end:]
    terminal = _terminal_punctuation_start(sentence)

    # Boilerplate in a trailing clause: keep the preceding finding/condition
    # and the original terminal punctuation.
    trailing_patterns = [
        r"(?:;|；)\s*$",
        r",\s*(?:but|yet|and|or|so|although|though|while|because|since)\b[^,;；]*$",
        r"\b(?:and|but|yet|so|although|though|because|since|while)\b[^.;!?。！？]*$",
        r"，\s*(?:但|但是|然而|不过|而|并且|和|同时|因为|所以)[^，；]*$",
    ]
    for pattern in trailing_patterns:
        match = re.search(pattern, prefix, re.IGNORECASE)
        if match and _substantive_remainder(prefix[:match.start()]):
            return match.start(), terminal

    # A comma without an explicit conjunction is safe to isolate only when the
    # leading clause itself carries a finding, uncertainty or study boundary.
    comma = re.search(r"[,，]\s*$", prefix)
    if (comma and _substantive_remainder(prefix[:comma.start()])
            and (has_any(FINDING_CUES, prefix) or has_any(UNVERIFIED_CUES, prefix)
                 or protected_result_or_boundary(prefix))):
        return comma.start(), terminal

    # Boilerplate in a leading clause: remove the clause and its connector,
    # leaving the substantive following clause.  Purpose-only tails such as
    # "to validate ..." are explicitly not treated as findings.
    leading_match = re.match(r"^[,，]\s*(?:(?:but|yet|and|or|although|though|while|because|since)\b\s*|(?:但|但是|然而|不过|而|并且|和|同时|因为|所以)\s*)?", suffix, re.IGNORECASE)
    if leading_match and (not prefix.strip()
                          or re.fullmatch(r"(?:although|though|while|because|since|尽管|虽然|由于)\s*", prefix.strip(), re.IGNORECASE)):
        remainder = suffix[leading_match.end():]
        if _substantive_remainder(remainder):
            return 0, end + leading_match.end()

    # The detector may stop before an object/purpose fragment ("to the
    # decline" or "以验证机制").  If the boilerplate occupies the leading
    # clause, include that residue through the first explicit clause boundary.
    leading_with_residue = re.match(
        r"^[^,，;；]*[,，]\s*(?:(?:but|yet|and|or|although|though|while|because|since)\b\s*|"
        r"(?:但|但是|然而|不过|而|并且|和|同时|因为|所以)\s*)?",
        suffix, re.IGNORECASE)
    if leading_with_residue and (not prefix.strip()
                                 or re.fullmatch(r"(?:although|though|while|because|since|尽管|虽然|由于)\s*", prefix.strip(), re.IGNORECASE)):
        remainder = suffix[leading_with_residue.end():]
        if _substantive_remainder(remainder):
            return 0, end + leading_with_residue.end()

    return None


def apply_issues(paragraph_text: str, issues: list[dict]) -> str:
    """Apply decided edits to one sentence/paragraph without silent fallback deletion.

    With no actionable issue the input is returned byte-for-byte.  Sentence-level
    boilerplate is removed as a whole, which avoids fragments such as "To
    validate ..." after deleting only "Further research is needed".
    """
    actionable = []
    for issue in issues:
        action = issue.get("action")
        if action is not None:
            if action not in ("remove", "rewrite", "remove_unverified"):
                continue
        elif issue.get("kind") not in ("redundant", "overgeneralized"):
            continue
        if issue["span_start"] < 0 or issue["span_end"] > len(paragraph_text):
            continue
        actionable.append(issue)
    if not actionable:
        return paragraph_text

    whole_sentence_categories = {
        "unsourced_alternative", "unsourced_alternative_zh", "generic_caution",
        "generic_caution_zh", "generic_future_work", "generic_future_work_zh",
        "repeated_limitation",
    }
    edits = []
    for issue in actionable:
        action = issue.get("action") or "remove"
        if action == "remove_unverified":
            return ""
        if action == "remove" and issue.get("category") in whole_sentence_categories:
            if issue.get("category") == "repeated_limitation":
                return ""
            clause_range = _boilerplate_clause_range(paragraph_text, issue)
            if clause_range is None:
                return ""
            edits.append((clause_range[0], clause_range[1], ""))
            continue
        replacement = issue.get("replacement", "")
        edits.append((issue["span_start"], issue["span_end"], replacement))

    # Expanded clause ranges can contain another local defensive span.  Apply
    # only non-overlapping edits, preferring the widest explicitly authorized
    # clause so reverse offset patching can never corrupt the source.
    selected = []
    for edit in sorted(edits, key=lambda item: item[1] - item[0], reverse=True):
        start, end, _ = edit
        if any(start < other_end and other_start < end
               for other_start, other_end, _ in selected):
            continue
        selected.append(edit)
    out = paragraph_text
    for start, end, repl in sorted(selected, key=lambda x: x[0], reverse=True):
        out = out[:start] + repl + out[end:]
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"[ \t]+([,.;:!?，。；：！？])", r"\1", out)
    out = re.sub(r"\([ \t]*\)", "", out)
    out = out.strip()
    # Removing "It is important to note" often leaves a leading "that".
    out = re.sub(r"^(?:that|which)(?:\s+|(?=[.!?。！？]))", "", out, flags=re.IGNORECASE)
    out = re.sub(r"^[,，;；:：]\s*", "", out)
    if out and out[0].islower():
        out = out[0].upper() + out[1:]
    # An explicitly removed framing/opinion phrase can leave punctuation only.
    # This is not a token-count fallback: substantive one-token/Chinese text is
    # never discarded here.
    if out and not re.search(r"[\w\u4e00-\u9fff]", out, flags=re.UNICODE):
        return ""
    return out


def apply_issues_to_paragraph(paragraph: str, issues: list[dict]) -> str:
    """Patch changed sentences while preserving every other source byte."""
    replacements = []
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
        if cleaned != sentence:
            replacements.append((start, end, cleaned))
    out = paragraph
    for start, end, cleaned in sorted(replacements, key=lambda item: item[0], reverse=True):
        out = out[:start] + cleaned + out[end:]
    return out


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
