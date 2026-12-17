"""Check our signals against real players: the AGAIN dataset. Owner: P3.

AGAIN (Melhart, Liapis, Yannakakis, IEEE Transactions on Affective Computing
13(4), 2022; arXiv 2104.02643) has about 1,000 gameplay sessions from 9 games,
three of them shooters (Heist! first-person, TopDown, Shootout), logged at about
4 Hz with the players' own continuous arousal labels. It is downloaded through a
request form on https://again.institutedigitalgames.com/ (MIT licence text on
that site; check the terms there before sharing results).

What we can and cannot do with it:
  - Its published shooter features are general ones (movement, input intensity,
    activity, score, bot counts, events) plus sparse events such as
    player_death. A player-health column is not documented, so our flow label
    (health lost per 30 s wave) cannot be computed unless one turns up.
  - So this module checks the *signals* our engine and coach rely on against
    human arousal: does arousal rise in 30 s windows with deaths, more movement,
    more input? That tells us whether the telemetry we log tracks how engaged
    real players feel.
  - If a health column exists (any column with "health" in its name), it also
    builds our flow label per 30 s window and reports arousal for in-flow vs
    not-in-flow windows.

Column names are matched loosely (AGAIN prefixes them, e.g. "[general]movement",
"[control]..."), and the report lists which columns it found and which it did
not, so the mapping can be fixed once the real file is here.

Run from tempo/:  python -m ai.again path/to/clean_data.csv
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

SHOOTERS = ("heist", "topdown", "shootout", "fps", "gallery")
WINDOW_S = 30.0
SIGNALS = ("movement", "input_intensity", "activity", "score", "bot_count", "event_intensity")


def _find(cols: list[str], *needles: str, exclude: tuple[str, ...] = ()) -> str | None:
    """First column whose lower-case name contains every needle."""
    for c in cols:
        lc = c.lower()
        if all(n in lc for n in needles) and not any(x in lc for x in exclude):
            return c
    return None


def columns(df: pd.DataFrame) -> dict[str, str | None]:
    cols = list(df.columns)
    found = {
        "game": _find(cols, "game"),
        "session": _find(cols, "session") or _find(cols, "participant"),
        "time": _find(cols, "time_stamp") or _find(cols, "timestamp") or _find(cols, "time_passed"),
        "arousal": _find(cols, "arousal"),
        "death": _find(cols, "death"),
        "health": _find(cols, "health", exclude=("bot", "enemy")),
    }
    for s in SIGNALS:
        found[s] = _find(cols, s)
    return found


def shooter_rows(df: pd.DataFrame, game_col: str | None) -> pd.DataFrame:
    if game_col is None:
        return df
    g = df[game_col].astype(str).str.lower().str.replace(r"[^a-z]", "", regex=True)
    return df[g.apply(lambda x: any(s in x for s in SHOOTERS))]


def windows(df: pd.DataFrame, cols: dict) -> pd.DataFrame:
    """One row per (session, 30 s window): mean arousal, death count, mean signals,
    and health lost if a health column exists."""
    if cols["session"] is None or cols["time"] is None or cols["arousal"] is None:
        raise ValueError("need session, time and arousal columns; found " + json.dumps(cols))
    d = df.copy()
    t = d[cols["time"]].astype(float)
    if t.max() > 10_000:   # milliseconds
        t = t / 1000.0
    d["_win"] = (t // WINDOW_S).astype(int)
    agg = {cols["arousal"]: "mean"}
    for s in SIGNALS:
        if cols[s]:
            agg[cols[s]] = "mean"
    if cols["death"]:
        agg[cols["death"]] = "sum"
    g = d.groupby([cols["session"], "_win"]).agg(agg)
    out = pd.DataFrame({"arousal": g[cols["arousal"]]})
    for s in SIGNALS:
        if cols[s]:
            out[s] = g[cols[s]]
    if cols["death"]:
        out["deaths"] = g[cols["death"]]
    if cols["health"]:
        h = d.groupby([cols["session"], "_win"])[cols["health"]]
        start, low = h.first(), h.min()
        scale = max(float(d[cols["health"]].max()), 1e-9)
        out["damage_ratio"] = ((start - low) / scale).clip(0, 1)
    return out.reset_index()


def report(df: pd.DataFrame) -> dict:
    from scipy.stats import spearmanr
    cols = columns(df)
    rows = shooter_rows(df, cols["game"])
    w = windows(rows, cols)
    out = {"note": "real players (AGAIN); arousal is self-annotated",
           "columns_found": {k: v for k, v in cols.items() if v},
           "columns_missing": [k for k, v in cols.items() if not v],
           "sessions": int(w.iloc[:, 0].nunique()), "windows": len(w), "correlation_with_arousal": {}}
    # arousal traces are relative within a session, so compare within sessions
    sess = w.columns[0]
    centred = w.groupby(sess).transform(lambda x: x - x.mean())
    for name in [*SIGNALS, "deaths", "damage_ratio"]:
        if name in centred and centred[name].std() > 0:
            r = spearmanr(centred[name], centred["arousal"]).statistic
            out["correlation_with_arousal"][name] = round(float(r), 3)
    if "damage_ratio" in w and "deaths" in w:
        flow = (w["deaths"] == 0) & w["damage_ratio"].between(0.2, 0.7)
        a = centred["arousal"]
        out["arousal_in_flow_vs_not"] = {"in_flow": round(float(a[flow].mean()), 3),
                                         "not_in_flow": round(float(a[~flow].mean()), 3),
                                         "in_flow_windows": int(flow.sum())}
    return out


if __name__ == "__main__":
    if len(sys.argv) < 2 or not Path(sys.argv[1]).exists():
        print(__doc__)
        sys.exit(1)
    print(json.dumps(report(pd.read_csv(sys.argv[1])), indent=2))
