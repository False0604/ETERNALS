"""Simulated players for the Unreal game: model vs rules director vs fixed difficulty.

All numbers produced here come from SIMULATED players, not real people. The
player model is our own guess at how the Unreal game plays; it has not been
fitted to real ETERNALS telemetry yet.

A player has aim a, evasion e and reaction time r (seconds), and gets a little
better every level (learn). At difficulty d:
  damage per minute   16 * d^2 * (1.3 - e)        (max health 100), noise x lognormal(0, 0.35)
  level progress / s  (0.5 + a) / (200 * d^0.6)   so an average player needs about 200 s at d = 1
  hit chance          (0.1 + 0.55 a) / d^0.2
  kills per minute    3 (0.5 + a) / d^0.5
A death respawns the player with the health the level started with (at least 25), like the game,
and costs 10 % of level progress.
Health carries over between levels with +15 at each level end, like the game.

The game checks every 45 s, on each death and at level end, and sends its
cumulative level counters. Three policies:
  model   ai/ue_director.UEDirector picks a tier; the game steps toward it by at most 0.12
  rules   Python copy of BP_EternalsGI's rules director (ai/ue_director.RulesDirector)
  fixed   difficulty 1.0 all game

A level is in flow when the player did not die in it and lost 20-70 % of max
health over it. Each player plays the 10-level campaign.

Run:  python -m ai.ue_sim   (from tempo/) prints the /api/ue/eval JSON
"""
from __future__ import annotations

import json
import math

import numpy as np

from ai.adaptive import FLOW_HIGH, FLOW_LOW
from ai.ue_director import RulesDirector, UEDirector, step_toward

ARCHETYPES = {   # aim, evasion, reaction s, learn per level, mobility
    "novice": (0.25, 0.25, 1.3, 0.03, 0.3),
    "average": (0.50, 0.50, 0.9, 0.02, 0.5),
    "expert": (0.80, 0.80, 0.55, 0.01, 0.8),
    "glass_cannon": (0.85, 0.20, 0.6, 0.015, 0.7),   # sharp shooter who can't take hits
    "tank": (0.25, 0.85, 1.1, 0.02, 0.3),            # takes hits well, poor aim
}
LEVELS = 10
CHECK_S = 45.0
MAX_HEALTH = 100.0
N_SEEDS = 30
POLICIES = ("model", "rules", "fixed")
NOTE = "simulated players"


def _dpm(d: float, e: float) -> float:
    return 16.0 * d * d * (1.3 - e)


