"""Difficulty model for the Unreal game (ETERNALS). Owner: game side, built on P3's FlowBandit.

The Unreal game checks the player at three moments: every 45 s inside a level
("check"), on each death ("death") and at the end of a level ("level_end").
At each check it sends its level counters so far (shots, hits, damage taken,
deaths, kills, time ...). They are cumulative within the level, so this module
takes the difference from the previous sample of the same level. One such
difference is a "stretch" and one stretch is one learning sample.

Six difficulty tiers. Each tier is a whole settings vector. The game already
derives aggression, fire rate, aim spread, reaction delay, extra enemies and
ambush size from one difficulty number (BP_EternalsGI.ApplyDifficulty), and
those formulas are copied here so the vector the server returns is the vector
the game will use. Two settings are new: the hazard interval on levels 7-8 and
the share of cover pieces placed. Enemy health is never part of the vector.
Tier 1 sits at the game's floor (0.6): in ai/ue_report.py the easiest tier was
the best one for novices on every level, so the old floor of 0.7 was too high.

Flow is judged on the level, not on the stretch. A level is in flow when the
player does not die in it and loses 20-70 % of max health over it (the band of
ai/adaptive.py, or the player's own band once they have answered enough level
end questions, see set_band). A stretch is labelled by what it predicts for the
rest of the level ("segment": from the level start, or from the last respawn):
  - a death in the stretch is "too_hard"
  - otherwise the damage rate (half this stretch, half the segment so far) is
    run to the expected end of the level, using this player's level length
    (LEVEL_S to start, then LEVEL_EMA over finished levels). If the projected
    health at level end is under PROJ_DEATH, or the projected segment damage is
    above the band, it is "too_hard"; below the band, "too_easy". The band is
    scaled to the share of the level the segment covers.
  - an ambush cleared much faster than the target band (under AMBUSH_FAST_S,
    losing under 5 % health) turns an in-flow stretch into "too_easy"
  - at level_end nothing is left to project, so the label is the real outcome
The old label scaled one stretch to a whole level as if the player had full
health, and agreed with the level outcome only 51 % of the time.
Stretches shorter than MIN_STRETCH_S without a death say too little and are
not learned from (the answer is still returned).

Choosing the next tier (policy "contextual", the default): FlowEstimator gives
P(next stretch in flow) for each tier from the player's state (health, damage
so far this level, how far into the level, last outcome, deaths in a row,
per-tier history). Each tier within one step of the played tier gets a
Beta draw centred on that probability, with more weight the more the player
has played that tier (Thompson sampling), and the highest draw wins. The old
policy ("bandit", FlowBandit over tiers without player state) is kept for
comparison in ai/ue_sim.py.
Rules on top: two deaths in a row force the tier down one; the tier never goes
up right after a too-hard stretch or down right after a too-easy one (GUARD).
A one-sided CUSUM on flow misses at the played tier detects a player who
changed (fatigue, a jump in skill) and drops the per-tier history.
The game moves at most 0.12 per check inside a level but snaps to the answer
after a death and at level end, so it lands on the tier. The model still learns
about the tier nearest the difficulty the game actually played (`difficulty`)
and passes that exact difficulty to the estimator.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ai.adaptive import FLOW_HIGH, FLOW_LOW, FlowBandit, argmax_probs

TIER_DIFFICULTY = (0.60, 0.72, 0.85, 1.00, 1.20, 1.40)
TIER_NAMES = ("Recruit", "Easy", "Moderate", "Standard", "Hard", "Veteran")
START_TIER = 4           # difficulty 1.0
LEVEL_S = 240.0          # a typical level, seconds, until the player has finished one
LEVEL_EMA = 0.5          # weight of the latest level when updating a player's level length
MIN_STRETCH_S = 20.0
MIN_REMAINING = 0.15     # a level that runs past its expected length still has this share left
PROJ_DEATH = 0.05        # projected health share at level end below this counts as a death
STRETCH_WEIGHT = 0.5     # damage rate = this * stretch rate + the rest * segment rate
AMBUSH_FAST_S = 8.0      # target band to clear an ambush is about 15-60 s
AMBUSH_FAST_DMG = 0.05
DIFF_MIN, DIFF_MAX, DIFF_STEP = 0.6, 1.5, 0.12   # the game's own clamps
RESPAWN_MIN = 50.0       # the game respawns at the level's start health, at least this (BP_EternalsGM)
LEVEL_HEAL = 15.0        # the game's base repair between levels
HEAL_TARGET = 60.0       # the director tops the repair up so the next level starts at least here
HEAL_MAX = 45.0          # largest repair between levels
GUARD = True             # see UEDirector.sample; found in a PIE run where a death was followed by a harder tier
POLICY = "contextual"
CHOICE_N = 100.0         # weight of the estimator's probability in the Thompson draw, plus per-tier evidence (10: 0.91, 30: 0.95, 100: 0.98 flow, ai/ue_sim.py)
CHANGE_K, CHANGE_H = 0.1, 1.5   # CUSUM on flow misses; shift test (average player, level 5+): fatigue 0.994 with, 0.989 without
HAZARD_BASE_S = 8.0      # BP_EternalsGM HazardTimer at difficulty 1.0
COUNTERS = ("shots", "hits", "damage_taken", "deaths", "kills", "time_s", "dashes", "distance_cm",
            "cover_s", "slides", "low_health_s", "cover_destroyed", "headshots", "aim_s")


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


def rules_target(skill: float) -> float:
    """The difficulty the game's rules director aims at for a skill score (BP_EternalsGI, Lerp 0.65 1.45)."""
    return 0.65 + (1.45 - 0.65) * _clamp(skill, 0.0, 1.0)


