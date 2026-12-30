"""extract.py：把科研 PDF 先解析成带页码、bbox、栏号与阅读顺序的页块 JSON，再交给 layout.py / anchors.py 复核。

用法：
    python -B extract.py <pdf_path> [out.json]
    省略 out.json 时把结果 JSON 打印到标准输出。

后端顺序：PyMuPDF（import pymupdf 或 fitz）→ pypdf → pdftotext -layout（subprocess）。
排序与页眉页脚检测只依赖标准库，写成独立纯函数，可用合成 blocks 离线单测（见 test_extract.py）。
"""

import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path

FULL_WIDTH_RATIO = 0.7       # 块宽 >= 该比例 * 页宽 视为通栏块
FURNITURE_ZONE_RATIO = 0.08  # 页眉页脚区域：页面顶部、底部各 8%
EDGE_REPEAT_RATIO = 0.15     # 同位置重复只在顶部、底部各 15% 带内判定，避免把页中重复正文当版面块
FURNITURE_MAX_CHARS = 80     # 页眉页脚候选的最大字符数（空白归一后）
MIN_REPEAT_PAGES = 2         # 跨页重复至少出现在几页
SAME_POSITION_Y_TOL = 0.02   # 同位置重复：中心 y 相对页高的容差
SAME_POSITION_X_TOL = 0.04   # 同位置重复：中心 x 相对页宽的容差
COLUMN_OVERLAP_RATIO = 0.3   # 块与已聚栏水平重叠达到自身宽度该比例才归入该栏
NO_BBOX_STEP = 10.0          # 无 bbox 块的 y 流序号步长
SENT_END = ".!?。！？…"
CLOSERS = "\"'”’)]}）】》」』"
OPENERS = "\"'“‘([{（【《「『"


# ------------------------------------------------------------------ 基础工具
def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _norm(text):
    return " ".join(str(text or "").split())


def _norm_bbox(bbox):
    """返回合法 bbox [x0, y0, x1, y1]（保留两位小数）或 None；上下界反了则交换。"""
    if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
        return None
    if not all(_num(v) for v in bbox):
        return None
    x0, y0, x1, y1 = (float(v) for v in bbox)
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    return [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)]


def _is_cjk(ch):
    o = ord(ch)
    return (0x2E80 <= o <= 0x9FFF) or (0xF900 <= o <= 0xFAFF) or (0xFF00 <= o <= 0xFFEF) or (0x3000 <= o <= 0x303F)


def _join_tokens(tokens):
    """拼接同一行或同一段的片段：行尾连字符后接小写字母视为断词；CJK 相邻不加空格。"""
    out = ""
    for t in tokens:
        t = str(t or "").strip()
        if not t:
            continue
        if not out:
            out = t
        elif out.endswith("-") and t[:1].islower():
            out = out[:-1] + t
        elif _is_cjk(out[-1]) or _is_cjk(t[0]):
            out += t
        else:
            out += " " + t
    return out


def _union_box(a, b):
    b = _norm_bbox(b)
    if b is None:
        return a
    if a is None:
        return b
    return [round(min(a[0], b[0]), 2), round(min(a[1], b[1]), 2),
            round(max(a[2], b[2]), 2), round(max(a[3], b[3]), 2)]


# -------------------------------------------------------------- 纯函数：版面
def is_full_width(bbox, page_width, ratio=FULL_WIDTH_RATIO):
    """块宽 >= ratio * 页宽 视为通栏块；bbox 或页宽无效时返回 False。"""
    box = _norm_bbox(bbox)
    if box is None or not _num(page_width) or page_width <= 0:
        return False
    return (box[2] - box[0]) >= ratio * float(page_width)


def zone_of(bbox, page_height, ratio=FURNITURE_ZONE_RATIO):
    """块中心落在页面顶部或底部 ratio 区域时返回 'header'/'footer'，否则 None。"""
    box = _norm_bbox(bbox)
    if box is None or not _num(page_height) or page_height <= 0:
        return None
    cy = (box[1] + box[3]) / 2.0
    if cy <= ratio * float(page_height):
        return "header"
    if cy >= (1.0 - ratio) * float(page_height):
        return "footer"
    return None


