#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Source-aligned bilingual translation Skill.

Stage 1 (prepare) extracts the source into stable sentence/paragraph segments,
builds a glossary and a translation worksheet.  The agent translates into
``/app/work/translations.json``.  Stage 2 (finalize) merges the translations,
checks coverage, terminology consistency, numbers, units, equations, citations,
negation and claim strength, and writes a bilingual artifact.

The script never machine-translates and never paraphrases silently.  If no
translation file exists, the result is an honest ``partial`` worksheet with
every segment marked untranslated.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reading_common as rc  # noqa: E402

CHALLENGE_ID = "product-arena-01-5a9928c1"
VERSION = "1.0.0"

HEADING_NAMES = {"abstract", "summary", "introduction", "background", "methods", "method",
                 "materials and methods", "results", "discussion", "conclusions", "conclusion",
                 "references", "bibliography", "acknowledgements", "acknowledgments", "appendix",
                 "摘要", "引言", "方法", "结果", "讨论", "结论", "参考文献"}
NUMBER_RE = re.compile(r"(?<![\w.])[-+\u2212]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?(?:\s*[×x]\s*10\^?\{?[-+]?\d+\}?)?")
UNIT_RE = re.compile(r"\d+(?:\.\d+)?\s*(%|\u00b0C|mg/L|mg/mL|\u00b5g/mL|\u03bcg/mL|mg|kg|\u00b5g|\u03bcg|ng|mL|L|mM|\u00b5M|\u03bcM|nM|mol|mmol|\u00b5mol|\u03bcmol|nm|mm|cm|km|m|min|ms|s|h|Hz|kHz|MHz|mV|kV|V|mA|A|kPa|MPa|Pa|kDa|Da|K|C|%)(?![A-Za-z])")
CITATION_RE = re.compile(r"\[\d+(?:\s*[-,–]\s*\d+)*\]|\([A-Z][A-Za-z\u00c0-\u024f\-]+(?:\s+(?:et al\.|and|&)\s+[A-Z]?[A-Za-z\u00c0-\u024f\-]*)?,?\s+(?:19|20)\d{2}[a-z]?\)")
EQUATION_RE = re.compile(r"\b[A-Za-z]\s*=\s*[-+]?\d+(?:\.\d+)?(?:\s*[*/+\-]\s*\d+(?:\.\d+)?)*")
DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b|\bhttps?://\S+")
STOP = set("""the a an and or of to in for on with by from as at is are was were be been being this that these those we our it its their they them than then which who whom whose not no can could may might will would should shall have has had do does did into within between among during using used use shown show reported report study studies results result method methods table figure fig data group groups value values mean higher lower increase decrease compared comparison significant observed""".split())

HEDGES_EN = ["may", "might", "could", "suggest", "suggests", "suggested", "appear", "appears", "likely", "possibly",
             "potential", "potentially", "associated with", "correlated", "correlation", "trend toward", "not necessarily", "remains unclear",
             "further studies", "we speculate", "consistent with", "appears to"]
HEDGES_ZH = ["可能", "或许", "也许", "提示", "疑似", "倾向于", "相关", "有关", "尚不清楚", "尚不明确", "有待", "推测",
             "可能表明", "或可", "未必", "不一定", "未见显著", "无显著"]
STRONG_EN = ["demonstrate", "demonstrates", "prove", "proves", "establish", "establishes", "confirm", "confirms",
             "causes", "caused", "leads to", "led to", "shows that", "significant increase", "significant decrease",
             "significantly increased", "significantly reduced", "must", "always", "never"]
STRONG_ZH = ["证明", "证实", "确立", "确认", "导致", "引起", "显著增加", "显著降低", "显著升高", "必须", "总是", "从不", "毫无疑问"]
NEG_EN = ["not", "no", "none", "never", "neither", "nor", "without", "failed to", "did not"]
NEG_ZH = ["不", "无", "未", "没有", "非", "并非", "不能", "未见", "缺乏"]
CLAIM_RE = re.compile(r"\b(?:may|might|could|suggest\w*|appear\w*|likely|possibly|potential\w*|associated with|correlat\w*|demonstrat\w*|prove\w*|confirm\w*|establish\w*|significant\w*|increase\w*|decrease\w*|reduce\w*|cause\w*|lead\w* to|no significant|not significant)\b", re.I)
NEG_SCOPE_RE = re.compile(r"\b(?:no|not|none|never|neither|nor|without)\b", re.I)


