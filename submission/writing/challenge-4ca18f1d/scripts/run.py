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

CHALLENGE_ID = "challenge-4ca18f1d"

SOURCE_KEYS = ("source_term", "source", "term", "src", "en", "english",
               "中文", "中文术语", "术语", "原文")
TARGET_KEYS = ("target_term", "target", "translation", "tgt", "zh", "chinese",
               "英文", "英文术语", "译文", "目标语")
DOMAIN_KEYS = ("domain", "field", "subject", "领域", "学科")
DEF_KEYS = ("definition", "meaning", "释义", "定义", "说明")
EXAMPLE_KEYS = ("example", "usage", "例句", "示例")
FORBIDDEN_KEYS = ("forbidden_variants", "forbidden", "avoid", "禁用", "错误译法",
                  "不推荐译法")
CONF_KEYS = ("confidence", "置信度", "可信度")
LOC_KEYS = ("source_locator", "locator", "page", "line", "位置", "出处")
EVIDENCE_KEYS = ("evidence_ids", "evidence", "证据")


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
             evidence_ids: list[str], raw: str = "") -> dict:
    source, target = source.strip(), target.strip()
    domain = (domain or "general").strip()
    row = {
        "source_term": source, "target_term": target, "domain": domain,
        "definition": definition.strip(), "example": example.strip(),
        "forbidden_variants": forbidden, "confidence": confidence or "medium",
        "source_locator": locator,
        "evidence_ids": evidence_ids,
        "source_lang": script_lang(source), "target_lang": script_lang(target),
        "status": "ok" if target else "pending",
        "notes": "",
        "_raw": raw or f"{source}\t{target}",
        "_norm_source": norm(source), "_norm_target": norm(target),
        "_norm_domain": norm(domain),
        "_definition_missing": not definition.strip(),
    }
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
    mapping = {}
    for i, cell in enumerate(cells):
        c = norm(cell)
        for key in SOURCE_KEYS:
            if c == norm(key):
                mapping["source"] = i
        for key in TARGET_KEYS:
            if c == norm(key):
                mapping["target"] = i
        for key in DOMAIN_KEYS:
            if c == norm(key):
                mapping["domain"] = i
        for key in DEF_KEYS:
            if c == norm(key):
                mapping["definition"] = i
        for key in EXAMPLE_KEYS:
            if c == norm(key):
                mapping["example"] = i
        for key in FORBIDDEN_KEYS:
            if c == norm(key):
                mapping["forbidden"] = i
        for key in CONF_KEYS:
            if c == norm(key):
                mapping["confidence"] = i
        for key in LOC_KEYS:
            if c == norm(key):
                mapping["locator"] = i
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
        rows.append(make_row(
            source, target, cell("domain") or default_domain,
            cell("definition"), cell("example"), split_variants(cell("forbidden")),
            normalize_confidence(cell("confidence")) or "high",
            cell("locator") or f"{doc_id}:line {i + 1}",
            [f"{doc_id}:line {i + 1}"], line))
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
            rows.append(make_row(
                source, target, cell("domain") or default_domain,
                cell("definition"), cell("example"), split_variants(cell("forbidden")),
                normalize_confidence(cell("confidence")) or "high",
                cell("locator") or f"{doc_id}:row {i}",
                [f"{doc_id}:row {i}"], delimiter.join(cells)))
        elif len(cells) >= 2:
            source, target = cells[0].strip(), cells[1].strip()
            if source and target and not source.lower().startswith(("source", "term", "术语")):
                rows.append(make_row(source, target, default_domain, "", "",
                                     [], "medium", f"{doc_id}:row {i}",
                                     [f"{doc_id}:row {i}"], delimiter.join(cells)))
    return rows


def parse_document(doc: core.Doc, default_domain: str) -> list[dict]:
    text = doc.text or ""
    if doc.kind in ("csv", "tsv"):
        return parse_csv_text(text, doc.doc_id, default_domain)
    rows = parse_table(text, doc.doc_id, default_domain)
    # inline pairs outside tables
    for i, line in enumerate(text.splitlines(), 1):
        if "|" in line:
            continue
        pair = parse_inline_line(line)
        if not pair:
            continue
        source, target = pair
        rows.append(make_row(source, target, default_domain, "", "",
                             [], "medium", f"{doc.doc_id}:line {i}",
                             [f"{doc.doc_id}:line {i}"], line))
    return rows


