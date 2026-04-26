"""GraphRAG agent — extracts a knowledge graph from policy text.

Canonical HTTP A2A pattern: exposes POST /process taking SharedAgentState as
JSON, returns updated state. The orchestrator calls it directly via httpx.
No mailbox involved — inter-agent comms stay on localhost for low latency.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from uagents import Agent, Context  # noqa: E402

from shared.asi_one import asi1_json  # noqa: E402
from shared.chat_proto import build_chat_proto  # noqa: E402
from shared.models import (  # noqa: E402
    AffectedPopulation,
    Entity,
    Relationship,
    SharedAgentState,
)
from shared.registration import register_with_agentverse_sync  # noqa: E402


SEED = os.environ.get("GRAPHRAG_AGENT_SEED", "graphrag-agent-dev-seed")
PORT = int(os.environ.get("GRAPHRAG_AGENT_PORT", "8003"))

agent = Agent(
    name="graphrag-agent",
    seed=SEED,
    port=PORT,
    mailbox=True,
    publish_agent_details=True,
)


GRAPHRAG_SYSTEM = """You extract a knowledge graph from a policy proposal so a
downstream simulator can model who is affected and how. Read the policy and
return ONLY this JSON:

{
  "summary": "<1-2 sentence summary>",
  "entities": [
    {"name": "<short>", "type": "stakeholder|agency|demographic|org|concept", "description": "<one sentence>"},
    ...
  ],
  "relationships": [
    {"source": "<name>", "target": "<name>", "relation": "affects|regulates|funds|competes_with|depends_on|benefits|burdens"},
    ...
  ],
  "affected_populations": [
    {"label": "<demographic>", "magnitude": <-1.0..+1.0>, "reason": "<one sentence>"},
    ...
  ]
}

5-12 entities; 5-12 relationships; 4-8 populations. Realistic magnitudes; no fabricated stats.
"""


def _coerce_entities(raw: list) -> list[Entity]:
    out = []
    for e in raw or []:
        try:
            out.append(
                Entity(
                    name=str(e.get("name", "?"))[:80],
                    type=str(e.get("type", "concept"))[:32],
                    description=str(e.get("description", ""))[:240],
                )
            )
        except Exception:
            pass
    return out


def _coerce_relationships(raw: list) -> list[Relationship]:
    out = []
    for r in raw or []:
        try:
            out.append(
                Relationship(
                    source=str(r.get("source", "?"))[:80],
                    target=str(r.get("target", "?"))[:80],
                    relation=str(r.get("relation", "affects"))[:32],
                )
            )
        except Exception:
            pass
    return out


def _coerce_populations(raw: list) -> list[AffectedPopulation]:
    out = []
    for p in raw or []:
        try:
            mag = float(p.get("magnitude", 0.0))
        except (TypeError, ValueError):
            mag = 0.0
        mag = max(-1.0, min(1.0, mag))
        try:
            out.append(
                AffectedPopulation(
                    label=str(p.get("label", "?"))[:80],
                    magnitude=mag,
                    reason=str(p.get("reason", ""))[:280],
                )
            )
        except Exception:
            pass
    return out


@agent.on_rest_post("/process", SharedAgentState, SharedAgentState)
async def _process(ctx: Context, req: SharedAgentState) -> SharedAgentState:
    state = req
    ctx.logger.info(
        f"graph request session={state.session_id} location={state.location!r}"
    )
    try:
        raw = await asi1_json(
            messages=[
                {
                    "role": "user",
                    "content": f"Policy in the context of {state.location}:\n\n>>> {state.policy_text or state.query}\n\nReturn the JSON.",
                }
            ],
            system=GRAPHRAG_SYSTEM,
            max_tokens=2500,
            temperature=0.4,
        )
        state.summary = str(raw.get("summary", ""))[:500]
        state.entities = _coerce_entities(raw.get("entities") or [])
        state.relationships = _coerce_relationships(raw.get("relationships") or [])
        state.affected_populations = _coerce_populations(
            raw.get("affected_populations") or []
        )
        state.phase = "config"
    except Exception as e:
        ctx.logger.exception("graph extraction failed")
        state.error = f"graphrag failed: {e}"
        state.phase = "error"

    ctx.logger.info(
        f"graph done session={state.session_id} entities={len(state.entities)} "
        f"pops={len(state.affected_populations)}"
    )
    return state


def _format_md(raw: dict) -> str:
    lines = ["## Knowledge graph", ""]
    if raw.get("summary"):
        lines += [f"**Summary:** {raw['summary']}", ""]
    lines.append("### Entities")
    for e in raw.get("entities", []) or []:
        lines.append(f"- **{e.get('name','?')}** _({e.get('type','?')})_ — {e.get('description','')}")
    lines += ["", "### Relationships"]
    for r in raw.get("relationships", []) or []:
        lines.append(f"- {r.get('source','?')} **{r.get('relation','affects')}** {r.get('target','?')}")
    lines += ["", "### Affected populations"]
    for p in raw.get("affected_populations", []) or []:
        try:
            mag = float(p.get("magnitude", 0))
        except (TypeError, ValueError):
            mag = 0
        lines.append(f"- **{p.get('label','?')}** (impact {mag:+.2f}) — {p.get('reason','')}")
    return "\n".join(lines)


async def _on_chat(ctx: Context, sender: str, text: str) -> str:
    if not text.strip():
        return (
            "Hey — I extract a knowledge graph from policy text. Send me a "
            "policy proposal and I'll return stakeholders, relationships, and "
            "affected populations as markdown."
        )
    try:
        raw = await asi1_json(
            messages=[
                {
                    "role": "user",
                    "content": f"Policy:\n>>> {text}\n\nReturn the JSON.",
                }
            ],
            system=GRAPHRAG_SYSTEM,
            max_tokens=2500,
            temperature=0.4,
        )
    except Exception as e:
        return f"Couldn't extract a graph: {e}"
    return _format_md(raw)


chat_proto = build_chat_proto(_on_chat)
agent.include(chat_proto, publish_manifest=True)


@agent.on_event("startup")
async def _startup(ctx: Context):
    ctx.logger.info(f"graphrag-agent online on port {PORT}: {agent.address}")
    ctx.logger.info(f"REST endpoint: http://127.0.0.1:{PORT}/process")


register_with_agentverse_sync(
    agent,
    seed=SEED,
    name="graphrag-agent",
    description=(
        "Knowledge-graph extractor for policy proposals. Send me a policy and "
        "I return stakeholders, agencies, relationships, and affected populations."
    ),
)


if __name__ == "__main__":
    agent.run()
