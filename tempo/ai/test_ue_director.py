"""Tests for the Unreal game's difficulty model, its simulator and the /api/ue endpoints.
Players here are SIMULATED. Run from tempo/:  python -m pytest ai"""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import server.app as app_mod
import server.db as db_mod
from ai import ue_sim
from ai.ue_director import (DIFF_STEP, START_TIER, TIER_DIFFICULTY, TIERS, RulesDirector, UEDirector, judge,
                            level_heal, nearest_tier, settings_for, step_toward, stretch_of)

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
    assert nearest_tier(1.0) == 4 and nearest_tier(0.6) == 1 and nearest_tier(1.5) == 6
    assert nearest_tier(1.08) == 4 and nearest_tier(1.12) == 5 and nearest_tier(0.7) == 2
    assert step_toward(1.0, 1.4) == pytest.approx(1.0 + DIFF_STEP)
    assert step_toward(1.0, 0.0) == pytest.approx(1.0 - DIFF_STEP)
    assert step_toward(1.45, 3.0) == pytest.approx(1.5)
    assert step_toward(1.0, 0.6, snap=True) == pytest.approx(0.6)   # after a death or at level end


def test_novices_get_the_game_floor_and_start_is_standard():
    assert TIER_DIFFICULTY[0] == 0.6 and TIER_DIFFICULTY[START_TIER - 1] == 1.0


# ------------------------------------------------------------------ stretches and flow

def test_stretch_takes_difference_and_handles_restart():
    prev = _counters(shots=40, damage_taken=20.0, time_s=45.0)
    cur = _counters(shots=70, damage_taken=35.0, time_s=90.0)
    st = stretch_of(prev, cur)
    assert st["shots"] == 30 and st["damage_taken"] == 15.0 and st["time_s"] == 45.0
    assert stretch_of(None, cur)["shots"] == 70
    assert stretch_of(cur, prev)["shots"] == 40   # counter went down: level restarted


def test_one_reset_counter_resets_the_whole_stretch():
    prev = _counters(shots=40, damage_taken=20.0, time_s=90.0)
    cur = _counters(shots=50, damage_taken=25.0, time_s=10.0)   # time restarted, shots did not
    st = stretch_of(prev, cur)
    assert st["time_s"] == 10.0 and st["shots"] == 50 and st["damage_taken"] == 25.0


def test_label_follows_health_left_not_a_fresh_level():
    """Same stretch, 8 % in 45 s: fine at full health, a coming death on 15 % health."""
    st = _counters(damage_taken=8.0, time_s=45.0)
    assert judge(st, 100.0, [], "check", seg_damage=8.0, elapsed=45.0, health=0.92)[0] == "in_flow"
    assert judge(st, 100.0, [], "check", seg_damage=8.0, elapsed=45.0, health=0.15)[0] == "too_hard"


def test_label_counts_damage_already_taken_this_level():
    st = _counters(damage_taken=4.0, time_s=45.0)
    early = judge(st, 100.0, [], "check", seg_damage=4.0, elapsed=45.0, health=0.96)[0]
    late = judge(st, 100.0, [], "check", seg_damage=65.0, elapsed=200.0, health=0.35)[0]
    assert early == "in_flow" and late == "too_hard"


def test_level_end_label_is_the_real_outcome():
    st = _counters(damage_taken=5.0, time_s=30.0)
    assert judge(st, 100.0, [], "level_end", seg_damage=45.0, elapsed=230.0, health=0.5)[0] == "in_flow"
    assert judge(st, 100.0, [], "level_end", seg_damage=12.0, elapsed=230.0, health=0.8)[0] == "too_easy"
    assert judge(st, 100.0, [], "level_end", seg_damage=12.0, elapsed=230.0, health=0.8, band=(0.1, 0.6))[0] == "in_flow"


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
    assert s["tier"] == 4 and s["difficulty"] == 1.0 and "hazard_interval" in s["settings"]
    assert s["compact"] == f"4;1.0;{s['session_id']}"
    r = client.post("/api/ue/sample", json=_sample(s["session_id"]))
    assert r.status_code == 200
    body = r.json()
    assert body["compact"] == f"{body['tier']};{body['difficulty']};{s['session_id']}"
    assert body["source"] == "model" and body["direction"] == "in_flow" and len(body["belief"]) == 6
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
    assert sorted(t) == ["1", "2", "3", "4", "5", "6"]


def test_guard_never_harder_after_too_hard_or_easier_after_too_easy():
    for seed in range(40):
        d = UEDirector(seed=seed)
        hard = d.sample(_counters(time_s=45.0, damage_taken=30.0) | {"kind": "check", "level": 1, "difficulty": 1.0})
        assert hard["direction"] == "too_hard" and hard["tier"] <= 4
        assert all(int(t) <= 4 for t in hard["probs"])
        d2 = UEDirector(seed=seed)
        easy = d2.sample(_counters(time_s=45.0, damage_taken=0.5) | {"kind": "check", "level": 1, "difficulty": 1.0})
        assert easy["direction"] == "too_easy" and easy["tier"] >= 4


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
    assert len(ans["belief"]) == 6 and all(0 < p < 1 for p in ans["belief"])
    assert ans["flow_chance"] == ans["belief"][ans["tier"] - 1]
    assert len(ans["bandit_belief"]) == 6


