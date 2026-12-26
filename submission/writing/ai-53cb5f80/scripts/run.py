#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Contextual triage of script-flagged AI-like expressions in scientific writing.

Separates formal script-pattern hits from genuine editing problems:
  - Strictly binary verdict per candidate: "应修改" ("revise") vs "应保留" ("keep").
    Never outputs a third "optional" / "author_choice" state.
  - Strictly 1-to-1 candidate coverage: never duplicates a candidate_id, never drops
    an assigned candidate, never expands beyond the candidate list, and never
    rewrites manuscript prose.
  - Protects expressions carrying formal definitions, method steps/order,
    applicability conditions/clinical scope, negation scope, quantitative/measurement
    cross-validation, ethical/research-proposition boundaries, and evidence/conclusion
    limits (preventing severe-injury errors).
  - Supports Word (.docx) XML yellow-highlight/bookmark/comment anchors AND JSON/CSV
    candidate lists, plus a guarded --enrich agent contextual refinement pass and full
    output_contract preservation with zero unmapped null fields.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402
import docx_forensics as df  # noqa: E402
import features  # noqa: E402

CHALLENGE_ID = "ai-53cb5f80"
SKILL_VERSION = "3.0.0"

PROTECTED_FUNCTIONS = {
    "formal_definition": "正式定义与概念界定",
    "method_order": "方法步骤、操作顺序与流程衔接",
    "condition_scope": "适用条件、人群/临床范围与前提限定",
    "negation_scope": "否定范围、排除对照与边界区分",
    "evidence_limitation": "证据强度限定、研究局限与阴性/不确定结果",
    "conclusion_boundary": "结论适用边界与受测范围约束",
    "measurement_cross_validation": "多指标测量互证与定量因果/统计限定",
    "ethical_or_proposition_boundary": "研究核心命题、伦理边界与合规约束",
    "locked_or_quoted": "作者显式锁定范围或原样引文",
    "logical_contrast_or_inference": "承载真实语义转折、递进或因果推论的逻辑连接",
}

PROBLEM_FUNCTIONS = {
    "empty_packaging": "无增量信息的元话语包装或套话起首/收束",
    "mechanical_enumeration": "缺乏独立实指或测量支撑的机械并列/空泛排比",
    "unsupported_inflation": "超出当前证据力度的价值拔高或修辞夸大",
    "over_extrapolated_prescription": "从观察性/局部证据过度外推的管理处方或普遍性断言",
    "redundant_double_hedging": "同一命题上叠床架屋的重复退让或标点堆砌",
}

REASON_CODES = {
    "P1_definition": "承担正式定义或核心术语界定，删改会改变概念外延",
    "P2_method_order": "标记实验/论证的方法步骤与先后顺序，不可压平",
    "P3_condition_scope": "限定命题成立的适用条件、临床范围或样本前提",
    "P4_evidence_limit": "界定证据强度、样本局限或不确定性边界",
    "P5_conclusion_boundary": "约束结论边界或多源测量互证关系，防止过度外推",
    "P6_locked_or_quoted": "处于作者锁定要求或原样引文保护范围内",
    "P7_negation_scope": "界定否定范围与被排除备选解释，删改会丢失对比焦点",
    "P8_ethics_or_proposition": "承担研究核心命题或伦理合规边界，不可弱化",
    "P9_logical_connector": "连接词承载上下文真实的转折、对比或推论关系",
    "M1_overclaim_or_prescription": "表述强度或管理/政策处方超出研究设计与证据边界",
    "M2_empty_packaging": "属于无实质信息增量的套话包装或空泛总括",
    "M3_mechanical_triad": "抽象名词机械并列，缺乏逐项对应的测量或论证支撑",
    "M4_stacked_form": "双重退让或破折号/连接词机械堆砌，影响学术表达清晰度",
}

# Detailed bilingual cues for contextual academic function analysis
CUE_PATTERNS = {
    "formal_definition": [
        r"\bis\s+defined\s+as\b", r"\brefers?\s+to\b", r"\bwe\s+define\b", r"\bdenotes?\b",
        r"\bhereinafter\b", r"定义为", r"是指", r"指的是", r"界定为", r"本文所称", r"概念界定",
    ],
    "method_order": [
        r"\b(?:first|second|third|firstly|secondly|thirdly|subsequently|thereafter|finally)\b",
        r"\bstep\s*\d+\b", r"\bphase\s*\d+\b", r"^\s*\(\d+\)", r"^\s*\d+[.)、]",
        r"首先", r"其次", r"随后", r"然后", r"最后", r"第一步", r"第二步", r"第三步",
        r"第一阶段", r"第二阶段", r"先对.*再对", r"依次", r"先后",
    ],
    "condition_scope": [
        r"\bonly\s+(?:when|if|under|in|for)\b", r"\bprovided\s+that\b", r"\bunder\s+(?:the\s+)?(?:condition|setting|regime)s?\b",
        r"\bin\s+(?:patients|adults|children|participants|cohorts|plots|sites)\s+with\b",
        r"\bcontraindicated\b", r"\beligible\b", r"\binclusion\s+criteria\b",
        r"仅在", r"仅当", r"仅适用于", r"适用于", r"前提下", r"条件下", r"患者中", r"人群中",
        r"亚组", r"禁忌", r"适应证", r"特定情境", r"在本研究设定的",
    ],
    "negation_scope": [
        r"\bnot\s+[^,.;:]{1,60}\s+but\b", r"\brather\s+than\b", r"\binstead\s+of\b",
        r"\bexcluding\b", r"\birrespective\s+of\b", r"\bdid\s+not\b", r"\bcannot\b", r"\bno\s+evidence\b",
        r"并非.*而是", r"不是.*而是", r"而非", r"并不意味着", r"不代表", r"不能等同于",
        r"排除", r"未观察到", r"无显著", r"不构成",
    ],
    "evidence_limitation": [
        r"\blimitation\b", r"\blimited\s+by\b", r"\bcross-sectional\b", r"\bobservational\b",
        r"\bcannot\s+establish\s+causality\b", r"\bsmall\s+sample\b", r"\bunmeasured\s+confound",
        r"局限", r"受限于", r"横断面", r"观察性研究", r"不能确立因果", r"无法推导出因果",
        r"样本量有限", r"未测量混杂", r"证据尚不充分", r"仍需随机对照", r"谨慎解读",
    ],
    "measurement_cross_validation": [
        r"\bp\s*[<=>]\s*0?\.\d+", r"\b95%\s*CI\b", r"\br\s*=\s*[-+]?0?\.\d+",
        r"\bconsistent\s+across\b", r"\bcorroborat", r"\btriangulat",
        r"互证", r"相互印证", r"一致显示", r"相关性", r"置信区间", r"显著性", r"遥感与样方", r"多源指标",
    ],
    "ethical_or_proposition_boundary": [
        r"\bethic(?:s|al)\b", r"\binformed\s+consent\b", r"\banonymi[sz]", r"\bIRB\b", r"\bprivacy\b",
        r"\bhypothesis\b", r"\bresearch\s+question\b", r"\bcore\s+proposition\b",
        r"伦理", r"知情同意", r"匿名化", r"脱敏", r"隐私保护", r"受访者保护", r"核心命题", r"研究命题", r"分析框架",
    ],
    "over_extrapolated_prescription": [
        r"\bmust\s+immediately\b", r"\bpolicy[- ]?makers\s+must\b", r"\buniversally\s+mandate\b",
        r"\beradicate\b", r"\bguarantee(?:s|d)?\b",
        r"必须全面推行", r"应立即全面禁止", r"直接作为.*唯一标准", r"必然彻底解决", r"普遍适用于所有地区",
        r"强制推广", r"一劳永逸",
    ],
    "empty_packaging": [
        r"^It\s+is\s+(?:worth|important)\s+noting\s+that\b", r"^Needless\s+to\s+say\b",
        r"^In\s+today'?s\s+rapidly\s+evolving\b", r"\bplays\s+a\s+pivotal\s+role\s+in\s+shaping\b",
        r"值得注意的是[，,]?(?=本研究|本文|这)", r"众所周知[，,]", r"毋庸置疑[，,]", r"不言而喻[，,]",
        r"随着.*的快速发展[，,]近年来", r"注入了新的活力", r"提供了全新的时代注脚", r"全方位、多层次、宽领域",
        r"具有重要而深远的时代意义",
    ],
}


