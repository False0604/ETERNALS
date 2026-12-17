"""Checks for the flow survey, engine options, benchmark, coaching, analytics,
privacy, the AGAIN loader and the bot client. Players here are SIMULATED.
Run from tempo/:  python -m pytest ai"""
import json
import sqlite3

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

import server.app as app_mod
import server.db as db_mod
from ai import again, bench, flow_check
from ai.adaptive import FLOW_HIGH, FLOW_LOW, FlowBandit
from ai.analytics import death_heatmap, extra_signals
from ai.tips import check_llm_tips, evidence, tips


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db_mod, "DB_PATH", tmp_path / "test.db")
    for d in app_mod.MEMORY:
        d.clear()
    return TestClient(app_mod.app)


def _wave(session_id, wave_no, level=3, survived=True, dmg=0.45, **extra):
    return {"session_id": session_id, "wave_no": wave_no, "level": level, "survived": survived,
            "damage_taken_ratio": dmg, "shots": 50, "hits": 20, "avg_reaction_ms": 400.0,
            "distance_px": 4000.0, "wall_time_ratio": 0.1, "duration_s": 30.0, "deaths": [], **extra}


# ---- gap 2: flow check ----------------------------------------------------------------
def test_kappa_and_agreement():
    assert flow_check.kappa(np.diag([5, 5, 5])) == pytest.approx(1.0)
    pairs = [({"survived": True, "damage_taken_ratio": 0.1}, "too_easy"),
             ({"survived": True, "damage_taken_ratio": 0.5}, "about_right"),
             ({"survived": False, "damage_taken_ratio": 1.0}, "too_hard"),
             ({"survived": True, "damage_taken_ratio": 0.5}, "too_easy")]
    a = flow_check.wave_agreement(pairs)
    assert a["answers"] == 4 and a["accuracy"] == 0.75


def test_fit_band_finds_a_players_own_band_and_needs_enough_answers():
    rng = np.random.default_rng(0)
    truth = (0.35, 0.85)
    pairs = []
    for d in rng.uniform(0, 1, 40):
        w = {"survived": True, "damage_taken_ratio": float(d)}
        pairs.append((w, flow_check.label(w, *truth)))
    lo, hi = flow_check.fit_band(pairs)
    assert abs(lo - truth[0]) <= 0.05 and abs(hi - truth[1]) <= 0.05
    assert flow_check.fit_band(pairs[:3]) == (FLOW_LOW, FLOW_HIGH)


def test_survey_endpoint_validates_and_changes_the_players_band(client):
    s = client.post("/api/session", json={"player_name": "survey"}).json()
    assert client.post("/api/survey", json={"session_id": s["session_id"]}).status_code == 422
    assert client.post("/api/survey", json={"session_id": s["session_id"], "answer": "too_easy"}).status_code == 422
    assert client.post("/api/survey", json={"session_id": s["session_id"], "items": {"x": 9}}).status_code == 422
    # this player finds 0.25-0.4 damage "too easy": their band should move up
    for k, d in enumerate([0.25, 0.3, 0.35, 0.4, 0.28, 0.33, 0.38, 0.6, 0.65, 0.1], start=1):
        client.post("/api/wave", json=_wave(s["session_id"], k, dmg=d))
        client.post("/api/survey", json={"session_id": s["session_id"], "wave_no": k,
                                         "answer": "about_right" if d >= 0.45 else "too_easy"})
    band = client.get(f"/api/player/{s['player_id']}/profile").json()["flow_band"]
    assert band[0] > FLOW_LOW
    r = client.post("/api/wave", json=_wave(s["session_id"], 11, dmg=0.3)).json()
    assert r["in_flow"] is False   # 0.3 is in the default band but not in this player's
    rep = client.get("/api/flow_check").json()
    assert rep["waves"]["answers"] == 10 and s["player_id"] in rep["player_bands"]


# ---- gaps 4, 5, 10: engine options -------------------------------------------------------
def test_hold_keeps_the_level_and_probs_say_so():
    b = FlowBandit(hold=2, seed=0)
    b.update(4, False, True, 0.1)          # first wave at level 4
    assert b.choice_probs(4, 0) == {4: 1.0} and b.next_level(4, 0) == 4
    b.update(4, False, True, 0.1)
    assert len(b.choice_probs(4, 0)) == 3   # free to move after 2 waves
    assert b.choice_probs(4, 2) == {3: 1.0}  # two deaths still win


