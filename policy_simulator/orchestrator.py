"""Policy-simulator orchestrator — chat entry point for the full pipeline.

Canonical HTTP A2A pattern: orchestrator stays as a uagent (mailbox=True for
ASI:1 access) but talks to sub-agents via direct httpx POST to their REST
/process endpoints. No mailbox routing for inter-agent traffic — sub-agents
respond synchronously over local HTTP, so the whole pipeline runs in seconds
rather than waiting on Agentverse polling cycles.

Pipeline:
  politician (chat → mailbox → orchestrator)
     → POST /process to graphrag (HTTP)        : extract knowledge graph
     → POST /process to env_config (HTTP)      : pick clusters + params
     → POST /process to N cluster agents (HTTP, parallel) : per-cluster sim
     → POST /process to report (HTTP)          : synthesize markdown brief
  → politician (markdown reply over chat)
"""
from __future__ import annotations

import asyncio
import os
import sys
import threading
from pathlib import Path
from uuid import uuid4

import httpx
import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from uagents import Agent, Context  # noqa: E402

from policy_simulator.clusters.definitions import cluster_names  # noqa: E402
from shared.asi_one import asi1_json  # noqa: E402
from shared.chat_proto import build_async_chat_proto, send_chat  # noqa: E402
from shared.models import SharedAgentState  # noqa: E402


SEED = os.environ.get("ORCHESTRATOR_SEED", "orchestrator-dev-seed")
PORT = int(os.environ.get("ORCHESTRATOR_PORT", "8002"))

GRAPHRAG_PORT = int(os.environ.get("GRAPHRAG_AGENT_PORT", "8003"))
ENV_CONFIG_PORT = int(os.environ.get("ENV_CONFIG_AGENT_PORT", "8004"))
REPORT_PORT = int(os.environ.get("REPORT_AGENT_PORT", "8005"))
MAP_PORT = int(os.environ.get("MAP_AGENT_PORT", "8888"))
SOCIAL_MEDIA_DRAFT_PORT = int(os.environ.get("SOCIAL_MEDIA_AGENT_PORT", "8006")) + 1

# Web-facing HTTP API (consumed by the website at /api/orchestrator/*).
# Lives on a separate port from the uagent's chat protocol (8002 stays as
# the chat surface; 8000 is the website's REST entry point).
WEB_API_PORT = int(os.environ.get("ORCHESTRATOR_WEB_PORT", "8000"))


def _resolve_cluster_urls() -> dict[str, str]:
    """{cluster_name: process_url} for every configured cluster."""
    return {n: u for n in cluster_names() if (u := _cluster_url(n))}


def _cluster_url(name: str) -> str:
    port = int(os.environ.get(f"CLUSTER_{name.upper()}_PORT", "0"))
    if not port:
        return ""
    return f"http://127.0.0.1:{port}/process"


GRAPHRAG_URL = f"http://127.0.0.1:{GRAPHRAG_PORT}/process"
ENV_CONFIG_URL = f"http://127.0.0.1:{ENV_CONFIG_PORT}/process"
REPORT_URL = f"http://127.0.0.1:{REPORT_PORT}/process"
MAP_URL = f"http://127.0.0.1:{MAP_PORT}/process"
SOCIAL_MEDIA_DRAFT_URL = f"http://127.0.0.1:{SOCIAL_MEDIA_DRAFT_PORT}/draft"

GRAPHRAG_TIMEOUT = 90
ENV_CONFIG_TIMEOUT = 90
# Clusters run 8+ ASI:1 calls each; under parallel load (5-7 firing at once)
# each call slows down. 300s gives plenty of headroom.
CLUSTER_TIMEOUT = int(os.environ.get("SIM_TIMEOUT_SECONDS", "300"))
REPORT_TIMEOUT = 120
MAP_TIMEOUT = 30
DRAFT_TIMEOUT = 60


PARSE_SYSTEM = """Extract policy + location from the user's request. Return ONLY:

{
  "policy_text": "<the policy being proposed, 1-2 sentences>",
  "location": "<city or region; default 'the United States'>"
}

If the user only described a vague concept, expand it into a 1-2 sentence policy.
"""