def furniture_key(text):
    """页眉页脚匹配 key：空白归一、转小写、连续数字折成单个 #。"""
    out = []
    for ch in _norm(text).lower():
        c = "#" if ch.isdigit() else ch
        if c == "#" and out and out[-1] == "#":
            continue
        out.append(c)
    return "".join(out)


def _cluster_by_x(items, page_width=None):
    """按水平区间重叠把同一分栏带内的块聚成栏（纯函数）。

    同一栏的块水平区间互相重叠；左右两栏的区间不相交。块与其已聚栏的重叠达到自身宽度的
    COLUMN_OVERLAP_RATIO 才归入重叠最多的那一栏，否则另起一栏；栏按左边界从左到右排序。
    """
    if not items:
        return []
    ordered = sorted(items, key=lambda it: (it[1][0], it[1][1], it[1][2], it[1][3]))
    clusters = []
    for nb, box in ordered:
        w = max(1.0, box[2] - box[0])
        best, best_ratio = None, 0.0
        for cl in clusters:
            ov = max(0.0, min(box[2], cl["x1"]) - max(box[0], cl["x0"]))
            ratio = ov / w
            if ratio >= COLUMN_OVERLAP_RATIO and ratio > best_ratio:
                best, best_ratio = cl, ratio
        if best is not None:
            best["items"].append((nb, box))
            best["x0"] = min(best["x0"], box[0])
            best["x1"] = max(best["x1"], box[2])
        else:
            clusters.append({"x0": box[0], "x1": box[2], "items": [(nb, box)]})
    clusters.sort(key=lambda cl: (cl["x0"], cl["x1"]))
    return [cl["items"] for cl in clusters]


def _shape_block(nb):
    role = nb.get("role")
    if not isinstance(role, str) or not role.strip():
        role = "body"
    y = nb.get("y")
    out = {
        "id": nb.get("id"),
        "text": str(nb.get("text") or ""),
        "bbox": _norm_bbox(nb.get("bbox")),
        "column": nb.get("column"),
        "y": round(float(y), 2) if _num(y) else None,
        "role": role.strip(),
    }
    if isinstance(nb.get("repeated_pages"), list):
        out["repeated_pages"] = list(nb["repeated_pages"])
    return out


def order_blocks(blocks, page_width, page_height=None, page=None):
    """给一页的块定 column 与 y，并返回按阅读顺序排列的新块列表（纯函数，不改入参）。

    - 块宽 >= FULL_WIDTH_RATIO * page_width，或 role 已是 header/footer 的块，视为通栏块：
      column=0，并截断当前分栏流（页眉页脚因此固定在页首、页尾，不混进分栏）；
    - 分栏带内按水平区间重叠聚类成栏（从 1 起，从左到右），栏内按 (y, x) 排序，y 取 bbox 顶边；
    - 缺 bbox（或 bbox 非法）的块排在带 bbox 的块之后，column=1、y 为 10 递增的流序号（不是页面坐标）；
    - page 非空时给缺失、空白或重复的 id 补成 p{page}b{页内阅读顺序下标}；空文本块与非对象项被丢弃。
    """
    clean = []
    for b in blocks or []:
        if not isinstance(b, dict):
            continue
        text = str(b.get("text") or "").strip()
        if not text:
            continue
        nb = dict(b)
        nb["text"] = text
        clean.append(nb)
    if not clean:
        return []

    boxed, unboxed = [], []
    for nb in clean:
        box = _norm_bbox(nb.get("bbox"))
        if box is None:
            unboxed.append(nb)
        else:
            nb["bbox"] = box
            boxed.append(nb)

    width = float(page_width) if _num(page_width) and page_width > 0 else None
    ordered = []
    if boxed:
        boxed.sort(key=lambda b: (b["bbox"][1], b["bbox"][0], b["bbox"][2], b["bbox"][3]))
        if width is None:
            for nb in boxed:
                nb["column"] = 1
                nb["y"] = nb["bbox"][1]
                ordered.append(nb)
        else:
            segments, band = [], []
            for nb in boxed:
                is_furn = nb.get("role") in ("header", "footer")
                if is_furn or is_full_width(nb["bbox"], width):
                    if band:
                        segments.append(("band", band))
                        band = []
                    segments.append(("span", [nb]))
                else:
                    band.append(nb)
            if band:
                segments.append(("band", band))
            for kind, seg in segments:
                if kind == "span":
                    nb = seg[0]
                    nb["column"] = 0
                    nb["y"] = nb["bbox"][1]
                    ordered.append(nb)
                    continue
                clusters = _cluster_by_x([(nb, nb["bbox"]) for nb in seg], width)
                for ci, cl in enumerate(clusters, start=1):
                    for nb, _box in sorted(cl, key=lambda it: (it[1][1], it[1][0])):
                        nb["column"] = ci
                        nb["y"] = nb["bbox"][1]
                        ordered.append(nb)

    step_y = ordered[-1]["y"] if ordered and _num(ordered[-1].get("y")) else 0.0
    for nb in unboxed:
        col = nb.get("column")
        if not _num(col) or col < 0:
            col = 1
        y = nb.get("y")
        if _num(y):
            step_y = max(step_y, float(y))
        else:
            step_y += NO_BBOX_STEP
            y = step_y
        nb["column"] = col
        nb["y"] = y
        ordered.append(nb)

    if _is_int(page):
        seen = set()
        for i, nb in enumerate(ordered):
            bid = nb.get("id")
            if isinstance(bid, str) and bid.strip() and bid.strip() not in seen:
                nb["id"] = bid.strip()
            else:
                nb["id"] = "p%db%d" % (page, i)
            seen.add(nb["id"])

    return [_shape_block(nb) for nb in ordered]


