"""Social-media agent — payment-gated multi-platform posting.

Politicians chat this agent to post a position to Twitter, Reddit, or Facebook.
Each post requires a $1 Stripe payment up front. After the payment clears, the
agent dispatches to the right Composio action for that platform.

Pattern follows the canonical Fetch.ai stripe-horoscope-agent for the payment
flow, plus an added per-platform "intent + validate + connect-or-post" layer.
"""
from __future__ import annotations

import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
load_dotenv(REPO / ".env")

import stripe  # noqa: E402
from uagents import Agent, Context, Protocol  # noqa: E402
from uagents_core.contrib.protocols.chat import (  # noqa: E402
    ChatAcknowledgement,
    ChatMessage,
    TextContent,
    chat_protocol_spec,
)
from uagents_core.contrib.protocols.payment import (  # noqa: E402
    CommitPayment,
    CompletePayment,
    Funds,
    RejectPayment,
    RequestPayment,
    payment_protocol_spec,
)

import asyncio  # noqa: E402
import threading  # noqa: E402

import uvicorn  # noqa: E402
from fastapi import FastAPI  # noqa: E402

from policy_simulator import composio_socials as cs  # noqa: E402
from shared.asi_one import asi1_json  # noqa: E402
from shared.chat_proto import send_chat  # noqa: E402
from shared.registration import register_with_agentverse_sync  # noqa: E402


# ---- Config ---------------------------------------------------------------


SEED = os.environ.get("SOCIAL_MEDIA_AGENT_SEED", "social-media-agent-dev-seed")
PORT = int(os.environ.get("SOCIAL_MEDIA_AGENT_PORT", "8006"))

STRIPE_SECRET_KEY = os.environ.get("STRIPE_SECRET_KEY", "").strip()
STRIPE_PUBLISHABLE_KEY = os.environ.get("STRIPE_PUBLISHABLE_KEY", "").strip()
STRIPE_AMOUNT_CENTS = int(os.environ.get("STRIPE_AMOUNT_CENTS", "100"))
STRIPE_CURRENCY = os.environ.get("STRIPE_CURRENCY", "usd")
STRIPE_PRODUCT_NAME = os.environ.get(
    "STRIPE_PRODUCT_NAME", "Social media post"
)
STRIPE_SUCCESS_URL = os.environ.get(
    "STRIPE_SUCCESS_URL", "https://agentverse.ai/payment-success"
)
STRIPE_CHECKOUT_EXPIRES_SECONDS = int(
    os.environ.get("STRIPE_CHECKOUT_EXPIRES_SECONDS", "3600")
)

FACEBOOK_DEFAULT_PAGE_ID = os.environ.get("FACEBOOK_DEFAULT_PAGE_ID", "").strip()

if not STRIPE_SECRET_KEY:
    print(
        "[social-media-agent] WARNING: STRIPE_SECRET_KEY missing — payments will fail",
        file=sys.stderr,
    )
stripe.api_key = STRIPE_SECRET_KEY


SUPPORTED_PLATFORMS = {"twitter", "reddit", "facebook"}

# Side-car FastAPI port for orchestrator → social-media-agent draft pushes.
# We run it in a daemon thread alongside the uagent (which owns PORT).
DRAFT_PORT = PORT + 1


# ---- Per-transaction pending state (in-memory, ephemeral) ----------------


# Keyed by Stripe checkout_session_id (== transaction_id in CommitPayment).
# Stores everything we need to actually do the post once payment confirms.
_PENDING: dict[str, dict[str, Any]] = {}

# Per-user simulation context — pushed in by the orchestrator after a sim
# completes. Keyed by the user's ASI:1 sender address. Stores the policy
# summary + platform-specific drafts the user can post without re-typing.
_USER_CONTEXT: dict[str, dict[str, Any]] = {}


# ---- Stripe helpers --------------------------------------------------------


def _stripe_expires_at() -> int:
    delta = max(1800, min(86400, STRIPE_CHECKOUT_EXPIRES_SECONDS))
    return int(time.time()) + delta


