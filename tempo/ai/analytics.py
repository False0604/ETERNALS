"""Player features and playstyle clusters. Owner: P4.

Pipeline (after arXiv 2210.09911; k-means for player telemetry after
Drachen et al., arXiv 1407.3950):
  1. aggregate a player's waves into 5 features
  2. log-transform the skewed ones (reaction time, damage per minute, speed)
  3. StandardScaler
  4. KMeans, k = 3, trained on 300 synthetic sessions from ai/synth.py
  5. name each cluster from its centroid (Aggressive, Cautious, Struggling)

The model trains on first use (well under a second) and is cached in memory.
Run  python -m ai.analytics  (from tempo/) for a training report and cluster.png.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment
from sklearn.cluster import KMeans
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler

FEATURES = ["accuracy", "avg_reaction_ms", "dmg_per_min", "wall_time_ratio", "speed_px_s"]
SKEWED = ["avg_reaction_ms", "dmg_per_min", "speed_px_s"]
NAMES = ["Aggressive", "Cautious", "Struggling"]
UNCLASSIFIED = "Unclassified"
K = 3
SEED = 0

_model: Pipeline | None = None
_labels: dict[int, str] = {}


def session_features(waves: list[dict]) -> dict:
    if not waves:
        return {"accuracy": 0.0, "avg_reaction_ms": 0.0, "dmg_per_min": 0.0, "wall_time_ratio": 0.0, "speed_px_s": 0.0}
    shots = sum(w.get("shots", 0) for w in waves) or 1
    secs = sum(w.get("duration_s", 30) for w in waves) or 1
    n = len(waves)
    return {
        "accuracy": round(sum(w.get("hits", 0) for w in waves) / shots, 3),
        "avg_reaction_ms": round(sum(w.get("avg_reaction_ms", 0) for w in waves) / n, 1),
        "dmg_per_min": round(sum(w.get("damage_taken_ratio", 0) for w in waves) / secs * 60, 3),
        "wall_time_ratio": round(sum(w.get("wall_time_ratio", 0) for w in waves) / n, 3),
        "speed_px_s": round(sum(w.get("distance_px", 0) for w in waves) / secs, 1),
    }


HEATMAP_SIZE = (800.0, 600.0)   # the plugin maps deaths onto this box
HEATMAP_BINS = (4, 3)           # 200 x 200 cells


def death_heatmap(deaths: list[dict], bins: tuple[int, int] = HEATMAP_BINS) -> dict:
    """Death counts on a coarse grid, plus the cell with the most deaths."""
    grid = np.zeros((bins[1], bins[0]), dtype=int)
    for d in deaths:
        cx = int(np.clip(d.get("x", 0) / HEATMAP_SIZE[0] * bins[0], 0, bins[0] - 1))
        cy = int(np.clip(d.get("y", 0) / HEATMAP_SIZE[1] * bins[1], 0, bins[1] - 1))
        grid[cy, cx] += 1
    out = {"bins": list(bins), "grid": grid.tolist(), "hotspot": None}
    if deaths:
        cy, cx = np.unravel_index(int(grid.argmax()), grid.shape)
        col = ["left", "centre-left", "centre-right", "right"][cx] if bins[0] == 4 else str(cx)
        row = ["top", "middle", "bottom"][cy] if bins[1] == 3 else str(cy)
        out["hotspot"] = {"cell": [int(cx), int(cy)], "name": f"{row} {col}", "deaths": int(grid[cy, cx]),
                          "share": round(float(grid[cy, cx]) / len(deaths), 3)}
    return out


def extra_signals(waves: list[dict]) -> dict:
    """Shooter signals beyond the 5 cluster features. Optional wave fields
    (time_to_first_damage_s, damage_by_enemy, headshots) are used when sent."""
    deaths = [d for w in waves for d in w.get("deaths", [])]
    by_type: dict[str, int] = {}
    for d in deaths:
        by_type[d.get("enemy_type", "unknown")] = by_type.get(d.get("enemy_type", "unknown"), 0) + 1
    dmg: dict[str, float] = {}
    for w in waves:
        for k, v in (w.get("damage_by_enemy") or {}).items():
            dmg[k] = dmg.get(k, 0.0) + float(v)
    ttfd = [w["time_to_first_damage_s"] for w in waves if w.get("time_to_first_damage_s") is not None]
    hits = sum(w.get("hits", 0) for w in waves if w.get("headshots") is not None)
    heads = sum(w["headshots"] for w in waves if w.get("headshots") is not None)
    total_dmg = sum(dmg.values())
    return {
        "deaths": len(deaths),
        "deaths_by_enemy": dict(sorted(by_type.items(), key=lambda kv: -kv[1])),
        "damage_share_by_enemy": {k: round(v / total_dmg, 3) for k, v in sorted(dmg.items(), key=lambda kv: -kv[1])}
        if total_dmg else {},
        "avg_time_to_first_damage_s": round(float(np.mean(ttfd)), 1) if ttfd else None,
        "headshot_rate": round(heads / hits, 3) if hits else None,
        "heatmap": death_heatmap(deaths),
    }


def population_means() -> dict:
    """Mean of each cluster feature over the synthetic training sessions, as a
    reference point for tips ("your accuracy 31%, typical 45%")."""
    from ai.synth import make_sessions
    rows = make_sessions(300, seed=SEED)
    return {f: round(float(np.mean([r[f] for r in rows])), 3) for f in FEATURES}


def _log_skewed(X: np.ndarray) -> np.ndarray:
    X = np.array(X, dtype=float, copy=True)
    for f in SKEWED:
        i = FEATURES.index(f)
        X[:, i] = np.log1p(np.clip(X[:, i], 0, None))
    return X


def _matrix(rows: list[dict]) -> np.ndarray:
    return np.array([[float(r.get(f, 0.0)) for f in FEATURES] for r in rows])


def _name_clusters(centroids_z: np.ndarray) -> dict[int, str]:
    """Match each centroid (in scaled space) to the archetype it fits best."""
    z = {f: centroids_z[:, i] for i, f in enumerate(FEATURES)}
    score = np.column_stack([
        z["speed_px_s"] - z["accuracy"] - z["avg_reaction_ms"],         # Aggressive
        z["wall_time_ratio"] + z["avg_reaction_ms"] - z["dmg_per_min"],  # Cautious
        z["dmg_per_min"] - z["accuracy"],                                # Struggling
    ])
    rows, cols = linear_sum_assignment(-score)
    return {int(r): NAMES[c] for r, c in zip(rows, cols)}


def fit_clusters(sessions: list[dict]) -> None:
    global _model, _labels
    _model = Pipeline([
        ("log", FunctionTransformer(_log_skewed)),
        ("scale", StandardScaler()),
        ("kmeans", KMeans(n_clusters=K, n_init=10, random_state=SEED)),
    ])
    _model.fit(_matrix(sessions))
    _labels = _name_clusters(_model.named_steps["kmeans"].cluster_centers_)


def _ensure_model() -> Pipeline:
    if _model is None:
        from ai.synth import make_sessions
        fit_clusters(make_sessions(300, seed=SEED))
    return _model


def predict_cluster(features: dict) -> str:
    if not features or not any(features.get(f) for f in FEATURES):
        return UNCLASSIFIED   # no waves yet
    model = _ensure_model()
    return _labels[int(model.predict(_matrix([features]))[0])]


def centroids() -> dict[str, dict]:
    """Cluster centres in the original feature units, keyed by name."""
    model = _ensure_model()
    z = model.named_steps["kmeans"].cluster_centers_
    raw = model.named_steps["scale"].inverse_transform(z)
    out = {}
    for k, row in enumerate(raw):
        vals = dict(zip(FEATURES, row))
        for f in SKEWED:
            vals[f] = float(np.expm1(vals[f]))
        out[_labels[k]] = {f: round(float(v), 3) for f, v in vals.items()}
    return out


def report(seed: int = SEED) -> dict:
    """Train on synthetic sessions and check against held-out synthetic sessions."""
    from sklearn.metrics import adjusted_rand_score, silhouette_score
    from ai.synth import make_sessions

    train = make_sessions(300, seed=seed)
    test = make_sessions(300, seed=seed + 1)
    fit_clusters(train)
    model = _model
    Xs = model[:-1].transform(_matrix(train))
    pred = [predict_cluster(s) for s in test]
    truth = [s["archetype"].capitalize() for s in test]
    return {
        "note": "synthetic sessions",
        "silhouette_train": round(float(silhouette_score(Xs, model.named_steps["kmeans"].labels_)), 3),
        "label_accuracy_heldout": round(float(np.mean([p == t for p, t in zip(pred, truth)])), 3),
        "adjusted_rand_heldout": round(float(adjusted_rand_score(truth, pred)), 3),
        "centroids": centroids(),
    }


def save_chart(path: Path = Path(__file__).resolve().parent.parent / "cluster.png", seed: int = SEED) -> Path:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from sklearn.decomposition import PCA
    from ai.synth import make_sessions

    sessions = make_sessions(300, seed=seed)
    fit_clusters(sessions)
    Xs = _model[:-1].transform(_matrix(sessions))
    pca = PCA(n_components=2, random_state=seed).fit(Xs)
    P = pca.transform(Xs)
    names = [_labels[int(k)] for k in _model.named_steps["kmeans"].labels_]
    colors = {"Aggressive": "#e4002b", "Cautious": "#1f77b4", "Struggling": "#ff9f1c"}
    fig, ax = plt.subplots(figsize=(7, 5))
    for n in NAMES:
        m = [x == n for x in names]
        ax.scatter(P[m, 0], P[m, 1], s=14, alpha=0.7, color=colors[n], label=n)
    C = pca.transform(_model.named_steps["kmeans"].cluster_centers_)
    ax.scatter(C[:, 0], C[:, 1], marker="X", s=160, color="black", label="Centroids")
    ax.set_xlabel("PC 1")
    ax.set_ylabel("PC 2")
    ax.set_title("Playstyle clusters on 300 synthetic sessions (k-means, k=3)")
    ax.legend(frameon=False)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


if __name__ == "__main__":
    import json
    print(json.dumps(report(), indent=2))
    print("saved", save_chart())