# ------------------------------------------------------ 纯函数：页眉页脚检测
def detect_furniture(pages, ratio=FURNITURE_ZONE_RATIO, max_chars=FURNITURE_MAX_CHARS,
                     min_pages=MIN_REPEAT_PAGES, y_tol=SAME_POSITION_Y_TOL, x_tol=SAME_POSITION_X_TOL):
    """跨页检测页眉页脚候选（纯函数，不改入参）。

    pages 为 [{page, width, height, blocks:[{id, text, bbox, ...}]}]。
    空白归一后不超过 max_chars 的短文本满足任一条件即成为候选：
      A 区域重复：块中心在页面顶部或底部 ratio 区域，同区域归一 key（连续数字折成 #）出现在 >= min_pages 页；
      B 同位置重复：同样文本在 >= min_pages 页出现在几乎相同的相对位置（中心差 <= 页高 y_tol、页宽 x_tol），
        且位置在页面顶部或底部 EDGE_REPEAT_RATIO 带内，按中心在页面上半或下半判 header/footer，
        覆盖略超出 8% 区域但仍在页面边缘、跨页同位同文的块；
      A 中无 bbox 的页（pypdf/pdftotext 文本流）退回流首块=header、流末块=footer 参与判断。
    返回按 (page, index) 排序的候选列表：
    [{page, index, block, role, text, key, bbox, repeated_pages, reasons}]
    """
    if not isinstance(pages, list):
        return []
    occ = []
    seq = 0
    for pg in pages:
        if not isinstance(pg, dict):
            continue
        seq += 1
        pno = pg.get("page")
        if not _is_int(pno):
            pno = seq
        blocks = pg.get("blocks")
        if not isinstance(blocks, list):
            continue
        width = float(pg["width"]) if _num(pg.get("width")) and pg.get("width") > 0 else None
        height = float(pg["height"]) if _num(pg.get("height")) and pg.get("height") > 0 else None
        n = len(blocks)
        for i, b in enumerate(blocks):
            if not isinstance(b, dict):
                continue
            text = _norm(b.get("text"))
            if not text or len(text) > max_chars:
                continue
            box = _norm_bbox(b.get("bbox"))
            zone = zone_of(box, height, ratio) if (box is not None and height is not None) else None
            edge_zone = zone_of(box, height, EDGE_REPEAT_RATIO) if (box is not None and height is not None) else None
            edge = False
            if box is None:
                if i == 0:
                    zone, edge = "header", True
                elif i == n - 1:
                    zone, edge = "footer", True
            rel = None
            if box is not None and width is not None and height is not None:
                rel = [(box[0] + box[2]) / 2.0 / width, (box[1] + box[3]) / 2.0 / height]
            occ.append({
                "page": pno, "index": i, "block": b.get("id"), "text": text,
                "key": furniture_key(text), "zone": zone, "edge_zone": edge_zone, "edge": edge,
                "bbox": box, "rel": rel,
            })

    marked = {}

    def _mark(o, role, reasons, pages_set):
        ent = marked.setdefault((o["page"], o["index"]), {"role": role, "reasons": [], "pages": set(), "occ": o})
        ent["role"] = role
        for r in reasons:
            if r not in ent["reasons"]:
                ent["reasons"].append(r)
        ent["pages"].update(pages_set)

    # A：顶部/底部区域 + 短文本 + 归一 key 跨页重复
    groups_a = {}
    for o in occ:
        if o["zone"] is not None:
            groups_a.setdefault((o["zone"], o["key"]), []).append(o)
    for (zone, key), items in groups_a.items():
        pset = {o["page"] for o in items}
        if len(pset) < max(1, int(min_pages)):
            continue
        for o in items:
            reasons = ["zone_repeat"] + (["stream_edge"] if o["edge"] else [])
            _mark(o, zone, reasons, pset)

    # B：同文本 + 同相对位置跨页重复（只在页面顶部/底部 EDGE_REPEAT_RATIO 带内判定，页中重复正文不算）
    by_text = {}
    for o in occ:
        if o["rel"] is None or o["edge_zone"] is None:
            continue
        by_text.setdefault(o["text"].lower(), []).append(o)
    for _text_key, items in by_text.items():
        clusters = []
        for o in items:
            cx, cy = o["rel"]
            placed = False
            for cl in clusters:
                if (abs(cy - cl["cy"]) <= y_tol and abs(cx - cl["cx"]) <= x_tol
                        and all(it["page"] != o["page"] for it in cl["items"])):
                    cl["items"].append(o)
                    cl["cx"] = sum(it["rel"][0] for it in cl["items"]) / len(cl["items"])
                    cl["cy"] = sum(it["rel"][1] for it in cl["items"]) / len(cl["items"])
                    placed = True
                    break
            if not placed:
                clusters.append({"cx": cx, "cy": cy, "items": [o]})
        for cl in clusters:
            pset = {it["page"] for it in cl["items"]}
            if len(pset) < max(1, int(min_pages)):
                continue
            role = "header" if cl["cy"] <= 0.5 else "footer"
            for it in cl["items"]:
                _mark(it, role, ["same_position_repeat"], pset)

    out = []
    for (pno, idx) in sorted(marked.keys(), key=lambda k: (k[0], k[1])):
        ent = marked[(pno, idx)]
        o = ent["occ"]
        out.append({
            "page": pno,
            "index": idx,
            "block": o["block"],
            "role": ent["role"],
            "text": o["text"],
            "key": o["key"],
            "bbox": o["bbox"],
            "repeated_pages": sorted(p for p in ent["pages"] if _is_int(p)),
            "reasons": sorted(ent["reasons"]),
        })
    return out