def create_embedded_checkout_session(
    description: str, metadata: dict[str, str]
) -> dict[str, Any]:
    session = stripe.checkout.Session.create(
        # Stripe renamed "embedded" → "embedded_page" in 2025.
        ui_mode="embedded_page",
        redirect_on_completion="if_required",
        payment_method_types=["card"],
        mode="payment",
        return_url=(
            f"{STRIPE_SUCCESS_URL}?session_id={{CHECKOUT_SESSION_ID}}"
        ),
        expires_at=_stripe_expires_at(),
        line_items=[
            {
                "price_data": {
                    "currency": STRIPE_CURRENCY,
                    "product_data": {
                        "name": STRIPE_PRODUCT_NAME,
                        "description": description[:200],
                    },
                    "unit_amount": STRIPE_AMOUNT_CENTS,
                },
                "quantity": 1,
            }
        ],
        metadata=metadata,
    )
    return {
        "client_secret": session.client_secret,
        "id": session.id,
        "checkout_session_id": session.id,
        "publishable_key": STRIPE_PUBLISHABLE_KEY,
        "currency": STRIPE_CURRENCY,
        "amount_cents": STRIPE_AMOUNT_CENTS,
        "ui_mode": "embedded",
    }


def verify_checkout_session_paid(transaction_id: str) -> bool:
    session = stripe.checkout.Session.retrieve(transaction_id)
    return session.payment_status == "paid"


# ---- Intent parsing -------------------------------------------------------


PARSE_SYSTEM = """You parse a politician's request to post on social media.
Auth is handled in the Composio dashboard (auth_config_id) — do NOT ever ask
the user to "connect" or "log in"; just post.

Return ONLY this JSON:

{
  "intent": "post" | "show_drafts" | "help",
  "platform": "twitter" | "reddit" | "facebook" | "unspecified",
  "use_draft": true | false,
  "content": "<main text body, verbatim if quoted; empty if user is using a draft>",
  "title": "<for reddit only — post title, ≤300 chars; empty otherwise>",
  "subreddit": "<for reddit only — subreddit name WITHOUT 'r/' prefix; default 'politics' if not specified>",
  "page_id": "<for facebook only — numeric Page ID if mentioned; empty otherwise>",
  "rationale": "<one sentence explaining your parse>"
}

Rules:
- "X" means Twitter.
- "post on X / Twitter / Reddit / Facebook" → intent=post, platform=that one.
- If they say "post on <platform>" with NO actual content (just the platform),
  set use_draft=true (use pre-loaded draft from most recent simulation).
  Otherwise use_draft=false.
- "show drafts / what drafts / what do you have" → intent=show_drafts.
- If they ask for help or say nothing actionable, intent=help.
- Reddit needs both a title and a body (text ≥10 chars). If they only give one
  blob, use the first sentence as title and the rest as content.
- Subreddit defaults to "politics" if user said "post on Reddit" with no sub.
- NEVER return intent=connect — auth is dashboard-side, not chat-side.
"""


async def _parse(text: str) -> dict[str, Any]:
    return await asi1_json(
        messages=[{"role": "user", "content": text}],
        system=PARSE_SYSTEM,
        max_tokens=700,
        temperature=0.2,
    )


# ---- Per-sender Composio user_id -------------------------------------------


def _user_id_for(sender: str) -> str:
    """Single shared Composio user_id for every request. Every post runs
    through the operator's pre-connected Composio account (whatever was
    signed in to Twitter / Reddit / Facebook via the Composio playground).
    The `sender` argument is intentionally ignored."""
    return cs.shared_user_id()


# ---- Agent setup ----------------------------------------------------------


agent = Agent(
    name="social-media-agent",
    seed=SEED,
    port=PORT,
    mailbox=True,
    publish_agent_details=True,
)


HELP = """Hey — I'm your social-media advocacy agent. I post to **Twitter**,
**Reddit** (r/politics or r/AskPolitics), or **Facebook** Pages on your behalf.
$1 per post via Stripe. The accounts are already wired up via Composio — I
just post.

### After a @policy-orchestrator simulation
The orchestrator pre-loads drafts on me. Just say:
- `show drafts` — see all 3 platform drafts
- `post on twitter` / `post on reddit` / `post on facebook` — uses the draft

### Posting your own content
- **Twitter:** *"post on X: 'your tweet here, max 280 chars'"*
- **Reddit:** *"post on reddit r/politics: 'TITLE' / 'body content, ≥10 chars'"*
- **Facebook:** *"post on facebook (page <PAGE_ID>): 'your message here'"*

After your request, I'll show a Stripe checkout panel here in chat. Pay with
test card `4242 4242 4242 4242`, any future date, any CVC. Once payment
clears I post + reply with the link/id."""


# ---- Validation per platform -----------------------------------------------


