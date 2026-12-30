#!/usr/bin/env python3
"""Create the synthetic raster plot + ground truth used by examples/case.json
and examples/meta.json.

Binary fixtures are not stored in the package; run this once in a copy of the
examples folder before the example.
"""
import csv
from pathlib import Path

from PIL import Image, ImageDraw


def main():
    here = Path(__file__).resolve().parent
    w, h = 600, 400
    box = (80, 40, 560, 340)
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)

    def px(x):
        return box[0] + (x / 10) * (box[2] - box[0])

    def py(y):
        return box[3] - (y / 100) * (box[3] - box[1])

    d.rectangle(box, outline="black", width=2)
    for x, hgt in [(1, 20), (3, 35), (5, 50), (7, 40), (9, 65)]:
        d.rectangle([px(x) - 16, py(hgt), px(x) + 16, box[3]], fill=(255, 127, 14))
    for x in (0.5, 2.5, 4.5, 6.5, 8.5):
        y = 10 + 2 * x
        d.ellipse([px(x) - 4, py(y) - 4, px(x) + 4, py(y) + 4], fill=(44, 160, 44))
    last = None
    for i in range(101):
        x = i / 10
        cur = (px(x), py(70 + 2 * x))
        if last is not None:
            d.line([last, cur], fill=(31, 119, 180), width=3)
        last = cur
    im.save(here / "plot.png")
    with (here / "line_truth.csv").open("w", newline="", encoding="utf-8") as fh:
        wr = csv.writer(fh)
        wr.writerow(["x", "y"])
        for i in range(101):
            wr.writerow([i / 10, 70 + 2 * (i / 10)])
    print("wrote", here / "plot.png", "and line_truth.csv")


if __name__ == "__main__":
    main()
