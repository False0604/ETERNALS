"""Policy benchmark on SIMULATED players: flow, rubber-banding and retention. Owner: P3.

All numbers produced here come from SIMULATED players, not real people.

The player is the continuous-playstyle player of ai/players.py (same trait
ranges and the same survival, damage and telemetry formulas, ported to numpy so
one wave at a time is fast), with two additions:
  - shock: half the players change suddenly at a random wave between 8 and 22,
    by 0.8..1.5 skill up or down (fatigue, a break, a click moment)
  - quitting: after each wave the player quits with probability
      0.01 + 0.06 * (too-hard waves in a row - 1) + 0.04 * (too-easy waves in a row - 1)
    (capped at 0.5). Repeated frustration costs more than repeated boredom.
    These numbers are our own assumption, not fitted to data.

Policies compared (all use the two-deaths rule except fixed):
  fixed_3, staircase (up after 2 too-easy waves, down after 1 too-hard),
  openskill (the player is rated against fixed level ratings, OpenSkill
  Plackett-Luce; too easy = player wins, in flow = draw), vw_cb (a Vowpal Wabbit
  contextual bandit shared by all players, warmed up on separate players),
  plain, tuned, neural (the live engine: tuned bandit guided by the GRU player
  model, needs torch) and tuned or neural + each optional rule in
  ai/adaptive.py: hold, change detection, pacing. The neural policy sees
  undistorted telemetry here, which flatters it a little.

Metrics per policy: in-flow rate over waves played, in-flow waves per player
(rewards keeping players playing), waves played, quit rate, level changes and
oscillations (A -> B -> A on consecutive waves) per 10 waves, and the in-flow
rate in the 8 waves after a shock.

Run from tempo/:  python -m ai.bench   -> ai/models/bench.json and docs/eval/4_bench.png
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ai.adaptive import DEATHS_TO_FORCE_DOWN, FlowBandit, flow_direction

# trait ranges of ai/players.py (copied so this module runs without torch)
TRAIT_RANGES = {
    "skill": (1.0, 5.0), "learn": (0.0, 0.06), "aggression": (0.0, 1.0), "caution": (0.0, 1.0),
    "fatigue": (0.0, 0.03), "tilt": (0.0, 0.5), "slope": (1.0, 2.0), "dmg_slope": (0.18, 0.32),
}

N_LEVELS = 5
START = 3
WAVES = 30
AI_DIR = Path(__file__).resolve().parent
OUT_JSON = AI_DIR / "models" / "bench.json"
OUT_PNG = AI_DIR.parent / "docs" / "eval" / "4_bench.png"
NOTE = "simulated players"


# ---- simulated player ------------------------------------------------------------
@dataclass
class Player:
    t: dict[str, float]
    shock_wave: int | None
    shock: float
    rng: np.random.Generator

    def skill_at(self, wave_no: int, died_last: bool) -> float:
        """ai/players.effective_skill, plus the shock."""
        w = wave_no - 1
        s = self.t["skill"] + self.t["learn"] * w - self.t["fatigue"] * max(0, w - 15)
        if self.shock_wave is not None and wave_no >= self.shock_wave:
            s += self.shock
        return s - (self.t["tilt"] if died_last else 0.0)

    def play(self, e: float, level: int) -> dict:
        """ai/players.play_wave for one player. Returns a POST /api/wave-like body."""
        t, r = self.t, self.rng
        a, c = t["aggression"], t["caution"]
        z = e - level + 0.5 + 0.3 * c - 0.2 * a
        survived = bool(r.random() < 1 / (1 + np.exp(-t["slope"] * z)))
        mu = 0.45 + t["dmg_slope"] * (level - e) - 0.08 * c + 0.05 * a
        dmg = float(np.clip(mu + (0.1 + 0.06 * a) * r.standard_normal(), 0, 1))
        gap = level - e
        acc = float(np.clip(0.10 + 0.028 * e - 0.03 * a + 0.025 * c - 0.008 * gap + 0.012 * r.standard_normal(),
                            0.02, 0.6))   # real-shooter scale, as ai/players.py
        react = float(np.clip(600 - 50 * e + 120 * c - 80 * a + 40 * r.standard_normal(), 180, 1200))
        speed = float(np.clip(120 + 90 * a - 40 * c + 10 * e + 15 * r.standard_normal(), 30, 400))
        wall = float(np.clip(0.08 + 0.25 * c - 0.04 * a + 0.03 * r.standard_normal(), 0, 1))
        return {"level": level, "survived": survived, "damage_taken_ratio": dmg if survived else 1.0,
                "shots": 100, "hits": round(acc * 100), "avg_reaction_ms": react, "distance_px": speed * 30,
                "wall_time_ratio": wall, "duration_s": 30.0}


def make_players(n: int, seed: int) -> list[Player]:
    rng = np.random.default_rng(seed)
    out = []
    for k in range(n):
        t = {name: float(rng.uniform(lo, hi)) for name, (lo, hi) in TRAIT_RANGES.items()}
        shocked = rng.random() < 0.5
        out.append(Player(t=t, shock_wave=int(rng.integers(8, 23)) if shocked else None,
                          shock=float(rng.uniform(0.8, 1.5) * rng.choice([-1, 1])),
                          rng=np.random.default_rng(seed * 1_000_003 + k)))
    return out


def quit_prob(hard_run: int, easy_run: int) -> float:
    return min(0.5, 0.01 + 0.06 * max(0, hard_run - 1) + 0.04 * max(0, easy_run - 1))


# ---- policies ----------------------------------------------------------------------
class Policy:
    """choose() gives the next level; observe() records the wave just played."""
    name = "policy"

    def reset(self, seed: int) -> None: ...
    def observe(self, level: int, survived: bool, dmg: float, flow: bool) -> None: ...
    def see_wave(self, body: dict) -> None: """Full telemetry of the wave, for policies that use it."""
    def choose(self, current: int, deaths: int, wave_no: int) -> int: raise NotImplementedError


class Fixed(Policy):
    name = "fixed_3"

    def choose(self, current, deaths, wave_no):
        return 3


class Staircase(Policy):
    name = "staircase"

    def reset(self, seed):
        self.easy = 0
        self.last = "in_flow"

    def observe(self, level, survived, dmg, flow):
        self.last = flow_direction(survived, dmg)
        self.easy = self.easy + 1 if self.last == "too_easy" else 0

    def choose(self, current, deaths, wave_no):
        if deaths >= DEATHS_TO_FORCE_DOWN or self.last == "too_hard":
            return max(1, current - 1)
        if self.easy >= 2:
            self.easy = 0
            return min(N_LEVELS, current + 1)
        return current


class Bandit(Policy):
    def __init__(self, name: str, **kw):
        self.name = name
        self.kw = kw

    def reset(self, seed):
        self.b = FlowBandit(n_levels=N_LEVELS, start=START, seed=seed, **self.kw)

    def observe(self, level, survived, dmg, flow):
        self.b.update(level, flow, survived, dmg)

    def choose(self, current, deaths, wave_no):
        return self.b.next_level(current, deaths, wave_no=wave_no)


class NeuralBandit(Bandit):
    """The live engine: tuned bandit with the GRU player model's prior (needs torch)."""

    def __init__(self, name: str, **kw):
        from ai.player_model import WEIGHTS, predict
        from ai.players import encode_wave_dict
        if not WEIGHTS.exists():
            raise ImportError("no player model weights")
        super().__init__(name, **kw)
        self.predict, self.encode = predict, encode_wave_dict

    def reset(self, seed):
        super().reset(seed)
        self.hist: list[list[float]] = []

    def see_wave(self, body):
        self.hist = (self.hist + [self.encode(body)])[-8:]

    def choose(self, current, deaths, wave_no):
        return self.b.next_level(current, deaths, self.predict(self.hist), wave_no=wave_no)


