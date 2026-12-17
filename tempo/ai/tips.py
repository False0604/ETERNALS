"""LLM and rule-based coaching tips for Tempo (P4), grounded in the player's own numbers.

1. evidence(): rules turn the profile into facts, each with an id, the
   player's value, a reference value (typical player, or the player's own
   previous session) and how far it is off in the bad direction. Sorted worst
   first, so the first fact is the weakest stat.
2. The LLM (if an API key is set in .env) gets ONLY the stats JSON (features,
   playstyle, death summary and the facts) and writes 3 tips under 20 words.
   Every tip is checked: no number may appear that is not in the facts. Any
   failure or error falls back to the templates.
3. Template tips: one per worst fact, quoting its numbers, then playstyle tips
   and general tips to make 3.

Provider: LLM_PROVIDER in .env if its key is set, otherwise the first key
found (GEMINI_API_KEY / GOOGLE_API_KEY, OPENAI_API_KEY, ANTHROPIC_API_KEY).
LLM_MODEL overrides the provider's default model.

"Typical" accuracy and headshot rate are REAL medians (Call of Duty: MW
leaderboard players, ai/real_data.py); the other typical values are means over
synthetic sessions (ai/synth.py) until real game data replaces them.
"""
from __future__ import annotations

from collections import Counter
import json
import os
import re
from typing import Callable

from dotenv import load_dotenv

load_dotenv()
MAX_WORDS = 20
KEYS = {"gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY"), "openai": ("OPENAI_API_KEY",),
        "anthropic": ("ANTHROPIC_API_KEY",)}
DEFAULT_MODELS = {"gemini": "gemini-2.5-flash", "openai": "gpt-4o-mini", "anthropic": "claude-3-5-haiku-latest"}
_typical: dict | None = None


def typical() -> dict:
    global _typical
    if _typical is None:
        from ai.analytics import population_means
        _typical = population_means()
    return _typical


def _pct(x: float) -> str:
    return f"{x * 100:.0f}%"


def _summarize_deaths(deaths: list[dict]) -> dict:
    """Summarize death count and most frequent killer enemy type."""
    if not deaths:
        return {"count": 0, "top_enemy_type": None}
    counts = Counter(str(d.get("enemy_type", "unknown")) for d in deaths)
    top_type, _ = counts.most_common(1)[0]
    return {"count": len(deaths), "top_enemy_type": top_type}


# ---- rules: facts about the player --------------------------------------------------------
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
    dpm = features.get("dmg_per_min")
    if dpm:
        add("damage_taken", f"damage taken {dpm:.2f} health per minute, typical {t['dmg_per_min']:.2f}",
            (dpm - t["dmg_per_min"]) / max(t["dmg_per_min"], 1e-6), value=dpm, reference=t["dmg_per_min"])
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
    if hs is not None and t.get("headshot_rate"):
        th = t["headshot_rate"]
        add("headshots", f"headshot rate {_pct(hs)}, typical {_pct(th)}", (th - hs) / th, value=hs, reference=th)
    elif hs is not None:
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


# ---- templates ---------------------------------------------------------------------------
TEMPLATES: dict[str, Callable[[dict], str]] = {
    "accuracy": lambda e: f"Accuracy is {_pct(e['value'])} against a typical {_pct(e['reference'])}. Fire short bursts and lead targets.",
    "reaction": lambda e: f"You react in {e['value']:.0f} ms, typical is {e['reference']:.0f} ms. Pre-aim where enemies appear.",
    "wall_time": lambda e: f"You spend {_pct(e['value'])} of the time near walls, leaving no escape. Stay central.",
    "damage_taken": lambda e: "You take heavy damage per minute. Prioritise dodging over chasing hits.",
    "deadliest_enemy": lambda e: f"{e['enemy'].capitalize()} enemies caused {e['count']} of your {e['total']} deaths. Make them your first target.",
    "death_hotspot": lambda e: f"{e['count']} deaths happened in the {e['area']} of the map. Clear it first or avoid it.",
    "damage_source": lambda e: f"{e['enemy'].capitalize()} enemies dealt {_pct(e['value'])} of your damage. Break line of sight when they aim.",
    "first_hit": lambda e: f"You take the first hit {e['value']:.1f} s into a wave. Find cover before engaging.",
    "headshots": lambda e: (f"Headshot rate is {_pct(e['value'])}, typical is {_pct(e['reference'])}. Aim at head height."
                            if e.get("reference") else
                            f"Headshot rate is {_pct(e['value'])}. Aim at head height to finish enemies faster."),
    "accuracy_trend": lambda e: (f"Accuracy rose from {_pct(e['reference'])} to {_pct(e['value'])} since last session. Keep it up."
                                 if e["value"] >= e["reference"] else
                                 f"Accuracy fell from {_pct(e['reference'])} to {_pct(e['value'])} since last session. Slow your shots."),
    "reaction_trend": lambda e: (f"Reaction time improved from {e['reference']:.0f} to {e['value']:.0f} ms since last session."
                                 if e["value"] <= e["reference"] else
                                 f"Reaction time slowed from {e['reference']:.0f} to {e['value']:.0f} ms. Take short breaks."),
}
CLUSTER_TIPS = {
    "Aggressive": "Your high pace hurts aim. Slow slightly before firing to land more shots.",
    "Cautious": "Stepping toward center gives you more room to kite incoming waves.",
    "Struggling": "Focus on surviving each wave first; steady dodging keeps you in flow.",
}
GENERAL_TIPS = [
    "Use the center of the arena to kite enemies in wide circles.",
    "Grab health pickups early when your health drops below half.",
    "Track shooter projectiles first and clear ranged enemies quickly.",
]