# ------------------------------------------------------------------ extraction
def collect_sources(case, input_dir):
    root = Path(input_dir)
    paths, seen = [], set()

    def add(v):
        if isinstance(v, str):
            if Path(v).suffix.lower() in rc.PDF_EXTS | {".txt", ".md"}:
                p = Path(v)
                if not p.is_absolute():
                    p = root / v
                if not p.exists():
                    hits = [x for x in rc.find_files(root, rc.PDF_EXTS | {".txt", ".md"}) if x.name == Path(v).name]
                    p = hits[0] if hits else p
                if p.exists() and str(p) not in seen:
                    seen.add(str(p)); paths.append(p)
        elif isinstance(v, dict):
            for k in ("path", "file", "pdf", "document", "source"):
                if isinstance(v.get(k), str):
                    add(v[k]); break
        elif isinstance(v, list):
            for x in v:
                add(x)

    for key in ("pdf", "document", "documents", "paper", "source", "sources", "files", "materials", "inputs"):
        if key in case:
            add(case[key])
    if not paths:
        paths = [p for p in rc.find_files(root, rc.PDF_EXTS) if p.suffix.lower() == ".pdf"]
    if not paths:
        paths = [p for p in rc.find_files(root, {".txt", ".md"})
                 if p.name.lower() not in ("task.md", "readme.md", "submission.md")]
    return paths


def virtual_text(case):
    for key in ("text", "source_text", "content", "full_text", "extracted_text"):
        v = case.get(key)
        if isinstance(v, str) and len(v.strip()) > 20:
            return v, f"case.json:{key}"
    return None, None


def extract_blocks(case, input_dir):
    """Return [{text, page, bbox, section}] in reading order."""
    docs = []
    for path in collect_sources(case, input_dir):
        if path.suffix.lower() == ".pdf":
            pdf = rc.extract_pdf(path)
            body = rc.body_font_size(pdf.pages)
            for page in pdf.pages:
                blocks = [b for b in page.blocks if b.kind == "text" and b.bbox]
                # simple furniture filter: repeated short header/footer
                kept = []
                for b in blocks:
                    if b.bbox and (b.bbox[3] < 0.075 * page.height or b.bbox[1] > 0.93 * page.height):
                        txt = rc.norm_ws(b.text)
                        if len(txt) < 120 or re.match(r"^\d+$", txt):
                            continue
                    kept.append(b)
                for b in rc.order_blocks(kept, page.width, page.height):
                    docs.append({"text": rc.norm_ws(b.text), "page": page.number, "bbox": rc.bbox_round(b.bbox),
                                 "section": None, "source": str(path), "kind": "pdf"})
        else:
            txt = rc.read_text(path)
            paras = rc.split_paragraphs(txt)
            if len(paras) <= 1 and len([ln for ln in txt.splitlines() if ln.strip()]) > 1:
                paras = [(0, len(ln), ln.strip()) for ln in txt.splitlines() if ln.strip()]
            for _, _, para in paras:
                docs.append({"text": rc.norm_ws(para), "page": 1, "bbox": None, "section": None,
                             "source": str(path), "kind": "text"})
    if not docs:
        txt, src = virtual_text(case)
        if txt:
            paras = rc.split_paragraphs(txt)
            if len(paras) <= 1 and len([ln for ln in txt.splitlines() if ln.strip()]) > 1:
                paras = [(0, len(ln), ln.strip()) for ln in txt.splitlines() if ln.strip()]
            for para in paras:
                docs.append({"text": rc.norm_ws(para[2]), "page": 1, "bbox": None, "section": None,
                             "source": src, "kind": "provided_text"})
    return docs


def detect_language(text):
    text = text or ""
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    letters = sum(1 for ch in text if ch.isalpha())
    if cjk >= 20 and cjk / max(1, letters + cjk) > 0.2:
        return "zh"
    return "en"


