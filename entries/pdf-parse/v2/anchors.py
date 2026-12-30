"""anchors.py：核对解析结果清单的定位、页范围、状态、表格行列、公式与图引用配对、必需元素覆盖。只用标准库。"""

import re

STATUS = {"resolved", "unresolved"}
CATEGORIES = ("text", "sections", "tables", "figures", "equations", "references")
FIG_MENTION = re.compile(r"(?i)(?<![A-Za-z])(?:fig(?:ure)?s?\.?|图)\s*([A-Za-z]?\d+[A-Za-z]?)")


def _issue(code, category=None, eid=None, detail=None):
    return {"code": code, "category": category, "id": eid, "detail": detail}


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _num(s):
    """公式编号归一：去掉 Eq./Equation 前缀、括号与空白，如 Eq. (1) 与 (1) 都得到 1。"""
    s = str(s or "").strip()
    s = re.sub(r"(?i)^(?:eq(?:uation)?s?\.?\s*)", "", s)
    return s.strip().strip("()[]{}").strip()


def _figkey(s):
    """图编号归一：取第一段可带前导字母的数字并大写，如 Figure S1 得到 S1，Fig. 12a 得到 12。"""
    m = re.search(r"([A-Za-z]?\d+)", str(s or ""))
    return m.group(1).upper() if m else ""


def _is_empty(category, e):
    if category == "text":
        return str(e.get("text") or "").strip() == ""
    if category == "sections":
        return str(e.get("title") or e.get("text") or "").strip() == ""
    if category == "equations":
        return str(e.get("latex") or e.get("text") or "").strip() == ""
    if category == "figures":
        return str(e.get("caption") or "").strip() == ""
    if category == "references":
        return str(e.get("text") or "").strip() == ""
    if category == "tables":
        header = e.get("header")
        return not isinstance(header, list) or len(header) == 0
    return False


def _text_from_blocks(d):
    """把 extract.py 的页块 JSON（pages[].blocks）转成 text 类元素：块 id 作 id 与 block，role 作 kind。"""
    out = []
    for pg in d.get("pages") or []:
        if not isinstance(pg, dict):
            continue
        page = pg.get("page")
        for b in pg.get("blocks") or []:
            if not isinstance(b, dict):
                continue
            bid = b.get("id")
            role = b.get("role")
            kind = role.strip() if isinstance(role, str) and role.strip() else "body"
            text = b.get("text")
            if text is None:
                text = ""
            elif not isinstance(text, str):
                text = str(text)
            out.append({"id": bid, "page": page, "block": bid, "kind": kind, "status": "resolved", "text": text})
    return out


