"""Map agent — Phase 5 of the pipeline.

Takes the SharedAgentState after the report agent finishes, geocodes the
location, places one point on a 3D Mapbox globe per cluster, and serves a
forked MiroFish-style results page at http://<host>/map/<session_id>.

This agent is NOT a uagent — it's a plain FastAPI server, because:
  - We need to serve raw HTML and per-session JSON, not just structured Pydantic.
  - The orchestrator already calls all sub-agents via httpx.post to /process.
  - Direct chat with this agent doesn't make sense (it's a visualization
    artifact, not a conversational role).
"""
from __future__ import annotations

import asyncio
import math
import os
import re
import sys
from pathlib import Path
from typing import Any

import httpx
import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
load_dotenv(REPO / ".env")

from shared.models import SharedAgentState  # noqa: E402

PORT = int(os.environ.get("MAP_AGENT_PORT", "8888"))
MAPBOX_TOKEN = os.environ.get("MAPBOX_TOKEN", "").strip()
PUBLIC_URL = os.environ.get("MAP_PUBLIC_URL", f"http://localhost:{PORT}")

HTML_PATH = Path(__file__).resolve().parent / "static" / "map.html"
HTML_TEMPLATE = HTML_PATH.read_text(encoding="utf-8")


# In-memory session storage. Keyed by session_id, values are the full
# frontend payload. Ephemeral — lost on restart.
_MAP_DATA: dict[str, dict[str, Any]] = {}


# ---- Geocoding via Nominatim (free, no API key) ---------------------------


LOCATION_FALLBACKS: dict[str, list[float]] = {
    "san jose": [-121.8863, 37.3382],
    "san francisco": [-122.4194, 37.7749],
    "oakland": [-122.2711, 37.8044],
    "berkeley": [-122.2730, 37.8715],
    "palo alto": [-122.1430, 37.4419],
    "los angeles": [-118.2437, 34.0522],
    "san diego": [-117.1611, 32.7157],
    "austin": [-97.7431, 30.2672],
    "new york": [-74.0060, 40.7128],
    "chicago": [-87.6298, 41.8781],
    "the united states": [-98.5795, 39.8283],
    "california": [-119.4179, 36.7783],
    "the bay area": [-122.0840, 37.4419],
    "default": [-122.0840, 37.4419],
}


async def _geocode(query: str) -> list[float] | None:
    """Returns [lng, lat] from Nominatim, or None on failure."""
    url = "https://nominatim.openstreetmap.org/search"
    params = {"q": query, "format": "json", "limit": 1}
    headers = {"User-Agent": "fetchai-policy-simulator/1.0 (hackathon-demo)"}
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(url, params=params, headers=headers)
            data = resp.json()
            if not data:
                return None
            return [float(data[0]["lon"]), float(data[0]["lat"])]
    except Exception:
        return None


async def _resolve_center(location: str) -> list[float]:
    """Best effort [lng, lat] for a location string."""
    key = (location or "").lower().strip()
    if key in LOCATION_FALLBACKS:
        return LOCATION_FALLBACKS[key]
    geocoded = await _geocode(location)
    if geocoded:
        return geocoded
    return LOCATION_FALLBACKS["default"]


def _offset_point(
    center: list[float], idx: int, total: int, radius_deg: float = 0.18
) -> list[float]:
    """Place idx-th cluster point in a ring around the city center.
    Default radius_deg = 0.18 ≈ ~20km, large enough that the per-cluster
    polygon halos don't overlap visually (we cap the polygon weight to ~0.10)."""
    angle = (2 * math.pi * idx) / max(total, 1)
    lat_offset = math.sin(angle) * radius_deg
    # Compensate for longitude shrinking with latitude
    lat_rad = math.radians(center[1])
    cos_lat = max(0.05, math.cos(lat_rad))
    lng_offset = math.cos(angle) * radius_deg / cos_lat
    return [center[0] + lng_offset, center[1] + lat_offset]


# Friendly tag per cluster — surfaced as a chip on each agent in the sidebar.
CLUSTER_CATEGORY: dict[str, str] = {
    "low_income_renters": "Low income · Renter",
    "homeowners_middle_class": "Middle class · Homeowner",
    "small_business_owners": "Small business owner",
    "young_professionals": "Young professional",
    "seniors_retirees": "Senior · Retired",
    "families_with_kids": "Family · Parent",
    "low_income_workers": "Low wage · Gig worker",
}


