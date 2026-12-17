"""Coaching tips grounded in the player's own numbers. Owner: P4.

1. evidence(): turn the profile into a short list of facts, each with an id,
   the player's value, a reference value (typical player, or the player's own
   previous session) and how far it is off in the bad direction.
2. template_tips(): one tip per worst fact, quoting its numbers.
3. If an LLM is configured in .env (LLM_PROVIDER, its API key and LLM_MODEL),
   send ONLY the evidence JSON and ask for 3 tips under 25 words, each naming
   the evidence id it uses. Every tip is checked: the id must exist and every
   number in the text must come from the evidence (or be 1-3). Anything else,
   or any error, falls back to the templates.

"Typical" values are means over the synthetic training sessions (ai/synth.py),
not real players, until real data replaces them.
"""
from __future__ import annotations

import json
import os
import re
from typing import Callable

from dotenv import load_dotenv

load_dotenv()
PROVIDER = os.getenv("LLM_PROVIDER", "anthropic")
KEYS = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY", "gemini": "GEMINI_API_KEY"}
MAX_WORDS = 25
_typical: dict | None = None


def typical() -> dict:
    global _typical
    if _typical is None:
        from ai.analytics import population_means
        _typical = population_means()
    return _typical


def _pct(x: float) -> str:
    return f"{x * 100:.0f}%"


def evidence(features: dict, deaths: list[dict], signals: dict | None = None,
             previous: dict | None = None, flow_rate: float | None = None) -> list[dict]:
    """Facts about the player, worst first. previous: the player's features from
    their previous session, for "since last time" comparisons."""
    t, s, out = typical(), signals or {}, []

    def add(id_, text, severity, **nums):
        out.append({"id": id_, "text": text, "severity": round(float(severity), 3), **nums})

    acc = features.get("accuracy")
    if acc:
        add("accuracy", f"accuracy {_pct(acc)}, typical {_pct(t['accuracy'])}",
            (t["accuracy"] - acc) / max(t["accuracy"], 1e-6), value=acc, reference=t["accuracy"])
    rt = features.get("avg_reaction_ms")
    if rt:
        add("reaction", f"reaction time {rt:.0f} ms, typical {t['avg_reaction_ms']:.0f} ms",
            (rt - t["avg_reaction_ms"]) / max(t["avg_reaction_ms"], 1e-6), value=rt, reference=t["avg_reaction_ms"])
    wall = features.get("wall_time_ratio")
    if wall is not None and features.get("accuracy"):
        add("wall_time", f"time near walls {_pct(wall)}, typical {_pct(t['wall_time_ratio'])}",
            (wall - t["wall_time_ratio"]) / max(t["wall_time_ratio"], 1e-6), value=wall, reference=t["wall_time_ratio"])
    by_type: dict[str, int] = {}
    for d in deaths:
        by_type[d.get("enemy_type", "unknown")] = by_type.get(d.get("enemy_type", "unknown"), 0) + 1
    if deaths:
        kind, n = max(by_type.items(), key=lambda kv: kv[1])
        share = n / len(deaths)
        add("deadliest_enemy", f"{kind} enemies caused {n} of {len(deaths)} deaths ({_pct(share)})",
            share - 1 / max(len(by_type), 1) + 0.2 * (len(deaths) >= 3), value=share, count=n, total=len(deaths),
            enemy=kind)
    hot = (s.get("heatmap") or {}).get("hotspot")
    if hot and hot["deaths"] >= 2:
        add("death_hotspot", f"{hot['deaths']} deaths ({_pct(hot['share'])}) in the {hot['name']} of the map",
            hot["share"] - 1 / 12, value=hot["share"], count=hot["deaths"], area=hot["name"])
    dmg = s.get("damage_share_by_enemy") or {}
    if dmg:
        kind, share = next(iter(dmg.items()))
        add("damage_source", f"{kind} enemies dealt {_pct(share)} of the damage you took",
            share - 1 / len(dmg), value=share, enemy=kind)
    ttfd = s.get("avg_time_to_first_damage_s")
    if ttfd is not None:
        add("first_hit", f"you are first hit {ttfd:.1f} s into a wave on average", (8.0 - ttfd) / 8.0, value=ttfd)
    hs = s.get("headshot_rate")
    if hs is not None:
        add("headshots", f"headshot rate {_pct(hs)}", 0.25 - hs, value=hs)
    if previous and previous.get("accuracy") and acc:
        diff = acc - previous["accuracy"]
        add("accuracy_trend", f"accuracy {_pct(acc)} this session, {_pct(previous['accuracy'])} last session",
            -diff * 3, value=acc, reference=previous["accuracy"])
    if previous and previous.get("avg_reaction_ms") and rt:
        diff = rt - previous["avg_reaction_ms"]
        add("reaction_trend", f"reaction time {rt:.0f} ms this session, {previous['avg_reaction_ms']:.0f} ms last session",
            diff / 300, value=rt, reference=previous["avg_reaction_ms"])
    if flow_rate is not None:
        add("flow_rate", f"{_pct(flow_rate)} of waves were a good challenge", 0.0, value=flow_rate)
    return sorted(out, key=lambda e: -e["severity"])


