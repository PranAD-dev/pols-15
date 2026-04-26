"""Persona generation via ASI:1.

Generates N personas for a cluster + location in one batched LLM call.
"""
from __future__ import annotations

from typing import Any

from policy_simulator.clusters.definitions import ClusterDef
from shared.asi_one import asi1_json


PERSONA_SYSTEM = """You are generating realistic synthetic personas for a policy
simulation. Each persona must feel like a specific individual: name, age,
occupation, household situation, brief prior beliefs, and a one-sentence
communication style.

Return ONLY a JSON object of this shape:
{
  "personas": [
    {
      "id": "p1",
      "name": "<first name + last initial>",
      "age": <int>,
      "occupation": "<short>",
      "household": "<short>",
      "income_band": "low | lower-middle | middle | upper-middle | high",
      "prior_beliefs": "<one sentence on relevant political/economic priors>",
      "communication_style": "<one sentence>"
    },
    ...
  ]
}

Vary age, gender, ethnicity, occupation, household types, and political leanings
within the cluster's stated demographic profile. Keep names diverse.
"""


async def generate_personas(
    cluster: ClusterDef, location: str, n: int = 20
) -> list[dict[str, Any]]:
    seed = cluster.persona_seed_prompt.format(location=location)
    user_prompt = (
        f"{seed}\n\nGenerate exactly {n} personas. They live in or work in {location}.\n"
        f"Cluster lens: {cluster.lens}\n"
        f'Use IDs "p1" through "p{n}". Return the JSON.'
    )
    raw = await asi1_json(
        messages=[{"role": "user", "content": user_prompt}],
        system=PERSONA_SYSTEM,
        max_tokens=3500,
        temperature=0.9,
    )
    personas = raw.get("personas") or []
    # Backstop: ensure unique IDs even if the LLM duplicates.
    seen = set()
    out = []
    for i, p in enumerate(personas):
        pid = p.get("id") or f"p{i+1}"
        if pid in seen:
            pid = f"p{i+1}"
        seen.add(pid)
        p["id"] = pid
        out.append(p)
    return out[:n]
