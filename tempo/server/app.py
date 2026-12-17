"""FastAPI server. Owner: P2. Run from repo root:  python -m uvicorn server.app:app --reload --port 8000
(use --port 8010 when the Unreal editor is open: its MCP server holds 8000)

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
from ai.ue_director import TIERS, START_TIER, UEDirector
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
ue_directors: dict[str, UEDirector] = {}   # Unreal game: one difficulty model per player
ue_anon: set[str] = set()                  # Unreal players who declined data collection
MEMORY = (bandits, session_player, death_streak, history, bands, anon_waves, anon_surveys, ue_directors, ue_anon)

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
    for d in (bandits, death_streak, history, bands, anon_waves, anon_surveys, ue_directors):
        d.pop(player_id, None)
    ue_anon.discard(player_id)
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


# ---------------------------------------------------------------- Unreal game (ETERNALS)
# The game posts its level counters at every 45 s check, on each death and at
# level end, and applies the tier's settings. If the server does not answer
# within 1 s the game keeps its own rules director. See ai/ue_director.py.

class UEAmbush(BaseModel):
    time_s: float = Field(ge=0)      # seconds from the ambush starting to the last enemy down
    damage: float = Field(ge=0)      # health the player lost during it
    died: bool = False


class UESampleIn(BaseModel):
    session_id: str
    kind: Literal["check", "death", "level_end"] = "check"
    level: int = Field(ge=1, le=20)
    # cumulative within the level; the server takes the difference from the last sample
    shots: int = Field(default=0, ge=0)
    hits: int = Field(default=0, ge=0)
    damage_taken: float = Field(default=0, ge=0)
    deaths: int = Field(default=0, ge=0)
    kills: int = Field(default=0, ge=0)
    time_s: float = Field(default=0, ge=0)
    dashes: int = Field(default=0, ge=0)
    distance_cm: float = Field(default=0, ge=0)
    cover_s: float = Field(default=0, ge=0)
    slides: int = Field(default=0, ge=0)
    low_health_s: float = Field(default=0, ge=0)
    cover_destroyed: int = Field(default=0, ge=0)
    headshots: int = Field(default=0, ge=0)
    aim_s: float = Field(default=0, ge=0)                  # seconds spent aiming down the sights
    # point values
    avg_reaction_s: float | None = Field(default=None, ge=0)
    difficulty: float | None = Field(default=None, ge=0)   # what the game was playing at
    max_health: float = Field(default=100.0, gt=0)
    health_start: float | None = Field(default=None, ge=0)
    health_end: float | None = Field(default=None, ge=0)
    skill: float | None = None                              # rules director's score, logged only
    ambushes: list[UEAmbush] = []                           # ambushes finished since the last sample


def _ue_director(player_id: str) -> UEDirector:
    """The player's model. After a server restart it is rebuilt by replaying their stored samples
    and level-end answers in order, so a returning player keeps what the model learned about them
    (players who declined data collection have nothing stored and start fresh)."""
    director = ue_directors.get(player_id)
    if director is not None:
        return director
    director = UEDirector()
    con = connect()
    rows = con.execute("SELECT body, next_tier FROM ue_samples WHERE player_id = ? ORDER BY id",
                       (player_id,)).fetchall()
    answers = con.execute("SELECT level, answer FROM ue_answers WHERE player_id = ? ORDER BY id",
                          (player_id,)).fetchall()
    for r in rows:
        try:
            director.sample(json.loads(r["body"]))
        except (ValueError, TypeError):
            continue
    for a in answers:
        director.add_answer(a["level"], a["answer"])
    if rows:
        director.tier = rows[-1]["next_tier"]   # replayed draws differ; keep the tier the game was given
    ue_directors[player_id] = director
    return director


def _ue_answer(tier: int, session_id: str) -> dict:
    """compact is "tier;difficulty;session_id": the Blueprint reads it with two string splits
    instead of JSON nodes. Every other setting is a fixed formula of difficulty that the game
    already has (BP_EternalsGI.ApplyDifficulty), so it needs nothing else."""
    t = TIERS[tier]
    return {"compact": f"{tier};{t['difficulty']};{session_id}",
            "tier": tier, "tier_name": t["name"], "difficulty": t["difficulty"],
            "settings": {k: v for k, v in t.items() if k not in ("tier", "name")}}


@app.post("/api/ue/session")
def ue_session(body: SessionIn):
    s = new_session(body)   # same players and sessions tables as the 2D game
    player_id = s["player_id"]
    if not body.consent:
        ue_anon.add(player_id)
    director = _ue_director(player_id)
    return _ue_answer(director.tier, s["session_id"]) | {"session_id": s["session_id"], "player_id": player_id}


@app.post("/api/ue/sample")
def ue_sample(body: UESampleIn):
    if body.hits > body.shots:
        raise HTTPException(422, "hits cannot exceed shots")
    player_id = _player_of(body.session_id)
    director = _ue_director(player_id)
    data = body.model_dump()
    data["ambushes"] = [a.model_dump() for a in body.ambushes]
    ans = director.sample(data)
    ans = {"compact": _ue_answer(ans["tier"], body.session_id)["compact"]} | ans
    if player_id not in ue_anon and not player_id.startswith("anon_"):
        con = connect()
        con.execute(
            "INSERT INTO ue_samples (session_id, player_id, kind, level, body, played_tier, direction,"
            " learned, next_tier, probs, belief, policy, features) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (body.session_id, player_id, body.kind, body.level, body.model_dump_json(), ans["played_tier"],
             ans["direction"], int(ans["learned"]), ans["tier"], json.dumps(ans["probs"]),
             json.dumps(ans["belief"]), _ue_policy(director), json.dumps(ans["features"])),
        )
        con.commit()
    return ans | {"source": "model"}


def _ue_policy(director: UEDirector) -> str:
    from ai import ue_director as ud
    return (f"ue policy={director.policy} choice_n={ud.CHOICE_N} tiers={len(TIERS)} "
            f"weights={'yes' if ud.WEIGHTS else 'no'}")


class UEFlowAnswerIn(BaseModel):
    session_id: str
    level: int = Field(ge=1, le=20)
    answer: Literal["too_easy", "about_right", "too_hard"]


@app.post("/api/ue/flow_check")
def ue_flow_check(body: UEFlowAnswerIn):
    """The player's own verdict on a level they just finished (keys 1/2/3 on the level-clear screen).
    After enough answers it moves this player's flow band (ai/flow_check.fit_band)."""
    player_id = _player_of(body.session_id)
    director = _ue_director(player_id)
    band = director.add_answer(body.level, body.answer)
    if player_id not in ue_anon and not player_id.startswith("anon_"):
        con = connect()
        con.execute("INSERT INTO ue_answers (session_id, player_id, level, answer) VALUES (?, ?, ?, ?)",
                    (body.session_id, player_id, body.level, body.answer))
        con.commit()
    return {"band": list(band), "answers": len(director.answers)}


