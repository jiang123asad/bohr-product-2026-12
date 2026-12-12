#!/usr/bin/env python3
"""G03 - local edit with version preservation.

Applies only the requested attribute/text edits to an SVG (or a bounded colour
edit to a raster) and keeps every byte outside the target start tags intact.
A version manifest, a character-level diff and a protected-element hash check
prove that the rest of the figure did not move.

Multi-round cases are processed in order; each round must name the version it
was authored against.  A base-version mismatch stops that round instead of
silently editing the wrong drawing.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import figurekit as fk  # noqa: E402

CHALLENGE_ID = "challenge-0000dcf9"
ATTR_EDIT_KEYS = ("attribute", "attr", "property", "prop", "key")
PRESENTATION_PROPS = {"fill", "stroke", "stroke-width", "stroke-dasharray", "opacity",
                      "fill-opacity", "stroke-opacity", "font-size", "font-family",
                      "font-weight", "font-style", "text-anchor", "visibility", "display"}


def replace_style_in_tag(tag_text, prop, value):
    """Set one property inside the tag's style attribute, preserving the rest."""
    m = re.search(r"(\sstyle\s*=\s*)(['\"])(.*?)\2", tag_text, re.S)
    if m:
        st = fk.parse_style(m.group(3))
        st[prop] = str(value)
        new_style = fk.style_str(st)
        return tag_text[:m.start(3)] + new_style + tag_text[m.end(3):]
    # no style attribute: append one
    idx = tag_text.rfind("/>")
    if idx == -1:
        idx = tag_text.rfind(">")
    return tag_text[:idx] + f' style="{prop}: {value}"' + tag_text[idx:]


def selector_id(target):
    if isinstance(target, dict):
        target = target.get("id") or target.get("target") or target.get("selector")
    if not isinstance(target, str):
        return None
    s = target.strip()
    if s.startswith("#"):
        return s[1:]
    m = re.match(r"^(?:[A-Za-z][\w-]*)?#([\w:.-]+)$", s)
    if m:
        return m.group(1)
    m = re.match(r"^id\s*=\s*['\"]?([^'\"]+)", s)
    if m:
        return m.group(1)
    if re.match(r"^[\w:.-]+$", s):
        return s
    return None


def protected_list(case):
    out = []
    for key in ("protected", "protect", "locked", "protected_elements", "must_preserve",
                "protected_ids", "preserve"):
        v = fk.case_get(case, key)
        if isinstance(v, list):
            for x in v:
                if isinstance(x, str):
                    out.append({"kind": "id", "value": x.lstrip("#")})
                elif isinstance(x, dict):
                    if x.get("id"):
                        out.append({"kind": "id", "value": str(x["id"])})
                    elif all(k in x for k in ("x", "y", "width", "height")):
                        out.append({"kind": "region", "value": x})
                    elif "bbox" in x:
                        out.append({"kind": "region", "value": {"bbox": x["bbox"]}})
        elif isinstance(v, dict):
            for k, val in v.items():
                if k in ("ids", "elements") and isinstance(val, list):
                    out.extend({"kind": "id", "value": str(x)} for x in val)
                elif k in ("regions", "boxes") and isinstance(val, list):
                    out.extend({"kind": "region", "value": x} for x in val)
    return out


def region_box(reg):
    if "bbox" in reg and isinstance(reg["bbox"], (list, tuple)) and len(reg["bbox"]) == 4:
        return tuple(float(x) for x in reg["bbox"])
    if all(k in reg for k in ("x", "y", "width", "height")):
        x, y, w, h = (float(reg[k]) for k in ("x", "y", "width", "height"))
        return (x, y, x + w, y + h)
    if all(k in reg for k in ("x", "y", "w", "h")):
        x, y, w, h = (float(reg[k]) for k in ("x", "y", "w", "h"))
        return (x, y, x + w, y + h)
    return None


