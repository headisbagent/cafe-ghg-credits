"""Shared figure style: colour roles, matplotlib defaults, and save().

Colours are the reference data-viz palette (validated as shipped; slots 1-2
pass every adjacent and all-pairs CVD gate), assigned by role, never by rank.
Figures here use at most two categorical hues plus a de-emphasis gray, so
identity never rests on fine hue distinctions. The surface is white rather
than the palette's off-white because these figures are for print.
"""
import os

import matplotlib as mpl
import matplotlib.pyplot as plt

OUT = "output/figures"

SURFACE = "#ffffff"
INK = "#0b0b0b"          # primary text
INK_2 = "#52514e"        # secondary text
MUTED = "#898781"        # axis labels and ticks
GRID = "#e1e0d9"         # hairline grid
BASELINE = "#c3c2b7"     # axis rules
OTHER = "#c3c2b7"        # de-emphasised fill ("everyone else")

BLUE = "#2a78d6"         # slot 1: Tesla / the estimate the figure is about
ORANGE = "#eb6834"       # slot 2: second series, other-source evidence
BLUE_LIGHT = "#86b6ef"   # sequential step 250: "before" in a dumbbell
BLUE_DARK = "#1c5cab"    # sequential step 550: "after"

FULL = 6.5   # journal text width, inches
HALF = 3.2


def apply():
    mpl.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["Segoe UI", "Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"],
        "font.size": 8.5,
        "axes.titlesize": 9,
        "axes.titleweight": "semibold",
        "axes.titlelocation": "left",
        "axes.labelsize": 8.5,
        "axes.labelcolor": INK_2,
        "axes.edgecolor": BASELINE,
        "axes.linewidth": 0.6,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.facecolor": SURFACE,
        "axes.grid": True,
        "grid.color": GRID,
        "grid.linewidth": 0.6,
        "grid.linestyle": "-",
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "xtick.labelcolor": INK_2,
        "ytick.labelcolor": INK_2,
        "xtick.major.size": 0,
        "ytick.major.size": 0,
        "lines.linewidth": 1.5,
        "lines.markersize": 6,
        "legend.frameon": False,
        "legend.fontsize": 8,
        "figure.facecolor": SURFACE,
        "savefig.facecolor": SURFACE,
        "savefig.dpi": 300,
        "savefig.bbox": "tight",
        "pdf.fonttype": 42,     # embed TrueType: journals reject Type 3
        "ps.fonttype": 42,
    })


def dot(ax, x, y, color, **kw):
    """A >= 8px marker with a surface ring, so it reads where it crosses a line."""
    ax.plot(x, y, "o", color=color, markeredgecolor=SURFACE,
            markeredgewidth=1.2, zorder=4, **kw)


def save(fig, name):
    os.makedirs(OUT, exist_ok=True)
    for ext in ("pdf", "png"):
        fig.savefig(os.path.join(OUT, f"{name}.{ext}"))
    plt.close(fig)
    print(f"  {OUT}/{name}.pdf|png")
