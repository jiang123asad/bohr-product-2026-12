#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Versioned & Paragraph-Cited Research KB Builder and QA Finalizer (challenge-80dd5ddc)."""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import intake as INTAKE  # noqa: E402
import search_kb as SEARCH  # noqa: E402

CHALLENGE_ID = "challenge-80dd5ddc"
VERSION = "2.0.0"


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def write_csv(path: Path, rows: list[dict], cols: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            out = {}
            for c in cols:
                v = r.get(c)
                if isinstance(v, list):
                    out[c] = "; ".join(str(x) for x in v)
                elif isinstance(v, dict):
                    out[c] = json.dumps(v, ensure_ascii=False)
                elif v is None:
                    out[c] = ""
                else:
                    out[c] = v
            w.writerow(out)


def infer_work_and_version(rel_path: str, explicit_ver: str | None = None) -> tuple[str, str, int]:
    stem = Path(rel_path).stem
    ver_str = explicit_ver
    ver_num = 1
    m = re.search(r"(?:^|[_\-\s\.])(?:v|ver|version|rev)[_\-\s]?(\d+(?:\.\d+)?)", stem, re.I)
    if not ver_str and m:
        ver_str = f"v{m.group(1)}"
    if ver_str:
        m2 = re.search(r"(\d+)", str(ver_str))
        ver_num = int(m2.group(1)) if m2 else 1
    else:
        ver_str = "v1"
    base = re.sub(r"[_\-\s\.]*(?:v|ver|version|rev)[_\-\s]?\d+(?:\.\d+)?$", "", stem, flags=re.I)
    base = re.sub(r"[_\-\s\.]*(?:copy|dup|duplicate|final|draft)\d*$", "", base, flags=re.I)
    base = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "_", base).strip("_").lower() or stem.lower()
    return base, str(ver_str), ver_num


def segment_cached_file(file_meta: dict, work_id: str, ver: str, ver_status: str) -> list[dict]:
    """Segment [P###:L####] cached file into paragraph blocks with exact page/section/paragraph/line locators."""
    cpath = file_meta.get("cache_path")
    if not cpath or not Path(cpath).exists():
        return []
    raw_lines = Path(cpath).read_text(encoding="utf-8").splitlines()
    blocks = []
    cur_section = "Body"
    cur_page = 1
    para_idx = 0
    buf_lines: list[tuple[int, int, str]] = []

    def flush():
        nonlocal para_idx, buf_lines
        if not buf_lines:
            return
        text = re.sub(r"\s+", " ", " ".join(x[2] for x in buf_lines)).strip()
        if text:
            para_idx += 1
            p_start = buf_lines[0][0]
            l_start = buf_lines[0][1]
            l_end = buf_lines[-1][1]
            sec_clean = re.sub(r"[/#]", "-", cur_section)[:48]
            locator = f"{file_meta['file_id']}#{ver}/p{p_start}/§{sec_clean}/¶{para_idx}/L{l_start}-L{l_end}"
            blocks.append({
                "file_id": file_meta["file_id"],
                "rel_path": file_meta["rel_path"],
                "work_id": work_id,
                "version": ver,
                "version_status": ver_status,
                "page": p_start,
                "section": cur_section,
                "paragraph": para_idx,
                "line_start": l_start,
                "line_end": l_end,
                "locator": locator,
                "text": text,
            })
        buf_lines = []

    for ln in raw_lines:
        m = re.match(r"^\[P(\d+):L(\d+)\]\s?(.*)$", ln)
        if not m:
            continue
        pno, lno, body = int(m.group(1)), int(m.group(2)), m.group(3)
        stripped = body.strip()
        if pno != cur_page:
            flush()
            cur_page = pno
        if not stripped:
            flush()
            continue
        # Detect markdown or numbered section headings
        hm = re.match(r"^#{1,4}\s+(.+)$", stripped)
        if hm:
            flush()
            cur_section = hm.group(1).strip()[:64]
            para_idx = 0
            buf_lines.append((pno, lno, stripped))
            flush()
            continue
        buf_lines.append((pno, lno, stripped))
        if len(buf_lines) >= 12:
            flush()
    flush()
    return blocks


