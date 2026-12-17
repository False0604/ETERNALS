"""Fits ai/ue_director.FlowEstimator on SIMULATED players and checks it on others.

Three sets of players: fit the three-way logistic model on seeds 0-39, fit the isotonic correction
on seeds 40-79, test on seeds 100-139. Also leave-one-type-out: fit on four player types, test on
the fifth. Scores: Brier (lower is better), the same for always guessing the training average, and
expected calibration error (ECE: average gap between predicted and observed over 10 bins).

Run:  python -m ai.ue_calibrate   (from tempo/) writes ai/models/ue_flow_weights.json
"""
from __future__ import annotations

import json
import warnings

import numpy as np
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression

from ai import ue_director, ue_sim
from ai.ue_director import FEATURES, WEIGHTS_FILE

TYPES = list(ue_sim.ARCHETYPES)
ALPHA = 0.1   # L2 strength (1/C); a trial run with alpha 3.3, 1 and 0.1 scored best at 0.1


def collect(types, seeds) -> tuple[np.ndarray, np.ndarray]:
    saved, ue_director.WEIGHTS = ue_director.WEIGHTS, None   # features only, no fitted model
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
    iso = IsotonicRegression(out_of_bounds="clip", y_min=0.01, y_max=0.99).fit(
        m.predict_proba(Xc)[:, k], (dc == "in_flow").astype(float))
    return {"features": list(FEATURES), "classes": [str(c) for c in m.classes_],
            "weights": [[round(float(w), 5) for w in row] for row in m.coef_],
            "iso_x": [round(float(v), 5) for v in iso.X_thresholds_],
            "iso_y": [round(float(v), 5) for v in iso.y_thresholds_]}


def predict(w: dict, X: np.ndarray) -> np.ndarray:
    saved, ue_director.WEIGHTS = ue_director.WEIGHTS, w
    try:
        est = ue_director.FlowEstimator()
        out = []
        for x in X:   # run the director's own code on each stored feature row
            est.features = lambda tier, x=x: list(x)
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


def run() -> dict:
    X, d = collect(TYPES, range(40))
    Xc, dc = collect(TYPES, range(40, 80))
    Xt, dt = collect(TYPES, range(100, 140))
    base = float(np.mean(d == "in_flow"))
    w = fit(X, d, Xc, dc)
    w["note"] = "fitted on simulated players (ai/ue_sim.py)"
    w["test"] = scores(predict(w, Xt), (dt == "in_flow").astype(float), base)
    w["leave_one_type_out"] = {}
    for held in TYPES:
        rest = [t for t in TYPES if t != held]
        Xa, da = collect(rest, range(40))
        Xb, db = collect(rest, range(40, 80))
        Xh, dh = collect([held], range(100, 140))
        wh = fit(Xa, da, Xb, db)
        w["leave_one_type_out"][held] = scores(predict(wh, Xh), (dh == "in_flow").astype(float),
                                               float(np.mean(da == "in_flow")))
    return w


if __name__ == "__main__":
    r = run()
    WEIGHTS_FILE.write_text(json.dumps(r, indent=1))
    print(json.dumps({k: r[k] for k in ("test", "leave_one_type_out")}, indent=1))
