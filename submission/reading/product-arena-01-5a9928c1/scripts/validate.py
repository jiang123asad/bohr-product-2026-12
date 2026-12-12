#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the bilingual translation result.

Checks segment coverage/uniqueness, page anchors, target presence, number/unit/
citation preservation, glossary targets, QA consistency, contract echo and
artifact hashes. Exit 1 on structural errors.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reading_common as rc  # noqa: E402

CHALLENGE_ID = "product-arena-01-5a9928c1"
NUM_RE = re.compile(r"(?<![\w.])[-+\u2212]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?")
CIT_RE = re.compile(r"\[\d+(?:\s*[-,–]\s*\d+)*\]|\([A-Z][A-Za-z\-]+(?:\s+et al\.,?)?\s+(?:19|20)\d{2}[a-z]?\)")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--report", default="")
    args = ap.parse_args(argv)
    errors, warnings = [], []
    rp = Path(args.result)
    if not rp.exists():
        print('{"ok": false, "errors": ["result.json missing"]}')
        return 1
    result = rc.load_json(rp, {})
    inp = Path(args.input)
    case = rc.load_json(inp, {}) or {} if inp.is_file() and inp.suffix.lower() == ".json" else rc.find_case(args.input)[0]
    ce, cw = rc.check_core(result, case, rp.parent, CHALLENGE_ID)
    errors.extend(ce); warnings.extend(cw)

    segments = result.get("segments")
    if not isinstance(segments, list):
        errors.append("segments is not a list")
        segments = []
    ids, order = set(), []
    for s in segments:
        sid = s.get("id")
        if not sid:
            errors.append("segment without id")
            continue
        if sid in ids:
            errors.append(f"duplicate segment id: {sid}")
        ids.add(sid); order.append(sid)
        if not s.get("text"):
            errors.append(f"{sid}: empty source text")
        if s.get("page") is None:
            errors.append(f"{sid}: missing page anchor")
        if s.get("translatable") is None:
            errors.append(f"{sid}: translatable flag missing")
        if not s.get("bbox") and not s.get("char_span"):
            warnings.append(f"{sid}: no bbox/char_span (text-only input)")
        if s.get("translatable") and not isinstance(s.get("protected_tokens"), list):
            errors.append(f"{sid}: protected_tokens missing")
        target = s.get("target")
        if target is not None and not isinstance(target, str):
            errors.append(f"{sid}: target is not a string")
        if s.get("translatable") and target:
            src = s.get("text") or ""
            # numbers: target can only contain numbers present in source (except headings/ids)
            src_nums = multiset(NUM_RE.findall(src))
            tgt_nums = multiset(NUM_RE.findall(target))
            missing = src_nums - tgt_nums
            added = tgt_nums - src_nums
            if missing:
                warnings.append(f"{sid}: target drops numbers {list(missing)[:5]}")
            if added:
                warnings.append(f"{sid}: target adds numbers {list(added)[:5]}")
            for m in CIT_RE.finditer(src):
                if m.group(0) not in target:
                    warnings.append(f"{sid}: target drops citation {m.group(0)}")
            if s.get("status") == "translated" and not target.strip():
                errors.append(f"{sid}: translated but empty")

    if result.get("segment_count") != len(segments):
        errors.append("segment_count != len(segments)")
    translatable = [s for s in segments if s.get("translatable")]
    translated = [s for s in translatable if s.get("target")]
    if result.get("translatable_count") != len(translatable):
        errors.append("translatable_count mismatch")
    if result.get("translated_count") != len(translated):
        errors.append("translated_count mismatch")
    coverage = len(translated) / max(1, len(translatable))
    if abs((result.get("coverage") or 0) - coverage) > 1e-6:
        errors.append(f"coverage mismatch: {result.get('coverage')} vs {coverage:.4f}")

    glossary = result.get("glossary") or {}
    if not isinstance(glossary, dict):
        errors.append("glossary is not an object")
        glossary = {}
    for k, v in glossary.items():
        if not isinstance(v, dict):
            errors.append(f"glossary entry {k} is not an object")
            continue
        if v.get("target") is not None and not isinstance(v.get("target"), str):
            errors.append(f"glossary entry {k}: target is not a string")
        if not v.get("status"):
            errors.append(f"glossary entry {k}: status missing")
    if result.get("glossary_count") != len(glossary):
        errors.append("glossary_count mismatch")

    qa = result.get("qa_summary") or {}
    violations = result.get("qa_violations") or []
    crit = [q for q in violations if q.get("severity") == "critical"]
    if qa.get("critical") != len(crit):
        errors.append(f"qa_summary.critical={qa.get('critical')} but violations={len(crit)}")
    for q in violations:
        if not q.get("code") or not q.get("severity"):
            errors.append("QA violation without code/severity")
    if result.get("status") == "ok" and crit:
        errors.append("status ok but critical QA violations exist")
    if result.get("status") == "ok" and coverage < 1.0:
        errors.append("status ok but coverage < 1")

    for sid in result.get("unknown_translation_ids") or []:
        warnings.append(f"translation file contains unknown segment id: {sid}")

    src_lang = result.get("source_language")
    tgt_lang = result.get("target_language")
    if src_lang not in ("en", "zh", None):
        warnings.append(f"unusual source language: {src_lang}")
    if tgt_lang not in ("en", "zh", None):
        warnings.append(f"unusual target language: {tgt_lang}")

    report = {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "checked": {
            "segments": len(segments), "translatable": len(translatable),
            "translated": len(translated), "coverage": round(coverage, 4),
            "glossary_entries": len(glossary), "critical_qa": len(crit),
            "status": result.get("status"),
            "contract_preserved": (result.get("output_contract") == case.get("output_contract")) if isinstance(case, dict) else None,
        },
    }
    print(__import__("json").dumps(report, ensure_ascii=False, indent=2))
    if args.report:
        rc.dump_json(report, args.report)
    return 0 if not errors else 1


def multiset(values):
    from collections import Counter
    return Counter(values)


if __name__ == "__main__":
    sys.exit(main())
