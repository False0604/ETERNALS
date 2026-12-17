"""Tests for the Unreal game's difficulty model, its simulator and the /api/ue endpoints.
Players here are SIMULATED. Run from tempo/:  python -m pytest ai"""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import server.app as app_mod
import server.db as db_mod
from ai import ue_sim
from ai.ue_director import (DIFF_STEP, TIER_DIFFICULTY, TIERS, RulesDirector, UEDirector, judge,
                            nearest_tier, settings_for, step_toward, stretch_of)

GI_DSL = Path(__file__).resolve().parent.parent / "env" / "unreal" / "game" / "dsl" / "BP_EternalsGI.bpdsl"


def _counters(**kw):
    base = {"shots": 0, "hits": 0, "damage_taken": 0.0, "deaths": 0, "kills": 0, "time_s": 0.0,
            "dashes": 0, "distance_cm": 0.0}
    return base | kw


# ------------------------------------------------------------------ settings and tiers

def test_tiers_are_ordered_and_never_touch_enemy_health():
    diffs = [TIERS[t]["difficulty"] for t in sorted(TIERS)]
    assert diffs == sorted(diffs) and tuple(diffs) == TIER_DIFFICULTY
    for t in TIERS.values():
        assert not any("health" in k or k == "hp" for k in t)
        assert 0.6 <= t["difficulty"] <= 1.5
        assert 0 <= t["extra_enemies"] <= 3 and 1 <= t["ambush_size"] <= 4
        assert 5.0 <= t["hazard_interval"] <= 12.0 and 0.55 <= t["cover_share"] <= 1.0


def test_settings_match_the_game_formulas():
    """settings_for copies BP_EternalsGI.ApplyDifficulty; fail if the DSL changes."""
    src = GI_DSL.read_text()
    assert "(set `self.AccuracyMul` (/ 1.0 (`self.Difficulty`)))" in src
    assert "(set `self.ReactionDelay` (/ 0.9 (`self.Difficulty`)))" in src
    assert re.search(r"FFloor` \(\* \(- \(`self.Difficulty`\) 0\.95\) 5\.0\)\) 0 3", src)
    assert re.search(r"Round` \(\* \(`self.Difficulty`\) 2\.0\)\) 1 4", src)
    assert "Lerp` 0.65 1.45" in src and "-0.12 0.12" in src
    s = settings_for(1.2)
    assert s["accuracy_mul"] == pytest.approx(1 / 1.2, abs=1e-3)
    assert s["reaction_delay"] == pytest.approx(0.75)
    assert s["extra_enemies"] == 1 and s["ambush_size"] == 2   # floor(1.25) = 1, round(2.4) = 2
    assert settings_for(1.25)["ambush_size"] == 3              # round(2.5) goes up, like UE


def test_settings_clamped():
    assert settings_for(9.0)["difficulty"] == 1.5
    assert settings_for(0.0)["difficulty"] == 0.6


def test_nearest_tier_and_step():
    assert nearest_tier(1.0) == 3 and nearest_tier(0.6) == 1 and nearest_tier(1.5) == 5
    assert nearest_tier(1.08) == 3 and nearest_tier(1.12) == 4
    assert step_toward(1.0, 1.4) == pytest.approx(1.0 + DIFF_STEP)
    assert step_toward(1.0, 0.0) == pytest.approx(1.0 - DIFF_STEP)
    assert step_toward(1.45, 3.0) == pytest.approx(1.5)


# ------------------------------------------------------------------ stretches and flow

def test_stretch_takes_difference_and_handles_restart():
    prev = _counters(shots=40, damage_taken=20.0, time_s=45.0)
    cur = _counters(shots=70, damage_taken=35.0, time_s=90.0)
    st = stretch_of(prev, cur)
    assert st["shots"] == 30 and st["damage_taken"] == 15.0 and st["time_s"] == 45.0
    assert stretch_of(None, cur)["shots"] == 70
    assert stretch_of(cur, prev)["shots"] == 40   # counter went down: level restarted


def test_judge_directions():
    st = _counters(damage_taken=8.0, time_s=45.0)        # 8 % in 45 s = 43 % per 4-minute level
    assert judge(st, 100.0, [], "check")[0] == "in_flow"
    assert judge(_counters(damage_taken=2.0, time_s=45.0), 100.0, [], "check")[0] == "too_easy"
    assert judge(_counters(damage_taken=20.0, time_s=45.0), 100.0, [], "check")[0] == "too_hard"
    assert judge(_counters(damage_taken=8.0, time_s=45.0, deaths=1), 100.0, [], "check")[0] == "too_hard"
    assert judge(_counters(time_s=10.0), 100.0, [], "death")[0] == "too_hard"


