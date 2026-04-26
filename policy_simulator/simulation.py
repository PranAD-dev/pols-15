"""Multi-round opinion simulation.

Each round: every persona reacts to (a) the news post and (b) a sample of the
previous round's in-cluster posts. We batch all personas into one ASI:1 call
per round to keep cost/latency bounded — quality is similar at N<=30.
"""
from __future__ import annotations

import json
import random
from typing import Any

from policy_simulator.clusters.definitions import ClusterDef
from shared.asi_one import asi1_json
from shared.models import PersonaPost

ROUND_SYSTEM = """You are simulating a social-media reaction round inside a
demographic cluster. Each persona reads a news post and a sample of recent
chatter from peers in the same cluster, then produces ONE short post (1-2
sentences) reacting in-character.

Return ONLY this JSON shape:
{
  "reactions": [
    {
      "persona_id": "p1",
      "sentiment": -1.0 to 1.0,   // -1 strongly oppose, 0 neutral, +1 strongly support
      "text": "<the persona's post, 1-2 sentences>"
    },
    ...
  ]
}

Constraints:
- Stay in character. Diverse opinions even within the cluster.
- Sentiment can drift across rounds based on what peers are saying.
- Posts should sound like real social-media voices, not policy briefs.
- No repetition of phrases across personas.
"""


def _format_personas(personas: list[dict[str, Any]]) -> str:
    lines = []
    for p in personas:
        lines.append(
            f'- {p["id"]}: {p.get("name","?")}, {p.get("age","?")}, '
            f'{p.get("occupation","?")}, {p.get("household","?")}, '
            f'{p.get("income_band","?")} income. '
            f'Priors: {p.get("prior_beliefs","")} '
            f'Style: {p.get("communication_style","")}'
        )
    return "\n".join(lines)


def _format_chatter(prev_posts: list[PersonaPost], k: int = 6) -> str:
    if not prev_posts:
        return "(no prior chatter)"
    sample = random.sample(prev_posts, min(k, len(prev_posts)))
    return "\n".join(f"- ({p.persona_label}) {p.text}" for p in sample)


async def run_round(
    cluster: ClusterDef,
    personas: list[dict[str, Any]],
    news_post: str,
    prev_posts: list[PersonaPost],
    round_idx: int,
) -> list[PersonaPost]:
    user_prompt = (
        f"Cluster: {cluster.label} ({cluster.lens})\n\n"
        f"News post the cluster is reacting to:\n>>> {news_post}\n\n"
        f"Sample of recent chatter from this cluster (round {round_idx-1}):\n"
        f"{_format_chatter(prev_posts)}\n\n"
        f"Personas reacting in round {round_idx}:\n{_format_personas(personas)}\n\n"
        f"Return one reaction per persona, in the same order, using the persona's "
        f"id. Sentiment should evolve naturally from prior chatter."
    )
    raw = await asi1_json(
        messages=[{"role": "user", "content": user_prompt}],
        system=ROUND_SYSTEM,
        max_tokens=3500,
        temperature=0.9,
    )
    reactions = raw.get("reactions") or []
    by_id = {p["id"]: p for p in personas}
    out: list[PersonaPost] = []
    for r in reactions:
        pid = r.get("persona_id")
        p = by_id.get(pid)
        if not p:
            continue
        try:
            sentiment = float(r.get("sentiment", 0.0))
        except (TypeError, ValueError):
            sentiment = 0.0
        sentiment = max(-1.0, min(1.0, sentiment))
        label = f'{p.get("age","?")} {p.get("occupation","?")}'
        out.append(
            PersonaPost(
                persona_id=pid,
                persona_label=label,
                round=round_idx,
                sentiment=sentiment,
                text=(r.get("text") or "")[:280],
            )
        )
    return out


async def run_simulation(
    cluster: ClusterDef,
    personas: list[dict[str, Any]],
    news_post: str,
    n_rounds: int,
) -> list[list[PersonaPost]]:
    rounds: list[list[PersonaPost]] = []
    prev: list[PersonaPost] = []
    for r in range(1, n_rounds + 1):
        posts = await run_round(cluster, personas, news_post, prev, r)
        rounds.append(posts)
        prev = posts
    return rounds


# ---- Aggregation ------------------------------------------------------------


def aggregate(
    cluster: ClusterDef,
    personas: list[dict[str, Any]],
    rounds: list[list[PersonaPost]],
) -> dict:
    sentiment_trajectory: list[float] = []
    for posts in rounds:
        if not posts:
            sentiment_trajectory.append(0.0)
            continue
        sentiment_trajectory.append(sum(p.sentiment for p in posts) / len(posts))
    final_round = rounds[-1] if rounds else []
    final_sentiment = sentiment_trajectory[-1] if sentiment_trajectory else 0.0

    # faction split based on final-round sentiment
    support = oppose = neutral = 0
    for p in final_round:
        if p.sentiment >= 0.25:
            support += 1
        elif p.sentiment <= -0.25:
            oppose += 1
        else:
            neutral += 1
    n = max(1, len(final_round))
    faction_split = {
        "support": round(support / n, 3),
        "oppose": round(oppose / n, 3),
        "neutral": round(neutral / n, 3),
    }

    # representative posts: top-3 by absolute sentiment from final round + 2 most-neutral
    sorted_strong = sorted(final_round, key=lambda p: -abs(p.sentiment))[:3]
    sorted_mild = sorted(final_round, key=lambda p: abs(p.sentiment))[:2]
    sample_posts = sorted_strong + sorted_mild

    return {
        "sentiment_trajectory": [round(x, 3) for x in sentiment_trajectory],
        "final_sentiment": round(final_sentiment, 3),
        "faction_split": faction_split,
        "sample_posts": sample_posts,
    }


DOMINANT_ARGS_SYSTEM = """You are summarizing the dominant arguments emerging in
a demographic cluster's social-media reaction to a policy. Read all posts and
return a JSON object:

{
  "arguments": [
     "<arg 1, one short sentence>",
     "<arg 2>",
     "<arg 3>"
  ]
}

Return 3 to 5 arguments. Keep each under 20 words. Reflect actual themes — don't
invent arguments not present in the posts.
"""


async def extract_dominant_arguments(
    cluster: ClusterDef, rounds: list[list[PersonaPost]]
) -> list[str]:
    flat = [p for r in rounds for p in r]
    sample = random.sample(flat, min(40, len(flat)))
    text_dump = "\n".join(f"({p.persona_label}, sent={p.sentiment:+.2f}) {p.text}" for p in sample)
    raw = await asi1_json(
        messages=[
            {
                "role": "user",
                "content": f"Cluster: {cluster.label}\n\nPosts:\n{text_dump}",
            }
        ],
        system=DOMINANT_ARGS_SYSTEM,
        max_tokens=600,
        temperature=0.4,
    )
    args = raw.get("arguments") or []
    return [a for a in args if isinstance(a, str)][:5]
