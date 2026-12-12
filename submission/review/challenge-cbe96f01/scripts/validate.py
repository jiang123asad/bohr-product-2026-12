#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the citation/fact-check package."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import skillkit as K  # noqa: E402


def load_refs(case, input_dir):
    raw = K.as_records(case, ("references", "reference_list", "sources", "bibliography",
                              "refs", "cited_works"))
    refs = {}
    for i, rec in enumerate(raw):
        rid = str(K.first_value(rec, ("ref_id", "reference_id", "id", "key", "paper_id")) or f"R{i + 1}")
        text = str(K.first_value(rec, ("fulltext", "full_text", "text", "body", "content")) or "")
        abstract = str(K.first_value(rec, ("abstract", "summary")) or "")
        path = K.first_value(rec, ("path", "file", "fulltext_path", "source_path"))
        if path:
            candidate = Path(str(path))
            if not candidate.is_absolute():
                candidate = input_dir / str(path).replace("\\", "/")
            if candidate.exists():
                info = K.extract_text(candidate)
                if info.get("text"):
                    text = info["text"]
        if not text:
            text = abstract
        text_type = rec.get("text_type")
        if not text_type:
            text_type = "full_text" if path else ("abstract" if abstract else "title_only")
        refs[rid] = {
            "ref_id": rid,
            "index": str(rec.get("index") or rec.get("number") or rec.get("order") or i + 1),
            "text": text,
            "text_type": text_type,
            "doi": (str(rec.get("doi")).lower() if rec.get("doi") else None),
            "title": str(K.first_value(rec, ("title", "paper_title", "name")) or ""),
            "retracted": bool(rec.get("retracted", False)),
        }
    return refs


def resolve(marker, refs):
    marker = str(marker).strip()
    if marker.isdigit():
        for rid, ref in refs.items():
            if ref["index"] == marker:
                return rid
        return None
    low = marker.lower()
    for rid, ref in refs.items():
        if low == rid.lower() or (ref["doi"] and low == ref["doi"]):
            return rid
    m = re.match(r"([A-Za-z\-]+)\s+(\d{4})", marker)
    if m:
        return None  # author-year resolution is checked loosely below
    return None


