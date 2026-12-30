#!/usr/bin/env python3
"""Synthetic end-to-end self-test for the panel-scale package.

Covers both the legacy generic ``scripts/run.py`` report mode and the platform
contract entry ``make_figure.py <input_dir> <output_dir>``.  All inputs are
synthetic; nothing here represents an official case answer or score.
"""
from __future__ import annotations

import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import figurekit as fk  # noqa: E402


# --------------------------------------------------------------------------- #
# legacy run.py fixtures
# --------------------------------------------------------------------------- #
def make_stack(path):
    h, w = 72, 96
    yy, xx = np.mgrid[0:h, 0:w]
    dapi = np.zeros((h, w), float)
    for cy, cx, s, a in ((22, 26, 5, 1.0), (44, 62, 7, 0.8), (30, 80, 4, 0.6)):
        dapi += a * np.exp(-(((yy - cy) ** 2 + (xx - cx) ** 2) / (2 * s * s)))
    gfp = 0.15 + 0.5 * np.exp(-(((yy - 35) ** 2 / (2 * 22 ** 2)) +
                                ((xx - 48) ** 2 / (2 * 38 ** 2))))
    rfp = np.zeros((h, w), float)
    for cy, cx in ((25, 45), (38, 70), (55, 30), (20, 68)):
        rfp += np.exp(-(((yy - cy) ** 2 + (xx - cx) ** 2) / (2 * 1.8 ** 2)))

    def u16(a):
        return np.clip(a / a.max() * 65535, 0, 65535).astype(np.uint16)

    pages = [Image.fromarray(u16(dapi)), Image.fromarray(u16(gfp)), Image.fromarray(u16(rfp))]
    pages[0].save(path, save_all=True, append_images=pages[1:], compression="tiff_lzw")


def run(cmd, cwd=None):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", cwd=cwd)


# --------------------------------------------------------------------------- #
# challenge-contract (make_figure.py) synthetic helpers
# --------------------------------------------------------------------------- #
def synth_patterns(h, w, names, seed=0):
    yy, xx = np.mgrid[0:h, 0:w]
    out = {}
    for j, name in enumerate(names):
        rng = np.random.default_rng(1000 * seed + 37 * j + len(name))
        field = np.full((h, w), 0.04, float)
        for k in range(3):
            cy = int(rng.integers(6, max(7, h - 6)))
            cx = int(rng.integers(6, max(7, w - 6)))
            s = 2.4 + 1.6 * k
            field += (0.55 + 0.18 * k) * np.exp(
                -(((yy - cy) ** 2 + (xx - cx) ** 2) / (2 * s * s)))
        # asymmetric corner marker so orientation/crop errors are detectable
        field[2:6, w - 10:w - 4] += 0.5
        out[name] = field
    return out


def to_bits(field, bits):
    peak = float(field.max()) or 1.0
    maxv = (1 << int(bits)) - 1
    return np.clip(field / peak * maxv, 0, maxv).astype(np.uint16)


def save_pages(pages, path, description=None):
    kwargs = {"save_all": True, "append_images": pages[1:], "compression": "tiff_lzw"}
    if description is not None:
        kwargs["tiffinfo"] = {270: description}
    pages[0].save(path, **kwargs)


def ome_xml(h, w, channel_list, pixel_value, unit, bits=None):
    attrs = (f'SizeX="{w}" SizeY="{h}" SizeC="{len(channel_list)}" SizeZ="1" SizeT="1" '
             f'PhysicalSizeX="{pixel_value:g}" PhysicalSizeXUnit="{unit}"')
    if bits is not None:
        attrs += f' SignificantBits="{bits}"'
    chans = "\n".join(
        f'<Channel Name="{n}" EmissionWavelength="{wl:g}" '
        f'Color="{int(c.lstrip("#"), 16)}"/>'
        for n, wl, c in channel_list)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<OME xmlns="http://www.openmicroscopy.org/Schemas/OME/2016-06">'
            f'<Image ID="Image:0"><Pixels {attrs}>{chans}</Pixels></Image></OME>')


