#!/usr/bin/env python3
"""Independent validator for the S02 battery figure package.

It re-derives metric invariants from figure_info/per_cycle, checks every
artifact hash, verifies the output_contract audit and inspects the SVG/PNG.
A structural failure returns exit code 1.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import engine  # noqa: E402
import figurekit as fk  # noqa: E402


def _finite(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _close(a, b, tol=1e-6):
    return _finite(a) and _finite(b) and abs(a - b) <= tol * max(1.0, abs(b))


def _expected_gids(info, per):
    expected = set()
    by_cycle = {m.get("cycle"): m for m in per}
    for c in info.get("plotted_cycles") or []:
        m = by_cycle.get(c)
        if not m:
            continue
        if m.get("n_charge_curve_points", 0) > 0:
            expected.add(f"chg-{c}")
        if m.get("n_discharge_curve_points", 0) > 0:
            expected.add(f"dchg-{c}")
        if m.get("n_charge_curve_points", 0) > 0 or m.get("n_discharge_curve_points", 0) > 0:
            expected.add(f"cyclabel-{c}")
    if (info.get("metrics", {}).get("coulombic_efficiency", {}).get("series") or []):
        expected.add("ce")
    if (info.get("metrics", {}).get("retention", {}).get("series") or []):
        expected.add("retention")
    return expected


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
    contract_check = fk.read_json(os.path.join(out, "output_contract_check.json"), {}) or {}
    val = fk.Validation()

    # ---------------- result contract ----------------
    required = ("case_id", "challenge_id", "skill_version", "status", "summary",
                "output_contract", "artifacts", "sources", "uncertainty", "missing",
                "validation")
    for key in required:
        val.check(f"result-field:{key}", key in result, "missing result field")
    val.check("result-present", bool(result), "result.json missing or empty")
    val.check("case-id", str(result.get("case_id")) == fk.case_id_of(case),
              f"{result.get('case_id')} != {fk.case_id_of(case)}")
    val.check("status", result.get("status") in ("ok", "partial", "empty", "error"),
              str(result.get("status")))
    contract = fk.contract_copy(case)
    if contract is not None:
        val.check("contract-preserved", result.get("output_contract") == contract,
                  "output_contract not verbatim")
        keys = engine.contract_keys(contract)
        val.check("contract-check-present", bool(contract_check),
                  "output_contract_check.json missing")
        if contract_check:
            audited = [f.get("key") for f in contract_check.get("fields", [])]
            val.check("contract-check-fields", set(keys) <= set(audited),
                      f"not audited: {sorted(set(keys) - set(audited))}")
            val.check("contract-check-ok", bool(contract_check.get("ok")),
                      "unmapped: " + ", ".join(contract_check.get("unmapped", [])))
    artifacts = result.get("artifacts") or []
    val.check("artifacts-present", len(artifacts) >= 1, "no artifacts recorded")
    for a in artifacts:
        p = os.path.join(out, a.get("path", ""))
        val.check(f"artifact:{a.get('path')}", os.path.isfile(p), "missing")
        if os.path.isfile(p):
            val.check(f"hash:{os.path.basename(p)}", fk.sha256(p) == a.get("sha256"),
                      "sha256 mismatch")
            val.check(f"bytes:{os.path.basename(p)}", os.path.getsize(p) > 0, "empty file")

    # ---------------- data record invariants ----------------
    val.check("figure-info", bool(info), "figure_info.json missing")
    metrics = info.get("metrics") or {}
    per = info.get("per_cycle") or []
    cycles = [m.get("cycle") for m in per]
    val.check("cycles-unique", len(cycles) == len(set(cycles)), "duplicate per_cycle entries")
    val.check("cycles", metrics.get("cycles_present") == len(per), "cycle count mismatch")
    if cycles:
        expected_missing = [c for c in range(min(cycles), max(cycles) + 1) if c not in set(cycles)]
        val.check("missing-cycles-exact",
                  sorted(metrics.get("missing_cycles") or []) == expected_missing,
                  f"{metrics.get('missing_cycles')} vs {expected_missing}")
        expected_half = sorted(m.get("cycle") for m in per
                               if not (m.get("complete") and _finite(m.get("charge"))
                                       and _finite(m.get("discharge"))
                                       and m.get("charge") > 0 and m.get("discharge") > 0))
        val.check("missing-half-exact",
                  sorted(metrics.get("missing_half_cycles") or []) == expected_half,
                  f"{metrics.get('missing_half_cycles')} vs {expected_half}")
    for m in per:
        for key in ("charge", "discharge", "selected", "coulombic_efficiency"):
            v = m.get(key)
            if v is not None:
                val.check(f"finite:{m.get('cycle')}:{key}", _finite(v), str(v))
        ctype = info.get("capacity_type", "discharge")
        expected_sel = m.get("discharge") if ctype == "discharge" else m.get("charge")
        if expected_sel is not None:
            val.check(f"selected:{m.get('cycle')}", _close(m.get("selected"), expected_sel),
                      f"{m.get('selected')} vs {expected_sel}")
        if _finite(m.get("charge")) and _finite(m.get("discharge")) and m.get("charge") > 0 and m.get("discharge") > 0:
            mode = info.get("effective_config", {}).get("coulombic_efficiency", "discharge/charge")
            expected_ce = (m["discharge"] / m["charge"] * 100.0) if mode == "discharge/charge" \
                else (m["charge"] / m["discharge"] * 100.0)
            val.check(f"ce:{m.get('cycle')}", _close(m.get("coulombic_efficiency"), expected_ce, 1e-5),
                      f"{m.get('coulombic_efficiency')} vs {expected_ce}")
        else:
            val.check(f"ce-null:{m.get('cycle')}", m.get("coulombic_efficiency") is None,
                      "CE must be null when a half cycle is missing")

    # retention targets and series
    ret = metrics.get("retention") or {}
    base_cycle = ret.get("base_cycle")
    base = next((m for m in per if m.get("cycle") == base_cycle), None)
    base_ok = bool(base and base.get("complete") and _finite(base.get("selected"))
                   and base.get("selected"))
    for t in ret.get("targets") or []:
        tm = next((m for m in per if m.get("cycle") == t.get("cycle")), None)
        complete = bool(tm and tm.get("complete"))
        expected = None
        if base_ok and complete and _finite(tm.get("selected")):
            expected = tm["selected"] / base["selected"] * 100.0
        got = t.get("retention_percent")
        if expected is None:
            val.check(f"retention-null:{t.get('cycle')}", got is None,
                      f"expected null, got {got}")
        else:
            val.check(f"retention:{t.get('cycle')}", _close(got, expected, 1e-5),
                      f"{got} vs {expected}")
    series = ret.get("series") or []
    complete_cycles = {m.get("cycle") for m in per if m.get("complete")}
    val.check("retention-series-complete",
              set(x.get("cycle") for x in series) <= complete_cycles,
              "retention plotted for an incomplete cycle")

    # axes ranges / ticks metadata: every plotted metric point must fit.
    axes = info.get("axes") or {}
    pa = axes.get("panel_a") or {}
    pb = axes.get("panel_b") or {}
    val.check("axes-linear",
              pa.get("scale") == "linear" and pb.get("scale") == "linear",
              f"panel_a={pa.get('scale')}, panel_b={pb.get('scale')}")
    for name, obj in (("panel_a", pa), ("panel_b", pb)):
        if name == "panel_a":
            xl, yl = obj.get("xlim"), obj.get("ylim")
        else:
            xl, yl = obj.get("xlim"), obj.get("ylim_left")
        val.check(f"axes-range:{name}",
                  isinstance(xl, list) and len(xl) == 2 and _finite(xl[0]) and _finite(xl[1])
                  and xl[0] < xl[1] and isinstance(yl, list) and len(yl) == 2
                  and _finite(yl[0]) and _finite(yl[1]) and yl[0] < yl[1],
                  f"xlim={xl}, ylim={yl}")
        for tick_key, lim in (("xticks", xl), ("yticks", yl), ("yticks_left", yl),
                              ("yticks_right", obj.get("ylim_right"))):
            ticks = obj.get(tick_key)
            if ticks is None or lim is None:
                continue
            ok_ticks = (isinstance(ticks, list) and len(ticks) >= 2
                        and all(_finite(v) for v in ticks)
                        and all(ticks[i] < ticks[i + 1] for i in range(len(ticks) - 1))
                        and lim[0] - 1e-6 <= ticks[0] and ticks[-1] <= lim[1] + 1e-6)
            val.check(f"axes-ticks:{name}:{tick_key}", ok_ticks,
                      f"ticks={ticks}, lim={lim}")
    if pa.get("data_xlim") and pa.get("xlim"):
        dx, xl = pa["data_xlim"], pa["xlim"]
        val.check("points-in-axes:panel-a-x", xl[0] <= dx[0] and dx[1] <= xl[1],
                  f"data {dx} vs xlim {xl}")
    if pa.get("data_ylim") and pa.get("ylim"):
        dy, yl = pa["data_ylim"], pa["ylim"]
        val.check("points-in-axes:panel-a-y", yl[0] <= dy[0] and dy[1] <= yl[1],
                  f"data {dy} vs ylim {yl}")
    if pb.get("xlim") and pb.get("ylim_left"):
        xlo, xhi = pb["xlim"]
        ylo, yhi = pb["ylim_left"]
        bad = [m.get("cycle") for m in per
               if m.get("selected") is not None and not (xlo <= m["cycle"] <= xhi
                                                         and ylo <= m["selected"] <= yhi)]
        val.check("points-in-axes:capacity", not bad, f"cycles: {bad}")
    if pb.get("ylim_right"):
        rlo, rhi = pb["ylim_right"]
        bad = [x.get("cycle") for x in (ret.get("series") or [])
               if not (rlo <= x.get("retention_percent", -1e99) <= rhi)]
        bad += [x.get("cycle") for x in
                (metrics.get("coulombic_efficiency", {}).get("series") or [])
                if not (rlo <= x.get("coulombic_efficiency", -1e99) <= rhi)]
        val.check("points-in-axes:ce-retention", not bad, f"cycles: {bad}")

    # ---------------- SVG ----------------
    svg = os.path.join(out, "figure.svg")
    if os.path.isfile(svg):
        try:
            doc = fk.SVGDocument(svg)
            text = " ".join(t["text"] for t in doc.texts())
            for s in ("(a)", "(b)", "Voltage", "Cycle number", "Coulombic efficiency"):
                val.check(f"svg-text:{s}", s in text, "missing label")
            cap_ok = "Specific capacity" in text or "Capacity (" in text
            val.check("svg-text:capacity-unit", cap_ok, "capacity axis lacks unit")
            val.check("svg-width", abs((doc.size.get("mm_w") or 0) - info.get("figure_width_mm", 170)) < 0.8,
                      f"{doc.size.get('mm_w')} vs {info.get('figure_width_mm')}")
            ids = [el.get("id") for el in doc.root.iter() if el.get("id")]
            present = set(ids)
            expected = _expected_gids(info, per)
            self_expected = set((info.get("gids") or {}).get("expected") or [])
            val.check("gid-record", expected <= self_expected,
                      f"missing from info: {sorted(expected - self_expected)}")
            check_gids = expected | self_expected
            missing = sorted(check_gids - present)
            val.check("svg-gids", not missing, "missing: " + ", ".join(missing))
            dup = sorted(g for g in expected if ids.count(g) > 1)
            val.check("svg-gid-unique", not dup, "duplicate: " + ", ".join(dup))
            # Font size contract (5-7 pt) for ordinary text objects.
            bad_sizes = []
            for t in doc.texts():
                if not t["text"].strip():
                    continue
                if t["id"].startswith("cyclabel-"):
                    if not (4.8 <= t["size_pt"] <= 7.2):
                        bad_sizes.append(f"{t['id']}={t['size_pt']:.1f}pt")
                elif not (4.8 <= t["size_pt"] <= 7.5):
                    bad_sizes.append(f"{t['text'][:20]}={t['size_pt']:.1f}pt")
            val.check("svg-font-size", not bad_sizes, ", ".join(bad_sizes[:6]))
            val.check("svg-editable-text", len(doc.texts()) >= 5,
                      f"{len(doc.texts())} text elements")
        except Exception as exc:  # noqa: BLE001
            val.check("svg-parse", False, str(exc))
    else:
        val.check("svg-present", False, "figure.svg missing")

    # ---------------- PNG ----------------
    png = os.path.join(out, "figure.png")
    if os.path.isfile(png):
        pi = fk.png_info(png)
        val.check("png-readable", "error" not in pi, pi.get("error", ""))
        val.check("png-nonblank", pi.get("nonwhite_fraction", 0) > 0.005, "blank")
        expected_w = info.get("figure_width_mm", 170) / 25.4 * 300
        val.check("png-width", abs((pi.get("width") or 0) - expected_w) <= 2,
                  f"{pi.get('width')} vs {expected_w:.1f}")
        if pi.get("width") and pi.get("height"):
            aspect = pi["width"] / pi["height"]
            val.check("png-aspect", 1.2 < aspect < 3.3, f"{aspect:.2f}")
    else:
        val.check("png-present", False, "figure.png missing")

    # ---------------- anomalies CSV and result validation ----------------
    anomalies_path = os.path.join(out, "anomalies.csv")
    if os.path.isfile(anomalies_path):
        with open(anomalies_path, "r", encoding="utf-8") as fh:
            head = fh.readline().strip()
        val.check("anomalies-header",
                  "category" in head and "action" in head and "detail" in head,
                  head)
    else:
        val.check("anomalies-present", False, "anomalies.csv missing")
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
