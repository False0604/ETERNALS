"""P3: run with  python -m pytest ai  from tempo/."""
import numpy as np

from ai.adaptive import FlowBandit, is_in_flow
from ai.sim import SKILLS, run_eval, run_player


def test_flow_band():
    assert is_in_flow(True, 0.5)
    assert is_in_flow(True, 0.2)
    assert is_in_flow(True, 0.7)
    assert not is_in_flow(True, 0.1)
    assert not is_in_flow(True, 0.9)
    assert not is_in_flow(False, 0.5)


def test_belief_shape():
    assert FlowBandit().belief() == [0.5] * 5


def test_update_moves_belief():
    b = FlowBandit()
    b.update(3, True)
    b.update(2, False)
    assert b.belief()[2] > 0.5 > b.belief()[1]


def test_too_easy_is_shared_downwards():
    b = FlowBandit(discount=1.0)
    b.update(3, False, survived=True, damage_taken_ratio=0.05)
    assert b.beta == [2.0, 2.0, 2.0, 1.0, 1.0]


def test_too_hard_is_shared_upwards():
    b = FlowBandit(discount=1.0)
    b.update(3, False, survived=False, damage_taken_ratio=0.5)
    assert b.beta == [1.0, 1.0, 2.0, 2.0, 2.0]


def test_plain_mode_shares_nothing():
    b = FlowBandit(share=0.0, discount=1.0)
    b.update(3, False, survived=True, damage_taken_ratio=0.05)
    assert b.beta == [1.0, 1.0, 2.0, 1.0, 1.0]


def test_discount_shrinks_old_evidence():
    b = FlowBandit(discount=0.5)
    b.update(3, True)
    b.update(1, True)
    assert b.alpha[2] == 1.5 and b.alpha[0] == 2.0


def test_next_level_stays_within_one():
    b = FlowBandit(seed=1)
    for current in range(1, 6):
        for _ in range(50):
            assert abs(b.next_level(current, 0) - current) <= 1
            assert 1 <= b.next_level(current, 0) <= 5


def test_two_deaths_force_down():
    b = FlowBandit(seed=0)
    for _ in range(5):
        b.update(4, True)   # bandit loves level 4, but deaths still win
    assert b.next_level(4, 2) == 3
    assert b.next_level(1, 3) == 1
    assert b.next_level(4, 1) in (3, 4, 5)


def _mean_level_at(skill, wave, seeds=20):
    return np.mean([run_player(skill, 10, s, adaptive=True)[wave - 1]["level"] for s in range(seeds)])


def test_bandit_moves_novice_down_and_expert_up_within_10_waves():
    assert _mean_level_at(SKILLS["novice"], 10) < 3
    assert _mean_level_at(SKILLS["expert"], 10) > 3


def test_run_eval_contract():
    body = run_eval()
    assert body["waves"] == 30
    assert body["players"] == ["novice", "average", "expert"]
    assert body["note"] == "simulated players"
    for key in ("static_flow_rate", "adaptive_flow_rate"):
        assert set(body[key]) == set(body["players"])
        assert all(0 <= v <= 1 for v in body[key].values())
    assert run_eval() == body   # deterministic


def test_adaptive_beats_fixed_for_novice_and_expert():
    body = run_eval()
    for p in ("novice", "expert"):
        assert body["adaptive_flow_rate"][p] > body["static_flow_rate"][p]
