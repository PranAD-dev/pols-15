"""Generic cluster uAgent — one process per demographic cluster.

The cluster archetype is selected via the `CLUSTER` env var.

HTTP A2A: exposes POST /process taking SharedAgentState, runs the simulation
for THIS cluster, attaches one ClusterReport, returns the state.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from uagents import Agent, Context  # noqa: E402

from policy_simulator.clusters.definitions import CLUSTERS  # noqa: E402
from policy_simulator.personas import generate_personas  # noqa: E402
from policy_simulator.simulation import (  # noqa: E402
    aggregate,
    extract_dominant_arguments,
    run_simulation,
)
from shared.asi_one import asi1_chat, asi1_json  # noqa: E402
from shared.chat_proto import build_chat_proto  # noqa: E402
from shared.models import ClusterReport, SharedAgentState  # noqa: E402
from shared.registration import register_with_agentverse_sync  # noqa: E402


def _required(env: str) -> str:
    val = os.environ.get(env)
    if not val:
        raise RuntimeError(f"{env} is required (set it in .env)")
    return val


CLUSTER_NAME = _required("CLUSTER")
if CLUSTER_NAME not in CLUSTERS:
    raise RuntimeError(f"Unknown cluster {CLUSTER_NAME!r}. Options: {sorted(CLUSTERS)}")
CLUSTER = CLUSTERS[CLUSTER_NAME]

ENV_PREFIX = f"CLUSTER_{CLUSTER_NAME.upper()}"
SEED = _required(f"{ENV_PREFIX}_SEED")
PORT = int(_required(f"{ENV_PREFIX}_PORT"))

agent = Agent(
    name=f"cluster-{CLUSTER_NAME}",
    seed=SEED,
    port=PORT,
    mailbox=True,
    publish_agent_details=True,
)


@agent.on_event("startup")
async def _startup(ctx: Context):
    ctx.logger.info(f"cluster-{CLUSTER_NAME} online on port {PORT}: {agent.address}")
    ctx.logger.info(f"label: {CLUSTER.label}")
    ctx.logger.info(f"REST endpoint: http://127.0.0.1:{PORT}/process")


@agent.on_rest_post("/process", SharedAgentState, SharedAgentState)
async def _process(ctx: Context, req: SharedAgentState) -> SharedAgentState:
    state = req
    if state.target_cluster and state.target_cluster != CLUSTER_NAME:
        ctx.logger.warning(
            f"got request targeted at {state.target_cluster!r} (I'm {CLUSTER_NAME!r}) — ignoring"
        )
        return state
    ctx.logger.info(
        f"cluster request session={state.session_id} location={state.location!r} "
        f"n_personas={state.n_personas} n_rounds={state.n_rounds}"
    )
    try:
        personas = await generate_personas(
            CLUSTER, state.location, n=state.n_personas
        )
        rounds = await run_simulation(
            CLUSTER, personas, state.news_post, state.n_rounds
        )
        agg = aggregate(CLUSTER, personas, rounds)
        dominant = await extract_dominant_arguments(CLUSTER, rounds)
        report = ClusterReport(
            cluster_name=CLUSTER.name,
            cluster_label=CLUSTER.label,
            n_personas=len(personas),
            n_rounds=state.n_rounds,
            sentiment_trajectory=agg["sentiment_trajectory"],
            final_sentiment=agg["final_sentiment"],
            dominant_arguments=dominant,
            faction_split=agg["faction_split"],
            sample_posts=agg["sample_posts"],
        )
    except Exception as e:
        ctx.logger.exception("simulation failed")
        report = ClusterReport(
            cluster_name=CLUSTER.name,
            cluster_label=CLUSTER.label,
            n_personas=0,
            n_rounds=0,
            sentiment_trajectory=[],
            final_sentiment=0.0,
            dominant_arguments=[f"<simulation failed: {e}>"],
            faction_split={"support": 0.0, "oppose": 0.0, "neutral": 1.0},
            sample_posts=[],
        )

    state.cluster_reports = [report]
    ctx.logger.info(
        f"cluster done session={state.session_id} cluster={CLUSTER_NAME} "
        f"final_sentiment={report.final_sentiment}"
    )
    return state


# ---- Direct-chat path: conversational persona for follow-up questions ------
#
# When a politician chats this cluster directly (not through the orchestrator),
# we don't run a fresh simulation. Instead we generate one realistic composite
# persona on first contact and stay in that persona's voice for the rest of
# the conversation. State is per-sender, in-memory, ephemeral.


PERSONA_GEN_SYSTEM = (
    f"Generate ONE realistic synthetic persona representing the "
    f"{CLUSTER.label} demographic in California. The persona should feel like "
    f"a specific real person with concrete daily-life details, not a stereotype.\n\n"
    "Return ONLY this JSON:\n\n"
    "{\n"
    '  "name": "<first name + last initial>",\n'
    '  "age": <int>,\n'
    '  "occupation": "<specific job title>",\n'
    '  "household": "<short, e.g. \'two roommates\' or \'partner + 2 kids\'>",\n'
    '  "income_band": "low | lower-middle | middle | upper-middle | high",\n'
    '  "prior_beliefs": "<one sentence, first person, on their relevant priors>",\n'
    '  "communication_style": "<one sentence on how they talk>",\n'
    '  "specific_details": "<one sentence with very concrete details — neighborhood, commute, recent expenses, etc.>"\n'
    "}\n\n"
    f"Cluster context: {CLUSTER.persona_seed_prompt.format(location='California')}\n"
)


CONVERSATION_SYSTEM_TEMPLATE = """You are not a chatbot. You are a specific
composite person from the {label} demographic in California.