def level_heal(health: float) -> float:
    """Repair between levels, in health points. The only healing in the game was +15 per level, while
    a level costs 20-70 % in flow, so health drifted down to the respawn floor and the flow band became
    almost impossible to hit (ai/ue_sim.py: tanks at 25-35 HP from level 5 on). Like Hamlet's supply
    adjustment (Hunicke & Chapman 2004), the repair is topped up to reach HEAL_TARGET. It is a game
    rule for every director (BP_EternalsGM.OnExitReached computes the same), mirrored here so the
    estimator knows the next level's start health."""
    return round(_clamp(HEAL_TARGET - health, LEVEL_HEAL, HEAL_MAX), 1)


def counters_reset(prev: dict | None, cur: dict) -> bool:
    """True when any counter went down: the level restarted (checkpoint reload, new attempt)."""
    if not prev:
        return False
    return any(float(cur.get(k) or 0.0) < float(prev.get(k) or 0.0) for k in COUNTERS)


def stretch_of(prev: dict | None, cur: dict) -> dict:
    """Counters for the stretch since prev. prev is the last sample of the same
    level, or None at the start of a level. If any counter went down the level
    restarted, so every counter takes its whole current value (one reset counter
    alone used to mix differences and totals in one stretch)."""
    if counters_reset(prev, cur):
        prev = None
    return {k: float(cur.get(k) or 0.0) - (float(prev.get(k) or 0.0) if prev else 0.0) for k in COUNTERS}


