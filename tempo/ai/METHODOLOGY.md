# Adaptive AI methodology (3D city game)

Status: draft for team sign-off. Replaces the arena-shooter sections of HANDOFF.md for the AI, server and telemetry.

## 1. Game changes needed from the game owner

The AI needs a way to fail and a few tunable hazards.

- **Timer.** Each level has a time limit set from the current tier. Running out of time is a failure and restarts the level.
- **Car hazards.** A car that hits the player knocks them back and costs `hit_penalty_s` seconds.
- **Live parameters.** Hazard parameters change at segment boundaries. The time limit is fixed when a level starts.
- **Telemetry.** The game sends one segment record (section 2) and applies the `params` that come back.
- **NPC lines.** Clicking a pedestrian calls `POST /api/npc`. While the call is pending, the game shows a "..." bubble.

## 2. Segment telemetry

A segment ends when a shard is collected, after 45 s without collecting one, or when the level ends (gate reached or timeout).

| Field | Meaning |
|---|---|
| `duration_s` | Segment length |
| `direct_m` | Straight-line distance from segment start to segment end |
| `walked_m` | Distance actually walked |
| `hits` | Car hits in this segment |
| `idle_s` | Seconds with speed under 0.3 m/s |
| `sprint_s` | Seconds spent running |
| `yaw_sweep_deg` | Total camera turning, used as a "looking around lost" signal |
| `npc_talks` | Pedestrian conversations started |
| `time_left_s`, `time_limit_s` | Level clock at segment end |
| `end_reason` | `shard`, `idle_cap`, `gate` or `timeout` |
| `hit_positions` | List of `{x, z}`, used for the heatmap |

## 3. Performance score and flow

All components lie between 0 and 1.

- Pace: `p = clip(t_ref / duration_s, 0, 1)`, where `t_ref = 1.3 * direct_m / run_speed`. The 1.3 factor allows for road-grid detours.
- Path efficiency: `e = clip(direct_m / walked_m, 0, 1)`
- Safety: `s = exp(-hits_per_min / 2)`
- Time margin: `m = time_left_s / time_limit_s`

`S = 0.35 p + 0.20 e + 0.25 s + 0.20 m`

A segment is **in flow** (reward 1) when it did not fail and `0.4 <= S <= 0.8`. Otherwise the reward is 0. A segment **fails** when `end_reason = timeout` or `hits >= 3`.

The weights and the band are our own choices, not values from the literature. They are calibrated on simulated players (section 7) and should be stated as such if a judge asks.

## 4. Difficulty tiers

| Tier | cars | car_speed m/s | hit_penalty_s | time_per_shard_s | hint_level |
|---|---|---|---|---|---|
| 1 | 8 | 6 | 3 | 40 | 2 (exact direction) |
| 2 | 12 | 8 | 4 | 32 | 2 |
| 3 | 18 | 10 | 5 | 26 | 1 (district hint) |
| 4 | 24 | 12 | 6 | 22 | 1 |
| 5 | 30 | 14 | 8 | 18 | 0 (flavour only) |

`time_limit_s = 30 + shards * time_per_shard_s`. Map size and shard count keep following `LEVELS` in `game3d/src/levels.js`.

## 5. Adaptive engine: discounted Thompson sampling with a skill-model prior

**Skill model** (Elo/IRT style, one per player):
- Expected score at tier `d`: `E(d) = sigmoid(1.2 (theta - d))`
- Update after each segment: `theta <- theta + K (S - E(d))`
- `K` decays from 0.6 to 0.2 over the first 10 segments, so early segments move the estimate more (as in Glicko).
- Start value: `theta = 3`.

**Prior from the skill model.** Before each decision, the skill model's flow probability for every tier, `q_d = P(0.4 <= E(d) + noise <= 0.8)`, becomes prior pseudo-counts:
`alpha0_d = 1 + 2 q_d`, `beta0_d = 1 + 2 (1 - q_d)`

