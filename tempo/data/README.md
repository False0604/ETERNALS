# Data

## Sources

| File | Dataset | Licence | Real or synthetic |
|---|---|---|---|
| `raw/cod_players_raw.csv` | "call of duty players skills", Kaggle `aishahakami/call-of-duty-players` (author's file `cod.csv`). Collected by the author from a Call of Duty: Modern Warfare multiplayer leaderboard API. | CC0: Public Domain | **Real** players (1,558) |
| `raw/online_gaming_behavior.csv` | "Predict Online Gaming Behavior Dataset", Kaggle `rabieelkharoua/predict-online-gaming-behavior-dataset`, by Rabie El Kharoua. | CC BY 4.0 (attribution: Rabie El Kharoua, Kaggle) | **Synthetic**: the author's description says it was "generated for educational purposes" |

Both files were downloaded on 2026-12-17 with `kagglehub`, anonymously; they are public datasets. To fetch them again, run `python -m ai.real_data --download`.

## Processed files (`python -m ai.real_data` rebuilds them)

- `processed/cod_players.csv`: 685 cleaned real players. Each has accuracy (hits / shots), headshot rate (headshots / hits), kills and deaths per game, K/D, win rate, score per minute and games played. Player names are dropped.
  - Cleaning keeps players with at least 1,000 shots and 10 games, where hits + misses = shots and headshots ≤ hits. 3 records with more headshots than hits were removed.
  - The time-played field is documented as hours but works out to about 3 hours per match, so no time-based rates are used.
- `processed/reference.json`: real percentiles (every 5%) of accuracy, headshot rate, K/D, and kills and deaths per game.

## Where the real data is used

- `ai/synth.py`: synthetic sessions draw their accuracy from the real accuracy distribution. Cautious players are the most accurate and aggressive the least, matching the real clusters.
- `ai/analytics.py`: the "Accurate shooting" / "Low shot accuracy" cut-offs are the real 75th and 25th percentiles, and the skill level's accuracy term is the player's real percentile.
- `ai/tips.py`: "typical" accuracy and headshot rate are the real medians.
- `ai/real_data.py` checks:
  - Do real players form 3 playstyles?
  - Is difficulty related to engagement? This uses the synthetic dataset and is clearly labelled as such.

Reaction time, damage per minute, wall time and movement speed have no real counterpart in these datasets. They stay synthetic until real game sessions exist.
