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

Three optional rules, all off by default (measured in ai/bench.py):
  - hold: after the level changes, stay at the new level for at least this
    many waves (unless the two-deaths rule fires). Limits visible
    "rubber-banding" (Pfau et al., CHI 2020).
  - change detection: a one-sided CUSUM on in-flow outcomes at the played
    level. When a level that used to be in flow keeps missing, the player has
    changed (fatigue, tilt, a sudden jump in skill), so old evidence is cut to
    CHANGE_KEEP of its weight.
  - pacing: a build-up, build-up, peak, relax cycle over 4 waves (after the
    Left 4 Dead AI Director). On peak waves the chosen level moves up one, on
    relax waves down one, always within current +/- 1.
The flow band can also be set per player (ai/flow_check.py fits it from the
player's own "too easy / about right / too hard" answers).

Method follows the per-segment Beta/Thompson setup in arXiv 1510.07889.
The 20 to 70% health-loss band is our own choice, not a value from the
literature.
"""
from __future__ import annotations

import numpy as np
from scipy.special import betaln, xlog1py, xlogy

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
CHANGE_K = 0.15      # CUSUM slack: misses below this rate above expectation are ignored
CHANGE_H = 1.2       # CUSUM threshold (k, h and keep: best of a small grid in ai/bench.py, seed 5)
CHANGE_KEEP = 0.0    # weight old evidence keeps after a detected change
PACING_CYCLE = (0, 0, 1, -1)   # level offset by wave number: build, build, peak, relax
_GRID = np.linspace(0.0, 1.0, 2001)
_STEP = _GRID[1] - _GRID[0]


def argmax_probs(alphas: list[float], betas: list[float]) -> list[float]:
    """P(draw i is the largest) for independent Beta(alphas[i], betas[i]) draws.
    This is the chance Thompson sampling picks each option:
    integral of pdf_i(x) * prod_{j != i} cdf_j(x) dx, on a fine grid.
    Needs every parameter >= 1, which FlowBandit guarantees (evidence starts at
    1 and discounting shrinks toward 1)."""
    a = np.asarray(alphas, dtype=float)[:, None]
    b = np.asarray(betas, dtype=float)[:, None]
    pdf = np.exp(xlogy(a - 1, _GRID) + xlog1py(b - 1, -_GRID) - betaln(a, b))
    steps = (pdf[:, 1:] + pdf[:, :-1]) * (0.5 * _STEP)
    cdf = np.concatenate([np.zeros((len(pdf), 1)), np.cumsum(steps, axis=1)], axis=1)
    cdf /= cdf[:, -1:]
    others = np.ones_like(cdf)
    for i in range(len(alphas)):   # product of the other options' cdfs
        for j in range(len(alphas)):
            if j != i:
                others[i] *= cdf[j]
    out = np.trapezoid(pdf * others, _GRID, axis=1)
    return (out / out.sum()).tolist()


def flow_direction(survived: bool, damage_taken_ratio: float, low: float = FLOW_LOW,
                   high: float = FLOW_HIGH) -> str:
    """"too_easy", "in_flow" or "too_hard": the same three answers players give
    in the flow check (ai/flow_check.py)."""
    if survived and damage_taken_ratio < low:
        return "too_easy"
    if survived and damage_taken_ratio <= high:
        return "in_flow"
    return "too_hard"


def is_in_flow(survived: bool, damage_taken_ratio: float, low: float = FLOW_LOW, high: float = FLOW_HIGH) -> bool:
    return flow_direction(survived, damage_taken_ratio, low, high) == "in_flow"


class FlowBandit:
    def __init__(self, n_levels: int = 5, start: int = 3, seed: int | None = None,
                 share: float = SHARE, discount: float = DISCOUNT, prior_strength: float = PRIOR_STRENGTH,
                 hold: int = 0, change: bool = False, pacing: bool = False):
        if not 1 <= start <= n_levels:
            raise ValueError("start must be between 1 and n_levels")
        if not 0 < discount <= 1:
            raise ValueError("discount must be in (0, 1]")
        self.n = n_levels
        self.start = start
        self.share = share
        self.discount = discount
        self.prior_strength = prior_strength
        self.hold = hold
        self.change = change
        self.pacing = pacing
        self.alpha = [1.0] * n_levels   # in-flow evidence + 1, index 0 = level 1
        self.beta = [1.0] * n_levels    # not-in-flow evidence + 1
        self.rng = np.random.default_rng(seed)
        self.last_level: int | None = None
        self.run = 0          # waves played in a row at last_level
        self.cusum = 0.0
        self.changes = 0      # how many times a change was detected

    def _check(self, level: int) -> None:
        if not 1 <= level <= self.n:
            raise ValueError(f"level must be between 1 and {self.n}, got {level}")

    def update(self, level: int, in_flow: bool, survived: bool | None = None,
               damage_taken_ratio: float | None = None, flow_low: float = FLOW_LOW) -> None:
        """Record one wave. survived and damage_taken_ratio are optional; without
        them the miss direction is unknown and nothing is shared. flow_low is the
        player's own lower band edge, if ai/flow_check.py fitted one."""
        self._check(level)
        i = level - 1
        self.run = self.run + 1 if level == self.last_level else 1
        self.last_level = level
        if self.change:
            expected = self.alpha[i] / (self.alpha[i] + self.beta[i])
            self.cusum = max(0.0, self.cusum + expected - float(in_flow) - CHANGE_K)
            if self.cusum > CHANGE_H:
                self.alpha = [1 + (a - 1) * CHANGE_KEEP for a in self.alpha]
                self.beta = [1 + (b - 1) * CHANGE_KEEP for b in self.beta]
                self.cusum = 0.0
                self.changes += 1
        if self.discount < 1:
            self.alpha = [1 + (a - 1) * self.discount for a in self.alpha]
            self.beta = [1 + (b - 1) * self.discount for b in self.beta]
        if in_flow:
            self.alpha[i] += 1
            return
        self.beta[i] += 1
        if not self.share or survived is None or damage_taken_ratio is None:
            return
        too_easy = survived and damage_taken_ratio < flow_low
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

    def _fixed(self, current: int, recent_deaths: int) -> int | None:
        """The level when a rule decides it outright, else None."""
        if recent_deaths >= DEATHS_TO_FORCE_DOWN:
            return max(1, current - 1)
        if self.hold and current == self.last_level and self.run < self.hold:
            return current
        return None

    def _paced(self, level: int, current: int, wave_no: int | None) -> int:
        if not self.pacing or wave_no is None:
            return level
        moved = level + PACING_CYCLE[(wave_no - 1) % len(PACING_CYCLE)]
        return moved if moved in self.candidates(current) else level

    def next_level(self, current: int, recent_deaths: int, prior: list[float] | None = None,
                   wave_no: int | None = None) -> int:
        """prior: optional P(in flow) per level from the neural player model
        (ai/player_model.py). It counts as `prior_strength` waves of evidence.
        wave_no: number of the wave being chosen; only pacing uses it."""
        self._check(current)
        fixed = self._fixed(current, recent_deaths)
        if fixed is not None:
            return fixed
        alpha, beta = self._posterior(prior)
        levels = self.candidates(current)
        draws = [self.rng.beta(alpha[lv - 1], beta[lv - 1]) for lv in levels]
        return self._paced(levels[int(np.argmax(draws))], current, wave_no)

    def choice_probs(self, current: int, recent_deaths: int, prior: list[float] | None = None,
                     wave_no: int | None = None) -> dict[int, float]:
        """The chance next_level() returns each level, from the same state. Logged
        with every decision so other policies can be scored offline (ai/ope.py)."""
        self._check(current)
        fixed = self._fixed(current, recent_deaths)
        if fixed is not None:
            return {fixed: 1.0}
        alpha, beta = self._posterior(prior)
        levels = self.candidates(current)
        probs = argmax_probs([alpha[lv - 1] for lv in levels], [beta[lv - 1] for lv in levels])
        out: dict[int, float] = {}
        for lv, p in zip(levels, probs):
            to = self._paced(lv, current, wave_no)
            out[to] = out.get(to, 0.0) + p
        return out

    def describe(self, with_prior: bool, model: str = "none") -> str:
        """Policy id stored with each logged decision."""
        strength = self.prior_strength if with_prior else 0
        extra = "".join(f" {k}={v}" for k, v in (("hold", self.hold), ("change", self.change),
                                                 ("pacing", self.pacing)) if v)
        return (f"flowbandit share={self.share} discount={self.discount} "
                f"prior_strength={strength} model={model if with_prior else 'none'}{extra}")

    def belief(self, prior: list[float] | None = None) -> list[float]:
        """Posterior mean of P(in flow) for each level 1..n."""
        alpha, beta = self._posterior(prior)
        return [round(a / (a + b), 3) for a, b in zip(alpha, beta)]
