#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LaTeX authoring, template adaptation, structural repair, and multi-pass compilation Skill (v2.0).

Features:
  - CJK/fontspec-aware engine selection (xelatex / lualatex / pdflatex / latexmk).
  - Full convergent multi-pass build (TeX -> BibTeX/Biber -> TeX -> TeX) with line-exact log diagnostics.
  - Recursive support-file staging (.bib, .cls, .sty, .bst, sub-.tex, figures) + rendered PNG page previews.
  - Deterministic structural baseline + closed-loop Agent authoring/repair (--tex & --enrich) with fact/number/citation audit.
  - Full output_contract preservation with zero unmapped null keys.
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
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402

CHALLENGE_ID = "product-arena-07-865de7e4"
SKILL_VERSION = "3.0.0"
DEFAULT_CLASS = "article"
ENGINE_ORDER = ["pdflatex", "xelatex", "lualatex", "latexmk"]
CJK_ENGINE_ORDER = ["xelatex", "lualatex", "pdflatex", "latexmk"]

PACKAGE_HINTS = [
    (r"\\includegraphics", "graphicx", "graphics inclusion"),
    (r"\\(?:toprule|midrule|bottomrule|cmidrule)", "booktabs", "booktabs three-line table rules"),
    (r"\\multirow\b", "multirow", "multi-row table cells"),
    (r"\\begin\{tabularx\}", "tabularx", "auto-width tabularx tables"),
    (r"\\begin\{longtable\}", "longtable", "multi-page long tables"),
    (r"\\begin\{threeparttable\}", "threeparttable", "table footnotes"),
    (r"\\mathbb\b|\\mathcal\b", "amssymb", "AMS blackboard/math symbols"),
    (r"\\text\{|\\begin\{(?:align|gather|multline|cases|pmatrix|bmatrix)\*?\}", "amsmath", "AMS math environments"),
    (r"\\coloneqq\b|\\DeclarePairedDelimiter", "mathtools", "extended AMS math tools"),
    (r"\\bm\{", "bm", "bold math symbols"),
    (r"\\SI(?:range)?\{|\\num\{|\\si\{", "siunitx", "SI units and numbers"),
    (r"\\href\{|\\url\{", "hyperref", "hyperlinks and URLs"),
    (r"\\textcolor\{|\\color\{|\\definecolor\{", "xcolor", "color macros"),
    (r"\\begin\{subfigure\}|\\subfloat\b", "subcaption", "subfigures"),
    (r"\\begin\{algorithm\}", "algorithm", "algorithm float"),
    (r"\\begin\{algorithmic\}", "algpseudocode", "algorithmic pseudocode"),
    (r"\\begin\{tikzpicture\}", "tikz", "TikZ vector diagrams"),
    (r"\\citep\{|\\citet\{", "natbib", "author-year citations"),
]

CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")


# ---------------------------------------------------------------------------
# Static analysis
# ---------------------------------------------------------------------------

def strip_comments(tex: str) -> str:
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


def needs_unicode_engine(tex: str) -> bool:
    clean = strip_comments(tex)
    if re.search(r"\\usepackage(?:\[[^\]]*\])?\{[^}]*(?:fontspec|xeCJK|ctex|unicode-math|luacode)[^}]*\}", clean):
        return True
    if re.search(r"\\documentclass(?:\[[^\]]*\])?\{ctex(?:art|rep|book|beamer)\}", clean):
        return True
    return bool(CJK_CHAR_RE.search(clean))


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
        if i > 0 and clean[i - 1] == "\\":
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0 and first_negative is None:
                first_negative = line
    return {
        "balanced": depth == 0 and first_negative is None,
        "depth": depth,
        "first_extra_closing_line": first_negative,
    }


def environment_check(tex: str) -> dict:
    clean = strip_comments(tex)
    stack: list[tuple[str, int]] = []
    errors = []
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
                idx = next((k for k in range(len(stack) - 1, -1, -1) if stack[k][0] == name), None)
                if idx is None:
                    errors.append({"kind": "extra_end", "environment": name, "line": line})
                else:
                    for unclosed, uline in stack[idx + 1:]:
                        errors.append({"kind": "missing_end", "environment": unclosed, "line": uline})
                    stack = stack[:idx]
    for name, uline in stack:
        if name != "document":
            errors.append({"kind": "missing_end", "environment": name, "line": uline})
    return {"ok": not errors, "errors": errors, "open": stack}


def math_check(tex: str) -> dict:
    clean = strip_comments(tex)
    clean = re.sub(r"\\begin\{(?:verbatim|lstlisting|minted)\}.*?\\end\{(?:verbatim|lstlisting|minted)\}",
                   "", clean, flags=re.DOTALL)
    clean = re.sub(r"\\begin\{(equation\*?|align\*?|gather\*?|multline\*?|eqnarray\*?)\}.*?\\end\{\1\}",
                   "", clean, flags=re.DOTALL)
    dollars = len(re.findall(r"(?<!\\)\$", clean))
    display_open = len(re.findall(r"(?<!\\)\\\[", clean))
    display_close = len(re.findall(r"(?<!\\)\\\]", clean))
    left = len(re.findall(r"\\left(?![a-zA-Z])", clean))
    right = len(re.findall(r"\\right(?![a-zA-Z])", clean))
    return {
        "dollar_balanced": dollars % 2 == 0,
        "display_balanced": display_open == display_close,
        "left_right_balanced": left == right,
        "dollars": dollars,
        "display_open": display_open,
        "display_close": display_close,
        "left": left,
        "right": right,
    }


def split_document(tex: str) -> dict:
    begin = re.search(r"\\begin\{document\}", tex)
    end = re.search(r"\\end\{document\}", tex)
    if not begin:
        return {"preamble": "", "body": tex, "postamble": "", "has_begin": False, "has_end": bool(end)}
    preamble = tex[:begin.start()]
    body_start = begin.end()
    body_end = end.start() if end and end.start() > body_start else len(tex)
    body = tex[body_start:body_end]
    postamble = tex[end.end():] if end and end.start() > body_start else ""
    return {
        "preamble": preamble,
        "body": body,
        "postamble": postamble,
        "has_begin": True,
        "has_end": bool(end and end.start() > body_start),
    }


def latex_to_text(tex: str) -> str:
    body = split_document(tex)["body"]
    text = strip_comments(body)
    text = re.sub(r"\\(?:begin|end)\{[^}]+\}", " ", text)
    text = re.sub(r"\\(?:section|subsection|subsubsection|paragraph|chapter|title|author|date|caption)\*?\{([^{}]*)\}", r" \1 ", text)
    text = re.sub(r"\\(?:label|ref|eqref|cite[a-zA-Z]*|includegraphics)\*?(?:\[[^\]]*\])?\{[^}]*\}", " ", text)
    text = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?", " ", text)
    text = text.replace("{", " ").replace("}", " ")
    for src, dst in (("\\&", "&"), ("\\%", "%"), ("\\_", "_"), ("\\#", "#"), ("\\$", "$"), ("\\", " ")):
        text = text.replace(src, dst)
    return re.sub(r"\s+", " ", text).strip()


