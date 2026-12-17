"""Simulated-player evaluation (METHODOLOGY.md section 7).

These are simulated players, never real users. To avoid grading the engine on
its own assumptions, the simulator's score curve deliberately differs from the
engine's skill model (slope 1.6 and offset +0.3, against the engine's 1.2 and 0).
"""
import math
from functools import lru_cache

import numpy as np

from ai.adaptive import AdaptiveEngine
from ai.scoring import FLOW_BAND
from ai.tiers import N_TIERS, START_TIER

PLAYERS = {"novice": 1.5, "average": 3.0, "expert": 4.5}
POLICIES = ["static", "elo", "ts", "hybrid"]
GROWTH = 0.03          # skill gained per segment
OBS_NOISE = 0.08


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


def _phi(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def true_score(theta: float, tier: int) -> float:
    return _sigmoid(1.6 * (theta - tier + 0.3))


def p_fail(s: float) -> float:
    return _sigmoid(12 * (0.3 - s))


def p_flow(theta: float, tier: int) -> float:
    s = true_score(theta, tier)
    lo, hi = FLOW_BAND
    return (1 - p_fail(s)) * (_phi((hi - s) / OBS_NOISE) - _phi((lo - s) / OBS_NOISE))


def oracle_tier(theta: float) -> int:
    return max(range(1, N_TIERS + 1), key=lambda t: p_flow(theta, t))


def play(policy: str, theta0: float, segments: int, seed: int) -> dict:
    rng = np.random.default_rng(seed)
    engine = None if policy == "static" else AdaptiveEngine(mode=policy, seed=seed + 1)
    tier, tiers, flows, regret, oracle = START_TIER, [], [], 0.0, []
    for k in range(segments):
        theta = theta0 + GROWTH * k
        s_true = true_score(theta, tier)
        s = float(np.clip(s_true + rng.normal(0, OBS_NOISE), 0, 1))
        failed = rng.random() < p_fail(s_true)
        timeout = failed and s < 0.2
        in_flow = (not failed) and FLOW_BAND[0] <= s <= FLOW_BAND[1]
        best = oracle_tier(theta)
        tiers.append(tier)
        oracle.append(best)
        flows.append(in_flow)
        regret += p_flow(theta, best) - p_flow(theta, tier)
        if engine:
            engine.observe(tier, s, in_flow, failed, timeout)
            tier = engine.next_tier(tier)
    # first segment after which the tier stays within +/-1 of the oracle tier
    settle = segments
    for k in range(segments - 1, -1, -1):
        if abs(tiers[k] - oracle[k]) > 1:
            break
        settle = k
    return {"tiers": tiers, "oracle": oracle, "flow_rate": float(np.mean(flows)),
            "regret": regret, "settle": settle}


@lru_cache(maxsize=4)
def run_eval(segments: int = 40, seeds: int = 20, seed: int = 0) -> dict:
    """Returns the GET /api/eval body."""
    out = {"segments": segments, "seeds": seeds, "players": list(PLAYERS), "policies": POLICIES,
           "flow_rate": {}, "settle_segments": {}, "regret": {}, "tier_trace": {}, "oracle_trace": {},
           "note": "simulated players"}
    for pol in POLICIES:
        for key in ("flow_rate", "settle_segments", "regret", "tier_trace"):
            out[key][pol] = {}
        for name, theta0 in PLAYERS.items():
            runs = [play(pol, theta0, segments, seed + 1000 * i) for i in range(seeds)]
            out["flow_rate"][pol][name] = round(float(np.mean([r["flow_rate"] for r in runs])), 3)
            out["settle_segments"][pol][name] = round(float(np.mean([r["settle"] for r in runs])), 1)
            out["regret"][pol][name] = round(float(np.mean([r["regret"] for r in runs])), 2)
            out["tier_trace"][pol][name] = [round(float(x), 2) for x in np.mean([r["tiers"] for r in runs], axis=0)]
            out["oracle_trace"][name] = runs[0]["oracle"]
    return out


if __name__ == "__main__":
    import json
    r = run_eval()
    for key in ("flow_rate", "settle_segments", "regret"):
        print(key, json.dumps(r[key], indent=1))
