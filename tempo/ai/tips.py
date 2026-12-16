"""Coaching tips. Owner: P4.

TODO (P4): send ONLY the stats JSON to the LLM chosen in .env, ask for 3 tips
under 20 words each, and fall back to template_tips() on any error.
Keys live in .env (see .env.example), never in code.
"""
import os

from dotenv import load_dotenv

load_dotenv()
PROVIDER = os.getenv("LLM_PROVIDER", "anthropic")


def template_tips(features: dict, cluster: str, deaths: list[dict]) -> list[str]:
    out = []
    if features.get("accuracy", 1) < 0.4:
        out.append("Your accuracy is low. Fire in short bursts and lead moving targets.")
    if features.get("wall_time_ratio", 0) > 0.15:
        out.append("You spend a lot of time near walls. Stay central to keep an escape route.")
    shooters = sum(1 for d in deaths if d.get("enemy_type") == "shooter")
    if shooters:
        out.append("Shooters cause most of your deaths. Strafe sideways instead of backing up.")
    out.append("Keep moving between waves to avoid getting trapped.")
    return out[:3]


def tips(features: dict, cluster: str, deaths: list[dict]) -> dict:
    # STUB: template only. P4 adds the LLM call here, wrapped in try/except.
    return {"tips": template_tips(features, cluster, deaths), "source": "template"}
