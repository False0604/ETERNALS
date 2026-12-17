"""Coaching tips (METHODOLOGY.md section 6).

Rules pick the weakest stats, then only the stats JSON goes to the LLM, which
writes 3 tips of at most 20 words. Template tips are used on any failure.
"""
import json

from ai.analytics import weaknesses
from ai.llm import complete

TEMPLATES = {
    "pace": "Sprint between shards with Shift and plan your route before you move.",
    "efficiency": "Check the minimap first and head straight for the nearest cyan shard.",
    "hits_per_min": "Cross roads behind passing cars, not in front of them. Hits cost you time.",
    "idle_ratio": "Keep moving. If you are unsure where to go, ask a pedestrian for a hint.",
    "yaw_per_s": "Use the minimap instead of spinning the camera to find shards.",
    "timeouts": "Collect the nearest shards first and leave the far ones for last.",
}
GENERIC = [
    "Use the minimap to plan a loop that passes every shard once.",
    "Stay on the pavement edges, where traffic cannot reach you.",
    "Talk to pedestrians when lost; they point you towards shards.",
]

SYSTEM = ("You are a concise coach inside a first-person city game where the player collects data shards "
          "while avoiding traffic, then reaches an exit gate before a timer runs out. "
          "Write exactly 3 tips, one per line, no numbering or bullets, each at most 20 words, "
          "each specific to the stats given. Mention no AI, models or statistics jargon.")


def template_tips(weak: list[dict]) -> list[str]:
    out = [TEMPLATES[w["feature"]] for w in weak if w["feature"] in TEMPLATES]
    for g in GENERIC:
        if len(out) >= 3:
            break
        out.append(g)
    return out[:3]


def _parse(text: str | None) -> list[str] | None:
    if not text:
        return None
    lines = [ln.strip(" -*0123456789.").strip() for ln in text.splitlines() if ln.strip()]
    lines = [ln for ln in lines if ln and len(ln.split()) <= 25]
    return lines[:3] if len(lines) >= 3 else None


def tips(features: dict, cluster: str, hit_positions: list[dict] | None = None) -> dict:
    weak = weaknesses(features)
    payload = {"playstyle": cluster, "stats": features, "weakest": weak,
               "car_hits_recorded": len(hit_positions or [])}
    llm = _parse(complete(SYSTEM, json.dumps(payload), max_tokens=300, timeout=8.0))
    if llm:
        return {"tips": llm, "source": "llm", "weakest": [w["feature"] for w in weak]}
    return {"tips": template_tips(weak), "source": "template", "weakest": [w["feature"] for w in weak]}