def apply_furniture(pages, candidates):
    """返回 pages 的副本：候选块 role 改为 header/footer 并写 repeated_pages，其余块缺省 role='body'。"""
    marks = {}
    for c in candidates or []:
        if isinstance(c, dict):
            marks.setdefault(c.get("page"), {})[c.get("index")] = c
    out = []
    for pg in pages or []:
        if not isinstance(pg, dict):
            continue
        npg = dict(pg)
        page_marks = marks.get(pg.get("page"), {})
        blocks = []
        for i, b in enumerate(pg.get("blocks") or []):
            nb = dict(b) if isinstance(b, dict) else {}
            c = page_marks.get(i)
            if c is not None:
                nb["role"] = c["role"]
                nb["repeated_pages"] = list(c["repeated_pages"])
            elif not isinstance(nb.get("role"), str) or not nb.get("role"):
                nb["role"] = "body"
            blocks.append(nb)
        npg["blocks"] = blocks
        out.append(npg)
    return out


def furniture_summary(candidates):
    """把候选按 (role, key) 汇总：role、key、texts、repeated_pages、block_ids。"""
    groups = {}
    for c in candidates or []:
        if not isinstance(c, dict):
            continue
        g = groups.setdefault((c.get("role"), c.get("key")), {
            "role": c.get("role"), "key": c.get("key"), "texts": [], "repeated_pages": set(), "block_ids": [],
        })
        if c.get("text") not in g["texts"]:
            g["texts"].append(c.get("text"))
        g["repeated_pages"].update(c.get("repeated_pages") or [])
        if c.get("block") is not None:
            g["block_ids"].append(c.get("block"))
    out = []
    for g in groups.values():
        g["repeated_pages"] = sorted(g["repeated_pages"])
        out.append(g)
    out.sort(key=lambda g: (str(g["role"]), str(g["key"])))
    return out


