"""Session features and playstyle clusters (METHODOLOGY.md section 6).

Pipeline: log1p on skewed features -> StandardScaler -> KMeans (k = 3, n_init = 10),
trained on synthetic sessions from ai/synth.py. Clusters are named from their
centroids by rule, not by matching the synthetic labels.
"""
import numpy as np
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

from ai.scoring import components
from ai.synth import FEATURES, make_sessions

SKEWED = {"hits_per_min", "talks_per_min", "idle_ratio", "timeouts"}
K = 3

_model: dict | None = None


def session_features(segments: list[dict]) -> dict:
    """Aggregate a player's segment records into the clustering features."""
    if not segments:
        return {}
    secs = sum(max(s.get("duration_s", 0), 0.5) for s in segments)
    mins = secs / 60
    comps = [components(s) for s in segments]
    return {
        "pace": round(float(np.mean([c["pace"] for c in comps])), 3),
        "efficiency": round(float(np.mean([c["efficiency"] for c in comps])), 3),
        "hits_per_min": round(sum(s.get("hits", 0) for s in segments) / mins, 3),
        "idle_ratio": round(sum(s.get("idle_s", 0) for s in segments) / secs, 3),
        "yaw_per_s": round(sum(s.get("yaw_sweep_deg", 0) for s in segments) / secs, 2),
        "sprint_ratio": round(sum(s.get("sprint_s", 0) for s in segments) / secs, 3),
        "talks_per_min": round(sum(s.get("npc_talks", 0) for s in segments) / mins, 3),
        "timeouts": sum(1 for s in segments if s.get("end_reason") == "timeout"),
    }


def _matrix(sessions: list[dict]) -> np.ndarray:
    return np.array([[np.log1p(s[f]) if f in SKEWED else s[f] for f in FEATURES] for s in sessions])


def _name_clusters(centroids: np.ndarray) -> dict[int, str]:
    """Centroids are in scaled units. Lost = most idle + sweep + timeouts,
    Speedrunner = most pace + sprint of the rest, Explorer = the remaining one."""
    idx = {f: i for i, f in enumerate(FEATURES)}
    lost_score = centroids[:, idx["idle_ratio"]] + centroids[:, idx["yaw_per_s"]] + centroids[:, idx["timeouts"]]
    lost = int(np.argmax(lost_score))
    rest = [i for i in range(len(centroids)) if i != lost]
    speed = max(rest, key=lambda i: centroids[i, idx["pace"]] + centroids[i, idx["sprint_ratio"]])
    explorer = next(i for i in rest if i != speed)
    return {lost: "Lost", speed: "Speedrunner", explorer: "Explorer"}


def fit_clusters(sessions: list[dict] | None = None, seed: int = 0) -> dict:
    global _model
    sessions = sessions or make_sessions(seed=seed)
    X = _matrix(sessions)
    scaler = StandardScaler().fit(X)
    Xs = scaler.transform(X)
    km = KMeans(n_clusters=K, n_init=10, random_state=seed).fit(Xs)
    _model = {"scaler": scaler, "km": km, "names": _name_clusters(km.cluster_centers_),
              "silhouette": round(float(silhouette_score(Xs, km.labels_)), 3),
              "reference": {f: (float(np.mean([s[f] for s in sessions])), float(np.std([s[f] for s in sessions])))
                            for f in FEATURES}}
    return _model


def model() -> dict:
    return _model or fit_clusters()


def predict_cluster(features: dict) -> str:
    if not features:
        return "Unclassified"
    m = model()
    x = m["scaler"].transform(_matrix([features]))
    return m["names"][int(m["km"].predict(x)[0])]


def silhouette_by_k(ks=(2, 3, 4, 5), seed: int = 0) -> dict:
    """Quality check reported in the methodology: silhouette for k = 2..5."""
    Xs = StandardScaler().fit_transform(_matrix(make_sessions(seed=seed)))
    return {k: round(float(silhouette_score(Xs, KMeans(n_clusters=k, n_init=10, random_state=seed).fit_predict(Xs))), 3)
            for k in ks}


# Direction in which each feature is a weakness (+1 = high is bad, -1 = low is bad).
WEAK_DIRECTION = {"pace": -1, "efficiency": -1, "hits_per_min": 1, "idle_ratio": 1,
                  "yaw_per_s": 1, "timeouts": 1}


def weaknesses(features: dict, top: int = 3) -> list[dict]:
    """Rank features by how far they are on the bad side of the synthetic population mean."""
    if not features:
        return []
    ref = model()["reference"]
    out = []
    for f, sign in WEAK_DIRECTION.items():
        mu, sd = ref[f]
        z = sign * (features[f] - mu) / (sd or 1)
        if z > 0:
            out.append({"feature": f, "value": features[f], "z": round(z, 2)})
    return sorted(out, key=lambda w: -w["z"])[:top]
