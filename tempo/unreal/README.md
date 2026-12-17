# Tempo adaptive difficulty: Unreal Engine 5 integration

`TempoAdaptive` is a small C++ plugin. It sends each 30 s combat wave's telemetry to the Tempo server. The server analyses the wave, updates the player's profile, and returns the next wave's difficulty: enemies, aim, damage and a challenge. The plugin exposes everything to Blueprints.

```
Player plays a wave ──► plugin records telemetry ──► POST /api/wave
        ▲                                                  │
        │                      server: flow check, neural player model,
        │                      Thompson sampling, stores the wave (SQLite)
        │                                                  ▼
 apply FTempoDifficulty  ◄── OnDifficultyChanged ◄── next level + settings
```

## 1. Install

1. Copy `TempoAdaptive/` into your project's `Plugins/` folder (create the folder if needed).
2. Your project must be a C++ project. If it is Blueprint-only, use **Tools > New C++ Class** once to convert it.
3. Regenerate project files, build, and open the editor. Then enable **Edit > Plugins > Tempo Adaptive Difficulty**.
4. Start the server (from `tempo/`):
   ```powershell
   .\.venv\Scripts\python -m uvicorn server.app:app --port 8000
   ```
5. Optional: change the server address in `Config/DefaultGame.ini`:
   ```ini
   [/Script/TempoAdaptive.TempoAdaptiveSubsystem]
   ServerUrl=http://localhost:8000
   CmPerArenaUnit=2.5
   HeatmapMin=(X=-5000,Y=-5000)
   HeatmapMax=(X=5000,Y=5000)
   ```

## 2. Wire it up (Blueprint)

Get the subsystem anywhere with **Get Game Instance Subsystem → Tempo Adaptive Subsystem**.

| When | Call |
|---|---|
| Player starts a run | `StartSession(PlayerName)`, then wait for `OnSessionStarted(Difficulty)` |
| Wave starts | `BeginWave()` |
| Player fires | `RecordShot(bHit)` |
| Player takes damage | `RecordDamage(Amount, MaxHealth)` |
| An enemy enters view (AI Perception / `WasRecentlyRendered`) | `RecordEnemySpotted()` |
| Player first shoots at that enemy | `RecordEnemyEngaged()` |
| Every tick (or a 0.1 s timer) | `RecordMovement(PlayerLocation, IsNearCover(Player), DeltaSeconds)` |
| Player dies | `RecordPlayerDeath(Location, KillerType)`, where KillerType is e.g. `shooter`, `rusher` or `elite` |
| Wave ends (30 s, or on death) | `EndWave(bSurvived)`, then wait for `OnDifficultyChanged(Difficulty, Result)` |

`EndWave` never blocks. If the server is down, a local rule picks the next level (`Result.bOffline = true`), so the game keeps adapting offline.

## 3. Apply the difficulty (4B: enemies, challenges, difficulty)

`FTempoDifficulty` fields and what to drive with them:

| Field | Level 1 → 5 | Drive |
|---|---|---|
| `EnemyMoveSpeedCms` | 250 → 530 | enemy `CharacterMovement.MaxWalkSpeed` |
| `EnemyAccuracy` | 0.15 → 0.46 | chance an enemy shot hits (or its aim spread) |
| `DamagePerHit` | 4% → 12% | damage per enemy hit = `DamagePerHit × PlayerMaxHealth` |
| `MaxAlive` | 4 → 12 | spawner cap |
| `SpawnInterval` | 1.6 → 0.5 s | spawner timer |
| `ReactionDelayS` | 1.0 → 0.3 s | delay between an enemy seeing the player and firing |
| `FlankChance` | 0 → 0.5 | share of enemies whose behaviour tree takes a flank route |
| `EliteRatio` | 0 → 0.2 | share of spawns that are elites |
| `EnemyHP` | 1 → 3 | hits to kill |
| `ShooterRatio` | 0 → 0.4 | share of ranged enemies; the rest rush |
| `PickupRate` | 0.30 → 0.05 | health pickups per wave-second |
| `Challenge` | none / hold_zone / headshots / no_pickups | optional wave objective shown to the player |

Apply the new values at the start of the next wave, not mid-wave. Otherwise the telemetry mixes two difficulty levels.

## 4. Debug HUD (recommended for the demo)

Show `GetLevel()` and, from `OnDifficultyChanged`, `Result.bInFlow` and the five `Result.Belief` values (the model's chance of flow at each level) as bars. This is the "their level moves on screen as they play" moment from the plan.

## 5. Units

- **Movement:** the model was trained on a 2D arena scale. `CmPerArenaUnit = 2.5` maps a 5 m/s run to about 200 units/s, which matches the training range. The model was also trained with random per-player telemetry scaling and missing stats, so exact calibration is not critical.
- **Reaction time:** sends 0 when no enemy was engaged, and the server treats 0 as "not reported".
- **Damage:** `damage_taken_ratio` is the total damage in the wave divided by max health, capped at 1. Healing does not subtract.

## 6. After playtests: continuous improvement

Every wave is stored in `tempo/server/tempo.db`. After a session with at least 5 players:

```powershell
.\.venv\Scripts\python -m ai.finetune
```

This fine-tunes the model on the real waves and keeps the new weights only if they predict held-out real players better. The old weights are kept in `player_gru_prev.pt`. To load the new weights without a restart, run:

```powershell
Invoke-RestMethod -Method Post http://localhost:8000/api/admin/reload_model
```

Note: this plugin has not been compiled here (Unreal is not installed on the dev machine). It uses only standard UE5 modules (HTTP, Json). Report any compile error and it is a quick fix.
