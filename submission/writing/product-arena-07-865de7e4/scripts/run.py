#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LaTeX authoring / repair / compilation Skill.

Reads a supplied ``.tex`` project (or a manuscript that must be converted to
LaTeX), preserves the author's body text, repairs only structural defects that
are recorded in a diff, and compiles when a TeX engine is installed.  If no
engine exists the Skill performs static validation and says so explicitly; it
never claims a PDF was produced.

Outputs: ``main.tex``, ``preamble.json``, ``compile_report.json``,
``changes.diff`` (when repaired), ``main.pdf`` (only after a successful
compile) and ``result.json``.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402

CHALLENGE_ID = "product-arena-07-865de7e4"
DEFAULT_CLASS = "article"
ENGINE_ORDER = ["latexmk", "pdflatex", "xelatex", "lualatex"]

PACKAGE_HINTS = [
    (r"\\includegraphics", "graphicx", "graphics inclusion"),
    (r"\\(?:toprule|midrule|bottomrule|multicolumn)", "booktabs", "booktabs rules"),
    (r"\\mathbb", "amssymb", "blackboard-bold symbols"),
    (r"\\text\{", "amsmath", "\\text inside mathematics"),
    (r"\\SI(?:range)?\{", "siunitx", "SI units"),
    (r"\\href\{|\\url\{", "hyperref", "hyperlinks"),
    (r"\\begin\{algorithm", "algorithm", "algorithm float"),
    (r"\\begin\{algorithmic", "algpseudocode", "algorithm pseudocode"),
    (r"\\begin\{tikzpicture", "tikz", "TikZ figure"),
    (r"\\begin\{longtable", "longtable", "long table"),
    (r"\\begin\{threeparttable", "threeparttable", "table notes"),
    (r"\\usepackage\{natbib\}|\\citep\{|\\citet\{", "natbib", "author-year citations"),
]


# ---------------------------------------------------------------------------
# static analysis
# ---------------------------------------------------------------------------

def strip_comments(tex: str) -> str:
    """Blank out % comments while preserving string length and line numbers."""
    chars = list(tex)
    in_comment = False
    for i, ch in enumerate(tex):
        if in_comment:
            if ch == "\n":
                in_comment = False
            else:
                chars[i] = " "
        elif ch == "%" and (i == 0 or tex[i - 1] != "\\"):
            chars[i] = " "
            in_comment = True
    return "".join(chars)


def brace_balance(tex: str) -> dict:
    clean = strip_comments(tex)
    depth = 0
    first_negative = None
    line = 1
    for i, ch in enumerate(clean):
        if ch == "\n":
            line += 1
        if ch == "\\":
            continue
        # escaped braces were consumed as pairs by strip_comments, but the
        # following character may still be a brace; skip it explicitly
        if i > 0 and clean[i - 1] == "\\":
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0 and first_negative is None:
                first_negative = line
    return {"balanced": depth == 0 and first_negative is None,
            "depth": depth, "first_extra_closing_line": first_negative}


def environment_check(tex: str) -> dict:
    clean = strip_comments(tex)
    stack: list[tuple[str, int]] = []
    errors = []
    line = 1
    for m in re.finditer(r"\\(begin|end)\{([^}]+)\}", clean):
        line = clean.count("\n", 0, m.start()) + 1
        kind, name = m.group(1), m.group(2).strip()
        if kind == "begin":
            stack.append((name, line))
        else:
            if not stack:
                errors.append({"kind": "extra_end", "environment": name, "line": line})
                continue
            if stack[-1][0] == name:
                stack.pop()
            else:
                # find the nearest matching begin
                idx = next((k for k in range(len(stack) - 1, -1, -1)
                            if stack[k][0] == name), None)
                if idx is None:
                    errors.append({"kind": "extra_end", "environment": name, "line": line})
                else:
                    for unclosed, uline in stack[idx + 1:]:
                        errors.append({"kind": "missing_end", "environment": unclosed,
                                       "line": uline})
                    stack = stack[:idx]
    for name, uline in stack:
        if name != "document":
            errors.append({"kind": "missing_end", "environment": name, "line": uline})
    return {"ok": not errors, "errors": errors, "open": stack}


