"""Off-policy evaluation for the Unreal difficulty model, from logged ue_samples. Owner: game side.

Every sample the server answers is logged with the chance of each tier it could have chosen
(`probs`) and its calibrated P(flow) per tier after the stretch (`belief`). That lets a different
choice rule be scored on the same play, without a new playtest, with the estimators of ai/ope.py
(IPW, self-normalised IPW, direct method, doubly robust; Dudik, Langford & Li 2011), bootstrapped
over players.

A decision is the tier chosen after a learned stretch. Its reward is 1 when the next learned
stretch in the same session was in flow, and it is used only if that stretch was played at the
chosen tier. The direct method's reward model is the logged belief. Target policies:
  contextual_N  the server's choice rule (Thompson draw around the belief, weight N; GUARD and the
                forced step down applied); N = 1000 is close to greedy
  stay          keep the played tier
As with ai/ope.py, this ranks policies by the next stretch only; it does not replay whole sessions.

Run from tempo/:
  python -m ai.ue_ope          real logs in server/tempo.db
  python -m ai.ue_ope --sim    logs from simulated players (ai/ue_sim.py), as a check
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

import numpy as np

from ai.adaptive import argmax_probs
from ai.ope import Decisions, score
from ai.ue_director import TIERS

DEFAULT_DB = Path(__file__).resolve().parent.parent / "server" / "tempo.db"
N_TIERS = len(TIERS)
TARGETS = {"contextual_10": 10.0, "contextual_100": 100.0, "contextual_1000": 1000.0, "stay": None}


def target_probs(row: dict, choice_n: float | None) -> np.ndarray:
    """Choice probabilities of a target policy at one logged decision."""
    out = np.zeros(N_TIERS)
    played, probs = row["played"], {int(k): v for k, v in row["probs"].items()}
    if len(probs) == 1 and next(iter(probs)) == played - 1 and row["direction"] == "too_hard" and row["kind"] == "death":
        out[played - 2] = 1.0   # forced step down after two deaths: every policy does the same
        return out
    if choice_n is None:
        out[played - 1] = 1.0
        return out
    cands = [t for t in (played - 1, played, played + 1) if t in TIERS]
    p = [row["belief"][t - 1] for t in cands]
    al = [1 + q * choice_n for q in p]
    be = [1 + (1 - q) * choice_n for q in p]
    for t, pr in zip(cands, argmax_probs(al, be)):
        if row["direction"] == "too_hard":
            t = min(t, played)
        elif row["direction"] == "too_easy":
            t = max(t, played)
        out[t - 1] += pr
    return out


def build(rows: list[dict], targets: dict = TARGETS) -> Decisions:
    """rows: one per answered sample, in order, with player, session, played, next, probs, belief,
    direction, learned, kind."""
    players = {p: i for i, p in enumerate(dict.fromkeys(r["player"] for r in rows))}
    keep, skipped = [], 0
    for i, r in enumerate(rows):
        if not r["learned"]:
            continue
        nxt = next((x for x in rows[i + 1:] if x["session"] == r["session"] and x["learned"]), None)
        a = r["next"]
        logged = {int(k): v for k, v in r["probs"].items()}.get(a, 0.0)
        if nxt is None or nxt["played"] != a or logged <= 0:
            skipped += 1
            continue
        keep.append((r, float(nxt["direction"] == "in_flow"), logged))
    n = len(keep)
    return Decisions(
        player=np.array([players[r["player"]] for r, _, _ in keep], dtype=int),
        reward=np.array([y for _, y, _ in keep]),
        logged_prob=np.array([lp for _, _, lp in keep]),
        action=np.array([r["next"] for r, _, _ in keep], dtype=int),
        target={name: np.array([target_probs(r, cn) for r, _, _ in keep]).reshape(n, N_TIERS)
                for name, cn in targets.items()},
        q=np.array([r["belief"] for r, _, _ in keep], dtype=float).reshape(n, N_TIERS),
        truth=None, skipped=skipped, prior_missing=0)


def load_db(db: Path = DEFAULT_DB) -> list[dict]:
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    out = []
    for r in con.execute("SELECT * FROM ue_samples ORDER BY id"):
        belief = json.loads(r["belief"] or "[]")
        if len(belief) != N_TIERS:   # logged by a model with a different number of tiers
            continue
        out.append({"player": r["player_id"], "session": r["session_id"], "played": r["played_tier"],
                    "next": r["next_tier"], "probs": json.loads(r["probs"] or "{}"), "belief": belief,
                    "direction": r["direction"], "learned": bool(r["learned"]), "kind": r["kind"]})
    return out


def sim_rows(n_seeds: int = 20) -> list[dict]:
    from ai import ue_sim
    rows = []
    for i, arch in enumerate(ue_sim.ARCHETYPES):
        for s in range(n_seeds):
            log: list = []
            ue_sim.play_campaign(arch, "model", 400_000 + 1000 * i + s, checks=log)
            rows += [{"player": f"{arch}{s}", "session": f"{arch}{s}", "played": c["played"], "next": c["next"],
                      "probs": c["probs"], "belief": c["belief_after"], "direction": c["direction"],
                      "learned": c["learned"], "kind": c["kind"]} for c in log]
    return rows


def report(rows: list[dict]) -> dict:
    d = build(rows)
    out = {"decisions": int(len(d.reward)), "skipped": d.skipped,
           "logged_next_flow": round(float(d.reward.mean()), 4) if len(d.reward) else None}
    if len(d.reward):
        out["policies"] = {name: score(d, name) for name in TARGETS}
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim", action="store_true")
    ap.add_argument("--db", default=str(DEFAULT_DB))
    a = ap.parse_args()
    rows = sim_rows() if a.sim else (load_db(Path(a.db)) if Path(a.db).exists() else [])
    r = report(rows)
    if not rows:
        r["note"] = "no Unreal samples logged yet"
    print(json.dumps(r, indent=1))