# ----------------------------------------------------------- 文本回退切块
def split_text_blocks(text):
    """把无坐标的整页文本切成块：先按空行分段；整页只有一段时再按行尾句末标点切分。"""
    text = str(text or "").replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n")
    text = "\n".join(ln.rstrip() for ln in text.split("\n")).strip()
    if not text:
        return []
    paras = [seg.strip() for seg in re.split(r"\n\s*\n+", text) if seg.strip()]
    if len(paras) > 1:
        return [_join_tokens(seg.split("\n")) for seg in paras]
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    if len(lines) <= 1:
        return lines
    out, cur = [], []
    for ln in lines:
        if cur:
            prev = cur[-1]
            tail = prev.rstrip(CLOSERS + " \t")
            ends = bool(tail) and tail[-1] in SENT_END and not prev.endswith(("-", "‐", "–", "—"))
            if ends and (ln[0].isupper() or ln[0].isdigit() or _is_cjk(ln[0]) or ln[0] in OPENERS):
                out.append(_join_tokens(cur))
                cur = [ln]
                continue
        cur.append(ln)
    if cur:
        out.append(_join_tokens(cur))
    return [t for t in out if t.strip()]


# ------------------------------------------------------------------ 后端
class BackendError(Exception):
    """单个后端读取失败；extract 会继续尝试下一个后端。"""


def _import_pymupdf():
    for name in ("pymupdf", "fitz"):
        try:
            mod = __import__(name)
        except Exception:
            continue
        if hasattr(mod, "open"):
            return mod
    return None


def _blocks_from_dict(data):
    blocks, images = [], []
    for b in (data or {}).get("blocks", []) or []:
        if not isinstance(b, dict):
            continue
        box = _norm_bbox(b.get("bbox"))
        if b.get("type") == 1:
            if box is not None and (box[2] - box[0]) >= 8 and (box[3] - box[1]) >= 8:
                images.append(box)
            continue
        lines = []
        for ln in b.get("lines", []) or []:
            parts = []
            for sp in ln.get("spans", []) or []:
                t = sp.get("text") or ""
                if t:
                    parts.append(t)
            s = "".join(parts).strip()
            if s:
                lines.append(s)
        text = "\n".join(lines).strip()
        if text:
            blocks.append({"text": text, "bbox": box})
    return blocks, images


def _blocks_from_words(words):
    by_block, order = {}, []
    for w in words or []:
        try:
            x0, y0, x1, y1 = float(w[0]), float(w[1]), float(w[2]), float(w[3])
            txt = str(w[4])
            bno, lno = int(w[5]), int(w[6])
            wno = int(w[7]) if len(w) > 7 else 0
        except Exception:
            continue
        if not txt.strip():
            continue
        if bno not in by_block:
            by_block[bno] = {"lines": {}, "box": None}
            order.append(bno)
        ent = by_block[bno]
        ent["box"] = _union_box(ent["box"], [x0, y0, x1, y1])
        ent["lines"].setdefault(lno, []).append((wno, txt, x0))
    out = []
    for bno in order:
        ent = by_block[bno]
        lines = []
        for lno in sorted(ent["lines"]):
            ws = sorted(ent["lines"][lno], key=lambda t: (t[0], t[2]))
            joined = _join_tokens([t[1] for t in ws]).strip()
            if joined:
                lines.append(joined)
        text = "\n".join(lines).strip()
        if text:
            out.append({"text": text, "bbox": _norm_bbox(ent["box"])})
    return out


