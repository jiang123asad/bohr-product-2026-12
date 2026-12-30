"""Technical checks for a real PPTX package using zipfile and ElementTree.

This module reads OOXML parts directly. It does not import python-pptx and does
not claim to replace Office rendering or scientific review.
"""
from __future__ import annotations

import json
import posixpath
import re
import sys
from pathlib import Path
from urllib.parse import unquote
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
NS = {"p": P_NS, "a": A_NS, "r": R_NS}
R_ID = f"{{{R_NS}}}id"
CORE_PARTS = (
    "[Content_Types].xml",
    "_rels/.rels",
    "ppt/presentation.xml",
    "ppt/_rels/presentation.xml.rels",
)
CATEGORIES = (
    "package",
    "plan",
    "slides",
    "titles",
    "placeholders",
    "density",
    "notes",
    "media",
    "config",
)
_PROMPT = re.compile(
    r"单击此处|点击此处|在此处添加|在此处输入|Click to add|Click to edit"
    r"|Click icon to add|Double-click to|双击此处|Lorem ipsum",
    re.I,
)


def _add(issues, category, code, message, page=None, **detail):
    item = {"code": code, "message": message}
    if page is not None:
        item["page"] = page
    item.update(detail)
    issues[category].append(item)


def _nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def _texts(root):
    return [node.text or "" for node in root.findall(".//a:t", NS)]


def _joined_text(root):
    return "".join(_texts(root))


def _title_info(root):
    found = False
    titles = []
    for shape in root.findall(".//p:sp", NS):
        placeholder = shape.find("./p:nvSpPr/p:nvPr/p:ph", NS)
        if placeholder is None:
            continue
        if placeholder.get("type") not in ("title", "ctrTitle"):
            continue
        found = True
        text = " ".join(
            part.strip() for part in _texts(shape) if part.strip()
        ).strip()
        if text:
            titles.append(text)
    return found, " ".join(titles).strip()


def _placeholder_hits(text, source):
    hits = []
    seen = set()
    for match in _PROMPT.finditer(text):
        start = max(0, match.start() - 12)
        end = min(len(text), match.end() + 24)
        snippet = text[start:end].strip()
        key = (match.group(0).lower(), snippet)
        if key in seen:
            continue
        seen.add(key)
        hits.append({"source": source, "match": match.group(0), "text": snippet[:100]})
        if len(hits) >= 4:
            break
    return hits


def _resolve(source_part, target):
    target = unquote(target or "").replace("\\", "/")
    if not target:
        return ""
    if target.startswith("/"):
        return posixpath.normpath(target.lstrip("/"))
    base = posixpath.dirname(source_part)
    return posixpath.normpath(posixpath.join(base, target))


def _relationship_source(rel_name):
    if rel_name == "_rels/.rels":
        return ""
    folder, filename = posixpath.split(rel_name)
    if not filename.endswith(".rels"):
        return ""
    parent = posixpath.dirname(folder)
    return posixpath.join(parent, filename[:-5])


def _rels_for(part):
    folder, filename = posixpath.split(part)
    return posixpath.join(folder, "_rels", filename + ".rels")


def _parse_xml(zf, name, issues, category="package", code="invalid_xml"):
    try:
        raw = zf.read(name)
    except KeyError:
        _add(issues, category, "missing_part", "PPTX 包中缺少部件", part=name)
        return None
    except (BadZipFile, RuntimeError, OSError) as exc:
        _add(
            issues,
            category,
            "unreadable_part",
            "PPTX 部件无法读取",
            part=name,
            error=type(exc).__name__,
        )
        return None
    try:
        return ET.fromstring(raw)
    except ET.ParseError as exc:
        _add(
            issues,
            category,
            code,
            "XML 无法解析",
            part=name,
            error=str(exc),
        )
        return None


def _read_relationships(zf, names, rel_name, issues):
    if rel_name not in names:
        return {}
    root = _parse_xml(
        zf,
        rel_name,
        issues,
        category="media",
        code="invalid_relationship_xml",
    )
    if root is None:
        return {}
    result = {}
    for item in root:
        if item.tag.rsplit("}", 1)[-1] != "Relationship":
            continue
        rid = item.get("Id")
        if not rid:
            _add(
                issues,
                "media",
                "invalid_relationship",
                "关系缺少 Id",
                part=rel_name,
            )
            continue
        result[rid] = {
            "type": item.get("Type") or "",
            "target": item.get("Target") or "",
            "mode": item.get("TargetMode") or "Internal",
        }
    return result


