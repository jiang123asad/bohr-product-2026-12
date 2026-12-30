"""Extract candidate terms from source text and validate an English-Chinese glossary."""
import re

_STOP_ACRONYMS = set("""
THE AND FOR WITH FROM THIS THAT THESE THOSE WERE WAS ARE NOT BUT ALL CAN HAS HAVE
ITS OUR THEY THEIR THEN THAN WHEN WHICH USING USED ALSO INTO SUCH MORE MOST SOME
EACH BOTH ONLY OVER BEEN MAY ONE TWO THREE FOUR FIVE SIX SEVEN EIGHT NINE TEN
FIG FIGS TAB TABLE TABLES EQ EQS SEC SECTION REF REFS NO VS ET AL OR AN AS AT BY
IN IS IT OF ON TO WE HE IF SO DO UP US ME MY BE HER HIS SHE YOU YOUR HERE THERE
WHAT WILL WOULD COULD SHOULD ABOUT AFTER BEFORE UNDER BETWEEN THROUGH DURING WHERE
WHILE OTHER SAME VERY JUST LIKE WELL EVEN BACK DOWN OUT OFF AGAIN FEW MANY MUCH
NEW OLD FIRST LAST NEXT LATER EARLY HIGH LOW RESULTS RESULT CONCLUSION CONCLUSIONS
DISCUSSION INTRODUCTION METHODS METHOD MATERIALS ABSTRACT KEYWORDS BACKGROUND
OBJECTIVE OBJECTIVES PURPOSE AIM AIMS STUDY STUDIES SIGNIFICANCE FINDINGS
""".split())

_ROMAN = set("II III IV VI VII VIII IX XI XII XIII XIV XV".split())

_PHRASE_STOP = set("""
The This These Those That There Here We Our In A An It Its As At By For From On To
With Without Within Using Via However Therefore Moreover Furthermore Finally First
Second Third Results Result Discussion Conclusion Conclusions Introduction Methods
Method Materials Figure Fig Table Eq Equations Equation Section Appendix
Supplementary Keywords Abstract Background Objective Objectives Aim Aims Purpose
""".split())

_STOP_HYPHEN = set("e-mail e-mails".split())

_ELEMENTS = set("""
H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn
Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La
Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po
At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg
Cn Nh Fl Mc Lv Ts Og
""".split())

_CONNECTORS = set("of and the a an for in on with by to from using via as or at".split())

_BOUNDARY = set("""
was were is are be been being the a an by of in on at for from with using via to
and or that which this these those we it its has have had can may could should
would will not no
""".split())

_ACRONYM_RE = re.compile(r"(?<![A-Za-z0-9])([A-Z]{2,})(?![A-Za-z0-9])")
_PHRASE_RE = re.compile(r"(?<![A-Za-z0-9-])([A-Z][a-z]+(?:[ \t]+[A-Z][a-z]+){1,3})(?![A-Za-z0-9-])")
_HYPHEN_RE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)+)(?![A-Za-z0-9])")
_GREEK_RE = re.compile(
    r"(?<![A-Za-z0-9\u0370-\u03ff])([\u0370-\u03ff]{1,2}\d*(?:-[A-Za-z][A-Za-z0-9]*)?)(?![A-Za-z0-9\u0370-\u03ff])"
)
_FORMULA_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9\-\u2212])([A-Z][A-Za-z0-9()+\-\u2212]*)(?![A-Za-z0-9])")
_PAREN_RE = re.compile(r"\(([^()\n]{1,40})\)")
_SHORT_RE = re.compile(r"^[A-Z][A-Z0-9\-]{1,11}s?$")
_CHARGE_RE = re.compile(r"\d*[+\-\u2212]+$")
_PAIR_CUT = re.compile(r"(?:[.;:!?](?=\s)|[\n\r()]|,(?!\d))")
_PHRASE_TRIM_RE = re.compile(r"\s+")

_KIND_ORDER = {
    "acronym": 0,
    "phrase": 1,
    "hyphenated": 2,
    "greek": 3,
    "formula": 4,
    "long_form": 5,
}


def _uniq(items):
    out = []
    for item in items:
        if item not in out:
            out.append(item)
    return out


