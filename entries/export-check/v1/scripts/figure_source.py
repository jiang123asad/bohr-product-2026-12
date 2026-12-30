#!/usr/bin/env python3
"""A complete synthetic figure used by the S06 exporter self-test.

The function is deliberately ordinary: mixed text, two data series, a raster
inset and a panel label.  It exercises the exporter's font, colour, DPI and
raster checks without depending on any external data.
"""
from __future__ import annotations

import numpy as np


def make_figure(width_mm=160.0, height_mm=105.0, dpi=300):
    import matplotlib
    matplotlib.use("Agg")
    matplotlib.rcParams["svg.fonttype"] = "none"
    matplotlib.rcParams["pdf.fonttype"] = 42
    matplotlib.rcParams["ps.fonttype"] = 3
    matplotlib.rcParams["font.family"] = "DejaVu Sans"
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(width_mm / 25.4, height_mm / 25.4), dpi=dpi)
    x = np.linspace(0, 10, 101)
    ax.plot(x, 3.0 + 0.8 * np.sin(x), color="#1f77b4", lw=1.6, label="signal A")
    ax.plot(x, 2.4 + 0.5 * np.cos(0.8 * x), color="#d62728", lw=1.3, ls="--", label="signal B")
    ax.set_xlabel("Time (s)", fontsize=9)
    ax.set_ylabel("Amplitude (a.u.)", fontsize=9)
    ax.set_title("Synthetic standards figure", fontsize=10)
    ax.tick_params(labelsize=8)
    ax.legend(fontsize=7, frameon=False)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.text(0.01, 1.02, "(a)", transform=ax.transAxes, fontsize=10, fontweight="bold",
            va="bottom")
    # small raster inset: exercises image DPI and colour-space checks
    yy, xx = np.mgrid[0:480, 0:640]
    inset = np.sin(xx / 60.0) * np.cos(yy / 45.0)
    axin = ax.inset_axes([0.62, 0.60, 0.34, 0.30])
    axin.imshow(inset, cmap="viridis", interpolation="nearest")
    axin.set_xticks([])
    axin.set_yticks([])
    for s in axin.spines.values():
        s.set_visible(False)
    fig.tight_layout(pad=0.5)
    return fig


if __name__ == "__main__":
    make_figure().savefig("synthetic_standards.png", dpi=300)
