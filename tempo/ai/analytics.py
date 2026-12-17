"""Player analytics and k-means playstyle clustering for Tempo (P4)."""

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
    """Load pre-trained clustering model from disk if available."""
    global _scaler, _kmeans, _cluster_names
    if not path.is_file():
        return False
    payload = pickle.loads(path.read_bytes())
    _scaler = payload["scaler"]
    _kmeans = payload["kmeans"]
    _cluster_names = payload["cluster_names"]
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
    """Predict playstyle cluster label for a player feature dict."""
    _ensure_fitted()
    assert _scaler is not None and _kmeans is not None
    vec = np.array([_to_feature_vector(features)], dtype=float)
    scaled = _scaler.transform(vec)
    cluster_id = int(_kmeans.predict(scaled)[0])
    return _cluster_names[cluster_id]


def player_profile(waves: list[dict]) -> dict:
    """Build Layer 3 player profile (strengths, weaknesses, skill level) and Layer 5 trend."""
    features = session_features(waves)
    cluster = predict_cluster(features)

    strengths: list[str] = []
    weaknesses: list[str] = []

    if features["accuracy"] >= 0.50:
        strengths.append("Accurate shooting")
    elif waves:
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
        features["accuracy"] * 0.4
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


if __name__ == "__main__":
    import json

    print(json.dumps(train_local_model(), indent=2))
