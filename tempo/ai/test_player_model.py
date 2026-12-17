"""Neural player model tests. Skipped when torch is not installed.
Run with  .venv\\Scripts\\python -m pytest ai  from tempo/."""
import math

import pytest

torch = pytest.importorskip("torch")

from ai.adaptive import FlowBandit                      # noqa: E402
from ai.player_model import WEIGHTS, predict            # noqa: E402
from ai.players import (encode_wave, encode_wave_dict, play_wave, plan_traits,  # noqa: E402
                        true_flow_prob, effective_skill)

needs_weights = pytest.mark.skipif(not WEIGHTS.exists(), reason="train with python -m ai.player_model")


def test_plan_players_are_a_special_case_of_the_simulator():
    # same formulas as ai/sim.py when the extra traits are zero
    t = plan_traits(3.0, 1)
    e = effective_skill(t, 0, torch.zeros(1, dtype=torch.bool))
    p = true_flow_prob(t, e)[0]
    for d in range(1, 6):
        surv = 1 / (1 + math.exp(-1.5 * (3.0 - d + 0.5)))
        mu, sd = 0.45 + 0.25 * (d - 3.0), 0.1
        phi = lambda x: 0.5 * (1 + math.erf(x / math.sqrt(2)))
        assert p[d - 1].item() == pytest.approx(surv * (phi((0.7 - mu) / sd) - phi((0.2 - mu) / sd)), abs=1e-5)


def test_server_encoding_matches_simulator_encoding():
    t = plan_traits(3.0, 1)
    gen = torch.Generator().manual_seed(0)
    lv = torch.tensor([4])
    out = play_wave(t, effective_skill(t, 0, torch.zeros(1, dtype=torch.bool)), lv, gen)
    sim_vec = encode_wave(lv, out)[0].tolist()
    body = {"level": 4, "survived": bool(out["survived"][0]), "damage_taken_ratio": float(out["damage"][0]),
            "shots": 1000, "hits": round(float(out["accuracy"][0]) * 1000),
            "avg_reaction_ms": float(out["reaction_ms"][0]), "distance_px": float(out["speed"][0]) * 30,
            "duration_s": 30, "wall_time_ratio": float(out["wall"][0])}
    assert encode_wave_dict(body) == pytest.approx(sim_vec, abs=1e-3)


@needs_weights
def test_predict_shape_and_range():
    p = predict([])
    assert len(p) == 5 and all(0 <= v <= 1 for v in p)


def _history(skill: float, seed: int) -> list[list[float]]:
    """Four realistic waves at level 3 from a simulated player of this skill."""
    t = plan_traits(skill, 1)
    gen = torch.Generator().manual_seed(seed)
    died = torch.zeros(1, dtype=torch.bool)
    out = []
    for w in range(4):
        o = play_wave(t, effective_skill(t, w, died), torch.tensor([3]), gen)
        out.append(encode_wave(torch.tensor([3]), o)[0].tolist())
        died = ~o["survived"]
    return out


@needs_weights
def test_model_reads_the_history():
    for seed in range(5):
        novice = predict(_history(1.5, seed))
        expert = predict(_history(4.5, seed))
        assert novice[1] > novice[3]   # novice: level 2 beats level 4
        assert expert[3] > expert[1]   # expert: level 4 beats level 2


def test_prior_shifts_belief():
    b = FlowBandit()
    assert b.belief([0.9, 0.1, 0.1, 0.1, 0.1])[0] > 0.8
    assert b.belief() == [0.5] * 5
