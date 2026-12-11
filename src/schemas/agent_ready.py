"""Contratos de /v1/agent-ready (specs/16-agent-ready.spec.md)."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.schemas.gateway import BillingInfo

Profile = Literal["commerce", "travel", "docs"]
CheckId = Literal["robots_allow_agents", "llms_txt", "structured_data", "machine_prices", "llms_full_or_markdown",
                  "agent_interface", "sitemap", "page_basics"]


class AgentReadyRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"examples": [{"url": "https://example.com/", "profile": "commerce"}]},
    )

    url: str = Field(min_length=4, max_length=512,
                     description="Public https page to check, usually the home page. 'https://' is added if missing.")
    profile: Profile = Field(default="commerce",
                             description="'commerce' (online store), 'travel' (agency, hotel, tours) or 'docs' "
                                         "(software documentation).")


class ReadyCheck(BaseModel):
    id: CheckId
    passed: bool
    weight: int
    detail: str
    fix: str | None


class AgentReadyResponse(BaseModel):
    url: str
    profile: Profile
    score: int = Field(ge=0, le=100)
    verdict: Literal["READY", "PARTIAL", "NOT_READY"]
    checks: list[ReadyCheck]
    jsonld_types: list[str]
    billing: BillingInfo
    request_id: str
    checked_at: dt.datetime