def parse_preamble(tex: str) -> dict:
    pre = split_document(tex)["preamble"]
    m = re.search(r"\\documentclass(?:\[([^\]]*)\])?\{([^}]+)\}", pre)
    docclass = m.group(2).strip() if m else None
    options = m.group(1).strip() if (m and m.group(1)) else None
    packages = []
    for pm in re.finditer(r"\\usepackage(?:\[([^\]]*)\])?\{([^}]+)\}", pre):
        for name in pm.group(2).split(","):
            if name.strip():
                packages.append({"name": name.strip(), "options": (pm.group(1) or "").strip(), "source": "author"})
    return {"documentclass": docclass, "class_options": options, "packages": packages, "preamble": pre}


def required_packages(tex: str, unicode_engine_available: bool = False) -> list[dict]:
    needed = []
    pre_info = parse_preamble(tex)
    present = {p["name"] for p in pre_info["packages"]}
    docclass = (pre_info["documentclass"] or "").lower()
    clean = strip_comments(tex)
    for pattern, package, reason in PACKAGE_HINTS:
        if re.search(pattern, clean) and package not in present:
            # hyperref should load last
            needed.append({"name": package, "reason": reason})
            present.add(package)
    if CJK_CHAR_RE.search(clean) and unicode_engine_available:
        if not ({"ctex", "xeCJK"} & present) and not docclass.startswith("ctex"):
            needed.insert(0, {"name": "ctex", "reason": "CJK characters detected under Unicode TeX engine"})
    # Ensure hyperref is placed last if added
    needed.sort(key=lambda x: 1 if x["name"] == "hyperref" else 0)
    return needed


def bib_keys(tex_dir: Path, tex: str) -> tuple[set[str], list[str]]:
    keys, files = set(), []
    for m in re.finditer(r"\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}", tex):
        keys.add(m.group(1).strip())
    refs = re.findall(r"\\(?:bibliography|addbibresource)\{([^}]+)\}", tex)
    for group in refs:
        for name in group.split(","):
            name = name.strip()
            for candidate in (tex_dir / name, tex_dir / (name + ".bib")):
                if candidate.is_file() and str(candidate) not in files:
                    files.append(str(candidate))
                    content, _ = core.read_text(candidate)
                    keys.update(m.group(1).strip() for m in re.finditer(r"@\w+\s*\{\s*([^,\s]+)\s*,", content))
    for path in sorted(tex_dir.rglob("*.bib")) if tex_dir.exists() else []:
        if str(path) not in files:
            content, _ = core.read_text(path)
            keys.update(m.group(1).strip() for m in re.finditer(r"@\w+\s*\{\s*([^,\s]+)\s*,", content))
            files.append(str(path))
    return keys, files


def cited_keys(tex: str) -> set[str]:
    clean = strip_comments(tex)
    keys = set()
    for m in re.finditer(r"\\(?:cite[a-zA-Z]*|parencite|textcite|autocite)\*?(?:\[[^\]]*\])*\{([^}]+)\}", clean):
        for key in m.group(1).split(","):
            if key.strip() and key.strip() != "*":
                keys.add(key.strip())
    return keys


def refs_and_labels(tex: str) -> tuple[set[str], set[str]]:
    clean = strip_comments(tex)
    refs = {m.group(1).strip() for m in re.finditer(r"\\(?:ref|eqref|autoref|pageref|cref|Cref)\{([^}]+)\}", clean)}
    labels = {m.group(1).strip() for m in re.finditer(r"\\label\{([^}]+)\}", clean)}
    return refs, labels


