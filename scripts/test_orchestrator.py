"""Bypass ASI:1 and chat the orchestrator directly to verify the pipeline.

Boots a tiny client agent that sends a ChatMessage to the orchestrator and
prints any reply. Useful for checking whether the multi-agent pipeline works
independent of ASI:1 routing.
"""
from __future__ import annotations

import asyncio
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


ORCH_ADDR = os.environ["ORCHESTRATOR_ADDRESS"] if "ORCHESTRATOR_ADDRESS" in os.environ else "agent1q2fd9l3lprqsd37s3rvkxy34fff0pcxazednmue8y7x73a3wtz9ls8akfej"
QUERY = sys.argv[1] if len(sys.argv) > 1 else "simulate a 5% wage increase in San Jose, 5 personas per cluster and 2 rounds"

client = Agent(
    name="orch-test-client",
    seed="orch-test-client-seed-do-not-use-in-prod",
    port=8999,
    endpoint=["http://127.0.0.1:8999/submit"],
)

proto = Protocol(spec=chat_protocol_spec)


@proto.on_message(ChatMessage)
async def _on_msg(ctx: Context, sender: str, msg: ChatMessage):
    text = " ".join(c.text for c in msg.content if isinstance(c, TextContent))
    print()
    print(f"--- reply from {sender[:20]}… ---")
    print(text)
    print("--- end reply ---")
    print()
    # Ack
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
    ctx.logger.info(f"sending query to {ORCH_ADDR[:24]}…")
    await ctx.send(
        ORCH_ADDR,
        ChatMessage(
            timestamp=datetime.now(timezone.utc),
            msg_id=uuid4(),
            content=[TextContent(type="text", text=QUERY)],
        ),
    )


if __name__ == "__main__":
    print(f"Query: {QUERY}")
    print(f"Target orchestrator: {ORCH_ADDR}")
    print()
    client.run()