def test_pacing_moves_peak_and_relax_waves():
    b = FlowBandit(pacing=True, seed=1)
    for _ in range(6):
        b.update(3, True, True, 0.5)
        b.update(2, False, True, 0.05)
        b.update(4, False, False, 1.0)
    plain = FlowBandit(seed=1)
    plain.alpha, plain.beta = list(b.alpha), list(b.beta)
    base = plain.choice_probs(3, 0)
    peak = b.choice_probs(3, 0, wave_no=3)   # cycle position 3 = peak
    relax = b.choice_probs(3, 0, wave_no=4)
    assert peak.get(4, 0) == pytest.approx(base[3] + base[4], abs=1e-9)
    assert relax.get(2, 0) == pytest.approx(base[2] + base[3], abs=1e-9)
    picks = [b.next_level(3, 0, wave_no=3) for _ in range(5000)]
    assert picks.count(4) / 5000 == pytest.approx(peak[4], abs=0.02)


def test_change_detection_resets_after_a_sudden_drop():
    b = FlowBandit(change=True)
    for _ in range(12):
        b.update(3, True, True, 0.5)
    assert b.changes == 0
    for _ in range(4):
        b.update(3, False, False, 1.0)
    assert b.changes >= 1 and b.alpha[2] < 3


# ---- gaps 6, 7: benchmark ---------------------------------------------------------------
def test_quit_model_and_small_benchmark():
    assert bench.quit_prob(0, 0) == pytest.approx(0.01)
    assert bench.quit_prob(3, 0) > bench.quit_prob(0, 3) > bench.quit_prob(0, 0)
    pols = [bench.Fixed(), bench.Staircase(), bench.Bandit("tuned"), bench.Bandit("hold", hold=2)]
    try:
        pols.append(bench.OpenSkillPolicy())
    except ImportError:   # optional: requirements-eval.txt
        pass
    r = bench.bench(60, seed=3, policies=pols)
    m = r["policies"]
    assert r["note"] == "simulated players"
    assert m["fixed_3"]["changes_per_10"] == 0
    assert m["hold"]["oscillations_per_10"] < m["tuned"]["oscillations_per_10"]
    for v in m.values():
        assert 0 <= v["flow_rate"] <= 1 and 1 <= v["waves_played"] <= bench.WAVES


def test_vw_baseline_runs():
    pytest.importorskip("vowpalwabbit")
    r = bench.bench(20, seed=4, policies=[bench.VWPolicy(warmup_players=30)])
    assert 0 <= r["policies"]["vw_cb"]["flow_rate"] <= 1


# ---- gaps 8, 9: coaching and analytics ------------------------------------------------------
DEATHS = [{"x": 50, "y": 50, "enemy_type": "elite"}, {"x": 60, "y": 40, "enemy_type": "elite"},
          {"x": 700, "y": 500, "enemy_type": "rusher"}]
FEATS = {"accuracy": 0.2, "avg_reaction_ms": 700.0, "dmg_per_min": 1.0, "wall_time_ratio": 0.4, "speed_px_s": 100.0}


def test_heatmap_and_signals():
    h = death_heatmap(DEATHS)
    assert h["hotspot"]["name"] == "top left" and h["hotspot"]["deaths"] == 2
    s = extra_signals([{"deaths": DEATHS, "damage_by_enemy": {"elite": 0.6, "rusher": 0.2},
                        "time_to_first_damage_s": 4.0, "headshots": 3, "hits": 12}])
    assert s["deaths_by_enemy"] == {"elite": 2, "rusher": 1}
    assert s["damage_share_by_enemy"]["elite"] == pytest.approx(0.75)
    assert s["headshot_rate"] == pytest.approx(0.25) and s["avg_time_to_first_damage_s"] == 4.0


def test_template_tips_quote_the_evidence():
    out = tips(FEATS, "Struggling", DEATHS, extra_signals([{"deaths": DEATHS}]), llm=None)
    assert out["source"] == "template" and len(out["tips"]) == 3
    from ai.tips import _allowed_numbers, _numbers
    ev = evidence(FEATS, DEATHS, extra_signals([{"deaths": DEATHS}]))
    assert sum(bool(_numbers(t)) for t in out["tips"]) >= 2          # tips quote the player's numbers
    assert all(x in _allowed_numbers(ev) for t in out["tips"] for x in _numbers(t))
    assert all(len(t.split()) <= 20 for t in out["tips"])
    assert {e["id"] for e in out["evidence"]} >= {"accuracy", "deadliest_enemy"}


def test_llm_tips_are_checked_against_the_evidence():
    ev = evidence(FEATS, DEATHS)
    good = json.dumps({"tips": [{"tip": "Accuracy is 20%. Fire in bursts.", "evidence": "accuracy"},
                                {"tip": "Elites caused 2 of 3 deaths; shoot them first.", "evidence": "deadliest_enemy"},
                                {"tip": "Leave the walls more often.", "evidence": "wall_time"}]})
    assert len(check_llm_tips(good, ev)) == 3
    made_up = good.replace("20%", "57%")
    with pytest.raises(ValueError):
        check_llm_tips(made_up, ev)
    out = tips(FEATS, "Struggling", DEATHS, llm=lambda p: made_up)
    assert out["source"] == "template" and "fallback" in out["note"]
    assert tips(FEATS, "Struggling", DEATHS, llm=lambda p: good)["source"] == "llm"


