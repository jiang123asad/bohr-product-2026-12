#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Evidence-to-section manuscript builder.

Reads ``/input/case.json`` (plus ``/input/task.md`` and any supplied material
files) and writes an editable Markdown manuscript in which every factual
sentence is traceable to a supplied material unit.  Nothing is invented: a
section without material becomes an explicit ``[AUTHOR INPUT NEEDED: ...]``
placeholder, and an unsupported citation becomes ``[CITATION NEEDED: <id>]``.

Outputs (under ``/app/output``):
  manuscript.md        editable draft with invisible source markers
  claim_ledger.csv     one row per manuscript sentence
  claim_ledger.json    same ledger, machine readable
  evidence_map.md      section -> material -> claim map
  material_index.csv   supplied materials, units and use
  result.json          contract-preserving result
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402

CHALLENGE_ID = "challenge-308a6fdc"
DEFAULT_SECTIONS = ["Abstract", "Introduction", "Methods", "Results", "Discussion", "Conclusion"]

SECTION_ALIASES = {
    "abstract": ["abstract", "summary", "摘要"],
    "introduction": ["introduction", "background", "引言", "背景", "前言"],
    "methods": ["methods", "method", "materials and methods", "methodology",
                "experimental", "方法", "材料与方法"],
    "results": ["results", "findings", "结果"],
    "discussion": ["discussion", "讨论"],
    "conclusion": ["conclusion", "conclusions", "结论"],
    "references": ["references", "bibliography", "参考文献"],
    "data availability": ["data availability", "数据可得性", "数据可用性"],
    "acknowledgements": ["acknowledgements", "acknowledgments", "致谢"],
}

TYPE_SIGNALS = {
    "result": [
        r"\b(?:we|the (?:study|experiment|assay|trial))\s+(?:found|observed|measured|recorded|detected|obtained)\b",
        r"\b(?:increased|decreased|declined|rose|fell|improved|reduced|recovered)\b",
        r"\b\d+(?:\.\d+)?\s?%", r"\bp\s*[<=>]\s*0?\.\d+", r"\b(?:table|figure|fig\.)\s*\d",
        r"(?:结果|发现|观察到|增加了|降低了|下降了|提高了)",
    ],
    "method": [
        r"\b(?:we|samples|participants|cells|mice|specimens)\s+(?:were|was|used|collected|prepared|incubated|measured)\b",
        r"\b(?:using|with|at|under)\s+(?:a|an|the)?\s*(?:temperature|pressure|concentration|flow|rate|dose)\b",
        r"\b(?:protocol|apparatus|instrument|assay|questionnaire|interview)\b",
        r"(?:方法|采用|使用|样品|参与者|实验组|对照组)",
    ],
    "background": [
        r"\b(?:previous|prior|earlier|recent)\s+(?:studies|work|research)\b",
        r"\b(?:is|are)\s+(?:known|recognized|reported|considered)\b",
        r"\b(?:however|although|despite)\b",
        r"(?:已有研究|文献|众所周知|然而|尽管)",
    ],
    "limitation": [
        r"\b(?:limitation|limited|cannot|did not|didn't|only|single|small sample|generali[sz]ab)\b",
        r"(?:局限|限制|不足|仅|单一|无法|未能)",
    ],
    "interpretation": [
        r"\b(?:suggest|indicate|imply|consistent with|may reflect|likely due to|interpret)\b",
        r"(?:表明|提示|说明|可能反映|解释)",
    ],
    "conclusion": [
        r"\b(?:in conclusion|we conclude|these results (?:show|demonstrate|indicate)|taken together)\b",
        r"(?:总之|综上|结论|本研究认为)",
    ],
    "reference_meta": [
        r"\bdoi\s*:", r"\bjournal\b", r"\bvol\.?\s*\d", r"\bpp?\.\s*\d",
        r"(?:期刊|卷|期|页码)",
    ],
}

SECTION_CUES = {
    "Introduction": {"background": 3, "reference_meta": 1, "interpretation": 0.5},
    "Methods": {"method": 4, "result": 0.2},
    "Results": {"result": 4, "method": 0.5},
    "Discussion": {"interpretation": 3, "limitation": 3, "conclusion": 1.5, "result": 1},
    "Conclusion": {"conclusion": 4, "interpretation": 1.5, "limitation": 1},
    "Abstract": {"background": 1, "method": 1, "result": 2, "conclusion": 2},
}