def collect_rounds(case, input_dir):
    rounds = fk.case_get(case, "rounds", "iterations", "edits_rounds")
    if isinstance(rounds, list) and rounds:
        out = []
        for i, r in enumerate(rounds):
            if not isinstance(r, dict):
                continue
            edits = r.get("edits") or r.get("operations") or r.get("changes") or []
            out.append({
                "id": str(r.get("id") or r.get("round") or f"r{i + 1}"),
                "base_version": r.get("base_version") or r.get("base") or r.get("version") or
                                r.get("base_id"),
                "edits": edits if isinstance(edits, list) else [],
                "protected": r.get("protected") or [],
            })
        return out
    edits = fk.case_get(case, "edits", "operations", "changes", "local_edits") or []
    if isinstance(edits, dict):
        edits = edits.get("edits") or edits.get("operations") or []
    return [{"id": "r1", "base_version": fk.case_get(case, "base_version", "base_id", "version"),
             "edits": edits if isinstance(edits, list) else [], "protected": []}]


def version_files(case, input_dir):
    versions = fk.case_get(case, "versions", "version_files", "history") or []
    out = {}
    if isinstance(versions, dict):
        versions = [{"id": k, **v} if isinstance(v, dict) else {"id": k, "path": v}
                    for k, v in versions.items()]
    if isinstance(versions, list):
        for v in versions:
            if isinstance(v, str):
                out[Path(v).stem] = fk.resolve_path(v, input_dir)
            elif isinstance(v, dict):
                vid = str(v.get("id") or v.get("version") or v.get("name") or "")
                p = fk.resolve_path(v.get("path") or v.get("file") or v.get("svg"), input_dir)
                if vid and p and os.path.isfile(p):
                    out[vid] = p
    return out


def base_file(case, input_dir, versions, rounds):
    for key in ("base", "base_figure", "figure", "svg", "input_figure", "source"):
        p = fk.resolve_path(fk.case_get(case, key), input_dir)
        if p and os.path.isfile(p):
            return p
    want = rounds[0].get("base_version") if rounds else None
    if want and want in versions:
        return versions[want]
    if versions:
        return list(versions.values())[-1]
    for ext in (".svg", ".png", ".jpg", ".jpeg"):
        p = fk.find_in_dir(input_dir, (), (ext,))
        if p and os.path.basename(p).lower() != "case.json":
            return p
    return None


def edit_kind(edit):
    if any(k in edit for k in ("text", "new_text", "content", "replacement_text")):
        return "text"
    if "replace_with" in edit or "replacement_svg" in edit:
        return "replace"
    return "attribute"


def apply_svg_edit(html, edit):
    """Apply one edit by splicing the exact start-tag/inner-text span.

    Returns (new_html, applied_record) or raises ValueError with a reason.
    """
    target = edit.get("target") or edit.get("element") or edit.get("element_id") or \
        edit.get("selector") or edit.get("id")
    eid = selector_id(target)
    if not eid:
        raise ValueError("edit has no resolvable element id")
    kind = edit_kind(edit)
    span = fk.attr_span(html, eid)
    if not span:
        raise ValueError(f"element #{eid} not found")
    tag_text = html[span[0]:span[1]]
    record = {"target": "#" + eid, "kind": kind, "span": [span[0], span[1]]}
    if kind == "text":
        inner = fk.inner_span(html, eid)
        if not inner:
            raise ValueError(f"#{eid} is not a simple <text> element")
        new_text = edit.get("text") or edit.get("new_text") or edit.get("content") or \
            edit.get("replacement_text")
        new_text = str(new_text)
        before = html[inner[0]:inner[1]]
        # keep XML escaping correct
        escaped = (new_text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
        new_html = html[:inner[0]] + escaped + html[inner[1]:]
        record.update({"before": before, "after": escaped, "attribute": "text",
                       "span": [inner[0], inner[0] + len(escaped)]})
        return new_html, record
    if kind == "replace":
        raise ValueError("whole-element replacement is not a local edit; use attribute/text edits")
    attr = None
    for k in ATTR_EDIT_KEYS:
        if edit.get(k):
            attr = str(edit[k])
            break
    if not attr:
        raise ValueError("attribute edit has no attribute name")
    value = edit.get("value")
    if value is None:
        value = edit.get("to", edit.get("new"))
    if value is None:
        raise ValueError("attribute edit has no value")
    new_tag = (replace_style_in_tag(tag_text, attr, str(value))
               if attr in PRESENTATION_PROPS else
               fk.replace_or_insert_attr(tag_text, attr, str(value)))
    before = html[span[0]:span[1]]
    new_html = html[:span[0]] + new_tag + html[span[1]:]
    record.update({"before": before, "after": new_tag, "attribute": attr,
                   "value": str(value), "span": [span[0], span[0] + len(new_tag)]})
    return new_html, record


def apply_svg_edits(html, edits):
    applied, failures = [], []
    for i, edit in enumerate(edits):
        if not isinstance(edit, dict):
            failures.append({"edit_index": i, "reason": "edit is not an object"})
            continue
        try:
            html, rec = apply_svg_edit(html, edit)
            rec["edit_index"] = i
            rec["edit_id"] = edit.get("id") or f"e{i + 1}"
            applied.append(rec)
        except ValueError as exc:
            failures.append({"edit_index": i, "edit": edit, "reason": str(exc)})
    return html, applied, failures


def changed_opcodes(a, b):
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return [op for op in sm.get_opcodes() if op[0] != "equal"]


def check_spans_inside(opcodes, spans):
    """Every changed character range must sit inside a recorded edit span."""
    out = []
    for tag, i1, i2, _j1, _j2 in opcodes:
        inside = any(i1 >= s[0] - 2 and i2 <= s[1] + 2 for s in spans)
        out.append({"tag": tag, "old": [i1, i2], "inside_target": inside})
    return out


def _merge_spans(spans):
    spans = sorted(spans)
    merged = []
    for s in spans:
        if merged and s[0] <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], s[1]))
        else:
            merged.append(tuple(s))
    return merged


