"""Tests for P4 analytics AI modules: synth, analytics, and tips."""

from __future__ import annotations

import ai.analytics as analytics
from ai.synth import make_sessions
from ai.tips import tips


def test_make_sessions_shape_and_keys() -> None:
    sessions = make_sessions(n=300, seed=0)
    assert len(sessions) == 300
    expected_keys = {
        "accuracy",
        "avg_reaction_ms",
        "dmg_per_min",
        "wall_time_ratio",
        "speed_px_s",
    }
    for s in sessions:
        assert expected_keys.issubset(s.keys())
        assert 0.0 <= s["accuracy"] <= 1.0
        assert 0.0 <= s["wall_time_ratio"] <= 1.0
        assert s["speed_px_s"] > 0


def test_session_features_aggregation() -> None:
    assert analytics.session_features([]) == {
        "accuracy": 0.0,
        "avg_reaction_ms": 0.0,
        "dmg_per_min": 0.0,
        "wall_time_ratio": 0.0,
        "speed_px_s": 0.0,
    }

    waves = [
        {
            "shots": 80,
            "hits": 40,
            "avg_reaction_ms": 400,
            "damage_taken_ratio": 0.4,
            "distance_px": 5400,
            "wall_time_ratio": 0.2,
            "duration_s": 30,
        },
        {
            "shots": 20,
            "hits": 10,
            "avg_reaction_ms": 440,
            "damage_taken_ratio": 0.6,
            "distance_px": 3600,
            "wall_time_ratio": 0.1,
            "duration_s": 30,
        },
    ]
    feats = analytics.session_features(waves)
    assert feats["accuracy"] == 0.5
    assert feats["avg_reaction_ms"] == 420.0
    assert feats["dmg_per_min"] == 1.0
    assert feats["wall_time_ratio"] == 0.15
    assert feats["speed_px_s"] == 150.0


def test_fit_and_predict_clusters() -> None:
    sessions = make_sessions(n=300, seed=42)
    analytics.fit_clusters(sessions)

    # accuracies on the real-player scale (median 18.5%, ai/real_data.py);
    # the original 0.30 / 0.60 / 0.32 are above almost every real player
    aggressive = {
        "accuracy": 0.15,
        "avg_reaction_ms": 290,
        "dmg_per_min": 0.70,
        "wall_time_ratio": 0.08,
        "speed_px_s": 255,
    }
    cautious = {
        "accuracy": 0.21,
        "avg_reaction_ms": 580,
        "dmg_per_min": 0.50,
        "wall_time_ratio": 0.45,
        "speed_px_s": 120,
    }
    struggling = {
        "accuracy": 0.17,
        "avg_reaction_ms": 520,
        "dmg_per_min": 1.85,
        "wall_time_ratio": 0.22,
        "speed_px_s": 145,
    }

    assert analytics.predict_cluster(aggressive) == "Aggressive"
    assert analytics.predict_cluster(cautious) == "Cautious"
    assert analytics.predict_cluster(struggling) == "Struggling"


def test_player_profile_layers_and_trend() -> None:
    waves = [
        {
            "shots": 80,
            "hits": 24,
            "avg_reaction_ms": 520,
            "damage_taken_ratio": 0.7,
            "distance_px": 4200,
            "wall_time_ratio": 0.30,
            "duration_s": 30,
            "survived": True,
        },
        {
            "shots": 80,
            "hits": 48,
            "avg_reaction_ms": 340,
            "damage_taken_ratio": 0.3,
            "distance_px": 6000,
            "wall_time_ratio": 0.14,
            "duration_s": 30,
            "survived": True,
        },
    ]
    prof = analytics.player_profile(waves)
    assert prof["cluster"] in {"Aggressive", "Cautious", "Struggling"}
    assert 0.0 < prof["cluster_confidence"] <= 1.0
    assert abs(sum(prof["cluster_probabilities"].values()) - 1.0) < 0.01
    assert prof["skill_level"] in {"Beginner", "Intermediate", "Advanced"}
    assert isinstance(prof["strengths"], list) and len(prof["strengths"]) >= 1
    assert isinstance(prof["weaknesses"], list) and len(prof["weaknesses"]) >= 1
    assert prof["trend"] == "improving"


def test_model_save_and_load(tmp_path) -> None:
    model_file = tmp_path / "cluster_model.pkl"
    sessions = make_sessions(n=300, seed=0)
    analytics.fit_clusters(sessions)
    analytics.save_model(model_file)
    assert model_file.is_file()

    analytics._scaler = None
    analytics._kmeans = None
    assert analytics.load_model(model_file) is True
    assert analytics.predict_cluster(sessions[0]) in {"Aggressive", "Cautious", "Struggling"}


def test_tips_template_fallback_and_llm_success(monkeypatch) -> None:
    for var in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(var, raising=False)

    features = {
        "accuracy": 0.35,
        "avg_reaction_ms": 500,
        "dmg_per_min": 1.4,
        "wall_time_ratio": 0.32,
        "speed_px_s": 130,
    }
    deaths = [{"x": 312, "y": 140, "enemy_type": "shooter"}]

    res = tips(features, "Struggling", deaths)
    assert res["source"] == "template"
    assert len(res["tips"]) == 3
    assert all(isinstance(t, str) and len(t.split()) <= 20 for t in res["tips"])

    monkeypatch.setenv("GEMINI_API_KEY", "dummy-test-key")
    monkeypatch.setattr(
        "ai.tips._call_llm",
        lambda payload: [
            "Strafe sideways against shooters.",
            "Stay near center for escape routes.",
            "Fire in short controlled bursts.",
        ],
    )
    res_llm = tips(features, "Struggling", deaths)
    assert res_llm["source"] == "llm"
    assert len(res_llm["tips"]) == 3