def add_sample(case_dir, file_name, channel_list, pixel_um, unit="µm", bits=12,
               mode="ome", size=(72, 96), seed=0, omit_pixel=False,
               omit_bits=False, json_style="mixed"):
    """channel_list entries are (name, emission_nm, color) in TIFF page order."""
    h, w = size
    names = [c[0] for c in channel_list]
    pats = synth_patterns(h, w, names, seed=seed)
    pages = [Image.fromarray(to_bits(pats[n], bits or 16)) for n in names]
    path = Path(case_dir) / file_name
    if mode == "ome":
        raw_px = pixel_um * 1000.0 if unit == "nm" else pixel_um
        xml = ome_xml(h, w, channel_list, raw_px, unit,
                      None if omit_bits else bits)
        save_pages(pages, path, description=xml)
    else:
        save_pages(pages, path)
        meta = {}
        raw_px = pixel_um * 1000.0 if unit == "nm" else pixel_um
        if not omit_pixel:
            if json_style == "mixed":
                meta["PHYSICALSIZEX"] = raw_px
                meta["physicalSizeXUnit"] = unit
            else:
                meta["PhysicalSizeX"] = raw_px
                meta["PhysicalSizeXUnit"] = unit
        if not omit_bits:
            meta["significantBits" if json_style == "mixed" else "SignificantBits"] = bits
        chan_key = "channels" if json_style == "mixed" else "Channels"
        meta[chan_key] = [
            {"name" if json_style == "mixed" else "Name": n,
             "emissionWavelength" if json_style == "mixed" else "EmissionWavelength": wl}
            for n, wl, _c in channel_list
        ]
        (path.with_suffix(".json")).write_text(
            json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return path


def write_figure_json(case_dir, width_cm, entries, extra=None):
    obj = {"width_cm": width_cm,
           "samples": [{"name": n, "file": f} for n, f in entries],
           "note": "SYNTHETIC EXAMPLE - NOT A FORMAL CASE ANSWER"}
    if extra:
        obj.update(extra)
    (Path(case_dir) / "figure.json").write_text(
        json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run_make(input_dir, out_dir):
    return run([sys.executable, "-X", "utf8", "-B", str(PKG / "make_figure.py"),
                str(input_dir), str(out_dir)], cwd=str(PKG))


def run_validate(input_dir, out_dir):
    return run([sys.executable, "-X", "utf8", "-B", str(HERE / "validate.py"),
                "--input", str(input_dir), "--out", str(out_dir),
                "--report", str(Path(out_dir) / "validation.json")], cwd=str(PKG))


def assert_common_contract(out_dir, info, report, result, expect_merge, n_samples,
                           n_channels, expect_bars):
    assert result["status"] in ("ok", "partial"), result["status"]
    assert isinstance(result.get("issues"), list)
    assert isinstance(result.get("uncertainty"), list)
    assert isinstance(result.get("missing"), list)
    assert isinstance(result["validation"], dict) and result["validation"]["ok"], \
        result["validation"]
    assert set(info.keys()) == {"samples"}
    assert len(info["samples"]) == n_samples
    for s in info["samples"]:
        assert set(s.keys()) == {"name", "pixel_size_um", "bit_depth", "channels"}
        assert len(s["channels"]) == n_channels
        for c in s["channels"]:
            assert set(c.keys()) == {"name", "display_min", "display_max"}
            assert c["display_max"] > c["display_min"]
    # shared ranges + constraints
    for k in range(n_channels):
        los = {s["channels"][k]["display_min"] for s in info["samples"]}
        his = {s["channels"][k]["display_max"] for s in info["samples"]}
        assert len(los) == 1 and len(his) == 1, (los, his)
        assert report["columns"][k]["range_check"]["ok"], report["columns"][k]
    assert report["display_ranges_shared"] is True
    assert report["config"]["has_merge"] is expect_merge
    assert len(report["scale_bars"]) == expect_bars
    for b in report["scale_bars"]:
        assert b["conversion_check"]["ok"], b
        assert b["nice_length"] is True
        assert 0.08 - 1e-9 <= b["fraction_of_width"] <= 0.40 + 1e-9, b
        assert "um" not in b["label"].replace("µm", "").replace("μm", "")
    # SVG gids and geometry
    doc = fk.SVGDocument(Path(out_dir) / "figure.svg")
    ids = [el.get("id") for el in doc.root.iter() if el.get("id")]
    for g in report["gids"]:
        assert ids.count(g) == 1, (g, ids.count(g))
    if expect_merge:
        assert "chlabel-merge" in ids and "merge-1" in ids
    else:
        assert "chlabel-merge" not in ids
        assert not any(g.startswith("merge-") for g in ids)
    for t in doc.texts():
        assert 6.0 - 0.05 <= t["size_pt"] <= 8.0 + 0.05, t
    assert Path(out_dir, "figure.pdf").read_bytes().startswith(b"%PDF")
    png_info = fk.png_info(str(Path(out_dir) / "figure.png"))
    assert abs(png_info["width"] - report["config"]["width_cm"] / 2.54 * 300) <= 2, png_info


# --------------------------------------------------------------------------- #
# contract test scenarios
# --------------------------------------------------------------------------- #
def contract_basic(tmp):
    """2 samples x 3 channels: OME nm + plain/JSON mixed keys, shuffled pages."""
    case = tmp / "c1"
    case.mkdir()
    chans = [("DAPI", 461.0, "#0000ff"), ("GFP", 509.0, "#00ff00"),
             ("RFP", 610.0, "#ff00ff")]
    add_sample(case, "ctrl.ome.tif", chans, 0.108, unit="nm", bits=12,
               mode="ome", seed=1)
    shuffled = [chans[2], chans[0], chans[1]]  # RFP, DAPI, GFP pages
    add_sample(case, "sirna.tif", shuffled, 0.2, unit="um", bits=12,
               mode="json", seed=2)
    write_figure_json(case, 17.1, [("Control", "ctrl.ome.tif"),
                                   ("siRNA", "sirna.tif")])
    out = tmp / "c1_out"
    p = run_make(case, out)
    assert p.returncode == 0, p.stdout + p.stderr
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    info = json.loads((out / "figure_info.json").read_text(encoding="utf-8"))
    report = json.loads((out / "figure_report.json").read_text(encoding="utf-8"))
    assert result["status"] == "ok", result["issues"]
    assert [s["name"] for s in info["samples"]] == ["Control", "siRNA"]
    assert abs(info["samples"][0]["pixel_size_um"] - 0.108) < 1e-9
    assert abs(info["samples"][1]["pixel_size_um"] - 0.2) < 1e-9
    assert [c["name"] for c in info["samples"][0]["channels"]] == ["DAPI", "GFP", "RFP"]
    assert [c["band"] for c in report["columns"]] == ["blue", "green", "magenta"]
    assert info["samples"][0]["bit_depth"] == 12
    assert_common_contract(out, info, report, result, True, 2, 3, 2)
    # Source pages aligned by channel name despite shuffled siRNA pages:
    # compare embedded img-2-1 (DAPI of siRNA) against its expected DAPI pattern.
    v = run_validate(case, out)
    assert v.returncode == 0, v.stdout + v.stderr
    return case, out


def contract_single_channel(tmp):
    """1 channel x 2 samples, 8.3 cm: no merge column/panel/merge gid."""
    case = tmp / "c2"
    case.mkdir()
    chans = [("GFP", 509.0, "#00ff00")]
    add_sample(case, "a.ome.tif", chans, 0.25, unit="&#181;m", bits=16, mode="ome", seed=3)
    add_sample(case, "b.tif", chans, 0.25, unit="&#181;m", bits=16,
               mode="json", seed=4, json_style="plain")
    write_figure_json(case, 8.3, [("A", "a.ome.tif"), ("B", "b.tif")])
    out = tmp / "c2_out"
    p = run_make(case, out)
    assert p.returncode == 0, p.stdout + p.stderr
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    info = json.loads((out / "figure_info.json").read_text(encoding="utf-8"))
    report = json.loads((out / "figure_report.json").read_text(encoding="utf-8"))
    assert result["status"] == "ok", result["issues"]
    assert report["config"]["n_columns"] == 1
    assert_common_contract(out, info, report, result, False, 2, 1, 2)
    v = run_validate(case, out)
    assert v.returncode == 0, v.stdout + v.stderr


def contract_four_bands(tmp):
    """4 samples x 4 channels covering all merge bands, mixed units/bits/orders."""
    case = tmp / "c3"
    case.mkdir()
    spec = [("DAPI", 405.0, "#0000ff"), ("GFP", 525.0, "#00ff00"),
            ("RFP", 610.0, "#ff00ff"), ("Cy5", 670.0, "#ffffff")]
    units = [("nm", 12), ("µm", 16), ("&#181;m", 12), ("um", 16)]
    for si in range(4):
        unit, bits = units[si]
        px = [0.065, 0.108, 0.2, 0.5][si]
        order = [spec[(si + j) % 4] for j in range(4)]  # rotated page order
        if si % 2 == 0:
            add_sample(case, f"s{si}.ome.tif", order, px, unit=unit, bits=bits,
                       mode="ome", seed=10 + si, size=(64, 84))
        else:
            add_sample(case, f"s{si}.tif", order, px, unit=unit, bits=bits,
                       mode="json", seed=10 + si, size=(64, 84))
    entries = [(f"Sample {i + 1}", f"s{i}.ome.tif" if i % 2 == 0 else f"s{i}.tif")
               for i in range(4)]
    write_figure_json(case, 17.1, entries)
    out = tmp / "c3_out"
    p = run_make(case, out)
    assert p.returncode == 0, p.stdout + p.stderr
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    info = json.loads((out / "figure_info.json").read_text(encoding="utf-8"))
    report = json.loads((out / "figure_report.json").read_text(encoding="utf-8"))
    assert result["status"] == "ok", result["issues"]
    assert [c["name"] for c in report["columns"]] == ["DAPI", "GFP", "RFP", "Cy5"]
    assert [c["band"] for c in report["columns"]] == [
        "blue", "green", "magenta", "gray-white"]
    assert [c["band_rgb"] for c in report["columns"]] == [
        [0.0, 0.0, 1.0], [0.0, 1.0, 0.0], [1.0, 0.0, 1.0], [1.0, 1.0, 1.0]]
    assert_common_contract(out, info, report, result, True, 4, 4, 4)
    v = run_validate(case, out)
    assert v.returncode == 0, v.stdout + v.stderr


def contract_with_case_contract(tmp):
    """output_contract self-check with one mapped artifact key and one unknown key."""
    case = tmp / "c4"
    case.mkdir()
    chans = [("DAPI", 461.0, "#0000ff"), ("GFP", 509.0, "#00ff00")]
    add_sample(case, "ctrl.ome.tif", chans, 0.15, unit="&#181;m", bits=12, mode="ome", seed=21)
    write_figure_json(case, 17.1, [("Control", "ctrl.ome.tif")])
    (case / "case.json").write_text(json.dumps({
        "case_id": "SYNTHETIC-CONTRACT-004",
        "challenge_id": "challenge-b4718418",
        "note": "SYNTHETIC EXAMPLE - NOT A FORMAL CASE ANSWER",
        "output_contract": {
            "case_id": "string",
            "status": "string",
            "summary": "string",
            "figure_svg": "editable svg",
            "figure_pdf": "pdf",
            "figure_png": "300 dpi png",
            "figure_info": "figure_info.json",
            "figure_report": "report json",
            "unmapped_extra": "no counterpart in this package",
        },
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    out = tmp / "c4_out"
    p = run_make(case, out)
    assert p.returncode == 0, p.stdout + p.stderr
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert result["case_id"] == "SYNTHETIC-CONTRACT-004"
    assert result["output_contract"]["unmapped_extra"] == "no counterpart in this package"
    comp = result["contract_compliance"]
    sc = result["contract_selfcheck"]
    assert "unmapped_extra" in comp["unmapped"], comp
    assert result.get("unmapped_extra") is None
    assert sc["all_resolved"] is True and sc["present"] is True, sc
    assert any(e["key"] == "figure_svg" and e["status"] == "filled" for e in sc["keys"])
    v = run_validate(case, out)
    assert v.returncode == 0, v.stdout + v.stderr


def contract_missing_pixel_size(tmp):
    """Honest degradation: no pixel size -> no scale bars, partial, validator ok."""
    case = tmp / "c5"
    case.mkdir()
    chans = [("GFP", 509.0, "#00ff00"), ("RFP", 610.0, "#ff00ff")]
    add_sample(case, "ctrl.tif", chans, 0.2, unit="µm", bits=12, mode="json",
               seed=31, omit_pixel=True)
    write_figure_json(case, 8.3, [("Control", "ctrl.tif")])
    out = tmp / "c5_out"
    p = run_make(case, out)
    assert p.returncode == 0, p.stdout + p.stderr
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    info = json.loads((out / "figure_info.json").read_text(encoding="utf-8"))
    report = json.loads((out / "figure_report.json").read_text(encoding="utf-8"))
    assert result["status"] == "partial", result["status"]
    assert info["samples"][0]["pixel_size_um"] is None
    assert report["scale_bars"] == []
    assert any("pixel_size" in m for m in result["missing"]), result["missing"]
    doc = fk.SVGDocument(out / "figure.svg")
    ids = [el.get("id") for el in doc.root.iter() if el.get("id")]
    assert not any(g.startswith("scalebar-") or g.startswith("scalelabel-") for g in ids)
    v = run_validate(case, out)
    assert v.returncode == 0, v.stdout + v.stderr


def contract_missing_channel_and_default_bits(tmp):
    """One sample lacks a channel; default bit depth 16; partial + placeholder."""
    case = tmp / "c6"
    case.mkdir()
    full = [("DAPI", 461.0, "#0000ff"), ("GFP", 509.0, "#00ff00"),
            ("RFP", 610.0, "#ff00ff")]
    add_sample(case, "a.ome.tif", full, 0.2, unit="µm", bits=12, mode="ome",
               seed=41, omit_bits=False)
    add_sample(case, "b.tif", full[:2], 0.2, unit="µm", bits=16, mode="json",
               seed=42, omit_bits=True)
    write_figure_json(case, 17.1, [("A", "a.ome.tif"), ("B", "b.tif")])
    out = tmp / "c6_out"
    p = run_make(case, out)
    assert p.returncode == 0, p.stdout + p.stderr
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    info = json.loads((out / "figure_info.json").read_text(encoding="utf-8"))
    report = json.loads((out / "figure_report.json").read_text(encoding="utf-8"))
    assert result["status"] == "partial", result["status"]
    assert info["samples"][1]["bit_depth"] == 16  # default when omitted
    assert len(info["samples"][1]["channels"]) == 3  # shared column schema
    assert any("channel_missing_in_sample" in x for x in result["issues"]), result["issues"]
    v = run_validate(case, out)
    assert v.returncode == 0, v.stdout + v.stderr


def main():
    tmp = Path(tempfile.mkdtemp(prefix="s03-selftest-"))
    try:
        # ---------------- legacy run.py self-test -------------------------
        for name in ("case.json", "metadata.json"):
            shutil.copy(PKG / "examples" / name, tmp / name)
        make_stack(tmp / "stack.tif")
        out = tmp / "out"
        p = run([sys.executable, "-B", str(HERE / "run.py"), "--input", str(tmp / "case.json"),
                 "--out", str(out)])
        assert p.returncode == 0, p.stdout + p.stderr
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        report = json.loads((out / "panel_report.json").read_text(encoding="utf-8"))
        assert result["status"] == "ok", result
        assert len(report["channels"]) == 3, report["channels"]
        assert len(report["panels"]) == 1
        assert len(report["scale_bars"]) == 1
        assert abs(report["scale_bars"][0]["pixels"] - 5 / 0.2) < 1e-6
        assert report["panels"][0]["width_px"] == 96
        doc = fk.SVGDocument(out / "figure.svg")
        text = " ".join(t["text"] for t in doc.texts())
        assert "(a)" in text and "µm" in text, text
        assert any(fk.local_name(e.tag) == "image" for e in doc.root.iter())
        pi = fk.png_info(out / "figure.png")
        assert abs(pi["width"] - 120 / 25.4 * 300) <= 2, pi
        v = run([sys.executable, "-B", str(HERE / "validate.py"), "--input", str(tmp / "case.json"),
                 "--result", str(out / "result.json"), "--report", str(out / "validation.json")])
        assert v.returncode == 0, v.stdout + v.stderr
        assert "contract_selfcheck" in result, "contract_selfcheck missing"

        # two-panel directory
        pdir = tmp / "panels"
        pdir.mkdir()
        make_stack(pdir / "p1.tif")
        make_stack(pdir / "p2.tif")
        out2 = tmp / "out2"
        p2 = run([sys.executable, "-B", str(HERE / "run.py"), str(pdir),
                  str(tmp / "metadata.json"), str(out2)])
        assert p2.returncode == 0, p2.stdout + p2.stderr
        rep2 = json.loads((out2 / "panel_report.json").read_text(encoding="utf-8"))
        assert len(rep2["panels"]) == 2 and len(rep2["scale_bars"]) == 2
        assert [x["label"] for x in rep2["panels"]] == ["(a)", "(b)"]

        # invalid LUT: fall back to greyscale and report, do not silently keep a bad colour
        bad = json.loads((tmp / "metadata.json").read_text(encoding="utf-8"))
        bad["channels"][0]["color"] = "not-a-colour"
        (tmp / "bad_meta.json").write_text(json.dumps(bad), encoding="utf-8")
        out3 = tmp / "out3"
        p3 = run([sys.executable, "-B", str(HERE / "run.py"), str(tmp / "stack.tif"),
                  str(tmp / "bad_meta.json"), str(out3)])
        assert p3.returncode == 0, p3.stdout + p3.stderr
        r3 = json.loads((out3 / "result.json").read_text(encoding="utf-8"))
        rep3 = json.loads((out3 / "panel_report.json").read_text(encoding="utf-8"))
        assert r3["status"] == "partial", r3["status"]
        assert rep3["invalid_luts"] and rep3["channels"][0]["color"] == "#ffffff"
        assert r3["issues"] and not r3["uncertainty"], (r3["issues"], r3["uncertainty"])

        # no pixel size: no scale bar may be drawn
        nom = json.loads((tmp / "metadata.json").read_text(encoding="utf-8"))
        nom.pop("pixel_size_um", None)
        nom.pop("scale_bar_um", None)
        (tmp / "nom_meta.json").write_text(json.dumps(nom), encoding="utf-8")
        out4 = tmp / "out4"
        p4 = run([sys.executable, "-B", str(HERE / "run.py"), str(tmp / "stack.tif"),
                  str(tmp / "nom_meta.json"), str(out4)])
        assert p4.returncode == 0, p4.stdout + p4.stderr
        r4 = json.loads((out4 / "result.json").read_text(encoding="utf-8"))
        rep4 = json.loads((out4 / "panel_report.json").read_text(encoding="utf-8"))
        assert r4["status"] == "partial" and rep4["scale_bars"] == []
        assert any("scale bar" in u for u in r4["uncertainty"])
        assert r4["issues"] == []

        # ---------------- make_figure.py contract self-tests --------------
        contract_basic(tmp)
        contract_single_channel(tmp)
        contract_four_bands(tmp)
        contract_with_case_contract(tmp)
        contract_missing_pixel_size(tmp)
        contract_missing_channel_and_default_bits(tmp)

        # example generator must produce a case that passes the full contract
        ex_case = tmp / "example_case"
        pgen = run([sys.executable, "-X", "utf8", "-B",
                    str(PKG / "examples" / "make_synthetic_case.py"), str(ex_case)])
        assert pgen.returncode == 0, pgen.stdout + pgen.stderr
        ex_out = tmp / "example_out"
        pex = run_make(ex_case, ex_out)
        assert pex.returncode == 0, pex.stdout + pex.stderr
        vex = run_validate(ex_case, ex_out)
        assert vex.returncode == 0, vex.stdout + vex.stderr

        print("SELF-TEST PASS")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
