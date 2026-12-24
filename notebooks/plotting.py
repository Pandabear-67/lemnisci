"""Shared chart style for the notebooks."""

import matplotlib.pyplot as plt

INK, MUTED, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
PALE = "#b6d5f8"

plt.rcParams.update({
    "figure.facecolor": "white", "axes.facecolor": "white", "figure.dpi": 110,
    "font.family": "sans-serif", "font.sans-serif": ["Segoe UI", "Arial", "DejaVu Sans"],
    "axes.edgecolor": AXIS, "axes.labelcolor": MUTED, "axes.titlecolor": INK,
    "axes.titlesize": 11, "axes.titleweight": "bold", "axes.titlelocation": "left",
    "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
    "axes.axisbelow": True, "xtick.color": MUTED, "ytick.color": INK,
    "xtick.labelsize": 9, "ytick.labelsize": 9, "ytick.left": False, "xtick.bottom": False,
    "legend.frameon": False,
})


def bars(ax, names, values, title="", highlight=None, fmt="{:.2f}", limit=None):
    """Horizontal bars, first name on top, value at the tip."""
    colors = [BLUE if highlight in (None, n) else PALE for n in names]
    ax.barh(range(len(names)), values, height=0.6, color=colors)
    ax.set_yticks(range(len(names)), names)
    ax.invert_yaxis()
    limit = limit or max(values) * 1.15
    for i, value in enumerate(values):
        ax.text(max(value, 0) + limit * 0.015, i, fmt.format(value), va="center", color=INK, fontsize=9)
    ax.set_xlim(0, limit)
    ax.xaxis.grid(True, color=GRID, linewidth=0.8)
    ax.spines["left"].set_visible(True)
    ax.set_title(title)


def dots(ax, names, series, title="", limits=(0, 1.02)):
    """One row per name, one dot per series, joined to show the gap between them."""
    rows = range(len(names))
    spans = list(zip(*[values for values, _ in series.values()]))
    ax.hlines(rows, [min(s) for s in spans], [max(s) for s in spans], color=AXIS, linewidth=2, zorder=1)
    for label, (values, color) in series.items():
        ax.scatter(values, rows, s=75, color=color, edgecolor="white", linewidth=1.5, label=label, zorder=2)
    ax.set_yticks(rows, names)
    ax.invert_yaxis()
    ax.set_xlim(*limits)
    ax.xaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_title(title)
