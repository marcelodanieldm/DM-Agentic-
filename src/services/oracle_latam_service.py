"""Fuentes, cálculo, hash y caché del Oráculo LatAm (specs/03-module-oracle-latam.spec.md)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from typing import Any

import httpx

from src.config import Settings
from src.errors import UpstreamUnavailableError
from src.schemas.oracle_latam import ArbitrageSignal, Country, OracleLatamResponse

ORACLE_TIMEOUT_SECONDS = 3.0
CACHE_TTL_SECONDS = 60.0
HIGH_SPREAD_PCT = Fraction(15)
COMPRESSED_PCT = Fraction(3)
RATE_DECIMALS = 4
SPREAD_DECIMALS = 2
MIN_RATE_EXPONENT, MAX_RATE_EXPONENT = -9, 11

_clock = time.monotonic


@dataclass(frozen=True)
class RateSource:
    label: str
    url: str
    field: str
    params: dict[str, str] | None = None


def sources_for(settings: Settings, country: Country) -> tuple[RateSource, RateSource]:
    """Fuente oficial y fuente cripto de cada país."""
    ticker_url = settings.binance_spot_base_url.rstrip("/") + "/api/v3/ticker/price"
    if country == "AR":
        base = settings.dolarapi_base_url.rstrip("/")
        return (
            RateSource("DolarApi AR oficial", f"{base}/v1/dolares/oficial", "venta"),
            RateSource("DolarApi AR cripto", f"{base}/v1/dolares/cripto", "venta"),
        )
    if country == "BR":
        base = settings.dolarapi_br_base_url.rstrip("/")
        return (
            RateSource("DolarApi BR oficial", f"{base}/v1/cotacoes/usd", "venda"),
            RateSource("Binance USDTBRL", ticker_url, "price", {"symbol": "USDTBRL"}),
        )
    base = settings.dolarapi_mx_base_url.rstrip("/")
    return (
        RateSource("DolarApi MX oficial", f"{base}/v1/cotizaciones/usd", "venta"),
        RateSource("Binance USDTMXN", ticker_url, "price", {"symbol": "USDTMXN"}),
    )


def _rate(value: Any) -> Fraction | None:
    """Número o texto numérico, finito, mayor que cero y de magnitud razonable."""
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return None
    try:
        number = Decimal(str(value).strip())
    except InvalidOperation:
        return None
    if not number.is_finite() or number <= 0:
        return None
    # Acota la magnitud antes de convertir: un exponente enorme agotaría la memoria.
    if not MIN_RATE_EXPONENT <= number.adjusted() <= MAX_RATE_EXPONENT:
        return None
    return Fraction(number)


def _round(value: Fraction, decimals: int) -> Decimal:
    """Redondeo exacto, mitad hacia arriba."""
    scale = 10**decimals
    scaled = abs(value) * scale + Fraction(1, 2)
    units = scaled.numerator // scaled.denominator
    return Decimal(units if value >= 0 else -units).scaleb(-decimals)


async def fetch_rate(client: httpx.AsyncClient, source: RateSource, timeout: float) -> Fraction:
    try:
        response = await client.get(source.url, params=source.params, timeout=timeout)
    except httpx.HTTPError as exc:
        raise UpstreamUnavailableError(f"{source.label}: {type(exc).__name__}") from exc
    if response.status_code != 200:
        raise UpstreamUnavailableError(f"{source.label}: HTTP {response.status_code}")
    try:
        payload = response.json()
    except ValueError as exc:
        raise UpstreamUnavailableError(f"{source.label}: respuesta no JSON") from exc
    rate = _rate(payload.get(source.field)) if isinstance(payload, dict) else None
    if rate is None:
        raise UpstreamUnavailableError(f"{source.label}: tasa inválida")
    return rate


def _signal(spread: Fraction) -> ArbitrageSignal:
    if spread > HIGH_SPREAD_PCT:
        return "HIGH_SPREAD"
    if spread < COMPRESSED_PCT:
        return "COMPRESSED"
    return "NEUTRAL"


def signature_hash(
    country: str,
    timestamp_utc: datetime,
    official: Decimal,
    crypto: Decimal,
    spread: Decimal,
    signal: str,
) -> str:
    """SHA-256 del JSON canónico de los demás campos (spec 03, 6.4). Es un hash, no una firma."""
    canonical = json.dumps(
        {
            "arbitrage_signal": signal,
            "country": country,
            "official_rate_usd": f"{official:.{RATE_DECIMALS}f}",
            "parallel_or_crypto_rate_usd": f"{crypto:.{RATE_DECIMALS}f}",
            "spread_percentage": f"{spread:.{SPREAD_DECIMALS}f}",
            "timestamp_utc": timestamp_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_quote(country: Country, official: Fraction, crypto: Fraction, fetched_at: datetime) -> OracleLatamResponse:
    """Calcula brecha, señal y hash. Función pura; la señal compara el valor sin redondear."""
    spread = (crypto - official) / official * 100
    signal = _signal(spread)
    official_out, crypto_out = _round(official, RATE_DECIMALS), _round(crypto, RATE_DECIMALS)
    spread_out = _round(spread, SPREAD_DECIMALS)
    timestamp = fetched_at.astimezone(timezone.utc).replace(microsecond=0)
    return OracleLatamResponse(
        country=country,
        timestamp_utc=timestamp,
        official_rate_usd=float(official_out),
        parallel_or_crypto_rate_usd=float(crypto_out),
        spread_percentage=float(spread_out),
        arbitrage_signal=signal,
        data_signature_hash=signature_hash(country, timestamp, official_out, crypto_out, spread_out, signal),
    )


async def fetch_quote(client: httpx.AsyncClient, settings: Settings, country: Country) -> OracleLatamResponse:
    """Un único intento por fuente, en paralelo. Sin reintentos ni fuente alternativa."""
    timeout = min(ORACLE_TIMEOUT_SECONDS, settings.external_timeout_seconds)
    official_source, crypto_source = sources_for(settings, country)
    results = await asyncio.gather(
        fetch_rate(client, official_source, timeout),
        fetch_rate(client, crypto_source, timeout),
        return_exceptions=True,
    )
    for result in results:
        if isinstance(result, BaseException):
            raise result
    official, crypto = results
    return build_quote(country, official, crypto, datetime.now(timezone.utc))


class QuoteCache:
    """Caché en memoria por país. Los fallos no se guardan."""

    def __init__(self, ttl_seconds: float = CACHE_TTL_SECONDS) -> None:
        self._ttl = ttl_seconds
        self._entries: dict[str, tuple[float, OracleLatamResponse]] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    def _fresh(self, key: str) -> OracleLatamResponse | None:
        entry = self._entries.get(key)
        return entry[1] if entry is not None and _clock() < entry[0] else None

    async def get_or_fetch(
        self,
        key: str,
        fetch: Callable[[], Awaitable[OracleLatamResponse]],
    ) -> OracleLatamResponse:
        cached = self._fresh(key)
        if cached is not None:
            return cached
        async with self._locks.setdefault(key, asyncio.Lock()):
            cached = self._fresh(key)
            if cached is not None:
                return cached
            quote = await fetch()
            self._entries[key] = (_clock() + self._ttl, quote)
            return quote
