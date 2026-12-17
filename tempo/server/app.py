"""FastAPI server. Owner: P2. Run from repo root:  python -m uvicorn server.app:app --reload --port 8000

Endpoints match HANDOFF.md. Everything added after the original contract is
additive: new optional request fields, new response keys, new endpoints.

Engine options (environment variables, see ai/adaptive.py and ai/bench.py):
  TEMPO_HOLD     stay at a new level for at least this many waves (default DEFAULT_HOLD)
  TEMPO_CHANGE   1 = change detection on (default off)
  TEMPO_PACING   1 = build-up / peak / relax pacing on (default off)
"""
import hashlib
import json
import os
import uuid
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from ai import flow_check
from ai.adaptive import FLOW_HIGH, FLOW_LOW, FlowBandit, is_in_flow
from ai.analytics import extra_signals, player_profile, session_features
from ai.sim import run_eval
from ai.tips import tips as make_tips
from server.db import connect, delete_player, row_to_wave
from server.levels import LEVELS, START_LEVEL

app = FastAPI(title="Tempo")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

# ai/bench.py (simulated players): hold 2 removes nearly all A -> B -> A flips
# but costs the neural engine 2 points of flow and 4 of retention, because the
# simulator's players don't mind visible flips. Off until playtests say otherwise.
DEFAULT_HOLD = 0
ENGINE = {"hold": int(os.getenv("TEMPO_HOLD", DEFAULT_HOLD)),
          "change": os.getenv("TEMPO_CHANGE", "0") == "1",
          "pacing": os.getenv("TEMPO_PACING", "0") == "1"}

bandits: dict[str, FlowBandit] = {}      # one bandit per player, in memory
session_player: dict[str, str] = {}
death_streak: dict[str, int] = {}
history: dict[str, list[list[float]]] = {}   # encoded recent waves per player, for the neural model
bands: dict[str, tuple[float, float]] = {}   # per-player flow band, from their survey answers
# players who declined data collection: kept in memory only, never written to disk
anon_waves: dict[str, list[dict]] = {}
anon_surveys: dict[str, list[dict]] = {}
MEMORY = (bandits, session_player, death_streak, history, bands, anon_waves, anon_surveys)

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


def _new_bandit() -> FlowBandit:
    return FlowBandit(n_levels=len(LEVELS), start=START_LEVEL, **ENGINE)


class SessionIn(BaseModel):
    player_name: str
    # False: the player declined data collection. The game still adapts, but
    # nothing about them is written to disk and nothing survives a restart.
    consent: bool = True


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
    # optional, for richer coaching (ai/analytics.extra_signals)
    time_to_first_damage_s: float | None = Field(default=None, ge=0)
    damage_by_enemy: dict[str, float] = {}   # enemy type -> share of max health it removed
    headshots: int | None = Field(default=None, ge=0)


class SurveyIn(BaseModel):
    session_id: str
    wave_no: int | None = Field(default=None, ge=1)   # set for a wave answer, null for the end-of-session form
    answer: Literal["too_easy", "about_right", "too_hard"] | None = None
    items: dict[str, int] | None = None              # 1..7 ratings, see ai/flow_check.py


@app.post("/api/session")
def new_session(body: SessionIn):
    session_id = f"s_{uuid.uuid4().hex[:6]}"
    if not body.consent:
        player_id = f"anon_{uuid.uuid4().hex[:6]}"
        anon_waves[player_id], anon_surveys[player_id] = [], []
    else:
        con = connect()
        row = con.execute("SELECT player_id FROM players WHERE name = ?", (body.player_name,)).fetchone()
        player_id = row["player_id"] if row else f"p_{uuid.uuid4().hex[:6]}"
        if not row:
            con.execute("INSERT INTO players VALUES (?, ?)", (player_id, body.player_name))
        con.execute("INSERT INTO sessions VALUES (?, ?)", (session_id, player_id))
        con.commit()
    session_player[session_id] = player_id
    bandits.setdefault(player_id, _new_bandit())
    return {"session_id": session_id, "player_id": player_id, "level": START_LEVEL, "params": LEVELS[START_LEVEL]}