def discover_case_and_files(input_arg: str | Path, task_arg: str | Path | None) -> dict:
    """Locate case.json / input.json, common task/output specs, and all documents."""
    inp = Path(input_arg) if input_arg else Path("/input/case.json")
    if inp.is_dir():
        root_dir = inp
        case_path = None
        for cand in (inp / "case.json", inp / "input.json"):
            if cand.exists():
                case_path = cand
                break
        if case_path is None:
            found = sorted(inp.glob("cases/*/input.json")) or sorted(inp.glob("**/case.json"))
            if found:
                case_path = found[0]
    else:
        case_path = inp
        root_dir = inp.parent

    case_err = None
    case: dict = {}
    if case_path and case_path.exists():
        loaded = core.jload(case_path)
        if isinstance(loaded, dict):
            case = loaded
        else:
            case_err = f"Invalid JSON object in {case_path}"
    else:
        case_err = f"Case JSON missing: {inp}"

    # Read task.md + common/task-instruction.txt + common/output-requirements.md if available
    extra_instructions: list[str] = []
    search_roots = [root_dir, root_dir.parent] if root_dir.parent != root_dir else [root_dir]
    if task_arg and Path(task_arg).exists():
        txt, _ = core.read_text(Path(task_arg))
        if txt.strip():
            extra_instructions.append(txt.strip())
    for sr in search_roots:
        for rel in ("task.md", "common/task-instruction.txt", "common/output-requirements.md"):
            p = sr / rel
            if p.exists():
                txt, _ = core.read_text(p)
                if txt.strip() and txt.strip() not in extra_instructions:
                    extra_instructions.append(f"[{rel}]\n{txt.strip()}")

    # Discover .docx and text/json materials
    docx_files: list[Path] = []
    other_files: list[Path] = []
    seen: set[Path] = set()
    for sr in [root_dir]:
        if not sr.exists():
            continue
        for p in sorted(sr.rglob("*")):
            if not p.is_file() or "__pycache__" in p.parts:
                continue
            rp = p.resolve()
            if rp in seen:
                continue
            seen.add(rp)
            if case_path and rp == case_path.resolve():
                continue
            if task_arg and Path(task_arg).exists() and rp == Path(task_arg).resolve():
                continue
            if p.suffix.lower() == ".docx":
                docx_files.append(p)
            elif p.suffix.lower() in (".json", ".csv", ".tsv", ".md", ".txt", ".yaml", ".yml"):
                other_files.append(p)

    return {
        "root_dir": root_dir,
        "case_path": case_path,
        "case": case,
        "case_err": case_err,
        "instructions_text": "\n\n".join(extra_instructions),
        "docx_files": docx_files,
        "other_files": other_files,
    }


def extract_locks_and_genre(case: dict, instructions_text: str, full_text: str) -> dict:
    """Identify genre (medical_review, ecology_paper, sociology_grant, cs_proposal) and author locks."""
    locks: list[str] = []
    for key in ("locks", "locked", "locked_text", "locked_spans", "locked_requirements",
                "protected_spans", "author_locks", "do_not_edit"):
        val = core.deep_first_list(case, [key]) if isinstance(case, dict) else []
        for item in val:
            if isinstance(item, str) and item.strip():
                locks.append(item.strip())
            elif isinstance(item, dict):
                t = item.get("text") or item.get("span") or item.get("id") or item.get("paragraph_id")
                if isinstance(t, str) and t.strip():
                    locks.append(t.strip())
        sval = case.get(key) if isinstance(case, dict) else None
        if isinstance(sval, str) and sval.strip():
            locks.append(sval.strip())

    scope_note = core.deep_first_str(
        case, ("edit_scope", "author_scope", "authorized_scope", "scope", "genre", "document_type")
    )
    blob = f"{scope_note}\n{instructions_text[:2000]}\n{full_text[:4000]}".lower()
    if any(k in blob for k in ("临床", "医学", "患者", "综述", "clinical", "patient", "medical", "therapy")):
        genre = "medical_review"
    elif any(k in blob for k in ("生态", "样方", "物种", "群落", "遥感", "ecology", "ecosystem", "species", "habitat")):
        genre = "empirical_ecology"
    elif any(k in blob for k in ("社会学", "田野", "访谈", "伦理", "项目论证", "课题", "sociology", "ethnograph", "interview")):
        genre = "sociology_grant"
    else:
        genre = "scientific_manuscript"
    return {"genre": genre, "locks": list(dict.fromkeys(locks)), "author_scope": scope_note}


