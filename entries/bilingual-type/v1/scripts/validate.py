#!/usr/bin/env python3
"""Independent validator for the G04 text-correction package.

Checks structure, output_contract fields, artifact hashes, exact text/symbol
fidelity, non-target preservation, text overflow/overlap, and that figure.png
is a current render of figure.svg.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import figurekit as fk  # noqa: E402


def _text_entries(doc):
    out = []
    for el in doc.iter("text"):
        out.append((el.get("id") or "", "".join(el.itertext()),
                    json.dumps(sorted(el.attrib.items()), ensure_ascii=False)))
    return out


def _nontext_signature(doc):
    skip = {"text", "tspan", "defs", "style", "metadata", "title", "desc"}
    return [(fk.local_name(el.tag), el.get("id") or "",
             json.dumps(sorted(el.attrib.items()), ensure_ascii=False))
            for el in doc.root.iter() if fk.local_name(el.tag) not in skip]


def _target_element(doc, rec):
    eid = rec.get("id")
    if eid:
        el = doc.get_element_by_id(str(eid))
        if el is not None and fk.local_name(el.tag) == "text":
            return el
    sig = fk.text_signature(rec.get("after", ""))
    hits = [t["element"] for t in doc.texts() if fk.text_signature(t["text"]) == sig]
    return hits[0] if len(hits) == 1 else None


def _overlap_ratio(a, b):
    if not a or not b:
        return 0.0
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    if x1 <= x0 or y1 <= y0:
        return 0.0
    inter = (x1 - x0) * (y1 - y0)
    aa = max(1e-9, (a[2] - a[0]) * (a[3] - a[1]))
    bb = max(1e-9, (b[2] - b[0]) * (b[3] - b[1]))
    return inter / min(aa, bb)


def _figure_from_case(case, input_dir):
    for key in ("figure", "svg", "image", "file", "input_figure", "source"):
        p = fk.resolve_path(fk.case_get(case, key), input_dir)
        if p and os.path.isfile(p):
            return p
    p = fk.find_in_dir(input_dir, (), (".svg",))
    if p:
        return p
    p = fk.find_in_dir(input_dir, (), (".xml",))
    return p if p and fk.looks_like_svg(p) else None


def _render_compare(svg_path, png_path, info):
    """Return (ok, detail) comparing the output PNG with a fresh SVG render."""
    try:
        from PIL import Image, ImageChops, ImageStat  # type: ignore
    except Exception as exc:  # noqa: BLE001
        return None, f"PIL unavailable: {exc}"
    try:
        dpi = 150
        if isinstance(info.get("dpi"), (tuple, list)) and info["dpi"]:
            dpi = int(round(float(info["dpi"][0])))
        elif info.get("dpi"):
            dpi = int(round(float(info["dpi"])))
        dpi = max(72, min(600, dpi))
        with tempfile.TemporaryDirectory(prefix="g04-review-") as td:
            fresh = os.path.join(td, "fresh.png")
            fk.render_svg_to_png(svg_path, fresh, dpi=dpi)
            a = Image.open(png_path).convert("RGB")
            b = Image.open(fresh).convert("RGB")
            size = (128, 128)
            a = a.resize(size, Image.Resampling.LANCZOS)
            b = b.resize(size, Image.Resampling.LANCZOS)
            diff = ImageChops.difference(a, b)
            mean = sum(ImageStat.Stat(diff).mean) / 3.0
            info2 = fk.png_info(fresh)
            fa = max(1e-6, float(info.get("nonwhite_fraction", 0.0)))
            fb = max(1e-6, float(info2.get("nonwhite_fraction", 0.0)))
            ratio = fb / fa
            ok = mean <= 12.0 and 0.25 <= ratio <= 4.0
            return ok, f"mean_abs_diff={mean:.3f}, nonwhite_ratio={ratio:.3f}"
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--report", default="/app/output/validation.json")
    ap.add_argument("--no-render-check", action="store_true",
                    help="skip the fresh SVG render comparison")
    args = ap.parse_args(argv)
    out = os.path.dirname(os.path.abspath(args.result))
    input_dir = os.path.dirname(os.path.abspath(args.input))
    case = fk.load_case(args.input)
    result = fk.read_json(args.result, {}) or {}
    val = fk.Validation()

    # ---------------- result and output_contract ----------------
    val.check("result-present", bool(result), "result.json missing")
    val.check("case-id", str(result.get("case_id")) == fk.case_id_of(case),
              f"{result.get('case_id')} != {fk.case_id_of(case)}")
    val.check("status", result.get("status") in ("ok", "partial", "empty", "error"),
              str(result.get("status")))
    contract = fk.contract_copy(case)
    if contract is not None:
        val.check("contract-preserved", result.get("output_contract") == contract,
                  "output_contract not verbatim")
        keys, req_files = fk.contract_requirements(contract)
        cc = result.get("contract_compliance") or {}
        val.check("contract-compliance", cc.get("present") is True and cc.get("ok") is True,
                  f"unmapped={cc.get('unmapped')} missing_files={cc.get('missing_required_files')}")
        for k in keys:
            val.check(f"contract-field:{k}", k in result and result.get(k) is not None,
                      f"required output_contract field {k!r} missing or null")
        for f in req_files:
            p = os.path.join(out, f)
            found = os.path.isfile(p) or f == "result.json"
            if not found:
                found = any(os.path.basename(str(a.get("path", "")).replace("\\", "/")).lower() == f.lower()
                            for a in (result.get("artifacts") or []))
            val.check(f"contract-file:{f}", found, f"required file {f!r} missing")

    # ---------------- artifacts ----------------
    arts = result.get("artifacts") or []
    val.check("artifacts-present", bool(arts), "no artifacts listed")
    names = set()
    for a in arts:
        relp = str(a.get("path", "")).replace("\\", "/")
        names.add(os.path.basename(relp).lower())
        safe = bool(relp) and not os.path.isabs(relp) and ".." not in relp.split("/")
        val.check(f"artifact-path:{relp}", safe, "artifact path must stay inside output directory")
        p = os.path.join(out, relp)
        if not os.path.isfile(p):
            val.check(f"artifact:{relp}", False, "missing")
            continue
        val.check(f"hash:{os.path.basename(p)}", fk.sha256(p) == a.get("sha256"), "sha mismatch")
        if a.get("bytes") is not None:
            val.check(f"bytes:{os.path.basename(p)}", os.path.getsize(p) == a.get("bytes"),
                      "byte count mismatch")
    for core in ("figure.svg", "figure.png", "labels.json", "font_report.json"):
        val.check(f"artifact-core:{core}", core in names, f"{core} not listed in artifacts")

    # ---------------- labels audit ----------------
    labels = fk.read_json(os.path.join(out, "labels.json"), {}) or {}
    corrections = labels.get("corrections") or []
    mode = labels.get("mode", "svg")
    language = labels.get("language")
    expected_lang = fk.normalize_language(fk.case_get(
        case, "language", "lang", "target_language", "output_language",
        "target_lang", "output_lang", "version"))
    val.check("language", language in ("zh", "en", "bilingual"), str(language))
    val.check("language-matches-case", language == expected_lang,
              f"{language} != {expected_lang}")
    val.check("corrections-count", len(corrections) >= 1, "no corrections audited")
    applied = [c for c in corrections if c.get("status") == "applied"]
    val.check("applied-count", len(applied) >= 1, "no correction was applied")
    val.check("label-audit-applied",
              (result.get("label_audit") or {}).get("applied") == len(applied),
              f"{((result.get('label_audit') or {}).get('applied'))} != {len(applied)}")
    for c in corrections:
        idx = c.get("index")
        val.check(f"correction-status:{idx}", c.get("status") in
                  ("applied", "skipped", "not_found", "layout_failed", "pending"),
                  str(c.get("status")))
        if c.get("status") != "applied":
            continue
        val.check(f"font-family:{idx}", bool(c.get("font_family")), "no chosen font")
        val.check(f"text-fidelity:{idx}", c.get("text_fidelity") is True,
                  c.get("fidelity_detail") or "text content was not verified")
        if c.get("coverage_known") is False:
            val.warn(f"coverage:{idx}", False,
                     f"glyph coverage unknown for {c.get('font_stack') or c.get('font_family')}")
        if c.get("missing_chars"):
            val.warn(f"glyph-missing:{idx}", False,
                     f"missing glyphs: {' '.join(c.get('missing_chars') or [])}")
        val.check(f"text-overflow:{idx}", not c.get("overflow_x") and not c.get("overflow_y"),
                  f"overflow_x={c.get('overflow_x')} overflow_y={c.get('overflow_y')}")
        if c.get("bilingual_incomplete"):
            val.warn(f"bilingual-incomplete:{idx}", False, "one language missing")
        if c.get("language_cleanup"):
            val.warn(f"language-cleanup:{idx}", False, c["language_cleanup"])
        if c.get("language_violation"):
            val.warn(f"language-violation:{idx}", False, c["language_violation"])
        if c.get("zh_missing"):
            val.warn(f"zh-missing:{idx}", False, "Chinese text was not supplied for zh mode")
        if "secondary" in (c.get("line_roles") or []):
            sizes = c.get("line_sizes") or []
            roles = c.get("line_roles") or []
            prim = [s for s, r in zip(sizes, roles) if r == "primary"]
            sec = [s for s, r in zip(sizes, roles) if r == "secondary"]
            if prim and sec:
                ratio = sec[0] / prim[0] if prim[0] else 0
                val.check(f"bilingual-ratio:{idx}", 0.70 <= ratio <= 0.92,
                          f"secondary/primary={ratio:.3f}")

    # ---------------- SVG content / layout / preservation ----------------
    final = os.path.join(out, "figure.svg")
    doc = None
    if os.path.isfile(final):
        try:
            doc = fk.SVGDocument(final)
        except Exception as exc:  # noqa: BLE001
            val.check("svg-parse", False, str(exc))
    else:
        val.check("svg-present", False, "figure.svg missing")

    figure = _figure_from_case(case, input_dir)
    if doc is not None and mode != "raster":
        target_ids = {str(c.get("id")) for c in applied if c.get("id")}
        target_sigs = {fk.text_signature(c.get("after", "")) for c in applied}
        # exact text + symbols + bounds
        vx, vy, vw, vh = doc.size["viewbox"]
        for c in applied:
            idx = c.get("index")
            el = _target_element(doc, c)
            val.check(f"target-element:{idx}", el is not None,
                      "corrected text element not found in figure.svg")
            if el is None:
                continue
            actual = "".join(el.itertext())
            exp_sig = fk.text_signature(c.get("after", ""))
            act_sig = fk.text_signature(actual)
            val.check(f"text-exact:{idx}", exp_sig == act_sig,
                      f"expected {exp_sig!r}, got {act_sig!r}")
            exp_inv = fk.symbol_inventory(fk.plain_text(c.get("after", "")))
            act_inv = fk.symbol_inventory(actual)
            val.check(f"symbols-exact:{idx}", exp_inv == act_inv,
                      f"expected {exp_inv}, got {act_inv}")
            bb = doc.bbox(el)
            if bb:
                tol = max(1.0, 0.005 * max(vw, vh))
                val.check(f"text-in-canvas:{idx}",
                          bb[0] >= vx - tol and bb[1] >= vy - tol and
                          bb[2] <= vx + vw + tol and bb[3] <= vy + vh + tol,
                          f"bbox={[round(v, 2) for v in bb]}")
                cont = c.get("container")
                if cont:
                    ctol = max(1.0, 0.005 * max(vw, vh))
                    val.check(f"text-in-container:{idx}",
                              bb[0] >= cont[0] - ctol and bb[1] >= cont[1] - ctol and
                              bb[2] <= cont[2] + ctol and bb[3] <= cont[3] + ctol,
                              f"bbox={[round(v, 2) for v in bb]} container={cont}")
            else:
                val.check(f"text-bbox:{idx}", False, "empty text bbox")
        # overlaps among distinct text elements, only where a target is involved
        texts = doc.texts()
        for i in range(len(texts)):
            for j in range(i + 1, len(texts)):
                a, b = texts[i], texts[j]
                a_target = (a["id"] in target_ids) or (fk.text_signature(a["text"]) in target_sigs)
                b_target = (b["id"] in target_ids) or (fk.text_signature(b["text"]) in target_sigs)
                if not (a_target or b_target):
                    continue
                ratio = _overlap_ratio(a["bbox"], b["bbox"])
                if ratio > 0.25:
                    val.check(f"text-overlap:{a['id']}:{b['id']}", False,
                              f"overlap ratio {ratio:.2f}")
                elif ratio > 0.12:
                    val.warn(f"text-overlap:{a['id']}:{b['id']}", False,
                             f"overlap ratio {ratio:.2f}")

    if doc is not None and figure and fk.looks_like_svg(figure) and os.path.abspath(figure) != os.path.abspath(final):
        try:
            original = fk.SVGDocument(figure)
            # non-text elements: order, tag, id and all attributes
            val.check("nontext-attributes", _nontext_signature(original) == _nontext_signature(doc),
                      "a non-text element changed attributes or order")
            # non-target text elements: id/text/attributes, excluding targets
            def strip_targets(entries, ids, sigs):
                kept = []
                for eid, text, attrs in entries:
                    if eid and eid in ids:
                        continue
                    if not eid and fk.text_signature(text) in sigs:
                        continue
                    kept.append((eid, text, attrs))
                return kept
            orig_entries = _text_entries(original)
            final_entries = _text_entries(doc)
            old_sigs = {fk.text_signature(c.get("before", "")) for c in applied}
            orig_kept = strip_targets(orig_entries, target_ids, old_sigs)
            final_kept = strip_targets(final_entries, target_ids, target_sigs)
            val.check("non-target-text", sorted(orig_kept) == sorted(final_kept),
                      "a non-target text element changed")
            # geometry check retained for extra evidence
            def geo(d):
                items = []
                for el in d.root.iter():
                    tag = fk.local_name(el.tag)
                    if tag in ("path", "polyline", "polygon", "line", "rect", "circle", "ellipse"):
                        bb = d.bbox(el)
                        items.append((tag, el.get("d") or el.get("points") or "",
                                      tuple(round(x, 3) for x in bb) if bb else None))
                return sorted(items, key=lambda x: str(x))
            val.check("nontext-geometry", geo(original) == geo(doc),
                      "a non-text data element changed geometry")
        except Exception as exc:  # noqa: BLE001
            val.check("source-comparison", False, str(exc))

    # ---------------- font report ----------------
    font_report = fk.read_json(os.path.join(out, "font_report.json"), {}) or {}
    val.check("font-report", "chosen_families" in font_report, "font report incomplete")
    val.check("font-report-families", bool(font_report.get("chosen_families")),
              "no chosen font family recorded")
    if font_report.get("missing_glyphs"):
        val.warn("font-report-missing-glyphs", False,
                 str(sorted(font_report["missing_glyphs"].keys())))
    if font_report.get("coverage_unknown_for"):
        val.warn("font-report-coverage-unknown", False,
                 str(font_report["coverage_unknown_for"]))

    # ---------------- PNG and render review ----------------
    png = os.path.join(out, "figure.png")
    info = {}
    if os.path.isfile(png):
        info = fk.png_info(png)
        val.check("png-readable", "error" not in info, info.get("error", ""))
        val.check("png-nonblank", info.get("nonwhite_fraction", 0) > 0.005, "blank")
        dpi = info.get("dpi")
        if dpi:
            vals = dpi if isinstance(dpi, (tuple, list)) else (dpi,)
            val.check("png-dpi", all(float(v or 0) > 0 for v in vals), str(dpi))
        else:
            val.warn("png-dpi", False, "PNG has no DPI metadata")
        if doc is not None:
            val.check("png-aspect", abs(info["width"] / info["height"] -
                                        doc.size["mm_w"] / doc.size["mm_h"]) < 0.05,
                      f"{info['width']}x{info['height']}")
            if not args.no_render_check:
                ok, detail = _render_compare(final, png, info)
                if ok is None:
                    val.warn("png-from-svg", False, detail)
                else:
                    val.check("png-from-svg", ok, detail)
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
