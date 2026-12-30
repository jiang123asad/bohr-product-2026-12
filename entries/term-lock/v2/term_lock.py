"""Check whether every glossary term in src uses the locked translation in tgt."""
import re


def _uniq(items):
    out = []
    for item in items:
        if item not in out:
            out.append(item)
    return out


def _term_pattern(term):
    term = term.strip()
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
    return re.compile(r"(?<![A-Za-z0-9\u0370-\u03ff])(?:" + body + r")(?![A-Za-z0-9\u0370-\u03ff])", re.IGNORECASE)


def _glossary(d):
    g = d.get("glossary")
    if g is None:
        g = {}
    if not isinstance(g, dict):
        raise ValueError("glossary must be an object mapping English term to Chinese translation")
    expected = {}
    variants = {}
    issues = []
    for k, v in g.items():
        term = str(k).strip()
        if not term:
            issues.append({"kind": "empty_glossary_term"})
            continue
        alts = []
        if isinstance(v, dict):
            zh = v.get("zh", v.get("translation", ""))
            alts = [str(x) for x in (v.get("variants") or [])]
        else:
            zh = v
        zh = str(zh or "").strip()
        if not zh:
            issues.append({"kind": "empty_glossary_translation", "term": term})
            continue
        expected[term] = zh
        variants[term] = _uniq([a for a in alts if a and a != zh])
    extra = d.get("variants")
    if isinstance(extra, dict):
        for k, v in extra.items():
            term = str(k).strip()
            if term in variants and isinstance(v, list):
                variants[term] = _uniq(variants[term] + [str(x) for x in v if x and str(x) != expected[term]])
    return expected, variants, issues


def _segments(d):
    segs = d.get("segments")
    if segs is None:
        segs = []
    if not isinstance(segs, list):
        raise ValueError("segments must be a list")
    out = []
    issues = []
    seen = set()
    for i, s in enumerate(segs):
        if not isinstance(s, dict):
            issues.append({"kind": "segment_not_object", "index": i})
            s = {}
        sid = s.get("id")
        if sid is None or str(sid).strip() == "":
            sid = "S%d" % (i + 1)
            issues.append({"kind": "missing_id", "index": i, "assigned": sid})
        sid = str(sid)
        if sid in seen:
            issues.append({"kind": "duplicate_id", "id": sid})
        seen.add(sid)
        src = s.get("src", s.get("source", ""))
        tgt = s.get("tgt", s.get("target", s.get("translation", "")))
        out.append({
            "id": sid,
            "section": str(s.get("section") or "unknown"),
            "src": "" if src is None else str(src),
            "tgt": "" if tgt is None else str(tgt),
        })
    return out, issues


def run(d):
    expected, variants, input_issues = _glossary(d)
    segs, seg_issues = _segments(d)
    input_issues = input_issues + seg_issues
    terms = list(expected.keys())
    patterns = {t: _term_pattern(t) for t in terms}
    violations = []
    data = {}
    for t in terms:
        data[t] = {
            "expected": expected[t],
            "source_segments": [],
            "renderings": {},
            "variants": variants.get(t, []),
        }

    for seg in segs:
        tgt = seg["tgt"]
        for t in terms:
            pat = patterns[t]
            if pat is None:
                continue
            exp = expected[t]
            alts = variants.get(t, [])
            src_has = pat.search(seg["src"]) is not None
            exp_in = bool(exp) and exp in tgt
            alt_hits = [a for a in alts if a in tgt]
            if src_has:
                data[t]["source_segments"].append(seg["id"])
                if exp_in:
                    rendering = exp
                    if alt_hits:
                        violations.append({
                            "kind": "mixed_render",
                            "id": seg["id"],
                            "section": seg["section"],
                            "term": t,
                            "expected": exp,
                            "found": alt_hits,
                            "level": "violation",
                        })
                else:
                    others = []
                    for t2 in terms:
                        if t2 == t:
                            continue
                        zh2 = expected[t2]
                        if zh2 and zh2 != exp and zh2 in tgt and zh2 not in alt_hits:
                            others.append(zh2)
                    if alt_hits:
                        rendering = alt_hits[0]
                        found = alt_hits
                    elif others:
                        rendering = others[0]
                        found = others
                    else:
                        rendering = "(missing)"
                        found = []
                    violations.append({
                        "kind": "missing_expected",
                        "id": seg["id"],
                        "section": seg["section"],
                        "term": t,
                        "expected": exp,
                        "found": found,
                        "level": "violation",
                    })
                bucket = data[t]["renderings"].setdefault(rendering, {"ids": [], "sections": []})
                bucket["ids"].append(seg["id"])
                if seg["section"] not in bucket["sections"]:
                    bucket["sections"].append(seg["section"])
            else:
                if exp_in:
                    violations.append({
                        "kind": "unexpected_render",
                        "id": seg["id"],
                        "section": seg["section"],
                        "term": t,
                        "expected": exp,
                        "found": [exp],
                        "level": "hint",
                    })

    term_renderings = {}
    conflicts = []
    for t in terms:
        rd = data[t]
        renderings = {}
        for r, bucket in rd["renderings"].items():
            renderings[r] = {"ids": bucket["ids"], "sections": bucket["sections"]}
        actual = [r for r in renderings if r != "(missing)"]
        conflict = len(actual) > 1
        term_renderings[t] = {
            "expected": rd["expected"],
            "source_segments": rd["source_segments"],
            "renderings": renderings,
            "conflict": conflict,
            "variants": rd["variants"],
        }
        if conflict:
            ids = []
            sections = []
            entries = []
            for r in renderings:
                if r == "(missing)":
                    continue
                entries.append({"rendering": r, "ids": renderings[r]["ids"], "sections": renderings[r]["sections"]})
                ids.extend(renderings[r]["ids"])
                for s in renderings[r]["sections"]:
                    if s not in sections:
                        sections.append(s)
            conflicts.append({
                "term": t,
                "expected": rd["expected"],
                "renderings": entries,
                "ids": ids,
                "sections": sections,
            })

    by_kind = {}
    for v in violations:
        by_kind[v["kind"]] = by_kind.get(v["kind"], 0) + 1
    used = [t for t in terms if data[t]["source_segments"]]
    uncovered = [t for t in terms if not data[t]["source_segments"]]
    seg_bad = []
    for v in violations:
        if v["level"] == "violation" and v["id"] not in seg_bad:
            seg_bad.append(v["id"])
    coverage = {
        "glossary_terms": len(terms),
        "segments": len(segs),
        "terms_used": used,
        "terms_uncovered": uncovered,
        "term_segment_hits": {t: len(data[t]["source_segments"]) for t in terms},
        "segments_with_violations": seg_bad,
        "violation_counts": by_kind,
        "confirmed_count": sum(1 for v in violations if v["level"] == "violation"),
        "hint_count": sum(1 for v in violations if v["level"] == "hint"),
    }
    return {
        "input_issues": input_issues,
        "violations": violations,
        "conflicts": conflicts,
        "term_renderings": term_renderings,
        "coverage": coverage,
    }


if __name__ == "__main__":
    import json
    import sys
    from pathlib import Path

    payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
    print(json.dumps(run(payload), ensure_ascii=False, indent=2, allow_nan=False))
