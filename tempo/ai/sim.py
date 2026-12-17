"""Simulated-player evaluation. Owner: P3.

All numbers produced here come from SIMULATED players, not real people.

Player model: skill s (novice 1.5, average 3.0, expert 4.5) grows 0.03 per wave.
For a wave at level d:
  p_survive          = 1 / (1 + exp(-1.5 * (s - d + 0.5)))
  damage_taken_ratio = clip(0.45 + 0.25 * (d - s) + noise(0, 0.1), 0, 1)

Each player runs 30 waves at fixed level 3 and 30 waves with FlowBandit
(starting at level 3). Flow rate = share of waves in flow, averaged over 20 seeds.

Run:  python -m ai.sim   (from tempo/) prints the /api/eval JSON and saves eval.png
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from ai.adaptive import FlowBandit, is_in_flow

SKILLS = {"novice": 1.5, "average": 3.0, "expert": 4.5}
SKILL_GROWTH = 0.03
N_LEVELS = 5
START_LEVEL = 3
FIXED_LEVEL = 3
N_SEEDS = 20
NOTE = "simulated players"

AI_DIR = Path(__file__).resolve().parent
TEMPO = AI_DIR.parent


def play_wave(skill: float, level: int, rng: np.random.Generator) -> tuple[bool, float]:
    p_survive = 1.0 / (1.0 + np.exp(-1.5 * (skill - level + 0.5)))
    survived = bool(rng.random() < p_survive)
    dmg = float(np.clip(0.45 + 0.25 * (level - skill) + rng.normal(0.0, 0.1), 0.0, 1.0))
    return survived, dmg


def run_player(skill: float, waves: int, seed: int, adaptive: bool, plain: bool = False) -> list[dict]:
    """One simulated player's run. Returns a per-wave log.
    plain=True uses textbook Thompson sampling (no sharing, no discount)."""
    rng = np.random.default_rng(seed)
    extra = {"share": 0.0, "discount": 1.0} if plain else {}
    bandit = FlowBandit(n_levels=N_LEVELS, start=START_LEVEL, seed=seed + 10_000, **extra)
    level = START_LEVEL if adaptive else FIXED_LEVEL
    streak = 0
    log = []
    for wave_no in range(1, waves + 1):
        s = skill + SKILL_GROWTH * (wave_no - 1)
        survived, dmg = play_wave(s, level, rng)
        flow = is_in_flow(survived, dmg)
        log.append({"wave_no": wave_no, "level": level, "survived": survived,
                    "damage_taken_ratio": round(dmg, 3), "in_flow": flow})
        if adaptive:
            bandit.update(level, flow, survived, dmg)
            streak = 0 if survived else streak + 1   # same rule as server/app.py
            level = bandit.next_level(level, streak)
    return log


def _flow_rate(log: list[dict]) -> float:
    return sum(w["in_flow"] for w in log) / len(log)


def simulate(waves: int = 30, seed: int = 0, n_seeds: int = N_SEEDS) -> dict:
    """Full results: flow rates plus mean level per wave, for the chart."""
    out = {"static": {}, "plain": {}, "adaptive": {}, "levels": {}}
    for i, (name, skill) in enumerate(SKILLS.items()):
        static, plain, adaptive, levels = [], [], [], []
        for k in range(n_seeds):
            run_seed = seed * 1000 + i * 100 + k
            static.append(_flow_rate(run_player(skill, waves, run_seed, adaptive=False)))
            plain.append(_flow_rate(run_player(skill, waves, run_seed, adaptive=True, plain=True)))
            log = run_player(skill, waves, run_seed, adaptive=True)
            adaptive.append(_flow_rate(log))
            levels.append([w["level"] for w in log])
        out["static"][name] = float(np.mean(static))
        out["plain"][name] = float(np.mean(plain))
        out["adaptive"][name] = float(np.mean(adaptive))
        out["levels"][name] = np.mean(levels, axis=0).tolist()
    return out


NEURAL_RESULTS = AI_DIR / "models" / "eval_neural.json"


def run_eval(waves: int = 30, seed: int = 0) -> dict:
    """Returns the GET /api/eval body.

    If the GPU evaluation of the neural-guided engine has been run
    (ai/eval_neural.py writes ai/models/eval_neural.json), report that: it is
    the engine the server uses, measured on 2000 simulated players per type.
    Otherwise simulate the tuned bandit here (no torch needed)."""
    if waves == 30 and NEURAL_RESULTS.exists():
        plan = json.loads(NEURAL_RESULTS.read_text())["plan_players"]
        return {"waves": waves, "players": list(SKILLS),
                "static_flow_rate": {k: round(plan[k]["fixed"], 2) for k in SKILLS},
                "adaptive_flow_rate": {k: round(plan[k]["neural"], 2) for k in SKILLS},
                "note": NOTE}
    r = simulate(waves, seed)
    return {
        "waves": waves,
        "players": list(SKILLS),
        "static_flow_rate": {k: round(v, 2) for k, v in r["static"].items()},
        "adaptive_flow_rate": {k: round(v, 2) for k, v in r["adaptive"].items()},
        "note": NOTE,
    }


def save_chart(path: Path = TEMPO / "eval.png", waves: int = 30, seed: int = 0) -> Path:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    r = simulate(waves, seed)
    names = list(SKILLS)
    x = np.arange(len(names))
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4.8))

    w = 0.27
    series = [("static", f"Fixed level {FIXED_LEVEL}", "#9a9a9a"),
              ("plain", "Plain Thompson sampling", "#f2a0ae"),
              ("adaptive", "Tempo bandit (tuned)", "#e4002b")]
    for j, (key, label, color) in enumerate(series):
        bars = ax1.bar(x + (j - 1) * w, [r[key][n] * 100 for n in names], w, label=label, color=color)
        ax1.bar_label(bars, fmt="%.0f%%", fontsize=8)
    ax1.set_xticks(x, [f"{n.capitalize()}\n(simulated)" for n in names])
    ax1.set_ylabel("Waves in flow (%)")
    ax1.set_ylim(0, 100)
    ax1.set_title(f"Waves in flow, {waves} waves, mean of {N_SEEDS} seeds")
    ax1.legend(loc="upper left", fontsize=9)
    ax1.spines[["top", "right"]].set_visible(False)

    colors = {"novice": "#1f77b4", "average": "#2ca02c", "expert": "#9467bd"}
    waves_x = np.arange(1, waves + 1)
    for n in names:
        ax2.plot(waves_x, r["levels"][n], label=f"{n.capitalize()} (simulated)", color=colors[n], lw=2)
    ax2.axhline(FIXED_LEVEL, ls="--", color="#777", lw=1, label=f"Fixed level {FIXED_LEVEL}")
    ax2.set_xlabel("Wave")
    ax2.set_ylabel("Mean difficulty level")
    ax2.set_ylim(0.8, N_LEVELS + 0.2)
    ax2.set_title("Level chosen by the bandit over time")
    ax2.legend(fontsize=9, loc="upper left", ncol=2, frameon=False)
    ax2.spines[["top", "right"]].set_visible(False)

    fig.suptitle("Simulated players: fixed vs adaptive difficulty", fontweight="bold")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


if __name__ == "__main__":
    body = run_eval()
    print(json.dumps(body, indent=2))
    (TEMPO / "mocks" / "eval.json").write_text(json.dumps(body, indent=1) + "\n")
    print("saved", save_chart())
