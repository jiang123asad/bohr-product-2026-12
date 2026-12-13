#!/usr/bin/env python3
"""Independent validator for the G03 local-edit package.

SVG and raster inputs intentionally have different final-artifact requirements:
SVG -> figure.svg + rendered figure.png; PNG -> figure.png; JPEG -> figure.jpg.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import figurekit as fk  # noqa: E402


def merge(spans):
    spans = sorted(spans)
    out = []
    for a, b in spans:
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def strip_spans(text, spans):
    for a, b in reversed(merge(spans)):
        text = text[:a] + text[b:]
    return text


def input_base(case, input_path):
    """Mirror the declared-base rules, with no unknown-version fallback."""
    input_dir = os.path.dirname(os.path.abspath(input_path))
    rounds = fk.case_get(case, "rounds", "iterations", "edits_rounds") or []
    want = None
    if isinstance(rounds, list) and rounds and isinstance(rounds[0], dict):
        want = rounds[0].get("base_version") or rounds[0].get("base") or rounds[0].get("version")
    want = want or fk.case_get(case, "base_version", "base_id", "version")
    raw_versions = fk.case_get(case, "versions", "version_files", "history") or []
    if isinstance(raw_versions, dict):
        raw_versions = [{"id": k, **v} if isinstance(v, dict) else {"id": k, "path": v}
                        for k, v in raw_versions.items()]
    versions = {}
    if isinstance(raw_versions, list):
        for item in raw_versions:
            if isinstance(item, str):
                p = fk.resolve_path(item, input_dir)
                if os.path.isfile(p):
                    versions[Path(item).stem] = p
            elif isinstance(item, dict):
                vid = str(item.get("id") or item.get("version") or item.get("name") or "")
                p = fk.resolve_path(item.get("path") or item.get("file") or item.get("svg"), input_dir)
                if vid and p and os.path.isfile(p):
                    versions[vid] = p
    if want and raw_versions:
        return versions.get(str(want))
    for key in ("base", "base_figure", "figure", "svg", "input_figure", "source"):
        p = fk.resolve_path(fk.case_get(case, key), input_dir)
        if p and os.path.isfile(p):
            return p
    if versions:
        return list(versions.values())[-1]
    for ext in (".svg", ".png", ".jpg", ".jpeg"):
        p = fk.find_in_dir(input_dir, (), (ext,))
        if p:
            return p
    return None


def protected_items(case):
    """Collect global and round-local protected ids/regions."""
    ids, regions = [], []

    def consume(value):
        values = value if isinstance(value, list) else []
        if isinstance(value, dict):
            if value.get("kind") in ("id", "region") or value.get("id") or "bbox" in value or \
                    all(k in value for k in ("x", "y", "width", "height")):
                values = [value]
            else:
                values = []
                for key in ("ids", "elements"):
                    if isinstance(value.get(key), list):
                        values.extend(value[key])
                for key in ("regions", "boxes"):
                    for region in value.get(key) or []:
                        regions.append(region)
        for item in values:
            if isinstance(item, str):
                ids.append(item.lstrip("#"))
            elif isinstance(item, dict):
                if item.get("kind") == "region" and "value" in item:
                    regions.append(item["value"])
                elif item.get("kind") == "id" and "value" in item:
                    ids.append(str(item["value"]).lstrip("#"))
                elif item.get("id"):
                    ids.append(str(item["id"]))
                elif "bbox" in item or all(k in item for k in ("x", "y", "width", "height")):
                    regions.append(item)

    for key in ("protected", "protect", "locked", "protected_elements", "must_preserve",
                "protected_ids", "preserve"):
        consume(fk.case_get(case, key))
    rounds = fk.case_get(case, "rounds", "iterations", "edits_rounds") or []
    if isinstance(rounds, list):
        for rnd in rounds:
            if isinstance(rnd, dict):
                consume(rnd.get("protected"))
    return list(dict.fromkeys(ids)), regions


def requested_edit_count(case):
    rounds = fk.case_get(case, "rounds", "iterations", "edits_rounds")
    if isinstance(rounds, list) and rounds:
        total = 0
        for rnd in rounds:
            if not isinstance(rnd, dict):
                continue
            edits = rnd.get("edits") or rnd.get("operations") or rnd.get("changes") or []
            total += len(edits) if isinstance(edits, list) else 0
        return total
    edits = fk.case_get(case, "edits", "operations", "changes", "local_edits") or []
    if isinstance(edits, dict):
        edits = edits.get("edits") or edits.get("operations") or []
    return len(edits) if isinstance(edits, list) else 0


def region_tuple(region):
    if not isinstance(region, dict):
        return None
    if isinstance(region.get("bbox"), (list, tuple)) and len(region["bbox"]) == 4:
        return tuple(float(x) for x in region["bbox"])
    if all(k in region for k in ("x", "y", "width", "height")):
        x, y, w, h = (float(region[k]) for k in ("x", "y", "width", "height"))
        return x, y, x + w, y + h
    if all(k in region for k in ("x", "y", "w", "h")):
        x, y, w, h = (float(region[k]) for k in ("x", "y", "w", "h"))
        return x, y, x + w, y + h
    return None


def raster_counts(base, final, edit_boxes, regions):
    """Full-channel scan used independently of the runner's proof."""
    from PIL import Image  # type: ignore
    with Image.open(base) as a0, Image.open(final) as b0:
        if a0.size != b0.size:
            raise ValueError(f"dimensions differ: {a0.size} != {b0.size}")
        a, b = a0.convert("RGBA"), b0.convert("RGBA")
        width = a.width
        outside = protected = changed = 0
        minx, miny, maxx, maxy = a.width, a.height, -1, -1
        boxes = [tuple(int(v) for v in box) for box in edit_boxes]
        rboxes = [box for box in (region_tuple(r) for r in regions) if box]
        for index, (pa, pb) in enumerate(zip(fk.pixel_data(a), fk.pixel_data(b))):
            if pa == pb:
                continue
            y, x = divmod(index, width)
            changed += 1
            minx, miny = min(minx, x), min(miny, y)
            maxx, maxy = max(maxx, x), max(maxy, y)
            if not any(x0 <= x < x1 and y0 <= y < y1 for x0, y0, x1, y1 in boxes):
                outside += 1
            if any(x0 <= x < x1 and y0 <= y < y1 for x0, y0, x1, y1 in rboxes):
                protected += 1
        return {"changed": changed, "outside": outside, "protected": protected,
                "changed_bbox": None if maxx < 0 else [minx, miny, maxx + 1, maxy + 1]}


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
        compliance = result.get("contract_compliance") or {}
        unmapped = compliance.get("required_unmapped", compliance.get("unmapped") or [])
        val.check("contract-required-mapped", not unmapped,
                  "unmapped required field(s): " + ", ".join(unmapped))
        keys = list(contract) if isinstance(contract, dict) else []
        if "diff" in keys:
            val.check("contract-diff-mapping", result.get("diff") == "diff.patch",
                      f"diff mapped to {result.get('diff')!r}, expected 'diff.patch'")
    for a in result.get("artifacts") or []:
        p = os.path.join(out, a.get("path", ""))
        if not os.path.isfile(p):
            val.check(f"artifact:{a.get('path')}", False, "missing")
        else:
            val.check(f"hash:{os.path.basename(p)}", fk.sha256(p) == a.get("sha256"), "sha mismatch")

    base = input_base(case, args.input)
    val.check("base-present", bool(base and os.path.isfile(base)), "declared base figure missing")
    is_svg = bool(base and base.lower().endswith(".svg"))
    output_ext = ".svg" if is_svg else (".jpg" if base and base.lower().endswith((".jpg", ".jpeg")) else ".png")
    final = os.path.join(out, "figure" + output_ext)
    val.check("final-figure", os.path.isfile(final), f"figure{output_ext} missing")

    manifest = fk.read_json(os.path.join(out, "version_manifest.json"), {}) or {}
    versions = manifest.get("versions") or []
    rounds = manifest.get("rounds") or []
    committed = [r for r in rounds if str(r.get("status", "")).startswith("applied")]
    val.check("manifest-versions", len(versions) == len(committed) + 1,
              f"{len(versions)} snapshots vs {len(committed)} committed rounds")
    ids = [str(v.get("id")) for v in versions]
    val.check("version-ids-unique", len(ids) == len(set(ids)), "duplicate version id")
    if versions:
        val.check("base-parent", versions[0].get("parent") is None, "input version has a parent")
    by_id = {str(v.get("id")): v for v in versions}
    for v in versions:
        p = v.get("path")
        if p and os.path.isfile(p):
            val.check(f"version-hash:{v.get('id')}", fk.sha256(p) == v.get("sha256"),
                      "version hash mismatch")
        elif p:
            val.check(f"version-present:{v.get('id')}", False, "version snapshot missing")
    for prev, cur in zip(versions, versions[1:]):
        val.check(f"chain:{cur.get('id')}", cur.get("parent") == prev.get("id"),
                  f"parent {cur.get('parent')} != {prev.get('id')}")
    for rnd in committed:
        version = by_id.get(str(rnd.get("version")))
        val.check(f"round-parent:{rnd.get('id')}",
                  bool(version and version.get("parent") == rnd.get("base")),
                  "committed round base does not equal version parent")
    incomplete = [r for r in rounds if not str(r.get("status", "")).startswith("applied")
                  and r.get("status") != "no_edits"]
    val.check("rounds-complete", not incomplete,
              "uncommitted/rejected round(s): " + ", ".join(str(r.get("id")) for r in incomplete))
    val.check("committed-protection", all(v.get("protected_ok", True) for v in versions),
              "a committed version has protected_ok=false")

    changes = fk.read_json(os.path.join(out, "changes.json"), {}) or {}
    requested_total = requested_edit_count(case)
    val.check("required-edit-count", len(changes.get("applied") or []) == requested_total,
              f"recorded {len(changes.get('applied') or [])} of {requested_total} required edits")
    protected_ids, protected_regions = protected_items(case)
    if is_svg and base and os.path.isfile(base) and os.path.isfile(final):
        try:
            bdoc = fk.SVGDocument(base)
            fdoc = fk.SVGDocument(final)
            for eid in protected_ids:
                b = bdoc.get_element_by_id(eid)
                f = fdoc.get_element_by_id(eid)
                if b is None or f is None:
                    val.check(f"protected-present:{eid}", False, "missing in base/final")
                else:
                    val.check(f"protected-hash:{eid}",
                              fk.stable_hash_subtree(b) == fk.stable_hash_subtree(f),
                              "protected element or descendant changed")
            base_html = Path(base).read_text(encoding="utf-8", errors="replace")
            final_html = Path(final).read_text(encoding="utf-8", errors="replace")
            targets = sorted({(str(a.get("target", "")).lstrip("#"), a.get("kind", "attribute"))
                              for a in changes.get("applied") or [] if a.get("target")})
            sa, sb, missing = [], [], []
            for eid, kind in targets:
                locator = fk.inner_span if kind == "text" else fk.attr_span
                x, y = locator(base_html, eid), locator(final_html, eid)
                if not x or not y:
                    missing.append(f"{eid}:{kind}")
                else:
                    sa.append(x)
                    sb.append(y)
            val.check("edit-spans-present", not missing, ", ".join(missing))
            if not targets:
                val.check("outside-bytes-preserved", base_html == final_html,
                          "final SVG differs although no edit was recorded")
            elif sa and sb and not missing:
                left = strip_spans(base_html, sa)
                right = strip_spans(final_html, sb)
                val.check("outside-bytes-preserved", left == right,
                          f"{len(left)} vs {len(right)} chars outside edited spans")
        except Exception as exc:  # noqa: BLE001
            val.check("svg-independent-check", False, str(exc))
        try:
            fk.SVGDocument(final)
            val.check("svg-parse", True)
        except Exception as exc:  # noqa: BLE001
            val.check("svg-parse", False, str(exc))
        preview = os.path.join(out, "figure.png")
        val.check("png-present", os.path.isfile(preview), "rendered figure.png missing")
        if os.path.isfile(preview):
            info = fk.png_info(preview)
            val.check("png-readable", "error" not in info and info.get("format") == "PNG",
                      info.get("error", str(info)))
            val.check("png-nonblank", info.get("nonwhite_fraction", 0) > 0.005, "blank")
    elif base and os.path.isfile(final):
        info = fk.png_info(final)
        expected_format = "JPEG" if output_ext == ".jpg" else "PNG"
        val.check("raster-readable", "error" not in info, info.get("error", ""))
        val.check("raster-format", info.get("format") == expected_format,
                  f"expected {expected_format}, got {info.get('format')}")
        val.check("raster-nonblank", info.get("nonwhite_fraction", 0) > 0.0, "blank")
        try:
            edit_boxes = [a.get("bbox") for a in changes.get("applied") or [] if a.get("bbox")]
            counts = raster_counts(base, final, edit_boxes, protected_regions)
            if output_ext == ".png":
                val.check("raster-outside-bytes", counts["outside"] == 0,
                          f"{counts['outside']} pixels changed outside targets")
            elif counts["outside"]:
                val.warn("jpeg-codec-outside", False,
                         f"{counts['outside']} decoded pixels differ outside targets after JPEG encoding")
            val.check("raster-protected", counts["protected"] == 0,
                      f"{counts['protected']} protected pixels changed")
        except Exception as exc:  # noqa: BLE001
            val.check("raster-independent-check", False, str(exc))

    # Verify the advertised visual comparison against the actual decoded or
    # rendered images, not merely against paths recorded by the runner.
    if base and os.path.isfile(final):
        comparison_path = os.path.join(out, "comparison.json")
        comparison = fk.read_json(comparison_path, {}) or {}
        val.check("comparison-report", bool(comparison), "comparison.json missing/invalid")
        before_png = os.path.join(out, "before.png")
        comparison_png = os.path.join(out, "comparison.png")
        after_png = os.path.join(out, "figure.png") if is_svg else final
        val.check("comparison-before-present", os.path.isfile(before_png), "before.png missing")
        val.check("comparison-sheet-present", os.path.isfile(comparison_png), "comparison.png missing")
        if comparison:
            val.check("comparison-source-hashes",
                      (comparison.get("before") or {}).get("source_sha256") == fk.sha256(base) and
                      (comparison.get("after") or {}).get("source_sha256") == fk.sha256(after_png),
                      "comparison provenance does not match actual base/final images")
            val.check("comparison-image-hashes",
                      (comparison.get("before") or {}).get("png_sha256") == fk.sha256(before_png)
                      if os.path.isfile(before_png) else False, "before.png hash mismatch")
            val.check("comparison-sheet-hash",
                      (comparison.get("comparison") or {}).get("sha256") == fk.sha256(comparison_png)
                      if os.path.isfile(comparison_png) else False, "comparison.png hash mismatch")
        if os.path.isfile(before_png) and os.path.isfile(after_png):
            try:
                before_info, after_info = fk.png_info(before_png), fk.png_info(after_png)
                same_layout = (before_info.get("width"), before_info.get("height")) == \
                              (after_info.get("width"), after_info.get("height"))
                pixel = comparison.get("pixel_diff") or {}
                if same_layout:
                    counts = raster_counts(before_png, after_png, [], [])
                    val.check("comparison-pixel-count",
                              pixel.get("comparable") is True and
                              pixel.get("pixels_changed") == counts["changed"] and
                              pixel.get("changed_bbox") == counts["changed_bbox"],
                              f"report {pixel.get('pixels_changed')}/{pixel.get('changed_bbox')} vs "
                              f"independent {counts['changed']}/{counts['changed_bbox']}")
                    pixel_diff = os.path.join(out, "pixel_diff.png")
                    val.check("comparison-diff-present", os.path.isfile(pixel_diff), "pixel_diff.png missing")
                    if os.path.isfile(pixel_diff):
                        from PIL import Image  # type: ignore
                        with Image.open(pixel_diff) as diff_image:
                            rgba = diff_image.convert("RGBA")
                            magenta = sum(1 for p in fk.pixel_data(rgba) if p == (255, 0, 128, 255))
                            val.check("comparison-diff-pixels",
                                      rgba.size == (before_info["width"], before_info["height"]) and
                                      magenta == counts["changed"],
                                      f"magenta pixels {magenta} vs independent changes {counts['changed']}")
                else:
                    val.check("comparison-layout-honesty", pixel.get("comparable") is False and
                              pixel.get("pixels_changed") is None,
                              "different layouts must not claim a resized pixel diff")
                sheet_info = fk.png_info(comparison_png) if os.path.isfile(comparison_png) else {}
                val.check("comparison-sheet-readable", sheet_info.get("format") == "PNG" and
                          sheet_info.get("width", 0) > 0 and sheet_info.get("height", 0) > 0,
                          str(sheet_info))
            except Exception as exc:  # noqa: BLE001
                val.check("comparison-independent-check", False, str(exc))

    diff = os.path.join(out, "diff.patch")
    val.check("diff-present", os.path.isfile(diff), "diff.patch missing")
    if os.path.isfile(diff):
        text = Path(diff).read_text(encoding="utf-8")
        if is_svg:
            val.check("diff-content", "---" in text and "+++" in text,
                      "SVG diff has no unified-diff header")
        else:
            val.check("diff-content", "raster" in text.lower() and "pixel" in text.lower(),
                      "raster diff does not point to pixel proof")
    val.check("result-validation", bool((result.get("validation") or {}).get("ok")),
              "result.validation.ok false")
    val.check("status-consistency", result.get("status") != "ok" or val.ok,
              "status=ok despite validation errors")
    rep = val.as_dict()
    fk.write_json(args.report, rep)
    print(json.dumps({"ok": rep["ok"], "errors": len(rep["errors"]),
                      "warnings": len(rep["warnings"])}, ensure_ascii=False))
    for e in rep["errors"]:
        print("ERROR:", e)
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