MATERIAL_TYPE_HINTS = {
    "result": ("result", "data", "measurement", "output", "figure", "table", "experiment"),
    "method": ("method", "protocol", "procedure", "design", "sample"),
    "background": ("background", "literature", "note", "review", "reference"),
    "limitation": ("limitation", "caveat", "constraint"),
    "conclusion": ("conclusion", "summary", "interpretation", "discussion"),
}


def compile_signals() -> dict[str, list[re.Pattern]]:
    return {k: [re.compile(p, re.IGNORECASE) for p in v] for k, v in TYPE_SIGNALS.items()}


SIGNALS = compile_signals()


def score_type(text: str) -> tuple[str, dict]:
    scores = {k: 0.0 for k in TYPE_SIGNALS}
    for kind, patterns in SIGNALS.items():
        for pat in patterns:
            if pat.search(text):
                scores[kind] += 1.0
    if not any(scores.values()):
        return "unknown", scores
    # A numeric result outranks a method mention of the same sentence.
    order = ["result", "limitation", "conclusion", "interpretation", "method",
             "background", "reference_meta"]
    best = max(order, key=lambda k: (scores[k], -order.index(k)))
    return best, scores


def canonical_section(name: str) -> str:
    low = core.norm_ws(name).lower()
    for canon, aliases in SECTION_ALIASES.items():
        if any(alias in low for alias in aliases):
            return canon.title() if canon not in ("data availability",) else "Data Availability"
    return core.norm_ws(name).title()


def collect_section_specs(case: dict, task_text: str) -> list[dict]:
    raw = None
    for key in ("sections", "manuscript_sections", "structure", "template",
                "required_sections", "section_plan", "outline"):
        val = case.get(key)
        if val:
            raw = val
            break
    if raw is None:
        for node in core._walk_dicts(case):
            for key in ("sections", "required_sections", "section_plan"):
                if isinstance(node.get(key), list) and node[key]:
                    raw = node[key]
                    break
            if raw:
                break
    specs: list[dict] = []
    if isinstance(raw, dict):
        for name, val in raw.items():
            spec = {"name": str(name), "word_limit": None, "required": True, "notes": ""}
            if isinstance(val, dict):
                spec["word_limit"] = val.get("word_limit") or val.get("max_words") or val.get("limit")
                spec["required"] = bool(val.get("required", True))
                spec["notes"] = str(val.get("notes", ""))
            elif isinstance(val, (int, float)):
                spec["word_limit"] = int(val)
            elif isinstance(val, str):
                spec["notes"] = val
            specs.append(spec)
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, str):
                specs.append({"name": item, "word_limit": None, "required": True, "notes": ""})
            elif isinstance(item, dict):
                name = item.get("name") or item.get("title") or item.get("section") or item.get("heading")
                if not name:
                    continue
                specs.append({
                    "name": str(name),
                    "word_limit": item.get("word_limit") or item.get("max_words") or item.get("limit"),
                    "required": bool(item.get("required", True)),
                    "notes": str(item.get("notes") or item.get("instruction") or ""),
                })
    # task.md may name required sections even when case.json does not.
    if not specs and task_text:
        for canon, aliases in SECTION_ALIASES.items():
            if canon in ("references", "acknowledgements"):
                continue
            if any(re.search(r"\b" + re.escape(a) + r"\b", task_text, re.IGNORECASE)
                   for a in aliases if a.isascii()):
                specs.append({"name": canon.title(), "word_limit": None,
                              "required": True, "notes": "named in task.md"})
    if not specs:
        specs = [{"name": s, "word_limit": None, "required": s != "References",
                  "notes": "default IMRaD structure"} for s in DEFAULT_SECTIONS]
    # normalise and de-duplicate
    out, seen = [], set()
    for spec in specs:
        canon = canonical_section(spec["name"])
        if canon.lower() in seen:
            continue
        seen.add(canon.lower())
        spec["name"] = canon
        if spec.get("word_limit") in ("", 0):
            spec["word_limit"] = None
        out.append(spec)
    return out


