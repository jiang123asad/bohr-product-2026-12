#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build a bilingual terminology database from attested term pairs.

Only pairs that appear in the supplied glossary, table, JSON records or an
explicit inline pair are recorded.  A source term without an attested target is
put in ``pending.json`` as ``no_attested_target`` -- the Skill never invents a
translation.  Duplicate rows are merged; the same source term with different
targets in one domain is retained as a flagged conflict rather than silently
choosing one.

Outputs: ``terms.csv``, ``terms.json``, ``pending.json``, ``sources.json``,
``evidence.json``, ``changes.json``, ``run-log.json``, ``summary.md`` and
``result.json``.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402
import provenance  # noqa: E402

CHALLENGE_ID = "challenge-4ca18f1d"

# Canonical orientation is English source -> Chinese target.  The additional
# Chinese/English aliases keep older case files readable while preferring the
# explicit English and Chinese columns.
SOURCE_KEYS = ("source_term", "term_en", "en_term", "english_term", "en_name",
               "english_name", "en_full", "source", "term", "src", "en", "english",
               "英文", "英文术语", "原文")
TARGET_KEYS = ("target_term", "term_zh", "zh_term", "chinese_term", "zh_name",
               "chinese_name", "zh_full", "target", "translation",
               "tgt", "zh", "chinese", "中文", "中文术语", "译文", "目标语")
DOMAIN_KEYS = ("domain", "field", "subject", "subdirection", "subfield",
               "sub_direction", "sub_domain", "direction", "领域", "学科",
               "子方向", "子领域")
DEF_KEYS = ("definition", "meaning", "brief_definition", "brief_meaning", "gloss",
            "释义", "定义", "简要定义", "说明")
EXAMPLE_KEYS = ("example", "usage", "usage_example", "例句", "示例")
FORBIDDEN_KEYS = ("forbidden_variants", "forbidden", "avoid", "禁用", "错误译法",
                  "不推荐译法")
CONF_KEYS = ("confidence", "置信度", "可信度")
LOC_KEYS = ("source_locator", "locator", "evidence_locator", "page", "line",
            "位置", "出处", "具体位置")
EVIDENCE_KEYS = ("evidence_ids", "evidence", "证据", "evidence_id")
ALIAS_KEYS = ("aliases", "alias", "synonyms", "synonym", "variants",
              "alternative_terms", "alt_terms", "other_names", "别名", "同义词",
              "异名", "又称")
BOUNDARY_KEYS = ("usage_boundary", "boundary", "usage_scope", "usage_note",
                 "register", "scope", "使用边界", "使用范围", "语域", "边界")
ABBR_KEYS = ("abbreviation", "abbr", "acronym", "缩写")
FULLFORM_KEYS = ("full_form", "fullform", "expansion", "full_name", "全称")
TERM_ID_KEYS = ("term_id", "entry_id", "id", "编号", "术语id", "条目id")
SOURCE_ID_KEYS = ("source_id", "evidence_source_id", "source_key", "来源编号")
QUOTE_KEYS = ("quote", "evidence_quote", "excerpt", "short_quote", "原文短引文",
              "引文")
READ_SCOPE_KEYS = ("read_scope", "actual_read_scope", "阅读范围", "实际阅读范围")
COLLECTION_KEYS = ("collection_status", "inclusion_status", "收录状态")


def norm(text: str) -> str:
    text = str(text or "").replace("\u3000", " ").replace("\xa0", " ")
    text = re.sub(r"\s+", " ", text).strip().lower()
    return text.strip(" \t\r\n.,;:!?，。；：！？\"'“”‘’")


def pick(item: dict, keys: tuple[str, ...]) -> str:
    for key in keys:
        val = item.get(key)
        if val is not None and str(val).strip():
            return str(val).strip()
    return ""


def script_lang(text: str) -> str:
    if re.search(r"[\u4e00-\u9fff]", text or ""):
        return "zh"
    if re.search(r"[A-Za-z]", text or ""):
        return "en"
    return "unknown"


def normalize_confidence(value: str) -> str:
    low = (value or "").lower()
    if any(k in low for k in ("high", "高", "verified", "confirmed")):
        return "high"
    if any(k in low for k in ("low", "低", "weak", "tentative")):
        return "low"
    if any(k in low for k in ("medium", "中", "moderate")):
        return "medium"
    return ""


def split_variants(value) -> list[str]:
    if isinstance(value, list):
        items = [str(v) for v in value]
    else:
        items = re.split(r"[;；,，/|、]", str(value or ""))
    out, seen = [], set()
    for item in items:
        item = item.strip()
        if item and norm(item) not in seen:
            seen.add(norm(item))
            out.append(item)
    return out


def make_row(source: str, target: str, domain: str, definition: str, example: str,
             forbidden: list[str], confidence: str, locator: str,
             evidence_ids: list[str], raw: str = "", *,
             aliases: list[str] | None = None, abbreviation: str = "",
             full_form: str = "", usage_boundary: str = "",
             input_term_id: str = "", source_id: str = "",
             input_quote: str = "", read_scope: str = "",
             collection_status: str = "", review_status: str = "") -> dict:
    source, target = source.strip(), target.strip()
    domain = (domain or "general").strip()
    row = {
        "source_term": source, "target_term": target, "domain": domain,
        "definition": definition.strip(), "example": example.strip(),
        "usage_boundary": usage_boundary.strip(),
        "forbidden_variants": forbidden, "aliases": aliases or [],
        "abbreviation": abbreviation.strip(), "full_form": full_form.strip(),
        "confidence": confidence or "medium",
        "source_locator": locator,
        "evidence_ids": evidence_ids,
        "input_term_id": input_term_id.strip(),
        "source_id": source_id.strip(),
        "input_quote": input_quote.strip(),
        "read_scope": read_scope.strip(),
        "collection_status": collection_status.strip() or "collected",
        "review_status": review_status.strip(),
        "source_lang": script_lang(source), "target_lang": script_lang(target),
        "status": "ok" if target else "pending",
        "notes": "",
        "_raw": raw or f"{source}\t{target}",
        "_norm_source": norm(source), "_norm_target": norm(target),
        "_norm_domain": norm(domain),
        "_definition_missing": not definition.strip(),
        "_boundary_missing": not usage_boundary.strip(),
    }
    return row


