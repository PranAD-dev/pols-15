"""Thin Composio wrapper for Twitter actions.

Mirrors the JS pattern in ~/hvac-app/server/index.js (Gmail), but in Python and
pointed at Twitter. The Composio Python SDK exposes the same primitives:
  - `connected_accounts.initiate(user_id, auth_config_id)` for OAuth
  - `tools.execute(slug, user_id, arguments)` to run a tool

Action slugs follow Composio's `<APP>_<ACTION>` convention. The list below is
the current set as of writing — verify in your Composio dashboard if a call
returns "unknown action".
"""
from __future__ import annotations

import os
from typing import Any

from composio import Composio

# ---- Action slugs (verify against your Composio dashboard) ------------------
TWITTER_HOME_TIMELINE = "TWITTER_USER_HOME_TIMELINE_BY_USER_ID"
TWITTER_USER_TWEETS = "TWITTER_USER_TWEETS_TIMELINE_BY_USER_ID"
TWITTER_RECENT_SEARCH = "TWITTER_RECENT_SEARCH"
TWITTER_USER_LOOKUP_ME = "TWITTER_USER_LOOKUP_ME"
TWITTER_USER_LOOKUP_BY_USERNAME = "TWITTER_USER_LOOKUP_BY_USERNAME"
TWITTER_CREATE_POST = "TWITTER_CREATION_OF_A_POST"
TWITTER_FOLLOWERS = "TWITTER_FOLLOWERS_OF_A_USER"
TWITTER_LIKED_TWEETS = "TWITTER_LIKED_TWEETS_BY_USER_ID"
TWITTER_USER_MENTIONS = "TWITTER_USER_MENTIONS_TIMELINE_BY_USER_ID"

DEFAULT_USER_ID = os.environ.get("TWITTER_COMPOSIO_USER_ID", "user-default")

_client: Composio | None = None


def get_client() -> Composio:
    global _client
    if _client is None:
        api_key = os.environ.get("COMPOSIO_API_KEY")
        if not api_key:
            raise RuntimeError("COMPOSIO_API_KEY is not set")
        _client = Composio(api_key=api_key)
    return _client


def initiate_oauth(user_id: str = DEFAULT_USER_ID, auth_config_id: str | None = None):
    """Kick off a Composio OAuth flow for Twitter. Returns the connection request
    object; caller can read `.redirect_url` and `.wait_for_connection(timeout=...)`.
    """
    cfg = auth_config_id or os.environ.get("TWITTER_AUTH_CONFIG_ID")
    if not cfg:
        raise RuntimeError("TWITTER_AUTH_CONFIG_ID is not set")
    return get_client().connected_accounts.initiate(user_id=user_id, auth_config_id=cfg)


def _execute(slug: str, arguments: dict[str, Any], user_id: str = DEFAULT_USER_ID) -> dict:
    """Run a Composio tool. Returns the raw response dict (with `data` and `successful`)."""
    res = get_client().tools.execute(slug=slug, user_id=user_id, arguments=arguments)
    # Composio Python SDK returns an object; coerce to dict for downstream use.
    if hasattr(res, "model_dump"):
        return res.model_dump()
    if isinstance(res, dict):
        return res
    return {"successful": True, "data": res}


# ---- High-level helpers used by the agent -----------------------------------


def get_my_user(user_id: str = DEFAULT_USER_ID) -> dict:
    """Resolve the connected user's Twitter id + handle."""
    return _execute(TWITTER_USER_LOOKUP_ME, arguments={}, user_id=user_id)


def get_home_timeline(user_id: str = DEFAULT_USER_ID, max_results: int = 20) -> dict:
    me = get_my_user(user_id)
    twitter_id = (me.get("data") or {}).get("data", {}).get("id") or (me.get("data") or {}).get("id")
    return _execute(
        TWITTER_HOME_TIMELINE,
        arguments={"id": twitter_id, "max_results": max_results},
        user_id=user_id,
    )


def get_my_tweets(user_id: str = DEFAULT_USER_ID, max_results: int = 50) -> dict:
    me = get_my_user(user_id)
    twitter_id = (me.get("data") or {}).get("data", {}).get("id") or (me.get("data") or {}).get("id")
    return _execute(
        TWITTER_USER_TWEETS,
        arguments={"id": twitter_id, "max_results": max_results},
        user_id=user_id,
    )


def get_my_mentions(user_id: str = DEFAULT_USER_ID, max_results: int = 20) -> dict:
    me = get_my_user(user_id)
    twitter_id = (me.get("data") or {}).get("data", {}).get("id") or (me.get("data") or {}).get("id")
    return _execute(
        TWITTER_USER_MENTIONS,
        arguments={"id": twitter_id, "max_results": max_results},
        user_id=user_id,
    )


def search_tweets(query: str, user_id: str = DEFAULT_USER_ID, max_results: int = 20) -> dict:
    return _execute(
        TWITTER_RECENT_SEARCH,
        arguments={"query": query, "max_results": max_results},
        user_id=user_id,
    )


def post_tweet(text: str, user_id: str = DEFAULT_USER_ID) -> dict:
    return _execute(TWITTER_CREATE_POST, arguments={"text": text}, user_id=user_id)


def reply_to_tweet(text: str, in_reply_to_tweet_id: str, user_id: str = DEFAULT_USER_ID) -> dict:
    return _execute(
        TWITTER_CREATE_POST,
        arguments={
            "text": text,
            "reply": {"in_reply_to_tweet_id": in_reply_to_tweet_id},
        },
        user_id=user_id,
    )
