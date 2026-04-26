"""Programmatic Agentverse mailbox claim — bypass the dashboard "Connect" click.

Each agent calls `register_with_agentverse(...)` from its startup handler. This
posts a signed registration to Agentverse using AGENTVERSE_API_KEY + the agent's
seed, which is what the inspector "Connect Mailbox" button does internally —
just without needing a browser click.
"""
from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

logger = logging.getLogger(__name__)


def register_with_agentverse_sync(
    agent: Any,
    seed: str,
    name: str,
    description: str = "",
    readme: str | None = None,
) -> bool:
    """Synchronous registration — call BEFORE agent.run() so the mailbox
    exists on Agentverse before the mailbox client first connects. If the
    mailbox doesn't exist on first connect, the client enters a failed state
    and never retries — inbound messages get queued but never pulled.

    Returns True on success, False if the API key isn't set, the helper isn't
    available, or registration failed.
    """
    api_key = os.environ.get("AGENTVERSE_API_KEY", "").strip()
    if not api_key:
        logger.warning("AGENTVERSE_API_KEY not set — skipping programmatic registration")
        return False
    try:
        from uagents_core.utils.registration import (
            RegistrationRequestCredentials,
            register_chat_agent,
        )
    except ImportError:
        logger.warning(
            "register_chat_agent not available in this uagents-core version"
        )
        return False

    endpoints = getattr(agent, "_endpoints", None) or []
    endpoint = (
        endpoints[0].url
        if endpoints
        else "https://agentverse.ai/v2/agents/mailbox/submit"
    )

    creds = RegistrationRequestCredentials(
        agentverse_api_key=api_key,
        agent_seed_phrase=seed,
    )

    try:
        ok = register_chat_agent(
            name,
            endpoint,
            active=True,
            credentials=creds,
            description=description,
            readme=readme,
        )
        if ok:
            logger.info(f"agentverse: registered {name!r} programmatically (pre-run)")
        else:
            logger.warning(f"agentverse: register_chat_agent returned False for {name!r}")
        return bool(ok)
    except Exception as e:
        logger.warning(f"agentverse: register_chat_agent raised for {name!r}: {e}")
        return False


async def register_with_agentverse(
    agent: Any,
    seed: str,
    name: str,
    description: str = "",
    readme: str | None = None,
) -> bool:
    """Async wrapper around `register_with_agentverse_sync` for use inside
    an event-loop context (e.g. on_event('startup'))."""
    return await asyncio.to_thread(
        register_with_agentverse_sync,
        agent,
        seed,
        name,
        description,
        readme,
    )
