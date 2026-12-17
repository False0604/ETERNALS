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
