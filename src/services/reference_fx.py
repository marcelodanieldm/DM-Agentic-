"""Tipo de cambio de referencia para China e India (specs/13-latam-verification.spec.md, sección 6).

Fuente: tasas de referencia del Banco Central Europeo, vía Frankfurter (sin clave). Se publican en días hábiles
europeos; se cachean una hora.
"""

from __future__ import annotations

from datetime import date

import httpx

from src.config import Settings
from src.errors import UpstreamUnavailableError
from src.schemas.latam_verification import ReferenceRate

CURRENCY = {"CN": "CNY", "IN": "INR"}
SOURCE = "European Central Bank reference rate (via Frankfurter)"
TIMEOUT_SECONDS = 3.0
CACHE_TTL_SECONDS = 3600.0


async def fetch_reference(client: httpx.AsyncClient, settings: Settings, country: str) -> ReferenceRate:
    currency = CURRENCY[country]
    url = settings.frankfurter_base_url.rstrip("/") + "/v1/latest"
    try:
        response = await client.get(
            url, params={"base": "USD", "symbols": currency},
            timeout=min(TIMEOUT_SECONDS, settings.external_timeout_seconds),
        )
    except httpx.HTTPError as exc:
        raise UpstreamUnavailableError(f"Frankfurter: {type(exc).__name__}") from None
    if response.status_code != 200:
        raise UpstreamUnavailableError(f"Frankfurter: HTTP {response.status_code}")
    try:
        data = response.json()
        rate = float(data["rates"][currency])
        day = date.fromisoformat(data["date"])
    except (ValueError, KeyError, TypeError):
        raise UpstreamUnavailableError("Frankfurter: unexpected response") from None
    if not 0 < rate < 1e6:
        raise UpstreamUnavailableError("Frankfurter: rate out of range")
    return ReferenceRate(currency=currency, units_per_usd=round(rate, 4), rate_date=day, source=SOURCE)