def _player_of(session_id: str) -> str:
    player_id = session_player.get(session_id)
    if player_id is None:   # server restarted mid-game: recover the session from SQLite
        row = connect().execute("SELECT player_id FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "unknown session_id")
        player_id = session_player[session_id] = row["player_id"]
    return player_id


def _surveys(player_id: str) -> list[dict]:
    if player_id in anon_surveys:
        return anon_surveys[player_id]
    rows = connect().execute("SELECT * FROM surveys WHERE player_id = ? ORDER BY id", (player_id,)).fetchall()
    return [dict(r) | {"items": json.loads(r["items"]) if r["items"] else None} for r in rows]


def _band(player_id: str) -> tuple[float, float]:
    if player_id not in bands:
        bands[player_id] = flow_check.player_band(player_id, _waves(player_id), _surveys(player_id))
    return bands[player_id]


@app.post("/api/wave")
def post_wave(w: WaveIn):
    player_id = _player_of(w.session_id)
    bandit = bandits.setdefault(player_id, _new_bandit())
    if w.hits > w.shots:
        raise HTTPException(422, "hits cannot exceed shots")
    if w.headshots is not None and w.headshots > w.hits:
        raise HTTPException(422, "headshots cannot exceed hits")
    low, high = _band(player_id)
    flow = is_in_flow(w.survived, w.damage_taken_ratio, low, high)
    bandit.update(w.level, flow, w.survived, w.damage_taken_ratio, flow_low=low)
    death_streak[player_id] = 0 if w.survived else death_streak.get(player_id, 0) + 1
    prior = None
    if NEURAL:
        h = history.setdefault(player_id, [])
        h.append(encode_wave_dict(w.model_dump()))
        del h[:-8]
        prior = neural_predict(h)
    nxt_wave = w.wave_no + 1
    probs = bandit.choice_probs(w.level, death_streak[player_id], prior, wave_no=nxt_wave)
    nxt = bandit.next_level(w.level, death_streak[player_id], prior, wave_no=nxt_wave)
    belief = bandit.belief(prior)

    if player_id in anon_waves:
        anon_waves[player_id].append(w.model_dump() | {"in_flow": flow})
    else:
        con = connect()
        con.execute(
            "INSERT INTO waves (session_id, player_id, wave_no, level, in_flow, body,"
            " next_level, next_prob, next_probs, belief, prior, policy, band)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (w.session_id, player_id, w.wave_no, w.level, int(flow), w.model_dump_json(),
             nxt, probs[nxt], json.dumps(probs), json.dumps(belief), json.dumps(prior),
             bandit.describe(prior is not None, MODEL_TAG), json.dumps([low, high])),
        )
        con.commit()
    return {"next_level": nxt, "params": LEVELS[nxt], "in_flow": flow, "belief": belief}


@app.post("/api/survey")
def post_survey(s: SurveyIn):
    """A player's own judgement: after a wave ("too_easy" / "about_right" /
    "too_hard") or after a session (1..7 ratings). Checks our flow label."""
    if s.answer is None and not s.items:
        raise HTTPException(422, "send an answer, items, or both")
    if s.answer is not None and s.wave_no is None:
        raise HTTPException(422, "a wave answer needs wave_no")
    if s.items and not all(1 <= v <= 7 for v in s.items.values()):
        raise HTTPException(422, "item ratings must be 1..7")
    player_id = _player_of(s.session_id)
    row = {"session_id": s.session_id, "player_id": player_id, "wave_no": s.wave_no,
           "answer": s.answer, "items": s.items}
    if player_id in anon_surveys:
        anon_surveys[player_id].append(row)
    else:
        con = connect()
        con.execute("INSERT INTO surveys (session_id, player_id, wave_no, answer, items) VALUES (?, ?, ?, ?, ?)",
                    (s.session_id, player_id, s.wave_no, s.answer, json.dumps(s.items) if s.items else None))
        con.commit()
    bands.pop(player_id, None)   # refit this player's band on the next wave
    return {"stored": True, "band": list(_band(player_id))}