def augment_row_from_item(row: dict, item: dict) -> dict:
    """Copy provenance/alias fields from a supplied record without inventing any."""
    if not isinstance(item, dict):
        return row
    row["aliases"] = split_variants(
        item.get("aliases") or item.get("alias") or item.get("synonyms")
        or item.get("synonym") or item.get("variants") or item.get("别名")
        or item.get("同义词") or "")
    for key in ALIAS_KEYS:
        if item.get(key) and not row["aliases"]:
            row["aliases"] = split_variants(item.get(key))
    row["abbreviation"] = pick(item, ABBR_KEYS)
    row["full_form"] = pick(item, FULLFORM_KEYS)
    row["usage_boundary"] = pick(item, BOUNDARY_KEYS)
    row["input_term_id"] = pick(item, TERM_ID_KEYS)
    row["source_id"] = pick(item, SOURCE_ID_KEYS)
    row["input_quote"] = pick(item, QUOTE_KEYS)
    row["read_scope"] = pick(item, READ_SCOPE_KEYS)
    row["collection_status"] = pick(item, COLLECTION_KEYS) or "collected"
    return row


def parse_inline_line(line: str) -> tuple[str, str] | None:
    clean = line.strip().strip("-* ").strip()
    if not clean or len(clean) > 160:
        return None
    # source => target, source -> target, source — target
    m = re.match(r"^([^|:=\t]{2,60}?)\s*(?:=>|->|→|—|–|\t)\s*([^|:=\t]{1,80})$", clean)
    if m and not re.search(r"[。！？!?]$", m.group(1)):
        return m.group(1).strip(), m.group(2).strip()
    # 中文术语（English term）
    m = re.match(r"^([\u4e00-\u9fff][^（）()]{1,40})[（(]([A-Za-z][^（）()]{1,80})[）)]$", clean)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    # English term (中文术语)
    m = re.match(r"^([A-Za-z][^（）()]{1,80})[（(]([\u4e00-\u9fff][^（）()]{1,40})[）)]$", clean)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    # short "source: target" line
    m = re.match(r"^([^:：]{2,50}?)[：:]\s*([^:：]{1,60})$", clean)
    if m and not re.search(r"[。！？.!?]", m.group(2)):
        return m.group(1).strip(), m.group(2).strip()
    return None


def header_map(cells: list[str]) -> dict[str, int] | None:
    groups = {
        "source": SOURCE_KEYS, "target": TARGET_KEYS, "domain": DOMAIN_KEYS,
        "definition": DEF_KEYS, "example": EXAMPLE_KEYS,
        "forbidden": FORBIDDEN_KEYS, "confidence": CONF_KEYS,
        "locator": LOC_KEYS, "aliases": ALIAS_KEYS, "boundary": BOUNDARY_KEYS,
        "abbreviation": ABBR_KEYS, "full_form": FULLFORM_KEYS,
        "term_id": TERM_ID_KEYS, "source_id": SOURCE_ID_KEYS,
        "quote": QUOTE_KEYS, "read_scope": READ_SCOPE_KEYS,
        "collection_status": COLLECTION_KEYS,
    }
    mapping = {}
    for i, cell in enumerate(cells):
        c = norm(cell)
        for field, keys in groups.items():
            if any(c == norm(key) for key in keys):
                mapping[field] = i
    if "source" in mapping and "target" in mapping:
        return mapping
    return None


def parse_table(text: str, doc_id: str, default_domain: str) -> list[dict]:
    rows = []
    lines = text.splitlines()
    mapping = None
    for i, line in enumerate(lines):
        if "|" not in line:
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if mapping is None:
            mapping = header_map(cells)
            continue
        if all(re.fullmatch(r":?-{2,}:?", c.replace(" ", "")) for c in cells if c):
            continue
        def cell(key):
            idx = mapping.get(key)
            return cells[idx] if idx is not None and idx < len(cells) else ""
        source, target = cell("source"), cell("target")
        if not source:
            continue
        row = make_row(
            source, target, cell("domain") or default_domain,
            cell("definition"), cell("example"), split_variants(cell("forbidden")),
            normalize_confidence(cell("confidence")) or "high",
            cell("locator") or f"{doc_id}:line {i + 1}",
            [], line)
        augment_row_from_item(row, {key: cell(key) for key in (
            "aliases", "boundary", "abbreviation", "full_form", "term_id",
            "source_id", "quote", "read_scope", "collection_status")})
        rows.append(row)
    return rows


