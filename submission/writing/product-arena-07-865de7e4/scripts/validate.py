#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the LaTeX Skill.

Checks content preservation against the supplied .tex, structural validity of
the emitted source, consistency of the compilation claim, artifact hashes and
contract preservation.  Exit code 1 on structural errors.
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
    errors, warnings, checks = [], [], {}
    if result is None:
        errors.append(f"result.json missing or invalid: {args.result}")
        return report(args.report, errors, warnings, checks, None)

    e, w = core.check_common(result, case)
    errors.extend(e)
    warnings.extend(w)
    for key in ("main_tex", "compilation", "static_checks", "preamble",
                "content_preserved", "status", "summary", "missing"):
        if key not in result:
            errors.append(f"missing top-level field: {key}")

    out = Path(args.result).parent
    tex_path = out / "main.tex"
    tex = ""
    if not tex_path.exists():
        errors.append("main.tex is missing")
    else:
        tex, _ = core.read_text(tex_path)
    checks["tex_chars"] = len(tex)

    if result.get("source_mode") == "supplied_tex" and tex:
        docs = core.discover_documents(case_path, case)
        original = None
        for d in docs:
            if d.kind == "tex" and (not result.get("source_name")
                                    or d.path == result.get("source_name")
                                    or Path(d.path).name == Path(result["source_name"]).name):
                original = d.text
                break
        if original is None:
            src = Path(str(result.get("source_name") or ""))
            if src.is_file():
                original, _ = core.read_text(src)
        if original is None:
            warnings.append("could not re-read the supplied .tex for the content check")
        else:
            before = engine.latex_to_text(original)
            after = engine.latex_to_text(tex)
            checks["content_similarity"] = core.similarity(before, after)
            if before != after:
                errors.append("body text changed relative to the supplied .tex")
            if result.get("content_preserved") is not True:
                errors.append("result does not assert content_preserved=true for supplied tex")
    elif result.get("source_mode") == "generated_from_manuscript":
        if not result.get("content_preserved"):
            warnings.append("generated LaTeX did not pass the text-level preservation check")

    static = engine.static_report(tex, out) if tex else {}
    checks["static_ok"] = static.get("ok")
    if tex and not static.get("ok"):
        errors.append("emitted main.tex fails static structural checks")
    for key in ("braces", "environments", "math", "document"):
        if tex and result.get("static_checks", {}).get(key) != static.get(key):
            warnings.append(f"result.static_checks.{key} differs from independent recheck")

    comp = result.get("compilation") or {}
    checks["compilation_status"] = comp.get("status")
    pdf = out / "main.pdf"
    if comp.get("status") == "success":
        if not pdf.exists():
            errors.append("compilation reports success but main.pdf is missing")
        elif pdf.read_bytes()[:5] != b"%PDF-":
            errors.append("main.pdf does not start with a PDF header")
        if not comp.get("engine"):
            errors.append("compilation reports success without naming an engine")
    elif comp.get("status") == "not_attempted_no_engine":
        if pdf.exists():
            warnings.append("main.pdf exists although compilation was not attempted")
        if comp.get("engine"):
            errors.append("no-engine status names an engine")
        if not any("not attempted" in str(u) or "no tex engine" in str(u).lower()
                   for u in result.get("uncertainty", [])):
            warnings.append("no-engine status is not explained in uncertainty")
    elif comp.get("status") == "failed":
        if pdf.exists():
            errors.append("compilation failed but main.pdf exists")
        if not comp.get("errors"):
            errors.append("compilation failed without diagnostics")
    else:
        errors.append(f"invalid compilation status: {comp.get('status')!r}")

    if tex:
        leftovers = engine.unescaped_ampersands(tex)
        if leftovers:
            errors.append(f"unescaped & remains outside tables: {leftovers[:3]}")
    if result.get("status") == "ok" and result.get("missing"):
        warnings.append("status=ok while missing is non-empty")
    if result.get("content_preserved") is False:
        warnings.append("content_preserved is false; inspect changes.diff")

    return report(args.report, errors, warnings, checks, result)


def report(path, errors, warnings, checks, result) -> int:
    payload = {"ok": not errors, "errors": errors, "warnings": warnings, "checks": checks}
    if path:
        core.jdump(path, payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
