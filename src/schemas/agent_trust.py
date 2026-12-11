"""Contratos de datos del puntaje de confianza de agentes (specs/10-agent-trust.spec.md)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.schemas.gateway import BillingInfo

Chain = Literal["ethereum", "base"]
Verdict = Literal["TRUSTED", "CAUTION", "UNTRUSTED"]


class AgentTrustRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"examples": [{"chain": "ethereum", "agent_id": 56903}]},
    )

    chain: Chain = Field(description="Network of the ERC-8004 Identity Registry: 'ethereum' or 'base'.")
    agent_id: int = Field(ge=0, le=2**63 - 1, description="ERC-8004 agentId (the ERC-721 tokenId).")


class TrustChecks(BaseModel):
    registration_valid: bool
    back_link: bool
    domain_verified: bool
    endpoint_live: bool
    x402_declared: bool
    active: bool


class ReputationSummary(BaseModel):
    feedback_count: int
    unique_clients: int
    average: float | None


class AgentTrustResponse(BaseModel):
    chain: Chain
    agent_id: int
    owner: str
    agent_wallet: str | None
    agent_uri: str
    name: str | None
    score: int = Field(ge=0, le=100)
    verdict: Verdict
    flags: list[str]
    checks: TrustChecks
    reputation: ReputationSummary
    billing: BillingInfo
    request_id: str
    checked_at: datetime
