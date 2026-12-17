"""Slide-ready evaluation charts. Every chart is labelled SIMULATED PLAYERS.

Reads ai/models/eval_neural.json (written by  python -m ai.eval_neural) and
writes PNGs plus a summary table to docs/eval/.

Run:  python -m ai.slide_charts      (from tempo/; needs only matplotlib)
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

TEMPO = Path(__file__).resolve().parent.parent
RESULTS = Path(__file__).resolve().parent / "models" / "eval_neural.json"
OUT = TEMPO / "docs" / "eval"
RED, GREY, PINK, DARK = "#e4002b", "#9a9a9a", "#f2a0ae", "#333333"
FOOT = "Simulated players, not real people. 30 waves each; a wave is in flow if the player survived and lost 20-70% of health."


def _style(ax):
    ax.spines[["top", "right"]].set_visible(False)
    ax.tick_params(labelsize=11)


def _footer(fig):
    fig.text(0.01, 0.01, FOOT, fontsize=8.5, color="#666")


def headline(r: dict) -> Path:
    """Slide: fixed level 3 vs the adaptive engine, for the plan's three simulated players."""
    names = list(r["plan_players"])
    x = np.arange(len(names))
    w = 0.36
    fig, ax = plt.subplots(figsize=(10, 5.6))
    fixed = [r["plan_players"][n]["fixed"] * 100 for n in names]
    adapt = [r["plan_players"][n]["neural"] * 100 for n in names]
    b1 = ax.bar(x - w / 2, fixed, w, color=GREY, label="Fixed level 3")
    b2 = ax.bar(x + w / 2, adapt, w, color=RED, label="Adaptive engine")
    ax.bar_label(b1, fmt="%.0f%%", fontsize=12)
    ax.bar_label(b2, fmt="%.0f%%", fontsize=12, fontweight="bold")
    ax.set_xticks(x, [f"{n.capitalize()}\n(simulated player)" for n in names], fontsize=12)
    ax.set_ylabel("Waves in flow (%)", fontsize=12)
    ax.set_ylim(0, 100)
    ax.legend(frameon=False, fontsize=11, loc="upper left")
    ax.set_title("Simulated players: waves in flow, fixed vs adaptive", fontsize=15, fontweight="bold", loc="left")
    _style(ax)
    _footer(fig)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    p = OUT / "1_headline_fixed_vs_adaptive.png"
    fig.savefig(p, dpi=170)
    plt.close(fig)
    return p


def levels_over_time(r: dict) -> Path:
    """Slide: the level the engine picks for each simulated player, wave by wave."""
    fig, ax = plt.subplots(figsize=(10, 5.6))
    colors = {"novice": "#1f77b4", "average": "#2ca02c", "expert": "#9467bd"}
    for n, lv in r["plan_levels"].items():
        y = lv["neural"]
        ax.plot(np.arange(1, len(y) + 1), y, lw=2.5, color=colors[n], label=f"{n.capitalize()} (simulated)")
    ax.axhline(3, ls="--", color=GREY, lw=1.5, label="Fixed level 3")
    ax.set_xlabel("Wave", fontsize=12)
    ax.set_ylabel("Mean difficulty level", fontsize=12)
    ax.set_ylim(0.8, 5.2)
    ax.set_yticks([1, 2, 3, 4, 5])
    ax.legend(frameon=False, fontsize=11, ncol=2, loc="upper left")
    ax.set_title("Simulated players: the engine finds each player's level", fontsize=15, fontweight="bold", loc="left")
    _style(ax)
    _footer(fig)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    p = OUT / "2_level_over_time.png"
    fig.savefig(p, dpi=170)
    plt.close(fig)
    return p


