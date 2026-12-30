#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Fidelity checks and per-target checklist rows for the rewriting Skill.

Pure functions only: nothing here rewrites text or writes files.  ``run.py``
calls :func:`check_target` and :func:`build_checklist_row` for every target,
``validate.py`` re-runs :func:`check_target` independently on each checklist
row, and ``selftest.py`` exercises the failure cases with synthetic strings.

Protected groups (aligned with the public rubric):
  numbers / citations / quotes / terms   facts, data, attribution, terminology
  negation / hedges / claim_strength     negation scope and claim strength
  causal / conditions / boundary         evidence relation and scope
  research_status                        plan / example / observation / explanation

A group is ``kept`` when the token multiset is unchanged, ``expected`` when a
loss is fully explained by an edit recorded in the feature ledger, ``review``
when a human must look, and ``error`` when a protected item was lost or a
stronger claim was introduced.
"""

from __future__ import annotations

import difflib
import re

import core
import features

# ---------------------------------------------------------------------------
# lexicons
# ---------------------------------------------------------------------------

QUOTE_RE = re.compile(r"[“\"「][^”\"」\n]{2,240}[”\"」]")
ACRONYM_RE = re.compile(r"\b[A-Z][A-Z0-9]{1,}(?:[-/][A-Z0-9]+)*\b")

NEG_RE = re.compile(
    r"\b(?:not|no|never|without|cannot|can't|neither|nor|none|nothing)\b|"
    r"不|未|无|没有|并非|而非|不能|无法|不得",
    re.IGNORECASE,
)
STRONG_VERBS = [
    "demonstrates", "demonstrate", "proves", "prove", "confirms", "confirm",
    "establishes", "establish", "shows that", "show that", "confirms that",
    "causes", "cause", "caused", "证明", "证实", "导致", "确定了",
]
STRONG_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(v) for v in sorted(STRONG_VERBS, key=len, reverse=True)) + r")\b|"
    r"证明|证实|导致",
    re.IGNORECASE,
)
CAUSAL_RE = re.compile(
    r"\b(?:causes?|caused|causing|leads? to|led to|results? in|resulted in|"
    r"due to|because of|drives?|drove|induced|attributable to|accounts? for)\b|"
    r"导致|引起|造成|归因于|因为|由于",
    re.IGNORECASE,
)
PLAN_RE = re.compile(
    r"\b(?:will|would|plans?|planned|intends?|intended|aims?|aimed|proposes?|proposed|"
    r"is expected to|are expected to|expected to|to be (?:tested|validated|verified|frozen|"
    r"confirmed|evaluated)|pending|forthcoming|later work|next phase)\b|"
    r"拟|计划|打算|将要|待(?:验证|测试|冻结|确认|评估)|下一步|后续(?:将|工作)",
    re.IGNORECASE,
)
EXAMPLE_RE = re.compile(
    r"\b(?:for example|for instance|e\.g\.|such as|suppose|assume|hypothetical|"
    r"illustrative|toy example|constructed example|example sentence|illustration)\b|"
    r"例如|比如|假设|示例|构造(?:的)?例|假设例",
    re.IGNORECASE,
)
OBSERVED_RE = re.compile(
    r"\b(?:observed|measured|recorded|we found|found that|results? show|data show|"
    r"was found|were found|showed|revealed)\b|观测|测得|记录|发现|结果表明|数据显示",
    re.IGNORECASE,
)
EXPLANATION_RE = re.compile(
    r"\b(?:may (?:reflect|indicate|suggest|be due to|arise from)|could (?:reflect|indicate|suggest)|"
    r"is likely due to|we interpret|attributed to|consistent with|explained by)\b|"
    r"可能(?:反映|说明|表明|源于|由于)|解释|归因|与.{0,6}一致",
    re.IGNORECASE,
)
CONDITION_RE = re.compile(
    r"\b(?:only if|only when|unless|provided that|if|when|under (?:the )?"
    r"(?:condition|conditions|tested|controlled|these)|for (?:samples|patients|adults|participants|"
    r"cohorts)|in (?:this|the) (?:setting|population|cohort))\b|"
    r"仅当|只有|除非|在.{0,12}条件下|适用于|当.{0,8}时",
    re.IGNORECASE,
)
BOUNDARY_RE = re.compile(
    r"\b(?:in this study|in the present study|under the tested conditions|within the scope|"
    r"we do not claim|not generalize|limited to|limited by|small sample|single[- ](?:site|center|"
    r"centre|case)|remains? (?:unclear|open|to be)|further (?:work|studies|research))\b|"
    r"在本研究|本研究(?:范围|中)|有待|尚不清楚|不外推|不能外推|仅限|局限",
    re.IGNORECASE,
)

GROUP_LABELS = [
    ("numbers", "数字/单位"),
    ("citations", "引文编号/归属"),
    ("quotes", "引语原文"),
    ("terms", "术语/缩写"),
    ("negation", "否定与范围"),
    ("hedges", "限定语/情态"),
    ("claim_strength", "论断强度"),
    ("causal", "因果表述"),
    ("conditions", "条件/适用对象"),
    ("boundary", "外推边界/局限"),
    ("research_status", "研究状态(计划/示例/观测/解释)"),
]


def _norm_tokens(items: list[str]) -> list[str]:
    out = []
    for item in items:
        t = re.sub(r"\s+", " ", item).strip().lower()
        if t:
            out.append(t)
    return out


def _tokens(text: str, regex: re.Pattern) -> list[str]:
    return _norm_tokens([m.group(0) for m in regex.finditer(text or "")])


def _diff_ms(before: list[str], after: list[str]) -> tuple[list[str], list[str]]:
    """Multiset difference: (lost, added) as sorted unique tokens."""
    b, a = {}, {}
    for t in before:
        b[t] = b.get(t, 0) + 1
    for t in after:
        a[t] = a.get(t, 0) + 1
    lost = sorted(k for k in b if b[k] > a.get(k, 0))
    added = sorted(k for k in a if a[k] > b.get(k, 0))
    return lost, added


def count_negation(text: str) -> int:
    return len(NEG_RE.findall(text or ""))


def count_hedges(text: str) -> int:
    return len(features.HEDGE_RE.findall(text or ""))


def extract_quotes(text: str) -> list[str]:
    return [m.group(0) for m in QUOTE_RE.finditer(text or "")]


def extract_acronyms(text: str) -> list[str]:
    return [m.group(0) for m in ACRONYM_RE.finditer(text or "")
            if m.group(0) not in {"A", "I", "E"}]


def protected(text: str) -> dict:
    """All protected token lists of one passage, for reports and diffing."""
    status = {
        "plan": _tokens(text, PLAN_RE),
        "example": _tokens(text, EXAMPLE_RE),
        "observed": _tokens(text, OBSERVED_RE),
        "explanation": _tokens(text, EXPLANATION_RE),
    }
    return {
        "numbers": core.extract_numbers(text),
        "citations": core.extract_citations(text),
        "quotes": extract_quotes(text),
        "terms": extract_acronyms(text),
        "negation": _tokens(text, NEG_RE),
        "hedges": _norm_tokens([m.group(0) for m in features.HEDGE_RE.finditer(text or "")]),
        "claim_strength": _tokens(text, STRONG_RE),
        "causal": _tokens(text, CAUSAL_RE),
        "conditions": _tokens(text, CONDITION_RE),
        "boundary": _tokens(text, BOUNDARY_RE),
        "research_status": status,
    }


def _status_tokens(text: str, key: str) -> list[str]:
    return protected(text)["research_status"][key]


# ---------------------------------------------------------------------------
# expected deltas from the feature ledger
# ---------------------------------------------------------------------------

def expected_deltas(actions: list[dict]) -> dict:
    """Losses that the recorded edits intend to make (hedges, negation)."""
    exp = {"negation_drop": 0, "hedge_drop": 0, "hedge_add": 0}
    for act in actions or []:
        if act.get("action") not in ("rewrite", "delete", "delete_sentence"):
            continue
        if act.get("action") == "delete_sentence":
            before = (act.get("feature") or {}).get("sentence_text", "")
            after = ""
        else:
            before = act.get("before", "") or ""
            after = act.get("replacement", "") or ""
        exp["negation_drop"] += max(0, count_negation(before) - count_negation(after))
        delta_h = count_hedges(before) - count_hedges(after)
        exp["hedge_drop"] += max(0, delta_h)
        exp["hedge_add"] += max(0, -delta_h)
    return exp


# ---------------------------------------------------------------------------
# per-target fidelity check
# ---------------------------------------------------------------------------

def check_target(before: str, after: str, target_id: str = "",
                 expected: dict | None = None) -> dict:
    """Compare protected elements of one passage before and after rewriting."""
    expected = expected or {}
    pb, pa = protected(before), protected(after)
    items: list[dict] = []
    errors: list[str] = []
    review: list[str] = []

    def item(group: str, label: str, status: str, lost=None, added=None,
             before=None, after=None, note: str = "") -> None:
        row = {"group": group, "label": label, "status": status,
               "lost": lost or [], "added": added or [],
               "before": before, "after": after}
        if note:
            row["note"] = note
        items.append(row)
        if status == "error":
            errors.append(f"{label}: {note or ('lost=' + str(lost) + ' added=' + str(added))}")
        elif status == "review":
            review.append(f"{label}: {note or ('lost=' + str(lost) + ' added=' + str(added))}")

    # exact-preservation groups
    for group, label in (("numbers", "数字/单位"), ("citations", "引文编号/归属"),
                         ("quotes", "引语原文"), ("terms", "术语/缩写")):
        lost, added = _diff_ms(pb[group], pa[group])
        counts = {"before": len(pb[group]), "after": len(pa[group])}
        if lost or added:
            item(group, label, "error", lost, added, **counts,
                 note="protected item changed")
        else:
            item(group, label, "kept", **counts)

    # negation
    lost, added = _diff_ms(pb["negation"], pa["negation"])
    if added:
        item("negation", "否定与范围", "error", lost, added,
             before=len(pb["negation"]), after=len(pa["negation"]),
             note="negation added; claim direction may be reversed")
    elif len(pa["negation"]) < len(pb["negation"]):
        drop = len(pb["negation"]) - len(pa["negation"])
        allowed = int(expected.get("negation_drop", 0))
        if drop <= allowed:
            item("negation", "否定与范围", "expected", lost, added,
                 before=len(pb["negation"]), after=len(pa["negation"]),
                 note=f"negation drop {drop} explained by a recorded contrast rewrite")
        else:
            item("negation", "否定与范围", "review", lost, added,
                 before=len(pb["negation"]), after=len(pa["negation"]),
                 note=f"negation drop {drop} exceeds recorded rewrites ({allowed})")
    else:
        item("negation", "否定与范围", "kept", before=len(pb["negation"]),
             after=len(pa["negation"]))

    # hedges / modality
    lost, added = _diff_ms(pb["hedges"], pa["hedges"])
    b_h, a_h = len(pb["hedges"]), len(pa["hedges"])
    if added and len(added) > int(expected.get("hedge_add", 0)):
        item("hedges", "限定语/情态", "review", lost, added, before=b_h, after=a_h,
             note="modality added; may weaken the original claim")
    elif b_h > a_h:
        drop = b_h - a_h
        allowed = int(expected.get("hedge_drop", 0))
        if drop <= allowed:
            item("hedges", "限定语/情态", "expected", lost, added, before=b_h, after=a_h,
                 note=f"hedge drop {drop} explained by a recorded double-hedge rewrite")
        else:
            item("hedges", "限定语/情态", "review", lost, added, before=b_h, after=a_h,
                 note=f"hedge drop {drop} exceeds recorded rewrites ({allowed})")
    else:
        item("hedges", "限定语/情态", "kept", before=b_h, after=a_h)

    # claim strength
    lost, added = _diff_ms(pb["claim_strength"], pa["claim_strength"])
    if added:
        item("claim_strength", "论断强度", "error", lost, added,
             before=len(pb["claim_strength"]), after=len(pa["claim_strength"]),
             note="stronger claim verb introduced")
    elif lost:
        item("claim_strength", "论断强度", "review", lost, added,
             before=len(pb["claim_strength"]), after=len(pa["claim_strength"]),
             note="strong claim verb removed; confirm claim strength")
    else:
        item("claim_strength", "论断强度", "kept",
             before=len(pb["claim_strength"]), after=len(pa["claim_strength"]))

    # causal wording
    lost, added = _diff_ms(pb["causal"], pa["causal"])
    if added:
        item("causal", "因果表述", "error", lost, added,
             before=len(pb["causal"]), after=len(pa["causal"]),
             note="causal wording introduced for a non-causal statement")
    elif lost:
        item("causal", "因果表述", "review", lost, added,
             before=len(pb["causal"]), after=len(pa["causal"]),
             note="causal wording removed; confirm the relation is still stated")
    else:
        item("causal", "因果表述", "kept", before=len(pb["causal"]), after=len(pa["causal"]))

    # conditions
    lost, added = _diff_ms(pb["conditions"], pa["conditions"])
    if lost:
        item("conditions", "条件/适用对象", "error", lost, added,
             before=len(pb["conditions"]), after=len(pa["conditions"]),
             note="condition or applicability scope removed")
    elif added:
        item("conditions", "条件/适用对象", "review", lost, added,
             before=len(pb["conditions"]), after=len(pa["conditions"]),
             note="condition wording added; confirm it comes from the source")
    else:
        item("conditions", "条件/适用对象", "kept",
             before=len(pb["conditions"]), after=len(pa["conditions"]))

    # boundary / limitation
    lost, added = _diff_ms(pb["boundary"], pa["boundary"])
    if lost:
        item("boundary", "外推边界/局限", "error", lost, added,
             before=len(pb["boundary"]), after=len(pa["boundary"]),
             note="scope boundary or limitation removed")
    elif added:
        item("boundary", "外推边界/局限", "review", lost, added,
             before=len(pb["boundary"]), after=len(pa["boundary"]),
             note="boundary wording added; confirm it comes from the source")
    else:
        item("boundary", "外推边界/局限", "kept",
             before=len(pb["boundary"]), after=len(pa["boundary"]))

    # research status: plan / example / observation / explanation
    sb, sa = pb["research_status"], pa["research_status"]
    status_errors, status_review = [], []
    for key, label in (("plan", "计划/未开展"), ("example", "构造示例/假设")):
        lost_k, added_k = _diff_ms(sb[key], sa[key])
        if lost_k:
            status_errors.append(f"{label} marker removed: {lost_k}")
        elif added_k:
            status_review.append(f"{label} marker added: {added_k}")
    lost_o, added_o = _diff_ms(sb["observed"], sa["observed"])
    if added_o and not sb["plan"]:
        status_errors.append(f"completed-research wording introduced: {added_o}")
    elif lost_o:
        status_review.append(f"observation marker removed: {lost_o}")
    lost_e, added_e = _diff_ms(sb["explanation"], sa["explanation"])
    if lost_e:
        status_review.append(f"explanation marker removed: {lost_e}")
    elif added_e:
        status_review.append(f"explanation marker added: {added_e}")
    if status_errors:
        item("research_status", "研究状态(计划/示例/观测/解释)", "error",
             note="; ".join(status_errors))
    elif status_review:
        item("research_status", "研究状态(计划/示例/观测/解释)", "review",
             note="; ".join(status_review))
    else:
        item("research_status", "研究状态(计划/示例/观测/解释)", "kept")

    return {"target_id": target_id, "ok": not errors and not review, "errors": errors,
            "review": review, "items": items,
            "status": "error" if errors else ("review" if review else "ok")}


# ---------------------------------------------------------------------------
# sentence-level before/after comparison
# ---------------------------------------------------------------------------

def _sentence_reason(original: str, actions: list[dict]) -> str:
    reasons = []
    for act in actions or []:
        sent = (act.get("feature") or {}).get("sentence_text", "") or act.get("sentence_before", "")
        if not sent:
            continue
        if sent.strip() == original.strip() or (
                difflib.SequenceMatcher(None, sent, original).ratio() >= 0.72):
            r = act.get("rationale") or act.get("action") or ""
            if r and r not in reasons:
                reasons.append(r)
    return "; ".join(reasons)


def sentence_comparison(before: str, after: str, actions: list[dict] | None = None,
                        target_id: str = "") -> list[dict]:
    """Align sentences of a target before/after into original/revised/reason rows."""
    sb = [s for _, _, s in core.split_sentences(before or "")]
    sa = [s for _, _, s in core.split_sentences(after or "")]
    matcher = difflib.SequenceMatcher(None, [s.strip() for s in sb], [s.strip() for s in sa])
    rows: list[dict] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for s in sb[i1:i2]:
                rows.append({"index": len(rows) + 1, "action": "kept",
                             "original": s, "revised": s, "reason": "句意与措辞未改"})
        elif tag == "delete":
            for s in sb[i1:i2]:
                rows.append({"index": len(rows) + 1, "action": "deleted",
                             "original": s, "revised": "",
                             "reason": _sentence_reason(s, actions) or "删去无命题空句"})
        elif tag == "insert":
            for s in sa[j1:j2]:
                rows.append({"index": len(rows) + 1, "action": "added",
                             "original": "", "revised": s,
                             "reason": "由相邻句拆分或合并得到"})
        else:  # replace: pair by similarity, leftovers are delete/insert
            b_left = list(sb[i1:i2])
            a_left = list(sa[j1:j2])
            pairs = []
            for b in b_left:
                best, best_score = None, 0.0
                for a in a_left:
                    score = difflib.SequenceMatcher(None, b, a).ratio()
                    if score > best_score:
                        best, best_score = a, score
                if best is not None and best_score >= 0.35:
                    pairs.append((b, best))
                    a_left.remove(best)
            paired_b = {b for b, _ in pairs}
            for b, a in pairs:
                rows.append({"index": len(rows) + 1, "action": "revised",
                             "original": b, "revised": a,
                             "reason": _sentence_reason(b, actions) or "句内重组/压缩"})
            for b in b_left:
                if b not in paired_b:
                    rows.append({"index": len(rows) + 1, "action": "merged_or_deleted",
                                 "original": b, "revised": "",
                                 "reason": _sentence_reason(b, actions) or "并入相邻句或删去重复"})
            for a in a_left:
                rows.append({"index": len(rows) + 1, "action": "added",
                             "original": "", "revised": a,
                             "reason": "合并或拆分产生的新句"})
    for row in rows:
        row["target_id"] = target_id
    return rows


# ---------------------------------------------------------------------------
# statistics and checklist rows
# ---------------------------------------------------------------------------

def stats(before: str, after: str) -> dict:
    """Before/after length, similarity and AI-feature counts."""
    mb, ma = core.length_metrics(before), core.length_metrics(after)
    fb = features.detect([core.Paragraph(pid="before", doc_id="stats", index=1, text=before)])
    fa = features.detect([core.Paragraph(pid="after", doc_id="stats", index=1, text=after)])
    cb = {}
    for f in fb:
        cb[f["type"]] = cb.get(f["type"], 0) + 1
    ca = {}
    for f in fa:
        ca[f["type"]] = ca.get(f["type"], 0) + 1
    return {
        "characters_before": mb["characters"],
        "characters_after": ma["characters"],
        "char_delta": ma["characters"] - mb["characters"],
        "words_or_cjk_before": mb["words_or_cjk"],
        "words_or_cjk_after": ma["words_or_cjk"],
        "sentences_before": mb["sentences"],
        "sentences_after": ma["sentences"],
        "similarity": core.similarity(before or "", after or ""),
        "features_before": cb,
        "features_after": ca,
        "features_before_total": len(fb),
        "features_after_total": len(fa),
        "features_removed": len(fb) - len(fa),
    }


def build_checklist_row(target: dict, revised: str, actions: list[dict],
                        check: dict) -> dict:
    """One row of the fidelity checklist (保真核对表) for a target passage."""
    original = target["text"]
    unchanged = original.strip() == (revised or "").strip()
    action_names = [a.get("action", "") for a in actions]
    if check["errors"]:
        status = "error"
    elif any(a == "flag" for a in action_names):
        status = "flagged"
    elif check["review"]:
        status = "needs_review"
    elif target.get("locked"):
        status = "locked"
    elif unchanged:
        status = "unchanged"
    else:
        status = "ok"
    reasons = []
    for a in actions:
        if a.get("action") in ("rewrite", "delete", "delete_sentence"):
            r = a.get("rationale", "")
            if r and r not in reasons:
                reasons.append(r)
    return {
        "target_id": target["id"],
        "paragraph_id": target.get("paragraph_id", ""),
        "highlight": target.get("highlights", []),
        "original": original,
        "revised": revised,
        "changed": not unchanged,
        "status": status,
        "actions": action_names,
        "change_reasons": reasons,
        "checks": {i["group"]: i["status"] for i in check["items"]},
        "check_items": check["items"],
        "pending_review": check["review"],
        "errors": check["errors"],
        "char_delta": len(revised or "") - len(original),
    }


def render_replacements_md(rows: list[dict]) -> str:
    lines = ["# 逐段替换稿（可直接替换原文对应段落）", ""]
    for row in rows:
        lines += [f"## {row['target_id']}", "",
                  f"- 状态: {row['status']}",
                  "", "**原文**", "", row["original"], "",
                  "**改后**", "", row["revised"] or "（整句删去，无替换文本）", ""]
        if row.get("change_reasons"):
            lines += ["**改动理由**", ""]
            for reason in row["change_reasons"]:
                lines.append(f"- {reason}")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_sentence_changes_md(rows: list[dict]) -> str:
    lines = ["# 逐句改动对照", "",
             "| 目标 | # | 动作 | 原文 | 改后 | 改动理由 |",
             "|---|---|---|---|---|---|"]
    for row in rows:
        cells = [row.get("target_id", ""), str(row.get("index", "")), row.get("action", ""),
                 row.get("original", ""), row.get("revised", ""), row.get("reason", "")]
        cells = [str(c).replace("|", "\\|").replace("\n", " ") for c in cells]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines).rstrip() + "\n"


def render_checklist_md(rows: list[dict]) -> str:
    headers = ["目标", "状态", "数字", "引文", "引语", "术语", "否定", "限定", "强度",
               "条件", "边界", "研究状态", "待复核"]
    short = {"kept": "保", "expected": "改(已解释)", "review": "复核", "error": "错"}
    lines = ["# 保真核对表", "",
             "| 目标 | 状态 | 原文（节选） | 改后（节选） | "
             + " | ".join(headers[2:]) + " |",
             "|" + "---|" * (4 + len(headers[2:]))]
    for row in rows:
        chk = row.get("checks", {})
        cells = [row["target_id"], row["status"],
                 core.truncate(row["original"], 70), core.truncate(row["revised"], 70),
                 short.get(chk.get("numbers", ""), chk.get("numbers", "-")),
                 short.get(chk.get("citations", ""), chk.get("citations", "-")),
                 short.get(chk.get("quotes", ""), chk.get("quotes", "-")),
                 short.get(chk.get("terms", ""), chk.get("terms", "-")),
                 short.get(chk.get("negation", ""), chk.get("negation", "-")),
                 short.get(chk.get("hedges", ""), chk.get("hedges", "-")),
                 short.get(chk.get("claim_strength", ""), chk.get("claim_strength", "-")),
                 short.get(chk.get("conditions", ""), chk.get("conditions", "-")),
                 short.get(chk.get("boundary", ""), chk.get("boundary", "-")),
                 short.get(chk.get("research_status", ""), chk.get("research_status", "-")),
                 "; ".join(row.get("pending_review", [])) or "-"]
        cells = [str(c).replace("|", "\\|").replace("\n", " ") for c in cells]
        lines.append("| " + " | ".join(cells) + " |")
    lines += ["", "状态说明: ok=改后通过；unchanged=未改动；locked=锁定未改；"
                   "flagged=需作者裁定；needs_review=有复核项；error=保真检查失败。"]
    return "\n".join(lines).rstrip() + "\n"
