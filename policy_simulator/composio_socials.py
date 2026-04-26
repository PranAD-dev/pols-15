"""Composio wrapper for posting to Twitter, Reddit, and Facebook.

Used by `social_media_agent` after a Stripe payment is confirmed. Per-user
OAuth model: Composio keys each politician's connections by `user_id`, so
each chatter connects their own social accounts via the standard
OAuth-link-in-chat pattern (same shape as `twitter_agent`).

Action slugs verified against Composio docs:
  - TWITTER_CREATION_OF_A_POST        (existing)
  - REDDIT_CREATE_REDDIT_POST          https://docs.composio.dev/toolkits/reddit
  - FACEBOOK_CREATE_POST               https://docs.composio.dev/toolkits/facebook
"""
from __future__ import annotations

import os
from typing import Any

from composio import Composio


TWITTER_AUTH_CONFIG_ID = os.environ.get("TWITTER_AUTH_CONFIG_ID", "").strip()
REDDIT_AUTH_CONFIG_ID = os.environ.get("REDDIT_AUTH_CONFIG_ID", "").strip()
FACEBOOK_AUTH_CONFIG_ID = os.environ.get("FACEBOOK_AUTH_CONFIG_ID", "").strip()

AUTH_CONFIGS: dict[str, str] = {
    "twitter": TWITTER_AUTH_CONFIG_ID,
    "reddit": REDDIT_AUTH_CONFIG_ID,
    "facebook": FACEBOOK_AUTH_CONFIG_ID,
}

# Single shared Composio user_id — every request goes through this account.
# This is whatever user_id you connected your Twitter / Reddit / Facebook
# under in the Composio dashboard / playground.
SHARED_USER_ID = (
    os.environ.get("COMPOSIO_USER_ID")
    or os.environ.get("TWITTER_COMPOSIO_USER_ID")
    or "user-default"
).strip()

# Action slugs (uppercase, Composio's <APP>_<ACTION> convention)
TWITTER_CREATE_POST = "TWITTER_CREATION_OF_A_POST"
REDDIT_CREATE_POST = "REDDIT_CREATE_REDDIT_POST"
FACEBOOK_CREATE_POST = "FACEBOOK_CREATE_POST"


_client: Composio | None = None


def get_client() -> Composio:
    global _client
    if _client is None:
        api_key = os.environ.get("COMPOSIO_API_KEY")
        if not api_key:
            raise RuntimeError("COMPOSIO_API_KEY is not set")
        # `dangerously_skip_version_check=True` tells Composio to auto-pick
        # the latest available toolkit version at execute time. Without it
        # we hit "Toolkit version not specified" errors because the SDK
        # requires a pinned version for manual `tools.execute` calls.
        try:
            _client = Composio(
                api_key=api_key, dangerously_skip_version_check=True
            )
        except TypeError:
            # Older composio SDK without that kwarg — fall back; may hit
            # version errors at execute time.
            _client = Composio(api_key=api_key)
    return _client


def shared_user_id() -> str:
    """The single Composio user_id every social-media post runs under."""
    return SHARED_USER_ID


def initiate_oauth(platform: str, user_id: str):
    """Kick off Composio OAuth for `platform`. Returns a connection request
    object whose `.redirect_url` you post into chat for the user to click."""
    cfg = AUTH_CONFIGS.get(platform.lower())
    if not cfg:
        raise RuntimeError(
            f"No Composio auth config for {platform!r}. "
            f"Set <PLATFORM>_AUTH_CONFIG_ID in .env."
        )
    return get_client().connected_accounts.initiate(
        user_id=user_id, auth_config_id=cfg
    )


def is_connected(platform: str, user_id: str) -> bool:
    """Best-effort check — returns True if Composio reports an active
    connection for this user_id on `platform`. Returns False on any error so
    callers can fall back to "ask user to connect"."""
    try:
        accounts = get_client().connected_accounts.list(user_id=user_id)
        # Composio may return either an iterable or a paginated wrapper.
        items = getattr(accounts, "items", None) or list(accounts)
        for a in items:
            app = (
                getattr(a, "toolkit_slug", None)
                or getattr(a, "app", None)
                or getattr(a, "appName", None)
                or ""
            )
            status = (getattr(a, "status", "") or "").upper()
            if (
                platform.lower() in str(app).lower()
                and (not status or status in {"ACTIVE", "INITIATED", "ENABLED"})
            ):
                return True
    except Exception:
        return False
    return False


def _execute(
    slug: str, arguments: dict[str, Any], user_id: str
) -> dict[str, Any]:
    """Run a Composio tool. Returns the raw response dict.

    `dangerously_skip_version_check=True` lets Composio auto-pick the latest
    toolkit version at execute time. Without it we hit
    `ToolVersionRequiredError` because manual execution requires a pinned
    version (and "latest" is explicitly not accepted)."""
    res = get_client().tools.execute(
        slug=slug,
        user_id=user_id,
        arguments=arguments,
        dangerously_skip_version_check=True,
    )
    if hasattr(res, "model_dump"):
        return res.model_dump()
    if isinstance(res, dict):
        return res
    return {"successful": True, "data": res}


# ---- High-level posting helpers --------------------------------------------


def post_to_twitter(user_id: str, text: str) -> dict[str, Any]:
    """Post a tweet. text must be ≤280 chars."""
    return _execute(TWITTER_CREATE_POST, {"text": text}, user_id)


def post_to_reddit(
    user_id: str, subreddit: str, title: str, body: str
) -> dict[str, Any]:
    """Submit a self-post to a subreddit.
    Reddit constraints: title ≤300 chars; body ≥10 chars (per UX rule);
    subreddit name without 'r/' prefix; `kind` auto-inferred from `text` field."""
    return _execute(
        REDDIT_CREATE_POST,
        {"subreddit": subreddit, "title": title, "text": body},
        user_id,
    )


def post_to_facebook(
    user_id: str, page_id: str, message: str
) -> dict[str, Any]:
    """Post text to a Facebook Page. page_id is the numeric Page ID."""
    return _execute(
        FACEBOOK_CREATE_POST,
        {"page_id": page_id, "message": message},
        user_id,
    )


# ---- Result shape helpers --------------------------------------------------


def result_summary(res: dict[str, Any], platform: str) -> str:
    """Pull a short, user-facing line out of Composio's response."""
    if not isinstance(res, dict):
        return f"Posted to {platform}."
    successful = bool(res.get("successful", res.get("success", True)))
    if not successful:
        err = res.get("error") or res.get("message") or "unknown error"
        return f"❌ {platform.title()} post failed: {err}"
    data = res.get("data") or {}
    # Try common fields for a post URL or id
    if isinstance(data, dict):
        for key in ("permalink_url", "permalink", "url", "post_url", "shortlink"):
            v = data.get(key) or (data.get("data") or {}).get(key)
            if v:
                return f"✓ Posted to {platform}: {v}"
        for key in ("id", "post_id", "tweet_id"):
            v = data.get(key) or (data.get("data") or {}).get(key)
            if v:
                return f"✓ Posted to {platform} (id: {v})"
    return f"✓ Posted to {platform}."