def extract_pymupdf(path):
    """PyMuPDF 后端：get_text('dict') 取文本块与 bbox；没有文本块时退回 get_text('words')；返回 (pages, warnings) 或 None。"""
    mod = _import_pymupdf()
    if mod is None:
        return None
    try:
        doc = mod.open(str(path))
    except Exception as exc:
        raise BackendError("PyMuPDF 打开失败：%s" % exc)
    pages, warnings = [], []
    try:
        if getattr(doc, "needs_pass", False):
            raise BackendError("PDF 受密码保护，PyMuPDF 无法读取")
        try:
            n_pages = int(doc.page_count)
        except Exception as exc:
            raise BackendError("PyMuPDF 读不到页数：%s" % exc)
        for pno in range(n_pages):
            try:
                page = doc[pno]
                rect = page.rect
                width, height = round(float(rect.width), 2), round(float(rect.height), 2)
            except Exception as exc:
                warnings.append("第 %d 页无法打开：%s" % (pno + 1, exc))
                pages.append({"page": pno + 1, "width": None, "height": None, "blocks": [], "images": []})
                continue
            if getattr(page, "rotation", 0) % 360 != 0:
                warnings.append("第 %d 页带旋转（%s 度）：bbox 按 PyMuPDF 文本坐标记录，回查时注意旋转" % (pno + 1, page.rotation))
            blocks, images, err = [], [], None
            try:
                blocks, images = _blocks_from_dict(page.get_text("dict"))
            except Exception as exc:
                err = exc
            if not blocks:
                try:
                    blocks = _blocks_from_words(page.get_text("words"))
                    if blocks:
                        warnings.append("第 %d 页 get_text('dict') 无文本块，改用 words 分组（词间空格可能影响 CJK 与连字符）" % (pno + 1))
                except Exception as exc:
                    if err is None:
                        err = exc
            if err is not None and not blocks:
                warnings.append("第 %d 页文本提取失败：%s" % (pno + 1, err))
            pages.append({"page": pno + 1, "width": width, "height": height, "blocks": blocks, "images": images})
    finally:
        try:
            doc.close()
        except Exception:
            pass
    return pages, warnings


def extract_pypdf(path):
    """pypdf 后端：只用 page.extract_text，无坐标；返回 (pages, warnings) 或 None。"""
    try:
        from pypdf import PdfReader
    except Exception:
        return None
    logger, old_level = None, None
    try:
        import logging
        logger = logging.getLogger("pypdf")
        old_level = logger.level
        logger.setLevel(logging.CRITICAL)  # 坏文件的 header/EOF 噪声警告不刷屏
    except Exception:
        logger = None
    try:
        try:
            reader = PdfReader(str(path))
        except Exception as exc:
            raise BackendError("pypdf 打开失败：%s" % exc)
        if getattr(reader, "is_encrypted", False):
            try:
                ok = reader.decrypt("")
            except Exception:
                ok = 0
            if not ok:
                raise BackendError("PDF 受密码保护，pypdf 无法用空密码解密")
        try:
            n_pages = len(reader.pages)
        except Exception as exc:
            raise BackendError("pypdf 读不到页树：%s" % exc)
        pages, warnings = [], []
        for i in range(n_pages):
            text, width, height = "", None, None
            try:
                page = reader.pages[i]
                text = page.extract_text() or ""
                box = page.mediabox
                width, height = round(float(box.width), 2), round(float(box.height), 2)
            except Exception as exc:
                warnings.append("pypdf 第 %d 页提取失败：%s" % (i + 1, exc))
            blocks = [{"text": t, "bbox": None} for t in split_text_blocks(text)]
            pages.append({"page": i + 1, "width": width, "height": height, "blocks": blocks, "images": []})
        return pages, warnings
    finally:
        if logger is not None:
            logger.setLevel(old_level)


def extract_pdftotext(path):
    """pdftotext 后端：subprocess 调 pdftotext -layout -enc UTF-8，按换页符分页，无坐标；返回 (pages, warnings) 或 None。"""
    exe = shutil.which("pdftotext")
    if not exe:
        return None
    cmd = [exe, "-layout", "-enc", "UTF-8", str(path), "-"]
    try:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180)
    except Exception as exc:
        raise BackendError("pdftotext 运行失败：%s" % exc)
    if proc.returncode != 0:
        msg = proc.stderr.decode("utf-8", "replace").strip()[:400]
        raise BackendError("pdftotext 返回 %d：%s" % (proc.returncode, msg))
    text = proc.stdout.decode("utf-8", "replace")
    if not text.strip():
        return [], []
    parts = text.split("\f")
    if len(parts) > 1 and not parts[-1].strip():
        parts.pop()
    pages = []
    for i, ptxt in enumerate(parts):
        blocks = [{"text": t, "bbox": None} for t in split_text_blocks(ptxt)]
        pages.append({"page": i + 1, "width": None, "height": None, "blocks": blocks, "images": []})
    return pages, []