DRAFT_SYSTEM = """You're drafting social-media posts for a politician based on
their just-completed policy simulation. They want to share their position
publicly with confidence.

You'll receive: the policy text, a brief summary, and the cluster reactions.
Generate three platform-specific drafts in the politician's voice (first
person, accountable, specific, no vague platitudes, no hashtag spam).

Return ONLY:

{
  "twitter": "<≤280 chars. State the position + one specific amendment from the brief. Direct.>",
  "reddit": {
    "title": "<≤100 chars. Descriptive but provocative enough to invite engagement.>",
    "body": "<200-500 chars. Explain the policy, reference the simulation findings, invite discussion. Plain language.>"
  },
  "facebook": "<1-3 sentences. Conversational. State the position and one concrete next step.>"
}
"""


async def _generate_drafts(state: SharedAgentState) -> dict | None:
    """Generate platform-specific drafts using ASI:1. Returns None on failure."""
    cluster_summary = "\n".join(
        f"- {r.cluster_label}: sentiment {r.final_sentiment:+.2f}; "
        f"top concern: {r.dominant_arguments[0] if r.dominant_arguments else '(none)'}"
        for r in state.cluster_reports
    )
    user_prompt = (
        f"Policy: {state.policy_text}\n"
        f"Location: {state.location}\n"
        f"Brief summary: {state.summary}\n\n"
        f"Cluster reactions:\n{cluster_summary}\n\n"
        f"Write the three drafts now."
    )
    try:
        return await asi1_json(
            messages=[{"role": "user", "content": user_prompt}],
            system=DRAFT_SYSTEM,
            max_tokens=900,
            temperature=0.6,
        )
    except Exception:
        return None


async def _push_drafts(
    client: httpx.AsyncClient,
    user_address: str,
    state: SharedAgentState,
    drafts: dict,
) -> bool:
    """POST drafts + sim context to social-media-agent's side-car."""
    reddit = drafts.get("reddit") or {}
    payload = {
        "user_address": user_address,
        "session_id": state.session_id,
        "policy_text": state.policy_text,
        "location": state.location,
        "summary": state.summary,
        "twitter_draft": (drafts.get("twitter") or "").strip(),
        "reddit_title": (reddit.get("title") or "").strip() if isinstance(reddit, dict) else "",
        "reddit_body": (reddit.get("body") or "").strip() if isinstance(reddit, dict) else "",
        "facebook_draft": (drafts.get("facebook") or "").strip(),
    }
    try:
        resp = await client.post(SOCIAL_MEDIA_DRAFT_URL, json=payload, timeout=DRAFT_TIMEOUT)
        resp.raise_for_status()
        return True
    except Exception:
        return False


async def _parse_request(text: str) -> dict:
    return await asi1_json(
        messages=[{"role": "user", "content": text}],
        system=PARSE_SYSTEM,
        max_tokens=400,
        temperature=0.3,
    )


# ---- Agent setup -----------------------------------------------------------


agent = Agent(
    name="policy-orchestrator",
    seed=SEED,
    port=PORT,
    mailbox=True,
    publish_agent_details=True,
)


HELP = """Hey — I'm the policy-simulation orchestrator. Send me a policy + location and
I'll run the full pipeline: knowledge-graph extraction → simulation config →
parallel demographic-cluster simulations → final decision brief.

Try:
- "simulate a $20 minimum wage in San Jose"
- "how would Austin react to a 2% vacancy tax on second homes?"
- "ban gas stoves in new construction in Berkeley" """


# ---- Chat handler — full pipeline over httpx ------------------------------


async def _post_state(
    client: httpx.AsyncClient, url: str, state: SharedAgentState, timeout: int
) -> SharedAgentState:
    resp = await client.post(url, json=state.model_dump(), timeout=timeout)
    resp.raise_for_status()
    return SharedAgentState(**resp.json())


