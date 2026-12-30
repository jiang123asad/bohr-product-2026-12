"""Check paragraph alignment and preservation of numbers, markers and negation in a translation."""
import re
import unicodedata

CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")


def _norm_width(s):
    s = unicodedata.normalize("NFKC", s)
    return s.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")


_CIT_STRIP = re.compile(r"\[\s*\d+(?:\s*[,;]\s*\d+|\s*-\s*\d+)*\s*\]")
_NUM_RE = re.compile(r"\d+(?:[.,]\d+)*")


def _norm_num(tok):
    t = tok
    if "," in t and "." in t:
        t = t.replace(",", "")
    elif "," in t:
        if re.fullmatch(r"\d{1,3}(?:,\d{3})+", t):
            t = t.replace(",", "")
        else:
            t = t.replace(",", ".")
    if "." in t:
        a, b = t.split(".", 1)
        a = a.lstrip("0") or "0"
        b = b.rstrip("0")
        return a + ("." + b if b else "")
    return t.lstrip("0") or "0"


def _numbers(text):
    t = _CIT_STRIP.sub(" ", _norm_width(text))
    return {_norm_num(m.group(0)) for m in _NUM_RE.finditer(t)}


def _numkey(x):
    try:
        return (0, float(x))
    except ValueError:
        return (1, x)


_UNIT_ALIASES = {
    "%": ["%", "百分之"],
    "°C": ["°C", "°c", "摄氏度"],
    "‰": ["‰", "千分之"],
    "mg": ["mg", "毫克"],
    "kg": ["kg", "千克", "公斤"],
    "μg": ["μg", "µg", "微克"],
    "ng": ["ng", "纳克"],
    "pg": ["pg", "皮克"],
    "g": ["g", "克"],
    "mL": ["mL", "ml", "毫升"],
    "μL": ["μL", "µL", "μl", "µl", "微升"],
    "L": ["L", "升"],
    "nm": ["nm", "纳米"],
    "μm": ["μm", "µm", "um", "微米"],
    "mm": ["mm", "毫米"],
    "cm": ["cm", "厘米"],
    "km": ["km", "千米", "公里"],
    "m": ["m", "米"],
    "ms": ["ms", "毫秒"],
    "min": ["min", "分钟"],
    "h": ["h", "hr", "小时"],
    "s": ["s", "秒"],
    "d": ["d", "天", "日"],
    "K": ["K", "开尔文"],
    "mM": ["mM", "mmol/L", "毫摩尔"],
    "μM": ["μM", "µM", "μmol/L", "微摩尔"],
    "nM": ["nM", "nmol/L", "纳摩尔"],
    "M": ["M", "mol/L", "摩尔"],
    "mol": ["mol", "摩尔"],
    "mmol": ["mmol", "毫摩尔"],
    "μmol": ["μmol", "µmol", "微摩尔"],
    "kHz": ["kHz", "千赫"],
    "MHz": ["MHz", "兆赫"],
    "GHz": ["GHz", "吉赫"],
    "Hz": ["Hz", "赫兹"],
    "keV": ["keV", "千电子伏"],
    "MeV": ["MeV", "兆电子伏"],
    "eV": ["eV", "电子伏"],
    "kV": ["kV", "千伏"],
    "mV": ["mV", "毫伏"],
    "V": ["V", "伏"],
    "mA": ["mA", "毫安"],
    "A": ["A", "安"],
    "mW": ["mW", "毫瓦"],
    "kW": ["kW", "千瓦"],
    "W": ["W", "瓦"],
    "kPa": ["kPa", "千帕"],
    "MPa": ["MPa", "兆帕"],
    "GPa": ["GPa", "吉帕"],
    "Pa": ["Pa", "帕"],
    "rpm": ["rpm", "转/分", "转每分"],
    "Da": ["Da", "道尔顿"],
    "kDa": ["kDa", "千道尔顿"],
    "bp": ["bp", "碱基对"],
    "kb": ["kb", "千碱基"],
}
_UNIT_SYNONYMS = {}
for _canon, _aliases in _UNIT_ALIASES.items():
    for _a in _aliases:
        _UNIT_SYNONYMS.setdefault(_a, _canon)
_UNIT_TOKENS = sorted(_UNIT_SYNONYMS, key=lambda x: (-len(x), x))
_UNIT_RX = re.compile(
    r"(?<![\d.])(\d+(?:[.,]\d+)*)\s*(" + "|".join(re.escape(u) for u in _UNIT_TOKENS) + r")(?![A-Za-z])"
)


