"""Regression tests for glossary.py using synthetic (non-official) samples."""
from glossary import run

sample = {
    "title": "X-ray diffraction and scanning electron microscopy of SiO2 catalysts",
    "abstract": "X-ray diffraction (XRD) and scanning electron microscopy (SEM) were used. The \u03b1 phase and \u03b2 phase of TiO2 were compared.",
    "sections": [
        {"id": "P1", "section": "body", "text": "X-ray diffraction (XRD) patterns of SiO2 and Al2O3 were collected. The \u03b1-Fe2O3 and \u03ba-Al2O3 phases appeared. Scanning Electron Microscopy images showed high-resolution surfaces."},
        {"id": "P2", "section": "body", "text": "Density functional theory (DFT) and Fourier Transform Infrared spectroscopy were applied. In-situ X-ray diffraction was performed at 25 \u00b0C. The \u03b2 phase was stable."},
        {"id": "P3", "section": "caption", "text": "Fig. 1. XRD patterns of SiO2 with \u03b1 and \u03b2 peaks."},
    ],
    "glossary": {
        "XRD": "X\u5c04\u7ebf\u884d\u5c04",
        "xrd": "X\u5c04\u7ebf\u884d\u5c04",
        "SEM": "\u626b\u63cf\u7535\u5b50\u663e\u5fae\u955c",
        "SiO2": "\u4e8c\u6c27\u5316\u7845",
        "sio2": "\u6c27\u5316\u7845",
        "X-ray diffraction": "X\u5c04\u7ebf\u884d\u5c04",
        "unobtainium": "\u4e0d\u5b58\u5728\u5143\u7d20",
        "catalyst": "",
        " ": "",
        "In-situ": "\u539f\u4f4d",
    },
}

r = run(sample)
cands = r["candidates"]
for c in cands:
    assert set(c) == {"term", "count", "sections", "kind"}, c
by = {(c["kind"], c["term"]): c for c in cands}

# acronyms (>= 2 uppercase letters, stop words dropped, pair-derived acronyms merged)
assert by[("acronym", "XRD")]["count"] == 3, by[("acronym", "XRD")]
assert by[("acronym", "XRD")]["sections"] == ["abstract", "body", "caption"]
assert by[("acronym", "SEM")]["count"] == 1
assert by[("acronym", "DFT")]["count"] == 1
assert not any(c["term"] in ("THE", "AND", "OF", "FIG") for c in cands)

# capitalized multi-word phrases (2-4 words)
assert by[("phrase", "Scanning Electron Microscopy")]["count"] == 1
assert by[("phrase", "Scanning Electron Microscopy")]["sections"] == ["body"]
assert by[("phrase", "Fourier Transform Infrared")]["count"] == 1

# hyphenated terms
assert by[("hyphenated", "X-ray")]["count"] == 4, by[("hyphenated", "X-ray")]
assert by[("hyphenated", "X-ray")]["sections"] == ["title", "abstract", "body"]
assert by[("hyphenated", "high-resolution")]["count"] == 1
assert by[("hyphenated", "In-situ")]["count"] == 1

# greek symbols and greek-labelled compounds
assert by[("greek", "\u03b1")]["count"] == 2
assert by[("greek", "\u03b1")]["sections"] == ["abstract", "caption"]
assert by[("greek", "\u03b2")]["count"] == 3
assert by[("greek", "\u03b1-Fe2O3")]["count"] == 1
assert by[("greek", "\u03ba-Al2O3")]["count"] == 1

# chemical formulas with digits / element case
assert by[("formula", "SiO2")]["count"] == 3, by[("formula", "SiO2")]
assert by[("formula", "SiO2")]["sections"] == ["title", "body", "caption"]
assert by[("formula", "TiO2")]["count"] == 1
assert by[("formula", "Al2O3")]["count"] == 1

# parenthetical pairs: full form and abbreviation both recorded
assert by[("long_form", "X-ray diffraction")]["count"] == 4
assert by[("long_form", "X-ray diffraction")]["sections"] == ["title", "abstract", "body"]
assert by[("long_form", "scanning electron microscopy")]["count"] == 3
assert by[("long_form", "Density functional theory")]["count"] == 1
pairs = {(p["short"], p["long"]): p for p in r["summary"]["pairs"]}
assert pairs[("XRD", "X-ray diffraction")]["count"] == 2
assert pairs[("XRD", "X-ray diffraction")]["sections"] == ["abstract", "body"]
assert pairs[("SEM", "scanning electron microscopy")]["count"] == 1
assert pairs[("DFT", "Density functional theory")]["count"] == 1

# candidate ordering: count descending
counts = [c["count"] for c in cands]
assert counts == sorted(counts, reverse=True)

# summary
s = r["summary"]
assert s["texts"] == 5 and s["candidates"] == len(cands)
assert s["by_kind"] == {"acronym": 3, "phrase": 2, "hyphenated": 3, "greek": 4, "formula": 3, "long_form": 3}, s["by_kind"]
assert s["glossary_terms"] == 10 and s["glossary_checked"] is True
assert set(s["glossary_used"]) == {"XRD", "xrd", "SEM", "SiO2", "sio2", "X-ray diffraction", "catalyst", "In-situ"}
assert s["glossary_unused"] == ["unobtainium"]

# glossary issues
issues = r["glossary_issues"]
kinds = [i["kind"] for i in issues]
assert sorted(kinds) == ["case_variant_conflict", "duplicate_en", "empty_term", "empty_translation", "unused_term"], kinds
dup = next(i for i in issues if i["kind"] == "duplicate_en")
assert dup["terms"] == ["XRD", "xrd"]
conf = next(i for i in issues if i["kind"] == "case_variant_conflict")
assert conf["terms"] == ["SiO2", "sio2"]
assert conf["translations"] == ["\u4e8c\u6c27\u5316\u7845", "\u6c27\u5316\u7845"]
assert next(i for i in issues if i["kind"] == "empty_translation")["term"] == "catalyst"
assert next(i for i in issues if i["kind"] == "unused_term")["term"] == "unobtainium"
assert s["glossary_issue_count"] == len(issues)

# all-caps heading words are filtered out
stop = run({"sections": [{"id": "Z1", "section": "body", "text": "THE RESULTS AND THE DISCUSSION"}]})
assert stop["candidates"] == [], stop["candidates"]

# no source text: glossary checks are skipped instead of flagging every entry
empty = run({"glossary": {"XRD": "X\u5c04\u7ebf\u884d\u5c04", "ghost": "\u5e7d\u7075"}})
assert empty["candidates"] == []
assert empty["glossary_issues"] == []
assert empty["summary"]["glossary_checked"] is False
assert empty["summary"]["glossary_used"] == [] and empty["summary"]["glossary_unused"] == []

# plain string sections and missing text keys are tolerated
loose = run({"sections": ["The XRD pattern of TiO2."]})
assert any(c["term"] == "XRD" for c in loose["candidates"])
assert any(c["term"] == "TiO2" for c in loose["candidates"])

# invalid structure is rejected
for bad in ({"sections": "not a list"}, {"glossary": ["XRD"]}, []):
    try:
        run(bad)
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError for %r" % (bad,))

print("PASS glossary")
