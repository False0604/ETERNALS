"""Difficulty model for the Unreal game (ETERNALS). Owner: game side, built on P3's FlowBandit.

The Unreal game checks the player at three moments: every 45 s inside a level
("check"), on each death ("death") and at the end of a level ("level_end").
At each check it sends its level counters so far (shots, hits, damage taken,
deaths, kills, time ...). They are cumulative within the level, so this module
takes the difference from the previous sample of the same level. One such
difference is a "stretch" and one stretch is one bandit sample.

Five difficulty tiers. Each tier is a whole settings vector. The game already
derives aggression, fire rate, aim spread, reaction delay, extra enemies and
ambush size from one difficulty number (BP_EternalsGI.ApplyDifficulty), and
those formulas are copied here so the vector the server returns is the vector
the game will use. Two settings are new: the hazard interval on levels 7-8 and
the share of cover pieces placed. Enemy health is never part of the vector.

Flow for a stretch:
  - a death in the stretch is "too_hard"
  - damage taken is scaled to the length of this player's own levels and
    compared with the 20-70 % band of ai/adaptive.py. The length starts at 4
    minutes (LEVEL_S) and follows the player's finished levels (LEVEL_EMA), so a
    45 s stretch that cost 20 % of health counts as 107 % for a 4-minute level.
    With a fixed 4 minutes, simulated players whose levels are much shorter or
    longer were pushed to the wrong tier (ai/ue_sim.py: flow 0.73 fixed length,
    0.76 per player)
  - an ambush cleared much faster than the target band (under AMBUSH_FAST_S,
    losing under 5 % health) turns an in-flow stretch into "too_easy"
Stretches shorter than MIN_STRETCH_S without a death say too little and are
not learned from (the answer is still returned).

Two deaths in a row force the tier down one (FlowBandit's rule). The tier can
only move one step per sample, and the game also limits the difficulty change
to 0.12 per check, so it lags the tier a little. For that reason the bandit
learns about the tier nearest the difficulty the game actually played (the
`difficulty` field it sends), not the tier the server last asked for.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

from ai.adaptive import FLOW_HIGH, FLOW_LOW, FlowBandit

TIER_DIFFICULTY = (0.70, 0.85, 1.00, 1.20, 1.40)
TIER_NAMES = ("Recruit", "Easy", "Standard", "Hard", "Veteran")
START_TIER = 3
LEVEL_S = 240.0          # a typical level, seconds; stretch damage is scaled to this
LEVEL_EMA = 0.5          # weight of the latest level when updating a player's level length
MIN_STRETCH_S = 20.0
AMBUSH_FAST_S = 8.0      # target band to clear an ambush is about 15-60 s
AMBUSH_FAST_DMG = 0.05
DIFF_MIN, DIFF_MAX, DIFF_STEP = 0.6, 1.5, 0.12   # the game's own clamps
GUARD = True             # see UEDirector.sample; found in a PIE run where a death was followed by a harder tier
HAZARD_BASE_S = 8.0      # BP_EternalsGM HazardTimer at difficulty 1.0
COUNTERS = ("shots", "hits", "damage_taken", "deaths", "kills", "time_s", "dashes", "distance_cm",
            "cover_s", "slides", "low_health_s", "cover_destroyed")


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def _round_half_up(x: float) -> int:
    return int(math.floor(x + 0.5))   # KismetMathLibrary.Round rounds halves away from zero


def settings_for(difficulty: float) -> dict:
    """The settings vector for one difficulty. The first six use the exact
    formulas of BP_EternalsGI.ApplyDifficulty; keep them in step with it."""
    d = _clamp(difficulty, DIFF_MIN, DIFF_MAX)
    return {
        "difficulty": round(d, 3),
        "aggression": round(d, 3),
        "fire_rate": round(d, 3),
        "accuracy_mul": round(1.0 / d, 3),          # >1 = wider enemy aim spread
        "reaction_delay": round(0.9 / d, 3),         # seconds before an enemy fires
        "extra_enemies": int(_clamp(math.floor((d - 0.95) * 5.0), 0, 3)),
        "ambush_size": int(_clamp(_round_half_up(d * 2.0), 1, 4)),
        "hazard_interval": round(_clamp(HAZARD_BASE_S / d, 5.0, 12.0), 2),   # levels 7-8 only
        "cover_share": round(_clamp(1.3 - 0.5 * d, 0.55, 1.0), 2),           # share of cover points used
    }


TIERS = {t: settings_for(TIER_DIFFICULTY[t - 1]) | {"tier": t, "name": TIER_NAMES[t - 1]}
         for t in range(1, len(TIER_DIFFICULTY) + 1)}


def nearest_tier(difficulty: float) -> int:
    return min(TIERS, key=lambda t: abs(TIER_DIFFICULTY[t - 1] - difficulty))


def stretch_of(prev: dict | None, cur: dict) -> dict:
    """Counters for the stretch since prev. prev is the last sample of the same
    level, or None at the start of a level. A counter that went down means the
    level restarted (checkpoint reload), so the whole current value is used."""
    out = {}
    for k in COUNTERS:
        c = float(cur.get(k) or 0.0)
        p = float(prev.get(k) or 0.0) if prev else 0.0
        out[k] = c - p if c >= p else c
    return out


def judge(stretch: dict, max_health: float, ambushes: list[dict], kind: str,
          level_s: float = LEVEL_S) -> tuple[str, float, bool]:
    """(direction, damage ratio scaled to a level of level_s seconds, enough evidence to learn from)."""
    died = stretch["deaths"] > 0 or kind == "death"
    t = max(stretch["time_s"], 1.0)
    ratio = stretch["damage_taken"] / max(max_health, 1.0) * level_s / max(t, MIN_STRETCH_S)
    if died:
        return "too_hard", round(ratio, 3), True
    learn = t >= MIN_STRETCH_S or kind == "level_end"
    if ratio > FLOW_HIGH:
        return "too_hard", round(ratio, 3), learn
    if ratio < FLOW_LOW:
        return "too_easy", round(ratio, 3), learn
    fast = [a for a in ambushes if not a.get("died") and float(a.get("time_s", 99)) < AMBUSH_FAST_S
            and float(a.get("damage", 0)) / max(max_health, 1.0) < AMBUSH_FAST_DMG]
    if fast:
        return "too_easy", round(ratio, 3), learn
    return "in_flow", round(ratio, 3), learn


# ------------------------------------------------------------------ flow estimate (what the model reports)
# The bandit's own posterior steers choices: it adds a failure to every harder tier after a too-hard
# stretch and shrinks old evidence, so its means are not probabilities (ai/ue_report.py before this
# estimator: Brier 0.195, worse than always guessing the average, 0.176).
# FlowEstimator is a separate estimate of P(the next stretch is in flow) at a given tier, from:
#   - real outcomes at that tier only (Beta counts, discounted like the bandit)
#   - the player's state: health at the start of the stretch (smooth terms and bands, because very
#     low health means a near-certain death), how the last stretch went, deaths in a row
# "In flow" is a band, missed from both sides (too hard at low health, too easy at full health), so
# a three-way logistic model predicts too_easy / in_flow / too_hard and the in_flow share is used.
# An isotonic map, fitted on other players, corrects what is left. ai/ue_calibrate.py fits both on
# simulated players; without its file the estimate falls back to the per-tier counts.
WEIGHTS_FILE = Path(__file__).resolve().parent / "models" / "ue_flow_weights.json"
EST_PRIOR_MEAN, EST_PRIOR_N, EST_DISCOUNT = 0.7, 4.0, 0.95
HEALTH_BANDS = (0.1, 0.2, 0.3, 0.5, 0.75)
FEATURES = ("bias", "tier_logit", "difficulty", "health", "low_health", "prev_ratio", "prev_easy", "prev_hard",
            "death_streak", "health_sq", "prev_ratio_sq", "health_x_ratio") + tuple(f"health_ge_{b}" for b in HEALTH_BANDS)


def _load_weights() -> dict | None:
    try:
        w = json.loads(WEIGHTS_FILE.read_text())
        return w if w.get("features") == list(FEATURES) else None
    except (OSError, ValueError):
        return None


WEIGHTS = _load_weights()


def _interp(x: float, xs: list[float], ys: list[float]) -> float:
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    for i in range(1, len(xs)):
        if x <= xs[i]:
            t = (x - xs[i - 1]) / max(xs[i] - xs[i - 1], 1e-12)
            return ys[i - 1] + t * (ys[i] - ys[i - 1])
    return ys[-1]


class FlowEstimator:
    def __init__(self) -> None:
        self.a = [EST_PRIOR_MEAN * EST_PRIOR_N] * len(TIER_DIFFICULTY)
        self.b = [(1 - EST_PRIOR_MEAN) * EST_PRIOR_N] * len(TIER_DIFFICULTY)
        self.health = 1.0        # health share at the start of the next stretch
        self.prev_ratio = 0.45   # damage ratio of the last learned stretch (band middle before any)
        self.prev_dir = ""
        self.death_streak = 0

    def tier_rate(self, tier: int) -> float:
        return self.a[tier - 1] / (self.a[tier - 1] + self.b[tier - 1])

    def features(self, tier: int) -> list[float]:
        r = min(max(self.tier_rate(tier), 0.01), 0.99)
        h, pr = self.health, min(self.prev_ratio, 2.0)
        return ([1.0, math.log(r / (1 - r)), TIER_DIFFICULTY[tier - 1], h, float(h < 0.4), pr,
                 float(self.prev_dir == "too_easy"), float(self.prev_dir == "too_hard"),
                 float(min(self.death_streak, 3)), h * h, pr * pr, h * pr]
                + [float(h >= b) for b in HEALTH_BANDS])

    def predict(self, tier: int) -> float:
        w = WEIGHTS
        if not w:
            return self.tier_rate(tier)
        x = self.features(tier)
        z = [sum(a * b for a, b in zip(row, x)) for row in w["weights"]]   # one row per class
        top = max(z)
        e = [math.exp(v - top) for v in z]
        p = e[w["classes"].index("in_flow")] / sum(e)
        return _interp(p, w["iso_x"], w["iso_y"])

    def update(self, tier: int, direction: str, ratio: float, learned: bool, died: bool) -> None:
        if learned:
            self.a = [EST_PRIOR_MEAN * EST_PRIOR_N + (x - EST_PRIOR_MEAN * EST_PRIOR_N) * EST_DISCOUNT for x in self.a]
            self.b = [(1 - EST_PRIOR_MEAN) * EST_PRIOR_N + (x - (1 - EST_PRIOR_MEAN) * EST_PRIOR_N) * EST_DISCOUNT
                      for x in self.b]
            if direction == "in_flow":
                self.a[tier - 1] += 1
            else:
                self.b[tier - 1] += 1
            self.prev_ratio, self.prev_dir = ratio, direction
        self.death_streak = self.death_streak + 1 if died else (0 if learned else self.death_streak)


@dataclass
class UEDirector:
    """Per-player state. The server keeps one per player; ai/ue_sim.py uses it directly."""
    seed: int | None = None
    tier: int = START_TIER
    death_streak: int = 0
    samples: int = 0
    learned: int = 0
    level_s: float = LEVEL_S                       # this player's typical level length so far
    last: dict = field(default_factory=dict)       # level -> last cumulative counters seen
    trace: list | None = None                      # set to [] to record (features, p, direction) per learned stretch
    bandit: FlowBandit = field(init=False)

    def __post_init__(self) -> None:
        self.bandit = FlowBandit(n_levels=len(TIERS), start=START_TIER, seed=self.seed)
        self.estimator = FlowEstimator()

    def flow_belief(self) -> list[float]:
        """Calibrated P(next stretch in flow) for each tier 1..5, from the player's current state."""
        return [round(self.estimator.predict(t), 3) for t in TIERS]

    def sample(self, body: dict) -> dict:
        """body: kind, level, the cumulative counters, optional difficulty (what
        the game played), max_health (default 100) and ambushes. Returns the
        answer for the game; never raises on odd values."""
        kind = body.get("kind", "check")
        level = int(body.get("level", 1))
        stretch = stretch_of(self.last.get(level), body)
        self.last = {level: {k: body.get(k, 0) for k in COUNTERS}}   # earlier levels are done
        direction, ratio, learn = judge(stretch, float(body.get("max_health") or 100.0),
                                        body.get("ambushes") or [], kind, self.level_s)
        if kind == "level_end":
            self.last = {}
            t = float(body.get("time_s") or 0.0)
            if t >= 60.0:   # levels differ a lot in length per player; learn this player's
                self.level_s = _clamp(LEVEL_EMA * t + (1 - LEVEL_EMA) * self.level_s, 90.0, 600.0)
        played = nearest_tier(float(body["difficulty"])) if body.get("difficulty") else self.tier
        died = direction == "too_hard" and (stretch["deaths"] > 0 or kind == "death")
        self.samples += 1
        if learn:
            self.learned += 1
            self.bandit.update(played, direction == "in_flow", survived=not died,
                               damage_taken_ratio=min(ratio, 1.0))
        if self.trace is not None and learn:   # for ai/ue_calibrate.py: state before the stretch, outcome
            self.trace.append((self.estimator.features(played), self.estimator.predict(played),
                               direction))
        self.estimator.update(played, direction, min(ratio, 2.0), learn, died)
        mh = float(body.get("max_health") or 100.0)
        if died:   # the game respawns at the health the level started with, at least 25 %
            self.estimator.health = max(float(body.get("health_start") or mh) / mh, 0.25)
        elif body.get("health_end") is not None:
            self.estimator.health = max(0.0, min(1.0, float(body["health_end"]) / mh))
        if kind == "level_end":   # +15 HP between levels
            self.estimator.health = min(1.0, self.estimator.health + 15.0 / mh)
        if died:
            self.death_streak += 1
        elif learn:
            self.death_streak = 0
        probs = self.bandit.choice_probs(played, self.death_streak)
        nxt = self.bandit.next_level(played, self.death_streak) if learn or died else self.tier
        if GUARD and learn:   # never harder right after a too-hard stretch, never easier after a too-easy one
            cap = {"too_hard": lambda t: min(t, played), "too_easy": lambda t: max(t, played)}.get(direction)
            if cap:
                nxt = cap(nxt)
                guarded: dict[int, float] = {}
                for t, pr in probs.items():
                    guarded[cap(t)] = guarded.get(cap(t), 0.0) + pr
                probs = guarded
        if died and self.death_streak >= 2:
            self.death_streak = 0   # the forced step down used this streak up
        self.tier = nxt
        return {"tier": nxt, "tier_name": TIERS[nxt]["name"], "difficulty": TIERS[nxt]["difficulty"],
                "settings": {k: v for k, v in TIERS[nxt].items() if k not in ("tier", "name")},
                "in_flow": direction == "in_flow", "direction": direction, "damage_ratio": ratio,
                "learned": learn, "played_tier": played,
                "probs": {str(k): round(v, 3) for k, v in probs.items()},
                "belief": self.flow_belief(), "flow_chance": round(self.estimator.predict(nxt), 3),
                "bandit_belief": self.bandit.belief()}


