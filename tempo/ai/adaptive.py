"""Adaptive difficulty engine. Owner: P3.

Thompson sampling over difficulty levels, one Beta(1, 1) prior per level per
player. The reward for a wave is 1 when the wave was in flow (the player
survived and lost 20 to 70% of their health), else 0.

Choosing the next level:
  - two or more deaths in a row force the level down by 1
  - otherwise draw one sample from the Beta posterior of current - 1, current
    and current + 1 (clipped to the valid range) and play the highest draw

Two additions, tuned on simulated players (see ai/sim.py):
  - share: a wave that missed flow tells us which way it missed. Too easy
    (survived, lost < 20%) at level d means every level below d is too easy as
    well, so they get the failure too. Too hard (died, or lost > 70%) means
    every level above d is too hard as well.
  - discount: before each update old evidence is shrunk toward the prior by
    this factor, because players get better while they play.
Set share=0 and discount=1 to get plain Thompson sampling.

Method follows the per-segment Beta/Thompson setup in arXiv 1510.07889.
The 20 to 70% health-loss band is our own choice, not a value from the
literature.
"""
from __future__ import annotations

import numpy as np

FLOW_LOW = 0.2
FLOW_HIGH = 0.7
DEATHS_TO_FORCE_DOWN = 2
SHARE = 1.0
DISCOUNT = 0.95
# A neural prediction counts as this many waves of evidence. Tuned on simulated
# validation players: flow rate rises to 60.4% at 32 and only 61.2% at 10000
# (model alone). 32 keeps real outcomes able to overrule the model, which
# matters because real players will not match the simulator exactly.
PRIOR_STRENGTH = 32.0


def is_in_flow(survived: bool, damage_taken_ratio: float) -> bool:
    return survived and FLOW_LOW <= damage_taken_ratio <= FLOW_HIGH


class FlowBandit:
    def __init__(self, n_levels: int = 5, start: int = 3, seed: int | None = None,
                 share: float = SHARE, discount: float = DISCOUNT, prior_strength: float = PRIOR_STRENGTH):
        if not 1 <= start <= n_levels:
            raise ValueError("start must be between 1 and n_levels")
        if not 0 < discount <= 1:
            raise ValueError("discount must be in (0, 1]")
        self.n = n_levels
        self.start = start
        self.share = share
        self.discount = discount
        self.prior_strength = prior_strength
        self.alpha = [1.0] * n_levels   # in-flow evidence + 1, index 0 = level 1
        self.beta = [1.0] * n_levels    # not-in-flow evidence + 1
        self.rng = np.random.default_rng(seed)

    def _check(self, level: int) -> None:
        if not 1 <= level <= self.n:
            raise ValueError(f"level must be between 1 and {self.n}, got {level}")

    def update(self, level: int, in_flow: bool, survived: bool | None = None,
               damage_taken_ratio: float | None = None) -> None:
        """Record one wave. survived and damage_taken_ratio are optional; without
        them the miss direction is unknown and nothing is shared."""
        self._check(level)
        if self.discount < 1:
            self.alpha = [1 + (a - 1) * self.discount for a in self.alpha]
            self.beta = [1 + (b - 1) * self.discount for b in self.beta]
        i = level - 1
        if in_flow:
            self.alpha[i] += 1
            return
        self.beta[i] += 1
        if not self.share or survived is None or damage_taken_ratio is None:
            return
        too_easy = survived and damage_taken_ratio < FLOW_LOW
        others = range(0, i) if too_easy else range(i + 1, self.n)
        for j in others:
            self.beta[j] += self.share

    def candidates(self, current: int) -> list[int]:
        self._check(current)
        return [lv for lv in (current - 1, current, current + 1) if 1 <= lv <= self.n]

    def _posterior(self, prior: list[float] | None) -> tuple[list[float], list[float]]:
        """Beta parameters, optionally with a model prediction added as pseudo-waves."""
        if prior is None:
            return self.alpha, self.beta
        m = self.prior_strength
        return ([a + m * p for a, p in zip(self.alpha, prior)],
                [b + m * (1 - p) for b, p in zip(self.beta, prior)])

    def next_level(self, current: int, recent_deaths: int, prior: list[float] | None = None) -> int:
        """prior: optional P(in flow) per level from the neural player model
        (ai/player_model.py). It counts as `prior_strength` waves of evidence."""
        self._check(current)
        if recent_deaths >= DEATHS_TO_FORCE_DOWN:
            return max(1, current - 1)
        alpha, beta = self._posterior(prior)
        levels = self.candidates(current)
        draws = [self.rng.beta(alpha[lv - 1], beta[lv - 1]) for lv in levels]
        return levels[int(np.argmax(draws))]

    def belief(self, prior: list[float] | None = None) -> list[float]:
        """Posterior mean of P(in flow) for each level 1..n."""
        alpha, beta = self._posterior(prior)
        return [round(a / (a + b), 3) for a, b in zip(alpha, beta)]