async def _run_pipeline(
    state: SharedAgentState,
    on_progress=None,
    logger=None,
) -> tuple[SharedAgentState, list, bool]:
    """Run all 6 pipeline phases. Returns (final_state, all_cluster_reports, drafts_loaded).

    `on_progress(label, end_session=False)` is an optional async callback used
    by the chat handler to stream phase updates back to the user. The website
    /api/run endpoint passes None and just gets the final state.

    Raises Exception on hard failures (graphrag/env_config/no clusters/report).
    """
    log = logger or (lambda *a, **k: None)
    limits = httpx.Limits(max_connections=50, max_keepalive_connections=20)

    async with httpx.AsyncClient(limits=limits) as client:
        # ---- Phase 1: GraphRAG --------------------------------------------------
        try:
            state = await _post_state(client, GRAPHRAG_URL, state, GRAPHRAG_TIMEOUT)
        except Exception as e:
            log(f"graphrag call failed: {e}")
            raise RuntimeError(f"GraphRAG step failed: {e}") from e
        if state.phase == "error":
            raise RuntimeError(f"GraphRAG error: {state.error}")

        if on_progress:
            await on_progress(
                f"Got knowledge graph: {len(state.entities)} entities, "
                f"{len(state.relationships)} relationships, "
                f"{len(state.affected_populations)} affected populations.\n\n"
                f"Step 2/4: choosing simulation config…"
            )

        # ---- Phase 2: Env Config ---------------------------------------------
        state.phase = "config"
        try:
            state = await _post_state(
                client, ENV_CONFIG_URL, state, ENV_CONFIG_TIMEOUT
            )
        except Exception as e:
            log(f"env_config call failed: {e}")
            raise RuntimeError(f"Env-config step failed: {e}") from e
        if state.phase == "error":
            raise RuntimeError(f"Env-config error: {state.error}")

        cluster_urls = _resolve_cluster_urls()
        selected = [c for c in state.selected_clusters if c in cluster_urls]
        if not selected:
            raise RuntimeError("Env-config picked no reachable clusters.")

        if on_progress:
            await on_progress(
                f"Plan: {len(selected)} clusters × {state.n_personas} personas × "
                f"{state.n_rounds} rounds. _{state.rationale}_\n\n"
                f"Step 3/4: running cluster simulations…"
            )

        # ---- Phase 3: Cluster fan-out (parallel) ----------------------------
        base_payload = state.model_dump()

        async def _run_cluster(name: str) -> tuple[str, SharedAgentState | None, str]:
            cluster_state = SharedAgentState(**base_payload)
            cluster_state.target_cluster = name
            cluster_state.cluster_reports = []
            url = _cluster_url(name)
            try:
                result = await _post_state(client, url, cluster_state, CLUSTER_TIMEOUT)
                return name, result, ""
            except Exception as e:
                err_msg = f"{type(e).__name__}: {e!r}"
                log(f"cluster {name} failed: {err_msg}")
                return name, None, err_msg

        results = await asyncio.gather(*(_run_cluster(n) for n in selected))
        all_cluster_reports: list = []
        succeeded = 0
        for name, result, err in results:
            if result and result.cluster_reports:
                all_cluster_reports.extend(result.cluster_reports)
                succeeded += 1
            else:
                log(f"no report from {name}: {err}")

        if not all_cluster_reports:
            raise RuntimeError("No cluster reports came back.")

        if on_progress:
            await on_progress(
                f"Got {succeeded}/{len(selected)} cluster reports.\n\n"
                f"Step 4/4: synthesizing the decision brief…"
            )

        # ---- Phase 4: Report ------------------------------------------------
        state.phase = "report"
        state.cluster_reports = all_cluster_reports
        try:
            state = await _post_state(client, REPORT_URL, state, REPORT_TIMEOUT)
        except Exception as e:
            log(f"report call failed: {e}")
            # Don't raise — partial results are still useful. Caller can decide.

        # ---- Phase 5: Map (best-effort — failure does NOT fail the pipeline)-
        try:
            state = await _post_state(client, MAP_URL, state, MAP_TIMEOUT)
        except Exception as e:
            log(f"map call failed: {e}")

        # ---- Phase 6: Draft social posts + push to social-media-agent ------
        drafts_loaded = False
        drafts = await _generate_drafts(state)
        if drafts:
            drafts_loaded = await _push_drafts(
                client, state.user_sender_address, state, drafts
            )
            if drafts_loaded:
                log(f"drafts pushed for sender={state.user_sender_address[:24]}…")

    return state, all_cluster_reports, drafts_loaded


