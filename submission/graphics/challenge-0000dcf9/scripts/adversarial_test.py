#!/usr/bin/env python3
"""Adversarial regression tests for SVG fidelity and transaction boundaries.

All inputs are synthetic and created in a temporary directory.  The suite uses
only files shipped in this package plus the optional renderer/Pillow already
required by the normal runner.  No generated images or caches enter the Skill
package.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
sys.path.insert(0, str(HERE))
import figurekit as fk  # noqa: E402
import run as runner  # noqa: E402

CHECKS = 0


def check(condition, message):
    global CHECKS
    CHECKS += 1
    if not condition:
        raise AssertionError(message)


def run_command(command):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, "-B", *map(str, command)], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", env=env)


def invoke(case_path, out):
    process = run_command([HERE / "run.py", "--input", case_path, "--out", out])
    check(process.returncode == 0, process.stdout + process.stderr)
    return json.loads((out / "result.json").read_text(encoding="utf-8"))


def validate(case_path, out, expected=0, report_name="validation.json"):
    process = run_command([HERE / "validate.py", "--input", case_path,
                           "--result", out / "result.json", "--report", out / report_name])
    check(process.returncode == expected, process.stdout + process.stderr)
    return json.loads((out / report_name).read_text(encoding="utf-8"))


def write_case(path, case):
    path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    return path


def reject_attribute(tag, attr, value):
    try:
        runner.validate_svg_attribute(tag, attr, value)
    except ValueError:
        check(True, "")
    else:
        raise AssertionError(f"invalid value accepted: {(tag, attr, value)!r}")


def main():
    tmp = Path(tempfile.mkdtemp(prefix="g03-adversarial-"))
    try:
        # Namespace-prefixed SVG text uses the same local-name semantics as
        # ElementTree.  Empty and numeric-zero text must not become "None".
        prefixed = ('<svg:svg xmlns:svg="http://www.w3.org/2000/svg">'
                    '<svg:text id="t">Old</svg:text></svg:svg>')
        prefixed_after, _ = runner.apply_svg_edit(prefixed, {"target": "t", "text": "A & <"})
        check(">A &amp; &lt;</svg:text>" in prefixed_after, prefixed_after)
        ET.fromstring(prefixed_after)
        check(runner.verify_outside_equal(
            prefixed, prefixed_after,
            [{"target": "#t", "kind": "text"}])[0], "prefixed text changed outside its span")
        for replacement, expected in (("", "></text>"), (0, ">0</text>")):
            after, _ = runner.apply_svg_edit(
                '<svg><text id="t">Old</text></svg>', {"target": "t", "text": replacement})
            check(expected in after, f"text {replacement!r} became {after!r}")
        try:
            runner.apply_svg_edit('<svg><text id="t">Old</text></svg>',
                                  {"target": "t", "text": None})
        except ValueError:
            check(True, "")
        else:
            raise AssertionError("missing text value was converted to a literal string")

        # Updating one presentation/inline declaration must not reserialize or
        # truncate unrelated CSS containing semicolons in URLs or strings.
        styled = ('<svg><rect id="target" fill="#000000" '
                  'style="fill: #111111 !important; '
                  'stroke:url(data:image/svg+xml;base64,AAAA); --note: \'a;b\'"/></svg>')
        styled_after, _ = runner.apply_svg_edit(
            styled, {"target": "target", "attribute": "fill", "value": "#ffffff"})
        check('fill="#ffffff"' in styled_after, styled_after)
        check("fill: #ffffff !important" in styled_after, styled_after)
        check("stroke:url(data:image/svg+xml;base64,AAAA)" in styled_after, styled_after)
        check("--note: 'a;b'" in styled_after, styled_after)

        # Attribute and text edits may legitimately target the same element in
        # one transaction.  Both spans, not just the last kind, are excluded.
        mixed = '<svg><text id="t" fill="#000000">Old</text></svg>'
        mixed_after, mixed_applied, mixed_failures = runner.apply_svg_edits(mixed, [
            {"target": "t", "attribute": "fill", "value": "#ff0000"},
            {"target": "t", "text": "New"},
        ])
        check(not mixed_failures and len(mixed_applied) == 2, str(mixed_failures))
        check(runner.verify_outside_equal(mixed, mixed_after, mixed_applied)[0],
              "mixed same-target edits failed the outside-byte proof")

        # Exercise valid compact SVG numeric syntax and reject values that a
        # renderer might silently ignore instead of applying the requested edit.
        valid_values = [
            ("path", "d", "M0 0 10 10 L20-3 C1 2 3 4 5 6 Z"),
            ("path", "d", "m0,0 l1e-2,-.5 A1.5 2 0 0 1 10 10"),
            ("polygon", "points", "0,0 10,-2 .5,1e2"),
            ("rect", "transform", "translate(1), scale(2) rotate(15 1 2)"),
            ("rect", "transform", "matrix(1 0 0 1 2 -3) skewX(2) skewY(-3)"),
            ("svg", "viewBox", "0 0 100,50"),
        ]
        for tag, attr, value in valid_values:
            check(runner.validate_svg_attribute(tag, attr, value) == attr,
                  f"valid value rejected: {(tag, attr, value)!r}")
        invalid_values = [
            ("path", "d", "L0 0 10 10"),
            ("path", "d", "M0 0 A-1 2 0 0 1 10 10"),
            ("path", "d", "M0 0 A1 2 0 2 1 10 10"),
            ("path", "d", "M0 0, L10 10"),
            ("path", "d", "M0 0,"),
            ("polygon", "points", ",0 0 1 1"),
            ("polygon", "points", "0,,0 1 1"),
            ("rect", "transform", "translate(,1 2)"),
            ("rect", "transform", "translate(1,,2)"),
            ("rect", "transform", "translate(1 2,)"),
            ("rect", "transform", ",translate(1)"),
            ("rect", "transform", "translate(1),"),
            ("rect", "transform", "translate(1),,scale(2)"),
            ("rect", "transform", "scale()"),
            ("rect", "transform", "rotate(1 2)"),
        ]
        for tag, attr, value in invalid_values:
            reject_attribute(tag, attr, value)

        # Protected selectors accept optional '#', and malformed/non-finite or
        # inverted regions fail closed instead of silently disabling protection.
        protections = runner.protected_list({"protected": [
            {"id": "#bg"}, {"kind": "id", "value": "#axis"}]})
        check([p["value"] for p in protections] == ["bg", "axis"], str(protections))
        invalid_regions = [
            {"kind": "region", "value": {"bbox": [0, 0, -1, 2]}},
            {"kind": "region", "value": {"x": 0, "y": 0, "width": float("nan"), "height": 2}},
            {"kind": "region", "value": {"x": 0, "y": 0, "width": float("inf"), "height": 2}},
        ]
        boxes, invalid = runner.protection_regions(invalid_regions)
        check(not boxes and len(invalid) == 3, str((boxes, invalid)))
        boxes, invalid = runner.protection_regions(
            [{"kind": "region", "value": {"bbox": [0, 0, 0, 0]}}])
        check(boxes == [(0.0, 0.0, 0.0, 0.0)] and not invalid, str((boxes, invalid)))

        # A top-level parent declaration wins over catalogue order.  The same
        # case commits mixed edits and proves that round two inherits round one.
        svg_template = '''<svg xmlns="http://www.w3.org/2000/svg" width="60" height="40" viewBox="0 0 60 40">
<rect id="bg" width="60" height="40" fill="#ffffff"/>
<rect id="other" x="35" y="8" width="15" height="15" fill="#336699" stroke="#000000"/>
<text id="t" x="4" y="20" fill="#000000">{label}</text>
</svg>'''
        (tmp / "v0.svg").write_text(svg_template.format(label="v0"), encoding="utf-8")
        (tmp / "v1.svg").write_text(svg_template.format(label="v1"), encoding="utf-8")
        parent_case = {
            "case_id": "PARENT-MIXED", "base_version": "v0",
            "versions": [{"id": "v0", "path": "v0.svg"}, {"id": "v1", "path": "v1.svg"}],
            "protected": ["bg"],
            "rounds": [
                {"id": "r1", "edits": [
                    {"target": "t", "attribute": "fill", "value": "#ff0000"},
                    {"target": "t", "text": ""},
                ]},
                {"id": "r2", "base_version": "r1", "edits": [
                    {"target": "other", "attribute": "stroke-width", "value": "2"}]},
            ],
        }
        parent_path = write_case(tmp / "parent.json", parent_case)
        parent_out = tmp / "out_parent"
        parent_result = invoke(parent_path, parent_out)
        check(parent_result["status"] == "ok", parent_result)
        parent_manifest = json.loads((parent_out / "version_manifest.json").read_text(encoding="utf-8"))
        check([v["id"] for v in parent_manifest["versions"]] == ["v0", "r1", "r2"],
              str(parent_manifest["versions"]))
        check(parent_manifest["versions"][0]["sha256"] == fk.sha256(tmp / "v0.svg"),
              "catalogue's v1 was incorrectly selected as the declared v0 base")
        parent_final = (parent_out / "figure.svg").read_text(encoding="utf-8")
        check('fill="#ff0000"' in parent_final and '>v0</text>' not in parent_final and
              '>v1</text>' not in parent_final and 'stroke-width="2"' in parent_final, parent_final)
        validate(parent_path, parent_out)
        stale = runner.round_base_error({"base_version": "v0"}, "r2", {"v0", "r1", "r2"})
        check(stale and stale["status"] == "base_mismatch", str(stale))

        # CRLF and the untouched base snapshot are preserved byte-for-byte.
        # This case also checks semantic output_contract mapping.
        crlf_svg = (b'<svg xmlns="http://www.w3.org/2000/svg" width="40" height="30" viewBox="0 0 40 30">\r\n'
                    b'<rect id="bg" width="40" height="30" fill="#ffffff"/>\r\n'
                    b'<rect id="target" x="5" y="5" width="20" height="15" fill="#000000" '
                    b'style="fill: #000000; stroke: #222222"/>\r\n</svg>\r\n')
        (tmp / "crlf.svg").write_bytes(crlf_svg)
        crlf_case = {
            "case_id": "CRLF-CONTRACT", "base_version": "v0",
            "versions": [{"id": "v0", "path": "crlf.svg"}], "protected": ["bg"],
            "rounds": [{"id": "r1", "base_version": "v0", "edits": [
                {"target": "target", "attribute": "fill", "value": "#cc3300"}]}],
            "output_contract": {
                "figure_svg": "final SVG", "figure_png": "preview",
                "comparison_json": "comparison metrics", "diff": "patch",
                "changes": "records", "version_manifest": "lineage",
            },
        }
        crlf_path = write_case(tmp / "crlf.json", crlf_case)
        crlf_out = tmp / "out_crlf"
        crlf_result = invoke(crlf_path, crlf_out)
        check(crlf_result["status"] == "ok", crlf_result)
        check(crlf_result["comparison_json"] == "comparison.json", str(crlf_result["contract_compliance"]))
        check((crlf_out / "versions" / "v0.svg").read_bytes() == crlf_svg,
              "untouched CRLF base snapshot differs from source")
        crlf_final = (crlf_out / "figure.svg").read_bytes()
        check(crlf_final.count(b"\r\n") == crlf_svg.count(b"\r\n") and b"\n" in crlf_final,
              "final SVG normalized CRLF newlines")
        validate(crlf_path, crlf_out)

        # A dict-form protected '#id' blocks the edit and leaves no candidate.
        protected_svg = crlf_svg.replace(b"\r\n", b"\n")
        (tmp / "protected.svg").write_bytes(protected_svg)
        protected_case = {
            "case_id": "PROTECTED-HASH-ID", "base_version": "v0",
            "versions": [{"id": "v0", "path": "protected.svg"}],
            "protected": [{"id": "#target"}],
            "rounds": [{"id": "guard", "base_version": "v0", "edits": [
                {"target": "target", "attribute": "fill", "value": "#cc3300"}]}],
        }
        protected_path = write_case(tmp / "protected.json", protected_case)
        protected_out = tmp / "out_protected"
        protected_result = invoke(protected_path, protected_out)
        protected_manifest = json.loads((protected_out / "version_manifest.json").read_text(encoding="utf-8"))
        check(protected_result["status"] == "partial" and
              protected_manifest["rounds"][0]["status"] == "protected_conflict",
              str(protected_manifest["rounds"]))
        check((protected_out / "figure.svg").read_bytes() == protected_svg and
              not (protected_out / "versions" / "guard.svg").exists(),
              "protected target committed or changed the final SVG")

        # Moving a previously outside object into a protected region rolls back.
        (tmp / "region.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="40" height="20">'
            '<rect id="target" x="0" y="0" width="5" height="5" fill="#000000"/></svg>',
            encoding="utf-8")
        region_case = {
            "case_id": "POST-REGION", "base_version": "v0",
            "versions": [{"id": "v0", "path": "region.svg"}],
            "protected": [{"bbox": [20, 0, 30, 10]}],
            "rounds": [{"id": "move", "base_version": "v0", "edits": [
                {"target": "target", "attribute": "transform", "value": "translate(20 0)"}]}],
        }
        region_path = write_case(tmp / "region.json", region_case)
        region_out = tmp / "out_region"
        region_result = invoke(region_path, region_out)
        region_manifest = json.loads((region_out / "version_manifest.json").read_text(encoding="utf-8"))
        check(region_result["status"] == "partial" and
              region_manifest["rounds"][0]["status"] == "protection_failed" and
              region_manifest["rounds"][0]["rolled_back"] is True, str(region_manifest["rounds"]))
        check(not (region_out / "versions" / "move.svg").exists(), "region candidate was committed")

        # Distinct raw version ids can sanitize to the same filename.  Reject
        # the later one rather than overwriting the first committed snapshot.
        (tmp / "collision.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20">'
            '<rect id="target" width="20" height="20" fill="#000000"/></svg>', encoding="utf-8")
        collision_case = {
            "case_id": "VERSION-PATH-COLLISION", "base_version": "v0",
            "versions": [{"id": "v0", "path": "collision.svg"}],
            "rounds": [
                {"id": "r 1", "base_version": "v0", "edits": [
                    {"target": "target", "attribute": "fill", "value": "#ff0000"}]},
                {"id": "r_1", "base_version": "r 1", "edits": [
                    {"target": "target", "attribute": "stroke", "value": "#0000ff"}]},
            ],
        }
        collision_path = write_case(tmp / "collision.json", collision_case)
        collision_out = tmp / "out_collision"
        collision_result = invoke(collision_path, collision_out)
        collision_manifest = json.loads((collision_out / "version_manifest.json").read_text(encoding="utf-8"))
        check(collision_result["status"] == "partial", collision_result)
        check([v["id"] for v in collision_manifest["versions"]] == ["v0", "r 1"],
              str(collision_manifest["versions"]))
        check(collision_manifest["rounds"][-1]["status"] == "version_conflict",
              str(collision_manifest["rounds"]))
        first_version = collision_manifest["versions"][1]
        check(fk.sha256(first_version["path"]) == first_version["sha256"],
              "first version snapshot was overwritten by a sanitized-name collision")
        collision_final = (collision_out / "figure.svg").read_text(encoding="utf-8")
        check('fill="#ff0000"' in collision_final and 'stroke="#0000ff"' not in collision_final,
              collision_final)
        collision_validation = validate(collision_path, collision_out, expected=1,
                                        report_name="validation_expected_failure.json")
        check(not any(e.startswith(("version-hash:", "version-present:", "chain:"))
                      for e in collision_validation["errors"]),
              str(collision_validation["errors"]))

        # Structured contracts distinguish optional unknown fields from required
        # ones, and comparison_json maps to JSON rather than the contact sheet.
        structured_result = {"artifacts": [{"path": "figure.png"}, {"path": "comparison.json"}]}
        structured = fk.contract_compliance({
            "type": "object",
            "properties": {"figure_png": {"type": "string"},
                           "comparison_json": {"type": "string"}},
            "required": ["figure_png"], "optional_fields": ["optional_unknown"],
        }, structured_result)
        check(structured_result["comparison_json"] == "comparison.json", str(structured_result))
        check(not structured["required_unmapped"] and
              structured["unmapped"] == ["optional_unknown"], str(structured))

        # Small and non-square raster images retain their real format and size.
        # JPEG codec drift is reported, never hidden or mislabeled as PNG/SVG.
        from PIL import Image
        for fmt, extension, sizes in (
                ("PNG", "png", [(1, 1), (7, 3), (33, 17)]),
                ("JPEG", "jpg", [(2, 1), (11, 7), (32, 20)])):
            for width, height in sizes:
                stem = f"raster_{fmt.lower()}_{width}x{height}"
                image = Image.new("RGBA", (width, height), (40, 90, 160, 255))
                source = tmp / f"{stem}.{extension}"
                if fmt == "JPEG":
                    image.convert("RGB").save(source, "JPEG", quality=100, subsampling=0)
                else:
                    image.save(source, "PNG")
                case = {
                    "case_id": stem.upper(), "base_version": "v0",
                    "versions": [{"id": "v0", "path": source.name}],
                    "rounds": [{"id": "r1", "base_version": "v0", "edits": [
                        {"bbox": [0, 0, width, height], "value": "#cc3300"}]}],
                }
                case_path = write_case(tmp / f"{stem}.json", case)
                out = tmp / f"out_{stem}"
                result = invoke(case_path, out)
                check(result["status"] == "ok", result)
                final = out / f"figure.{extension}"
                check(final.is_file() and not (out / "figure.svg").exists(), str(final))
                with Image.open(final) as output_image:
                    check(output_image.format == fmt and output_image.size == (width, height),
                          f"{fmt} changed format/size: {output_image.format}/{output_image.size}")
                validate(case_path, out)

        print(f"ADVERSARIAL TEST PASS ({CHECKS} checks)")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
