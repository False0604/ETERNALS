"""End-to-end demo of the game's AI through the real server API:  python -m ai.demo  (from tempo/).

Three simulated players (not real users) play 30 segments each. Their telemetry is
generated from the simulator's skill model, posted to /api/segment, and the server
answers with the next tier. Prints a timeline and writes ai/demo.png.
"""
import math
import os
import random
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

import server.db as db
from ai.sim import GROWTH, true_score

db.DB_PATH = Path(tempfile.mkdtemp()) / "demo.db"
import server.app as app  # noqa: E402

SEGMENTS = 30
# skill, plus style knobs that shape the telemetry (idle share, camera sweep deg/s, sprint share, NPC talks)
PLAYERS = {
    "Novice":  {"theta": 1.5, "idle": 0.28, "yaw": 55, "sprint": 0.15, "talk": 0.25},
    "Average": {"theta": 3.0, "idle": 0.07, "yaw": 33, "sprint": 0.30, "talk": 0.45},
    "Expert":  {"theta": 4.5, "idle": 0.03, "yaw": 22, "sprint": 0.80, "talk": 0.02},
}


def telemetry(style: dict, s: float, tier: int, k: int, rng: random.Random) -> dict:
    """Turn a target performance level s into a plausible segment record."""
    s = min(max(s + rng.gauss(0, 0.06), 0.05), 0.98)
    direct = rng.uniform(70, 140)
    pace = max(s, 0.08)
    dur = 1.3 * direct / 10 / pace
    limit = 30 + 6 * [40, 32, 26, 22, 18][tier - 1]
    hits = sum(rng.random() < (1 - s) * 0.45 for _ in range(3))
    timeout = s < 0.18 and rng.random() < 0.6
    return dict(level=1 + k // 10, tier=tier, seg_no=k, duration_s=round(dur, 1), direct_m=round(direct, 1),
                walked_m=round(direct / max(s, 0.1), 1), hits=hits, idle_s=round(dur * style["idle"], 1),
                sprint_s=round(dur * style["sprint"], 1), yaw_sweep_deg=round(dur * style["yaw"]),
                npc_talks=int(rng.random() < style["talk"]), time_left_s=round(limit * s if not timeout else 0, 1),
                time_limit_s=limit, end_reason="timeout" if timeout else "shard",
                hit_positions=[{"x": rng.uniform(-80, 80), "z": rng.uniform(-80, 80)} for _ in range(hits)])


def run() -> dict:
    os.environ.setdefault("LLM_DISABLED", "0")
    c = TestClient(app.app)
    rng = random.Random(7)
    results = {}
    for name, style in PLAYERS.items():
        sess = c.post("/api/session", json={"player_name": name}).json()
        tier, trace = sess["tier"], []
        print(f"\n=== {name} (simulated, skill {style['theta']}) ===")
        print(" seg  tier  score  flow  -> next   skill  belief per tier")
        for k in range(SEGMENTS):
            theta = style["theta"] + GROWTH * k
            seg = telemetry(style, true_score(theta, tier), tier, k, rng) | {"session_id": sess["session_id"]}
            r = c.post("/api/segment", json=seg).json()
            trace.append({"tier": tier, "score": r["score"], "in_flow": r["in_flow"], "failed": r["failed"]})
            if k < 10 or k % 5 == 4:
                mark = "yes" if r["in_flow"] else ("FAIL" if r["failed"] else " no")
                print(f" {k + 1:3d}   {tier}    {r['score']:.2f}  {mark:>4}  ->  {r['next_tier']}     "
                      f"{r['skill']:.2f}   {r['belief']}")
            tier = r["next_tier"]
        pid = sess["player_id"]
        prof = c.get(f"/api/player/{pid}/profile").json()
        tips = c.get(f"/api/player/{pid}/tips").json()
        npc = c.post("/api/npc", json={"player_id": pid, "npc_id": "n1", "shard_bearing_deg": 300,
                                       "shard_dist_m": 74, "time_left_s": 25}).json()
        print(f" flow rate {prof['flow_rate']:.0%} | final tier {prof['tier']} | playstyle: {prof['cluster']}")
        print(f" tips ({tips['source']}):")
        for t in tips["tips"]:
            print(f"   - {t}")
        print(f" NPC (hint level {npc['hint_level']}, {npc['source']}): \"{npc['line']}\"")
        results[name] = {"trace": trace, "profile": prof}
    return results


def chart(results: dict, path: Path = Path(__file__).with_name("demo.png")) -> Path:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    text, text2, grid, blue = "#191919", "#666666", "#e6e6e6", "#257de0"
    fig, axes = plt.subplots(2, 3, figsize=(12, 6.5), dpi=200, gridspec_kw={"height_ratios": [1.5, 1], "hspace": 0.6})
    for j, (name, r) in enumerate(results.items()):
        a = axes[0, j]
        tiers = [t["tier"] for t in r["trace"]]
        xs = range(1, len(tiers) + 1)
        a.step(xs, tiers, where="mid", color=blue, linewidth=2)
        for x, t in zip(xs, r["trace"]):
            if t["in_flow"]:
                a.scatter(x, t["tier"], s=40, color=blue, zorder=3, edgecolor="white", linewidth=1.5)
            else:
                a.scatter(x, t["tier"], s=40, facecolor="white", edgecolor=text2 if not t["failed"] else "#ec4647",
                          linewidth=1.5, zorder=3, marker="o" if not t["failed"] else "X")
        a.set_ylim(0.5, 5.5)
        a.set_yticks([1, 2, 3, 4, 5])
        a.set_title(f"{name}: {r['profile']['cluster']}, {r['profile']['flow_rate']:.0%} in flow",
                    color=text, fontsize=11, loc="left")
        a.set_xlabel("Segment", color=text2)
        if j == 0:
            a.set_ylabel("Difficulty tier", color=text2)
        b = axes[1, j]
        b.bar(range(1, 6), r["profile"]["belief"], color=blue, width=0.6, edgecolor="white")
        b.set_ylim(0, 1)
        b.set_xticks(range(1, 6))
        b.set_xlabel("Tier", color=text2)
        if j == 0:
            b.set_ylabel("Belief: P(flow)", color=text2)
        for ax in (a, b):
            for s in ("top", "right", "left"):
                ax.spines[s].set_visible(False)
            ax.tick_params(colors=text2, length=0)
            ax.grid(axis="y", color=grid)
            ax.set_axisbelow(True)
    fig.text(0.01, 0.97, "Filled dot = segment in flow, hollow = not in flow, red X = failed. "
             "Simulated players through the real server API.", color=text2, fontsize=9)
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


if __name__ == "__main__":
    print("\nchart:", chart(run()))
