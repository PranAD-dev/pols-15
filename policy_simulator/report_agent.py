"""Report agent — synthesizes the final policy decision brief.

HTTP A2A: exposes POST /process taking SharedAgentState (with full
cluster_reports filled in), returns state with final_markdown set.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from uagents import Agent, Context  # noqa: E402

from shared.asi_one import asi1_chat  # noqa: E402
from shared.chat_proto import build_chat_proto  # noqa: E402
from shared.models import SharedAgentState  # noqa: E402
from shared.registration import register_with_agentverse_sync  # noqa: E402


SEED = os.environ.get("REPORT_AGENT_SEED", "report-agent-dev-seed")
PORT = int(os.environ.get("REPORT_AGENT_PORT", "8005"))

agent = Agent(
    name="report-agent",
    seed=SEED,
    port=PORT,
    mailbox=True,
    publish_agent_details=True,
)


REPORT_SYSTEM = """You write a short, sharp policy decision brief for a busy
politician. Plain language throughout. No raw sentiment numbers in the output.

Use this verdict mapping per cluster (don't show the number — just use the label):
  final_sentiment >= +0.50  →  "Strongly supportive"
  +0.15 to +0.50            →  "Supportive"
  -0.15 to +0.15            →  "Split" / "On the fence"
  -0.50 to -0.15            →  "Skeptical"
  <= -0.50                  →  "Strongly opposed"

Output markdown in EXACTLY this shape:

# <Policy name in 6 words>

**TL;DR:** <one sentence on likely reception + the dominant tension. Plain English. No numbers.>

## How each group reacts

(For EACH cluster in the simulation results, write a section. Order them
from most opposed to most supportive — this is the natural narrative arc
from "where the resistance is" to "where the energy is.")

### <Cluster label>: <verdict>

<2-3 plain-language sentences: what they care about, why they feel this way,
what their core hope or fear is. Make it feel human, not statistical.
First-person framing where it helps.>

> "<one verbatim quote from this cluster's sample_posts that best captures
the group's voice>"

## Stakeholder map
- **Pushing:** <who's behind this and why>
- **Squeezed:** <who bears the cost>
- **Enforcing:** <who has to implement / regulate>

## What to do about it
- 3-4 concrete tactical bullets: outreach targets, message frames, carve-outs
or amendments that would soften opposition without gutting the policy.

Rules:
- The cluster verdict and TL;DR must be in plain language. NO "+0.42" or
  "sentiment of X" or "N% favor" — that reads like jargon to a busy reader.
- The quote must be VERBATIM from sample_posts. Don't paraphrase.
- Pick the quote that most genuinely captures that group's voice — gritty,
  specific, real. Avoid bland or generic quotes.
- Be specific. No fluff. No invented dollar figures or vote counts.
- Stay under 500 words total.
"""


def _build_user_prompt(state: SharedAgentState) -> str:
    pops_block = (
        "\n".join(
            f"- {p.label} (impact {p.magnitude:+.2f}): {p.reason}"
            for p in state.affected_populations
        )
        or "(none)"
    )
    entities_block = (
        "\n".join(f"- {e.name} ({e.type}): {e.description}" for e in state.entities)
        or "(none)"
    )
    blocks = []
    for r in state.cluster_reports:
        sample = "\n".join(
            f'      - "{p.text}" (sent {p.sentiment:+.2f})' for p in r.sample_posts[:3]
        )
        blocks.append(
            f"- **{r.cluster_label}** ({r.cluster_name})\n"
            f"  - n_personas: {r.n_personas}, n_rounds: {r.n_rounds}\n"
            f"  - sentiment trajectory: {r.sentiment_trajectory}\n"
            f"  - final sentiment: {r.final_sentiment:+.2f}\n"
            f"  - faction split: {json.dumps(r.faction_split)}\n"
            f"  - dominant arguments:\n"
            + "\n".join(f"      - {a}" for a in r.dominant_arguments)
            + (f"\n  - sample posts:\n{sample}" if sample else "")
        )
    cluster_block = "\n".join(blocks) or "(no cluster reports)"

    return (
        f"## Policy\n{state.policy_text}\n\n"
        f"## Summary\n{state.summary}\n\n"
        f"## Location\n{state.location}\n\n"
        f"## Entities\n{entities_block}\n\n"
        f"## Affected populations\n{pops_block}\n\n"
        f"## Cluster simulation reports\n{cluster_block}\n\n"
        f"Now write the decision brief in the format I specified."
    )


@agent.on_rest_post("/process", SharedAgentState, SharedAgentState)
async def _process(ctx: Context, req: SharedAgentState) -> SharedAgentState:
    state = req
    ctx.logger.info(
        f"report request session={state.session_id} clusters={len(state.cluster_reports)}"
    )
    try:
        markdown = await asi1_chat(
            messages=[{"role": "user", "content": _build_user_prompt(state)}],
            system=REPORT_SYSTEM,
            max_tokens=1400,
            temperature=0.5,
        )
        state.final_markdown = markdown
        state.phase = "done"
    except Exception as e:
        ctx.logger.exception("report synthesis failed")
        state.error = f"report failed: {e}"
        state.phase = "error"

    ctx.logger.info(
        f"report done session={state.session_id} chars={len(state.final_markdown)}"
    )
    return state


async def _on_chat(ctx: Context, sender: str, text: str) -> str:
    if not text.strip():
        return (
            "Hey — I synthesize cluster simulation results into a policy brief. "
            "I'm normally called by the orchestrator at the end of a run, but "
            "you can also paste a description of cluster sentiments at me and "
            "I'll write a brief from that."
        )
    try:
        return await asi1_chat(
            messages=[{"role": "user", "content": text}],
            system=(
                "You are a policy analyst. The user is sketching cluster simulation "
                "results in free-form text. Write a tight markdown brief (under 350 "
                "words) summarizing likely reception, dominant tensions, and "
                "recommended outreach. Be specific."
            ),
            max_tokens=1100,
            temperature=0.5,
        )
    except Exception as e:
        return f"Couldn't synthesize: {e}"


chat_proto = build_chat_proto(_on_chat)
agent.include(chat_proto, publish_manifest=True)


@agent.on_event("startup")
async def _startup(ctx: Context):
    ctx.logger.info(f"report-agent online on port {PORT}: {agent.address}")
    ctx.logger.info(f"REST endpoint: http://127.0.0.1:{PORT}/process")


register_with_agentverse_sync(
    agent,
    seed=SEED,
    name="report-agent",
    description=(
        "Decision-brief synthesizer. Turns cluster simulation reports + a "
        "knowledge graph into a markdown brief for a policymaker."
    ),
)


if __name__ == "__main__":
    agent.run()
