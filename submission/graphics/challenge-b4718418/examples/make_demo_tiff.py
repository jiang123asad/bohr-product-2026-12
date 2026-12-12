#!/usr/bin/env python3
"""Create the synthetic multi-page TIFF used by examples/case.json.

Binary fixtures are not stored in the package; run this once before the example.
"""
from pathlib import Path

import numpy as np
from PIL import Image


def main():
    here = Path(__file__).resolve().parent
    h, w = 96, 128
    yy, xx = np.mgrid[0:h, 0:w]
    dapi = np.zeros((h, w), float)
    for cy, cx, s, a in ((30, 35, 7, 1.0), (55, 80, 9, 0.8), (40, 105, 6, 0.6), (70, 25, 5, 0.45)):
        dapi += a * np.exp(-(((yy - cy) ** 2 + (xx - cx) ** 2) / (2 * s * s)))
    gfp = 0.25 * np.exp(-(((yy - 45) ** 2 / (2 * 28 ** 2)) +
                          ((xx - 65) ** 2 / (2 * 48 ** 2)))) + 0.1
    rfp = np.zeros((h, w), float)
    for cy, cx in ((35, 60), (50, 95), (65, 45), (28, 90), (72, 105)):
        rfp += np.exp(-(((yy - cy) ** 2 + (xx - cx) ** 2) / (2 * 2.2 ** 2)))

    def u16(a):
        return np.clip(a / a.max() * 65535, 0, 65535).astype(np.uint16)

    pages = [Image.fromarray(u16(dapi)), Image.fromarray(u16(gfp)), Image.fromarray(u16(rfp))]
    pages[0].save(here / "stack.tif", save_all=True, append_images=pages[1:],
                  compression="tiff_lzw")
    print("wrote", here / "stack.tif")


if __name__ == "__main__":
    main()
