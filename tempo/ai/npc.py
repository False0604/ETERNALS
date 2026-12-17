"""NPC dialogue (METHODOLOGY.md section 6).

The hint strength follows the tier's hint_level, so NPC help is a second,
gentler difficulty lever:
  2 = exact direction and distance, 1 = rough direction, 0 = flavour only.
"""
import json
import random

from ai.llm import complete

DIRS = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"]
FLAVOUR = [
    "Rain hasn't stopped in three weeks. The neon never sleeps either.",
    "Watch the taxis. They don't brake for anyone after midnight.",
    "The monorail's late again. Nothing in this district runs on time.",
    "Noodle stall on the corner still takes cash. Last honest place left.",
]

SYSTEM = ("You are a pedestrian in a rainy neon cyberpunk city. Reply with ONE spoken line, at most 25 words, "
          "in character, no quotes or stage directions. Never mention games, players, AI or levels. "
          "Follow the hint rule exactly.")
HINT_RULES = {
    2: "Tell them the shard is about {dist} metres to the {dir}.",
    1: "Hint vaguely that something valuable is somewhere to the {dir}, with no distance.",
    0: "Give no directions at all, just flavour about the city.",
}


def compass(bearing_deg: float) -> str:
    return DIRS[int(((bearing_deg % 360) + 22.5) // 45) % 8]


def template_line(hint_level: int, bearing_deg: float | None, dist_m: float | None, time_left_s: float | None) -> str:
    if hint_level >= 2 and bearing_deg is not None and dist_m is not None:
        line = f"Saw a shard glinting about {round(dist_m / 10) * 10:.0f} metres {compass(bearing_deg)} of here."
    elif hint_level == 1 and bearing_deg is not None:
        line = f"Folks keep heading {compass(bearing_deg)}. Something worth finding over there."
    else:
        return random.choice(FLAVOUR)
    if time_left_s is not None and time_left_s < 30:
        line += " Better hurry."
    return line


def npc_line(hint_level: int, bearing_deg: float | None = None, dist_m: float | None = None,
             time_left_s: float | None = None, cluster: str | None = None) -> dict:
    hint_level = max(0, min(2, int(hint_level)))
    if bearing_deg is None:
        hint_level = 0
    rule = HINT_RULES[hint_level].format(dist=round(dist_m or 0), dir=compass(bearing_deg or 0))
    ctx = {"hint_rule": rule, "seconds_left": round(time_left_s) if time_left_s is not None else None,
           "listener_style": cluster}
    text = complete(SYSTEM, json.dumps(ctx), max_tokens=120, timeout=5.0)
    if text and len(text.split()) <= 35:
        return {"line": text.strip().strip('"'), "source": "llm", "hint_level": hint_level}
    return {"line": template_line(hint_level, bearing_deg, dist_m, time_left_s), "source": "template",
            "hint_level": hint_level}
