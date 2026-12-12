#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build the synthetic figure fixture for examples/mini_case.json.

The package ships no binary.  This script draws a two-panel schematic with
Pillow at runtime and copies the case into the target directory.

Usage: python build_fixture.py <target_dir>
"""

import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/mini_fig")
    target.mkdir(parents=True, exist_ok=True)
    case = json.loads((HERE / "mini_case.json").read_text(encoding="utf-8"))
    (target / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    (target / "task.md").write_text("SYNTHETIC EXAMPLE - NOT A FORMAL CASE ANSWER\n"
                                    "Describe axes, units, legend, panels and statistics; separate visible from inferred.\n",
                                    encoding="utf-8")
    try:
        from PIL import Image, ImageDraw
    except Exception:
        print("Pillow is required to build the synthetic image fixture.")
        return 1
    W, H = 900, 360
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    # panel A frame
    d.rectangle([60, 40, 420, 300], outline="black", width=2)
    # axes ticks
    for i in range(6):
        x = 60 + i * 72
        d.line([x, 300, x, 306], fill="black", width=1)
    for i in range(5):
        y = 300 - i * 65
        d.line([54, y, 60, y], fill="black", width=1)
    # two synthetic curves
    pts_a = [(60 + i * 4, 250 - int(60 * (i / 90.0))) for i in range(91)]
    pts_b = [(60 + i * 4, 170 + int(30 * ((i / 90.0) ** 2))) for i in range(91)]
    d.line(pts_a, fill=(31, 119, 180), width=3)
    d.line(pts_b, fill=(214, 39, 40), width=3)
    # panel B frame + bars
    d.rectangle([500, 40, 860, 300], outline="black", width=2)
    d.rectangle([540, 180, 590, 300], fill=(127, 127, 127), outline="black")
    d.rectangle([640, 220, 690, 300], fill=(44, 160, 44), outline="black")
    d.line([500, 300, 860, 300], fill="black", width=2)
    im.save(target / "mini_figure.png")
    print("built", target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
