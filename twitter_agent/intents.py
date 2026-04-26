"""ASI:1-driven intent routing for the Twitter agent.

Given free-form user chat, returns a structured action the agent can dispatch.
"""
from __future__ import annotations

from shared.asi_one import asi1_json

INTENT_SYSTEM = """You are a router for a Twitter assistant agent. Read the user's
message and decide which ONE action they want, plus any arguments.

Return ONLY a JSON object with this schema:
{
  "action": "connect" | "read_timeline" | "read_my_tweets" | "read_mentions" |
            "search" | "post" | "reply_to_latest_mention" | "analytics" | "help",
  "args": {
     // Optional, depends on action.
     // For "search": {"query": "<string>"}
     // For "post": {"text": "<string>"}
     // For "reply_to_latest_mention": {"tone": "polite|witty|professional"}
     // For "read_timeline" / "read_my_tweets" / "read_mentions": {"max_results": <int>}
     // For "connect" / "help" / "analytics": {} (no args)
  },
  "rationale": "<short reason>"
}

Use "connect" when the user wants to log in / authorize / link their Twitter
account (e.g. "connect twitter", "log me in", "hook up my account"). Default to
"help" if the request is ambiguous. Never invent fields outside the schema.
"""


async def parse_intent(user_text: str) -> dict:
    return await asi1_json(
        messages=[{"role": "user", "content": user_text}],
        system=INTENT_SYSTEM,
        max_tokens=600,
        temperature=0.2,
    )


ANALYTICS_SYSTEM = """You are a Twitter analytics expert. Given a JSON dump of the
user's recent tweets (each with text, public_metrics, created_at), produce a
short markdown report:

## Top performers
- bullet 3-5 best-performing tweets (one line each)

## Themes that worked
- 3 bullets: which content categories drove engagement

## Suggestions
- 3 concrete bullets for what to post next

Keep it under 250 words. Be specific. No fluff.
"""


async def synthesize_analytics(tweets_json: str) -> str:
    from shared.asi_one import asi1_chat

    return await asi1_chat(
        messages=[{"role": "user", "content": tweets_json}],
        system=ANALYTICS_SYSTEM,
        max_tokens=900,
        temperature=0.5,
    )


REPLY_SYSTEM_TEMPLATE = """You are drafting a Twitter reply. Tone: {tone}.

The mention you're replying to:
---
{mention_text}
---

Constraints:
- Max 280 characters.
- No hashtags unless the original used one.
- Don't be sycophantic. Don't open with "Great question".
- Sound like a human, not a brand.

Return ONLY the reply text, no quotes, no preamble.
"""


async def draft_reply(mention_text: str, tone: str = "polite") -> str:
    from shared.asi_one import asi1_chat

    sys = REPLY_SYSTEM_TEMPLATE.format(tone=tone, mention_text=mention_text)
    raw = await asi1_chat(
        messages=[{"role": "user", "content": "Draft the reply now."}],
        system=sys,
        max_tokens=200,
        temperature=0.8,
    )
    return raw.strip().strip('"').strip()
