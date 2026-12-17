"""Profiling, tips, NPC and server tests. Run with  python -m pytest ai  from tempo/."""
import os

os.environ["LLM_DISABLED"] = "1"

from collections import Counter  # noqa: E402

from ai.analytics import fit_clusters, predict_cluster, session_features  # noqa: E402
from ai.npc import compass, npc_line  # noqa: E402
from ai.synth import make_sessions  # noqa: E402
from ai.tips import tips  # noqa: E402

SEG = dict(level=1, tier=3, seg_no=0, duration_s=20, direct_m=110, walked_m=140, hits=0, idle_s=1,
           sprint_s=12, yaw_sweep_deg=300, npc_talks=0, time_left_s=90, time_limit_s=134,
           end_reason="shard", hit_positions=[])


def test_clusters_recover_archetypes():
    fit_clusters()
    test = make_sessions(150, seed=42, with_label=True)
    hits = Counter(s["_label"] == predict_cluster({k: v for k, v in s.items() if k != "_label"}) for s in test)
    assert hits[True] / len(test) > 0.9


def test_features_from_segments():
    f = session_features([SEG, SEG | {"end_reason": "timeout", "hits": 2}])
    assert f["timeouts"] == 1 and f["hits_per_min"] > 0 and 0 <= f["pace"] <= 1


def test_tips_fallback_gives_three():
    r = tips(make_sessions(3, seed=1)[2], "Lost")
    assert r["source"] == "template" and len(r["tips"]) == 3


def test_npc_hint_levels():
    assert compass(0) == "north" and compass(90) == "east" and compass(225) == "south-west"
    assert "metres west" in npc_line(2, 270, 64)["line"]
    assert "west" in npc_line(1, 270, 64)["line"]
    assert npc_line(2, None, None)["hint_level"] == 0


def test_server_round_trip(tmp_path):
    import server.db as db
    db.DB_PATH = tmp_path / "t.db"
    from fastapi.testclient import TestClient

    import server.app as app
    app.engines.clear()
    app.current_tier.clear()
    c = TestClient(app.app)
    s = c.post("/api/session", json={"player_name": "Test"}).json()
    r = c.post("/api/segment", json=SEG | {"session_id": s["session_id"]}).json()
    assert 2 <= r["next_tier"] <= 4 and len(r["belief"]) == 5
    p = c.get(f"/api/player/{s['player_id']}/profile").json()
    assert len(p["segments"]) == 1 and p["cluster"] != "Unclassified"
    assert len(c.get(f"/api/player/{s['player_id']}/tips").json()["tips"]) == 3
    assert "line" in c.post("/api/npc", json={"player_id": s["player_id"], "npc_id": "n"}).json()
    assert c.post("/api/segment", json=SEG | {"session_id": "missing"}).status_code == 404