def math_check(tex: str) -> dict:
    clean = strip_comments(tex)
    clean = re.sub(r"\\begin\{(equation\*?|align\*?|gather\*?|multline\*?|eqnarray\*?)\}.*?\\end\{\1\}",
                   "", clean, flags=re.DOTALL)
    dollars = len(re.findall(r"(?<!\\)\$", clean))
    display_open = len(re.findall(r"(?<!\\)\\\[", clean))
    display_close = len(re.findall(r"(?<!\\)\\\]", clean))
    left = len(re.findall(r"\\left(?![a-zA-Z])", clean))
    right = len(re.findall(r"\\right(?![a-zA-Z])", clean))
    return {"dollar_balanced": dollars % 2 == 0,
            "display_balanced": display_open == display_close,
            "left_right_balanced": left == right,
            "dollars": dollars, "display_open": display_open,
            "display_close": display_close, "left": left, "right": right}


def split_document(tex: str) -> dict:
    begin = re.search(r"\\begin\{document\}", tex)
    end = re.search(r"\\end\{document\}", tex)
    if not begin:
        return {"preamble": "", "body": tex, "postamble": "", "has_begin": False,
                "has_end": bool(end)}
    preamble = tex[:begin.start()]
    body_start = begin.end()
    body_end = end.start() if end and end.start() > body_start else len(tex)
    body = tex[body_start:body_end]
    postamble = tex[end.end():] if end and end.start() > body_start else ""
    return {"preamble": preamble, "body": body, "postamble": postamble,
            "has_begin": True, "has_end": bool(end and end.start() > body_start)}


def latex_to_text(tex: str) -> str:
    """Approximate plain text for content-preservation checks."""
    body = split_document(tex)["body"]
    text = strip_comments(body)
    text = re.sub(r"\\(?:begin|end)\{[^}]+\}", " ", text)
    text = re.sub(r"\\(?:section|subsection|subsubsection|paragraph|chapter|title|author|date|caption)\*?\{([^{}]*)\}", r" \1 ", text)
    text = re.sub(r"\\(?:label|ref|eqref|cite[a-zA-Z]*|includegraphics)\*?(?:\[[^\]]*\])?\{[^}]*\}", " ", text)
    text = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?", " ", text)
    text = text.replace("{", " ").replace("}", " ")
    for src, dst in (("\\&", "&"), ("\\%", "%"), ("\\_", "_"), ("\\#", "#"),
                     ("\\$", "$"), ("\\", " ")):
        text = text.replace(src, dst)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def parse_preamble(tex: str) -> dict:
    pre = split_document(tex)["preamble"]
    m = re.search(r"\\documentclass(?:\[([^\]]*)\])?\{([^}]+)\}", pre)
    docclass = m.group(2) if m else None
    options = m.group(1) if m else None
    packages = []
    for pm in re.finditer(r"\\usepackage(?:\[([^\]]*)\])?\{([^}]+)\}", pre):
        for name in pm.group(2).split(","):
            packages.append({"name": name.strip(), "options": (pm.group(1) or "").strip(),
                             "source": "author"})
    return {"documentclass": docclass, "class_options": options, "packages": packages,
            "preamble": pre}


def required_packages(tex: str) -> list[dict]:
    needed = []
    present = {p["name"] for p in parse_preamble(tex)["packages"]}
    for pattern, package, reason in PACKAGE_HINTS:
        if re.search(pattern, tex) and package not in present:
            needed.append({"name": package, "reason": reason})
    return needed