def _units(text):
    t = _CIT_STRIP.sub(" ", _norm_width(text))
    out = []
    for m in _UNIT_RX.finditer(t):
        canon = _UNIT_SYNONYMS.get(m.group(2))
        if canon:
            out.append((_norm_num(m.group(1)), canon))
    return out


def _has_unit(text, canon):
    t = _norm_width(text)
    for a in _UNIT_ALIASES.get(canon, [canon]):
        if not a:
            continue
        if re.search(r"[A-Za-z]", a):
            if re.search(r"(?<![A-Za-z])" + re.escape(a) + r"(?![A-Za-z])", t):
                return True
        elif a in t:
            return True
    return False


def _canon_id(g):
    return re.sub(r"\s+", "", g).lower()


def _canon_cit(g):
    parts = []
    for p in re.split(r"[,;]", g):
        p = re.sub(r"\s+", "", p)
        if not p:
            continue
        if "-" in p:
            a, b = p.split("-", 1)
            try:
                p = str(int(a)) + "-" + str(int(b))
            except ValueError:
                pass
        else:
            try:
                p = str(int(p))
            except ValueError:
                pass
        parts.append(p)

    def key(x):
        try:
            return (0, int(re.split(r"-", x)[0]))
        except ValueError:
            return (1, x)

    return "cit:" + ",".join(sorted(set(parts), key=key))


_MARK_RULES = [
    (re.compile(r"\b(?:eqs?\.?|equations?)\s*\(?\s*(\d+(?:\s*-\s*\d+)?)\s*\)?", re.IGNORECASE),
     lambda m: "eq:" + _canon_id(m.group(1))),
    (re.compile(r"(?:(?<!方)式|公式|方程)\s*[（(]?\s*(\d+(?:\s*-\s*\d+)?)\s*[）)]?"),
     lambda m: "eq:" + _canon_id(m.group(1))),
    (re.compile(r"\b(?:figs?\.?|figures?)\s*(\d+[a-z]?(?:\s*-\s*\d+[a-z]?)?)", re.IGNORECASE),
     lambda m: "fig:" + _canon_id(m.group(1))),
    (re.compile(r"(?:附图|图)\s*(\d+[a-z]?(?:\.\d+[a-z]?)?(?:\s*-\s*\d+[a-z]?)?)", re.IGNORECASE),
     lambda m: "fig:" + _canon_id(m.group(1))),
    (re.compile(r"\b(?:tabs?\.?|tables?)\s*(\d+[a-z]?(?:\s*-\s*\d+[a-z]?)?)", re.IGNORECASE),
     lambda m: "tab:" + _canon_id(m.group(1))),
    (re.compile(r"(?<![发列代外仪表图])表\s*(\d+[a-z]?(?:\s*-\s*\d+[a-z]?)?)", re.IGNORECASE),
     lambda m: "tab:" + _canon_id(m.group(1))),
    (re.compile(r"\b(?:sections?|secs?\.?)\s*(\d+(?:\.\d+)*)", re.IGNORECASE),
     lambda m: "sec:" + _canon_id(m.group(1))),
    (re.compile(r"第\s*(\d+(?:\.\d+)*)\s*节"),
     lambda m: "sec:" + _canon_id(m.group(1))),
    (re.compile(r"\[\s*(\d+(?:\s*[,;]\s*\d+|\s*-\s*\d+)*)\s*\]"),
     lambda m: _canon_cit(m.group(1))),
    (re.compile(r"\(\s*(\d+(?:\s*-\s*\d+)?)\s*\)"),
     lambda m: "paren:" + _canon_id(m.group(1))),
]


def _markers(text):
    t = _norm_width(text)
    claimed = []
    found = {}
    for rx, fn in _MARK_RULES:
        for m in rx.finditer(t):
            s, e = m.span()
            if any(not (e <= a or s >= b) for a, b in claimed):
                continue
            claimed.append((s, e))
            canon = fn(m)
            if canon not in found:
                found[canon] = m.group(0)
    return found


