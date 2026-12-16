"""P3: run with  python -m pytest ai  from the repo root."""
from ai.adaptive import FlowBandit, is_in_flow


def test_flow_band():
    assert is_in_flow(True, 0.5)
    assert not is_in_flow(True, 0.1)
    assert not is_in_flow(False, 0.5)


def test_belief_shape():
    assert len(FlowBandit().belief()) == 5