def bib_keys(tex_dir: Path, tex: str) -> tuple[set[str], list[str]]:
    keys, files = set(), []
    # An inline thebibliography is a complete bibliography for static checks.
    for m in re.finditer(r"\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}", tex):
        keys.add(m.group(1).strip())
    refs = re.findall(r"\\bibliography\{([^}]+)\}", tex)
    for group in refs:
        for name in group.split(","):
            name = name.strip()
            for candidate in (tex_dir / (name + ".bib"), tex_dir / name):
                if candidate.is_file():
                    files.append(str(candidate))
                    content, _ = core.read_text(candidate)
                    keys.update(m.group(1).strip() for m in
                                re.finditer(r"@\w+\s*\{\s*([^,\s]+)\s*,", content))
    for path in sorted(tex_dir.glob("*.bib")):
        if str(path) not in files:
            content, _ = core.read_text(path)
            keys.update(m.group(1).strip() for m in
                        re.finditer(r"@\w+\s*\{\s*([^,\s]+)\s*,", content))
            files.append(str(path))
    return keys, files


def cited_keys(tex: str) -> set[str]:
    keys = set()
    for m in re.finditer(r"\\cite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{([^}]+)\}", tex):
        for key in m.group(1).split(","):
            if key.strip():
                keys.add(key.strip())
    return keys


def refs_and_labels(tex: str) -> tuple[set[str], set[str]]:
    clean = strip_comments(tex)
    refs = {m.group(1).strip() for m in re.finditer(r"\\(?:ref|eqref|autoref|pageref)\{([^}]+)\}", clean)}
    labels = {m.group(1).strip() for m in re.finditer(r"\\label\{([^}]+)\}", clean)}
    return refs, labels