def build_index_and_manifest(input_dir: Path, work_dir: Path, out_dir: Path, case: dict, inventory: dict, version_overrides: list[dict] | None = None) -> tuple[dict, list[dict], list[dict]]:
    # Map explicit document metadata from case.json if present
    meta_by_rel = {}
    for k in ("documents", "files", "records", "papers", "sources"):
        if isinstance(case.get(k), list):
            for d in case[k]:
                if isinstance(d, dict):
                    p = str(d.get("path") or d.get("rel_path") or d.get("file") or "").replace("\\", "/").lstrip("./")
                    if p:
                        meta_by_rel[p] = d

    ov_by_fid = {o["file_id"]: o for o in (version_overrides or []) if isinstance(o, dict) and o.get("file_id")}

    # Build 6-dim manifest + version groups
    docs = []
    work_groups = defaultdict(list)
    sha_seen = defaultdict(list)

    for f in inventory.get("files", []):
        if f["rel_path"] in ("case.json", "task.md"):
            continue
        cm = meta_by_rel.get(f["rel_path"], {})
        ov = ov_by_fid.get(f["file_id"], {})
        work_id, ver_str, ver_num = infer_work_and_version(f["rel_path"], ov.get("version") or cm.get("version"))
        if ov.get("work_id"):
            work_id = ov["work_id"]
        doc_rec = {
            "file_id": f["file_id"],
            "document_id": cm.get("document_id") or cm.get("id") or f["file_id"],
            "rel_path": f["rel_path"],
            "directory": f["directory"],
            "file_type": f["ext"] or "unknown",
            "title": cm.get("title") or f.get("preview_line") or f["filename"],
            "authors": cm.get("authors") or [],
            "year": cm.get("year"),
            "doi": cm.get("doi"),
            "work_id": work_id,
            "version": ver_str,
            "version_num": ver_num,
            "version_status": ov.get("status") or "active_latest",
            "superseded_by": ov.get("superseded_by"),
            "version_basis": ov.get("basis") or "filename_or_metadata",
            "sha256": f["sha256"],
            "size_bytes": f["size_bytes"],
            "permissions_octal": f["permissions_octal"],
            "readable": f["readable"],
            "extraction_method": f["extraction_method"],
            "extraction_warning": f["extraction_warning"],
            "source_origin": cm.get("source") or "input_snapshot",
            "duplicate_of": None,
            "cache_path": f.get("cache_path"),
        }
        docs.append(doc_rec)
        work_groups[work_id].append(doc_rec)
        if f["sha256"]:
            sha_seen[f["sha256"]].append(doc_rec)

    # Mark byte-duplicates
    for sha, grp in sha_seen.items():
        if len(grp) > 1:
            canon = sorted(grp, key=lambda d: (len(d["rel_path"]), d["file_id"]))[0]
            for d in grp:
                if d["file_id"] != canon["file_id"]:
                    d["duplicate_of"] = canon["file_id"]
                    d["version_status"] = "exact_duplicate"

    # Mark superseded versions within same work_id (unless overridden)
    vgroups_out = []
    for wid, grp in sorted(work_groups.items()):
        non_dup = [d for d in grp if d["duplicate_of"] is None]
        if len(non_dup) > 1:
            ordered = sorted(non_dup, key=lambda d: (-d["version_num"], d["file_id"]))
            latest = ordered[0]
            if latest["file_id"] not in ov_by_fid:
                latest["version_status"] = "active_latest"
            for old in ordered[1:]:
                if old["file_id"] not in ov_by_fid:
                    old["version_status"] = "superseded"
                    old["superseded_by"] = latest["file_id"]
            vgroups_out.append({
                "work_id": wid,
                "canonical_latest_id": latest["file_id"],
                "members": [{"file_id": d["file_id"], "version": d["version"], "status": d["version_status"], "rel_path": d["rel_path"]} for d in ordered],
            })

    # Also support inline documents in case.json without physical files
    for k in ("documents", "files"):
        if isinstance(case.get(k), list):
            for idx, d in enumerate(case[k], 1):
                if not isinstance(d, dict):
                    continue
                inline_txt = d.get("text") or d.get("content")
                p = str(d.get("path") or d.get("rel_path") or "").replace("\\", "/").lstrip("./")
                if inline_txt and not any(x["rel_path"] == p for x in docs):
                    fid = str(d.get("document_id") or d.get("id") or f"INLINE{idx:02d}")
                    wid, vstr, vnum = infer_work_and_version(fid, d.get("version"))
                    cpath = work_dir / "text_cache" / f"{fid}.txt"
                    INTAKE.write_numbered_cache(cpath, [{"page": 1, "text": str(inline_txt)}])
                    docs.append({
                        "file_id": fid, "document_id": fid, "rel_path": p or f"inline/{fid}",
                        "directory": "inline", "file_type": ".inline", "title": d.get("title") or fid,
                        "authors": d.get("authors") or [], "year": d.get("year"), "doi": d.get("doi"),
                        "work_id": wid, "version": vstr, "version_num": vnum, "version_status": "active_latest",
                        "superseded_by": None, "version_basis": "inline_case_json", "sha256": None,
                        "size_bytes": len(str(inline_txt).encode("utf-8")), "permissions_octal": "inline",
                        "readable": True, "extraction_method": "inline_json", "extraction_warning": None,
                        "source_origin": "case_json_inline", "duplicate_of": None, "cache_path": str(cpath),
                    })

    # Segment all readable docs into indexed blocks
    all_blocks = []
    for d in docs:
        if d["readable"] and d.get("cache_path"):
            all_blocks.extend(segment_cached_file(d, d["work_id"], d["version"], d["version_status"]))

    kb_index = {
        "schema": "versioned-kb-index/v2",
        "generated_at": now_iso(),
        "documents": [{k: v for k, v in d.items() if k != "cache_path"} for d in docs],
        "version_groups": vgroups_out,
        "blocks": all_blocks,
    }
    INTAKE.atomic_write_json(out_dir / "kb_index.json", kb_index)
    INTAKE.atomic_write_json(out_dir / "manifest_6dim.json", {
        "dimensions": ["file_type", "metadata", "directory_hierarchy", "duplicates", "version_lineage", "permissions_and_provenance"],
        "documents": kb_index["documents"],
        "version_groups": vgroups_out,
    })
    write_csv(out_dir / "manifest_6dim.csv", kb_index["documents"], [
        "file_id", "document_id", "rel_path", "directory", "file_type", "title", "year",
        "work_id", "version", "version_status", "superseded_by", "duplicate_of",
        "permissions_octal", "readable", "extraction_method", "source_origin", "sha256",
    ])
    # Copy standalone runnable search_kb.py CLI into /app/output/
    shutil.copy2(Path(__file__).resolve().parent / "search_kb.py", out_dir / "search_kb.py")
    INTAKE.append_op(work_dir, {
        "phase": "index",
        "action": "build_kb_index_and_cli",
        "documents": len(docs),
        "blocks": len(all_blocks),
        "version_groups": len(vgroups_out),
    })
    return kb_index, kb_index["documents"], vgroups_out