def _check_all_relationships(zf, names, issues):
    total = 0
    broken = []
    for rel_name in sorted(name for name in names if name.endswith(".rels")):
        root = _parse_xml(
            zf,
            rel_name,
            issues,
            category="media",
            code="invalid_relationship_xml",
        )
        if root is None:
            continue
        source_part = _relationship_source(rel_name)
        for item in root:
            if item.tag.rsplit("}", 1)[-1] != "Relationship":
                continue
            total += 1
            rid = item.get("Id") or ""
            target = item.get("Target") or ""
            mode = item.get("TargetMode") or "Internal"
            if mode.lower() == "external":
                continue
            resolved = _resolve(source_part, target)
            if not resolved or resolved not in names:
                record = {
                    "relationship": rid,
                    "part": rel_name,
                    "target": target,
                    "resolved": resolved,
                }
                broken.append(record)
                _add(
                    issues,
                    "media",
                    "missing_relationship_target",
                    "关系目标不在 PPTX 包内",
                    **record,
                )
    return total, broken


def _read_plan(raw, label):
    if isinstance(raw, dict):
        return raw, None
    if _nonempty(raw):
        try:
            return json.loads(Path(raw).read_text(encoding="utf-8")), None
        except (OSError, json.JSONDecodeError) as exc:
            return None, f"{label} 无法读取或不是 JSON: {type(exc).__name__}"
    return None, None


def _expected_slides(spec, issues):
    plan = None
    raw = spec.get("claims_plan")
    if raw is not None:
        plan, error = _read_plan(raw, "claims_plan")
        if error:
            _add(issues, "plan", "cannot_read_claims_plan", error)
            return None
        if plan is None:
            _add(issues, "config", "invalid_claims_plan", "claims_plan 必须是对象或 JSON 路径")
            return None
    elif spec.get("plan_path") is not None:
        raw_path = spec.get("plan_path")
        if not _nonempty(raw_path):
            _add(issues, "config", "invalid_plan_path", "plan_path 必须是非空路径")
            return None
        plan, error = _read_plan(raw_path, "plan_path")
        if error:
            _add(issues, "plan", "cannot_read_claims_plan", error)
            return None
        if plan is None:
            _add(issues, "plan", "invalid_claims_plan", "计划文件不是 JSON 对象")
            return None
    if plan is not None:
        slides = plan.get("slides") if isinstance(plan, dict) else None
        if not isinstance(slides, list):
            _add(issues, "plan", "invalid_claims_plan", "claims 计划缺少 slides 数组")
            return None
        return len(slides)

    expected = spec.get("expected_slides")
    if expected is None:
        return None
    if type(expected) is int and expected >= 0:
        return expected
    _add(issues, "config", "invalid_expected_slides", "expected_slides 必须是非负整数")
    return None


def _max_chars(spec, issues):
    raw = spec.get("max_chars_per_slide", 450)
    if type(raw) is int and raw > 0:
        return raw
    _add(issues, "config", "invalid_char_limit", "max_chars_per_slide 必须是正整数")
    return 450


def _base_summary(expected, limit):
    return {
        "file": None,
        "exists": False,
        "bytes": 0,
        "zip_ok": False,
        "zip_crc_ok": None,
        "core_parts_ok": False,
        "slide_count": 0,
        "slides_probed": 0,
        "expected_slides": expected,
        "slides_with_notes": 0,
        "slides_with_title_text": 0,
        "placeholder_hit_count": 0,
        "max_slide_chars": 0,
        "max_slide_chars_page": None,
        "max_chars_per_slide": limit,
        "picture_count": 0,
        "media_file_count": 0,
        "relationship_count": 0,
        "broken_relationship_count": 0,
        "issue_count": 0,
    }


def _collect_slide_parts(zf, names, presentation_root, issues):
    slide_ids = presentation_root.findall("./p:sldIdLst/p:sldId", NS)
    if not slide_ids:
        _add(issues, "slides", "no_slides", "presentation.xml 中没有幻灯片")
    relationships = _read_relationships(
        zf,
        names,
        "ppt/_rels/presentation.xml.rels",
        issues,
    )
    parts = []
    for index, node in enumerate(slide_ids, 1):
        rid = node.get(R_ID)
        relationship = relationships.get(rid) if rid else None
        if relationship is None:
            _add(
                issues,
                "media",
                "unresolved_slide_relationship",
                "幻灯片列表引用了不存在的关系",
                page=index,
                relationship=rid,
            )
            parts.append(None)
            continue
        if relationship["mode"].lower() == "external":
            _add(
                issues,
                "media",
                "external_slide_relationship",
                "幻灯片关系不应指向外部目标",
                page=index,
                relationship=rid,
            )
            parts.append(None)
            continue
        part = _resolve("ppt/presentation.xml", relationship["target"])
        if part not in names:
            _add(
                issues,
                "media",
                "missing_slide_part",
                "幻灯片部件不在 PPTX 包内",
                page=index,
                part=part,
            )
            parts.append(None)
        else:
            parts.append(part)
    return parts


