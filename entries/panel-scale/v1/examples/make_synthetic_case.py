#!/usr/bin/env python3
"""Create a synthetic challenge-contract example for panel-scale.

Usage:
    python -X utf8 examples/make_synthetic_case.py [output_dir]

The generated directory contains only text metadata plus binary TIFFs created
at run time (binary fixtures are not stored in the package):

  figure.json     width_cm + two ordered samples
  ctrl.ome.tif    multi-page 16-bit TIFF with OME-XML in tag 270
  sirna.tif       plain multi-page TIFF, pages in a different order
  sirna.json      same-name JSON sidecar (lower-case keys, nm/µm mix)

SYNTHETIC EXAMPLE - NOT A FORMAL CASE ANSWER.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

CHANNELS = (
    ("DAPI", 461.0, "#0000ff"),
    ("GFP", 509.0, "#00ff00"),
    ("RFP", 610.0, "#ff00ff"),
)
SIZE_H, SIZE_W = 96, 120


def _patterns():
    """Deterministic, asymmetric synthetic microscopy-like fields."""
    yy, xx = np.mgrid[0:SIZE_H, 0:SIZE_W]
    dapi = np.zeros((SIZE_H, SIZE_W), float)
    for cy, cx, s, a in ((24, 30, 6, 1.0), (52, 78, 8, 0.8), (36, 100, 5, 0.6),
                         (72, 22, 4, 0.45)):
        dapi += a * np.exp(-(((yy - cy) ** 2 + (xx - cx) ** 2) / (2 * s * s)))
    gfp = 0.25 * np.exp(-(((yy - 42) ** 2 / (2 * 24 ** 2)) +
                          ((xx - 62) ** 2 / (2 * 42 ** 2)))) + 0.08
    gfp += 0.4 * np.exp(-(((yy - 70) ** 2 + (xx - 96) ** 2) / (2 * 7 ** 2)))
    rfp = np.zeros((SIZE_H, SIZE_W), float)
    for cy, cx in ((28, 54), (48, 88), (66, 40), (22, 84), (76, 104), (58, 12)):
        rfp += np.exp(-(((yy - cy) ** 2 + (xx - cx) ** 2) / (2 * 2.4 ** 2)))
    return {"DAPI": dapi, "GFP": gfp, "RFP": rfp}


def _to_bits(arr, bit_depth=12):
    peak = float(arr.max()) or 1.0
    maxv = (1 << bit_depth) - 1
    return np.clip(arr / peak * maxv, 0, maxv).astype(np.uint16)


def _pages(patterns, order):
    return [Image.fromarray(_to_bits(patterns[name])) for name in order]


def _ome_xml(channels, pixel_size, unit="µm", bit_depth=12):
    ch_xml = "\n".join(
        f'        <Channel ID="Channel:0:{i}" Name="{name}" '
        f'EmissionWavelength="{wl:g}" Color="{int(col.lstrip("#"), 16)}"/>'
        for i, (name, wl, col) in enumerate(channels))
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<OME xmlns="http://www.openmicroscopy.org/Schemas/OME/2016-06">\n'
        '  <Image ID="Image:0" Name="synthetic">\n'
        '    <Pixels ID="Pixels:0" DimensionOrder="XYCZT" Type="uint16" '
        f'SizeX="{SIZE_W}" SizeY="{SIZE_H}" SizeC="{len(channels)}" SizeZ="1" SizeT="1" '
        f'PhysicalSizeX="{pixel_size:g}" PhysicalSizeXUnit="{unit}" '
        f'PhysicalSizeY="{pixel_size:g}" PhysicalSizeYUnit="{unit}" '
        f'SignificantBits="{bit_depth}">\n'
        f'{ch_xml}\n'
        '    </Pixels>\n'
        '  </Image>\n'
        '</OME>'
    )


def _save_multipage(pages, path, description=None):
    kwargs = {"save_all": True, "append_images": pages[1:], "compression": "tiff_lzw"}
    if description is not None:
        kwargs["tiffinfo"] = {270: description}
    pages[0].save(path, **kwargs)


def make_case(out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    patterns = _patterns()

    # Sample 1: OME-TIFF, pages DAPI/GFP/RFP, 108 nm/px, 12-bit.
    ctrl_order = ["DAPI", "GFP", "RFP"]
    _save_multipage(_pages(patterns, ctrl_order), out / "ctrl.ome.tif",
                    description=_ome_xml(CHANNELS, 108, unit="nm", bit_depth=12))

    # Sample 2: plain TIFF with shuffled pages + same-name JSON sidecar.
    sirna_order = ["RFP", "DAPI", "GFP"]
    _save_multipage(_pages(patterns, sirna_order), out / "sirna.tif")
    sidecar = {
        "physicalSizeX": 0.2,
        "physicalSizeXUnit": "\u00b5m",
        "significantBits": 12,
        "channels": [
            {"name": name, "emissionWavelength": wl, "color": col}
            for name, wl, col in sorted(CHANNELS, key=lambda c: sirna_order.index(c[0]))
        ],
    }
    (out / "sirna.json").write_text(
        json.dumps(sidecar, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    figure = {
        "width_cm": 17.1,
        "samples": [
            {"name": "Control", "file": "ctrl.ome.tif"},
            {"name": "siRNA", "file": "sirna.tif"},
        ],
        "note": "SYNTHETIC EXAMPLE - NOT A FORMAL CASE ANSWER",
    }
    (out / "figure.json").write_text(
        json.dumps(figure, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("wrote synthetic case to", out)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    default = Path(__file__).resolve().parent / "synthetic_case"
    target = argv[0] if argv else default
    make_case(target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
