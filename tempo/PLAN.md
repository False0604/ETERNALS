# Tempo: adaptive difficulty + player coach (WoxHack 9.13 + 9.15)

Working name, rename freely.

## One-line pitch

A game that watches how you play, keeps you in the "flow" zone by tuning difficulty with a bandit algorithm, and then tells you what to get better at. The engine underneath is generic user modelling: the same loop could adapt a coding quiz, a fintech onboarding flow or a training module.

Say the second sentence to every recruiter who isn't from a game studio.

## Before you write any code: check the rules

The brief says the prototype has to be built "within the allotted 8 hours". So tonight, write no code. Plan, read, install tools and get API keys. Ask the organisers at 9:00 whether boilerplate or templates are allowed. Pre-written code can get you disqualified, and that isn't worth the risk.

## What we build

1. **Game (browser, our own design).** Top-down arena. The player moves with WASD and shoots toward the mouse. Enemies come in 30-second waves. After each wave the game sends one telemetry record to the server and gets back the next difficulty level.
2. **Adaptive engine (9.13).** Thompson sampling over 5 difficulty levels, one Beta(1,1) prior per level per player. A wave counts as "in flow" (reward 1) if the player survived and lost 20 to 70% of their health. Otherwise reward is 0. The next level is sampled only from current-1, current and current+1, so difficulty never jumps. Safety rail: two deaths in a row forces the level down by 1.
3. **Simulated-player evaluation.** Three simulated players (novice, average, expert, each with slow skill growth) play 30 waves under a fixed level 3 and under the bandit. Report the percentage of waves in flow for each. This covers the brief's "testing with realistic sample data". Call them simulated players on the slide, never real users.
4. **Player analytics (9.15).** Per-session features: accuracy, reaction time, damage per minute, movement, time spent near walls, death positions, which enemy type killed you. Use k-means (k=3) on scaled features, trained on about 300 synthetic sessions from 3 archetypes, and name the clusters from their centroids (for example Aggressive, Cautious, Struggling). Rules find the weakest stat, then an LLM turns the stats JSON into 3 short tips. Template tips are the fallback if the API fails.
5. **Dashboard.** Shows level over time with flow/not-flow markers, the bandit's belief per level, a death heatmap, the playstyle cluster, the tips, and the static vs adaptive evaluation chart.

## Stack

- Game: plain HTML canvas + JS (Vite dev server). No engine to learn.
- Dashboard: React + Vite + Recharts.
- Server: Python FastAPI + SQLite.
- AI: numpy, scikit-learn, and whichever LLM API the team has a key for.

## Team split (4 people)

This adjusts the rough split slightly: the game needs its own owner, and the backend is small, so the backend person also builds the dashboard.

| Person | Owns | Folder |
|---|---|---|
| P1 | Game client, telemetry, applying difficulty params | `game/` |
| P2 | FastAPI server, SQLite, dashboard UI, integration | `server/`, `dashboard/` |
| P3 (AI) | Thompson sampling engine, simulated players, evaluation | `ai/adaptive.py`, `ai/sim.py` |
| P4 (AI) | Features, synthetic sessions, k-means, LLM tips, slides | `ai/analytics.py`, `ai/tips.py`, `ai/synth.py` |

Everyone builds against the contract and mock JSON in HANDOFF.md, so nobody waits on anyone until 12:00.

## Timeline

Tonight (no code):
- Everyone reads PLAN.md and HANDOFF.md, and takes a role.
- Install Node 20+, Python 3.11+, and `pip install fastapi uvicorn numpy scikit-learn`.
- Get one working LLM API key and test it with a single call.

Hackathon day:

| Time | What |
|---|---|
| 9:00 to 9:30 | Confirm rules. Create repo and folders. Commit `mocks/` from HANDOFF.md. |
| 9:30 to 12:00 | Everyone builds their part against mocks. |
| 12:00 | Checkpoint 1: game posts a real wave to the server and gets a level back. |
| 12:00 to 12:30 | Lunch. |
| 12:30 to 14:30 | Bandit wired in live. Simulated-player eval done. Clustering and tips done. Dashboard reads real API. |
| 14:30 | Feature freeze. Nothing new after this. |
| 14:30 to 15:30 | Integration and bug fixes. Run the eval and save the chart. Record a 2-minute backup video of the demo. |
| 15:30 to 16:30 | Slides (5 max). Rehearse the demo twice. |
| 16:30 to 17:00 | Buffer. |

If you're behind at 14:30, cut in this order: death heatmap, safety rail, LLM tips (keep template tips), simulated-player eval chart. Never cut the live adaptation, because that is the demo.

## Demo script (3 minutes)

1. 20 s. The problem: fixed difficulty bores good players and drives weak ones away.
2. 60 s. Hand the keyboard to a judge or recruiter. Their level moves on screen as they play.
3. 40 s. Open the dashboard: their level history, the bandit's belief, their playstyle and their 3 tips.
4. 30 s. Evaluation chart: percentage of waves in flow, static vs adaptive, for 3 simulated skill levels.
5. 30 s. Beyond games: the same engine could adapt quizzes, onboarding or training. Close.

## Methods we're borrowing (read before building)

- Thompson sampling with a Beta posterior per difficulty level, updated after each played segment, was used for online difficulty adaptation in a Super Mario Bros level generator: [arXiv 1510.07889](https://arxiv.org/pdf/1510.07889). This is the closest match to our design.
- Bandits compared with ELO and TrueSkill for DDA in player-vs-environment games: [summary](https://magazine.sciencepod.net/?p=1131294).
- DDA overview and the flow channel (challenge matched to skill): [arXiv 2007.07220](https://arxiv.org/pdf/2007.07220.pdf). Our 20 to 70% health-loss band is our own choice, not a number from the literature. Say so if asked.
- Player clustering from telemetry, k-means against other methods: [Drachen et al., arXiv 1407.3950](https://arxiv.org/pdf/1407.3950).
- Feature pipeline for clustering (aggregate, log-transform skewed features, center and scale, then cluster): [arXiv 2210.09911](https://arxiv.org/pdf/2210.09911).
- Playstyle traits from shooter logs (combat dynamism, cautiousness, ammo management): [Gow et al. 2012](https://www-users.york.ac.uk/~pc530/pubs/Gow_TCAIG2012.pdf).
