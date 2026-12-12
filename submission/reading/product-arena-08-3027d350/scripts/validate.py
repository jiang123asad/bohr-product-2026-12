#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the PDF parsing result.

Re-reads the case and result, then checks: document/page coverage, unique
paragraph ids, page/bbox anchors, section and caption references, table shape,
count consistency, contract echo, artifact hashes and source hashes.

Exit 0 = no structural errors; 1 = at least one error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reading_common as rc  # noqa: E402

CHALLENGE_ID = "product-arena-08-3027d350"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--report", default="")
    args = ap.parse_args(argv)

    errors, warnings = [], []
    result_path = Path(args.result)
    if not result_path.exists():
        print(json.dumps({"ok": False, "errors": ["result.json missing"], "warnings": []}, ensure_ascii=False))
        return 1
    result = rc.load_json(result_path, {})
    inp = Path(args.input)
    if inp.is_file() and inp.suffix.lower() == ".json":
        case = rc.load_json(inp, {}) or {}
        case_path = inp
    else:
        case, case_path = rc.find_case(args.input)
    errors.extend(rc.check_core(result, case, result_path.parent, CHALLENGE_ID)[0])
    warnings.extend(rc.check_core(result, case, result_path.parent, CHALLENGE_ID)[1])

    docs = result.get("documents")
    if not isinstance(docs, list):
        errors.append("documents is not a list")
        docs = []
    if not docs and result.get("status") not in ("empty", "error"):
        errors.append("no documents but status is not empty/error")

    all_para_ids, all_pages = set(), set()
    for d in docs:
        did = d.get("document_id")
        if not did:
            errors.append("document without document_id")
        pc = d.get("page_count")
        if not isinstance(pc, int) or pc < 1:
            errors.append(f"{did}: invalid page_count {pc}")
            pc = 0
        pages = d.get("pages") or []
        nums = [p.get("number") for p in pages]
        if nums != list(range(1, pc + 1)):
            errors.append(f"{did}: pages are not 1..{pc}: {nums[:8]}")
        all_pages.update((did, n) for n in nums)

        confidence = d.get("parse_confidence") or {}
        score = confidence.get("score")
        if not isinstance(score, (int, float)) or not 0 <= score <= 1:
            errors.append(f"{did}: parse_confidence.score out of range: {score}")
        if not confidence.get("components"):
            errors.append(f"{did}: parse_confidence.components missing")

        sections = d.get("sections") or []
        section_ids = {s.get("id") for s in sections}
        for s in sections:
            if not s.get("title"):
                errors.append(f"{did}: section without title")
            if s.get("page") not in range(1, pc + 1):
                errors.append(f"{did}: section {s.get('id')} bad page {s.get('page')}")
            if not s.get("id"):
                errors.append(f"{did}: section without id")

        paragraphs = d.get("paragraphs") or []
        local_ids = set()
        for p in paragraphs:
            pid = p.get("id")
            if not pid:
                errors.append(f"{did}: paragraph without id")
                continue
            if pid in local_ids:
                errors.append(f"{did}: duplicate paragraph id {pid}")
            local_ids.add(pid)
            if pid in all_para_ids:
                errors.append(f"paragraph id repeated across documents: {pid}")
            all_para_ids.add(pid)
            if p.get("page") not in range(1, pc + 1):
                errors.append(f"{did}/{pid}: bad page {p.get('page')}")
            if p.get("section_id") and p["section_id"] not in section_ids:
                errors.append(f"{did}/{pid}: unknown section_id {p['section_id']}")
            span = p.get("char_span")
            if not (isinstance(span, list) and len(span) == 2 and span[0] <= span[1]):
                errors.append(f"{did}/{pid}: invalid char_span {span}")
            if not p.get("text"):
                errors.append(f"{did}/{pid}: empty text")
            backend = d.get("backend")
            if backend == "pymupdf" and not p.get("bbox"):
                errors.append(f"{did}/{pid}: missing bbox on a pymupdf parse")
        if paragraphs and sections:
            referenced = {pid for s in sections for pid in (s.get("paragraph_ids") or [])}
            unref = [p["id"] for p in paragraphs if p["id"] not in referenced]
            if unref:
                warnings.append(f"{did}: {len(unref)} paragraphs outside any section (e.g. {unref[:3]})")

        fig_ids = {f.get("id") for f in d.get("figures") or []}
        tab_ids = {t.get("id") for t in d.get("tables") or []}
        for c in d.get("captions") or []:
            if c.get("caption_of") and c["caption_of"] not in fig_ids | tab_ids:
                errors.append(f"{did}/{c.get('id')}: caption_of points to unknown {c['caption_of']}")
            if not c.get("text"):
                errors.append(f"{did}: caption without text")
        for t in d.get("tables") or []:
            rows = t.get("rows") or []
            if t.get("n_rows") != len(rows):
                errors.append(f"{did}/{t.get('id')}: n_rows mismatch")
            widths = {len(r) for r in rows}
            if len(widths) > 1:
                errors.append(f"{did}/{t.get('id')}: ragged rows {sorted(widths)}")
            if t.get("n_cols") not in widths and rows:
                errors.append(f"{did}/{t.get('id')}: n_cols mismatch")
            if not t.get("bbox") and d.get("backend") == "pymupdf":
                errors.append(f"{did}/{t.get('id')}: table without bbox")
        for e in d.get("equations") or []:
            if e.get("page") not in range(1, pc + 1):
                errors.append(f"{did}/{e.get('id')}: equation bad page")
            if not e.get("text"):
                errors.append(f"{did}/{e.get('id')}: equation without text")
            if e.get("latex") is not None and e.get("latex_source") == "not_available_in_pdf":
                errors.append(f"{did}/{e.get('id')}: latex present but source marked unavailable")
        for f in d.get("figures") or []:
            if f.get("page") not in range(1, pc + 1):
                errors.append(f"{did}/{f.get('id')}: figure bad page")
        for r in d.get("references") or []:
            if r.get("page") not in range(1, pc + 1):
                errors.append(f"{did}: reference bad page {r.get('page')}")
            if not r.get("text"):
                errors.append(f"{did}: empty reference entry")

    counts = result.get("counts") or {}
    expected = {
        "documents": len(docs),
        "pages": sum(d.get("page_count") or 0 for d in docs),
        "sections": sum(len(d.get("sections") or []) for d in docs),
        "paragraphs": sum(len(d.get("paragraphs") or []) for d in docs),
        "captions": sum(len(d.get("captions") or []) for d in docs),
        "tables": sum(len(d.get("tables") or []) for d in docs),
        "equations": sum(len(d.get("equations") or []) for d in docs),
        "figures": sum(len(d.get("figures") or []) for d in docs),
        "references": sum(len(d.get("references") or []) for d in docs),
    }
    for key, value in expected.items():
        if counts.get(key) != value:
            errors.append(f"counts.{key}={counts.get(key)} but found {value}")

    if result.get("status") == "ok":
        if expected["paragraphs"] == 0:
            errors.append("status ok but zero paragraphs")
        if expected["pages"] == 0:
            errors.append("status ok but zero pages")
        top_score = (result.get("parse_confidence") or {}).get("score")
        if isinstance(top_score, (int, float)) and top_score < 0.5:
            warnings.append("status ok but aggregate confidence < 0.5")

    # Every input PDF should appear as a source and every parsed document must be in sources.
    source_paths = {s.get("path") for s in result.get("sources") or []}
    for d in docs:
        if d.get("virtual"):
            continue
        if d.get("file") not in source_paths:
            errors.append(f"document file not listed in sources: {d.get('file')}")

    report = {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "checked": {
            "documents": len(docs),
            "pages": expected["pages"],
            "paragraphs": expected["paragraphs"],
            "tables": expected["tables"],
            "equations": expected["equations"],
            "references": expected["references"],
            "status": result.get("status"),
            "contract_preserved": (result.get("output_contract") == case.get("output_contract")) if isinstance(case, dict) else None,
        },
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.report:
        rc.dump_json(report, args.report)
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