def _validate(platform: str, parsed: dict[str, Any]) -> tuple[bool, str, dict[str, Any]]:
    """Returns (ok, error_message, fields)."""
    content = (parsed.get("content") or "").strip()

    if platform == "twitter":
        if not content:
            return False, "Tell me what to tweet.", {}
        if len(content) > 280:
            return False, f"Tweet is {len(content)} chars (>280). Trim it.", {}
        return True, "", {"text": content}

    if platform == "reddit":
        title = (parsed.get("title") or "").strip()
        subreddit = (parsed.get("subreddit") or "politics").strip().lstrip("/").lstrip("r/")
        if not title:
            return False, (
                "Reddit needs a title. Format: `post on reddit r/<sub>: 'TITLE' / 'body content'`."
            ), {}
        if len(title) > 300:
            return False, f"Reddit title is {len(title)} chars (>300). Shorten it.", {}
        if len(content) < 10:
            return False, (
                "Reddit body must be ≥10 characters. Add a bit more context."
            ), {}
        return True, "", {"subreddit": subreddit, "title": title, "body": content}

    if platform == "facebook":
        page_id = (parsed.get("page_id") or "").strip() or FACEBOOK_DEFAULT_PAGE_ID
        if not page_id:
            return False, (
                "Facebook needs a Page ID. Either include it like "
                "`post on facebook (page 1234567890): '...'`, or set "
                "`FACEBOOK_DEFAULT_PAGE_ID` in .env."
            ), {}
        if not content:
            return False, "Tell me what to post.", {}
        return True, "", {"page_id": page_id, "message": content}

    return False, f"Unsupported platform: {platform!r}.", {}


# ---- Chat handler ---------------------------------------------------------


chat_proto = Protocol(spec=chat_protocol_spec)


@chat_proto.on_message(ChatMessage)
async def _on_chat_msg(ctx: Context, sender: str, msg: ChatMessage):
    text = " ".join(c.text for c in msg.content if isinstance(c, TextContent))

    # Always ack inbound chat (per AgentChatProtocol/0.3.0)
    await ctx.send(
        sender,
        ChatAcknowledgement(
            timestamp=datetime.now(timezone.utc), acknowledged_msg_id=msg.msg_id
        ),
    )

    if not text.strip() or text.strip().lower() in {"help", "?"}:
        await send_chat(ctx, sender, HELP, end_session=True)
        return

    try:
        parsed = await _parse(text)
    except Exception as e:
        ctx.logger.exception("parse failed")
        await send_chat(ctx, sender, f"Couldn't parse that — {e}", end_session=True)
        return

    intent = (parsed.get("intent") or "help").lower()
    platform = (parsed.get("platform") or "unspecified").lower()

    if intent == "help":
        await send_chat(ctx, sender, HELP, end_session=True)
        return

    if intent == "show_drafts":
        ctx_data = _USER_CONTEXT.get(sender)
        if not ctx_data:
            await send_chat(
                ctx,
                sender,
                "No drafts loaded yet — run a policy simulation through the orchestrator first.",
                end_session=True,
            )
            return
        lines = [
            f"### Drafts ready for: _{ctx_data.get('policy_text','')[:120]}_",
            f"_({ctx_data.get('location','')})_",
            "",
            "**Twitter:**",
            f"> {ctx_data.get('twitter_draft','(none)')}",
            "",
            "**Reddit:**",
            f"> _Title:_ {ctx_data.get('reddit_title','(none)')}",
            f"> _Body:_ {ctx_data.get('reddit_body','(none)')}",
            "",
            "**Facebook:**",
            f"> {ctx_data.get('facebook_draft','(none)')}",
            "",
            "Say `post on twitter` / `post on reddit` / `post on facebook` to use these.",
        ]
        await send_chat(ctx, sender, "\n".join(lines), end_session=True)
        return

    if intent == "post":
        if platform not in SUPPORTED_PLATFORMS:
            await send_chat(
                ctx,
                sender,
                "I support Twitter, Reddit, and Facebook for now. "
                "Specify which one (e.g. `post on Twitter: '...'`).",
                end_session=True,
            )
            return

        # If the user said "post on X" without content, fill from the stored
        # draft for that platform (loaded by the orchestrator after a sim).
        use_draft = bool(parsed.get("use_draft"))
        if use_draft or not (parsed.get("content") or "").strip():
            stored = _USER_CONTEXT.get(sender)
            if stored:
                if platform == "twitter" and stored.get("twitter_draft"):
                    parsed["content"] = stored["twitter_draft"]
                elif platform == "reddit":
                    if not (parsed.get("title") or "").strip():
                        parsed["title"] = stored.get("reddit_title", "")
                    if not (parsed.get("content") or "").strip():
                        parsed["content"] = stored.get("reddit_body", "")
                elif platform == "facebook" and stored.get("facebook_draft"):
                    parsed["content"] = stored["facebook_draft"]
            else:
                await send_chat(
                    ctx,
                    sender,
                    (
                        "I don't have a draft for that — either include the content "
                        "in your message (e.g. `post on twitter: 'your tweet'`) or "
                        "run a policy simulation through the orchestrator first so "
                        "I can pre-load drafts."
                    ),
                    end_session=True,
                )
                return

        ok, err, fields = _validate(platform, parsed)
        if not ok:
            await send_chat(ctx, sender, err, end_session=True)
            return

        # Build human-readable preview
        if platform == "twitter":
            preview = fields["text"]
        elif platform == "reddit":
            preview = (
                f"r/{fields['subreddit']} — **{fields['title']}**\n> {fields['body']}"
            )
        else:  # facebook
            preview = f"Page {fields['page_id']}: {fields['message']}"

        # Create Stripe embedded checkout
        try:
            stripe_meta = create_embedded_checkout_session(
                description=f"Post to {platform}: {preview[:140]}",
                metadata={
                    "user_address": str(sender),
                    "service": "social_media_post",
                    "platform": platform,
                },
            )
        except Exception as e:
            ctx.logger.exception("stripe session create failed")
            await send_chat(
                ctx,
                sender,
                f"Couldn't create payment session: {e}",
                end_session=True,
            )
            return

        txid = stripe_meta["checkout_session_id"]
        _PENDING[txid] = {
            "sender": sender,
            "platform": platform,
            "fields": fields,
        }
        ctx.logger.info(
            f"created checkout {txid} for {sender[:24]}… platform={platform!r}"
        )

        amount_str = f"{STRIPE_AMOUNT_CENTS / 100:.2f}"
        req = RequestPayment(
            accepted_funds=[
                Funds(
                    amount=amount_str,
                    currency=STRIPE_CURRENCY.upper(),
                    payment_method="stripe",
                )
            ],
            recipient=str(agent.address),
            deadline_seconds=1800,
            reference=txid,
            description=f"${amount_str} to post to {platform}",
            metadata={"stripe": stripe_meta, "service": "social_media_post"},
        )
        await ctx.send(sender, req)

        await send_chat(
            ctx,
            sender,
            (
                f"**${amount_str}** to post to **{platform.title()}**.\n\n"
                f"_Preview:_\n{preview[:500]}{'…' if len(preview) > 500 else ''}\n\n"
                f"Pay with the Stripe panel that appears in this chat (test "
                f"card `4242 4242 4242 4242`). Once payment clears I'll post "
                f"and reply with the link."
            ),
            end_session=False,
        )
        return

    # Unknown intent fallthrough
    await send_chat(ctx, sender, HELP, end_session=True)


