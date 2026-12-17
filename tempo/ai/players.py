"""Simulated players with continuous playstyles. Owner: P3.

Everything here is SIMULATED. Each player has its own traits, drawn from a
continuous range instead of three fixed types:

  skill       starting skill, 1.0 .. 5.0 (difficulty levels are 1 .. 5)
  learn       skill gained per wave, 0 .. 0.06
  aggression  0 .. 1: moves fast, shoots loosely, takes more varied damage
  caution     0 .. 1: hugs walls, reacts slowly, survives more, loses less health
  fatigue     skill lost per wave after wave 15, 0 .. 0.03
  tilt        skill lost on the wave right after a death, 0 .. 0.5
  slope       how sharply survival falls with difficulty, 1.0 .. 2.0
  dmg_slope   how sharply health loss rises with difficulty, 0.18 .. 0.32

For a wave at level d with effective skill e:
  p_survive = sigmoid(slope * (e - d + 0.5 + 0.3*caution - 0.2*aggression))
  damage    = clip(0.45 + dmg_slope*(d - e) - 0.08*caution + 0.05*aggression
                   + noise(0, 0.1 + 0.06*aggression), 0, 1)
With aggression = caution = fatigue = tilt = learn = 0, slope = 1.5 and
dmg_slope = 0.25 this is exactly the player model in the team plan
(ai/sim.py), so novice, average and expert are special cases.

Telemetry (accuracy, reaction time, speed, wall time) depends on the same
traits, so a model can infer the playstyle from what the game reports.
Accuracy is on the scale of real shooter players (ai/real_data.py): about 11%
at skill 1 and 25% at skill 5.
All functions work on batches of players as torch tensors, on CPU or GPU.
"""
from __future__ import annotations

import math

import torch

N_LEVELS = 5
FLOW_LOW, FLOW_HIGH = 0.2, 0.7
# level one-hot (5), survived, damage, accuracy, reaction, speed, wall, in_flow, valid,
# then 4 flags saying whether accuracy / reaction / speed / wall were reported
FEATURES_PER_WAVE = 17
TELEMETRY = ("accuracy", "reaction_ms", "speed", "wall")
TELEMETRY_SCALE = {"accuracy": 1.0, "reaction_ms": 1000.0, "speed": 300.0, "wall": 1.0}

TRAIT_RANGES = {
    "skill": (1.0, 5.0), "learn": (0.0, 0.06), "aggression": (0.0, 1.0), "caution": (0.0, 1.0),
    "fatigue": (0.0, 0.03), "tilt": (0.0, 0.5), "slope": (1.0, 2.0), "dmg_slope": (0.18, 0.32),
}
PLAN_PLAYERS = {"novice": 1.5, "average": 3.0, "expert": 4.5}


def sample_traits(n: int, gen: torch.Generator, device="cpu", widen: float = 0.0) -> dict[str, torch.Tensor]:
    """widen > 0 stretches every range by that fraction on both sides, to test
    players outside what the model was trained on (out of distribution)."""
    out = {}
    for k, (lo, hi) in TRAIT_RANGES.items():
        pad = (hi - lo) * widen
        lo2, hi2 = lo - pad, hi + pad
        if k != "skill":
            lo2 = max(lo2, 0.0)
        if k in ("aggression", "caution"):
            hi2 = min(hi2, 1.0)
        out[k] = lo2 + (hi2 - lo2) * torch.rand(n, generator=gen, device=device)
    return out


def sample_distortion(n: int, gen: torch.Generator, device="cpu", p_present: float = 0.8) -> dict[str, torch.Tensor]:
    """Per-player telemetry distortion, so the model cannot rely on exact units:
    each channel is scaled by its own random factor, and each channel is
    reported for this player with probability p_present (a game either sends a
    stat or it does not)."""
    r = lambda lo, hi: lo + (hi - lo) * torch.rand(n, generator=gen, device=device)
    return {
        "scale": torch.stack([r(0.7, 1.4), torch.exp(r(-0.5, 0.5)), torch.exp(r(-0.5, 0.5)), r(0.5, 2.0)], 1),
        "present": torch.rand(n, len(TELEMETRY), generator=gen, device=device) < p_present,
    }