async def _handle(ctx: Context, sender: str, text: str, msg_id: str) -> None:
    if not text.strip() or text.strip().lower() in {"help", "?"}:
        await send_chat(ctx, sender, HELP)
        return

    try:
        parsed = await _parse_request(text)
    except Exception as e:
        ctx.logger.exception("parse failed")
        await send_chat(ctx, sender, f"Couldn't parse that — {e}")
        return

    policy = (parsed.get("policy_text") or text).strip()
    location = (parsed.get("location") or "the United States").strip()

    session_id = str(uuid4())
    ctx.logger.info(
        f"session {session_id} starting policy={policy!r} location={location!r}"
    )

    await send_chat(
        ctx,
        sender,
        f"**Policy:** {policy}\n"
        f"**Location:** {location}\n\n"
        f"Step 1/4: extracting the knowledge graph…",
        end_session=False,
    )

    state = SharedAgentState(
        session_id=session_id,
        user_sender_address=sender,
        phase="graph",
        query=text,
        policy_text=policy,
        location=location,
    )

    async def _progress(label: str) -> None:
        await send_chat(ctx, sender, label, end_session=False)

    try:
        state, all_cluster_reports, drafts_loaded = await _run_pipeline(
            state, on_progress=_progress, logger=ctx.logger.warning
        )
    except RuntimeError as e:
        await send_chat(ctx, sender, str(e))
        return
    except Exception as e:
        ctx.logger.exception("pipeline crashed")
        await send_chat(ctx, sender, f"Pipeline crashed: {e}")
        return

    footer = _cluster_chat_footer(all_cluster_reports, drafts_loaded=drafts_loaded)
    if state.final_markdown:
        await send_chat(ctx, sender, state.final_markdown + footer)
    else:
        await send_chat(
            ctx, sender, _fallback_summary(state, all_cluster_reports) + footer
        )


def _cluster_chat_footer(reports: list, drafts_loaded: bool = False) -> str:
    """Markdown footer that points the politician at each cluster's chat handle
    plus the social-media-agent. If drafts_loaded, the social-media-agent has
    pre-baked posts ready and the user can just say "post on twitter"."""
    if not reports:
        return ""
    lines = ["", "---", "", "💬 **Want to dig in?** Each cluster has its own chat agent — ask specific follow-up questions and they'll respond in character as a real person from that group:"]
    for r in reports:
        lines.append(f"- `@cluster-{r.cluster_name}` — speak with a {r.cluster_label.lower()}")
    lines.append("")
    lines.append("_(Or `reset` mid-conversation to swap to a different person.)_")
    lines += ["", "---", ""]
    if drafts_loaded:
        lines += [
            "📣 **Ready to post?** I've drafted a tweet, a Reddit post, and a "
            "Facebook post for you and pre-loaded them on `@social-media-agent`. "
            "Just say:",
            "- `@social-media-agent show drafts` — see all three",
            "- `@social-media-agent post on twitter` — uses the drafted tweet",
            "- `@social-media-agent post on reddit` — uses the drafted reddit post",
            "- `@social-media-agent post on facebook` — uses the drafted facebook post",
            "",
            "$1 per post via Stripe. First time? Connect each platform with "
            "`connect twitter` / `connect reddit` / `connect facebook`.",
        ]
    else:
        lines += [
            "📣 **Ready to act?** Chat `@social-media-agent` to post your "
            "position — Twitter / Reddit / Facebook supported. "
            "$1 via Stripe per post. Tell it the platform + the message.",
        ]
    return "\n".join(lines)