TEMPLATES: dict[str, Callable[[dict], str]] = {
    "accuracy": lambda e: f"Accuracy is {_pct(e['value'])} against a typical {_pct(e['reference'])}. Fire short bursts and lead moving targets.",
    "reaction": lambda e: f"You react in {e['value']:.0f} ms, typical is {e['reference']:.0f} ms. Pre-aim corners where enemies appear.",
    "wall_time": lambda e: f"You spend {_pct(e['value'])} of the time near walls. Step into open ground more often to keep escape routes.",
    "deadliest_enemy": lambda e: f"{e['enemy'].capitalize()} enemies caused {e['count']} of your {e['total']} deaths. Make them your first target.",
    "death_hotspot": lambda e: f"{e['count']} deaths happened in the {e['area']} of the map. Avoid lingering there or clear it first.",
    "damage_source": lambda e: f"{e['enemy'].capitalize()} enemies dealt {_pct(e['value'])} of your damage. Break line of sight when they aim.",
    "first_hit": lambda e: f"You take the first hit {e['value']:.1f} s into a wave. Find cover before engaging.",
    "headshots": lambda e: f"Headshot rate is {_pct(e['value'])}. Aim at head height to finish enemies faster.",
    "accuracy_trend": lambda e: (f"Accuracy rose from {_pct(e['reference'])} to {_pct(e['value'])} since last session. Keep it up."
                                 if e["value"] >= e["reference"] else
                                 f"Accuracy fell from {_pct(e['reference'])} to {_pct(e['value'])} since last session. Slow down your shots."),
    "reaction_trend": lambda e: (f"Reaction time improved from {e['reference']:.0f} to {e['value']:.0f} ms since last session."
                                 if e["value"] <= e["reference"] else
                                 f"Reaction time slowed from {e['reference']:.0f} to {e['value']:.0f} ms. Take short breaks between sessions."),
}


def template_tips(features: dict, cluster: str, deaths: list[dict], ev: list[dict] | None = None) -> list[str]:
    ev = evidence(features, deaths) if ev is None else ev
    out = [TEMPLATES[e["id"]](e) for e in ev if e["id"] in TEMPLATES and e["severity"] > 0][:3]
    if len(out) < 3:
        out.append("Keep moving between waves to avoid getting trapped.")
    return out[:3]


# ---- LLM ----------------------------------------------------------------------------
def _numbers(text: str) -> list[float]:
    return [float(x) for x in re.findall(r"\d+(?:\.\d+)?", text)]


def _allowed_numbers(ev: list[dict]) -> set[float]:
    ok = {1.0, 2.0, 3.0}
    for e in ev:
        for k in ("value", "reference", "count", "total"):
            v = e.get(k)
            if isinstance(v, (int, float)):
                ok |= {round(v), round(v, 1), round(v * 100), round(v * 100, 1), round(v, 2)}
        ok |= set(_numbers(e["text"]))
    return {float(x) for x in ok}