def quote_in_ref(quote, ref_text):
    if not quote:
        return False
    return K.norm_ws(quote) in K.norm_ws(ref_text)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="/input/case.json")
    parser.add_argument("--result", default="/app/output/result.json")
    parser.add_argument("--report", default="")
    args = parser.parse_args(argv)

    errors, warnings = [], []
    result_path = Path(args.result)
    if not result_path.exists():
        print(json.dumps({"ok": False, "errors": ["result.json missing"], "warnings": []}))
        return 1
    result = json.loads(result_path.read_text(encoding="utf-8"))
    case_path = Path(args.input)
    if not case_path.exists():
        errors.append("case.json missing")
        case = {}
    else:
        case, err = K.load_case(case_path)
        if err:
            errors.append(err)
            case = {}
    input_dir = case_path.parent if case_path.exists() else Path(".")

    if result.get("status") not in ("ok", "partial", "empty", "error"):
        errors.append("invalid status")
    if str(result.get("case_id")) != str(K.get_case_id(case)):
        errors.append("case_id mismatch")
    if result.get("challenge_id") != "challenge-cbe96f01":
        errors.append("challenge_id mismatch")
    if K.get_contract(case) is not None and result.get("output_contract") != K.get_contract(case):
        errors.append("output_contract not preserved verbatim")

    refs = load_refs(case, input_dir)
    result_refs = {str(r.get("ref_id")): r for r in result.get("references") or []}
    if sorted(refs) != sorted(result_refs):
        errors.append(f"reference coverage mismatch: missing={sorted(set(refs) - set(result_refs))[:6]} "
                      f"extra={sorted(set(result_refs) - set(refs))[:6]}")
    checks = result.get("checks") or []
    statuses = ("supported", "partially_supported", "contradicted", "not_found", "unverifiable")
    for check in checks:
        cid = check.get("claim_id")
        status = check.get("status")
        if status not in statuses:
            errors.append(f"{cid}: invalid status {status}")
            continue
        ref_id = check.get("ref_id")
        ref = refs.get(str(ref_id)) if ref_id else None
        if ref_id and not ref:
            errors.append(f"{cid}: unknown ref_id {ref_id}")
        if ref_id and check.get("citation"):
            resolved = resolve(check["citation"], refs)
            if resolved and resolved != str(ref_id):
                errors.append(f"{cid}: citation {check['citation']} resolves to {resolved}, not {ref_id}")
        if status in ("supported", "partially_supported", "contradicted"):
            if not check.get("quote"):
                errors.append(f"{cid}: {status} without a verbatim quote")
            if not check.get("locator"):
                errors.append(f"{cid}: {status} without a locator")
            if ref:
                if not quote_in_ref(check.get("quote"), ref["text"]):
                    errors.append(f"{cid}: quote is not verbatim in {ref_id}")
                if check.get("basis") != ref["text_type"]:
                    errors.append(f"{cid}: basis {check.get('basis')} != {ref['text_type']}")
                if ref["text_type"] == "title_only":
                    errors.append(f"{cid}: title-only reference cannot support a claim")
                if not str(check.get("locator", "")).startswith(str(ref_id)):
                    errors.append(f"{cid}: locator does not start with ref id")
        if status in ("not_found", "unverifiable") and check.get("quote"):
            errors.append(f"{cid}: {status} must not carry a support quote")
        if status == "unverifiable":
            if check.get("ref_id") and check.get("reason") not in ("no_text_available",
                                                                   "retracted_reference",
                                                                   "no_sentence_extracted",
                                                                   "no_citation"):
                errors.append(f"{cid}: unverifiable reason {check.get('reason')} inconsistent")
            if not check.get("ref_id") and check.get("reason") != "reference_missing":
                errors.append(f"{cid}: missing reference should use reason reference_missing")
        if check.get("status") == "not_found" and check.get("reason") not in ("outcome_mismatch",
                                                                             "no_supporting_passage"):
            errors.append(f"{cid}: not_found reason inconsistent")
        cov = check.get("coverage")
        if cov is None or not (0 <= float(cov) <= 1):
            errors.append(f"{cid}: coverage out of range")

    counts = result.get("counts") or {}
    expected = {
        "claims": len(result.get("claims") or []),
        "citations": len(checks),
        "references": len(refs),
        "supported": sum(1 for c in checks if c.get("status") == "supported"),
        "partially_supported": sum(1 for c in checks if c.get("status") == "partially_supported"),
        "contradicted": sum(1 for c in checks if c.get("status") == "contradicted"),
        "not_found": sum(1 for c in checks if c.get("status") == "not_found"),
        "unverifiable": sum(1 for c in checks if c.get("status") == "unverifiable"),
    }
    for key, value in expected.items():
        if counts.get(key) != value:
            errors.append(f"counts.{key}={counts.get(key)} != {value}")

    integrity = result.get("integrity") or {}
    used = {str(c.get("ref_id")) for c in checks if c.get("ref_id")}
    uncited = [rid for rid in refs if rid not in used]
    if sorted(uncited) != sorted(integrity.get("uncited_references") or []):
        errors.append("uncited_references does not recompute")
    dangling = [c for c in checks if c.get("reason") == "reference_missing"]
    if len(dangling) != len(integrity.get("dangling_citations") or []):
        errors.append("dangling_citations does not recompute")
    if len(dangling) != counts.get("dangling_citations"):
        errors.append("counts.dangling_citations mismatch")
    retracted = [rid for rid, ref in refs.items() if ref["retracted"]]
    if sorted(retracted) != sorted(integrity.get("retracted_references") or []):
        errors.append("retracted_references does not recompute")
    doi_groups = {}
    for rid, ref in refs.items():
        if ref["doi"]:
            doi_groups.setdefault(ref["doi"], []).append(rid)
    expected_dups = [sorted(v) for v in doi_groups.values() if len(v) > 1]
    actual_dups = [sorted(g.get("member_ids") or []) for g in integrity.get("duplicate_reference_groups") or []]
    if len(expected_dups) != len(actual_dups):
        errors.append("duplicate_reference_groups does not match DOI groups")

    # Claims coverage.
    proposal = case.get("manuscript") or case.get("paper") or case.get("document") or {}
    raw_claims = proposal.get("claims") if isinstance(proposal, dict) else None
    if isinstance(raw_claims, list) and raw_claims:
        input_claim_ids = []
        for i, c in enumerate(raw_claims):
            if isinstance(c, dict):
                input_claim_ids.append(str(c.get("claim_id") or c.get("id") or f"K{i + 1}"))
            else:
                input_claim_ids.append(f"K{i + 1}")
        out_claim_ids = [str(c.get("claim_id")) for c in result.get("claims") or []]
        if input_claim_ids != out_claim_ids:
            errors.append(f"claim coverage mismatch: {input_claim_ids} vs {out_claim_ids}")

    report = {"ok": not errors, "errors": errors, "warnings": warnings,
              "checked": {"claims": len(result.get("claims") or []),
                          "citations": len(checks), "references": len(refs),
                          "supported": expected["supported"],
                          "contradicted": expected["contradicted"]}}
    if errors:
        result["validation"] = {"ok": False, "errors": errors}
        K.write_json(result_path, result)
    if args.report:
        K.write_json(Path(args.report), report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