**Discounted evidence.** Each tier keeps observed successes `a_d` and failures `b_d`. After every update, all counts are multiplied by `gamma = 0.9`, because player skill drifts and old evidence should fade.

**Decision.**
1. Draw `x_d ~ Beta(alpha0_d + a_d, beta0_d + b_d)` for each candidate tier `d` in {current - 1, current, current + 1}.
2. Pick the tier with the largest draw.

**Safety rails.**
- A timeout, or 2 failed segments in a row, forces the tier down by 1.
- The tier never moves by more than 1 per decision.

**Why the hybrid.** One playthrough gives only about 15 to 25 segments. The skill prior lets the bandit converge in a few segments. The Beta posterior still corrects the skill model when its score model is wrong. Reference for Thompson sampling in difficulty adjustment: arXiv 1510.07889.

## 6. Player profiling

- **Session features:** mean pace, path efficiency, hits per minute, idle ratio, yaw sweep per second, sprint ratio, NPC talks per minute, timeout count.
- **Pipeline:** log1p on the skewed features (hits, talks, idle, timeouts), then StandardScaler, then KMeans (k = 3, n_init = 10).
- **Training data:** 300 synthetic sessions from 3 archetypes:
  - **Speedrunner:** high pace and sprint, more hits.
  - **Explorer:** low efficiency, many NPC talks, low idle.
  - **Lost:** high idle and yaw sweep, timeouts.
- **Naming:** clusters are named from their centroids by rule.
- **Quality check:** report the silhouette score for k = 2 to 5. k is fixed at 3 for interpretability.
- **Coaching tips:** rules rank the player's weakest features, then only the stats JSON is sent to the Anthropic LLM, asking for 3 tips of at most 20 words each. On any error or a 3 s timeout, template tips are used. The response includes `source: "llm" | "template"`.
- **NPC dialogue:** `POST /api/npc` receives the player's tier, cluster, time left, and the bearing and distance to the nearest shard. The LLM writes one in-world line of at most 25 words. Its hint strength follows `hint_level`, so NPC help is a second, gentler difficulty lever. On failure, a template line with a compass direction is used.

## 7. Evaluation (simulated players, never called real users)

- **Simulated players:** novice, average and expert with `theta` = 1.5, 3.0 and 4.5, each improving by 0.03 per segment.
- **Outcome model:** `S = sigmoid(1.2 (theta - d)) + N(0, 0.08)`. Failure probability rises as `S` falls.
- **Policies compared:**
  - static tier 3
  - Elo-only (pick the tier where `E` is closest to 0.6)
  - Thompson sampling only
  - hybrid
- **Runs:** 40 segments, 20 seeds.
- **Metrics:** flow rate, segments until the tier settles within ±1 of the best tier, and cumulative regret against an oracle that knows the best tier.
- **Outputs:** `GET /api/eval` and the chart `ai/eval.png`.

## 8. API contract (replaces the arena endpoints)

- `POST /api/session {player_name}` returns `{session_id, player_id, tier, params, time_limit_s}`.
- `POST /api/segment {session_id, level, tier, seg_no, ...section 2 fields}` returns `{next_tier, params, in_flow, score, failed, belief[5], skill}`.
- `GET /api/player/{id}/profile` returns `{flow_rate, segments[], features, cluster, hit_positions[], skill_history[]}`.
- `GET /api/player/{id}/tips` returns `{tips[3], source}`.
- `POST /api/npc {player_id, npc_id, shard_bearing_deg, shard_dist_m, time_left_s}` returns `{line, source}`.
- `GET /api/eval` returns `{policies, players, flow_rate, settle_segments, regret, note}`.

## 9. Build order

1. Engine (`adaptive.py`) and simulation (`sim.py`), with tests showing a novice moves down and an expert moves up within 8 segments.
2. Contract, mocks and server endpoints.
3. Synthetic sessions, features and clustering.
4. Tips and NPC dialogue through the Anthropic LLM, with fallbacks.
5. Evaluation chart and a hand-off note for the game owner.
