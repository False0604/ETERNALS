"""Evaluation of difficulty policies on SIMULATED players, batched on the GPU.

Policies (all keep the contract rules: move at most 1 level per wave, two
deaths in a row force the level down by 1, start at level 3):
  fixed     always level 3
  plain     textbook Thompson sampling, Beta(1, 1) per level
  tuned     Thompson sampling + shared miss direction + discount (ai/adaptive.py)
  neural    tuned + the GRU player model's prediction as the prior each wave
  oracle    picks the neighbour level with the highest TRUE flow chance
            (only possible in simulation; an upper bound, not a real policy)

Player sets:
  plan players   novice / average / expert from the team plan
  unseen         random continuous playstyles from a seed never used in training

Run:  .venv\\Scripts\\python -m ai.eval_neural      (from tempo/)
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import torch

from ai.adaptive import DEATHS_TO_FORCE_DOWN, DISCOUNT, FLOW_LOW, PRIOR_STRENGTH, SHARE
from ai.player_model import HISTORY, load, pick_device, predict_batch
from ai.players import (FEATURES_PER_WAVE, N_LEVELS, PLAN_PLAYERS, distort, effective_skill, encode_wave,
                        plan_traits, play_wave, sample_distortion, sample_traits, true_flow_prob)

WAVES = 30
START = 3
POLICIES = ["fixed", "plain", "tuned", "neural", "oracle"]
TEMPO = Path(__file__).resolve().parent.parent
RESULTS = Path(__file__).resolve().parent / "models" / "eval_neural.json"


@torch.no_grad()
def run_policy(traits: dict, policy: str, seed: int, model=None, strength: float = PRIOR_STRENGTH,
               realistic: bool = True) -> dict:
    """realistic: telemetry is scaled per player and some stats are missing,
    as it will be from a real game (outcomes are unaffected)."""
    dev = traits["skill"].device
    n = traits["skill"].shape[0]
    gen = torch.Generator(device=dev).manual_seed(seed)
    torch.manual_seed(seed)   # Beta sampling uses the global generator
    idx = torch.arange(N_LEVELS, device=dev)
    level = torch.full((n,), START, device=dev, dtype=torch.long)
    alpha = torch.ones(n, N_LEVELS, device=dev)
    beta = torch.ones(n, N_LEVELS, device=dev)
    hist = torch.zeros(n, HISTORY, FEATURES_PER_WAVE, device=dev)
    died_last = torch.zeros(n, dtype=torch.bool, device=dev)
    streak = torch.zeros(n, dtype=torch.long, device=dev)
    flows, levels = [], []
    dist = sample_distortion(n, torch.Generator(device=dev).manual_seed(seed + 5), dev) if realistic else None
    share, disc = (0.0, 1.0) if policy == "plain" else (SHARE, DISCOUNT)

    for w in range(WAVES):
        e = effective_skill(traits, w, died_last)
        out = play_wave(traits, e, level, gen)
        flow = out["in_flow"]
        flows.append(flow.float())
        levels.append(level.float())
        enc = encode_wave(level, distort(out, dist), dist["present"]) if realistic else encode_wave(level, out)
        hist = torch.cat([hist[:, 1:], enc[:, None]], 1)
        died_last = ~out["survived"]
        streak = torch.where(out["survived"], 0, streak + 1)

        # bandit update (same rules as FlowBandit.update)
        alpha = 1 + (alpha - 1) * disc
        beta = 1 + (beta - 1) * disc
        at = idx[None] == (level - 1)[:, None]
        alpha = alpha + (at & flow[:, None]).float()
        beta = beta + (at & ~flow[:, None]).float()
        if share:
            miss = ~flow
            too_easy = out["survived"] & (out["damage"] < FLOW_LOW)
            below = idx[None] < (level - 1)[:, None]
            above = idx[None] > (level - 1)[:, None]
            beta = beta + share * ((miss & too_easy)[:, None] & below).float()
            beta = beta + share * ((miss & ~too_easy)[:, None] & above).float()

        # choose next level
        cand = (idx[None] - (level - 1)[:, None]).abs() <= 1
        if policy == "fixed":
            nxt = torch.full_like(level, START)
        else:
            if policy == "oracle":
                score = true_flow_prob(traits, effective_skill(traits, w + 1, died_last))
            else:
                a, b = alpha, beta
                if policy == "neural":
                    p = predict_batch(model, hist)
                    a, b = alpha + strength * p, beta + strength * (1 - p)
                score = torch.distributions.Beta(a, b).sample()
            nxt = score.masked_fill(~cand, -1.0).argmax(1) + 1
            nxt = torch.where(streak >= DEATHS_TO_FORCE_DOWN, (level - 1).clamp(min=1), nxt)
        level = nxt
    f = torch.stack(flows, 1)
    return {"flow_rate": f.mean().item(), "per_player": f.mean(1), "mean_level": torch.stack(levels, 1).mean(0).tolist()}


def evaluate_all(device=None, n_plan: int = 2000, n_unseen: int = 20000, seed: int = 123) -> dict:
    device = device or pick_device()
    model = load(device)
    out = {"note": "simulated players", "waves": WAVES, "device": str(device), "plan_players": {}, "unseen": {}}
    out["plan_levels"] = {}
    for name, skill in PLAN_PLAYERS.items():
        tr = plan_traits(skill, n_plan, device)
        runs = {p: run_policy(tr, p, seed, model) for p in POLICIES}
        out["plan_players"][name] = {p: round(r["flow_rate"], 3) for p, r in runs.items()}
        out["plan_levels"][name] = {p: [round(v, 3) for v in runs[p]["mean_level"]] for p in ("fixed", "neural")}
    gen = torch.Generator(device=device).manual_seed(seed + 99)   # training used seeds 0 and 1
    tr = sample_traits(n_unseen, gen, device)
    res = {p: run_policy(tr, p, seed, model) for p in POLICIES}
    out["unseen"] = {p: round(r["flow_rate"], 3) for p, r in res.items()}
    # break unseen players into skill bands, to show it works across the range
    bands = {"skill 1-2.33": (1.0, 2.33), "skill 2.33-3.67": (2.33, 3.67), "skill 3.67-5": (3.67, 5.01)}
    out["unseen_by_skill"] = {
        b: {p: round(res[p]["per_player"][(tr["skill"] >= lo) & (tr["skill"] < hi)].mean().item(), 3) for p in POLICIES}
        for b, (lo, hi) in bands.items()}
    out["neural_beats_tuned_share_of_unseen_players"] = round(
        (res["neural"]["per_player"] > res["tuned"]["per_player"]).float().mean().item(), 3)
    # out of distribution: every trait range stretched 35% beyond the nominal one
    gen = torch.Generator(device=device).manual_seed(seed + 199)
    tr = sample_traits(n_unseen, gen, device, widen=0.35)
    out["out_of_range"] = {p: round(run_policy(tr, p, seed, model)["flow_rate"], 3) for p in POLICIES}
    return out


def tune_strength(device=None, n: int = 20000, seed: int = 7) -> dict[float, float]:
    """Pick PRIOR_STRENGTH on a validation set (separate seed from the test set)."""
    device = device or pick_device()
    model = load(device)
    gen = torch.Generator(device=device).manual_seed(seed)
    out = {}
    for name, widen in (("in_range", 0.0), ("out_of_range", 0.35)):
        tr = sample_traits(n, gen, device, widen=widen)
        out[name] = {m: round(run_policy(tr, "neural", seed, model, strength=m)["flow_rate"], 4)
                     for m in (4.0, 16.0, 32.0, 64.0, 128.0, 10000.0)}
    return out


def save_chart(r: dict, path: Path = TEMPO / "eval_neural.png") -> Path:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    labels = {"fixed": "Fixed level 3", "plain": "Plain Thompson", "tuned": "Tuned bandit",
              "neural": "Neural-guided bandit", "oracle": "Oracle (upper bound)"}
    colors = {"fixed": "#9a9a9a", "plain": "#f2a0ae", "tuned": "#e98a9b", "neural": "#e4002b", "oracle": "#333333"}
    groups = [f"{k.capitalize()}\n(plan, simulated)" for k in r["plan_players"]] + \
             [f"{b}\n(unseen, simulated)" for b in r["unseen_by_skill"]] + ["All unseen\n(simulated)"]
    rows = list(r["plan_players"].values()) + list(r["unseen_by_skill"].values()) + [r["unseen"]]
    x = np.arange(len(groups))
    w = 0.16
    fig, ax = plt.subplots(figsize=(14, 5))
    for j, p in enumerate(POLICIES):
        vals = [row[p] * 100 for row in rows]
        bars = ax.bar(x + (j - 2) * w, vals, w, label=labels[p], color=colors[p],
                      hatch="//" if p == "oracle" else None, edgecolor="white" if p != "oracle" else "#333")
        if p in ("fixed", "neural"):
            ax.bar_label(bars, fmt="%.0f", fontsize=7)
    ax.set_xticks(x, groups, fontsize=9)
    ax.set_ylabel("Waves in flow (%)")
    ax.set_ylim(0, 100)
    ax.axvline(2.5, color="#ccc", lw=1)
    ax.set_title("Simulated players: waves in flow by difficulty policy (30 waves)")
    ax.legend(ncol=5, fontsize=9, frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.14))
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


if __name__ == "__main__":
    t0 = time.time()
    print("prior strength on validation players:", tune_strength())
    r = evaluate_all()
    r["seconds"] = round(time.time() - t0, 1)
    RESULTS.write_text(json.dumps(r, indent=2) + "\n")
    print(json.dumps(r, indent=2))
    print("saved", save_chart(r))

