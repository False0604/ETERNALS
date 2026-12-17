"""Checks for logged propensities and off-policy evaluation. Players here are
SIMULATED. Run from tempo/:  python -m pytest ai"""
import json
import sqlite3

import numpy as np
import pytest
from fastapi.testclient import TestClient

import server.app as app_mod
import server.db as db_mod
from ai.adaptive import FlowBandit
from ai.ope import POLICIES, decisions, load_log, report, score, simulate_log


def _trained_bandit(seed=0):
    b = FlowBandit(seed=seed)
    for lv, flow, surv, dmg in [(3, False, True, 0.1), (4, True, True, 0.5), (4, False, False, 1.0),
                                (3, True, True, 0.4), (4, True, True, 0.6)]:
        b.update(lv, flow, surv, dmg)
    return b


@pytest.mark.parametrize("prior", [None, [0.1, 0.3, 0.6, 0.5, 0.2]])
def test_choice_probs_match_what_next_level_does(prior):
    b = _trained_bandit()
    probs = b.choice_probs(3, 0, prior)
    assert set(probs) == {2, 3, 4} and sum(probs.values()) == pytest.approx(1.0)
    picks = [b.next_level(3, 0, prior) for _ in range(20000)]
    for lv, p in probs.items():
        assert picks.count(lv) / len(picks) == pytest.approx(p, abs=0.015)


def test_choice_probs_follow_the_rules():
    b = FlowBandit()
    assert b.choice_probs(3, 2) == {2: 1.0}            # two deaths force the level down
    assert b.choice_probs(1, 3) == {1: 1.0}
    assert set(b.choice_probs(1, 0)) == {1, 2}         # edges have two candidates
    assert set(b.choice_probs(5, 0)) == {4, 5}
    assert b.choice_probs(3, 0) == pytest.approx({2: 1 / 3, 3: 1 / 3, 4: 1 / 3}, abs=1e-6)


def test_scoring_the_logged_policy_returns_the_logged_rate():
    rows = simulate_log(n_players=40, waves=20, behavior=POLICIES["tuned"], seed=3)
    d = decisions(rows, {"tuned": POLICIES["tuned"]})
    s = score(d, "tuned", n_boot=20)
    assert s["max_weight"] == pytest.approx(1.0) and s["ess"] == pytest.approx(len(d.reward))
    assert s["ipw"]["value"] == pytest.approx(d.reward.mean(), abs=1e-4)
    assert d.skipped == 40   # each player's last decision has no next wave


def test_estimators_recover_simulated_truth_for_another_policy():
    rows = simulate_log(n_players=150, waves=30, behavior=POLICIES["tuned"], seed=7)
    s = report(rows, {"plain": POLICIES["plain"]})["policies"]["plain"]
    for est in ("snipw", "dr"):
        assert s[est]["value"] == pytest.approx(s["truth"], abs=0.03), est
    lo, hi = s["dr"]["ci90"]
    assert lo - 0.01 <= s["truth"] <= hi + 0.01


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db_mod, "DB_PATH", tmp_path / "test.db")
    for d in (app_mod.bandits, app_mod.session_player, app_mod.death_streak, app_mod.history):
        d.clear()
    return TestClient(app_mod.app)


def _body(session_id, wave_no, level, survived=True, dmg=0.45):
    return {"session_id": session_id, "wave_no": wave_no, "level": level, "survived": survived,
            "damage_taken_ratio": dmg, "shots": 50, "hits": 20, "avg_reaction_ms": 400.0,
            "distance_px": 4000.0, "wall_time_ratio": 0.1, "duration_s": 30.0, "deaths": []}


def test_server_logs_each_decision_and_ope_reads_it(client, tmp_path):
    s = client.post("/api/session", json={"player_name": "ope"}).json()
    level, chosen = s["level"], []
    for wave_no in range(1, 9):
        r = client.post("/api/wave", json=_body(s["session_id"], wave_no, level, dmg=0.1 if wave_no % 2 else 0.5))
        level = r.json()["next_level"]
        chosen.append(level)
    # the game overrides the server once (e.g. the plugin's offline fallback)
    client.post("/api/wave", json=_body(s["session_id"], 9, 1 if level != 1 else 2))

    con = sqlite3.connect(tmp_path / "test.db")
    con.row_factory = sqlite3.Row
    rows = con.execute("SELECT * FROM waves ORDER BY id").fetchall()
    assert [r["next_level"] for r in rows[:8]] == chosen
    for r in rows:
        probs = {int(k): v for k, v in json.loads(r["next_probs"]).items()}
        assert sum(probs.values()) == pytest.approx(1.0)
        assert r["next_prob"] == pytest.approx(probs[r["next_level"]])
        assert len(json.loads(r["belief"])) == 5 and r["policy"].startswith("flowbandit share=1.0 discount=0.95")
    con.close()

    log = load_log(tmp_path / "test.db")
    assert len(log) == 9
    d = decisions(log, {"tuned": POLICIES["tuned"]})
    assert len(d.reward) == 7 and d.skipped == 2   # override + last wave
    assert 0.0 <= score(d, "tuned", n_boot=10)["dr"]["value"] <= 1.0


def test_old_database_gets_the_new_columns(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE waves (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, player_id TEXT,"
                " wave_no INTEGER, level INTEGER, in_flow INTEGER, body TEXT)")
    con.execute("INSERT INTO waves (session_id, player_id, wave_no, level, in_flow, body)"
                " VALUES ('s', 'p', 1, 3, 1, '{}')")
    con.commit()
    con.close()
    assert load_log(path) == []   # no decision columns yet: nothing to score
    monkeypatch.setattr(db_mod, "DB_PATH", path)
    cols = {r["name"] for r in db_mod.connect().execute("PRAGMA table_info(waves)")}
    assert set(db_mod.DECISION_COLUMNS) <= cols
    row = db_mod.connect().execute("SELECT * FROM waves").fetchone()
    assert row["next_prob"] is None and np.isclose(row["in_flow"], 1)