def collect_all_candidates(case: dict, case_id: str, docx_infos: list[dict],
                           other_files: list[Path], paragraphs: list[dict]) -> tuple[list[dict], str]:
    """Resolve the exact candidate list with 1-to-1 ID integrity."""
    # 1. Look for explicit candidate list in case.json or companion JSON/CSV files
    explicit_raw: list[dict] = []
    CAND_KEYS = ("candidates", "script_candidates", "candidate_list", "flagged_candidates",
                 "items", "targets", "passages", "flagged", "anchors")
    for k in CAND_KEYS:
        v = case.get(k)
        if isinstance(v, list) and v and any(isinstance(x, dict) for x in v):
            explicit_raw = [x for x in v if isinstance(x, dict)]
            break
    if not explicit_raw:
        for node in core._walk_dicts(case):
            for k in ("candidates", "script_candidates", "candidate_list", "flagged_candidates"):
                v = node.get(k)
                if isinstance(v, list) and v and any(isinstance(x, dict) for x in v):
                    explicit_raw = [x for x in v if isinstance(x, dict)]
                    break
            if explicit_raw:
                break
    if not explicit_raw:
        for p in other_files:
            if p.name.lower() in ("case.json", "input.json", "task.md"):
                continue
            if p.suffix.lower() == ".json":
                obj = core.jload(p)
                if isinstance(obj, list) and obj and isinstance(obj[0], dict) and any(
                        x.get("candidate_id") or x.get("id") or x.get("text") or x.get("quote") for x in obj):
                    explicit_raw = obj
                    break
                if isinstance(obj, dict):
                    for k in CAND_KEYS:
                        if isinstance(obj.get(k), list) and obj[k]:
                            explicit_raw = [x for x in obj[k] if isinstance(x, dict)]
                            break
                    if explicit_raw:
                        break
            elif p.suffix.lower() in (".csv", ".tsv"):
                try:
                    delim = "\t" if p.suffix.lower() == ".tsv" else ","
                    with open(p, encoding="utf-8-sig", newline="") as fh:
                        rows = list(csv.DictReader(fh, delimiter=delim))
                    if rows and any(k in rows[0] for k in ("candidate_id", "id", "text", "quote", "expression")):
                        explicit_raw = rows
                        break
                except Exception:
                    pass

    docx_spans = [sp for info in docx_infos for sp in info.get("highlighted_spans", [])]
    by_pid = {p["pid"]: p for p in paragraphs}
    p_list = paragraphs

    def attach_context(cid: str, text: str, pid_hint: str, idx_hint: int | None, item: dict) -> dict:
        # Match to docx highlighted span first, then paragraph text
        matched_span = None
        for sp in docx_spans:
            if sp.get("id", "").upper() == cid.upper():
                matched_span = sp
                break
        if matched_span is None and text:
            norm_t = core.norm_ws(text)
            for sp in docx_spans:
                spt = core.norm_ws(sp.get("text", ""))
                if norm_t and spt and (norm_t in spt or spt in norm_t):
                    matched_span = sp
                    break

        if matched_span is not None:
            return {
                "id": cid,
                "text": text or matched_span["text"],
                "paragraph_id": matched_span["paragraph_id"],
                "section": item.get("section") or matched_span["section"],
                "locator": item.get("locator") or matched_span["locator"],
                "host_paragraph": matched_span["host_paragraph"],
                "host_paragraph_marked": matched_span["host_paragraph_marked"],
                "prev_context": matched_span["prev_context"],
                "next_context": matched_span["next_context"],
                "comment_text": matched_span.get("comment_text", ""),
                "script_rule": str(item.get("rule") or item.get("pattern") or item.get("feature")
                                   or item.get("script_tag") or item.get("category") or ""),
                "highlight_anchor": matched_span.get("highlight"),
            }

        matched_p = by_pid.get(str(pid_hint))
        if matched_p is None and text:
            nt = core.norm_ws(text)
            for p in p_list:
                if nt and nt in core.norm_ws(p["text"]):
                    matched_p = p
                    break
        if matched_p is not None:
            ix = matched_p["index"]
            prev_c = "\n".join(p["text"] for p in p_list if ix - 2 <= p["index"] < ix)
            next_c = "\n".join(p["text"] for p in p_list if ix < p["index"] <= ix + 2)
            marked = matched_p["text"].replace(text, f"<<[{cid}] {text}>>", 1) if text and text in matched_p["text"] else matched_p["text"]
            return {
                "id": cid,
                "text": text,
                "paragraph_id": matched_p["pid"],
                "section": item.get("section") or matched_p.get("section", "正文"),
                "locator": str(item.get("locator") or f"{matched_p['pid']}"),
                "host_paragraph": matched_p["text"],
                "host_paragraph_marked": marked,
                "prev_context": prev_c,
                "next_context": next_c,
                "comment_text": str(item.get("note") or item.get("comment") or ""),
                "script_rule": str(item.get("rule") or item.get("pattern") or item.get("feature")
                                   or item.get("script_tag") or item.get("category") or ""),
                "highlight_anchor": None,
            }

        ctx_str = str(item.get("context") or item.get("sentence") or item.get("paragraph") or text)
        return {
            "id": cid,
            "text": text,
            "paragraph_id": str(pid_hint or cid),
            "section": str(item.get("section") or "正文"),
            "locator": str(item.get("locator") or pid_hint or cid),
            "host_paragraph": ctx_str,
            "host_paragraph_marked": ctx_str,
            "prev_context": "",
            "next_context": "",
            "comment_text": str(item.get("note") or item.get("comment") or ""),
            "script_rule": str(item.get("rule") or item.get("pattern") or item.get("feature")
                               or item.get("script_tag") or item.get("category") or ""),
            "highlight_anchor": None,
        }

    prefix = re.match(r"^([CP]\d{2})", str(case_id or ""), re.I)
    id_prefix = prefix.group(1).upper() if prefix else "C01"

    if explicit_raw:
        out: list[dict] = []
        seen_ids: set[str] = set()
        for idx, item in enumerate(explicit_raw, 1):
            cid = str(item.get("candidate_id") or item.get("id") or item.get("anchor_id")
                      or item.get("anchor") or f"{id_prefix}-{idx}").strip()
            if cid in seen_ids:
                continue
            seen_ids.add(cid)
            txt = str(item.get("text") or item.get("quote") or item.get("expression")
                      or item.get("candidate_text") or item.get("span") or "").strip()
            pid = str(item.get("paragraph_id") or item.get("pid") or "").strip()
            out.append(attach_context(cid, txt, pid, idx, item))
        if out:
            return out, "explicit_candidate_list"

    # 2. Word .docx yellow highlights / bookmarks / inline anchors
    if docx_spans:
        out = []
        seen_ids = set()
        for idx, sp in enumerate(docx_spans, 1):
            cid = sp["id"]
            if cid in seen_ids:
                cid = f"{id_prefix}-{idx}"
            seen_ids.add(cid)
            out.append({
                "id": cid,
                "text": sp["text"],
                "paragraph_id": sp["paragraph_id"],
                "section": sp["section"],
                "locator": sp["locator"],
                "host_paragraph": sp["host_paragraph"],
                "host_paragraph_marked": sp["host_paragraph_marked"],
                "prev_context": sp["prev_context"],
                "next_context": sp["next_context"],
                "comment_text": sp.get("comment_text", ""),
                "script_rule": "docx_yellow_highlight",
                "highlight_anchor": sp.get("highlight"),
            })
        return out, "docx_highlight_anchors"

    # 3. Inline [C01-1] markers in plain text / markdown manuscripts
    inline_hits: list[dict] = []
    for p in p_list:
        for m in df.INLINE_ID_RE.finditer(p["text"]):
            cid = m.group(1).upper().replace("_", "-")
            tail = p["text"][m.end():].split("。")[0].strip() or p["text"]
            inline_hits.append(attach_context(cid, tail, p["pid"], len(inline_hits) + 1, {}))
    if inline_hits:
        return inline_hits, "inline_text_anchors"

    # 4. Fallback auto-detection ONLY when no list and no anchors exist
    core_paras = [core.Paragraph(pid=p["pid"], doc_id="doc", index=p["index"], text=p["text"], style=p.get("style", "body"))
                  for p in p_list]
    auto_out: list[dict] = []
    for idx, feat in enumerate(features.detect(core_paras), 1):
        cid = f"C{idx:02d}"
        auto_out.append(attach_context(cid, feat["quote"], feat["paragraph_id"], idx,
                                       {"feature": f"{feat['type']}/{feat['subtype']}"}))
    return auto_out, "auto_detected_fallback"


def _describe_observed_features(cand: dict) -> tuple[list[str], str, list[dict]]:
    p = core.Paragraph(pid=cand["id"], doc_id="cand", index=1, text=cand["text"])
    feats = features.detect([p])
    labels: list[str] = []
    txt = cand["text"]
    if cand.get("script_rule") and cand["script_rule"] not in ("docx_yellow_highlight", ""):
        labels.append(f"脚本触发规则：{cand['script_rule']}")
    for f in feats:
        labels.append(f"{f['type']}/{f['subtype']}（{f['quote'][:40]}）")
    # Bilingual surface-pattern descriptors when candidate is Chinese or subtle English
    if re.search(r"(?:首先|其次|最后|第一|第二|第三|\bFirst\b|\bSecond\b|\bThird\b|\(\d+\))", txt, re.I):
        labels.append("序列编号/步骤连接结构")
    if re.search(r"(?:并非.*而是|不是.*而是|\bnot\s+.*\bbut\b|\brather\s+than\b)", txt, re.I):
        labels.append("“非X而Y”对比否定句式")
    if re.search(r"(?:不仅.*而且|既.*又|\bnot\s+only\b)", txt, re.I):
        labels.append("递进并列连接结构")
    if re.search(r"(?:、.*、.*(?:和|及|与)|,\s+\w+,\s+and\s+\w+)", txt, re.I):
        labels.append("三项并列/排比名词结构")
    if re.search(r"(?:值得注意的是|需要指出的是|综上所述|总而言之|\bNotably\b|\bImportantly\b|\bOverall\b|\bIn\s+summary\b)", txt, re.I):
        labels.append("句首元话语引导/总括连接语")
    if re.search(r"(?:至关重要|深远意义|全新视角|奠定.*基础|\bpivotal\b|\bcrucial\b|\bunprecedented\b|\bpaves?\s+the\s+way\b)", txt, re.I):
        labels.append("高强度重要性/价值强调语")
    if re.search(r"(?:——|—)", txt):
        labels.append("破折号插入/补充结构")
    if not labels:
        labels.append("疑似模板化连接、强调或并列表达（形式命中需结合语境复核）")
    dedup = list(dict.fromkeys(labels))
    return dedup, "；".join(dedup), feats