_NEG_RULES = [
    ("negation",
     re.compile(r"(?i)(?:\bno\b(?!\s+(?:less|more|fewer|greater)\s+than)|\b(?:not|never|cannot|nor|neither|none|nothing|without)\b|\b\w+n't\b)"),
     ["不", "无", "未", "没", "非", "否", "勿", "免", "缺乏", "缺少", "无法", "不能", "不得", "并未", "从未"]),
    ("only",
     re.compile(r"(?i)\b(?:only|solely|merely|exclusively)\b"),
     ["仅", "只", "唯", "专门"]),
    ("except",
     re.compile(r"(?i)\b(?:except|excluding|other than|apart from)\b"),
     ["除", "之外", "以外", "不含", "不包括", "排除"]),
    ("until",
     re.compile(r"(?i)\b(?:until|till)\b"),
     ["直到", "直至", "之前", "以前", "前"]),
    ("at_least",
     re.compile(r"(?i)\b(?:at least|at minimum|no less than|no fewer than)\b"),
     ["至少", "不少于", "不低于", "起码", "以上"]),
    ("at_most",
     re.compile(r"(?i)\b(?:at most|at maximum|no more than|no greater than|up to)\b"),
     ["至多", "最多", "不超过", "不高于", "以内", "以下", "多达"]),
    ("less_than",
     re.compile(r"(?i)\b(?:(?<!no )less than|(?<!no )fewer than)\b"),
     ["少于", "小于", "低于", "不足", "未满"]),
    ("more_than",
     re.compile(r"(?i)\b(?:(?<!no )more than|(?<!no )greater than|exceed(?:s|ed|ing)?)\b"),
     ["多于", "大于", "高于", "超过", "超出", "以上"]),
    ("instead",
     re.compile(r"(?i)\b(?:rather than|instead of)\b"),
     ["而非", "而不是", "代替", "取代", "相反"]),
    ("unless",
     re.compile(r"(?i)\bunless\b"),
     ["除非"]),
]


def _length_bounds(src, tgt):
    s = re.sub(r"\s+", "", src)
    t = re.sub(r"\s+", "", tgt)
    sc = len(CJK_RE.findall(s)) / max(1, len(s))
    tc = len(CJK_RE.findall(t)) / max(1, len(t))
    if sc < 0.1 and tc > 0.3:
        return (0.2, 1.5)
    if sc > 0.3 and tc < 0.1:
        return (0.8, 4.0)
    return (0.3, 3.0)


def _text_of(item, side):
    if item is None:
        return ""
    return str(item)


def _items(value, side):
    out = []
    if value is None:
        return out
    if isinstance(value, dict):
        for k, v in value.items():
            if isinstance(v, dict):
                text = v.get("text", v.get(side, v.get("src" if side == "source" else "tgt", "")))
            else:
                text = v
            out.append({"id": str(k), "text": _text_of(text, side)})
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            if isinstance(item, dict):
                sid = item.get("id")
                if sid is None or str(sid) == "":
                    sid = str(idx + 1)
                text = item.get("text")
                if text is None:
                    text = item.get(side, item.get("src" if side == "source" else "tgt", ""))
                out.append({"id": str(sid), "text": _text_of(text, side)})
            else:
                out.append({"id": str(idx + 1), "text": _text_of(item, side)})
    else:
        raise ValueError("source and target must be lists or maps")
    return out


def _load(d):
    if isinstance(d.get("segments"), list):
        src = []
        tgt = []
        for idx, s in enumerate(d["segments"]):
            if not isinstance(s, dict):
                continue
            sid = s.get("id")
            if sid is None or str(sid) == "":
                sid = str(idx + 1)
            src.append({
                "id": str(sid),
                "text": _text_of(s.get("src", s.get("source", s.get("text", ""))), "source"),
            })
            tgt.append({
                "id": str(sid),
                "text": _text_of(s.get("tgt", s.get("target", s.get("translation", ""))), "target"),
            })
        return src, tgt
    if "source" in d or "target" in d:
        return _items(d.get("source"), "source"), _items(d.get("target"), "target")
    raise ValueError("need source/target or segments")


