"""Real player data from Kaggle: cleaning, reference values and checks. Owner: P4.

Datasets (raw copies in tempo/data/raw, details in tempo/data/README.md):
  1. "call of duty players skills" (aishahakami/call-of-duty-players), CC0.
     1,558 REAL players from the Call of Duty: Modern Warfare multiplayer
     leaderboard API: shots, hits, misses, headshots, kills, deaths, games...
  2. "Predict Online Gaming Behavior" (rabieelkharoua/predict-online-gaming-
     behavior-dataset), CC BY 4.0, by Rabie El Kharoua. Its own description
     says it is SYNTHETIC ("generated for educational purposes"), so it is used
     only as a side check, never as evidence about real players.

What the real data changes (python -m ai.real_data rebuilds all of it):
  - data/processed/cod_players.csv: cleaned per-player features
  - data/processed/reference.json: real percentiles of accuracy, headshot rate
    and K/D, used by ai/synth.py (synthetic accuracy now follows the real
    distribution), ai/analytics.py (strength / weakness cut-offs, skill score)
    and ai/tips.py ("typical" accuracy and headshot rate)
  - checks: do real players form 3 playstyles (k-means, same pipeline)? Does
    difficulty relate to engagement in the behaviour dataset?

Cleaning: players with at least 1,000 shots and 10 games, hits + misses equal
to shots, and no more headshots than hits (3 broken records). timePlayed is documented as hours but timePlayed / games is
about 3 hours per match, so time-based rates are not used; only per-game and
ratio features.

Run from tempo/:  python -m ai.real_data            rebuild processed files, print the checks
                  python -m ai.real_data --download  fetch the raw files again with kagglehub
"""
from __future__ import annotations

import argparse
import json
import shutil
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

DATA = Path(__file__).resolve().parent.parent / "data"
RAW_COD = DATA / "raw" / "cod_players_raw.csv"
RAW_BEHAVIOR = DATA / "raw" / "online_gaming_behavior.csv"
COD = DATA / "processed" / "cod_players.csv"
REFERENCE = DATA / "processed" / "reference.json"
KAGGLE = {"cod": ("aishahakami/call-of-duty-players", "cod.csv", RAW_COD),
          "behavior": ("rabieelkharoua/predict-online-gaming-behavior-dataset",
                       "online_gaming_behavior_dataset.csv", RAW_BEHAVIOR)}
MIN_SHOTS, MIN_GAMES = 1000, 10
QUANTILES = [round(q, 2) for q in np.linspace(0, 1, 21)]   # every 5%
REAL_FEATURES = ["accuracy", "headshot_rate", "kills_per_game", "deaths_per_game"]
REAL_SKEWED = ["headshot_rate", "kills_per_game", "deaths_per_game"]


def download() -> None:
    """Fetch the raw files from Kaggle (public datasets, no login needed)."""
    import kagglehub
    for handle, name, dest in KAGGLE.values():
        src = Path(kagglehub.dataset_download(handle)) / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)


def clean_cod(raw: pd.DataFrame) -> pd.DataFrame:
    d = raw[(raw.shots >= MIN_SHOTS) & (raw.gamesPlayed >= MIN_GAMES) & (raw.hits + raw.misses == raw.shots)
            & (raw.headshots <= raw.hits)].copy()   # 3 records have more headshots than hits
    out = pd.DataFrame({
        "player": [f"cod_{i:04d}" for i in range(len(d))],   # names dropped: not needed
        "accuracy": d.hits / d.shots,
        "headshot_rate": d.headshots / d.hits.clip(lower=1),
        "kills_per_game": d.kills / d.gamesPlayed,
        "deaths_per_game": d.deaths / d.gamesPlayed,
        "kd_ratio": d.kills / d.deaths.clip(lower=1),
        "win_rate": d.wins / d.gamesPlayed,
        "score_per_minute": d.scorePerMinute,
        "games": d.gamesPlayed,
    })
    return out.round(5).reset_index(drop=True)


def build() -> dict:
    """Rebuild data/processed from data/raw. Returns the reference values."""
    cod = clean_cod(pd.read_csv(RAW_COD))
    COD.parent.mkdir(parents=True, exist_ok=True)
    cod.to_csv(COD, index=False)
    ref = {"source": "Call of Duty: Modern Warfare leaderboard players (Kaggle, CC0), cleaned",
           "players": len(cod), "quantiles": QUANTILES,
           **{c: [round(float(v), 5) for v in cod[c].quantile(QUANTILES)]
              for c in ("accuracy", "headshot_rate", "kd_ratio", "kills_per_game", "deaths_per_game")}}
    REFERENCE.write_text(json.dumps(ref, indent=1) + "\n")
    reference.cache_clear()
    return ref


@lru_cache(maxsize=1)
def reference() -> dict | None:
    """Real percentiles, or None if data/processed/reference.json is missing."""
    return json.loads(REFERENCE.read_text()) if REFERENCE.exists() else None


def quantile(name: str, q: float) -> float | None:
    """Real value of `name` at quantile q (0..1), linearly interpolated."""
    ref = reference()
    if ref is None or name not in ref:
        return None
    return float(np.interp(q, ref["quantiles"], ref[name]))