# ------------------------------------------------------------ 组装与入口
def _relocate_candidates(candidates, pages):
    """第二遍排序后，把候选的 index 与 block 更新为最终页块序号与块 id（按 page/role/text 匹配）。"""
    if not candidates:
        return []
    by_page = {}
    for pg in pages:
        if isinstance(pg, dict):
            by_page[pg.get("page")] = pg.get("blocks") if isinstance(pg.get("blocks"), list) else []
    free = {}
    for pno, blocks in by_page.items():
        free[pno] = [i for i, b in enumerate(blocks)
                     if isinstance(b, dict) and b.get("role") in ("header", "footer")
                     and isinstance(b.get("repeated_pages"), list)]
    out = []
    for c in candidates:
        if not isinstance(c, dict):
            continue
        nc = dict(c)
        pno = c.get("page")
        blocks = by_page.get(pno, [])
        wanted = _norm(c.get("text"))
        picked = None
        for i in free.get(pno, []):
            b = blocks[i]
            if b.get("role") == c.get("role") and _norm(b.get("text")) == wanted:
                picked = i
                break
        if picked is None:
            for i in free.get(pno, []):
                if blocks[i].get("role") == c.get("role"):
                    picked = i
                    break
        if picked is not None:
            free[pno].remove(picked)
            nc["index"] = picked
            nc["block"] = blocks[picked].get("id")
        out.append(nc)
    out.sort(key=lambda c: (c.get("page") if _is_int(c.get("page")) else 0,
                            c.get("index") if _is_int(c.get("index")) else 0))
    return out


def process_pages(raw_pages):
    """对后端输出的原始页做两遍处理，返回 (pages, candidates, warnings)。

    1) 先排序并跨页检测页眉页脚，标注 role/repeated_pages（此时不编造块 id）；
    2) 再排序一次：已标 header/footer 的块按通栏（column=0）处理，固定在页首、页尾，不混进分栏；
       同时按最终阅读顺序给无 id 的块编 p{page}b{下标}，并把候选的 index/block 对齐到最终页块。
    """
    warnings, pages = [], []
    for pg in raw_pages or []:
        if not isinstance(pg, dict):
            continue
        pno = pg.get("page")
        raw_blocks = pg.get("blocks") if isinstance(pg.get("blocks"), list) else []
        ordered = order_blocks(raw_blocks, pg.get("width"), pg.get("height"))
        pages.append({
            "page": pno,
            "width": pg.get("width") if _num(pg.get("width")) else None,
            "height": pg.get("height") if _num(pg.get("height")) else None,
            "blocks": ordered,
            "images": pg.get("images") if isinstance(pg.get("images"), list) else [],
        })
    candidates = detect_furniture(pages)
    marked = apply_furniture(pages, candidates)
    shaped = []
    for pg in marked:
        ordered = order_blocks(pg["blocks"], pg.get("width"), pg.get("height"), page=pg.get("page"))
        n_box = sum(1 for b in ordered if b.get("bbox") is not None)
        if not ordered:
            warnings.append("第 %s 页没有文字块：可能为扫描页、图片型 PDF 或空页，请改用 pdf-text-tool / ocr-tool 并如实标注" % pg.get("page"))
        elif 0 < n_box < len(ordered):
            warnings.append("第 %s 页有 %d 个块缺 bbox：已排在带 bbox 的块之后，column=1、y 为流序号" % (pg.get("page"), len(ordered) - n_box))
        shaped.append({
            "page": pg.get("page"),
            "width": pg.get("width"),
            "height": pg.get("height"),
            "blocks": ordered,
            "images": pg.get("images") or [],
        })
    candidates = _relocate_candidates(candidates, shaped)
    return shaped, candidates, warnings