def test_judge_scales_by_player_level_length():
    st = _counters(damage_taken=8.0, time_s=45.0)
    assert judge(st, 100.0, [], "check", level_s=120.0)[0] == "in_flow"    # 21 %
    assert judge(st, 100.0, [], "check", level_s=500.0)[0] == "too_hard"   # 89 %


def test_fast_ambush_counts_as_too_easy():
    st = _counters(damage_taken=8.0, time_s=45.0)
    fast = [{"time_s": 4.0, "damage": 1.0, "died": False}]
    slow = [{"time_s": 30.0, "damage": 5.0, "died": False}]
    assert judge(st, 100.0, fast, "check")[0] == "too_easy"
    assert judge(st, 100.0, slow, "check")[0] == "in_flow"


def test_short_stretch_is_not_learned_but_death_is():
    _, _, learn = judge(_counters(damage_taken=1.0, time_s=5.0), 100.0, [], "check")
    assert not learn
    assert judge(_counters(time_s=5.0, deaths=1), 100.0, [], "death")[2]


# ------------------------------------------------------------------ the director

def test_director_moves_one_tier_at_most_and_always_answers():
    d = UEDirector(seed=1)
    tiers = [d.tier]
    t = 0.0
    for i in range(12):
        t += 45.0
        ans = d.sample(_counters(time_s=t, damage_taken=0.5 * (i + 1)) | {"kind": "check", "level": 1,
                                                                        "difficulty": TIERS[d.tier]["difficulty"]})
        assert set(ans) >= {"tier", "difficulty", "settings", "in_flow", "belief"}
        assert abs(ans["tier"] - tiers[-1]) <= 1
        tiers.append(ans["tier"])
    assert tiers[-1] > 3   # a player taking almost no damage is pushed up


def test_two_deaths_in_a_row_force_tier_down():
    d = UEDirector(seed=2)
    d.tier = 4
    body = {"kind": "death", "level": 3, "difficulty": TIERS[4]["difficulty"]}
    d.sample(_counters(time_s=30.0, deaths=1, damage_taken=100.0) | body)
    tier_before = d.tier
    ans = d.sample(_counters(time_s=60.0, deaths=2, damage_taken=200.0) | body | {"difficulty": TIERS[tier_before]["difficulty"]})
    assert ans["tier"] == tier_before - 1


def test_director_learns_level_length_at_level_end():
    d = UEDirector(seed=3)
    d.sample(_counters(time_s=120.0, damage_taken=30.0) | {"kind": "level_end", "level": 1})
    assert d.level_s == pytest.approx(0.5 * 120 + 0.5 * 240)
    assert d.last == {}


def test_rules_director_matches_game_step_limit():
    r = RulesDirector()
    c = _counters(shots=100, hits=60, time_s=120.0, kills=10, dashes=10, distance_cm=10000.0) | {
        "reactions": 5, "avg_reaction_s": 0.4}
    d1 = r.read(c, final=True)
    assert d1 == pytest.approx(1.0 + DIFF_STEP)   # strong level: one full step up
    assert r.read(c, final=True) == pytest.approx(1.0 + 2 * DIFF_STEP)


# ------------------------------------------------------------------ simulator

def test_sim_is_deterministic_and_model_beats_rules():
    a = ue_sim.play_campaign("average", "model", seed=7, levels=4)
    b = ue_sim.play_campaign("average", "model", seed=7, levels=4)
    assert a == b and len(a) == 4
    res = ue_sim.run_eval(n_seeds=8, levels=10)
    assert res["note"] == "simulated players"
    assert res["overall"]["model"] > res["overall"]["rules"]
    assert res["overall"]["model"] >= res["overall"]["fixed"] - 0.02


# ------------------------------------------------------------------ server

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db_mod, "DB_PATH", tmp_path / "test.db")
    for d in app_mod.MEMORY:
        d.clear()
    return TestClient(app_mod.app)


def _sample(sid, **kw):
    return {"session_id": sid, "kind": "check", "level": 1, "shots": 30, "hits": 12,
            "damage_taken": 8.0, "time_s": 45.0, "difficulty": 1.0} | kw


