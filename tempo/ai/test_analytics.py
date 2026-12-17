"""P4: run with  python -m pytest ai  from tempo/."""
from ai.analytics import FEATURES, NAMES, UNCLASSIFIED, centroids, predict_cluster, report, session_features
from ai.synth import ARCHETYPES, make_sessions


def test_make_sessions_shape_and_balance():
    s = make_sessions(300, seed=0)
    assert len(s) == 300
    assert all(set(FEATURES) <= set(x) for x in s)
    assert {a: sum(x["archetype"] == a for x in s) for a in ARCHETYPES} == {a: 100 for a in ARCHETYPES}
    assert make_sessions(30, seed=3) == make_sessions(30, seed=3)


def test_session_features_from_waves():
    waves = [{"shots": 80, "hits": 40, "avg_reaction_ms": 400, "damage_taken_ratio": 0.5,
              "wall_time_ratio": 0.2, "distance_px": 6000, "duration_s": 30}] * 2
    f = session_features(waves)
    assert f == {"accuracy": 0.5, "avg_reaction_ms": 400.0, "dmg_per_min": 1.0,
                 "wall_time_ratio": 0.2, "speed_px_s": 200.0}


def test_no_waves_is_unclassified():
    assert predict_cluster(session_features([])) == UNCLASSIFIED


def test_every_cluster_gets_a_distinct_name():
    assert set(centroids()) == set(NAMES)


def test_obvious_players_get_the_right_label():
    # accuracy on the real-player scale (median 18.5%, ai/real_data.py)
    assert predict_cluster({"accuracy": 0.15, "avg_reaction_ms": 300, "dmg_per_min": 1.0,
                            "wall_time_ratio": 0.05, "speed_px_s": 260}) == "Aggressive"
    assert predict_cluster({"accuracy": 0.21, "avg_reaction_ms": 600, "dmg_per_min": 0.5,
                            "wall_time_ratio": 0.35, "speed_px_s": 110}) == "Cautious"
    assert predict_cluster({"accuracy": 0.14, "avg_reaction_ms": 620, "dmg_per_min": 2.0,
                            "wall_time_ratio": 0.15, "speed_px_s": 150}) == "Struggling"


def test_heldout_accuracy_on_synthetic_sessions():
    assert report()["label_accuracy_heldout"] >= 0.9