# ------------------------------------------------------------------ rules director (Python copy)

class RulesDirector:
    """Python copy of BP_EternalsGI.AnalyzePerformance + ApplyDifficulty, used as
    the baseline in ai/ue_sim.py. Counters are the level's cumulative values."""

    def __init__(self) -> None:
        self.skill = 0.45
        self.seen = 0
        self.accuracy = 0.0
        self.reaction = 1.0
        self.difficulty = 1.0

    def read(self, c: dict, final: bool) -> float:
        minutes = max(c["time_s"] / 60.0, 0.5)
        if c["shots"] > 8:
            self.accuracy = c["hits"] / c["shots"]
        acc_n = _clamp(self.accuracy / 0.6, 0.0, 1.0)
        if c.get("reactions", 0) > 0:
            self.reaction = c["avg_reaction_s"]
        react = _clamp((1.8 - self.reaction) / 1.4, 0.0, 1.0)
        surv = _clamp(1.0 - c["damage_taken"] / minutes / 160.0 - c["deaths"] * 0.2, 0.0, 1.0)
        eff = _clamp(c["kills"] / minutes / 4.0, 0.0, 1.0)
        mob = 0.5 * _clamp(c["dashes"] / minutes / 5.0, 0.0, 1.0) + 0.5 * _clamp(c["distance_cm"] / minutes / 5000.0, 0.0, 1.0)
        level_score = 0.3 * acc_n + 0.2 * react + 0.3 * surv + 0.1 * eff + 0.1 * mob
        if final:
            self.skill = level_score if self.seen == 0 else 0.6 * self.skill + 0.4 * level_score
            self.seen += 1
            score = self.skill
        else:
            score = 0.75 * self.skill + 0.25 * level_score
        target = 0.65 + (1.45 - 0.65) * _clamp(score, 0.0, 1.0)
        self.difficulty += _clamp(target - self.difficulty, -DIFF_STEP, DIFF_STEP)
        return self.difficulty


def step_toward(current: float, target: float) -> float:
    """What the game does with ExternalDifficulty: clamp, then move at most 0.12."""
    target = _clamp(target, DIFF_MIN, DIFF_MAX)
    return current + _clamp(target - current, -DIFF_STEP, DIFF_STEP)