def parse_csv_text(text: str, doc_id: str, default_domain: str) -> list[dict]:
    sample = text[:4096]
    delimiter = "\t" if sample.count("\t") > sample.count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows, mapping, header = [], None, None
    for i, cells in enumerate(reader, 1):
        if not cells or not any(c.strip() for c in cells):
            continue
        if mapping is None:
            mapping = header_map(cells)
            header = cells
            if mapping:
                continue
        def cell(key):
            idx = mapping.get(key) if mapping else None
            return cells[idx].strip() if idx is not None and idx < len(cells) else ""
        if mapping:
            source, target = cell("source"), cell("target")
            if not source:
                continue
            row = make_row(
                source, target, cell("domain") or default_domain,
                cell("definition"), cell("example"), split_variants(cell("forbidden")),
                normalize_confidence(cell("confidence")) or "high",
                cell("locator") or f"{doc_id}:row {i}",
                [], delimiter.join(cells))
            augment_row_from_item(row, {key: cell(key) for key in (
                "aliases", "boundary", "abbreviation", "full_form", "term_id",
                "source_id", "quote", "read_scope", "collection_status")})
            rows.append(row)
        elif len(cells) >= 2:
            source, target = cells[0].strip(), cells[1].strip()
            if source and target and not source.lower().startswith(("source", "term", "术语")):
                rows.append(make_row(source, target, default_domain, "", "",
                                     [], "medium", f"{doc_id}:row {i}",
                                     [], delimiter.join(cells)))
    return rows


def _frontmatter_end(lines: list[str]) -> int:
    """Return the number of leading lines occupied by YAML frontmatter."""
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                return i + 1
    return 0


def parse_document(doc: core.Doc, default_domain: str) -> list[dict]:
    text = doc.text or ""
    if doc.kind in ("csv", "tsv"):
        return parse_csv_text(text, doc.doc_id, default_domain)
    rows = parse_table(text, doc.doc_id, default_domain)
    # inline pairs outside tables/frontmatter/headings/code fences
    lines = text.splitlines()
    fm_end = _frontmatter_end(lines)
    in_code = False
    for i, line in enumerate(lines, 1):
        stripped = line.strip()
        if i <= fm_end:
            continue
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_code = not in_code
            continue
        if in_code or "|" in line or stripped.startswith(("#", ">")):
            continue
        pair = parse_inline_line(line)
        if not pair:
            continue
        source, target = pair
        rows.append(make_row(source, target, default_domain, "", "",
                             [], "medium", f"{doc.doc_id}:line {i}", [], line))
    return rows


def _evidence_id_list(item: dict) -> list[str]:
    value = item.get("evidence_ids")
    if value is None:
        value = item.get("evidence")
    if value is None:
        value = item.get("证据")
    if isinstance(value, list):
        out = []
        for entry in value:
            if isinstance(entry, dict):
                eid = entry.get("evidence_id") or entry.get("id")
                if eid:
                    out.append(str(eid))
            elif str(entry).strip():
                out.append(str(entry).strip())
        return out
    if isinstance(value, str):
        return [x for x in re.split(r"[;；,，|]", value) if x.strip()]
    return []


def _is_term_record(item: dict) -> bool:
    if not isinstance(item, dict):
        return False
    source = pick(item, SOURCE_KEYS)
    if not source:
        return False
    return bool(pick(item, TARGET_KEYS) or pick(item, DEF_KEYS)
                or pick(item, BOUNDARY_KEYS) or pick(item, ABBR_KEYS)
                or pick(item, FULLFORM_KEYS))


def _collect_json_items(obj, path: str = "", parent_key: str = "",
                         depth: int = 0, *, root: bool = True):
    """Yield term-like objects from nested ``terms``/``library`` structures."""
    if depth > 8:
        return
    if isinstance(obj, list):
        for i, item in enumerate(obj):
            sub = f"{path}[{i}]" if path else f"[{i}]"
            if isinstance(item, dict):
                if _is_term_record(item):
                    yield item, sub, ""
                elif parent_key in provenance.TERM_LIST_KEYS and pick(item, SOURCE_KEYS):
                    yield item, sub, ""
                else:
                    yield from _collect_json_items(item, sub, parent_key, depth + 1, root=False)
            elif isinstance(item, str) and parent_key in provenance.TERM_LIST_KEYS:
                yield item, sub, ""
            elif isinstance(item, (dict, list)):
                yield from _collect_json_items(item, sub, parent_key, depth + 1, root=False)
        return
    if not isinstance(obj, dict):
        return
    if _is_term_record(obj):
        yield obj, path, ""
        return
    for key, value in obj.items():
        k_norm = provenance.key_norm(key)
        sub = f"{path}.{key}" if path else str(key)
        if k_norm in provenance.TERM_LIST_KEYS:
            if isinstance(value, list):
                for i, item in enumerate(value):
                    item_path = f"{sub}[{i}]"
                    if isinstance(item, dict):
                        if _is_term_record(item) or pick(item, SOURCE_KEYS):
                            yield item, item_path, ""
                        else:
                            yield from _collect_json_items(item, item_path, k_norm, depth + 1, root=False)
                    elif isinstance(item, str):
                        yield item, item_path, ""
                    else:
                        yield from _collect_json_items(item, item_path, k_norm, depth + 1, root=False)
            elif isinstance(value, dict):
                # A wrapper object may itself contain terms / entries.
                if any(provenance.key_norm(k2) in provenance.TERM_LIST_KEYS
                       for k2 in value.keys()):
                    yield from _collect_json_items(value, sub, k_norm, depth + 1, root=False)
                else:
                    # dict-of-dicts: key is often the source term; a record may
                    # supply the target as its value or as fields.
                    for inner_key, item in value.items():
                        item_path = f"{sub}.{inner_key}"
                        if isinstance(item, dict):
                            yield item, item_path, str(inner_key)
                        elif isinstance(item, str):
                            yield {"source_term": str(inner_key), "target_term": item}, item_path, ""
            continue
        if isinstance(value, (dict, list)):
            yield from _collect_json_items(value, sub, k_norm, depth + 1, root=False)