def run(d):
    issues = []
    gaps = []
    uncertain = []
    if not isinstance(d, dict):
        d = {}

    # 兼容两种输入：六类清单 JSON，或 extract.py 的页块 JSON（含 pages 且没有六类数组时把每块当作 text 元素）
    blocks_mode = isinstance(d.get("pages"), list) and not any(k in d for k in CATEGORIES)
    if blocks_mode:
        pages_in = d.get("pages")
        d = dict(d)
        d.pop("pages", None)
        d["text"] = _text_from_blocks({"pages": pages_in})
        if "required" not in d:
            d["required"] = []

    page_count = d.get("page_count")
    if not _is_int(page_count):
        issues.append(_issue("page_count_missing", detail="page_count 缺失或不是整数，跳过页范围检查"))
        page_count = None

    cats = {}
    for c in CATEGORIES:
        v = d.get(c)
        if v is None:
            cats[c] = []
        elif isinstance(v, list):
            cats[c] = v
        else:
            cats[c] = []
            issues.append(_issue("invalid_input", category=c, detail="类别不是数组"))

    required = d.get("required")
    if required is None:
        issues.append(_issue("required_missing", detail="required 缺失，无法判定缺项"))
        required = []
    elif not isinstance(required, list):
        issues.append(_issue("invalid_input", detail="required 不是数组"))
        required = []

    eq_refs = d.get("equation_refs")
    if eq_refs is None:
        eq_refs = []
    elif not isinstance(eq_refs, list):
        issues.append(_issue("invalid_input", category="equations", detail="equation_refs 不是数组"))
        eq_refs = []

    seen_ids = {}
    counts = {}
    for c in CATEGORIES:
        items = cats[c]
        total = len(items)
        located = resolved = unresolved = 0
        for k, e in enumerate(items):
            if not isinstance(e, dict):
                issues.append(_issue("invalid_element", c, None, {"index": k, "reason": "不是对象"}))
                continue
            eid = e.get("id")
            if eid is None or (isinstance(eid, str) and not eid.strip()):
                issues.append(_issue("missing_id", c, None, {"index": k}))
            elif not isinstance(eid, str):
                issues.append(_issue("missing_id", c, None, {"index": k, "reason": "id 不是字符串"}))
                eid = str(eid)
            elif eid in seen_ids:
                issues.append(_issue("duplicate_id", c, eid, {"first_category": seen_ids[eid]}))
            else:
                seen_ids[eid] = c

            page = e.get("page")
            page_ok = False
            if not _is_int(page):
                issues.append(_issue("page_invalid", c, eid, {"page": page}))
            elif page_count is not None and not (1 <= page <= page_count):
                issues.append(_issue("page_out_of_range", c, eid, {"page": page, "page_count": page_count}))
            else:
                page_ok = True

            loc = None
            for fld in ("block", "section", "locator"):
                v = e.get(fld)
                if v is not None and str(v).strip() != "":
                    loc = v
                    break
            loc_ok = loc is not None
            if not loc_ok:
                issues.append(_issue("missing_locator", c, eid, {"fields": ["block", "section", "locator"]}))
            if page_ok and loc_ok:
                located += 1

            status = e.get("status")
            if status is None:
                issues.append(_issue("missing_status", c, eid))
            elif status not in STATUS:
                issues.append(_issue("invalid_status", c, eid, {"status": status}))
            elif status == "unresolved":
                unresolved += 1
                uncertain.append({"kind": c, "id": eid, "reason": e.get("reason") or "unresolved"})
            else:
                resolved += 1

            if c == "tables":
                header = e.get("header")
                rows = e.get("rows")
                if status == "resolved":
                    if not isinstance(header, list) or len(header) == 0:
                        issues.append(_issue("header_missing", c, eid))
                    elif any(not isinstance(h, str) or not h.strip() for h in header):
                        issues.append(_issue("header_invalid", c, eid, {"header": header}))
                    if not isinstance(rows, list):
                        issues.append(_issue("rows_missing", c, eid))
                if isinstance(header, list) and len(header) > 0 and isinstance(rows, list):
                    for r_i, row in enumerate(rows):
                        if not isinstance(row, list) or len(row) != len(header):
                            issues.append(_issue("row_width", c, eid, {
                                "row": r_i,
                                "cells": len(row) if isinstance(row, list) else None,
                                "header": len(header),
                            }))
            elif status == "resolved" and _is_empty(c, e):
                issues.append(_issue("empty_not_unresolved", c, eid))

        counts[c] = {"total": total, "located": located, "resolved": resolved, "unresolved": unresolved}

    # 公式编号与引用编号成对
    eq_numbers = {}
    for e in cats["equations"]:
        if not isinstance(e, dict):
            continue
        n = _num(e.get("number"))
        if n:
            eq_numbers.setdefault(n, e.get("id"))
    ref_numbers = {}
    for r_i, r in enumerate(eq_refs):
        if not isinstance(r, dict):
            issues.append(_issue("invalid_element", "equations", None, {"index": r_i, "reason": "引用项不是对象"}))
            continue
        if r.get("page") is not None:
            if not _is_int(r.get("page")):
                issues.append(_issue("ref_page_invalid", "equations", r.get("block"), {"page": r.get("page")}))
            elif page_count is not None and not (1 <= r["page"] <= page_count):
                issues.append(_issue("ref_page_out_of_range", "equations", r.get("block"), {"page": r["page"]}))
        if r.get("block") is None or str(r.get("block")).strip() == "":
            issues.append(_issue("ref_missing_locator", "equations", None, {"index": r_i}))
        n = _num(r.get("number"))
        if not n:
            issues.append(_issue("invalid_ref", "equations", r.get("block"), {"reason": "编号为空"}))
            continue
        ref_numbers.setdefault(n, []).append(r)
    for n, rs in ref_numbers.items():
        if n not in eq_numbers:
            for r in rs:
                issues.append(_issue("dangling_equation_ref", "equations", r.get("block"), {"number": n}))
    for n, eid in eq_numbers.items():
        if n not in ref_numbers:
            uncertain.append({"kind": "equation", "id": eid, "reason": "no in-text reference for " + n})

    # 图题注与正文引用配对
    fig_keys = {}
    for e in cats["figures"]:
        if not isinstance(e, dict):
            continue
        eid = e.get("id")
        key = _figkey(e.get("label") or e.get("caption"))
        if not key:
            issues.append(_issue("missing_figure_label", "figures", eid))
            continue
        fig_keys.setdefault(key, eid)
        if e.get("status") == "resolved":
            caption = str(e.get("caption") or "")
            has_word = ("fig" in caption.lower()) or ("图" in caption)
            nums = {_figkey(m.group(1)) for m in re.finditer(r"([A-Za-z]?\d+)", caption)}
            if caption and (not has_word or key not in nums):
                issues.append(_issue("caption_mismatch", "figures", eid, {
                    "label": e.get("label"), "caption_head": caption[:60]}))
    mentions = {}
    for e in cats["text"]:
        if not isinstance(e, dict):
            continue
        t = str(e.get("text") or "")
        for m in FIG_MENTION.finditer(t):
            key = _figkey(m.group(1))
            if key:
                mentions.setdefault(key, []).append(e.get("id"))
    if not blocks_mode:
        # 页块模式下没有图表清单，正文里的 Figure 提及不判悬空，避免把提取稿的每处引用都报成问题
        for key, ids in mentions.items():
            if key not in fig_keys:
                for bid in ids:
                    issues.append(_issue("dangling_figure_ref", "figures", bid, {"figure": key}))
        for key, fid in fig_keys.items():
            if key not in mentions:
                uncertain.append({"kind": "figure", "id": fid, "reason": "no in-text citation for Figure " + key})

    # 必需元素与缺口
    for req in required:
        if not isinstance(req, str):
            issues.append(_issue("invalid_required", detail=str(req)))
            continue
        if req in CATEGORIES:
            if len(cats[req]) == 0:
                gaps.append({"kind": "category", "category": req, "reason": "required category is empty"})
        elif req.startswith("text:"):
            kind = req.split(":", 1)[1].strip()
            found = any(isinstance(e, dict) and e.get("kind") == kind for e in cats["text"])
            if not found:
                gaps.append({"kind": "text_kind", "category": "text", "text_kind": kind,
                             "reason": "required text kind is missing"})
        else:
            issues.append(_issue("invalid_required", detail=req))

    coverage = {}
    for c in CATEGORIES:
        n = counts[c]
        req_flag = c in required or (c == "text" and any(
            isinstance(r, str) and r.startswith("text:") for r in required))
        coverage[c] = {
            "total": n["total"],
            "located": n["located"],
            "resolved": n["resolved"],
            "unresolved": n["unresolved"],
            "located_rate": round(n["located"] / n["total"], 3) if n["total"] else None,
            "resolved_rate": round(n["resolved"] / n["total"], 3) if n["total"] else None,
            "required": req_flag,
        }

    stats = {
        "pages": page_count,
        "elements": sum(n["total"] for n in counts.values()),
        "issues": len(issues),
        "gaps": len(gaps),
        "uncertain": len(uncertain),
    }
    return {
        "issues": issues,
        "gaps": gaps,
        "uncertain": uncertain,
        "coverage": coverage,
        "stats": stats,
    }


if __name__=="__main__":
    import json
    import sys
    from pathlib import Path

    data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
    print(json.dumps(run(data), ensure_ascii=False, indent=2, allow_nan=False))