def judge(stretch: dict, max_health: float, ambushes: list[dict], kind: str, level_s: float = LEVEL_S, *,
          seg_damage: float | None = None, seg_time: float | None = None, elapsed: float | None = None,
          health: float | None = None, band: tuple[float, float] = (FLOW_LOW, FLOW_HIGH)) -> tuple[str, float, bool]:
    """(direction, projected damage share of the segment, enough evidence to learn from).

    stretch: this stretch's counters. Level context (all optional; without it the stretch is
    treated as a segment of its own, starting at full health):
      seg_damage  damage since the level start or the last respawn, this stretch included
      seg_time    level time when the segment started
      elapsed     level time at the end of this stretch
      health      health share now (after the stretch)
    band: the player's flow band for a whole level."""
    mh = max(max_health, 1.0)
    died = stretch["deaths"] > 0 or kind == "death"
    t = max(stretch["time_s"], 1.0)
    seg_damage = stretch["damage_taken"] if seg_damage is None else seg_damage
    elapsed = t if elapsed is None else elapsed
    seg_time = 0.0 if seg_time is None else seg_time   # default: the segment started with the level
    health = _clamp(1.0 - seg_damage / mh, 0.0, 1.0) if health is None else health
    if kind == "level_end":
        remaining = 0.0
    else:
        remaining = max(level_s - elapsed, MIN_REMAINING * level_s)
    seg_len = max(elapsed - seg_time, t)
    rate = (STRETCH_WEIGHT * stretch["damage_taken"] / max(t, MIN_STRETCH_S)
            + (1 - STRETCH_WEIGHT) * seg_damage / max(seg_len, MIN_STRETCH_S)) / mh
    projected = seg_damage / mh + rate * remaining
    share = _clamp((seg_len + remaining) / max(level_s, 1.0), 0.25, 1.0)   # share of a level the segment covers
    lo, hi = band[0] * share, band[1] * share
    ratio = round(projected / share, 3)                                   # on the whole-level scale
    if died:
        return "too_hard", ratio, True
    learn = t >= MIN_STRETCH_S or kind == "level_end"
    if health - rate * remaining < PROJ_DEATH or projected > hi:
        return "too_hard", ratio, learn
    if projected < lo:
        return "too_easy", ratio, learn
    fast = [a for a in ambushes if not a.get("died") and float(a.get("time_s", 99)) < AMBUSH_FAST_S
            and float(a.get("damage", 0)) / mh < AMBUSH_FAST_DMG]
    if fast:
        return "too_easy", ratio, learn
    return "in_flow", ratio, learn


# ------------------------------------------------------------------ flow estimate
# FlowEstimator is P(the next stretch is in flow) at a given tier, from:
#   - real outcomes at that tier (Beta counts, discounted, cut back by the change detector)
#   - the player's state: health at the start of the stretch (smooth terms and bands, because very
#     low health means a near-certain death), damage and time so far in this level, how the last
#     stretch went, deaths in a row, hit rate
# "In flow" is a band, missed from both sides, so a three-way logistic model predicts too_easy /
# in_flow / too_hard and the in_flow share is used. A calibration map (sigmoid or isotonic), fitted
# on other players, corrects what is left. ai/ue_calibrate.py fits both; without its file the estimate
# falls back to the per-tier counts. The estimate drives the tier choice (policy "contextual").
WEIGHTS_FILE = Path(__file__).resolve().parent / "models" / "ue_flow_weights.json"
EST_PRIOR_MEAN, EST_PRIOR_N, EST_DISCOUNT = 0.7, 4.0, 0.95
HEALTH_BANDS = (0.1, 0.2, 0.3, 0.5, 0.75)
FEATURES = ("bias", "tier_logit", "difficulty", "health", "low_health", "prev_ratio", "prev_easy", "prev_hard",
            "death_streak", "health_sq", "prev_ratio_sq", "health_x_ratio", "health_x_diff", "seg_dmg",
            "elapsed_frac", "prev_acc") + tuple(f"health_ge_{b}" for b in HEALTH_BANDS)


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


def calibrate(p: float, w: dict) -> float:
    """The fitted correction: "sigmoid" (Platt, a and b on the logit) or "isotonic" (a step map)."""
    if w.get("calibration") == "sigmoid":
        q = min(max(p, 1e-6), 1 - 1e-6)
        z = w["platt"][0] * math.log(q / (1 - q)) + w["platt"][1]
        return 1.0 / (1.0 + math.exp(-z))
    if "iso_x" in w:
        return _interp(p, w["iso_x"], w["iso_y"])
    return p


