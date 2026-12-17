"""Continuous-improvement test: fine-tuning on 'real' waves from a game that
behaves differently from the simulator should improve held-out predictions.
Skipped without torch or trained weights."""
import json
import random
import sqlite3

import pytest

torch = pytest.importorskip("torch")

from ai.player_model import WEIGHTS  # noqa: E402

pytestmark = pytest.mark.skipif(not WEIGHTS.exists(), reason="train with python -m ai.player_model")


def _shifted_game_db(path, n_players=60, waves=30, seed=0):
    """Players from a world the simulator does not know: every wave costs
    ~0.15 more health than the simulator predicts, and survival is harsher."""
    rnd = random.Random(seed)
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE waves (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, player_id TEXT,"
                " wave_no INTEGER, level INTEGER, in_flow INTEGER, body TEXT)")
    for p in range(n_players):
        skill = rnd.uniform(1.0, 5.0)
        level = 3
        for w in range(waves):
            s = skill + 0.03 * w
            survived = rnd.random() < 1 / (1 + pow(2.718, -1.2 * (s - level)))
            dmg = min(1.0, max(0.0, 0.60 + 0.25 * (level - s) + rnd.gauss(0, 0.1)))
            flow = survived and 0.2 <= dmg <= 0.7
            body = {"session_id": f"s{p}", "wave_no": w + 1, "level": level, "survived": survived,
                    # accuracy on the real-shooter scale, like the simulator (ai/players.py)
                    "damage_taken_ratio": round(dmg, 3), "shots": 60, "hits": int(60 * (0.10 + 0.028 * s)),
                    "avg_reaction_ms": 650 - 50 * s, "distance_px": 4500, "wall_time_ratio": 0.15,
                    "duration_s": 30, "deaths": []}
            con.execute("INSERT INTO waves (session_id, player_id, wave_no, level, in_flow, body) VALUES (?,?,?,?,?,?)",
                        (f"s{p}", f"p{p}", w + 1, level, int(flow), json.dumps(body)))
            level = min(5, max(1, level + rnd.choice((-1, 0, 1))))
    con.commit()
    con.close()


def test_finetune_adapts_to_a_shifted_game(tmp_path):
    from ai.finetune import finetune
    db = tmp_path / "real.db"
    _shifted_game_db(db, n_players=200, seed=1)   # enough real waves for a clear, stable gain
    out = tmp_path / "player_gru.pt"
    out.write_bytes(WEIGHTS.read_bytes())
    r = finetune(db, weights_out=out)
    assert r["real_val_loss_after"] < r["real_val_loss_before"]
    assert r["accepted"]
    assert out.with_name("player_gru_prev.pt").exists()


def test_finetune_refuses_tiny_datasets(tmp_path):
    from ai.finetune import finetune
    db = tmp_path / "tiny.db"
    _shifted_game_db(db, n_players=2, waves=5)
    r = finetune(db, weights_out=tmp_path / "w.pt")
    assert not r["accepted"] and "need at least" in r["reason"]
