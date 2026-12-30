"""Preflight checks for a talk-deck page plan using only the standard library.

The checks are deliberately transparent heuristics. They help catch broken page
plans before a PPTX is built; they do not replace source reading or rendering.
"""
from __future__ import annotations

import json
import math
import re
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

CATEGORIES = (
    "structure",
    "time",
    "claim",
    "evidence",
    "numbers",
    "density",
    "notes",
    "must_keep",
)
EVIDENCE_KEYS = ("fig", "table", "section", "page")

_NUM_TOKEN = re.compile(
    r"(?<![A-Za-z0-9_.])[-−+]?"
    r"(?:\d{1,3}(?:,\d{3})+|\d+)"
    r"(?:\.\d+)?(?:[eE][-+]?\d+)?"
    r"(?![A-Za-z0-9_.])"
)
_ABBREVIATION = re.compile(
    r"\b(?:fig|figs|eq|table|tab|no|nos|vs|dr|mr|ms|prof|al|e\.g|i\.e)\.", re.I
)
_TERMINATOR = re.compile(r"(?:[。！？!?]+|\.(?=\s|$))+")
_ENGLISH_STOP = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "have", "has", "had", "but", "not", "you", "your", "our", "its", "into",
    "about", "then", "than", "they", "their", "there", "here", "will", "can",
    "also", "only", "more", "most", "such", "when", "where", "which", "while",
    "use", "used", "using", "shown", "show", "page", "slide",
}
_MIN_NOTES_TOKENS = 8
_NOTES_TOKEN_OVERLAP = 0.55
_MIN_LCS = 24
_NOTES_LCS_RATIO = 0.45


def _issue(issues, category, code, message, page=None, **detail):
    item = {"code": code, "message": message}
    if page is not None:
        item["page"] = page
    item.update(detail)
    issues[category].append(item)


def _text(value):
    return value.strip() if isinstance(value, str) and value.strip() else ""


def _positive_int(value):
    return type(value) is int and value > 0


def _finite_positive(value):
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value > 0
    )


def _locator_values(value):
    """Return non-empty locator strings from a scalar or list."""
    if isinstance(value, str):
        text = value.strip()
        return [text] if text else []
    if isinstance(value, bool):
        return []
    if isinstance(value, (int, float)):
        return [str(value)]
    if isinstance(value, list):
        found = []
        for item in value:
            found.extend(_locator_values(item))
        return found
    return []


def _norm_locator(value):
    return re.sub(r"\s+", "", str(value)).lower()


def _sentence_count(text):
    """Count sentence segments; common citation abbreviations are masked."""
    cleaned = _ABBREVIATION.sub(lambda match: match.group(0)[:-1], text.strip())
    return len([part for part in _TERMINATOR.split(cleaned) if part.strip()])


def _decimal(token):
    value = token.strip().replace(",", "").replace("−", "-")
    if value.startswith("+"):
        value = value[1:]
    try:
        number = Decimal(value)
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def _numbers_in(text):
    """Return (display token, Decimal) pairs in first-seen order."""
    found = []
    for match in _NUM_TOKEN.finditer(text):
        number = _decimal(match.group(0))
        if number is not None:
            found.append((match.group(0), number))
    return found


def _flatten_source_values(raw):
    if isinstance(raw, dict):
        if "value" in raw:
            return [raw["value"]]
        return []
    if isinstance(raw, list):
        out = []
        for item in raw:
            if isinstance(item, dict) and "value" in item:
                out.append(item["value"])
            elif isinstance(item, (str, int, float)) and not isinstance(item, bool):
                out.append(item)
        return out
    if isinstance(raw, (str, int, float)) and not isinstance(raw, bool):
        return [raw]
    return []


def _all_source_values(source_numbers):
    values = []
    if isinstance(source_numbers, list):
        for item in source_numbers:
            values.extend(_flatten_source_values(item))
    elif isinstance(source_numbers, dict):
        for raw in source_numbers.values():
            values.extend(_flatten_source_values(raw))
    return values


def _known_numbers(source_numbers, locators):
    """Resolve global values or per-locator values to Decimal numbers."""
    values = []
    if isinstance(source_numbers, list):
        for item in source_numbers:
            values.extend(_flatten_source_values(item))
    elif isinstance(source_numbers, dict):
        locator_keys = {_norm_locator(locator) for locator in locators}
        matched = False
        for key, raw in source_numbers.items():
            if _norm_locator(key) in locator_keys:
                matched = True
                values.extend(_flatten_source_values(raw))
        if not matched and "*" in source_numbers:
            values.extend(_flatten_source_values(source_numbers["*"]))
    known = set()
    for value in values:
        for _, number in _numbers_in(str(value)):
            known.add(number)
    return known, values


