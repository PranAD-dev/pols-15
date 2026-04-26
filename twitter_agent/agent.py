"""Twitter uAgent — registered on Agentverse, ASI:1-discoverable.

Receives chat over AgentChatProtocol/0.3.0, routes the user's intent through
ASI:1, and dispatches to the Composio Twitter wrapper. The OAuth handshake
itself happens via a redirect URL the agent posts back into chat — credentials
never travel through the agent.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from uagents import Agent, Context  # noqa: E402

from shared.chat_proto import build_async_chat_proto, send_chat  # noqa: E402
from twitter_agent import composio_twitter as ct  # noqa: E402
from twitter_agent.intents import (  # noqa: E402
    draft_reply,
    parse_intent,
    synthesize_analytics,
)

AGENT_NAME = "twitter-agent"
SEED = os.environ.get("TWITTER_AGENT_SEED", "twitter-agent-dev-seed-CHANGE-ME")
PORT = int(os.environ.get("TWITTER_AGENT_PORT", "8001"))

agent = Agent(
    name=AGENT_NAME,
    seed=SEED,
    port=PORT,
    mailbox=True,
    publish_agent_details=True,
)


HELP_TEXT = """Hey — I'm a Twitter assistant agent. Things I can do:

- **connect twitter** → I'll send you an OAuth link to link your account
- "summarize my last 50 tweets" → analytics
- "show my home timeline"
- "show my latest mentions"
- "search twitter for <query>"
- "post: <text>" → posts a tweet
- "reply to my latest mention politely"

First time? Say **connect twitter** and I'll walk you through it.
Your password never goes through me — Twitter's OAuth page handles it."""


def _user_id_for(sender: str) -> str:
    """Per-chatter Composio user_id derived from the sender's agent address.
    Each ASI:1 user gets their own isolated Twitter connection.
    """
    return "asi-" + hashlib.sha256(sender.encode()).hexdigest()[:24]


async def _handle_connect(ctx: Context, sender: str) -> None:
    user_id = _user_id_for(sender)
    try:
        req = await asyncio.to_thread(ct.initiate_oauth, user_id=user_id)
    except Exception as e:
        ctx.logger.exception("initiate_oauth failed")
        await send_chat(ctx, sender, f"Couldn't start OAuth: {e}")
        return
    url = getattr(req, "redirect_url", None)
    if not url:
        await send_chat(ctx, sender, "Composio didn't return a redirect URL.")
        return
    await send_chat(
        ctx,
        sender,
        f"Authorize Twitter here:\n\n{url}\n\nI'll let you know once it's connected.",
        end_session=False,
    )

    async def _wait():
        try:
            await asyncio.to_thread(req.wait_for_connection, 300)
            await send_chat(
                ctx,
                sender,
                "Twitter connected ✓ — try `summarize my last 50 tweets`.",
            )
        except Exception as e:
            await send_chat(ctx, sender, f"Connection didn't complete: {e}")

    asyncio.create_task(_wait())