def _fallback_summary(state: SharedAgentState, reports: list) -> str:
    lines = [
        "## Simulation result (raw — report agent unavailable)",
        f"**Policy:** {state.policy_text}",
        f"**Location:** {state.location}",
        "",
    ]
    if not reports:
        lines.append("_No cluster reports came back._")
        return "\n".join(lines)
    overall = sum(r.final_sentiment for r in reports) / len(reports)
    lines.append(f"**Mean sentiment:** {overall:+.2f}")
    lines.append("")
    for r in sorted(reports, key=lambda r: r.final_sentiment):
        s = r.faction_split
        lines.append(
            f"- **{r.cluster_label}** — {r.final_sentiment:+.2f}  "
            f"(support {s.get('support',0):.0%} / oppose {s.get('oppose',0):.0%} / "
            f"neutral {s.get('neutral',0):.0%})"
        )
    return "\n".join(lines)


chat_proto = build_async_chat_proto(_handle)
agent.include(chat_proto, publish_manifest=True)


@agent.on_event("startup")
async def _startup(ctx: Context):
    ctx.logger.info(f"orchestrator online: {agent.address}")
    ctx.logger.info(f"port: {PORT}")
    available = [n for n in cluster_names() if _cluster_url(n)]
    ctx.logger.info(
        f"pipeline: graphrag={GRAPHRAG_URL} env_config={ENV_CONFIG_URL} "
        f"report={REPORT_URL} clusters={len(available)}"
    )


# ---- Web-facing HTTP API (used by the website) ----------------------------
#
# The uagent owns ORCHESTRATOR_PORT (8002) for ASI:1 chat. We run a separate
# FastAPI server on WEB_API_PORT (8000) that lets the website POST /api/run
# and get the full pipeline result back as JSON, no chat protocol involved.

web_app = FastAPI(title="policy-orchestrator-web")
web_app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@web_app.post("/api/run")
async def api_run(payload: dict) -> dict:
    policy_text = (payload.get("policy_text") or "").strip()
    location = (payload.get("location") or "the United States").strip()
    user_address = (payload.get("user_address") or "web-user").strip()

    if not policy_text:
        raise HTTPException(400, "policy_text is required")

    # If the user just pasted "raise wages" we still want to expand to a real
    # policy sentence — re-use the chat parser to do that.
    if len(policy_text) < 60:
        try:
            parsed = await _parse_request(policy_text)
            if parsed.get("policy_text"):
                policy_text = parsed["policy_text"].strip()
            if parsed.get("location") and not payload.get("location"):
                location = parsed["location"].strip()
        except Exception:
            pass  # fall through with the raw text

    session_id = str(uuid4())
    state = SharedAgentState(
        session_id=session_id,
        user_sender_address=user_address,
        phase="graph",
        query=policy_text,
        policy_text=policy_text,
        location=location,
    )

    try:
        state, _reports, drafts_loaded = await _run_pipeline(
            state, on_progress=None, logger=print
        )
    except RuntimeError as e:
        raise HTTPException(500, str(e))
    except Exception as e:
        raise HTTPException(500, f"pipeline crashed: {type(e).__name__}: {e}")

    out = state.model_dump()
    out["map_url"] = f"http://localhost:8888/map/{session_id}"
    out["drafts_loaded"] = drafts_loaded
    return out


@web_app.get("/api/health")
async def api_health() -> dict:
    return {
        "ok": True,
        "clusters_configured": len(_resolve_cluster_urls()),
        "graphrag": GRAPHRAG_URL,
        "env_config": ENV_CONFIG_URL,
        "report": REPORT_URL,
        "map": MAP_URL,
    }


def _start_web_api() -> None:
    uvicorn.run(web_app, host="0.0.0.0", port=WEB_API_PORT, log_level="warning")


if __name__ == "__main__":
    threading.Thread(target=_start_web_api, daemon=True).start()
    print(f"[orchestrator] web API on port {WEB_API_PORT}", file=sys.stderr)
    agent.run()