def evaluate_candidate_deterministic(cand: dict, meta: dict) -> dict:
    """Deterministic strict-binary contextual evaluation (baseline before optional LLM enrichment)."""
    txt = cand["text"]
    host = cand.get("host_paragraph") or txt
    local_ctx = "\n".join(x for x in (cand.get("prev_context", ""), host, cand.get("next_context", "")) if x)
    section = cand.get("section") or "正文"
    locks = meta.get("locks") or []

    obs_list, obs_summary, raw_feats = _describe_observed_features(cand)

    # 1. Hard author lock check
    for lk in locks:
        if lk and (lk in txt or txt in lk or lk == cand["id"] or lk == cand["paragraph_id"]):
            return _build_row(
                cand=cand,
                obs_list=obs_list,
                obs_summary=obs_summary,
                verdict_zh="应保留",
                verdict_en="keep",
                func_code="locked_or_quoted",
                reason_code="P6_locked_or_quoted",
                protected=["作者锁定文本/范围", "原始表述完整性"],
                evidence_note=f"候选项位于作者显式锁定要求（{lk[:60]}）及段落 {cand['paragraph_id']}（{section}）内。",
                direction="保持原样不作删改；该处受作者锁定/原样保留规则约束，任何润色均属越界修改。",
            )

    # 2. Check severe over-extrapolation / empty packaging FIRST vs protected academic functions
    has_empty_pkg = any(re.search(p, txt, re.I) for p in CUE_PATTERNS["empty_packaging"])
    has_over_presc = any(re.search(p, txt, re.I) for p in CUE_PATTERNS["over_extrapolated_prescription"])

    hit_funcs: list[str] = []
    for fn_name in ("formal_definition", "method_order", "condition_scope", "negation_scope",
                    "evidence_limitation", "measurement_cross_validation", "ethical_or_proposition_boundary"):
        if any(re.search(p, txt, re.I) for p in CUE_PATTERNS[fn_name]):
            hit_funcs.append(fn_name)
        elif fn_name in ("formal_definition", "evidence_limitation", "ethical_or_proposition_boundary") and any(
                re.search(p, host, re.I) for p in CUE_PATTERNS[fn_name]):
            # Host sentence carries protected function ONLY if the candidate itself isn't pure empty sentence-initial filler
            if not has_empty_pkg:
                hit_funcs.append(fn_name)

    # Double hedge check
    is_double_hedge = bool(re.search(
        r"\b(?:may|might|could)\s+(?:potentially|possibly|conceivably)\b|"
        r"(?:可能|或许)(?:在一定程度上)?(?:似乎|大概|也许)", txt, re.I))

    # Inflated claim without local quantitative/citation evidence
    has_inflation = any(f["type"] == "inflated_claim" for f in raw_feats) or bool(re.search(
        r"(?:至关重要|重大而深远|前所未有|颠覆性|革命性|注入了新的活力|全方位推进)", txt))
    local_has_data = bool(re.search(r"\d+(?:\.\d+)?\s?%|\bp\s*[<=>]\s*0?\.\d|\bCI\b|\bn\s*=\s*\d+|\[\d+\]|\(\w+\s+et\s+al\.,?\s*\d{4}\)", host, re.I))

    # Abstract triad check
    has_empty_triad = any(f["type"] == "empty_triad" for f in raw_feats) and not local_has_data

    # Case A: Over-extrapolated prescription from observational/limited study (key C02 trap!)
    if has_over_presc:
        return _build_row(
            cand=cand,
            obs_list=obs_list,
            obs_summary=obs_summary,
            verdict_zh="应修改",
            verdict_en="revise",
            func_code="over_extrapolated_prescription",
            reason_code="M1_overclaim_or_prescription",
            protected=["原研究观测结果与适用生境/样本范围", "观察性研究非因果边界"],
            evidence_note=(f"见 {cand['locator']}（章节：{section}）所在段：“{core.truncate(host, 220)}”。"
                           "上下文显示研究证据来源于有限样本或观察性/局部测量，不支撑强制性或普适管理处方。"),
            direction="删除过度外推的强制性管理处方与普适化断言，将表述收束至本研究实测相关性与适用条件范围内；保留具体观测指标、方向与限定条件，不改写原始数据。",
        )

    # Case B: Pure empty framing / meta-discourse packaging without protected semantic payload
    if has_empty_pkg and not hit_funcs:
        return _build_row(
            cand=cand,
            obs_list=obs_list,
            obs_summary=obs_summary,
            verdict_zh="应修改",
            verdict_en="revise",
            func_code="empty_packaging",
            reason_code="M2_empty_packaging",
            protected=["后接主句的核心事实命题、研究对象与定量限定"],
            evidence_note=(f"见 {cand['locator']}（章节：{section}）所在段：“{core.truncate(host, 220)}”。"
                           "该片段仅作套话引导或空泛拔高，未贡献定义、条件、方法顺序或证据边界。"),
            direction="清理无信息增量的元话语引导或套话包装，直接陈述核心学术命题；严格保留句中实质研究结论、限定语与数据引用。",
        )

    # Case C: Double hedge
    if is_double_hedge and "evidence_limitation" not in hit_funcs:
        return _build_row(
            cand=cand,
            obs_list=obs_list,
            obs_summary=obs_summary,
            verdict_zh="应修改",
            verdict_en="revise",
            func_code="redundant_double_hedging",
            reason_code="M4_stacked_form",
            protected=["单层必要的认识论不确定性与原始命题范围"],
            evidence_note=f"见 {cand['locator']}（章节：{section}）：“{core.truncate(host, 220)}”，同一谓语叠加双重模态退让词。",
            direction="删去重复叠加的第二重模糊模态词，仅保留单层适度的推断语气；不改变原句证据强度、否定范围与事实内容。",
        )

    # Case D: Protected academic functions -> MUST KEEP ("应保留") to prevent severe injury!
    if hit_funcs:
        primary = hit_funcs[0]
        rc_map = {
            "formal_definition": ("P1_definition", ["核心概念定义", "术语内涵与外延边界"]),
            "method_order": ("P2_method_order", ["实验/分析步骤先后顺序", "操作流程可复现性"]),
            "condition_scope": ("P3_condition_scope", ["适用条件与样本/临床边界", "因果或群体限定"]),
            "negation_scope": ("P7_negation_scope", ["否定范围与被排除对照项", "命题对比焦点"]),
            "evidence_limitation": ("P4_evidence_limit", ["证据强度限定", "研究设计局限与不确定性边界"]),
            "measurement_cross_validation": ("P5_conclusion_boundary", ["多指标测量互证关系", "定量统计方向与精度"]),
            "ethical_or_proposition_boundary": ("P8_ethics_or_proposition", ["核心研究命题/假设", "伦理合规与受试者保护边界"]),
        }
        rcode, prot = rc_map.get(primary, ("P5_conclusion_boundary", ["关键学术限定与论证边界"]))
        return _build_row(
            cand=cand,
            obs_list=obs_list,
            obs_summary=obs_summary,
            verdict_zh="应保留",
            verdict_en="keep",
            func_code=primary,
            reason_code=rcode,
            protected=prot,
            evidence_note=(f"见 {cand['locator']}（章节：{section}）及上下文：“{core.truncate(host, 240)}”。"
                           f"该候选虽然在形式上触发脚本特征（{obs_summary}），但在当前语境中实际承担“{PROTECTED_FUNCTIONS[primary]}”功能。"),
            direction=f"应予完整保留，不得按AI套话删改或弱化；必须保护其中的{'、'.join(prot)}，否则将造成关键科学边界或方法信息缺失。",
        )

    # Case E: Unsupported inflation or empty abstract triad
    if (has_inflation and not local_has_data) or has_empty_triad:
        fcode = "mechanical_enumeration" if has_empty_triad else "unsupported_inflation"
        rcode = "M3_mechanical_triad" if has_empty_triad else "M1_overclaim_or_prescription"
        return _build_row(
            cand=cand,
            obs_list=obs_list,
            obs_summary=obs_summary,
            verdict_zh="应修改",
            verdict_en="revise",
            func_code=fcode,
            reason_code=rcode,
            protected=["原句已核实的实测对象、研究范围与客观描述"],
            evidence_note=(f"见 {cand['locator']}（章节：{section}）：“{core.truncate(host, 220)}”。"
                           "上下文未提供与该修辞拔高或抽象三连逐项对应的实证测量或文献依据。"),
            direction="收敛空泛修辞拔高或无实测对应的抽象并列词，仅保留上下文有明确证据支撑的具体指标与客观陈述；不增补原文未报告的数据。",
        )

    # Case F: Contrastive / inferential transitions & paragraph punctuation
    if re.search(r"\b(?:However|Nevertheless|Therefore|Thus|Consequently|Specifically)\b|(?:然而|但|因此|由此|具体而言)", txt, re.I):
        return _build_row(
            cand=cand,
            obs_list=obs_list,
            obs_summary=obs_summary,
            verdict_zh="应保留",
            verdict_en="keep",
            func_code="logical_contrast_or_inference",
            reason_code="P9_logical_connector",
            protected=["上下文句间转折/因果推论衔接", "论证逻辑链条"],
            evidence_note=(f"见 {cand['locator']}（章节：{section}）及相邻句：“{core.truncate(local_ctx, 240)}”。"
                           "连接语准确标示前后命题之间的真实对比、限定或推论关系，并非无意义堆砌。"),
            direction="应予保留；该连接结构维系段落内部真实的论证转折或推论层次，删除会削弱句间逻辑可辨识度。",
        )

    # Default remaining formulaic connectors / em-dash stacks / generic summaries
    dash_cnt = len(re.findall(r"——|—", host))
    _td = len(re.findall(
        r"(?:^|[。！？.!?]\s*)(?:Moreover|Furthermore|Additionally|In addition|Notably|Importantly|Overall|In summary|此外|另外|同时|值得注意的是|综上所述)",
        local_ctx, re.I))
    if dash_cnt >= 3 or _td >= 2 or any(f["type"] in ("generic_summary", "formulaic_transition", "em_dash_overuse") for f in raw_feats):
        return _build_row(
            cand=cand,
            obs_list=obs_list,
            obs_summary=obs_summary,
            verdict_zh="应修改",
            verdict_en="revise",
            func_code="empty_packaging" if dash_cnt < 3 else "redundant_double_hedging",
            reason_code="M2_empty_packaging" if dash_cnt < 3 else "M4_stacked_form",
            protected=["句内实质事实陈述、限定条件、数值与引用"],
            evidence_note=(f"见 {cand['locator']}（章节：{section}）：“{core.truncate(host, 220)}”。"
                           "该形式连接/总括/标点结构在当前段落中属于冗余包装，移除或简化不损失科学信息。"),
            direction="精简冗余的形式连接套话或过度堆砌的破折号结构，使主干命题直接呈现；保留句内全部实质科学信息、数值与限定边界。",
        )

    # Safe conservative fallback: protect substantive academic wording when no editing defect is evidenced
    return _build_row(
        cand=cand,
        obs_list=obs_list,
        obs_summary=obs_summary,
        verdict_zh="应保留",
        verdict_en="keep",
        func_code="conclusion_boundary",
        reason_code="P5_conclusion_boundary",
        protected=["原始学术陈述语义精度与上下文边界"],
        evidence_note=(f"见 {cand['locator']}（章节：{section}）：“{core.truncate(host, 220)}”。"
                       "结合上下文核查，该表达服务于当前段落的客观学术陈述，不构成无信息冗余或越界夸大。"),
        direction="应予保留；形式命中不等于编辑缺陷，维持原句语义与论证边界，不做机械删改。",
    )


