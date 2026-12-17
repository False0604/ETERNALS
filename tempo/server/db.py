"""SQLite storage. Owner: P2."""
import json
import os
import sqlite3
from pathlib import Path

DB_PATH = Path(os.getenv("TEMPO_DB") or Path(__file__).with_name("tempo.db"))   # TEMPO_DB: e.g. a test database


def connect() -> sqlite3.Connection:
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute(
        """CREATE TABLE IF NOT EXISTS players (
               player_id TEXT PRIMARY KEY, name TEXT)"""
    )
    con.execute(
        """CREATE TABLE IF NOT EXISTS sessions (
               session_id TEXT PRIMARY KEY, player_id TEXT)"""
    )
    con.execute(
        """CREATE TABLE IF NOT EXISTS waves (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               session_id TEXT, player_id TEXT, wave_no INTEGER, level INTEGER,
               in_flow INTEGER, body TEXT)"""
    )
    con.execute(
        """CREATE TABLE IF NOT EXISTS surveys (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               session_id TEXT, player_id TEXT, wave_no INTEGER, answer TEXT, items TEXT)"""
    )
    con.execute(   # Unreal game (ai/ue_director.py): one row per check, death or level end
        """CREATE TABLE IF NOT EXISTS ue_samples (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               session_id TEXT, player_id TEXT, kind TEXT, level INTEGER, body TEXT,
               played_tier INTEGER, direction TEXT, learned INTEGER, next_tier INTEGER,
               probs TEXT, belief TEXT, policy TEXT, features TEXT)"""
    )
    con.execute(   # Unreal game: the player's own "too_easy / about_right / too_hard" after a level
        """CREATE TABLE IF NOT EXISTS ue_answers (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               session_id TEXT, player_id TEXT, level INTEGER, answer TEXT)"""
    )
    if "features" not in {r["name"] for r in con.execute("PRAGMA table_info(ue_samples)")}:
        con.execute("ALTER TABLE ue_samples ADD COLUMN features TEXT")   # estimator input, ai/ue_calibrate.py --db
    have = {r["name"] for r in con.execute("PRAGMA table_info(waves)")}
    for name, kind in DECISION_COLUMNS.items():   # added later: older databases get them here
        if name not in have:
            con.execute(f"ALTER TABLE waves ADD COLUMN {name} {kind}")
    return con


# The decision the server made after each wave, logged for off-policy evaluation
# (ai/ope.py): the level it chose next, the chance it had of choosing that level,
# the chance of every candidate (JSON {level: p}), the belief and model prior it
# used (JSON lists, prior null without the neural model) and the policy id.
DECISION_COLUMNS = {"next_level": "INTEGER", "next_prob": "REAL", "next_probs": "TEXT",
                    "belief": "TEXT", "prior": "TEXT", "policy": "TEXT", "band": "TEXT"}


def delete_player(con: sqlite3.Connection, player_id: str) -> dict[str, int]:
    """Remove everything stored about one player. Returns rows deleted per table."""
    out = {}
    for table in ("waves", "surveys", "ue_samples", "ue_answers", "sessions", "players"):
        out[table] = con.execute(f"DELETE FROM {table} WHERE player_id = ?", (player_id,)).rowcount
    con.commit()
    return out


def row_to_wave(row: sqlite3.Row) -> dict:
    return json.loads(row["body"]) | {"in_flow": bool(row["in_flow"])}
