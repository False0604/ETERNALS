"""Check the in-flow label against what players say. Owner: P3.

Our label (survived and lost 20-70% of health) is our own choice. Players can
answer two short surveys through POST /api/survey:

  1. after a wave: "too_easy", "about_right" or "too_hard"
  2. after a session: a few 1-7 ratings, e.g. our own items
       challenge_skill  "The challenge matched my skill"       (higher = more flow)
       absorbed         "I lost track of time"                 (higher = more flow)
       frustrated       "I felt frustrated"                    (higher = less flow, reverse-scored)
     Any item names work; list reverse-scored ones in REVERSED. For a published
     instrument use the Flow Short Scale or the GEQ flow and competence items
     (the GEQ's challenge scale has weak validation support).

This module reports:
  - wave agreement: how often our 3-way label (too easy / in flow / too hard)
    matches the answer, as accuracy and Cohen's kappa, with the confusion matrix
  - session agreement: Spearman correlation between each session's in-flow rate
    and its mean questionnaire score
  - a per-player band: the [low, high] health-loss band that best matches one
    player's own answers, shrunk toward 0.2-0.7 and used only after
    MIN_ANSWERS answers. The server uses it for that player's flow label.

Run from tempo/:  python -m ai.flow_check   (reads server/tempo.db)
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import numpy as np

from ai.adaptive import FLOW_HIGH, FLOW_LOW, flow_direction

DEFAULT_DB = Path(__file__).resolve().parent.parent / "server" / "tempo.db"
ANSWERS = ("too_easy", "about_right", "too_hard")
LABEL_TO_ANSWER = {"too_easy": "too_easy", "in_flow": "about_right", "too_hard": "too_hard"}
REVERSED = {"frustrated", "bored", "anxious"}
MIN_ANSWERS = 6
SHRINK = 4.0   # the default band counts as this many answers when fitting a player's band
LOWS = np.round(np.arange(0.05, 0.451, 0.05), 2)
HIGHS = np.round(np.arange(0.55, 0.951, 0.05), 2)


def label(wave: dict, low: float = FLOW_LOW, high: float = FLOW_HIGH) -> str:
    return LABEL_TO_ANSWER[flow_direction(wave["survived"], wave["damage_taken_ratio"], low, high)]


def kappa(confusion: np.ndarray) -> float:
    n = confusion.sum()
    if n == 0:
        return float("nan")
    po = np.trace(confusion) / n
    pe = (confusion.sum(0) * confusion.sum(1)).sum() / n ** 2
    return float((po - pe) / (1 - pe)) if pe < 1 else 1.0


def wave_agreement(pairs: list[tuple[dict, str]], low: float = FLOW_LOW, high: float = FLOW_HIGH) -> dict:
    """pairs: (wave body, player's answer for that wave)."""
    conf = np.zeros((3, 3), dtype=int)   # rows: our label, columns: answer
    for w, ans in pairs:
        conf[ANSWERS.index(label(w, low, high)), ANSWERS.index(ans)] += 1
    n = int(conf.sum())
    return {"answers": n,
            "accuracy": round(float(np.trace(conf) / n), 3) if n else None,
            "kappa": round(kappa(conf), 3) if n else None,
            "confusion": {"rows_label_cols_answer": list(ANSWERS), "matrix": conf.tolist()}}


def fit_band(pairs: list[tuple[dict, str]]) -> tuple[float, float]:
    """The band that best matches one player's answers. Too few answers -> the default."""
    if len(pairs) < MIN_ANSWERS:
        return FLOW_LOW, FLOW_HIGH
    best, best_score = (FLOW_LOW, FLOW_HIGH), -1.0
    for lo in LOWS:
        for hi in HIGHS:
            hits = sum(label(w, lo, hi) == a for w, a in pairs)
            # the default band starts with SHRINK free "matches", so a player's
            # band moves only when their answers clearly disagree with it
            prior = SHRINK if (lo, hi) == (FLOW_LOW, FLOW_HIGH) else SHRINK * (1 - abs(lo - FLOW_LOW) - abs(hi - FLOW_HIGH))
            score = (hits + prior) / (len(pairs) + SHRINK)
            if score > best_score + 1e-9:
                best, best_score = (float(lo), float(hi)), score
    return best


def questionnaire_score(items: dict[str, float]) -> float:
    """Mean 1-7 rating, reverse-scored items flipped (8 - x)."""
    vals = [8 - v if k in REVERSED else v for k, v in items.items()]
    return float(np.mean(vals)) if vals else float("nan")


def spearman(x: list[float], y: list[float]) -> float | None:
    if len(x) < 3:
        return None
    from scipy.stats import spearmanr
    r = spearmanr(x, y).statistic
    return None if np.isnan(r) else round(float(r), 3)


# ---- database -----------------------------------------------------------------------
def load(db: Path = DEFAULT_DB) -> tuple[list[dict], list[dict]]:
    """(waves with body fields, survey rows)."""
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    waves = [json.loads(r["body"]) | {"player_id": r["player_id"], "in_flow": bool(r["in_flow"])}
             for r in con.execute("SELECT * FROM waves ORDER BY id")] if "waves" in tables else []
    surveys = [dict(r) for r in con.execute("SELECT * FROM surveys ORDER BY id")] if "surveys" in tables else []
    con.close()
    for s in surveys:
        s["items"] = json.loads(s["items"]) if s.get("items") else None
    return waves, surveys


def pair_answers(waves: list[dict], surveys: list[dict]) -> list[tuple[dict, str, str]]:
    """(wave, answer, player_id) for every wave answer that matches a logged wave."""
    by_key = {(w["session_id"], w["wave_no"]): w for w in waves}
    out = []
    for s in surveys:
        w = by_key.get((s["session_id"], s["wave_no"]))
        if s.get("answer") and w is not None:
            out.append((w, s["answer"], s["player_id"]))
    return out


def player_band(player_id: str, waves: list[dict], surveys: list[dict]) -> tuple[float, float]:
    pairs = [(w, a) for w, a, p in pair_answers(waves, surveys) if p == player_id]
    return fit_band(pairs)


def report(waves: list[dict], surveys: list[dict]) -> dict:
    pairs = pair_answers(waves, surveys)
    out = {"waves": wave_agreement([(w, a) for w, a, _ in pairs])}
    players = sorted({p for _, _, p in pairs})
    bands = {p: player_band(p, waves, surveys) for p in players}
    out["player_bands"] = {p: list(b) for p, b in bands.items() if b != (FLOW_LOW, FLOW_HIGH)}
    if out["player_bands"]:
        own = [(w, a) for w, a, p in pairs]
        hits = sum(label(w, *bands[p]) == a for w, a, p in pairs)
        out["waves"]["accuracy_with_player_bands"] = round(hits / len(own), 3)
    flow_by_session: dict[str, list[bool]] = {}
    for w in waves:
        flow_by_session.setdefault(w["session_id"], []).append(w["in_flow"])
    rates, scores = [], []
    for s in surveys:
        if s.get("items") and s["session_id"] in flow_by_session:
            f = flow_by_session[s["session_id"]]
            rates.append(sum(f) / len(f))
            scores.append(questionnaire_score(s["items"]))
    out["sessions"] = {"questionnaires": len(scores), "spearman_flow_rate_vs_score": spearman(rates, scores)}
    return out


if __name__ == "__main__":
    w, s = load() if DEFAULT_DB.exists() else ([], [])
    r = report(w, s)
    if not r["waves"]["answers"]:
        r["note"] = "no survey answers yet: send POST /api/survey from the game after waves and sessions"
    print(json.dumps(r, indent=2))
