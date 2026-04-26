"""AgentChatProtocol/0.3.0 helper used by every ASI:1-discoverable agent.

ASI:1 routes user messages to agents that publish this exact protocol on Almanac.
The contract requires:
  - Acknowledge every inbound ChatMessage with a ChatAcknowledgement.
  - Register a (no-op) handler for ChatAcknowledgement, or manifest validation fails.
  - Reply with a ChatMessage containing TextContent (and EndSessionContent to close).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Awaitable, Callable
from uuid import uuid4

from uagents import Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    EndSessionContent,
    TextContent,
    chat_protocol_spec,
)

OnTextHandler = Callable[[Context, str, str], Awaitable[str]]


def extract_text(msg: ChatMessage) -> str:
    return " ".join(c.text for c in msg.content if isinstance(c, TextContent))


async def send_chat(ctx: Context, to: str, text: str, end_session: bool = True) -> None:
    content: list = [TextContent(type="text", text=text)]
    if end_session:
        content.append(EndSessionContent(type="end-session"))
    await ctx.send(
        to,
        ChatMessage(
            timestamp=datetime.now(timezone.utc),
            msg_id=uuid4(),
            content=content,
        ),
    )


def build_chat_proto(on_text: OnTextHandler) -> Protocol:
    """Build an AgentChatProtocol/0.3.0 with auto-ack + reply.

    `on_text(ctx, sender, text) -> str` is the only thing each agent supplies.
    Use this when the agent can produce a synchronous reply. For async fan-out
    flows (orchestrator), use `build_async_chat_proto` instead.
    """
    proto = Protocol(spec=chat_protocol_spec)

    @proto.on_message(ChatMessage)
    async def _on_chat(ctx: Context, sender: str, msg: ChatMessage):
        await ctx.send(
            sender,
            ChatAcknowledgement(
                timestamp=datetime.now(timezone.utc),
                acknowledged_msg_id=msg.msg_id,
            ),
        )
        text = extract_text(msg)
        try:
            reply = await on_text(ctx, sender, text)
        except Exception as e:
            ctx.logger.exception("chat handler raised")
            reply = f"Sorry — I hit an error handling that: {e}"
        await send_chat(ctx, sender, reply, end_session=True)

    @proto.on_message(ChatAcknowledgement)
    async def _on_ack(ctx: Context, sender: str, msg: ChatAcknowledgement):
        pass

    return proto


def build_async_chat_proto(
    on_text: Callable[[Context, str, str, str], Awaitable[None]],
) -> Protocol:
    """Variant for agents that reply later (after fan-out / collection).

    The handler signature is `on_text(ctx, sender, text, msg_id) -> None`.
    The handler is responsible for eventually calling `send_chat(ctx, sender, ...)`
    when its work completes. The protocol still ACKs the inbound message
    immediately so ASI:1 doesn't retry.
    """
    proto = Protocol(spec=chat_protocol_spec)

    @proto.on_message(ChatMessage)
    async def _on_chat(ctx: Context, sender: str, msg: ChatMessage):
        await ctx.send(
            sender,
            ChatAcknowledgement(
                timestamp=datetime.now(timezone.utc),
                acknowledged_msg_id=msg.msg_id,
            ),
        )
        text = extract_text(msg)
        try:
            await on_text(ctx, sender, text, str(msg.msg_id))
        except Exception as e:
            ctx.logger.exception("async chat handler raised")
            await send_chat(ctx, sender, f"Sorry — I hit an error: {e}", end_session=True)

    @proto.on_message(ChatAcknowledgement)
    async def _on_ack(ctx: Context, sender: str, msg: ChatAcknowledgement):
        pass

    return proto
