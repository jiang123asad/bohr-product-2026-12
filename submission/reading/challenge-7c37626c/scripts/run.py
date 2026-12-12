#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Equation extraction, symbol grounding and consistency checks.

Supports publisher JATS/MathML (the authoritative structure when present),
case-supplied LaTeX, and a conservative PDF-text reconstruction.  Numeric,
dimensional and limiting-case checks use SymPy; results are consistency tests,
never a claim of mathematical proof.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reading_common as rc  # noqa: E402

CHALLENGE_ID = "challenge-7c37626c"
VERSION = "1.0.0"

GREEK = {
    "α": r"\alpha", "β": r"\beta", "γ": r"\gamma", "δ": r"\delta", "ε": r"\epsilon",
    "ζ": r"\zeta", "η": r"\eta", "θ": r"\theta", "ι": r"\iota", "κ": r"\kappa",
    "λ": r"\lambda", "μ": r"\mu", "ν": r"\nu", "ξ": r"\xi", "π": r"\pi", "ρ": r"\rho",
    "σ": r"\sigma", "τ": r"\tau", "υ": r"\upsilon", "φ": r"\phi", "χ": r"\chi",
    "ψ": r"\psi", "ω": r"\omega", "Γ": r"\Gamma", "Δ": r"\Delta", "Θ": r"\Theta",
    "Λ": r"\Lambda", "Ξ": r"\Xi", "Π": r"\Pi", "Σ": r"\Sigma", "Φ": r"\Phi",
    "Ψ": r"\Psi", "Ω": r"\Omega",
}
SYMBOL_MAP = {
    "×": r"\times", "·": r"\cdot", "−": "-", "–": "-", "±": r"\pm", "∓": r"\mp",
    "≤": r"\leq", "≥": r"\geq", "≠": r"\neq", "≈": r"\approx", "∞": r"\infty",
    "∑": r"\sum", "∏": r"\prod", "∫": r"\int", "∂": r"\partial", "∇": r"\nabla",
    "√": r"\sqrt", "∈": r"\in", "∉": r"\notin", "⊂": r"\subset", "⊆": r"\subseteq",
    "→": r"\to", "←": r"\leftarrow", "↔": r"\leftrightarrow", "∼": r"\sim",
    "∝": r"\propto", "°": r"^{\circ}", "µ": r"\mu", "μ": r"\mu",
}
SUP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿ", "0123456789+-=()n")
SUB = str.maketrans("₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎", "0123456789+-=()")
MATHML_NS = "{http://www.w3.org/1998/Math/MathML}"
XML_NS = "{http://www.w3.org/XML/1998/namespace}"
STRUCTURAL = {"mrow", "math", "semantics", "mstyle", "mpadded", "menclose", "mphantom"}
FUNCTIONS = {"sin", "cos", "tan", "log", "ln", "exp", "lim", "max", "min", "det", "arg"}


def local(tag):
    return tag.split("}")[-1] if isinstance(tag, str) else ""


def esc(text):
    return str(text).replace("\\", r"\backslash ").replace("{", r"\{").replace("}", r"\}")


def mml_to_latex(el):
    tag = local(el.tag)
    kids = list(el)
    if tag == "mn":
        return "".join(el.itertext()).strip()
    if tag == "mi":
        txt = "".join(el.itertext()).strip()
        if tag == "mi" and len(txt) > 1 and txt not in GREEK:
            return r"\mathrm{" + esc(txt) + "} "
        return (GREEK.get(txt, esc(txt))) + " "
    if tag == "mo":
        txt = "".join(el.itertext()).strip()
        return SYMBOL_MAP.get(txt, esc(txt)) + " "
    if tag == "mtext":
        return r"\text{" + esc("".join(el.itertext()).strip()) + "}"
    if tag == "mspace":
        return r"\,"
    if tag == "mfrac" and len(kids) >= 2:
        return r"\frac{" + mml_to_latex(kids[0]).strip() + "}{" + mml_to_latex(kids[1]).strip() + "}"
    if tag == "msup" and len(kids) >= 2:
        return "{" + mml_to_latex(kids[0]).strip() + "}^{" + mml_to_latex(kids[1]).strip() + "}"
    if tag == "msub" and len(kids) >= 2:
        return "{" + mml_to_latex(kids[0]).strip() + "}_{" + mml_to_latex(kids[1]).strip() + "}"
    if tag == "msubsup" and len(kids) >= 3:
        return ("{" + mml_to_latex(kids[0]).strip() + "}_{" + mml_to_latex(kids[1]).strip() +
                "}^{" + mml_to_latex(kids[2]).strip() + "}")
    if tag == "msqrt":
        return r"\sqrt{" + "".join(mml_to_latex(k) for k in kids) + "}"
    if tag == "mroot" and len(kids) >= 2:
        return r"\sqrt[" + mml_to_latex(kids[1]) + "]{" + mml_to_latex(kids[0]) + "}"
    if tag == "mfenced":
        op = el.get("open", "("); cl = el.get("close", ")")
        return r"\left" + op + "".join(mml_to_latex(k) for k in kids) + r"\right" + cl
    if tag == "mtable":
        rows = []
        for tr in el.iter():
            if local(tr.tag) != "mtr":
                continue
            cells = [mml_to_latex(x) for x in list(tr) if local(x.tag) in ("mtd", "mtr")]
            rows.append(" & ".join(cells))
        return r"\begin{matrix}" + r" \\ ".join(rows) + r"\end{matrix}"
    if tag == "semantics":
        return mml_to_latex(kids[0]) if kids else ""
    if tag in ("annotation", "annotation-xml"):
        return ""
    return "".join(mml_to_latex(k) for k in kids)