def build_result(pdf_path, backend, pages_raw, warnings):
    pages, candidates, more = process_pages(pages_raw)
    warns = list(warnings or []) + list(more)
    if backend in ("pypdf", "pdftotext"):
        warns.insert(0, "后端 %s 不提供坐标：blocks 的 bbox 均为 null，column=1、y 为 10 递增的文本流序号（不是页面坐标）；"
                        "通栏与分栏无法判定，页眉页脚只按流首、流末块判断，需回原页复核" % backend)
    n_img = sum(len(pg.get("images") or []) for pg in pages)
    if n_img:
        warns.append("检出 %d 个图像区域，仅记 bbox 在 pages[].images，不含文字也不进入 blocks；图题、图注与图区对应关系请回原页核对" % n_img)
    blocks = [b for pg in pages for b in pg["blocks"]]
    return {
        "pdf": str(pdf_path),
        "page_count": len(pages),
        "backend": backend,
        "pages": pages,
        "furniture": furniture_summary(candidates),
        "stats": {
            "pages": len(pages),
            "blocks": len(blocks),
            "chars": sum(len("".join(str(b.get("text") or "").split())) for b in blocks),
        },
        "warnings": warns,
    }


def _fail(message):
    raise SystemExit(
        "extract.py 无法解析该 PDF：%s\n"
        "已按顺序尝试后端：PyMuPDF（import pymupdf 或 fitz）→ pypdf → pdftotext -layout。\n"
        "可改用平台提供的 pdf-text-tool 提取文本，按 README 的 pages 结构（每页 blocks 给 text，bbox 可为 null）"
        "写成 JSON 后运行 python -B layout.py 输入.json 继续核对；也可用 pdf-render-tool 渲染页面逐页人工比对，"
        "并把未解析部分如实写进结果。" % message
    )


def extract(pdf_path):
    """解析 PDF 并返回结果 dict；后端都不可用或都读不了时抛 SystemExit（中文说明与替代路径）。"""
    p = Path(str(pdf_path))
    if not p.exists():
        _fail("文件不存在：%s" % p)
    if not p.is_file():
        _fail("不是普通文件：%s" % p)
    attempts, last = [], None
    for name, fn in (("pymupdf", extract_pymupdf), ("pypdf", extract_pypdf), ("pdftotext", extract_pdftotext)):
        try:
            got = fn(p)
        except BackendError as exc:
            attempts.append("%s: %s" % (name, exc))
            continue
        except Exception as exc:
            attempts.append("%s: %s: %s" % (name, type(exc).__name__, exc))
            continue
        if got is None:
            attempts.append("%s: 不可用" % name)
            continue
        pages_raw, warnings = got
        if not pages_raw:
            attempts.append("%s: 没有读到任何页" % name)
            continue
        attempts.append("%s: 成功，%d 页" % (name, len(pages_raw)))
        result = build_result(p, name, pages_raw, warnings)
        if result["stats"]["chars"] > 0:
            return result
        last = result
    if last is not None:
        last["warnings"].append("所有可用后端都没有提取到文字层：按未解析处理，改用平台 pdf-text-tool 或 ocr-tool，并回原页核对")
        return last
    _fail("；".join(attempts) if attempts else "没有可用的 PDF 读取后端")


def _utf8_stdout():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def main(argv=None):
    _utf8_stdout()
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help") or len(args) > 2:
        raise SystemExit(
            "用法：python -B extract.py <pdf_path> [out.json]\n"
            "  <pdf_path>  要解析的 PDF 路径\n"
            "  out.json    可选；省略时把结果 JSON 打印到标准输出\n"
            "后端顺序：PyMuPDF（import pymupdf 或 fitz）→ pypdf → pdftotext -layout；输出页块 JSON 可直接交给 layout.py 与 anchors.py。"
        )
    pdf_path = args[0]
    out_path = args[1] if len(args) > 1 else None
    result = extract(pdf_path)
    text = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
    if out_path:
        target = Path(out_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text + "\n", encoding="utf-8")
        print("已写入 %s：%d 页，%d 块，%d 字符，后端 %s，警告 %d 条" % (
            target, result["stats"]["pages"], result["stats"]["blocks"],
            result["stats"]["chars"], result["backend"], len(result["warnings"])))
    else:
        print(text)


if __name__ == "__main__":
    main()
