"""Difficulty tiers for the 3D city game (METHODOLOGY.md section 4).

Map size and shard count still follow LEVELS in game3d/src/levels.js.
A tier only sets hazards, the clock and how much NPCs help.
"""

N_TIERS = 5
START_TIER = 3
TIME_BASE_S = 30

TIERS = {
    1: {"cars": 8,  "car_speed": 6,  "hit_penalty_s": 3, "time_per_shard_s": 40, "hint_level": 2},
    2: {"cars": 12, "car_speed": 8,  "hit_penalty_s": 4, "time_per_shard_s": 32, "hint_level": 2},
    3: {"cars": 18, "car_speed": 10, "hit_penalty_s": 5, "time_per_shard_s": 26, "hint_level": 1},
    4: {"cars": 24, "car_speed": 12, "hit_penalty_s": 6, "time_per_shard_s": 22, "hint_level": 1},
    5: {"cars": 30, "car_speed": 14, "hit_penalty_s": 8, "time_per_shard_s": 18, "hint_level": 0},
}


def clamp_tier(t: int) -> int:
    return max(1, min(N_TIERS, int(t)))


def params(tier: int) -> dict:
    """Parameters the game applies. time_limit_s = time_base_s + shards * time_per_shard_s."""
    return TIERS[clamp_tier(tier)] | {"time_base_s": TIME_BASE_S}


def time_limit(tier: int, shards: int) -> float:
    return TIME_BASE_S + shards * TIERS[clamp_tier(tier)]["time_per_shard_s"]
