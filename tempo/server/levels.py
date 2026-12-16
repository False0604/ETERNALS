"""Shared difficulty table (see HANDOFF.md). Do not change without telling the team."""

LEVELS = {
    1: {"enemy_speed": 60,  "spawn_interval": 1.6,  "enemy_hp": 1, "shooter_ratio": 0.0, "pickup_rate": 0.30},
    2: {"enemy_speed": 90,  "spawn_interval": 1.3,  "enemy_hp": 1, "shooter_ratio": 0.1, "pickup_rate": 0.22},
    3: {"enemy_speed": 120, "spawn_interval": 1.0,  "enemy_hp": 2, "shooter_ratio": 0.2, "pickup_rate": 0.15},
    4: {"enemy_speed": 150, "spawn_interval": 0.75, "enemy_hp": 2, "shooter_ratio": 0.3, "pickup_rate": 0.10},
    5: {"enemy_speed": 180, "spawn_interval": 0.5,  "enemy_hp": 3, "shooter_ratio": 0.4, "pickup_rate": 0.05},
}
START_LEVEL = 3
