#!/usr/bin/env python3
"""Independent validator for the S01 XRD repair package."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import figurekit as fk  # noqa: E402


def curve_sig(doc):
    items = []
    for el in doc.root.iter():
        if fk.local_name(el.tag) == "polyline":
            items.append(el.get("points") or "")
        elif fk.local_name(el.tag) == "path" and el.get("d") and el.get("d").count("L") > 3:
            items.append(el.get("d"))
    return sorted(items)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--report", default="/app/output/validation.json")
    args = ap.parse_args(argv)
    out = os.path.dirname(os.path.abspath(args.result))
    case = fk.load_case(args.input)
    result = fk.read_json(args.result, {}) or {}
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
        if not os.path.isfile(p):
            val.check(f"artifact:{a.get('path')}", False, "missing")
        else:
            val.check(f"hash:{os.path.basename(p)}", fk.sha256(p) == a.get("sha256"), "sha mismatch")

    issues_doc = fk.read_json(os.path.join(out, "issues.json"), {}) or {}
    issues = issues_doc.get("issues") or []
    val.check("issues-present", bool(issues_doc), "issues.json missing")
    val.check("issues-count", issues_doc.get("summary", {}).get("issues") == len(issues),
              "summary count mismatch")
    for i, it in enumerate(issues):
        for k in ("issue_id", "element_id", "selector", "element_type", "issue_type",
                  "evidence", "action", "status"):
            if k not in it:
                val.check(f"issue-field:{i}:{k}", False, "missing field")
        if it.get("status") not in ("applied", "flagged", "open", "skipped"):
            val.check(f"issue-status:{i}", False, str(it.get("status")))

    final = os.path.join(out, "figure.svg")
    if os.path.isfile(final):
        try:
            doc = fk.SVGDocument(final)
        except Exception as exc:  # noqa: BLE001
            val.check("svg-parse", False, str(exc))
            doc = None
        if doc is not None:
            texts = " ".join(t["text"] for t in doc.texts())
            # every sample name and card number from data.json must appear
            data_path = None
            for key in ("data", "data_json", "data_file"):
                p = fk.resolve_path(fk.case_get(case, key), os.path.dirname(os.path.abspath(args.input)))
                if p and os.path.isfile(p):
                    data_path = p
                    break
            if not data_path:
                for p in fk.list_files(os.path.dirname(os.path.abspath(args.input)), (".json",), False):
                    if os.path.basename(p) != "case.json":
                        data_path = p
                        break
            data = fk.read_json(data_path, {}) if data_path else {}
            samples = data.get("samples") or data.get("series") or []
            for s in samples if isinstance(samples, list) else []:
                name = s.get("name") or s.get("sample")
                if name:
                    val.check(f"sample-name:{name}", str(name) in texts, "sample name missing")
                card = s.get("card") or s.get("pdf_card")
                m = re.search(r"\d{2}-\d{3}-\d{4}", str(card or ""))
                if m:
                    val.check(f"card:{m.group(0)}", m.group(0) in texts, "card number missing")
            if os.path.isfile(final):
                val.check("text-present", len(doc.texts()) >= 3, "too few text elements")
    else:
        val.check("svg-present", False, "figure.svg missing")

    png = os.path.join(out, "figure.png")
    if os.path.isfile(png):
        info = fk.png_info(png)
        val.check("png-readable", "error" not in info, info.get("error", ""))
        val.check("png-nonblank", info.get("nonwhite_fraction", 0) > 0.005, "blank")
        if os.path.isfile(final):
            d = fk.SVGDocument(final)
            expected_w = d.size["mm_w"] / 25.4 * (issues_doc.get("checks", {}).get("dpi") or 300)
            val.check("png-dpi-geometry", abs(info["width"] - expected_w) <= 2,
                      f"{info['width']} vs {expected_w:.1f}")
            val.check("png-aspect", abs(info["width"] / info["height"] -
                                        d.size["mm_w"] / d.size["mm_h"]) < 0.02,
                      "aspect mismatch")
    else:
        val.check("png-present", False, "figure.png missing")
    val.check("curve-preserved-flag", bool(issues_doc.get("checks", {}).get("curve_geometry_preserved")),
              "issues.json does not affirm curve preservation")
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