def _texts(d):
    if not isinstance(d, dict):
        raise ValueError("input must be a JSON object")
    out = []
    for key, section in (("title", "title"), ("abstract", "abstract")):
        v = d.get(key)
        if v is None:
            continue
        if isinstance(v, dict):
            v = v.get("text", v.get("src", v.get("source", "")))
        elif isinstance(v, (list, tuple)):
            v = " ".join(str(x) for x in v if x is not None)
        s = str(v).strip()
        if s:
            out.append({"id": key, "section": section, "text": s})
    secs = d.get("sections")
    if secs is None:
        secs = []
    if not isinstance(secs, list):
        raise ValueError("sections must be a list")
    for i, item in enumerate(secs):
        if isinstance(item, dict):
            text = item.get("text")
            if text is None:
                text = item.get("src", item.get("source", ""))
            sid = item.get("id")
            if sid is None or str(sid).strip() == "":
                sid = "S%d" % (i + 1)
            section = str(item.get("section") or "unknown")
            s = "" if text is None else str(text)
            if s.strip():
                out.append({"id": str(sid), "section": section, "text": s})
        else:
            s = "" if item is None else str(item)
            if s.strip():
                out.append({"id": "S%d" % (i + 1), "section": "unknown", "text": s})
    return out


def _valid_formula(tok):
    if not tok or len(tok) < 2 or not tok[0].isupper():
        return False
    s = tok
    has_charge = False
    m = _CHARGE_RE.search(s)
    if m:
        has_charge = True
        s = s[:m.start()]
    if not s or not s[0].isupper():
        return False
    i = 0
    n = len(s)
    atoms = 0
    digits = 0
    stack = []
    group_atoms = 0
    while i < n:
        c = s[i]
        if c == "(":
            stack.append(group_atoms)
            group_atoms = 0
            i += 1
        elif c == ")":
            if not stack or group_atoms == 0:
                return False
            inner = group_atoms
            stack.pop()
            group_atoms += inner
            i += 1
            while i < n and s[i].isdigit():
                i += 1
                digits += 1
        elif c.isupper():
            sym = c
            if i + 1 < n and s[i + 1].islower():
                sym = s[i:i + 2]
            if sym not in _ELEMENTS:
                return False
            atoms += 1
            group_atoms += 1
            i += len(sym)
            while i < n and s[i].isdigit():
                i += 1
                digits += 1
        else:
            return False
    if stack:
        return False
    return atoms >= 2 or digits >= 1 or has_charge


def _is_formula(tok):
    if not _valid_formula(tok):
        return False
    has_digit = any(ch.isdigit() for ch in tok)
    has_lower = any(ch.islower() for ch in tok)
    has_charge = bool(_CHARGE_RE.search(tok))
    return has_digit or has_lower or has_charge


def _trim_phrase(tokens):
    while len(tokens) > 1 and tokens[0] in _PHRASE_STOP:
        tokens = tokens[1:]
    while len(tokens) > 1 and tokens[-1] in _PHRASE_STOP:
        tokens = tokens[:-1]
    return tokens


def _trim_token(tok):
    return tok.strip("\"'“”‘’()[]{}.,;:")


def _initials(tokens, first_part_only, skip_connectors):
    out = []
    for tok in tokens:
        parts = [p for p in re.split(r"[-/]", tok) if p]
        for k, p in enumerate(parts):
            if k > 0 and first_part_only:
                break
            if not p or not p[0].isalpha():
                continue
            if skip_connectors and p.lower() in _CONNECTORS:
                continue
            out.append(p[0].upper())
    return "".join(out)


def _is_subseq(short, initials):
    if len(initials) < len(short):
        return False
    it = iter(initials)
    return all(ch in it for ch in short)


def _find_long_form(text, paren_start, short):
    prefix = text[:paren_start]
    cut = 0
    for m in _PAIR_CUT.finditer(prefix):
        cut = m.end()
    seg = prefix[cut:]
    tokens = [t for t in (_trim_token(x) for x in seg.split()) if t]
    if not tokens:
        return None
    tokens = tokens[-8:]
    target = short.replace("-", "").upper()
    for L in range(1, len(tokens) + 1):
        sub = tokens[-L:]
        for first_only in (True, False):
            for skip in (True, False):
                if _initials(sub, first_only, skip) == target:
                    return " ".join(sub)
    for L in range(1, len(tokens) + 1):
        sub = tokens[-L:]
        if not sub[0][0].isalpha() or sub[0][0].upper() != target[0]:
            continue
        for first_only in (True, False):
            for skip in (True, False):
                ini = _initials(sub, first_only, skip)
                if len(ini) >= len(target) and _is_subseq(target, ini):
                    return " ".join(sub)
    picked = []
    for tok in reversed(tokens):
        if not tok[0].isalpha() or tok.lower() in _BOUNDARY:
            break
        picked.insert(0, tok)
        if len(picked) >= 4:
            break
    if picked and picked[0][0].upper() == target[0]:
        return " ".join(picked)
    return None


