"""Thin async wrapper around the ASI:1 LLM API.

ASI:1 exposes an OpenAI-compatible endpoint. We wrap it so every agent calls
through the same client and so blocking SDK calls are pushed off the event loop
via `asyncio.to_thread`.
"""
from __future__ import annotations

import asyncio
import json
import os
from typing import Any, Optional

from openai import OpenAI

ASI_ONE_BASE_URL = "https://api.asi1.ai/v1"
ASI_ONE_MODEL = "asi1"

_client: Optional[OpenAI] = None


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        api_key = os.environ.get("ASI_ONE_API_KEY")
        if not api_key:
            raise RuntimeError(
                "ASI_ONE_API_KEY is not set. Get a key at https://asi1.ai/dashboard "
                "and add it to your .env."
            )
        _client = OpenAI(api_key=api_key, base_url=ASI_ONE_BASE_URL)
    return _client


async def asi1_chat(
    messages: list[dict],
    system: str | None = None,
    json_mode: bool = False,
    web_search: bool = False,
    max_tokens: int = 2048,
    temperature: float = 0.7,
) -> str:
    """Single ASI:1 chat completion. Returns assistant message text."""
    msgs = ([{"role": "system", "content": system}] if system else []) + messages
    kwargs: dict[str, Any] = {
        "model": ASI_ONE_MODEL,
        "messages": msgs,
        "max_tokens": max_tokens,
        "temperature": temperature,
    }
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    if web_search:
        kwargs["extra_body"] = {"web_search": True}
    resp = await asyncio.to_thread(_get_client().chat.completions.create, **kwargs)
    return resp.choices[0].message.content or ""


async def asi1_json(
    messages: list[dict],
    system: str | None = None,
    web_search: bool = False,
    max_tokens: int = 2048,
    temperature: float = 0.4,
) -> dict:
    """ASI:1 with JSON mode + tolerant decode."""
    raw = await asi1_chat(
        messages=messages,
        system=system,
        json_mode=True,
        web_search=web_search,
        max_tokens=max_tokens,
        temperature=temperature,
    )
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        # tolerate text wrappers around a JSON object
        start = raw.find("{")
        end = raw.rfind("}")
        if 0 <= start < end:
            return json.loads(raw[start : end + 1])
        raise
