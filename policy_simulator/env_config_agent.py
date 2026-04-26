"""Environment Config agent — picks clusters + sim params for a policy.

HTTP A2A: exposes POST /process taking SharedAgentState, returns updated state.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from uagents import Agent, Context  # noqa: E402

from policy_simulator.clusters.definitions import CLUSTERS, cluster_names  # noqa: E402
from shared.asi_one import asi1_json  # noqa: E402
from shared.chat_proto import build_chat_proto  # noqa: E402
from shared.models import SharedAgentState  # noqa: E402
from shared.registration import register_with_agentverse_sync  # noqa: E402


SEED = os.environ.get("ENV_CONFIG_AGENT_SEED", "env-config-agent-dev-seed")
PORT = int(os.environ.get("ENV_CONFIG_AGENT_PORT", "8004"))

DEFAULT_PERSONAS = int(os.environ.get("SIM_DEFAULT_PERSONAS_PER_CLUSTER", "20"))
DEFAULT_ROUNDS = int(os.environ.get("SIM_DEFAULT_ROUNDS", "6"))


agent = Agent(
    name="env-config-agent",
    seed=SEED,
    port=PORT,
    mailbox=True,
    publish_agent_details=True,
)


def _cluster_catalog() -> str:
    return "\n".join(
        f"- {name}: {c.label} — lens: {c.lens}" for name, c in CLUSTERS.items()
    )


CONFIG_SYSTEM_TEMPLATE = """You configure a policy-reaction simulation. You see
a policy summary, location, and affected populations. Pick which demographic
clusters should run a simulation, and set the parameters.

Available clusters (use these exact snake_case keys):
{catalog}

Return ONLY this JSON:

{{
  "selected_clusters": ["<cluster_name>", ...],
  "n_personas": <int 10-30>,
  "n_rounds": <int 3-8>,
  "news_post": "<one realistic 1-2 sentence headline>",
  "rationale": "<one sentence>"
}}

Pick 3-7 clusters. Skip ones with negligible exposure. n_personas default 20;
n_rounds default 6. news_post should sound like a real social-media headline.
"""


def _coerce(raw: dict, fallback_news: str) -> dict:
    valid = set(cluster_names())
    selected = [c for c in (raw.get("selected_clusters") or []) if c in valid]
    if not selected:
        selected = list(valid)
    try:
        n_personas = int(raw.get("n_personas") or DEFAULT_PERSONAS)
    except (TypeError, ValueError):
        n_personas = DEFAULT_PERSONAS
    try:
        n_rounds = int(raw.get("n_rounds") or DEFAULT_ROUNDS)
    except (TypeError, ValueError):
        n_rounds = DEFAULT_ROUNDS
    return {
        "selected_clusters": selected,
        "n_personas": max(5, min(40, n_personas)),
        "n_rounds": max(2, min(10, n_rounds)),
        "news_post": ((raw.get("news_post") or fallback_news).strip() or fallback_news)[:280],
        "rationale": (raw.get("rationale") or "")[:240],
    }


@agent.on_rest_post("/process", SharedAgentState, SharedAgentState)
async def _process(ctx: Context, req: SharedAgentState) -> SharedAgentState:
    state = req
    ctx.logger.info(
        f"config request session={state.session_id} pops={len(state.affected_populations)}"
    )
    try:
        sys_prompt = CONFIG_SYSTEM_TEMPLATE.format(catalog=_cluster_catalog())
        pops_block = (
            "\n".join(
                f"- {p.label} (impact {p.magnitude:+.2f}) — {p.reason}"
                for p in state.affected_populations
            )
            or "(none specified)"
        )
        user_prompt = (
            f"Policy summary: {state.summary}\n\n"
            f"Full policy text: {state.policy_text}\n\n"
            f"Location: {state.location}\n\n"
            f"Affected populations:\n{pops_block}\n\n"
            f"Return the simulation config JSON."
        )
        raw = await asi1_json(
            messages=[{"role": "user", "content": user_prompt}],
            system=sys_prompt,
            max_tokens=900,
            temperature=0.3,
        )
        cfg = _coerce(
            raw, fallback_news=f"New policy proposed in {state.location}: {state.summary}"
        )
        state.selected_clusters = cfg["selected_clusters"]
        state.n_personas = cfg["n_personas"]
        state.n_rounds = cfg["n_rounds"]
        state.news_post = cfg["news_post"]
        state.rationale = cfg["rationale"]
        state.phase = "cluster"
    except Exception as e:
        ctx.logger.exception("config generation failed")
        state.error = f"env_config failed: {e}"
        state.phase = "error"

    ctx.logger.info(
        f"config done session={state.session_id} clusters={state.selected_clusters} "
        f"n_personas={state.n_personas}"
    )
    return state


async def _on_chat(ctx: Context, sender: str, text: str) -> str:
    if not text.strip():
        return (
            "Hey — I configure simulation runs. Tell me a policy + location "
            "(e.g. 'configure $25 minimum wage in San Jose') and I'll pick "
            "which demographic clusters to simulate, plus the run parameters."
        )
    pseudo = SharedAgentState(
        session_id="chat",
        user_sender_address=sender,
        phase="config",
        policy_text=text,
        location="the United States",
        summary=text[:200],
        affected_populations=[],
    )
    try:
        sys_prompt = CONFIG_SYSTEM_TEMPLATE.format(catalog=_cluster_catalog())
        user_prompt = (
            f"Policy: {text}\n\n"
            f"Location: {pseudo.location}\n\n"
            f"Return the simulation config JSON."
        )
        raw = await asi1_json(
            messages=[{"role": "user", "content": user_prompt}],
            system=sys_prompt,
            max_tokens=900,
            temperature=0.3,
        )
        cfg = _coerce(raw, fallback_news=f"Policy under consideration: {text[:120]}")
    except Exception as e:
        return f"Couldn't generate config: {e}"
    lines = [
        "## Simulation config",
        f"**Clusters to simulate ({len(cfg['selected_clusters'])}):** {', '.join(cfg['selected_clusters'])}",
        f"**Personas per cluster:** {cfg['n_personas']}",
        f"**Rounds:** {cfg['n_rounds']}",
        f"**News post:** {cfg['news_post']}",
        f"**Rationale:** {cfg['rationale']}",
    ]
    return "\n".join(lines)


chat_proto = build_chat_proto(_on_chat)
agent.include(chat_proto, publish_manifest=True)


@agent.on_event("startup")
async def _startup(ctx: Context):
    ctx.logger.info(f"env-config-agent online on port {PORT}: {agent.address}")
    ctx.logger.info(f"REST endpoint: http://127.0.0.1:{PORT}/process")


register_with_agentverse_sync(
    agent,
    seed=SEED,
    name="env-config-agent",
    description=(
        "Simulation configurator. Picks which demographic clusters to simulate "
        "for a given policy + location, with persona and round counts."
    ),
)


if __name__ == "__main__":
    agent.run()
