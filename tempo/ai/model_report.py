"""How accurate is each model? One figure, real and simulated data kept apart. Owner: P3/P4.

Recomputed here (cheap):
  - playstyle clusters: separation (silhouette) and stability (bootstrap
    adjusted Rand index) on synthetic sessions and on REAL players
    (ai/real_data.py), plus held-out label accuracy on synthetic sessions
  - off-policy evaluation: error of each estimator against simulated truth
  - engagement classifier on the SYNTHETIC Kaggle behaviour dataset
Read from saved evaluations (GPU, slow to redo):
  - GRU player model error (ai/models/player_gru_metrics.json)
  - adaptive engine flow rate (ai/models/eval_neural.json)

Run from tempo/:  python -m ai.model_report  -> ai/models/model_report.json, docs/eval/5_model_accuracy.png
"""
from __future__ import annotations

import json
import textwrap
from pathlib import Path

import numpy as np

AI = Path(__file__).resolve().parent
OUT_JSON = AI / "models" / "model_report.json"
OUT_PNG = AI.parent / "docs" / "eval" / "5_model_accuracy.png"
SIM, REAL, BASE = "#257de0", "#f47230", "#a6a6a6"   # simulated/synthetic, real players, baseline
TEXT, TEXT2 = "#191919", "#666666"


def _stability(X: np.ndarray, seed: int = 0, n_boot: int = 30) -> tuple[float, float]:
    from sklearn.cluster import KMeans
    from sklearn.metrics import adjusted_rand_score, silhouette_score
    from sklearn.preprocessing import StandardScaler
    Xs = StandardScaler().fit_transform(X)
    base = KMeans(n_clusters=3, n_init=50, random_state=seed).fit(Xs).labels_
    rng = np.random.default_rng(seed)
    aris = [adjusted_rand_score(base, KMeans(n_clusters=3, n_init=10, random_state=int(rng.integers(1e9)))
                                .fit(Xs[rng.integers(0, len(Xs), len(Xs))]).predict(Xs)) for _ in range(n_boot)]
    return float(silhouette_score(Xs, base)), float(np.mean(aris))


def compute() -> dict:
    from ai import analytics, real_data
    from ai.ope import POLICIES, report as ope_report, simulate_log
    from ai.synth import make_sessions

    cod = real_data.load_cod()
    cod = cod[cod.kills_per_game <= 3 * cod.kills_per_game.median()]
    real_sil, real_ari = _stability(real_data._real_matrix(cod))
    synth = make_sessions(len(cod), seed=7)
    syn_sil, syn_ari = _stability(np.array([analytics._to_feature_vector(s) for s in synth]))
    heldout = analytics.report()["label_accuracy_heldout"]
    analytics._scaler = analytics._kmeans = None   # back to the saved model

    o = ope_report(simulate_log(300, 30, POLICIES["tuned"], 0),
                   {"plain": POLICIES["plain"]})["policies"]["plain"]
    ope_err = {k: round(abs(o[k]["value"] - o["truth"]), 4) for k in ("ipw", "snipw", "dm", "dr")}

    gru = json.loads((AI / "models" / "player_gru_metrics.json").read_text())
    ev = json.loads((AI / "models" / "eval_neural.json").read_text())
    eng = real_data.engagement_check()
    return {
        "clusters": {"synthetic": {"silhouette": round(syn_sil, 3), "stability_ari": round(syn_ari, 3),
                                   "heldout_label_accuracy": heldout, "sessions": len(synth)},
                     "real_players": {"silhouette": round(real_sil, 3), "stability_ari": round(real_ari, 3),
                                      "players": len(cod)}},
        "gru_mae": {"unseen": gru["mae_vs_true_prob"], "unseen_baseline": gru["mae_population_baseline"],
                    "outside_range": gru["ood_widen_0.35"]["mae_vs_true_prob"],
                    "outside_range_baseline": gru["ood_widen_0.35"]["mae_population_baseline"]},
        "engine_flow_rate_unseen": ev["unseen"],
        "ope_abs_error": ope_err, "ope_truth": o["truth"],
        "engagement_synthetic": {k: eng[k] for k in ("accuracy_all_features", "accuracy_difficulty_only",
                                                     "majority_baseline", "difficulty_vs_engagement_p")},
    }