# ------------------------------------------------------------------ fixes from the accuracy review

def test_contextual_choice_prefers_easier_tier_at_low_health():
    """The choice uses the player's state: near-dead players are steered down."""
    d = UEDirector(seed=11)
    d.estimator.health = 0.08
    low = d.flow_belief()
    d.estimator.health = 0.9
    high = d.flow_belief()
    assert low[0] > low[-1] and high[-1] > low[-1]


def test_one_death_counter_for_director_and_estimator():
    d = UEDirector(seed=5)
    body = {"kind": "death", "level": 3, "difficulty": 1.0, "health_start": 80.0}
    d.sample(_counters(time_s=30.0, deaths=1, damage_taken=80.0) | body)
    assert d.death_streak == d.estimator.death_streak == 1
    d.sample(_counters(time_s=60.0, deaths=2, damage_taken=160.0) | body)
    assert d.death_streak == d.estimator.death_streak == 0   # the forced step down used it up


def test_respawn_health_floor_is_fifty():
    d = UEDirector(seed=6)
    d.sample(_counters(time_s=30.0, deaths=1, damage_taken=20.0) | {"kind": "death", "level": 2, "difficulty": 1.0,
                                                                     "health_start": 20.0})
    assert d.estimator.health == pytest.approx(0.5)


def test_level_heal_tops_up_to_sixty():
    assert level_heal(10.0) == 45.0 and level_heal(30.0) == 30.0 and level_heal(90.0) == 15.0


def test_cold_start_uses_the_rules_skill():
    d = UEDirector(seed=7)
    ans = d.sample(_counters(time_s=45.0, damage_taken=8.0) | {"kind": "check", "level": 1, "difficulty": 1.0,
                                                              "health_end": 92.0, "skill": 0.0})
    assert ans["tier"] < START_TIER   # a weak saved profile starts easier


def test_change_detector_drops_history_after_a_run_of_misses():
    from ai.ue_director import FlowEstimator
    e = FlowEstimator()
    for _ in range(6):
        e.update(4, "too_hard", 1.0, True, p_before=0.9)
    assert e.changes >= 1


def test_flow_answers_move_the_players_band():
    d = UEDirector(seed=8)
    for lv in range(1, 9):   # every level lost ~12 % and the player called it about right
        d.level_outcomes[lv] = {"survived": True, "damage_taken_ratio": 0.12}
        d.add_answer(lv, "about_right")
    assert d.band[0] < 0.2


def test_server_rebuilds_a_player_after_restart(client):
    s = client.post("/api/ue/session", json={"player_name": "Op"}).json()
    for i in range(1, 5):
        client.post("/api/ue/sample", json=_sample(s["session_id"], time_s=45.0 * i, damage_taken=0.5 * i))
    before = app_mod.ue_directors[s["player_id"]]
    tier, learned = before.tier, before.learned
    app_mod.ue_directors.clear()   # restart
    p = client.get(f"/api/ue/player/{s['player_id']}").json()
    after = app_mod.ue_directors[s["player_id"]]
    assert p["tier"] == tier and after.learned == learned and after.samples == 4


def test_server_logs_features_and_takes_flow_answers(client):
    s = client.post("/api/ue/session", json={"player_name": "Op"}).json()
    client.post("/api/ue/sample", json=_sample(s["session_id"], kind="level_end", time_s=200.0, damage_taken=40.0))
    r = client.post("/api/ue/flow_check", json={"session_id": s["session_id"], "level": 1, "answer": "about_right"})
    assert r.status_code == 200 and r.json()["answers"] == 1
    con = db_mod.connect()
    row = con.execute("SELECT features FROM ue_samples").fetchone()
    assert row["features"] and len(__import__("json").loads(row["features"])) > 10
    assert con.execute("SELECT COUNT(*) FROM ue_answers").fetchone()[0] == 1
    assert client.post("/api/ue/flow_check", json={"session_id": s["session_id"], "level": 1,
                                                   "answer": "meh"}).status_code == 422


def test_game_dsl_has_respawn_floor_snap_and_flow_keys():
    gm = (GI_DSL.parent / "BP_EternalsGM.bpdsl").read_text()
    gi = GI_DSL.read_text()
    op = (GI_DSL.parent / "BP_Operative.bpdsl").read_text()
    assert "LevelStartHealth` (`self.GetGI`)) 50.0)" in gm
    assert "(- 60.0 (`/Game/Eternals/Blueprints/BP_Operative.Health` op)) 15.0 45.0)" in gm
    assert "bSnapDifficulty" in gi and "/api/ue/flow_check" in gi
    assert all(k in op for k in ("IA_RateEasy", "IA_RateRight", "IA_RateHard"))


def test_ue_ope_scores_logged_policy_close_to_logged_flow():
    from ai import ue_ope
    rows = ue_ope.sim_rows(n_seeds=3)
    r = ue_ope.report(rows)
    assert r["decisions"] > 100
    dr = r["policies"]["contextual_100"]["dr"]["value"]
    assert abs(dr - r["logged_next_flow"]) < 0.08