def parse_total_word_limit(case: dict, task_text: str) -> int | None:
    for key in ("word_limit", "max_words", "target_words", "length"):
        val = case.get(key)
        if isinstance(val, int):
            return val
        if isinstance(val, str):
            m = re.search(r"\d[\d,]*", val)
            if m:
                return int(m.group(0).replace(",", ""))
    m = re.search(r"(\d[\d,]*)\s*(?:words|词|字)", task_text or "", re.IGNORECASE)
    return int(m.group(1).replace(",", "")) if m else None


def material_text(item: dict) -> str:
    for key in ("text", "content", "body", "excerpt", "quote", "passage", "notes"):
        val = item.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def collect_materials(case: dict, docs: list[core.Doc]) -> tuple[list[dict], list[str]]:
    """Return material records and a list of missing/duplicate notes."""
    notes: list[str] = []
    items: list[dict] = []
    explicit = []
    for key in ("materials", "research_materials", "source_materials", "evidence",
                "inputs", "data", "observations", "experiments", "records"):
        val = case.get(key)
        if isinstance(val, list) and val:
            if any(isinstance(x, dict) and (material_text(x) or x.get("path") or x.get("file")) for x in val):
                explicit = val
                break
        elif isinstance(val, dict) and val:
            if any(isinstance(x, dict) and (material_text(x) or x.get("path") or x.get("file"))
                   for x in val.values()):
                explicit = [dict(v, id=v.get("id", k)) if isinstance(v, dict) else v
                            for k, v in val.items()]
                break
    declared_empty = any(isinstance(case.get(k), (list, dict)) and not case.get(k)
                         for k in ("materials", "research_materials", "source_materials"))
    if not explicit:
        for node in core._walk_dicts(case):
            for key in ("materials", "research_materials", "source_materials"):
                val = node.get(key)
                if isinstance(val, list) and val and any(
                        isinstance(x, dict) and (material_text(x) or x.get("path")) for x in val):
                    explicit = val
                    break
            if explicit:
                break
    if explicit:
        for i, item in enumerate(explicit, 1):
            if not isinstance(item, dict):
                continue
            text = material_text(item)
            path = None
            for k in ("path", "file", "filename"):
                if item.get(k):
                    path = str(item[k])
                    break
            if not text and path:
                for doc in docs:
                    if doc.path and Path(doc.path).name == Path(path).name:
                        text = doc.text
                        break
            if not text:
                notes.append(f"material {item.get('id') or i} has no readable text")
                continue
            items.append({
                "id": str(item.get("id") or item.get("material_id") or f"M{i:02d}"),
                "title": str(item.get("title") or item.get("name") or item.get("label") or f"Material {i}"),
                "text": text,
                "type": str(item.get("type") or item.get("kind") or "").lower(),
                "section": str(item.get("section") or item.get("target_section") or ""),
                "citation": item.get("citation") or "",
                "authors": item.get("authors") or item.get("author") or "",
                "year": item.get("year") or "",
                "doi": item.get("doi") or "",
                "journal": item.get("journal") or item.get("venue") or "",
                "requires_citation": bool(item.get("requires_citation", False)),
                "path": path,
                "locator_prefix": str(item.get("locator") or item.get("id") or f"M{i:02d}"),
            })
    if not items and not declared_empty:
        for doc in docs:
            if not doc.text.strip() or doc.kind == "json":
                continue
            items.append({
                "id": doc.doc_id, "title": doc.name, "text": doc.text,
                "type": _type_from_name(doc.name), "section": "", "citation": "",
                "authors": "", "year": "", "doi": "", "journal": "",
                "requires_citation": False, "path": doc.path,
                "locator_prefix": doc.doc_id,
            })
    # duplicate text: keep the first, list the rest
    seen, unique = {}, []
    for item in items:
        key = core.sha256_bytes(core.norm_ws(item["text"]).encode("utf-8"))
        if key in seen:
            notes.append(f"duplicate material text: {item['id']} duplicates {seen[key]}")
            continue
        seen[key] = item["id"]
        unique.append(item)
    return unique, notes