def target_language(case, task, source_lang):
    for key in ("target_language", "target", "language", "translate_to", "output_language"):
        v = case.get(key)
        if isinstance(v, str):
            low = v.lower()
            if low in ("zh", "chinese", "中文", "汉语", "zh-cn"):
                return "zh"
            if low in ("en", "english", "英文", "英语"):
                return "en"
    m = re.search(r"(?:翻译|译)(?:为|成|至)?\s*(中文|汉语|英文|英语|Chinese|English)", task or "", re.I)
    if m:
        v = m.group(1).lower()
        return "zh" if v in ("中文", "汉语", "chinese") else "en"
    if re.search(r"translate\s+(?:in)?to\s+(Chinese|English)", task or "", re.I):
        return "zh" if "chinese" in task.lower() else "en"
    return "zh" if source_lang == "en" else "en"


# -------------------------------------------------------------------- segments
def build_segments(blocks, source_lang):
    segments = []
    sec = None
    in_refs = False
    for blk in blocks:
        text = blk["text"]
        if not text:
            continue
        low = text.lower().strip(":.")
        numbered = re.match(r"^\d+(?:\.\d+){0,3}\.?\s+(.+)$", text)
        if numbered and len(text) <= 120 and sum(ch.isdigit() for ch in text) <= 4:
            low = numbered.group(1).lower().strip(":.")
        if low in HEADING_NAMES and len(text) <= 120:
            sec = text
            in_refs = low in ("references", "bibliography", "参考文献")
            segments.append({
                "id": f"h{len(segments) + 1:04d}", "type": "heading", "text": text,
                "translatable": True, "page": blk["page"], "bbox": blk["bbox"], "section": sec,
                "source": blk["source"], "char_span": None, "sentence_index": None,
            })
            continue
        # captions become their own segment(s)
        m = re.match(r"^(Figure|Fig\.?|Table|Scheme)\s*[A-Za-z]?\d+", text, re.I)
        if m:
            for j, (a, b, sent) in enumerate(rc.split_sentences(text)):
                segments.append({
                    "id": f"c{len(segments) + 1:04d}", "type": "caption", "text": sent,
                    "translatable": True, "page": blk["page"], "bbox": blk["bbox"], "section": sec,
                    "source": blk["source"], "char_span": [a, b], "sentence_index": j,
                    "caption_label": m.group(0),
                })
            continue
        if in_refs or low.startswith("references"):
            segments.append({
                "id": f"r{len(segments) + 1:04d}", "type": "reference", "text": text,
                "translatable": False, "page": blk["page"], "bbox": blk["bbox"], "section": sec,
                "source": blk["source"], "char_span": None, "sentence_index": None,
                "reason": "reference strings are preserved verbatim",
            })
            continue
        # body paragraph -> sentences, preserving paragraph-level locator
        sentences = rc.split_sentences(text)
        for j, (a, b, sent) in enumerate(sentences):
            # skip very short fragments/table rows with mostly numbers
            kind = "body"
            if len(re.findall(r"\d", sent)) > 0.4 * max(1, len(sent)):
                kind = "numeric_block"
            segments.append({
                "id": f"p{len(segments) + 1:04d}", "type": kind, "text": sent,
                "translatable": True, "page": blk["page"], "bbox": blk["bbox"], "section": sec,
                "source": blk["source"], "char_span": [a, b], "sentence_index": j,
                "paragraph_text": text if j == 0 else None,
            })
    return segments


def protected_tokens(text):
    out = {}
    for kind, pat in (("number", NUMBER_RE), ("unit", UNIT_RE), ("citation", CITATION_RE),
                      ("equation", EQUATION_RE), ("identifier", DOI_RE)):
        for m in pat.finditer(text or ""):
            tok = m.group(1) if kind == "unit" and m.lastindex else m.group(0)
            tok = tok.strip()
            if not tok:
                continue
            if kind == "number" and tok.isdigit() and len(tok) == 4 and 1900 <= int(tok) <= 2099:
                kind2 = "year"
            else:
                kind2 = kind
            out.setdefault(tok, {"text": tok, "kind": kind2, "count": 0})["count"] += 1
    return list(out.values())