def _valid_short(short):
    if not short or len(short) > 12:
        return False
    if not re.fullmatch(r"[A-Z][A-Z0-9\-]*", short):
        return False
    if short.endswith("-") or "--" in short:
        return False
    if sum(1 for ch in short if ch.isalpha()) < 2:
        return False
    if short in _STOP_ACRONYMS or short in _ROMAN:
        return False
    return True


def _new_cand(kind, term):
    return {"term": term, "count": 0, "sections": [], "kind": kind, "_surfaces": {}}


def _put(cands, kind, key, surface, count, sections, surfaces=None):
    ck = (kind, key)
    c = cands.get(ck)
    if c is None:
        c = _new_cand(kind, surface)
        cands[ck] = c
    c["count"] += count
    for sec in sections:
        if sec not in c["sections"]:
            c["sections"].append(sec)
    if surfaces is not None:
        for s, n in surfaces.items():
            c["_surfaces"][s] = c["_surfaces"].get(s, 0) + n
    else:
        c["_surfaces"][surface] = c["_surfaces"].get(surface, 0) + count


def _add(cands, kind, key, surface, section):
    _put(cands, kind, key, surface, 1, [section])


def _term_pattern(term):
    term = _PHRASE_TRIM_RE.sub(" ", str(term)).strip()
    if not term:
        return None
    low = term.lower()
    forms = {low}
    if low[-1].isalpha():
        forms.add(low + "s")
        if low.endswith(("s", "x", "z", "ch", "sh")):
            forms.add(low + "es")
        if len(low) > 1 and low.endswith("y") and low[-2] not in "aeiou":
            forms.add(low[:-1] + "ies")
    parts = sorted(forms, key=len, reverse=True)
    body = "|".join(re.escape(p) for p in parts)
    return re.compile(
        r"(?<![A-Za-z0-9\u0370-\u03ff])(?:" + body + r")(?![A-Za-z0-9\u0370-\u03ff])",
        re.IGNORECASE,
    )


def _phrase_pattern(phrase):
    toks = [t for t in _PHRASE_TRIM_RE.split(phrase.strip()) if t]
    body = r"\s+".join(re.escape(t) for t in toks)
    return re.compile(r"(?<![A-Za-z0-9])" + body + r"(?![A-Za-z0-9])", re.IGNORECASE)


def _glossary(d, texts):
    g = d.get("glossary")
    if g is None:
        g = {}
    if not isinstance(g, dict):
        raise ValueError("glossary must be an object mapping English term to Chinese translation")
    entries = []
    issues = []
    for k, v in g.items():
        raw = str(k)
        term = _PHRASE_TRIM_RE.sub(" ", raw).strip()
        if isinstance(v, dict):
            zh = v.get("zh", v.get("translation", ""))
        else:
            zh = v
        zh = "" if zh is None else str(zh).strip()
        entries.append({"term": term, "raw": raw, "zh": zh})
    for e in entries:
        if not e["term"]:
            issues.append({"kind": "empty_term", "term": e["raw"]})
        elif not e["zh"]:
            issues.append({"kind": "empty_translation", "term": e["term"]})
    groups = {}
    for e in entries:
        if e["term"]:
            groups.setdefault(e["term"].lower(), []).append(e)
    for group in groups.values():
        if len(group) < 2:
            continue
        terms = []
        zhs = []
        for e in group:
            if e["term"] not in terms:
                terms.append(e["term"])
            if e["zh"] and e["zh"] not in zhs:
                zhs.append(e["zh"])
        if len(zhs) > 1:
            issues.append({"kind": "case_variant_conflict", "terms": terms, "translations": zhs})
        else:
            issues.append({"kind": "duplicate_en", "terms": terms})
    used = []
    unused = []
    checked = bool(texts)
    if checked:
        for e in entries:
            if not e["term"]:
                continue
            pat = _term_pattern(e["term"])
            if pat is not None and any(pat.search(t["text"]) for t in texts):
                used.append(e["term"])
            else:
                unused.append(e["term"])
                issues.append({"kind": "unused_term", "term": e["term"], "translation": e["zh"]})
    return entries, issues, _uniq(used), _uniq(unused), checked


