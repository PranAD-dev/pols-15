"""One-shot Twitter OAuth bootstrap via Composio.

Run this once before starting the agent — prints a URL for you to authorize
Twitter, waits for the flow to complete, and confirms the connection. The
agent's chat-based `connect twitter` intent does the same thing per-user; this
script is for the single-user dev setup keyed off `TWITTER_COMPOSIO_USER_ID`.
"""
from __future__ import annotations

import sys
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from twitter_agent.composio_twitter import DEFAULT_USER_ID, initiate_oauth  # noqa: E402


def main() -> None:
    user_id = DEFAULT_USER_ID
    print(f"Initiating Twitter OAuth for user_id={user_id!r} ...")
    req = initiate_oauth(user_id=user_id)
    url = getattr(req, "redirect_url", None)
    if not url:
        print("No redirect_url returned. Raw object:", req)
        sys.exit(1)
    print()
    print("→ Open this URL in your browser to authorize Twitter:")
    print(f"    {url}")
    print()
    print("Waiting for connection (timeout 300s) ...")
    try:
        connection = req.wait_for_connection(timeout=300)
        print("Connected.")
        print(f"  connection: {connection}")
    except Exception as e:
        print(f"Connection failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