def _verdict(sentiment: float) -> str:
    if sentiment >= 0.5:
        return "strongly supports"
    if sentiment >= 0.15:
        return "leans supportive of"
    if sentiment >= -0.15:
        return "is on the fence about"
    if sentiment >= -0.5:
        return "leans opposed to"
    return "strongly opposes"


def _agent_backstory(persona_label: str, sentiment: float, cluster_label: str) -> str:
    """One-line per-individual description that goes under the agent's name."""
    return (
        f"A {cluster_label.lower()} ({persona_label}) who {_verdict(sentiment)} "
        f"the policy ({sentiment:+.2f})."
    )


def _cluster_policy_impact(label: str, final_sentiment: float, dominant: list[str]) -> str:
    """Cluster-level paragraph rendered in the expanded category card."""
    main = (
        f"This group {_verdict(final_sentiment)} the policy as a whole "
        f"(net sentiment {final_sentiment:+.2f}). "
    )
    if dominant:
        main += f"Most discussed concern: \"{dominant[0]}\"."
    return main


def _cluster_current_problems(lens: str) -> str:
    """Baseline concerns this cluster brings to ANY policy debate."""
    return f"Day-to-day concerns of this group: {lens}."


_AGE_RE = re.compile(r"(\d{1,3})")


def _extract_age(persona_label: str) -> str:
    """Best-effort age pull from a label like '34F nurse, renter' or '52M restaurateur'."""
    for match in _AGE_RE.finditer(persona_label or ""):
        age = int(match.group(1))
        if 10 <= age <= 100:
            return str(age)
    return "—"


# ---- SharedAgentState → MiroFish frontend payload -------------------------


async def _build_payload(state: SharedAgentState) -> dict[str, Any]:
    center = await _resolve_center(state.location)
    n = len(state.cluster_reports)

    geographic_scope: list[dict[str, Any]] = []
    zones_data: dict[str, dict[str, Any]] = {}
    agents: list[dict[str, Any]] = []
    agent_id = 1

    # Pull the cluster lens for "current situation" blurbs — needs the actual
    # ClusterDef object, not just the report.
    from policy_simulator.clusters.definitions import CLUSTERS

    for idx, r in enumerate(state.cluster_reports):
        zone_center = _offset_point(center, idx, n, radius_deg=0.18)
        zone_name = r.cluster_label
        # Original visible-size weights. Wider ring (above) keeps halos from
        # fully crashing into each other, but they may slightly overlap at
        # max sentiment — that's fine.
        weight = max(0.10, min(0.30, abs(r.final_sentiment) * 0.20 + 0.10))

        geographic_scope.append(
            {
                "name": zone_name,
                "center": zone_center,
                "population_weight": weight,
            }
        )

        pop_type = r.cluster_name
        category_tag = CLUSTER_CATEGORY.get(pop_type, pop_type.replace("_", " ").title())
        cluster_def = CLUSTERS.get(pop_type)
        cluster_lens = cluster_def.lens if cluster_def else ""

        cluster_impact = _cluster_policy_impact(
            r.cluster_label, r.final_sentiment, list(r.dominant_arguments)
        )
        cluster_current = _cluster_current_problems(cluster_lens)

        zones_data[zone_name] = {
            "zone": zone_name,
            "impact_score": r.final_sentiment,
            "avg_sentiment": r.final_sentiment,
            "agent_count": len(r.sample_posts) or r.n_personas,
            "population_breakdown": {
                pop_type: {
                    "count": r.n_personas,
                    "avg_sentiment": r.final_sentiment,
                    "avg_impact": r.final_sentiment,
                }
            },
        }

        # The frontend takes the first agent of each cluster as the source
        # of category-level fields (current_problems, policy_impact, quote,
        # key_concerns, scenario). So we set those on every agent uniformly
        # — first one wins, rest are harmless.
        for p in r.sample_posts[:5]:
            label = p.persona_label or f"persona-{p.persona_id}"
            agents.append(
                {
                    "id": agent_id,
                    "name": label,
                    "age": _extract_age(label),
                    "zone": zone_name,
                    "type": pop_type,
                    "category": category_tag,            # custom field for our chip
                    "sentiment": p.sentiment,
                    "impact": p.sentiment,
                    "quote": p.text,
                    "scenario": category_tag,            # renders as the small chip
                    "current_problems": cluster_current,
                    "policy_impact": cluster_impact,
                    "key_concerns": list(r.dominant_arguments[:3]),
                    "backstory": _agent_backstory(label, p.sentiment, r.cluster_label),
                }
            )
            agent_id += 1

    rules = [
        {
            "population_type": p.label,
            "impact_magnitude": p.magnitude,
            "description": p.reason,
            "affected_zones": [r.cluster_label for r in state.cluster_reports],
        }
        for p in state.affected_populations
    ]

    parsed_policy = {
        "policy_name": (state.policy_text or "Policy under analysis")[:80],
        "summary": state.summary or state.policy_text or "—",
        "rules": rules,
        "geographic_scope": geographic_scope,
    }

    knowledge_graph = {
        "entities": [
            {
                "id": e.name,
                "name": e.name,
                "type": e.type,
                "description": e.description,
            }
            for e in state.entities
        ],
        "relationships": [
            {"source": rel.source, "target": rel.target, "relation": rel.relation}
            for rel in state.relationships
        ],
    }

    simulation_result = {
        "policy_name": parsed_policy["policy_name"],
        "total_ticks": state.n_rounds,
        "zones": zones_data,
        "agents": agents,
    }

    return {
        "status": "complete",
        "place_scope": state.location,
        "parsed_policy": parsed_policy,
        "knowledge_graph": knowledge_graph,
        "simulation_result": simulation_result,
        "mapbox_token": MAPBOX_TOKEN,
    }


