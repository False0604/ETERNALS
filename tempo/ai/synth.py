"""Synthetic sessions for training the playstyle clusters (METHODOLOGY.md section 6).

Three archetypes. These are synthetic, not real players.
  Speedrunner : fast and direct, sprints a lot, gets hit more
  Explorer    : wanders, talks to NPCs, rarely idle
  Lost        : idles, sweeps the camera, times out
"""
import numpy as np

FEATURES = ["pace", "efficiency", "hits_per_min", "idle_ratio", "yaw_per_s",
            "sprint_ratio", "talks_per_min", "timeouts"]

# mean, sd per feature; timeouts is a Poisson rate
ARCHETYPES = {
    "Speedrunner": {"pace": (0.80, 0.08), "efficiency": (0.75, 0.08), "hits_per_min": (1.2, 0.4),
                    "idle_ratio": (0.04, 0.02), "yaw_per_s": (25, 6), "sprint_ratio": (0.75, 0.10),
                    "talks_per_min": (0.10, 0.10), "timeouts": 0.1},
    "Explorer":    {"pace": (0.45, 0.10), "efficiency": (0.45, 0.10), "hits_per_min": (0.5, 0.3),
                    "idle_ratio": (0.08, 0.04), "yaw_per_s": (35, 8), "sprint_ratio": (0.30, 0.10),
                    "talks_per_min": (1.5, 0.5), "timeouts": 0.4},
    "Lost":        {"pace": (0.30, 0.08), "efficiency": (0.30, 0.08), "hits_per_min": (0.8, 0.4),
                    "idle_ratio": (0.30, 0.08), "yaw_per_s": (60, 12), "sprint_ratio": (0.15, 0.08),
                    "talks_per_min": (0.6, 0.4), "timeouts": 1.5},
}
BOUNDED = {"pace", "efficiency", "idle_ratio", "sprint_ratio"}


def make_sessions(n: int = 300, seed: int = 0, with_label: bool = False) -> list[dict]:
    rng = np.random.default_rng(seed)
    names = list(ARCHETYPES)
    out = []
    for i in range(n):
        label = names[i % len(names)]
        spec = ARCHETYPES[label]
        s = {}
        for f in FEATURES:
            if f == "timeouts":
                s[f] = int(rng.poisson(spec[f]))
            else:
                v = rng.normal(*spec[f])
                s[f] = float(np.clip(v, 0, 1) if f in BOUNDED else max(v, 0.0))
        if with_label:
            s["_label"] = label
        out.append(s)
    return out