def parse_json_terms(obj, doc_id: str, default_domain: str) -> list[dict]:
    rows = []
    for i, (item, path, fallback) in enumerate(_collect_json_items(obj)):
        locator = f"{doc_id}:{path or f'[{i}]'}"
        if isinstance(item, str):
            pair = parse_inline_line(item)
            if pair:
                rows.append(make_row(pair[0], pair[1], default_domain, "", "",
                                     [], "medium", locator, [], item))
            else:
                rows.append(make_row(item, "", default_domain, "", "", [],
                                     "low", locator, [], item))
            continue
        if not isinstance(item, dict):
            continue
        source = pick(item, SOURCE_KEYS) or fallback
        target = pick(item, TARGET_KEYS)
        if not source:
            continue
        supplied_locator = pick(item, LOC_KEYS)
        row = make_row(
            source, target, pick(item, DOMAIN_KEYS) or default_domain,
            pick(item, DEF_KEYS), pick(item, EXAMPLE_KEYS),
            split_variants(item.get("forbidden_variants") or pick(item, FORBIDDEN_KEYS)),
            normalize_confidence(pick(item, CONF_KEYS)) or "high",
            supplied_locator or locator,
            _evidence_id_list(item),
            provenance.pick_str(item, ("raw", "row", "text")),
        )
        augment_row_from_item(row, item)
        if not row["input_quote"]:
            row["input_quote"] = pick(item, QUOTE_KEYS)
        rows.append(row)
    return rows


ZH_EN_INLINE_RE = re.compile(
    r"([\u4e00-\u9fff][\u4e00-\u9fffA-Za-z0-9\-/、]{1,20})"
    r"\s*[（(]\s*([A-Za-z][A-Za-z0-9'\-]*(?:\s+[A-Za-z0-9][A-Za-z0-9'\-]*){0,5})"
    r"(?:\s*[,，;；]\s*([A-Z][A-Za-z0-9\-]{1,9}))?\s*[）)]"
)
EN_ZH_INLINE_RE = re.compile(
    r"([A-Za-z][A-Za-z0-9'\-]*(?:\s+[A-Za-z0-9][A-Za-z0-9'\-]*){0,5})"
    r"\s*[（(]\s*([\u4e00-\u9fff][\u4e00-\u9fffA-Za-z0-9\-/、]{0,20})"
    r"(?:\s*[,，;；]\s*([A-Z][A-Za-z0-9\-]{1,9}))?\s*[）)]"
)


def parse_prose_pairs(doc: core.Doc, default_domain: str) -> list[dict]:
    """Extract only explicit bilingual parenthetical glosses from running text."""
    rows = []
    text = doc.text or ""
    lines = text.splitlines()
    fm_end = _frontmatter_end(lines)
    in_code = False
    for line_no, line in enumerate(lines, 1):
        stripped = line.strip()
        if line_no <= fm_end:
            continue
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_code = not in_code
            continue
        if in_code or "|" in line or stripped.startswith(("#", ">")):
            continue
        for regex, order in ((ZH_EN_INLINE_RE, "zh_en"), (EN_ZH_INLINE_RE, "en_zh")):
            for m in regex.finditer(line):
                if order == "zh_en":
                    zh, en, abbr = m.group(1), m.group(2), m.group(3) or ""
                else:
                    en, zh, abbr = m.group(1), m.group(2), m.group(3) or ""
                if len(en.strip()) < 2 or len(zh.strip()) < 2:
                    continue
                loc = f"{doc.doc_id}:line {line_no}"
                rows.append(make_row(en.strip(), zh.strip(), default_domain, "", "",
                                     [], "medium", loc, [], line.strip(),
                                     abbreviation=abbr))
    return rows


def collect_rows(case: dict, docs: list[core.Doc], default_domain: str,
                 case_name: str = "input.json") -> tuple[list[dict], list[str]]:
    rows, notes = [], []
    rows.extend(parse_json_terms(case, case_name, default_domain))
    for doc in docs:
        role = provenance.role_of(doc)
        if doc.kind == "json":
            try:
                obj = json.loads(doc.text)
            except Exception as exc:
                notes.append(f"{doc.doc_id}: unreadable JSON ({exc})")
                continue
            if isinstance(obj, (list, dict)):
                rows.extend(parse_json_terms(obj, doc.doc_id, default_domain))
            continue
        if doc.kind in ("md", "markdown", "txt", "text", "csv", "tsv", "docx"):
            rows.extend(parse_document(doc, default_domain))
            if role in provenance.CONTENT_ROLES and doc.kind not in ("csv", "tsv"):
                rows.extend(parse_prose_pairs(doc, default_domain))
    if not rows:
        notes.append("no attested term pair was readable")
    return [r for r in rows if r["source_term"]], notes


def corpus_text(case: dict, docs: list[core.Doc]) -> str:
    parts = [json.dumps(case, ensure_ascii=False)]
    for doc in docs:
        parts.append(doc.text)
    return "\n".join(parts)


def find_example(source: str, corpus: str) -> str:
    """Return an exact line/sentence containing the source term (no JSON blob)."""
    for line in (corpus or "").splitlines():
        if source and source.lower() in line.lower():
            clean = line.strip()
            if clean:
                return clean[:300]
    for _, _, sentence in core.split_sentences(corpus or ""):
        if source and source.lower() in sentence.lower():
            return sentence.strip()[:300]
    return ""


