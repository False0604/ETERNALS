"""Player features and playstyle clusters. Owner: P4.

TODO (P4): log-transform skewed features, StandardScaler, KMeans k=3 trained on
ai/synth.py sessions, name clusters from their centroids.
"""


def session_features(waves: list[dict]) -> dict:
    # STUB: simple averages so the dashboard has numbers. Extend as needed.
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


def fit_clusters(sessions: list[dict]) -> None:
    raise NotImplementedError("P4: train KMeans here")


def predict_cluster(features: dict) -> str:
    # STUB
    return "Unclassified"
