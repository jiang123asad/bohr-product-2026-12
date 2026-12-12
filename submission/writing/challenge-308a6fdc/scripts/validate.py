#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the paper-writing Skill.

Re-reads the formal input, the produced result and every artifact, then checks
the invariants that make the manuscript auditable.  Exit code 1 means at least
one structural error; warnings do not fail the run.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402
import run as engine  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--report", default=None)
    args = ap.parse_args(argv)
    case_path = Path(args.input)
    if case_path.is_dir():
        case_path = case_path / "case.json"
    case = core.jload(case_path, {}) or {}
    result = core.jload(args.result, None)
    errors: list[str] = []
    warnings: list[str] = []
    checks: dict[str, object] = {}

    if result is None:
        errors.append(f"result.json missing or invalid: {args.result}")
        return report(args.report, errors, warnings, checks)

    common_errors, common_warnings = core.check_common(result, case)
    errors.extend(common_errors)
    warnings.extend(common_warnings)
    for key in ("case_id", "status", "summary", "artifacts", "sources",
                "uncertainty", "missing", "output_contract"):
        if key not in result:
            errors.append(f"missing top-level field: {key}")

    status = result.get("status")
    out_dir = Path(args.result).parent
    docs = core.discover_documents(case_path, case)
    materials, _ = engine.collect_materials(case, docs)
    material_ids = {m["id"] for m in materials}
    material_text = "\n".join(m["text"] for m in materials)
    checks["materials"] = len(materials)

    if status in ("ok", "partial"):
        manuscript_path = out_dir / "manuscript.md"
        if not manuscript_path.exists():
            errors.append("manuscript.md is missing")
            manuscript = ""
        else:
            manuscript, _ = core.read_text(manuscript_path)
        checks["manuscript_chars"] = len(manuscript)
        if len(manuscript.strip()) < 20:
            errors.append("manuscript.md is effectively empty")

        # required section headings
        headings = [m.group(2).strip() for m in
                    re.finditer(r"^(#{1,6})\s+(.*)$", manuscript, re.MULTILINE)]
        headings_canon = {engine.canonical_section(h).lower() for h in headings}
        for sec in result.get("sections", []):
            if sec.get("required", True) and sec["name"].lower() not in headings_canon:
                errors.append(f"required section heading missing: {sec['name']}")
        checks["sections"] = len(result.get("sections", []))

        rows = result.get("claim_ledger", [])
        checks["claims"] = len(rows)
        if not rows:
            errors.append("claim_ledger is empty")
        manuscript_sentences = 0
        in_body = False
        for line in manuscript.splitlines():
            if line.startswith("#"):
                in_body = not line.startswith("# ")
                continue
            if in_body and line.strip():
                manuscript_sentences += len(core.split_sentences(line))
        if rows and abs(manuscript_sentences - len(rows)) > 2:
            errors.append(
                f"claim ledger covers {len(rows)} sentences but manuscript has {manuscript_sentences}")
        checks["manuscript_sentences"] = manuscript_sentences

        supported = 0
        for row in rows:
            status_row = row.get("support_status")
            if status_row not in ("supported", "author_decision", "unknown", "unsupported"):
                errors.append(f"{row.get('claim_id')}: invalid support_status {status_row!r}")
            if status_row == "supported":
                supported += 1
                if not row.get("source_id"):
                    errors.append(f"{row.get('claim_id')}: supported claim has no source_id")
                elif row["source_id"] not in material_ids:
                    errors.append(f"{row.get('claim_id')}: unknown source_id {row['source_id']}")
                quote = core.norm_ws(row.get("source_quote", ""))
                if not quote:
                    errors.append(f"{row.get('claim_id')}: supported claim has no source_quote")
                elif quote not in core.norm_ws(material_text):
                    warnings.append(
                        f"{row.get('claim_id')}: source_quote is not verbatim in any material")
                if not row.get("source_locator"):
                    errors.append(f"{row.get('claim_id')}: supported claim has no source_locator")
            elif status_row == "unsupported":
                warnings.append(f"{row.get('claim_id')}: unsupported sentence needs author input")
        checks["supported_claims"] = supported
        if rows and supported == 0:
            errors.append("no supported claims: manuscript is not traceable")

        # independent numeric check
        def numbers(text: str) -> set[str]:
            return set(core.extract_numbers(text))

        mat_nums = numbers(material_text)
        man_nums = numbers(manuscript)
        extra = sorted(man_nums - mat_nums)
        checks["unsupported_numbers"] = extra
        if extra:
            errors.append(f"manuscript numbers absent from materials: {extra[:10]}")

        # citations may only come from supplied metadata or explicit placeholders
        supplied = {engine.format_citation(m) for m in materials if engine.format_citation(m)}
        for cite in core.extract_citations(manuscript):
            if "CITATION NEEDED" in cite:
                warnings.append(f"unresolved citation placeholder: {cite}")
            elif cite not in supplied:
                warnings.append(f"citation not found in supplied metadata: {cite}")
        doi_in_manuscript = set(re.findall(r"\b10\.\d{4,9}/[^\s,;)\]]+", manuscript))
        input_blob = json.dumps(case, ensure_ascii=False) + "\n" + material_text
        invented_dois = sorted(d for d in doi_in_manuscript if d not in input_blob)
        if invented_dois:
            errors.append(f"DOI not present in input: {invented_dois}")

        # explicit placeholders must be listed as missing
        placeholders = re.findall(r"\[AUTHOR INPUT NEEDED:[^\]]*\]", manuscript)
        checks["author_placeholders"] = len(placeholders)
        if placeholders and not result.get("missing"):
            warnings.append("manuscript contains AUTHOR INPUT NEEDED placeholders not listed in missing")

    elif status == "empty":
        if (out_dir / "manuscript.md").exists():
            warnings.append("status=empty but manuscript.md exists")
        if materials:
            errors.append("status=empty although readable materials were supplied")
    elif status == "error":
        if materials and result.get("missing") == []:
            warnings.append("status=error with readable materials; verify the reported failure")

    return report(args.report, errors, warnings, checks, result)


def report(path, errors, warnings, checks, result=None) -> int:
    payload = {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "checks": checks,
        "validated_case_id": (result or {}).get("case_id") if isinstance(result, dict) else None,
    }
    if path:
        core.jdump(path, payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
