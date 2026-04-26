"""Comparison agent — predicted-vs-actual reality check.

Takes the simulated cluster reports from a previous orchestrator run plus the
actual replies that landed on the politician's published social-media post.
Classifies each reply into its closest demographic cluster archetype, computes
per-cluster delta between predicted and actual sentiment, and returns a
plain-language reality-check brief.

Two transports on the same agent (canonical pattern, like the cluster agents):
  - REST `/process` — HTTP A2A; called by the website's dashboard or by
    another agent. Takes `ComparisonRequest`, returns `ComparisonReport`.
  - AgentChatProtocol — direct ASI:1 chat for ad-hoc reality checks.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
load_dotenv(REPO / ".env")

from uagents import Agent, Context  # noqa: E402

from policy_simulator.clusters.definitions import CLUSTERS  # noqa: E402
from shared.asi_one import asi1_chat, asi1_json  # noqa: E402
from shared.chat_proto import build_chat_proto  # noqa: E402
from shared.models import (  # noqa: E402
    ClusterDelta,
    ClusterReport,
    ComparisonReport,
    ComparisonRequest,
)
from shared.registration import register_with_agentverse_sync  # noqa: E402


SEED = os.environ.get("COMPARISON_AGENT_SEED", "comparison-agent-dev-seed")
PORT = int(os.environ.get("COMPARISON_AGENT_PORT", "8009"))

agent = Agent(
    name="comparison-agent",
    seed=SEED,
    port=PORT,
    mailbox=True,
    publish_agent_details=True,
)


# ---- Verdict mapping (kept consistent with report-agent) ------------------


def _verdict(s: float) -> str:
    if s >= 0.5:
        return "Strongly supportive"
    if s >= 0.15:
        return "Supportive"
    if s >= -0.15:
        return "Split"
    if s >= -0.5:
        return "Skeptical"
    return "Strongly opposed"


# ---- Reply classification --------------------------------------------------


def _cluster_catalog() -> str:
    return "\n".join(
        f'- {name}: {c.label} — lens: {c.lens}'
        for name, c in CLUSTERS.items()
    )


CLASSIFY_SYSTEM_TEMPLATE = """You classify a single social-media reply into the
closest demographic cluster archetype, and rate its sentiment toward the
policy under discussion.

Cluster archetypes (use the snake_case key as `cluster`):

{catalog}

Return ONLY:

{{
  "cluster": "<one of the snake_case keys above>",
  "sentiment": <number from -1.0 (strongly opposed) to +1.0 (strongly supportive)>,
  "rationale": "<one short sentence on why this cluster + sentiment>"
}}

If a reply is genuinely off-topic, irrelevant, or generic spam, pick the
cluster that the writer's voice most resembles and set sentiment=0.0.
"""


async def _classify_reply(reply_text: str, policy_summary: str) -> dict:
    sys_prompt = CLASSIFY_SYSTEM_TEMPLATE.format(catalog=_cluster_catalog())
    user_prompt = (
        f"Policy under discussion: {policy_summary}\n\n"
        f"Reply text:\n>>> {reply_text}\n\n"
        f"Classify it."
    )
    return await asi1_json(
        messages=[{"role": "user", "content": user_prompt}],
        system=sys_prompt,
        max_tokens=300,
        temperature=0.2,
    )


# ---- Summary synthesis ----------------------------------------------------


SUMMARY_SYSTEM = """You write a short, sharp "reality check" brief for a
politician who just posted a policy position and now has actual replies.

You're given:
- The policy summary
- Each cluster's PREDICTED sentiment from the simulation
- Each cluster's ACTUAL sentiment, computed from real replies that were
  classified into that cluster archetype
- The signed delta (actual - predicted) and how many replies were mapped to
  each cluster

Return markdown in EXACTLY this shape:

# Reality check: <Policy name in 6 words>

**TL;DR:** <one sentence on overall alignment + biggest surprise. Plain English.>

