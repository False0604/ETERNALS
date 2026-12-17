"""Player analytics and k-means playstyle clustering for Tempo (P4).

Pipeline:
  1. aggregate a player's waves into 5 features (session_features)
  2. log-transform the skewed ones (reaction time, damage per minute, wall time)
  3. StandardScaler
  4. KMeans, k = 3, on synthetic sessions from ai/synth.py; the fitted model
     is saved to cluster_model.pkl and loaded on first use
  5. name each cluster from its centroid: most damage taken = Struggling,
     fastest of the rest = Aggressive, the last = Cautious
  6. player_profile: strengths, weaknesses, skill level and trend (layers 3 and 5).
     The accuracy cut-offs and the accuracy part of the skill score come from
     real players' percentiles (ai/real_data.py) when data/processed exists.
  7. extra_signals: death positions (heatmap) and killer enemy types, plus
     optional damage-by-enemy, time to first damage and headshot rate

Run  python -m ai.analytics  (from tempo/) to retrain and save the model, then
print a held-out check on synthetic sessions and save cluster.png.
"""

from __future__ import annotations

from pathlib import Path
import pickle

from joblib import Parallel, delayed
import numpy as np
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

FEATURE_KEYS = (
    "accuracy",
    "avg_reaction_ms",
    "dmg_per_min",
    "wall_time_ratio",
    "speed_px_s",
)
SKEWED_KEYS = {"avg_reaction_ms", "dmg_per_min", "wall_time_ratio"}
MODEL_PATH = Path(__file__).resolve().parent / "cluster_model.pkl"
FEATURES = list(FEATURE_KEYS)
NAMES = ["Aggressive", "Cautious", "Struggling"]
UNCLASSIFIED = "Unclassified"   # no waves yet
SEED = 0

_scaler: StandardScaler | None = None
_kmeans: KMeans | None = None
_cluster_names: dict[int, str] = {}


def session_features(waves: list[dict]) -> dict:
    """Aggregate per-wave telemetry into session-level player features."""
    if not waves:
        return {
            "accuracy": 0.0,
            "avg_reaction_ms": 0.0,
            "dmg_per_min": 0.0,
            "wall_time_ratio": 0.0,
            "speed_px_s": 0.0,
        }

    total_shots = sum(max(0, int(w.get("shots", 0))) for w in waves)
    total_hits = sum(max(0, int(w.get("hits", 0))) for w in waves)
    accuracy = (total_hits / total_shots) if total_shots > 0 else 0.0

    durations = [max(0.0, float(w.get("duration_s", 30.0))) for w in waves]
    total_duration_s = sum(durations)
    if total_duration_s <= 0.0:
        durations = [30.0] * len(waves)
        total_duration_s = 30.0 * len(waves)

    total_dmg = sum(max(0.0, float(w.get("damage_taken_ratio", 0.0))) for w in waves)
    dmg_per_min = total_dmg / (total_duration_s / 60.0)

    total_dist = sum(max(0.0, float(w.get("distance_px", 0.0))) for w in waves)
    speed_px_s = total_dist / total_duration_s

    weighted_reaction = sum(
        max(0.0, float(w.get("avg_reaction_ms", 0.0))) * d
        for w, d in zip(waves, durations)
    )
    avg_reaction_ms = weighted_reaction / total_duration_s

    weighted_wall = sum(
        max(0.0, float(w.get("wall_time_ratio", 0.0))) * d
        for w, d in zip(waves, durations)
    )
    wall_time_ratio = weighted_wall / total_duration_s

    return {
        "accuracy": round(accuracy, 4),
        "avg_reaction_ms": round(avg_reaction_ms, 1),
        "dmg_per_min": round(dmg_per_min, 4),
        "wall_time_ratio": round(wall_time_ratio, 4),
        "speed_px_s": round(speed_px_s, 1),
    }


def _to_feature_vector(session: dict) -> list[float]:
    """Extract and log-transform skewed features into a fixed-order vector."""
    if "waves" in session and "accuracy" not in session:
        session = session_features(session["waves"])

    row: list[float] = []
    for key in FEATURE_KEYS:
        val = max(0.0, float(session.get(key, 0.0)))
        if key in SKEWED_KEYS:
            val = float(np.log1p(val))
        row.append(val)
    return row


