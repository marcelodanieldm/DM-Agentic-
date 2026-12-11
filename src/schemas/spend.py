"""Contratos de /v1/spend (specs/22-spend-limits.spec.md)."""

from __future__ import annotations

import datetime as dt
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.schemas.gateway import BillingInfo

SpendDecision = Literal["APPROVE", "ASK_HUMAN", "BLOCK"]
SpendReason = Literal[
    "merchant_blocked", "category_blocked", "above_hard_limit", "over_daily_limit", "over_monthly_limit",
    "over_category_limit", "over_team_limit", "above_auto_approve", "merchant_not_allowed", "category_not_allowed",
    "new_merchant",
]
SummaryLanguage = Literal["en", "es", "pt"]

_DOMAIN = re.compile(r"^(?=.{3,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
_LABEL = r"^[A-Za-z0-9_.:-]+$"


def _domain(value: str) -> str:
    value = value.strip().lower().removeprefix("www.")
    if not _DOMAIN.fullmatch(value):
        raise ValueError("must be a domain such as example.com")
    return value


def _category(value: str) -> str:
    value = value.strip().lower()
    if not re.fullmatch(r"^[a-z0-9_-]{1,40}$", value):
        raise ValueError("categories use 1 to 40 letters, digits, '_' or '-'")
    return value


class SpendPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    auto_approve_up_to_usd: float = Field(default=50, ge=0, le=1_000_000,
                                          description="Payments up to this amount go through without a person.")
    block_above_usd: float = Field(default=1000, ge=0, le=1_000_000,
                                   description="Single payments above this amount are blocked.")
    daily_limit_usd: float | None = Field(default=None, ge=0, le=10_000_000, description="Per agent, per UTC day.")
    monthly_limit_usd: float | None = Field(default=None, ge=0, le=10_000_000,
                                            description="Per agent, per UTC calendar month.")
    team_monthly_limit_usd: float | None = Field(default=None, ge=0, le=100_000_000,
                                                 description="All agents of your API key together, per month.")
    category_monthly_limits_usd: dict[str, float] = Field(default_factory=dict, max_length=30,
                                                          description="Per agent and category, per month.")
    allowed_merchants: list[str] = Field(default_factory=list, max_length=100,
                                         description="Sellers paid without asking. Empty: any.")
    blocked_merchants: list[str] = Field(default_factory=list, max_length=100, description="Never paid.")
    allowed_categories: list[str] = Field(default_factory=list, max_length=30, description="Empty: any.")
    blocked_categories: list[str] = Field(default_factory=list, max_length=30, description="Never paid.")
    ask_on_new_merchant: bool = Field(default=False,
                                      description="Ask a person the first time an agent pays a seller (API key only).")

    @field_validator("allowed_merchants", "blocked_merchants")
    @classmethod
    def _domains(cls, values: list[str]) -> list[str]:
        return [_domain(v) for v in values]

    @field_validator("allowed_categories", "blocked_categories")
    @classmethod
    def _categories(cls, values: list[str]) -> list[str]:
        return [_category(v) for v in values]

    @field_validator("category_monthly_limits_usd")
    @classmethod
    def _limits(cls, values: dict[str, float]) -> dict[str, float]:
        out = {}
        for key, limit in values.items():
            if not 0 <= limit <= 10_000_000:
                raise ValueError("category limits must be between 0 and 10,000,000")
            out[_category(key)] = limit
        return out


class SpendCheckRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"examples": [{
            "agent_id": "buyer-01", "amount_usd": 120, "merchant": "ads.example.com", "category": "ads",
            "policy": {"auto_approve_up_to_usd": 100, "monthly_limit_usd": 2000},
        }]},
    )

    agent_id: str = Field(min_length=1, max_length=64, pattern=_LABEL, description="Your name for the agent that pays.")
    amount_usd: float = Field(gt=0, le=1_000_000, description="Amount to pay, in USD.")
    merchant: str = Field(min_length=3, max_length=253, description="Seller domain, for example example.com.")
    category: str = Field(default="other", description="Spending category, for example travel, ads or software.")
    policy: SpendPolicy = Field(default_factory=SpendPolicy, description="Your rules. All fields optional.")
    human_approved: bool = Field(default=False,
                                 description="A person already approved this payment: ASK_HUMAN reasons are skipped; "
                                             "BLOCK reasons still apply.")
    record: bool = Field(default=True, description="With X-API-Key, add an approved payment to the agent's totals.")
    payment_ref: str | None = Field(default=None, min_length=1, max_length=100, pattern=_LABEL,
                                    description="Your id for the payment; the same id is never counted twice.")
    spent_today_usd: float | None = Field(default=None, ge=0, le=100_000_000,
                                          description="Without X-API-Key: what the agent already spent today.")
    spent_month_usd: float | None = Field(default=None, ge=0, le=100_000_000,
                                          description="Without X-API-Key: what the agent already spent this month.")
    summary_language: SummaryLanguage = Field(default="en", description="Language of approval_message.")

    @field_validator("merchant")
    @classmethod
    def _merchant(cls, value: str) -> str:
        return _domain(value)

    @field_validator("category")
    @classmethod
    def _cat(cls, value: str) -> str:
        return _category(value)


class SpendCheckResponse(BaseModel):
    decision: SpendDecision
    reasons: list[SpendReason]
    agent_id: str
    amount_usd: float
    merchant: str
    category: str
    stateful: bool
    spent_today_usd: float
    spent_month_usd: float
    remaining_month_usd: float | None
    recorded: bool
    already_recorded: bool
    approval_message: str
    decision_id: str
    policy: SpendPolicy
    billing: BillingInfo
    request_id: str
    checked_at: dt.datetime


class AgentSpend(BaseModel):
    agent_id: str
    spent_today_usd: float
    spent_month_usd: float
    payments_month: int
    top_merchants: list[str]


class SpendSummary(BaseModel):
    month: str
    total_month_usd: float
    agents: list[AgentSpend]
