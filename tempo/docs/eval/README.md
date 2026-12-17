# Simulated-player evaluation

**All players here are simulated, not real people.** Each plays 30 waves. A wave is in flow if the player survived and lost 20-70% of their health. The band is our own choice, not a value from the literature.

## Plan players (novice, average, expert), fixed level 3 vs the adaptive engine

| Simulated player | Fixed level 3 | Adaptive engine |
|---|---|---|
| Novice | 16% | 61% |
| Average | 69% | 65% |
| Expert | 2% | 62% |

30 waves each, averaged over 2,000 simulated players per type. The skill and growth model are from the team plan.

## Any playstyle

| Simulated players | Fixed 3 | Plain Thompson | Tuned bandit | Adaptive engine | Oracle |
|---|---|---|---|---|---|
| 20,000 unseen playstyles | 30% | 44% | 49% | 59% | 62% |
| 20,000 outside training range | 19% | 35% | 40% | 49% | 51% |

- **Adaptive engine:** Thompson sampling, with a GRU player model's prediction used as the prior.
- **Oracle:** knows each simulated player's true flow chance, so it is an upper bound and not a usable policy.
- **Outside training range:** every player trait range is stretched 35% beyond what the model trained on.
- **Telemetry:** distorted per player, with some stats missing, as real game telemetry will be.
- **Win rate:** the adaptive engine beats the tuned bandit for 81% of unseen players.

## Honest notes

- Fixed level 3 suits the average simulated player by construction, and it ignores the "two deaths force the level down" rule. That is why it edges ahead for that one player type.
- Real players will differ from the simulator. `ai/finetune.py` retrains on real stored waves and keeps the update only if it predicts held-out real players better.

Charts: `1_headline_fixed_vs_adaptive.png`, `2_level_over_time.png`, `3_any_playstyle.png`.
Regenerate: `python -m ai.eval_neural` (GPU), then `python -m ai.slide_charts`.