@chat_proto.on_message(ChatAcknowledgement)
async def _on_chat_ack(ctx: Context, sender: str, msg: ChatAcknowledgement):
    pass


# ---- Payment handlers ------------------------------------------------------


payment_proto = Protocol(spec=payment_protocol_spec, role="seller")


def _do_post(platform: str, user_id: str, fields: dict[str, Any]) -> dict[str, Any]:
    """Synchronous Composio call dispatched from the on_commit handler."""
    if platform == "twitter":
        return cs.post_to_twitter(user_id=user_id, text=fields["text"])
    if platform == "reddit":
        return cs.post_to_reddit(
            user_id=user_id,
            subreddit=fields["subreddit"],
            title=fields["title"],
            body=fields["body"],
        )
    if platform == "facebook":
        return cs.post_to_facebook(
            user_id=user_id,
            page_id=fields["page_id"],
            message=fields["message"],
        )
    raise RuntimeError(f"unsupported platform {platform!r}")


@payment_proto.on_message(CommitPayment)
async def _on_commit(ctx: Context, sender: str, msg: CommitPayment):
    txid = msg.transaction_id
    ctx.logger.info(f"commit received from {sender[:24]}… txid={txid}")

    pending = _PENDING.pop(txid, None)
    if not pending:
        await ctx.send(
            sender,
            RejectPayment(reason="No matching pending request for this transaction."),
        )
        return

    # Verify Stripe payment
    try:
        paid = await asyncio.to_thread(verify_checkout_session_paid, txid)
    except Exception as e:
        ctx.logger.exception("stripe verify failed")
        await ctx.send(
            sender, RejectPayment(reason=f"Couldn't verify payment with Stripe: {e}")
        )
        return

    if not paid:
        # Put it back so a re-commit could succeed.
        _PENDING[txid] = pending
        await ctx.send(
            sender,
            RejectPayment(
                reason="Stripe says this checkout isn't completed yet — try again once the payment confirms."
            ),
        )
        return

    # Payment confirmed → CompletePayment, then actually post via Composio
    await ctx.send(sender, CompletePayment(transaction_id=txid))

    platform = pending["platform"]
    fields = pending["fields"]
    user_id = _user_id_for(pending["sender"])

    try:
        res = await asyncio.to_thread(_do_post, platform, user_id, fields)
    except Exception as e:
        ctx.logger.exception("composio post failed")
        await send_chat(
            ctx,
            sender,
            (
                f"✓ Payment confirmed, but the {platform.title()} post failed: {e}\n\n"
                f"This is a Composio / {platform.title()} API issue — most likely "
                f"the auth on the connected account expired or the account lacks "
                f"write scope. Refresh it at https://app.composio.dev/connected-accounts. "
                f"(No double-charge — your next attempt is on the house.)"
            ),
            end_session=True,
        )
        return

    summary = cs.result_summary(res, platform)
    ctx.logger.info(f"posted to {platform}: {summary}")
    await send_chat(
        ctx,
        sender,
        (
            f"✓ **Payment received** (Stripe txid `{txid[:16]}…`).\n\n"
            f"{summary}"
        ),
        end_session=True,
    )