def find_math_roots(root):
    parents = {c: p for p in root.iter() for c in p}
    roots = []
    for el in root.iter():
        if local(el.tag) != "math":
            continue
        # skip nested math (unusual, but avoid duplicates)
        p = parents.get(el)
        nested = False
        while p is not None:
            if local(p.tag) == "math":
                nested = True; break
            p = parents.get(p)
        if not nested:
            roots.append((el, parents))
    return roots


def formula_id(el, parents, index):
    cur = el
    while cur is not None:
        for key in ("id", XML_NS + "id"):
            v = cur.get(key)
            if v:
                return v
        cur = parents.get(cur)
    return f"eq-{index:03d}"


def formula_label(el, parents, fallback):
    cur = el
    while cur is not None:
        for child in list(cur):
            if local(child.tag) == "label":
                txt = rc.norm_ws("".join(child.itertext()))
                if txt:
                    return txt
        nxt = cur
        parent = parents.get(cur)
        if parent is not None:
            siblings = list(parent)
            if nxt in siblings:
                k = siblings.index(nxt)
                for s in siblings[max(0, k - 2):k + 3]:
                    if local(s.tag) == "label":
                        txt = rc.norm_ws("".join(s.itertext()))
                        if txt:
                            return txt
        cur = parent
    return fallback


def parse_mathml_documents(input_dir):
    equations = []
    xml_files = sorted(Path(input_dir).rglob("*.xml"))
    primary = [p for p in xml_files if "publisher-source" not in p.name.lower()]
    fallback = [p for p in xml_files if "publisher-source" in p.name.lower()]
    for p in primary + ([] if primary else fallback):
        name = p.name.lower()
        try:
            tree = ET.parse(p)
        except Exception:
            continue
        for i, (el, parents) in enumerate(find_math_roots(tree.getroot()), 1):
            eid = formula_id(el, parents, len(equations) + i)
            latex = mml_to_latex(el)
            raw = "".join(el.itertext())
            equations.append({
                "equation_id": eid, "label": formula_label(el, parents, eid),
                "latex": latex, "mathml": ET.tostring(el, encoding="unicode"),
                "raw_text": rc.norm_ws(raw), "source": str(p),
                "page": None, "paragraph_id": None, "bbox": None,
                "origin": "mathml", "confidence": 0.99,
                "ambiguities": [], "reconstruction": False,
            })
    return equations


def unicode_to_latex(text):
    out = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch in SYMBOL_MAP:
            out.append(SYMBOL_MAP[ch])
        elif ch in GREEK:
            out.append(GREEK[ch] + " ")
        elif ch in "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿ":
            j = i
            while j < len(text) and text[j] in "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿ":
                j += 1
            out.append("^{" + text[i:j].translate(SUP) + "}")
            i = j; continue
        elif ch in "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎":
            j = i
            while j < len(text) and text[j] in "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎":
                j += 1
            out.append("_{" + text[i:j].translate(SUB) + "}")
            i = j; continue
        else:
            out.append(ch)
        i += 1
    s = "".join(out)
    s = re.sub(r"(?<![A-Za-z])([A-Za-z])\s*/\s*([A-Za-z0-9]+)", r"\\frac{\1}{\2}", s)
    return rc.norm_ws(s)