def glossary_candidates(segments, case, source_lang):
    entries = {}
    # explicit case glossary
    raw = case.get("glossary") or case.get("terminology") or {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            if isinstance(v, str):
                entries[k] = {"source": k, "target": v, "status": "confirmed", "origin": "case.json"}
            elif isinstance(v, dict):
                entries[k] = {"source": k, "target": v.get("target"), "status": v.get("status", "confirmed"),
                              "origin": "case.json", "note": v.get("note")}
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict) and item.get("source"):
                entries[item["source"]] = {"source": item["source"], "target": item.get("target"),
                                           "status": item.get("status", "confirmed"), "origin": "case.json"}
    if source_lang != "en":
        return entries
    text = " ".join(s["text"] for s in segments if s["translatable"])
    # abbreviations: Full Name (ABC)
    for m in re.finditer(r"\b([A-Z][A-Za-z\-]+(?:\s+[A-Za-z\-]+){0,4})\s*\(([A-Z]{2,8})\)", text):
        full, abbr = m.group(1), m.group(2)
        entries.setdefault(full, {"source": full, "target": None, "status": "needs_translation",
                                  "origin": "abbreviation", "abbreviation": abbr})
    # repeated noun phrases
    counts = {}
    for m in re.finditer(r"\b([A-Za-z][A-Za-z\-]+(?:\s+[A-Za-z][A-Za-z\-]+){1,3})\b", text):
        phrase = m.group(1)
        words = phrase.lower().split()
        if any(w in STOP for w in words):
            continue
        if len(phrase) < 8:
            continue
        counts[phrase] = counts.get(phrase, 0) + 1
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], -len(kv[0])))[:45]
    for phrase, c in ranked:
        if c < 2:
            continue
        if any(phrase.lower() in e.lower() or e.lower() in phrase.lower() for e in entries):
            continue
        entries.setdefault(phrase, {"source": phrase, "target": None, "status": "needs_translation",
                                    "origin": "repeated_phrase", "count": c})
    return entries


# ------------------------------------------------------------------- worksheet
def write_worksheet(segments, glossary, target_lang, out_dir, source_lang):
    lines = ["# Translation worksheet", "",
             f"Source language: `{source_lang}`  |  Target language: `{target_lang}`  |  Segments: {len(segments)}",
             "", "Write translations to `/app/work/translations.json` using the ids below.",
             "Do not translate reference entries; keep numbers, units, equations and citation markers verbatim.",
             "", "## Glossary", "", "| source | target | status |", "|---|---|---|"]
    for k, v in sorted(glossary.items()):
        lines.append(f"| {k} | {v.get('target') or ''} | {v.get('status')} |")
    lines += ["", "## Segments", ""]
    current_page = None
    for s in segments:
        if s.get("page") != current_page:
            current_page = s.get("page")
            lines.append(f"### Page {current_page}")
        tag = "" if s.get("translatable") else " _(preserve source)_"
        lines.append(f"- `{s['id']}` [{s['type']}{tag}] {s['text']}")
    rc.write_text("\n".join(lines) + "\n", Path(out_dir) / "translation-worksheet.md")
    rc.dump_json({"source_language": source_lang, "target_language": target_lang,
                  "segments": segments, "glossary": glossary},
                 Path(out_dir) / "segments.json")


# ---------------------------------------------------------------- translations
def load_translations(path, case):
    obj = rc.load_json(path, None) if path else None
    if obj is None:
        for key in ("translations", "translation", "bilingual"):
            v = case.get(key)
            if isinstance(v, (dict, list)):
                obj = v
                break
    if obj is None:
        return None, None
    if isinstance(obj, list):
        mapping = {}
        for item in obj:
            if isinstance(item, dict) and item.get("id"):
                mapping[str(item["id"])] = item.get("target") or item.get("text") or ""
        return mapping, {}
    if isinstance(obj, dict):
        raw = obj.get("translations", obj)
        if isinstance(raw, list):
            mapping = {str(i.get("id")): i.get("target") or "" for i in raw if isinstance(i, dict)}
        elif isinstance(raw, dict):
            mapping = {}
            for k, v in raw.items():
                if isinstance(v, str):
                    mapping[str(k)] = v
                elif isinstance(v, dict):
                    mapping[str(k)] = v.get("target") or v.get("translation") or ""
        else:
            mapping = {}
        return mapping, obj.get("glossary") or {}
    return None, None