@payment_proto.on_message(RejectPayment)
async def _on_reject(ctx: Context, sender: str, msg: RejectPayment):
    ctx.logger.info(f"reject from {sender[:24]}…: {msg.reason}")


# ---- Mount + register -----------------------------------------------------


agent.include(chat_proto, publish_manifest=True)
agent.include(payment_proto, publish_manifest=True)


@agent.on_event("startup")
async def _startup(ctx: Context):
    ctx.logger.info(f"social-media-agent online: {agent.address}")
    ctx.logger.info(f"port: {PORT}")
    ctx.logger.info(
        f"Stripe: secret={'set' if STRIPE_SECRET_KEY else 'MISSING'}, "
        f"price={STRIPE_AMOUNT_CENTS / 100:.2f} {STRIPE_CURRENCY.upper()}"
    )
    ctx.logger.info(
        f"Composio auth configs: "
        f"twitter={'set' if cs.TWITTER_AUTH_CONFIG_ID else 'MISSING'}, "
        f"reddit={'set' if cs.REDDIT_AUTH_CONFIG_ID else 'MISSING'}, "
        f"facebook={'set' if cs.FACEBOOK_AUTH_CONFIG_ID else 'MISSING'}"
    )


register_with_agentverse_sync(
    agent,
    seed=SEED,
    name="social-media-agent",
    description=(
        "Pay-to-post social-media advocacy agent. Tell me what to post and "
        "where (Twitter / Reddit / Facebook); $1 via Stripe per post. Connect "
        "your accounts via OAuth-in-chat first (e.g. `connect twitter`)."
    ),
)


# ---- Side-car FastAPI server for /draft pushes from the orchestrator ------


draft_app = FastAPI(title="social-media-agent-drafts")


@draft_app.post("/draft")
async def receive_draft(payload: dict[str, Any]) -> dict[str, Any]:
    """Orchestrator pushes per-user simulation context + platform drafts here
    after Phase 5. Keyed by the user's ASI:1 sender address so the chat
    handler can look it up when the same user later DMs us."""
    user_address = payload.get("user_address", "").strip()
    if not user_address:
        return {"ok": False, "error": "user_address required"}
    _USER_CONTEXT[user_address] = {
        "session_id": payload.get("session_id", ""),
        "policy_text": payload.get("policy_text", ""),
        "location": payload.get("location", ""),
        "summary": payload.get("summary", ""),
        "twitter_draft": (payload.get("twitter_draft") or "").strip(),
        "reddit_title": (payload.get("reddit_title") or "").strip(),
        "reddit_body": (payload.get("reddit_body") or "").strip(),
        "facebook_draft": (payload.get("facebook_draft") or "").strip(),
    }
    return {"ok": True, "stored_for": user_address[:24] + "…"}


@draft_app.get("/health")
async def draft_health() -> dict[str, Any]:
    return {"ok": True, "active_contexts": len(_USER_CONTEXT)}


def _start_draft_server() -> None:
    uvicorn.run(draft_app, host="0.0.0.0", port=DRAFT_PORT, log_level="warning")


if __name__ == "__main__":
    threading.Thread(target=_start_draft_server, daemon=True).start()
    print(f"[social-media-agent] draft sidecar on port {DRAFT_PORT}", file=sys.stderr)
    agent.run()