def _type_from_name(name: str) -> str:
    low = name.lower()
    for kind, hints in MATERIAL_TYPE_HINTS.items():
        if any(h in low for h in hints):
            return kind
    return ""


def material_units(materials: list[dict]) -> list[dict]:
    units = []
    for mat in materials:
        paragraphs = core.split_paragraphs(mat["text"])
        for p_idx, para in enumerate(paragraphs, 1):
            for s_idx, (_, _, sent) in enumerate(core.split_sentences(para), 1):
                if len(sent.strip()) < 3:
                    continue
                kind, scores = score_type(sent)
                if not kind or kind == "unknown":
                    kind = mat["type"] if mat["type"] in TYPE_SIGNALS else "background"
                units.append({
                    "uid": f"{mat['id']}:P{p_idx:02d}:S{s_idx:02d}",
                    "material_id": mat["id"],
                    "paragraph": p_idx,
                    "sentence": s_idx,
                    "locator": f"{mat['locator_prefix']}¶{p_idx}§{s_idx}",
                    "text": sent,
                    "type": kind,
                    "score": scores,
                    "material": mat,
                })
    return units


def assignment_scores(unit: dict, section: str) -> float:
    cues = SECTION_CUES.get(section, {})
    score = cues.get(unit["type"], 0.0)
    text = unit["text"].lower()
    name = section.lower()
    if name in ("methods", "method") and re.search(r"\b(?:we|samples?|participants?|measured|incubat|assay)\b", text):
        score += 1.0
    if name in ("results", "result") and re.search(r"\d", text):
        score += 1.0
    if name in ("discussion",) and re.search(r"\b(?:may|suggest|indicate|consistent|limitation)\b", text):
        score += 1.0
    if name in ("introduction", "background") and re.search(r"\b(?:previous|reported|known|however)\b", text):
        score += 1.0
    if name == "conclusion" and re.search(r"\b(?:conclude|indicate|suggest|therefore)\b", text):
        score += 1.0
    if unit["material"].get("section"):
        target = canonical_section(unit["material"]["section"]).lower()
        if target == name:
            score += 8.0
    return score


def assign_units(units: list[dict], sections: list[dict]) -> dict[str, list[dict]]:
    names = [s["name"] for s in sections]
    buckets: dict[str, list[dict]] = {n: [] for n in names}
    by_name = {n.lower(): n for n in names}
    for unit in units:
        explicit = unit["material"].get("section")
        if explicit and canonical_section(explicit).lower() in by_name:
            buckets[by_name[canonical_section(explicit).lower()]].append(unit)
            continue
        best, best_score = None, -1.0
        for name in names:
            if name == "Abstract":
                continue
            s = assignment_scores(unit, name)
            if s > best_score:
                best, best_score = name, s
        if best is None or best_score <= 0:
            best = "Discussion" if "Discussion" in buckets else names[-1]
        buckets[best].append(unit)
    # Abstract: one background, one method, up to two results, one conclusion
    if "Abstract" in buckets:
        picks = []
        for kind in ("background", "method"):
            for unit in units:
                if unit["type"] == kind and unit not in picks:
                    picks.append(unit)
                    break
        results = [u for u in units if u["type"] == "result"][:2]
        picks.extend(results)
        for unit in units:
            if unit["type"] in ("conclusion", "interpretation") and unit not in picks:
                picks.append(unit)
                break
        buckets["Abstract"] = picks
    # keep original material order inside each section
    for name in buckets:
        buckets[name].sort(key=lambda u: (u["material_id"], u["uid"]))
    return buckets


def format_citation(mat: dict) -> str | None:
    if mat.get("citation"):
        return str(mat["citation"]).strip()
    authors = core.norm_ws(str(mat.get("authors") or ""))
    year = str(mat.get("year") or "").strip()
    if authors and year:
        first = re.split(r"\s*(?:,|;| and | & )\s*", authors)[0]
        etal = " et al." if re.search(r"[,;]| and | & ", authors) else ""
        return f"({first}{etal}, {year})"
    if mat.get("doi"):
        return f"(doi:{mat['doi']})"
    return None


