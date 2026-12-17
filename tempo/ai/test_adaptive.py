"""Run with  python -m pytest ai  from tempo/."""
import numpy as np

from ai.adaptive import AdaptiveEngine
from ai.scoring import score_segment
from ai.sim import PLAYERS, play, run_eval

SEG = {"duration_s": 20, "direct_m": 120, "walked_m": 150, "hits": 0,
       "time_left_s": 60, "time_limit_s": 134, "end_reason": "shard"}


def test_score_range_and_flow():
    r = score_segment(SEG)
    assert 0 <= r["score"] <= 1
    assert r["in_flow"] == (0.4 <= r["score"] <= 0.8)


def test_timeout_and_hits_fail():
    assert score_segment(SEG | {"end_reason": "timeout"})["failed"]
    assert score_segment(SEG | {"hits": 3})["failed"]
    assert not score_segment(SEG | {"hits": 3})["in_flow"]


def test_moves_at_most_one_tier():
    e = AdaptiveEngine(seed=0)
    for _ in range(20):
        nxt = e.next_tier(3)
        assert abs(nxt - 3) <= 1
        e.observe(3, 0.95, False, False)


def test_safety_rail_after_two_failures():
    e = AdaptiveEngine(seed=0)
    e.observe(3, 0.2, False, True)
    e.observe(3, 0.2, False, True)
    assert e.next_tier(3) == 2


def test_timeout_forces_down():
    e = AdaptiveEngine(seed=0)
    e.observe(4, 0.1, False, True, timeout=True)
    assert e.next_tier(4) == 3


def _mean_tier_at(player: str, k: int) -> float:
    return float(np.mean([play("hybrid", PLAYERS[player], 10, s)["tiers"][k] for s in range(20)]))


def test_novice_down_expert_up_within_8_segments():
    assert _mean_tier_at("novice", 8) <= 2.5
    assert _mean_tier_at("expert", 8) >= 3.5


def test_hybrid_beats_static_and_baselines_on_average():
    r = run_eval(seed=12345)
    mean = {p: np.mean(list(r["flow_rate"][p].values())) for p in r["policies"]}
    assert mean["hybrid"] > mean["static"] + 0.2
    assert mean["hybrid"] >= max(mean["ts"], mean["elo"])


def test_belief_shape():
    assert len(AdaptiveEngine().belief()) == 5