class OpenSkillPolicy(Policy):
    """The player is rated against fixed level ratings; play the closest level."""
    name = "openskill"
    SPACING = 25 / 3   # two OpenSkill beta (25/6) between neighbouring levels

    def __init__(self):
        from openskill.models import PlackettLuce
        self.model = PlackettLuce()
        self.level_mu = {lv: 25 + (lv - START) * self.SPACING for lv in range(1, N_LEVELS + 1)}

    def reset(self, seed):
        self.player = self.model.rating()

    def observe(self, level, survived, dmg, flow):
        d = flow_direction(survived, dmg)
        opp = self.model.rating(mu=self.level_mu[level], sigma=1.0)
        ranks = {"too_easy": [1, 2], "in_flow": [1, 1], "too_hard": [2, 1]}[d]
        [[self.player], _] = self.model.rate([[self.player], [opp]], ranks=ranks)

    def choose(self, current, deaths, wave_no):
        if deaths >= DEATHS_TO_FORCE_DOWN:
            return max(1, current - 1)
        cands = [lv for lv in (current - 1, current, current + 1) if 1 <= lv <= N_LEVELS]
        return min(cands, key=lambda lv: abs(self.level_mu[lv] - self.player.mu))


class VWPolicy(Policy):
    """One Vowpal Wabbit contextual bandit shared by all players (cost 0 = in flow)."""
    name = "vw_cb"

    def __init__(self, warmup_players: int = 2000, seed: int = 99):
        from vowpalwabbit import Workspace
        self.vw = Workspace(f"--cb_explore_adf --epsilon 0.05 -q sa --quiet --random_seed {seed}")
        self.rng = np.random.default_rng(seed)
        for k, p in enumerate(make_players(warmup_players, seed)):   # warm-up on separate players
            run_player(self, p, seed + k)
        # it keeps learning online during the benchmark, as it would in the live game

    def reset(self, seed):
        self.hist = [0.0, 1.0, 0.0]   # last damage, survived, too easy
        self.pending = None

    def _example(self, current, deaths, cands, chosen=None, cost=None, prob=None):
        dmg, surv, easy = self.hist
        lines = [f"shared |s dmg:{dmg:.3f} surv:{surv:.0f} easy:{easy:.0f} deaths:{deaths} cur{current}"]
        for lv in cands:
            label = f"0:{cost}:{prob} " if lv == chosen else ""
            lines.append(f"{label}|a d{lv - current} lv{lv}")
        return lines

    def observe(self, level, survived, dmg, flow):
        if self.pending:
            current, deaths, cands, prob = self.pending
            self.vw.learn(self._example(current, deaths, cands, level, 0.0 if flow else 1.0, prob))
        self.hist = [dmg, float(survived), float(flow_direction(survived, dmg) == "too_easy")]

    def choose(self, current, deaths, wave_no):
        if deaths >= DEATHS_TO_FORCE_DOWN:
            self.pending = None
            return max(1, current - 1)
        cands = [lv for lv in (current - 1, current, current + 1) if 1 <= lv <= N_LEVELS]
        pmf = np.asarray(self.vw.predict(self._example(current, deaths, cands)), dtype=float)
        pmf = pmf / pmf.sum()
        i = int(self.rng.choice(len(cands), p=pmf))
        self.pending = (current, deaths, cands, float(pmf[i]))
        return cands[i]


