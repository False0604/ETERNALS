"""Off-policy evaluation (OPE) of difficulty policies from logged waves. Owner: P3.

The server logs every difficulty decision with the chance it had of being made
(server/db.py DECISION_COLUMNS). That lets us score a different policy on the
same real play, without a new playtest: weight each logged outcome by
  w = P(target policy picks the logged level) / P(logged policy picked it).

For each target policy we replay its own bandit on each player's logged waves
(outcomes don't depend on which bandit watched them), compute its choice
probabilities at every logged decision, and report:
  ipw    inverse propensity weighting, mean(w * r)
  snipw  self-normalised IPW, sum(w * r) / sum(w): a little biased, lower variance
  dm     direct method, the reward model's prediction under the target policy
  dr     doubly robust, dm plus the weighted model error: unbiased if either the
         propensities or the reward model are right
with 90% bootstrap intervals (players resampled, since one player's waves are
correlated) and the effective sample size of the weights.

r is 1 when the wave after the decision was in flow. A logged decision is used
only if the next wave in the same session was played at the chosen level (the
Unreal plugin's offline fallback can override the server).

What this measures: the in-flow rate of the *next* wave if the target policy
had made each logged decision from the same history. A different policy would
also have changed later history, which per-decision OPE does not capture, so
treat it as a ranking of policies, not a forecast of a full session. --sim shows
how close it gets on simulated players.

Estimators follow Open Bandit Pipeline (Saito et al., arXiv 2008.07146).

Run from tempo/:
  python -m ai.ope              score the default policies on server/tempo.db
  python -m ai.ope --sim        check the estimators against simulated ground truth
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from dataclasses import dataclass
from math import erf, exp, sqrt
from pathlib import Path

import numpy as np

from ai.adaptive import FLOW_LOW, FlowBandit, is_in_flow

DEFAULT_DB = Path(__file__).resolve().parent.parent / "server" / "tempo.db"
N_LEVELS = 5
START_LEVEL = 3

# Policies to compare. prior_strength 0 ignores the neural model's prior.
POLICIES = {
    "plain": {"share": 0.0, "discount": 1.0, "prior_strength": 0.0},
    "tuned": {"share": 1.0, "discount": 0.95, "prior_strength": 0.0},
    "neural_guided": {"share": 1.0, "discount": 0.95, "prior_strength": 32.0},
    "neural_hold2": {"share": 1.0, "discount": 0.95, "prior_strength": 32.0, "hold": 2},
}
# Reward model for dm/dr: the tuned bandit's posterior mean, with the logged prior.
REWARD_MODEL = {"share": 1.0, "discount": 0.95, "prior_strength": 32.0}


def make_bandit(spec: dict) -> FlowBandit:
    return FlowBandit(n_levels=N_LEVELS, start=START_LEVEL, share=spec["share"],
                      discount=spec["discount"], prior_strength=spec["prior_strength"] or 1.0,
                      hold=spec.get("hold", 0), change=spec.get("change", False), pacing=spec.get("pacing", False))


def _uses_prior(spec: dict) -> bool:
    return spec["prior_strength"] > 0


# ---- loading ----------------------------------------------------------------
def load_log(db: Path = DEFAULT_DB) -> list[dict]:
    """Logged waves, oldest first, in the form decisions() expects."""
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    cols = {r["name"] for r in con.execute("PRAGMA table_info(waves)")}
    if "next_prob" not in cols:
        con.close()
        return []
    rows = con.execute("SELECT * FROM waves ORDER BY id").fetchall()
    con.close()
    out = []
    for r in rows:
        body = json.loads(r["body"])
        probs = json.loads(r["next_probs"]) if r["next_probs"] else None
        out.append({"player_id": r["player_id"], "session_id": r["session_id"], "wave_no": r["wave_no"],
                    "level": r["level"], "in_flow": bool(r["in_flow"]), "survived": body["survived"],
                    "damage_taken_ratio": body["damage_taken_ratio"], "next_level": r["next_level"],
                    "next_prob": r["next_prob"],
                    "next_probs": {int(k): v for k, v in probs.items()} if probs else None,
                    "prior": json.loads(r["prior"]) if r["prior"] else None,
                    "band": json.loads(r["band"]) if "band" in cols and r["band"] else None})
    return out


# ---- decisions ----------------------------------------------------------------
@dataclass
class Decisions:
    """One entry per usable logged decision."""
    player: np.ndarray        # player index, for the bootstrap
    reward: np.ndarray        # 1 if the next wave was in flow
    logged_prob: np.ndarray   # chance the logged policy had of the chosen level
    action: np.ndarray        # the chosen level
    target: dict[str, np.ndarray]   # policy -> (n, N_LEVELS) choice probabilities
    q: np.ndarray             # (n, N_LEVELS) reward-model P(in flow) per level
    truth: np.ndarray | None  # (n, N_LEVELS) true P(in flow), simulated logs only
    skipped: int              # decisions dropped (no next wave, or level overridden)
    prior_missing: int        # decisions where a prior-using policy had no logged prior


def decisions(rows: list[dict], policies: dict[str, dict] = POLICIES) -> Decisions:
    by_player: dict[str, list[dict]] = {}
    for r in rows:
        by_player.setdefault(r["player_id"], []).append(r)
    player, reward, logged, action, q, truth = [], [], [], [], [], []
    target = {name: [] for name in policies}
    skipped = prior_missing = 0
    for pi, waves in enumerate(by_player.values()):
        bandits = {name: make_bandit(spec) for name, spec in policies.items()}
        model = make_bandit(REWARD_MODEL)
        streak = 0
        for k, r in enumerate(waves):
            low = (r.get("band") or [FLOW_LOW])[0]   # the player's own band, if the server had fitted one
            for b in [*bandits.values(), model]:
                b.update(r["level"], r["in_flow"], r["survived"], r["damage_taken_ratio"], flow_low=low)
            streak = 0 if r["survived"] else streak + 1
            if r.get("next_prob") is None:
                continue
            nxt = waves[k + 1] if k + 1 < len(waves) else None
            if (nxt is None or nxt["session_id"] != r["session_id"] or nxt["wave_no"] != r["wave_no"] + 1
                    or nxt["level"] != r["next_level"]):
                skipped += 1
                continue
            prior = r.get("prior")
            for name, spec in policies.items():
                if _uses_prior(spec) and prior is None:
                    prior_missing += 1
                p = bandits[name].choice_probs(r["level"], streak, prior if _uses_prior(spec) else None,
                                               wave_no=r["wave_no"] + 1)
                row = np.zeros(N_LEVELS)
                for lv, v in p.items():
                    row[lv - 1] = v
                target[name].append(row)
            q.append(model.belief(prior))
            player.append(pi)
            reward.append(float(nxt["in_flow"]))
            logged.append(r["next_prob"])
            action.append(r["next_level"])
            if "true_flow" in r:
                truth.append(r["true_flow"])
    n = len(reward)
    return Decisions(np.array(player, dtype=int), np.array(reward), np.array(logged), np.array(action, dtype=int),
                     {k: np.array(v).reshape(n, N_LEVELS) for k, v in target.items()},
                     np.array(q).reshape(n, N_LEVELS), np.array(truth).reshape(n, N_LEVELS) if truth else None,
                     skipped, prior_missing)


# ---- estimators -----------------------------------------------------------------
def _estimates(sum_terms: dict[str, np.ndarray], counts: np.ndarray) -> dict[str, float]:
    n = counts.sum()
    return {"ipw": sum_terms["wr"].sum() / n,
            "snipw": sum_terms["wr"].sum() / max(sum_terms["w"].sum(), 1e-12),
            "dm": sum_terms["dm"].sum() / n,
            "dr": sum_terms["dr"].sum() / n}


def score(d: Decisions, policy: str, max_weight: float | None = None, n_boot: int = 300,
          seed: int = 0) -> dict:
    """Estimates for one target policy, with 90% bootstrap intervals over players."""
    n = len(d.reward)
    if n == 0:
        return {"decisions": 0}
    idx = np.arange(n)
    pi = d.target[policy]
    w = pi[idx, d.action - 1] / d.logged_prob
    if max_weight is not None:
        w = np.minimum(w, max_weight)
    q_a = d.q[idx, d.action - 1]
    dm = (pi * d.q).sum(axis=1)
    terms = {"wr": w * d.reward, "w": w, "dm": dm, "dr": dm + w * (d.reward - q_a)}

    n_players = d.player.max() + 1
    per_player = {k: np.bincount(d.player, v, n_players) for k, v in terms.items()}
    counts = np.bincount(d.player, minlength=n_players).astype(float)
    point = _estimates(per_player, counts)
    rng = np.random.default_rng(seed)
    boots = {k: [] for k in point}
    for _ in range(n_boot):
        pick = rng.integers(0, n_players, n_players)
        e = _estimates({k: v[pick] for k, v in per_player.items()}, counts[pick])
        for k in boots:
            boots[k].append(e[k])
    out = {"decisions": n, "players": int(n_players),
           "ess": round(float(w.sum() ** 2 / max((w ** 2).sum(), 1e-12)), 1),
           "max_weight": round(float(w.max()), 2)}
    for k, v in point.items():
        lo, hi = np.percentile(boots[k], [5, 95])
        out[k] = {"value": round(float(v), 4), "ci90": [round(float(lo), 4), round(float(hi), 4)]}
    if d.truth is not None:
        out["truth"] = round(float((pi * d.truth).mean(axis=0).sum()), 4)
    return out


def report(rows: list[dict], policies: dict[str, dict] = POLICIES, max_weight: float | None = None) -> dict:
    d = decisions(rows, policies)
    return {"logged_flow_rate": round(float(d.reward.mean()), 4) if len(d.reward) else None,
            "decisions": len(d.reward), "skipped": d.skipped, "prior_missing": d.prior_missing,
            "policies": {name: score(d, name, max_weight) for name in policies}}


# ---- simulated logs, to check the estimators --------------------------------------
# Same player as ai/sim.py: skill s grows 0.03 per wave,
#   p_survive = 1 / (1 + exp(-1.5 (s - d + 0.5))),  damage ~ N(0.45 + 0.25 (d - s), 0.1).
def true_flow_prob(skill: float, level: int) -> float:
    p_survive = 1.0 / (1.0 + exp(-1.5 * (skill - level + 0.5)))
    mu = 0.45 + 0.25 * (level - skill)
    phi = lambda z: 0.5 * (1 + erf(z / sqrt(2)))   # noqa: E731
    return p_survive * (phi((0.7 - mu) / 0.1) - phi((0.2 - mu) / 0.1))


def simulate_log(n_players: int = 300, waves: int = 30, behavior: dict = POLICIES["tuned"],
                 seed: int = 0) -> list[dict]:
    """Logs written exactly as server/app.py writes them, from SIMULATED players
    with skills spread evenly over 1..5. Each row also carries true_flow: the
    true P(in flow) at every level for the next wave."""
    from ai.sim import SKILL_GROWTH, play_wave
    rng = np.random.default_rng(seed)
    rows = []
    for p in range(n_players):
        skill = rng.uniform(1.0, 5.0)
        bandit = make_bandit(behavior)
        bandit.rng = np.random.default_rng(seed * 100_000 + p)
        level, streak = START_LEVEL, 0
        for wave_no in range(1, waves + 1):
            s = skill + SKILL_GROWTH * (wave_no - 1)
            survived, dmg = play_wave(s, level, rng)
            flow = is_in_flow(survived, dmg)
            bandit.update(level, flow, survived, dmg)
            streak = 0 if survived else streak + 1
            probs = bandit.choice_probs(level, streak)
            nxt = bandit.next_level(level, streak)
            s_next = skill + SKILL_GROWTH * wave_no
            rows.append({"player_id": f"sim{p}", "session_id": f"sim{p}", "wave_no": wave_no, "level": level,
                         "in_flow": flow, "survived": survived, "damage_taken_ratio": dmg,
                         "next_level": nxt, "next_prob": probs[nxt], "next_probs": probs, "prior": None,
                         "true_flow": [true_flow_prob(s_next, lv) for lv in range(1, N_LEVELS + 1)]})
            level = nxt
    return rows


def on_policy_flow_rate(spec: dict, n_players: int = 300, waves: int = 30, seed: int = 1) -> float:
    """What actually running the policy gives on the same simulated population,
    for comparison with the per-decision OPE numbers."""
    rows = simulate_log(n_players, waves, spec, seed)
    return float(np.mean([r["in_flow"] for r in rows if r["wave_no"] > 1]))


def _main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--db", type=Path, default=DEFAULT_DB)
    ap.add_argument("--sim", action="store_true", help="check the estimators on simulated logs")
    ap.add_argument("--max-weight", type=float, default=None, help="clip importance weights")
    args = ap.parse_args()
    if args.sim:
        rows = simulate_log()
        out = report(rows, {k: v for k, v in POLICIES.items() if not _uses_prior(v)}, args.max_weight)
        out["note"] = "simulated players; logged policy = tuned"
        for name in out["policies"]:
            out["policies"][name]["on_policy_flow_rate"] = round(on_policy_flow_rate(POLICIES[name]), 4)
    else:
        rows = load_log(args.db) if args.db.exists() else []
        out = report(rows, max_weight=args.max_weight)
        if not out["decisions"]:
            out["note"] = "no logged decisions yet: play some waves through the server first, or run --sim"
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    _main()