def needs_citation(unit: dict) -> bool:
    mat = unit["material"]
    if re.search(r"\(\d{4}[a-z]?\)|\b(?:19|20)\d{2}\b", unit["text"]):
        return False  # the sentence already names its year
    if mat.get("requires_citation"):
        return True
    if mat.get("type") == "reference":
        return True
    return bool(re.search(
        r"\b(?:previous|prior|reported|shown|demonstrated|literature|studies|study by)\b",
        unit["text"], re.IGNORECASE))


def build_manuscript(buckets: dict[str, list[dict]], sections: list[dict],
                     case: dict, trace: str = "comment") -> tuple[str, list[dict]]:
    """Compose Markdown; return text and a per-sentence plan."""
    title = str(case.get("title") or case.get("study_title") or "").strip()
    plan: list[dict] = []
    parts: list[str] = []
    claim_no = 0
    if title:
        parts.append(f"# {title}\n")
        plan.append({"section": "Title", "paragraph": 0, "sentence": 1,
                     "text": title, "type": "author_decision", "source": None,
                     "status": "author_decision", "note": "title supplied by the case"})
    abstract_labels = {"background": "Background", "method": "Methods",
                       "result": "Results", "conclusion": "Conclusions",
                       "interpretation": "Conclusions"}
    for sec in sections:
        name = sec["name"]
        units = buckets.get(name, [])
        parts.append(f"## {name}\n")
        if not units:
            placeholder = f"[AUTHOR INPUT NEEDED: no supplied material for the {name} section]"
            parts.append(placeholder + "\n")
            plan.append({"section": name, "paragraph": 1, "sentence": 1,
                         "text": placeholder, "type": "unknown", "source": None,
                         "status": "unknown", "note": "no material assigned"})
            continue
        paragraph_no = 0
        buffer = []
        last_type = None
        for unit in units:
            cite = ""
            if needs_citation(unit):
                cite = format_citation(unit["material"]) or f"[CITATION NEEDED: {unit['material_id']}]"
                if cite:
                    cite = " " + cite
            sentence = unit["text"].rstrip()
            if name == "Abstract" and unit["type"] in abstract_labels:
                sentence = abstract_labels[unit["type"]] + ": " + sentence
            marker = ""
            if trace == "comment":
                marker = f" <!-- src:{unit['uid']} -->"
            elif trace == "bracket":
                marker = f" [{unit['uid']}]"
            block = sentence + cite + marker
            # paragraph break when the material or the rhetorical type changes
            if buffer and (unit["type"] != last_type or len(buffer) >= 4):
                paragraph_no += 1
                parts.append(" ".join(buffer) + "\n")
                buffer = []
            buffer.append(block)
            last_type = unit["type"]
            claim_no += 1
            plan.append({
                "section": name, "paragraph": paragraph_no + 1,
                "sentence": len(buffer), "text": sentence + cite,
                "type": unit["type"], "source": unit, "status": "supported",
                "note": "",
            })
        if buffer:
            paragraph_no += 1
            parts.append(" ".join(buffer) + "\n")
        # paragraph numbers in plan are relative; normalise after composition
    text = "\n".join(parts).strip() + "\n"
    return text, plan


def recompute_plan_from_text(text: str, units_by_uid: dict[str, dict],
                             materials: list[dict]) -> list[dict]:
    """Parse a (possibly agent-edited) manuscript and map each sentence."""
    plan = []
    section = "Title"
    para_no = 0
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            if len(m.group(1)) == 1:
                section = "Title"
            else:
                section = canonical_section(m.group(2))
            para_no = 0
            continue
        para_no += 1
        for k, (_, _, sent) in enumerate(core.split_sentences(line), 1):
            marker = re.search(r"<!--\s*src:([^\s]+)\s*-->", sent)
            source = None
            clean = re.sub(r"<!--\s*src:[^\s]+\s*-->", "", sent).strip()
            if marker and marker.group(1) in units_by_uid:
                source = units_by_uid[marker.group(1)]
            if source is None:
                source = match_unit(clean, units_by_uid.values())
            if source:
                status = "supported"
                ctype = source["type"]
            elif re.search(r"\[AUTHOR INPUT NEEDED", clean):
                status, ctype = "unknown", "unknown"
            elif clean.startswith("#"):
                status, ctype = "author_decision", "author_decision"
            else:
                status, ctype = "unsupported", "unknown"
            plan.append({"section": section, "paragraph": para_no, "sentence": k,
                         "text": clean, "type": ctype, "source": source,
                         "status": status, "note": ""})
    return plan


