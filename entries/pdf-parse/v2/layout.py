"""layout.py：逐页核对解析块的阅读顺序、唯一块 id、页眉页脚候选、相邻块串行与重复。只用标准库。"""

FURNITURE_ROLES = {"header", "footer"}
SKIP_SENTENCE_ROLES = {"title", "heading", "equation", "table", "header", "footer"}
SENT_END = ".!?。！？…"
CLOSERS = "\"'”’)]}）】》」』"
OPENERS = "\"'“‘([{（【《「『"
HYPHENS = ("-", "‐", "–", "—")
EPS = 0.5


def _norm(t):
    return " ".join(str(t or "").split())


def _furn_key(t):
    """空白归一后把连续数字视为同一占位，用于匹配带不同页码的重复页眉页脚。"""
    out = []
    for ch in _norm(t):
        c = "#" if ch.isdigit() else ch
        if c == "#" and out and out[-1] == "#":
            continue
        out.append(c)
    return "".join(out)


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _starts_lower(t):
    s = t.lstrip(OPENERS)
    return bool(s) and s[0].isascii() and s[0].islower()


def _overlap(a, b):
    """a 的最长后缀同时是 b 的前缀，返回共享字符数（不足 30 返回 0）。"""
    m = min(len(a), len(b))
    for k in range(m, 29, -1):
        if a[-k:] == b[:k]:
            return k
    return 0


def _issue(code, page=None, block=None, detail=None):
    return {"code": code, "page": page, "block": block, "detail": detail}


