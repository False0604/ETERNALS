"""Adaptive difficulty engine (METHODOLOGY.md section 5).

Discounted Thompson sampling over difficulty tiers, with a prior taken from an
Elo/IRT-style skill model. The `mode` switch exists for the evaluation:
  hybrid : skill-model prior + discounted Beta evidence (the shipped policy)
  ts     : discounted Beta evidence with a flat Beta(1, 1) prior
  elo    : skill model only, picks the tier whose expected score is closest to 0.6
"""
import math

import numpy as np

from ai.scoring import FLOW_BAND
from ai.tiers import N_TIERS, START_TIER, clamp_tier

SLOPE = 1.2            # skill-model slope: E(d) = sigmoid(SLOPE * (theta - d))
TARGET = 0.6           # centre of the flow band
SCORE_NOISE = 0.15     # assumed spread of a segment score around E(d)


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


class SkillModel:
    """Online skill estimate. K decays from 0.6 to 0.2 over the first 10 segments."""

    def __init__(self, theta: float = float(START_TIER)):
        self.theta = theta
        self.n = 0

    def expected(self, tier: int) -> float:
        return _sigmoid(SLOPE * (self.theta - tier))

    def flow_prob(self, tier: int) -> float:
        e = self.expected(tier)
        lo, hi = FLOW_BAND
        return _norm_cdf((hi - e) / SCORE_NOISE) - _norm_cdf((lo - e) / SCORE_NOISE)

    def update(self, tier: int, score: float) -> None:
        k = max(0.2, 0.6 - 0.04 * self.n)
        self.theta += k * (score - self.expected(tier))
        self.theta = max(0.0, min(N_TIERS + 1.0, self.theta))
        self.n += 1


class AdaptiveEngine:
    def __init__(self, mode: str = "hybrid", start: int = START_TIER, gamma: float = 0.95,
                 prior_strength: float = 4.0, seed: int | None = None):
        if mode not in ("hybrid", "ts", "elo"):
            raise ValueError(f"unknown mode {mode}")
        self.mode = mode
        self.start = clamp_tier(start)
        self.gamma = gamma
        self.m = prior_strength
        self.skill = SkillModel()
        self.a = np.zeros(N_TIERS)     # discounted in-flow counts, index 0 = tier 1
        self.b = np.zeros(N_TIERS)     # discounted not-in-flow counts
        self.fail_streak = 0
        self.last_timeout = False
        self.direction = 0            # +1 last segment too easy, -1 too hard or failed
        self.rng = np.random.default_rng(seed)

    # ---- evidence -------------------------------------------------------
    def observe(self, tier: int, score: float, in_flow: bool, failed: bool, timeout: bool = False) -> None:
        i = clamp_tier(tier) - 1
        self.a *= self.gamma
        self.b *= self.gamma
        if in_flow:
            self.a[i] += 1
        else:
            self.b[i] += 1
        self.skill.update(tier, score)
        self.fail_streak = self.fail_streak + 1 if failed else 0
        self.last_timeout = timeout
        if failed or score < FLOW_BAND[0]:
            self.direction = -1
        elif score > FLOW_BAND[1]:
            self.direction = 1
        else:
            self.direction = 0

    def _prior(self) -> tuple[np.ndarray, np.ndarray]:
        if self.mode == "ts":
            return np.ones(N_TIERS), np.ones(N_TIERS)
        q = np.array([self.skill.flow_prob(t) for t in range(1, N_TIERS + 1)])
        return 1 + self.m * q, 1 + self.m * (1 - q)

    # ---- decision -------------------------------------------------------
    def next_tier(self, current: int) -> int:
        current = clamp_tier(current)
        if self.last_timeout or self.fail_streak >= 2:          # safety rail
            return clamp_tier(current - 1)
        # Tiers are ordered: after a too-easy segment never step down, after a too-hard one never step up.
        steps = {1: (0, 1), -1: (-1, 0)}.get(self.direction, (-1, 0, 1))
        cands = sorted({clamp_tier(current + d) for d in steps})
        if self.mode == "elo":
            return min(cands, key=lambda t: (abs(self.skill.expected(t) - TARGET), abs(t - current)))
        a0, b0 = self._prior()
        draws = {t: self.rng.beta(a0[t - 1] + self.a[t - 1], b0[t - 1] + self.b[t - 1]) for t in cands}
        return max(draws, key=draws.get)

    # ---- reporting ------------------------------------------------------
    def belief(self) -> list[float]:
        """Posterior mean probability of flow per tier 1..5."""
        a0, b0 = self._prior()
        post = (a0 + self.a) / (a0 + self.a + b0 + self.b)
        return [round(float(x), 3) for x in post]

    def state(self) -> dict:
        return {"skill": round(self.skill.theta, 3), "belief": self.belief(), "fail_streak": self.fail_streak}