def parse_pdf_equations(input_dir, pdfs):
    equations = []
    for p in pdfs:
        try:
            pdf = rc.extract_pdf(p)
        except Exception:
            continue
        for page in pdf.pages:
            blocks = [b for b in page.blocks if b.kind == "text" and b.text.strip()]
            blocks.sort(key=lambda b: (round(b.bbox[1]), b.bbox[0]))
            n = 0
            for b in blocks:
                txt = b.text.strip()
                lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
                for ln in lines:
                    if len(ln) > 180 or not re.search(r"[=<>≤≥≈]", ln):
                        continue
                    if re.search(r"\b(doi|http|www|et al\.|Fig\.|Table)\b", ln, re.I):
                        continue
                    words = re.findall(r"[A-Za-z]{4,}", ln)
                    if len(words) > 12:
                        continue
                    n += 1
                    label = None
                    m = re.search(r"\((\d+[A-Za-z]?)\)\s*$", ln)
                    if m:
                        label = m.group(1)
                    latex = unicode_to_latex(ln)
                    eqid = f"pdf-p{page.number:03d}-e{n:02d}"
                    ambiguities = []
                    if not re.search(r"[α-ωΑ-Ωµμ]", ln) and "√" not in ln and "∑" not in ln and "∫" not in ln:
                        ambiguities.append("plain text line: superscript/subscript/fraction structure may be lost")
                    equations.append({
                        "equation_id": eqid, "label": label or eqid, "latex": latex, "mathml": None,
                        "raw_text": ln, "source": str(p), "page": page.number,
                        "paragraph_id": f"pdf-p{page.number:03d}-b{blocks.index(b) + 1:03d}",
                        "bbox": rc.bbox_round(b.bbox), "origin": "pdf_text_reconstruction",
                        "confidence": 0.35, "ambiguities": ambiguities, "reconstruction": True,
                    })
    return equations


def case_equations(case):
    out = []
    raw = case.get("equations") or case.get("formulas") or []
    if isinstance(raw, dict):
        raw = [dict(v, equation_id=k) for k, v in raw.items() if isinstance(v, dict)]
    for i, e in enumerate(raw if isinstance(raw, list) else [], 1):
        if not isinstance(e, dict):
            continue
        latex = e.get("latex") or e.get("tex") or e.get("expression")
        text = e.get("text") or e.get("raw_text")
        if not latex and text:
            latex = unicode_to_latex(text)
        if not latex:
            continue
        out.append({"equation_id": str(e.get("equation_id") or e.get("id") or f"case-eq-{i:03d}"),
                    "label": str(e.get("label") or e.get("number") or f"({i})"),
                    "latex": latex, "mathml": e.get("mathml"), "raw_text": text or "",
                    "source": e.get("source") or "case.json", "page": e.get("page"),
                    "paragraph_id": e.get("paragraph_id"), "bbox": e.get("bbox"),
                    "origin": "case_supplied", "confidence": 0.9 if e.get("mathml") else 0.7,
                    "ambiguities": [], "reconstruction": False})
    return out


def collect_paragraphs(input_dir, pdfs):
    paras = []
    for p in pdfs:
        try:
            pdf = rc.extract_pdf(p)
        except Exception:
            continue
        for page in pdf.pages:
            blocks = [b for b in page.blocks if b.kind == "text" and b.text.strip()]
            for j, b in enumerate(rc.order_blocks(blocks, page.width, page.height), 1):
                for k, sent in enumerate(rc.split_sentences(b.text)):
                    paras.append({"paragraph_id": f"p{page.number:03d}-b{j:03d}", "sentence_index": k,
                                  "text": rc.norm_ws(sent[2]), "page": page.number,
                                  "bbox": rc.bbox_round(b.bbox), "source": str(p), "char_span": [sent[0], sent[1]]})
    for p in sorted(Path(input_dir).rglob("*.xml")):
        try:
            root = ET.parse(p).getroot()
        except Exception:
            continue
        seen_text = set()
        for i, el in enumerate(e for e in root.iter() if local(e.tag) == "p"):
            txt = rc.norm_ws("".join(el.itertext()))
            if not txt or txt in seen_text:
                continue
            seen_text.add(txt)
            for k, sent in enumerate(rc.split_sentences(txt)):
                paras.append({"paragraph_id": f"xml-p{i + 1:03d}", "sentence_index": k,
                              "text": rc.norm_ws(sent[2]), "page": None, "bbox": None,
                              "source": str(p), "char_span": [sent[0], sent[1]]})
    for p in sorted(Path(input_dir).rglob("*")):
        if p.suffix.lower() not in (".txt", ".md"):
            continue
        try:
            txt = rc.read_text(p)
        except Exception:
            continue
        for j, (a, b, para) in enumerate(rc.split_paragraphs(txt), 1):
            for k, sent in enumerate(rc.split_sentences(para)):
                paras.append({"paragraph_id": f"t{j:03d}", "sentence_index": k, "text": rc.norm_ws(sent[2]),
                              "page": None, "bbox": None, "source": str(p), "char_span": [sent[0], sent[1]]})
    return paras