def parse_json_terms(obj, doc_id: str, default_domain: str) -> list[dict]:
    rows = []
    if isinstance(obj, list):
        for i, item in enumerate(obj):
            if isinstance(item, dict):
                source, target = pick(item, SOURCE_KEYS), pick(item, TARGET_KEYS)
                if source:
                    rows.append(make_row(
                        source, target, pick(item, DOMAIN_KEYS) or default_domain,
                        pick(item, DEF_KEYS), pick(item, EXAMPLE_KEYS),
                        split_variants(item.get("forbidden_variants") or pick(item, FORBIDDEN_KEYS)),
                        normalize_confidence(pick(item, CONF_KEYS)) or "high",
                        pick(item, LOC_KEYS) or f"{doc_id}:[{i}]",
                        [str(x) for x in item.get("evidence_ids", [])] or [f"{doc_id}:[{i}]"]))
    elif isinstance(obj, dict):
        for key, value in obj.items():
            if isinstance(value, dict):
                source = pick(value, SOURCE_KEYS) or key
                target = pick(value, TARGET_KEYS)
                if source and (target or pick(value, DEF_KEYS)):
                    rows.append(make_row(
                        source, target, pick(value, DOMAIN_KEYS) or default_domain,
                        pick(value, DEF_KEYS), pick(value, EXAMPLE_KEYS),
                        split_variants(value.get("forbidden_variants")),
                        normalize_confidence(pick(value, CONF_KEYS)) or "medium",
                        pick(value, LOC_KEYS) or f"{doc_id}:{key}",
                        [f"{doc_id}:{key}"]))
    return rows


def collect_rows(case: dict, docs: list[core.Doc], default_domain: str
                 ) -> tuple[list[dict], list[str]]:
    rows, notes = [], []
    explicit = None
    for key in ("terms", "term_pairs", "glossary", "terminology", "lexicon"):
        val = case.get(key)
        if isinstance(val, list) and val:
            explicit = val
            break
    if explicit:
        for i, item in enumerate(explicit):
            if isinstance(item, str):
                pair = parse_inline_line(item)
                if pair:
                    rows.append(make_row(pair[0], pair[1], default_domain, "", "",
                                         [], "medium", f"case.json:{key}[{i}]",
                                         [f"case.json:{key}[{i}]"]))
                else:
                    rows.append(make_row(item, "", default_domain, "", "", [],
                                         "low", f"case.json:{key}[{i}]",
                                         [f"case.json:{key}[{i}]"]))
            elif isinstance(item, dict):
                source, target = pick(item, SOURCE_KEYS), pick(item, TARGET_KEYS)
                if not source:
                    continue
                rows.append(make_row(
                    source, target, pick(item, DOMAIN_KEYS) or default_domain,
                    pick(item, DEF_KEYS), pick(item, EXAMPLE_KEYS),
                    split_variants(item.get("forbidden_variants") or pick(item, FORBIDDEN_KEYS)),
                    normalize_confidence(pick(item, CONF_KEYS)) or "high",
                    pick(item, LOC_KEYS) or f"case.json:{key}[{i}]",
                    [str(x) for x in item.get("evidence_ids", [])] or [f"case.json:{key}[{i}]"]))
    for doc in docs:
        if doc.kind == "json":
            try:
                obj = json.loads(doc.text)
            except Exception as exc:
                notes.append(f"{doc.doc_id}: unreadable JSON ({exc})")
                continue
            if isinstance(obj, (list, dict)):
                found = parse_json_terms(obj, doc.doc_id, default_domain)
                rows.extend(found)
            continue
        if doc.kind in ("md", "markdown", "txt", "text", "csv", "tsv", "docx"):
            rows.extend(parse_document(doc, default_domain))
    if not rows:
        notes.append("no attested term pair was readable")
    return [r for r in rows if r["source_term"]], notes


def corpus_text(case: dict, docs: list[core.Doc]) -> str:
    parts = [json.dumps(case, ensure_ascii=False)]
    for doc in docs:
        parts.append(doc.text)
    return "\n".join(parts)


def find_example(source: str, corpus: str) -> str:
    for _, _, sentence in core.split_sentences(corpus):
        if source.lower() in sentence.lower():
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
        keep["evidence_ids"] = sorted({e for r in group for e in r["evidence_ids"]})
        keep["forbidden_variants"] = sorted({v for r in group for v in r["forbidden_variants"]})
        keep["definition"] = max((r["definition"] for r in group), key=len, default="")
        keep["example"] = max((r["example"] for r in group), key=len, default="")
        keep["_definition_missing"] = not keep["definition"]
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