def distort(out: dict, d: dict) -> dict:
    out = dict(out)
    for i, k in enumerate(TELEMETRY):
        v = out[k] * d["scale"][:, i]
        out[k] = v.clamp(0, 0.98) if k in ("accuracy", "wall") else v
    return out


def plan_traits(skill: float, n: int, device="cpu") -> dict[str, torch.Tensor]:
    """The team plan's simulated player (fixed skill, learns 0.03 per wave)."""
    base = {"skill": skill, "learn": 0.03, "aggression": 0.0, "caution": 0.0,
            "fatigue": 0.0, "tilt": 0.0, "slope": 1.5, "dmg_slope": 0.25}
    return {k: torch.full((n,), v, device=device) for k, v in base.items()}


def effective_skill(t: dict, wave_idx: int, died_last: torch.Tensor) -> torch.Tensor:
    return (t["skill"] + t["learn"] * wave_idx - t["fatigue"] * max(0, wave_idx - 15)
            - t["tilt"] * died_last.float())


def _dmg_params(t: dict, e: torch.Tensor, levels: torch.Tensor):
    mu = 0.45 + t["dmg_slope"][..., None] * (levels - e[..., None]) \
        - 0.08 * t["caution"][..., None] + 0.05 * t["aggression"][..., None]
    sd = (0.1 + 0.06 * t["aggression"])[..., None].expand_as(mu)
    return mu, sd


def _p_survive(t: dict, e: torch.Tensor, levels: torch.Tensor) -> torch.Tensor:
    z = e[..., None] - levels + 0.5 + 0.3 * t["caution"][..., None] - 0.2 * t["aggression"][..., None]
    return torch.sigmoid(t["slope"][..., None] * z)


def true_flow_prob(t: dict, e: torch.Tensor) -> torch.Tensor:
    """Exact P(in flow) at every level 1..5 for each player, shape (n, 5)."""
    levels = torch.arange(1, N_LEVELS + 1, device=e.device, dtype=e.dtype)
    mu, sd = _dmg_params(t, e, levels)
    phi = lambda x: 0.5 * (1 + torch.erf(x / math.sqrt(2)))
    p_band = phi((FLOW_HIGH - mu) / sd) - phi((FLOW_LOW - mu) / sd)
    return _p_survive(t, e, levels) * p_band


def play_wave(t: dict, e: torch.Tensor, level: torch.Tensor, gen: torch.Generator) -> dict[str, torch.Tensor]:
    """One wave for every player at its own level. Returns outcome + telemetry."""
    n, dev = e.shape[0], e.device
    lv = level.float()[:, None]
    p_surv = _p_survive(t, e, lv)[:, 0]
    mu, sd = _dmg_params(t, e, lv)
    rnd = lambda: torch.randn(n, generator=gen, device=dev)
    survived = torch.rand(n, generator=gen, device=dev) < p_surv
    dmg = (mu[:, 0] + sd[:, 0] * rnd()).clamp(0, 1)
    a, c, gap = t["aggression"], t["caution"], level.float() - e
    # scaled to REAL shooter accuracy (Call of Duty: MW players, data/README.md):
    # 5th-95th percentile 11-25%, median 18.5%
    accuracy = (0.10 + 0.028 * e - 0.03 * a + 0.025 * c - 0.008 * gap + 0.012 * rnd()).clamp(0.02, 0.6)
    reaction = (600 - 50 * e + 120 * c - 80 * a + 40 * rnd()).clamp(180, 1200)
    speed = (120 + 90 * a - 40 * c + 10 * e + 15 * rnd()).clamp(30, 400)
    wall = (0.08 + 0.25 * c - 0.04 * a + 0.03 * rnd()).clamp(0, 1)
    flow = survived & (dmg >= FLOW_LOW) & (dmg <= FLOW_HIGH)
    return {"survived": survived, "damage": dmg, "accuracy": accuracy, "reaction_ms": reaction,
            "speed": speed, "wall": wall, "in_flow": flow}


