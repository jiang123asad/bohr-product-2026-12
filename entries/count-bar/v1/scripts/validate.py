#!/usr/bin/env python3
"""Independent validator for the S04 grouped-statistics package."""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import figurekit as fk  # noqa: E402
import run  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--report", default="/app/output/validation.json")
    args = ap.parse_args(argv)
    out = os.path.dirname(os.path.abspath(args.result))
    case = fk.load_case(args.input)
    result = fk.read_json(args.result, {}) or {}
    stats = fk.read_json(os.path.join(out, "stats.json"), {}) or {}
    val = fk.Validation()
    val.check("result-present", bool(result), "result.json missing")
    val.check("case-id", str(result.get("case_id")) == fk.case_id_of(case),
              f"{result.get('case_id')} != {fk.case_id_of(case)}")
    val.check("status", result.get("status") in ("ok", "partial", "empty", "error"),
              str(result.get("status")))
    contract = fk.contract_copy(case)
    if contract is not None:
        val.check("contract-preserved", result.get("output_contract") == contract,
                  "output_contract not verbatim")
    for a in result.get("artifacts") or []:
        p = os.path.join(out, a.get("path", ""))
        val.check(f"artifact:{a.get('path')}", os.path.isfile(p), "missing")
        if os.path.isfile(p):
            val.check(f"hash:{os.path.basename(p)}", fk.sha256(p) == a.get("sha256"), "sha mismatch")

    val.check("stats-present", bool(stats), "stats.json missing")
    groups = stats.get("groups") or []
    val.check("groups", len(groups) >= 1, "no groups")
    for g in groups:
        n = g.get("n")
        if n is not None:
            val.check(f"n-int:{g.get('group')}", float(n).is_integer() and n >= 1, str(n))
        if g.get("mean") is None:
            val.check(f"mean:{g.get('group')}", False, "missing mean")
        if g.get("sem") is not None and g.get("sd") is not None and g.get("n"):
            val.check(f"sem-formula:{g.get('group')}",
                      abs(g["sem"] - g["sd"] / math.sqrt(g["n"])) < 1e-6, "SEM formula")
        if g.get("ci95") is not None and g.get("sem") is not None and g.get("n", 1) > 1:
            val.check(f"ci-formula:{g.get('group')}",
                      abs(g["ci95"] / g["sem"] - run.t_crit(g["n"] - 1)) < 1e-6, "CI formula")
    # rederive from raw CSV if present
    src = stats.get("input")
    src_path = os.path.join(os.path.dirname(os.path.abspath(args.input)), src) if src else None
    if stats.get("mode") == "raw" and src_path and os.path.isfile(src_path):
        rows, cols, _, _ = fk.read_table(src_path)
        gcol = run.find_col(cols, run.GROUP_ALIASES)
        vcol = run.find_col(cols, run.VALUE_ALIASES)
        raw = {}
        for r in rows:
            g = str(r.get(gcol) or "").strip()
            v = fk.to_float(r.get(vcol))
            if g and v is not None:
                raw.setdefault(g, []).append(v)
        for g in groups:
            vals = raw.get(g["group"], [])
            val.check(f"raw-n:{g['group']}", g["n"] == len(vals), f"{g['n']} vs {len(vals)}")
            if vals:
                mean = sum(vals) / len(vals)
                val.check(f"raw-mean:{g['group']}", abs(mean - g["mean"]) < 1e-9, f"{mean} vs {g['mean']}")
    # p values must be in range and match raw recomputation
    for t in stats.get("tests") or []:
        if t.get("p") is not None:
            val.check(f"p-range:{t['a']}-{t['b']}", 0 <= t["p"] <= 1, str(t["p"]))
            if stats.get("mode") == "raw" and t.get("test", "").startswith("Welch t-test"):
                try:
                    from scipy.stats import ttest_ind
                    p = ttest_ind(raw[t["a"]], raw[t["b"]], equal_var=False).pvalue
                    val.check(f"p-rederived:{t['a']}-{t['b']}", abs(p - t["p"]) < 1e-9,
                              f"{p} vs {t['p']}")
                except Exception as exc:  # noqa: BLE001
                    val.warn("p-rederived", False, str(exc))
    # labels in SVG
    svg = os.path.join(out, "figure.svg")
    if os.path.isfile(svg):
        try:
            doc = fk.SVGDocument(svg)
            text = " ".join(t["text"] for t in doc.texts())
            for g in groups:
                val.check(f"label:{g['group']}", g["group"] in text, "group label missing")
                if g.get("n"):
                    val.check(f"n-label:{g['group']}", f"n={int(g['n'])}" in text, "n label missing")
            val.check("svg-size", abs(doc.size["mm_w"] - stats.get("figure_width_mm", 120)) < 1,
                      f"{doc.size['mm_w']}")
        except Exception as exc:  # noqa: BLE001
            val.check("svg-parse", False, str(exc))
    else:
        val.check("svg-present", False, "figure.svg missing")
    png = os.path.join(out, "figure.png")
    if os.path.isfile(png):
        pi = fk.png_info(png)
        val.check("png-readable", "error" not in pi, pi.get("error", ""))
        val.check("png-nonblank", pi.get("nonwhite_fraction", 0) > 0.005, "blank")
        expected = stats.get("figure_width_mm", 120) / 25.4 * stats.get("dpi", 300)
        val.check("png-width", abs(pi["width"] - expected) <= 2, f"{pi['width']} vs {expected:.1f}")
    else:
        val.check("png-present", False, "figure.png missing")
    issues_doc = fk.read_json(os.path.join(out, "issues.json"), {}) or {}
    val.check("issues-present", bool(issues_doc), "issues.json missing")
    val.check("issues-count", issues_doc.get("summary", {}).get("issues") ==
              len(issues_doc.get("issues") or []), "issue count mismatch")
    val.check("result-validation", bool((result.get("validation") or {}).get("ok")),
              "result.validation.ok false")
    rep = val.as_dict()
    fk.write_json(args.report, rep)
    print(json.dumps({"ok": rep["ok"], "errors": len(rep["errors"]),
                      "warnings": len(rep["warnings"])}, ensure_ascii=False))
    for e in rep["errors"]:
        print("ERROR:", e)
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