def check_llm_tips(raw: str, ev: list[dict]) -> list[str]:
    """Parse and validate the model's answer. Raises ValueError on any problem."""
    m = re.search(r"\{.*\}", raw, re.S)
    data = json.loads(m.group(0) if m else raw)
    items = data["tips"]
    if not isinstance(items, list) or len(items) != 3:
        raise ValueError("need exactly 3 tips")
    ids, allowed, out = {e["id"] for e in ev}, _allowed_numbers(ev), []
    for it in items:
        text = str(it["tip"]).strip()
        if it.get("evidence") not in ids:
            raise ValueError(f"unknown evidence id {it.get('evidence')!r}")
        if len(text.split()) > MAX_WORDS:
            raise ValueError("tip too long")
        bad = [x for x in _numbers(text) if x not in allowed]
        if bad:
            raise ValueError(f"numbers not in the evidence: {bad}")
        out.append(text)
    return out


def prompt(ev: list[dict], cluster: str) -> str:
    facts = [{k: v for k, v in e.items() if k != "severity"} for e in ev[:6]]
    return ("You coach a player of a 3D arena shooter. Using ONLY these facts, write 3 tips, each under "
            f"{MAX_WORDS} words, each based on one fact. Quote numbers exactly as they appear in the fact text; "
            "use no other numbers. Playstyle: " + cluster + ".\nFacts: " + json.dumps(facts) +
            '\nAnswer with JSON only: {"tips": [{"tip": "...", "evidence": "<fact id>"}, ...]}')


def llm_configured() -> bool:
    return bool(os.getenv("LLM_MODEL")) and bool(os.getenv(KEYS.get(PROVIDER, ""), ""))


def call_llm(text: str) -> str:
    """Send the prompt to the provider in .env. Needs its key and LLM_MODEL."""
    model = os.getenv("LLM_MODEL")
    if not model or not os.getenv(KEYS.get(PROVIDER, "")):
        raise RuntimeError("LLM not configured")
    if PROVIDER == "anthropic":
        import anthropic
        resp = anthropic.Anthropic(timeout=15).messages.create(
            model=model, max_tokens=400, messages=[{"role": "user", "content": text}])
        return "".join(b.text for b in resp.content if b.type == "text")
    if PROVIDER == "openai":
        from openai import OpenAI
        resp = OpenAI(timeout=15).chat.completions.create(model=model, messages=[{"role": "user", "content": text}])
        return resp.choices[0].message.content or ""
    if PROVIDER == "gemini":
        from google import genai
        return genai.Client(api_key=os.getenv("GEMINI_API_KEY")).models.generate_content(
            model=model, contents=text).text or ""
    raise RuntimeError(f"unknown LLM_PROVIDER {PROVIDER!r}")


def tips(features: dict, cluster: str, deaths: list[dict], signals: dict | None = None,
         previous: dict | None = None, flow_rate: float | None = None,
         llm: Callable[[str], str] | None | str = "auto") -> dict:
    """llm: "auto" uses the provider in .env when it is configured; None forces templates."""
    if llm == "auto":
        llm = call_llm if llm_configured() else None
    ev = evidence(features, deaths, signals, previous, flow_rate)
    public = [{k: v for k, v in e.items() if k != "severity"} for e in ev]
    if llm is not None and ev:
        try:
            return {"tips": check_llm_tips(llm(prompt(ev, cluster)), ev), "source": "llm", "evidence": public}
        except Exception as exc:   # noqa: BLE001  any failure -> templates
            note = f"llm fallback: {type(exc).__name__}"
        return {"tips": template_tips(features, cluster, deaths, ev), "source": "template",
                "evidence": public, "note": note}
    return {"tips": template_tips(features, cluster, deaths, ev), "source": "template", "evidence": public}