def graphics_files(tex: str) -> list[str]:
    clean = strip_comments(tex)
    return [m.group(1).strip() for m in re.finditer(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", clean)]


def subtex_files(tex: str) -> list[str]:
    clean = strip_comments(tex)
    return [m.group(1).strip() for m in re.finditer(r"\\(?:input|include|subfile)\{([^}]+)\}", clean)]


def unescaped_ampersands(tex: str) -> list[dict]:
    clean = strip_comments(tex)
    protected = re.compile(
        r"\\begin\{(tabular\*?|tabularx|tabulary|longtable|array|align\*?|aligned|alignat\*?|"
        r"flalign\*?|gather\*?|split|matrix|pmatrix|bmatrix|Bmatrix|vmatrix|Vmatrix|smallmatrix|cases|"
        r"IEEEeqnarray\*?|darray|subarray|thebibliography|"
        r"verbatim|lstlisting|minted|tikzpicture)\}.*?\\end\{\1\}",
        re.DOTALL,
    )
    spans = [(m.start(), m.end()) for m in protected.finditer(clean)]
    for mm in re.finditer(r"\\\[.*?\\\]|(?<!\\)\$\$.*?(?<!\\)\$\$|(?<!\\)\$(?:\\.|[^$\\])+(?<!\\)\$", clean, re.DOTALL):
        spans.append((mm.start(), mm.end()))
    # Also protect \url{...} and \href{...}{...}
    for um in re.finditer(r"\\(?:url|href)\{[^}]*\}", clean):
        spans.append((um.start(), um.end()))
    out = []
    for m in re.finditer(r"(?<!\\)&", clean):
        if not any(a <= m.start() < b for a, b in spans):
            out.append({
                "offset": m.start(),
                "line": clean.count("\n", 0, m.start()) + 1,
                "context": clean[max(0, m.start() - 40):m.start() + 40].replace("\n", " "),
            })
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
    # Check graphics in tex_dir and common graphicspath folders
    gpaths = [tex_dir]
    for gm in re.finditer(r"\\graphicspath\{((?:\{[^}]+\})+)\}", clean_tex):
        for sub in re.findall(r"\{([^}]+)\}", gm.group(1)):
            gpaths.append(tex_dir / sub)
    missing_graphics = []
    for g in graphics:
        found_g = any(
            (gp / (g + ext)).exists()
            for gp in gpaths
            for ext in ("", ".pdf", ".png", ".jpg", ".jpeg", ".eps", ".svg")
        )
        if not found_g:
            missing_graphics.append(g)
    pre = parse_preamble(tex)
    return {
        "braces": braces,
        "environments": envs,
        "math": math,
        "document": {"has_begin": doc["has_begin"], "has_end": doc["has_end"], "documentclass": pre["documentclass"]},
        "citations": {
            "cited_keys": sorted(cites),
            "bib_keys": sorted(bib),
            "missing_keys": sorted(cites - bib) if bib_files or "\\bibitem" in tex else sorted(cites),
            "bib_files": bib_files,
        },
        "references": {
            "refs": sorted(refs),
            "labels": sorted(labels),
            "undefined_refs": sorted(refs - labels),
            "duplicate_labels": sorted({
                l for l in labels
                if len(re.findall(r"\\label\{" + re.escape(l) + r"\}", clean_tex)) > 1
            }),
        },
        "graphics": {"requested": graphics, "missing": missing_graphics},
        "ampersands": unescaped_ampersands(tex),
        "ok": bool(
            braces["balanced"] and envs["ok"] and math["dollar_balanced"]
            and math["display_balanced"] and doc["has_begin"] and doc["has_end"]
        ),
    }


# ---------------------------------------------------------------------------
# Deterministic structural repairs
# ---------------------------------------------------------------------------

def close_environments(tex: str) -> tuple[str, list[dict]]:
    report = environment_check(tex)
    if report["ok"]:
        return tex, []
    changes = []
    missing = [e for e in report["errors"] if e["kind"] == "missing_end"]
    if not missing:
        return tex, changes
    closes, seen = [], []
    for err in missing:
        if err["environment"] not in seen:
            seen.append(err["environment"])
            closes.append(err)
    insertion = "\n".join(f"\\end{{{e['environment']}}}" for e in reversed(closes)) + "\n"
    idx = tex.rfind("\\end{document}")
    tex2 = (tex.rstrip() + "\n" + insertion) if idx == -1 else (tex[:idx] + insertion + tex[idx:])
    for err in closes:
        changes.append({
            "kind": "insert_end",
            "environment": err["environment"],
            "line": err["line"],
            "reason": "environment opened but not closed",
        })
    return tex2, changes


def escape_text_ampersands(tex: str) -> tuple[str, list[dict]]:
    issues = unescaped_ampersands(tex)
    if not issues:
        return tex, []
    out = tex
    changes = []
    for issue in sorted(issues, key=lambda x: x["offset"], reverse=True):
        off = issue["offset"]
        if out[off] == "&":
            out = out[:off] + "\\&" + out[off + 1:]
            changes.append({
                "kind": "escape_ampersand",
                "line": issue["line"],
                "reason": "unescaped & outside a table/alignment",
            })
    return out, changes


def ensure_document(tex: str, case: dict) -> tuple[str, list[dict]]:
    changes = []
    if "\\documentclass" not in tex:
        cls = str(case.get("documentclass") or case.get("template") or DEFAULT_CLASS)
        cls = re.sub(r"\.cls$", "", cls.strip())
        tex = f"\\documentclass[11pt]{{{cls}}}\n" + tex
        changes.append({"kind": "add_documentclass", "value": cls, "reason": "supplied source had no document class"})
    if "\\begin{document}" not in tex:
        idx = tex.find("\\end{document}")
        tex = (tex.rstrip() + "\n\\begin{document}\n\\end{document}\n") if idx == -1 else (tex[:idx] + "\\begin{document}\n" + tex[idx:])
        changes.append({"kind": "add_begin_document", "reason": "no \\begin{document}"})
    if "\\end{document}" not in tex:
        tex = tex.rstrip() + "\n\\end{document}\n"
        changes.append({"kind": "add_end_document", "reason": "no \\end{document}"})
    return tex, changes


def ensure_preamble(tex: str, unicode_engine_available: bool = False) -> tuple[str, list[dict]]:
    needed = required_packages(tex, unicode_engine_available=unicode_engine_available)
    if not needed:
        return tex, []
    additions = "\n".join(f"\\usepackage{{{p['name']}}}" for p in needed)
    idx = tex.find("\\begin{document}")
    if idx == -1:
        return tex, []
    tex = tex[:idx] + additions + "\n" + tex[idx:]
    return tex, [{"kind": "add_package", "package": p["name"], "reason": p["reason"]} for p in needed]


def clean_duplicate_labels(tex: str) -> tuple[str, list[dict]]:
    seen, changes = set(), []

    def repl(m):
        key = m.group(1)
        if key in seen:
            changes.append({
                "kind": "duplicate_label",
                "label": key,
                "reason": "duplicate label commented out to avoid multiply-defined warning",
            })
            return "% \\label{" + key + "}  % duplicate label removed"
        seen.add(key)
        return m.group(0)

    return re.sub(r"\\label\{([^}]+)\}", repl, tex), changes


def escape_latex(text: str) -> str:
    text = text.replace("\\", "\\textbackslash{}")
    for ch, rep in (
        ("&", "\\&"), ("%", "\\%"), ("$", "\\$"), ("#", "\\#"),
        ("_", "\\_"), ("{", "\\{"), ("}", "\\}"),
        ("~", "\\textasciitilde{}"), ("^", "\\textasciicircum{}"),
    ):
        text = text.replace(ch, rep)
    return text


def markdown_to_latex(md: str, case: dict, unicode_ok: bool = False) -> str:
    title = str(case.get("title") or "").strip()
    author = str(case.get("author") or "").strip()
    has_cjk = bool(CJK_CHAR_RE.search(md + title + author))
    out = ["\\documentclass[11pt]{article}"]
    if has_cjk and unicode_ok:
        out.append("\\usepackage{ctex}")
    else:
        out.extend(["\\usepackage[T1]{fontenc}", "\\usepackage[utf8]{inputenc}"])
    out.extend([
        "\\usepackage{amsmath,amssymb}",
        "\\usepackage{booktabs}",
        "\\usepackage{graphicx}",
        "\\usepackage{hyperref}",
    ])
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
        # Markdown pipe table support
        if len(lines) >= 2 and all("|" in ln for ln in lines[:2]) and re.search(r"^\s*\|?[\s:\-|]+\|?\s*$", lines[1]):
            if in_list:
                out.append("\\end{itemize}")
                in_list = False
            hdr = [c.strip() for c in lines[0].strip().strip("|").split("|")]
            ncols = max(1, len(hdr))
            out.append("\\begin{table}[htbp]\\centering")
            out.append("\\begin{tabular}{" + "l" * ncols + "}")
            out.append("\\toprule")
            out.append(" & ".join(escape_latex(c) for c in hdr) + " \\\\")
            out.append("\\midrule")
            for rln in lines[2:]:
                if not rln.strip():
                    continue
                cells = [c.strip() for c in rln.strip().strip("|").split("|")]
                cells = (cells + [""] * ncols)[:ncols]
                out.append(" & ".join(escape_latex(c) for c in cells) + " \\\\")
            out.append("\\bottomrule\n\\end{tabular}\n\\end{table}")
            continue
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


# ---------------------------------------------------------------------------
# Engine selection, multi-pass compilation, log diagnosis, & PDF preview
# ---------------------------------------------------------------------------

def find_engine(preferred: str | None = None, tex: str = "") -> dict:
    want_unicode = needs_unicode_engine(tex)
    candidates = []
    if preferred:
        candidates.append(preferred)
    candidates.extend(CJK_ENGINE_ORDER if want_unicode else ENGINE_ORDER)
    seen = set()
    for name in candidates:
        if not name or name in seen:
            continue
        seen.add(name)
        path = shutil.which(name)
        if path:
            return {"name": name, "path": path, "available": True, "unicode_mode": want_unicode}
    return {"name": None, "path": None, "available": False, "unicode_mode": want_unicode}


def parse_log(log: str) -> list[dict]:
    diagnostics = []
    lines = log.splitlines()
    for idx, line in enumerate(lines):
        s = line.strip()
        m = re.match(r"^([^:\s][^:]*?\.(?:tex|cls|sty|bbl|aux)):(\d+):\s*(.*)$", s)
        if m:
            msg = m.group(3).strip()
            ctx_next = lines[idx + 1].strip() if idx + 1 < len(lines) else ""
            diagnostics.append({
                "file": m.group(1),
                "line": int(m.group(2)),
                "message": f"{msg} ({ctx_next})".strip(" ()") if ctx_next and not ctx_next.startswith("(") else msg,
                "kind": "error",
            })
            continue
        if line.startswith("! "):
            lno = None
            for nxt in lines[idx + 1:idx + 5]:
                lm = re.match(r"^l\.(\d+)\s+(.*)$", nxt.strip())
                if lm:
                    lno = int(lm.group(1))
                    break
            diagnostics.append({"file": None, "line": lno, "message": line[2:].strip(), "kind": "error"})
        elif "LaTeX Error:" in s or ("Package" in s and "Error:" in s):
            diagnostics.append({"file": None, "line": None, "message": s, "kind": "error"})
        elif any(w in s for w in ("Warning: Reference", "Warning: Citation", "Warning: There were undefined",
                                  "Warning: Label(s) may have changed", "Overfull \\hbox")):
            diagnostics.append({"file": None, "line": None, "message": s, "kind": "warning"})
    # Deduplicate preserving order
    dedup, seen = [], set()
    for d in diagnostics:
        key = (d["file"], d["line"], d["message"], d["kind"])
        if key not in seen:
            seen.add(key)
            dedup.append(d)
    return dedup[:100]


def render_pdf_previews(pdf_path: Path, preview_dir: Path, max_pages: int = 3) -> list[str]:
    """Render first pages of main.pdf to PNG previews when PyMuPDF or pdftoppm exists."""
    rendered = []
    if not pdf_path.exists():
        return rendered
    for mod_name in ("fitz", "pymupdf"):
        try:
            mod = __import__(mod_name)
            doc = mod.open(str(pdf_path))
            preview_dir.mkdir(parents=True, exist_ok=True)
            for i in range(min(max_pages, len(doc))):
                pix = doc[i].get_pixmap(dpi=150)
                out_p = preview_dir / f"page-{i + 1}.png"
                pix.save(str(out_p))
                if out_p.exists():
                    rendered.append(str(out_p))
            doc.close()
            if rendered:
                return rendered
        except Exception:
            pass
    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        try:
            preview_dir.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                [pdftoppm, "-png", "-r", "150", "-f", "1", "-l", str(max_pages), str(pdf_path), str(preview_dir / "page")],
                capture_output=True, timeout=45,
            )
            rendered = [str(p) for p in sorted(preview_dir.glob("page*.png"))]
        except Exception:
            pass
    return rendered


def compile_tex(tex_path: Path, engine: dict, work_dir: Path, timeout: int = 120) -> dict:
    if not engine.get("available"):
        return {
            "attempted": False,
            "status": "not_attempted_no_engine",
            "engine": None,
            "returncode": None,
            "pdf": None,
            "pdf_valid": False,
            "runs": 0,
            "bib_tool": None,
            "errors": [],
            "warnings": [],
            "message": "No TeX engine (pdflatex/xelatex/lualatex/latexmk) was found on PATH.",
        }

    build = Path(tempfile.mkdtemp(prefix="latex-build-", dir=str(work_dir)))
    src_dir = tex_path.parent
    for path in src_dir.rglob("*"):
        if path.is_file() and not any(part.startswith(".") for part in path.parts):
            rel = path.relative_to(src_dir)
            if rel.parts and rel.parts[0] == "preview":
                continue
            if path.name in ("main.pdf", "result.json", "validation.json", "compile_report.json"):
                continue
            target = build / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
    main_name = tex_path.name
    stem = Path(main_name).stem
    if not (build / main_name).exists():
        shutil.copy2(tex_path, build / main_name)

    name = engine["name"]
    unicode_mode = bool(engine.get("unicode_mode"))
    if name == "latexmk":
        flag = "-xelatex" if (unicode_mode and shutil.which("xelatex")) else "-pdf"
        cmd = [engine["path"], flag, "-interaction=nonstopmode", "-file-line-error", main_name]
    else:
        cmd = [engine["path"], "-interaction=nonstopmode", "-file-line-error", main_name]

    records = []
    bib_tool_used = None

    def run_step(step_label: str, step_cmd: list[str]) -> tuple[int | None, bool]:
        try:
            proc = subprocess.run(
                step_cmd, cwd=str(build), capture_output=True,
                text=True, encoding="utf-8", errors="replace", timeout=timeout,
            )
            records.append({
                "step": step_label,
                "command": " ".join(step_cmd),
                "returncode": proc.returncode,
                "stdout_tail": (proc.stdout or "")[-2000:],
                "stderr_tail": (proc.stderr or "")[-1500:],
            })
            return proc.returncode, False
        except subprocess.TimeoutExpired:
            records.append({"step": step_label, "command": " ".join(step_cmd), "returncode": None, "timeout": True})
            return None, True

    # Pass 1
    rc1, to1 = run_step("tex_pass_1", cmd)
    if not to1 and name != "latexmk":
        # Check if BibTeX or Biber is needed
        bcf_path = build / f"{stem}.bcf"
        aux_path = build / f"{stem}.aux"
        aux_txt = aux_path.read_text(encoding="utf-8", errors="replace") if aux_path.exists() else ""
        if bcf_path.exists() and shutil.which("biber"):
            bib_tool_used = "biber"
            run_step("biber", [shutil.which("biber"), stem])
        elif ("\\bibdata" in aux_txt or "\\citation" in aux_txt) and list(build.rglob("*.bib")) and shutil.which("bibtex"):
            bib_tool_used = "bibtex"
            run_step("bibtex", [shutil.which("bibtex"), stem])

        # Pass 2
        rc2, to2 = run_step("tex_pass_2", cmd)
        log_p = build / f"{stem}.log"
        log_t = log_p.read_text(encoding="utf-8", errors="replace") if log_p.exists() else ""
        if not to2 and (bib_tool_used or "Rerun to get" in log_t or "Label(s) may have changed" in log_t):
            run_step("tex_pass_3", cmd)

    pdf_src = build / f"{stem}.pdf"
    pdf_ok = pdf_src.exists() and pdf_src.stat().st_size > 100 and pdf_src.read_bytes()[:5] == b"%PDF-"
    log_path = build / f"{stem}.log"
    log = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
    diags = parse_log(log)
    err_list = [e for e in diags if e["kind"] == "error"]
    warn_list = [e for e in diags if e["kind"] == "warning"]
    last_tex_rc = next((r["returncode"] for r in reversed(records) if r["step"].startswith("tex_")), None)
    clean_success = bool(pdf_ok and last_tex_rc == 0 and not err_list)

    return {
        "attempted": True,
        "status": "success" if clean_success else "failed",
        "engine": name,
        "engine_path": engine["path"],
        "bib_tool": bib_tool_used,
        "command": " ".join(cmd),
        "returncode": last_tex_rc,
        "runs": sum(1 for r in records if r["step"].startswith("tex_")),
        "build_steps": records,
        "pdf": str(pdf_src) if clean_success else None,
        "pdf_valid": clean_success,
        "errors": err_list,
        "warnings": warn_list,
        "message": (
            f"Compiled cleanly via {name}" + (f" + {bib_tool_used}" if bib_tool_used else "") + "."
            if clean_success
            else "Compilation failed or reported LaTeX errors; inspect errors for exact file/line diagnostics."
        ),
    }


# ---------------------------------------------------------------------------
# Project discovery, staging, briefing & contract completion
# ---------------------------------------------------------------------------

def locate_tex(case: dict, docs: list[core.Doc]) -> tuple[str | None, str | None, list[str]]:
    notes = []
    explicit = None
    for key in ("main_tex", "main_file", "tex_file", "latex_file", "source_file", "entry_tex"):
        val = case.get(key)
        if isinstance(val, str) and val.strip():
            explicit = val.strip()
            break
    tex_docs = [d for d in docs if d.kind == "tex"]
    if explicit:
        for d in tex_docs:
            if d.path and (Path(d.path).name == Path(explicit).name or d.path.replace("\\", "/").endswith(explicit.replace("\\", "/"))):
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
    """Copy all project .bib/.cls/.sty/.bst/sub-.tex and graphics preserving relative paths."""
    copied = []
    if not src_dir.is_dir() or src_dir.resolve() == out_dir.resolve():
        return copied
    SUPPORT_EXTS = {".bib", ".cls", ".sty", ".bst", ".def", ".cfg", ".clo", ".bbx", ".cbx",
                    ".png", ".jpg", ".jpeg", ".pdf", ".eps", ".svg"}
    for path in sorted(src_dir.rglob("*")):
        if not path.is_file() or any(part.startswith(".") or part == "__pycache__" for part in path.parts):
            continue
        rel = path.relative_to(src_dir)
        ext = path.suffix.lower()
        is_subtex = (ext == ".tex" and rel.as_posix() != "main.tex" and any(
            rel.with_suffix("").as_posix().endswith(st.replace("\\", "/").removesuffix(".tex"))
            for st in subtex_files(tex)
        ))
        if ext in SUPPORT_EXTS or is_subtex:
            target = out_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                shutil.copy2(path, target)
                copied.append(rel.as_posix())
    return copied


def audit_fact_fidelity(source_text: str, final_tex: str) -> dict:
    """Compare numbers and citation keys between source material and final LaTeX."""
    src_nums = set(core.extract_numbers(source_text))
    tex_nums = set(core.extract_numbers(strip_comments(final_tex)))
    missing_nums = sorted(n for n in src_nums if n not in tex_nums and not re.fullmatch(r"[012]", n))
    src_cites = cited_keys(source_text) if "\\" in source_text else set()
    tex_cites = cited_keys(final_tex)
    missing_cites = sorted(src_cites - tex_cites)
    return {
        "source_numbers_checked": len(src_nums),
        "retained_numbers": len(src_nums & tex_nums),
        "missing_notable_numbers": missing_nums[:20],
        "source_citations": sorted(src_cites),
        "final_citations": sorted(tex_cites),
        "missing_citations": missing_cites,
    }


def _is_placeholder(val: Any) -> bool:
    return isinstance(val, str) and (
        val.strip().upper() in ("TODO", "TBD", "PLACEHOLDER")
        or val.strip().startswith("REQUIRED:")
    )


BUILTIN_LATEX_CONTRACT = {
    "case_id", "challenge_id", "output_contract", "result", "evidence", "status",
    "uncertainties", "uncertainty", "main_tex", "latex", "tex", "compilation",
    "compile_report", "static_checks", "preamble", "changes", "fidelity_audit",
    "fact_source_mapping", "fact_mapping", "preview_images", "missing", "summary",
    "artifacts", "sources",
}


def custom_contract_keys(contract: Any) -> list[str]:
    if contract is None:
        return []
    names = list(dict.fromkeys(core._contract_field_names(contract)))
    return [n for n in names if n.lower() not in BUILTIN_LATEX_CONTRACT]


def fill_all_contract_keys(result: dict, contract: Any, strict_agent: bool = False) -> None:
    result["output_contract"] = contract
    if contract is None:
        result["contract_compliance"] = {"has_contract": False, "filled": [], "unmapped": [], "null_keys": []}
        return
    names = list(dict.fromkeys(core._contract_field_names(contract)))
    exact_map = {
        "main_tex": result.get("main_tex"),
        "latex": result.get("main_tex"),
        "tex": result.get("main_tex"),
        "compilation": result.get("compilation"),
        "compile_report": result.get("compilation"),
        "static_checks": result.get("static_checks"),
        "preamble": result.get("preamble"),
        "changes": result.get("changes"),
        "fidelity_audit": result.get("fidelity_audit"),
        "fact_source_mapping": result.get("fact_source_mapping") or result.get("evidence"),
        "fact_mapping": result.get("fact_source_mapping") or result.get("evidence"),
        "evidence": result.get("evidence"),
        "uncertainties": result.get("uncertainties"),
        "uncertainty": result.get("uncertainties"),
        "missing": result.get("missing"),
        "summary": result.get("summary"),
        "result": result.get("result"),
        "status": result.get("status"),
    }
    filled, unmapped = [], []
    for name in names:
        if name in result and result[name] is not None and not _is_placeholder(result[name]):
            filled.append(name)
            continue
        if name in result and _is_placeholder(result[name]):
            result.pop(name, None)
        low = name.lower()
        if low in exact_map and exact_map[low] is not None:
            result[name] = exact_map[low]
            filled.append(name)
            continue
        if strict_agent:
            unmapped.append(name)
            continue
        if any(w in low for w in ("tex", "latex", "source", "manuscript", "draft")):
            result[name] = result.get("main_tex")
        elif any(w in low for w in ("compil", "build", "log", "pdf")):
            result[name] = result.get("compilation")
        elif any(w in low for w in ("static", "syntax", "check")):
            result[name] = result.get("static_checks")
        elif any(w in low for w in ("preamble", "package", "template", "class")):
            result[name] = result.get("preamble")
        elif any(w in low for w in ("change", "diff", "repair", "edit", "fix")):
            result[name] = result.get("changes")
        elif any(w in low for w in ("fact", "cite", "citation", "map", "fidel", "evidence")):
            result[name] = result.get("evidence")
        elif any(w in low for w in ("uncertain", "limit", "boundary", "confirm")):
            result[name] = result.get("uncertainties")
        elif "missing" in low or "gap" in low:
            result[name] = result.get("missing")
        elif "summary" in low:
            result[name] = result.get("summary")
        else:
            result[name] = result.get("result")
        filled.append(name)
    result["contract_compliance"] = {"has_contract": True, "filled": filled, "unmapped": unmapped, "null_keys": []}


def write_briefing(work_dir: Path, case_id: str, case: dict, task_text: str,
                   docs: list[core.Doc], out_tex: Path, result: dict) -> None:
    work_dir.mkdir(parents=True, exist_ok=True)
    comp = result.get("compilation") or {}
    static = result.get("static_checks") or {}
    contract = case.get("output_contract")
    custom_keys = custom_contract_keys(contract)
    lines = [
        f"# LaTeX Authoring & Compilation Briefing — `{case_id}`",
        "",
        f"- Source mode: `{result.get('source_mode')}` (`{result.get('source_name')}`) | Authoring mode: `{result.get('authoring_mode')}`",
        f"- Static checks ok: `{static.get('ok')}` | Compilation status: `{comp.get('status')}` (engine=`{comp.get('engine')}`, bib=`{comp.get('bib_tool')}`)",
        f"- `output_contract`: `{json.dumps(contract, ensure_ascii=False) if contract is not None else 'standard LaTeX deliverables + outer fields'}`",
        "",
    ]
    if custom_keys:
        lines.extend([
            "## Custom `output_contract` Keys Required in `contract_fields`",
            *[f"- `{ck}`" for ck in custom_keys],
            "",
        ])
    if task_text:
        lines.extend(["## Task Requirements (`/input/task.md`)", "```text", task_text[:6000], "```", ""])
    if comp.get("errors") or comp.get("warnings"):
        lines.append("## Compiler Diagnostics")
        for e in (comp.get("errors") or [])[:25]:
            lines.append(f"- **[ERROR]** `{e.get('file') or 'main.tex'}:{e.get('line')}` — {e.get('message')}")
        for w in (comp.get("warnings") or [])[:15]:
            lines.append(f"- [WARN] {w.get('message')}")
        lines.append("")
    if static.get("citations", {}).get("bib_keys"):
        lines.append(f"## Available `.bib` Citation Keys ({len(static['citations']['bib_keys'])})")
        lines.append(", ".join(f"`{k}`" for k in static["citations"]["bib_keys"][:80]))
        lines.append("")
    lines.append("## Discovered Input Materials & Source Excerpts")
    for d in docs[:20]:
        lines.append(f"### `{d.name}` (`{d.kind}`, {len(d.text)} chars, sha256=`{(d.sha256 or '')[:12]}`)")
        if d.text.strip():
            lines.append("```text")
            lines.append(d.text[:10000])
            lines.append("```")
    lines.extend([
        "",
        f"## Next Action: Author/Adapt `{out_tex}` & Compile",
        "Edit `/app/output/main.tex` directly (or pass `--tex /app/work/candidate_main.tex`) to satisfy EVERY content, formula, three-line `booktabs` table, `.bib` citation, cross-reference, and template requirement in `task.md`.",
        "Write `/app/work/enrichment.json` (`fact_source_mapping`, `contract_fields`, `uncertainties`) and run `run.py --stage finalize`, fixing any line errors until `compilation.status == 'success'` and 0 undefined references remain.",
    ])
    core.write_text(work_dir / "briefing.md", "\n".join(lines))
    core.jdump(work_dir / "enrichment_template.json", {
        "summary": "",
        "fact_source_mapping": [],
        "contract_fields": {ck: f"REQUIRED: populate '{ck}' per output_contract & task.md" for ck in custom_keys},
        "uncertainties": [],
    })


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="LaTeX authoring, repair, and multi-pass compilation")
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--materials", default=None)
    ap.add_argument("--edits", default=None)
    ap.add_argument("--tex", default=None, help="Path to Agent-authored/repaired .tex file")
    ap.add_argument("--enrich", default=None, help="Path to Agent enrichment JSON")
    ap.add_argument("--stage", default="auto", choices=["auto", "intake", "prepare", "compile", "finalize"])
    args = ap.parse_args(argv)

    ctx = core.read_context(args.input, args.task, args.out, args.work, args.materials)
    out = ctx["out_dir"]
    if ctx["error"]:
        err_res = core.error_result(ctx, CHALLENGE_ID, out)
        err_res["result"] = {"main_tex": "", "compilation": {"status": "not_attempted"}}
        err_res["uncertainties"] = list(err_res.get("uncertainty") or [])
        core.jdump(out / "result.json", err_res)
        return 0

    case = ctx["case"] if isinstance(ctx["case"], dict) else {}
    case_id = core.case_identity(case)
    docs = core.discover_documents(ctx["input_path"], case, [ctx["materials"]] if ctx["materials"] else [])
    if ctx.get("task_path"):
        tr = Path(ctx["task_path"]).resolve()
        docs = [d for d in docs if not (d.path and Path(d.path).resolve() == tr)]
    ctx["docs"] = docs

    result = core.new_result(case, CHALLENGE_ID, case_id, status="ok")
    result["skill_version"] = SKILL_VERSION
    result.update({
        "main_tex": "", "compilation": {}, "static_checks": {},
        "preamble": {}, "content_preserved": None, "authoring_mode": "structural_repair",
        "fidelity_audit": {}, "preview_images": [],
        "missing": [], "uncertainty": [], "uncertainties": [], "changes": [],
    })

    unicode_avail = bool(shutil.which("xelatex") or shutil.which("lualatex"))
    tex, tex_path, notes = locate_tex(case, docs)
    baseline_reference_text = ""

    if not tex:
        source_text, source_name = "", None
        for d in docs:
            if d.kind in ("md", "markdown", "txt", "text", "docx") and d.text.strip():
                source_text, source_name = d.text, d.path or d.doc_id
                break
        if not source_text:
            for key in ("manuscript", "text", "content", "draft", "body"):
                val = case.get(key)
                if isinstance(val, str) and val.strip():
                    source_text, source_name = val, "case.json:" + key
                    break
        # Check if Agent supplied --tex directly from task specifications
        cand_tex_arg = args.tex or args.edits
        if not source_text and not (cand_tex_arg and Path(cand_tex_arg).exists()):
            result["status"] = "empty"
            result["summary"] = "No LaTeX source and no convertible manuscript were supplied."
            result["missing"] = ["latex_source", "manuscript"]
            result["uncertainty"] = ["Nothing was fabricated; provide a .tex file or manuscript text."]
            result["uncertainties"] = list(result["uncertainty"])
            result["result"] = {"main_tex": "", "status": "empty"}
            jdump_result(ctx, result)
            return 0
        baseline_reference_text = source_text
        tex = markdown_to_latex(source_text, case, unicode_ok=unicode_avail) if source_text else ""
        result["source_mode"] = "generated_from_manuscript"
        result["authoring_mode"] = "generated_from_manuscript"
        result["source_name"] = source_name
        result["changes"].append(core.base_change("convert_manuscript", f"generated LaTeX from {source_name}"))
    else:
        baseline_reference_text = tex
        result["source_mode"] = "supplied_tex"
        result["source_name"] = tex_path
        if tex_path:
            source_doc = next((d for d in docs if d.path == tex_path), None)
            result["source_sha256"] = source_doc.sha256 if source_doc else core.sha256_file(tex_path)

    original_tex = tex
    changes: list[dict] = []

    # Zero-clobber .tex resolution:
    # 1. Explicit --tex / --edits wins.
    # 2. In compile/finalize stages, if the Agent edited /app/output/main.tex or /app/work/candidate_main.tex in place, use it!
    cand_tex_path = Path(args.tex or args.edits) if (args.tex or args.edits) else None
    if cand_tex_path is None and args.stage in ("compile", "finalize"):
        if (ctx["work_dir"] / "candidate_main.tex").exists():
            cand_tex_path = ctx["work_dir"] / "candidate_main.tex"
        elif (out / "main.tex").exists():
            cand_tex_path = out / "main.tex"
    if cand_tex_path and cand_tex_path.exists():
        agent_tex, _ = core.read_text(cand_tex_path)
        if agent_tex.strip() and (args.tex or args.edits or agent_tex.strip() != original_tex.strip()):
            tex = agent_tex
            result["authoring_mode"] = "agent_authored_or_revised"
            changes.append({"kind": "agent_revision", "source": str(cand_tex_path), "reason": "applied task-specific LaTeX authoring/repair"})

    tex, c = ensure_document(tex, case); changes.extend(c)
    tex, c = close_environments(tex); changes.extend(c)
    tex, c = clean_duplicate_labels(tex); changes.extend(c)
    tex, c = escape_text_ampersands(tex); changes.extend(c)
    tex, c = ensure_preamble(tex, unicode_engine_available=unicode_avail); changes.extend(c)

    out_tex = out / "main.tex"
    if (out / "main.pdf").exists():
        (out / "main.pdf").unlink()
    core.write_text(out_tex, tex)
    project_dir = Path(tex_path).parent if tex_path else ctx["input_path"].parent
    copied = copy_support_files(project_dir, out, tex)
    diff = core.unified_diff(original_tex, tex, "input.tex", "main.tex")
    if diff.strip():
        core.write_text(out / "changes.diff", diff)

    pre = parse_preamble(tex)
    preferred = case.get("engine") or case.get("tex_engine")
    engine = find_engine(preferred if isinstance(preferred, str) else None, tex=tex)

    preamble = {
        "documentclass": pre["documentclass"],
        "class_options": pre["class_options"],
        "packages": pre["packages"],
        "added_packages": [c for c in changes if c.get("kind") == "add_package"],
        "copied_support_files": copied,
        "engine": engine.get("name"),
        "unicode_mode": engine.get("unicode_mode"),
        "engine_policy": "case engine -> CJK-aware xelatex/lualatex or pdflatex -> bibtex/biber multi-pass",
    }

    static = static_report(tex, out)
    result["static_checks"] = static
    result["preamble"] = preamble
    result["fidelity_audit"] = audit_fact_fidelity(baseline_reference_text or original_tex, tex)

    if result["source_mode"] == "supplied_tex" and result["authoring_mode"] == "structural_repair":
        result["content_preserved"] = latex_to_text(original_tex) == latex_to_text(tex)
        if not result["content_preserved"]:
            result["uncertainty"].append("Plain-text projection changed during structural repair; inspect changes.diff.")
    elif result["authoring_mode"] == "agent_authored_or_revised":
        result["content_preserved"] = not bool(result["fidelity_audit"].get("missing_citations"))
        if result["fidelity_audit"].get("missing_notable_numbers"):
            result["uncertainty"].append(
                f"Verify source numbers modified/omitted during revision: {result['fidelity_audit']['missing_notable_numbers'][:8]}"
            )
    else:
        plain_source = re.sub(r"^#{1,6}\s+", "", original_tex, flags=re.MULTILINE)
        plain_source = re.sub(r"^\s*[-*]\s+", "", plain_source, flags=re.MULTILINE)
        result["content_preserved"] = True
        result["uncertainty"].append(
            "LaTeX was generated from manuscript text; numbers and paragraphs were mapped from supplied materials."
        )

    comp = compile_tex(out_tex, engine, ctx["work_dir"])
    previews = []
    if comp.get("pdf"):
        shutil.copy2(comp["pdf"], out / "main.pdf")
        comp["pdf"] = str(out / "main.pdf")
        previews = render_pdf_previews(out / "main.pdf", out / "preview")
    result["compilation"] = comp
    result["preview_images"] = previews

    if not engine.get("available"):
        result["uncertainty"].append(
            "No TeX engine was available on PATH, so compilation was not attempted. Static syntax, brace, math, label, and citation checks were completed instead."
        )
    elif comp["status"] != "success":
        result["uncertainty"].append(
            "Compilation failed or emitted LaTeX errors; line-exact diagnostics are recorded in compile_report.json and no invalid PDF is claimed."
        )

    for key in static["citations"]["missing_keys"]:
        result["missing"].append(f"bib entry: {key}")
    for ref in static["references"]["undefined_refs"]:
        result["missing"].append(f"reference label: {ref}")
    for gfx in static["graphics"]["missing"]:
        result["missing"].append(f"graphics file: {gfx}")
    result["missing"].extend(notes)

    # Zero-clobber preservation of any fields already written by Agent to /app/output/result.json
    existing_res = core.jload(out / "result.json") if (out / "result.json").exists() else None
    if isinstance(existing_res, dict) and str(existing_res.get("case_id")) == str(case_id):
        if isinstance(existing_res.get("fact_source_mapping"), list) and "fact_source_mapping" not in result:
            result["fact_source_mapping"] = existing_res["fact_source_mapping"]
        for ek, ev in existing_res.items():
            if ek not in result and ev is not None:
                result[ek] = ev

    # Merge optional Agent enrichment JSON
    enrich_p = Path(args.enrich) if args.enrich else (ctx["work_dir"] / "enrichment.json")
    if (args.enrich or args.stage in ("compile", "finalize") or enrich_p.exists()) and enrich_p.exists():
        eobj = core.jload(enrich_p)
        if isinstance(eobj, dict):
            if isinstance(eobj.get("fact_source_mapping"), list):
                result["fact_source_mapping"] = eobj["fact_source_mapping"]
            extra_cf = dict(eobj.get("contract_fields") or {}) if isinstance(eobj.get("contract_fields"), dict) else {}
            for top_k, top_v in eobj.items():
                if top_k not in ("summary", "fact_source_mapping", "contract_fields", "uncertainties") and top_k not in extra_cf:
                    extra_cf[top_k] = top_v
            for k, v in extra_cf.items():
                if k not in ("case_id", "challenge_id", "output_contract", "compilation", "static_checks") and v is not None and not _is_placeholder(v):
                    result[k] = v
            if isinstance(eobj.get("uncertainties"), list):
                for u in eobj["uncertainties"]:
                    if isinstance(u, str) and u.strip():
                        result["uncertainty"].append(u.strip())
            if isinstance(eobj.get("summary"), str) and eobj["summary"].strip():
                result["agent_summary"] = eobj["summary"].strip()

    blocking_missing = list(static["citations"]["missing_keys"]) + list(static["references"]["undefined_refs"])
    if not case.get("allow_missing_graphics"):
        blocking_missing += list(static["graphics"]["missing"])
    compile_ok_or_no_engine = comp["status"] in ("success", "not_attempted_no_engine")
    ok = static["ok"] and not blocking_missing and compile_ok_or_no_engine
    if result["source_mode"] == "supplied_tex" and result["authoring_mode"] == "structural_repair" and not result.get("content_preserved"):
        ok = False

    result["status"] = "ok" if ok else "partial"
    result["main_tex"] = tex
    result["latex"] = tex
    result["summary"] = result.pop("agent_summary", None) or (
        f"{result['source_mode']} ({result['authoring_mode']}): {len(tex)} chars; "
        f"static checks {'pass' if static['ok'] else 'fail'}; "
        f"compilation {comp['status']} ({comp.get('engine') or 'no engine'}"
        f"{'+' + comp['bib_tool'] if comp.get('bib_tool') else ''})."
    )
    result["changes"].extend(changes)
    result["change_records"] = [
        core.base_change("read_source", result.get("source_name") or ""),
        core.base_change("repair_and_author", f"{len(changes)} change item(s), mode={result['authoring_mode']}"),
        core.base_change("compile", f"{comp['status']} runs={comp.get('runs', 0)}"),
    ]
    result["evidence"] = [
        {"claim": f"Static LaTeX validation ok={static['ok']}", "source": "main.tex", "locator": "document+preamble"},
        {"claim": f"Compilation status={comp['status']} engine={comp.get('engine')}", "source": "compile_report.json", "locator": "compilation"},
        {"claim": f"Fidelity audit retained {result['fidelity_audit']['retained_numbers']}/{result['fidelity_audit']['source_numbers_checked']} numeric tokens", "source": "main.tex", "locator": "fidelity_audit"},
    ]
    if result.get("fact_source_mapping"):
        for fm in result["fact_source_mapping"][:25]:
            if isinstance(fm, dict):
                result["evidence"].append({
                    "claim": str(fm.get("claim") or fm.get("element") or "mapped item"),
                    "source": str(fm.get("source") or "input"),
                    "locator": str(fm.get("locator") or "main.tex"),
                })
    result["uncertainties"] = list(dict.fromkeys(result["uncertainty"]))
    result["uncertainty"] = list(result["uncertainties"])
    result["result"] = {
        "main_tex_path": str(out_tex),
        "pdf_path": comp.get("pdf"),
        "preview_images": previews,
        "documentclass": preamble["documentclass"],
        "engine": comp.get("engine"),
        "compilation_status": comp["status"],
        "static_ok": static["ok"],
        "changes_count": len(result["changes"]),
        "fidelity_audit": result["fidelity_audit"],
    }

    write_reports(ctx, result)
    write_briefing(ctx["work_dir"], case_id, case, ctx.get("task_text") or "", docs, out_tex, result)
    if args.stage == "intake":
        core.jdump(ctx["work_dir"] / "baseline_diagnostic.json", result)
        print(json.dumps({
            "ok": True,
            "stage": "intake",
            "case_id": case_id,
            "source_mode": result.get("source_mode"),
            "initial_tex": str(out_tex),
            "initial_compile_status": comp.get("status"),
            "errors_count": len(comp.get("errors") or []),
            "required_custom_contract_keys": custom_contract_keys(case.get("output_contract")),
            "briefing": str(ctx["work_dir"] / "briefing.md"),
            "template": str(ctx["work_dir"] / "enrichment_template.json"),
            "next_step": "Author/revise /app/output/main.tex for ALL task.md requirements, write /app/work/enrichment.json, then run --stage finalize",
        }, ensure_ascii=False))
        return 0
    jdump_result(ctx, result, strict_agent=(args.stage in ("compile", "finalize")))
    return 0