def _waves(player_id: str) -> list[dict]:
    if player_id in anon_waves:
        return anon_waves[player_id]
    rows = connect().execute("SELECT * FROM waves WHERE player_id = ? ORDER BY id", (player_id,)).fetchall()
    return [row_to_wave(r) for r in rows]


@app.get("/api/players")
def players():
    rows = connect().execute("SELECT player_id, name FROM players").fetchall()
    return [dict(r) for r in rows]


@app.get("/api/player/{player_id}/profile")
def profile(player_id: str):
    waves = _waves(player_id)
    prof = player_profile(waves)   # features, cluster, skill level, strengths, weaknesses, trend
    deaths = [d for w in waves for d in w.get("deaths", [])]
    flow_rate = sum(w["in_flow"] for w in waves) / len(waves) if waves else 0.0
    return {
        "player_id": player_id,
        "flow_rate": round(flow_rate, 2),
        "waves": [{k: w[k] for k in ("wave_no", "level", "in_flow", "damage_taken_ratio")} for w in waves],
        "features": prof["features"],
        "cluster": prof["cluster"],
        "deaths": deaths,
        "cluster_confidence": prof["cluster_confidence"],
        "cluster_probabilities": prof["cluster_probabilities"],
        "skill_level": prof["skill_level"],
        "strengths": prof["strengths"],
        "weaknesses": prof["weaknesses"],
        "trend": prof["trend"],
        "signals": extra_signals(waves),
        "flow_band": list(_band(player_id)) if waves else [FLOW_LOW, FLOW_HIGH],
        "belief": _latest_belief(player_id),
    }


def _latest_belief(player_id: str) -> list[float] | None:
    """The engine's chance of flow at levels 1..5 after the player's latest wave
    (as logged with the decision, so it includes the player model's prior)."""
    if player_id in anon_waves:   # not on disk: the in-memory bandit, without the prior
        return bandits[player_id].belief() if anon_waves[player_id] and player_id in bandits else None
    row = connect().execute("SELECT belief FROM waves WHERE player_id = ? AND belief IS NOT NULL"
                            " ORDER BY id DESC LIMIT 1", (player_id,)).fetchone()
    return json.loads(row["belief"]) if row else None


@app.get("/api/player/{player_id}/tips")
def player_tips(player_id: str):
    waves = _waves(player_id)
    p = profile(player_id)
    sessions: dict[str, list[dict]] = {}
    for w in waves:
        sessions.setdefault(w.get("session_id", ""), []).append(w)
    groups = list(sessions.values())
    if len(groups) >= 2:   # coach on the latest session, compared with the one before
        last, prev = groups[-1], groups[-2]
        return make_tips(session_features(last), p["cluster"], [d for w in last for d in w.get("deaths", [])],
                         extra_signals(last), session_features(prev), p["flow_rate"])
    return make_tips(p["features"], p["cluster"], p["deaths"], p["signals"], None, p["flow_rate"])


@app.delete("/api/player/{player_id}")
def forget_player(player_id: str):
    """Delete everything stored about a player (right to erasure)."""
    deleted = delete_player(connect(), player_id)
    for d in (bandits, death_streak, history, bands, anon_waves, anon_surveys):
        d.pop(player_id, None)
    for sid in [s for s, p in session_player.items() if p == player_id]:
        del session_player[sid]
    return {"player_id": player_id, "deleted": deleted}


@app.get("/api/flow_check")
def flow_check_report():
    """How well the in-flow label matches players' own answers (all stored players)."""
    return flow_check.report(*flow_check.load(connect_path()))


def connect_path():
    from server import db
    connect().close()   # make sure the tables exist
    return db.DB_PATH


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


@app.get("/api/bench")
def benchmark():
    """Latest ai/bench.py results (simulated players), or 404 before the first run."""
    from ai.bench import OUT_JSON
    if not OUT_JSON.exists():
        raise HTTPException(404, "run  python -m ai.bench  first")
    return json.loads(OUT_JSON.read_text())


@app.get("/api/engine")
def engine():
    """Which engine options are on."""
    return ENGINE | {"neural": NEURAL, "model": MODEL_TAG}


@app.get("/api/levels")
def levels():
    return LEVELS
