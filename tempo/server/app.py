"""FastAPI server for the 3D city game. Run from tempo/:
    python -m uvicorn server.app:app --reload --port 8000

Contract: ai/METHODOLOGY.md section 8. Engines are kept in memory per player and
rebuilt from SQLite after a restart by replaying the stored segments.
"""
import uuid
import zlib

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from ai.adaptive import AdaptiveEngine
from ai.analytics import predict_cluster, session_features
from ai.npc import npc_line
from ai.scoring import score_segment
from ai.sim import run_eval
from ai.tiers import START_TIER, TIERS, params
from ai.tips import tips as make_tips
from server.db import connect, row_to_segment

app = FastAPI(title="Tempo")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

engines: dict[str, AdaptiveEngine] = {}
current_tier: dict[str, int] = {}


class SessionIn(BaseModel):
    player_name: str


class Point(BaseModel):
    x: float
    z: float


class SegmentIn(BaseModel):
    session_id: str
    level: int
    tier: int
    seg_no: int
    duration_s: float = Field(ge=0)
    direct_m: float = Field(ge=0)
    walked_m: float = Field(ge=0)
    hits: int = Field(ge=0)
    idle_s: float = Field(ge=0)
    sprint_s: float = Field(ge=0)
    yaw_sweep_deg: float = Field(ge=0)
    npc_talks: int = Field(ge=0)
    time_left_s: float
    time_limit_s: float = Field(gt=0)
    end_reason: str = Field(pattern="^(shard|idle_cap|gate|timeout)$")
    hit_positions: list[Point] = []


class NpcIn(BaseModel):
    player_id: str
    npc_id: str
    shard_bearing_deg: float | None = None   # clockwise from north (-z), degrees
    shard_dist_m: float | None = None
    time_left_s: float | None = None


def _player_of(session_id: str) -> str:
    row = connect().execute("SELECT player_id FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "unknown session_id")
    return row["player_id"]


def _segments(player_id: str) -> list[dict]:
    rows = connect().execute("SELECT * FROM segments WHERE player_id = ? ORDER BY id", (player_id,)).fetchall()
    return [row_to_segment(r) for r in rows]


def _engine(player_id: str) -> AdaptiveEngine:
    """Return the player's engine, rebuilding it from stored segments if needed."""
    if player_id not in engines:
        e = AdaptiveEngine(seed=zlib.crc32(player_id.encode()))
        tier = START_TIER
        for s in _segments(player_id):
            e.observe(s["tier"], s["score"], s["in_flow"], s["failed"], s.get("end_reason") == "timeout")
            tier = s["next_tier"]
        engines[player_id] = e
        current_tier[player_id] = tier
    return engines[player_id]


@app.post("/api/session")
def new_session(body: SessionIn):
    con = connect()
    row = con.execute("SELECT player_id FROM players WHERE name = ?", (body.player_name,)).fetchone()
    player_id = row["player_id"] if row else f"p_{uuid.uuid4().hex[:6]}"
    if not row:
        con.execute("INSERT INTO players VALUES (?, ?)", (player_id, body.player_name))
    session_id = f"s_{uuid.uuid4().hex[:6]}"
    con.execute("INSERT INTO sessions VALUES (?, ?)", (session_id, player_id))
    con.commit()
    _engine(player_id)
    tier = current_tier[player_id]
    return {"session_id": session_id, "player_id": player_id, "tier": tier, "params": params(tier)}


@app.post("/api/segment")
def post_segment(seg: SegmentIn):
    player_id = _player_of(seg.session_id)
    e = _engine(player_id)
    body = seg.model_dump()
    r = score_segment(body)
    e.observe(seg.tier, r["score"], r["in_flow"], r["failed"], r["timeout"])
    nxt = e.next_tier(seg.tier)
    current_tier[player_id] = nxt
    con = connect()
    con.execute(
        "INSERT INTO segments (session_id, player_id, seg_no, level, tier, next_tier, score, in_flow, failed, skill, body)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (seg.session_id, player_id, seg.seg_no, seg.level, seg.tier, nxt, r["score"], int(r["in_flow"]),
         int(r["failed"]), e.skill.theta, seg.model_dump_json()),
    )
    con.commit()
    return {"next_tier": nxt, "params": params(nxt), "in_flow": r["in_flow"], "score": r["score"],
            "components": r["components"], "failed": r["failed"], "belief": e.belief(),
            "skill": round(e.skill.theta, 3)}


@app.get("/api/players")
def players():
    return [dict(r) for r in connect().execute("SELECT player_id, name FROM players").fetchall()]


@app.get("/api/player/{player_id}/profile")
def profile(player_id: str):
    segs = _segments(player_id)
    e = _engine(player_id)
    feats = session_features(segs)
    return {
        "player_id": player_id,
        "flow_rate": round(sum(s["in_flow"] for s in segs) / len(segs), 3) if segs else 0.0,
        "tier": current_tier.get(player_id, START_TIER),
        "belief": e.belief(),
        "segments": [{"seg_no": s["seg_no"], "level": s["level"], "tier": s["tier"], "score": s["score"],
                      "in_flow": s["in_flow"], "failed": s["failed"]} for s in segs],
        "skill_history": [round(s["skill"], 3) for s in segs],
        "features": feats,
        "cluster": predict_cluster(feats),
        "hit_positions": [p for s in segs for p in s.get("hit_positions", [])],
    }


@app.get("/api/player/{player_id}/tips")
def player_tips(player_id: str):
    p = profile(player_id)
    if not p["features"]:
        raise HTTPException(404, "no segments recorded for this player yet")
    return make_tips(p["features"], p["cluster"], p["hit_positions"])


@app.post("/api/npc")
def npc(body: NpcIn):
    _engine(body.player_id)
    tier = current_tier.get(body.player_id, START_TIER)
    feats = session_features(_segments(body.player_id))
    return npc_line(TIERS[tier]["hint_level"], body.shard_bearing_deg, body.shard_dist_m,
                    body.time_left_s, predict_cluster(feats))


@app.get("/api/eval")
def evaluation():
    r = run_eval()
    return {k: v for k, v in r.items() if k not in ("tier_trace", "oracle_trace")}


@app.get("/api/tiers")
def tiers():
    return {t: params(t) for t in TIERS}
