"""Structured-output schemas for claim and metric extraction (see docs/PLAN.md §4.2)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

ClaimType = Literal[
    "TARGET",  # a dated, forward-looking goal ("reduce Scope 1 by 50% by 2030")
    "ACHIEVEMENT",  # something the company says it has done or reached
    "COMMITMENT",  # a pledge or plan without a measurable target
    "ASPIRATION",  # vision/ambition language ("we strive to", "planet-positive future")
    "METRIC_STATEMENT",  # a sentence reporting a figure without claiming success
    "PRODUCT_CLAIM",  # an environmental claim about a product or service
    "ASSURANCE",  # statement about third-party assurance/verification of data
]
Topic = Literal[
    "emissions",
    "energy",
    "water",
    "waste_packaging",
    "biodiversity_land",
    "supply_chain",
    "finance",
    "offsets_removals",
    "assurance",
    "other_environmental",
]
Scope = Literal["S1", "S2", "S3"]
FramingFlag = Literal[
    "intensity_only",  # highlights an intensity/relative metric while absolute is not given
    "custom_boundary",  # self-defined measure/boundary, e.g. "adjusted", "ambition-based"
    "baseline_choice",  # baseline year chosen/changed in a way that flatters progress
    "omits_negative",  # presents progress while a nearby worsening figure goes unaddressed
    "future_offsets",  # relies on future removals/credits to meet a goal
]
MetricName = Literal[
    "scope1_emissions",
    "scope2_market_emissions",
    "scope2_location_emissions",
    "scope1_2_emissions",
    "scope3_emissions",
    "total_emissions",
    "emissions_intensity",
    "financed_emissions",
    "renewable_electricity_share",
    "clean_energy_contracted",
    "energy_consumption",
    "water_withdrawal",
    "water_replenished",
    "waste_diverted",
    "waste_diverted_share",
    "recycled_content_share",
    "carbon_removal",
    "carbon_credits_retired",
    "other",
]


class Claim(BaseModel):
    page_no: int = Field(description="Page number (from the PAGE marker) where the claim appears.")
    quote: str = Field(description="The claim copied verbatim from the text, max ~40 words.")
    claim_type: ClaimType
    topic: Topic
    quantified: bool = Field(description="True if the claim states a number with a unit/percent.")
    has_baseline: bool = Field(description="True if a baseline year or baseline value is stated.")
    has_deadline: bool = Field(description="True if a target/deadline year is stated.")
    baseline_year: int | None = None
    target_year: int | None = None
    scope_coverage: list[Scope] = Field(
        default_factory=list, description="GHG scopes the claim explicitly covers; empty if none."
    )
    relies_on_offsets: Literal["yes", "partial", "no", "unclear", "not_applicable"] = Field(
        description="Whether the claim (e.g. neutral / net zero) depends on credits or removals."
    )
    vague_terms: list[str] = Field(
        default_factory=list,
        description="Generic green words used without substantiation, e.g. 'eco-friendly'.",
    )
    framing_flags: list[FramingFlag] = Field(default_factory=list)
    assurance_level: Literal["none_stated", "limited", "reasonable", "not_applicable"] = (
        "not_applicable"
    )


class Metric(BaseModel):
    page_no: int
    metric: MetricName
    label: str = Field(description="The metric's name as written in the report.")
    year: int | None = Field(description="Reporting year the value refers to.")
    value: float
    unit: str = Field(description="Unit as written, e.g. 'tCO2e', 'MtCO2e', '%', 'MWh'.")
    basis: Literal["absolute", "intensity", "share", "change_pct"] = Field(
        description="absolute: a quantity (tCO2e, MWh, m3, GW). intensity: per unit of "
        "output/revenue. share: percent of a whole. change_pct: percent change vs a baseline."
    )
    change_baseline_year: int | None = Field(
        default=None, description="For change_pct: the baseline year the change is measured from."
    )
    scope_detail: str = Field(default="", description="Qualifier such as 'market-based'.")


class Extraction(BaseModel):
    claims: list[Claim] = Field(default_factory=list)
    metrics: list[Metric] = Field(default_factory=list)
