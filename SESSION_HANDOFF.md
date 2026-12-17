# Session handoff: Tempo adaptive engine (P3) and Unreal integration

Last updated: 2026-12-17. Latest commit: `766e5d6` (dashboard; real Kaggle data `464f9a7`, section 11; merge `dff002c`, section 10; gaps `8fa5f36` and `0e97d0d`). The working tree is clean apart from this file and `.claude/launch.json` (local preview config); neither is committed.

This file sums up the whole working session so a new chat can continue without the earlier conversation. Read the whole file first. Then read `tempo/HANDOFF.md` (the team contract), `tempo/INTEGRATION.md` (how to wire the game) and `Hackathon initial plan.pdf`.

**Status in one paragraph:** the server-side product is complete and tested (65 tests). It covers the adaptive engine (9.13), player analytics and coaching (9.15, merged with the P4 teammate's work), real Kaggle reference data, a live dashboard and the Unreal plugin code. Nothing is pushed: GitHub access is blocked (section 2). What's left needs the game (compile and wire the plugin), the user's decisions (LLM provider, the other remote branch), or real playtests (fine-tuning, the hold rule, the flow survey). Section 7 lists everything open.

---

## 1. The project

**Tempo** is a hackathon entry (WoxHack, problems 9.13 + 9.15): a game that keeps the player in *flow*, then coaches them.

- **9.13 Adaptive engine** (this session's main job, role P3): Thompson sampling over 5 difficulty levels. A wave is *in flow* if the player survived and lost 20–70% of their health. The next level may only be current −1, current or current +1. Two deaths in a row force the level down by 1.
- **Plan item 3, simulated-player evaluation:** novice, average and expert *simulated* players play 30 waves at fixed level 3 and again with the bandit, and we report the % of waves in flow. Every slide and chart must say "simulated players".
- **9.15 Player analytics** (P4): features, k-means playstyle clusters, coaching tips.

The user's reference flow, which the build follows:
1. The player plays.
2. AI analyses the gameplay.
3. A player profile is built.
4. 4A, AI coach: tips. 4B, adaptive game: enemies, challenges, difficulty.
5. Continuous improvement.

**The game is a 3D shooter built in Unreal Engine 5** (the user confirmed this). The repo's `tempo/game3d` (three.js neon city, no shooting) and `tempo/game` (2D canvas arena) are earlier prototypes. The engine talks to the game only through the HTTP API.

## 2. Repo, location and rules

- Local folder: `C:\Users\vishw\OneDrive\Desktop\ETERNALS`. It *is* the git repo; earlier in the session it was flattened from a clone. Remote: https://github.com/False0604/ETERNALS
- **Pushing is blocked (403).** The saved GitHub login (AryanBaswapur) has no write access. Either False0604 adds that account as a collaborator, or log in as False0604 (`gh auth login`, `gh auth setup-git`). Nothing from this session is pushed. `main` is 11 commits ahead of `origin/main`, counting the merge (see section 4).
- **Repo rules (from `tempo/HANDOFF.md`):**
  - No credit to any AI tool anywhere: no Co-Authored-By lines, no "Generated with", no tool names in commits, code, comments or docs.
  - Commit messages are plain and say only what changed.
  - Before pushing, run `git grep -n -i -E "c[l]aude|co-authored|generated with"`.
  - **Don't commit this file**, or strip its last section first, if that would break the rule.
- The API contract in `tempo/HANDOFF.md` is fixed. Changes must be additive, and the team must be told.

## 3. Environment and hardware

- Hardware: RTX 5060 Laptop GPU (8 GB), Ryzen 9 270 (8 cores / 16 threads), 15 GB RAM. Unreal Engine is **not installed** here (only the Epic Launcher), so the C++ plugin has never been compiled.
- System Python is 3.14 (numpy, sklearn, matplotlib, fastapi; no torch).
- Project virtual environment: `tempo/.venv` on **Python 3.12**, with **torch 2.11.0+cu128** (CUDA works), the requirements, and `requirements-eval.txt` (openskill 6.2.0, vowpalwabbit 9.11.9). pandas 3.1.2 was missing from the venv and was installed on 2026-12-17. The venv is gitignored.
- Run everything from `tempo/`:
  ```powershell
  .\.venv\Scripts\python -m pytest ai tests                    # 65 tests, all pass (exit code quirk: see section 9, gap 1)
  .\.venv\Scripts\python -m ai.real_data                       # rebuild data/processed from the Kaggle files (--download to fetch again)
  .\.venv\Scripts\python -m ai.model_report                    # model accuracy chart -> docs/eval/5_model_accuracy.png
  cd dashboard; npm ci; npm run dev                              # dashboard on http://localhost:5174 (server on :8000)
  .\.venv\Scripts\python -m ai.ope                             # off-policy evaluation on logged waves (--sim to check on simulated logs)
  .\.venv\Scripts\python -m ai.bench                           # baselines, retention, rubber-banding (~4 min) -> ai/models/bench.json, docs/eval/4_bench.png
  .\.venv\Scripts\python -m ai.flow_check                      # flow label vs players' survey answers
  .\.venv\Scripts\python -m ai.bot_client                      # bots play through the running server
  .\.venv\Scripts\python -m ai.again path\to\clean_data.csv    # AGAIN real-player check, once the data is requested
  .\.venv\Scripts\python -m uvicorn server.app:app --port 8000  # server
  .\.venv\Scripts\python -m ai.player_model                    # retrain GRU (~2.5 min on GPU)
  .\.venv\Scripts\python -m ai.eval_neural                     # GPU policy evaluation -> ai/models/eval_neural.json
  .\.venv\Scripts\python -m ai.slide_charts                    # slide PNGs + summary -> docs/eval/
  .\.venv\Scripts\python -m ai.sim                             # /api/eval body, mocks/eval.json, eval.png
  .\.venv\Scripts\python -m ai.analytics                       # k-means report + cluster.png
  .\.venv\Scripts\python -m ai.finetune                        # fine-tune on real waves in server/tempo.db
  ```
- With system Python and no torch, the server falls back to the tuned bandit, and the torch tests skip.

## 4. What was built (by commit)

| Commit | What |
|---|---|
| `aa62708` | `ai/adaptive.py` FlowBandit (Thompson sampling, Beta(1,1), ±1 rule, two-deaths rule); `ai/sim.py` simulated-player evaluation |
| `27378a7` | Bandit tuning: **share** (a too-easy miss also counts against easier levels, a too-hard one against harder levels) and **discount 0.95** |
| `9319de5` | `ai/synth.py` (300 synthetic sessions, 3 archetypes); `ai/analytics.py` (log-transform, StandardScaler, KMeans k=3, clusters named from centroids: Aggressive, Cautious, Struggling) |
| `39284c9` | `ai/players.py` continuous-playstyle simulator; `ai/player_model.py` GRU player model; neural-guided bandit; `ai/eval_neural.py` GPU evaluation |
| `6789b37` | Robust retrain (telemetry distortion, missing stats), `ai/finetune.py`, Unreal plugin, 3D difficulty settings, server hardening, slide charts |
| `e774d29` | Made the fine-tuning test stable (larger fake dataset) |
| `8fa5f36` | Gap 1: decision probabilities logged, `ai/ope.py` off-policy evaluation |
| `0e97d0d` | Gaps 2–12: flow surveys and per-player bands, engine options (hold, change detection, pacing), `ai/bench.py` with baselines and quit model, grounded tips, richer analytics, consent and delete, `ai/again.py`, `ai/bot_client.py`, plugin additions |
| `dff002c` (merge) | P4 teammate's analytics (commits `66d9187`, `2198fe8`, `f30fa0e`) merged with this work; see section 10 |
| `464f9a7` | Real Kaggle data (Call of Duty players, CC0) for accuracy scales, retrained models, accuracy report; see section 11 |
| `766e5d6` | Dashboard: player picker, tiles, level and health per wave with flow band, belief, playstyle, tips with evidence, death heatmap, evaluation charts; profile gains `belief` |

### Key design

- **Simulator (`ai/players.py`):** each player has continuous traits: skill 1–5, learning rate, aggression, caution, fatigue, tilt after a death, survival slope and damage slope. The plan's novice, average and expert players are an exact special case (a test checks this). It runs batched in torch on CPU or GPU.
- **GRU player model (`ai/player_model.py`):**
  - Reads the last 8 waves, 17 features per wave: level one-hot, survived, damage, accuracy, reaction, speed, wall time, in_flow, valid, plus 4 "stat reported" flags.
  - Outputs P(in flow) for each of the 5 levels. 217k parameters.
  - Trained only on loggable data (the played level and its in_flow), so it can retrain on real telemetry.
  - Trained on 600k simulated players (18M waves) with per-player telemetry scaling, 20% missing stats, and trait ranges widened 10%.
  - Weights are committed: `ai/models/player_gru.pt` (under 1 MB).
- **Neural-guided bandit:** `FlowBandit.next_level(current, deaths, prior)`. The model's probabilities count as `PRIOR_STRENGTH = 32` pseudo-waves. Tuned on validation players: gains flatten after 32, and the value keeps real outcomes able to overrule the model. The user chose "model guides the bandit", not "replaces".
- **Server (`server/app.py`):**
  - Keeps the last 8 encoded waves per player and passes the model prior to the bandit; `belief` includes the prior.
  - Validates input ranges (422 errors) and recovers a session from SQLite after a restart.
  - New endpoint: `POST /api/admin/reload_model`.
  - `/api/eval` reports the neural-engine results from `ai/models/eval_neural.json` when that file exists.
- **3D difficulty (`server/levels.py`):** each level keeps the 5 contract fields and gains these (additive): `enemy_move_speed_cms`, `enemy_accuracy`, `damage_per_hit`, `max_alive`, `reaction_delay_s`, `flank_chance`, `elite_ratio`, `challenge`.
- **Continuous improvement (`ai/finetune.py`):**
  - Reads real waves from SQLite, holds out 20% of players, and fine-tunes only the output head, mixing in simulated data and using early stopping.
  - Keeps the update only if held-out real loss drops and simulated error rises by no more than 0.01. The previous weights are backed up to `player_gru_prev.pt`.
  - Needs at least 60 waves from at least 5 players.
- **Unreal plugin (`tempo/unreal/TempoAdaptive/`, guide in `tempo/unreal/README.md`):**
  - A UE5 `UGameInstanceSubsystem`: `StartSession`, `BeginWave`, `RecordShot/Damage/EnemySpotted/EnemyEngaged/ReactionMs/Movement/PlayerDeath`, `IsNearCover`, `EndWave`.
  - Events: `OnSessionStarted`, `OnDifficultyChanged(FTempoDifficulty, FTempoWaveResult)`, `OnRequestFailed`.
  - An offline fallback rule keeps the game adapting without the server.
  - Config lives in `DefaultGame.ini` (ServerUrl, CmPerArenaUnit = 2.5, heatmap bounds).
  - A Python test checks that its local difficulty table matches `server/levels.py`.

## 5. Results (all on simulated players; later results are in sections 9–11)

- **Bandit tuning, plain → tuned:** average 45 → 52%, expert 34 → 46%.
- **k-means clusters:** 98% of held-out synthetic sessions labelled correctly (ARI 0.94, silhouette 0.47). This is high because the archetypes are well separated.
- **GRU predictions:** average error 0.071 vs a 0.229 baseline on unseen players; 0.078 on players 35% outside the training range.
- **Policy evaluation** (30 waves):

| Simulated players | Fixed 3 | Plain TS | Tuned | **Neural-guided** | Oracle |
|---|---|---|---|---|---|
| Novice (plan) | 16% | 50% | 52% | **61%** | 64% |
| Average (plan) | **69%** | 51% | 56% | 65% | 68% |
| Expert (plan) | 2% | 41% | 48% | **62%** | 65% |
| 20k unseen playstyles | 30% | 44% | 49% | **59%** | 62% |
| 20k outside training range | 19% | 35% | 40% | **49%** | 51% |

- The neural-guided bandit beats the tuned bandit for 81% of unseen players.
- Fixed level 3 wins only for the average player: it is their ideal level by construction, and it ignores the death rule.
- **Fine-tuning on a shifted "real" game:** consistent small gains, e.g. 200 players 0.392 → 0.387 loss. Every run was accepted.
- **Slide charts** (committed): `tempo/docs/eval/1_headline_fixed_vs_adaptive.png`, `2_level_over_time.png`, `3_any_playstyle.png`, plus `docs/eval/README.md`.

## 6. Decisions the user made

- Flatten the repo into the ETERNALS folder; commit locally, don't push.
- Thompson sampling with Beta(1,1) as in the plan, then "try tuning it" (done).
- Use the GPU: PyTorch CUDA installed into the venv; GRU sequence model; the model *guides* the bandit.
- The game is **Unreal Engine**. The other integration questions went unanswered, so the recommended defaults were used: 30 s waves, additive 3D settings, and an integration kit without building the shooting itself.
- The user chose "Stop here" for a debug HUD.

## 7. Open items and next steps

The user will integrate the game themself later. `tempo/INTEGRATION.md` is their guide.

**Needs the game (user, later):**
1. **Compile the Unreal plugin** in the UE5 project: copy `tempo/unreal/TempoAdaptive` into `Plugins/`, regenerate project files, build, and fix any compile errors. It has never been compiled, and that includes the later additions: consent, surveys, `RecordDamageFrom`, `RecordHeadshot` and `ForgetMe`.
2. **Wire the plugin into the shooter** following `tempo/unreal/README.md`: apply `FTempoDifficulty` to spawners and AI at the start of each wave. Add the consent prompt, a "Delete my data" button, the optional wave survey every 2–3 waves, and a coach screen.
3. **Debug HUD** for the demo: current level, in-flow marker, 5 belief bars. Not built; the dashboard shows the same data in a browser.

**The user's decisions or actions:**
4. **LLM provider for tips:** put one key in `tempo/.env` (`GEMINI_API_KEY`, `OPENAI_API_KEY` or `ANTHROPIC_API_KEY`). Without one, the template tips are used, and they work. The code is done and the number checks are in place. It has never been tried against a live LLM, and the teammate's default model ids may be out of date; set `LLM_MODEL` if a call fails.
5. **Push** once GitHub access is fixed (section 2), after running the credit grep. The only expected hit is the teammate's model id in `ai/tips.py` (section 10).
6. **Tell the team** about the additive API changes. They're all listed in `tempo/HANDOFF.md`.
7. **The remote branch `origin/claude/busy-darwin-9c0igb`** (a different engine, NPC dialogue, a new contract) was not merged. Ask the team whether it is still wanted.
8. **The AGAIN dataset** (optional, gap 3): request it through the form, then run `python -m ai.again`.

**After real playtests:**
9. `python -m ai.finetune`, then `POST /api/admin/reload_model`.
10. `python -m ai.flow_check`: does "in flow" match what players said? `python -m ai.ope`: score other engine settings on the logged play.
11. Decide on `TEMPO_HOLD=2` (rubber-banding vs flow, gap 5).
12. If the game's accuracy runs well above Call of Duty's (11–25%), rebuild `data/processed/reference.json` from our own sessions, then retrain the clusters with `python -m ai.analytics`.

**Done:** the dashboard (`766e5d6`). It shows the profile layers, belief, flow band, tips with evidence, death heatmap and the evaluation charts. Run it with `npm ci`, then `npm run dev` (port 5174). `.claude/launch.json` (local only, not committed) starts it in the preview pane. `tempo/HANDOFF.md` now describes every API addition.

## 8. Caveats to keep saying

- The engine and player-model results come from simulated players. Real players will differ, which is what `ai/finetune.py` is for. Only the accuracy and headshot reference values, and the playstyle check in section 11, use real players (Call of Duty).
- The 20–70% flow band is our own choice, not a value from the literature. The per-player surveys exist to check it.
- Real players form a continuum, not 3 clean playstyles (section 11). Present the playstyle as a soft label.
- The C++ plugin is untested until compiled in Unreal.

## 9. Gaps found by comparing with open-source work (next steps)

Added 2026-12-17. We compared Tempo with public DDA research, datasets and libraries. Each gap below says what the reference does, what Tempo lacks and the next step. Priorities: **P1** = before the demo, **P2** = strengthens the pitch, **P3** = after the hackathon.

### References used

| Reference | What it is | Why it matters here |
|---|---|---|
| AGAIN dataset (Melhart, Liapis, Yannakakis, IEEE TAC 2022), arXiv 2104.02643 | About 1,000 gameplay sessions from 9 games (3 of them shooters), with telemetry logs, video and continuous arousal labels from the players themselves | Real human shooter telemetry, unlike our simulated players |
| Pfau, Smeddinck, Malaka, "Enemy Within", CHI 2020 | DDA driven by deep player behaviour models vs heuristic tuning; 171 players over 4 weeks in an MMORPG | The closest published result to our GRU-guided bandit. It measured motivation with questionnaires and flagged visible "rubber-banding" as a risk |
| Xue et al., "DDA for Maximized Engagement", WWW 2017 (EA) | Progression graph with churn probabilities, optimised by dynamic programming; up to 9% more engagement in live games | Optimises long-term engagement and churn, not one wave at a time |
| Valve Left 4 Dead AI Director (Booth, GDC 2009) | Tracks intensity and cycles Build Up, Peak and Relax | Pacing: deliberately varies intensity instead of holding one band |
| Open Bandit Pipeline (`obp`, st-tech/zr-obp) | Off-policy evaluation of bandit policies from logs (IPW, DM, DR) | Scoring new policies on logged real play without new playtests |
| Vowpal Wabbit contextual bandits (`--cb_explore_adf`) | Production contextual bandits with built-in exploration and logging format | A standard alternative to compare our bandit against |
| OpenSkill (`openskill`, JOSS 2024) | Open-license Bayesian skill rating similar to TrueSkill | A cheap, interpretable skill estimate as a baseline or extra feature |
| Game Experience Questionnaire (GEQ) and the Flow Short Scale | Standard post-play questionnaires; GEQ's flow and competence scales have the best validation support, its challenge scale the weakest | A way to check that "in flow" (20–70% health lost) matches how players actually felt |
| Unreal Learning Agents plugin (UE5, experimental) | Reinforcement and imitation learning for agents inside Unreal | Could train bot players inside the real game instead of the Python simulator |
| ArrDDA (Unity), ICE_AI (IEEE CoG 2024), Hades DPBM mod (Utrecht 2024) | Open DDA implementations and testbeds | Design references for the debug HUD, adjustment curves and study setups |

### Gaps and next steps

1. **DONE (commit `8fa5f36`, 2026-12-17). Log propensities for off-policy evaluation.**
   - `FlowBandit.choice_probs()` (`ai/adaptive.py`) gives the exact chance Thompson sampling picks each candidate level, by grid integration (0.35 ms per call). A test checks it against 20,000 real `next_level()` calls.
   - `server/app.py` stores each decision in the new `waves` columns `next_level`, `next_prob`, `next_probs`, `belief`, `prior` and `policy`. The policy names the bandit settings plus an 8-character hash of the model weights. `server/db.py` adds the columns to old databases automatically. The API is unchanged apart from `reload_model` also returning `"model"`. `tempo/HANDOFF.md` documents this for the team.
   - `ai/ope.py` replays each candidate policy's bandit on the logged waves and reports IPW, SNIPW, DM and DR scores. Each comes with a 90% bootstrap interval over players, the effective sample size and the maximum weight; `--max-weight` clips the weights. Run `python -m ai.ope` on `server/tempo.db`, or `python -m ai.ope --sim` for the simulated check (about 18 s).
   - Simulated check: 300 players, 8,700 decisions, logged by the tuned bandit. For plain Thompson sampling: true per-decision value 0.513, IPW 0.514, SNIPW 0.516, DM 0.536 (the reward model is biased), DR 0.513 (90% interval 0.499–0.526). Across 10 seeds the DR and SNIPW error stayed under 0.023, and the interval always contained the truth.
   - Caveat: OPE scores the *next decision from the same history*. Running plain Thompson sampling for whole sessions gives 0.492, not 0.513, because a different policy also changes later history. Use OPE to rank policies, not to forecast session flow rates.
   - `scipy` is now pinned in `requirements.txt`; it was already installed through scikit-learn.
   - Tests: `ai/test_ope.py` adds 7, so there are 37 in total, all passing. A pre-existing quirk, unrelated to this change: in the venv, pytest exits with code -1073740791 (0xC0000409) *after* all tests pass. The original code does it too, probably torch teardown on Windows. System Python exits 0.
   - Follow-ups: (a) Thompson sampling can give a level a tiny probability, which makes weights large. If real-log ESS is low, add a small exploration floor (for example, at least 5% per candidate) to the live policy, then re-run `ai.eval_neural` to confirm the in-flow cost. (b) To score policies that use a *different* model, `ai/ope.py` needs to recompute that model's prior from `body`. Today it reuses the logged prior.
2. **DONE (2026-12-17). Validate the flow label with players.** `ai/flow_check.py` and `POST /api/survey` take a "too easy / about right / too hard" answer after a wave and 1–7 ratings after a session. `GET /api/flow_check` reports wave agreement (accuracy, Cohen's kappa, confusion matrix) and the Spearman correlation between session flow rate and questionnaire score. After 6 answers, each player gets their own band, fitted to their answers and shrunk toward 20–70%. The server then uses it for that player's label and the bandit's miss direction, and logs it in the new `band` column. Bots with personal bands give kappa 0.76 before refitting. Still needed: real players' answers. The in-game prompts are in the plugin (`SubmitWaveRating`, `SubmitQuestionnaire`). The item wording is our own (`challenge_skill`, `absorbed`, `frustrated`); swap in Flow Short Scale or GEQ items if the team wants a published instrument.
3. **PARTLY DONE. Real human data (AGAIN).** `ai/again.py` loads AGAIN's `clean_data.csv`, keeps the 3 shooters, cuts sessions into 30 s windows and correlates deaths, movement, input and score with self-reported arousal, within sessions. If a health column exists, it also compares arousal in in-flow and not-in-flow windows. It is tested on a synthetic file in the documented layout. **Not done:** the dataset sits behind a request form on again.institutedigitalgames.com (MIT licence text on the site). Its documented shooter features include no player-health column, so our flow label and the GRU's 17 features can't be rebuilt from it. Next: the user requests the data, then runs `python -m ai.again path\to\clean_data.csv` and fixes any column names the report lists as missing.
4. **DONE. Pacing.** `FlowBandit(pacing=True)` applies a build-up, build-up, peak, relax cycle (+1 on peak waves, −1 on relax waves, within ±1 of the current level). Enable it with `TEMPO_PACING=1`; it's off by default. Benchmark: the neural engine drops from 52.7% to 49.9% in flow, retention is about the same, and level changes double. It's a design choice, not a win.
5. **DONE. Rubber-banding.** `ai/bench.py` reports level changes and A→B→A flips per 10 waves. `FlowBandit(hold=2)` (`TEMPO_HOLD=2`) removes the flips (1.22 → 0.00 per 10 waves for the neural engine), but costs 2.1 points of flow and 4.4 of retention in simulation. Our simulated players don't mind visible flips, so the cost of rubber-banding itself is unmeasured. **It's off by default:** decide after playtests, using gap 2's survey ("felt about right") with `TEMPO_HOLD` on and off.
6. **DONE. Retention.** `ai/bench.py` has a quit model: 1% per wave, plus 6% per extra too-hard wave in a row and 4% per extra too-easy wave in a row, capped at 50%. It reports waves played, quit rate and in-flow waves per player. The model is our own assumption. Neural engine: 23.2 of 30 waves played, 42.8% quit early. Tuned bandit: 20.6 and 56.2%. Fixed level 3: 14.3 and 80.4%.
7. **DONE. Baselines.** These are in `ai/bench.py`, optional via `requirements-eval.txt`: staircase, OpenSkill (Plackett-Luce, player vs fixed level ratings) and a pooled Vowpal Wabbit `cb_explore_adf` bandit warmed up on 2,000 separate simulated players. Flow / waves played: staircase 47.0% / 22.3, OpenSkill 51.6% / 21.9, VW 47.2% / 20.9, neural engine 52.7% / 23.2. OpenSkill is the strongest simple rival. Table and chart: `docs/eval/README.md`, `docs/eval/4_bench.png`, `GET /api/bench`. The benchmark player uses `ai/players.py`'s formulas, ported to numpy, plus mid-session shocks.
8. **DONE except choosing the provider. Grounded coaching.** `ai/tips.py` builds evidence: accuracy, reaction time and wall time against typical (synthetic) values, deadliest enemy, death hotspot, damage source, time to first hit, headshot rate, and this session vs the last for accuracy and reaction time. Template tips quote those numbers. When `LLM_PROVIDER`, its key and `LLM_MODEL` are set in `tempo/.env`, the LLM gets only the evidence. Its 3 tips are checked: each must name a real evidence id, stay under 25 words, and use no number outside the evidence; otherwise the templates are used. `.env.example` gains `LLM_MODEL`. Not tried against a live LLM: no key here, and the provider is still the user's choice (open item 4).
9. **DONE (server side). Richer analytics.** `ai/analytics.extra_signals()`: deaths and damage share by enemy type, a 4×3 death heatmap with its hotspot, average time to first damage, headshot rate. It is in the profile as `signals` and feeds the tips. The wave body gains optional `time_to_first_damage_s`, `damage_by_enemy` and `headshots`; the plugin sends them via `RecordDamageFrom` and `RecordHeadshot`. The k-means clusters still use the original 5 features, since retraining them needs real data. The dashboard shows `signals` (since `766e5d6`).
10. **DONE, no gain. Change detection.** `FlowBandit(change=True)` (`TEMPO_CHANGE=1`) runs a one-sided CUSUM on in-flow outcomes at the played level. When it fires, all evidence is reset; k=0.15 and h=1.2 were picked from a small grid. In the benchmark, half the players shift skill by 0.8–1.5 mid-session, and the gain is within noise (neural 44.3% → 44.9% in flow over the 8 waves after a shift). The 0.95 discount already adapts fast enough. Off by default.
11. **PARTLY DONE. Bot players.** `ai/bot_client.py` drives simulated bots through the real HTTP API: waves, surveys and tips. Each bot has its own sense of "about right", so the flow check and per-player bands are tested end to end. `tempo/unreal/README.md` section 8 describes the Learning Agents plan. **Not done:** in-engine bots need Unreal installed.
12. **DONE. Privacy.** `consent: false` at `/api/session` keeps the player in memory only, under an `anon_...` id, and creates no database rows. `DELETE /api/player/{id}` erases waves, surveys, sessions and the name. The plugin has `StartSession(Name, bConsent)` and `ForgetMe()`. The guide says to ask for consent once and use nicknames. Player ids were already random.

Remaining from section 9: real AGAIN data (gap 3), real survey answers (gap 2), the hold decision after playtests (gap 5), picking the LLM provider (gap 8), and Learning Agents bots (gap 11). The dashboard display (gap 9) is done.

Gap 8 note: after the merge (section 10), the LLM runs whenever any provider key is set (`LLM_MODEL` is optional), and tips are limited to 20 words, not 25.

## 10. Merge with the P4 teammate's analytics (2026-12-17)

The teammate pushed 9.15 to `origin/main`: commit `66d9187` plus two README commits. It branched from `1a11210`, before this session's own analytics commit, so `analytics.py`, `synth.py` and `tips.py` conflicted. They were resolved like this:

- **`ai/analytics.py`: the teammate's version is the base.** That means:
  - features aggregated with duration weights, and log-transform on reaction time, damage per minute and wall time
  - StandardScaler and k-means (k=3, `n_init=50`)
  - centroid naming: most damage = Struggling, fastest of the rest = Aggressive
  - the saved model `ai/cluster_model.pkl`, which holds only scikit-learn and numpy objects saved with scikit-learn 1.10.0; it was checked without loading
  - `player_profile` (skill level, strengths, weaknesses, trend, cluster probabilities) and `train_local_model`
- **Added on top of it:**
  - "Unclassified" when there are no waves
  - `load_model` now falls back to refitting if the pickle can't be read
  - `extra_signals` and `death_heatmap`, which cover the spec's death positions and killer types
  - `population_means`, plus `centroids`, `report` and `save_chart`
- **The teammate trains the saved model on 3,000 synthetic sessions, not the ~300 in the spec.** I kept their choice. The held-out check in `report()` uses 300.
- **`ai/synth.py`:** the teammate's generator, plus the `archetype` label and `ARCHETYPES`.
- **`ai/tips.py`:** my evidence-based tips stay, since the server uses them. From the teammate's version:
  - the provider is picked from whichever key is set, with their default models; `LLM_PROVIDER` and `LLM_MODEL` override
  - their `_call_llm(stats) -> 3 tips` interface and `_template_tips`
  - the 20-word limit
  - their playstyle and general fallback tips
  - Every LLM tip, whichever path made it, must use only numbers from the evidence.
  - The teammate's default model ids (including the Anthropic one) are kept as they wrote them. They may be out of date; set `LLM_MODEL` if a call fails, since the tips fall back to templates in that case.
  - The Anthropic id contains a provider name that the credit grep matches. It's a model id, not a credit.
- **Server:** `/profile` now also returns `skill_level`, `strengths`, `weaknesses`, `trend`, `cluster_confidence` and `cluster_probabilities`. `TEMPO_DB` selects the SQLite file. The examples in `mocks/profile.json` and `mocks/tips.json` were regenerated from a bot run.
- **Kept as-is:** the root `README.md` (team and problem), `tempo/slides/` (pitch deck) and `tempo/tests/test_p4_analytics.py`.
- **Tests:** `python -m pytest ai tests`. That's 59 passing in the venv, and 50 plus 4 torch skips on system Python. One of my tips tests was changed: the teammate's synthetic data moves the "typical" reference values, so it now checks that tips quote only evidence numbers rather than a fixed ranking.
- **End to end:** a live uvicorn server on a scratch database, with 3 bots over HTTP. The neural model was loaded and levels adapted. Profile layers, signals, tips, the flow check (kappa 0.82), `/api/eval`, `/api/bench` and delete all worked.
- `tempo/INTEGRATION.md` is the one-page guide for wiring up the game.
- **Not merged:** remote branch `origin/claude/busy-darwin-9c0igb` (7 commits: a different adaptive engine with tiers and segment scoring, NPC dialogue, and a new server contract for the 3D city game). It was outside this request and would conflict with the current engine and API. Ask the team whether it is still wanted.

## 11. Real data from Kaggle (2026-12-17)

The user asked for a processed Kaggle dataset from this domain, used to update the current data and rerun the tests. No Kaggle credentials exist on this machine, so both public datasets were downloaded anonymously with `kagglehub`. No account was created and no keys were entered. Licences were read from Kaggle's public API.

- **`tempo/data/raw/cod_players_raw.csv`:** "call of duty players skills" (`aishahakami/call-of-duty-players`), **CC0**, 1,558 **real** Modern Warfare leaderboard players (shots, hits, headshots, kills, deaths, games).
- **`tempo/data/raw/online_gaming_behavior.csv`:** "Predict Online Gaming Behavior" (`rabieelkharoua/predict-online-gaming-behavior-dataset`), **CC BY 4.0**. The author's description says it is **synthetic**, so it is only a side check, always labelled. The attribution is in `data/README.md`.
- **`ai/real_data.py`** cleans the data down to 685 players: at least 1,000 shots and 10 games, hits + misses = shots, and headshots ≤ hits. The new test caught 3 records with more headshots than hits. Player names are dropped. It writes `data/processed/cod_players.csv` and `reference.json` (real percentiles). The time-played field is inconsistent (about 3 h per match), so only per-game and ratio features are used.

**What the real data changed:**
- Synthetic sessions (`ai/synth.py`): accuracy comes from real percentiles. It was 34–58%; the real median is 18.5%.
- The simulated players (`ai/players.py`, and its numpy copy in `ai/bench.py`): accuracy is now about 11% at skill 1 and 25% at skill 5, matching the real 5th–95th percentiles.
- The profile (`ai/analytics.py`): the "Accurate shooting" and "Low shot accuracy" cut-offs are the real 75th and 25th percentiles, and the skill score uses the real accuracy percentile.
- Tips: "typical" accuracy and headshot rate are real medians (18.5% and 5.6%). Headshot tips now compare against the real median instead of a fixed 25%.

**Retrained and rerun:**
- the cluster model (`cluster_model.pkl`): held-out synthetic labels 99.7% correct
- the GRU (`player_gru.pt`, about 3 min on the GPU): error 0.0706 → 0.0710, unchanged within noise
- `eval_neural` (identical to 0.2 points)
- the slide charts, `ai.sim`, the benchmark (only the engine rows moved, by about 1 point) and `mocks/`

**Test changes caused by the new data:**
- The hand-made test players in `ai/test_analytics.py` and the teammate's `tests/test_p4_analytics.py` had 30–60% accuracy, which no real player reaches. They were moved to real-scale accuracy (15–21%), with their other stats unchanged.
- The fake "shifted game" in `ai/test_finetune.py` uses real-scale accuracy. Its out-of-range values made the fine-tune safety guard refuse the update, correctly.
- `ai/finetune.py` now says which guard refused an update.
- New tests: `ai/test_real_data.py` (5). That makes **64 passing** with `python -m pytest ai tests`, and 55 plus 4 torch skips on system Python.

**Findings (`docs/eval/README.md`, chart `docs/eval/5_model_accuracy.png`, numbers `ai/models/model_report.json`):**
- Real players **don't form 3 clean playstyles.** Separation is 0.26 (synthetic: 0.46) and stability 0.56 (synthetic: 1.00), and no k from 2 to 5 is clearly better. The groups still match the names (Cautious: most accurate, best K/D; Aggressive: most kills and deaths per game, least accurate; Struggling: lowest K/D). Treat the playstyle as soft and use `cluster_probabilities`.
- The synthetic engagement data shows **no link between difficulty and engagement** (p = 0.38). Its 91.6% engagement classifier comes from play-time features. It says nothing about real players.
- The GRU and the engine didn't depend on accuracy's scale, so the switch to real values cost nothing.

**Also:** `ai/slide_charts.py` used to overwrite all of `docs/eval/README.md`. It now regenerates only its own section and keeps everything below a marker line.

**Caveat for the game:** Call of Duty accuracy may not match our game's. If playtests show much higher accuracy (bigger targets, aim assist), rebuild `reference.json` from our own sessions.

---

## Prompt for the next chat

> I'm continuing work on the Tempo hackathon project in `C:\Users\vishw\OneDrive\Desktop\ETERNALS`. Read `SESSION_HANDOFF.md` in that folder first, then `tempo/HANDOFF.md`, `tempo/INTEGRATION.md`, `tempo/unreal/README.md` and `tempo/docs/eval/README.md`. Everything is committed locally on `main` (latest `766e5d6`) but not pushed, because GitHub access is blocked. That covers the adaptive engine (9.13), the neural player model and fine-tuning, the evaluations, the P4 teammate's analytics (merged), real Kaggle reference data, the dashboard and the Unreal plugin code. Use `tempo/.venv` (Python 3.12, CUDA torch) and run `.\.venv\Scripts\python -m pytest ai tests` from `tempo/` to confirm all 65 pass. In the venv, pytest may exit with code -1073740791 after passing; that's a known torch teardown quirk. Follow the repo rules: no AI-tool credit anywhere, plain commit messages, commit locally only, and don't commit `SESSION_HANDOFF.md`. Then ask me which open item from section 7 to take next: the Unreal plugin and game wiring, the debug HUD, the LLM provider, pushing, or the post-playtest steps.