def run(d):
    texts = _texts(d)
    cands = {}
    pairs = {}
    long_forms = {}

    for t in texts:
        text = t["text"]
        sec = t["section"]
        for m in _ACRONYM_RE.finditer(text):
            s = m.group(1)
            if s in _STOP_ACRONYMS or s in _ROMAN:
                continue
            _add(cands, "acronym", s, s, sec)
        for m in _PHRASE_RE.finditer(text):
            toks = _trim_phrase(m.group(1).split())
            if len(toks) < 2:
                continue
            surface = " ".join(toks)
            _add(cands, "phrase", surface.lower(), surface, sec)
        for m in _HYPHEN_RE.finditer(text):
            s = m.group(1)
            if s.lower() in _STOP_HYPHEN or re.fullmatch(r"[A-Za-z]\d+(?:-[A-Za-z]\d+)+", s):
                continue
            _add(cands, "hyphenated", s.lower(), s, sec)
        for m in _GREEK_RE.finditer(text):
            s = m.group(1)
            _add(cands, "greek", s, s, sec)
        for m in _FORMULA_TOKEN_RE.finditer(text):
            s = m.group(1)
            if _is_formula(s):
                _add(cands, "formula", s, s, sec)
        for m in _PAREN_RE.finditer(text):
            raw = m.group(1).strip()
            if not raw or not _SHORT_RE.match(raw):
                continue
            short = raw[:-1] if raw.endswith("s") else raw
            if not _valid_short(short):
                continue
            long = _find_long_form(text, m.start(), short)
            if not long or len(long.split()) > 6 or long.strip().lower() == short.lower():
                continue
            pk = (long.lower(), short)
            p = pairs.get(pk)
            if p is None:
                p = {"short": short, "long": long, "count": 0, "sections": [], "_surfaces": {}}
                pairs[pk] = p
            p["count"] += 1
            p["_surfaces"][long] = p["_surfaces"].get(long, 0) + 1
            if sec not in p["sections"]:
                p["sections"].append(sec)

    pair_list = []
    for p in pairs.values():
        surfaces = p.pop("_surfaces")
        long_surface = max(surfaces.items(), key=lambda kv: kv[1])[0]
        short = p["short"]
        if ("acronym", short) not in cands:
            cands[("acronym", short)] = {
                "term": short,
                "count": p["count"],
                "sections": list(p["sections"]),
                "kind": "acronym",
                "_surfaces": {short: p["count"]},
            }
        lk = long_surface.lower()
        if lk not in long_forms:
            long_forms[lk] = {"surface": long_surface, "surfaces": dict(surfaces)}
        else:
            for k, v in surfaces.items():
                long_forms[lk]["surfaces"][k] = long_forms[lk]["surfaces"].get(k, 0) + v
        pair_list.append({
            "short": short,
            "long": long_surface,
            "count": p["count"],
            "sections": list(p["sections"]),
        })

    for lk, lf in long_forms.items():
        pat = _phrase_pattern(lf["surface"])
        total = 0
        secs = []
        for t in texts:
            n = len(pat.findall(t["text"]))
            if n:
                total += n
                if t["section"] not in secs:
                    secs.append(t["section"])
        if total:
            _put(cands, "long_form", lk, lf["surface"], total, secs, surfaces=lf["surfaces"])

    candidates = []
    for c in cands.values():
        surfaces = c.pop("_surfaces")
        if surfaces:
            c["term"] = max(surfaces.items(), key=lambda kv: kv[1])[0]
        candidates.append(c)
    candidates.sort(key=lambda x: (-x["count"], _KIND_ORDER.get(x["kind"], 99), x["term"].lower(), x["term"]))
    pair_list.sort(key=lambda x: (-x["count"], x["short"], x["long"].lower()))

    entries, issues, used, unused, checked = _glossary(d, texts)
    by_kind = {}
    for c in candidates:
        by_kind[c["kind"]] = by_kind.get(c["kind"], 0) + 1
    sections = []
    for t in texts:
        if t["section"] not in sections:
            sections.append(t["section"])
    summary = {
        "texts": len(texts),
        "characters": sum(len(t["text"]) for t in texts),
        "sections": sections,
        "candidates": len(candidates),
        "by_kind": by_kind,
        "pairs": pair_list,
        "glossary_terms": len(entries),
        "glossary_checked": checked,
        "glossary_used": used,
        "glossary_unused": unused,
        "glossary_issue_count": len(issues),
    }
    return {"candidates": candidates, "glossary_issues": issues, "summary": summary}


if __name__ == "__main__":
    import json
    import sys
    from pathlib import Path

    payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
    print(json.dumps(run(payload), ensure_ascii=False, indent=2, allow_nan=False))
