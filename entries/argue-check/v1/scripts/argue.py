#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Claim-evidence, aim-coverage and bounded consistency helpers.

This module is deliberately conservative: a lexical match is recorded as a
candidate link, not as proof of semantic entailment.  Confirmed contradictions
need a shared topic plus an explicit number, direction or statistical conflict.
"""

from __future__ import annotations

import re

OUTCOMES = (
    "soil organic carbon", "soil carbon", "dissolved organic carbon",
    "soil degradation", "degradation", "leaching", "respiration", "soc",
)

LANTERN_GUARD = re.compile(
    r"^\s*(?:if|when|assuming|suppose|supposing)\b|"
    r"\bhypothetical\b|\bfor illustration\b|\bscenario\b|\btoy example\b|"
    r"假设|假定|情景|示例中", re.I)
ATTRIBUTION = re.compile(
    r"^\s*(?:previous|prior|earlier|other|published)\s+(?:studies|work|research|"
    r"reports?|trials?|evidence)\b|"
    r"\b(?:previous|prior|earlier|other|published)\s+(?:studies|research|reports?|"
    r"trials?)\s+(?:have|has|show|shows|suggest|suggests|report|reports|found|"
    r"demonstrated|indicate|indicates)\b|"
    r"\baccording to\b|\bresearchers?\s+(?:have|reported|found)\b|"
    r"\bliterature\s+(?:suggests|shows|reports|indicates)\b|"
    r"已有研究|先前研究|既往研究|文献(?:报道|显示)", re.I)
OWN_WORK = re.compile(
    r"\b(?:this|our|the present)\s+(?:study|work|trial|analysis|paper|experiment)\b|"
    r"\bwe\b|本研究|本文|我们", re.I)

UNIVERSAL = re.compile(
    r"\ball\b|\bevery\b|\balways\b|\buniversal\b|\bregardless\b|"
    r"\bany\s+(?:soil|site|case|patient|participant|setting|population|condition|"
    r"species|dataset|environment|region|country|year|season|model|drug|method)\b|"
    r"所有|全部|任何|普遍|始终", re.I)
CERTAINTY = re.compile(
    r"\bprove(?:s|d|n)?\b|\bdemonstrat(?:e|es|ed|ing)\b|\bestablish(?:es|ed|ing)?\b|"
    r"\bconfirm(?:s|ed|ing)?\b|\bguarantee(?:s|d)?\b|\bconclusively\b|"
    r"证明|证实|确定", re.I)
POLICY = re.compile(
    r"\bshould\b|\bmust\b|\brecommend(?:s|ed|ing)?\b|\bpolicy\b|\bapply\b|"
    r"应当|必须|建议|推广", re.I)
CAUSAL = re.compile(
    r"\bcaus(?:e|es|ed|ing|al)\b|\bdriv(?:e|es|ing|en)\b|\bleads?\s+to\b|"
    r"\bresults?\s+in\b|\battributable\s+to\b|\bresponsible\s+for\b|"
    r"\brevers(?:e|es|ed|ing)\b|导致|驱动|引起|使得|逆转", re.I)
LIMIT_CUE = re.compile(
    r"\bone (?:temperate )?(?:site|field|trial|location|centre|center|cohort)\b|"
    r"\bsingle[-\s](?:site|centre|center|trial|arm|cohort|institution)\b|"
    r"\bsubsoil\b|\bno significant change\b|\bn\s*=\s*[1-4]\b|"
    r"\blaboratory\b|\bpilot\b|\bexploratory\b|\bpost\s+hoc\b|\bsubgroup\b|"
    r"\bshort[-\s]term\b|\blimited sample\b|"
    r"单一|单中心|一个站点|底土|无显著|小样本|探索性|亚组", re.I)
MECHANISM = re.compile(
    r"mechanism|mediat(?:e|es|ed|ion)|pathway|isotope|tracer|"
    r"structural equation|mediation analysis|机制|中介|通路", re.I)

NULL_DIRECTION = re.compile(
    r"\bno\s+(?:significant\s+)?(?:effect|change|difference|association|"
    r"relationship|increase|decrease|reduction|improvement)\b|"
    r"\bdid\s+not\b|\bnot\s+(?:significantly\s+)?(?:change|affect|differ|"
    r"increase|decrease|reduce|improve|associate)\b|\bno\s+significant\b|"
    r"\bnull\b|无显著|没有显著|无变化|未显著|无差异|没有(?:明显)?(?:影响|变化|差异)", re.I)
POS_DIRECTION = re.compile(
    r"\bincreas(?:e|es|ed|ing)\b|\bhigher\b|\bgreater\b|\benhanc(?:e|es|ed|ing)\b|"
    r"\bimprov(?:e|es|ed|ing|ement)\b|\belevat(?:e|es|ed|ing)\b|"
    r"\brise\b|\brose\b|\bgrew\b|\bgain(?:s|ed)?\b|"
    r"增加|提高|升高|改善|增强|上升|增长", re.I)
NEG_DIRECTION = re.compile(
    r"\bdecreas(?:e|es|ed|ing)\b|\blower\b|\breduc(?:e|es|ed|ing|tion)\b|"
    r"\bdeclin(?:e|es|ed|ing)\b|\bdrop(?:s|ped)?\b|\bfell\b|\bfall(?:s|ing)?\b|"
    r"\bless\b|\bfewer\b|\bshrink(?:s|ing)?\b|\bdiminish(?:es|ed|ing)?\b|"
    r"降低|减少|下降|缩小|减弱", re.I)

STEM_MAP = {
    "increased": "increas", "increases": "increas", "increasing": "increas",
    "increase": "increas", "decreased": "decreas", "decreases": "decreas",
    "decreasing": "decreas", "decrease": "decreas", "reduced": "reduc",
    "reduces": "reduc", "reducing": "reduc", "reduction": "reduc",
    "reduce": "reduc", "improved": "improv", "improves": "improv",
    "improving": "improv", "improve": "improv", "improvement": "improv",
    "associated": "associ", "associate": "associ", "associates": "associ",
    "association": "associ", "measured": "measur", "measure": "measur",
    "measures": "measur", "measurement": "measur", "assessed": "assess",
    "assess": "assess", "assesses": "assess", "assessment": "assess",
    "reported": "report", "report": "report", "reports": "report",
    "reporting": "report", "demonstrated": "demonstr", "demonstrate": "demonstr",
    "demonstrates": "demonstr", "demonstration": "demonstr", "showed": "show",
    "shows": "show", "shown": "show", "found": "find", "finds": "find",
    "included": "includ", "include": "includ", "includes": "includ",
    "including": "includ", "observed": "observ", "observe": "observ",
    "observes": "observ", "observation": "observ", "remained": "remain",
    "remain": "remain", "remains": "remain", "participants": "particip",
    "participant": "particip", "patients": "patient", "studies": "study",
    "trials": "trial", "sites": "site", "samples": "sample",
    "significantly": "significant", "significant": "significant",
    "higher": "increas", "increase": "increas", "increases": "increas",
    "increased": "increas", "increasing": "increas", "rose": "increas",
    "rise": "increas", "grew": "increas", "gain": "increas", "gained": "increas",
    "lower": "decreas", "decrease": "decreas", "decreases": "decreas",
    "decreased": "decreas", "decreasing": "decreas", "decline": "decreas",
    "declined": "decreas", "drop": "decreas", "dropped": "decreas",
    "reduce": "decreas", "reduced": "decreas", "reduces": "decreas",
    "reducing": "decreas", "reduction": "decreas", "less": "decreas",
    "fewer": "decreas", "fell": "decreas", "fall": "decreas",
}

CONTENT_STOP = {
    "a", "an", "the", "and", "or", "but", "nor", "so", "yet", "for", "of", "to",
    "in", "on", "at", "by", "from", "as", "with", "without", "into", "onto",
    "over", "under", "between", "among", "through", "during", "before", "after",
    "above", "below", "up", "down", "out", "off", "again", "further", "once",
    "here", "there", "when", "where", "why", "how", "this", "that", "these",
    "those", "it", "its", "they", "them", "their", "he", "she", "his", "her",
    "we", "our", "us", "you", "your", "i", "me", "my", "who", "whom", "whose",
    "which", "what", "is", "are", "was", "were", "be", "been", "being", "am",
    "do", "does", "did", "doing", "have", "has", "had", "having", "can", "could",
    "may", "might", "shall", "should", "would", "will", "must", "not", "no",
    "than", "then", "also", "however", "therefore", "thus", "while", "whereas",
    "although", "though", "because", "since", "whether", "if", "only", "same",
    "such", "very", "just", "about", "approximately", "respectively", "both",
    "each", "few", "more", "most", "other", "some", "all", "any", "every",
    "study", "studies", "paper", "papers", "article", "articles", "research",
    "result", "results", "method", "methods", "approach", "approaches",
    "analysis", "analyses", "data", "finding", "findings", "conclusion",
    "conclusions", "objective", "objectives", "aim", "aims", "trial", "trials",
    "experiment", "experiments", "field", "site", "sites", "present", "here",
    "reported", "report", "reports", "show", "shows", "shown", "found", "find",
    "suggest", "suggests", "suggested", "indicate", "indicates", "indicated",
    "may", "might", "could", "possible", "potentially", "potential",
    "effect", "effects", "difference", "differences", "change", "changes",
    "compared", "comparison",
    "versus", "vs", "relative", "absolute", "mean", "total", "overall",
    "level", "levels", "group", "groups", "arm", "arms", "cohort", "cohorts",
    "patient", "patients", "participant", "participants", "subject", "subjects",
    "significant", "significantly", "statistical", "statistically",
    "respectively", "approximately", "about", "around", "nearly", "almost",
    "associated", "association", "related", "relationship",
}

LABEL_STOP = CONTENT_STOP | {
    "the", "a", "an", "of", "in", "on", "at", "by", "for", "to", "from", "with",
    "and", "or", "but", "is", "are", "was", "were", "be", "been", "being",
    "has", "have", "had", "do", "does", "did", "than", "compared", "versus",
    "vs", "relative", "absolute", "respectively", "approximately", "about",
    "around", "mean", "total", "overall", "higher", "lower", "greater", "less",
    "more", "increase", "increases", "increased", "increasing", "decrease",
    "decreases", "decreased", "decreasing", "reduction", "reduced", "reduce",
    "improvement", "improved", "improve", "change", "changes", "changed",
    "difference", "differences", "effect", "effects", "gain", "gains", "loss",
    "losses", "rise", "drop", "decline", "excess", "risk", "rate", "rates",
}

GENERIC_ACTION = {
    "increase", "increases", "increased", "increasing", "decrease", "decreases",
    "decreased", "decreasing", "reduction", "reduced", "reduce", "improvement",
    "improved", "improve", "change", "changes", "changed", "difference",
    "differences", "effect", "effects", "higher", "lower", "greater", "less",
    "more", "rise", "rose", "drop", "dropped", "decline", "declined", "gain",
    "gained", "loss", "lost", "excess", "increment", "increased",
}

CANONICAL_LABELS = {
    "soc": "soil organic carbon",
    "soil carbon": "soil organic carbon",
    "soil organic carbon": "soil organic carbon",
    "doc": "dissolved organic carbon",
    "dissolved organic carbon": "dissolved organic carbon",
    "co2": "carbon dioxide",
    "carbon dioxide": "carbon dioxide",
    "body mass index": "body mass index",
    "bmi": "body mass index",
    "blood pressure": "blood pressure",
    "systolic blood pressure": "systolic blood pressure",
    "sbp": "systolic blood pressure",
    "diastolic blood pressure": "diastolic blood pressure",
    "dbp": "diastolic blood pressure",
    "hba1c": "hba1c",
    "hemoglobin a1c": "hba1c",
    "glycated hemoglobin": "hba1c",
    "quality of life": "quality of life",
    "qol": "quality of life",
    "overall survival": "overall survival",
    "progression-free survival": "progression-free survival",
    "pfs": "progression-free survival",
    "mortality": "mortality",
    "death": "mortality",
    "accuracy": "accuracy",
    "sensitivity": "sensitivity",
    "specificity": "specificity",
    "auc": "auc",
    "auroc": "auc",
    "f1": "f1",
}

TOKEN_RE = re.compile(r"[a-z][a-z0-9]*(?:[-'][a-z0-9]+)*|[\u4e00-\u9fff]+")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def is_hypothetical(text: str) -> bool:
    return bool(LANTERN_GUARD.search(text or ""))


def is_attributed_other(text: str) -> bool:
    """Prior-work attribution without an explicit current-study cue."""
    return bool(ATTRIBUTION.search(text or "")) and not bool(OWN_WORK.search(text or ""))


def direction(text: str):
    low = text or ""
    if NULL_DIRECTION.search(low):
        return 0
    pos = bool(POS_DIRECTION.search(low))
    neg = bool(NEG_DIRECTION.search(low))
    if pos and not neg:
        return 1
    if neg and not pos:
        return -1
    return None


DIRECTION_WORDS = {
    "increas", "decreas", "improv", "observ", "consist", "show", "find",
    "report", "suggest", "indicat", "percentag", "point", "change", "differ",
    "higher", "lower", "greater", "less",
}


def direction_target(text: str) -> set:
    """Content terms in the local clause around the direction cue."""
    text = text or ""
    m = NEG_DIRECTION.search(text) or POS_DIRECTION.search(text) or NULL_DIRECTION.search(text)
    if not m:
        return set()
    left = re.split(
        r"[,;:()]|--|\b(?:and|but|while|whereas|although|though|compared|versus|vs)\b",
        text[:m.start()], flags=re.I)[-1]
    right = re.split(
        r"[,;:()]|--|\b(?:and|but|while|whereas|although|though|compared|versus|vs|with)\b",
        text[m.end():], flags=re.I)[0]
    return content_set(left + " " + m.group(0) + " " + right) - DIRECTION_WORDS


def stem(token: str) -> str:
    token = (token or "").lower().strip("-'")
    if token in STEM_MAP:
        return STEM_MAP[token]
    if len(token) > 4:
        for suffix in ("ations", "ation", "ments", "ment", "ities", "ity",
                       "ings", "ing", "ers", "er", "ies", "ied", "ed", "es", "s"):
            if token.endswith(suffix) and len(token) - len(suffix) >= 3:
                token = token[:-len(suffix)]
                break
    return STEM_MAP.get(token, token)


def content_tokens(text: str) -> list:
    out = []
    for raw in TOKEN_RE.findall((text or "").lower()):
        if CJK_RE.search(raw):
            if len(raw) == 1:
                if raw not in "的了和是在与及对为将把被中":
                    out.append(raw)
            else:
                out.extend(raw[i:i + 2] for i in range(len(raw) - 1))
            continue
        if raw in CONTENT_STOP or len(raw) < 2:
            continue
        out.append(stem(raw))
    return out


def content_set(text: str) -> set:
    return set(content_tokens(text))


def content_bigrams(text: str) -> set:
    tokens = content_tokens(text)
    return {f"{tokens[i]} {tokens[i + 1]}" for i in range(len(tokens) - 1)}


def overlap(claim_text: str, evidence_text: str) -> dict:
    a, b = content_set(claim_text), content_set(evidence_text)
    shared = sorted(a & b)
    coverage = len(shared) / max(1, len(a))
    bigrams = sorted(content_bigrams(claim_text) & content_bigrams(evidence_text))
    return {"shared_terms": shared, "shared_count": len(shared),
            "shared_bigrams": bigrams, "bigram_count": len(bigrams),
            "coverage": round(coverage, 3)}


def _canonical_label(label: str) -> str:
    clean = re.sub(r"\s+", " ", (label or "").strip().lower())
    if not clean:
        return "unspecified"
    if clean in CANONICAL_LABELS:
        return CANONICAL_LABELS[clean]
    for key, canonical in CANONICAL_LABELS.items():
        if re.search(rf"(?<![a-z0-9]){re.escape(key)}(?![a-z0-9])", clean):
            return canonical
    return clean


def _label_tokens(chunk: str) -> list:
    out = []
    for raw in TOKEN_RE.findall((chunk or "").lower()):
        if CJK_RE.search(raw):
            out.append(raw)
            continue
        if raw in LABEL_STOP or len(raw) < 2:
            continue
        out.append(raw)
    return out


def label_for_span(text: str, start: int, end: int) -> str:
    """Infer a local outcome/measure label around one numeric span."""
    before = (text or "")[:start]
    after = (text or "")[end:]
    # Keep the local clause only; this avoids pulling unrelated context.
    before = re.split(r"[,;:()]|--", before)[-1]
    before_tokens = _label_tokens(before)[-4:]
    if before_tokens:
        candidate = " ".join(before_tokens)
        canonical = _canonical_label(candidate)
        if canonical != "unspecified":
            return canonical

    after_clause = re.split(r"[,;:()]|--", after)[0]
    after_tokens = TOKEN_RE.findall(after_clause.lower())
    collected, skipping_head = [], True
    for tok in after_tokens:
        if CJK_RE.search(tok):
            collected.append(tok)
            continue
        if len(tok) < 2:
            continue
        if skipping_head and tok in GENERIC_ACTION:
            continue
        if not collected and tok in ("in", "of", "for", "on", "to", "among", "within"):
            skipping_head = False
            continue
        if tok in ("is", "are", "was", "were", "be", "been", "being", "has",
                   "have", "had", "do", "does", "did", "than", "compared",
                   "with", "without", "versus", "vs", "while", "whereas",
                   "although", "though", "when", "after", "before", "during"):
            break
        if tok in LABEL_STOP:
            continue
        skipping_head = False
        collected.append(tok)
        if len(collected) >= 4:
            break
    return _canonical_label(" ".join(collected)) if collected else "unspecified"


def quantities_in(text: str) -> list:
    """Extract comparison-bearing numbers with kind, operator and local label."""
    text = text or ""
    found, occupied = [], []

    def overlaps(a, b):
        return any(not (b <= x or a >= y) for x, y in occupied)

    # Percentages.  A confidence level such as "95% CI" is not an outcome.
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*%", text):
        a, b = m.start(), m.end()
        tail = text[b:b + 28].lower()
        head = text[max(0, a - 12):a].lower()
        if re.match(r"\s*(?:confidence\s+interval|ci\b)", tail) or re.search(
                r"(?:confidence interval|95%|90%|99%)\s*$", head):
            continue
        label = label_for_span(text, a, b)
        found.append({"value": float(m.group(1)), "raw": m.group(0).strip(),
                      "kind": "percent", "metric": label, "operator": None,
                      "start": a, "end": b, "display": m.group(0).strip()})
        occupied.append((a, b))

    # Absolute percentage-point changes are a distinct unit from relative %.
    for m in re.finditer(
            r"(\d+(?:\.\d+)?)\s*(?:percentage[-\s]?points?|percentage\s+point)\b",
            text, re.I):
        a, b = m.start(), m.end()
        label = label_for_span(text, a, b)
        found.append({"value": float(m.group(1)), "raw": m.group(0).strip(),
                      "kind": "percentage_point", "metric": label, "operator": None,
                      "start": a, "end": b, "display": m.group(0).strip()})
        occupied.append((a, b))

    # Exact p-values; inequalities are inventoried but never treated as conflicts.
    for m in re.finditer(r"\bp\s*(=|<=|>=|<|>|≤|≥)\s*(0?\.\d+|\.\d+|\d+)",
                         text, re.I):
        a, b = m.start(), m.end()
        if overlaps(a, b):
            continue
        op = m.group(1).replace("<=", "≤").replace(">=", "≥")
        found.append({"value": float(m.group(2)), "raw": m.group(0).strip(),
                      "kind": "pvalue", "metric": "p_value", "operator": op,
                      "start": a, "end": b, "display": m.group(0).strip()})
        occupied.append((a, b))

    # Common effect measures.  Uppercase abbreviations avoid matching prose "or".
    effect_re = re.compile(
        r"(?<![A-Za-z])(OR|HR|RR|IRR|AUC|AUROC|F1|R2|R²|β|beta)\s*"
        r"(?:=|of|was|were|is|are)?\s*(\d+(?:\.\d+)?)")
    for m in effect_re.finditer(text):
        a, b = m.start(), m.end()
        if overlaps(a, b):
            continue
        label = _canonical_label(m.group(1).lower())
        found.append({"value": float(m.group(2)), "raw": m.group(0).strip(),
                      "kind": "effect", "metric": label, "operator": None,
                      "start": a, "end": b, "display": m.group(0).strip()})
        occupied.append((a, b))

    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(?:-fold|fold)\b", text, re.I):
        a, b = m.start(), m.end()
        if overlaps(a, b):
            continue
        found.append({"value": float(m.group(1)), "raw": m.group(0).strip(),
                      "kind": "effect", "metric": "fold_change", "operator": None,
                      "start": a, "end": b, "display": m.group(0).strip()})
        occupied.append((a, b))

    found.sort(key=lambda x: x["start"])
    return found


def percent_numbers(text: str) -> list:
    return [dict(q, metric=q["metric"]) for q in quantities_in(text)
            if q["kind"] == "percent"]


def _numeric_comparison(claim_text: str, evidence_text: str) -> dict:
    """Compare quantities of the same kind and label between two sentences."""
    qa, qb = quantities_in(claim_text), quantities_in(evidence_text)
    best = None
    for x in qa:
        for y in qb:
            if x["kind"] != y["kind"]:
                continue
            same_label = (x["metric"] != "unspecified" and
                          x["metric"] == y["metric"])
            if not same_label:
                continue
            if x["kind"] == "pvalue" and (x["operator"] != "=" or y["operator"] != "="):
                continue
            tol = 1e-9 if x["kind"] != "pvalue" else 5e-4
            equal = abs(x["value"] - y["value"]) <= tol
            item = {"claim_value": x, "evidence_value": y, "equal": equal,
                    "same_label": True, "match": "label"}
            if best is None or (not equal and best["equal"]):
                best = item
    if best:
        return best

    # If both sentences carry exactly one comparable quantity of the same kind,
    # allow a high-overlap sentence match even when a label is missing.
    ov = overlap(claim_text, evidence_text)
    if ov["shared_count"] >= 3 and ov["coverage"] >= 0.35:
        for kind in ("percent", "percentage_point", "effect", "pvalue"):
            xs = [q for q in qa if q["kind"] == kind]
            ys = [q for q in qb if q["kind"] == kind]
            if len(xs) == 1 and len(ys) == 1:
                x, y = xs[0], ys[0]
                if kind == "pvalue" and (x["operator"] != "=" or y["operator"] != "="):
                    continue
                tol = 1e-9 if kind != "pvalue" else 5e-4
                return {"claim_value": x, "evidence_value": y,
                        "equal": abs(x["value"] - y["value"]) <= tol,
                        "same_label": False, "match": "sentence_overlap"}
    return {"claim_value": None, "evidence_value": None, "equal": None,
            "same_label": False, "match": None}


def _candidate_match(claim_text: str, evidence_text: str) -> dict:
    ov = overlap(claim_text, evidence_text)
    numeric = _numeric_comparison(claim_text, evidence_text)
    score = ov["shared_count"] * 2.0 + ov["coverage"] + ov.get("bigram_count", 0) * 1.5
    if numeric.get("match"):
        score += 2.5
    if numeric.get("equal") is False:
        score += 1.0
    d1, d2 = direction(claim_text), direction(evidence_text)
    if d1 is not None and d2 is not None:
        t1, t2 = direction_target(claim_text), direction_target(evidence_text)
        if d1 == d2 and (not t1 or not t2 or bool(t1 & t2)):
            score += 1.2
        elif d1 != d2 and t1 and t2 and not (t1 & t2):
            score -= 1.0
    return {"overlap": ov, "numeric": numeric, "score": score}


def _explicit_not_measured(text: str) -> bool:
    return bool(re.search(
        r"\bnot\s+(?:measured|assessed|evaluated|recorded|available)\b|"
        r"\bwas\s+not\s+(?:measured|assessed|evaluated)\b|"
        r"\bno\s+(?:data|measurement)\s+(?:on|for)\b|未测量|未评估|未检测", text or "", re.I))


def _claim_has_effect(text: str) -> bool:
    return bool(POS_DIRECTION.search(text or "") or NEG_DIRECTION.search(text or "")
                or CAUSAL.search(text or "") or re.search(
                    r"\b(?:predict|correlat|explain|determin|driver|predictor)\w*\b",
                    text or "", re.I))


def _needs_methods_evidence(text: str) -> bool:
    return bool(re.search(
        r"\b(?:we\s+(?:conducted|randomi[sz]ed|assigned|recruited|included|"
        r"measured|sampled)|randomi[sz]ed|study design|participants|plots?|"
        r"samples?|data\s+were\s+collected|measured|assessed|recorded|collected|"
        r"methods?)\b|随机|纳入|测量|评估|样本", text or "", re.I))


def _best_candidate(claim_text: str, units: list) -> tuple:
    best, best_match = None, None
    for unit in units:
        match = _candidate_match(claim_text, unit["text"])
        if best_match is None or match["score"] > best_match["score"]:
            best, best_match = unit, match
    return best, best_match


def _candidate_is_usable(match: dict, claim_text: str, evidence_text: str) -> bool:
    ov = match["overlap"]
    numeric = match["numeric"]
    if numeric.get("match"):
        if ov["shared_count"] >= 1:
            return True
        if numeric.get("same_label") and numeric["claim_value"]["kind"] in ("pvalue", "effect"):
            return True
    if ov["shared_count"] >= 2:
        return True
    if ov["shared_count"] >= 1 and ov["coverage"] >= 0.34:
        return True
    if ov["shared_count"] >= 1 and ov.get("bigram_count", 0) >= 1:
        return True
    if ov["shared_count"] >= 1 and _claim_has_effect(claim_text):
        # Numeric mismatches with one shared action term are still candidates.
        if numeric.get("match") and numeric.get("equal") is False:
            return True
    return False


def _evidence_quote(unit: dict, section: str) -> dict:
    return {"section": section, "locator": unit["locator"], "text": unit["text"]}


def build_claim_evidence(claims: list, sections: dict) -> list:
    """Map summary/discussion claims to the closest results/methods sentence."""
    results = sections.get("results", [])
    methods = sections.get("methods", [])
    rows = []
    for claim in claims:
        if claim.get("section") not in ("abstract", "discussion", "conclusion"):
            continue
        text = claim["text"]
        if is_hypothetical(text):
            status = "assumption"
            rows.append({
                "link_id": f"E{len(rows) + 1:03d}",
                "claim_id": claim["claim_id"],
                "claim_section": claim["section"],
                "claim_locator": claim["locator"],
                "claim_text": text,
                "status": status,
                "evidence_section": None,
                "evidence_locator": None,
                "evidence_text": None,
                "reason": "Explicit hypothesis/illustration; excluded from factual support checks.",
                "match": {"shared_terms": [], "shared_count": 0, "coverage": 0.0},
                "confidence": 0.9,
            })
            continue

        pools = [("results", results)]
        if _needs_methods_evidence(text) and not _claim_has_effect(text):
            pools.append(("methods", methods))
        best, best_match, best_section = None, None, None
        for section, units in pools:
            unit, match = _best_candidate(text, units)
            if unit and (best_match is None or match["score"] > best_match["score"]):
                best, best_match, best_section = unit, match, section
        if best is None or not _candidate_is_usable(best_match, text, best["text"]):
            rows.append({
                "link_id": f"E{len(rows) + 1:03d}",
                "claim_id": claim["claim_id"],
                "claim_section": claim["section"],
                "claim_locator": claim["locator"],
                "claim_text": text,
                "status": "not_found",
                "evidence_section": None, "evidence_locator": None,
                "evidence_text": None,
                "reason": "No results/methods sentence shares enough topic terms to serve as candidate evidence.",
                "match": {"shared_terms": [], "shared_count": 0, "coverage": 0.0},
                "confidence": 0.55,
            })
            continue

        ov = best_match["overlap"]
        numeric = best_match["numeric"]
        status, reason, confidence = "partially_supported", "Some topic overlap; support is partial.", 0.55
        evidence_section = best_section

        if _explicit_not_measured(best["text"]) and ov["shared_count"] >= 2:
            status = "not_found"
            reason = "The closest results sentence explicitly says the outcome was not measured or assessed."
            confidence = 0.9
        elif (numeric.get("match") and numeric.get("equal") is False and
              ov["shared_count"] >= 1):
            cv, ev = numeric["claim_value"], numeric["evidence_value"]
            status = "contradicted"
            reason = (f"Same-label values differ: claim {cv['raw']} vs evidence "
                      f"{ev['raw']} ({cv['metric']}).")
            confidence = 0.9
        elif (direction(text) is not None and direction(best["text"]) is not None and
              ov["shared_count"] >= 2):
            d1, d2 = direction(text), direction(best["text"])
            t1, t2 = direction_target(text), direction_target(best["text"])
            targets_ok = (not t1 or not t2 or bool(t1 & t2))
            if (d1 != d2 and targets_ok and (d1 == 0 or d2 == 0 or d1 * d2 < 0)):
                status = "contradicted"
                reason = f"Direction cue conflict: claim={d1}, evidence={d2}."
                confidence = 0.82
        elif ((UNIVERSAL.search(text) or CERTAINTY.search(text)) and
              LIMIT_CUE.search(best["text"])):
            status = "partially_supported"
            reason = "Results sentence reports a limited/single-site finding; universal or certainty wording is not fully supported."
            confidence = 0.8
        elif ov["coverage"] >= 0.45 and ov["shared_count"] >= 2:
            if numeric.get("match") and numeric.get("equal") is False:
                status = "partially_supported"
            else:
                status = "supported"
                reason = ("Verbatim evidence sentence shares the main topic terms"
                          + (" and the reported value." if numeric.get("equal") else "."))
                confidence = 0.7 if numeric.get("equal") else 0.62
        elif ov["shared_count"] >= 2:
            status = "partially_supported"
            reason = "Evidence shares topic terms but does not cover the full claim strength or scope."
            confidence = 0.55

        rows.append({
            "link_id": f"E{len(rows) + 1:03d}",
            "claim_id": claim["claim_id"],
            "claim_section": claim["section"],
            "claim_locator": claim["locator"],
            "claim_text": text,
            "status": status,
            "evidence_section": evidence_section,
            "evidence_locator": best["locator"],
            "evidence_text": best["text"],
            "reason": reason,
            "match": {
                "shared_terms": ov["shared_terms"],
                "shared_count": ov["shared_count"],
                "shared_bigrams": ov.get("shared_bigrams", []),
                "bigram_count": ov.get("bigram_count", 0),
                "coverage": ov["coverage"],
                "numeric_match": numeric.get("equal"),
                "match_basis": numeric.get("match"),
            },
            "confidence": confidence,
        })
    return rows


AIM_CUE = re.compile(
    r"\b(?:we|this\s+(?:study|paper|work|analysis|trial|experiment))\s+"
    r"(?:aim(?:s|ed)?|seek(?:s|ing)?|test(?:s|ed)?|examin(?:e|es|ed)|"
    r"investigat(?:e|es|ed)|evaluat(?:e|es|ed)|assess(?:es|ed)?|"
    r"hypothesi[sz](?:e|es|ed)|ask(?:s|ed)?|quantif(?:y|ies|ied)|"
    r"compar(?:e|es|ed)|explor(?:e|es|ed))\b|"
    r"\b(?:the\s+)?(?:primary|main|specific|study)\s+(?:aim|objective|question|"
    r"hypothesis)\s+(?:was|were|is)\b|"
    r"(?:本文|本研究|我们).{0,10}(?:旨在|目的|考察|检验|探究|评估|检验)", re.I)


def build_aims(sections: dict) -> list:
    intro = sections.get("introduction", [])
    targets = sections.get("results", []) + sections.get("discussion", [])
    rows = []
    for unit in intro:
        if not AIM_CUE.search(unit["text"]) or is_hypothetical(unit["text"]):
            continue
        best, best_match = _best_candidate(unit["text"], targets)
        addressed = False
        if best is not None:
            ov = best_match["overlap"]
            addressed = (ov["shared_count"] >= 2 and ov["coverage"] >= 0.25)
        rows.append({
            "aim_id": f"AIM{len(rows) + 1:02d}",
            "locator": unit["locator"],
            "text": unit["text"],
            "status": "addressed" if addressed else "not_addressed",
            "evidence_section": None,
            "evidence_locator": best["locator"] if addressed else None,
            "evidence_text": best["text"] if addressed else None,
            "match": (best_match["overlap"] if addressed else
                      {"shared_terms": [], "shared_count": 0, "coverage": 0.0}),
            "confidence": 0.65 if addressed else 0.5,
        })
    return rows


def _quantity_label_match(q1: dict, q2: dict) -> bool:
    return (q1["kind"] == q2["kind"] and q1["metric"] != "unspecified" and
            q1["metric"] == q2["metric"])


def _already_covered(issue: dict, loc1: str, v1: float, loc2: str, v2: float) -> bool:
    if issue.get("type") != "inconsistent_number":
        return False
    qs = issue.get("quotes") or []
    locs = {q.get("locator") for q in qs}
    if loc1 not in locs or loc2 not in locs:
        return False
    vals = set()
    for q in qs:
        for item in quantities_in(q.get("text") or ""):
            vals.add(round(item["value"], 8))
    return round(v1, 8) in vals and round(v2, 8) in vals


def generic_number_conflicts(sections: dict, existing_issues: list) -> list:
    """Find same-kind/same-label numeric conflicts outside the legacy soil rules."""
    results = sections.get("results", [])
    conflicts = []
    for source in ("abstract", "discussion", "conclusion"):
        for unit in sections.get(source, []):
            if is_hypothetical(unit["text"]) or is_attributed_other(unit["text"]):
                continue
            qa = quantities_in(unit["text"])
            for q1 in qa:
                if q1["kind"] == "pvalue" and q1["operator"] != "=":
                    continue
                best = None
                for ru in results:
                    if ru["locator"] == unit["locator"]:
                        continue
                    ov = overlap(unit["text"], ru["text"])
                    qb = quantities_in(ru["text"])
                    for q2 in qb:
                        if q2["kind"] != q1["kind"]:
                            continue
                        if q1["kind"] == "pvalue" and q2["operator"] != "=":
                            continue
                        tol = 1e-9 if q1["kind"] != "pvalue" else 5e-4
                        if abs(q1["value"] - q2["value"]) <= tol:
                            continue
                        score = 0.0
                        if _quantity_label_match(q1, q2):
                            score += 3.0
                            if q1["kind"] == "pvalue" and ov["shared_count"] < 1:
                                continue
                        elif (q1["kind"] in ("percent", "percentage_point", "effect") and
                              q1["metric"] == "unspecified" and
                              q2["metric"] == "unspecified" and
                              ov["shared_count"] >= 3 and ov["coverage"] >= 0.35):
                            score += 1.0
                        else:
                            continue
                        score += ov["shared_count"] + ov["coverage"]
                        if best is None or score > best["score"]:
                            best = {"score": score, "q1": q1, "q2": q2,
                                    "unit": unit, "ru": ru, "overlap": ov}
                if not best:
                    continue
                if any(_already_covered(i, unit["locator"], q1["value"],
                                        best["ru"]["locator"], best["q2"]["value"])
                       for i in existing_issues):
                    continue
                conflicts.append({
                    "source_section": source,
                    "unit": unit,
                    "result_unit": best["ru"],
                    "q1": q1,
                    "q2": best["q2"],
                    "overlap": best["overlap"],
                    "score": best["score"],
                })
    # One conflict per (section, locator pair, numeric pair).
    unique, seen = [], set()
    for item in conflicts:
        key = (item["source_section"], item["unit"]["locator"],
               item["result_unit"]["locator"], item["q1"]["kind"],
               round(item["q1"]["value"], 8), round(item["q2"]["value"], 8))
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique


def direction_conflicts(sections: dict) -> list:
    """Conservative direction conflicts between summary/discussion and results.

    A conflict is emitted only when the best same-topic results sentence has an
    opposite or null direction and no nearly-as-close results sentence has the
    same direction.  This avoids misreading a compound summary sentence that
    mentions both an increased outcome and a reduced outcome.
    """
    results = sections.get("results", [])
    out = []
    for source in ("abstract", "conclusion", "discussion"):
        for unit in sections.get(source, []):
            if is_hypothetical(unit["text"]) or is_attributed_other(unit["text"]):
                continue
            d1 = direction(unit["text"])
            if d1 is None:
                continue
            candidates = []
            t1 = direction_target(unit["text"])
            for ru in results:
                ov = overlap(unit["text"], ru["text"])
                d2 = direction(ru["text"])
                if d2 is None or ov["shared_count"] < 2 or ov["coverage"] < 0.25:
                    continue
                t2 = direction_target(ru["text"])
                if t1 and t2 and not (t1 & t2):
                    continue
                candidates.append({
                    "ru": ru, "overlap": ov, "d1": d1, "d2": d2,
                    "score": ov["shared_count"] + ov["coverage"],
                })
            if not candidates:
                continue
            candidates.sort(key=lambda item: item["score"], reverse=True)
            best = candidates[0]
            if not (best["d1"] != best["d2"] and
                    (best["d1"] == 0 or best["d2"] == 0 or best["d1"] * best["d2"] < 0)):
                continue
            same_direction_near = any(
                item["d2"] == d1 and item["score"] >= best["score"] - 1.0
                for item in candidates[1:])
            if same_direction_near:
                continue
            out.append({"source_section": source, "unit": unit,
                        "result_unit": best["ru"], "overlap": best["overlap"],
                        "d1": best["d1"], "d2": best["d2"], "score": best["score"]})
    return out


NEG_SIG = re.compile(
    r"\bno\s+significant\b|\bnot\s+significantly?\b|\bnon[-\s]?significant\b|"
    r"\bno\s+statistically\s+significant\b|\bfailed\s+to\s+reach\s+significan\w*\b|"
    r"无显著|未达显著|不显著|没有显著", re.I)
POS_SIG = re.compile(
    r"\bsignificantly\s+(?:increas|decreas|higher|lower|greater|less|reduc|"
    r"improv|elevat|associated|correlat|predict|affect)\w*\b|"
    r"\bsignificant\s+(?:increase|decrease|difference|effect|association|"
    r"reduction|improvement|relationship)\b|"
    r"显著(?:增加|降低|升高|减少|改善|相关|差异|有效)", re.I)


def statistical_conflicts(sections: dict) -> list:
    """Flag only unambiguous same-sentence or matched-sentence p/significance clashes."""
    out = []
    all_units = []
    for section in ("abstract", "results", "discussion", "conclusion"):
        for unit in sections.get(section, []):
            if not is_hypothetical(unit["text"]):
                all_units.append((section, unit))
    for section, unit in all_units:
        text = unit["text"]
        pvals = [q for q in quantities_in(text) if q["kind"] == "pvalue"
                 and q["operator"] == "="]
        if not pvals:
            continue
        neg = bool(NEG_SIG.search(text))
        pos = bool(POS_SIG.search(text)) and not neg
        if not pos and not neg:
            continue
        for q in pvals:
            if pos and q["value"] > 0.10:
                out.append({"section": section, "unit": unit,
                            "p_value": q, "kind": "positive_significance",
                            "finding": f"Sentence claims statistical significance but reports {q['raw']}."})
            elif neg and q["value"] < 0.001:
                out.append({"section": section, "unit": unit,
                            "p_value": q, "kind": "null_with_small_p",
                            "finding": f"Sentence says no significant effect but reports {q['raw']}."})
    # Abstract significance claim without p, matched to a null results sentence.
    results = sections.get("results", [])
    for unit in sections.get("abstract", []):
        text = unit["text"]
        if is_hypothetical(text) or not POS_SIG.search(text) or NEG_SIG.search(text):
            continue
        if any(q["kind"] == "pvalue" for q in quantities_in(text)):
            continue
        for ru in results:
            if is_hypothetical(ru["text"]):
                continue
            pvals = [q for q in quantities_in(ru["text"]) if q["kind"] == "pvalue"
                     and q["operator"] == "="]
            if not pvals:
                continue
            ov = overlap(text, ru["text"])
            if ov["shared_count"] < 2 or ov["coverage"] < 0.25:
                continue
            q = pvals[0]
            if q["value"] > 0.10:
                out.append({"section": "abstract", "unit": unit,
                            "evidence_section": "results", "evidence_unit": ru,
                            "p_value": q, "kind": "abstract_significance_vs_null",
                            "finding": f"Abstract claims significance, but the matched results sentence reports {q['raw']} with a non-significant or null finding."})
                break
    unique, seen = [], set()
    for item in out:
        key = (item["section"], item["unit"]["locator"], item.get("p_value", {}).get("raw"),
               item["kind"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique
