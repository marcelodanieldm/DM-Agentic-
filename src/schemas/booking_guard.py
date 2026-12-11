"""Contratos de /v1/travel/booking-guard (specs/20-booking-guard.spec.md)."""

from __future__ import annotations

import datetime as dt
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.schemas.gateway import BillingInfo

BookingDecision = Literal["APPROVE", "ASK_HUMAN", "BLOCK"]
BookingReason = Literal[
    "merchant_blocked", "above_hard_limit", "over_budget", "date_in_past", "bad_dates", "too_many_nights",
    "above_auto_approve", "merchant_not_allowed", "non_refundable", "refund_unknown", "per_night_above_limit",
    "starts_within_48h",
]
BookingKind = Literal["hotel", "flight", "tour", "transfer", "package", "other"]
SummaryLanguage = Literal["en", "es", "pt"]

_DOMAIN = r"^(?=.{3,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$"


def _domain(value: str) -> str:
    return value.strip().lower().removeprefix("www.")


class BookingPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approve_up_to_usd: float = Field(default=300, ge=0, le=1_000_000,
                                     description="Bookings up to this amount can be paid without a person. Default 300.")
    block_above_usd: float = Field(default=2000, ge=0, le=1_000_000,
                                   description="Bookings above this amount are blocked. Default 2000.")
    remaining_budget_usd: float | None = Field(default=None, ge=0, le=10_000_000,
                                               description="Budget left for this trip or period. Optional.")
    max_per_night_usd: float | None = Field(default=None, ge=0, le=1_000_000,
                                            description="Ask a person above this price per night. Optional.")
    max_nights: int = Field(default=30, ge=1, le=365, description="Block stays longer than this. Default 30.")
    allow_non_refundable: bool = Field(default=False,
                                       description="If false, non-refundable or unclear bookings need a person.")
    allowed_merchants: list[str] = Field(default_factory=list, max_length=50,
                                         description="Domains the agent may pay without asking. Empty: any.")
    blocked_merchants: list[str] = Field(default_factory=list, max_length=50,
                                         description="Domains the agent must never pay.")

    @field_validator("allowed_merchants", "blocked_merchants")
    @classmethod
    def _domains(cls, values: list[str]) -> list[str]:
        cleaned = [_domain(v) for v in values]
        for item in cleaned:
            if not re.fullmatch(_DOMAIN, item):
                raise ValueError("each merchant must be a domain such as example.com")
        return cleaned


class BookingGuardRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"examples": [{
            "kind": "hotel", "merchant": "example-hotel.com", "amount_usd": 420, "check_in": "2027-03-10",
            "check_out": "2027-03-13", "refundable": True, "travelers": 2,
            "policy": {"approve_up_to_usd": 300, "allowed_merchants": ["example-hotel.com"]},
        }]},
    )

    kind: BookingKind = Field(description="What is being booked.")
    merchant: str = Field(min_length=3, max_length=253, pattern=r"^[A-Za-z0-9.-]+$",
                          description="Domain of the seller, for example example-hotel.com.")
    amount_usd: float = Field(gt=0, le=1_000_000, description="Total to pay, in USD.")
    check_in: dt.date = Field(description="Start date (check-in, departure or tour date).")
    check_out: dt.date | None = Field(default=None, description="End date, for stays. Optional.")
    refundable: bool | None = Field(default=None, description="Whether the booking can be refunded. Optional.")
    free_cancellation_until: dt.datetime | None = Field(
        default=None, description="Last moment to cancel for free (ISO 8601 with time zone). Optional.")
    travelers: int = Field(default=1, ge=1, le=50, description="Number of travelers.")
    summary_language: SummaryLanguage = Field(default="en",
                                              description="Language of approval_message: en, es or pt.")
    policy: BookingPolicy = Field(default_factory=BookingPolicy, description="Your rules. All fields optional.")

    @field_validator("merchant")
    @classmethod
    def _merchant(cls, value: str) -> str:
        value = _domain(value)
        if not re.fullmatch(_DOMAIN, value):
            raise ValueError("merchant must be a domain such as example.com")
        return value


class BookingGuardResponse(BaseModel):
    decision: BookingDecision
    reasons: list[BookingReason]
    kind: BookingKind
    merchant: str
    amount_usd: float
    nights: int | None
    per_night_usd: float | None
    approval_message: str
    decision_id: str
    policy: BookingPolicy
    billing: BillingInfo
    request_id: str
    checked_at: dt.datetime