def _evidence(slide):
    raw = slide.get("evidence")
    if not isinstance(raw, dict):
        return [], {}, ["evidence 不是对象"]
    locators = []
    empty_fields = []
    for key in EVIDENCE_KEYS:
        if key not in raw:
            continue
        values = _locator_values(raw[key])
        if values:
            locators.extend(values)
        else:
            empty_fields.append(key)
    unknown = sorted(str(key) for key in raw if key not in EVIDENCE_KEYS)
    return locators, {"empty_fields": empty_fields, "unknown_fields": unknown}, []


def _screen_parts(slide):
    parts = []
    for key in ("title", "claim"):
        text = _text(slide.get(key))
        if text:
            parts.append(text)
    bullets = slide.get("bullets")
    if isinstance(bullets, list):
        for bullet in bullets:
            if isinstance(bullet, str) and bullet.strip():
                parts.append(bullet.strip())
    return parts


def _compact(text):
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", text.lower())


def _lcs_length(left, right):
    if not left or not right:
        return 0
    if len(left) < len(right):
        left, right = right, left
    previous = [0] * (len(right) + 1)
    best = 0
    for char in left:
        current = [0] * (len(right) + 1)
        for index, other in enumerate(right, 1):
            if char == other:
                value = previous[index - 1] + 1
                current[index] = value
                if value > best:
                    best = value
        previous = current
    return best


def _tokens(text):
    lowered = text.lower()
    tokens = set()
    for word in re.findall(r"[a-z][a-z0-9'-]*", lowered):
        if len(word) > 2 and word not in _ENGLISH_STOP:
            tokens.add(word)
    for run in re.findall(r"[\u4e00-\u9fff]+", lowered):
        if len(run) == 1:
            tokens.add(run)
        else:
            for index in range(len(run) - 1):
                tokens.add(run[index:index + 2])
    return tokens


def _notes_repetition(screen, notes):
    compact_screen = _compact(screen)
    compact_notes = _compact(notes)
    lcs = _lcs_length(compact_screen, compact_notes)
    screen_tokens = _tokens(screen)
    note_tokens = _tokens(notes)
    common = screen_tokens & note_tokens
    note_count = len(note_tokens)
    overlap = len(common) / note_count if note_count else 0.0
    lcs_ratio = lcs / len(compact_notes) if compact_notes else 0.0
    flagged = (
        (lcs >= _MIN_LCS and lcs_ratio >= _NOTES_LCS_RATIO)
        or (note_count >= _MIN_NOTES_TOKENS and overlap >= _NOTES_TOKEN_OVERLAP)
    )
    return {
        "repeated": flagged,
        "longest_common_substring": lcs,
        "lcs_ratio": round(lcs_ratio, 3),
        "note_token_count": note_count,
        "token_overlap": round(overlap, 3),
    }


def _must_keep_entry(entry):
    if isinstance(entry, bool):
        return None
    if isinstance(entry, int):
        return {"page": entry}
    if isinstance(entry, str) and entry.strip():
        return {"text": entry.strip()}
    if isinstance(entry, dict):
        allowed = {}
        for key in ("role", "page", "no", "title", "claim"):
            if key in entry:
                allowed[key] = entry[key]
        return allowed or None
    return None


def _matches_must_keep(entry, slides):
    if "page" in entry or "no" in entry:
        expected = entry.get("page", entry.get("no"))
        if not (type(expected) is int):
            return False
        if not any(slide.get("no") == expected for slide in slides):
            return False
    if "role" in entry:
        expected = entry["role"]
        if not (
            isinstance(expected, str)
            and any(
                isinstance(slide.get("role"), str)
                and slide["role"].strip().lower() == expected.strip().lower()
                for slide in slides
            )
        ):
            return False
    if "title" in entry:
        expected = entry["title"]
        if not (
            isinstance(expected, str)
            and any(
                expected.strip().lower() in _text(slide.get("title")).lower()
                for slide in slides
            )
        ):
            return False
    if "claim" in entry:
        expected = entry["claim"]
        if not (
            isinstance(expected, str)
            and any(
                expected.strip().lower() in _text(slide.get("claim")).lower()
                for slide in slides
            )
        ):
            return False
    if "text" in entry:
        needle = entry["text"].lower()
        if not any(
            needle == _text(slide.get("role")).lower()
            or needle in _text(slide.get("title")).lower()
            or needle in _text(slide.get("claim")).lower()
            or needle == str(slide.get("no", ""))
            for slide in slides
        ):
            return False
    return True