class FlowEstimator:
    def __init__(self) -> None:
        n = len(TIER_DIFFICULTY)
        self.a = [EST_PRIOR_MEAN * EST_PRIOR_N] * n
        self.b = [(1 - EST_PRIOR_MEAN) * EST_PRIOR_N] * n
        self.health = 1.0        # health share at the start of the next stretch
        self.prev_ratio = 0.45   # projected damage ratio of the last learned stretch (band middle before any)
        self.prev_dir = ""
        self.prev_acc = 0.4      # hit rate of the last stretch with shots
        self.death_streak = 0    # set by UEDirector: one counter for both
        self.seg_dmg = 0.0       # damage share since the level start or the last respawn
        self.elapsed_frac = 0.0  # level time so far / this player's level length
        self.cusum = 0.0
        self.changes = 0

    def tier_rate(self, tier: int) -> float:
        return self.a[tier - 1] / (self.a[tier - 1] + self.b[tier - 1])

    def evidence(self, tier: int) -> float:
        """Discounted outcomes seen at this tier."""
        return max(0.0, self.a[tier - 1] + self.b[tier - 1] - EST_PRIOR_N)

    def features(self, tier: int, difficulty: float | None = None) -> list[float]:
        """difficulty: what the game really played (it can sit between tiers); default the tier's own."""
        r = min(max(self.tier_rate(tier), 0.01), 0.99)
        d = TIER_DIFFICULTY[tier - 1] if difficulty is None else difficulty
        h, pr = self.health, min(self.prev_ratio, 2.0)
        return ([1.0, math.log(r / (1 - r)), d, h, float(h < 0.4), pr,
                 float(self.prev_dir == "too_easy"), float(self.prev_dir == "too_hard"),
                 float(min(self.death_streak, 3)), h * h, pr * pr, h * pr, h * d, min(self.seg_dmg, 1.5),
                 min(self.elapsed_frac, 1.5), self.prev_acc]
                + [float(h >= b) for b in HEALTH_BANDS])

    def predict(self, tier: int, difficulty: float | None = None) -> float:
        w = WEIGHTS
        if not w:
            return self.tier_rate(tier)
        x = self.features(tier, difficulty)
        z = [sum(a * b for a, b in zip(row, x)) for row in w["weights"]]   # one row per class
        top = max(z)
        e = [math.exp(v - top) for v in z]
        return calibrate(e[w["classes"].index("in_flow")] / sum(e), w)

    def update(self, tier: int, direction: str, ratio: float, learned: bool, p_before: float) -> None:
        if not learned:
            return
        y = float(direction == "in_flow")
        # change detection: misses well beyond what the estimate expected mean the player changed
        self.cusum = max(0.0, self.cusum + p_before - y - CHANGE_K)
        if self.cusum > CHANGE_H:
            self.a = [EST_PRIOR_MEAN * EST_PRIOR_N] * len(self.a)
            self.b = [(1 - EST_PRIOR_MEAN) * EST_PRIOR_N] * len(self.b)
            self.cusum = 0.0
            self.changes += 1
        self.a = [EST_PRIOR_MEAN * EST_PRIOR_N + (x - EST_PRIOR_MEAN * EST_PRIOR_N) * EST_DISCOUNT for x in self.a]
        self.b = [(1 - EST_PRIOR_MEAN) * EST_PRIOR_N + (x - (1 - EST_PRIOR_MEAN) * EST_PRIOR_N) * EST_DISCOUNT
                  for x in self.b]
        if y:
            self.a[tier - 1] += 1
        else:
            self.b[tier - 1] += 1
        self.prev_ratio, self.prev_dir = ratio, direction


