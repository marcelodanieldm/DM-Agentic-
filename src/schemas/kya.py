"""Contratos de /v1/kya (specs/18-kya.spec.md)."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.schemas.agent_trust import Chain, Verdict
from src.schemas.gateway import BillingInfo

Decision = Literal["ALLOW", "REVIEW", "BLOCK"]
Reason = Literal[
    "not_registered", "inactive", "negative_feedback", "low_trust", "trust_below_policy",
    "amount_above_review_limit", "domain_unverified", "no_wallet",
]


class KyaPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_score_allow: int = Field(default=75, ge=0, le=100,
                                 description="Trust score needed to ALLOW without review. Default 75.")
    max_unreviewed_usd: float = Field(default=50, ge=0, le=1_000_000,
                                      description="Above this amount the agent needs a score of 90 or more to be "
                                                  "allowed without review. Default 50 USD.")
    require_domain: bool = Field(default=False, description="REVIEW agents whose domain is not verified.")
    require_wallet: bool = Field(default=False, description="REVIEW agents with no on-chain payment wallet.")


class KyaRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"examples": [{"chain": "base", "agent_id": 1234, "amount_usd": 80}]},
    )

    chain: Chain = Field(description="Network of the ERC-8004 Identity Registry: 'ethereum' or 'base'.")
    agent_id: int = Field(ge=0, le=2**63 - 1, description="ERC-8004 agentId of the agent that wants to buy.")
    amount_usd: float | None = Field(default=None, ge=0, le=1_000_000,
                                     description="Amount of the purchase, in USD. Optional.")
    policy: KyaPolicy = Field(default_factory=KyaPolicy, description="Your rules. All fields optional.")


class KyaTrust(BaseModel):
    score: int
    verdict: Verdict
    flags: list[str]
    domain_verified: bool
    feedback_count: int


class KyaResponse(BaseModel):
    chain: Chain
    agent_id: int
    decision: Decision
    reasons: list[Reason]
    registered: bool
    name: str | None
    owner: str | None
    agent_wallet: str | None
    trust: KyaTrust | None
    policy: KyaPolicy
    billing: BillingInfo
    request_id: str
    checked_at: dt.datetime