def test_tips_compare_sessions(client):
    sids = [client.post("/api/session", json={"player_name": "trend"}).json() for _ in range(2)]
    for k in range(1, 4):
        client.post("/api/wave", json=_wave(sids[0]["session_id"], k) | {"hits": 10})
        client.post("/api/wave", json=_wave(sids[1]["session_id"], k) | {"hits": 30})
    out = client.get(f"/api/player/{sids[0]['player_id']}/tips").json()
    assert "accuracy_trend" in {e["id"] for e in out["evidence"]}


def test_profile_reports_the_engines_latest_belief(client):
    s = client.post("/api/session", json={"player_name": "belief"}).json()
    assert client.get(f"/api/player/{s['player_id']}/profile").json()["belief"] is None
    r = client.post("/api/wave", json=_wave(s["session_id"], 1)).json()
    assert client.get(f"/api/player/{s['player_id']}/profile").json()["belief"] == r["belief"]
    a = client.post("/api/session", json={"player_name": "anon", "consent": False}).json()
    client.post("/api/wave", json=_wave(a["session_id"], 1))
    assert len(client.get(f"/api/player/{a['player_id']}/profile").json()["belief"]) == 5


# ---- gap 12: privacy -----------------------------------------------------------------------
def test_no_consent_means_nothing_on_disk(client, tmp_path):
    s = client.post("/api/session", json={"player_name": "private", "consent": False}).json()
    assert s["player_id"].startswith("anon_")
    for k in range(1, 4):
        assert client.post("/api/wave", json=_wave(s["session_id"], k)).status_code == 200
    client.post("/api/survey", json={"session_id": s["session_id"], "wave_no": 1, "answer": "about_right"})
    assert len(client.get(f"/api/player/{s['player_id']}/profile").json()["waves"]) == 3
    if (tmp_path / "test.db").exists():   # the server need not even create the file
        con = sqlite3.connect(tmp_path / "test.db")
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table in tables & {"players", "sessions", "waves", "surveys"}:
            assert con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0, table
        con.close()


def test_delete_removes_a_player(client, tmp_path):
    s = client.post("/api/session", json={"player_name": "gone"}).json()
    client.post("/api/wave", json=_wave(s["session_id"], 1))
    client.post("/api/survey", json={"session_id": s["session_id"], "wave_no": 1, "answer": "about_right"})
    r = client.delete(f"/api/player/{s['player_id']}").json()
    assert r["deleted"] == {"waves": 1, "surveys": 1, "ue_samples": 0, "ue_answers": 0, "sessions": 1, "players": 1}
    assert client.get(f"/api/player/{s['player_id']}/profile").json()["waves"] == []
    assert client.post("/api/wave", json=_wave(s["session_id"], 2)).status_code == 404


# ---- gap 3: AGAIN loader -----------------------------------------------------------------------
def test_again_loader_on_a_file_in_the_documented_layout():
    rng = np.random.default_rng(0)
    rows = []
    for sess in range(6):
        for t in range(240):   # 60 s at 4 Hz
            death = float(rng.random() < 0.02)
            rows.append({"[control]game": "Heist!" if sess % 2 else "Shootout", "[control]session_id": sess,
                         "[control]time_stamp": t * 250, "[general]movement": rng.random(),
                         "[general]player_death": death, "[output]arousal": death * 0.5 + rng.random() * 0.1})
    rows.append({"[control]game": "Solid", "[control]session_id": 99, "[control]time_stamp": 0,
                 "[general]movement": 0, "[general]player_death": 0, "[output]arousal": 0})
    r = again.report(pd.DataFrame(rows))
    assert r["sessions"] == 6 and r["windows"] == 12
    assert "health" in r["columns_missing"] and r["columns_found"]["death"] == "[general]player_death"
    assert r["correlation_with_arousal"]["deaths"] > 0.3


# ---- gap 11: bot players ---------------------------------------------------------------------
def test_bots_play_the_full_loop(client):
    from ai.bot_client import run
    r = run(client, bots=2, seed=2, waves=10)
    assert len(r["bots"]) == 2 and all(len(b["levels"]) == 10 for b in r["bots"])
    assert r["flow_check"]["waves"]["answers"] == 10
    assert r["flow_check"]["sessions"]["questionnaires"] == 2