def _probe_slide(zf, names, part, page, limit, issues):
    root = _parse_xml(zf, part, issues)
    if root is None:
        return {
            "no": page,
            "part": part,
            "probe": "unreadable",
            "title": "",
            "has_title_placeholder": False,
            "chars": 0,
            "has_notes": False,
            "notes_chars": 0,
            "picture_count": 0,
            "placeholder_hits": [],
        }

    slide_text = _joined_text(root)
    chars = len(re.sub(r"\s+", "", slide_text))
    title_found, title_text = _title_info(root)
    if not title_found:
        _add(
            issues,
            "titles",
            "missing_title_placeholder",
            "页面没有原生标题占位符",
            page=page,
        )
    elif not title_text:
        _add(
            issues,
            "titles",
            "empty_title_placeholder",
            "标题占位符没有文字",
            page=page,
        )

    hits = _placeholder_hits(slide_text, "slide")
    rel_path = _rels_for(part)
    relationships = _read_relationships(zf, names, rel_path, issues)

    unresolved = set()
    for element in root.iter():
        for attr, value in element.attrib.items():
            if not attr.startswith(f"{{{R_NS}}}") or not value:
                continue
            if value in relationships or value in unresolved:
                continue
            unresolved.add(value)
            _add(
                issues,
                "media",
                "unresolved_relationship_reference",
                "页面对象引用了未定义的 rId",
                page=page,
                relationship=value,
                attribute=attr.rsplit("}", 1)[-1],
            )

    notes_part = None
    notes_text = ""
    notes_chars = 0
    notes_relationship = None
    for rid, relationship in relationships.items():
        if relationship["type"].endswith("/notesSlide"):
            notes_relationship = (rid, relationship)
            break

    if notes_relationship is None:
        _add(issues, "notes", "missing_notes", "页面没有 notesSlide 关系", page=page)
    else:
        rid, relationship = notes_relationship
        if relationship["mode"].lower() == "external":
            _add(
                issues,
                "notes",
                "external_notes_relationship",
                "notesSlide 关系不应指向外部目标",
                page=page,
                relationship=rid,
            )
        else:
            notes_part = _resolve(part, relationship["target"])
            if notes_part not in names:
                _add(
                    issues,
                    "notes",
                    "missing_notes_part",
                    "notesSlide 部件不在 PPTX 包内",
                    page=page,
                    part=notes_part,
                )
            else:
                notes_root = _parse_xml(zf, notes_part, issues)
                if notes_root is not None:
                    notes_text = _joined_text(notes_root)
                    notes_chars = len(re.sub(r"\s+", "", notes_text))
                    if not notes_text.strip():
                        _add(
                            issues,
                            "notes",
                            "empty_notes",
                            "notesSlide 文本为空",
                            page=page,
                        )
                    hits.extend(_placeholder_hits(notes_text, "notes"))

    if chars > limit:
        _add(
            issues,
            "density",
            "slide_char_limit",
            "单页屏幕文字超过粗略阈值",
            page=page,
            chars=chars,
            limit=limit,
        )

    for hit in hits:
        _add(
            issues,
            "placeholders",
            "residual_placeholder_text",
            "发现模板占位文字",
            page=page,
            source=hit["source"],
            match=hit["match"],
            text=hit["text"],
        )

    return {
        "no": page,
        "part": part,
        "probe": "ok",
        "title": title_text,
        "has_title_placeholder": title_found,
        "chars": chars,
        "has_notes": bool(notes_text.strip()),
        "notes_chars": notes_chars,
        "notes_part": notes_part,
        "picture_count": len(root.findall(".//p:pic", NS)),
        "placeholder_hits": hits,
    }


def _finish(issues, summary, slides):
    counts = {category: len(items) for category, items in issues.items()}
    summary["issue_count"] = sum(counts.values())
    return {
        "ok": summary["issue_count"] == 0,
        "summary": summary,
        "slides": slides,
        "issues": issues,
        "issue_counts": counts,
    }


