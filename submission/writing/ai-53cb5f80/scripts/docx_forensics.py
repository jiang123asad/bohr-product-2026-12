#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Forensic Word (.docx) XML parser for candidate highlight anchors, comments,
bookmarks, section hierarchy, and surrounding paragraph context.

Uses only Python's standard library (zipfile + xml.etree.ElementTree).
"""

from __future__ import annotations

import hashlib
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
YELLOW_SHD_FILLS = {
    "ffff00", "fff2cc", "ffe699", "ffd966", "ffff99", "ffeb9c", "fef2cb", "fff000",
}
INLINE_ID_RE = re.compile(
    r"(?:\[\s*|【\s*|\(\s*)((?:[CP]\d{2}|CAND|H)[-_]\d{1,3})(?:\s*\]|\s*】|\s*\))",
    re.IGNORECASE,
)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _attr(elem: ET.Element, name: str, default: str = "") -> str:
    return elem.attrib.get(W_NS + name) or elem.attrib.get(name) or default


def sha256_path(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _parse_styles(zf: zipfile.ZipFile) -> dict[str, str]:
    """Map styleId -> human style name (to detect headings)."""
    out: dict[str, str] = {}
    if "word/styles.xml" not in zf.namelist():
        return out
    try:
        root = ET.fromstring(zf.read("word/styles.xml"))
        for st in root.iter():
            if _local(st.tag) == "style":
                sid = _attr(st, "styleId")
                sname = sid
                for ch in st:
                    if _local(ch.tag) == "name":
                        sname = _attr(ch, "val", sid)
                        break
                if sid:
                    out[sid] = sname
    except Exception:
        pass
    return out


def _parse_comments(zf: zipfile.ZipFile) -> dict[str, dict]:
    """Map comment id -> {id, author, text}."""
    out: dict[str, dict] = {}
    if "word/comments.xml" not in zf.namelist():
        return out
    try:
        root = ET.fromstring(zf.read("word/comments.xml"))
        for c in root.iter():
            if _local(c.tag) == "comment":
                cid = _attr(c, "id")
                author = _attr(c, "author")
                txt = "".join(t.text or "" for t in c.iter() if _local(t.tag) == "t").strip()
                if cid:
                    out[cid] = {"id": cid, "author": author, "text": txt}
    except Exception:
        pass
    return out


def _run_highlight(r_elem: ET.Element) -> str | None:
    """Return highlight color name if a run carries highlight or yellow shading."""
    for ch in r_elem:
        if _local(ch.tag) == "rPr":
            for prop in ch:
                pname = _local(prop.tag)
                if pname == "highlight":
                    val = _attr(prop, "val").strip().lower()
                    if val and val not in ("none", "white", "clear"):
                        return val
                elif pname == "shd":
                    fill = _attr(prop, "fill").strip().lower()
                    if fill in YELLOW_SHD_FILLS:
                        return f"shd:{fill}"
    return None


def _run_text(r_elem: ET.Element) -> str:
    parts: list[str] = []
    for ch in r_elem.iter():
        lname = _local(ch.tag)
        if lname in ("t", "delText") and ch.text:
            parts.append(ch.text)
        elif lname == "tab":
            parts.append("\t")
        elif lname in ("br", "cr"):
            parts.append("\n")
    return "".join(parts)


def _is_heading_style(style_id: str, style_name: str, text: str) -> int | None:
    low = f"{style_id} {style_name}".lower()
    m = re.search(r"(?:heading|标题|title)\s*([1-6])?", low)
    if m:
        return int(m.group(1)) if m.group(1) else 1
    s = text.strip()
    if 2 <= len(s) <= 48 and not re.search(r"[。！？.!?;；]$", s):
        if re.match(r"^(?:[一二三四五六七八九十]+、|\d+(?:\.\d+){0,2}\s+\S+|第[一二三四五六七八九十\d]+[章节部分])", s):
            dots = s.split()[0].count(".") if " " in s else 0
            return min(3, 1 + dots)
    return None


def parse_docx_forensics(path: Path, case_prefix: str = "C01") -> dict:
    """Extract paragraphs, section tree, and highlighted/anchored candidate spans."""
    result = {
        "path": str(path),
        "filename": path.name,
        "sha256": sha256_path(path),
        "paragraphs": [],
        "highlighted_spans": [],
        "comments": [],
        "error": None,
    }
    try:
        with zipfile.ZipFile(path, "r") as zf:
            if "word/document.xml" not in zf.namelist():
                result["error"] = "word/document.xml missing in .docx archive"
                return result
            styles = _parse_styles(zf)
            comments_map = _parse_comments(zf)
            result["comments"] = list(comments_map.values())
            root = ET.fromstring(zf.read("word/document.xml"))
    except Exception as exc:
        result["error"] = f"docx parse error: {exc}"
        return result

    body = next((el for el in root.iter() if _local(el.tag) == "body"), root)
    headings: dict[int, str] = {}
    para_idx = 0
    raw_spans: list[dict] = []

    def iter_paragraphs(container: ET.Element):
        for child in container:
            lname = _local(child.tag)
            if lname == "p":
                yield child
            elif lname in ("tbl", "tr", "tc", "sdt", "sdtContent", "customXml"):
                yield from iter_paragraphs(child)

    for p_elem in iter_paragraphs(body):
        style_id = ""
        for ch in p_elem:
            if _local(ch.tag) == "pPr":
                for ppr in ch:
                    if _local(ppr.tag) == "pStyle":
                        style_id = _attr(ppr, "val")
                        break

        segments: list[dict] = []
        active_comments: list[str] = []
        active_bookmarks: list[str] = []

        def walk_p(node: ET.Element):
            for el in node:
                ln = _local(el.tag)
                if ln == "commentRangeStart":
                    cid = _attr(el, "id")
                    if cid and cid not in active_comments:
                        active_comments.append(cid)
                elif ln == "commentRangeEnd":
                    cid = _attr(el, "id")
                    if cid in active_comments:
                        active_comments.remove(cid)
                elif ln == "bookmarkStart":
                    bname = _attr(el, "name")
                    if bname and not bname.startswith("_"):
                        active_bookmarks.append(bname)
                elif ln == "r":
                    txt = _run_text(el)
                    if txt:
                        segments.append({
                            "text": txt,
                            "highlight": _run_highlight(el),
                            "comments": list(active_comments),
                            "bookmarks": list(active_bookmarks),
                        })
                elif ln in ("hyperlink", "ins", "smartTag", "fldSimple", "sdt", "sdtContent"):
                    walk_p(el)

        walk_p(p_elem)
        full_text = "".join(s["text"] for s in segments).strip()
        if not full_text:
            continue

        para_idx += 1
        pid = f"P{para_idx:03d}"
        style_name = styles.get(style_id, style_id)
        h_level = _is_heading_style(style_id, style_name, full_text)
        if h_level is not None:
            headings[h_level] = full_text
            for deeper in [k for k in headings if k > h_level]:
                del headings[deeper]
        section_path = " > ".join(headings[k] for k in sorted(headings)) if headings else "正文"

        # Rebuild paragraph offsets over non-trimmed run sequence, then align to full_text
        raw_full = "".join(s["text"] for s in segments)
        lead_trim = len(raw_full) - len(raw_full.lstrip())
        cursor = 0
        run_spans: list[dict] = []
        for seg in segments:
            t = seg["text"]
            start = max(0, cursor - lead_trim)
            end = max(0, min(len(full_text), cursor + len(t) - lead_trim))
            cursor += len(t)
            if end <= start:
                continue
            hl = seg["highlight"]
            if hl:
                run_spans.append({
                    "start": start,
                    "end": end,
                    "highlight": hl,
                    "comments": seg["comments"],
                    "bookmarks": seg["bookmarks"],
                })

        # Coalesce contiguous highlighted runs (allowing <=2 chars of bridging space/punctuation)
        coalesced: list[dict] = []
        for sp in run_spans:
            if coalesced:
                prev = coalesced[-1]
                gap = full_text[prev["end"]:sp["start"]]
                if sp["start"] == prev["end"] or (len(gap) <= 2 and not re.search(r"[\w\u4e00-\u9fff]", gap)):
                    prev["end"] = sp["end"]
                    for c in sp["comments"]:
                        if c not in prev["comments"]:
                            prev["comments"].append(c)
                    for b in sp["bookmarks"]:
                        if b not in prev["bookmarks"]:
                            prev["bookmarks"].append(b)
                    continue
            coalesced.append(dict(sp))

        # Also check inline bracket IDs if no XML highlight was present in this paragraph
        if not coalesced:
            for m in INLINE_ID_RE.finditer(full_text):
                raw_spans.append({
                    "explicit_id": m.group(1).upper().replace("_", "-"),
                    "paragraph_id": pid,
                    "paragraph_index": para_idx,
                    "section": section_path,
                    "start": m.end(),
                    "end": min(len(full_text), m.end() + 120),
                    "text": full_text[m.end():].split("。")[0].strip() or full_text,
                    "highlight": "inline_anchor",
                    "comment_text": "",
                    "bookmarks": [],
                })

        for sp in coalesced:
            span_txt = full_text[sp["start"]:sp["end"]].strip()
            if not span_txt:
                continue
            # Check if an inline ID badge sits immediately before or inside span_txt
            explicit_id = None
            m_in = INLINE_ID_RE.match(span_txt)
            if m_in:
                explicit_id = m_in.group(1).upper().replace("_", "-")
                cleaned = span_txt[m_in.end():].strip()
                if cleaned:
                    span_txt = cleaned
            else:
                prefix_window = full_text[max(0, sp["start"] - 14):sp["start"]]
                m_pre = INLINE_ID_RE.search(prefix_window)
                if m_pre:
                    explicit_id = m_pre.group(1).upper().replace("_", "-")
            for bm in sp["bookmarks"]:
                if re.match(r"^(?:[CP]\d{2}|CAND)[-_]?\d{1,3}$", bm, re.I):
                    explicit_id = bm.upper().replace("_", "-")
            c_notes = [comments_map[c]["text"] for c in sp["comments"] if c in comments_map and comments_map[c].get("text")]
            for cn in c_notes:
                m_cn = re.search(r"\b([CP]\d{2}-\d{1,2})\b", cn, re.I)
                if m_cn and not explicit_id:
                    explicit_id = m_cn.group(1).upper()
            raw_spans.append({
                "explicit_id": explicit_id,
                "paragraph_id": pid,
                "paragraph_index": para_idx,
                "section": section_path,
                "start": sp["start"],
                "end": sp["end"],
                "text": span_txt,
                "highlight": sp["highlight"],
                "comment_text": " | ".join(c_notes),
                "bookmarks": sp["bookmarks"],
            })

        result["paragraphs"].append({
            "pid": pid,
            "index": para_idx,
            "style": "heading" if h_level is not None else "body",
            "heading_level": h_level,
            "section": section_path,
            "text": full_text,
        })

    # Attach surrounding paragraph context (-2..+2) and marked host paragraph
    paras = result["paragraphs"]
    by_idx = {p["index"]: p for p in paras}
    prefix = re.sub(r"[^A-Za-z0-9]", "", case_prefix or "C01").upper() or "C01"
    for idx, sp in enumerate(raw_spans, 1):
        cid = sp["explicit_id"] or f"{prefix}-{idx}"
        p_obj = by_idx.get(sp["paragraph_index"], {})
        ptxt = p_obj.get("text", "")
        s0, s1 = sp["start"], sp["end"]
        if 0 <= s0 < s1 <= len(ptxt):
            marked = ptxt[:s0] + f"<<[{cid}] {ptxt[s0:s1]}>>" + ptxt[s1:]
        else:
            marked = ptxt
        prev_p = [by_idx[k]["text"] for k in (sp["paragraph_index"] - 2, sp["paragraph_index"] - 1) if k in by_idx]
        next_p = [by_idx[k]["text"] for k in (sp["paragraph_index"] + 1, sp["paragraph_index"] + 2) if k in by_idx]
        sp["id"] = cid
        sp["host_paragraph"] = ptxt
        sp["host_paragraph_marked"] = marked
        sp["prev_context"] = "\n".join(prev_p)
        sp["next_context"] = "\n".join(next_p)
        sp["locator"] = f"{path.name}#{sp['paragraph_id']}[{s0}:{s1}]"
        result["highlighted_spans"].append(sp)

    return result