def percentile_of(name: str, value: float) -> float | None:
    """Share of real players below `value` (0..1)."""
    ref = reference()
    if ref is None or name not in ref:
        return None
    return float(np.interp(value, ref[name], ref["quantiles"]))


def load_cod() -> pd.DataFrame:
    return pd.read_csv(COD)


# ---- checks ------------------------------------------------------------------------------
def _real_matrix(d: pd.DataFrame) -> np.ndarray:
    X = d[REAL_FEATURES].to_numpy(float).copy()
    for f in REAL_SKEWED:
        i = REAL_FEATURES.index(f)
        X[:, i] = np.log1p(X[:, i])
    return X


def cluster_real(seed: int = 0, n_boot: int = 30, drop_outliers: bool = True) -> dict:
    """The analytics pipeline (log-transform, StandardScaler, k-means k=3) on
    real players, with the closest features they have: accuracy, headshot
    rate, kills per game (aggression) and deaths per game (exposure).
    Reports how well separated and how stable the clusters are.
    drop_outliers: leave out players with more than 3x the median kills per
    game (a small group near 127 per game, probably another game mode)."""
    from sklearn.cluster import KMeans
    from sklearn.metrics import adjusted_rand_score, silhouette_score
    from sklearn.preprocessing import StandardScaler

    d = load_cod()
    if drop_outliers:
        d = d[d.kills_per_game <= 3 * d.kills_per_game.median()].reset_index(drop=True)
    Xs = StandardScaler().fit_transform(_real_matrix(d))
    sil = {}
    for k in (2, 3, 4, 5):
        lab = KMeans(n_clusters=k, n_init=20, random_state=seed).fit_predict(Xs)
        sil[k] = round(float(silhouette_score(Xs, lab)), 3)
    km = KMeans(n_clusters=3, n_init=50, random_state=seed).fit(Xs)
    base = km.labels_
    rng = np.random.default_rng(seed)
    aris = []
    for _ in range(n_boot):   # refit on resampled players, compare labels on everyone
        idx = rng.integers(0, len(Xs), len(Xs))
        b = KMeans(n_clusters=3, n_init=10, random_state=int(rng.integers(1e9))).fit(Xs[idx])
        aris.append(adjusted_rand_score(base, b.predict(Xs)))
    d["cluster"] = base
    cent = d.groupby("cluster")[REAL_FEATURES + ["kd_ratio"]].median()
    names = {}
    struggling = int(cent["kd_ratio"].idxmin())
    names[struggling] = "Struggling"
    rest = cent.drop(index=struggling)
    aggressive = int(rest["kills_per_game"].idxmax())
    names[aggressive] = "Aggressive"
    names[int(rest.drop(index=aggressive).index[0])] = "Cautious"
    sizes = d["cluster"].map(names).value_counts().to_dict()
    return {"note": "real players (Call of Duty: MW leaderboard, Kaggle CC0)",
            "players": len(d), "outliers_dropped": drop_outliers, "silhouette_by_k": sil, "silhouette_k3": sil[3],
            "bootstrap_ari_mean": round(float(np.mean(aris)), 3),
            "bootstrap_ari_min": round(float(np.min(aris)), 3),
            "sizes": {k: int(v) for k, v in sizes.items()},
            "centroids_median": {names[int(i)]: {c: round(float(v), 3) for c, v in row.items()}
                                 for i, row in cent.iterrows()}}


def engagement_check(seed: int = 0, rows: int | None = None) -> dict:
    """SYNTHETIC behaviour dataset: how well engagement can be predicted, and
    whether game difficulty is related to it at all. rows: use a sample (tests)."""
    from scipy.stats import chi2_contingency
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.model_selection import cross_val_score

    d = pd.read_csv(RAW_BEHAVIOR)
    if rows:
        d = d.sample(rows, random_state=seed)
    y = d["EngagementLevel"]
    X = pd.get_dummies(d.drop(columns=["PlayerID", "EngagementLevel"]), dtype=float)
    clf = HistGradientBoostingClassifier(random_state=seed)
    acc = cross_val_score(clf, X, y, cv=5, scoring="accuracy")
    diff = pd.get_dummies(d[["GameDifficulty"]], dtype=float)
    acc_diff = cross_val_score(HistGradientBoostingClassifier(random_state=seed), diff, y, cv=5, scoring="accuracy")
    table = pd.crosstab(d["GameDifficulty"], y)
    chi = chi2_contingency(table)
    return {"note": "SYNTHETIC dataset (its author says so); not evidence about real players",
            "rows": len(d), "majority_baseline": round(float(y.value_counts(normalize=True).max()), 3),
            "accuracy_all_features": round(float(acc.mean()), 3),
            "accuracy_difficulty_only": round(float(acc_diff.mean()), 3),
            "difficulty_vs_engagement_p": float(f"{chi.pvalue:.3g}"),
            "engagement_share_by_difficulty": (table.div(table.sum(axis=1), axis=0).round(3)).to_dict(orient="index")}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--download", action="store_true")
    a = ap.parse_args()
    if a.download:
        download()
    ref = build()
    print(json.dumps({"reference_median": {k: ref[k][10] for k in ("accuracy", "headshot_rate", "kd_ratio")},
                      "players": ref["players"], "clusters": cluster_real(),
                      "clusters_all_players": cluster_real(drop_outliers=False),
                      "engagement": engagement_check()}, indent=2))