def match_unit(sentence: str, units) -> dict | None:
    best, best_score = None, 0.0
    for unit in units:
        score = core.similarity(sentence, unit["text"])
        if score > best_score:
            best, best_score = unit, score
    return best if best_score >= 0.72 else None


def claim_rows(text: str, units_by_uid: dict[str, dict], materials: list[dict],
               sections: list[dict]) -> list[dict]:
    plan = recompute_plan_from_text(text, units_by_uid, materials)
    rows = []
    for i, item in enumerate(plan, 1):
        source = item["source"]
        ctype = item["type"]
        if item["section"] == "Title":
            ctype = "author_decision"
        mat = source["material"] if source else None
        rows.append({
            "claim_id": f"C{i:04d}",
            "section": item["section"],
            "paragraph": item["paragraph"],
            "sentence": item["sentence"],
            "manuscript_locator": f"{item['section']}|p{item['paragraph']}|s{item['sentence']}",
            "claim_text": item["text"],
            "claim_type": ctype,
            "source_type": ("material" if mat else
                            "author_decision" if item["status"] == "author_decision" else "unknown"),
            "source_id": mat["id"] if mat else "",
            "source_locator": source["locator"] if source else "",
            "source_quote": source["text"] if source else "",
            "support_status": item["status"],
            "confidence": 0.95 if source else (0.5 if item["status"] == "author_decision" else 0.0),
            "notes": item["note"],
        })
    return rows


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
    ctx["docs"] = docs
    materials, mat_notes = collect_materials(case, docs)
    sections = collect_section_specs(case, ctx["task_text"])
    total_limit = parse_total_word_limit(case, ctx["task_text"])

    result = core.new_result(case, CHALLENGE_ID, case_id, status="ok")
    result["materials"] = [{"id": m["id"], "title": m["title"], "type": m["type"],
                            "path": m["path"], "has_citation": bool(format_citation(m)),
                            "locator_prefix": m["locator_prefix"]} for m in materials]
    result["sections"] = sections
    result["claim_ledger"] = []
    result["claim_counts"] = {}
    result["coverage"] = {}
    result["number_check"] = {}
    result["citation_check"] = {}
    result["missing"] = []
    result["uncertainty"] = []

    if not materials:
        result["status"] = "empty"
        result["summary"] = "No readable research material was supplied; no manuscript was generated."
        result["missing"] = ["materials"]
        path_list = write_artifacts(ctx, result, materials, sections, "", [], [])
        core.finalize(ctx, result, core.Artifacts(out), path_list)
        return 0

    units = material_units(materials)
    units_by_uid = {u["uid"]: u for u in units}
    buckets = assign_units(units, sections)

    edited_path = Path(args.edits) if args.edits else None
    if edited_path and edited_path.exists() and edited_path.read_text(encoding="utf-8-sig").strip():
        manuscript = edited_path.read_text(encoding="utf-8-sig")
        trace_mode = f"agent_edit:{edited_path.name}"
    else:
        trace_mode = "comment"
        manuscript, _ = build_manuscript(buckets, sections, case, trace=trace_mode)
        baseline_path = ctx["work_dir"] / "manuscript_baseline.md"
        baseline_path.parent.mkdir(parents=True, exist_ok=True)
        core.write_text(baseline_path, manuscript)

    rows = claim_rows(manuscript, units_by_uid, materials, sections)
    result["claim_ledger"] = rows
    status_counts = Counter(r["support_status"] for r in rows)
    result["claim_counts"] = dict(sorted(status_counts.items()))
    used_uids = {r["source_locator"].replace("¶", ":P").replace("§", ":S")
                 for r in rows if r["source_locator"]}
    used_material_ids = {r["source_id"] for r in rows if r["source_id"]}
    covered_sections = [s["name"] for s in sections
                        if any(r["section"] == s["name"] and r["support_status"] != "unknown"
                               for r in rows)]
    missing = []
    for sec in sections:
        if sec["name"] not in covered_sections and sec.get("required", True):
            missing.append(f"section:{sec['name']} has no supported sentence")
    for r in rows:
        if r["support_status"] == "unsupported":
            missing.append(f"{r['claim_id']} unsupported: {core.truncate(r['claim_text'], 90)}")
    missing.extend(mat_notes)
    result["missing"] = missing

    # numeric fidelity: manuscript numbers must come from materials
    mat_numbers = Counter()
    for m in materials:
        mat_numbers.update(core.extract_numbers(m["text"]))
    man_numbers = Counter(core.extract_numbers(manuscript))
    # A duplicated number is not a new fact; only a value absent from every
    # material is unsupported.
    extra_numbers = sorted(set(man_numbers) - set(mat_numbers))
    result["number_check"] = {
        "ok": not extra_numbers,
        "materials_numbers": sum(mat_numbers.values()),
        "manuscript_numbers": sum(man_numbers.values()),
        "unsupported_numbers": extra_numbers,
        "note": "Every number in the manuscript must occur verbatim in a supplied material.",
    }

    # citation fidelity: no bibliography entry may be invented
    supplied_cites = {format_citation(m) for m in materials if format_citation(m)}
    manuscript_cites = core.extract_citations(manuscript)
    unresolved = [c for c in manuscript_cites
                  if c not in supplied_cites and "CITATION NEEDED" in c]
    result["citation_check"] = {
        "ok": not unresolved,
        "supplied": sorted(supplied_cites),
        "in_manuscript": manuscript_cites,
        "unresolved_placeholders": unresolved,
        "note": "Only citation strings supplied with the materials are emitted; "
                "missing metadata becomes an explicit placeholder.",
    }

    result["coverage"] = {
        "materials": len(materials),
        "units": len(units),
        "units_supported": sum(1 for r in rows if r["support_status"] == "supported"),
        "materials_used": len(used_material_ids),
        "material_use_ratio": round(len(used_material_ids) / len(materials), 4) if materials else 0,
        "sections_required": sum(1 for s in sections if s.get("required", True)),
        "sections_covered": len(covered_sections),
        "unused_material_ids": sorted({m["id"] for m in materials} - used_material_ids),
    }
    metrics = core.length_metrics(manuscript)
    result["length"] = metrics
    result["word_limit"] = total_limit
    if total_limit and metrics["words_or_cjk"] > total_limit:
        result["uncertainty"].append(
            f"Manuscript length {metrics['words_or_cjk']} exceeds the requested limit {total_limit}; "
            "factual sentences were not deleted to meet the limit.")
    if not case.get("references") and not any(m.get("doi") or m.get("authors") for m in materials):
        result["uncertainty"].append(
            "No reference metadata was supplied; the manuscript contains no citation strings "
            "and marks citation-requiring sentences explicitly.")
    result["uncertainty"].append(
        "Section assignment is a deterministic cue-based baseline; an agent may reorganise "
        "sentences, but may not add facts or citations that are absent from the materials.")

    if extra_numbers:
        result["status"] = "partial"
    elif any(r["support_status"] == "unsupported" for r in rows):
        result["status"] = "partial"
    elif missing:
        result["status"] = "partial"
    else:
        result["status"] = "ok"
    result["summary"] = (
        f"Built a {len(sections)}-section manuscript from {len(materials)} supplied materials "
        f"({len(units)} units); {result['claim_counts'].get('supported', 0)} sentences trace to a "
        f"material, {result['claim_counts'].get('author_decision', 0)} are author decisions, "
        f"{result['claim_counts'].get('unknown', 0)} are explicit gaps."
    )

    result["evidence_log"] = [
        {"claim": r["claim_text"], "source": r["source_id"] or "author_decision",
         "locator": r["source_locator"] or r["manuscript_locator"],
         "support": r["support_status"]}
        for r in rows if r["source_id"]
    ][:500]
    result["change_records"] = [
        core.base_change("discover_inputs", f"{len(docs)} documents, {len(materials)} materials"),
        core.base_change("assign_units", f"{len(units)} units -> {len(sections)} sections"),
        core.base_change("compose_manuscript", trace_mode),
        core.base_change("build_claim_ledger", f"{len(rows)} claims"),
    ]
    path_list = write_artifacts(ctx, result, materials, sections, manuscript, rows, units)
    result["manuscript"] = manuscript
    result["main_result"] = manuscript
    result["validation"] = self_check(result)
    core.finalize(ctx, result, core.Artifacts(out), path_list)
    return 0


