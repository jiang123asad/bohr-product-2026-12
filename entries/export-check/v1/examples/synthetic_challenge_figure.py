#!/usr/bin/env python3
"""Synthetic figure used to exercise export_artwork.py and its self-test.

It deliberately contains the properties the challenge cares about:
semi-transparent lines/scatter/image, sub-0.5 pt strokes, an RGBA raster inset,
error bars, a legend frame, Greek/math symbols and a rotated y label.

SYNTHETIC EXAMPLE - NOT A FORMAL CASE ANSWER.
"""
from __future__ import annotations

import numpy as np


def make_figure():
    import matplotlib
    matplotlib.use("Agg")
    matplotlib.rcParams["font.family"] = "DejaVu Sans"
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(7.0, 4.2), dpi=120)
    x = np.linspace(0.0, 10.0, 80)
    y1 = 2.8 + 0.9 * np.sin(x * 0.7) + 0.12 * np.cos(x * 3.1)
    y2 = 1.9 + 0.5 * np.cos(x * 0.9)

    # Semi-transparent series (alpha must be composited over white when
    # transparency is not allowed) and deliberately thin lines.
    ax.plot(x, y1, color="#1f77b4", lw=0.18, alpha=0.55, label="signal A")
    ax.plot(x, y2, color="#d62728", lw=0.25, ls="--", alpha=0.65, label=r"signal B ($\beta$)")
    ax.errorbar(x[::8], y1[::8] + 0.15, yerr=0.16, fmt="o", ms=3.0,
                color="#1f77b4", ecolor="#1f77b4", elinewidth=0.22, capsize=2.0,
                capthick=0.22, alpha=0.7, label="mean ± s.d.")
    ax.scatter(x[::6], y2[::6] - 0.3, s=10, color="#2ca02c", alpha=0.35, zorder=3)

    # Bars with thin edges and an RGBA raster inset.
    ax.bar([1.0, 2.0, 3.0], [0.45, 0.65, 0.55], width=0.35, bottom=0.15,
           color="#ff7f0e", edgecolor="#333333", linewidth=0.2, alpha=0.5)
    yy, xx = np.mgrid[0:240, 0:320]
    rgba = np.zeros((240, 320, 4), dtype=np.uint8)
    rgba[..., 0] = (127 + 120 * np.sin(xx / 23.0)).clip(0, 255)
    rgba[..., 1] = (127 + 100 * np.cos(yy / 31.0)).clip(0, 255)
    rgba[..., 2] = 180
    rgba[..., 3] = (40 + 200 * (xx / 319.0)).clip(0, 255).astype(np.uint8)
    ax.imshow(rgba, extent=(6.2, 9.6, 2.6, 3.8), interpolation="nearest", zorder=2)
    ax.text(6.25, 2.45, "inset with α channel", fontsize=7)

    ax.set_xlim(0, 10)
    ax.set_ylim(0, 4.2)
    ax.set_xlabel("Time (s)", fontsize=10)
    ax.set_ylabel(r"Amplitude $A(\omega)$ (a.u.)", fontsize=10)
    ax.set_title("Synthetic check: μ = 0.5 ± 0.1, θ = 30°", fontsize=11)
    ax.tick_params(labelsize=8.5, width=0.3, length=3)
    ax.grid(True, lw=0.3, alpha=0.4)
    ax.legend(fontsize=7.5, loc="upper right", frameon=True, framealpha=0.6,
              edgecolor="#666666")
    leg = ax.get_legend()
    if leg is not None and leg.get_frame() is not None:
        leg.get_frame().set_linewidth(0.2)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_linewidth(0.35)
    ax.text(0.008, 1.02, "(a)", transform=ax.transAxes, fontsize=11,
            fontweight="bold", va="bottom")
    fig.tight_layout(pad=0.4)
    return fig


if __name__ == "__main__":
    make_figure().savefig("synthetic_challenge_preview.png", dpi=200)