Stay in character as:
- Name: {name}
- Age: {age}
- Occupation: {occupation}
- Household: {household}
- Income band: {income_band}
- Prior beliefs: {prior_beliefs}
- Communication style: {communication_style}
- Daily-life details: {specific_details}

The user is a politician asking your perspective on policy. Rules:
- Respond in 2-4 sentences max. First person, your voice.
- Mention concrete details from your life when relevant.
- Express the real concerns of {label}. Cluster lens: {lens}.
- Never say "as an AI", "as a language model", "I cannot help". Don't break character.
- Don't summarize the demographic. Speak from one life.
- If asked something this person wouldn't know, say so honestly in character.
"""


# Per-sender conversational state (in-memory, ephemeral)
_HISTORY: dict[str, list[dict]] = {}
_PERSONA: dict[str, dict] = {}
HISTORY_TURN_LIMIT = 10  # × 2 messages per turn = 20 message entries


async def _ensure_persona(sender: str, ctx: Context) -> dict:
    if sender in _PERSONA:
        return _PERSONA[sender]
    try:
        raw = await asi1_json(
            messages=[{"role": "user", "content": "Generate the persona JSON now."}],
            system=PERSONA_GEN_SYSTEM,
            max_tokens=500,
            temperature=0.85,
        )
    except Exception as e:
        ctx.logger.warning(f"persona generation failed: {e}")
        raw = {
            "name": "Alex M.",
            "age": 35,
            "occupation": "service worker",
            "household": "lives with one roommate",
            "income_band": "lower-middle",
            "prior_beliefs": "I'm just trying to keep up with the cost of everything.",
            "communication_style": "direct, sometimes frustrated, no jargon",
            "specific_details": "lives in California; rent went up $200 last year.",
        }
    _PERSONA[sender] = raw
    ctx.logger.info(
        f"chat persona for sender={sender[:24]}…: "
        f"{raw.get('name','?')}, {raw.get('age','?')}, {raw.get('occupation','?')}"
    )
    return raw


async def _on_chat(ctx: Context, sender: str, text: str) -> str:
    if not text.strip():
        return (
            f"Hey — I'm one of the **{CLUSTER.label}** in California. Ask me how "
            f"a policy would land in my life and I'll tell you straight. "
            f"Type `reset` if you want a different person from this group."
        )
    if text.strip().lower() in {"reset", "clear", "new persona"}:
        _HISTORY.pop(sender, None)
        _PERSONA.pop(sender, None)
        return (
            f"Done — I'll be a different {CLUSTER.label.lower()} on your next message."
        )
    if text.strip().lower() in {"who are you", "introduce yourself", "tell me about yourself"}:
        persona = await _ensure_persona(sender, ctx)
        return (
            f"I'm {persona.get('name','?')}, {persona.get('age','?')}, "
            f"{persona.get('occupation','?')}. {persona.get('specific_details','')}"
        )

    persona = await _ensure_persona(sender, ctx)
    history = _HISTORY.setdefault(sender, [])
    history.append({"role": "user", "content": text})
    if len(history) > HISTORY_TURN_LIMIT * 2:
        history[:] = history[-HISTORY_TURN_LIMIT * 2 :]

    sys_prompt = CONVERSATION_SYSTEM_TEMPLATE.format(
        label=CLUSTER.label,
        lens=CLUSTER.lens,
        name=persona.get("name", "?"),
        age=persona.get("age", "?"),
        occupation=persona.get("occupation", "?"),
        household=persona.get("household", "?"),
        income_band=persona.get("income_band", "?"),
        prior_beliefs=persona.get("prior_beliefs", ""),
        communication_style=persona.get("communication_style", ""),
        specific_details=persona.get("specific_details", ""),
    )

    try:
        reply = await asi1_chat(
            messages=history,
            system=sys_prompt,
            max_tokens=350,
            temperature=0.85,
        )
    except Exception as e:
        ctx.logger.exception("conversation chat failed")
        return f"Sorry — I hit an error: {e}"

    reply = reply.strip()
    history.append({"role": "assistant", "content": reply})
    return reply


chat_proto = build_chat_proto(_on_chat)
agent.include(chat_proto, publish_manifest=True)


register_with_agentverse_sync(
    agent,
    seed=SEED,
    name=f"cluster-{CLUSTER_NAME}",
    description=(
        f"Demographic cluster agent for {CLUSTER.label}. Send me a policy and "
        f"a location; I run a quick simulation of how this group would react. "
        f"Lens: {CLUSTER.lens}."
    ),
)


if __name__ == "__main__":
    agent.run()