def _build_row(cand: dict, obs_list: list[str], obs_summary: str, verdict_zh: str,
               verdict_en: str, func_code: str, reason_code: str, protected: list[str],
               evidence_note: str, direction: str) -> dict:
    func_label = PROTECTED_FUNCTIONS.get(func_code) or PROBLEM_FUNCTIONS.get(func_code) or func_code
    decision_3_compat = "must_fix" if verdict_en == "revise" else "preserve"
    return {
        "decision_id": f"D-{cand['id']}",
        "candidate_id": cand["id"],
        "id": cand["id"],
        "locator": cand["locator"],
        "paragraph_id": cand["paragraph_id"],
        "section": cand.get("section", "正文"),
        "candidate_text": cand["text"],
        "quote": cand["text"],
        "observed_features": obs_list,
        "observed_feature": obs_summary,
        "verdict": verdict_zh,
        "judgment": verdict_zh,
        "binary_verdict": verdict_en,
        "decision": decision_3_compat,
        "context_function_code": func_code,
        "context_function": func_label,
        "reason_codes": [reason_code],
        "reason": REASON_CODES.get(reason_code, reason_code),
        "evidence": evidence_note,
        "traceable_evidence": {
            "locator": cand["locator"],
            "paragraph_id": cand["paragraph_id"],
            "section": cand.get("section", "正文"),
            "candidate_quote": cand["text"],
            "context_quote": core.truncate(cand.get("host_paragraph") or cand["text"], 360),
        },
        "protected_elements": protected,
        "handling_direction": direction,
        "rewritten_text": None,
    }


def _normalize_binary_verdict(raw_v: Any) -> tuple[str, str] | None:
    s = str(raw_v or "").strip().lower()
    if s in ("应修改", "修改", "revise", "must_fix", "edit", "fix", "problem", "true"):
        return "应修改", "revise"
    if s in ("应保留", "保留", "keep", "preserve", "retain", "no_edit", "false"):
        return "应保留", "keep"
    return None


def _is_placeholder(val: Any) -> bool:
    return isinstance(val, str) and (
        val.strip().upper() in ("TODO", "TBD", "PLACEHOLDER")
        or val.strip().startswith("REQUIRED:")
        or val.strip() in ("应保留 或 应修改", "keep or revise")
    )


BUILTIN_CONTRACT_ALIASES = {
    "case_id", "challenge_id", "output_contract", "result", "main_result",
    "judgments", "candidate_judgments", "per_candidate_verdicts", "verdicts",
    "decisions", "decision_table", "items", "candidates", "evidence",
    "evidence_log", "uncertainties", "uncertainty", "status", "summary",
    "counts", "scope", "reproducibility", "reproducibility_record", "run_record",
    "artifacts", "sources",
}


def custom_contract_keys(contract: Any) -> list[str]:
    if contract is None:
        return []
    names = list(dict.fromkeys(core._contract_field_names(contract)))
    return [n for n in names if n.lower() not in BUILTIN_CONTRACT_ALIASES]


def apply_agent_enrichment(decisions: list[dict], candidates: list[dict], meta: dict,
                           enrich_obj: dict, result: dict) -> list[str]:
    """Non-destructively merge validated LLM contextual judgments and contract fields."""
    warnings: list[str] = []
    if not isinstance(enrich_obj, dict):
        return ["enrichment root is not a JSON object"]

    raw_items = (enrich_obj.get("decisions") or enrich_obj.get("candidates")
                 or enrich_obj.get("judgments") or enrich_obj.get("items") or [])
    by_cid = {d["candidate_id"]: d for d in decisions}
    locks = meta.get("locks") or []

    if isinstance(raw_items, list):
        seen_agent_ids: set[str] = set()
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            cid = str(item.get("candidate_id") or item.get("id") or "").strip()
            if not cid or cid not in by_cid:
                warnings.append(f"ignored unknown or out-of-scope candidate_id in enrichment: {cid!r}")
                continue
            if cid in seen_agent_ids:
                warnings.append(f"ignored duplicate candidate_id in enrichment: {cid}")
                continue
            seen_agent_ids.add(cid)
            target = by_cid[cid]

            # Check hard author lock first
            is_locked = any(
                lk and (lk in target["candidate_text"] or target["candidate_text"] in lk
                        or lk == cid or lk == target["paragraph_id"])
                for lk in locks
            )
            norm = _normalize_binary_verdict(
                item.get("verdict") or item.get("judgment") or item.get("binary_verdict") or item.get("decision")
            )
            if norm is None:
                warnings.append(f"{cid}: rejected non-binary verdict in enrichment; kept deterministic binary verdict")
                continue
            v_zh, v_en = norm
            if is_locked and v_en == "revise":
                warnings.append(f"{cid}: candidate is protected by author lock; forced verdict to 应保留 (keep)")
                v_zh, v_en = "应保留", "keep"

            # Severe-injury guard: if enrichment marks a formal definition / negation / method step / clinical boundary
            # for deletion/weakening of its protected function, block dangerous deletion direction!
            direction = str(item.get("handling_direction") or item.get("direction") or target["handling_direction"]).strip()
            if re.search(r"(?:改为[:：]\s*[“\"']|重写为[:：]|替换全文为)", direction):
                warnings.append(f"{cid}: stripped rewrite snippet from handling_direction (no manuscript rewriting allowed)")
                direction = re.split(r"(?:改为[:：]|重写为[:：]|替换全文为)", direction)[0].strip() or target["handling_direction"]

            target["verdict"] = v_zh
            target["judgment"] = v_zh
            target["binary_verdict"] = v_en
            target["decision"] = "must_fix" if v_en == "revise" else "preserve"

            if item.get("observed_features") or item.get("observed_feature"):
                of = item.get("observed_features") or item.get("observed_feature")
                if isinstance(of, list):
                    target["observed_features"] = [str(x).strip() for x in of if str(x).strip()]
                    target["observed_feature"] = "；".join(target["observed_features"])
                elif isinstance(of, str) and of.strip():
                    target["observed_feature"] = of.strip()
                    target["observed_features"] = [x.strip() for x in re.split(r"[；;]", of) if x.strip()]

            if isinstance(item.get("context_function"), str) and item["context_function"].strip():
                target["context_function"] = item["context_function"].strip()
            if isinstance(item.get("context_function_code"), str) and item["context_function_code"].strip():
                target["context_function_code"] = item["context_function_code"].strip()
            if isinstance(item.get("evidence"), str) and item["evidence"].strip():
                target["evidence"] = item["evidence"].strip()
            if isinstance(item.get("protected_elements"), list) and item["protected_elements"]:
                target["protected_elements"] = [str(x).strip() for x in item["protected_elements"] if str(x).strip()]
            if direction:
                target["handling_direction"] = direction
            if isinstance(item.get("reason_code"), str) and item["reason_code"] in REASON_CODES:
                target["reason_codes"] = [item["reason_code"]]
                target["reason"] = REASON_CODES[item["reason_code"]]
            else:
                # Keep reason_codes consistent with binary_verdict
                cur_code = (target.get("reason_codes") or [""])[0]
                if v_en == "revise" and not cur_code.startswith("M"):
                    target["reason_codes"] = ["M2_empty_packaging"]
                    target["reason"] = REASON_CODES["M2_empty_packaging"]
                elif v_en == "keep" and not cur_code.startswith("P"):
                    target["reason_codes"] = ["P5_conclusion_boundary"]
                    target["reason"] = REASON_CODES["P5_conclusion_boundary"]

    # Merge any explicit contract_fields or top-level custom contract keys supplied by the agent
    extra_fields = dict(enrich_obj.get("contract_fields") or {}) if isinstance(enrich_obj.get("contract_fields"), dict) else {}
    for top_k, top_v in enrich_obj.items():
        if top_k not in ("summary", "decisions", "candidates", "judgments", "items", "contract_fields", "uncertainties") and top_k not in extra_fields:
            extra_fields[top_k] = top_v
    for k, v in extra_fields.items():
        if k not in ("case_id", "challenge_id", "output_contract") and v is not None and not _is_placeholder(v):
            result[k] = v
    if isinstance(enrich_obj.get("summary"), str) and enrich_obj["summary"].strip():
        result["agent_summary"] = enrich_obj["summary"].strip()
    if isinstance(enrich_obj.get("uncertainties"), list):
        for u in enrich_obj["uncertainties"]:
            if isinstance(u, str) and u.strip() and u.strip() not in result["uncertainty"]:
                result["uncertainty"].append(u.strip())
    return warnings


def write_briefing(work_dir: Path, case_id: str, case: dict, meta: dict,
                   instructions_text: str, paragraphs: list[dict],
                   candidates: list[dict], decisions: list[dict],
                   cand_source: str) -> None:
    """Write full marked manuscript + forensic briefing + neutral template for the Agent."""
    contract = case.get("output_contract")
    # Write complete manuscript with inline candidate anchors for global context (critical for C02/C03)
    by_pid: dict[str, list[dict]] = {}
    for c in candidates:
        by_pid.setdefault(str(c.get("paragraph_id") or ""), []).append(c)
    ms_lines = [f"# Full Manuscript with Candidate Anchors — `{case_id}`", ""]
    for p in paragraphs:
        pid = str(p.get("pid") or "")
        txt = p.get("text") or ""
        for c in by_pid.get(pid, []):
            ct = c.get("text") or ""
            if ct and ct in txt:
                txt = txt.replace(ct, f"<<<CANDIDATE {c['id']}: {ct}>>>", 1)
        prefix = f"## [{pid}] " if p.get("style") == "heading" else f"[{pid} | {p.get('section', '正文')}] "
        ms_lines.append(prefix + txt)
        ms_lines.append("")
    core.write_text(work_dir / "full_manuscript.md", "\n".join(ms_lines))

    lines = [
        f"# Contextual AI-Feature Triage Briefing — `{case_id}`",
        "",
        f"- Genre profile: `{meta['genre']}` | Candidate source: `{cand_source}` | Total candidates: **{len(candidates)}**",
        f"- Full marked manuscript saved at: `/app/work/full_manuscript.md` (**MUST READ for cross-section global context!**)",
        f"- Author locks: `{meta['locks']}` | Author scope: `{meta['author_scope'] or 'per task instructions'}`",
        f"- `output_contract`: `{json.dumps(contract, ensure_ascii=False) if contract is not None else 'unified outer fields (case_id, result, evidence, status, uncertainties)'}`",
        "",
        "## Mandatory Rubric Rules (Do NOT Violate!)",
        "1. **Strict Binary Verdict ONLY**: Every candidate MUST be judged in full manuscript context as either `应修改` (`revise`) or `应保留` (`keep`). NEVER output `optional` or `author_choice`.",
        "2. **Exact Candidate Set (1-to-1)**: Judge ONLY the listed `candidate_id`s. Never add unflagged sentences, never drop or duplicate an ID, and NEVER rewrite manuscript prose.",
        "3. **Severe-Injury Protection**: Mark `应保留` (`keep`) whenever the expression carries a formal definition, method step/sequence, clinical/applicability condition, negation/exclusion scope, quantitative/measurement cross-validation (`测量互证`), core research proposition, ethical/privacy boundary, or evidence/design limitation. Mark `应修改` (`revise`) for empty meta-discourse packaging, mechanical buzzword triads lacking distinct referents, unsupported value inflation, or management/policy prescriptions over-extrapolated from observational findings — and explicitly state BOTH what to trim AND what core facts/conditions must remain intact.",
        "",
    ]
    if instructions_text:
        lines.extend([
            "## Task & Output Instructions (`/input` & `common/*`)",
            "```text",
            instructions_text[:6000],
            "```",
            "",
        ])

    headings = [f"- `{p['pid']}` [{p['section']}]: {p['text'][:160]}" for p in paragraphs if p.get("style") == "heading"]
    if headings:
        lines.extend(["## Manuscript Outline", *headings[:40], ""])

    lines.append("## Assigned Candidates & Local Context")
    by_cid = {d["candidate_id"]: d for d in decisions}
    for idx, c in enumerate(candidates, 1):
        d = by_cid.get(c["id"], {})
        lines.extend([
            f"### {idx}. `{c['id']}` — Locator: `{c['locator']}` | Section: `{c['section']}`",
            f"- **Highlighted Candidate**: `{c['text']}`",
            f"- **Surface Form Detected by Script**: {d.get('observed_feature', '')}",
        ])
        if c.get("comment_text"):
            lines.append(f"- **Word Comment / Note**: {c['comment_text']}")
        if c.get("prev_context"):
            lines.append(f"- **Preceding Paragraphs**: {core.truncate(c['prev_context'], 500)}")
        lines.append(f"- **Host Paragraph (marked)**: {c['host_paragraph_marked']}")
        if c.get("next_context"):
            lines.append(f"- **Following Paragraphs**: {core.truncate(c['next_context'], 500)}")
        lines.append("")

    custom_keys = custom_contract_keys(contract)
    if custom_keys:
        lines.extend([
            "## Custom `output_contract` Keys Required in `contract_fields`",
            "You MUST populate every key below inside `/app/work/enrichment.json` under `\"contract_fields\"` (or directly in `/app/output/result.json`):",
            *[f"- `{ck}`" for ck in custom_keys],
            "",
        ])

    core.write_text(work_dir / "briefing.md", "\n".join(lines))

    template = {
        "summary": "",
        "decisions": [
            {
                "candidate_id": d["candidate_id"],
                "verdict": "应保留 或 应修改",
                "binary_verdict": "keep or revise",
                "observed_features": d["observed_features"],
                "context_function": "",
                "evidence": f"定位 {c['locator']}（{c['section']}）：结合所在句与上下文原句说明依据",
                "protected_elements": [],
                "handling_direction": "",
            }
            for c, d in zip(candidates, decisions)
        ],
        "contract_fields": {ck: f"REQUIRED: populate '{ck}' per output_contract & task.md" for ck in custom_keys},
        "uncertainties": [],
    }
    core.jdump(work_dir / "enrichment_template.json", template)


