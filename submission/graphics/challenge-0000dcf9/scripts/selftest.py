#!/usr/bin/env python3
"""Synthetic end-to-end and regression self-test for the G03 package."""
from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
sys.path.insert(0, str(HERE))
import figurekit as fk  # noqa: E402
import run as runner  # noqa: E402


def run(cmd):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, "-B", *cmd], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env)


def invoke(case_path, out):
    p = run([str(HERE / "run.py"), "--input", str(case_path), "--out", str(out)])
    assert p.returncode == 0, p.stdout + p.stderr
    return p, json.loads((out / "result.json").read_text(encoding="utf-8"))


def write_case(path, case):
    path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    return path


def direct_main(case_path, out):
    # Keep regression output concise while exercising main() in-process.
    stream = io.StringIO()
    with contextlib.redirect_stdout(stream):
        rc = runner.main(["--input", str(case_path), "--out", str(out)])
    assert rc == 0, stream.getvalue()
    return json.loads((out / "result.json").read_text(encoding="utf-8"))


def strip(text, spans):
    spans = sorted(spans)
    merged = []
    for a, b in spans:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    for a, b in reversed(merged):
        text = text[:a] + text[b:]
    return text


def main():
    tmp = Path(tempfile.mkdtemp(prefix="g03-selftest-"))
    try:
        shutil.copy(PKG / "examples" / "case.json", tmp / "case.json")
        shutil.copy(PKG / "examples" / "figure_v0.svg", tmp / "figure_v0.svg")
        original_case = json.loads((tmp / "case.json").read_text(encoding="utf-8"))
        original_svg = (tmp / "figure_v0.svg").read_text(encoding="utf-8")

        # Original two-round success contract and byte-preservation assertions.
        out = tmp / "out"
        _, result = invoke(tmp / "case.json", out)
        assert result["status"] == "ok", result
        assert result["diff"] == "diff.patch"
        assert not result["contract_compliance"]["unmapped"]
        final = (out / "figure.svg").read_text(encoding="utf-8")
        assert ">Treated<" in final
        assert "fill: #cc3300" in final
        assert "stroke-width: 2.0" in final
        assert ">Object 2<" in final and 'id="bg"' in final
        sa = [fk.attr_span(original_svg, "obj1"), fk.inner_span(original_svg, "lbl1"),
              fk.attr_span(original_svg, "obj2")]
        sb = [fk.attr_span(final, "obj1"), fk.inner_span(final, "lbl1"),
              fk.attr_span(final, "obj2")]
        assert strip(original_svg, sa) == strip(final, sb), "bytes outside targets changed"
        manifest = json.loads((out / "version_manifest.json").read_text(encoding="utf-8"))
        assert [v["id"] for v in manifest["versions"]] == ["v0", "r1", "r2"]
        assert manifest["rounds"][1]["base"] == "r1"
        assert all(r.get("protection_checks") for r in manifest["rounds"])
        assert "Treated" in (out / "diff.patch").read_text(encoding="utf-8")
        info = fk.png_info(out / "figure.png")
        assert info["width"] > 100 and info["nonwhite_fraction"] > 0.005
        v = run([str(HERE / "validate.py"), "--input", str(tmp / "case.json"),
                 "--result", str(out / "result.json"), "--report", str(out / "validation.json")])
        assert v.returncode == 0, v.stdout + v.stderr

        # A later round that names a non-existent base must not be applied.
        bad = copy.deepcopy(original_case)
        bad["rounds"][1]["base_version"] = "v9"
        bad_path = write_case(tmp / "bad_case.json", bad)
        out_bad = tmp / "out_bad"
        _, rb = invoke(bad_path, out_bad)
        assert rb["status"] == "partial", rb["status"]
        assert rb["version_manifest"]["rounds"][-1]["status"] == "base_mismatch"
        fb = (out_bad / "figure.svg").read_text(encoding="utf-8")
        assert "stroke-width: 2.0" not in fb and ">Treated<" in fb

        # Even when every declared catalogue file is missing, auto-discovery
        # must not silently turn another SVG in the directory into that base.
        missing_catalog = copy.deepcopy(original_case)
        missing_catalog["base_version"] = "v9"
        missing_catalog["versions"] = [{"id": "v9", "path": "missing.svg"}]
        missing_catalog["rounds"] = [dict(missing_catalog["rounds"][0], base_version="v9")]
        missing_path = write_case(tmp / "missing_catalog.json", missing_catalog)
        out_missing = tmp / "out_missing"
        pm = run([str(HERE / "run.py"), "--input", str(missing_path), "--out", str(out_missing)])
        assert pm.returncode == 1, pm.stdout + pm.stderr
        rm = json.loads((out_missing / "result.json").read_text(encoding="utf-8"))
        assert rm["status"] == "error" and not (out_missing / "figure.svg").exists()

        # A child of a protected group is protected too; reject the whole round.
        descendant_svg = original_svg.replace('<line x1="40" y1="200" x2="340"',
                                              '<line id="axis_x" x1="40" y1="200" x2="340"', 1)
        (tmp / "descendant.svg").write_text(descendant_svg, encoding="utf-8")
        descendant = copy.deepcopy(original_case)
        descendant["versions"] = [{"id": "v0", "path": "descendant.svg"}]
        descendant["rounds"] = [{"id": "guard", "base_version": "v0", "edits": [
            {"id": "bad-child", "target": "axis_x", "attribute": "stroke", "value": "#ff0000"}]}]
        descendant_path = write_case(tmp / "descendant.json", descendant)
        out_desc = tmp / "out_desc"
        _, rd = invoke(descendant_path, out_desc)
        md = json.loads((out_desc / "version_manifest.json").read_text(encoding="utf-8"))
        assert rd["status"] == "partial"
        assert [v["id"] for v in md["versions"]] == ["v0"]
        assert md["rounds"][0]["status"] == "protected_conflict"
        assert "axis" in md["rounds"][0]["conflicts"][0]["protected_ancestors"]
        assert (out_desc / "figure.svg").read_text(encoding="utf-8") == descendant_svg
        assert not (out_desc / "versions" / "guard.svg").exists()

        # Force a post-edit protection hash mismatch: no candidate may commit.
        hash_case = copy.deepcopy(original_case)
        hash_case["rounds"] = [hash_case["rounds"][0]]
        hash_path = write_case(tmp / "hash_failure.json", hash_case)
        out_hash = tmp / "out_hash"
        real_hash = fk.stable_hash_subtree
        counts = {"bg": 0}

        def forced_mismatch(el):
            if el is not None and el.get("id") == "bg":
                counts["bg"] += 1
                if counts["bg"] >= 2:
                    return "forced-protection-mismatch"
            return real_hash(el)

        fk.stable_hash_subtree = forced_mismatch
        try:
            rh = direct_main(hash_path, out_hash)
        finally:
            fk.stable_hash_subtree = real_hash
        mh = json.loads((out_hash / "version_manifest.json").read_text(encoding="utf-8"))
        assert rh["status"] == "partial"
        assert [v["id"] for v in mh["versions"]] == ["v0"]
        assert mh["rounds"][0]["status"] == "protection_failed"
        assert mh["rounds"][0]["rolled_back"] is True
        assert not (out_hash / "versions" / "r1.svg").exists()
        assert (out_hash / "figure.svg").read_text(encoding="utf-8") == original_svg

        # Independent valid edits may commit, but any failed required edit => partial.
        failed = copy.deepcopy(original_case)
        failed["rounds"] = [{"id": "r1", "base_version": "v0", "edits": [
            {"id": "good", "target": "obj1", "attribute": "fill", "value": "#cc3300"},
            {"id": "bad", "target": "does_not_exist", "attribute": "fill", "value": "#000000"}]}]
        failed_path = write_case(tmp / "failed_edit.json", failed)
        out_failed = tmp / "out_failed"
        _, rf = invoke(failed_path, out_failed)
        mf = json.loads((out_failed / "version_manifest.json").read_text(encoding="utf-8"))
        cf = json.loads((out_failed / "changes.json").read_text(encoding="utf-8"))
        assert rf["status"] == "partial" and not rf["validation"]["ok"]
        assert mf["rounds"][0]["status"] == "applied_with_failures"
        assert len(cf["applied"]) == 1 and len(cf["failures"]) == 1
        assert "fill: #cc3300" in (out_failed / "figure.svg").read_text(encoding="utf-8")

        # Rendering and required-contract failures also forbid overall status=ok.
        real_render = fk.render_svg_to_png
        def broken_render(*_args, **_kwargs):
            raise fk.RenderError("synthetic renderer failure")
        fk.render_svg_to_png = broken_render
        try:
            rr = direct_main(tmp / "case.json", tmp / "out_render")
        finally:
            fk.render_svg_to_png = real_render
        assert rr["status"] == "partial" and not rr["validation"]["ok"]
        assert any(e.startswith("render:figure.png") for e in rr["validation"]["errors"])

        contract_case = copy.deepcopy(original_case)
        contract_case["rounds"] = [contract_case["rounds"][0]]
        contract_case["output_contract"]["required_but_unknown"] = "required evidence"
        contract_path = write_case(tmp / "contract_failure.json", contract_case)
        _, rc = invoke(contract_path, tmp / "out_contract")
        assert rc["status"] == "partial"
        assert "required_but_unknown" in rc["contract_compliance"]["required_unmapped"]
        assert not rc["validation"]["ok"]

        # Full-channel pixel scan catches RGB and alpha changes even when the
        # historical RGBA difference getbbox() would report an empty bbox.
        from PIL import Image, ImageDraw
        before = Image.new("RGBA", (3, 1), (10, 20, 30, 255))
        after = before.copy()
        after.putpixel((1, 0), (200, 20, 30, 255))
        proof = runner.pixel_difference_proof(before, after)
        assert proof["changed_bbox"] == [1, 0, 2, 1]
        assert proof["pixels_changed_outside_target"] == 1
        after_alpha = before.copy()
        after_alpha.putpixel((2, 0), (10, 20, 30, 128))
        assert runner.pixel_difference_proof(before, after_alpha)["pixels_changed"] == 1

        # Raster uses the same parent checks.  A valid first round commits; v9
        # in the second round is rejected rather than silently using r1/base.
        raster = Image.new("RGBA", (32, 24), (255, 255, 255, 255))
        draw = ImageDraw.Draw(raster)
        draw.rectangle((2, 2, 11, 11), fill=(40, 90, 160, 255))
        draw.rectangle((20, 2, 29, 11), fill=(90, 90, 90, 255))
        raster.save(tmp / "raster_v0.png", "PNG")
        raster_case = {
            "case_id": "RASTER-PARENT", "base_version": "v0",
            "versions": [{"id": "v0", "path": "raster_v0.png"}],
            "protected": [{"x": 20, "y": 0, "width": 12, "height": 14}],
            "rounds": [
                {"id": "r1", "base_version": "v0", "edits": [
                    {"id": "rp1", "bbox": [0, 0, 14, 14], "value": "#cc3300"}]},
                {"id": "r2", "base_version": "v9", "edits": [
                    {"id": "rp2", "bbox": [0, 0, 14, 14], "value": "#000000"}]},
            ],
        }
        raster_path = write_case(tmp / "raster_parent.json", raster_case)
        out_raster = tmp / "out_raster"
        _, rres = invoke(raster_path, out_raster)
        rman = json.loads((out_raster / "version_manifest.json").read_text(encoding="utf-8"))
        assert rres["status"] == "partial"
        assert [v["id"] for v in rman["versions"]] == ["v0", "r1"]
        assert rman["rounds"][-1]["status"] == "base_mismatch"
        with Image.open(tmp / "raster_v0.png") as a, Image.open(out_raster / "figure.png") as b:
            pp = runner.pixel_difference_proof(a, b, [[0, 0, 14, 14]], [(20, 0, 32, 14)])
            assert pp["pixels_changed"] > 0 and pp["pixels_changed_outside_target"] == 0
            assert pp["pixels_changed_in_protected"] == 0

        conflict_case = copy.deepcopy(raster_case)
        conflict_case["rounds"] = [{"id": "guard", "base_version": "v0", "edits": [
            {"id": "hit", "bbox": [18, 0, 32, 14], "value": "#cc3300"}]}]
        conflict_path = write_case(tmp / "raster_conflict.json", conflict_case)
        out_conflict = tmp / "out_conflict"
        _, rconf = invoke(conflict_path, out_conflict)
        confman = json.loads((out_conflict / "version_manifest.json").read_text(encoding="utf-8"))
        assert rconf["status"] == "partial"
        assert [v["id"] for v in confman["versions"]] == ["v0"]
        assert confman["rounds"][0]["status"] == "protected_conflict"
        assert not (out_conflict / "versions" / "guard.png").exists()

        # JPEG stays JPEG end-to-end and the validator does not demand SVG.
        raster.convert("RGB").save(tmp / "raster_v0.jpg", "JPEG", quality=100, subsampling=0)
        jpeg_case = {
            "case_id": "JPEG-FORMAT", "base_version": "v0",
            "versions": [{"id": "v0", "path": "raster_v0.jpg"}],
            "rounds": [{"id": "r1", "base_version": "v0", "edits": [
                {"id": "j1", "bbox": [0, 0, 14, 14], "value": "#cc3300"}]}],
        }
        jpeg_path = write_case(tmp / "jpeg.json", jpeg_case)
        out_jpeg = tmp / "out_jpeg"
        _, rj = invoke(jpeg_path, out_jpeg)
        assert rj["status"] == "ok", rj
        assert (out_jpeg / "figure.jpg").is_file() and not (out_jpeg / "figure.svg").exists()
        assert fk.png_info(out_jpeg / "figure.jpg")["format"] == "JPEG"
        vj = run([str(HERE / "validate.py"), "--input", str(jpeg_path),
                  "--result", str(out_jpeg / "result.json"),
                  "--report", str(out_jpeg / "validation.json")])
        assert vj.returncode == 0, vj.stdout + vj.stderr

        print("SELF-TEST PASS")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