@dataclass
class UEDirector:
    """Per-player state. The server keeps one per player; ai/ue_sim.py uses it directly."""
    seed: int | None = None
    policy: str = POLICY
    tier: int = START_TIER
    death_streak: int = 0                          # the only death counter; the estimator reads it
    samples: int = 0
    learned: int = 0
    level_s: float = LEVEL_S                       # this player's typical level length so far
    band: tuple = (FLOW_LOW, FLOW_HIGH)            # this player's flow band (set_band)
    last: dict = field(default_factory=dict)       # level -> last cumulative counters seen
    trace: list | None = None                      # set to [] to record (features, p, direction) per learned stretch
    bandit: FlowBandit = field(init=False)

    def __post_init__(self) -> None:
        self.bandit = FlowBandit(n_levels=len(TIERS), start=START_TIER, seed=self.seed, change=True)
        self.estimator = FlowEstimator()
        self.rng = np.random.default_rng(None if self.seed is None else self.seed + 1)
        self.seg_damage = 0.0      # damage since the level start or the last respawn
        self.seg_time = 0.0        # level time when the segment started
        self.level_outcomes: dict[int, dict] = {}   # level -> outcome, for the level-end question
        self.answers: list[tuple[dict, str]] = []

    def flow_belief(self) -> list[float]:
        """Calibrated P(next stretch in flow) for each tier, from the player's current state."""
        return [round(self.estimator.predict(t), 3) for t in TIERS]

    def set_band(self, band: tuple[float, float]) -> None:
        self.band = (float(band[0]), float(band[1]))

    def add_answer(self, level: int, answer: str) -> tuple[float, float]:
        """The player's own "too_easy / about_right / too_hard" for a finished level. Refits their
        flow band (ai/flow_check.fit_band: needs MIN_ANSWERS answers, shrunk toward 20-70 %)."""
        from ai import flow_check
        out = self.level_outcomes.get(level)
        if out is not None and answer in flow_check.ANSWERS:
            self.answers.append((out, answer))
            self.set_band(flow_check.fit_band(self.answers))
        return self.band

    def _choose(self, played: int) -> tuple[int, dict[int, float]]:
        """Next tier and the chance of each choice (logged for off-policy evaluation)."""
        if self.death_streak >= 2:
            t = max(1, played - 1)
            return t, {t: 1.0}
        if self.policy == "bandit":
            return (self.bandit.next_level(played, self.death_streak),
                    self.bandit.choice_probs(played, self.death_streak))
        cands = [t for t in (played - 1, played, played + 1) if t in TIERS]
        p = [self.estimator.predict(t) for t in cands]
        n = [CHOICE_N + self.estimator.evidence(t) for t in cands]
        al = [1.0 + pi * ni for pi, ni in zip(p, n)]
        be = [1.0 + (1 - pi) * ni for pi, ni in zip(p, n)]
        probs = dict(zip(cands, argmax_probs(al, be)))
        draws = [self.rng.beta(a, b) for a, b in zip(al, be)]
        return cands[int(np.argmax(draws))], probs

    def sample(self, body: dict) -> dict:
        """body: kind, level, the cumulative counters, optional difficulty (what
        the game played), max_health (default 100), health_start/health_end,
        skill (the rules director's score) and ambushes. Returns the answer for
        the game; never raises on odd values."""
        kind = body.get("kind", "check")
        level = int(body.get("level", 1))
        prev = self.last.get(level)
        if prev is None or counters_reset(prev, body):   # a new level or a restarted one: new segment
            self.seg_damage, self.seg_time = 0.0, 0.0
        stretch = stretch_of(prev, body)
        self.last = {level: {k: body.get(k, 0) for k in COUNTERS}}   # earlier levels are done
        mh = float(body.get("max_health") or 100.0)
        elapsed = float(body.get("time_s") or 0.0)
        self.seg_damage += stretch["damage_taken"]
        health_before = self.estimator.health
        if body.get("health_end") is not None:
            health_now = _clamp(float(body["health_end"]) / mh, 0.0, 1.0)
        else:
            health_now = _clamp(health_before - stretch["damage_taken"] / mh, 0.0, 1.0)
        direction, ratio, learn = judge(stretch, mh, body.get("ambushes") or [], kind, self.level_s,
                                        seg_damage=self.seg_damage, seg_time=self.seg_time,
                                        elapsed=elapsed, health=health_now, band=self.band)
        if kind == "level_end":
            self.last = {}
            self.level_outcomes[level] = {"survived": float(body.get("deaths") or 0) == 0,
                                          "damage_taken_ratio": float(body.get("damage_taken") or 0) / mh}
            if len(self.level_outcomes) > 20:
                self.level_outcomes.pop(min(self.level_outcomes))
            if elapsed >= 60.0:   # levels differ a lot in length per player; learn this player's
                self.level_s = _clamp(LEVEL_EMA * elapsed + (1 - LEVEL_EMA) * self.level_s, 90.0, 600.0)
        played_d = float(body["difficulty"]) if body.get("difficulty") else TIER_DIFFICULTY[self.tier - 1]
        played = nearest_tier(played_d)
        died = stretch["deaths"] > 0 or kind == "death"
        first = self.samples == 0
        self.samples += 1
        p_before = self.estimator.predict(played, played_d)
        feats_before = self.estimator.features(played, played_d)
        if learn:
            self.learned += 1
            self.bandit.update(played, direction == "in_flow", survived=not died,
                               damage_taken_ratio=min(ratio, 1.0))
        if self.trace is not None and learn:   # for ai/ue_calibrate.py: state before the stretch, outcome
            self.trace.append((feats_before, p_before, direction))
        self.estimator.update(played, direction, min(ratio, 2.0), learn, p_before)
        if stretch["shots"] >= 5:
            self.estimator.prev_acc = _clamp(stretch["hits"] / stretch["shots"], 0.0, 1.0)
        # state at the start of the next stretch
        if died:   # the game respawns at the health the level started with, at least RESPAWN_MIN
            hs = float(body.get("health_start") if body.get("health_start") is not None else mh)
            self.estimator.health = max(hs, RESPAWN_MIN) / mh
            self.seg_damage, self.seg_time = 0.0, elapsed
        else:
            self.estimator.health = health_now
        heal = level_heal(self.estimator.health * mh) if kind == "level_end" else 0.0
        if kind == "level_end":
            self.estimator.health = min(1.0, self.estimator.health + heal / mh)
            self.seg_damage, self.seg_time = 0.0, 0.0
            self.estimator.elapsed_frac = 0.0
        else:
            self.estimator.elapsed_frac = elapsed / self.level_s
        self.estimator.seg_dmg = self.seg_damage / mh
        if died:
            self.death_streak += 1
        elif learn:
            self.death_streak = 0
        self.estimator.death_streak = self.death_streak
        if learn or died:
            nxt, probs = self._choose(played)
        else:
            nxt, probs = self.tier, {self.tier: 1.0}
        if first and body.get("skill") is not None and not died:
            # cold start: before any evidence, start where the rules director's skill score points
            # (a saved campaign carries it over), within two tiers of what is playing now
            nxt = int(_clamp(nearest_tier(rules_target(float(body["skill"]))), played - 2, played + 2))
            probs = {nxt: 1.0}
        if GUARD and learn and not (died and self.death_streak >= 2):
            # never harder right after a too-hard stretch, never easier after a too-easy one
            cap = {"too_hard": lambda t: min(t, played), "too_easy": lambda t: max(t, played)}.get(direction)
            if cap:
                nxt = cap(nxt)
                guarded: dict[int, float] = {}
                for t, pr in probs.items():
                    guarded[cap(t)] = guarded.get(cap(t), 0.0) + pr
                probs = guarded
        if died and self.death_streak >= 2:
            self.death_streak = 0   # the forced step down used this streak up
            self.estimator.death_streak = 0
        self.tier = nxt
        return {"tier": nxt, "tier_name": TIERS[nxt]["name"], "difficulty": TIERS[nxt]["difficulty"],
                "settings": {k: v for k, v in TIERS[nxt].items() if k not in ("tier", "name")},
                "in_flow": direction == "in_flow", "direction": direction, "damage_ratio": ratio,
                "learned": learn, "played_tier": played, "policy": self.policy,
                "snap": kind in ("death", "level_end"), "level_heal": heal,
                "probs": {str(k): round(v, 3) for k, v in probs.items()},
                "belief": self.flow_belief(), "flow_chance": round(self.estimator.predict(nxt), 3),
                "bandit_belief": self.bandit.belief(), "band": list(self.band),
                "features": feats_before}   # state before this stretch at the played tier (ai/ue_calibrate.py --db)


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
        self.score = 0.45   # the last score read, what the game sends as `skill`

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
        self.score = score
        target = rules_target(score)
        self.difficulty += _clamp(target - self.difficulty, -DIFF_STEP, DIFF_STEP)
        return self.difficulty


def step_toward(current: float, target: float, snap: bool = False) -> float:
    """What the game does with ExternalDifficulty: clamp, then move at most 0.12
    (or all the way after a death and at level end, snap=True)."""
    target = _clamp(target, DIFF_MIN, DIFF_MAX)
    return target if snap else current + _clamp(target - current, -DIFF_STEP, DIFF_STEP)