@app.get("/api/ue/player/{player_id}")
def ue_player(player_id: str):
    """The model's state for one player and their stored samples."""
    director = ue_directors.get(player_id)
    rows = connect().execute("SELECT kind, level, played_tier, direction, next_tier FROM ue_samples"
                             " WHERE player_id = ? ORDER BY id", (player_id,)).fetchall()
    if director is None and rows:
        director = _ue_director(player_id)
    if director is None and not rows:
        raise HTTPException(404, "no Unreal samples for this player")
    return {"player_id": player_id,
            "tier": director.tier if director else (rows[-1]["next_tier"] if rows else START_TIER),
            "belief": director.flow_belief() if director else None,
            "bandit_belief": director.bandit.belief() if director else None,
            "band": list(director.band) if director else None,
            "policy": director.policy if director else None,
            "level_s": round(director.level_s, 1) if director else None,
            "samples": [dict(r) for r in rows]}


_ue_eval_cache: dict = {}


@app.get("/api/ue/eval")
def ue_eval():
    """Model vs the game's rules director vs fixed difficulty, on simulated players (ai/ue_sim.py)."""
    if not _ue_eval_cache:
        from ai.ue_sim import run_eval as ue_run_eval
        _ue_eval_cache.update(ue_run_eval())
    return _ue_eval_cache


@app.get("/api/ue/tiers")
def ue_tiers():
    return TIERS
