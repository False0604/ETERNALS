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
A death respawns the player with the health the level started with (at least 50), like the game,
and costs 10 % of level progress. (At least 25 caused a death spiral: a player who started a level
low kept coming back low, and flow fell for every director.)
The sim also produces the game's iteration-2 counters (cover time, slides, low-health time, cover
destroyed, headshots, aim time) so the server sees the same body as from the game.
Health carries over between levels with a repair at each level end, like the game: 15-45 HP, enough
to start the next level at 60 or more (ai/ue_director.level_heal, BP_EternalsGM.OnExitReached), for
every policy.

The game checks every 45 s, on each death and at level end, and sends its
cumulative level counters. Four policies:
  model   ai/ue_director.UEDirector (contextual choice) picks a tier; the game steps toward it by at
          most 0.12, or all the way after a death and at level end
  bandit  the same, with the old choice (FlowBandit over tiers, no player state)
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
from ai.ue_director import RESPAWN_MIN, RulesDirector, UEDirector, level_heal, step_toward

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
POLICIES = ("model", "bandit", "rules", "fixed")
NOTE = "simulated players"
EVAL_SEED = 300_000   # ai/ue_calibrate.py fits on seeds 1000*i + 0..139; evaluate on players it never saw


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
    model = UEDirector(seed=seed + 50_000, trace=trace, policy="bandit" if policy == "bandit" else "contextual")
    rules = RulesDirector()   # drives the "rules" policy; for the others it only supplies `skill`, like the game
    d = fixed_d if policy == "fixed" else 1.0
    health = MAX_HEALTH
    out = []
    for level in range(1, levels + 1):
        if shift and level == shift[0]:
            a, e = float(np.clip(a + shift[1], 0.05, 0.95)), float(np.clip(e + shift[1], 0.05, 0.95))
        c = {"shots": 0, "hits": 0, "damage_taken": 0.0, "deaths": 0, "kills": 0, "time_s": 0.0,
             "dashes": 0, "distance_cm": 0.0, "reactions": 0, "avg_reaction_s": r, "cover_s": 0.0,
             "slides": 0, "low_health_s": 0.0, "cover_destroyed": 0, "headshots": 0, "aim_s": 0.0}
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
            hits = int(rng.binomial(shots, hit_p))
            c["shots"] += shots
            c["hits"] += hits
            c["headshots"] += int(rng.binomial(hits, 0.1 + 0.3 * a))
            c["aim_s"] += dt * (0.2 + 0.4 * a)
            c["cover_s"] += dt * (0.2 + 0.4 * (1 - e)) * min(d, 1.5) / 1.5
            c["slides"] += int(rng.poisson(dt / 60.0 * 2.0 * mob))
            c["cover_destroyed"] += int(rng.poisson(dt / 60.0 * 0.5 * d))
            if health - dmg < 30.0:   # time spent under 30 HP in this stretch, linear health drop
                lo_t = dt if health <= 30.0 else dt * (1 - (health - 30.0) / max(dmg, 1e-9))
                c["low_health_s"] += max(0.0, lo_t)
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
                health = max(start_health, RESPAWN_MIN)   # like the game: the level's start health, at least 50
                progress = max(0.0, progress + rate * dt - 0.1)
            else:
                health -= dmg
                progress += rate * dt
            finished = progress >= 1.0
            kind = "death" if died else ("level_end" if finished else "check")
            if policy in ("model", "bandit"):
                rules.read(c, final=finished)   # the game sends the rules director's score as `skill`
                before = model.flow_belief()
                ans = model.sample(c | {"kind": kind, "level": level, "difficulty": round(d, 3),
                                        "max_health": MAX_HEALTH, "ambushes": ambushes,
                                        "health_start": start_health, "health_end": health,
                                        "skill": round(rules.score, 3)})
                if checks is not None:
                    checks.append({"level": level, "kind": kind, "played": ans["played_tier"],
                                   "p_flow": before[ans["played_tier"] - 1], "direction": ans["direction"],
                                   "learned": ans["learned"], "next": ans["tier"], "probs": ans["probs"],
                                   "belief_after": ans["belief"]})
                d = step_toward(d, ans["difficulty"], snap=ans["snap"])
            elif policy == "rules":
                d = rules.read(c, final=finished)
        deaths = c["deaths"]
        ratio = level_damage / MAX_HEALTH
        out.append({"level": level, "deaths": deaths, "damage_ratio": round(ratio, 3),
                    "in_flow": deaths == 0 and FLOW_LOW <= ratio <= FLOW_HIGH,
                    "difficulty": round(float(np.mean(diffs)), 3), "time_s": round(c["time_s"], 1),
                    "start_health": round(start_health, 1)})
        health = min(health + level_heal(health), MAX_HEALTH)
        a, e = a + learn * (1 - a), e + learn * (1 - e)
    return out


def run_eval(n_seeds: int = N_SEEDS, levels: int = LEVELS) -> dict:
    """Flow rate (share of levels in flow) and deaths per level, per player type and policy."""
    result: dict = {"note": NOTE, "seeds": n_seeds, "levels": levels, "archetypes": {}}
    totals = {p: [] for p in POLICIES}
    campaigns = {p: [] for p in POLICIES}   # flow rate per campaign: levels inside one campaign are correlated
    for i, arch in enumerate(ARCHETYPES):
        row = {}
        for policy in POLICIES:
            runs = [play_campaign(arch, policy, seed=EVAL_SEED + 1000 * i + s, levels=levels) for s in range(n_seeds)]
            flow = [lv["in_flow"] for run in runs for lv in run]
            campaigns[policy] += [float(np.mean([lv["in_flow"] for lv in run])) for run in runs]
            deaths = [lv["deaths"] for run in runs for lv in run]
            diff_last = [run[-1]["difficulty"] for run in runs]
            row[policy] = {"flow_rate": round(float(np.mean(flow)), 3),
                           "deaths_per_level": round(float(np.mean(deaths)), 3),
                           "final_difficulty": round(float(np.mean(diff_last)), 3)}
            totals[policy] += flow
        result["archetypes"][arch] = row
    result["overall"] = {p: round(float(np.mean(v)), 3) for p, v in totals.items()}
    # standard error with campaigns as clusters (the same seeds play every policy, so pair them)
    for other in ("rules", "bandit", "fixed"):
        diff = np.array(campaigns["model"]) - np.array(campaigns[other])
        result[f"model_minus_{other}"] = round(float(diff.mean()), 3)
        result[f"model_minus_{other}_se"] = round(float(diff.std(ddof=1) / math.sqrt(len(diff))), 3)
    return result


if __name__ == "__main__":
    print(json.dumps(run_eval(), indent=2))