def play_campaign(archetype: str, policy: str, seed: int, levels: int = LEVELS, fixed_d: float = 1.0,
                  shift: tuple[int, float] | None = None, checks: list | None = None,
                  trace: list | None = None) -> list[dict]:
    """One simulated campaign. Returns one record per level.
    fixed_d: difficulty for the "fixed" policy. shift: (level, delta) adds delta to aim and evasion
    from that level on (fatigue or a sudden jump in skill). checks: if a list is given, every model
    answer is appended to it with the belief the model held before the sample (ai/ue_report.py)."""
    a, e, r, learn, mob = ARCHETYPES[archetype]
    rng = np.random.default_rng(seed)
    model = UEDirector(seed=seed + 50_000, trace=trace)
    rules = RulesDirector()
    d = fixed_d if policy == "fixed" else 1.0
    health = MAX_HEALTH
    out = []
    for level in range(1, levels + 1):
        if shift and level == shift[0]:
            a, e = float(np.clip(a + shift[1], 0.05, 0.95)), float(np.clip(e + shift[1], 0.05, 0.95))
        c = {"shots": 0, "hits": 0, "damage_taken": 0.0, "deaths": 0, "kills": 0, "time_s": 0.0,
             "dashes": 0, "distance_cm": 0.0, "reactions": 0, "avg_reaction_s": r}
        react_sum = 0.0
        progress = 0.0
        level_damage = 0.0
        diffs = []
        start_health = health
        while progress < 1.0 and c["time_s"] < 1200:
            rate = (0.5 + a) / (200.0 * d ** 0.6)
            dt = min(CHECK_S, (1.0 - progress) / rate)
            diffs.append(d)
            dmg = _dpm(d, e) * dt / 60.0 * float(rng.lognormal(0.0, 0.35))
            died = dmg >= health
            if died:
                dmg = health
                dt *= float(rng.uniform(0.3, 1.0))   # died part way through the stretch
            shots = int(rng.poisson(dt * 1.1))
            hit_p = min(0.95, (0.1 + 0.55 * a) / d ** 0.2)
            n_react = int(rng.poisson(dt / 15.0))
            c["shots"] += shots
            c["hits"] += int(rng.binomial(shots, hit_p))
            c["damage_taken"] += dmg
            c["kills"] += int(rng.poisson(dt / 60.0 * 3.0 * (0.5 + a) / d ** 0.5))
            c["time_s"] += dt
            c["dashes"] += int(rng.poisson(dt / 60.0 * 5.0 * mob))
            c["distance_cm"] += dt / 60.0 * 5000.0 * mob
            react_sum += n_react * r * d ** 0.15 * float(rng.lognormal(0.0, 0.1))
            c["reactions"] += n_react
            if c["reactions"]:
                c["avg_reaction_s"] = react_sum / c["reactions"]
            level_damage += dmg
            ambushes = []
            if rng.random() < dt / 90.0:
                ambushes.append({"time_s": round(25.0 * d / (0.4 + a) * float(rng.lognormal(0.0, 0.3)), 1),
                                 "damage": round(dmg * 0.5, 1), "died": died})
            if died:
                c["deaths"] += 1
                health = max(start_health, 25.0)   # like the game: the level's start health, at least 25
                progress = max(0.0, progress + rate * dt - 0.1)
            else:
                health -= dmg
                progress += rate * dt
            finished = progress >= 1.0
            kind = "death" if died else ("level_end" if finished else "check")
            if policy == "model":
                before = model.flow_belief()
                ans = model.sample(c | {"kind": kind, "level": level, "difficulty": round(d, 3),
                                        "max_health": MAX_HEALTH, "ambushes": ambushes,
                                        "health_start": start_health, "health_end": health})
                if checks is not None:
                    checks.append({"level": level, "kind": kind, "played": ans["played_tier"],
                                   "p_flow": before[ans["played_tier"] - 1], "direction": ans["direction"],
                                   "learned": ans["learned"]})
                d = step_toward(d, ans["difficulty"])
            elif policy == "rules":
                d = rules.read(c, final=finished)
        deaths = c["deaths"]
        ratio = level_damage / MAX_HEALTH
        out.append({"level": level, "deaths": deaths, "damage_ratio": round(ratio, 3),
                    "in_flow": deaths == 0 and FLOW_LOW <= ratio <= FLOW_HIGH,
                    "difficulty": round(float(np.mean(diffs)), 3), "time_s": round(c["time_s"], 1),
                    "start_health": round(start_health, 1)})
        health = min(health + 15.0, MAX_HEALTH)
        a, e = a + learn * (1 - a), e + learn * (1 - e)
    return out


def run_eval(n_seeds: int = N_SEEDS, levels: int = LEVELS) -> dict:
    """Flow rate (share of levels in flow) and deaths per level, per player type and policy."""
    result: dict = {"note": NOTE, "seeds": n_seeds, "levels": levels, "archetypes": {}}
    totals = {p: [] for p in POLICIES}
    for i, arch in enumerate(ARCHETYPES):
        row = {}
        for policy in POLICIES:
            runs = [play_campaign(arch, policy, seed=1000 * i + s, levels=levels) for s in range(n_seeds)]
            flow = [lv["in_flow"] for run in runs for lv in run]
            deaths = [lv["deaths"] for run in runs for lv in run]
            diff_last = [run[-1]["difficulty"] for run in runs]
            row[policy] = {"flow_rate": round(float(np.mean(flow)), 3),
                           "deaths_per_level": round(float(np.mean(deaths)), 3),
                           "final_difficulty": round(float(np.mean(diff_last)), 3)}
            totals[policy] += flow
        result["archetypes"][arch] = row
    result["overall"] = {p: round(float(np.mean(v)), 3) for p, v in totals.items()}
    n = len(totals["model"])
    se = math.sqrt(sum(np.var(totals[p]) for p in ("model", "rules")) / n)
    result["model_minus_rules"] = round(result["overall"]["model"] - result["overall"]["rules"], 3)
    result["model_minus_rules_se"] = round(se, 3)
    return result


if __name__ == "__main__":
    print(json.dumps(run_eval(), indent=2))
