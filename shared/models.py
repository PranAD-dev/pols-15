"""Shared message envelope for the multi-agent pipeline.

Canonical Fetch.ai pattern: instead of typed request/reply pairs per sub-agent,
every inter-agent message uses the same `SharedAgentState` model. Sub-agents
read what they need, fill in their contribution, and send the whole envelope
back. The orchestrator routes by inspecting `phase` and accumulates state
across the pipeline.

Pipeline stages (value of `phase` field on the message):
  - "graph"     orchestrator → graphrag        : extract entities/relationships
  - "config"    orchestrator → env_config      : pick clusters + sim params
  - "cluster"   orchestrator → cluster_agent   : run one cluster's simulation
  - "report"    orchestrator → report          : synthesize the final brief

When a sub-agent replies, it advances `phase` to the next stage as a hint to
the orchestrator (e.g. graphrag sets phase="config" before sending back).
"""
from __future__ import annotations

from uagents import Model


# ---- Auxiliary types reused as fields on SharedAgentState -------------------


class Entity(Model):
    name: str
    type: str  # stakeholder | agency | demographic | org | concept
    description: str


class Relationship(Model):
    source: str
    target: str
    relation: str  # affects | regulates | funds | competes_with | depends_on | benefits | burdens


class AffectedPopulation(Model):
    label: str
    magnitude: float  # -1 (severely harmed) .. +1 (strongly benefits)
    reason: str


class PersonaPost(Model):
    persona_id: str
    persona_label: str
    round: int
    sentiment: float
    text: str


class ClusterReport(Model):
    cluster_name: str
    cluster_label: str
    n_personas: int
    n_rounds: int
    sentiment_trajectory: list[float]
    final_sentiment: float
    dominant_arguments: list[str]
    faction_split: dict[str, float]
    sample_posts: list[PersonaPost]


# ---- The single envelope passed between every agent in the pipeline ---------


class SharedAgentState(Model):
    """Envelope carried through the pipeline by every inter-agent message."""

    # Routing / session
    session_id: str
    user_sender_address: str
    phase: str  # "graph" | "config" | "cluster" | "report" | "done" | "error"
    target_cluster: str = ""  # only set when phase="cluster" — picks which archetype

    # User input (set by orchestrator before phase=graph)
    query: str = ""
    policy_text: str = ""
    location: str = "the United States"

    # GraphRAG output (filled by graphrag-agent when it sets phase=config)
    summary: str = ""
    entities: list[Entity] = []
    relationships: list[Relationship] = []
    affected_populations: list[AffectedPopulation] = []

    # EnvConfig output (filled by env-config-agent when it sets phase=cluster)
    selected_clusters: list[str] = []
    n_personas: int = 20
    n_rounds: int = 6
    news_post: str = ""
    rationale: str = ""

    # Cluster output (each cluster fills exactly one entry; orchestrator merges)
    cluster_reports: list[ClusterReport] = []

    # Final synthesis (filled by report-agent)
    final_markdown: str = ""

    # Diagnostics
    error: str = ""


# ---- Reality-check / comparison agent --------------------------------------
#
# After the politician posts a position to social media, real replies start
# coming in. The comparison agent takes the simulated cluster_reports + the
# actual replies, classifies each reply into a cluster archetype, and
# produces a "predicted vs actual" reality check.


class PostReply(Model):
    """A real social-media reply to a published post."""

    platform: str  # "twitter" | "reddit" | "facebook"
    text: str
    author: str = ""
    post_url: str = ""


class ClusterDelta(Model):
    """Per-cluster predicted-vs-actual comparison."""

    cluster_name: str
    cluster_label: str
    predicted_sentiment: float
    predicted_verdict: str  # human-readable (e.g. "Supportive")
    actual_sentiment: float  # 0.0 if no replies mapped (gate on n_replies_mapped)
    actual_verdict: str
    delta: float  # actual - predicted; -1..+1 scale
    n_replies_mapped: int
    surprise_note: str  # one-sentence plain-language summary


class ComparisonRequest(Model):
    """Orchestrator/website → comparison agent."""

    session_id: str
    policy_summary: str
    cluster_reports: list[ClusterReport]
    post_replies: list[PostReply]


class ComparisonReport(Model):
    """Reality-check output."""

    session_id: str
    overall_alignment: float  # 0..1 — how well predictions matched on average
    cluster_deltas: list[ClusterDelta]
    biggest_surprise: str
    summary_markdown: str
