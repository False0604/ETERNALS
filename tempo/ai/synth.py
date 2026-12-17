"""Synthetic player session generator for Tempo (P4).

These are SYNTHETIC sessions, not real players. Each session has the same keys
as analytics.session_features, plus "archetype" (the true label, used only to
check the clustering).

Accuracy follows REAL players: when data/processed/reference.json exists
(python -m ai.real_data), each session's accuracy is a real-player percentile
(Call of Duty: MW leaderboard, 688 players). The percentile ranges follow the
real clusters in ai/real_data.cluster_real: cautious players are the most
accurate, aggressive the least, struggling in between. Without the file the
original synthetic ranges are used.
"""

from __future__ import annotations

import numpy as np

from ai.real_data import quantile, reference

ARCHETYPES = ("aggressive", "cautious", "struggling")
# Beta(a, b) over the real accuracy percentile, per archetype (means 0.29, 0.63, 0.35)
ACC_PERCENTILE = {"aggressive": (2.5, 6.0), "cautious": (6.0, 3.5), "struggling": (3.0, 5.5)}
# original synthetic accuracy: normal(mean, sd), clipped
ACC_SYNTH = {"aggressive": (0.34, 0.06, 0.12, 0.60), "cautious": (0.58, 0.08, 0.30, 0.88),
             "struggling": (0.36, 0.08, 0.12, 0.65)}


def _accuracy(rng: np.random.Generator, archetype: str) -> float:
    if reference() is not None:
        return quantile("accuracy", float(rng.beta(*ACC_PERCENTILE[archetype])))
    m, s, lo, hi = ACC_SYNTH[archetype]
    return float(np.clip(rng.normal(m, s), lo, hi))


def make_sessions(n: int = 300, seed: int = 0) -> list[dict]:
    """Generate `n` synthetic player feature dicts across 3 archetypes.

    Archetypes:
    - Aggressive: high speed_px_s, low accuracy, fast reaction, low wall_time_ratio
    - Cautious: high wall_time_ratio, slow avg_reaction_ms, lower speed_px_s
    - Struggling: high dmg_per_min, lower accuracy, slower reaction
    """
    rng = np.random.default_rng(seed)
    counts = [n // 3, n // 3, n - 2 * (n // 3)]
    sessions: list[dict] = []

    # Aggressive: fast movement, sprays shots (low accuracy), low wall hugging
    for _ in range(counts[0]):
        sessions.append({
            "accuracy": _accuracy(rng, "aggressive"),
            "avg_reaction_ms": float(np.clip(rng.lognormal(np.log(310), 0.14), 180.0, 600.0)),
            "dmg_per_min": float(np.clip(rng.lognormal(np.log(0.75), 0.28), 0.15, 2.2)),
            "wall_time_ratio": float(np.clip(rng.beta(2.0, 14.0), 0.02, 0.35)),
            "speed_px_s": float(np.clip(rng.normal(245.0, 25.0), 160.0, 340.0)),
            "archetype": "aggressive",
        })

    # Cautious: hugs walls, slower reaction, slower movement, steadier aim
    for _ in range(counts[1]):
        sessions.append({
            "accuracy": _accuracy(rng, "cautious"),
            "avg_reaction_ms": float(np.clip(rng.lognormal(np.log(540), 0.15), 320.0, 950.0)),
            "dmg_per_min": float(np.clip(rng.lognormal(np.log(0.55), 0.26), 0.10, 1.8)),
            "wall_time_ratio": float(np.clip(rng.beta(6.5, 9.5), 0.18, 0.70)),
            "speed_px_s": float(np.clip(rng.normal(130.0, 20.0), 65.0, 200.0)),
            "archetype": "cautious",
        })

    # Struggling: takes heavy damage, lower accuracy, slower reaction
    for _ in range(counts[2]):
        sessions.append({
            "accuracy": _accuracy(rng, "struggling"),
            "avg_reaction_ms": float(np.clip(rng.lognormal(np.log(510), 0.18), 280.0, 950.0)),
            "dmg_per_min": float(np.clip(rng.lognormal(np.log(1.65), 0.24), 0.90, 3.5)),
            "wall_time_ratio": float(np.clip(rng.beta(3.0, 10.0), 0.05, 0.50)),
            "speed_px_s": float(np.clip(rng.normal(150.0, 24.0), 75.0, 230.0)),
            "archetype": "struggling",
        })

    rng.shuffle(sessions)
    return sessions
