#!/usr/bin/env python3
"""Independent validator for the S02 battery figure package."""
from __future__ import annotations

import argparse
import json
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
    info = fk.read_json(os.path.join(out, "figure_info.json"), {}) or {}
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

    val.check("figure-info", bool(info), "figure_info.json missing")
    metrics = info.get("metrics") or {}
    per = info.get("per_cycle") or []
    val.check("cycles", metrics.get("cycles_present") == len(per), "cycle count mismatch")
    val.check("missing-reported", 21 in (metrics.get("missing_cycles") or []), "cycle 21 gap not reported")
    val.check("no-fabricated-cycle", all(m.get("cycle") != 21 for m in per), "cycle 21 invented")
    for m in per:
        for k in ("charge", "discharge", "selected"):
            if m.get(k) is not None and (not isinstance(m[k], (int, float)) or
                                         m[k] != m[k] or abs(m[k]) == float("inf")):
                val.check(f"finite:{m.get('cycle')}:{k}", False, str(m.get(k)))
    # rederive discharge maximum from the CSV
    csv_name = info.get("csv")
    csv_path = os.path.join(os.path.dirname(os.path.abspath(args.input)), csv_name) if csv_name else None
    if csv_path and os.path.isfile(csv_path):
        rows, cols, _, _ = fk.read_table(csv_path)
        ccol = run.find_col(cols, "cycle")
        capcol = run.find_col(cols, "capacity")
        scol = run.find_col(cols, "step")
        mass = info.get("active_mass_mg")
        raw = {}
        for r in rows:
            if run.step_kind(r.get(scol), {}) == "discharge":
                c = fk.to_float(r.get(ccol))
                v = fk.to_float(r.get(capcol))
                if c is not None and v is not None:
                    raw[int(c)] = max(raw.get(int(c), 0), v)
        if raw and mass:
            derived = max(raw.values()) * 1000 / mass
            val.check("capacity-rederived", abs(derived - max(m["discharge"] for m in per if m["discharge"])) < 1e-6,
                      f"{derived} vs data")
        base = next((m for m in per if m["cycle"] == 1), None)
        m40 = next((m for m in per if m["cycle"] == 40), None)
        if base and m40 and base["selected"]:
            ret = m40["selected"] / base["selected"] * 100
            got = next((t["retention_percent"] for t in metrics.get("retention", {}).get("targets", [])
                        if t["cycle"] == 40), None)
            val.check("retention-rederived", got is not None and abs(got - ret) < 0.01,
                      f"{got} vs {ret}")
    else:
        val.check("csv-present", False, "source CSV not kept beside the case")

    svg = os.path.join(out, "figure.svg")
    if os.path.isfile(svg):
        try:
            doc = fk.SVGDocument(svg)
            text = " ".join(t["text"] for t in doc.texts())
            for s in ("(a)", "(b)", "Voltage", "Cycle number", "Coulombic efficiency"):
                val.check(f"svg-text:{s}", s in text, "missing label")
            val.check("svg-size", abs(doc.size["mm_w"] - info.get("figure_width_mm", 170)) < 1,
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
        expected = info.get("figure_width_mm", 170) / 25.4 * 300
        val.check("png-width", abs(pi["width"] - expected) <= 2, f"{pi['width']} vs {expected:.1f}")
        val.check("png-aspect", 1.5 < pi["width"] / pi["height"] < 3.0, "unexpected aspect")
    else:
        val.check("png-present", False, "figure.png missing")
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

