"""Fits ai/ue_director.FlowEstimator and checks it on other players.

Simulated players (default): fit the three-way logistic model on seeds 0-39, fit the calibration map on
seeds 40-79, test on seeds 100-139. Also leave-one-type-out: fit on four player types, test on the
fifth. The estimator now chooses the tiers, so the data it is fitted on depends on it: the players
are collected with the current fit in place (on-policy) for ROUNDS rounds, starting from the
per-tier counts alone.

Real players (--db): fit on the logged `features` and `direction` of ue_samples rows (the server logs
the estimator's input before every stretch), split by player: 60 % fit, 20 % calibration, 20 % test.

Calibration map: isotonic when the calibration set has at least ISO_MIN samples, else sigmoid
(Platt). Isotonic overfits small sets (Niculescu-Mizil & Caruana, ICML 2005; scikit-learn docs).
Scores: Brier (lower is better), the same for always guessing the training average, and expected
calibration error (ECE: average gap between predicted and observed over 10 bins).

Run from tempo/:
  python -m ai.ue_calibrate            simulated players, writes ai/models/ue_flow_weights.json
  python -m ai.ue_calibrate --db       real players from server/tempo.db (writes only with --write)
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import warnings

import numpy as np
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression

from ai import ue_director, ue_sim
from ai.ue_director import FEATURES, WEIGHTS_FILE

TYPES = list(ue_sim.ARCHETYPES)
ALPHA = 0.1      # L2 strength (1/C); a trial run with alpha 3.3, 1 and 0.1 scored best at 0.1
ISO_MIN = 1000
ROUNDS = 3
FIT_SEEDS, CAL_SEEDS, TEST_SEEDS = range(40), range(40, 80), range(100, 140)


def collect(types, seeds, weights) -> tuple[np.ndarray, np.ndarray]:
    """Traces of simulated campaigns played with `weights` in place (None: per-tier counts only)."""
    saved, ue_director.WEIGHTS = ue_director.WEIGHTS, weights
    X, y = [], []
    try:
        for arch in types:
            i = TYPES.index(arch)
            for s in seeds:
                tr: list = []
                ue_sim.play_campaign(arch, "model", 1000 * i + s, trace=tr)
                X += [f for f, _, _ in tr]
                y += [d for _, _, d in tr]
    finally:
        ue_director.WEIGHTS = saved
    return np.array(X), np.array(y)


def fit(X, d, Xc, dc) -> dict:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", FutureWarning)
        m = LogisticRegression(C=1 / ALPHA, fit_intercept=False, max_iter=8000).fit(X, d)   # "bias" is a feature
    k = list(m.classes_).index("in_flow")
    pc = m.predict_proba(Xc)[:, k]
    yc = (dc == "in_flow").astype(float)
    w = {"features": list(FEATURES), "classes": [str(c) for c in m.classes_],
         "weights": [[round(float(v), 5) for v in row] for row in m.coef_]}
    if len(yc) >= ISO_MIN:
        iso = IsotonicRegression(out_of_bounds="clip", y_min=0.01, y_max=0.99).fit(pc, yc)
        w |= {"calibration": "isotonic", "iso_x": [round(float(v), 5) for v in iso.X_thresholds_],
              "iso_y": [round(float(v), 5) for v in iso.y_thresholds_]}
    else:
        q = np.clip(pc, 1e-6, 1 - 1e-6)
        z = np.log(q / (1 - q)).reshape(-1, 1)
        pl = LogisticRegression(C=1e4).fit(z, yc) if len(set(yc)) > 1 else None
        w |= {"calibration": "sigmoid",
              "platt": [round(float(pl.coef_[0][0]), 5), round(float(pl.intercept_[0]), 5)] if pl else [1.0, 0.0]}
    return w


def predict(w: dict, X: np.ndarray) -> np.ndarray:
    saved, ue_director.WEIGHTS = ue_director.WEIGHTS, w
    try:
        est = ue_director.FlowEstimator()
        out = []
        for x in X:   # run the director's own code on each stored feature row
            est.features = lambda tier, difficulty=None, x=x: list(x)
            out.append(est.predict(1))
        return np.array(out)
    finally:
        ue_director.WEIGHTS = saved


def scores(p, y, base) -> dict:
    bins = np.linspace(0, 1, 11)
    ece = sum(abs(p[m].mean() - y[m].mean()) * m.mean() for lo, hi in zip(bins[:-1], bins[1:])
              if (m := (p >= lo) & ((p < hi) if hi < 1 else (p <= hi))).any())
    return {"brier": round(float(np.mean((p - y) ** 2)), 4),
            "brier_constant": round(float(np.mean((base - y) ** 2)), 4),
            "ece": round(float(ece), 4), "n": int(len(y))}


def fit_on_policy(types, rounds: int = ROUNDS) -> dict | None:
    w = None
    for _ in range(rounds):
        X, d = collect(types, FIT_SEEDS, w)
        Xc, dc = collect(types, CAL_SEEDS, w)
        w = fit(X, d, Xc, dc)
    return w


def run() -> dict:
    w = fit_on_policy(TYPES)
    Xt, dt = collect(TYPES, TEST_SEEDS, w)
    X, d = collect(TYPES, FIT_SEEDS, w)
    w["note"] = f"fitted on simulated players (ai/ue_sim.py), on-policy, {ROUNDS} rounds"
    w["test"] = scores(predict(w, Xt), (dt == "in_flow").astype(float), float(np.mean(d == "in_flow")))
    w["leave_one_type_out"] = {}
    for held in TYPES:
        rest = [t for t in TYPES if t != held]
        # data from the full fit's policy; the model is refitted without the held-out type
        Xa, da = collect(rest, FIT_SEEDS, w)
        Xb, db = collect(rest, CAL_SEEDS, w)
        wh = fit(Xa, da, Xb, db)
        Xh, dh = collect([held], TEST_SEEDS, w)
        w["leave_one_type_out"][held] = scores(predict(wh, Xh), (dh == "in_flow").astype(float),
                                               float(np.mean(da == "in_flow")))
    return w


def load_db(path) -> tuple[list[str], np.ndarray, np.ndarray]:
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    rows = con.execute("SELECT player_id, features, direction FROM ue_samples"
                       " WHERE learned = 1 AND features IS NOT NULL ORDER BY id").fetchall()
    rows = [r for r in rows if len(json.loads(r["features"])) == len(FEATURES)]
    return ([r["player_id"] for r in rows], np.array([json.loads(r["features"]) for r in rows]),
            np.array([r["direction"] for r in rows]))


def run_db(path, seed: int = 0) -> dict:
    players, X, d = load_db(path)
    ids = sorted(set(players))
    if len(ids) < 5 or len(set(d)) < 3:
        return {"note": "not enough real data yet", "players": len(ids), "samples": int(len(d))}
    rng = np.random.default_rng(seed)
    rng.shuffle(ids)
    n = len(ids)
    part = {p: (0 if i < 0.6 * n else 1 if i < 0.8 * n else 2) for i, p in enumerate(ids)}
    k = np.array([part[p] for p in players])
    w = fit(X[k == 0], d[k == 0], X[k == 1], d[k == 1])
    w["note"] = f"fitted on real players from {path}"
    w["test"] = scores(predict(w, X[k == 2]), (d[k == 2] == "in_flow").astype(float),
                       float(np.mean(d[k == 0] == "in_flow")))
    w["players"], w["samples"] = n, int(len(d))
    return w


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", nargs="?", const=str(ue_director.Path(__file__).resolve().parent.parent / "server" / "tempo.db"))
    ap.add_argument("--write", action="store_true", help="with --db: replace the weights file")
    a = ap.parse_args()
    if a.db:
        r = run_db(a.db)
        if a.write and "weights" in r:
            WEIGHTS_FILE.write_text(json.dumps(r, indent=1))
        print(json.dumps({k: v for k, v in r.items() if k not in ("weights", "iso_x", "iso_y")}, indent=1))
    else:
        r = run()
        WEIGHTS_FILE.write_text(json.dumps(r, indent=1))
        print(json.dumps({k: r[k] for k in ("test", "leave_one_type_out")}, indent=1))