def main(argv: list[str] | None = None) -> int:
    args = core.cli_defaults(argv)
    ctx = core.read_context(args.input, args.task, args.out, args.work, args.materials)
    out = ctx["out_dir"]
    if ctx["error"]:
        core.error_result(ctx, CHALLENGE_ID, out)
        return 0
    case = ctx["case"] if isinstance(ctx["case"], dict) else {}
    case_id = core.case_identity(case)
    default_domain = str(case.get("domain") or case.get("field") or "general")
    docs = core.discover_documents(ctx["input_path"], case,
                                   [ctx["materials"]] if ctx["materials"] else [])
    if ctx.get("task_path"):
        task_resolved = Path(ctx["task_path"]).resolve()
        docs = [d for d in docs if not (d.path and Path(d.path).resolve() == task_resolved)]
    ctx["docs"] = docs

    rows, notes = collect_rows(case, docs, default_domain)
    corpus = corpus_text(case, docs)
    for row in rows:
        if not row["example"]:
            row["example"] = find_example(row["source_term"], corpus)
    merged, merge_changes = merge_rows(rows)
    merged, pending, conflict_changes = flag_conflicts(merged)
    merged.sort(key=lambda r: (r["_norm_source"], r["_norm_domain"], r["_norm_target"]))
    for i, row in enumerate(merged, 1):
        row["term_id"] = f"T{i:04d}"
        row["forbidden_variants"] = "; ".join(row["forbidden_variants"])
        row["evidence_ids"] = "; ".join(row["evidence_ids"])
        row["conflict_targets"] = "; ".join(row.get("conflict_targets", []))
        row["definition_status"] = "missing" if row["_definition_missing"] else "present"

    result = core.new_result(case, CHALLENGE_ID, case_id, status="ok")
    result.update({"terms": [], "pending": pending, "conflicts": [],
                   "stats": {}, "sources": [], "evidence": [],
                   "changes": merge_changes + conflict_changes,
                   "missing": [], "uncertainty": []})
    if not rows:
        result["status"] = "empty"
        result["summary"] = "No attested term pair was supplied; nothing was invented."
        result["missing"] = ["terms"]
        result["uncertainty"] = ["A term without an attested target is never translated by guessing."]
        write_outputs(ctx, result, [], [], [])
        return 0

    terms = []
    for row in merged:
        item = {k: v for k, v in row.items() if not k.startswith("_")}
        terms.append(item)
    result["terms"] = terms
    result["main_result"] = {"schema": "bilingual-terms/v1", "terms": terms}
    conflicts = [t for t in terms if t["status"] == "conflict"]
    result["conflicts"] = conflicts
    result["stats"] = {
        "input_rows": len(rows),
        "terms": len(terms),
        "unique_source_domain": len({(t["source_term"].lower(), t["domain"].lower()) for t in terms}),
        "duplicates_merged": sum(c.get("rows_merged", 0) - 1 for c in merge_changes),
        "conflict_groups": len({t["conflict_group"] for t in conflicts}),
        "pending": len(pending),
        "no_attested_target": sum(1 for p in pending if p["reason"] == "no_attested_target"),
        "definition_missing": sum(1 for t in terms if t["definition_status"] == "missing"),
        "domains": dict(Counter(t["domain"] for t in terms)),
        "confidence": dict(Counter(t["confidence"] for t in terms)),
    }
    result["sources"] = [{
        "source_id": d.doc_id, "path": d.path or "", "kind": d.kind,
        "chars": len(d.text), "sha256": core.sha256_bytes(d.text.encode("utf-8")),
    } for d in docs]
    evidence = []
    for t in terms:
        evidence.append({
            "term_id": t["term_id"], "source_term": t["source_term"],
            "source_locator": t["source_locator"],
            "evidence_ids": t["evidence_ids"],
            "quote": t["example"] or t["source_term"],
        })
    result["evidence"] = evidence
    result["missing"] = ([f"target:{p['source_term']}" for p in pending
                          if p["reason"] == "no_attested_target"]
                         + [f"definition:{t['term_id']}" for t in terms
                            if t["definition_status"] == "missing"])
    if pending:
        result["status"] = "partial"
        result["uncertainty"].append(
            "Pending and conflicting terms are recorded rather than resolved by guessing; "
            "see pending.json.")
    if result["stats"]["definition_missing"]:
        result["uncertainty"].append(
            "Some attested pairs have no supplied definition; they are usable as term pairs "
            "but are marked definition_status=missing.")
    result["extraction_notes"] = notes
    result["summary"] = (
        f"Built {len(terms)} term row(s) from {len(rows)} attested row(s); "
        f"{result['stats']['duplicates_merged']} duplicate(s) merged, "
        f"{result['stats']['conflict_groups']} conflict group(s) and "
        f"{result['stats']['no_attested_target']} missing target(s) left pending.")
    result["change_records"] = [
        core.base_change("extract_terms", f"{len(rows)} rows"),
        core.base_change("merge_duplicates", f"{result['stats']['duplicates_merged']} merged"),
        core.base_change("flag_conflicts", f"{result['stats']['conflict_groups']} groups"),
    ]
    write_outputs(ctx, result, terms, pending, merged)
    return 0


