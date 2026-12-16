"""Simulated-player evaluation. Owner: P3.

TODO (P3): skill s = 1.5 / 3.0 / 4.5, grows 0.03 per wave. For a wave at level d:
  p_survive = 1 / (1 + exp(-1.5 * (s - d + 0.5)))
  damage_taken_ratio = clip(0.45 + 0.25 * (d - s) + noise(0, 0.1), 0, 1)
Compare fixed level 3 vs FlowBandit over 30 waves, averaged over 20 seeds.
"""
import json
from pathlib import Path

MOCK = Path(__file__).resolve().parent.parent / "mocks" / "eval.json"


def run_eval(waves: int = 30, seed: int = 0) -> dict:
    # STUB: returns the placeholder mock until the real simulation exists.
    return json.loads(MOCK.read_text())
