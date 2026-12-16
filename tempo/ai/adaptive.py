"""Adaptive difficulty engine. Owner: P3.

TODO (P3): replace the stub logic with Thompson sampling:
  - Beta(1, 1) prior per level, update with in_flow as the reward
  - sample only within current - 1 .. current + 1
  - force current - 1 after 2 deaths in a row
"""


def is_in_flow(survived: bool, damage_taken_ratio: float) -> bool:
    return survived and 0.2 <= damage_taken_ratio <= 0.7


class FlowBandit:
    def __init__(self, n_levels: int = 5, start: int = 3):
        self.n = n_levels
        self.start = start
        self.alpha = [1.0] * n_levels   # successes + 1, index 0 = level 1
        self.beta = [1.0] * n_levels    # failures + 1

    def update(self, level: int, in_flow: bool) -> None:
        if in_flow:
            self.alpha[level - 1] += 1
        else:
            self.beta[level - 1] += 1

    def next_level(self, current: int, recent_deaths: int) -> int:
        # STUB: keeps the level unchanged. Replace with Thompson sampling.
        return current

    def belief(self) -> list[float]:
        return [round(a / (a + b), 3) for a, b in zip(self.alpha, self.beta)]