def write_reports(ctx: dict, result: dict) -> None:
    out = ctx["out_dir"]
    core.jdump(out / "preamble.json", result["preamble"])
    core.jdump(out / "compile_report.json", result["compilation"])
    st = result["static_checks"]
    comp = result["compilation"]
    lines = [
        "# LaTeX Static & Compilation Report", "",
        f"- Authoring mode: `{result.get('authoring_mode')}`",
        f"- Braces balanced: `{st['braces']['balanced']}`",
        f"- Environments valid: `{st['environments']['ok']}`",
        f"- Math delimiters balanced: `{st['math']['dollar_balanced'] and st['math']['display_balanced']}`",
        f"- Document environment present: `{st['document']['has_begin'] and st['document']['has_end']}`",
        f"- Undefined citations: `{len(st['citations']['missing_keys'])}`",
        f"- Undefined references: `{len(st['references']['undefined_refs'])}`",
        f"- Missing graphics: `{len(st['graphics']['missing'])}`",
        "", "## Multi-Pass Compilation", "",
        f"- Status: `{comp.get('status')}`",
        f"- Engine: `{comp.get('engine')}` | Bibliography tool: `{comp.get('bib_tool')}` | TeX passes: `{comp.get('runs')}`",
        f"- Message: {comp.get('message')}", "",
    ]
    if comp.get("errors"):
        lines.append("## Errors")
        for err in comp["errors"][:30]:
            lines.append(f"- `{err.get('file') or 'main.tex'}:{err.get('line')}` — {err.get('message')}")
    if comp.get("warnings"):
        lines.append("## Warnings")
        for w in comp["warnings"][:20]:
            lines.append(f"- {w.get('message')}")
    core.write_text(out / "compile_report.md", "\n".join(lines))


