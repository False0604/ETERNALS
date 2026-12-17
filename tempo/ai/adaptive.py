"""Adaptive difficulty engine. Owner: P3.

Thompson sampling over difficulty levels, one Beta(1, 1) prior per level per
player. The reward for a wave is 1 when the wave was in flow (the player
survived and lost 20 to 70% of their health), else 0.

Choosing the next level:
  - two or more deaths in a row force the level down by 1
  - otherwise draw one sample from the Beta posterior of current - 1, current
    and current + 1 (clipped to the valid range) and play the highest draw

Method follows the per-segment Beta/Thompson setup in arXiv 1510.07889.
The 20 to 70% health-loss band is our own choice, not a value from the
literature.
"""
from __future__ import annotations

import numpy as np

FLOW_LOW = 0.2
FLOW_HIGH = 0.7
DEATHS_TO_FORCE_DOWN = 2


def is_in_flow(survived: bool, damage_taken_ratio: float) -> bool:
    return survived and FLOW_LOW <= damage_taken_ratio <= FLOW_HIGH


class FlowBandit:
    def __init__(self, n_levels: int = 5, start: int = 3, seed: int | None = None):
        if not 1 <= start <= n_levels:
            raise ValueError("start must be between 1 and n_levels")
        self.n = n_levels
        self.start = start
        self.alpha = [1.0] * n_levels   # in-flow waves + 1, index 0 = level 1
        self.beta = [1.0] * n_levels    # not-in-flow waves + 1
        self.rng = np.random.default_rng(seed)

    def _check(self, level: int) -> None:
        if not 1 <= level <= self.n:
            raise ValueError(f"level must be between 1 and {self.n}, got {level}")

    def update(self, level: int, in_flow: bool) -> None:
        self._check(level)
        if in_flow:
            self.alpha[level - 1] += 1
        else:
            self.beta[level - 1] += 1

    def candidates(self, current: int) -> list[int]:
        self._check(current)
        return [lv for lv in (current - 1, current, current + 1) if 1 <= lv <= self.n]

    def next_level(self, current: int, recent_deaths: int) -> int:
        self._check(current)
        if recent_deaths >= DEATHS_TO_FORCE_DOWN:
            return max(1, current - 1)
        levels = self.candidates(current)
        draws = [self.rng.beta(self.alpha[lv - 1], self.beta[lv - 1]) for lv in levels]
        return levels[int(np.argmax(draws))]

    def belief(self) -> list[float]:
        """Posterior mean of P(in flow) for each level 1..n."""
        return [round(a / (a + b), 3) for a, b in zip(self.alpha, self.beta)]