def run(d):
    """Check a page plan and return categorized issues plus a summary."""
    issues = {category: [] for category in CATEGORIES}
    if not isinstance(d, dict):
        _issue(issues, "structure", "invalid_input", "输入必须是 JSON 对象")
        return _finish(issues, {
            "slide_count": 0,
            "max_slides": None,
            "duration_s": None,
            "total_seconds": 0,
        })

    brief = d.get("brief")
    if not isinstance(brief, dict):
        _issue(issues, "structure", "missing_brief", "缺少 brief 对象")
        brief = {}

    slides = d.get("slides")
    if not isinstance(slides, list):
        _issue(issues, "structure", "missing_slides", "slides 必须是数组")
        slides = []
    else:
        slides = [slide for slide in slides]

    duration = brief.get("duration_s")
    if not _finite_positive(duration):
        _issue(issues, "time", "invalid_duration", "brief.duration_s 必须是正数")
        duration_value = None
    else:
        duration_value = duration

    max_slides = brief.get("max_slides")
    if not _positive_int(max_slides):
        _issue(issues, "structure", "invalid_max_slides", "brief.max_slides 必须是正整数")
        max_value = None
    else:
        max_value = max_slides
        if len(slides) > max_slides:
            _issue(
                issues,
                "structure",
                "too_many_slides",
                "页数超过 brief.max_slides",
                slide_count=len(slides),
                max_slides=max_slides,
            )

    source_numbers = d.get("source_numbers")
    if not isinstance(source_numbers, (list, dict)):
        _issue(
            issues,
            "structure",
            "invalid_source_numbers",
            "source_numbers 必须是数组或按定位器映射的对象",
        )
        source_numbers = []
    if isinstance(source_numbers, list) and not source_numbers:
        _issue(
            issues,
            "structure",
            "empty_source_numbers",
            "source_numbers 为空，无法核对任何数字",
        )
    source_decimals = set()
    for value in _all_source_values(source_numbers):
        for _, number in _numbers_in(str(value)):
            source_decimals.add(number)

    must_keep = brief.get("must_keep", [])
    if not isinstance(must_keep, list):
        _issue(issues, "structure", "invalid_must_keep", "brief.must_keep 必须是数组")
        must_keep = []

    seen_pages = set()
    total_seconds = 0
    unknown_numbers = []
    repeat_pages = []
    missing_must_keep = []
    seconds_missing_pages = []

    for index, slide in enumerate(slides, 1):
        if not isinstance(slide, dict):
            _issue(issues, "structure", "invalid_slide", "每页计划必须是对象", page=index)
            continue
        page = slide.get("no", index)
        if type(page) is not int or page < 1:
            _issue(
                issues,
                "structure",
                "invalid_page_number",
                "页面 no 必须是正整数",
                page=index,
                no=slide.get("no"),
            )
            page = index
        elif page in seen_pages:
            _issue(issues, "structure", "duplicate_page_number", "页面 no 重复", page=page)
        seen_pages.add(page)

        if not _text(slide.get("role")):
            _issue(issues, "structure", "missing_role", "缺少页面角色 role", page=page)

        seconds = slide.get("seconds")
        if not _finite_positive(seconds):
            _issue(issues, "time", "missing_or_invalid_seconds", "每页必须有正数 seconds", page=page)
            seconds_missing_pages.append(page)
        else:
            total_seconds += seconds

        claim = _text(slide.get("claim"))
        if not claim:
            _issue(issues, "claim", "missing_claim", "缺少页级主张 claim", page=page)
        else:
            sentences = _sentence_count(claim)
            if sentences != 1:
                _issue(
                    issues,
                    "claim",
                    "multiple_claims",
                    "claim 应只表达一句主张",
                    page=page,
                    sentences=sentences,
                )

        bullets = slide.get("bullets", [])
        if not isinstance(bullets, list):
            _issue(issues, "density", "invalid_bullets", "bullets 必须是数组", page=page)
            bullets = []
        if len(bullets) > 6:
            _issue(
                issues,
                "density",
                "too_many_bullets",
                "单页要点超过 6 条",
                page=page,
                count=len(bullets),
            )
        for bullet_index, bullet in enumerate(bullets, 1):
            if not isinstance(bullet, str):
                _issue(
                    issues,
                    "density",
                    "invalid_bullet",
                    "要点必须是字符串",
                    page=page,
                    bullet=bullet_index,
                )
                continue
            if len(bullet.strip()) > 120:
                _issue(
                    issues,
                    "density",
                    "long_bullet",
                    "单条要点超过 120 字",
                    page=page,
                    bullet=bullet_index,
                    chars=len(bullet.strip()),
                )

        locators, evidence_meta, evidence_errors = _evidence(slide)
        for problem in evidence_errors:
            _issue(issues, "evidence", "invalid_evidence", problem, page=page)
        for field in evidence_meta["empty_fields"]:
            _issue(
                issues,
                "evidence",
                "empty_evidence_field",
                "evidence 字段为空",
                page=page,
                field=field,
            )
        if not locators:
            _issue(
                issues,
                "evidence",
                "missing_evidence",
                "缺少非空的图、表、章节或页定位",
                page=page,
                unknown_fields=evidence_meta["unknown_fields"],
            )
        elif evidence_meta["unknown_fields"]:
            # Unknown keys are ignored only when a valid locator is also present.
            pass

        known, _ = _known_numbers(source_numbers, locators)
        text_parts = _screen_parts(slide)
        seen_unknown = set()
        for screen_part in text_parts:
            for display, number in _numbers_in(screen_part):
                if number in known or number in seen_unknown:
                    continue
                seen_unknown.add(number)
                item = {"page": page, "value": display, "normalized": str(number)}
                unknown_numbers.append(item)
                _issue(
                    issues,
                    "numbers",
                    "unknown_number",
                    "屏幕数字未在 source_numbers 或本页定位值中找到",
                    page=page,
                    value=display,
                    normalized=str(number),
                )

        notes = slide.get("notes")
        if not _text(notes):
            _issue(issues, "notes", "empty_notes", "讲解备注不得为空", page=page)
        else:
            screen_text = "\n".join(text_parts)
            metrics = _notes_repetition(screen_text, notes.strip())
            if metrics["repeated"]:
                repeat_pages.append(page)
                _issue(
                    issues,
                    "notes",
                    "notes_repeat_screen",
                    "备注与屏幕文字重复度过高",
                    page=page,
                    **metrics,
                )

    if duration_value is not None and total_seconds > duration_value:
        _issue(
            issues,
            "time",
            "over_duration",
            "各页 seconds 合计超过 brief.duration_s",
            total_seconds=total_seconds,
            duration_s=duration_value,
        )

    for entry in must_keep:
        normalized = _must_keep_entry(entry)
        if normalized is None:
            _issue(
                issues,
                "must_keep",
                "invalid_must_keep_entry",
                "must_keep 条目必须是角色字符串、页码或匹配对象",
                entry=entry,
            )
            continue
        if not _matches_must_keep(normalized, slides):
            missing_must_keep.append(entry)
            _issue(
                issues,
                "must_keep",
                "missing_must_keep",
                "工作单要求保留的页或角色未出现",
                entry=entry,
            )

    summary = {
        "slide_count": len(slides),
        "max_slides": max_value,
        "duration_s": duration_value,
        "total_seconds": total_seconds,
        "seconds_remaining": (
            round(duration_value - total_seconds, 3)
            if duration_value is not None
            else None
        ),
        "pages_without_valid_seconds": seconds_missing_pages,
        "source_number_count": len(source_decimals),
        "unknown_number_count": len(unknown_numbers),
        "notes_repeat_pages": repeat_pages,
        "must_keep_total": len(must_keep),
        "must_keep_missing": missing_must_keep,
    }
    return _finish(issues, summary)


def _finish(issues, summary):
    counts = {category: len(items) for category, items in issues.items()}
    summary = dict(summary)
    summary["issue_count"] = sum(counts.values())
    return {
        "ok": summary["issue_count"] == 0,
        "summary": summary,
        "issues": issues,
        "issue_counts": counts,
    }


if __name__ == "__main__":
    d = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    result = run(d)
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    if not result["ok"]:
        raise SystemExit(1)