def _name_centroids(centers: np.ndarray) -> dict[int, str]:
    """Map k=3 centroid indices to Aggressive, Cautious, or Struggling."""
    idx_dmg = FEATURE_KEYS.index("dmg_per_min")
    idx_speed = FEATURE_KEYS.index("speed_px_s")

    remaining = {0, 1, 2}
    struggling_id = max(remaining, key=lambda i: centers[i, idx_dmg])
    remaining.remove(struggling_id)

    aggressive_id = max(remaining, key=lambda i: centers[i, idx_speed])
    remaining.remove(aggressive_id)

    cautious_id = next(iter(remaining))
    return {
        struggling_id: "Struggling",
        aggressive_id: "Aggressive",
        cautious_id: "Cautious",
    }


def fit_clusters(sessions: list[dict]) -> None:
    """Fit StandardScaler and KMeans (k=3) on session feature dicts."""
    global _scaler, _kmeans, _cluster_names

    if len(sessions) < 3:
        raise ValueError("Need at least 3 sessions to fit k=3 clusters.")

    matrix = np.array([_to_feature_vector(s) for s in sessions], dtype=float)
    scaler = StandardScaler()
    scaled = scaler.fit_transform(matrix)

    kmeans = KMeans(n_clusters=3, n_init=50, random_state=0)
    kmeans.fit(scaled)

    _scaler = scaler
    _kmeans = kmeans
    _cluster_names = _name_centroids(kmeans.cluster_centers_)


def save_model(path: Path = MODEL_PATH) -> Path:
    """Persist fitted scaler, k-means model, and centroid labels locally."""
    if _scaler is None or _kmeans is None:
        raise RuntimeError("Model is not fitted yet.")
    payload = {
        "scaler": _scaler,
        "kmeans": _kmeans,
        "cluster_names": _cluster_names,
    }
    path.write_bytes(pickle.dumps(payload))
    return path


def load_model(path: Path = MODEL_PATH) -> bool:
    """Load pre-trained clustering model from disk if available. A file that
    cannot be read (for example saved by another scikit-learn version) returns
    False, so the caller refits instead of failing."""
    global _scaler, _kmeans, _cluster_names
    if not path.is_file():
        return False
    try:
        payload = pickle.loads(path.read_bytes())
        scaler, kmeans, names = payload["scaler"], payload["kmeans"], payload["cluster_names"]
        scaler.transform(np.zeros((1, len(FEATURE_KEYS))))   # fails fast on a broken artifact
    except Exception:   # noqa: BLE001
        return False
    _scaler, _kmeans, _cluster_names = scaler, kmeans, names
    return True


def _ensure_fitted() -> None:
    """Load saved local model or fit on synthetic sessions if needed."""
    if _scaler is not None and _kmeans is not None:
        return
    if load_model():
        return
    from ai.synth import make_sessions

    fit_clusters(make_sessions(n=3000, seed=0))


def _cluster_probabilities(features: dict) -> dict[str, float]:
    """Compute softmax membership probabilities from distances to centroids."""
    _ensure_fitted()
    assert _scaler is not None and _kmeans is not None
    vec = np.array([_to_feature_vector(features)], dtype=float)
    scaled = _scaler.transform(vec)
    dists = _kmeans.transform(scaled)[0]
    weights = np.exp(-dists)
    probs = weights / weights.sum()
    return {
        _cluster_names[cid]: round(float(probs[cid]), 4)
        for cid in sorted(_cluster_names)
    }


def predict_cluster(features: dict) -> str:
    """Predict playstyle cluster label for a player feature dict
    ("Unclassified" when there is no data yet)."""
    if not features or not any(features.get(f) for f in FEATURE_KEYS):
        return UNCLASSIFIED
    _ensure_fitted()
    assert _scaler is not None and _kmeans is not None
    vec = np.array([_to_feature_vector(features)], dtype=float)
    scaled = _scaler.transform(vec)
    cluster_id = int(_kmeans.predict(scaled)[0])
    return _cluster_names[cluster_id]


