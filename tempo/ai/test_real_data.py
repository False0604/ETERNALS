"""Checks for the real Kaggle data layer (ai/real_data.py).
Run from tempo/:  python -m pytest ai tests"""
import json

import pandas as pd
import pytest

from ai import real_data
from ai.analytics import accuracy_cutoffs, accuracy_score, player_profile, population_means
from ai.synth import make_sessions


def test_processed_data_is_clean_and_matches_the_raw_file():
    cod = real_data.load_cod()
    raw = pd.read_csv(real_data.RAW_COD)
    assert len(cod) == len(real_data.clean_cod(raw)) == real_data.reference()["players"]
    assert cod["accuracy"].between(0, 1).all() and cod["headshot_rate"].between(0, 1).all()
    assert "name" not in cod.columns   # player names are not kept
    ref = json.loads(real_data.REFERENCE.read_text())
    assert ref["accuracy"] == sorted(ref["accuracy"])   # quantiles are monotone
    assert 0.15 < real_data.quantile("accuracy", 0.5) < 0.22


def test_synthetic_accuracy_follows_real_players():
    s = pd.DataFrame(make_sessions(900, seed=1))
    lo, hi = real_data.quantile("accuracy", 0.0), real_data.quantile("accuracy", 1.0)
    assert s["accuracy"].between(lo, hi).all()
    med = s.groupby("archetype")["accuracy"].median()
    assert med["cautious"] > med["struggling"] > med["aggressive"]   # same order as the real clusters
    assert abs(s["accuracy"].median() - real_data.quantile("accuracy", 0.5)) < 0.03


def test_profile_and_tips_use_real_reference_values():
    weak, strong = accuracy_cutoffs()
    assert weak == pytest.approx(real_data.quantile("accuracy", 0.25))
    assert strong == pytest.approx(real_data.quantile("accuracy", 0.75))
    assert accuracy_score(real_data.quantile("accuracy", 0.5)) == pytest.approx(0.5, abs=0.01)
    assert population_means()["accuracy"] == pytest.approx(real_data.quantile("accuracy", 0.5), abs=1e-3)
    wave = {"shots": 100, "hits": 25, "avg_reaction_ms": 400, "damage_taken_ratio": 0.4,
            "distance_px": 6000, "wall_time_ratio": 0.1, "duration_s": 30, "survived": True}
    prof = player_profile([wave] * 3)
    assert "Accurate shooting" in prof["strengths"]   # 25% beats about 95% of real players


def test_real_player_clustering_report():
    r = real_data.cluster_real(n_boot=3)
    assert r["players"] > 600 and set(r["sizes"]) == {"Aggressive", "Cautious", "Struggling"}
    c = r["centroids_median"]
    assert c["Cautious"]["accuracy"] > c["Aggressive"]["accuracy"]
    assert c["Aggressive"]["kills_per_game"] > c["Struggling"]["kills_per_game"]
    assert -1 <= r["silhouette_k3"] <= 1


def test_engagement_check_is_labelled_synthetic():
    r = real_data.engagement_check(rows=3000)
    assert "SYNTHETIC" in r["note"]
    assert r["accuracy_all_features"] > r["majority_baseline"]
