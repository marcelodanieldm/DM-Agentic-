"""Contratos de datos del Oráculo LatAm (specs/03-module-oracle-latam.spec.md)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Country = Literal["AR", "BR", "MX"]
ArbitrageSignal = Literal["HIGH_SPREAD", "NEUTRAL", "COMPRESSED"]


class OracleLatamQuery(BaseModel):
    """Parámetros de consulta de `GET /v1/oracle-latam`."""

    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [{"country": "AR"}]})

    country: Country = Field(default="AR", description="Country: 'AR' (Argentina), 'BR' (Brazil) or 'MX' (Mexico).")


class OracleLatamResponse(BaseModel):
    country: Country
    timestamp_utc: datetime
    official_rate_usd: float
    parallel_or_crypto_rate_usd: float
    spread_percentage: float
    arbitrage_signal: ArbitrageSignal
    data_signature_hash: str