## Where you read the room right
2-3 sentences naming clusters where the prediction was within 0.15 of the
actual sentiment. Don't quote sentiment numbers; use plain words.

## Where the room read differently
2-3 sentences naming the clusters where actual differed most from predicted —
which way they swung, and what the replies suggest changed.

## What to do about it
3-4 concrete tactical bullets: which constituencies to address differently,
which message frames are working, what amendments would re-engage the
clusters that came in hotter than expected.

Rules:
- NO raw sentiment numbers in the output. Use words: "much more supportive",
  "leans more skeptical", "right where we predicted", etc.
- If a cluster had 0 replies mapped, say so plainly — predictions about that
  group remain unverified.
- Stay under 400 words.
"""


def _alignment_score(deltas: list[ClusterDelta]) -> float:
    """Map per-cluster |delta| to an overall alignment score 0..1.
    Lower deltas → higher alignment. Only counts clusters with replies."""
    measured = [d for d in deltas if d.n_replies_mapped > 0]
    if not measured:
        return 0.0
    avg_abs_delta = sum(abs(d.delta) for d in measured) / len(measured)
    # avg_abs_delta of 0 → 1.0; of 1.0 (max possible) → 0.0
    return max(0.0, min(1.0, 1.0 - avg_abs_delta))


def _direction(delta: float) -> str:
    if abs(delta) < 0.15:
        return "right where we predicted"
    if delta > 0:
        return "more supportive than predicted" if delta > 0.30 else "slightly more supportive than predicted"
    return "more skeptical than predicted" if delta < -0.30 else "slightly more skeptical than predicted"


def _surprise_note(predicted: float, actual: float, delta: float, n: int) -> str:
    if n == 0:
        return "No replies classified to this group — prediction unverified."
    if abs(delta) < 0.15:
        return f"Came in {_direction(delta)} ({_verdict(actual).lower()})."
    return (
        f"Predicted {_verdict(predicted).lower()}; actual reads as "
        f"{_verdict(actual).lower()} — {_direction(delta)}."
    )


# ---- Build the comparison report -------------------------------------------


async def _build_comparison(req: ComparisonRequest, ctx: Context) -> ComparisonReport:
    # Step 1: classify every reply (in parallel where ASI:1 allows).
    import asyncio

    classifications: list[dict] = []
    if req.post_replies:
        async def _classify(r):
            try:
                c = await _classify_reply(r.text, req.policy_summary)
                return {
                    "cluster": str(c.get("cluster", "")).strip(),
                    "sentiment": float(c.get("sentiment", 0.0)),
                }
            except Exception as e:
                ctx.logger.warning(f"classify failed: {e}")
                return None

        results = await asyncio.gather(*(_classify(r) for r in req.post_replies))
        classifications = [c for c in results if c]

    # Step 2: group classified replies by cluster.
    by_cluster: dict[str, list[float]] = {}
    for c in classifications:
        by_cluster.setdefault(c["cluster"], []).append(c["sentiment"])

    # Step 3: per-cluster delta.
    deltas: list[ClusterDelta] = []
    for r in req.cluster_reports:
        replies = by_cluster.get(r.cluster_name, [])
        n = len(replies)
        if n > 0:
            actual = sum(replies) / n
        else:
            actual = 0.0
        delta = (actual - r.final_sentiment) if n > 0 else 0.0
        deltas.append(
            ClusterDelta(
                cluster_name=r.cluster_name,
                cluster_label=r.cluster_label,
                predicted_sentiment=r.final_sentiment,
                predicted_verdict=_verdict(r.final_sentiment),
                actual_sentiment=actual,
                actual_verdict=_verdict(actual) if n > 0 else "Unverified",
                delta=delta,
                n_replies_mapped=n,
                surprise_note=_surprise_note(r.final_sentiment, actual, delta, n),
            )
        )

    # Step 4: overall alignment + biggest surprise.
    alignment = _alignment_score(deltas)
    measured = [d for d in deltas if d.n_replies_mapped > 0]
    biggest_surprise = "No replies classified yet — comparison is unverified."
    if measured:
        worst = max(measured, key=lambda d: abs(d.delta))
        biggest_surprise = (
            f"{worst.cluster_label} came in {_direction(worst.delta)} "
            f"(predicted {worst.predicted_verdict.lower()}, actual reads as "
            f"{worst.actual_verdict.lower()})."
        )

    # Step 5: synthesize the markdown brief via ASI:1.
    delta_block = "\n".join(
        f"- {d.cluster_label} ({d.cluster_name}): predicted {d.predicted_verdict}, "
        f"actual {d.actual_verdict if d.n_replies_mapped else 'no replies'}, "
        f"delta {d.delta:+.2f}, {d.n_replies_mapped} replies → {d.surprise_note}"
        for d in deltas
    )
    user_prompt = (
        f"Policy: {req.policy_summary}\n\n"
        f"Total replies analyzed: {len(req.post_replies)}\n"
        f"Overall alignment: {alignment:.2f} (0=way off, 1=spot on)\n"
        f"Biggest surprise: {biggest_surprise}\n\n"
        f"Per-cluster deltas:\n{delta_block}\n\n"
        f"Now write the reality-check brief in the format I specified."
    )
    try:
        markdown = await asi1_chat(
            messages=[{"role": "user", "content": user_prompt}],
            system=SUMMARY_SYSTEM,
            max_tokens=1100,
            temperature=0.4,
        )
    except Exception as e:
        ctx.logger.exception("summary synthesis failed")
        markdown = (
            f"# Reality check (synthesis failed)\n\n"
            f"Got {len(req.post_replies)} replies; alignment {alignment:.2f}. "
            f"Biggest surprise: {biggest_surprise}\n\n"
            f"Synthesis error: {e}"
        )

    return ComparisonReport(
        session_id=req.session_id,
        overall_alignment=alignment,
        cluster_deltas=deltas,
        biggest_surprise=biggest_surprise,
        summary_markdown=markdown,
    )


# ---- REST endpoint ---------------------------------------------------------


@agent.on_rest_post("/process", ComparisonRequest, ComparisonReport)
async def _process(ctx: Context, req: ComparisonRequest) -> ComparisonReport:
    ctx.logger.info(
        f"comparison request session={req.session_id} "
        f"clusters={len(req.cluster_reports)} replies={len(req.post_replies)}"
    )
    report = await _build_comparison(req, ctx)
    ctx.logger.info(
        f"comparison done session={req.session_id} "
        f"alignment={report.overall_alignment:.2f}"
    )
    return report


# ---- Direct chat -----------------------------------------------------------


HELP = """Hey — I'm the **reality-check agent**. I take a finished policy
simulation and the actual replies on what you posted, and tell you where the
predictions matched reality vs. where the room read differently.

I'm normally invoked from your campaign dashboard once replies have rolled in
on a posted position. You can also call me programmatically via my REST
`/process` endpoint with a `ComparisonRequest` payload."""


async def _on_chat(ctx: Context, sender: str, text: str) -> str:
    if not text.strip():
        return HELP
    return (
        HELP
        + "\n\nFor an ad-hoc check: open the campaign toolbox at /dashboard/<session-id> "
        "after your post has gathered replies — I'll surface the deltas there."
    )


chat_proto = build_chat_proto(_on_chat)
agent.include(chat_proto, publish_manifest=True)


@agent.on_event("startup")
async def _startup(ctx: Context):
    ctx.logger.info(f"comparison-agent online on port {PORT}: {agent.address}")
    ctx.logger.info(f"REST endpoint: http://127.0.0.1:{PORT}/process")


register_with_agentverse_sync(
    agent,
    seed=SEED,
    name="comparison-agent",
    description=(
        "Reality-check agent. Compares simulated demographic-cluster sentiment "
        "predictions against actual replies on a published social-media post. "
        "Returns a per-cluster delta + plain-language brief on where the "
        "campaign read the room right and where reality diverged."
    ),
)


if __name__ == "__main__":
    agent.run()
