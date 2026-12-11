"""Contratos de datos de Travel Bridge (specs/04-travel-bridge.spec.md)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Language = Literal["zh-CN", "en", "es"]


class TravelSearchRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={
            "examples": [{"destination": "Patagonia", "output_language": "zh-CN", "passengers": 2, "budget_usd": 1500.0}]
        },
    )

    destination: str = Field(min_length=1, max_length=120, description="Destination searched. E.g. Patagonia, Kenya.")
    output_language: Language = Field(
        default="zh-CN",
        description="Language of the titles: 'zh-CN' Mandarin, 'en' English, 'es' Spanish.",
    )
    passengers: int = Field(default=2, ge=1, le=20, description="Number of passengers.")
    budget_usd: float = Field(default=1500.0, gt=0, description="Total budget in US dollars.")


class TravelPackage(BaseModel):
    package_id: str
    destination: str
    localized_title: str
    net_price_usd: float
    platform_fee_pct: float
    payment_methods: list[str]
    available_slots: int


class TravelSearchResponse(BaseModel):
    query: TravelSearchRequest
    results: list[TravelPackage]
    settlement_note: str