def default_policies() -> list[Policy]:
    pols: list[Policy] = [Fixed(), Staircase()]
    try:
        pols.append(OpenSkillPolicy())
    except ImportError:
        pass
    try:
        pols.append(VWPolicy())
    except ImportError:
        pass
    pols += [Bandit("plain", share=0.0, discount=1.0),
             Bandit("tuned"),
             Bandit("tuned+hold2", hold=2),
             Bandit("tuned+change", change=True),
             Bandit("tuned+pacing", pacing=True),
             Bandit("tuned+hold2+change", hold=2, change=True)]
    try:
        pols += [NeuralBandit("neural"), NeuralBandit("neural+hold2", hold=2),
                 NeuralBandit("neural+change", change=True), NeuralBandit("neural+pacing", pacing=True)]
    except ImportError:
        pass
    return pols


# ---- running -------------------------------------------------------------------------
def run_player(policy: Policy, p: Player, seed: int, quitting: bool = True) -> list[dict]:
    policy.reset(seed)
    level, deaths, died, hard_run, easy_run = START, 0, False, 0, 0
    log = []
    for wave_no in range(1, WAVES + 1):
        body = p.play(p.skill_at(wave_no, died), level)
        survived, dmg = body["survived"], body["damage_taken_ratio"]
        d = flow_direction(survived, dmg)
        flow = d == "in_flow"
        log.append({"wave_no": wave_no, "level": level, "flow": flow})
        policy.see_wave(body)
        policy.observe(level, survived, dmg, flow)
        died = not survived
        deaths = 0 if survived else deaths + 1
        hard_run = hard_run + 1 if d == "too_hard" else 0
        easy_run = easy_run + 1 if d == "too_easy" else 0
        if quitting and p.rng.random() < quit_prob(hard_run, easy_run):
            break
        level = policy.choose(level, deaths, wave_no + 1)
    return log