def latex_symbols(latex):
    if not latex:
        return []
    cmds = re.findall(r"\\[A-Za-z]+", latex)
    keep = [c for c in cmds if c[1:] in GREEK.values() or c[1:] in {
        "alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta", "kappa", "lambda",
        "mu", "nu", "xi", "pi", "rho", "sigma", "tau", "phi", "chi", "psi", "omega",
        "Gamma", "Delta", "Theta", "Lambda", "Xi", "Pi", "Sigma", "Phi", "Psi", "Omega"}]
    latin = re.findall(r"(?<![\\A-Za-z])([A-Za-z])(?![A-Za-z])", latex)
    out = []
    for s in keep + latin:
        s = s[1:] if s.startswith("\\") else s
        if s not in out:
            out.append(s)
    return out


def symbol_table(equations, paragraphs):
    symbols = {}
    for eq in equations:
        for sym in latex_symbols(eq["latex"]):
            entry = symbols.setdefault(sym, {"symbol": sym, "description": None, "unit": None, "range": None,
                                             "origin": "unknown", "definition_quote": None, "page": None,
                                             "paragraph_id": None, "char_span": None, "equation_ids": [],
                                             "confidence": 0.0})
            entry["equation_ids"].append(eq["equation_id"])
    for sym, entry in symbols.items():
        pats = [
            re.compile(r"\b" + re.escape(sym) + r"\s+(?:is|denotes|represents|stands for|refers to)\s+([^.;]{3,180})", re.I),
            re.compile(r"\bwhere\s+" + re.escape(sym) + r"\s+(?:is|=)\s*([^.;]{1,180})", re.I),
            re.compile(r"\b" + re.escape(sym) + r"\s*=\s*([^.;]{1,120})"),
            re.compile(r"\b" + re.escape(sym) + r"\s*\(([^)]{1,40})\)\s*(?:is|denotes|represents)", re.I),
        ]
        best = None
        for para in paragraphs:
            for pat in pats:
                m = pat.search(para["text"])
                if m:
                    best = (para, m); break
            if best:
                break
        if best:
            para, m = best
            desc = rc.norm_ws(m.group(1))[:180]
            entry.update({"description": desc, "origin": "explicit", "definition_quote": para["text"][:300],
                          "page": para["page"], "paragraph_id": para["paragraph_id"],
                          "char_span": para["char_span"], "confidence": 0.8})
            unit = re.search(r"(\d+(?:\.\d+)?)\s*(mol|mmol|µmol|μmol|mg|g|kg|mM|M|m|cm|mm|nm|s|min|h|K|°C|Pa|kPa|MPa|V|A|W|J|N|Hz|%)", desc)
            if unit:
                entry["unit"] = unit.group(2)
            else:
                unit = re.search(r"\b(?:in|units? of|measured in)\s+([A-Za-z\u00b5\u03bc%°]+(?:\s*/\s*[A-Za-z0-9^]+)?)\b", desc, re.I)
                if unit:
                    entry["unit"] = unit.group(1).replace(" ", "")
            rng = re.search(r"(\[|\()\s*[-+]?\d+(?:\.\d+)?\s*,\s*[-+]?\d+(?:\.\d+)?\s*(\]|\))", para["text"])
            if rng:
                entry["range"] = rng.group(0)
        elif any(re.search(r"\b" + re.escape(sym) + r"\b", p["text"]) for p in paragraphs):
            para = next(p for p in paragraphs if re.search(r"\b" + re.escape(sym) + r"\b", p["text"]))
            entry.update({"origin": "context", "definition_quote": para["text"][:300], "page": para["page"],
                          "paragraph_id": para["paragraph_id"], "char_span": para["char_span"], "confidence": 0.3})
        if entry["description"] is None:
            entry["description"] = "not defined in the supplied text"
    return symbols


# --------------------------- checks ---------------------------