def chinese_len(text):
    return sum(1 for ch in text or "" if "\u4e00" <= ch <= "\u9fff")


def normalize_numbers(text):
    text = unicodedata.normalize("NFKC", text or "")
    text = text.replace("\u2212", "-").replace("−", "-")
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    return [m.group(0).replace(" ", "") for m in NUMBER_RE.finditer(text)]


def find_terms(text, term):
    if re.search(r"[\u4e00-\u9fff]", term):
        return term in (text or "")
    return bool(re.search(r"(?<![A-Za-z])" + re.escape(term) + r"(?![A-Za-z])", text or "", re.I))


def has_term(text, term):
    return find_terms(text, term)


def qa_segment(seg, target, glossary):
    issues = []
    src = seg["text"]
    if not target or not target.strip():
        return [{"code": "empty_translation", "severity": "critical", "detail": "target is empty"}]
    # numbers
    sn, tn = normalize_numbers(src), normalize_numbers(target)
    from collections import Counter
    cs, ct = Counter(sn), Counter(tn)
    missing = list((cs - ct).elements())
    extra = list((ct - cs).elements())
    if missing:
        issues.append({"code": "number_missing", "severity": "critical",
                       "detail": f"numbers absent from target: {missing[:8]}"})
    if extra:
        issues.append({"code": "number_added", "severity": "critical",
                       "detail": f"numbers not in source: {extra[:8]}"})
    # units
    su = sorted({m.group(1) for m in UNIT_RE.finditer(src) if m.lastindex})
    for u in su:
        if u not in target and u.replace("μ", "µ") not in target:
            issues.append({"code": "unit_missing", "severity": "critical", "detail": f"unit not preserved verbatim: {u}"})
    # citations
    for m in CITATION_RE.finditer(src):
        if m.group(0) not in target:
            issues.append({"code": "citation_missing", "severity": "critical",
                           "detail": f"citation not preserved: {m.group(0)}"})
    # equations
    for m in EQUATION_RE.finditer(src):
        eq = m.group(0).strip()
        if len(eq) >= 3 and eq not in target:
            issues.append({"code": "equation_missing", "severity": "critical",
                           "detail": f"inline equation not preserved: {eq[:50]}"})
    # glossary
    for term, entry in glossary.items():
        if not entry.get("target"):
            continue
        if find_terms(src, term):
            if not find_terms(target, entry["target"]):
                issues.append({"code": "glossary_term_missing", "severity": "warning",
                               "detail": f"term '{term}' should use '{entry['target']}'"})
    # negation
    src_neg = bool(NEG_SCOPE_RE.search(src))
    tgt_neg = any(w in target for w in NEG_ZH) if any("\u4e00" <= c <= "\u9fff" for c in target) else bool(NEG_SCOPE_RE.search(target))
    if src_neg and not tgt_neg:
        issues.append({"code": "negation_lost", "severity": "critical",
                       "detail": "source has a negation; target has no negation marker"})
    # claim strength
    low = src.lower()
    src_hedge = [h for h in HEDGES_EN if has_term(low, h)]
    tgt_hedge = [h for h in HEDGES_ZH if h in target]
    src_strong = [h for h in STRONG_EN if has_term(low, h)]
    tgt_strong = [h for h in STRONG_ZH if h in target]
    if src_hedge and not tgt_hedge and tgt_strong:
        issues.append({"code": "strength_upgrade", "severity": "critical",
                       "detail": f"source hedges ({src_hedge[:3]}) but target asserts ({tgt_strong[:3]})"})
    if src_strong and not tgt_strong and src_hedge:
        issues.append({"code": "strength_downgrade", "severity": "warning",
                       "detail": "source has a strong claim but target weakens it"})
    # length sanity (CJK target)
    if chinese_len(target) and len(target) < 0.18 * max(1, len(src)):
        issues.append({"code": "target_very_short", "severity": "warning",
                       "detail": f"target length {len(target)} vs source {len(src)}"})
    return issues


