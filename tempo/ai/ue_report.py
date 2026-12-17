"""Accuracy report for the Unreal difficulty model (ai/ue_director.py). SIMULATED players only.

What it measures (ai/ue_sim.py players, 10-level campaigns):
  flow        share of levels in flow (no death, 20-70 % health lost), with a 95 % interval over
              campaigns (levels inside one campaign are correlated, so campaigns are the units)
  oracle      for each player type and level, the tier whose fixed difficulty gives the most flow
              (found by playing every tier as a fixed difficulty). Tier accuracy = share of levels
              where a policy played that tier; within one = off by at most one tier.
  regret      flow the oracle tier would give minus flow the played tier gives, per level
  calibration the model's belief P(flow) at the tier it played, before each sample, against what
              the stretch turned out to be; Brier score against always guessing the average
  labels      how often the 45 s stretch label agrees with the whole level's outcome (all levels, and
              levels without a death: after a death the stretch labels describe the rest of the level)
  shift       a player whose aim and evasion drop (fatigue) or rise by 0.25 at level 5

Run:  python -m ai.ue_report   (from tempo/) writes ai/models/ue_report.json
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from ai import ue_sim
from ai.ue_director import TIER_DIFFICULTY, nearest_tier

N = 60
LEVELS = ue_sim.LEVELS
OUT = Path(__file__).resolve().parent / "models" / "ue_report.json"
POLICIES = ue_sim.POLICIES
REPORT_SEED = 200_000   # ai/ue_calibrate.py fits on seeds 1000*i + 0..139: report on players it never saw


def _level_label(lv: dict) -> str:
    if lv["deaths"] > 0 or lv["damage_ratio"] > 0.7:
        return "too_hard"
    return "too_easy" if lv["damage_ratio"] < 0.2 else "in_flow"


def _ci(x) -> list[float]:
    x = np.asarray(x, dtype=float)
    m = x.mean()
    h = 1.96 * x.std(ddof=1) / np.sqrt(len(x)) if len(x) > 1 else 0.0
    return [round(m, 3), round(m - h, 3), round(m + h, 3)]


def oracle_table() -> dict:
    """flow[arch][tier][level] for every tier played as a fixed difficulty."""
    out = {}
    for i, arch in enumerate(ue_sim.ARCHETYPES):
        out[arch] = {}
        for t, d in enumerate(TIER_DIFFICULTY, start=1):
            runs = [ue_sim.play_campaign(arch, "fixed", REPORT_SEED + 7000 + 1000 * i + s, fixed_d=d) for s in range(N)]
            out[arch][t] = [float(np.mean([r[lv]["in_flow"] for r in runs])) for lv in range(LEVELS)]
    return out


def run() -> dict:
    oracle = oracle_table()
    rep: dict = {"note": "simulated players", "campaigns_per_cell": N, "levels": LEVELS, "archetypes": {}}
    checks: list[dict] = []
    stretch_vs_level: list[tuple[str, str]] = []
    totals = {p: {"flow": [], "camp": [], "acc": [], "within1": [], "regret": [], "deaths": []} for p in POLICIES}
    for i, arch in enumerate(ue_sim.ARCHETYPES):
        best = [max(oracle[arch], key=lambda t: oracle[arch][t][lv]) for lv in range(LEVELS)]
        row = {"oracle_tier": best, "oracle_difficulty": [TIER_DIFFICULTY[t - 1] for t in best],
               "oracle_flow": round(float(np.mean([oracle[arch][best[lv]][lv] for lv in range(LEVELS)])), 3)}
        for policy in POLICIES:
            flows, camp, acc, within1, regret, deaths, traj = [], [], [], [], [], [], []
            for s in range(N):
                log = [] if policy == "model" else None
                run_ = ue_sim.play_campaign(arch, policy, REPORT_SEED + 1000 * i + s, checks=log)
                traj.append([lv["difficulty"] for lv in run_])
                camp.append(float(np.mean([lv["in_flow"] for lv in run_])))
                for lv_i, lv in enumerate(run_):
                    t = nearest_tier(lv["difficulty"])
                    flows.append(lv["in_flow"])
                    deaths.append(lv["deaths"])
                    acc.append(t == best[lv_i])
                    within1.append(abs(t - best[lv_i]) <= 1)
                    regret.append(oracle[arch][best[lv_i]][lv_i] - oracle[arch][t][lv_i])
                if log is not None:
                    checks += log
                    for lv_i, lv in enumerate(run_):
                        lab = _level_label(lv)
                        stretch_vs_level += [(c["direction"], lab, lv["deaths"] == 0) for c in log
                                             if c["level"] == lv_i + 1 and c["learned"]]
            row[policy] = {"flow": _ci(camp), "tier_accuracy": round(float(np.mean(acc)), 3),
                           "within_one_tier": round(float(np.mean(within1)), 3),
                           "regret": round(float(np.mean(regret)), 3),
                           "deaths_per_level": round(float(np.mean(deaths)), 3),
                           "difficulty_by_level": [round(float(v), 3) for v in np.mean(traj, axis=0)]}
            for k, v in (("flow", flows), ("camp", camp), ("acc", acc), ("within1", within1), ("regret", regret), ("deaths", deaths)):
                totals[policy][k] += list(map(float, v))
        rep["archetypes"][arch] = row
    rep["overall"] = {p: {"flow": _ci(v["camp"]), "tier_accuracy": round(np.mean(v["acc"]), 3),
                          "within_one_tier": round(np.mean(v["within1"]), 3),
                          "regret": round(np.mean(v["regret"]), 3),
                          "deaths_per_level": round(np.mean(v["deaths"]), 3)} for p, v in totals.items()}

    # calibration of the model's belief on the stretches it learned from
    learned = [c for c in checks if c["learned"]]
    p = np.array([c["p_flow"] for c in learned])
    y = np.array([c["direction"] == "in_flow" for c in learned], dtype=float)
    bins = np.linspace(0, 1, 11)
    cal = []
    for lo, hi in zip(bins[:-1], bins[1:]):
        m = (p >= lo) & (p < hi if hi < 1 else p <= hi)
        if m.sum() >= 30:
            cal.append({"bin": [round(lo, 1), round(hi, 1)], "predicted": round(float(p[m].mean()), 3),
                        "observed": round(float(y[m].mean()), 3), "n": int(m.sum())})
    rep["calibration"] = {"bins": cal, "brier": round(float(np.mean((p - y) ** 2)), 4),
                          "brier_constant": round(float(np.mean((y.mean() - y) ** 2)), 4),
                          "samples": int(len(y))}

    # stretch label vs whole-level outcome
    labs = ("too_easy", "in_flow", "too_hard")
    conf = {a: {b: 0 for b in labs} for a in labs}
    for st, lv, _ in stretch_vs_level:
        conf[lv][st] += 1
    agree = sum(conf[x][x] for x in labs) / max(1, len(stretch_vs_level))
    clean = [(st, lv) for st, lv, ok in stretch_vs_level if ok]
    rep["labels"] = {"agreement": round(agree, 3),
                     "agreement_levels_without_death": round(sum(a == b for a, b in clean) / max(1, len(clean)), 3),
                     "confusion_level_by_stretch": conf}

    # skill shift at level 5
    rep["shift"] = {}
    for name, delta in (("fatigue", -0.25), ("jump", 0.25)):
        rep["shift"][name] = {}
        for policy in POLICIES:
            runs = [ue_sim.play_campaign("average", policy, REPORT_SEED + 90_000 + s, shift=(5, delta)) for s in range(N)]
            rep["shift"][name][policy] = {
                "flow_by_level": [round(float(np.mean([r[lv]["in_flow"] for r in runs])), 3) for lv in range(LEVELS)],
                "difficulty_by_level": [round(float(np.mean([r[lv]["difficulty"] for r in runs])), 3) for lv in range(LEVELS)]}
    return rep


if __name__ == "__main__":
    r = run()
    OUT.write_text(json.dumps(r, indent=1))
    print(json.dumps({"overall": r["overall"], "calibration": {k: v for k, v in r["calibration"].items() if k != "bins"},
                      "labels": {k: v for k, v in r["labels"].items() if k.startswith("agreement")}}, indent=1))