def generalisation(r: dict) -> Path:
    """Slide: any playstyle. All policies on 20,000 unseen and 20,000 out-of-range simulated playstyles."""
    groups = {"Unseen playstyles\n(simulated, 20,000)": r["unseen"],
              "Outside training range\n(simulated, 20,000)": r["out_of_range"]}
    pol = [("fixed", "Fixed level 3", GREY), ("plain", "Plain Thompson sampling", PINK),
           ("tuned", "Tuned bandit", "#e98a9b"), ("neural", "Adaptive engine (neural-guided)", RED),
           ("oracle", "Oracle (upper bound)", DARK)]
    x = np.arange(len(groups))
    w = 0.16
    fig, ax = plt.subplots(figsize=(10, 5.6))
    for j, (k, label, c) in enumerate(pol):
        bars = ax.bar(x + (j - 2) * w, [g[k] * 100 for g in groups.values()], w, color=c, label=label)
        ax.bar_label(bars, fmt="%.0f", fontsize=10)
    ax.set_xticks(x, list(groups), fontsize=12)
    ax.set_ylabel("Waves in flow (%)", fontsize=12)
    ax.set_ylim(0, 80)
    ax.legend(frameon=False, fontsize=10, ncol=2, loc="upper right")
    ax.set_title("Simulated players: works across playstyles", fontsize=15, fontweight="bold", loc="left")
    _style(ax)
    _footer(fig)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    p = OUT / "3_any_playstyle.png"
    fig.savefig(p, dpi=170)
    plt.close(fig)
    return p


def summary_md(r: dict) -> Path:
    pct = lambda v: f"{v * 100:.0f}%"
    rows = ["| Simulated player | Fixed level 3 | Adaptive engine |", "|---|---|---|"]
    rows += [f"| {n.capitalize()} | {pct(v['fixed'])} | {pct(v['neural'])} |" for n, v in r["plan_players"].items()]
    rows2 = ["| Simulated players | Fixed 3 | Plain Thompson | Tuned bandit | Adaptive engine | Oracle |",
             "|---|---|---|---|---|---|"]
    for label, k in (("20,000 unseen playstyles", "unseen"), ("20,000 outside training range", "out_of_range")):
        g = r[k]
        rows2.append(f"| {label} | {pct(g['fixed'])} | {pct(g['plain'])} | {pct(g['tuned'])} | "
                     f"{pct(g['neural'])} | {pct(g['oracle'])} |")
    text = f"""# Simulated-player evaluation

**All players here are simulated, not real people.** Each plays 30 waves. A wave is in flow if the player survived and lost 20-70% of their health. The band is our own choice, not a value from the literature.

## Plan players (novice, average, expert), fixed level 3 vs the adaptive engine

{chr(10).join(rows)}

{r['waves']} waves each, averaged over 2,000 simulated players per type. The skill and growth model are from the team plan.

## Any playstyle

{chr(10).join(rows2)}

- **Adaptive engine:** Thompson sampling, with a GRU player model's prediction used as the prior.
- **Oracle:** knows each simulated player's true flow chance, so it is an upper bound and not a usable policy.
- **Outside training range:** every player trait range is stretched 35% beyond what the model trained on.
- **Telemetry:** distorted per player, with some stats missing, as real game telemetry will be.
- **Win rate:** the adaptive engine beats the tuned bandit for {r['neural_beats_tuned_share_of_unseen_players'] * 100:.0f}% of unseen players.

## Honest notes

- Fixed level 3 suits the average simulated player by construction, and it ignores the "two deaths force the level down" rule. That is why it edges ahead for that one player type.
- Real players will differ from the simulator. `ai/finetune.py` retrains on real stored waves and keeps the update only if it predicts held-out real players better.

Charts: `1_headline_fixed_vs_adaptive.png`, `2_level_over_time.png`, `3_any_playstyle.png`.
Regenerate: `python -m ai.eval_neural` (GPU), then `python -m ai.slide_charts`.
"""
    p = OUT / "README.md"
    kept = ""   # hand-written sections below the marker (benchmark, real data) survive a rerun
    if p.exists() and KEEP_MARKER in p.read_text():
        kept = p.read_text().split(KEEP_MARKER, 1)[1]
    p.write_text(text + "\n" + KEEP_MARKER + kept)
    return p


KEEP_MARKER = "<!-- end of generated section: slide_charts.py keeps everything below this line -->"


def make_all() -> list[Path]:
    r = json.loads(RESULTS.read_text())
    OUT.mkdir(parents=True, exist_ok=True)
    return [headline(r), levels_over_time(r), generalisation(r), summary_md(r)]


if __name__ == "__main__":
    for p in make_all():
        print("saved", p)