def accuracy_cutoffs() -> tuple[float, float]:
    """(weak below, strong at or above): the 25th and 75th percentile of REAL
    players' accuracy (ai/real_data.py), or the original 0.50 split without data."""
    from ai.real_data import quantile
    lo, hi = quantile("accuracy", 0.25), quantile("accuracy", 0.75)
    return (lo, hi) if lo is not None and hi is not None else (0.50, 0.50)


def accuracy_score(accuracy: float) -> float:
    """0..1 accuracy score for the skill level: the share of real players this
    accuracy beats, or the raw accuracy without data."""
    from ai.real_data import percentile_of
    p = percentile_of("accuracy", accuracy)
    return accuracy if p is None else p


def player_profile(waves: list[dict]) -> dict:
    """Build Layer 3 player profile (strengths, weaknesses, skill level) and Layer 5 trend."""
    features = session_features(waves)
    cluster = predict_cluster(features)

    strengths: list[str] = []
    weaknesses: list[str] = []

    weak_acc, strong_acc = accuracy_cutoffs()
    if features["accuracy"] >= strong_acc:
        strengths.append("Accurate shooting")
    elif waves and features["accuracy"] < weak_acc:
        weaknesses.append("Low shot accuracy")

    if features["avg_reaction_ms"] <= 380 and waves:
        strengths.append("Fast target reaction")
    elif features["avg_reaction_ms"] > 450:
        weaknesses.append("Slow reaction time")

    if features["wall_time_ratio"] <= 0.18 and waves:
        strengths.append("Strong arena positioning")
    elif features["wall_time_ratio"] > 0.25:
        weaknesses.append("Hugs walls too often")

    if features["dmg_per_min"] <= 0.8 and waves:
        strengths.append("Good damage avoidance")
    elif features["dmg_per_min"] > 1.1:
        weaknesses.append("High damage taken per minute")

    if features["speed_px_s"] >= 180:
        strengths.append("Active movement and kiting")
    elif waves and features["speed_px_s"] < 130:
        weaknesses.append("Low movement speed")

    survived_rate = (
        sum(1 for w in waves if w.get("survived", True)) / len(waves)
        if waves
        else 0.0
    )
    score = (
        accuracy_score(features["accuracy"]) * 0.4
        + survived_rate * 0.4
        + max(0.0, 1.0 - features["dmg_per_min"] / 2.5) * 0.2
    )
    if not waves or score < 0.45:
        skill_level = "Beginner"
    elif score < 0.70:
        skill_level = "Intermediate"
    else:
        skill_level = "Advanced"

    trend = "insufficient_data"
    if len(waves) >= 2:
        mid = len(waves) // 2
        early = session_features(waves[:mid])
        recent = session_features(waves[mid:])
        acc_delta = recent["accuracy"] - early["accuracy"]
        dmg_delta = recent["dmg_per_min"] - early["dmg_per_min"]
        if acc_delta >= 0.03 or dmg_delta <= -0.15:
            trend = "improving"
        elif acc_delta <= -0.05 or dmg_delta >= 0.25:
            trend = "declining"
        else:
            trend = "steady"

    probs = _cluster_probabilities(features)
    return {
        "features": features,
        "cluster": cluster,
        "cluster_confidence": probs.get(cluster, 0.0),
        "cluster_probabilities": probs,
        "skill_level": skill_level,
        "strengths": strengths or ["Consistent wave participation"],
        "weaknesses": weaknesses or ["No major weaknesses detected"],
        "trend": trend,
    }


# ---- death positions, killer types and other shooter signals ---------------------------
HEATMAP_SIZE = (800.0, 600.0)   # the Unreal plugin maps deaths onto this box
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
    """Shooter signals beyond the 5 cluster features: death positions and
    killer enemy types, plus the optional wave fields time_to_first_damage_s,
    damage_by_enemy and headshots when the game sends them."""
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
    """Reference values for tips ("your accuracy 12%, typical 19%"): the REAL
    median for accuracy and headshot rate (ai/real_data.py), and the mean over
    300 synthetic sessions for features the real data lacks."""
    from ai.real_data import quantile
    from ai.synth import make_sessions
    rows = make_sessions(300, seed=SEED)
    out = {f: round(float(np.mean([r[f] for r in rows])), 3) for f in FEATURE_KEYS}
    for f in ("accuracy", "headshot_rate"):
        q = quantile(f, 0.5)
        if q is not None:
            out[f] = round(q, 3)
    return out


