"""Contratos de datos de la adaptación turística a China (specs/04-module-tourism-esports.spec.md, Ruta A)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

DestinationRegion = Literal["LATAM", "USA", "EUROPE", "AFRICA"]


class ChinaAdaptRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={
            "examples": [
                {
                    "experience_title": "Expedición privada a glaciares de la Patagonia",
                    "description_es_en": "Cuatro días con guía bilingüe y navegación frente al glaciar Perito Moreno.",
                    "net_price_usd": 1420.0,
                    "destination_region": "LATAM",
                }
            ]
        },
    )

    experience_title: str = Field(min_length=1, max_length=200, description="Título de la experiencia.")
    description_es_en: str = Field(
        min_length=1,
        max_length=4000,
        description="Descripción de la experiencia en español o inglés.",
    )
    net_price_usd: float = Field(
        gt=0,
        le=1_000_000_000,
        allow_inf_nan=False,
        description="Precio neto en dólares, mayor que 0.",
    )
    destination_region: DestinationRegion = Field(description="Región del destino.")


class ChinaListing(BaseModel):
    """Ficha generada por el LLM, ya validada y normalizada."""

    title_zh_cn: str
    xiaohongshu_copy_zh: str


class ChinaAdaptResponse(BaseModel):
    title_zh_cn: str
    xiaohongshu_copy_zh: str
    suggested_retail_cny: float
    alipay_wechat_ready: bool