def template_tips(features: dict, cluster: str, deaths: list[dict], ev: list[dict] | None = None) -> list[str]:
    ev = evidence(features, deaths) if ev is None else ev
    out = [TEMPLATES[e["id"]](e) for e in ev if e["id"] in TEMPLATES and e["severity"] > 0]
    if cluster in CLUSTER_TIPS:
        out.append(CLUSTER_TIPS[cluster])
    out += [t for t in GENERAL_TIPS if t not in out]
    return out[:3]


def _template_tips(features: dict, cluster: str, deaths: list[dict]) -> list[str]:
    """Kept for callers of the original P4 interface."""
    return template_tips(features, cluster, deaths)


# ---- LLM ----------------------------------------------------------------------------------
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


def _extract_tips_list(raw_text: str) -> list:
    """Parse 3 tips from an LLM response: a JSON list, or {"tips": [...]}; items
    may be strings or {"tip": ..., "evidence": id}."""
    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(.*?)\s*```", cleaned, re.DOTALL)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    data = json.loads(cleaned)
    if isinstance(data, dict) and "tips" in data:
        data = data["tips"]
    if not isinstance(data, list) or len(data) < 3:
        raise ValueError("LLM response did not contain 3 tips.")
    return data[:3]


def validate_tips(items: list, ev: list[dict]) -> list[str]:
    """Check each tip: not empty, at most MAX_WORDS words, only numbers from the
    evidence, and a real evidence id if one is named. Raises ValueError."""
    if len(items) != 3:
        raise ValueError("need exactly 3 tips")
    ids, allowed, out = {e["id"] for e in ev}, _allowed_numbers(ev), []
    for it in items:
        text = str(it.get("tip", "") if isinstance(it, dict) else it).strip()
        if not text:
            raise ValueError("empty tip")
        if isinstance(it, dict) and it.get("evidence") is not None and it["evidence"] not in ids:
            raise ValueError(f"unknown evidence id {it['evidence']!r}")
        if len(text.split()) > MAX_WORDS:
            raise ValueError("tip too long")
        bad = [x for x in _numbers(text) if x not in allowed]
        if bad:
            raise ValueError(f"numbers not in the evidence: {bad}")
        out.append(text)
    return out


def check_llm_tips(raw: str, ev: list[dict]) -> list[str]:
    return validate_tips(_extract_tips_list(raw), ev)


def _provider() -> str | None:
    """LLM_PROVIDER if its key is set, else the first provider with a key."""
    chosen = os.getenv("LLM_PROVIDER", "").strip().lower()
    order = ([chosen] if chosen in KEYS else []) + [p for p in KEYS if p != chosen]
    for p in order:
        if any(os.getenv(k) for k in KEYS[p]):
            return p
    return None


def _has_llm_key() -> bool:
    """Check whether any supported LLM API key is configured."""
    return _provider() is not None


def _prompt(stats_payload: dict) -> str:
    return ("You are a concise 3D shooter coach. Based ONLY on this player stats JSON, return a JSON array "
            f"of exactly 3 actionable coaching tips, each under {MAX_WORDS} words. Base each tip on one of the "
            "facts; quote numbers exactly as they appear in the facts and use no other numbers.\n\n"
            + json.dumps(stats_payload))


def _call_llm(stats_payload: dict) -> list:
    """Call the configured LLM with only the stats JSON; returns the parsed tips."""
    provider = _provider()
    if provider is None:
        raise RuntimeError("No LLM API key configured.")
    model = os.getenv("LLM_MODEL") or DEFAULT_MODELS[provider]
    prompt = _prompt(stats_payload)
    if provider == "gemini":
        from google import genai  # type: ignore
        key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        text = genai.Client(api_key=key).models.generate_content(model=model, contents=prompt).text or ""
    elif provider == "openai":
        from openai import OpenAI  # type: ignore
        resp = OpenAI(api_key=os.getenv("OPENAI_API_KEY"), timeout=15).chat.completions.create(
            model=model, messages=[{"role": "user", "content": prompt}], temperature=0.4)
        text = resp.choices[0].message.content or ""
    else:
        import anthropic  # type: ignore
        resp = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"), timeout=15).messages.create(
            model=model, max_tokens=300, messages=[{"role": "user", "content": prompt}])
        text = "".join(b.text for b in resp.content if hasattr(b, "text"))
    return _extract_tips_list(text)


def tips(features: dict, cluster: str, deaths: list[dict], signals: dict | None = None,
         previous: dict | None = None, flow_rate: float | None = None,
         llm: Callable[[str], str] | None | str = "auto") -> dict:
    """Return 3 coaching tips: the LLM when a key is configured and its tips pass
    the checks, the templates otherwise.

    llm: "auto" uses the configured provider; None forces templates; a function
    taking the prompt and returning raw text is used instead (tests)."""
    ev = evidence(features, deaths, signals, previous, flow_rate)
    public = [{k: v for k, v in e.items() if k != "severity"} for e in ev]
    templates = {"tips": template_tips(features, cluster, deaths, ev), "source": "template", "evidence": public}
    stats_payload = {"features": features, "cluster": cluster, "deaths": _summarize_deaths(deaths),
                     "facts": [{k: v for k, v in e.items() if k != "severity"} for e in ev[:6]]}
    try:
        if callable(llm):
            out = check_llm_tips(llm(_prompt(stats_payload)), ev)
        elif llm == "auto" and _has_llm_key():
            out = validate_tips(_call_llm(stats_payload), ev)
        else:
            return templates
    except Exception as exc:   # noqa: BLE001  any failure -> templates
        return templates | {"note": f"llm fallback: {type(exc).__name__}"}
    return {"tips": out, "source": "llm", "evidence": public}
