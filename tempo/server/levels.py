"""Shared difficulty table (see HANDOFF.md). Do not change without telling the team.

The first five fields are the original contract (2D arena). The rest are
additive settings for the Unreal 3D shooter (4B "adjusts enemies, challenges
and game difficulty"); clients that do not know them ignore them.

3D fields:
  enemy_move_speed_cms   enemy run speed, Unreal units (cm) per second
  enemy_accuracy         chance an enemy shot hits a standing player
  damage_per_hit         share of the player's max health one hit removes
  max_alive              enemies alive at once
  reaction_delay_s       how long an enemy waits after seeing the player before firing
  flank_chance           chance a new enemy tries to flank instead of pushing straight
  elite_ratio            share of spawns that are elites (more HP, better aim)
  challenge              optional wave objective the game can show
"""

BASE = {
    1: {"enemy_speed": 60,  "spawn_interval": 1.6,  "enemy_hp": 1, "shooter_ratio": 0.0, "pickup_rate": 0.30},
    2: {"enemy_speed": 90,  "spawn_interval": 1.3,  "enemy_hp": 1, "shooter_ratio": 0.1, "pickup_rate": 0.22},
    3: {"enemy_speed": 120, "spawn_interval": 1.0,  "enemy_hp": 2, "shooter_ratio": 0.2, "pickup_rate": 0.15},
    4: {"enemy_speed": 150, "spawn_interval": 0.75, "enemy_hp": 2, "shooter_ratio": 0.3, "pickup_rate": 0.10},
    5: {"enemy_speed": 180, "spawn_interval": 0.5,  "enemy_hp": 3, "shooter_ratio": 0.4, "pickup_rate": 0.05},
}

SHOOTER_3D = {
    1: {"enemy_move_speed_cms": 250, "enemy_accuracy": 0.15, "damage_per_hit": 0.04, "max_alive": 4,
        "reaction_delay_s": 1.00, "flank_chance": 0.00, "elite_ratio": 0.00, "challenge": "none"},
    2: {"enemy_move_speed_cms": 320, "enemy_accuracy": 0.22, "damage_per_hit": 0.06, "max_alive": 6,
        "reaction_delay_s": 0.80, "flank_chance": 0.10, "elite_ratio": 0.00, "challenge": "none"},
    3: {"enemy_move_speed_cms": 390, "enemy_accuracy": 0.30, "damage_per_hit": 0.08, "max_alive": 8,
        "reaction_delay_s": 0.60, "flank_chance": 0.20, "elite_ratio": 0.05, "challenge": "hold_zone"},
    4: {"enemy_move_speed_cms": 460, "enemy_accuracy": 0.38, "damage_per_hit": 0.10, "max_alive": 10,
        "reaction_delay_s": 0.45, "flank_chance": 0.35, "elite_ratio": 0.10, "challenge": "headshots"},
    5: {"enemy_move_speed_cms": 530, "enemy_accuracy": 0.46, "damage_per_hit": 0.12, "max_alive": 12,
        "reaction_delay_s": 0.30, "flank_chance": 0.50, "elite_ratio": 0.20, "challenge": "no_pickups"},
}

LEVELS = {lv: {**BASE[lv], **SHOOTER_3D[lv]} for lv in BASE}
START_LEVEL = 3