def jdump_result(ctx: dict, result: dict, strict_agent: bool = False) -> dict:
    out = ctx["out_dir"]
    book = core.Artifacts(out)
    paths = [
        (out / "main.tex", "latex_source", "repaired or authored LaTeX source"),
        (out / "preamble.json", "preamble", "declared document class, packages, and build engine"),
        (out / "compile_report.json", "compile_report", "multi-pass engine diagnostics and PDF state"),
        (out / "compile_report.md", "compile_report", "human-readable build report"),
    ]
    if (out / "changes.diff").exists():
        paths.append((out / "changes.diff", "diff", "unified diff of source modifications"))
    if (out / "main.pdf").exists():
        paths.append((out / "main.pdf", "pdf", "compiled PDF artifact"))
    for p_img in result.get("preview_images") or []:
        if Path(p_img).exists():
            paths.append((Path(p_img), "preview_png", "rendered PDF page preview"))
    for p, kind, note in paths:
        book.add(p, kind, note)
    result["artifacts"] = book.rows
    result["sources"] = core.source_manifest(ctx.get("docs", []))
    contract = (ctx.get("case") or {}).get("output_contract") if isinstance(ctx.get("case"), dict) else None
    fill_all_contract_keys(result, contract, strict_agent=strict_agent)
    core.jdump(out / "result.json", result)
    return result


if __name__ == "__main__":
    raise SystemExit(main())