def write_artifacts(ctx: dict, result: dict, materials: list[dict], sections: list[dict],
                    manuscript: str, rows: list[dict], units: list[dict]) -> list[tuple[str, str, str]]:
    out = ctx["out_dir"]
    paths = []
    if manuscript:
        mp = out / "manuscript.md"
        core.write_text(mp, manuscript)
        paths.append((mp, "manuscript", "editable Markdown draft"))
    if rows:
        lp = out / "claim_ledger.csv"
        fields = ["claim_id", "section", "paragraph", "sentence", "manuscript_locator",
                  "claim_text", "claim_type", "source_type", "source_id", "source_locator",
                  "source_quote", "support_status", "confidence", "notes"]
        core.write_csv(lp, rows, fields)
        paths.append((lp, "claim_ledger", "one row per manuscript sentence"))
        jp = out / "claim_ledger.json"
        core.jdump(jp, {"schema": "claim-ledger/v1", "claims": rows})
        paths.append((jp, "claim_ledger_json", "machine-readable claim ledger"))
    # material index
    used = {r["source_id"] for r in rows if r["source_id"]}
    mi = out / "material_index.csv"
    core.write_csv(mi, [{
        "material_id": m["id"], "title": m["title"], "type": m["type"],
        "path": m["path"] or "inline", "citation": format_citation(m) or "",
        "locator_prefix": m["locator_prefix"], "units": sum(1 for u in units if u["material_id"] == m["id"]),
        "used": "yes" if m["id"] in used else "no",
    } for m in materials], ["material_id", "title", "type", "path", "citation",
                            "locator_prefix", "units", "used"])
    paths.append((mi, "material_index", "supplied materials and use"))
    # evidence map
    lines = ["# Evidence-to-section map", "",
             "SYNTHETIC EXAMPLE ONLY when produced by `selftest.py`; a formal run uses the case materials.", "",
             "| Section | Material ids | Claims | Supported | Gaps |", "|---|---|---|---|---|"]
    for sec in sections:
        sec_rows = [r for r in rows if r["section"] == sec["name"]]
        mids = sorted({r["source_id"] for r in sec_rows if r["source_id"]})
        lines.append(f"| {sec['name']} | {', '.join(mids) or '—'} | {len(sec_rows)} | "
                     f"{sum(1 for r in sec_rows if r['support_status'] == 'supported')} | "
                     f"{sum(1 for r in sec_rows if r['support_status'] != 'supported')} |")
    lines += ["", "## Material index", "",
              "| Id | Title | Type | Units | Locator prefix |", "|---|---|---|---|---|"]
    for m in materials:
        lines.append(f"| {m['id']} | {m['title']} | {m['type'] or 'untyped'} | "
                     f"{sum(1 for u in units if u['material_id'] == m['id'])} | {m['locator_prefix']} |")
    lines += ["", "Every supported sentence in `claim_ledger.csv` carries the material id and the "
              "paragraph/sentence locator. `unknown` rows are explicit gaps, not inferred content."]
    ep = out / "evidence_map.md"
    core.write_text(ep, "\n".join(lines))
    paths.append((ep, "evidence_map", "section-to-material traceability"))
    return [(str(path), kind, note) for path, kind, note in paths]


def self_check(result: dict) -> dict:
    errors, warnings = [], []
    rows = result.get("claim_ledger", [])
    if result.get("status") != "empty" and not rows:
        errors.append("non-empty run produced no claim rows")
    bad = [r["claim_id"] for r in rows if r["support_status"] not in
           ("supported", "author_decision", "unknown", "unsupported")]
    if bad:
        errors.append(f"invalid support_status: {bad[:5]}")
    if result.get("number_check", {}).get("unsupported_numbers"):
        warnings.append("manuscript contains numbers not found in materials")
    return {"ok": not errors, "errors": errors, "warnings": warnings}


if __name__ == "__main__":
    raise SystemExit(main())
