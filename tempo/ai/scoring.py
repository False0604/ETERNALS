"""Segment performance score and flow label (METHODOLOGY.md section 3).

The weights and the flow band are our own design choices, calibrated on
simulated players. They are not values from the literature.
"""
import math

RUN_SPEED = 10.0      # m/s, matches RUN in game3d/src/main.js
DETOUR = 1.3          # road-grid detour allowance
WEIGHTS = {"pace": 0.35, "efficiency": 0.20, "safety": 0.25, "margin": 0.20}
FLOW_BAND = (0.4, 0.8)
FAIL_HITS = 3


def _clip(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def components(seg: dict) -> dict:
    dur = max(seg.get("duration_s", 0.0), 0.5)
    direct = max(seg.get("direct_m", 0.0), 0.0)
    walked = max(seg.get("walked_m", 0.0), direct, 0.1)
    t_ref = DETOUR * direct / RUN_SPEED
    hits_per_min = seg.get("hits", 0) / dur * 60
    limit = max(seg.get("time_limit_s", 1.0), 1.0)
    return {
        "pace": _clip(t_ref / dur),
        "efficiency": _clip(direct / walked),
        "safety": math.exp(-hits_per_min / 2),
        "margin": _clip(seg.get("time_left_s", 0.0) / limit),
    }


def is_failed(seg: dict) -> bool:
    return seg.get("end_reason") == "timeout" or seg.get("hits", 0) >= FAIL_HITS


def is_in_flow(score: float, failed: bool) -> bool:
    return (not failed) and FLOW_BAND[0] <= score <= FLOW_BAND[1]


def score_segment(seg: dict) -> dict:
    """Returns score S in [0, 1], its components, the failure flag and the flow label."""
    comp = components(seg)
    s = sum(WEIGHTS[k] * v for k, v in comp.items())
    failed = is_failed(seg)
    return {
        "score": round(s, 4),
        "components": {k: round(v, 4) for k, v in comp.items()},
        "failed": failed,
        "timeout": seg.get("end_reason") == "timeout",
        "in_flow": is_in_flow(s, failed),
    }