# ---- checks and reports ------------------------------------------------------------------
def centroids() -> dict[str, dict]:
    """Cluster centres in the original feature units, keyed by name."""
    _ensure_fitted()
    assert _scaler is not None and _kmeans is not None
    raw = _scaler.inverse_transform(_kmeans.cluster_centers_)
    out = {}
    for cid, row in enumerate(raw):
        vals = dict(zip(FEATURE_KEYS, row))
        for f in SKEWED_KEYS:
            vals[f] = float(np.expm1(vals[f]))
        out[_cluster_names[cid]] = {f: round(float(v), 3) for f, v in vals.items()}
    return out


def _eval_k(scaled: np.ndarray, k: int) -> tuple[int, float]:
    """Evaluate silhouette score for a candidate cluster count k."""
    km = KMeans(n_clusters=k, n_init=25, random_state=0)
    labels = km.fit_predict(scaled)
    return k, round(float(silhouette_score(scaled, labels)), 4)


def train_local_model(n: int = 3000, seed: int = 0, save: bool = True) -> dict:
    """Train local k-means on all CPU cores, validate k=2..5, and save artifact."""
    from ai.synth import make_sessions

    sessions = make_sessions(n=n, seed=seed)
    fit_clusters(sessions)
    assert _scaler is not None and _kmeans is not None

    matrix = np.array([_to_feature_vector(s) for s in sessions], dtype=float)
    scaled = _scaler.transform(matrix)

    k_scores = dict(
        Parallel(n_jobs=-1)(delayed(_eval_k)(scaled, k) for k in (2, 3, 4, 5))
    )

    labels = _kmeans.predict(scaled)
    counts = {
        _cluster_names[cid]: int((labels == cid).sum())
        for cid in sorted(_cluster_names)
    }
    if save:
        save_model()

    return {
        "samples": n,
        "silhouette_score": k_scores[3],
        "k_sweep_silhouette": k_scores,
        "cluster_counts": counts,
        "model_path": str(MODEL_PATH) if save else None,
    }


def report(seed: int = SEED, n: int = 300) -> dict:
    """Fit on n synthetic sessions and check labels on n held-out ones.
    Refits the in-memory model; the saved artifact is not touched."""
    from sklearn.metrics import adjusted_rand_score
    from ai.synth import make_sessions

    train = make_sessions(n, seed=seed)
    test = make_sessions(n, seed=seed + 1)
    fit_clusters(train)
    assert _scaler is not None and _kmeans is not None
    scaled = _scaler.transform(np.array([_to_feature_vector(s) for s in train], dtype=float))
    pred = [predict_cluster(s) for s in test]
    truth = [s["archetype"].capitalize() for s in test]
    return {
        "note": "synthetic sessions",
        "silhouette_train": round(float(silhouette_score(scaled, _kmeans.labels_)), 3),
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

    _ensure_fitted()
    assert _scaler is not None and _kmeans is not None
    sessions = make_sessions(300, seed=seed)
    Xs = _scaler.transform(np.array([_to_feature_vector(s) for s in sessions], dtype=float))
    pca = PCA(n_components=2, random_state=seed).fit(Xs)
    P = pca.transform(Xs)
    names = [_cluster_names[int(k)] for k in _kmeans.predict(Xs)]
    colors = {"Aggressive": "#e4002b", "Cautious": "#1f77b4", "Struggling": "#ff9f1c"}
    fig, ax = plt.subplots(figsize=(7, 5))
    for n in NAMES:
        m = [x == n for x in names]
        ax.scatter(P[m, 0], P[m, 1], s=14, alpha=0.7, color=colors[n], label=n)
    C = pca.transform(_kmeans.cluster_centers_)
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

    print(json.dumps(train_local_model(), indent=2))   # retrains and saves cluster_model.pkl
    print("saved", save_chart())
    print(json.dumps(report(), indent=2))
