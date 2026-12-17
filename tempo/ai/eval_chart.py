"""Evaluation chart for the slides:  python -m ai.eval_chart  (from tempo/).

Writes ai/eval.png. Simulated players only, and the figure says so.
"""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from ai.sim import run_eval  # noqa: E402

OUT = Path(__file__).with_name("eval.png")
TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"
COLORS = {"hybrid": "#257de0", "elo": "#f47230", "ts": "#00b894", "static": "#9c9c9c"}
LABELS = {"hybrid": "Hybrid (shipped)", "elo": "Skill model only", "ts": "Bandit only", "static": "Fixed tier 3"}
ORDER = ["hybrid", "elo", "ts", "static"]


def _style(ax):
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(TEXT2)
    ax.tick_params(colors=TEXT2, length=0)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def make_chart(path: Path = OUT) -> Path:
    r = run_eval()
    players = r["players"]
    fig = plt.figure(figsize=(12, 7.5), dpi=200)
    gs = fig.add_gridspec(2, 3, height_ratios=[1.15, 1], hspace=0.55, wspace=0.18)

    ax = fig.add_subplot(gs[0, :])
    _style(ax)
    x = np.arange(len(players))
    w = 0.19
    for i, pol in enumerate(ORDER):
        vals = [r["flow_rate"][pol][p] for p in players]
        xs = x + (i - 1.5) * (w + 0.015)
        ax.bar(xs, vals, w, color=COLORS[pol], label=LABELS[pol], edgecolor="white", linewidth=1)
        if pol in ("hybrid", "static"):
            for xi, v in zip(xs, vals):
                ax.text(xi, v + 0.015, f"{v:.0%}", ha="center", va="bottom", fontsize=9, color=TEXT)
    ax.set_xticks(x, [p.capitalize() for p in players], color=TEXT, fontsize=11)
    ax.set_ylim(0, 1)
    ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    ax.set_ylabel("Segments in flow", color=TEXT2)
    ax.legend(frameon=False, ncol=4, loc="upper center", bbox_to_anchor=(0.5, 1.13), fontsize=10)
    ax.set_title(f"Share of segments in flow, simulated players ({r['segments']} segments, {r['seeds']} seeds)",
                 color=TEXT, fontsize=13, loc="left", pad=34)

    for j, p in enumerate(players):
        a = fig.add_subplot(gs[1, j])
        _style(a)
        seg = np.arange(1, r["segments"] + 1)
        a.step(seg, r["oracle_trace"][p], where="post", color=TEXT2, linestyle="--", linewidth=1.5,
               label="Best tier (oracle)")
        a.plot(seg, r["tier_trace"]["hybrid"][p], color=COLORS["hybrid"], linewidth=2, label="Hybrid, mean tier")
        a.set_ylim(0.6, 5.4)
        a.set_yticks([1, 2, 3, 4, 5])
        a.set_title(p.capitalize(), color=TEXT, fontsize=11, loc="left")
        a.set_xlabel("Segment", color=TEXT2)
        if j == 0:
            a.set_ylabel("Difficulty tier", color=TEXT2)
            a.legend(frameon=False, fontsize=9, loc="upper right")
    fig.text(0.01, 0.005, "Simulated players, not real users. Simulator score curve differs from the engine's "
             "skill model on purpose.", color=TEXT2, fontsize=8.5)
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


if __name__ == "__main__":
    print(make_chart())