# ------------------------------------------------------------------- artifacts
def write_outputs(result, out_dir):
    out = Path(out_dir)
    segs = result["segments"]
    lines = ["# Bilingual translation", "",
             f"Target language: `{result['target_language']}`  |  Segments: {len(segs)}  |  Status: `{result['status']}`", ""]
    for s in segs:
        head = f"**[{s['id']} | p.{s.get('page')} | {s.get('section') or '-'}]**"
        if s.get("translatable"):
            lines.append(f"{head}")
            lines.append(f"- **Source:** {s['text']}")
            lines.append(f"- **Target:** {s.get('target') if s.get('target') else '_[untranslated]_'}")
            if s.get("qa"):
                for q in s["qa"]:
                    lines.append(f"  - `{q['code']}`: {q['detail']}")
            lines.append("")
        else:
            lines.append(f"{head} _(source preserved: {s.get('reason','')})_")
            lines.append(f"- {s['text']}")
            lines.append("")
    rc.write_text("\n".join(lines), out / "bilingual.md")
    rows = []
    for s in segs:
        rows.append({"id": s["id"], "type": s["type"], "page": s.get("page"), "section": s.get("section"),
                     "translatable": s.get("translatable"), "source": s["text"],
                     "target": s.get("target"), "status": s.get("status"),
                     "qa_issues": len(s.get("qa") or [])})
    rc.write_csv(rows, out / "bilingual.csv", ["id", "type", "page", "section", "translatable", "source", "target", "status", "qa_issues"])
    gl = []
    occurrences = result.get("term_usage") or {}
    for k, v in sorted(result["glossary"].items()):
        gl.append({"source": k, "target": v.get("target"), "status": v.get("status"),
                   "origin": v.get("origin"), "occurrences": len(occurrences.get(k, [])),
                   "segments": ";".join(occurrences.get(k, [])[:20]), "note": v.get("note")})
    rc.write_csv(gl, out / "glossary.csv", ["source", "target", "status", "origin", "occurrences", "segments", "note"])
    rc.dump_json({"checks": result["qa_summary"], "violations": result["qa_violations"]}, out / "qa.json")
    un = [s for s in segs if s.get("translatable") and not s.get("target")]
    lines = ["# Untranslated or flagged segments", ""]
    for s in un:
        lines.append(f"- `{s['id']}` p.{s.get('page')}: {s['text'][:200]}")
    if not un:
        lines.append("None. All translatable segments have a target.")
    rc.write_text("\n".join(lines) + "\n", out / "untranslated.md")
    return ["bilingual.md", "bilingual.csv", "glossary.csv", "qa.json", "untranslated.md"]