def run(d):
    issues = []
    if not isinstance(d, dict):
        d = {}
    pages_in = d.get("pages")
    if not isinstance(pages_in, list):
        pages_in = []
        issues.append(_issue("invalid_input", detail="pages 缺失或不是数组"))
    tol = d.get("y_tolerance", EPS)
    if not _is_num(tol):
        tol = EPS

    normalized = []
    index = {}
    seen = set()
    last_page = None

    for pg in pages_in:
        if not isinstance(pg, dict):
            issues.append(_issue("invalid_input", detail="page 项不是对象"))
            continue
        p = pg.get("page")
        raw_blocks = pg.get("blocks")
        if not isinstance(raw_blocks, list):
            raw_blocks = []
            issues.append(_issue("invalid_input", page=p, detail="blocks 缺失或不是数组"))
        if not _is_int(p):
            issues.append(_issue("page_invalid", page=p, detail="page 不是整数"))
        elif last_page is not None and p <= last_page:
            issues.append(_issue("page_order", page=p, detail="页码未严格递增"))
        if _is_int(p):
            last_page = p
        blocks = []
        for i, b in enumerate(raw_blocks):
            if not isinstance(b, dict):
                issues.append(_issue("invalid_block", page=p, block=None, detail={"index": i, "reason": "块不是对象"}))
                blocks.append({"id": None, "text": "", "column": None, "y": None, "role": "body"})
                continue
            missing = [k for k in ("id", "text", "column", "y") if b.get(k) is None]
            if missing:
                issues.append(_issue("invalid_block", page=p, block=b.get("id"), detail={"missing": missing}))
            if not _is_num(b.get("column")) or not _is_num(b.get("y")):
                issues.append(_issue("invalid_block", page=p, block=b.get("id"), detail={"reason": "column 或 y 不是数值"}))
            bid = b.get("id")
            if isinstance(bid, str) and bid.strip():
                if bid in seen:
                    issues.append(_issue("duplicate_id", page=p, block=bid, detail="块 id 重复，首次位置见 block_index"))
                else:
                    seen.add(bid)
                    index[bid] = {"page": p, "order": i, "column": b.get("column"), "y": b.get("y")}
            blocks.append(b)
        normalized.append((p, blocks))

    # 1) 顺序：分栏带内非跨栏块按 (column, y) 递增；通栏块（column=0）截断分栏流并重置基线，
    #    所以 extract.py 按带编号的 column=1,2,0,1,2 不会误报 column_back；跨栏块与相邻非跨栏块 y 不矛盾
    for p, blocks in normalized:
        non_span = []
        for i, b in enumerate(blocks):
            col, y = b.get("column"), b.get("y")
            if _is_num(col) and _is_num(y) and col > 0:
                non_span.append((i, col, y))
        prev = None
        for i, b in enumerate(blocks):
            col, y = b.get("column"), b.get("y")
            if _is_num(col) and col == 0:
                prev = None
                continue
            if not (_is_num(col) and _is_num(y)) or col < 0:
                continue
            if prev is not None:
                c1, y1 = prev
                if col < c1:
                    issues.append(_issue("column_back", p, b.get("id"), {"prev_column": c1, "column": col}))
                elif col == c1 and y < y1 - tol:
                    issues.append(_issue("y_back", p, b.get("id"), {"prev_y": y1, "y": y}))
            prev = (col, y)
        for i, b in enumerate(blocks):
            col, y = b.get("column"), b.get("y")
            if not (_is_num(col) and _is_num(y) and col == 0):
                continue
            before = [t for t in non_span if t[0] < i]
            after = [t for t in non_span if t[0] > i]
            if before and before[-1][2] > y + tol:
                issues.append(_issue("span_order", p, b.get("id"), {"side": "before", "neighbor_y": before[-1][2], "y": y}))
            if after and after[0][2] < y - tol:
                issues.append(_issue("span_order", p, b.get("id"), {"side": "after", "neighbor_y": after[0][2], "y": y}))

    # 2) 页眉/页脚候选：同一文本在多页的行首或行尾出现，数字串视为同一占位
    furn = {}
    marks = []
    for pi, (p, blocks) in enumerate(normalized):
        if not blocks:
            continue
        spots = [("head", 0)]
        if len(blocks) > 1:
            spots.append(("tail", len(blocks) - 1))
        for pos, bi in spots:
            b = blocks[bi]
            text = b.get("text")
            key = _furn_key(text)
            if not key:
                continue
            ent = furn.setdefault(key, {"pages": set(), "head": set(), "tail": set(), "ids": [], "texts": []})
            if _is_int(p):
                ent["pages"].add(p)
                ent[pos].add(p)
            if b.get("id") is not None and b.get("id") not in ent["ids"]:
                ent["ids"].append(b.get("id"))
            if _norm(text) not in ent["texts"]:
                ent["texts"].append(_norm(text))
            marks.append((pi, bi, p, b, pos, key))

    candidate_keys = set()
    candidates = []
    for key, ent in furn.items():
        if len(ent["pages"]) < 2:
            continue
        candidate_keys.add(key)
        candidates.append({
            "key": key,
            "texts": ent["texts"],
            "pages": sorted(ent["pages"]),
            "head_pages": sorted(ent["head"]),
            "tail_pages": sorted(ent["tail"]),
            "block_ids": [i for i in ent["ids"] if i is not None],
        })
    marked = set()
    for pi, bi, p, b, pos, key in marks:
        if key not in candidate_keys:
            continue
        marked.add((pi, bi))
        ent = furn[key]
        issues.append(_issue("furniture_candidate", p, b.get("id"), {
            "position": pos, "pages": sorted(ent["pages"])}))
        role = b.get("role", "body")
        if role not in FURNITURE_ROLES:
            issues.append(_issue("furniture_in_body", p, b.get("id"), {
                "role": role, "position": pos}))

    # 3) 正文块序列：排除版面块与页眉页脚候选，再查串行与重复
    seq = []
    furniture_blocks = 0
    for pi, (p, blocks) in enumerate(normalized):
        for i, b in enumerate(blocks):
            role = b.get("role", "body")
            if role in FURNITURE_ROLES or (pi, i) in marked:
                furniture_blocks += 1
                continue
            seq.append((p, i, b))

    for (pa, ia, ba), (pb, ib, bb) in zip(seq, seq[1:]):
        ta, tb = _norm(ba.get("text")), _norm(bb.get("text"))
        if not ta or not tb:
            continue
        aid, bid = ba.get("id"), bb.get("id")
        cross = pa != pb
        if ta == tb:
            issues.append(_issue("duplicate_text", pb, bid, {
                "prev_page": pa, "prev_block": aid, "cross_page": cross, "length": len(tb)}))
            continue
        if (len(ta) >= 40 and ta in tb) or (len(tb) >= 40 and tb in ta):
            issues.append(_issue("duplicate_text", pb, bid, {
                "prev_page": pa, "prev_block": aid, "cross_page": cross, "contained": True}))
            continue
        k = _overlap(ta, tb)
        if k >= 30:
            issues.append(_issue("duplicate_overlap", pb, bid, {
                "prev_page": pa, "prev_block": aid, "cross_page": cross, "overlap_chars": k}))

        ra, rb = ba.get("role", "body"), bb.get("role", "body")
        if ra in SKIP_SENTENCE_ROLES or rb in SKIP_SENTENCE_ROLES:
            continue
        end = ta.rstrip(CLOSERS + " \t")
        if not end or end[-1] in SENT_END or end.endswith(HYPHENS):
            continue
        if _starts_lower(tb):
            issues.append(_issue("sentence_break", pb, bid, {
                "prev_page": pa, "prev_block": aid, "cross_page": cross,
                "prev_tail": end[-40:], "next_head": tb[:40]}))

    by_code = {}
    for it in issues:
        by_code[it["code"]] = by_code.get(it["code"], 0) + 1
    stats = {
        "pages": len(normalized),
        "blocks": sum(len(blocks) for _, blocks in normalized),
        "content_blocks": len(seq),
        "furniture_blocks": furniture_blocks,
        "furniture_candidates": len(candidates),
        "issues": len(issues),
        "by_code": by_code,
    }
    return {
        "issues": issues,
        "stats": stats,
        "furniture_candidates": candidates,
        "block_index": index,
    }


if __name__=="__main__":
    import json
    import sys
    from pathlib import Path

    data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
    print(json.dumps(run(data), ensure_ascii=False, indent=2, allow_nan=False))