TERM_FIELDS = ["term_id", "source_lang", "target_lang", "source_term", "target_term",
               "domain", "definition", "example", "forbidden_variants", "confidence",
               "source_locator", "evidence_ids", "status", "conflict_group",
               "conflict_targets", "definition_status", "notes"]


def write_outputs(ctx: dict, result: dict, terms: list[dict], pending: list[dict],
                  merged: list[dict]) -> None:
    out = ctx["out_dir"]
    paths = []
    if terms:
        cp = out / "terms.csv"
        core.write_csv(cp, terms, TERM_FIELDS)
        paths.append((cp, "terms_csv", "bilingual term database"))
        jp = out / "terms.json"
        core.jdump(jp, {"schema": "bilingual-terms/v1", "terms": terms})
        paths.append((jp, "terms_json", "bilingual term database"))
    if pending:
        pp = out / "pending.json"
        core.jdump(pp, {"schema": "bilingual-terms-pending/v1", "pending": pending})
        paths.append((pp, "pending", "missing targets and conflicts"))
    if result.get("sources"):
        sp = out / "sources.json"
        core.jdump(sp, {"schema": "bilingual-terms-sources/v1", "sources": result["sources"]})
        paths.append((sp, "sources", "input files and hashes"))
    if result.get("evidence"):
        ep = out / "evidence.json"
        core.jdump(ep, {"schema": "bilingual-terms-evidence/v1", "evidence": result["evidence"]})
        paths.append((ep, "evidence", "term-to-source evidence"))
    if result.get("changes"):
        chp = out / "changes.json"
        core.jdump(chp, {"schema": "bilingual-terms-changes/v1", "changes": result["changes"]})
        paths.append((chp, "changes", "dedup and conflict actions"))
    log = {
        "schema": "bilingual-terms-run-log/v1",
        "phases": [
            {"phase": "read", "sources": len(result.get("sources", []))},
            {"phase": "extract", "rows": result.get("stats", {}).get("input_rows", 0)},
            {"phase": "merge", "terms": len(terms)},
            {"phase": "flag", "pending": len(pending)},
        ],
        "challenge_id": CHALLENGE_ID,
    }
    lp = out / "run-log.json"
    core.jdump(lp, log)
    paths.append((lp, "run_log", "phase counts"))
    if terms:
        mp = out / "summary.md"
        lines = ["# Bilingual terminology database", "",
                 f"- Term rows: {len(terms)}",
                 f"- Input rows: {result['stats']['input_rows']}",
                 f"- Duplicates merged: {result['stats']['duplicates_merged']}",
                 f"- Conflict groups: {result['stats']['conflict_groups']}",
                 f"- Missing targets: {result['stats']['no_attested_target']}",
                 f"- Missing definitions: {result['stats']['definition_missing']}", "",
                 "| Id | Source | Target | Domain | Confidence | Status |",
                 "|---|---|---|---|---|---|"]
        for t in terms:
            lines.append(f"| {t['term_id']} | {t['source_term']} | {t['target_term'] or '—'} | "
                         f"{t['domain']} | {t['confidence']} | {t['status']} |")
        core.write_text(mp, "\n".join(lines))
        paths.append((mp, "summary", "database overview"))
    core.finalize(ctx, result, core.Artifacts(out), paths)


if __name__ == "__main__":
    raise SystemExit(main())