def run(d):
    src, tgt = _load(d)
    override = d.get("length_ratio_bounds")
    if override is not None and (not isinstance(override, (list, tuple)) or len(override) != 2):
        raise ValueError("length_ratio_bounds must be [low, high]")

    issues = []
    review = []
    src_ids = [x["id"] for x in src]
    tgt_ids = [x["id"] for x in tgt]

    s_map = {}
    for x in src:
        s_map.setdefault(x["id"], x["text"])
    t_map = {}
    for x in tgt:
        t_map.setdefault(x["id"], x["text"])

    def dups(ids):
        seen = set()
        out = []
        for i in ids:
            if i in seen and i not in out:
                out.append(i)
            seen.add(i)
        return out

    dup_src = dups(src_ids)
    dup_tgt = dups(tgt_ids)
    for i in dup_src:
        issues.append({"kind": "duplicate_id", "side": "source", "id": i})
    for i in dup_tgt:
        issues.append({"kind": "duplicate_id", "side": "target", "id": i})

    missing_ids = []
    for i in src_ids:
        if i not in t_map and i not in missing_ids:
            missing_ids.append(i)
            issues.append({"kind": "missing_target", "id": i})
    extra_ids = []
    for i in tgt_ids:
        if i not in s_map and i not in extra_ids:
            extra_ids.append(i)
            issues.append({"kind": "extra_target", "id": i})

    common_src = []
    for i in src_ids:
        if i in t_map and i not in common_src:
            common_src.append(i)
    common_tgt = []
    for i in tgt_ids:
        if i in s_map and i not in common_tgt:
            common_tgt.append(i)

    order_ok = common_src == common_tgt
    if not order_ok:
        k = 0
        for idx, (a, b) in enumerate(zip(common_src, common_tgt)):
            if a != b:
                k = idx
                break
        else:
            k = min(len(common_src), len(common_tgt))
        issues.append({
            "kind": "order_mismatch",
            "detail": {
                "index": k,
                "source_id": common_src[k] if k < len(common_src) else None,
                "target_id": common_tgt[k] if k < len(common_tgt) else None,
            },
        })

    for sid in common_src:
        s = s_map[sid]
        t = t_map[sid]
        s_strip = s.strip()
        t_strip = t.strip()
        if not s_strip and not t_strip:
            continue
        if s_strip and not t_strip:
            issues.append({"kind": "empty_target", "id": sid})
            continue
        if not s_strip:
            review.append({"kind": "empty_source", "id": sid})
            continue
        if re.sub(r"\s+", " ", s_strip) == re.sub(r"\s+", " ", t_strip):
            review.append({"kind": "identical_to_source", "id": sid})

        sn = _numbers(s)
        tn = _numbers(t)
        miss = sorted(sn - tn, key=_numkey)
        add = sorted(tn - sn, key=_numkey)
        if miss:
            issues.append({"kind": "missing_number", "id": sid, "missing": miss})
        if add:
            issues.append({"kind": "added_number", "id": sid, "added": add})

        for num, unit in _units(s):
            if num not in tn:
                continue
            if not _has_unit(t, unit):
                review.append({"kind": "unit_check", "id": sid, "number": num, "unit": unit})

        sm = _markers(s)
        tm = _markers(t)
        missing_marks = [{"marker": k, "source_text": sm[k]} for k in sm if k not in tm]
        if missing_marks:
            issues.append({"kind": "missing_marker", "id": sid, "missing": missing_marks})

        groups = []
        hits = []
        for g, rx, hints in _NEG_RULES:
            m = rx.search(s)
            if m and not any(h in t for h in hints):
                groups.append(g)
                hits.append(m.group(0))
        if groups:
            review.append({"kind": "negation_check", "id": sid, "groups": groups, "matched": hits})

        s_ns = re.sub(r"\s+", "", s)
        t_ns = re.sub(r"\s+", "", t)
        if len(s_ns) >= 20:
            lo, hi = override if override is not None else _length_bounds(s, t)
            ratio = len(t_ns) / float(len(s_ns))
            if ratio < lo or ratio > hi:
                review.append({"kind": "length_ratio", "id": sid, "ratio": round(ratio, 3), "bounds": [lo, hi]})

    issue_kinds = {}
    for x in issues:
        issue_kinds[x["kind"]] = issue_kinds.get(x["kind"], 0) + 1
    review_kinds = {}
    for x in review:
        review_kinds[x["kind"]] = review_kinds.get(x["kind"], 0) + 1
    counts = {
        "source_segments": len(src),
        "target_segments": len(tgt),
        "aligned_segments": len(common_src),
        "issues": len(issues),
        "review": len(review),
        "issue_kinds": issue_kinds,
        "review_kinds": review_kinds,
    }
    alignment = {
        "missing_in_target": missing_ids,
        "extra_in_target": extra_ids,
        "duplicate_source": dup_src,
        "duplicate_target": dup_tgt,
        "order_ok": order_ok,
    }
    return {
        "counts": counts,
        "alignment": alignment,
        "issues": issues,
        "review": review,
    }


if __name__ == "__main__":
    import json
    import sys
    from pathlib import Path

    payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
    print(json.dumps(run(payload), ensure_ascii=False, indent=2, allow_nan=False))
