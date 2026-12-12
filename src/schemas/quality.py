"""Contratos del tablero de calidad del agente (specs/24-agent-quality.spec.md)."""

from __future__ import annotations

import datetime as dt
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.schemas.gateway import BillingInfo

Role = Literal["customer", "agent", "human"]
Status = Literal["resolved", "handed_off", "open"]
Outcome = Literal["none", "sale", "booking"]
Language = Literal["en", "es", "pt"]

MAX_CONVERSATIONS = 500
MAX_MESSAGES = 200
MAX_AUDIT = 40


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    role: Role
    text: str = Field(max_length=4000)


class Conversation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: str = Field(min_length=1, max_length=100)
    status: Status = "resolved"
    outcome: Outcome = "none"
    messages: list[Message] = Field(min_length=1, max_length=MAX_MESSAGES)


class PreviousWeek(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quality_score: float | None = Field(default=None, ge=0, le=100)
    invented_rate: float | None = Field(default=None, ge=0, le=1)
    self_resolved_rate: float | None = Field(default=None, ge=0, le=1)


class QualityReportRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={
            "examples": [
                {
                    "agent_name": "Sales agent",
                    "language": "es",
                    "knowledge_base": "Iguazu day tour: 89 USD per person, daily at 8:00. Hotel pickup included.",
                    "conversations": [
                        {
                            "id": "c1",
                            "status": "resolved",
                            "outcome": "booking",
                            "messages": [
                                {"role": "customer", "text": "How much is the Iguazu tour?"},
                                {"role": "agent", "text": "It is 89 USD per person, with hotel pickup."},
                            ],
                        }
                    ],
                }
            ]
        },
    )

    agent_name: str = Field(default="Agent", min_length=1, max_length=80)
    language: Language = "es"
    period_label: str | None = Field(default=None, max_length=60)
    knowledge_base: str = Field(min_length=1, max_length=30000)
    conversations: list[Conversation] | None = Field(default=None, max_length=MAX_CONVERSATIONS)
    chatwoot: list[dict[str, Any]] | None = Field(default=None, max_length=MAX_CONVERSATIONS)
    sale_labels: list[str] = Field(
        default_factory=lambda: ["venta", "vendido", "sale", "sold", "venda", "vendida"], max_length=20
    )
    booking_labels: list[str] = Field(
        default_factory=lambda: ["reserva", "reservado", "booking", "booked", "reservada"], max_length=20
    )
    audit: bool = True
    audit_sample: int = Field(default=20, ge=1, le=MAX_AUDIT)
    previous: PreviousWeek | None = None

    @model_validator(mode="after")
    def _one_source(self) -> QualityReportRequest:
        if (self.conversations is None) == (self.chatwoot is None):
            raise ValueError("send exactly one of conversations or chatwoot")
        return self


class Metrics(BaseModel):
    conversations: int
    resolved: int
    handed_off: int
    open: int
    sales: int
    bookings: int
    self_resolved_rate: float
    handoff_rate: float
    agent_answers: int
    audited_answers: int
    invented_answers: int
    invented_rate: float
    unanswered_questions: int


class FlaggedAnswer(BaseModel):
    conversation_id: str
    question: str
    answer: str
    faithfulness_score: float
    flags: list[str]


class UnansweredQuestion(BaseModel):
    conversation_id: str
    question: str
    reason: Literal["agent_did_not_know", "handed_off"]


class QualityAlert(BaseModel):
    code: Literal["quality_drop", "invented_up", "resolution_down", "invented_high"]
    message: str


class QualityReportResponse(BaseModel):
    agent_name: str
    period_label: str | None
    quality_score: int = Field(ge=0, le=100)
    metrics: Metrics
    flagged_answers: list[FlaggedAnswer]
    unanswered: list[UnansweredQuestion]
    alerts: list[QualityAlert]
    audit_incomplete: bool
    report_text: str
    skipped_conversations: int
    billing: BillingInfo
    request_id: str
    generated_at: dt.datetime
