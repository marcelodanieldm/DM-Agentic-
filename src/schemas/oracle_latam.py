"""Contratos de datos del Oráculo Cambiario LatAm (specs/03-oracle-latam.spec.md)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.schemas.gateway import BillingInfo

Country = Literal["AR"]
Indicator = Literal["fx_arbitrage", "p2p_spread"]


class OracleLatamRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"examples": [{"pais": "AR", "indicador": "fx_arbitrage"}]},
    )

    pais: Country = Field(default="AR", description="Código ISO del país. Solo 'AR' está soportado.")
    indicador: Indicator = Field(
        default="fx_arbitrage",
        description="'fx_arbitrage' o 'p2p_spread'. Ambos devuelven el mismo bloque de datos.",
    )

    @field_validator("pais", mode="before")
    @classmethod
    def _normalize_country(cls, value: Any) -> Any:
        return value.strip().upper() if isinstance(value, str) else value


class FxArbitrageData(BaseModel):
    fx_oficial: float
    fx_blue: float
    usdt_p2p_promedio: float
    brecha_blue_porcentual: float
    brecha_p2p_porcentual: float
    ventana_arbitraje_detectada: bool
    fuentes: list[str]


class OracleLatamResponse(BaseModel):
    request_id: str
    timestamp_utc: datetime
    pais: Country
    indicador: Indicator
    data: FxArbitrageData
    billing: BillingInfo