# ------------------------------------------------------------------------ main
def main(argv=None):
    ap = argparse.ArgumentParser(description="Source-aligned bilingual translation with term and claim checks.")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--task", default="")
    ap.add_argument("--translations", default="")
    ap.add_argument("--stage", default="auto", choices=["auto", "prepare", "finalize"])
    args = ap.parse_args(argv)

    rc.ensure_utf8_stdout()
    input_dir, out_dir, work_dir = Path(args.input), Path(args.out), Path(args.work)
    explicit_case = None
    if input_dir.is_file() and input_dir.suffix.lower() == ".json":
        explicit_case = input_dir
        input_dir = input_dir.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    if explicit_case:
        case = rc.load_json(explicit_case, {}) or {}
        case_path = explicit_case
    else:
        case, case_path = rc.find_case(input_dir)
    task = rc.read_text(args.task) if args.task and Path(args.task).exists() else rc.task_text(input_dir)

    builder = rc.ResultBuilder(rc.case_id_of(case), CHALLENGE_ID, case.get("output_contract"), out_dir)
    builder.add_change("start", f"translator {VERSION}")
    if case_path:
        builder.add_source(case_path, "ok", "case input")

    blocks = extract_blocks(case, input_dir)
    if not blocks:
        builder.result["status"] = "empty"
        builder.result["summary"] = "No source PDF/text was found; no translation was attempted."
        builder.add_missing("source document (PDF or text)")
        rc.apply_contract(builder, case.get("output_contract"), CONTRACT_ALIASES)
        builder.add_change("finish_empty")
        builder.write(out_dir)
        print(f"EMPTY -> {out_dir / 'result.json'}")
        return 0
    for p in collect_sources(case, input_dir):
        builder.add_source(p, "ok", "translation source")

    source_text = "\n".join(b["text"] for b in blocks)
    src_lang = detect_language(source_text)
    tgt_lang = target_language(case, task, src_lang)
    segments = build_segments(blocks, src_lang)
    for s in segments:
        s["protected_tokens"] = protected_tokens(s["text"])
        s["target"] = None
        s["status"] = "untranslated"
        s["qa"] = []
    glossary = glossary_candidates(segments, case, src_lang)

    tr_path = Path(args.translations) if args.translations else (work_dir / "translations.json")
    mapping, tr_glossary = load_translations(tr_path, case)
    if isinstance(tr_glossary, dict):
        for k, v in tr_glossary.items():
            if isinstance(v, str):
                glossary[k] = {"source": k, "target": v, "status": "confirmed", "origin": "translations.json"}
            elif isinstance(v, dict):
                glossary.setdefault(k, {"source": k, "origin": "translations.json"})
                glossary[k].update({kk: vv for kk, vv in v.items() if vv is not None})
                glossary[k].setdefault("status", "confirmed")

    # merge translations
    unknown_ids = []
    if mapping:
        seg_by_id = {s["id"]: s for s in segments}
        for sid, target in mapping.items():
            s = seg_by_id.get(str(sid))
            if not s:
                unknown_ids.append(str(sid))
                continue
            s["target"] = rc.norm_ws(target) if isinstance(target, str) else None
            s["status"] = "translated" if s["target"] else "untranslated"

    # QA
    issues_all = []
    term_usage = {k: [] for k in glossary}
    for s in segments:
        if s.get("translatable") and s.get("target"):
            s["qa"] = qa_segment(s, s["target"], glossary)
            for q in s["qa"]:
                q["segment_id"] = s["id"]
                issues_all.append(q)
            for term, entry in glossary.items():
                if entry.get("target") and find_terms(s["text"], term):
                    term_usage.setdefault(term, []).append(s["id"])
        elif s.get("translatable"):
            s["qa"] = [{"code": "untranslated", "severity": "critical", "detail": "no target supplied"}]
            issues_all.append({"code": "untranslated", "severity": "critical", "segment_id": s["id"],
                               "detail": "no target supplied"})

    # terminology consistency across segments
    usage = {}
    for s in segments:
        if not (s.get("translatable") and s.get("target")):
            continue
        for term, entry in glossary.items():
            if not entry.get("target") or not find_terms(s["text"], term):
                continue
            usage.setdefault(term, set())
            usage[term].add(entry["target"])
    inconsistent = {k: sorted(v) for k, v in usage.items() if len(v) > 1}
    for term, forms in inconsistent.items():
        issues_all.append({"code": "terminology_inconsistent", "severity": "critical",
                           "detail": f"{term} rendered as {forms}"})

    critical = [q for q in issues_all if q.get("severity") == "critical"]
    warnings = [q for q in issues_all if q.get("severity") == "warning"]
    translatable = [s for s in segments if s.get("translatable")]
    translated = [s for s in translatable if s.get("target")]
    coverage = len(translated) / max(1, len(translatable))
    if not mapping:
        status = "partial"
        summary = (f"Prepared {len(segments)} segments ({len(translatable)} translatable) and "
                   f"{len(glossary)} glossary entries; no translations supplied, so the bilingual "
                   "output is a worksheet with source text only.")
        builder.add_missing("translation file (/app/work/translations.json); no target text supplied")
    elif critical:
        status = "partial"
        summary = (f"Translated {len(translated)}/{len(translatable)} segments; "
                   f"{len(critical)} critical QA issues and {len(warnings)} warnings remain.")
    elif coverage < 1.0:
        status = "partial"
        summary = f"Translated {len(translated)}/{len(translatable)} segments; some remain untranslated."
    else:
        status = "ok"
        summary = (f"Translated {len(translated)}/{len(translatable)} segments with {len(glossary)} glossary "
                   f"entries; {len(warnings)} non-blocking warning(s).")

    builder.result.update({
        "status": status,
        "summary": summary,
        "source_language": src_lang,
        "target_language": tgt_lang,
        "segments": segments,
        "segment_count": len(segments),
        "translatable_count": len(translatable),
        "translated_count": len(translated),
        "coverage": round(coverage, 4),
        "glossary": glossary,
        "glossary_count": len(glossary),
        "term_usage": {k: v for k, v in term_usage.items()},
        "terminology_inconsistent": inconsistent,
        "qa_summary": {
            "critical": len(critical), "warnings": len(warnings),
            "by_code": _count_by(issues_all, "code"),
            "checked": ["coverage", "numbers", "units", "citations", "equations", "glossary",
                        "negation", "claim_strength", "terminology_consistency"],
        },
        "qa_violations": issues_all,
        "unknown_translation_ids": unknown_ids,
        "translation_file": str(tr_path) if mapping is not None else None,
        "worksheet": "translation-worksheet.md",
        "task_notes": task[:1500] if task else None,
    })

    # evidence: every segment locator
    for s in segments[:400]:
        builder.add_evidence(f"Source segment {s['id']}", str(s.get("source")),
                             rc.locator_str(page=s.get("page"), bbox=s.get("bbox"),
                                            span=s.get("char_span")), quote=s["text"][:300])
    for k, v in glossary.items():
        if v.get("target"):
            builder.add_evidence(f"Term {k} -> {v['target']}", "glossary", "term entry", quote=k)
    if source_text and not segments:
        builder.add_uncertainty("Source text exists but no sentence segments were produced")
    if src_lang == tgt_lang:
        builder.add_uncertainty(f"Source and target language are both {src_lang}; translation may be a no-op")
    if coverage < 1:
        builder.add_missing(f"{len(translatable) - len(translated)} translatable segments have no target")
    if critical:
        builder.add_uncertainty(f"{len(critical)} critical QA issues must be fixed before the translation is usable")
    if glossary and any(not v.get("target") for v in glossary.values()):
        builder.add_missing(f"{sum(1 for v in glossary.values() if not v.get('target'))} glossary terms have no target")
    builder.add_uncertainty("Term extraction is heuristic; case/agent glossary entries take precedence")
    builder.add_uncertainty("Claim-strength checks use a bilingual lexicon; they flag, not rewrite, a stronger target")

    rc.apply_contract(builder, case.get("output_contract"), CONTRACT_ALIASES)
    builder.add_change("translate_complete", f"{len(translated)}/{len(translatable)}")
    rc.dump_json(builder.result, out_dir / "result.json")
    write_worksheet(segments, glossary, tgt_lang, out_dir, src_lang)
    for name in write_outputs(builder.result, out_dir):
        builder.add_artifact(name, "translation")
    builder.add_artifact("translation-worksheet.md", "worksheet")
    builder.add_artifact("segments.json", "segment_model")
    rc.dump_json(builder.result, out_dir / "result.json")
    print(f"{status.upper()} -> {out_dir / 'result.json'} ({len(translated)}/{len(translatable)} segments, "
          f"{len(critical)} critical QA)")
    return 0


def _count_by(items, key):
    out = {}
    for it in items:
        out[str(it.get(key))] = out.get(str(it.get(key)), 0) + 1
    return dict(sorted(out.items()))


CONTRACT_ALIASES = {
    "translation": "segments", "bilingual": "segments", "segments": "segments",
    "glossary": "glossary", "terminology": "glossary", "untranslated": "untranslated",
    "qa": "qa_summary", "quality": "qa_summary", "source_language": "source_language",
    "target_language": "target_language", "coverage": "coverage",
}


if __name__ == "__main__":
    sys.exit(main())
