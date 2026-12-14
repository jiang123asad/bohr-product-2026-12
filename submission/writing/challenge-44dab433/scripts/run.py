#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Remove redundant defensive language while retaining necessary limitations.

The editor is deliberately conservative: negative results, design boundaries,
reported resource constraints, locked text and out-of-scope bytes are retained.
All revisions are patches to the original source string; unchanged documents,
including short Chinese and Markdown documents, are returned verbatim.

Outputs: ``revised.md``, ``diff.patch``, ``rationale.csv``,
``fidelity_report.json`` and ``result.json``.
"""

from __future__ import annotations

import difflib
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402
import defensive  # noqa: E402

CHALLENGE_ID = "challenge-44dab433"

LOCK_KEYS = {
    "locked_text", "locked_texts", "lock_text", "locks", "locked",
    "protected_text", "protected_spans", "preserve_text", "preserved_text",
    "do_not_edit", "frozen_text", "verbatim_text", "locked_paragraphs",
    "protected_paragraphs",
}
SCOPE_KEYS = {
    "edit_scope", "editing_scope", "editable_scope", "authorized_scope",
    "authorized_range", "edit_range", "editing_range", "editable_range",
    "target_scope", "target_paragraphs", "editable_paragraphs",
    "only_edit", "edit_sections", "editable_sections",
}


# ---------------------------------------------------------------------------
# Input and material evidence
# ---------------------------------------------------------------------------


def locate_manuscript(case: dict, docs: list[core.Doc]) -> tuple[str, str]:
    """Locate the source without imposing an arbitrary minimum length."""
    for key in ("manuscript", "draft", "text", "source_text"):
        val = case.get(key)
        if isinstance(val, str) and val.strip():
            return val, f"case.json:{key}"
    for key in ("manuscript_file", "draft_file", "source_file"):
        val = case.get(key)
        if isinstance(val, str):
            for doc in docs:
                if doc.path and Path(doc.path).name == Path(val).name:
                    return doc.text, doc.path
            p = Path(val)
            if p.is_file():
                text, _ = core.read_text(p)
                return text, str(p)
    prose = [d for d in docs if d.kind in ("md", "markdown", "txt", "text", "docx")
             and not any(h in d.name.lower() for h in
                         ("evidence", "record", "source", "note", "limitation", "method"))]
    if prose:
        chosen = max(prose, key=lambda d: len(d.text))
        return chosen.text, chosen.path or chosen.doc_id
    return "", ""


def collect_evidence_records(case: dict, docs: list[core.Doc], manuscript_name: str) -> list[dict]:
    """Keep material ids and exact quotes alongside the text used for matching."""
    records: list[dict] = []
    seen: set[tuple[str, str]] = set()

    def add(material_id: str, text: Any, source: str) -> None:
        if not isinstance(text, str) or not text.strip():
            return
        quote = text.strip()
        material_id = str(material_id or f"material-{len(records) + 1:02d}")
        key = (material_id, quote)
        if key in seen:
            return
        seen.add(key)
        records.append({"material_id": material_id, "text": quote,
                        "quote": quote, "source": source})

    evidence_keys = ("materials", "evidence", "research_records", "records",
                     "limitations", "notes", "observations")
    for node in core._walk_dicts(case):
        for key in evidence_keys:
            val = node.get(key)
            if isinstance(val, list):
                for index, item in enumerate(val):
                    if isinstance(item, dict):
                        text = (item.get("text") or item.get("content") or item.get("note")
                                or item.get("quote") or "")
                        material_id = (item.get("id") or item.get("material_id")
                                       or item.get("name") or f"{key}-{index + 1:02d}")
                        add(material_id, text, f"case.json:{key}[{index}]")
                    elif isinstance(item, str):
                        add(f"{key}-{index + 1:02d}", item, f"case.json:{key}[{index}]")
            elif isinstance(val, dict):
                text = val.get("text") or val.get("content") or val.get("note") or val.get("quote")
                add(val.get("id") or val.get("material_id") or key, text, f"case.json:{key}")

    for doc in docs:
        if doc.path == manuscript_name or doc.kind == "json":
            continue
        in_materials = bool(doc.path and any(part.casefold() == "materials" for part in Path(doc.path).parts))
        if (in_materials or any(h in doc.name.lower() for h in
                ("evidence", "record", "limitation", "method", "note", "source"))):
            add(doc.doc_id, doc.text, doc.path or f"inline:{doc.doc_id}")
    return records


def collect_evidence(case: dict, docs: list[core.Doc], manuscript_name: str) -> str:
    """Backward-compatible text view used by the span classifier."""
    return "\n".join(record["text"] for record in
                     collect_evidence_records(case, docs, manuscript_name))


def attach_material_evidence(issues: list[dict], records: list[dict]) -> list[dict]:
    """Annotate decisions with the best available material id and verbatim quote."""
    rows: list[dict] = []
    for issue in issues:
        best: tuple[tuple[float, float, int], dict, dict] | None = None
        sentence = issue.get("sentence_text") or issue.get("span") or ""
        for record in records:
            match = defensive.evidence_match(sentence, record["text"])
            rank = (int(bool(match.get("supported"))), float(match.get("score", 0)), len(match.get("shared", [])))
            if best is None or rank > best[0]:
                best = (rank, record, match)
        if best is None:
            continue
        (_, record, match) = best
        # A quote is useful only when there is some lexical connection.  A zero
        # score is not promoted to support merely because a material exists.
        if not match.get("shared") and not match.get("supported"):
            continue
        merged = dict(issue.get("evidence") or {})
        merged.update({
            "material_id": record["material_id"],
            "source": record["source"],
            "quote": record["quote"],
            "score": match["score"],
            "supported": bool(match["supported"]),
            "shared": match["shared"],
            "quote_score": match["score"],
            "quote_supported": match["supported"],
        })
        issue["evidence"] = merged
        rows.append({
            "issue_id": issue.get("issue_id", ""),
            "claim": issue.get("sentence_text") or issue.get("span") or "",
            "locator": issue.get("locator", ""),
            "material_id": record["material_id"],
            "source": record["source"],
            "quote": record["quote"],
            "score": match["score"],
            "supported": bool(match["supported"]),
        })
    return rows


# ---------------------------------------------------------------------------
# Locked text and authorized edit ranges
# ---------------------------------------------------------------------------


def _as_list(value: Any) -> list:
    return value if isinstance(value, list) else [value]


def _all_occurrences(text: str, needle: str) -> list[tuple[int, int]]:
    if not needle:
        return []
    spans = []
    start = 0
    while True:
        index = text.find(needle, start)
        if index < 0:
            break
        spans.append((index, index + len(needle)))
        start = index + max(1, len(needle))
    return spans


def _number_selection(value: Any) -> list[int]:
    """Expand 1-based selections such as ``2``, ``2-4`` or ``[1, 3]``."""
    if isinstance(value, int) and not isinstance(value, bool):
        return [value] if value > 0 else []
    if isinstance(value, list):
        out = []
        for item in value:
            out.extend(_number_selection(item))
        return sorted(set(out))
    if not isinstance(value, str):
        return []
    out: set[int] = set()
    for part in re.split(r"[,，、;；]|\s+and\s+|\s+和\s*", value, flags=re.IGNORECASE):
        part = part.strip()
        match = re.search(r"(\d+)\s*(?:-|–|—|to|至|到)\s*(\d+)", part, re.IGNORECASE)
        if match:
            first, last = int(match.group(1)), int(match.group(2))
            if last >= first and last - first <= 10000:
                out.update(range(first, last + 1))
            continue
        # A part may contain an instruction around one number.  Do not collect
        # multiple unrelated numbers as independent paragraphs by accident.
        numbers = re.findall(r"\d+", part)
        if len(numbers) == 1:
            out.add(int(numbers[0]))
    return sorted(n for n in out if n > 0)


def _paragraph_selection(manuscript: str, selection: Any) -> list[tuple[int, int]]:
    wanted = set(_number_selection(selection))
    return [(p["start"], p["end"]) for p in core.paragraph_spans(manuscript)
            if p["index"] in wanted]


def _line_spans(manuscript: str, selection: Any) -> list[tuple[int, int]]:
    wanted = set(_number_selection(selection))
    spans = []
    cursor = 0
    for index, line in enumerate(manuscript.splitlines(keepends=True), 1):
        content = line.rstrip("\r\n")
        if index in wanted:
            spans.append((cursor, cursor + len(content)))
        cursor += len(line)
    if cursor < len(manuscript) and len(manuscript.splitlines()) + 1 in wanted:
        spans.append((cursor, len(manuscript)))
    return spans


def _section_spans(manuscript: str, selectors: Any) -> list[tuple[int, int]]:
    wanted = [str(v).strip().casefold() for v in _as_list(selectors)
              if isinstance(v, (str, int)) and str(v).strip()]
    if not wanted:
        return []
    headings = []
    cursor = 0
    for line in manuscript.splitlines(keepends=True):
        content = line.rstrip("\r\n")
        match = re.match(r"^\s*(#{1,6})\s+(.+?)\s*$", content)
        if match:
            title = re.sub(r"\s+#*$", "", match.group(2)).strip()
            headings.append({"start": cursor, "level": len(match.group(1)), "title": title})
        cursor += len(line)
    spans = []
    for selector in wanted:
        # Exact headings win over substring matches for that selector.  A request
        # for "Discussion" must not silently authorize "Discussion and Conclusions".
        exact = [heading for heading in headings if heading["title"].casefold() == selector]
        selected = exact or [heading for heading in headings if selector in heading["title"].casefold()]
        for heading in selected:
            end = len(manuscript)
            index = headings.index(heading)
            for later in headings[index + 1:]:
                if later["level"] <= heading["level"]:
                    end = later["start"]
                    break
            spans.append((heading["start"], end))
    return _merge_spans(spans)


def _merge_spans(spans: Iterable[tuple[int, int]]) -> list[tuple[int, int]]:
    ordered = sorted((int(a), int(b)) for a, b in spans if int(b) >= int(a))
    merged: list[list[int]] = []
    for start, end in ordered:
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return [(a, b) for a, b in merged]


def _section_selector(text: str) -> str:
    """Extract a section title from natural English/Chinese scope or lock prose."""
    quoted_en = re.search(
        r"\b(?:the\s+)?[\"'“`]([^\"'”`]+)[\"'”`]\s+section\b",
        text, re.IGNORECASE)
    if quoted_en:
        return quoted_en.group(1).strip()
    quoted_zh = re.search(r"[\"'“`]([^\"'”`]+)[\"'”`]\s*(?:部分|章节|节)", text)
    if quoted_zh:
        return quoted_zh.group(1).strip()

    section_match = re.search(
        r"(?:^|\b(?:edit|revise|lock|preserve)\s+)section\s+(?:named\s+)?[\"'`]?([A-Za-z][A-Za-z0-9 _-]{0,80}?)[\"'`]?(?:\s+only|\s+unchanged|\s*$|[,.;])",
        text, re.IGNORECASE)
    selector = ""
    if section_match:
        selector = section_match.group(1).strip()
    else:
        trailing_section = re.search(
            r"\b(?:the\s+)?([A-Za-z][A-Za-z0-9 _-]{0,60}?)\s+section\b",
            text, re.IGNORECASE)
        if trailing_section:
            selector = trailing_section.group(1).strip()
    if selector:
        selector = re.sub(
            r"^(?:(?:only\s+)?(?:edit|revise)|(?:edit|revise)\s+only|do\s+not\s+(?:edit|revise)|"
            r"(?:keep|preserve|leave|lock)(?:\s+the)?)\s+(?:the\s+)?",
            "", selector, flags=re.IGNORECASE).strip()
        return re.sub(r"\s+(?:unchanged|verbatim|only)$", "", selector, flags=re.IGNORECASE).strip()

    zh = re.search(r"([\w\u4e00-\u9fff-]{1,60}?)(?:部分|章节|节)(?:\s|$|[，。；,.;])", text)
    if zh:
        selector = zh.group(1)
        selector = re.sub(
            r"^(?:仅|只)?(?:编辑|修改|修订)|^(?:不得|禁止|不要)?(?:编辑|修改|修订)|"
            r"^(?:保持|保留|锁定)(?:为原文|原文)?",
            "", selector).strip(" \t的")
        return selector
    return ""


def _scope_text(text: str, manuscript: str) -> tuple[list[tuple[int, int]], str | None]:
    """Parse explicit multi-paragraph/line/section/excerpt scope syntax."""
    text = text.strip()
    if not text:
        return [], None
    structure_text = re.sub(r"`[^`]+`|\"[^\"\r\n]+\"|“[^”]+”", " ", text)
    combined_spans: list[tuple[int, int]] = []
    combined_errors: list[str] = []
    recognized = False

    # Structural syntax precedes quoted excerpts: in `section "Discussion"`,
    # Discussion names a section rather than authorizing only the heading bytes.
    paragraph_patterns = [
        r"\b(?:paragraphs?|paras?\.?)\s*(?:nos?\.?\s*)?([0-9]+(?:\s*(?:-|–|—|to|,|and)\s*[0-9]+)*)",
        r"第\s*([0-9]+(?:\s*(?:-|–|—|至|到|,|，|、|和)\s*[0-9]+)*)\s*段",
        r"([0-9]+(?:\s*(?:-|–|—|至|到|,|，|、|和)\s*[0-9]+)*)\s*段",
    ]
    paragraph_spans: list[tuple[int, int]] = []
    paragraph_errors: list[str] = []
    paragraph_seen = False
    for pattern in paragraph_patterns:
        for match in re.finditer(pattern, structure_text, re.IGNORECASE):
            paragraph_seen = True
            selected = _paragraph_selection(manuscript, match.group(1))
            if selected:
                paragraph_spans.extend(selected)
            else:
                paragraph_errors.append(f"requested paragraph scope not found: {match.group(0)}")
    if paragraph_seen:
        recognized = True
        combined_spans.extend(paragraph_spans)
        combined_errors.extend(paragraph_errors)

    line_spans: list[tuple[int, int]] = []
    line_errors: list[str] = []
    line_seen = False
    for match in re.finditer(
            r"\blines?\s+([0-9]+(?:\s*(?:-|–|—|to|,|and)\s*[0-9]+)*)",
            structure_text, re.IGNORECASE):
        line_seen = True
        selected = _line_spans(manuscript, match.group(1))
        if selected:
            line_spans.extend(selected)
        else:
            line_errors.append(f"requested line scope not found: {match.group(0)}")
    if line_seen:
        recognized = True
        combined_spans.extend(line_spans)
        combined_errors.extend(line_errors)

    selector = (_section_selector(text) if re.search(
        r"\bsection\b|部分|章节", structure_text, re.IGNORECASE) else "")
    if selector:
        recognized = True
        spans = _section_spans(manuscript, selector)
        if spans:
            combined_spans.extend(spans)
        else:
            combined_errors.append(f"requested section not found: {selector}")

    offset_match = re.search(r"\b(?:character|char|offset)s?\s*(\d+)\s*(?:-|–|—|to)\s*(\d+)",
                             structure_text, re.IGNORECASE)
    if offset_match:
        recognized = True
        start, end = int(offset_match.group(1)), int(offset_match.group(2))
        if 0 <= start <= end <= len(manuscript):
            combined_spans.append((start, end))
        else:
            combined_errors.append(f"character scope is outside the manuscript: {start}-{end}")

    # Collect every exact excerpt on the line, not only the first.  This is
    # important for one instruction that authorizes several disjoint passages.
    excerpts = re.findall(r"`([^`]+)`|\"([^\"\r\n]+)\"|“([^”]+)”", text)
    excerpt_spans: list[tuple[int, int]] = []
    missing: list[str] = []
    for groups in excerpts:
        excerpt = next((value for value in groups if value), "")
        spans = _all_occurrences(manuscript, excerpt)
        if spans:
            excerpt_spans.extend(spans)
        elif excerpt:
            missing.append(excerpt)
    if excerpt_spans or missing:
        recognized = True
        combined_spans.extend(excerpt_spans)
        if missing:
            combined_errors.append(
                "requested scope excerpt not found: "
                + "; ".join(core.truncate(v, 100) for v in missing))

    if recognized:
        return _merge_spans(combined_spans), "; ".join(dict.fromkeys(combined_errors)) or None
    stripped = text.strip().strip("\"'“”")
    if stripped and stripped in manuscript:
        return _all_occurrences(manuscript, stripped), None
    return [], f"unrecognized edit scope: {core.truncate(text, 160)}"


def _scope_node(value: Any, manuscript: str, key: str = "") -> tuple[list[tuple[int, int]], list[str]]:
    spans: list[tuple[int, int]] = []
    errors: list[str] = []
    key = key.casefold()
    if isinstance(value, list):
        for item in value:
            child, child_errors = _scope_node(item, manuscript, key)
            spans.extend(child)
            errors.extend(child_errors)
        return spans, errors
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "paragraph" in key or "only_edit" in key:
            return _paragraph_selection(manuscript, int(value)), []
        return [], [f"numeric edit scope requires explicit offsets: {value}"]
    if isinstance(value, str):
        if "paragraph" in key:
            selected = _paragraph_selection(manuscript, value)
            return (selected, []) if selected else ([], [f"requested paragraph scope not found: {value}"])
        if "section" in key:
            selected = _section_spans(manuscript, value)
            return (selected, []) if selected else ([], [f"requested section not found: {value}"])
        found, error = _scope_text(value, manuscript)
        return found, ([error] if error else [])
    if not isinstance(value, dict):
        return [], []

    # Offset objects are zero-based, half-open, matching Python slicing.
    start = next((value.get(k) for k in ("start", "start_offset", "char_start", "from")
                  if isinstance(value.get(k), int)), None)
    end = next((value.get(k) for k in ("end", "end_offset", "char_end", "to")
                if isinstance(value.get(k), int)), None)
    if start is not None or end is not None:
        if isinstance(start, int) and isinstance(end, int) and 0 <= start <= end <= len(manuscript):
            spans.append((start, end))
        else:
            errors.append(f"invalid zero-based edit offsets: {start!r}-{end!r}")
    for paragraph_key in ("paragraph", "paragraphs", "paragraph_index", "paragraph_indices"):
        if paragraph_key in value:
            selected = _paragraph_selection(manuscript, value[paragraph_key])
            if selected:
                spans.extend(selected)
            else:
                errors.append(f"requested paragraph scope not found: {value[paragraph_key]!r}")
    if "start_paragraph" in value or "end_paragraph" in value:
        first = value.get("start_paragraph", 1)
        last = value.get("end_paragraph", first)
        selected = _paragraph_selection(manuscript, f"{first}-{last}")
        if selected:
            spans.extend(selected)
        else:
            errors.append(f"requested paragraph range not found: {first!r}-{last!r}")
    for line_key in ("line", "lines"):
        if line_key in value:
            selected = _line_spans(manuscript, value[line_key])
            if selected:
                spans.extend(selected)
            else:
                errors.append(f"requested line scope not found: {value[line_key]!r}")
    for section_key in ("section", "sections"):
        if section_key in value:
            selected = _section_spans(manuscript, value[section_key])
            if selected:
                spans.extend(selected)
            else:
                errors.append(f"requested section not found: {value[section_key]!r}")
    for nested_key in ("range", "ranges", "spans", "targets"):
        if nested_key in value:
            child, child_errors = _scope_node(value[nested_key], manuscript, nested_key)
            spans.extend(child)
            errors.extend(child_errors)
    for text_key in ("text", "excerpt", "quote", "target", "value"):
        if isinstance(value.get(text_key), str):
            child, child_errors = _scope_node(value[text_key], manuscript, key)
            spans.extend(child)
            errors.extend(child_errors)
    if not spans and not errors and value:
        errors.append(f"unrecognized structured edit scope under {key or 'scope'}")
    return spans, errors


def _task_sections(task_text: str) -> list[tuple[str, str]]:
    lines = task_text.splitlines(keepends=True)
    headings = []
    for index, line in enumerate(lines):
        match = re.match(r"^\s*#{1,6}\s+(.+?)\s*$", line.rstrip("\r\n"))
        if match:
            headings.append((index, match.group(1)))
    sections = []
    for pos, (index, title) in enumerate(headings):
        end = headings[pos + 1][0] if pos + 1 < len(headings) else len(lines)
        sections.append((title, "".join(lines[index + 1:end]).strip()))
    return sections


def _is_structural_lock_instruction(text: str) -> bool:
    return bool(re.search(
        r"\b(?:paragraphs?|paras?\.?|section)\b|段|部分|章节", text, re.IGNORECASE))


def _task_lock_texts(task_text: str) -> list[str]:
    locks: list[str] = []
    lock_heading = re.compile(r"lock|do not edit|keep verbatim|preserve|锁定|不得修改|保持原文|禁止修改", re.IGNORECASE)
    for title, body in _task_sections(task_text):
        if not lock_heading.search(title):
            continue
        fenced = re.findall(r"```(?:text|markdown|md)?\s*\n(.*?)```", body, re.DOTALL | re.IGNORECASE)
        if fenced:
            locks.extend(value.rstrip("\r\n") for value in fenced if value.strip())
        inline = re.findall(r"`([^`]+)`", body)
        locks.extend(value for value in inline if value.strip())
        bullets = re.findall(r"(?m)^\s*(?:[-*+]|\d+[.)])\s+(.+?)\s*$", body)
        for bullet in bullets:
            if re.fullmatch(r"`[^`]+`", bullet.strip()):
                continue
            # In "- Keep `exact source` unchanged", only the code span is a
            # lock.  Treating the instructional bullet itself as source text
            # creates a false not-found conflict while the real lock is present.
            if re.search(r"`[^`]+`", bullet):
                continue
            # Structural instructions are resolved to source intervals by
            # _task_structural_locks; their prose is not a literal manuscript lock.
            if _is_structural_lock_instruction(bullet):
                continue
            value = bullet.strip()
            if ((len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'")
                    or (value.startswith("“") and value.endswith("”"))):
                value = value[1:-1]
            if value and value not in locks:
                locks.append(value)
        if (not fenced and not inline and not bullets and body.strip()
                and not _is_structural_lock_instruction(body)):
            locks.append(body.strip())
    inline_lock = re.compile(
        r"(?im)^\s*(?:locked(?:\s+text)?|do not edit|keep verbatim|锁定文本|不得修改|保持原文)"
        r"\s*[:：]\s*(.+?)\s*$")
    for match in inline_lock.finditer(task_text):
        value = match.group(1).strip()
        code = re.fullmatch(r"`(.+)`", value)
        if code:
            value = code.group(1)
        elif ((len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'")
              or (value.startswith("“") and value.endswith("”"))):
            value = value[1:-1]
        if value:
            locks.append(value)
    return list(dict.fromkeys(lock for lock in locks if lock.strip()))


def _task_structural_locks(task_text: str, manuscript: str) -> tuple[list[tuple[int, int]], list[str]]:
    """Resolve narrative paragraph/section locks to exact source intervals."""
    lock_cue = re.compile(
        r"do\s+not\s+(?:edit|revise)|keep\b[^.\r\n]*\b(?:unchanged|verbatim)|"
        r"preserve|lock|锁定|不得修改|禁止修改|不要修改|保持原文|保持不变",
        re.IGNORECASE)
    spans: list[tuple[int, int]] = []
    errors: list[str] = []
    for raw_line in task_text.splitlines():
        line = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s*", "", raw_line).strip()
        if not line or line.startswith("#") or not lock_cue.search(line):
            continue
        if not _is_structural_lock_instruction(line):
            continue
        found, error = _scope_text(line, manuscript)
        spans.extend(found)
        if error:
            errors.append(f"task structural lock could not be resolved: {error}")
    return _merge_spans(spans), list(dict.fromkeys(errors))


def _case_locks(case: dict, manuscript: str) -> tuple[list[tuple[int, int]], list[str]]:
    spans: list[tuple[int, int]] = []
    errors: list[str] = []

    def add(value: Any, key: str = "") -> None:
        key = key.casefold()
        if isinstance(value, list):
            for item in value:
                add(item, key)
            return
        if isinstance(value, int) and not isinstance(value, bool):
            if "paragraph" in key:
                selected = _paragraph_selection(manuscript, value)
                if selected:
                    spans.extend(selected)
                else:
                    errors.append(f"locked paragraph not found: {value}")
            return
        if isinstance(value, str):
            if "paragraph" in key:
                selected = _paragraph_selection(manuscript, value)
                if selected:
                    spans.extend(selected)
                else:
                    errors.append(f"locked paragraph not found: {value}")
                return
            # Structured JSON escapes are decoded by json; surrounding quotes
            # are syntax, but internal whitespace is significant.
            text = value
            if len(text) >= 2 and ((text[0] == text[-1] and text[0] in "\"'")
                                   or (text.startswith("“") and text.endswith("”"))):
                text = text[1:-1]
            found = _all_occurrences(manuscript, text)
            if found:
                spans.extend(found)
            elif text.strip():
                errors.append(f"locked text not found verbatim: {core.truncate(text, 120)}")
            return
        if not isinstance(value, dict):
            return
        start = next((value.get(k) for k in ("start", "start_offset", "char_start")
                      if isinstance(value.get(k), int)), None)
        end = next((value.get(k) for k in ("end", "end_offset", "char_end")
                    if isinstance(value.get(k), int)), None)
        if start is not None or end is not None:
            if isinstance(start, int) and isinstance(end, int) and 0 <= start <= end <= len(manuscript):
                spans.append((start, end))
            else:
                errors.append(f"invalid locked offsets: {start!r}-{end!r}")
        for paragraph_key in ("paragraph", "paragraphs"):
            if paragraph_key in value:
                add(value[paragraph_key], "locked_paragraphs")
        for text_key in ("text", "quote", "value", "excerpt"):
            if text_key in value:
                add(value[text_key], "locked_text")
        for nested_key in ("ranges", "spans"):
            if nested_key in value:
                add(value[nested_key], "locked_ranges")

    for node in core._walk_dicts(case):
        for key, value in node.items():
            if str(key).casefold() in LOCK_KEYS:
                add(value, str(key))
    return _merge_spans(spans), errors


def _task_scope(task_text: str, manuscript: str) -> tuple[list[tuple[int, int]], bool, list[str]]:
    spans: list[tuple[int, int]] = []
    errors: list[str] = []
    explicit = False
    scope_heading = re.compile(r"edit(?:ing)?\s+(?:scope|range)|authorized\s+(?:scope|range)|"
                               r"editable\s+(?:scope|range)|编辑范围|修改范围|可编辑范围", re.IGNORECASE)
    scope_cue = re.compile(r"\b(?:only\s+(?:edit|revise)|(?:edit|revise)\s+only|"
                           r"(?:edits?|revisions?)\s+(?:are|is)\s+limited\s+to|"
                           r"authorized\s+(?:edit\s+)?(?:scope|range)|edit(?:ing)?\s+scope|"
                           r"editable\s+(?:scope|range))\b|"
                           r"仅(?:编辑|修改)|只(?:编辑|修改)|编辑范围|修改范围|可编辑范围", re.IGNORECASE)
    candidates = []
    for title, body in _task_sections(task_text):
        if scope_heading.search(title):
            candidates.extend(line.strip() for line in body.splitlines() if line.strip())
    for line in task_text.splitlines():
        # Headings are handled with their bodies above; treating a heading as a
        # source excerpt would create a spurious "unrecognized scope" conflict.
        if line.lstrip().startswith("#"):
            continue
        if scope_cue.search(line):
            candidates.append(line.strip())
    for candidate in dict.fromkeys(candidates):
        # Bullet/number decoration is not part of an exact source excerpt.
        candidate = re.sub(r"^(?:[-*+]|\d+[.)])\s*", "", candidate).strip()
        if not candidate or candidate.startswith("```"):
            continue
        explicit = True
        found, error = _scope_text(candidate, manuscript)
        spans.extend(found)
        if error:
            errors.append(error)
    return _merge_spans(spans), explicit, errors


def build_edit_policy(case: dict, task_text: str, manuscript: str) -> dict:
    """Resolve case/task locks and ranges; task scope wins, conflicts stay visible."""
    locks, lock_errors = _case_locks(case, manuscript)
    for text in _task_lock_texts(task_text or ""):
        found = _all_occurrences(manuscript, text)
        if found:
            locks.extend(found)
        else:
            lock_errors.append(f"task locked text not found verbatim: {core.truncate(text, 120)}")
    structural_locks, structural_errors = _task_structural_locks(task_text or "", manuscript)
    locks.extend(structural_locks)
    lock_errors.extend(structural_errors)
    locks = _merge_spans(locks)

    case_spans: list[tuple[int, int]] = []
    case_errors: list[str] = []
    case_explicit = False
    for node in core._walk_dicts(case):
        for key, value in node.items():
            if str(key).casefold() in SCOPE_KEYS:
                case_explicit = True
                found, errors = _scope_node(value, manuscript, str(key))
                case_spans.extend(found)
                case_errors.extend(errors)
    task_spans, task_explicit, task_errors = _task_scope(task_text or "", manuscript)
    case_spans = _merge_spans(case_spans)
    task_spans = _merge_spans(task_spans)
    conflicts = list(lock_errors + case_errors + task_errors)
    if case_explicit and task_explicit and case_spans != task_spans:
        conflicts.append("case.json and task.md specify different edit scopes; task.md was used")
    if task_explicit:
        allowed: list[tuple[int, int]] | None = task_spans
    elif case_explicit:
        allowed = case_spans
    else:
        allowed = None  # None means the full manuscript, not an empty scope.
    return {
        "allowed": allowed,
        "locks": locks,
        "conflicts": list(dict.fromkeys(conflicts)),
        "case_scope": case_spans if case_explicit else None,
        "task_scope": task_spans if task_explicit else None,
    }


def _changed_ranges(before: str, after: str, include_equal: bool = False):
    matcher = difflib.SequenceMatcher(None, before, after, autojunk=False)
    opcodes = [list(op) for op in matcher.get_opcodes()]
    # SequenceMatcher may align a repeated full stop with a deleted sentence's
    # full stop rather than the preceding sentence's.  The resulting deletion
    # then appears to include an unrelated byte.  Canonicalize interior pure
    # deletions towards the longest common prefix, keeping all adjacent equal
    # opcodes consistent for both audits and final-sentence projection.
    for index in range(1, len(opcodes) - 1):
        op = opcodes[index]
        if op[0] != "delete" or opcodes[index - 1][0] != "equal" or opcodes[index + 1][0] != "equal":
            continue
        following = opcodes[index + 1]
        shift = 0
        while (op[1] + shift < op[2] + shift
               and op[2] + shift < len(before)
               and shift < following[2] - following[1]
               and before[op[1] + shift] == before[op[2] + shift]):
            shift += 1
        if not shift:
            continue
        previous = opcodes[index - 1]
        previous[2] += shift
        previous[4] += shift
        op[1] += shift
        op[2] += shift
        op[3] += shift
        op[4] += shift
        following[1] += shift
        following[3] += shift
    for tag, i1, i2, j1, j2 in opcodes:
        if include_equal or tag != "equal":
            yield tag, i1, i2, j1, j2


def revision_bound_violations(before: str, after: str, policy: dict) -> list[str]:
    """Check every differing source byte against scope and locked intervals."""
    violations = []
    allowed = policy.get("allowed")
    locks = policy.get("locks", [])
    for tag, start, end, j1, j2 in _changed_ranges(before, after):
        if allowed is not None:
            if start == end:
                permitted = any(a <= start <= b for a, b in allowed)
            else:
                permitted = any(a <= start and end <= b for a, b in allowed)
            if not permitted:
                violations.append(f"{tag} at {start}:{end} is outside the authorized edit range")
        for lock_start, lock_end in locks:
            overlap = (start < lock_end and lock_start < end)
            insertion_inside = start == end and lock_start < start < lock_end
            if overlap or insertion_inside:
                violations.append(f"{tag} at {start}:{end} intersects locked text {lock_start}:{lock_end}")
    return list(dict.fromkeys(violations))


ACTIONABLE_ACTIONS = {"remove", "rewrite", "remove_unverified"}
WHOLE_SENTENCE_REMOVE_CATEGORIES = {
    "unsourced_alternative", "unsourced_alternative_zh", "generic_caution",
    "generic_future_work", "generic_future_work_zh", "repeated_limitation",
}


def attach_source_offsets(manuscript: str, issues: list[dict]) -> list[str]:
    """Attach absolute raw-source offsets after ``revise_manuscript`` mapping.

    These offsets make the final response auditable without trusting a claim
    that a proposed edit was applied.  A mismatch is an error, never a reason
    to clamp a range and silently authorize a different part of the source.
    """
    errors: list[str] = []
    paragraphs = core.paragraph_spans(manuscript)
    for issue in issues:
        issue_id = issue.get("issue_id", "unknown")
        paragraph = issue.get("paragraph")
        if not isinstance(paragraph, int) or not 1 <= paragraph <= len(paragraphs):
            errors.append(f"{issue_id}: invalid source paragraph {paragraph!r}")
            continue
        base = paragraphs[paragraph - 1]["start"]
        raw = paragraphs[paragraph - 1]["text"]
        ranges = {}
        for prefix in ("span", "sentence"):
            start = issue.get(f"{prefix}_start")
            end = issue.get(f"{prefix}_end")
            if not isinstance(start, int) or not isinstance(end, int) or not 0 <= start <= end <= len(raw):
                errors.append(f"{issue_id}: invalid raw {prefix} offsets {start!r}:{end!r}")
                continue
            ranges[prefix] = (base + start, base + end)
        if len(ranges) != 2:
            continue
        for prefix, (start, end) in ranges.items():
            issue[f"source_{prefix}_start"] = start
            issue[f"source_{prefix}_end"] = end
        raw_span = manuscript[ranges["span"][0]:ranges["span"][1]]
        raw_sentence = manuscript[ranges["sentence"][0]:ranges["sentence"][1]]
        if core.norm_ws(raw_span) != core.norm_ws(issue.get("span", "")):
            errors.append(f"{issue_id}: source span offsets do not match the recorded span")
        if core.norm_ws(raw_sentence) != core.norm_ws(issue.get("sentence_text", "")):
            errors.append(f"{issue_id}: source sentence offsets do not match the recorded sentence")
    return list(dict.fromkeys(errors))


def _proposed_action(issue: dict) -> str:
    return issue.get("proposed_action") or issue.get("decision_action") or issue.get("action", "keep")


def _source_range(issue: dict, prefix: str) -> tuple[int, int] | None:
    start = issue.get(f"source_{prefix}_start")
    end = issue.get(f"source_{prefix}_end")
    if isinstance(start, int) and isinstance(end, int) and 0 <= start <= end:
        return start, end
    return None


def _decision_target(issue: dict) -> tuple[int, int] | None:
    action = _proposed_action(issue)
    whole_sentence = (action == "remove_unverified" or
                      (action == "remove" and issue.get("category") in WHOLE_SENTENCE_REMOVE_CATEGORIES))
    return _source_range(issue, "sentence" if whole_sentence else "span")


def _change_touches(tag: str, start: int, end: int, target: tuple[int, int],
                    include_boundaries: bool = False) -> bool:
    a, b = target
    if start == end:
        return a <= start <= b if include_boundaries else a < start < b
    return start < b and a < end


def revision_decision_violations(before: str, after: str, issues: list[dict]) -> list[str]:
    """Verify that the final bytes implement each recorded decision.

    A no-op ``--edits`` file must not retain a ``remove`` row and a successful
    summary.  Conversely, keep/flag spans may not be silently rewritten by an
    agent pass.  Removal may become a rewrite only when the final text actually
    replaces the target; the rationale is reconciled accordingly below.
    """
    changes = list(_changed_ranges(before, after))
    violations: list[str] = []
    for issue in issues:
        issue_id = issue.get("issue_id", "unknown")
        proposed = _proposed_action(issue)
        actual = issue.get("action", proposed)
        target = _decision_target(issue)
        if target is None:
            violations.append(f"{issue_id}: missing source offsets for decision audit")
            continue
        changed = any(_change_touches(tag, i1, i2, target)
                      for tag, i1, i2, j1, j2 in changes)
        if proposed in ACTIONABLE_ACTIONS:
            if not changed:
                violations.append(f"{issue_id}: final response leaves proposed {proposed} target unchanged")
            if proposed == "rewrite" and actual != "rewrite":
                violations.append(f"{issue_id}: proposed rewrite has final action {actual!r}")
            elif proposed in ("remove", "remove_unverified") and actual not in (proposed, "rewrite"):
                violations.append(f"{issue_id}: proposed {proposed} has inconsistent final action {actual!r}")
        else:
            span = _source_range(issue, "span")
            if actual != proposed:
                violations.append(f"{issue_id}: retained decision changed from {proposed!r} to {actual!r}")
            if span and any(_change_touches(tag, i1, i2, span)
                            for tag, i1, i2, j1, j2 in changes):
                violations.append(f"{issue_id}: final response changes a {proposed} span")
    return list(dict.fromkeys(violations))


def revision_target_violations(before: str, after: str, issues: list[dict]) -> list[str]:
    """Limit revisions to sentences with an actionable defensive decision."""
    changes = list(_changed_ranges(before, after))
    targets = [_source_range(issue, "sentence") for issue in issues
               if _proposed_action(issue) in ACTIONABLE_ACTIONS]
    targets = [target for target in targets if target is not None]
    # SequenceMatcher may combine several adjacent sentence deletions into one
    # opcode.  Merge targets only across whitespace; an untouched proposition
    # or necessary limitation between two targets can never be swallowed.
    merged_targets: list[list[int]] = []
    for start, end in sorted(targets):
        if (merged_targets and start >= merged_targets[-1][1]
                and not before[merged_targets[-1][1]:start].strip()):
            merged_targets[-1][1] = max(merged_targets[-1][1], end)
        else:
            merged_targets.append([start, end])
    expanded_targets: list[tuple[int, int]] = []
    for start, end in merged_targets:
        # A human/agent revision normally removes the paragraph separator along
        # with a deleted boilerplate paragraph.  Permit only adjacent source
        # whitespace here; scope/lock checks still apply independently, and no
        # neighbouring proposition becomes an authorized target.
        while start > 0 and before[start - 1].isspace():
            start -= 1
        while end < len(before) and before[end].isspace():
            end += 1
        expanded_targets.append((start, end))
    targets = _merge_spans(expanded_targets)
    retained = [_source_range(issue, "span") for issue in issues
                if _proposed_action(issue) not in ACTIONABLE_ACTIONS]
    retained = [target for target in retained if target is not None]
    violations: list[str] = []
    for tag, start, end, j1, j2 in changes:
        if not any((a <= start <= b) if start == end else (a <= start and end <= b)
                   for a, b in targets):
            violations.append(f"{tag} at {start}:{end} is outside actionable defensive sentences")
        for lock_start, lock_end in retained:
            if ((start < lock_end and lock_start < end)
                    or (start == end and lock_start < start < lock_end)):
                violations.append(f"{tag} at {start}:{end} intersects retained/flagged text {lock_start}:{lock_end}")
    return list(dict.fromkeys(violations))


def _target_projection(after: str, changes: list[tuple], target: tuple[int, int]) -> str:
    """Project a changed source target to its final text for rationale review."""
    a, b = target
    pieces: list[str] = []
    for tag, i1, i2, j1, j2 in changes:
        if tag == "insert":
            if a < i1 < b:
                pieces.append(after[j1:j2])
            continue
        overlap_start, overlap_end = max(a, i1), min(b, i2)
        if overlap_start >= overlap_end:
            continue
        if tag == "equal":
            left = j1 + overlap_start - i1
            pieces.append(after[left:left + overlap_end - overlap_start])
        elif tag == "replace":
            pieces.append(after[j1:j2])
    return "".join(pieces)


def reconcile_agent_rationale(before: str, after: str, issues: list[dict]) -> None:
    """Make action/replacement fields describe an accepted agent response."""
    changes = list(_changed_ranges(before, after, include_equal=True))
    for issue in issues:
        proposed = _proposed_action(issue)
        if proposed not in ACTIONABLE_ACTIONS:
            continue
        target = _decision_target(issue)
        sentence_target = _source_range(issue, "sentence")
        if target is None or sentence_target is None:
            continue
        projection = _target_projection(after, changes, target)
        final_sentence = _target_projection(after, changes, sentence_target)
        if proposed in ("remove", "remove_unverified") and re.search(r"[\w\u4e00-\u9fff]", projection):
            issue["action"] = "rewrite"
            issue["replacement"] = final_sentence
            issue["replacement_scope"] = "sentence"
            issue["final_reason"] = (issue.get("final_reason", issue.get("reason", "")) +
                " [agent response replaced the targeted source text; replacement is the complete final sentence]")
        elif proposed == "rewrite":
            # Character-level diff alignment can map only a fragment of a modal
            # (for example, "may potentially" -> "might").  Report the full
            # final sentence rather than pretending that fragment is the edit.
            issue["replacement"] = final_sentence
            issue["replacement_scope"] = "sentence"
            issue["final_reason"] = (issue.get("final_reason", issue.get("reason", "")) +
                " [replacement is the complete sentence read back from the agent-supplied final response]")


# ---------------------------------------------------------------------------
# Editing
# ---------------------------------------------------------------------------


def decide_issues(issues: list[dict]) -> list[dict]:
    for issue in issues:
        kind = issue["kind"]
        issue["original_kind"] = kind
        if kind == "necessary":
            issue["action"] = "keep"
            issue["final_reason"] = issue["reason"]
        elif kind == "redundant":
            issue["action"] = "rewrite" if issue.get("replacement") else "remove"
            issue["final_reason"] = issue["reason"]
        elif kind == "overgeneralized":
            # Kept for compatibility with previously generated issue objects.
            issue["action"] = "flag"
            issue["final_reason"] = "no universal none/all replacement is safe without an explicit scope"
        elif kind == "unverified":
            issue["action"] = "remove_unverified"
            issue["final_reason"] = ("materials mark this as unverified; stating it as a study "
                                     "defect would invent evidence")
            issue["kind"] = "redundant"
        else:
            issue["action"] = "flag"
            issue["final_reason"] = "ambiguous; keep for author review"
    return issues


def _multiset_loss(before: Iterable[str], after: Iterable[str]) -> list[str]:
    return sorted((Counter(before) - Counter(after)).elements())


def apply_safely(paragraph: str, issues: list[dict]) -> tuple[str, list[dict], bool]:
    """Compatibility helper with multiset number/citation protection."""
    before_numbers = Counter(core.extract_numbers(paragraph))
    before_cites = Counter(core.extract_citations(paragraph))
    revised = defensive.apply_issues_to_paragraph(paragraph, issues)
    after_numbers = Counter(core.extract_numbers(revised))
    after_cites = Counter(core.extract_citations(revised))
    blocked = bool((before_numbers - after_numbers) or (before_cites - after_cites))
    if blocked:
        for issue in issues:
            if issue.get("action") in ("remove", "rewrite", "remove_unverified"):
                issue["action"] = "keep"
                issue["final_reason"] = issue.get("final_reason", "") + \
                    " [blocked: edit would remove a duplicate or unique number/citation occurrence]"
        return paragraph, issues, True
    return revised, issues, False


def _normalized_with_boundaries(raw: str) -> tuple[str, list[int]]:
    chars = []
    boundaries = [0]
    index = 0
    while index < len(raw):
        if raw.startswith("\r\n", index):
            chars.append("\n")
            index += 2
        elif raw[index] == "\r":
            chars.append("\n")
            index += 1
        else:
            chars.append(raw[index])
            index += 1
        boundaries.append(index)
    return "".join(chars), boundaries


def _flag_issues(issues: list[dict], reason: str, numeric_only: bool = False) -> None:
    for issue in issues:
        if issue.get("action") not in ("remove", "rewrite", "remove_unverified"):
            continue
        issue["action"] = "keep" if numeric_only else "flag"
        issue["final_reason"] = issue.get("final_reason", issue.get("reason", "")) + f" [blocked: {reason}]"


def _revise_paragraph(raw: str, issues: list[dict], base: int, policy: dict) -> tuple[str, int, int]:
    replacements = []
    blocked = 0
    bound_blocked = 0
    for sentence_index, (start, end, sentence) in enumerate(core.split_sentences(raw), 1):
        local = []
        original_local = []
        for issue in issues:
            if issue.get("sentence") != sentence_index:
                continue
            copy = dict(issue)
            copy["span_start"] = issue["span_start"] - start
            copy["span_end"] = issue["span_end"] - start
            copy["sentence_start"] = 0
            copy["sentence_end"] = len(sentence)
            local.append(copy)
            original_local.append(issue)
        cleaned = defensive.apply_issues(sentence, local)
        if cleaned == sentence:
            continue
        before_numbers = Counter(core.extract_numbers(sentence))
        after_numbers = Counter(core.extract_numbers(cleaned))
        before_cites = Counter(core.extract_citations(sentence))
        after_cites = Counter(core.extract_citations(cleaned))
        if (before_numbers - after_numbers) or (before_cites - after_cites):
            _flag_issues(original_local, "edit would remove a number/citation occurrence", numeric_only=True)
            blocked += 1
            continue
        # Use absolute offsets directly; this avoids clamping a partially
        # overlapping lock/scope and accidentally authorizing it.
        absolute_policy = {
            "allowed": policy.get("allowed"),
            "locks": policy.get("locks", []),
        }
        absolute_before = sentence
        absolute_after = cleaned
        violations = []
        for tag, i1, i2, j1, j2 in _changed_ranges(absolute_before, absolute_after):
            abs_start, abs_end = base + start + i1, base + start + i2
            allowed = absolute_policy["allowed"]
            if allowed is not None:
                permitted = (any(a <= abs_start <= b for a, b in allowed) if abs_start == abs_end
                             else any(a <= abs_start and abs_end <= b for a, b in allowed))
                if not permitted:
                    violations.append("outside authorized edit range")
            for lock_start, lock_end in absolute_policy["locks"]:
                if ((abs_start < lock_end and lock_start < abs_end)
                        or (abs_start == abs_end and lock_start < abs_start < lock_end)):
                    violations.append("intersects locked text")
        if violations:
            _flag_issues(original_local, ", ".join(sorted(set(violations))))
            bound_blocked += 1
            continue
        replacements.append((start, end, cleaned))
    out = raw
    for start, end, cleaned in sorted(replacements, key=lambda item: item[0], reverse=True):
        out = out[:start] + cleaned + out[end:]
    return out, blocked, bound_blocked


def revise_manuscript(manuscript: str, issues: list[dict], policy: dict) -> tuple[str, int, int]:
    paragraph_data = core.paragraph_spans(manuscript)
    normalized_paragraphs = core.split_paragraphs(manuscript)
    if len(paragraph_data) != len(normalized_paragraphs):
        policy["conflicts"].append("paragraph offset mapping failed; manuscript left unchanged")
        for issue in issues:
            if issue.get("action") in ("remove", "rewrite", "remove_unverified"):
                issue["action"] = "flag"
                issue["final_reason"] = "unsafe paragraph mapping; retained"
        return manuscript, 0, 1

    by_para: dict[int, list[dict]] = {}
    for issue in issues:
        by_para.setdefault(issue["paragraph"], []).append(issue)
    revised_paragraphs: dict[int, str] = {}
    blocked = 0
    bound_blocked = 0
    for data, normalized in zip(paragraph_data, normalized_paragraphs):
        raw = data["text"]
        local_norm, boundaries = _normalized_with_boundaries(raw)
        para_issues = by_para.get(data["index"], [])
        if local_norm != normalized:
            if any(issue.get("action") in ("remove", "rewrite", "remove_unverified")
                   for issue in para_issues):
                policy["conflicts"].append(f"paragraph {data['index']} offset mapping failed; retained")
                _flag_issues(para_issues, "unsafe paragraph offset mapping")
                bound_blocked += 1
            revised_paragraphs[data["index"]] = raw
            continue
        # Convert classifier offsets through CRLF normalization back to exact
        # source offsets.  All other issue metadata remains on the shared object.
        for issue in para_issues:
            for key in ("sentence_start", "span_start"):
                value = issue[key]
                issue[key] = boundaries[value] if 0 <= value < len(boundaries) else len(raw)
            for key in ("sentence_end", "span_end"):
                value = issue[key]
                issue[key] = boundaries[value] if 0 <= value < len(boundaries) else len(raw)
        if raw.lstrip().startswith("#") and para_issues:
            # Headings are Markdown structure, not prose editing targets.
            _flag_issues(para_issues, "Markdown heading edits are not inferred")
            if any(issue.get("action") == "flag" for issue in para_issues):
                bound_blocked += 1
            revised_paragraphs[data["index"]] = raw
            continue
        new_para, did_block, did_bound_block = _revise_paragraph(
            raw, para_issues, data["start"], policy)
        blocked += did_block
        bound_blocked += did_bound_block
        revised_paragraphs[data["index"]] = new_para

    parts = []
    cursor = 0
    for data in paragraph_data:
        parts.append(manuscript[cursor:data["start"]])
        parts.append(revised_paragraphs[data["index"]])
        cursor = data["end"]
    parts.append(manuscript[cursor:])
    return "".join(parts), blocked, bound_blocked


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------


def rationale_row(issue: dict, before: str, after: str) -> dict:
    evidence = issue.get("evidence") or {}
    return {
        "issue_id": issue.get("issue_id", ""),
        "locator": issue.get("locator", ""),
        "paragraph": issue.get("paragraph", ""),
        "sentence": issue.get("sentence", ""),
        "span": before,
        "sentence_text": issue.get("sentence_text", ""),
        "source_span_start": issue.get("source_span_start"),
        "source_span_end": issue.get("source_span_end"),
        "source_sentence_start": issue.get("source_sentence_start"),
        "source_sentence_end": issue.get("source_sentence_end"),
        "category": issue.get("category", ""),
        "original_kind": issue.get("original_kind", issue.get("kind", "")),
        "proposed_action": _proposed_action(issue),
        "action": issue.get("action", "keep"),
        "replacement": after if issue.get("action") != "keep" else "",
        "replacement_scope": issue.get("replacement_scope", "span") if issue.get("action") == "rewrite" else "",
        "reason": issue.get("final_reason") or issue.get("reason", ""),
        "evidence_score": evidence.get("score", 0),
        "evidence_shared": "; ".join(evidence.get("shared", [])),
        "material_id": evidence.get("material_id", ""),
        "evidence_quote": evidence.get("quote", ""),
        "retained": issue.get("action") in ("keep", "flag"),
    }


def fidelity_necessary_retained(revised: str, necessary: list[dict]) -> int:
    norm = core.norm_ws(revised)
    retained = 0
    for issue in necessary:
        sentence = core.norm_ws(issue.get("sentence_text", ""))
        if sentence and sentence in norm:
            retained += 1
            continue
        span = core.norm_ws(issue.get("span", ""))
        if span and span in norm:
            retained += 1
    return retained


def fidelity_report(before: str, after: str, issues: list[dict]) -> dict:
    bnum, anum = Counter(core.extract_numbers(before)), Counter(core.extract_numbers(after))
    bcite, acite = Counter(core.extract_citations(before)), Counter(core.extract_citations(after))
    lost_numbers = sorted((bnum - anum).elements())
    new_numbers = sorted((anum - bnum).elements())
    lost_cites = sorted((bcite - acite).elements())
    new_cites = sorted((acite - bcite).elements())
    errors = []
    if lost_numbers:
        errors.append(f"number occurrences lost: {lost_numbers}")
    if new_numbers:
        errors.append(f"number occurrences introduced: {new_numbers}")
    if lost_cites:
        errors.append(f"citation occurrences lost: {lost_cites}")
    if new_cites:
        errors.append(f"citation occurrences introduced: {new_cites}")
    return {
        "ok": not errors,
        "errors": errors,
        "numbers": {"before": sum(bnum.values()), "after": sum(anum.values()),
                    "unique_before": len(bnum), "unique_after": len(anum),
                    "lost": lost_numbers, "introduced": new_numbers},
        "citations": {"before": sorted(bcite.elements()), "after": sorted(acite.elements()),
                      "lost": lost_cites, "introduced": new_cites},
        "edited_features": sum(1 for issue in issues if issue.get("action") in ACTIONABLE_ACTIONS),
        "reviewed_features": len(issues),
        "note": "Multiset occurrence checks prevent duplicate values/citations from hiding a deletion.",
    }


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
    manuscript, manuscript_name = locate_manuscript(case, docs)
    evidence_records = collect_evidence_records(case, docs, manuscript_name)
    evidence_text = "\n".join(record["text"] for record in evidence_records)

    result = core.new_result(case, CHALLENGE_ID, case_id, status="ok")
    result.update({"manuscript": "", "text": "", "original_manuscript": manuscript,
                   "revised_manuscript": "", "main_result": "", "diff_text": "",
                   "rationale": [], "fidelity": {}, "counts": {},
                   "coverage": {}, "missing": [], "evidence": [], "evidence_log": []})
    if not manuscript.strip():
        result["status"] = "empty"
        result["summary"] = "No manuscript was supplied; nothing was edited."
        result["missing"] = ["manuscript"]
        result["uncertainty"].append("No text was fabricated.")
        write_outputs(ctx, result, "", "", [], {})
        return 0

    policy = build_edit_policy(case, ctx.get("task_text") or "", manuscript)
    issues = decide_issues(defensive.classify_text(
        manuscript, evidence_text,
        evidence_records=[record["text"] for record in evidence_records]))
    # A protected statement with no defensive phrase of its own is still a
    # decided span: keep it and show that it was checked.
    for unit in defensive.sentence_units(manuscript):
        protected = (defensive.has_any(defensive.LIMITATION_CUES, unit["text"])
                     or defensive.protected_result_or_boundary(unit["text"])
                     or defensive.has_any(defensive.RESOURCE_LIMITATION_CUES, unit["text"]))
        if not protected:
            continue
        if any(i["paragraph"] == unit["paragraph"] and i["sentence"] == unit["sentence"]
               for i in issues):
            continue
        issues.append({
            "issue_id": f"L{len(issues) + 1:04d}",
            "paragraph": unit["paragraph"], "sentence": unit["sentence"],
            "sentence_start": unit["start"], "sentence_end": unit["end"],
            "span_start": unit["start"], "span_end": unit["end"],
            "span": unit["text"], "category": "retained_limitation",
            "sentence_text": unit["text"], "kind": "necessary",
            "original_kind": "necessary", "action": "keep",
            "reason": "negative result, design/resource boundary or specific limitation; retained",
            "final_reason": "negative result, design/resource boundary or specific limitation; retained",
            "replacement": unit["text"], "risk": "low",
            "evidence": {"score": 0.0, "supported": False, "shared": []},
            "locator": f"P{unit['paragraph']:02d}§{unit['sentence']:02d}",
        })

    result["evidence"] = attach_material_evidence(issues, evidence_records)
    result["evidence_log"] = result["evidence"]
    revised, blocked_count, bound_blocked_count = revise_manuscript(manuscript, issues, policy)
    deterministic_revised = revised
    necessary = [issue for issue in issues if issue["original_kind"] == "necessary"]
    for issue in issues:
        # Preserve the safeguarded deterministic proposal separately from the
        # action observed in an accepted agent-supplied final response.
        issue["decision_action"] = issue.get("action", "keep")
    offset_errors = attach_source_offsets(manuscript, issues)
    policy["conflicts"].extend(offset_errors)

    edits_path = Path(args.edits) if args.edits else None
    if edits_path and edits_path.exists():
        candidate, _ = core.read_text(edits_path)
        agent_violations = revision_bound_violations(manuscript, candidate, policy)
        agent_target_errors = revision_target_violations(manuscript, candidate, issues)
        agent_decision_errors = revision_decision_violations(manuscript, candidate, issues)
        agent_fidelity = fidelity_report(manuscript, candidate, issues)
        agent_errors = list(dict.fromkeys(
            agent_violations + agent_target_errors + agent_decision_errors + agent_fidelity["errors"]))
        agent_retained = fidelity_necessary_retained(candidate, necessary)
        if agent_retained != len(necessary):
            agent_errors.append(
                f"agent response retained {agent_retained}/{len(necessary)} necessary limitation(s)")
        if agent_errors:
            result["status"] = "partial"
            result["edits_rejected"] = str(edits_path)
            result["uncertainty"].append(
                "The agent-supplied revision violated scope/lock, fidelity, defensive-target, "
                "necessary-limitation or decision-coverage rules and was rejected; the complete "
                "deterministic revision was retained.")
            policy["conflicts"].extend(agent_errors)
        else:
            revised = candidate
            result["edits_source"] = str(edits_path)
            result["edits_reconciled"] = candidate != deterministic_revised
            if candidate != deterministic_revised:
                reconcile_agent_rationale(manuscript, candidate, issues)
            result["uncertainty"].append(
                "An agent-supplied revised manuscript replaced the deterministic edit; final actions, "
                "counts and replacements were audited against the original source and final response.")

    # Independent final checks protect the source-patch and reporting
    # invariants even if a future edit rule changes candidate generation.
    final_violations = revision_bound_violations(manuscript, revised, policy)
    if final_violations:
        revised = manuscript
        result.pop("edits_source", None)
        result["status"] = "partial"
        policy["conflicts"].extend(final_violations)
        result["uncertainty"].append("A scope/lock validation failure forced verbatim preservation.")
    final_target_errors = revision_target_violations(manuscript, revised, issues)
    final_decision_errors = revision_decision_violations(manuscript, revised, issues)
    if final_target_errors or final_decision_errors:
        result["status"] = "partial"
        result["uncertainty"].append(
            "The final response did not pass the defensive-target/decision audit; inspect fidelity_report.json.")

    for issue in issues:
        after = issue.get("replacement", "") if issue.get("action") in ("rewrite",) else ""
        result["rationale"].append(rationale_row(issue, before=issue["span"], after=after))

    result["manuscript"] = revised
    result["text"] = revised
    result["main_result"] = revised
    result["revised_manuscript"] = revised
    result["diff_text"] = core.unified_diff(manuscript, revised, "original.md", "revised.md")
    result["fidelity"] = fidelity_report(manuscript, revised, issues)
    counts = Counter(row["action"] for row in result["rationale"])
    blocked_rows = sum(1 for issue in issues if "[blocked:" in issue.get("final_reason", ""))
    result["counts"] = {
        "issues": len(issues),
        "keep": counts.get("keep", 0),
        "remove": counts.get("remove", 0),
        "rewrite": counts.get("rewrite", 0),
        "flag": counts.get("flag", 0),
        "remove_unverified": counts.get("remove_unverified", 0),
        # Count blocked decision rows, not merely the number of sentences in
        # which a safeguard fired; two spans blocked together are two decisions.
        "blocked": blocked_rows,
    }
    retained = fidelity_necessary_retained(revised, necessary)
    result["fidelity"]["necessary_limitations"] = {
        "total": len(necessary), "retained": retained, "ok": retained == len(necessary),
    }
    result["fidelity"]["scope_lock"] = {"ok": not final_violations, "errors": final_violations}
    result["fidelity"]["defensive_targets"] = {"ok": not final_target_errors, "errors": final_target_errors}
    result["fidelity"]["decision_coverage"] = {"ok": not final_decision_errors, "errors": final_decision_errors}
    result["fidelity"]["ok"] = bool(
        result["fidelity"].get("ok") and retained == len(necessary)
        and not final_target_errors and not final_decision_errors)
    result["coverage"] = {
        "paragraphs": len(core.split_paragraphs(manuscript)),
        "issues": len(issues),
        "necessary": len(necessary),
        "redundant": sum(1 for issue in issues if issue["original_kind"] == "redundant"),
        "unverified": sum(1 for issue in issues if issue["original_kind"] == "unverified"),
        "needs_review": sum(1 for issue in issues if issue["original_kind"] == "needs_review"),
        "changed": manuscript != revised,
        "editable_ranges": policy.get("allowed"),
        "locked_ranges": policy.get("locks", []),
    }
    if policy["conflicts"]:
        result["status"] = "partial"
        for conflict in dict.fromkeys(policy["conflicts"]):
            result["uncertainty"].append(f"Edit constraint: {conflict}")
    if (result["counts"].get("flag") or result["counts"].get("remove_unverified")
            or any(issue.get("original_kind") == "unverified" for issue in issues)
            or blocked_count or bound_blocked_count):
        result["status"] = "partial"
        result["uncertainty"].append(
            "Some spans were kept and flagged, removed as unverified, or blocked by a safeguard; "
            "see rationale.csv.")
    if not result["fidelity"]["ok"]:
        result["status"] = "partial"
        result["uncertainty"].append("The fidelity check did not pass; inspect fidelity_report.json.")
    if not evidence_records:
        result["uncertainty"].append("No external evidence records were available; no support was inferred from an empty evidence set.")
    if not issues:
        result["uncertainty"].append("No defensive span was detected; the manuscript was left byte-for-byte unchanged.")
    result["missing"] = [f"review:{issue['issue_id']}" for issue in issues
                         if issue.get("action") == "flag"]
    result["summary"] = (
        f"Reviewed {len(issues)} defensive span(s): {counts.get('keep', 0)} kept, "
        f"{counts.get('remove', 0) + counts.get('remove_unverified', 0)} removed, "
        f"{counts.get('rewrite', 0)} rewritten, {counts.get('flag', 0)} flagged. "
        f"{retained}/{len(necessary)} necessary limitation(s) retained.")
    result["change_records"] = [
        core.base_change("detect_defensive_spans", f"{len(issues)} spans"),
        core.base_change("apply_scope_and_locks", str(policy.get("conflicts") or "ok")),
        core.base_change("edit_manuscript", f"{result['coverage']['paragraphs']} paragraphs"),
        core.base_change("audit_final_response", (
            f"targets={not final_target_errors}; decisions={not final_decision_errors}; "
            f"necessary={retained}/{len(necessary)}")),
        core.base_change("fidelity_check", str(result["fidelity"]["ok"])),
    ]
    result["validation"] = {
        "ok": bool(result["fidelity"]["ok"] and not final_violations
                   and not final_target_errors and not final_decision_errors),
        "errors": list(dict.fromkeys(
            list(result["fidelity"].get("errors", [])) + final_violations
            + final_target_errors + final_decision_errors)),
        "warnings": list(dict.fromkeys(policy["conflicts"])),
    }
    write_outputs(ctx, result, manuscript, revised, result["rationale"], result["fidelity"])
    return 0


def write_outputs(ctx: dict, result: dict, original: str, revised: str,
                  rationale: list[dict], fidelity: dict) -> None:
    out = ctx["out_dir"]
    paths = []
    if original:
        op = out / "original.md"
        core.write_text_exact(op, original)
        paths.append((op, "original_manuscript", "input text, exact bytes after UTF-8 decoding"))
    if original or revised:
        rp = out / "revised.md"
        core.write_text_exact(rp, revised)
        paths.append((rp, "manuscript", "complete revised text, exact bytes after UTF-8 decoding"))
    if result.get("diff_text"):
        dp = out / "diff.patch"
        core.write_text(dp, result["diff_text"])
        paths.append((dp, "diff", "unified diff"))
    if rationale:
        fields = ["issue_id", "locator", "paragraph", "sentence", "span", "sentence_text",
                  "source_span_start", "source_span_end", "source_sentence_start", "source_sentence_end",
                  "category", "original_kind", "proposed_action", "action", "replacement", "replacement_scope", "reason",
                  "evidence_score", "evidence_shared", "material_id", "evidence_quote", "retained"]
        cp = out / "rationale.csv"
        core.write_csv(cp, rationale, fields)
        paths.append((cp, "rationale", "source-audited keep/remove/rewrite/flag rationale per span"))
        jp = out / "rationale.json"
        core.jdump(jp, {"schema": "defensive-edit-rationale/v3", "items": rationale})
        paths.append((jp, "rationale_json", "machine-readable rationale with material quotes"))
    fp = out / "fidelity_report.json"
    core.jdump(fp, fidelity)
    paths.append((fp, "fidelity_report", "multiset numbers/citations, necessary limitations and scope/lock checks"))
    core.finalize(ctx, result, core.Artifacts(out), paths)


if __name__ == "__main__":
    raise SystemExit(main())