def encode_wave(level: torch.Tensor, out: dict, present: torch.Tensor | None = None) -> torch.Tensor:
    """Turn one wave into the 17 numbers the neural model reads.
    present: optional (n, 4) bool, which telemetry channels were reported."""
    n = level.shape[0]
    if present is None:
        present = torch.ones(n, len(TELEMETRY), dtype=torch.bool, device=level.device)
    onehot = torch.nn.functional.one_hot(level.long() - 1, N_LEVELS).float()
    tel = torch.stack([out[k].float() / TELEMETRY_SCALE[k] for k in TELEMETRY], 1) * present.float()
    rest = torch.stack([out["survived"].float(), out["damage"].float()], 1)
    tail = torch.stack([out["in_flow"].float(), torch.ones(n, device=level.device)], 1)
    return torch.cat([onehot, rest, tel, tail, present.float()], dim=1)


def encode_wave_dict(w: dict) -> list[float]:
    """Same encoding for one wave from the server (POST /api/wave body).
    Telemetry fields the game did not send are marked as missing."""
    level = int(w["level"])
    secs = max(float(w.get("duration_s") or 30), 1.0)
    onehot = [1.0 if i == level - 1 else 0.0 for i in range(N_LEVELS)]
    dmg = float(w.get("damage_taken_ratio", 0.0))
    survived = bool(w.get("survived", True))
    flow = survived and FLOW_LOW <= dmg <= FLOW_HIGH
    shots = w.get("shots")
    vals = {
        "accuracy": (int(w.get("hits", 0)) / shots) if shots else None,
        "reaction_ms": w.get("avg_reaction_ms") or None,
        "speed": (float(w["distance_px"]) / secs) if w.get("distance_px") is not None else None,
        "wall": w.get("wall_time_ratio"),
    }
    tel = [0.0 if vals[k] is None else float(vals[k]) / TELEMETRY_SCALE[k] for k in TELEMETRY]
    flags = [0.0 if vals[k] is None else 1.0 for k in TELEMETRY]
    return onehot + [float(survived), dmg] + tel + [float(flow), 1.0] + flags


def rollout(t: dict, waves: int, gen: torch.Generator, policy="explore", robust: bool = True) -> dict[str, torch.Tensor]:
    """Play `waves` waves for every player with a data-collection policy.

    explore: start at a random level, then move -1/0/+1 at random, with a 15%
    chance of jumping to any level, so every level gets played by every kind
    of player. Returns encoded waves (n, waves, 13), levels (n, waves) and the
    exact flow probability at every level before each wave (n, waves, 5).
    """
    n, dev = t["skill"].shape[0], t["skill"].device
    level = torch.randint(1, N_LEVELS + 1, (n,), generator=gen, device=dev)
    died_last = torch.zeros(n, dtype=torch.bool, device=dev)
    dist = sample_distortion(n, gen, dev) if robust else None
    enc, levels, truth = [], [], []
    for w in range(waves):
        e = effective_skill(t, w, died_last)
        truth.append(true_flow_prob(t, e))
        out = play_wave(t, e, level, gen)
        enc.append(encode_wave(level, distort(out, dist), dist["present"]) if robust else encode_wave(level, out))
        levels.append(level.clone())
        died_last = ~out["survived"]
        step = torch.randint(-1, 2, (n,), generator=gen, device=dev)
        jump = torch.rand(n, generator=gen, device=dev) < 0.15
        rand_lv = torch.randint(1, N_LEVELS + 1, (n,), generator=gen, device=dev)
        level = torch.where(jump, rand_lv, (level + step).clamp(1, N_LEVELS))
    return {"waves": torch.stack(enc, 1), "levels": torch.stack(levels, 1), "truth": torch.stack(truth, 1)}