def metrics(logs: list[list[dict]], players: list[Player]) -> dict:
    waves = sum(len(lg) for lg in logs)
    flows = sum(w["flow"] for lg in logs for w in lg)
    changes = osc = 0
    for lg in logs:
        lv = [w["level"] for w in lg]
        changes += sum(a != b for a, b in zip(lv, lv[1:]))
        osc += sum(a == c != b for a, b, c in zip(lv, lv[1:], lv[2:]))
    after = [w["flow"] for lg, p in zip(logs, players) if p.shock_wave
             for w in lg if p.shock_wave <= w["wave_no"] < p.shock_wave + 8]
    return {"flow_rate": round(flows / waves, 4),
            "flow_waves_per_player": round(flows / len(logs), 2),
            "waves_played": round(waves / len(logs), 2),
            "quit_rate": round(float(np.mean([len(lg) < WAVES for lg in logs])), 4),
            "changes_per_10": round(10 * changes / waves, 2),
            "oscillations_per_10": round(10 * osc / waves, 2),
            "flow_after_shock": round(float(np.mean(after)), 4) if after else None}


def bench(n_players: int = 1000, seed: int = 0, policies: list[Policy] | None = None) -> dict:
    out = {"note": NOTE, "players": n_players, "max_waves": WAVES, "policies": {}}
    for pol in policies or default_policies():
        players = make_players(n_players, seed)   # same players and noise for every policy
        logs = [run_player(pol, p, seed * 10_000 + k) for k, p in enumerate(players)]
        out["policies"][pol.name] = metrics(logs, players)
    return out


def save_chart(res: dict, path: Path = OUT_PNG) -> Path:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    names = list(res["policies"])
    m = res["policies"]
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.8))
    panels = [("flow_rate", "Waves in flow (%)", 100, "#e4002b"),
              ("waves_played", f"Waves played (of {WAVES})", 1, "#1f77b4"),
              ("changes_per_10", "Level changes per 10 waves", 1, "#9a9a9a")]
    for ax, (key, title, scale, color) in zip(axes, panels):
        vals = [m[n][key] * scale for n in names]
        bars = ax.barh(names, vals, color=color)
        ax.bar_label(bars, fmt="%.1f", fontsize=8, padding=2)
        ax.set_title(title)
        ax.invert_yaxis()
        ax.spines[["top", "right"]].set_visible(False)
    fig.suptitle(f"Simulated players ({res['players']}): flow, retention and rubber-banding", fontweight="bold")
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


if __name__ == "__main__":
    r = bench()
    OUT_JSON.write_text(json.dumps(r, indent=1) + "\n")
    print(json.dumps(r, indent=2))
    print("saved", save_chart(r))