# ---- FastAPI app ----------------------------------------------------------


app = FastAPI(title="map-agent")


@app.post("/process")
async def process(payload: dict[str, Any]) -> dict[str, Any]:
    """Pipeline phase: build the map payload and stash it under session_id.
    The orchestrator appends a chat-friendly URL to the final brief.

    NOTE: FastAPI doesn't accept uagents.Model (Pydantic v1) directly. We
    accept/return raw dicts and parse to SharedAgentState manually.
    """
    state = SharedAgentState(**payload)
    if not state.session_id:
        raise HTTPException(400, "session_id required")
    try:
        map_payload = await _build_payload(state)
        _MAP_DATA[state.session_id] = map_payload
        url = f"{PUBLIC_URL}/map/{state.session_id}"
        state.final_markdown = (state.final_markdown or "") + (
            f"\n\n---\n\n🗺️ **3D Impact Map:** {url}\n"
        )
        state.phase = "done"
    except Exception as e:
        print(f"[map-agent] payload build failed: {e}", file=sys.stderr)
        state.error = (state.error or "") + f" map_agent: {e};"
    return state.model_dump()


@app.get("/api/config")
async def get_config() -> JSONResponse:
    """Frontend config — primarily the Mapbox token."""
    return JSONResponse(
        {"mapbox_token": MAPBOX_TOKEN, "default_place_scope": "Bay Area"}
    )


@app.get("/api/status/{session_id}")
@app.get("/api/result/{session_id}")
@app.get("/api/map/{session_id}")
async def get_map_data(session_id: str) -> JSONResponse:
    payload = _MAP_DATA.get(session_id)
    if not payload:
        raise HTTPException(404, f"no map data for session {session_id!r}")
    return JSONResponse(payload)


@app.get("/map/{session_id}", response_class=HTMLResponse)
async def serve_map(session_id: str) -> HTMLResponse:
    if session_id not in _MAP_DATA:
        raise HTTPException(404, f"no map for session {session_id!r}")
    # Inject session id + mapbox token into the HTML
    html = HTML_TEMPLATE.replace("__MAP_SESSION_PLACEHOLDER__", session_id)
    html = html.replace("MAPBOX_TOKEN_PLACEHOLDER", MAPBOX_TOKEN)
    return HTMLResponse(html)


@app.get("/")
async def root() -> RedirectResponse:
    return RedirectResponse("/health")


@app.get("/health")
async def health() -> JSONResponse:
    return JSONResponse(
        {
            "status": "ok",
            "active_sessions": len(_MAP_DATA),
            "mapbox_token_set": bool(MAPBOX_TOKEN),
        }
    )


# ---- Entry point ----------------------------------------------------------


if __name__ == "__main__":
    print(f"[map-agent] online on port {PORT}")
    print(f"[map-agent] public URL base: {PUBLIC_URL}")
    print(f"[map-agent] mapbox_token_set: {bool(MAPBOX_TOKEN)}")
    if not MAPBOX_TOKEN:
        print(
            "[map-agent] WARNING: MAPBOX_TOKEN is empty — set it in .env or "
            "the frontend will fail to render the globe.",
            file=sys.stderr,
        )
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="info")
