"""SQLite storage."""
import json
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).with_name("tempo.db")


def connect() -> sqlite3.Connection:
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE IF NOT EXISTS players (player_id TEXT PRIMARY KEY, name TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS sessions (session_id TEXT PRIMARY KEY, player_id TEXT)")
    con.execute(
        """CREATE TABLE IF NOT EXISTS segments (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               session_id TEXT, player_id TEXT, seg_no INTEGER, level INTEGER, tier INTEGER,
               next_tier INTEGER, score REAL, in_flow INTEGER, failed INTEGER, skill REAL, body TEXT)"""
    )
    return con


def row_to_segment(row: sqlite3.Row) -> dict:
    return json.loads(row["body"]) | {k: row[k] for k in ("tier", "next_tier", "score", "skill")} | {
        "in_flow": bool(row["in_flow"]), "failed": bool(row["failed"])}