def _bars(ax, labels, values, colors, title, fmt, xmax=None, note=None):
    y = np.arange(len(labels))
    ax.barh(y, values, height=0.55, color=colors, edgecolor="white", linewidth=2)
    for yi, v in zip(y, values):
        ax.text(v + (xmax or max(values)) * 0.015, yi, fmt(v), va="center", fontsize=9, color=TEXT)
    ax.set_yticks(y, labels, fontsize=9, color=TEXT)
    ax.invert_yaxis()
    ax.set_xlim(0, (xmax or max(values)) * 1.18)
    ax.set_title(title, fontsize=10.5, color=TEXT, loc="left", fontweight="bold")
    ax.tick_params(axis="x", colors=TEXT2, labelsize=8)
    ax.tick_params(axis="y", length=0)
    ax.grid(axis="x", color="#e6e6e6", linewidth=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color("#cccccc")
    if note:
        ax.text(0, -0.16, textwrap.fill(note, 62), transform=ax.transAxes, fontsize=8, color=TEXT2, va="top")


def save_chart(r: dict, path: Path = OUT_PNG) -> Path:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch

    fig, axes = plt.subplots(2, 3, figsize=(17, 9.4))
    c = r["clusters"]
    _bars(axes[0, 0], ["Synthetic sessions", "Real players (CoD)"],
          [c["synthetic"]["silhouette"], c["real_players"]["silhouette"]], [SIM, REAL],
          "Playstyle clusters: separation", lambda v: f"{v:.2f}", 1.0,
          f"Silhouette, k=3 (higher = clearer groups). Held-out synthetic labels: "
          f"{c['synthetic']['heldout_label_accuracy'] * 100:.1f}% correct.")
    _bars(axes[0, 1], ["Synthetic sessions", "Real players (CoD)"],
          [c["synthetic"]["stability_ari"], c["real_players"]["stability_ari"]], [SIM, REAL],
          "Playstyle clusters: stability", lambda v: f"{v:.2f}", 1.0,
          "Agreement of k-means refits on resampled players (adjusted Rand, 1 = identical).")
    g = r["gru_mae"]
    _bars(axes[0, 2], ["GRU, unseen players", "Population average", "GRU, outside training range",
                       "Population average "],
          [g["unseen"], g["unseen_baseline"], g["outside_range"], g["outside_range_baseline"]],
          [SIM, BASE, SIM, BASE], "Player model: error of P(in flow)", lambda v: f"{v:.3f}", None,
          "Mean absolute error vs the true chance, lower is better. Simulated players.")
    e = r["engine_flow_rate_unseen"]
    names = {"fixed": "Fixed level 3", "plain": "Plain Thompson", "tuned": "Tuned bandit",
             "neural": "Adaptive engine", "oracle": "Oracle (upper bound)"}
    _bars(axes[1, 0], [names[k] for k in names], [e[k] * 100 for k in names],
          [BASE, SIM, SIM, SIM, BASE], "Adaptive engine: waves in flow", lambda v: f"{v:.0f}%", 100,
          "20,000 unseen simulated playstyles, 30 waves each.")
    o = r["ope_abs_error"]
    _bars(axes[1, 1], ["IPW", "Self-normalised IPW", "Direct method", "Doubly robust"],
          [o["ipw"], o["snipw"], o["dm"], o["dr"]], [SIM, SIM, SIM, SIM],
          "Off-policy evaluation: estimate error", lambda v: f"{v:.4f}", None,
          f"|estimate - truth| for a policy never run (truth {r['ope_truth']:.3f}). Simulated logs.")
    en = r["engagement_synthetic"]
    _bars(axes[1, 2], ["All features", "Game difficulty only", "Majority class"],
          [en["accuracy_all_features"] * 100, en["accuracy_difficulty_only"] * 100, en["majority_baseline"] * 100],
          [SIM, SIM, BASE], "Engagement model (synthetic Kaggle data)", lambda v: f"{v:.1f}%", 100,
          f"5-fold accuracy. Difficulty alone adds nothing (p = {en['difficulty_vs_engagement_p']}).")
    fig.legend(handles=[Patch(color=SIM, label="Simulated or synthetic data"),
                        Patch(color=REAL, label="Real players (Kaggle, Call of Duty: MW, CC0)"),
                        Patch(color=BASE, label="Baseline / reference")],
               loc="upper center", ncol=3, frameon=False, fontsize=10, bbox_to_anchor=(0.5, 0.955))
    fig.suptitle("Tempo models: how accurate are they?", fontsize=15, fontweight="bold", color=TEXT, y=0.995)
    fig.tight_layout(rect=(0, 0, 1, 0.92), h_pad=6, w_pad=3)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150, facecolor="white")
    plt.close(fig)
    return path


if __name__ == "__main__":
    res = compute()
    OUT_JSON.write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=2))
    print("saved", save_chart(res))
