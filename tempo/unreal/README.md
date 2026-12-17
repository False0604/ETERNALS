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
| Player starts a run | `StartSession(PlayerName, bConsent)`, then wait for `OnSessionStarted(Difficulty)`. Ask for consent once (see section 7) |
| Wave starts | `BeginWave()` |
| Player fires | `RecordShot(bHit)` |
| Player takes damage | `RecordDamage(Amount, MaxHealth)` |
| An enemy enters view (AI Perception / `WasRecentlyRendered`) | `RecordEnemySpotted()` |
| Player first shoots at that enemy | `RecordEnemyEngaged()` |
| Every tick (or a 0.1 s timer) | `RecordMovement(PlayerLocation, IsNearCover(Player), DeltaSeconds)` |
| Player dies | `RecordPlayerDeath(Location, KillerType)`, where KillerType is e.g. `shooter`, `rusher` or `elite` |
| Wave ends (30 s, or on death) | `EndWave(bSurvived)`, then wait for `OnDifficultyChanged(Difficulty, Result)` |
| Optional: damage with a known source | `RecordDamageFrom(Amount, MaxHealth, EnemyType)` instead of `RecordDamage` (feeds "which enemy hurts you most" tips) |
| Optional: a headshot | `RecordHeadshot()`, and set `bReportHeadshots=True` in `DefaultGame.ini` |
| Every 2–3 waves, between waves | a one-tap prompt "Too easy / About right / Too hard" → `SubmitWaveRating(WaveNumber, "too_easy" \| "about_right" \| "too_hard")` |
| End of a session | 2–3 sliders rated 1–7 → `SubmitQuestionnaire({"challenge_skill": 6, "absorbed": 5, "frustrated": 2})` |

Time to first damage is measured automatically from `RecordDamage` and `RecordDamageFrom`.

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

After the surveys come in, check how well "in flow" matches what players said:

```powershell
Invoke-RestMethod http://localhost:8000/api/flow_check
```

Each player's own answers also tune their flow band after 6 answers. That happens automatically.

## 7. Privacy

- Ask once, before the first session, whether the player agrees to their play data being stored to improve the game. Pass the answer as `bConsent`. With `false`, the game still adapts, but the server keeps that player in memory only and writes nothing to disk.
- Use a nickname, not a real name, for `PlayerName`.
- Put a "Delete my data" button in the settings that calls `ForgetMe()`. It removes every stored wave, survey and session for that player.

## 8. Bot players

`python -m ai.bot_client` (from `tempo/`, with the server running) plays simulated bots through the same HTTP API the plugin uses: waves, surveys and tips. Use it to smoke-test the server before a playtest.

In-engine bots are a later step: Epic's **Learning Agents** plugin (UE5, experimental) trains agents by reinforcement or imitation learning. The plan is to record a few human playtests, train an imitation policy per skill band, and let those bots play waves through this subsystem. That would test the full game → server → difficulty loop inside Unreal. It needs the engine installed, so it hasn't been started.

Note: this plugin has not been compiled here (Unreal is not installed on the dev machine). It uses only standard UE5 modules (HTTP, Json). Report any compile error and it is a quick fix.