DIMENSIONS = ("kg", "m", "s", "A", "K", "mol", "cd")
UNIT_DIMS = {
    "1": {}, "%": {}, "": {}, "rad": {}, "sr": {},
    "kg": {"kg": 1}, "g": {"kg": 1, "scale": -3}, "mg": {"kg": 1, "scale": -6}, "µg": {"kg": 1, "scale": -9},
    "m": {"m": 1}, "cm": {"m": 1, "scale": -2}, "mm": {"m": 1, "scale": -3}, "nm": {"m": 1, "scale": -9},
    "s": {"s": 1}, "min": {"s": 1, "scale": 1}, "h": {"s": 1}, "Hz": {"s": -1},
    "A": {"A": 1}, "K": {"K": 1}, "mol": {"mol": 1}, "M": {"mol": 1, "scale": 0},
    "N": {"kg": 1, "m": 1, "s": -2}, "J": {"kg": 1, "m": 2, "s": -2}, "W": {"kg": 1, "m": 2, "s": -3},
    "Pa": {"kg": 1, "m": -1, "s": -2}, "V": {"kg": 1, "m": 2, "s": -3, "A": -1},
    "C": {"A": 1, "s": 1}, "Ω": {"kg": 1, "m": 2, "s": -3, "A": -2},
    "m/s": {"m": 1, "s": -1}, "m/s^2": {"m": 1, "s": -2}, "mg/L": {"kg": 1, "m": -3},
    "kg/m^3": {"kg": 1, "m": -3}, "mol/L": {"mol": 1, "m": -3},
}


def parse_unit(unit):
    if not unit:
        return None
    raw = unit.strip().replace(" ", "").replace("·", "*")
    if raw in UNIT_DIMS:
        d = {k: v for k, v in UNIT_DIMS[raw].items() if k != "scale"}
        return d
    u = raw.replace("^", "**").replace("µ", "u").replace("μ", "u")
    if u in UNIT_DIMS:
        d = {k: v for k, v in UNIT_DIMS[u].items() if k != "scale"}
        return d
    # base unit raised to a numeric power, e.g. s**-2
    m = re.match(r"^([A-Za-z]+)\*\*(-?\d+(?:\.\d+)?)$", u)
    if m:
        base = parse_unit(m.group(1))
        if base is None:
            return None
        k = float(m.group(2))
        return {a: b * k for a, b in base.items()}
    # compound a/b and a*b
    for op in ("/", "*"):
        if op in u:
            a, b = u.split(op, 1)
            da, db = parse_unit(a), parse_unit(b)
            if da is None or db is None:
                return None
            if op == "/":
                return {k: da.get(k, 0) - db.get(k, 0) for k in set(da) | set(db)}
            return {k: da.get(k, 0) + db.get(k, 0) for k in set(da) | set(db)}
    return None


def add_dim(a, b):
    keys = set(a) | set(b)
    return {k: a.get(k, 0) + b.get(k, 0) for k in keys if a.get(k, 0) + b.get(k, 0) != 0}


def dim_equal(a, b):
    return all(abs(a.get(k, 0) - b.get(k, 0)) < 1e-9 for k in set(a) | set(b))


def dim_of_expr(expr, units, unknown):
    import sympy as sp
    if expr.is_Number:
        return {}
    if expr.is_Symbol:
        if expr.name in units:
            return parse_unit(units[expr.name])
        unknown.add(expr.name)
        return {}
    if isinstance(expr, sp.Add):
        dims = [dim_of_expr(a, units, unknown) for a in expr.args]
        if any(d is None for d in dims):
            return None
        first = dims[0]
        for d in dims[1:]:
            if not dim_equal(first, d):
                return "mismatch"
        return first
    if isinstance(expr, sp.Mul):
        total = {}
        for a in expr.args:
            d = dim_of_expr(a, units, unknown)
            if d is None or d == "mismatch":
                return d
            total = add_dim(total, d)
        return total
    if isinstance(expr, sp.Pow):
        base = dim_of_expr(expr.base, units, unknown)
        exp = expr.exp
        if base is None or base == "mismatch":
            return base
        if not exp.is_number:
            unknown.add(str(exp)); return None
        return {k: v * float(exp) for k, v in base.items()}
    if isinstance(expr, (sp.sin, sp.cos, sp.tan, sp.exp, sp.log, sp.sqrt)):
        d = dim_of_expr(expr.args[0], units, unknown)
        if d == "mismatch":
            return d
        if d and not dim_equal(d, {}):
            return "mismatch"
        if isinstance(expr, sp.sqrt):
            return {k: v / 2 for k, v in (d or {}).items()}
        return {}
    if expr.is_Function:
        return dim_of_expr(expr.args[0], units, unknown) if expr.args else None
    return None