def graphics_files(tex: str) -> list[str]:
    out = []
    for m in re.finditer(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", tex):
        out.append(m.group(1).strip())
    return out


def unescaped_ampersands(tex: str) -> list[dict]:
    """Find & outside tabular/align/matrix environments (a common fatal error)."""
    clean = strip_comments(tex)
    protected = re.compile(
        r"\\begin\{(tabular\*?|tabularx|longtable|array|align\*?|aligned|gather\*?|"
        r"split|matrix|pmatrix|bmatrix|vmatrix|Vmatrix|cases)\}.*?"
        r"\\end\{\1\}", re.DOTALL)
    spans = [(m.start(), m.end()) for m in protected.finditer(clean)]
    out = []
    for m in re.finditer(r"(?<!\\)&", clean):
        if not any(a <= m.start() < b for a, b in spans):
            out.append({"offset": m.start(),
                        "line": clean.count("\n", 0, m.start()) + 1,
                        "context": clean[max(0, m.start() - 40):m.start() + 40].replace("\n", " ")})
    return out


def static_report(tex: str, tex_dir: Path) -> dict:
    braces = brace_balance(tex)
    envs = environment_check(tex)
    math = math_check(tex)
    doc = split_document(tex)
    clean_tex = strip_comments(tex)
    bib, bib_files = bib_keys(tex_dir, tex)
    cites = cited_keys(tex) if bib or "\\cite" in tex else set()
    refs, labels = refs_and_labels(tex)
    graphics = graphics_files(tex)
    missing_graphics = [g for g in graphics
                        if not any((tex_dir / (g + ext)).exists()
                                   for ext in ("", ".pdf", ".png", ".jpg", ".jpeg", ".eps", ".svg"))]
    pre = parse_preamble(tex)
    return {
        "braces": braces,
        "environments": envs,
        "math": math,
        "document": {"has_begin": doc["has_begin"], "has_end": doc["has_end"],
                     "documentclass": pre["documentclass"]},
        "citations": {"cited_keys": sorted(cites), "bib_keys": sorted(bib),
                      "missing_keys": sorted(cites - bib), "bib_files": bib_files},
        "references": {"refs": sorted(refs), "labels": sorted(labels),
                       "undefined_refs": sorted(refs - labels),
                       "duplicate_labels": sorted({l for l in labels
                                                   if len(re.findall(r"\\label\{" + re.escape(l) + r"\}", clean_tex)) > 1})},
        "graphics": {"requested": graphics, "missing": missing_graphics},
        "ampersands": unescaped_ampersands(tex),
        "ok": bool(braces["balanced"] and envs["ok"] and math["dollar_balanced"]
                   and math["display_balanced"] and doc["has_begin"] and doc["has_end"]),
    }


# ---------------------------------------------------------------------------
# repair
# ---------------------------------------------------------------------------

def close_environments(tex: str) -> tuple[str, list[dict]]:
    """Insert missing \\end{...} immediately before \\end{document}."""
    report = environment_check(tex)
    if report["ok"]:
        return tex, []
    changes = []
    missing = [e for e in report["errors"] if e["kind"] == "missing_end"]
    if not missing:
        return tex, changes
    # group by environment, preserve stack order
    closes = []
    seen = []
    for err in missing:
        if err["environment"] not in seen:
            seen.append(err["environment"])
            closes.append(err)
    insertion = "\n".join(f"\\end{{{e['environment']}}}" for e in reversed(closes)) + "\n"
    idx = tex.rfind("\\end{document}")
    if idx == -1:
        tex2 = tex.rstrip() + "\n" + insertion
    else:
        tex2 = tex[:idx] + insertion + tex[idx:]
    for err in closes:
        changes.append({"kind": "insert_end", "environment": err["environment"],
                        "line": err["line"], "reason": "environment opened but not closed"})
    return tex2, changes


def escape_text_ampersands(tex: str) -> tuple[str, list[dict]]:
    issues = unescaped_ampersands(tex)
    if not issues:
        return tex, []
    # rebuild by offsets, from the end
    out = tex
    changes = []
    for issue in sorted(issues, key=lambda x: x["offset"], reverse=True):
        off = issue["offset"]
        if out[off] == "&":
            out = out[:off] + "\\&" + out[off + 1:]
            changes.append({"kind": "escape_ampersand", "line": issue["line"],
                            "reason": "unescaped & outside a table/alignment"})
    return out, changes


def ensure_document(tex: str, case: dict) -> tuple[str, list[dict]]:
    changes = []
    if "\\documentclass" not in tex:
        cls = str(case.get("documentclass") or case.get("template") or DEFAULT_CLASS)
        tex = f"\\documentclass[11pt]{{{cls}}}\n" + tex
        changes.append({"kind": "add_documentclass", "value": cls,
                        "reason": "supplied source had no document class"})
    if "\\begin{document}" not in tex:
        idx = tex.find("\\end{document}")
        if idx == -1:
            tex = tex.rstrip() + "\n\\begin{document}\n\\end{document}\n"
        else:
            tex = tex[:idx] + "\\begin{document}\n" + tex[idx:]
        changes.append({"kind": "add_begin_document", "reason": "no \\begin{document}"})
    if "\\end{document}" not in tex:
        tex = tex.rstrip() + "\n\\end{document}\n"
        changes.append({"kind": "add_end_document", "reason": "no \\end{document}"})
    return tex, changes


def ensure_preamble(tex: str) -> tuple[str, list[dict]]:
    needed = required_packages(tex)
    if not needed:
        return tex, []
    additions = "\n".join(f"\\usepackage{{{p['name']}}}" for p in needed)
    idx = tex.find("\\begin{document}")
    if idx == -1:
        return tex, []
    tex = tex[:idx] + additions + "\n" + tex[idx:]
    return tex, [{"kind": "add_package", "package": p["name"],
                  "reason": p["reason"]} for p in needed]


def clean_duplicate_labels(tex: str) -> tuple[str, list[dict]]:
    seen, changes = set(), []
    def repl(m):
        key = m.group(1)
        if key in seen:
            changes.append({"kind": "duplicate_label", "label": key,
                            "reason": "duplicate label commented out to avoid multiply-defined warning"})
            return "% \\label{" + key + "}  % duplicate label removed"
        seen.add(key)
        return m.group(0)
    return re.sub(r"\\label\{([^}]+)\}", repl, tex), changes


def markdown_to_latex(md: str, case: dict) -> str:
    title = str(case.get("title") or "").strip()
    author = str(case.get("author") or "").strip()
    out = ["\\documentclass[11pt]{article}",
           "\\usepackage[T1]{fontenc}",
           "\\usepackage[utf8]{inputenc}",
           "\\usepackage{amsmath,amssymb}",
           "\\usepackage{graphicx}",
           "\\usepackage{hyperref}"]
    if title:
        out.append("\\title{" + escape_latex(title) + "}")
    if author:
        out.append("\\author{" + escape_latex(author) + "}")
    out.append("\\date{}")
    out.append("\\begin{document}")
    if title:
        out.append("\\maketitle")
    in_list = False
    for block in core.split_paragraphs(md):
        heading = re.match(r"^(#{1,3})\s+(.*)$", block)
        if heading:
            if in_list:
                out.append("\\end{itemize}")
                in_list = False
            level = len(heading.group(1))
            cmd = {1: "section", 2: "subsection", 3: "subsubsection"}[level]
            out.append(f"\\{cmd}{{{escape_latex(heading.group(2))}}}")
            continue
        lines = block.splitlines()
        if all(re.match(r"^\s*[-*]\s+", line) for line in lines if line.strip()):
            if not in_list:
                out.append("\\begin{itemize}")
                in_list = True
            for line in lines:
                item = re.sub(r"^\s*[-*]\s+", "", line)
                out.append("\\item " + escape_latex(item))
            continue
        if in_list:
            out.append("\\end{itemize}")
            in_list = False
        out.append(escape_latex(block))
        out.append("")
    if in_list:
        out.append("\\end{itemize}")
    out.append("\\end{document}")
    return "\n".join(out) + "\n"


def escape_latex(text: str) -> str:
    text = text.replace("\\", "\\textbackslash{}")
    for ch, rep in (("&", "\\&"), ("%", "\\%"), ("$", "\\$"), ("#", "\\#"),
                    ("_", "\\_"), ("{", "\\{"), ("}", "\\}"),
                    ("~", "\\textasciitilde{}"), ("^", "\\textasciicircum{}")):
        text = text.replace(ch, rep)
    return text


# ---------------------------------------------------------------------------
# compilation
# ---------------------------------------------------------------------------

def find_engine(preferred: str | None = None) -> dict:
    candidates = []
    if preferred:
        candidates.append(preferred)
    candidates.extend(ENGINE_ORDER)
    for name in candidates:
        if not name:
            continue
        path = shutil.which(name)
        if path:
            return {"name": name, "path": path, "available": True}
    return {"name": None, "path": None, "available": False}


def parse_log(log: str) -> list[dict]:
    errors = []
    for line in log.splitlines():
        m = re.match(r"^(.*?):(\d+):\s*(.*)$", line.strip())
        if m and (m.group(3).startswith("!") or "error" in m.group(3).lower()):
            errors.append({"file": m.group(1), "line": int(m.group(2)),
                           "message": m.group(3).strip(), "kind": "error"})
            continue
        if line.startswith("! "):
            errors.append({"file": None, "line": None, "message": line[2:].strip(),
                           "kind": "error"})
    for line in log.splitlines():
        if "Warning: Reference" in line or "Warning: Citation" in line:
            errors.append({"file": None, "line": None, "message": line.strip(),
                           "kind": "warning"})
        elif "Package" in line and "Error" in line:
            errors.append({"file": None, "line": None, "message": line.strip(),
                           "kind": "error"})
    # keep first 80 diagnostics, deterministic
    return errors[:80]


def compile_tex(tex_path: Path, engine: dict, work_dir: Path, timeout: int = 120) -> dict:
    if not engine.get("available"):
        return {"attempted": False, "status": "not_attempted_no_engine",
                "engine": None, "returncode": None, "pdf": None,
                "errors": [], "warnings": [],
                "message": "No TeX engine (latexmk/pdflatex/xelatex/lualatex) was found on PATH."}
    build = Path(tempfile.mkdtemp(prefix="latex-build-", dir=str(work_dir)))
    # copy the project next to the tex file
    src_dir = tex_path.parent
    for path in src_dir.rglob("*"):
        if path.is_file() and not any(part.startswith(".") for part in path.parts):
            rel = path.relative_to(src_dir)
            target = build / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
    main_name = tex_path.name
    if not (build / main_name).exists():
        shutil.copy2(tex_path, build / main_name)
    name = engine["name"]
    if name == "latexmk":
        cmd = [engine["path"], "-pdf", "-interaction=nonstopmode",
               "-halt-on-error", "-file-line-error", main_name]
    else:
        cmd = [engine["path"], "-interaction=nonstopmode", "-halt-on-error",
               "-file-line-error", main_name]
    records = []
    success = False
    for run_no in (1, 2):
        try:
            proc = subprocess.run(cmd, cwd=str(build), capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=timeout)
            records.append({"run": run_no, "returncode": proc.returncode,
                            "stdout_tail": (proc.stdout or "")[-3000:],
                            "stderr_tail": (proc.stderr or "")[-2000:]})
            log_path = build / (Path(main_name).stem + ".log")
            log = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
            errors = parse_log(log)
            if proc.returncode == 0 and not any(e["kind"] == "error" for e in errors):
                success = True
            else:
                break
        except subprocess.TimeoutExpired:
            records.append({"run": run_no, "returncode": None, "timeout": True})
            break
    pdf_src = build / (Path(main_name).stem + ".pdf")
    pdf_ok = pdf_src.exists() and pdf_src.read_bytes()[:5] == b"%PDF-"
    log_path = build / (Path(main_name).stem + ".log")
    log = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
    errors = parse_log(log)
    return {
        "attempted": True,
        "status": "success" if (success and pdf_ok) else "failed",
        "engine": name,
        "engine_path": engine["path"],
        "command": " ".join(cmd),
        "returncode": records[-1]["returncode"] if records else None,
        "runs": len(records),
        "pdf": str(pdf_src) if pdf_ok else None,
        "pdf_valid": pdf_ok,
        "errors": [e for e in errors if e["kind"] == "error"],
        "warnings": [e for e in errors if e["kind"] == "warning"],
        "message": ("Compiled successfully." if (success and pdf_ok)
                    else "Compilation did not produce a valid PDF; see errors."),
    }


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def locate_tex(case: dict, docs: list[core.Doc]) -> tuple[str | None, str | None, list[str]]:
    notes = []
    explicit = None
    for key in ("main_tex", "main_file", "tex_file", "latex_file", "source_file"):
        val = case.get(key)
        if isinstance(val, str) and val.strip():
            explicit = val.strip()
            break
    tex_docs = [d for d in docs if d.kind == "tex"]
    if explicit:
        for d in tex_docs:
            if d.path and (Path(d.path).name == Path(explicit).name or d.path.endswith(explicit)):
                return d.text, d.path, notes
        p = Path(explicit)
        if p.is_file():
            text, _ = core.read_text(p)
            return text, str(p), notes
        notes.append(f"declared main tex not found: {explicit}")
    for d in tex_docs:
        if "\\documentclass" in d.text:
            return d.text, d.path, notes
    if tex_docs:
        return tex_docs[0].text, tex_docs[0].path, notes
    for key in ("latex", "tex", "source", "manuscript"):
        val = case.get(key)
        if isinstance(val, str) and ("\\documentclass" in val or "\\begin{" in val):
            return val, None, notes
    return None, None, notes


def copy_support_files(src_dir: Path, out_dir: Path, tex: str) -> list[str]:
    """Copy .bib/.cls/.sty and referenced graphics so the output is buildable."""
    copied = []
    if not src_dir.is_dir():
        return copied
    for suffix in ("*.bib", "*.cls", "*.sty"):
        for path in src_dir.glob(suffix):
            target = out_dir / path.name
            if not target.exists():
                shutil.copy2(path, target)
                copied.append(path.name)
    for gfx in graphics_files(tex):
        for ext in ("", ".pdf", ".png", ".jpg", ".jpeg", ".eps", ".svg"):
            path = src_dir / (gfx + ext)
            if path.is_file():
                target = out_dir / path.relative_to(src_dir)
                target.parent.mkdir(parents=True, exist_ok=True)
                if not target.exists():
                    shutil.copy2(path, target)
                    copied.append(str(path.relative_to(src_dir)))
                break
    return copied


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
    result = core.new_result(case, CHALLENGE_ID, case_id, status="ok")
    result.update({"main_tex": "", "compilation": {}, "static_checks": {},
                   "preamble": {}, "content_preserved": None,
                   "missing": [], "uncertainty": [], "changes": []})

    tex, tex_path, notes = locate_tex(case, docs)
    if not tex:
        # try a Markdown / text manuscript and convert it
        source_text = ""
        source_name = None
        for d in docs:
            if d.kind in ("md", "markdown", "txt", "text") and d.text.strip():
                source_text, source_name = d.text, d.path or d.doc_id
                break
        if not source_text:
            for key in ("manuscript", "text", "content", "draft"):
                val = case.get(key)
                if isinstance(val, str) and val.strip():
                    source_text, source_name = val, "case.json:" + key
                    break
        if not source_text:
            result["status"] = "empty"
            result["summary"] = "No LaTeX source and no convertible manuscript were supplied."
            result["missing"] = ["latex_source", "manuscript"]
            result["uncertainty"] = ["Nothing was fabricated; provide a .tex file or manuscript text."]
            jdump_result(ctx, result, [])
            return 0
        tex = markdown_to_latex(source_text, case)
        result["source_mode"] = "generated_from_manuscript"
        result["source_name"] = source_name
        result["changes"].append(core.base_change(
            "convert_manuscript", f"generated LaTeX from {source_name}"))
    else:
        result["source_mode"] = "supplied_tex"
        result["source_name"] = tex_path
        if tex_path:
            source_doc = next((d for d in docs if d.path == tex_path), None)
            result["source_sha256"] = source_doc.sha256 if source_doc else core.sha256_file(tex_path)

    original_tex = tex
    changes: list[dict] = []
    tex, c = ensure_document(tex, case); changes.extend(c)
    tex, c = close_environments(tex); changes.extend(c)
    tex, c = clean_duplicate_labels(tex); changes.extend(c)
    tex, c = escape_text_ampersands(tex); changes.extend(c)
    tex, c = ensure_preamble(tex); changes.extend(c)

    out_tex = out / "main.tex"
    core.write_text(out_tex, tex)
    project_dir = Path(tex_path).parent if tex_path else out
    copied = copy_support_files(project_dir, out, tex)
    diff = core.unified_diff(original_tex, tex, "input.tex", "main.tex")
    if diff.strip():
        core.write_text(out / "changes.diff", diff)

    pre = parse_preamble(tex)
    preamble = {
        "documentclass": pre["documentclass"],
        "class_options": pre["class_options"],
        "packages": pre["packages"],
        "added_packages": [c for c in changes if c["kind"] == "add_package"],
        "engine": None,
        "engine_policy": "case engine -> latexmk -> pdflatex -> xelatex -> lualatex",
    }

    static = static_report(tex, out)
    result["static_checks"] = static
    result["preamble"] = preamble

    # content preservation: compare the supplied body with the emitted body
    if result["source_mode"] == "supplied_tex":
        result["content_preserved"] = latex_to_text(original_tex) == latex_to_text(tex)
        if not result["content_preserved"]:
            result["uncertainty"].append(
                "Plain-text projection of the body changed; inspect changes.diff before use.")
    else:
        plain_source = re.sub(r"^#{1,6}\s+", "", original_tex, flags=re.MULTILINE)
        plain_source = re.sub(r"^\s*[-*]\s+", "", plain_source, flags=re.MULTILINE)
        result["content_preserved"] = latex_to_text(tex) == core.norm_ws(plain_source)
        result["uncertainty"].append(
            "LaTeX was generated from plain text; content preservation is checked at text level, "
            "not against an author-supplied .tex source.")

    # compilation
    preferred = case.get("engine") or case.get("tex_engine")
    engine = find_engine(preferred if isinstance(preferred, str) else None)
    preamble["engine"] = engine.get("name")
    comp = compile_tex(out_tex, engine, ctx["work_dir"])
    if comp.get("pdf"):
        shutil.copy2(comp["pdf"], out / "main.pdf")
        comp["pdf"] = str(out / "main.pdf")
    result["compilation"] = comp
    if not engine.get("available"):
        result["uncertainty"].append(
            "No TeX engine was available, so compilation was not attempted. Static syntax and "
            "environment checks were performed instead; this is not proof of compilability.")
    elif comp["status"] != "success":
        result["uncertainty"].append(
            "Compilation was attempted and failed; diagnostics are in compile_report.json. "
            "The .tex is preserved for repair, and no PDF is claimed.")

    # missing bibliography entries and graphics are author decisions
    for key in static["citations"]["missing_keys"]:
        result["missing"].append(f"bib entry: {key}")
    for ref in static["references"]["undefined_refs"]:
        result["missing"].append(f"reference label: {ref}")
    for gfx in static["graphics"]["missing"]:
        result["missing"].append(f"graphics file: {gfx}")
    result["missing"].extend(notes)

    blocking_missing = (list(static["citations"]["missing_keys"])
                        + list(static["references"]["undefined_refs"]))
    if not case.get("allow_missing_graphics"):
        blocking_missing += list(static["graphics"]["missing"])
    ok = static["ok"] and not blocking_missing
    if result["source_mode"] == "supplied_tex" and not result.get("content_preserved"):
        ok = False
    result["status"] = "ok" if ok else "partial"
    result["main_tex"] = tex
    result["latex"] = tex
    result["summary"] = (
        f"{result['source_mode']}: {len(tex)} characters; static checks "
        f"{'pass' if static['ok'] else 'fail'}; compilation "
        f"{comp['status']} ({comp.get('engine') or 'no engine'}).")
    result["changes"].extend(changes)
    result["change_records"] = [core.base_change("read_source", result.get("source_name") or ""),
                                core.base_change("static_analysis", f"{len(changes)} repairs"),
                                core.base_change("compile", comp["status"])]

    write_reports(ctx, result)
    jdump_result(ctx, result)
    return 0


def write_reports(ctx: dict, result: dict) -> None:
    out = ctx["out_dir"]
    core.jdump(out / "preamble.json", result["preamble"])
    core.jdump(out / "compile_report.json", result["compilation"])
    lines = ["# Static LaTeX checks", "",
             f"- braces balanced: {result['static_checks']['braces']['balanced']}",
             f"- environments valid: {result['static_checks']['environments']['ok']}",
             f"- math delimiters balanced: {result['static_checks']['math']['dollar_balanced'] and result['static_checks']['math']['display_balanced']}",
             f"- document environment present: {result['static_checks']['document']['has_begin'] and result['static_checks']['document']['has_end']}",
             f"- undefined citations: {len(result['static_checks']['citations']['missing_keys'])}",
             f"- undefined references: {len(result['static_checks']['references']['undefined_refs'])}",
             f"- missing graphics: {len(result['static_checks']['graphics']['missing'])}",
             "",
             "## Compilation", "",
             f"- status: `{result['compilation'].get('status')}`",
             f"- engine: `{result['compilation'].get('engine')}`",
             f"- message: {result['compilation'].get('message')}", ""]
    if result["compilation"].get("errors"):
        lines.append("## Errors")
        for err in result["compilation"]["errors"][:20]:
            lines.append(f"- {err.get('file')}:{err.get('line')} {err.get('message')}")
    core.write_text(out / "compile_report.md", "\n".join(lines))


def jdump_result(ctx: dict, result: dict, extra_paths: list | None = None) -> dict:
    out = ctx["out_dir"]
    book = core.Artifacts(out)
    paths = [(out / "main.tex", "latex_source", "repaired or generated source"),
             (out / "preamble.json", "preamble", "declared document class and packages"),
             (out / "compile_report.json", "compile_report", "engine, diagnostics, PDF state"),
             (out / "compile_report.md", "compile_report", "human-readable checks")]
    if (out / "changes.diff").exists():
        paths.append((out / "changes.diff", "diff", "every structural repair"))
    if (out / "main.pdf").exists():
        paths.append((out / "main.pdf", "pdf", "only present if compilation succeeded"))
    return core.finalize(ctx, result, book, paths)


if __name__ == "__main__":
    raise SystemExit(main())
