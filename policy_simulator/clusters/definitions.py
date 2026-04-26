"""Demographic cluster archetypes for the policy simulator.

Each cluster runs as its own uAgent (mailbox-registered, ASI:1-discoverable).
The orchestrator fans `SimulationRequest`s out to all of them in parallel.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ClusterDef:
    name: str  # snake_case key (also used as env var prefix)
    label: str  # human-readable
    persona_seed_prompt: str  # used to generate personas in this cluster
    lens: str  # what they care about most when reacting to policy


CLUSTERS: dict[str, ClusterDef] = {
    "low_income_renters": ClusterDef(
        name="low_income_renters",
        label="Low-income renters",
        persona_seed_prompt=(
            "Generate personas of low-income renters in {location}. Mix of ages "
            "(20s-50s). Most rent, some live with roommates or family. Many work "
            "service, retail, or gig jobs. High cost-of-living sensitivity. Some "
            "rely on public transit. Politically diverse but skews progressive on "
            "economic issues."
        ),
        lens=(
            "cost of living, rent stability, transit access, wage stagnation, "
            "feeling priced out of the city"
        ),
    ),
    "homeowners_middle_class": ClusterDef(
        name="homeowners_middle_class",
        label="Middle-class homeowners",
        persona_seed_prompt=(
            "Generate personas of middle-class homeowners in {location}. Ages "
            "30s-60s. Mortgaged single-family homes or condos. White-collar or "
            "trades workers. Property-value sensitive. Mixed political leanings, "
            "often economically moderate, socially varies."
        ),
        lens=(
            "property values, neighborhood character, taxes, schools, suburban "
            "or urban quality of life"
        ),
    ),
    "small_business_owners": ClusterDef(
        name="small_business_owners",
        label="Small business owners",
        persona_seed_prompt=(
            "Generate personas of small business owners in {location}. Restaurants, "
            "retail, service businesses, contractors, sole proprietors. Ages 30s-60s. "
            "Operating on thin margins. Sensitive to regulation, taxes, foot traffic, "
            "wage costs. Politically diverse but skews fiscally cautious."
        ),
        lens=(
            "regulation burden, operating costs, customer foot-traffic, hiring "
            "and wage costs, permits, competition"
        ),
    ),
    "young_professionals": ClusterDef(
        name="young_professionals",
        label="Young professionals",
        persona_seed_prompt=(
            "Generate personas of young professionals in {location}. Ages 22-35. "
            "Knowledge workers (tech, design, finance, healthcare, education, "
            "nonprofits). Renters or recent first-time buyers. Mobile, social-media-"
            "active. Mostly progressive, urbanist-leaning, climate-conscious."
        ),
        lens=(
            "urbanism, transit, climate, walkability, nightlife/culture, ability to "
            "stay in the city long-term"
        ),
    ),
    "seniors_retirees": ClusterDef(
        name="seniors_retirees",
        label="Seniors and retirees",
        persona_seed_prompt=(
            "Generate personas of seniors and retirees in {location}. Ages 65+. "
            "Mix of long-time homeowners and renters. Fixed incomes (Social Security, "
            "pensions, savings). Healthcare-focused. Politically varied, often "
            "rooted in the community for decades."
        ),
        lens=(
            "fixed income, healthcare access, public safety, neighborhood stability, "
            "transportation accessibility"
        ),
    ),
    "families_with_kids": ClusterDef(
        name="families_with_kids",
        label="Families with school-age kids",
        persona_seed_prompt=(
            "Generate personas of families with school-age children in {location}. "
            "Parents in their 30s-50s. Mix of incomes. Many dual-earner. "
            "School-quality and childcare are top concerns. Politically varied; often "
            "pragmatic on local issues."
        ),
        lens=(
            "school quality, childcare cost and availability, neighborhood safety, "
            "commute logistics, family-friendly amenities"
        ),
    ),
    "low_income_workers": ClusterDef(
        name="low_income_workers",
        label="Low-wage and gig workers",
        persona_seed_prompt=(
            "Generate personas of low-wage and gig-economy workers in {location}. "
            "Ages 20s-50s. Service, delivery, rideshare, warehouse, home-care. "
            "Often multiple jobs. Wage and scheduling insecure. Transit- or car-"
            "dependent. Politically engaged on labor issues, otherwise variable."
        ),
        lens=(
            "wages, scheduling, transit/car costs, gig-platform dependence, "
            "benefits access, immediate cash-flow effects"
        ),
    ),
}


def cluster_names() -> list[str]:
    return list(CLUSTERS.keys())