def run(d):
    """Probe the PPTX path and optional claims plan described by a JSON object."""
    issues = {category: [] for category in CATEGORIES}
    if not isinstance(d, dict):
        _add(issues, "config", "invalid_input", "输入必须是 JSON 对象")
        return _finish(issues, _base_summary(None, 450), [])

    limit = _max_chars(d, issues)
    expected = _expected_slides(d, issues)
    summary = _base_summary(expected, limit)
    slides = []

    raw_path = d.get("pptx")
    if not _nonempty(raw_path):
        _add(issues, "config", "missing_pptx_path", "缺少非空的 pptx 路径")
        return _finish(issues, summary, slides)
    path = Path(raw_path)
    summary["file"] = str(path)

    try:
        if not path.is_file():
            _add(issues, "package", "file_not_found", "PPTX 文件不存在或不是文件")
            return _finish(issues, summary, slides)
        summary["bytes"] = path.stat().st_size
    except OSError as exc:
        _add(
            issues,
            "package",
            "file_stat_failed",
            "无法读取 PPTX 文件信息",
            error=type(exc).__name__,
        )
        return _finish(issues, summary, slides)
    summary["exists"] = True

    try:
        archive = ZipFile(path)
    except (BadZipFile, OSError) as exc:
        _add(
            issues,
            "package",
            "not_a_pptx_zip",
            "文件不是可打开的 PPTX/ZIP 包",
            error=type(exc).__name__,
        )
        return _finish(issues, summary, slides)

    with archive:
        summary["zip_ok"] = True
        names = set(archive.namelist())
        try:
            bad_member = archive.testzip()
        except (BadZipFile, RuntimeError, OSError) as exc:
            summary["zip_crc_ok"] = False
            _add(
                issues,
                "package",
                "zip_crc_check_failed",
                "ZIP CRC 检查无法完成",
                error=type(exc).__name__,
            )
        else:
            summary["zip_crc_ok"] = bad_member is None
            if bad_member is not None:
                _add(
                    issues,
                    "package",
                    "zip_crc_error",
                    "ZIP 部件 CRC 校验失败",
                    part=bad_member,
                )

        missing_core = [part for part in CORE_PARTS if part not in names]
        for part in missing_core:
            _add(
                issues,
                "package",
                "missing_core_part",
                "PPTX 缺少关键部件",
                part=part,
            )

        content_types_ok = False
        if "[Content_Types].xml" in names:
            content_types_ok = _parse_xml(
                archive, "[Content_Types].xml", issues
            ) is not None

        relationship_count, broken = _check_all_relationships(
            archive, names, issues
        )
        summary["relationship_count"] = relationship_count
        summary["broken_relationship_count"] = len(broken)
        summary["media_file_count"] = sum(
            1 for name in names if name.startswith("ppt/media/") and not name.endswith("/")
        )

        presentation_root = None
        if "ppt/presentation.xml" in names:
            presentation_root = _parse_xml(
                archive, "ppt/presentation.xml", issues
            )

        slide_parts = []
        if presentation_root is not None:
            slide_parts = _collect_slide_parts(
                archive, names, presentation_root, issues
            )
            if expected is not None and len(slide_parts) != expected:
                _add(
                    issues,
                    "plan",
                    "slide_count_mismatch",
                    "PPTX 页数与 claims 计划不一致",
                    expected=expected,
                    actual=len(slide_parts),
                )
        elif expected is not None:
            _add(
                issues,
                "plan",
                "slide_count_mismatch",
                "presentation.xml 不可读，无法核对 claims 计划页数",
                expected=expected,
                actual=0,
            )

        for page, part in enumerate(slide_parts, 1):
            if part is None:
                slides.append({
                    "no": page,
                    "part": None,
                    "probe": "missing",
                    "title": "",
                    "has_title_placeholder": False,
                    "chars": 0,
                    "has_notes": False,
                    "notes_chars": 0,
                    "picture_count": 0,
                    "placeholder_hits": [],
                })
                continue
            slides.append(
                _probe_slide(archive, names, part, page, limit, issues)
            )

        summary["core_parts_ok"] = (
            not missing_core
            and content_types_ok
            and presentation_root is not None
        )
        summary["slide_count"] = len(slide_parts)
        summary["slides_probed"] = sum(
            1 for row in slides if row.get("probe") == "ok"
        )
        summary["slides_with_notes"] = sum(
            1 for row in slides if row.get("has_notes")
        )
        summary["slides_with_title_text"] = sum(
            1 for row in slides if row.get("title")
        )
        summary["placeholder_hit_count"] = sum(
            len(row.get("placeholder_hits", [])) for row in slides
        )
        if slides:
            peak = max(slides, key=lambda row: row.get("chars", 0))
            summary["max_slide_chars"] = peak.get("chars", 0)
            summary["max_slide_chars_page"] = (
                peak.get("no") if peak.get("chars", 0) else None
            )
        summary["picture_count"] = sum(
            row.get("picture_count", 0) for row in slides
        )

    return _finish(issues, summary, slides)


if __name__ == "__main__":
    d = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    result = run(d)
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    if not result["ok"]:
        raise SystemExit(1)
