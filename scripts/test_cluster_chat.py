"""Send a chat message directly to one cluster agent (bypasses ASI:1).

Tests whether the cluster agent's chat handler fires and replies. If this
works, the cluster is healthy and the "unreachable" error is purely an
Agentverse/ASI:1 visibility issue (Public toggle).
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
load_dotenv(REPO / ".env")

from uagents import Agent, Context, Protocol  # noqa: E402
from uagents_core.contrib.protocols.chat import (  # noqa: E402
    ChatAcknowledgement,
    ChatMessage,
    TextContent,
    chat_protocol_spec,
)


# Pick a cluster agent address from .env
TARGET_NAME = sys.argv[1] if len(sys.argv) > 1 else "low_income_workers"
TARGET_ADDR = os.environ.get(f"CLUSTER_{TARGET_NAME.upper()}_ADDRESS")
QUERY = sys.argv[2] if len(sys.argv) > 2 else "who are you?"

if not TARGET_ADDR:
    print(f"No address for cluster {TARGET_NAME!r}", file=sys.stderr)
    sys.exit(1)

client = Agent(
    name="cluster-test-client",
    seed="cluster-test-client-seed-do-not-use-in-prod",
    port=8995,
    endpoint=["http://127.0.0.1:8995/submit"],
)

proto = Protocol(spec=chat_protocol_spec)


@proto.on_message(ChatMessage)
async def _on_msg(ctx: Context, sender: str, msg: ChatMessage):
    text = " ".join(c.text for c in msg.content if isinstance(c, TextContent))
    print()
    print(f"--- reply from {sender[:24]}… ---")
    print(text)
    print("--- end reply ---")
    await ctx.send(
        sender,
        ChatAcknowledgement(
            timestamp=datetime.now(timezone.utc), acknowledged_msg_id=msg.msg_id
        ),
    )


@proto.on_message(ChatAcknowledgement)
async def _on_ack(ctx: Context, sender: str, msg: ChatAcknowledgement):
    pass


client.include(proto)


@client.on_event("startup")
async def _on_start(ctx: Context):
    ctx.logger.info(f"client online: {client.address}")
    ctx.logger.info(f"sending {QUERY!r} to cluster-{TARGET_NAME} ({TARGET_ADDR[:24]}…)")
    await ctx.send(
        TARGET_ADDR,
        ChatMessage(
            timestamp=datetime.now(timezone.utc),
            msg_id=uuid4(),
            content=[TextContent(type="text", text=QUERY)],
        ),
    )


if __name__ == "__main__":
    print(f"Target: cluster-{TARGET_NAME} ({TARGET_ADDR})")
    print(f"Query: {QUERY}")
    client.run()