def extract_questions(case: dict) -> list[dict]:
    qs = []
    for key in ("questions", "queries", "prompts", "qa_items"):
        val = case.get(key)
        if isinstance(val, list) and val:
            for idx, q in enumerate(val, 1):
                if isinstance(q, str):
                    qs.append({"question_id": f"Q{idx:03d}", "question": q})
                elif isinstance(q, dict):
                    qs.append({
                        "question_id": str(q.get("question_id") or q.get("id") or f"Q{idx:03d}"),
                        "question": str(q.get("question") or q.get("query") or q.get("text") or ""),
                    })
            break
    return qs


def build_fallback_answers(kb_index: dict, questions: list[dict]) -> list[dict]:
    answers = []
    for q in questions:
        qtxt = q["question"]
        vm = re.search(r"\b(?:v|version\s*)(\d+)\b", qtxt, re.I)
        ver = f"v{vm.group(1)}" if vm else None
        res = SEARCH.search_index(kb_index, qtxt, top_k=3, version=ver, include_superseded=bool(ver))
        hits = [h for h in res.get("hits", []) if h["coverage"] >= 0.35]
        if not hits:
            answers.append({
                "question_id": q["question_id"],
                "question": qtxt,
                "answer_status": "not_in_library",
                "answer_summary": "No verified supporting passage was found in the supplied library snapshot.",
                "version_scope": f"explicit_historical({ver})" if ver else "latest_canonical",
                "version_note": "",
                "citations": [],
                "conflicts": [],
                "missing_or_restricted": f"No block reached lexical coverage threshold for query: {qtxt}",
                "confidence": 0.0,
                "confidence_basis": ["Deterministic retrieval found no supporting passage above threshold"],
            })
        else:
            cits = []
            for idx, h in enumerate(hits, 1):
                cits.append({
                    "evidence_id": f"{q['question_id']}-E{idx}",
                    "file_id": h["file_id"],
                    "rel_path": h["rel_path"],
                    "version": h["version"],
                    "page": h["page"],
                    "section": h["section"],
                    "paragraph": h["paragraph"],
                    "line_start": h["line_start"],
                    "line_end": h["line_end"],
                    "locator": h["locator"],
                    "quote": h["text"][:320],
                    "support_role": "direct_support",
                })
            answers.append({
                "question_id": q["question_id"],
                "question": qtxt,
                "answer_status": "answered_verified",
                "answer_summary": hits[0]["text"][:320],
                "version_scope": f"explicit_historical({ver})" if ver else "latest_canonical",
                "version_note": "Superseded versions excluded by default." if not ver else f"Explicitly queried {ver}.",
                "citations": cits,
                "conflicts": [],
                "missing_or_restricted": "",
                "confidence": min(0.85, round(0.45 + 0.4 * hits[0]["coverage"], 2)),
                "confidence_basis": [f"Deterministic retrieval coverage={hits[0]['coverage']} across {len(cits)} block(s)"],
            })
    return answers


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Versioned Research KB QA Engine")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--stage", default="finalize", choices=("index", "prepare", "finalize"))
    ap.add_argument("--qa-plan", default=None)
    ap.add_argument("--task", default=None)
    args = ap.parse_args(argv)

    in_arg = Path(args.input)
    input_dir = in_arg.parent if in_arg.is_file() else in_arg
    work_dir = Path(args.work)
    out_dir = Path(args.out)
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    inv_path = work_dir / "inventory.json"
    if not inv_path.exists():
        INTAKE.run_intake(input_dir, work_dir, out_dir, CHALLENGE_ID)
    inventory = json.loads(inv_path.read_text(encoding="utf-8"))
    case_path = input_dir / "case.json"
    case = json.loads(case_path.read_text(encoding="utf-8-sig")) if case_path.exists() else {}
    case_id = inventory.get("case_id", "unknown")
    contract = inventory.get("output_contract", {"raw": None, "fields": {}})

    qa_plan = {}
    used_agent_plan = False
    plan_path = Path(args.qa_plan) if args.qa_plan else (work_dir / "qa_plan.json")
    if args.stage == "finalize" and plan_path.exists():
        qa_plan = json.loads(plan_path.read_text(encoding="utf-8"))
        used_agent_plan = True

    kb_index, docs, vgroups = build_index_and_manifest(
        input_dir, work_dir, out_dir, case, inventory, qa_plan.get("version_overrides")
    )
    if args.stage == "index":
        print(json.dumps({"ok": True, "stage": "index", "documents": len(docs), "blocks": len(kb_index["blocks"]), "cli": str(out_dir / "search_kb.py")}, ensure_ascii=False, indent=2))
        return 0

    questions = extract_questions(case)
    answers = qa_plan.get("answers") if (used_agent_plan and isinstance(qa_plan.get("answers"), list)) else build_fallback_answers(kb_index, questions)

    # Flatten evidence.csv and collect conflicts
    ev_rows = []
    all_conflicts = []
    for ans in answers:
        for c in ans.get("citations") or []:
            ev_rows.append({
                "question_id": ans.get("question_id"),
                "evidence_id": c.get("evidence_id"),
                "file_id": c.get("file_id"),
                "rel_path": c.get("rel_path"),
                "version": c.get("version"),
                "locator": c.get("locator"),
                "support_role": c.get("support_role"),
                "quote": c.get("quote"),
            })
        for cf in ans.get("conflicts") or []:
            all_conflicts.append({"question_id": ans.get("question_id"), **cf})

    write_csv(out_dir / "evidence.csv", ev_rows, [
        "question_id", "evidence_id", "file_id", "rel_path", "version", "locator", "support_role", "quote",
    ])

    unreadable_docs = [d for d in docs if not d["readable"]]
    status_val = "empty" if (not docs and not answers) else ("ok" if (used_agent_plan and not unreadable_docs) else "partial")
    uncertainty = list(qa_plan.get("uncertainty") or [])
    for ud in unreadable_docs:
        uncertainty.append({"kind": "unreadable_or_restricted_document", "file_id": ud["file_id"], "rel_path": ud["rel_path"], "detail": ud.get("extraction_warning") or "not readable"})
    if not used_agent_plan:
        uncertainty.append({"kind": "fallback_mode", "detail": "Deterministic lexical retrieval fallback used without agent qa_plan.json."})

    result = {
        "case_id": case_id,
        "challenge_id": CHALLENGE_ID,
        "skill_version": VERSION,
        "status": status_val,
        "summary": (
            f"Indexed {len(docs)} documents ({len(kb_index['blocks'])} paragraph blocks, {len(vgroups)} version group(s)); "
            f"answered {len(answers)} question(s) with {len(ev_rows)} verbatim citation(s), {len(all_conflicts)} conflict(s), "
            f"and runnable search_kb.py CLI."
        ),
        "counts": {
            "documents": len(docs),
            "readable_documents": sum(1 for d in docs if d["readable"]),
            "unreadable_documents": len(unreadable_docs),
            "indexed_blocks": len(kb_index["blocks"]),
            "version_groups": len(vgroups),
            "questions": len(answers),
            "answered_verified": sum(1 for a in answers if a.get("answer_status") == "answered_verified"),
            "conflicting_evidence": sum(1 for a in answers if a.get("answer_status") == "conflicting_evidence"),
            "not_in_library": sum(1 for a in answers if a.get("answer_status") == "not_in_library"),
            "citations": len(ev_rows),
        },
        "manifest_6dim": docs,
        "version_groups": vgroups,
        "answers": answers,
        "conflicts": all_conflicts,
        "search_cli": "search_kb.py",
        "kb_index_file": "kb_index.json",
        "operations_log": "operations.jsonl",
        "sources": inventory.get("files", []),
        "uncertainty": uncertainty,
        "change_records": [{"timestamp": now_iso(), "action": "finalize_versioned_kb_qa", "used_agent_plan": used_agent_plan}],
        "output_contract": contract.get("raw"),
    }

    overrides = qa_plan.get("contract_overrides") or {}
    if isinstance(overrides, dict):
        for k, v in overrides.items():
            result[k] = v
    for fk, fmeta in (contract.get("fields") or {}).items():
        if fk not in result:
            if fk in ("qa_results", "responses", "results"):
                result[fk] = answers
            elif fk in ("documents", "manifest", "files"):
                result[fk] = docs
            else:
                result[fk] = INTAKE.default_value_for_type(fmeta.get("type"))

    INTAKE.atomic_write_json(out_dir / "result.json", result)

    md = [
        f"# Versioned Knowledge Base Q&A Report — `{case_id}`",
        "",
        f"- **Status**: `{status_val}` | **Documents**: {len(docs)} (unreadable: {len(unreadable_docs)}) | **Blocks**: {len(kb_index['blocks'])} | **Questions**: {len(answers)}",
        "- **Reproducible Search CLI**: `python3 search_kb.py --index kb_index.json --query \"<terms>\"`",
        "",
    ]
    for ans in answers:
        md.append(f"## {ans.get('question_id')}: {ans.get('question')}")
        md.append(f"- **Status**: `{ans.get('answer_status')}` | **Version Scope**: `{ans.get('version_scope')}` | **Confidence**: `{ans.get('confidence')}`")
        if ans.get("version_note"):
            md.append(f"- **Version Note**: {ans['version_note']}")
        md.append(f"- **Answer**: {ans.get('answer_summary')}")
        if ans.get("citations"):
            md.append("- **Evidence Back-Links**:")
            for c in ans["citations"]:
                md.append(f"  - `{c.get('locator')}` ({c.get('support_role')}): \"{c.get('quote')}\"")
        if ans.get("conflicts"):
            md.append("- **Conflicts Surfaced**:")
            for cf in ans["conflicts"]:
                md.append(f"  - `{cf.get('conflict_id')}`: {cf.get('description')} (`{cf.get('resolution')}`)")
        if ans.get("missing_or_restricted"):
            md.append(f"- **Missing / Restricted**: {ans['missing_or_restricted']}")
        md.append("")
    INTAKE.atomic_write_text(out_dir / "answers.md", "\n".join(md))

    print(json.dumps({"ok": True, "case_id": case_id, "status": status_val, "counts": result["counts"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
