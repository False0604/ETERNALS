"""Bot players that drive the whole loop through the HTTP API. Owner: P3.

Smoke test for game -> server -> new difficulty -> coaching, without Unreal.
Each bot is a SIMULATED player from ai/bench.py. It also has its own idea of
what "about right" means (a personal health-loss band), answers the wave
survey every other wave and fills in the end-of-session form, so the flow
check (ai/flow_check.py) and the per-player band are exercised end to end.

Run from tempo/ with the server up:
  python -m ai.bot_client                 5 bots against http://localhost:8000
  python -m ai.bot_client --bots 20 --url http://host:8000

Next step in Unreal (needs the engine, not done here): Epic's Learning Agents
plugin can train in-engine bots by imitation learning from recorded playtests;
see tempo/unreal/README.md, "Bot players".
"""
from __future__ import annotations

import argparse
import json
import urllib.request

import numpy as np

from ai.bench import WAVES, Player, make_players


class Http:
    """Tiny JSON client with the same .post/.get/.delete shape as FastAPI's TestClient."""

    def __init__(self, base: str):
        self.base = base.rstrip("/")

    def _call(self, method: str, path: str, body: dict | None = None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return _Resp(r.status, json.loads(r.read()))

    def post(self, path, json=None):
        return self._call("POST", path, json)

    def get(self, path):
        return self._call("GET", path)

    def delete(self, path):
        return self._call("DELETE", path)


class _Resp:
    def __init__(self, status, data):
        self.status_code, self._data = status, data

    def json(self):
        return self._data


def feels(dmg: float, survived: bool, band: tuple[float, float]) -> str:
    if not survived or dmg > band[1]:
        return "too_hard"
    return "too_easy" if dmg < band[0] else "about_right"


def play_bot(client, name: str, p: Player, band: tuple[float, float], waves: int = WAVES,
             consent: bool = True) -> dict:
    s = client.post("/api/session", json={"player_name": name, "consent": consent}).json()
    level, died, log = s["level"], False, []
    for wave_no in range(1, waves + 1):
        body = p.play(p.skill_at(wave_no, died), level)
        died = not body["survived"]
        body = body | {"session_id": s["session_id"], "wave_no": wave_no,
                       "deaths": [] if body["survived"] else
                       [{"x": float(p.rng.uniform(0, 800)), "y": float(p.rng.uniform(0, 600)),
                         "enemy_type": str(p.rng.choice(["shooter", "rusher", "elite"]))}],
                       "time_to_first_damage_s": float(p.rng.uniform(2, 12))}
        r = client.post("/api/wave", json=body).json()
        if wave_no % 2 == 0:
            client.post("/api/survey", json={"session_id": s["session_id"], "wave_no": wave_no,
                                             "answer": feels(body["damage_taken_ratio"], body["survived"], band)})
        log.append({"level": level, "in_flow": r["in_flow"],
                    "felt_right": feels(body["damage_taken_ratio"], body["survived"], band) == "about_right"})
        level = r["next_level"]
    right = float(np.mean([w["felt_right"] for w in log]))
    client.post("/api/survey", json={"session_id": s["session_id"],
                                     "items": {"challenge_skill": int(round(1 + 6 * right)),
                                               "frustrated": int(round(7 - 6 * right))}})
    tips = client.get(f"/api/player/{s['player_id']}/tips").json()
    return {"player_id": s["player_id"], "flow_rate": float(np.mean([w["in_flow"] for w in log])),
            "felt_right_rate": right, "levels": [w["level"] for w in log], "tips_source": tips["source"],
            "tips": tips["tips"]}


def run(client, bots: int = 5, seed: int = 0, waves: int = WAVES) -> dict:
    rng = np.random.default_rng(seed)
    out = []
    for k, p in enumerate(make_players(bots, seed)):
        band = (float(rng.uniform(0.1, 0.35)), float(rng.uniform(0.55, 0.85)))
        out.append(play_bot(client, f"bot-{seed}-{k}", p, band, waves) | {"band": band})
    return {"note": "simulated bot players", "bots": out, "flow_check": client.get("/api/flow_check").json()}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--bots", type=int, default=5)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    print(json.dumps(run(Http(a.url), a.bots, a.seed), indent=2))
