"""FastAPI server. Owner: P2. Run from repo root:  python -m uvicorn server.app:app --reload --port 8000

Endpoints match HANDOFF.md. The AI calls go through ai/ stubs, which return safe
defaults until P3 and P4 replace them.
"""
import hashlib
import json
import uuid

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from ai.adaptive import FlowBandit, is_in_flow
from ai.analytics import predict_cluster, session_features
from ai.sim import run_eval
from ai.tips import tips as make_tips
from server.db import connect, row_to_wave
from server.levels import LEVELS, START_LEVEL

app = FastAPI(title="Tempo")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

bandits: dict[str, FlowBandit] = {}      # one bandit per player, in memory
session_player: dict[str, str] = {}
death_streak: dict[str, int] = {}
history: dict[str, list[list[float]]] = {}   # encoded recent waves per player, for the neural model

try:   # neural player model is optional: needs torch and ai/models/player_gru.pt
    from ai.player_model import WEIGHTS, predict as neural_predict
    from ai.players import encode_wave_dict
    NEURAL = WEIGHTS.exists()
except ImportError:
    NEURAL = False


def _model_tag() -> str:
    """Short hash of the weights file, so logged decisions name the model that made them."""
    return hashlib.sha256(WEIGHTS.read_bytes()).hexdigest()[:8] if NEURAL else "none"


MODEL_TAG = _model_tag()


class SessionIn(BaseModel):
    player_name: str


class Death(BaseModel):
    x: float
    y: float
    enemy_type: str


class WaveIn(BaseModel):
    session_id: str
    wave_no: int = Field(ge=1)
    level: int = Field(ge=1, le=len(LEVELS))
    survived: bool
    damage_taken_ratio: float = Field(ge=0, le=1)
    shots: int = Field(ge=0)
    hits: int = Field(ge=0)
    avg_reaction_ms: float = Field(ge=0)   # 0 = no enemy engaged this wave (treated as not reported)
    distance_px: float = Field(ge=0)
    wall_time_ratio: float = Field(ge=0, le=1)
    duration_s: float = Field(gt=0)
    deaths: list[Death] = []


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
    session_player[session_id] = player_id
    bandits.setdefault(player_id, FlowBandit(n_levels=len(LEVELS), start=START_LEVEL))
    return {"session_id": session_id, "player_id": player_id, "level": START_LEVEL, "params": LEVELS[START_LEVEL]}


@app.post("/api/wave")
def post_wave(w: WaveIn):
    player_id = session_player.get(w.session_id)
    if player_id is None:   # server restarted mid-game: recover the session from SQLite
        row = connect().execute("SELECT player_id FROM sessions WHERE session_id = ?", (w.session_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "unknown session_id")
        player_id = session_player[w.session_id] = row["player_id"]
    bandit = bandits.setdefault(player_id, FlowBandit(n_levels=len(LEVELS), start=START_LEVEL))
    if w.hits > w.shots:
        raise HTTPException(422, "hits cannot exceed shots")
    flow = is_in_flow(w.survived, w.damage_taken_ratio)
    bandit.update(w.level, flow, w.survived, w.damage_taken_ratio)
    death_streak[player_id] = 0 if w.survived else death_streak.get(player_id, 0) + 1
    prior = None
    if NEURAL:
        h = history.setdefault(player_id, [])
        h.append(encode_wave_dict(w.model_dump()))
        del h[:-8]
        prior = neural_predict(h)
    probs = bandit.choice_probs(w.level, death_streak[player_id], prior)
    nxt = bandit.next_level(w.level, death_streak[player_id], prior)
    belief = bandit.belief(prior)

    con = connect()
    con.execute(
        "INSERT INTO waves (session_id, player_id, wave_no, level, in_flow, body,"
        " next_level, next_prob, next_probs, belief, prior, policy) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (w.session_id, player_id, w.wave_no, w.level, int(flow), w.model_dump_json(),
         nxt, probs[nxt], json.dumps(probs), json.dumps(belief), json.dumps(prior),
         bandit.describe(prior is not None, MODEL_TAG)),
    )
    con.commit()
    return {"next_level": nxt, "params": LEVELS[nxt], "in_flow": flow, "belief": belief}


def _waves(player_id: str) -> list[dict]:
    rows = connect().execute("SELECT * FROM waves WHERE player_id = ? ORDER BY id", (player_id,)).fetchall()
    return [row_to_wave(r) for r in rows]


@app.get("/api/players")
def players():
    rows = connect().execute("SELECT player_id, name FROM players").fetchall()
    return [dict(r) for r in rows]


@app.get("/api/player/{player_id}/profile")
def profile(player_id: str):
    waves = _waves(player_id)
    feats = session_features(waves)
    deaths = [d for w in waves for d in w.get("deaths", [])]
    flow_rate = sum(w["in_flow"] for w in waves) / len(waves) if waves else 0.0
    return {
        "player_id": player_id,
        "flow_rate": round(flow_rate, 2),
        "waves": [{k: w[k] for k in ("wave_no", "level", "in_flow", "damage_taken_ratio")} for w in waves],
        "features": feats,
        "cluster": predict_cluster(feats),
        "deaths": deaths,
    }


@app.get("/api/player/{player_id}/tips")
def player_tips(player_id: str):
    p = profile(player_id)
    return make_tips(p["features"], p["cluster"], p["deaths"])


@app.post("/api/admin/reload_model")
def reload_model():
    """Load new weights after  python -m ai.finetune  without restarting the server."""
    if not NEURAL:
        return {"reloaded": False, "reason": "neural model not available"}
    from ai.player_model import reload
    global MODEL_TAG
    reload()
    MODEL_TAG = _model_tag()
    return {"reloaded": True, "model": MODEL_TAG}


@app.get("/api/eval")
def evaluation():
    return run_eval()


@app.get("/api/levels")
def levels():
    return LEVELS