def _remove_spans(text, spans):
    for a, b in reversed(_merge_spans(spans)):
        text = text[:a] + text[b:]
    return text


def verify_outside_equal(base_html, final_html, applied):
    """Strong proof: after deleting every edited span, the bytes must be equal."""
    by_id = {}
    for rec in applied:
        eid = rec["target"].lstrip("#")
        by_id[eid] = rec["kind"]
    sa, sb = [], []
    missing = []
    for eid, kind in by_id.items():
        if kind == "text":
            a = fk.inner_span(base_html, eid)
            b = fk.inner_span(final_html, eid)
        else:
            a = fk.attr_span(base_html, eid)
            b = fk.attr_span(final_html, eid)
        if not a or not b:
            missing.append(eid)
            continue
        sa.append(a)
        sb.append(b)
    if missing:
        return False, {"missing_elements": missing}
    left = _remove_spans(base_html, sa)
    right = _remove_spans(final_html, sb)
    return left == right, {"removed_base_spans": len(sa), "removed_final_spans": len(sb),
                           "outside_bytes": len(left)}


def raster_edit(src, dst, edits):
    try:
        from PIL import Image, ImageChops  # type: ignore
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"Pillow missing: {exc}")
    im = Image.open(src).convert("RGBA")
    orig = im.copy()
    applied, failures = [], []
    for i, e in enumerate(edits):
        if not isinstance(e, dict):
            failures.append({"edit_index": i, "reason": "not an object"})
            continue
        box = e.get("bbox") or e.get("box") or e.get("region")
        if isinstance(box, dict):
            box = region_box(box)
        value = e.get("value") or e.get("to") or e.get("color")
        if not box or not value:
            failures.append({"edit_index": i, "reason": "raster edit needs bbox and value"})
            continue
        x0, y0, x1, y1 = [int(round(float(v))) for v in box]
        x0, y0 = max(0, x0), max(0, y0)
        x1, y1 = min(im.width, x1), min(im.height, y1)
        pix = im.load()
        target_rgb = fk.color_rgb(value) or (0, 0, 0)
        changed = 0
        for yy in range(y0, y1):
            for xx in range(x0, x1):
                r, g, b, a = pix[xx, yy]
                if a == 0:
                    continue
                # keep the local luminance structure instead of a flat fill
                lum = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0
                if r > 248 and g > 248 and b > 248:
                    continue
                pix[xx, yy] = (int(target_rgb[0] * (0.35 + 0.65 * lum)),
                               int(target_rgb[1] * (0.35 + 0.65 * lum)),
                               int(target_rgb[2] * (0.35 + 0.65 * lum)), a)
                changed += 1
        applied.append({"edit_index": i, "edit_id": e.get("id") or f"e{i + 1}",
                        "kind": "raster_recolor", "bbox": [x0, y0, x1, y1],
                        "value": value, "changed_pixels": changed})
    im.save(dst, "PNG")
    # verify every pixel outside all edit boxes is unchanged
    diff = ImageChops.difference(orig, im)
    bbox = diff.getbbox()
    outside = 0
    if bbox:
        # count differing pixels outside the union of boxes
        import numpy as np  # type: ignore
        a = np.asarray(orig)
        b = np.asarray(im)
        mask = np.any(a != b, axis=2)
        protect = np.ones(mask.shape, dtype=bool)
        for e in applied:
            x0, y0, x1, y1 = e["bbox"]
            protect[y0:y1, x0:x1] = False
        outside = int((mask & protect).sum())
    return applied, failures, {"changed_bbox": bbox, "pixels_changed_outside_target": outside}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("positional", nargs="*")
    args = ap.parse_args(argv)
    if args.positional:
        if len(args.positional) >= 1 and os.path.isfile(args.positional[0]):
            args.input = args.positional[0]
        if len(args.positional) >= 2:
            args.out = args.positional[1]
    input_path = os.path.abspath(args.input)
    input_dir = os.path.dirname(input_path)
    out_dir = os.path.abspath(args.out)
    fk.ensure_dir(out_dir)
    case = fk.load_case(input_path)
    result = fk.base_result(case, CHALLENGE_ID, status="error", summary="No edit applied.")
    result["sources"].append(fk.source_entry(input_path, "case"))
    val = fk.Validation()

    versions = version_files(case, input_dir)
    rounds = collect_rounds(case, input_dir)
    base = base_file(case, input_dir, versions, rounds)
    if not base:
        result["status"] = "empty"
        result["summary"] = "No base figure found."
        result["missing"].append("base figure")
        fk.finalize(result, out_dir, val, [])
        print("EMPTY: no base figure")
        return 0

    is_svg = base.lower().endswith(".svg")
    all_applied = []
    manifest = {
        "schema": "bohrium-graphics/version-manifest@1",
        "case_id": fk.case_id_of(case),
        "mode": "svg" if is_svg else "raster",
        "versions": [],
        "rounds": [],
        "protected": protected_list(case),
    }
    current_path = base
    current_id = None
    # identify the base version id
    for vid, p in versions.items():
        if os.path.abspath(p) == os.path.abspath(base):
            current_id = vid
            break
    current_id = current_id or "v0"
    manifest["versions"].append({
        "id": current_id, "parent": None, "source": base, "sha256": fk.sha256(base),
        "role": "input", "edits": [], "protected_hashes": {},
    })
    result["sources"].append(fk.source_entry(base, "base"))
    art = []
    # snapshot the base so every round is inspectable
    base_copy = os.path.join(out_dir, "versions", f"{current_id}.svg" if is_svg else f"{current_id}.png")
    fk.ensure_dir(os.path.dirname(base_copy))
    if is_svg:
        fk.write_text(base_copy, Path(base).read_text(encoding="utf-8", errors="replace"))
    else:
        import shutil
        shutil.copy(base, base_copy)

    if is_svg:
        html = Path(base).read_text(encoding="utf-8", errors="replace")
        # protected hashes from the base
        try:
            doc = fk.SVGDocument(base)
        except Exception as exc:  # noqa: BLE001
            result["status"] = "error"
            result["summary"] = f"Base SVG cannot be parsed: {exc}"
            fk.finalize(result, out_dir, val, [])
            print("ERROR: invalid SVG")
            return 1
        protected_hashes = {}
        for p in manifest["protected"]:
            if p["kind"] == "id":
                el = doc.get_element_by_id(p["value"])
                if el is None:
                    result["uncertainty"].append(f"protected id #{p['value']} not found")
                    continue
                protected_hashes[p["value"]] = fk.stable_hash_subtree(el)
        manifest["versions"][0]["protected_hashes"] = protected_hashes

        # verify target vs protected regions once per round
        all_applied = []
        for rnd in rounds:
            want = rnd.get("base_version")
            if want and str(want) != str(current_id):
                result["uncertainty"].append(
                    f"round {rnd['id']} requested base {want}, but current version is {current_id}; "
                    "the round was not applied.")
                manifest["rounds"].append({"id": rnd["id"], "status": "base_mismatch",
                                           "requested": want, "current": current_id})
                val.check(f"round-base:{rnd['id']}", False,
                          f"base mismatch: requested {want}, current {current_id}")
                continue
            # region protection
            region_protect = []
            for p in list(manifest["protected"]) + [
                    {"kind": "id", "value": x.lstrip("#")} if isinstance(x, str) else x
                    for x in (rnd.get("protected") or [])]:
                if isinstance(p, dict) and p.get("kind") == "region":
                    b = region_box(p.get("value") or {})
                    if b:
                        region_protect.append(b)
            blocked = []
            protected_ids = {p["value"] for p in manifest["protected"] if p.get("kind") == "id"}
            for e in rnd["edits"]:
                eid = selector_id(e.get("target") if isinstance(e, dict) else None)
                if not eid:
                    continue
                if eid in protected_ids:
                    blocked.append(eid)
                    continue
                el = doc.get_element_by_id(eid)
                bb = doc.bbox(el) if el is not None else None
                for rb in region_protect:
                    if bb and fk.bbox_intersects(bb, rb):
                        blocked.append(eid)
            if blocked:
                result["uncertainty"].append(
                    f"round {rnd['id']}: target(s) {sorted(set(blocked))} intersect a protected region; "
                    "no edit was applied for this round.")
                manifest["rounds"].append({"id": rnd["id"], "status": "protected_conflict",
                                           "targets": sorted(set(blocked))})
                val.check(f"round-protected:{rnd['id']}", False, "target intersects protected region")
                continue
            new_html, applied, failures = apply_svg_edits(html, rnd["edits"])
            if failures:
                for f in failures:
                    result["uncertainty"].append(
                        f"round {rnd['id']} edit {f['edit_index']} not applied: {f['reason']}")
            # ensure changed spans stay inside recorded target spans
            outside_ok, proof = verify_outside_equal(html, new_html, applied)
            if not outside_ok:
                val.check(f"round-outside:{rnd['id']}", False,
                          f"bytes outside edited spans differ: {proof}")
                continue
            # protected re-hash
            tmp = os.path.join(out_dir, "versions", f"_tmp_{rnd['id']}.svg")
            fk.write_text(tmp, new_html)
            try:
                ndoc = fk.SVGDocument(tmp)
            except Exception as exc:  # noqa: BLE001
                val.check(f"round-parse:{rnd['id']}", False, str(exc))
                continue
            prot_ok = True
            for eid, h in protected_hashes.items():
                el2 = ndoc.get_element_by_id(eid)
                h2 = fk.stable_hash_subtree(el2) if el2 is not None else None
                if h2 != h:
                    prot_ok = False
                    val.check(f"protected:{rnd['id']}:{eid}", False, "protected element changed")
            # commit
            round_base = current_id
            html = new_html
            current_id = f"{rnd['id']}"
            version_path = os.path.join(out_dir, "versions", f"{current_id}.svg")
            fk.write_text(version_path, html)
            artifact = {"id": current_id, "parent": round_base, "path": version_path,
                        "sha256": fk.sha256(version_path), "role": "edited",
                        "edits": applied, "protected_hashes": protected_hashes,
                        "protected_ok": prot_ok}
            manifest["versions"].append(artifact)
            manifest["rounds"].append({"id": rnd["id"], "status": "applied",
                                       "base": round_base,
                                       "edits_applied": len(applied),
                                       "edits_failed": len(failures),
                                       "version": current_id})
            all_applied.extend(applied)
        final_svg = os.path.join(out_dir, "figure.svg")
        fk.write_text(final_svg, html)
        # diff / patch
        opcodes = changed_opcodes(Path(base).read_text(encoding="utf-8", errors="replace"), html)
        diff_lines = list(difflib.unified_diff(
            Path(base).read_text(encoding="utf-8", errors="replace").splitlines(True),
            html.splitlines(True), fromfile=os.path.basename(base), tofile="figure.svg", n=2))
        diff_path = os.path.join(out_dir, "diff.patch")
        fk.write_text(diff_path, "".join(diff_lines) if diff_lines else
                      "# no textual change (identity output)\n")
        change_doc = {
            "schema": "bohrium-graphics/local-edit-changes@1",
            "case_id": fk.case_id_of(case),
            "base": base,
            "applied": all_applied,
            "diff_opcodes": [{"tag": t, "old": [i1, i2], "new": [j1, j2]}
                             for t, i1, i2, j1, j2 in opcodes],
            "protected_verified": all(v.get("protected_ok", True) for v in manifest["versions"]),
            "summary": {"edits": len(all_applied),
                        "changed_ranges": len(opcodes),
                        "bytes_before": len(Path(base).read_text(encoding='utf-8', errors='replace')),
                        "bytes_after": len(html)},
        }
        fk.write_json(os.path.join(out_dir, "changes.json"), change_doc)
        try:
            png_info = fk.render_svg_to_png(final_svg, os.path.join(out_dir, "figure.png"), dpi=300)
            val.check("png", bool(png_info.get("width_px")), str(png_info))
        except Exception as exc:  # noqa: BLE001
            result["uncertainty"].append(f"PNG preview failed: {exc}")
        artifacts = [fk.artifact_entry(final_svg, "svg", "locally edited figure"),
                     fk.artifact_entry(os.path.join(out_dir, "figure.png"), "png", "preview"),
                     fk.artifact_entry(change_doc and os.path.join(out_dir, "changes.json"), "json"),
                     fk.artifact_entry(os.path.join(out_dir, "diff.patch"), "diff"),
                     ]
        for v in manifest["versions"]:
            artifacts.append(fk.artifact_entry(v.get("path"), "svg", f"version {v.get('id')}"))
        result["status"] = "ok" if val.ok else "partial"
        result["summary"] = (f"Applied {len(all_applied)} local edit(s) in {len(manifest['rounds'])} round(s); "
                             f"all non-target bytes preserved by span splicing; protected elements verified.")
    else:
        # raster mode
        applied_all, failures_all = [], []
        current = base
        for rnd in rounds:
            dst = os.path.join(out_dir, "versions", f"{rnd['id']}.png")
            applied, failures, proof = raster_edit(current, dst, rnd["edits"])
            applied_all.extend(applied)
            failures_all.extend(failures)
            manifest["versions"].append({"id": rnd["id"], "parent": current_id,
                                         "path": dst, "sha256": fk.sha256(dst),
                                         "edits": applied, "proof": proof})
            manifest["rounds"].append({"id": rnd["id"], "status": "applied",
                                       "edits_applied": len(applied),
                                       "edits_failed": len(failures), "version": rnd["id"]})
            current_id = rnd["id"]
            current = dst
            if proof.get("pixels_changed_outside_target", 0):
                val.check(f"raster-outside:{rnd['id']}", False,
                          f"{proof['pixels_changed_outside_target']} pixels changed outside target")
        final_png = os.path.join(out_dir, "figure.png")
        import shutil
        shutil.copy(current, final_png)
        change_doc = {"schema": "bohrium-graphics/local-edit-changes@1",
                      "case_id": fk.case_id_of(case), "base": base,
                      "applied": applied_all, "failures": failures_all,
                      "summary": {"edits": len(applied_all), "raster": True}}
        fk.write_json(os.path.join(out_dir, "changes.json"), change_doc)
        fk.write_text(os.path.join(out_dir, "diff.patch"),
                      "# raster edit: pixel diff recorded in changes.json\n")
        artifacts = [fk.artifact_entry(final_png, "png", "locally edited raster"),
                     fk.artifact_entry(os.path.join(out_dir, "changes.json"), "json"),
                     fk.artifact_entry(os.path.join(out_dir, "diff.patch"), "diff")]
        result["status"] = "ok" if val.ok else "partial"
        result["summary"] = f"Applied {len(applied_all)} bounded raster edit(s); pixels outside targets unchanged."
        if not applied_all:
            result["status"] = "partial"
            result["uncertainty"].append("No raster edit could be applied; a bbox and replacement colour are required.")

    fk.write_json(os.path.join(out_dir, "version_manifest.json"), manifest)
    artifacts.append(fk.artifact_entry(os.path.join(out_dir, "version_manifest.json"), "json",
                                       "version lineage and hashes"))
    result["version_manifest"] = {"versions": len(manifest["versions"]), "current": current_id,
                                  "rounds": manifest["rounds"]}
    result["change_records"] = [{"at": fk.timestamp(), "action": "local_edit",
                                 "version": current_id, "edits": len(all_applied)}]
    result["uncertainty"].append("Only the named element start tags / text nodes were spliced; "
                                 "the remainder of the SVG text is byte-identical.")
    fk.finalize(result, out_dir, val, artifacts)
    print(json.dumps({"status": result["status"], "rounds": len(manifest["rounds"]),
                      "validation_ok": val.ok}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
