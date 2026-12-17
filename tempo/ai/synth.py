"""Synthetic sessions for training the playstyle clusters. Owner: P4.

These are SYNTHETIC sessions, not real players. Three archetypes:
  aggressive  = high movement speed, low accuracy, fast reactions
  cautious    = lots of time near walls, slow reactions, accurate, low damage
  struggling  = takes heavy damage, low accuracy, slow reactions

Each session has the same keys as analytics.session_features, plus
"archetype" (the true label, used only to check the clustering).
Skewed features (reaction time, damage per minute, speed) are drawn from
log-normal distributions so the log-transform in analytics.py has a purpose.
"""
from __future__ import annotations

import numpy as np

ARCHETYPES = ("aggressive", "cautious", "struggling")

# per archetype: accuracy (beta a, b), reaction ms (median, sigma),
# dmg_per_min (median, sigma), wall_time_ratio (beta a, b), speed px/s (median, sigma)
_PARAMS = {
    "aggressive": {"acc": (7, 11), "react": (330, 0.18), "dmg": (1.0, 0.25), "wall": (2, 22), "speed": (230, 0.15)},
    "cautious":   {"acc": (12, 9), "react": (560, 0.18), "dmg": (0.55, 0.25), "wall": (8, 16), "speed": (120, 0.2)},
    "struggling": {"acc": (5, 12), "react": (600, 0.2), "dmg": (1.7, 0.2), "wall": (4, 20), "speed": (150, 0.2)},
}


def _one(rng: np.random.Generator, archetype: str) -> dict:
    p = _PARAMS[archetype]
    return {
        "accuracy": round(float(rng.beta(*p["acc"])), 3),
        "avg_reaction_ms": round(float(rng.lognormal(np.log(p["react"][0]), p["react"][1])), 1),
        "dmg_per_min": round(float(rng.lognormal(np.log(p["dmg"][0]), p["dmg"][1])), 3),
        "wall_time_ratio": round(float(rng.beta(*p["wall"])), 3),
        "speed_px_s": round(float(rng.lognormal(np.log(p["speed"][0]), p["speed"][1])), 1),
        "archetype": archetype,
    }


def make_sessions(n: int = 300, seed: int = 0) -> list[dict]:
    rng = np.random.default_rng(seed)
    labels = [ARCHETYPES[i % len(ARCHETYPES)] for i in range(n)]
    rng.shuffle(labels)
    return [_one(rng, a) for a in labels]
