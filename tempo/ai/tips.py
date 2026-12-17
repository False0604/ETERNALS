"""LLM and rule-based coaching tips for Tempo (P4)."""

from __future__ import annotations

from collections import Counter
import json
import os
from pathlib import Path
import re


def _load_dotenv() -> None:
    """Load key=value pairs from .env into os.environ if not already set."""
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.is_file():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _summarize_deaths(deaths: list[dict]) -> dict:
    """Summarize death count and most frequent killer enemy type."""
    if not deaths:
        return {"count": 0, "top_enemy_type": None}
    counts = Counter(str(d.get("enemy_type", "unknown")) for d in deaths)
    top_type, _ = counts.most_common(1)[0]
    return {"count": len(deaths), "top_enemy_type": top_type}


def _extract_tips_list(raw_text: str) -> list[str]:
    """Parse a JSON list of 3 short strings from an LLM response."""
    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(.*?)\s*```", cleaned, re.DOTALL)
    if fence_match:
        cleaned = fence_match.group(1).strip()

    data = json.loads(cleaned)
    if isinstance(data, dict) and "tips" in data:
        data = data["tips"]
    if not isinstance(data, list) or len(data) < 3:
        raise ValueError("LLM response did not contain 3 tips.")

    result = [str(item).strip() for item in data[:3] if str(item).strip()]
    if len(result) != 3:
        raise ValueError("LLM response contained empty tips.")
    return result


def _call_llm(stats_payload: dict) -> list[str]:
    """Call an available LLM SDK with only the stats JSON."""
    _load_dotenv()
    prompt = (
        "You are a concise 3D shooter coach. Based ONLY on this player stats JSON, "
        "return a JSON array of exactly 3 actionable coaching tips, each under 20 words.\n\n"
        f"{json.dumps(stats_payload)}"
    )

    gemini_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if gemini_key:
        from google import genai  # type: ignore

        client = genai.Client(api_key=gemini_key)
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
        )
        return _extract_tips_list(response.text or "")

    openai_key = os.getenv("OPENAI_API_KEY")
    if openai_key:
        from openai import OpenAI  # type: ignore

        client = OpenAI(api_key=openai_key)
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.4,
        )
        return _extract_tips_list(response.choices[0].message.content or "")

    anthropic_key = os.getenv("ANTHROPIC_API_KEY")
    if anthropic_key:
        import anthropic  # type: ignore

        client = anthropic.Anthropic(api_key=anthropic_key)
        response = client.messages.create(
            model="claude-3-5-haiku-latest",
            max_tokens=200,
            messages=[{"role": "user", "content": prompt}],
        )
        text = "".join(
            block.text for block in response.content if hasattr(block, "text")
        )
        return _extract_tips_list(text)

    raise RuntimeError("No LLM API key configured.")


def _template_tips(features: dict, cluster: str, deaths: list[dict]) -> list[str]:
    """Generate 3 rule-based coaching tips from player stats and deaths."""
    candidates: list[str] = []

    death_summary = _summarize_deaths(deaths)
    if death_summary["top_enemy_type"] == "shooter":
        candidates.append(
            "You lose most health to shooters. Strafe sideways instead of backing up."
        )
    elif death_summary["count"] > 0:
        candidates.append(
            "Check your flanks and spawn points to keep an escape lane open."
        )

    wall_ratio = float(features.get("wall_time_ratio", 0.0))
    if wall_ratio >= 0.25:
        pct = round(wall_ratio * 100)
        candidates.append(
            f"You spend {pct}% of the wave near walls, leaving no escape. Stay central."
        )

    accuracy = float(features.get("accuracy", 0.0))
    if accuracy < 0.45:
        pct = round(accuracy * 100)
        candidates.append(
            f"Your accuracy is {pct}%. Lead moving targets and fire in short bursts."
        )

    reaction_ms = float(features.get("avg_reaction_ms", 0.0))
    if reaction_ms > 450:
        candidates.append(
            f"Reaction time averages {round(reaction_ms)} ms. Scan the edges to spot spawns earlier."
        )

    dmg_per_min = float(features.get("dmg_per_min", 0.0))
    if dmg_per_min > 1.0:
        candidates.append(
            "You are taking heavy damage per minute. Prioritize dodging over chasing hits."
        )

    speed = float(features.get("speed_px_s", 0.0))
    if speed < 140:
        candidates.append(
            "Keep moving with WASD between shots so enemies cannot corner you."
        )

    cluster_defaults = {
        "Aggressive": "Your high pace hurts aim. Slow slightly before firing to land more shots.",
        "Cautious": "Stepping toward center gives you more room to kite incoming waves.",
        "Struggling": "Focus on surviving each wave first; steady dodging keeps you in flow.",
    }
    if cluster in cluster_defaults:
        candidates.append(cluster_defaults[cluster])

    fallback_pool = [
        "Use the center of the arena to kite enemies in wide circles.",
        "Grab health pickups early when your health drops below half.",
        "Track shooter projectiles first and clear ranged enemies quickly.",
    ]
    for tip in fallback_pool:
        if tip not in candidates:
            candidates.append(tip)

    return candidates[:3]


def _has_llm_key() -> bool:
    """Check whether any supported LLM API key is configured."""
    _load_dotenv()
    return any(
        bool(os.getenv(var))
        for var in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY")
    )


def tips(features: dict, cluster: str, deaths: list[dict]) -> dict:
    """Return 3 coaching tips, using an LLM when keyed or local templates otherwise."""
    if not _has_llm_key():
        return {
            "tips": _template_tips(features, cluster, deaths),
            "source": "template",
        }

    stats_payload = {
        "features": features,
        "cluster": cluster,
        "deaths": _summarize_deaths(deaths),
    }
    try:
        llm_tips = _call_llm(stats_payload)
        return {"tips": llm_tips, "source": "llm"}
    except Exception:
        return {
            "tips": _template_tips(features, cluster, deaths),
            "source": "template",
        }