def merge_rows(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Merge exact duplicates; keep distinct targets for conflict handling."""
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for row in rows:
        groups[(row["_norm_source"], row["_norm_domain"], row["_norm_target"])].append(row)
    merged, changes = [], []
    confidence_rank = {"high": 3, "medium": 2, "low": 1, "": 0}
    for key, group in groups.items():
        group.sort(key=lambda r: (-confidence_rank.get(r["confidence"], 0),
                                  -len(r["definition"]), r["source_locator"]))
        keep = dict(group[0])
        keep["evidence_ids"] = sorted({e for r in group for e in r.get("evidence_ids", [])})
        keep["forbidden_variants"] = sorted({v for r in group for v in r.get("forbidden_variants", [])})
        keep["aliases"] = sorted({v for r in group for v in r.get("aliases", [])},
                                 key=lambda x: x.casefold())
        keep["definition"] = max((r["definition"] for r in group), key=len, default="")
        keep["example"] = max((r["example"] for r in group), key=len, default="")
        keep["usage_boundary"] = max((r.get("usage_boundary", "") for r in group), key=len, default="")
        keep["abbreviation"] = next((r.get("abbreviation", "") for r in group
                                     if r.get("abbreviation")), "")
        keep["full_form"] = next((r.get("full_form", "") for r in group
                                  if r.get("full_form")), "")
        keep["source_id"] = next((r.get("source_id", "") for r in group
                                  if r.get("source_id")), "")
        keep["input_term_id"] = next((r.get("input_term_id", "") for r in group
                                      if r.get("input_term_id")), "")
        keep["input_quote"] = next((r.get("input_quote", "") for r in group
                                    if r.get("input_quote")), "")
        keep["_definition_missing"] = not keep["definition"]
        keep["_boundary_missing"] = not keep["usage_boundary"]
        merged.append(keep)
        if len(group) > 1:
            changes.append({
                "action": "merge_duplicate",
                "source_term": keep["source_term"], "target_term": keep["target_term"],
                "domain": keep["domain"], "rows_merged": len(group),
                "kept_locator": keep["source_locator"],
                "merged_locators": [r["source_locator"] for r in group[1:]],
                "reason": "same normalized source, target and domain",
            })
    return merged, changes


def flag_conflicts(rows: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for row in rows:
        groups[(row["_norm_source"], row["_norm_domain"])].append(row)
    pending, changes = [], []
    conflict_no = 0
    for key, group in sorted(groups.items()):
        targets = {r["_norm_target"] for r in group if r["target_term"]}
        if len(targets) > 1:
            conflict_no += 1
            group_id = f"G{conflict_no:04d}"
            variants = sorted({r["target_term"] for r in group if r["target_term"]})
            for row in group:
                row["status"] = "conflict"
                row["conflict_group"] = group_id
                row["conflict_targets"] = variants
                row["confidence"] = "low"
                row["notes"] = "same source term has multiple attested targets in this domain"
            pending.append({
                "source_term": group[0]["source_term"],
                "domain": group[0]["domain"],
                "reason": "conflict",
                "candidates": variants,
                "locators": sorted({r["source_locator"] for r in group}),
                "notes": "both targets are attested; the database does not choose one",
            })
            changes.append({
                "action": "flag_conflict", "source_term": group[0]["source_term"],
                "domain": group[0]["domain"], "conflict_group": group_id,
                "candidates": variants,
                "locators": sorted({r["source_locator"] for r in group}),
            })
        elif any(not r["target_term"] for r in group) and not targets:
            for row in group:
                if not row["target_term"]:
                    row["status"] = "pending"
            pending.append({
                "source_term": group[0]["source_term"], "domain": group[0]["domain"],
                "reason": "no_attested_target",
                "candidates": [],
                "locators": sorted({r["source_locator"] for r in group}),
                "notes": "no target term was supplied; no translation was invented",
            })
        elif targets and any(not r["target_term"] for r in group):
            for row in group:
                if not row["target_term"]:
                    row["status"] = "incomplete_variant"
                    row["notes"] = "target attested in another row; this row supplied no target"
    return rows, pending, changes


def _join_values(value) -> str:
    if isinstance(value, (list, tuple, set)):
        return "; ".join(str(v) for v in value)
    return str(value or "")


def main(argv: list[str] | None = None) -> int:
    args = core.cli_defaults(argv)
    ctx = core.read_context(args.input, args.task, args.out, args.work, args.materials)
    out = ctx["out_dir"]
    if ctx["error"]:
        core.error_result(ctx, CHALLENGE_ID, out)
        return 0
    case = ctx["case"] if isinstance(ctx["case"], dict) else {}
    case_id = core.case_identity(case)
    if case_id in ("unknown-case", "unknown"):
        parent_name = ctx["input_path"].parent.name
        if parent_name:
            case_id = parent_name
    default_domain = str(
        case.get("domain") or case.get("field") or case.get("subdirection")
        or case.get("subfield")
        or core.deep_first_str(case, ("domain", "field", "subdirection", "subfield"), "general")
        or "general")
    docs = core.discover_documents(ctx["input_path"], case,
                                   [ctx["materials"]] if ctx["materials"] else [])
    if ctx.get("task_path"):
        task_resolved = Path(ctx["task_path"]).resolve()
        docs = [d for d in docs if not (d.path and Path(d.path).resolve() == task_resolved)]
    ctx["docs"] = docs

    if default_domain in ("", "general"):
        for doc in docs:
            if isinstance(doc.structured, (dict, list)):
                found = core.deep_first_str(
                    doc.structured,
                    ("domain", "field", "subdirection", "subfield", "领域", "学科"), "")
                if found:
                    default_domain = found
                    break

    source_records = provenance.extract_source_records(case, docs)
    explicit_evidence = provenance.extract_evidence_records(case, docs)
    change_requests = provenance.extract_change_requests(case, docs)
    input_manifest = provenance.build_file_manifest(
        docs, [ctx["input_path"], ctx.get("task_path")], base=ctx["input_path"].parent)

    rows, notes = collect_rows(case, docs, default_domain, case_name=ctx["input_path"].name)
    doc_corpus = "\n".join((d.text or "") for d in docs)
    merged, merge_changes = merge_rows(rows)
    merged, pending, conflict_changes = flag_conflicts(merged)
    merged.sort(key=lambda r: (r["_norm_source"], r["_norm_domain"], r["_norm_target"]))
    for row in merged:
        if not row["example"]:
            row["example"] = find_example(row["source_term"], doc_corpus)
    for i, row in enumerate(merged, 1):
        row["term_id"] = f"T{i:04d}"
        row["_input_evidence_ids"] = list(row.get("evidence_ids", []))
        row["_input_quote"] = row.get("input_quote", "")
        row["definition_status"] = "missing" if row["_definition_missing"] else "present"
        row["boundary_status"] = "missing" if row["_boundary_missing"] else "present"

    result = core.new_result(case, CHALLENGE_ID, case_id, status="ok")
    result.update({
        "language": case.get("language") or "zh-en",
        "domain": default_domain,
        "terms": [], "pending": pending, "conflicts": [], "stats": {},
        "sources": input_manifest, "literature_sources": source_records,
        "evidence": [], "changes": [], "missing": [], "uncertainty": [],
        "change_requests": change_requests, "maintenance_requests": [],
        "extraction_notes": notes, "coverage": {}, "source_summary": {},
    })
    if not rows:
        result["status"] = "empty"
        result["summary"] = "No attested term pair was supplied; nothing was invented."
        result["missing"] = ["terms"]
        result["uncertainty"] = ["A term without an attested target is never translated by guessing."]
        result["source_summary"] = provenance.source_summary(source_records)
        result["coverage"] = {"term_rows": 0, "sources": result["source_summary"]}
        result["stats"] = {"input_rows": 0, "terms": 0, "pending": 0,
                           "sources": len(source_records), "evidence": 0}
        result["change_records"] = [core.base_change("extract_terms", "0 rows"),
                                    core.base_change("empty", "no attested pair")]
        write_outputs(ctx, result, [], [])
        return 0

    evidence, enrich_changes = provenance.enrich_terms(
        merged, pending, docs, source_records, explicit_evidence)

    terms = []
    for row in merged:
        row["forbidden_variants"] = _join_values(row.get("forbidden_variants"))
        row["aliases"] = _join_values(row.get("aliases"))
        row["evidence_ids"] = _join_values(row.get("evidence_ids"))
        row["conflict_targets"] = _join_values(row.get("conflict_targets"))
        row["collection_status"] = row.get("collection_status") or "collected"
        item = {k: v for k, v in row.items() if not k.startswith("_")}
        terms.append(item)
    result["terms"] = terms
    result["main_result"] = {"schema": "bilingual-terms/v2", "terms": terms}
    conflicts = [t for t in terms if t["status"] == "conflict"]
    result["conflicts"] = conflicts
    result["evidence"] = evidence
    all_changes = merge_changes + conflict_changes + enrich_changes
    result["changes"] = all_changes

    # Record maintenance requests honestly.  They are not silently applied
    # unless a request is explicitly represented in the input records.
    for req in change_requests:
        result["maintenance_requests"].append({
            "request_id": req.get("request_id"),
            "action": req.get("action"),
            "request": req.get("request"),
            "targets": req.get("targets", []),
            "status": req.get("status") or "needs_manual_review",
            "note": "recorded from the supplied change request; not auto-resolved without a rule and evidence",
        })
        all_changes.append({
            "action": "record_change_request",
            "request_id": req.get("request_id"),
            "request": req.get("request"),
            "status": req.get("status") or "needs_manual_review",
            "reason": "change request preserved for traceable maintenance; no speculative edit",
        })

    # When the case ships an actual literature/source-card system, an
    # evidence-less term belongs in the pending table as an evidence gap.  The
    # tiny original fixture has no such system, so its legacy counts stay intact.
    explicit_source_system = (
        any(provenance.role_of(d) == "card" for d in docs)
        or any(d.name.lower() in {"sources.json", "references.json",
                                  "existing-evidence.json", "evidence.json"}
               for d in docs)
        or any("file" not in (r.get("provided_fields") or [])
               for r in source_records)
    )
    if explicit_source_system:
        for t in terms:
            if t.get("evidence_level") == "D" and t.get("status") not in {"conflict", "pending"}:
                pending.append({
                    "source_term": t["source_term"],
                    "target_term": t.get("target_term", ""),
                    "domain": t["domain"],
                    "reason": "evidence_gap",
                    "candidates": [],
                    "locators": [t.get("source_locator", "")],
                    "locator": t.get("source_locator", ""),
                    "evidence_ids": t.get("evidence_ids", ""),
                    "related_term_ids": [t["term_id"]],
                    "notes": "target is attested in the input library, but no verified academic source quote was found",
                })
                all_changes.append({
                    "action": "record_evidence_gap_pending",
                    "term_id": t["term_id"],
                    "source_term": t["source_term"],
                    "reason": "term retained in terms.json and also listed in pending.json as evidence_gap",
                })

    source_summary = provenance.source_summary(source_records)
    result["source_summary"] = source_summary
    verified_evidence = sum(1 for e in evidence if e.get("quote_verified"))
    level_counts = Counter(t.get("evidence_level", "D") for t in terms)
    review_counts = Counter(t.get("review_status", "") for t in terms)
    missing_boundary = sum(1 for t in terms if t.get("boundary_status") == "missing")
    missing_evidence = sum(1 for t in terms if t.get("evidence_level") == "D")
    abbr_terms = sum(1 for t in terms if t.get("abbreviation"))
    alias_terms = sum(1 for t in terms if t.get("aliases"))
    result["stats"] = {
        "input_rows": len(rows),
        "terms": len(terms),
        "unique_source_domain": len({(t["source_term"].lower(), t["domain"].lower()) for t in terms}),
        "duplicates_merged": sum(c.get("rows_merged", 0) - 1 for c in merge_changes),
        "conflict_groups": len({t["conflict_group"] for t in conflicts}),
        "pending": len(pending),
        "no_attested_target": sum(1 for p in pending if p["reason"] == "no_attested_target"),
        "definition_missing": sum(1 for t in terms if t["definition_status"] == "missing"),
        "boundary_missing": missing_boundary,
        "evidence_missing": missing_evidence,
        "evidence": len(evidence),
        "evidence_verified": verified_evidence,
        "evidence_levels": dict(level_counts),
        "alias_terms": alias_terms,
        "abbreviation_terms": abbr_terms,
        "source_records": len(source_records),
        "change_requests": len(change_requests),
        "domains": dict(Counter(t["domain"] for t in terms)),
        "confidence": dict(Counter(t["confidence"] for t in terms)),
        "review_status": dict(review_counts),
    }
    result["coverage"] = {
        "domain_scope": default_domain,
        "term_rows": len(terms),
        "with_target": sum(1 for t in terms if t.get("target_term")),
        "with_definition": sum(1 for t in terms if t.get("definition")),
        "with_boundary": sum(1 for t in terms if t.get("usage_boundary")),
        "with_aliases": alias_terms,
        "with_abbreviation": abbr_terms,
        "with_evidence_id": sum(1 for t in terms if t.get("evidence_ids")),
        "with_verified_quote": sum(1 for t in terms if t.get("quote_status") == "verified_source"),
        "by_status": dict(Counter(t["status"] for t in terms)),
        "by_confidence": dict(Counter(t["confidence"] for t in terms)),
        "by_review_status": dict(review_counts),
        "by_evidence_level": dict(level_counts),
        "sources": source_summary,
        "duplicate_counting": "source cards and sources.json are treated as one literature source",
    }
    missing = ([f"target:{p['source_term']}" for p in pending
                if p["reason"] == "no_attested_target"]
               + [f"definition:{t['term_id']}" for t in terms
                  if t["definition_status"] == "missing"]
               + [f"boundary:{t['term_id']}" for t in terms
                  if t["boundary_status"] == "missing"]
               + [f"evidence:{t['term_id']}" for t in terms
                  if t.get("evidence_level") == "D"])
    result["missing"] = list(dict.fromkeys(missing))

    if pending or conflicts:
        result["status"] = "partial"
        result["uncertainty"].append(
            "Pending and conflicting terms are recorded rather than resolved by guessing; "
            "see pending.json.")
    if result["stats"]["definition_missing"]:
        result["uncertainty"].append(
            "Some attested pairs have no supplied definition; they are usable as term pairs "
            "but are marked definition_status=missing.")
    if missing_boundary:
        result["uncertainty"].append(
            f"{missing_boundary} term(s) lack an explicit usage boundary; boundary_status=missing.")
    if missing_evidence:
        result["uncertainty"].append(
            f"{missing_evidence} term(s) rely on an input record without a verified quote; "
            "evidence_level=D and review_status=needs_evidence.")
    unavailable = [r["source_id"] for r in source_records
                   if r.get("status") in {"missing", "unread", "access_failed"}]
    if unavailable:
        result["uncertainty"].append(
            "Sources without a readable local card: " + ", ".join(sorted(unavailable)))
    if not verified_evidence:
        result["uncertainty"].append("No quote in this run was verified against a supplied content file.")
    if pending or conflicts or missing_boundary or missing_evidence:
        result["status"] = "partial"

    result["summary"] = (
        f"Built {len(terms)} term row(s) from {len(rows)} attested row(s); "
        f"{result['stats']['duplicates_merged']} duplicate(s) merged, "
        f"{result['stats']['conflict_groups']} conflict group(s), "
        f"{result['stats']['no_attested_target']} missing target(s) pending, "
        f"{verified_evidence} verified quote(s), {abbr_terms} abbreviation link(s).")
    result["change_records"] = [
        core.base_change("extract_terms", f"{len(rows)} rows"),
        core.base_change("merge_duplicates", f"{result['stats']['duplicates_merged']} merged"),
        core.base_change("flag_conflicts", f"{result['stats']['conflict_groups']} groups"),
        core.base_change("attach_provenance", f"{len(evidence)} evidence rows, {abbr_terms} abbreviation links"),
    ]
    write_outputs(ctx, result, terms, pending)
    return 0


TERM_FIELDS = [
    "term_id", "source_lang", "target_lang", "source_term", "target_term",
    "domain", "definition", "definition_status", "usage_boundary", "boundary_status",
    "example", "aliases", "abbreviation", "full_form", "forbidden_variants",
    "confidence", "evidence_level", "confidence_basis", "quote", "quote_status",
    "source_locator", "source_id", "evidence_ids", "evidence_count",
    "collection_status", "review_status", "status", "conflict_group",
    "conflict_targets", "notes",
]


def write_outputs(ctx: dict, result: dict, terms: list[dict],
                  pending: list[dict]) -> None:
    out = ctx["out_dir"]
    paths = []
    cp = out / "terms.csv"
    core.write_csv(cp, terms, TERM_FIELDS)
    paths.append((cp, "terms_csv", "bilingual term database"))
    jp = out / "terms.json"
    core.jdump(jp, {"schema": "bilingual-terms/v2", "terms": terms})
    paths.append((jp, "terms_json", "bilingual term database"))
    pp = out / "pending.json"
    core.jdump(pp, {"schema": "bilingual-terms-pending/v2", "pending": pending})
    paths.append((pp, "pending", "missing targets, conflicts and evidence gaps"))
    sp = out / "sources.json"
    core.jdump(sp, {
        "schema": "bilingual-terms-sources/v2",
        "sources": result.get("literature_sources", []),
        "input_files": result.get("sources", []),
        "summary": result.get("source_summary", {}),
        "note": "A source card and its sources.json record are one source; input_files is a separate file-hash manifest.",
    })
    paths.append((sp, "sources", "literature metadata and input file hashes"))
    ep = out / "evidence.json"
    core.jdump(ep, {"schema": "bilingual-terms-evidence/v2",
                    "evidence": result.get("evidence", [])})
    paths.append((ep, "evidence", "term-to-source evidence and verified quotes"))
    chp = out / "changes.json"
    core.jdump(chp, {"schema": "bilingual-terms-changes/v2",
                     "changes": result.get("changes", [])})
    paths.append((chp, "changes", "merges, conflicts, abbreviations and maintenance records"))
    stats = result.get("stats", {})
    log = {
        "schema": "bilingual-terms-run-log/v2",
        "challenge_id": CHALLENGE_ID,
        "skill_version": core.SKILL_VERSION,
        "execution": {
            "python": sys.version.split()[0],
            "platform": sys.platform,
            "tools": ["python-standard-library"],
            "network_used": False,
            "input": str(ctx.get("input_path", "")),
            "task": str(ctx.get("task_path") or ""),
            "workspace": str(ctx.get("work_dir", "")),
            "mode": "offline-deterministic",
        },
        "phases": [
            {"phase": "read", "input_files": len(result.get("sources", [])),
             "literature_sources": stats.get("source_records", 0)},
            {"phase": "extract", "rows": stats.get("input_rows", 0)},
            {"phase": "merge", "terms": len(terms)},
            {"phase": "evidence", "evidence": len(result.get("evidence", [])),
             "verified": stats.get("evidence_verified", 0)},
            {"phase": "flag", "pending": len(pending)},
        ],
        "input_files": result.get("sources", []),
        "extraction_notes": result.get("extraction_notes", []),
        "maintenance_requests": result.get("maintenance_requests", []),
        "unfinished": result.get("missing", []),
    }
    lp = out / "run-log.json"
    core.jdump(lp, log)
    paths.append((lp, "run_log", "phases, execution conditions and unresolved items"))
    mp = out / "summary.md"
    lines = ["# Bilingual terminology database", "",
             f"- Status: {result.get('status', '')}",
             f"- Domain: {result.get('coverage', {}).get('domain_scope', '')}",
             f"- Term rows: {len(terms)}",
             f"- Input rows: {stats.get('input_rows', 0)}",
             f"- Duplicates merged: {stats.get('duplicates_merged', 0)}",
             f"- Conflict groups: {stats.get('conflict_groups', 0)}",
             f"- Missing targets: {stats.get('no_attested_target', 0)}",
             f"- Missing definitions: {stats.get('definition_missing', 0)}",
             f"- Missing boundaries: {stats.get('boundary_missing', 0)}",
             f"- Verified quotes: {stats.get('evidence_verified', 0)} of {stats.get('evidence', 0)} evidence rows",
             f"- Abbreviation links: {stats.get('abbreviation_terms', 0)}",
             f"- Literature sources: {stats.get('source_records', 0)}", ""]
    if terms:
        lines += ["## Terms", "",
                  "| Id | Source | Target | Domain | Confidence | Evidence | Review |",
                  "|---|---|---|---|---|---|---|"]
        for t in terms:
            lines.append(
                f"| {t['term_id']} | {t['source_term']} | {t['target_term'] or '—'} | "
                f"{t['domain']} | {t['confidence']} | {t.get('evidence_level', '')} | "
                f"{t.get('review_status', '')} |")
        lines.append("")
    if pending:
        lines += ["## Pending", "", "| Source | Reason | Candidates | Related terms |",
                  "|---|---|---|---|"]
        for p in pending:
            cand = "; ".join(p.get("candidates", [])) if isinstance(p.get("candidates"), list) else str(p.get("candidates", ""))
            lines.append(f"| {p.get('source_term', '')} | {p.get('reason', '')} | {cand or '—'} | "
                         f"{p.get('related_term_ids', '')} |")
        lines.append("")
    if result.get("uncertainty"):
        lines += ["## Uncertainty and gaps", ""] + [f"- {u}" for u in result["uncertainty"]] + [""]
    srcs = result.get("literature_sources", [])
    if srcs:
        lines += ["## Sources", "", "| Source | Title | Status | Read scope |",
                  "|---|---|---|---|"]
        for s in srcs:
            lines.append(f"| {s.get('source_id', '')} | {s.get('title', '')} | "
                         f"{s.get('status', '')} | {s.get('read_scope', '')} |")
        lines.append("")
    core.write_text(mp, "\n".join(lines))
    paths.append((mp, "summary", "database overview, coverage and gaps"))
    core.finalize(ctx, result, core.Artifacts(out), paths)


if __name__ == "__main__":
    raise SystemExit(main())