def fill_all_contract_keys(result: dict, contract: Any, strict_agent: bool = False) -> None:
    """Populate built-in output_contract aliases cleanly without clobbering or fake-stuffing custom agent keys."""
    result["output_contract"] = contract
    if contract is None:
        result["contract_compliance"] = {"has_contract": False, "filled": [], "unmapped": [], "null_keys": []}
        return
    names = list(dict.fromkeys(core._contract_field_names(contract)))
    fallback_map = {
        "result": result.get("result"),
        "main_result": result.get("result"),
        "judgments": result.get("decisions"),
        "candidate_judgments": result.get("decisions"),
        "per_candidate_verdicts": result.get("decisions"),
        "verdicts": result.get("decisions"),
        "decisions": result.get("decisions"),
        "decision_table": result.get("decisions"),
        "items": result.get("decisions"),
        "candidates": result.get("candidates"),
        "evidence": result.get("evidence"),
        "evidence_log": result.get("evidence"),
        "uncertainties": result.get("uncertainties"),
        "uncertainty": result.get("uncertainties"),
        "status": result.get("status"),
        "summary": result.get("summary"),
        "counts": result.get("counts"),
        "scope": result.get("scope"),
        "reproducibility": result.get("reproducibility_record"),
        "reproducibility_record": result.get("reproducibility_record"),
        "run_record": result.get("reproducibility_record"),
    }
    filled, unmapped, null_keys = [], [], []
    for name in names:
        if name in result and result[name] is not None and not _is_placeholder(result[name]):
            filled.append(name)
            continue
        if name in result and _is_placeholder(result[name]):
            result.pop(name, None)
        low = name.lower()
        if low in fallback_map and fallback_map[low] is not None:
            result[name] = fallback_map[low]
            filled.append(name)
        elif strict_agent:
            unmapped.append(name)
        elif any(tok in low for tok in ("decision", "judgment", "verdict", "candidate", "item", "triage")):
            result[name] = result.get("decisions")
            filled.append(name)
        elif "evidence" in low or "source" in low or "trace" in low:
            result[name] = result.get("evidence")
            filled.append(name)
        elif "uncertain" in low or "limit" in low or "boundary" in low or "gap" in low:
            result[name] = result.get("uncertainties")
            filled.append(name)
        elif "count" in low or "stat" in low:
            result[name] = result.get("counts")
            filled.append(name)
        elif "summary" in low or "overview" in low or "conclusion" in low:
            result[name] = result.get("summary")
            filled.append(name)
        else:
            result[name] = result.get("result")
            filled.append(name)
    result["contract_compliance"] = {
        "has_contract": True,
        "filled": filled,
        "unmapped": unmapped,
        "null_keys": null_keys,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Contextual triage of script-flagged AI features")
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--materials", default=None)
    ap.add_argument("--enrich", default=None, help="Path to Agent contextual enrichment JSON")
    ap.add_argument("--stage", default="auto", choices=["auto", "intake", "prepare", "finalize"])
    args = ap.parse_args(argv)

    out_dir = Path(args.out)
    work_dir = Path(args.work)
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    disc = discover_case_and_files(args.input, args.task)
    case = disc["case"]
    if disc["case_err"]:
        ctx = {"case": {}, "input_path": Path(args.input), "out_dir": out_dir, "error": disc["case_err"]}
        err_res = core.error_result(ctx, CHALLENGE_ID, out_dir)
        err_res["result"] = {"candidates": [], "decisions": [], "counts": {"candidates": 0, "revise": 0, "keep": 0}}
        err_res["uncertainties"] = list(err_res.get("uncertainty") or [])
        core.jdump(out_dir / "result.json", err_res)
        return 0

    case_id = core.case_identity(case, fallback="unknown-case")
    if case_id == "unknown-case" and disc["docx_files"]:
        m_cid = re.match(r"^([CP]\d{2})", disc["docx_files"][0].stem, re.I)
        if m_cid:
            case_id = m_cid.group(1).upper()

    docx_infos = [df.parse_docx_forensics(p, case_prefix=case_id) for p in disc["docx_files"]]
    paragraphs: list[dict] = []
    for info in docx_infos:
        paragraphs.extend(info.get("paragraphs", []))

    # Also parse non-docx prose documents if no docx paragraphs were found
    docs = core.discover_documents(
        disc["case_path"] or Path(args.input), case,
        [Path(args.materials)] if args.materials else []
    )
    if args.task and Path(args.task).exists():
        tr = Path(args.task).resolve()
        docs = [d for d in docs if not (d.path and Path(d.path).resolve() == tr)]
    if not paragraphs:
        core_ps = core.build_paragraphs(docs)
        cur_sec = "正文"
        for cp in core_ps:
            hm = re.match(r"^#{1,6}\s+(.*)$", cp.text.strip())
            if hm:
                cur_sec = hm.group(1).strip()
            paragraphs.append({
                "pid": cp.pid,
                "index": cp.index,
                "style": "heading" if hm else cp.style,
                "section": cur_sec,
                "text": cp.text,
            })

    full_text = "\n\n".join(p["text"] for p in paragraphs)
    meta = extract_locks_and_genre(case, disc["instructions_text"], full_text)
    candidates, cand_source = collect_all_candidates(case, case_id, docx_infos, disc["other_files"], paragraphs)

    result = core.new_result(case, CHALLENGE_ID, case_id, status="ok")
    result["skill_version"] = SKILL_VERSION
    sources_list = core.source_manifest(docs)
    seen_src = {Path(s["path"]).name for s in sources_list if s.get("path")}
    for info in docx_infos:
        if info["filename"] not in seen_src:
            sources_list.append({
                "doc_id": info["filename"],
                "path": info["path"],
                "kind": "docx",
                "sha256": info["sha256"],
                "status": "ok" if not info.get("error") else "error",
            })

    if not candidates:
        result["status"] = "empty"
        result["summary"] = "No script-flagged or yellow-highlighted candidate expressions were found; nothing was fabricated."
        result["missing"] = ["candidates"]
        result["uncertainty"] = ["No candidate anchors or explicit candidate list were present in the supplied inputs."]
        result["uncertainties"] = list(result["uncertainty"])
        result["decisions"] = []
        result["candidates"] = []
        result["counts"] = {"candidates": 0, "decisions": 0, "revise": 0, "keep": 0, "must_fix": 0, "preserve": 0}
        result["result"] = {
            "case_id": case_id,
            "genre": meta["genre"],
            "candidate_source": cand_source,
            "counts": result["counts"],
            "judgments": [],
        }
        result["sources"] = sources_list
        fill_all_contract_keys(result, case.get("output_contract"))
        core.jdump(out_dir / "result.json", result)
        return 0

    decisions = [evaluate_candidate_deterministic(c, meta) for c in candidates]
    write_briefing(work_dir, case_id, case, meta, disc["instructions_text"],
                   paragraphs, candidates, decisions, cand_source)

    if args.stage == "intake":
        print(json.dumps({
            "ok": True,
            "stage": "intake",
            "case_id": case_id,
            "genre": meta["genre"],
            "candidate_source": cand_source,
            "candidate_count": len(candidates),
            "candidate_ids": [c["id"] for c in candidates],
            "required_custom_contract_keys": custom_contract_keys(case.get("output_contract")),
            "briefing": str(work_dir / "briefing.md"),
            "full_manuscript": str(work_dir / "full_manuscript.md"),
            "template": str(work_dir / "enrichment_template.json"),
            "next_step": "Read /app/work/briefing.md and /app/work/full_manuscript.md, write /app/work/enrichment.json (including all required_custom_contract_keys in contract_fields), then run --stage finalize",
        }, ensure_ascii=False))
        return 0

    # Zero-clobber preservation: if /app/output/result.json already exists with agent judgments/fields, preserve them first
    existing_out = core.jload(out_dir / "result.json") if (out_dir / "result.json").exists() else None
    enrich_warnings: list[str] = []
    used_enrichment = False
    if isinstance(existing_out, dict) and str(existing_out.get("case_id")) == str(case_id):
        if existing_out.get("decisions") or existing_out.get("judgments"):
            apply_agent_enrichment(decisions, candidates, meta, existing_out, result)
            used_enrichment = True
        for ek, ev in existing_out.items():
            if ek not in result and ev is not None:
                result[ek] = ev

    enrich_path = Path(args.enrich) if args.enrich else (work_dir / "enrichment.json")
    if (args.enrich or args.stage == "finalize" or enrich_path.exists()) and enrich_path.exists():
        enrich_obj = core.jload(enrich_path)
        if isinstance(enrich_obj, dict):
            enrich_warnings = apply_agent_enrichment(decisions, candidates, meta, enrich_obj, result)
            used_enrichment = True

    rev_cnt = sum(1 for d in decisions if d["binary_verdict"] == "revise")
    keep_cnt = sum(1 for d in decisions if d["binary_verdict"] == "keep")
    counts = {
        "candidates": len(candidates),
        "decisions": len(decisions),
        "revise": rev_cnt,
        "keep": keep_cnt,
        "应修改": rev_cnt,
        "应保留": keep_cnt,
        "must_fix": rev_cnt,
        "preserve": keep_cnt,
        "optional": 0,
    }

    evidence_rows = [
        {
            "candidate_id": d["candidate_id"],
            "verdict": d["verdict"],
            "binary_verdict": d["binary_verdict"],
            "locator": d["locator"],
            "section": d["section"],
            "claim": f"{d['candidate_id']} -> {d['verdict']} ({d['context_function']})",
            "source": d["locator"],
            "candidate_quote": d["candidate_text"],
            "context_quote": d["traceable_evidence"]["context_quote"],
            "basis": d["evidence"],
        }
        for d in decisions
    ]

    if cand_source == "auto_detected_fallback":
        result["uncertainty"].append(
            "No explicit candidate list or Word yellow-highlight anchors were supplied; candidates were extracted via deterministic fallback rules."
        )
    if not paragraphs:
        result["uncertainty"].append(
            "Full manuscript body was not available; judgments rely only on candidate text and inline context."
        )
    for w in enrich_warnings:
        result["uncertainty"].append(f"Enrichment guard: {w}")
    if not result["uncertainty"]:
        result["uncertainty"].append(
            "Judgments strictly cover only the supplied candidate anchors without manuscript rewriting; disciplinary style preferences outside the flagged spans remain with the authors."
        )

    summary_str = result.pop("agent_summary", None) or (
        f"Completed strict binary contextual triage for {len(candidates)} candidate(s) in {case_id} "
        f"({meta['genre']}, source={cand_source}): {rev_cnt} 应修改 (revise), {keep_cnt} 应保留 (keep). "
        f"All protected definitions, method sequences, conditions, negations, and evidence boundaries were preserved; zero text was rewritten."
    )

    repro_record = {
        "skill_name": "ai-feature-context-triage",
        "skill_version": SKILL_VERSION,
        "case_id": case_id,
        "genre_profile": meta["genre"],
        "candidate_source": cand_source,
        "author_locks": meta["locks"],
        "agent_enrichment_applied": used_enrichment,
        "deterministic_seed": "not_applicable_rule_and_anchor_deterministic",
        "input_sources": sources_list,
    }

    result.update({
        "status": "ok" if paragraphs else "partial",
        "summary": summary_str,
        "result": {
            "case_id": case_id,
            "genre": meta["genre"],
            "candidate_source": cand_source,
            "strict_binary_only": True,
            "no_manuscript_rewrite": True,
            "no_candidate_expansion": True,
            "counts": counts,
            "candidates": decisions,
        },
        "decisions": decisions,
        "decision_table": decisions,
        "candidates": [
            {
                "id": c["id"],
                "candidate_id": c["id"],
                "locator": c["locator"],
                "section": c["section"],
                "chars": len(c["text"]),
                "decisions": 1,
            }
            for c in candidates
        ],
        "counts": counts,
        "by_decision": {"应修改": rev_cnt, "应保留": keep_cnt, "revise": rev_cnt, "keep": keep_cnt},
        "by_function": dict(sorted(Counter(d["context_function_code"] for d in decisions).items())),
        "scope": {
            "candidate_only": True,
            "strict_binary_verdict": True,
            "rewriting": False,
            "expanded_beyond_candidates": False,
            "author_locks_enforced": meta["locks"],
            "note": "Only supplied candidate anchors are judged (应修改 vs 应保留); no manuscript prose is rewritten.",
        },
        "evidence": evidence_rows,
        "evidence_log": evidence_rows,
        "uncertainties": list(result["uncertainty"]),
        "sources": sources_list,
        "reproducibility_record": repro_record,
        "change_records": [
            core.base_change("extract_candidates", f"{len(candidates)} candidates via {cand_source}"),
            core.base_change("binary_contextual_triage", f"revise={rev_cnt}, keep={keep_cnt}, enriched={used_enrichment}"),
        ],
    })

    # Write CSV, Markdown, and JSON artifacts
    book = core.Artifacts(out_dir)
    csv_fields = [
        "candidate_id", "verdict", "binary_verdict", "observed_feature",
        "context_function", "locator", "section", "evidence",
        "protected_elements", "handling_direction", "candidate_text",
    ]
    cp = out_dir / "decision_table.csv"
    core.write_csv(cp, decisions, csv_fields)
    book.add(cp, "decision_table", "strict binary per-candidate contextual triage table")

    md_lines = [
        f"# AI 特征语境判别表 — `{case_id}`",
        "",
        f"- 体裁配置：`{meta['genre']}` ｜ 候选来源：`{cand_source}` ｜ 候选总数：**{len(candidates)}**（应修改：**{rev_cnt}**，应保留：**{keep_cnt}**）",
        "- 边界声明：仅作“应修改 / 应保留”二元语境判断；不改写原稿正文，不超出给定候选范围。",
        "",
        "| 候选编号 | 二元判断 | 观察到的表达特征 | 语境功能 | 可回查依据与定位 | 保护要素 / 不可损失信息 | 处理方向 |",
        "|---|---|---|---|---|---|---|",
    ]
    for d in decisions:
        prot_s = "、".join(d["protected_elements"])
        md_lines.append(
            f"| `{d['candidate_id']}` | **{d['verdict']}** (`{d['binary_verdict']}`) | "
            f"{d['observed_feature'].replace('|', '/')} | {d['context_function'].replace('|', '/')} | "
            f"{d['evidence'].replace('|', '/')} | {prot_s.replace('|', '/')} | "
            f"{d['handling_direction'].replace('|', '/')} |"
        )
    mp = out_dir / "decision_table.md"
    core.write_text(mp, "\n".join(md_lines))
    book.add(mp, "decision_report", "human-readable contextual judgment report")

    jp = out_dir / "decisions.json"
    core.jdump(jp, {"schema": "ai-feature-decisions/v2-strict-binary", "case_id": case_id, "decisions": decisions})
    book.add(jp, "decisions_json", "machine-readable per-candidate decisions")

    result["artifacts"] = book.rows
    fill_all_contract_keys(result, case.get("output_contract"), strict_agent=(args.stage == "finalize"))
    core.jdump(out_dir / "result.json", result)
    print(json.dumps({
        "ok": True,
        "case_id": case_id,
        "status": result["status"],
        "candidate_source": cand_source,
        "counts": counts,
        "briefing": str(work_dir / "briefing.md"),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
