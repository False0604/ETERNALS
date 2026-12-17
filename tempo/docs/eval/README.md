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

<!-- end of generated section: slide_charts.py keeps everything below this line -->

## Baselines, retention and rubber-banding (`python -m ai.bench`)

1,000 simulated players, up to 30 waves each. Players have continuous playstyles (as above) and two more effects. Half of them change suddenly mid-session, by 0.8–1.5 skill up or down. Each can also quit after any wave, and repeated too-hard or too-easy waves make that more likely. The quit model is our own assumption, not fitted to data.

| Policy | In flow | In-flow waves per player | Waves played | Quit early | Level changes / 10 waves | A→B→A flips / 10 waves |
|---|---|---|---|---|---|---|
| Fixed level 3 | 39% | 5.6 | 14.3 | 80% | 0 | 0 |
| Staircase (up after 2 easy, down after 1 hard) | 47% | 10.5 | 22.3 | 47% | 2.5 | 0.2 |
| OpenSkill rating vs level ratings | 52% | 11.3 | 21.9 | 50% | 1.6 | 0.5 |
| Vowpal Wabbit contextual bandit | 47% | 9.9 | 20.9 | 54% | 4.7 | 2.2 |
| Tuned bandit | 47% | 9.7 | 20.6 | 56% | 4.2 | 1.7 |
| **Adaptive engine** (tuned + GRU prior) | **53%** | **12.2** | **23.1** | **44%** | 3.2 | 1.2 |
| Adaptive engine + hold 2 waves | 51% | 11.2 | 22.0 | 48% | 2.4 | 0.0 |
| Adaptive engine + change detection | 53% | 12.2 | 23.1 | 44% | 3.2 | 1.2 |
| Adaptive engine + pacing | 50% | 11.4 | 22.9 | 44% | 6.0 | 3.1 |

- The adaptive engine leads on every flow and retention measure. A simple OpenSkill rating comes closest on flow.
- **Hold** removes visible back-and-forth changes, but costs flow and retention here. The simulated players don't mind visible flips; real ones might. That's a question for playtests, so it is off by default (`TEMPO_HOLD`).
- **Change detection** adds nothing beyond the bandit's own discounting. **Pacing** trades about 3 points of flow for deliberate intensity variety. Both are off by default.
- The engine sees undistorted telemetry in this benchmark, which flatters it a little compared with the table above.
- Rerun on 2026-12-17 after the simulator's accuracy was moved to the real-player scale. Only the adaptive engine's rows moved, and by about a point at most (in flow 52.7 → 52.6%, quit early 42.8 → 44.0%).

Chart: `4_bench.png`. Full numbers: `ai/models/bench.json`. For the benchmark: `pip install -r requirements-eval.txt`, then `python -m ai.bench` (about 4 minutes).

## Real players (Kaggle) and model accuracy (`python -m ai.real_data`, `python -m ai.model_report`)

Real data: 685 Call of Duty: Modern Warfare leaderboard players (Kaggle, CC0), after cleaning. A synthetic engagement dataset (Kaggle, CC BY 4.0) is used only as a side check. Details are in `data/README.md`.

| Model | Data | Result |
|---|---|---|
| Playstyle clusters, separation (silhouette, k=3) | synthetic sessions | 0.46 |
| | **real players** | **0.26** |
| Playstyle clusters, stability (bootstrap adjusted Rand) | synthetic sessions | 1.00 |
| | **real players** | **0.56** |
| Playstyle labels, held-out | synthetic sessions | 99.7% correct |
| Player model (GRU), error of P(in flow) | simulated, unseen | 0.071 (population average 0.229) |
| | simulated, outside training range | 0.078 (population average 0.213) |
| Adaptive engine, waves in flow | 20,000 unseen simulated | 59% (oracle 62%, fixed level 3 30%) |
| Off-policy evaluation, error vs truth | simulated logs | doubly robust 0.0001, IPW 0.0016, direct method 0.023 |
| Engagement classifier, 5-fold accuracy | synthetic Kaggle dataset | 91.6% (difficulty alone 48.4% = majority class) |

- **Real players don't form 3 clean playstyles.** Separation is about 0.27 for any k from 2 to 5, and refits only partly agree. The three groups still match our names: the most accurate players have the best K/D (Cautious), the most kills and deaths per game go with the lowest accuracy (Aggressive), and the lowest K/D is Struggling. Treat the playstyle as a soft label: the profile's `cluster_probabilities` matter.
- **Synthetic accuracy (34–58%) was far above real players' (median 18.5%).** Synthetic sessions, the simulated players and the profile's accuracy cut-offs now use the real scale. Retraining the player model on it changed nothing measurable (error 0.0706 → 0.0710). It relies on survival and damage, not accuracy.
- **In the synthetic engagement data, difficulty is unrelated to engagement** (p = 0.38). That fits the data being generated, so it says nothing about our quit model.

Chart: `5_model_accuracy.png`. Numbers: `ai/models/model_report.json`.