def test_ue_session_and_sample_roundtrip(client):
    s = client.post("/api/ue/session", json={"player_name": "Op"}).json()
    assert s["tier"] == 3 and s["difficulty"] == 1.0 and "hazard_interval" in s["settings"]
    assert s["compact"] == f"3;1.0;{s['session_id']}"
    r = client.post("/api/ue/sample", json=_sample(s["session_id"]))
    assert r.status_code == 200
    body = r.json()
    assert body["compact"] == f"{body['tier']};{body['difficulty']};{s['session_id']}"
    assert body["source"] == "model" and body["direction"] == "in_flow" and len(body["belief"]) == 5
    r2 = client.post("/api/ue/sample", json=_sample(s["session_id"], kind="level_end", time_s=200.0,
                                                    damage_taken=40.0, shots=120, hits=50,
                                                    ambushes=[{"time_s": 22.0, "damage": 10.0}]))
    assert r2.status_code == 200
    p = client.get(f"/api/ue/player/{s['player_id']}").json()
    assert [x["kind"] for x in p["samples"]] == ["check", "level_end"]


def test_ue_sample_validation(client):
    s = client.post("/api/ue/session", json={"player_name": "Op"}).json()
    assert client.post("/api/ue/sample", json=_sample(s["session_id"], hits=99)).status_code == 422
    assert client.post("/api/ue/sample", json=_sample(s["session_id"], kind="wave")).status_code == 422
    assert client.post("/api/ue/sample", json=_sample("s_nope")).status_code == 404


def test_ue_minimal_body_from_game_is_accepted(client):
    """Only the fields the game logs today (no iteration-2 extras, no difficulty)."""
    s = client.post("/api/ue/session", json={"player_name": "Op"}).json()
    body = {"session_id": s["session_id"], "level": 2, "shots": 10, "hits": 4, "damage_taken": 5,
            "deaths": 0, "kills": 2, "time_s": 46, "dashes": 1, "avg_reaction_s": 0.8, "distance_cm": 3000}
    assert client.post("/api/ue/sample", json=body).status_code == 200


def test_ue_declined_consent_stores_nothing(client):
    s = client.post("/api/ue/session", json={"player_name": "Ghost", "consent": False}).json()
    assert client.post("/api/ue/sample", json=_sample(s["session_id"])).status_code == 200
    con = db_mod.connect()
    assert con.execute("SELECT COUNT(*) FROM ue_samples").fetchone()[0] == 0


def test_ue_forget_player_removes_samples(client):
    s = client.post("/api/ue/session", json={"player_name": "Op"}).json()
    client.post("/api/ue/sample", json=_sample(s["session_id"]))
    out = client.delete(f"/api/player/{s['player_id']}").json()
    assert out["deleted"]["ue_samples"] == 1
    assert s["player_id"] not in app_mod.ue_directors


def test_ue_tiers_endpoint(client):
    t = client.get("/api/ue/tiers").json()
    assert sorted(t) == ["1", "2", "3", "4", "5"]


def test_guard_never_harder_after_too_hard_or_easier_after_too_easy():
    for seed in range(40):
        d = UEDirector(seed=seed)
        hard = d.sample(_counters(time_s=45.0, damage_taken=30.0) | {"kind": "check", "level": 1, "difficulty": 1.0})
        assert hard["direction"] == "too_hard" and hard["tier"] <= 3
        assert all(int(t) <= 3 for t in hard["probs"])
        d2 = UEDirector(seed=seed)
        easy = d2.sample(_counters(time_s=45.0, damage_taken=0.5) | {"kind": "check", "level": 1, "difficulty": 1.0})
        assert easy["direction"] == "too_easy" and easy["tier"] >= 3


def test_flow_estimator_is_a_probability_and_tracks_health():
    from ai import ue_director
    from ai.ue_director import FlowEstimator
    assert ue_director.WEIGHTS is not None, "run python -m ai.ue_calibrate"
    est = FlowEstimator()
    est.health = 0.05
    low = est.predict(3)
    est.health = 0.6
    mid = est.predict(3)
    assert 0.0 < low < mid < 1.0   # near-dead players rarely stay in flow


def test_flow_estimator_falls_back_without_weights(monkeypatch):
    from ai import ue_director
    monkeypatch.setattr(ue_director, "WEIGHTS", None)
    est = ue_director.FlowEstimator()
    assert est.predict(3) == pytest.approx(ue_director.EST_PRIOR_MEAN)


def test_answer_reports_calibrated_belief_and_flow_chance():
    d = UEDirector(seed=4)
    ans = d.sample(_counters(time_s=45.0, damage_taken=8.0) | {"kind": "check", "level": 1, "difficulty": 1.0,
                                                              "health_end": 60.0})
    assert len(ans["belief"]) == 5 and all(0 < p < 1 for p in ans["belief"])
    assert ans["flow_chance"] == ans["belief"][ans["tier"] - 1]
    assert len(ans["bandit_belief"]) == 5
