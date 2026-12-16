"""Synthetic sessions for training the clusters. Owner: P4.

TODO (P4): 3 archetypes. aggressive = high speed, low accuracy;
cautious = high wall time, slow reaction; struggling = high damage.
Return a list of feature dicts with the same keys as analytics.session_features.
"""


def make_sessions(n: int = 300, seed: int = 0) -> list[dict]:
    raise NotImplementedError("P4: generate synthetic sessions here")
