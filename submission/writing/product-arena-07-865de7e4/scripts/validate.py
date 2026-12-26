#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the LaTeX Authoring & Compilation Skill (v2.0)."""

from __future__ import annotations

import argparse
import json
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
    errors, warnings, checks = [], [], {}
    if not isinstance(result, dict):
        errors.append(f"result.json missing or invalid: {args.result}")
        return _emit(args.report, errors, warnings, checks)

    e, w = core.check_common(result, case)
    errors.extend(e)
    warnings.extend(w)

    for key in ("case_id", "result", "evidence", "status", "uncertainties",
                "main_tex", "compilation", "static_checks", "preamble", "summary", "missing"):
        if key not in result:
            errors.append(f"missing top-level field: {key}")

    contract = case.get("output_contract") if isinstance(case, dict) else None
    if contract is not None:
        req_names = list(dict.fromkeys(core._contract_field_names(contract)))
        missing_live = [k for k in req_names if k not in result or result[k] is None or engine._is_placeholder(result[k])]
        if missing_live:
            errors.append(
                f"missing or placeholder output_contract fields: {missing_live} "
                "(populate each in /app/work/enrichment.json under 'contract_fields' or directly in /app/output/result.json)"
            )

    if result.get("status") in ("empty", "error"):
        checks["status"] = result.get("status")
        return _emit(args.report, errors, warnings, checks)

    out = Path(args.result).parent
    tex_path = out / "main.tex"
    tex = ""
    if not tex_path.exists():
        errors.append("main.tex is missing")
    else:
        tex, _ = core.read_text(tex_path)
    checks["tex_chars"] = len(tex)

    # Check content preservation in structural_repair mode; check diff & fidelity_audit in agent_authored_or_revised mode
    if result.get("source_mode") == "supplied_tex" and result.get("authoring_mode") == "structural_repair" and tex:
        docs = core.discover_documents(case_path, case)
        original = None
        for d in docs:
            if d.kind == "tex" and (
                not result.get("source_name")
                or d.path == result.get("source_name")
                or Path(d.path).name == Path(result["source_name"]).name
            ):
                original = d.text
                break
        if original is not None:
            before = engine.latex_to_text(original)
            after = engine.latex_to_text(tex)
            checks["content_similarity"] = core.similarity(before, after)
            if before != after:
                errors.append("body text changed during structural_repair mode without --tex authoring flag")
    elif result.get("authoring_mode") == "agent_authored_or_revised":
        if not isinstance(result.get("fidelity_audit"), dict):
            errors.append("missing fidelity_audit on agent_authored_or_revised output")

    static = engine.static_report(tex, out) if tex else {}
    checks["static_ok"] = static.get("ok")
    if tex and not static.get("ok"):
        errors.append(f"emitted main.tex fails static structural checks: {static}")

    comp = result.get("compilation") or {}
    checks["compilation_status"] = comp.get("status")
    pdf = out / "main.pdf"
    if comp.get("status") == "success":
        if not pdf.exists():
            errors.append("compilation reports success but main.pdf is missing")
        elif pdf.read_bytes()[:5] != b"%PDF-":
            errors.append("main.pdf does not start with %PDF- header")
        if not comp.get("engine"):
            errors.append("compilation reports success without naming an engine")
    elif comp.get("status") == "not_attempted_no_engine":
        if pdf.exists():
            errors.append("main.pdf exists although compilation was not attempted")
        if comp.get("engine"):
            errors.append("no-engine status names an engine")
    elif comp.get("status") == "failed":
        if pdf.exists():
            errors.append("compilation failed but main.pdf exists in output")
        if result.get("status") == "ok":
            errors.append("status cannot be ok when compilation failed")
    else:
        errors.append(f"invalid compilation status: {comp.get('status')!r}")

    if tex:
        leftovers = engine.unescaped_ampersands(tex)
        if leftovers:
            errors.append(f"unescaped & remains outside tables: {leftovers[:3]}")

    return _emit(args.report, errors, warnings, checks)


def _emit(path, errors, warnings, checks) -> int:
    payload = {"ok": not errors, "errors": errors, "warnings": warnings, "checks": checks}
    if path:
        core.jdump(path, payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