def expr_parse(text, values=None):
    import sympy as sp
    s = (text or "").strip().strip("$")
    s = s.replace("^", "**").replace("−", "-").replace("×", "*").replace("·", "*")
    s = s.replace("µ", "u").replace("μ", "u")
    local = {k: sp.Symbol(k) for k in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", s) if k not in FUNCTIONS}
    return sp.sympify(s, locals=local)


def run_check(check, equations_by_id):
    kind = (check.get("type") or check.get("kind") or check.get("check_type") or "numeric").lower()
    out = {"check_id": check.get("id") or check.get("check_id") or f"check-{abs(hash(json.dumps(check, sort_keys=True))) % 10000:04d}",
           "equation_id": check.get("equation_id") or check.get("equation"), "type": kind,
           "status": "insufficient", "proven": False,
           "method": "sympy consistency test; not a proof", "input": check,
           "computed": None, "expected": check.get("expected"), "error": None, "notes": []}
    eq = equations_by_id.get(out["equation_id"])
    if out["equation_id"] and not eq:
        out["error"] = f"equation_id {out['equation_id']} not found"
        out["notes"].append("check not executed")
        return out
    import sympy as sp
    try:
        if kind in ("dimension", "dimensional", "units"):
            units = check.get("symbol_units") or check.get("units") or {}
            eq_latex = (eq or {}).get("latex") or ""
            default_lhs, default_rhs = (eq_latex.split("=", 1) + [""])[:2] if "=" in eq_latex else ("", "")
            lhs = expr_parse(check.get("lhs") or default_lhs)
            rhs = expr_parse(check.get("rhs") or default_rhs)
            unknown = set()
            dl = dim_of_expr(lhs, units, unknown)
            dr = dim_of_expr(rhs, units, unknown)
            if dl == "mismatch" or dr == "mismatch":
                out["status"] = "fail"; out["error"] = "dimension mismatch inside one side"
            elif dl is None or dr is None or unknown:
                out["status"] = "insufficient"
                out["error"] = "missing unit for symbol(s): " + ", ".join(sorted(unknown))
            else:
                out["computed"] = {"lhs": dl, "rhs": dr}
                out["status"] = "pass" if dim_equal(dl, dr) else "fail"
                if out["status"] == "fail":
                    out["error"] = "left and right dimensions differ"
        elif kind in ("numeric", "numerical", "substitution", "value"):
            expr = expr_parse(check.get("expression") or check.get("rhs") or "")
            values = {k: sp.Float(v) if isinstance(v, (int, float)) else sp.sympify(v) for k, v in (check.get("values") or {}).items()}
            val = sp.N(expr.subs(values))
            expected = sp.N(sp.sympify(check.get("expected")))
            tol = float(check.get("tolerance") or check.get("abs_tolerance") or 1e-9)
            rel = float(check.get("rel_tolerance") or 0)
            err = abs(float(val - expected))
            out["computed"] = {"value": float(val), "expected": float(expected), "abs_error": err,
                               "rel_error": err / max(1e-12, abs(float(expected)))}
            out["status"] = "pass" if (err <= tol or err <= rel * abs(float(expected))) else "fail"
            if out["status"] == "fail":
                out["error"] = f"value differs by {err:g}"
        elif kind in ("limit", "limiting", "limit_case"):
            expr = expr_parse(check.get("expression") or "")
            sym = sp.Symbol(check.get("symbol") or "x")
            point = sp.sympify(check.get("point") if check.get("point") is not None else 0)
            direction = check.get("direction") or "+-"
            val = sp.limit(expr, sym, point, dir=direction)
            expected = sp.sympify(check.get("expected")) if check.get("expected") is not None else None
            out["computed"] = {"limit": str(val), "point": str(point)}
            if expected is None:
                out["status"] = "pass" if val not in (sp.zoo, sp.nan, sp.oo, -sp.oo) else "fail"
            else:
                out["status"] = "pass" if sp.simplify(val - expected) == 0 else "fail"
                if out["status"] == "fail":
                    out["error"] = f"limit {val} != expected {expected}"
        elif kind in ("identity", "symbolic", "equivalence"):
            lhs = expr_parse(check.get("lhs") or "")
            rhs = expr_parse(check.get("rhs") or "")
            diff = sp.simplify(lhs - rhs)
            out["computed"] = {"difference": str(diff)}
            out["status"] = "pass" if diff == 0 else "fail"
            if out["status"] == "fail":
                out["error"] = "expressions are not symbolically identical under the supplied assumptions"
        else:
            out["status"] = "insufficient"
            out["error"] = f"unsupported check type: {kind}"
    except Exception as exc:
        out["status"] = "error"; out["error"] = f"{type(exc).__name__}: {exc}"
    out["proof"] = False
    return out


def write_artifacts(result, out_dir):
    out = Path(out_dir)
    rc.dump_json({"equations": result["equations"], "symbols": result["symbols"],
                  "verification": result["verification"]}, out / "equations.json")
    tex = ["% Equation extraction; reconstructed PDF lines are marked in equations.json.", ""]
    for e in result["equations"]:
        tex.append(f"% {e['equation_id']} | {e['origin']} | confidence={e['confidence']}")
        tex.append(r"\begin{equation}")
        tex.append(e["latex"])
        tex.append(r"\label{" + str(e["equation_id"]).replace("_", ":") + "}")
        tex.append(r"\end{equation}")
        tex.append("")
    rc.write_text("\n".join(tex), out / "equations.tex")
    rows = []
    for s in result["symbols"].values():
        rows.append({"symbol": s["symbol"], "description": s["description"], "unit": s["unit"], "range": s["range"],
                     "origin": s["origin"], "equation_ids": ";".join(s["equation_ids"]),
                     "paragraph_id": s["paragraph_id"], "page": s["page"], "confidence": s["confidence"],
                     "definition_quote": s["definition_quote"]})
    rc.write_csv(rows, out / "symbols.csv", ["symbol", "description", "unit", "range", "origin",
                                            "equation_ids", "paragraph_id", "page", "confidence", "definition_quote"])
    rc.dump_json(result["verification"], out / "checks.json")
    lines = ["# Equation report", "", result["summary"], "", "## Equations", ""]
    for e in result["equations"]:
        lines.append(f"### `{e['equation_id']}` — {e['label']}")
        lines.append(f"- origin: `{e['origin']}`, confidence: {e['confidence']}, source: `{e['source']}`")
        lines.append(f"- page: {e['page']}, paragraph: `{e['paragraph_id']}`")
        lines.append("```latex")
        lines.append(e["latex"])
        lines.append("```")
        if e["ambiguities"]:
            lines.append("- ambiguities: " + "; ".join(e["ambiguities"]))
        lines.append("")
    lines += ["## Symbols", "", "| symbol | definition | unit | range | origin | locator |", "|---|---|---|---|---|---|"]
    for s in result["symbols"].values():
        lines.append(f"| {s['symbol']} | {str(s['description'])[:100]} | {s['unit'] or '—'} | {s['range'] or '—'} | {s['origin']} | {s['paragraph_id'] or '—'} |")
    lines += ["", "## Checks", ""]
    for c in result["verification"]["checks"]:
        lines.append(f"- `{c['check_id']}` ({c['type']}, {c['equation_id']}): **{c['status']}** — {c.get('error') or 'as expected'}")
    lines += ["", "## Limits", ""]
    for x in result.get("uncertainty") or []:
        lines.append(f"- {x}")
    rc.write_text("\n".join(lines) + "\n", out / "report.md")
    return ["equations.json", "equations.tex", "symbols.csv", "checks.json", "report.md"]


def main(argv=None):
    ap = argparse.ArgumentParser(description="Extract equations, ground symbols and run consistency checks.")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--task", default="")
    args = ap.parse_args(argv)
    rc.ensure_utf8_stdout()
    input_dir, out_dir = Path(args.input), Path(args.out)
    explicit = None
    if input_dir.is_file() and input_dir.suffix.lower() == ".json":
        explicit = input_dir; input_dir = input_dir.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    Path(args.work).mkdir(parents=True, exist_ok=True)
    case, case_path = (rc.load_json(explicit, {}) or {}, explicit) if explicit else rc.find_case(input_dir)
    pdfs = sorted(input_dir.rglob("*.pdf"))
    builder = rc.ResultBuilder(rc.case_id_of(case), CHALLENGE_ID, case.get("output_contract"), out_dir)
    builder.add_change("start", f"equations {VERSION}")
    if case_path:
        builder.add_source(case_path, "ok", "case")

    equations = []
    equations += parse_mathml_documents(input_dir)
    equations += case_equations(case)
    equations += parse_pdf_equations(input_dir, pdfs)
    # dedupe by equation_id, keep MathML first
    seen, unique = set(), []
    for e in equations:
        if e["equation_id"] in seen:
            continue
        seen.add(e["equation_id"]); unique.append(e)
    equations = unique
    paragraphs = collect_paragraphs(input_dir, pdfs)
    symbols = symbol_table(equations, paragraphs)

    eq_by_id = {e["equation_id"]: e for e in equations}
    checks = case.get("checks") or case.get("verification_checks") or []
    if isinstance(checks, dict):
        checks = [dict(v, id=k) for k, v in checks.items() if isinstance(v, dict)]
    check_results = [run_check(c, eq_by_id) for c in checks if isinstance(c, dict)]
    status_counts = {}
    for c in check_results:
        status_counts[c["status"]] = status_counts.get(c["status"], 0) + 1

    verification = {
        "checks": check_results,
        "checks_requested": len(checks),
        "checks_executed": len(check_results),
        "pass": status_counts.get("pass", 0), "fail": status_counts.get("fail", 0),
        "insufficient": status_counts.get("insufficient", 0), "error": status_counts.get("error", 0),
        "proof_claimed": False,
        "note": "SymPy dimensional/numeric/limit checks test consistency under supplied values and units; they do not prove the paper's derivation.",
    }

    if not equations:
        status = "partial"
        summary = ("No formula representation (MathML/LaTeX) and no reproducible equation data were found. "
                   "The case is insufficient for equation extraction or verification; no formula or numeric value was invented.")
        builder.result["insufficient_evidence"] = True
        builder.add_missing("formula representation (MathML/LaTeX) or equation text")
        builder.add_missing("reproducible numeric data for substitution")
        builder.add_uncertainty("the supplied snapshot has no formula representation; reverse-engineering was not attempted")
    else:
        if check_results and any(c["status"] in ("fail", "error", "insufficient") for c in check_results):
            status = "partial"
        elif not check_results and checks:
            status = "partial"
        else:
            status = "ok"
        summary = (f"Extracted {len(equations)} equation(s) and {len(symbols)} symbol(s); "
                   f"{len(check_results)} check(s): {verification['pass']} pass, {verification['fail']} fail, "
                   f"{verification['insufficient']} insufficient, {verification['error']} error. "
                   "Checks are consistency tests, not proofs.")
        if not check_results:
            builder.add_uncertainty("no verification checks were supplied; no numeric/dimensional claim is made")
        for c in check_results:
            if c["status"] != "pass":
                builder.add_uncertainty(f"check {c['check_id']} {c['status']}: {c.get('error')}")

    builder.result.update({
        "status": status, "summary": summary,
        "equations": equations, "equation_count": len(equations),
        "symbols": symbols, "symbol_count": len(symbols),
        "verification": verification,
        "paragraph_count": len(paragraphs),
        "counts": {"equations": len(equations), "symbols": len(symbols),
                   "checks": len(check_results), "pass": verification["pass"], "fail": verification["fail"]},
        "task_notes": rc.task_text(input_dir)[:1500] if rc.task_text(input_dir) else None,
    })
    for e in equations:
        builder.add_evidence(f"equation {e['equation_id']}", e["source"],
                             f"page={e['page']}; paragraph={e['paragraph_id']}; label={e['label']}",
                             quote=(e["raw_text"] or e["latex"])[:300])
    for c in check_results:
        builder.add_evidence(f"check {c['check_id']}", str(case_path or ""), f"equation={c['equation_id']}",
                             quote=json.dumps(c.get("input", {}), ensure_ascii=False)[:300])
    if equations and all(e["origin"] == "pdf_text_reconstruction" for e in equations):
        builder.add_uncertainty("all equations come from PDF text lines; superscript/subscript/fraction structure may be lost and is flagged per equation")
    if any(s["origin"] == "unknown" for s in symbols.values()):
        builder.add_missing("symbol definitions for: " + ", ".join(sorted(s["symbol"] for s in symbols.values() if s["origin"] == "unknown")))
    builder.add_uncertainty("Symbol definitions are matched by lexical patterns; 'not defined in the supplied text' is not a claim that the paper never defines it outside the supplied snapshot")
    builder.add_uncertainty("No proof is claimed; dimensional/numeric checks can pass for a wrong derivation and fail for a correct one with missing units")

    rc.apply_contract(builder, case.get("output_contract"), CONTRACT_ALIASES)
    builder.add_change("extract_complete", f"{len(equations)} equations, {len(check_results)} checks")
    rc.dump_json(builder.result, out_dir / "result.json")
    for name in write_artifacts(builder.result, out_dir):
        builder.add_artifact(name, "equation")
    rc.dump_json(builder.result, out_dir / "result.json")
    print(f"{status.upper()} -> {out_dir / 'result.json'} ({len(equations)} equations, {verification['pass']}/{len(check_results)} checks pass)")
    return 0


CONTRACT_ALIASES = {
    "equations": "equations", "formulas": "equations", "symbols": "symbols", "variables": "symbols",
    "checks": "verification", "verification": "verification", "derivation": "equations",
    "latex": "equations", "mathml": "equations",
}


if __name__ == "__main__":
    sys.exit(main())