async def _on_text(ctx: Context, sender: str, text: str, msg_id: str) -> None:
    if not text.strip():
        await send_chat(ctx, sender, HELP_TEXT)
        return

    try:
        intent = await parse_intent(text)
    except Exception as e:
        ctx.logger.exception("intent parse failed")
        await send_chat(ctx, sender, f"Couldn't parse that — {e}")
        return

    action = (intent.get("action") or "help").lower()
    args = intent.get("args") or {}
    user_id = _user_id_for(sender)
    ctx.logger.info(f"intent: action={action} args={args} user={user_id}")

    if action == "connect":
        await _handle_connect(ctx, sender)
        return

    try:
        if action == "help":
            await send_chat(ctx, sender, HELP_TEXT)
            return

        if action == "read_timeline":
            n = int(args.get("max_results", 20))
            res = await asyncio.to_thread(
                ct.get_home_timeline, user_id=user_id, max_results=n
            )
            await send_chat(ctx, sender, _format_tweets("Home timeline", res))
            return

        if action == "read_my_tweets":
            n = int(args.get("max_results", 20))
            res = await asyncio.to_thread(
                ct.get_my_tweets, user_id=user_id, max_results=n
            )
            await send_chat(ctx, sender, _format_tweets("Your recent tweets", res))
            return

        if action == "read_mentions":
            n = int(args.get("max_results", 20))
            res = await asyncio.to_thread(
                ct.get_my_mentions, user_id=user_id, max_results=n
            )
            await send_chat(ctx, sender, _format_tweets("Mentions", res))
            return

        if action == "search":
            q = args.get("query") or ""
            if not q:
                await send_chat(ctx, sender, "Tell me what to search for.")
                return
            res = await asyncio.to_thread(
                ct.search_tweets, query=q, user_id=user_id, max_results=20
            )
            await send_chat(ctx, sender, _format_tweets(f"Search: {q!r}", res))
            return

        if action == "post":
            txt = (args.get("text") or "").strip()
            if not txt:
                await send_chat(ctx, sender, "Give me the text to post.")
                return
            res = await asyncio.to_thread(ct.post_tweet, text=txt, user_id=user_id)
            await send_chat(
                ctx,
                sender,
                f"Posted ✓\n\n> {txt}\n\nRaw: `{json.dumps(res)[:300]}`",
            )
            return

        if action == "reply_to_latest_mention":
            tone = args.get("tone", "polite")
            mentions = await asyncio.to_thread(
                ct.get_my_mentions, user_id=user_id, max_results=5
            )
            tweet = _first_tweet(mentions)
            if not tweet:
                await send_chat(ctx, sender, "No recent mentions found.")
                return
            mention_text = tweet.get("text", "")
            tweet_id = tweet.get("id")
            draft = await draft_reply(mention_text, tone=tone)
            await asyncio.to_thread(
                ct.reply_to_tweet,
                text=draft,
                in_reply_to_tweet_id=tweet_id,
                user_id=user_id,
            )
            await send_chat(
                ctx,
                sender,
                f"Replied to mention ({tweet_id}):\n\n> {draft}\n\n"
                f"_Mention was:_ {mention_text}",
            )
            return

        if action == "analytics":
            tweets = await asyncio.to_thread(
                ct.get_my_tweets, user_id=user_id, max_results=100
            )
            payload = json.dumps(_extract_data(tweets))[:8000]
            report = await synthesize_analytics(payload)
            await send_chat(ctx, sender, report)
            return

        await send_chat(ctx, sender, HELP_TEXT)
    except Exception as e:
        ctx.logger.exception("twitter action failed")
        await send_chat(
            ctx,
            sender,
            f"Action `{action}` failed: {e}\n\n"
            "If you haven't connected yet, say **connect twitter**.",
        )


def _extract_data(res: dict):
    if not isinstance(res, dict):
        return res
    if "data" in res and isinstance(res["data"], dict) and "data" in res["data"]:
        return res["data"]["data"]
    return res.get("data", res)


def _first_tweet(res: dict) -> dict | None:
    data = _extract_data(res)
    if isinstance(data, list) and data:
        return data[0]
    if isinstance(data, dict):
        items = data.get("data") or data.get("tweets") or []
        if items:
            return items[0]
    return None


def _format_tweets(title: str, res: dict) -> str:
    data = _extract_data(res)
    items = (
        data
        if isinstance(data, list)
        else (data.get("data") or [] if isinstance(data, dict) else [])
    )
    if not items:
        return f"### {title}\n\n_No tweets returned._\n\nRaw: `{json.dumps(res)[:300]}`"
    lines = [f"### {title}", ""]
    for t in items[:20]:
        text = (t.get("text") or "").replace("\n", " ")
        m = t.get("public_metrics") or {}
        likes = m.get("like_count", "?")
        retweets = m.get("retweet_count", "?")
        replies = m.get("reply_count", "?")
        lines.append(
            f"- {text[:240]}  _( ❤ {likes} · 🔁 {retweets} · 💬 {replies} )_"
        )
    return "\n".join(lines)


chat_proto = build_async_chat_proto(_on_text)
agent.include(chat_proto, publish_manifest=True)


@agent.on_event("startup")
async def _startup(ctx: Context):
    ctx.logger.info(f"twitter-agent online: {agent.address}")
    ctx.logger.info(f"local port: {PORT}")
    ctx.logger.info("Tell users to say `connect twitter` to do the OAuth handshake.")


if __name__ == "__main__":
    agent.run()
