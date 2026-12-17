"""End-to-end checks for the game integration (server + Unreal plugin contract).
Players here are SIMULATED. Run from tempo/:  python -m pytest ai"""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import server.app as app_mod
import server.db as db_mod
from server.levels import LEVELS

CPP = Path(__file__).resolve().parent.parent / "unreal" / "TempoAdaptive" / "Source" / "TempoAdaptive" / \
    "Private" / "TempoAdaptiveSubsystem.cpp"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db_mod, "DB_PATH", tmp_path / "test.db")
    for d in (app_mod.bandits, app_mod.session_player, app_mod.death_streak, app_mod.history):
        d.clear()
    return TestClient(app_mod.app)


def _unreal_body(session_id, wave_no, level, survived=True, dmg=0.45, reaction=420.0):
    """Exactly the fields UTempoAdaptiveSubsystem::EndWave sends."""
    return {"session_id": session_id, "wave_no": wave_no, "level": level, "survived": survived,
            "damage_taken_ratio": dmg if survived else 1.0, "shots": 80, "hits": 41,
            "avg_reaction_ms": reaction, "distance_px": 5200.0, "wall_time_ratio": 0.18,
            "duration_s": 30.0, "deaths": [] if survived else [{"x": 400.0, "y": 300.0, "enemy_type": "elite"}]}


def test_cpp_local_table_matches_server_levels():
    src = CPP.read_text()
    arrays = {m.group(1): [float(x.strip().rstrip("f")) for x in m.group(2).split(",")]
              for m in re.finditer(r"static const (?:float|int32) (\w+)\[\] = \{([^}]*)\};", src)}
    key = {"Speed": "enemy_move_speed_cms", "Acc": "enemy_accuracy", "Dmg": "damage_per_hit", "Alive": "max_alive",
           "React": "reaction_delay_s", "Flank": "flank_chance", "Elite": "elite_ratio", "Spawn": "spawn_interval",
           "HP": "enemy_hp", "Shooter": "shooter_ratio", "Pickup": "pickup_rate"}
    for arr, field in key.items():
        assert arrays[arr] == pytest.approx([LEVELS[lv][field] for lv in range(1, 6)]), field
    chal = re.search(r"Chal\[\] = \{([^}]*)\}", src).group(1)
    assert re.findall(r'TEXT\("(\w+)"\)', chal) == [LEVELS[lv]["challenge"] for lv in range(1, 6)]


def test_unreal_payload_accepted_and_3d_settings_returned(client):
    s = client.post("/api/session", json={"player_name": "UE"}).json()
    assert "enemy_accuracy" in s["params"] and "max_alive" in s["params"]
    r = client.post("/api/wave", json=_unreal_body(s["session_id"], 1, 3, reaction=0.0))
    assert r.status_code == 200
    body = r.json()
    assert 1 <= body["next_level"] <= 5 and len(body["belief"]) == 5
    assert body["params"] == LEVELS[body["next_level"]]


def test_bad_input_is_rejected_cleanly(client):
    s = client.post("/api/session", json={"player_name": "UE"}).json()
    assert client.post("/api/wave", json=_unreal_body(s["session_id"], 1, 9)).status_code == 422
    bad = _unreal_body(s["session_id"], 1, 3) | {"hits": 500}
    assert client.post("/api/wave", json=bad).status_code == 422
    assert client.post("/api/wave", json=_unreal_body("nope", 1, 3)).status_code == 404


def test_session_survives_server_restart(client):
    s = client.post("/api/session", json={"player_name": "UE"}).json()
    for d in (app_mod.bandits, app_mod.session_player, app_mod.death_streak, app_mod.history):
        d.clear()   # what a restart loses
    assert client.post("/api/wave", json=_unreal_body(s["session_id"], 1, 3)).status_code == 200


def _play(client, skill, waves=15, seed=0):
    torch = pytest.importorskip("torch")
    from ai.players import effective_skill, plan_traits, play_wave
    t = plan_traits(skill, 1)
    gen = torch.Generator().manual_seed(seed)
    s = client.post("/api/session", json={"player_name": f"sim{skill}-{seed}"}).json()
    level, died, levels = s["level"], torch.zeros(1, dtype=torch.bool), []
    for w in range(waves):
        o = play_wave(t, effective_skill(t, w, died), torch.tensor([level]), gen)
        died = ~o["survived"]
        body = {"session_id": s["session_id"], "wave_no": w + 1, "level": level,
                "survived": bool(o["survived"][0]), "damage_taken_ratio": float(o["damage"][0]),
                "shots": 60, "hits": round(float(o["accuracy"][0]) * 60),
                "avg_reaction_ms": float(o["reaction_ms"][0]), "distance_px": float(o["speed"][0]) * 30,
                "wall_time_ratio": float(o["wall"][0]), "duration_s": 30, "deaths": []}
        level = client.post("/api/wave", json=body).json()["next_level"]
        levels.append(level)
    return levels


def test_full_loop_moves_simulated_novice_down_and_expert_up(client):
    novice = [lv for seed in range(4) for lv in _play(client, 1.5, seed=seed)[-5:]]
    expert = [lv for seed in range(4) for lv in _play(client, 4.5, seed=seed)[-5:]]
    assert sum(novice) / len(novice) < 2.5
    assert sum(expert) / len(expert) > 3.5
